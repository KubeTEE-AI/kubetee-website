#!/usr/bin/env python3
"""Measure -> verify -> sign -> publish KubeTEE TEE measurement records.

The ONE reusable publisher for every image KubeTEE builds and deploys. CI chains
this onto each image build (SGLang `kimi-k3.1-pro` canary / `v0.5.23` + nightly
lineages, and the LiteLLM gateway) once the image's immutable digest is known and
a running guest of THAT image has minted an evidence envelope over
`/kubetee/evidence` (TDX backend) or `/v1/attestation` (SNP gateway).

For each new image it:
  1. MEASURES   - reads the live evidence envelope a deployed guest minted
                  (user decision: live-at-deploy capture, node-agnostic).
  2. VERIFIES   - the TDX/SNP launch registers, the report_data JCS binding, and
                  (optionally) the CCEL replay reproduce the quote. Registers are
                  a function of the Kata launch config, NOT the image or node --
                  so one register set is shared across all nodes and both
                  lineages; a new image adds provenance, not new registers.
  3. SIGNS      - RFC 8785 (JCS) over the record with the `signature` member
                  removed, Ed25519 with the CI signing key
                  (`secrets.TEE_MEASUREMENTS_SIGNING_KEY` = PEM, key_id
                  `kubetee-measurements-2026-11-25`). A generated-but-unsigned
                  record is a DRAFT, never evidence.
  4. PUBLISHES  - writes `.well-known/tee-measurements*.{json,cbor,...}` and the
                  derived RVPS CoRIM. CI commits to `kubetee-website@main`; GH
                  Pages serves them BEFORE the image serves traffic so clients can
                  validate `GET /v1/attestation` immediately.

Usage (CI):
  python3 scripts/publish-tee-measurements.py \
    --envelope evidence.json \
    --provenance provenance.json \
    --signing-key "$TEE_MEASUREMENTS_SIGNING_KEY" \
    --out-dir public/.well-known

Usage (offline sign only, private key stays offline):
  python3 scripts/publish-tee-measurements.py --signing-key-file /path/key.pem ...
"""
from __future__ import annotations

import argparse
import base64
import binascii
import copy
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

try:
    import cbor2
    from cbor2 import CBORTag
except ImportError:  # pragma: no cover
    sys.exit("needs cbor2:  python3 -m pip install cbor2")

KEY_ID = "kubetee-measurements-2026-11-25"
SHA384_ALG = 7  # corim-rs HashAlgorithm::Sha384 -> to_u8() == 7
TDINFO_OFFSET = 184  # 48-byte TDX quote v4 header + 136-byte report body
REPORT_DATA_OFFSET = TDINFO_OFFSET + 384  # TDINFO field order (validated)
SNP_REPORT_LENGTH = 1184
SNP_SIGNED_BODY_LENGTH = 0x2A0
SNP_REPORT_DATA_OFFSET = 0x50
SNP_CHIP_ID_OFFSET = 0x1A0
SNP_CHIP_ID_SIZE = 64
V2_REPORT_DATA_TAG = b"kubetee.attestation.v2/ReportDataForKeyWithContext"
V2_REPORT_DATA_ALGORITHM = (
    "hashlib.sha384(v2-tag || framed(pkix) || framed(nonce) || framed(context)) "
    "|| 16 zero bytes"
)
# SHA-256 of the DER AMD root certificates shipped by virtee/sev 9.0.0. These
# public fingerprints are trust anchors, not credentials. A self-consistent
# attacker-supplied chain is rejected before any certificate signature check.
AMD_ARK_SHA256 = {
    "69d063b45344d26a2e94e1f4210de49ef555308287d4c174445c95639a540bcd",  # Milan
    "4c6598d19c18719c5dfd4a7d335f674e5bfe1d8f800cea2cf270c10d103db2f1",  # Genoa
    "1f084161a44bb6d93778a904877d4819cafa5d05ef4193b2ded9dd9c73dd3f6a",  # Turin
}

# TDINFO register field layout (48-byte SHA-384 registers, back to back).
REGISTER_FIELDS = {
    "mrtd": (TDINFO_OFFSET, 48),
    "mrconfigid": (TDINFO_OFFSET + 48, 48),
    "mrowner": (TDINFO_OFFSET + 96, 48),
    "mrownerconfig": (TDINFO_OFFSET + 144, 48),
    "rtmr0": (TDINFO_OFFSET + 192, 48),
    "rtmr1": (TDINFO_OFFSET + 240, 48),
    "rtmr2": (TDINFO_OFFSET + 288, 48),
    "rtmr3": (TDINFO_OFFSET + 336, 48),
}
REPORT_DATA_REGISTER = (REPORT_DATA_OFFSET, 64)


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def extract_tdx_registers(quote_b64url: str) -> dict[str, str]:
    """Pull the measured TDINFO registers out of a TDX quote v4 body.

    Same field mapping as `dcap_qvl::quote::TDReport10` (mr_td / mr_config_id /
    rt_mr0-3) used by the validated `gm-miner/attestd` verifier. MRTD +
    MRCONFIGID + RTMR0-3 are node- and image-agnostic launch registers.
    """
    quote = _b64d(quote_b64url)
    out: dict[str, str] = {}
    for name, (off, ln) in REGISTER_FIELDS.items():
        if len(quote) < off + ln:
            raise SystemExit(f"TDX quote too short for {name} (len {len(quote)})")
        out[name] = quote[off:off + ln].hex()
    return out


def extract_tdx_report_data(quote_b64url: str) -> bytes:
    quote = _b64d(quote_b64url)
    off, ln = REPORT_DATA_REGISTER
    return quote[off:off + ln]


def _strict_b64d(value: object, field: str) -> bytes:
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        raise SystemExit(f"{field} is missing or malformed base64")
    try:
        normalized = value.replace("-", "+").replace("_", "/")
        return base64.b64decode(normalized + "=" * (-len(normalized) % 4), validate=True)
    except (ValueError, binascii.Error) as exc:
        raise SystemExit(f"{field} is not valid base64") from exc


def _snp_raw_report(envelope: dict) -> bytes:
    """Decode but DO NOT authenticate the canonical v2 raw report path.

    Legacy string paths remain decode-compatible for old captures. Callers must
    not infer authenticity from length or decoding; use
    `verify_snp_report_authenticity` before capture or publication.
    """
    evidence = envelope.get("evidence") or {}
    snp = evidence.get("snp") or {}
    report_b64 = snp.get("raw_report") if isinstance(snp, dict) else None
    if report_b64 is None:
        report_b64 = evidence.get("attestation_report") or evidence.get("quote")
    report = _strict_b64d(report_b64, "SNP raw attestation report")
    if len(report) != SNP_REPORT_LENGTH:
        raise SystemExit(
            f"SNP raw attestation report must be {SNP_REPORT_LENGTH} bytes, got {len(report)}"
        )
    if isinstance(snp, dict):
        if snp.get("raw_report_len", len(report)) != len(report):
            raise SystemExit("SNP raw_report_len does not match raw_report")
        served_hash = snp.get("raw_report_sha256")
        if served_hash is not None and served_hash != hashlib.sha256(report).hexdigest():
            raise SystemExit("SNP raw_report_sha256 does not match raw_report")
    return report


class AuthenticatedSnpReport:
    """Proof-carrying return value of successful AMD cryptographic verification."""

    _TOKEN = object()
    __slots__ = ("raw", "chip_id", "sha256", "_token")

    def __init__(self, raw: bytes, chip_id: str, sha256: str, *, _token=None):
        if _token is not self._TOKEN:
            raise TypeError("AuthenticatedSnpReport comes only from AMD verification")
        self.raw = raw
        self.chip_id = chip_id
        self.sha256 = sha256
        self._token = _token


def _snp_cert_chain(snp: dict) -> dict:
    from cryptography import x509

    chain = snp.get("cert_chain")
    if not isinstance(chain, list) or not chain:
        raise SystemExit("AMD SNP certificate chain is required")
    certificates = {}
    for entry in chain:
        if isinstance(entry, str):
            der = entry.encode()
            cert = x509.load_pem_x509_certificate(der)
            # Legacy leaf-to-root order is accepted only when exactly three
            # unlabelled PEM entries are supplied.
            if len(chain) != 3:
                raise SystemExit("AMD SNP legacy certificate chain must have three PEM entries")
            cert_type = ("VCEK", "ASK", "ARK")[chain.index(entry)]
        elif isinstance(entry, dict):
            cert_type = str(entry.get("cert_type") or "").upper()
            data = entry.get("data")
            if not isinstance(data, list) or any(
                isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 255
                for value in data
            ):
                raise SystemExit("AMD SNP certificate data is malformed")
            der = bytes(data)
            if not der:
                raise SystemExit("AMD SNP certificate is empty")
            cert = x509.load_der_x509_certificate(der)
        else:
            raise SystemExit("AMD SNP certificate chain entry is malformed")
        if cert_type not in {"VCEK", "ASK", "ARK"} or cert_type in certificates:
            raise SystemExit("AMD SNP certificate chain must contain unique VCEK/ASK/ARK entries")
        certificates[cert_type] = (cert, der)
    if set(certificates) != {"VCEK", "ASK", "ARK"}:
        raise SystemExit("AMD SNP certificate chain is incomplete")
    return certificates


def _verify_certificate_signature(child, issuer) -> None:
    from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

    algorithm = child.signature_hash_algorithm
    if algorithm is None or algorithm.name != "sha384":
        raise SystemExit("AMD certificate chain must use SHA-384")
    public_key = issuer.public_key()
    if isinstance(public_key, rsa.RSAPublicKey):
        pss = padding.PSS(
            mgf=padding.MGF1(algorithm),
            salt_length=algorithm.digest_size,
        )
        public_key.verify(child.signature, child.tbs_certificate_bytes, pss, algorithm)
    elif isinstance(public_key, ec.EllipticCurvePublicKey):
        public_key.verify(
            child.signature,
            child.tbs_certificate_bytes,
            ec.ECDSA(algorithm),
        )
    else:
        raise SystemExit("AMD certificate chain has an unsupported issuer key")


def verify_snp_report_authenticity(envelope: dict) -> AuthenticatedSnpReport:
    """Pin AMD's ARK, verify ARK->ASK->VCEK, then verify the raw report.

    The returned object is the only accepted source for authenticated CHIP_ID
    capture. A decoded 1184-byte string, structured JSON labels, or custody
    metadata cannot be substituted for successful cryptographic verification.
    """
    try:
        raw = _snp_raw_report(envelope)
        if int.from_bytes(raw[:4], "little") not in {3, 4, 5}:
            raise SystemExit("unsupported AMD SNP report version")
        snp = (envelope.get("evidence") or {}).get("snp") or {}
        certificates = _snp_cert_chain(snp)
        ark_der = certificates["ARK"][1]
        if hashlib.sha256(ark_der).hexdigest() not in AMD_ARK_SHA256:
            raise SystemExit("AMD ARK is not a pinned Milan/Genoa/Turin root")
        _verify_certificate_signature(certificates["ARK"][0], certificates["ARK"][0])
        _verify_certificate_signature(certificates["ASK"][0], certificates["ARK"][0])
        _verify_certificate_signature(certificates["VCEK"][0], certificates["ASK"][0])

        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec, utils

        r_start = SNP_SIGNED_BODY_LENGTH
        r = int.from_bytes(raw[r_start:r_start + 72], "little")
        s = int.from_bytes(raw[r_start + 72:r_start + 144], "little")
        signature = utils.encode_dss_signature(r, s)
        certificates["VCEK"][0].public_key().verify(
            signature,
            raw[:SNP_SIGNED_BODY_LENGTH],
            ec.ECDSA(hashes.SHA384()),
        )
    except SystemExit:
        raise
    except Exception as exc:
        raise SystemExit(f"AMD SNP signature or certificate-chain verification failed: {exc}") from exc

    end = SNP_CHIP_ID_OFFSET + SNP_CHIP_ID_SIZE
    return AuthenticatedSnpReport(
        raw,
        raw[SNP_CHIP_ID_OFFSET:end].hex(),
        hashlib.sha256(raw).hexdigest(),
        _token=AuthenticatedSnpReport._TOKEN,
    )


def extract_snp_report_identity(envelope: dict) -> tuple[bytes, str]:
    """Authenticate first, then return raw report bytes and its CHIP_ID."""
    verified = verify_snp_report_authenticity(envelope)
    return verified.raw, verified.chip_id


def jcs(obj) -> bytes:
    """RFC 8785 (JCS) bytes for a JSON object -- the exact serialization the
    published records sign over. Sorted keys, no whitespace, UTF-8."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _normalize_nonce(value: object) -> str:
    nonce = str(value or "").strip().lower()
    if len(nonce) != 64 or any(c not in "0123456789abcdef" for c in nonce):
        raise SystemExit("v2 nonce must be 64 hexadecimal characters")
    return nonce


def _framed_v2(parts: tuple[bytes, bytes, bytes]) -> bytes:
    return b"".join(len(part).to_bytes(8, "big") + part for part in parts)


def _verify_v2_report_data_binding(envelope: dict, stmt: str) -> None:
    """Re-derive the exact v2 SHA-384 binding and cross-check raw evidence."""
    bindings = envelope.get("bindings") or {}
    if bindings.get("version") != "kubetee.attestation.v2":
        raise SystemExit("v2 envelope lacks bindings.version kubetee.attestation.v2")
    try:
        fields = json.loads(stmt)
    except (TypeError, json.JSONDecodeError) as exc:
        raise SystemExit("v2 report_data_statement is not JSON") from exc
    expected_fields = {"context", "keyset_digest", "nonce", "pkix_pubkey_b64url", "purpose"}
    if not isinstance(fields, dict) or set(fields) != expected_fields:
        raise SystemExit("v2 report_data_statement has an invalid field set")
    if fields["purpose"] != "kubetee.attestation.v2":
        raise SystemExit("v2 report_data_statement purpose mismatch")
    nonce = _normalize_nonce(envelope.get("nonce"))
    if _normalize_nonce(fields["nonce"]) != nonce:
        raise SystemExit("v2 statement nonce does not match envelope nonce")
    computed_keyset_digest = "sha256:" + hashlib.sha256(jcs(envelope.get("keyset"))).hexdigest()
    if fields["keyset_digest"] != computed_keyset_digest or bindings.get(
        "keyset_digest"
    ) != computed_keyset_digest:
        raise SystemExit("v2 keyset_digest does not match the served keyset")
    canonical = jcs({
        "context": fields["context"],
        "keyset_digest": computed_keyset_digest,
        "nonce": nonce,
        "pkix_pubkey_b64url": fields["pkix_pubkey_b64url"],
        "purpose": "kubetee.attestation.v2",
    }).decode()
    if canonical != stmt:
        raise SystemExit("v2 report_data_statement is not the canonical binding statement")
    if not isinstance(fields["context"], str) or not fields["context"]:
        raise SystemExit("v2 binding context must be nonempty")
    pkix = _strict_b64d(fields["pkix_pubkey_b64url"], "v2 pkix_pubkey_b64url")
    if not pkix:
        raise SystemExit("v2 pkix public key is empty")
    expected = hashlib.sha384(
        V2_REPORT_DATA_TAG
        + _framed_v2((pkix, bytes.fromhex(nonce), fields["context"].encode()))
    ).digest() + bytes(16)

    raw = _snp_raw_report(envelope)
    report_data = raw[SNP_REPORT_DATA_OFFSET:SNP_REPORT_DATA_OFFSET + 64]
    if report_data != expected:
        raise SystemExit("v2 report_data does not match SHA-384 framed key/nonce/context binding")
    evidence = envelope.get("evidence") or {}
    mirrored = evidence.get("quote_report_data") or evidence.get("report_data")
    if mirrored is not None and _strict_b64d(mirrored, "SNP quote_report_data") != report_data:
        raise SystemExit("SNP quote_report_data does not match the raw report")


def verify_report_data_binding(envelope: dict) -> None:
    """Verify v1 SHA-256 statements or the live v2 SHA-384 raw-report binding."""
    stmt = (envelope.get("report_data_statement")
            or (envelope.get("bindings") or {}).get("report_data_statement"))
    if not isinstance(stmt, str) or not stmt:
        raise SystemExit("no report_data_statement in envelope -- refusing")
    version = (envelope.get("report_data_input")
               or envelope.get("spec_version")
               or (envelope.get("bindings") or {}).get("version")
               or "kubetee.attestation.v1")
    if version == "kubetee.attestation.v2":
        _verify_v2_report_data_binding(envelope, stmt)
        return
    if version != "kubetee.attestation.v1":
        raise SystemExit(f"unsupported report_data binding version: {version}")
    rd_b64 = (envelope.get("report_data") or ""
              or (envelope.get("evidence") or {}).get("quote_report_data") or ""
              or (envelope.get("evidence") or {}).get("report_data") or "")
    if not rd_b64:
        raise SystemExit("no report_data in envelope -- refusing")
    rd = _b64d(rd_b64)
    expected = hashlib.sha256(stmt.encode()).digest() + bytes(32)
    if rd != expected:
        raise SystemExit("report_data does not bind sha256(statement)||0^32 -- refusing")


def build_tdx_record(envelope: dict, meta: dict, *, not_before: str) -> dict:
    """Assemble the client-facing TDX measurement record
    (`kubetee.tee-measurements/1`, the gold shape): exactly
    schema/version/status/not_before/key_id/measurements/initdata/guest/signature.
    `initdata` + `guest` describe the Kata LAUNCH CONFIG (which is what determines
    the registers) -- so they are shared across nodes and lineages and MUST match
    every image that launches this class. `measurements` are read from the live
    quote (image/node-agnostic). The image digest that minted this published
    instance belongs in `guest.images` / caller-supplied `provenance`."""
    regs = extract_tdx_registers(envelope["quote"])
    measurements = {
        "mrtd": "hex:" + regs["mrtd"],
        "rtmr0": "hex:" + regs["rtmr0"],
        "rtmr1": "hex:" + regs["rtmr1"],
        "rtmr2": "hex:" + regs["rtmr2"],
        "rtmr3": "hex:" + regs["rtmr3"],
        "mrconfigid": "hex:" + regs["mrconfigid"],
    }
    record = {
        "schema": "kubetee.tee-measurements/1",
        "version": 1,
        "status": "active",
        "not_before": not_before,
        "key_id": KEY_ID,
        "measurements": measurements,
        "initdata": meta["initdata"],
        "guest": meta["guest"],
    }
    # Optional provenance when the caller supplies it (kept out of the 9-key shape).
    if "provenance" in meta:
        record["provenance"] = meta["provenance"]
    return record


def _validate_snp_identity_contract(
    attestation: dict,
    verified_snp: AuthenticatedSnpReport,
) -> None:
    identity = attestation.get("machine_identity")
    if not isinstance(identity, dict) or set(identity) != {
        "schema", "policy", "active", "revoked", "capture"
    }:
        raise SystemExit("SNP machine identity has an invalid typed shape")
    if identity["schema"] != "kubetee.snp-instance-identities/1":
        raise SystemExit("SNP machine identity schema mismatch")
    if identity["policy"] != "required":
        raise SystemExit("SNP machine identity policy must be required")
    custody = attestation.get("machine_custody")
    if not isinstance(custody, dict) or set(custody) != {"custodian", "inventory_ref"}:
        raise SystemExit("SNP machine custody is required as a separate provenance object")
    if any(not isinstance(custody[field], str) or not custody[field].strip()
           for field in ("custodian", "inventory_ref")):
        raise SystemExit("SNP machine custody fields must be nonempty")

    def validate_entries(entries: object, *, revoked: bool) -> None:
        if not isinstance(entries, list) or (not revoked and not entries):
            raise SystemExit("SNP machine identity requires a nonempty active list")
        required = {"type", "chip_id"} | ({"revoked_at", "reason"} if revoked else set())
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != required:
                raise SystemExit("SNP machine identity entry has an invalid typed shape")
            chip_id = entry["chip_id"]
            if entry["type"] != "amd-sev-snp-chip-id":
                raise SystemExit("SNP machine identity entry type must be amd-sev-snp-chip-id")
            if (not isinstance(chip_id, str) or len(chip_id) != 128
                    or any(character not in "0123456789abcdef" for character in chip_id)):
                raise SystemExit("SNP machine identity chip_id must be 64-byte lowercase hex")
            if revoked and any(
                not isinstance(entry[field], str) or not entry[field].strip()
                for field in ("revoked_at", "reason")
            ):
                raise SystemExit("SNP revoked_at and reason metadata must be nonempty")
            if revoked and chip_id == verified_snp.chip_id:
                raise SystemExit("authenticated CHIP_ID cannot be active and revoked at once")

    validate_entries(identity["active"], revoked=False)
    validate_entries(identity["revoked"], revoked=True)
    capture = identity["capture"]
    if not isinstance(capture, dict) or set(capture) != {
        "captured_at", "source", "report_sha256"
    }:
        raise SystemExit("SNP identity capture metadata has an invalid shape")
    if not isinstance(capture["captured_at"], str) or not capture["captured_at"].strip():
        raise SystemExit("SNP machine identity requires capture.captured_at")


def build_snp_record(
    meta: dict,
    envelope: dict | None = None,
    verified_snp: AuthenticatedSnpReport | None = None,
) -> dict:
    """Assemble the SNP gateway record (`kubetee.tee-measurements/2`), the richer
    shape backing the gateway's `GET /v1/attestation` reference. The SNP launch
    measurement is node/image-agnostic (sev-snp-measure over the launch inputs).

    When machine identity is requested, its active CHIP_ID and report digest
    come solely from the captured report. Metadata may describe revocation and
    custody, but can never supply the active instance identity.
    """
    record = {
        "schema": "kubetee.tee-measurements/2",
        "version": 1,
        "status": "active",
    }
    for key in ("role", "tee", "runtime_class", "not_before", "key_id", "key_url",
                "subject", "provenance", "snp", "attestation"):
        if key in meta:
            record[key] = copy.deepcopy(meta[key])
    record.setdefault("key_id", KEY_ID)
    report_data = (record.get("snp") or {}).get("report_data") or {}
    if report_data.get("schema") == "kubetee.attestation.v2":
        # New records always use the normative NIST SHA-384 spelling; the old
        # sha3_384 label remains only for validation of existing signed bytes.
        report_data["algorithm"] = V2_REPORT_DATA_ALGORITHM
    identity = (record.get("attestation") or {}).get("machine_identity")
    if identity is not None:
        if envelope is None or not isinstance(verified_snp, AuthenticatedSnpReport):
            raise SystemExit(
                "SNP machine identity requires a successfully AMD-verified raw attestation report"
            )
        _validate_snp_identity_contract(record["attestation"], verified_snp)
        capture = identity["capture"]
        identity["active"] = [{
            "type": "amd-sev-snp-chip-id",
            "chip_id": verified_snp.chip_id,
        }]
        identity["capture"] = {
            "captured_at": capture["captured_at"],
            "source": "authenticated-snp-attestation-report",
            "report_sha256": "sha256:" + verified_snp.sha256,
        }
    return record


def build_record(
    envelope: dict,
    meta: dict,
    *,
    tee: str,
    not_before: str,
    verified_snp: AuthenticatedSnpReport | None = None,
) -> dict:
    """Dispatch on TEE type; SNP identity capture accepts verified reports only."""
    if tee == "tdx":
        return build_tdx_record(envelope, meta, not_before=not_before)
    return build_snp_record(meta, envelope, verified_snp)


def sign_record(record: dict, key_pem: bytes) -> dict:
    """Attach `signature` = Ed25519(RFC8785 of record WITHOUT the signature member)."""
    unsigned = {k: v for k, v in record.items() if k != "signature"}
    message = jcs(unsigned)
    sig = _ed25519_sign(message, key_pem)
    record["signature"] = {
        "alg": "ed25519",
        "key_id": KEY_ID,
        "canonicalization": "RFC8785-without-signature-member",
        "sig": _b64e(sig),
    }
    return record


def _ed25519_sign(message: bytes, key_pem: bytes) -> bytes:
    """Sign with the Ed25519 key. Uses `cryptography` (in the GH ubuntu runner /
    cbor2 venv); the private half is passed only via env/PEM bytes, never argv."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
    )
    from cryptography.hazmat.primitives.serialization import (
        load_pem_private_key,
    )

    key = load_pem_private_key(key_pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("signing key is not Ed25519")
    return key.sign(message)


# --- CoRIM (RVPS) twin ---------------------------------------------------------
def build_corim(vendor: str, model: str, regs: dict[str, str],
                corim_id: str, tag_id: str) -> bytes:
    """The CoRIM twin for RVPS ingestion. URIs are namespaced
    `kubetee/<model>/<register>/digests` and therefore inert to the stock
    `default_cpu` policy (which queries bare mr_td/rtmr_1/...). One compound
    reference-triple: all registers must match together (RATS compound RV)."""
    order = [("mr_td", regs["mrtd"]), ("rtmr_0", regs["rtmr0"]),
             ("rtmr_1", regs["rtmr1"]), ("rtmr_2", regs["rtmr2"]),
             ("rtmr_3", regs["rtmr3"]), ("mr_config_id", regs["mrconfigid"])]
    claims = []
    for mkey, hexval in order:
        digest = bytes.fromhex(hexval)
        if len(digest) != 48:
            raise SystemExit(f"{mkey}: expected 48-byte SHA-384, got {len(digest)}")
        claims.append({0: mkey, 1: {2: [[SHA384_ALG, digest]]}})
    environment = {0: {1: vendor, 2: model}}
    triples = {0: [[environment, claims]]}
    comid_map = {1: {0: tag_id, 1: 1}, 4: triples}
    comid = CBORTag(506, cbor2.dumps(comid_map, canonical=True))
    corim = CBORTag(501, {0: corim_id, 1: [comid]})
    return cbor2.dumps(corim, canonical=True)


CORIM_MANIFEST_NAME = "tee-reference-values-publication.json"
CORIM_PUBLICATION_SCHEMA = "kubetee.tee-reference-values-publication/1"
REGISTRY_SIGNING_KEY_B64URL = "FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc"
REGISTRY_TRANSITION_TAG = b"kubetee.registry.transition/1"
CORIM_ARTIFACT_NAMES = {
    "cbor": "tee-reference-values.cbor",
    "signature": "tee-reference-values.cbor.sig",
    "sha256": "tee-reference-values.cbor.sha256",
    "human": "tee-reference-values.json",
}


def _hex32(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(
        character in "0123456789abcdef" for character in value
    )


def _publication_fields(publication: object) -> dict:
    if not isinstance(publication, dict) or set(publication) != {
        "registry_version", "registry_transition_hash"
    }:
        raise SystemExit("registry publication binding requires both version and transition_hash")
    version = publication["registry_version"]
    transition = publication["registry_transition_hash"]
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise SystemExit("registry publication version must be a positive integer")
    if not _hex32(transition):
        raise SystemExit("registry transition_hash must be 64 lowercase hex characters")
    return {
        "registry_version": version,
        "registry_transition_hash": transition,
    }


def verify_registry_publication(
    registry: dict | None,
    *,
    verification_key: bytes | None = None,
) -> dict:
    """Verify the registry signature and internal chain before metadata binding.

    `verification_key` is an explicitly injected raw Ed25519 public key (tests);
    artifact metadata is never used to select a verification key. With no
    injection the pinned registry publication key is used.
    """
    if not isinstance(registry, dict):
        raise SystemExit("signed registry is required for CoRIM publication")
    version = registry.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise SystemExit("registry version is required")
    chain = registry.get("chain")
    if not isinstance(chain, dict):
        raise SystemExit("registry chain is required")
    publication = _publication_fields({
        "registry_version": version,
        "registry_transition_hash": chain.get("transition_hash"),
    })
    signature = registry.get("signature")
    if not isinstance(signature, dict) or signature.get("alg", "").lower() != "ed25519":
        raise SystemExit("registry Ed25519 signature is required")
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        if verification_key is None:
            verification_key = _strict_b64d(
                REGISTRY_SIGNING_KEY_B64URL, "registry public key"
            )
        public_key = Ed25519PublicKey.from_public_bytes(verification_key)
        public_key.verify(
            _strict_b64d(signature.get("sig"), "registry signature"),
            jcs({key: value for key, value in registry.items() if key != "signature"}),
        )
    except SystemExit:
        raise
    except Exception as exc:
        raise SystemExit(f"registry signature does not verify: {exc}") from exc

    if chain.get("algorithm") != "sha256":
        raise SystemExit("registry chain algorithm must be sha256")
    content_hash = chain.get("content_hash")
    previous_transition = chain.get("previous_transition_hash")
    if not _hex32(content_hash) or not _hex32(previous_transition):
        raise SystemExit("registry chain content/previous hashes are malformed")
    computed_content = hashlib.sha256(jcs({
        key: value for key, value in registry.items() if key not in {"signature", "chain"}
    })).hexdigest()
    if content_hash != computed_content:
        raise SystemExit("registry chain content_hash mismatch")
    content_hash_bytes = str(content_hash).encode()
    previous_transition_bytes = str(previous_transition).encode()
    preimage = (REGISTRY_TRANSITION_TAG
                + len(content_hash_bytes).to_bytes(8, "big") + content_hash_bytes
                + len(previous_transition_bytes).to_bytes(8, "big")
                + previous_transition_bytes)
    computed_transition = hashlib.sha256(preimage).hexdigest()
    if publication["registry_transition_hash"] != computed_transition:
        raise SystemExit("registry chain transition_hash mismatch")
    previous_version = chain.get("previous_version")
    if previous_version is not None and previous_version != version - 1:
        raise SystemExit("registry chain previous_version mismatch")
    if version == 1 and previous_transition != "00" * 32:
        raise SystemExit("registry genesis chain must start at zero")
    return publication


def _framed(part: bytes) -> bytes:
    return len(part).to_bytes(8, "big") + part


def _corim_generation(
    publication: dict,
    corim: bytes,
    signature: bytes,
    registry_bytes: bytes | None = None,
) -> str:
    """Generation id for one CoRIM publication.

    With `registry_bytes` the generation ALSO binds the exact served registry
    bytes, so the CoRIM artifacts cannot be replayed against a different
    registry revision without detection (audit fix: CoRIM bytes must be bound
    to one registry revision)."""
    version = publication["registry_version"].to_bytes(8, "big")
    transition = bytes.fromhex(publication["registry_transition_hash"])
    preimage = (
        CORIM_PUBLICATION_SCHEMA.encode() + version + transition + corim + signature
    )
    if registry_bytes is not None:
        preimage += _framed(b"registry") + _framed(registry_bytes)
    return "sha256:" + hashlib.sha256(preimage).hexdigest()


def _verify_corim_signature(
    corim: bytes,
    signature: bytes,
    verification_key: bytes | None,
) -> None:
    """Verify raw CBOR with the pinned key, or an explicitly injected test key."""
    if verification_key is None:
        verification_key = _strict_b64d(
            REGISTRY_SIGNING_KEY_B64URL,
            "CoRIM publication verification key",
        )
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        public_key = Ed25519PublicKey.from_public_bytes(verification_key)
        public_key.verify(signature, corim)
    except Exception as exc:
        raise SystemExit(f"CoRIM detached Ed25519 signature verification failed: {exc}") from exc


REGISTRY_ARTIFACT_NAME = "tee-measurements-registry.json"


def read_corim_publication(
    out_dir: Path,
    *,
    verification_key: bytes | None = None,
    registry_verification_key: bytes | None = None,
) -> dict:
    """Resolve and authenticate one manifest-consistent generation.

    The four historical filenames are non-atomic compatibility projections.
    This reader makes the atomically replaced publication manifest authoritative,
    verifies the detached Ed25519 signature over the raw CBOR with the pinned
    publication key, and rejects stale sidecars, mixed generations, and pointer
    mismatches. Test callers may inject a public key explicitly; artifact
    metadata is never used to select a verification key.

    When the manifest carries a `registry` artifact, the EXACT registry bytes
    are read back, their signature and chain verified with
    `registry_verification_key`, and their revision/transition must match the
    manifest binding -- the CoRIM generation is bound to those bytes.
    """
    out_dir = Path(out_dir)
    try:
        manifest = json.loads((out_dir / CORIM_MANIFEST_NAME).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"CoRIM authoritative publication manifest is unusable: {exc}") from exc
    if manifest.get("schema") != CORIM_PUBLICATION_SCHEMA:
        raise SystemExit("CoRIM publication manifest schema mismatch")
    publication = _publication_fields(manifest.get("publication"))
    artifacts = manifest.get("artifacts")
    optional = {"registry", "record"}
    if (not isinstance(artifacts, dict)
            or not set(CORIM_ARTIFACT_NAMES) <= set(artifacts)
            or not set(artifacts) <= set(CORIM_ARTIFACT_NAMES) | optional):
        raise SystemExit("CoRIM publication manifest artifact set is incomplete")
    resolved = {}
    for logical, expected in artifacts.items():
        expected_name = CORIM_ARTIFACT_NAMES.get(logical)
        if expected_name is None and logical == "registry":
            expected_name = REGISTRY_ARTIFACT_NAME
        if not isinstance(expected, dict) or set(expected) != {"name", "sha256", "bytes"}:
            raise SystemExit(f"CoRIM manifest {logical} pointer is malformed")
        if expected_name is not None:
            if expected["name"] != expected_name:
                raise SystemExit(f"CoRIM manifest {logical} name mismatch")
        elif (not isinstance(expected["name"], str)
              or not expected["name"]
              or Path(expected["name"]).name != expected["name"]):
            raise SystemExit(f"CoRIM manifest {logical} name mismatch")
        if isinstance(expected["bytes"], bool) or not isinstance(expected["bytes"], int):
            raise SystemExit(f"CoRIM manifest {logical} length is malformed")
        if not _hex32(expected["sha256"]):
            raise SystemExit(f"CoRIM manifest {logical} digest is malformed")
        data = (out_dir / expected["name"]).read_bytes()
        if len(data) != expected["bytes"] or hashlib.sha256(data).hexdigest() != expected["sha256"]:
            raise SystemExit(f"CoRIM generation {logical} digest/length mismatch")
        resolved[logical] = data
    if len(resolved["signature"]) != 64:
        raise SystemExit("CoRIM detached signature must be 64 bytes")
    _verify_corim_signature(
        resolved["cbor"],
        resolved["signature"],
        verification_key,
    )
    expected_sha = (hashlib.sha256(resolved["cbor"]).hexdigest()
                    + "  tee-reference-values.cbor\n").encode()
    if resolved["sha256"] != expected_sha:
        raise SystemExit("CoRIM stale sidecar digest mismatch")
    human = json.loads(resolved["human"])
    if human.get("publication") != publication or manifest["publication"] != publication:
        raise SystemExit("CoRIM registry binding mismatch between pointer and human twin")
    registry_bytes = resolved.get("registry")
    if registry_bytes is not None:
        try:
            registry = json.loads(registry_bytes)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SystemExit("CoRIM registry artifact is not valid JSON") from exc
        registry_publication = verify_registry_publication(
            registry, verification_key=registry_verification_key
        )
        if registry_publication != publication:
            raise SystemExit(
                "CoRIM registry revision/transition_hash mismatch between the "
                "manifest binding and the served registry"
            )
    if resolved.get("record") is not None:
        try:
            record = json.loads(resolved["record"])
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SystemExit("CoRIM record artifact is not valid JSON") from exc
        if not isinstance(record, dict):
            raise SystemExit("CoRIM record artifact is not a JSON object")
    expected_generation = _corim_generation(
        publication, resolved["cbor"], resolved["signature"], registry_bytes
    )
    if manifest.get("generation") != expected_generation:
        raise SystemExit("CoRIM publication generation mismatch")
    corim_meta = human.get("corim") or {}
    signature_meta = corim_meta.get("signature") or {}
    if (corim_meta.get("sha256") != hashlib.sha256(resolved["cbor"]).hexdigest()
            or corim_meta.get("bytes") != len(resolved["cbor"])
            or signature_meta.get("alg") != "ed25519"
            or signature_meta.get("sig") != base64.b64encode(resolved["signature"]).decode()):
        raise SystemExit("CoRIM human twin describes a different generation")
    return {
        "corim": resolved["cbor"],
        "signature": resolved["signature"],
        "human": human,
        "manifest": manifest,
        "registry": registry_bytes,
        "record": resolved.get("record"),
    }


def write_corim_publication(
    out_dir: Path,
    corim: bytes,
    signature: bytes,
    *,
    registry: dict | None = None,
    registry_bytes: bytes | None = None,
    verification_key: bytes | None = None,
    registry_verification_key: bytes | None = None,
    record_name: str | None = None,
    record_bytes: bytes | None = None,
) -> dict:
    """Stage and verify all projections, then atomically publish one manifest.

    This is all-or-rollback, NOT multi-file atomic visibility. Readers requiring
    one generation MUST use `read_corim_publication`; historical loose files are
    compatibility projections only. Every replaced file is restored on failure.

    `registry_bytes` are the EXACT served registry bytes: when given they are
    staged as `tee-measurements-registry.json`, included in the manifest
    artifacts, and bound into the generation id so one CoRIM generation cannot
    be replayed against a different registry revision. `record_bytes` (with
    `record_name`) stages the client-facing record the same way.
    """
    if len(signature) != 64:
        raise ValueError("CoRIM detached Ed25519 signature must be exactly 64 bytes")
    publication = verify_registry_publication(
        registry, verification_key=registry_verification_key
    )
    if registry_bytes is not None:
        if not isinstance(registry_bytes, (bytes, bytearray)):
            raise SystemExit("registry bytes must be the exact served bytes")
        registry_bytes = bytes(registry_bytes)
        try:
            if json.loads(registry_bytes) != registry:
                raise SystemExit(
                    "registry bytes do not match the verified registry document"
                )
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SystemExit("registry bytes do not match the verified registry document") from exc
    if record_bytes is not None:
        name = record_name if isinstance(record_name, str) else ""
        if not name or Path(name).name != name:
            raise SystemExit("record artifact requires a plain file name")
        record_name = name
        try:
            if not isinstance(json.loads(record_bytes), dict):
                raise SystemExit("record artifact must be a JSON object")
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SystemExit("record artifact must be a JSON object") from exc
    elif record_name is not None and record_name != "":
        pass  # a name without bytes is simply not staged
    out_dir = Path(out_dir)
    cbor_path = out_dir / CORIM_ARTIFACT_NAMES["cbor"]
    sig_path = out_dir / CORIM_ARTIFACT_NAMES["signature"]
    sha_path = out_dir / CORIM_ARTIFACT_NAMES["sha256"]
    human_path = out_dir / CORIM_ARTIFACT_NAMES["human"]
    manifest_path = out_dir / CORIM_MANIFEST_NAME
    sha256 = hashlib.sha256(corim).hexdigest()

    if human_path.exists():
        human = json.loads(human_path.read_text())
        if "publication" in human:
            previous = _publication_fields(human["publication"])
            if publication["registry_version"] < previous["registry_version"]:
                raise SystemExit("stale registry rollback refused for CoRIM publication")
            if (publication["registry_version"] == previous["registry_version"]
                    and publication["registry_transition_hash"]
                    != previous["registry_transition_hash"]):
                raise SystemExit("conflicting registry binding for one CoRIM revision")
    else:
        human = {
            "schema": "kubetee.tee-reference-values/1",
            "version": 1,
            "status": "active",
            "key_id": KEY_ID,
        }
    corim_meta = human.setdefault("corim", {})
    corim_meta.update({
        "sha256": sha256,
        "bytes": len(corim),
        "signature": {
            "alg": "ed25519",
            "key_id": KEY_ID,
            "sig": base64.b64encode(signature).decode(),
        },
    })
    human["publication"] = publication
    human_bytes = (json.dumps(human, indent=2) + "\n").encode()
    sha_bytes = (sha256 + "  tee-reference-values.cbor\n").encode()
    projection_payloads = {
        cbor_path: corim,
        sig_path: signature,
        sha_path: sha_bytes,
        human_path: human_bytes,
    }
    artifact_data = {
        "cbor": corim,
        "signature": signature,
        "sha256": sha_bytes,
        "human": human_bytes,
    }
    artifact_names = dict(CORIM_ARTIFACT_NAMES)
    if registry_bytes is not None:
        artifact_names["registry"] = REGISTRY_ARTIFACT_NAME
        artifact_data["registry"] = registry_bytes
        projection_payloads[out_dir / REGISTRY_ARTIFACT_NAME] = registry_bytes
    if record_bytes is not None:
        artifact_names["record"] = record_name
        artifact_data["record"] = record_bytes
        projection_payloads[out_dir / record_name] = record_bytes
    if len(set(artifact_names.values())) != len(artifact_names):
        raise SystemExit("CoRIM artifact file names collide -- refusing to publish")
    manifest = {
        "schema": CORIM_PUBLICATION_SCHEMA,
        "generation": _corim_generation(publication, corim, signature, registry_bytes),
        "publication": publication,
        "artifacts": {
            logical: {
                "name": artifact_names[logical],
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
            }
            for logical, data in artifact_data.items()
        },
        "compatibility_note": (
            "The four projected filenames are not atomically visible as a set. "
            "Consumers resolve and verify this manifest as the authoritative generation pointer."
        ),
    }
    payloads = {
        **projection_payloads,
        manifest_path: (json.dumps(manifest, indent=2) + "\n").encode(),
    }
    previous = {path: path.read_bytes() if path.exists() else None for path in payloads}
    staged: dict[Path, Path] = {}
    replaced: list[Path] = []
    try:
        for target, data in payloads.items():
            fd, name = tempfile.mkstemp(prefix=f".{target.name}.", dir=out_dir)
            temporary = Path(name)
            staged[target] = temporary
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        try:
            for target, temporary in staged.items():
                os.replace(temporary, target)
                replaced.append(target)
            read_corim_publication(
                out_dir,
                verification_key=verification_key,
                registry_verification_key=registry_verification_key,
            )
        except BaseException:
            for target in reversed(replaced):
                old = previous[target]
                if old is None:
                    target.unlink(missing_ok=True)
                    continue
                fd, name = tempfile.mkstemp(prefix=f".{target.name}.rollback.", dir=out_dir)
                rollback = Path(name)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(old)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(rollback, target)
            raise
    finally:
        for temporary in staged.values():
            temporary.unlink(missing_ok=True)
    return human


# --- multi-record reference-values SET ---------------------------------------
# One deterministic CoRIM + detached signature + sidecars per ACTIVE registry
# record, atomically published and bound to one exact registry revision.
#
# WHY unique per-record target environments (encoded explicitly in the CoMID
# class map, `model#<record-id>`): Trustee v0.23.0's RVPS CoRIM extractor
# derives every reference-value URI from class.vendor / class.model / mkey
# (/ mval name / serial) and the RVPS OVERWRITES reference values by name.
# Two active records sharing (vendor, model, mkey) -- e.g. two per-node
# captures of one model whose RTMR0 legitimately differs, or the previous and
# current generation both active through a rollout -- would silently clobber
# each other, and worse: union-digests at one shared URI would let a guest mix
# register values FROM TWO RECORDS and pass a compound (all-six-registers-
# together) appraisal. CoMID group/instance maps cannot fix this because the
# extractor ignores them. So the record id is placed in the only fields that
# shape the URI (the class map), '#' is banned from ids and models so the
# `model#id` encoding is injective, and a fail-closed duplicate-environment
# gate refuses any residual collision instead of letting RVPS overwrite.
SET_MANIFEST_NAME = "tee-reference-values-set.json"
SET_SCHEMA = "kubetee.tee-reference-values-set/1"
SET_GENERATION_TAG = b"kubetee.tee-reference-values-set/1"
SET_RECORD_PREFIX = "tee-reference-values-"
SET_RECORD_ID_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
)
# Registry measurement key -> CoRIM mkey, in fixed (deterministic) order.
TDX_REGISTER_MAP = (
    ("mr_td", "mrtd"),
    ("rtmr_0", "rtmr0"),
    ("rtmr_1", "rtmr1"),
    ("rtmr_2", "rtmr2"),
    ("rtmr_3", "rtmr3"),
    ("mr_config_id", "mrconfigid"),
)


def _require_record_id(record: dict) -> str:
    rid = record.get("id")
    if not isinstance(rid, str) or not rid or any(
        character not in SET_RECORD_ID_CHARS for character in rid
    ):
        raise SystemExit(
            f"record id {rid!r} must be a nonempty [A-Za-z0-9._-] string -- ids "
            "enter RVPS URIs and artifact file names (fail closed)"
        )
    return rid


def record_target_environment(record: dict, *, vendor: str = "kubetee") -> dict:
    """The EXPLICIT record-scoped CoMID target environment for one record.

    `model` in the class map is `{record.model}#{record.id}`: the record id is
    encoded into the environment because it is the only way to give each
    record its own RVPS URI namespace (see the note above). '#' is rejected in
    both model and id so the encoding cannot be spoofed into a collision.
    """
    rid = _require_record_id(record)
    model = record.get("model")
    if not isinstance(model, str) or not model or "#" in model:
        raise SystemExit(
            f"record {rid}: model must be a nonempty '#'-free string for an "
            "explicit record-scoped target environment"
        )
    return {0: {1: vendor, 2: f"{model}#{rid}"}}


def record_registers(record: dict) -> dict:
    """The six TDX launch registers as hex (fail closed on anything else)."""
    rid = _require_record_id(record)
    measurements = record.get("measurements")
    if not isinstance(measurements, dict):
        raise SystemExit(
            f"coverage: record {rid} has no measurements map -- no CoRIM reference values"
        )
    registers = {}
    for mkey, register in TDX_REGISTER_MAP:
        value = measurements.get(register)
        if (not isinstance(value, str) or not value.startswith("hex:")
                or len(value) != 4 + 96
                or any(character not in "0123456789abcdef" for character in value[4:])):
            raise SystemExit(
                f"coverage: record {rid} register {register} must be 'hex:' + "
                "96 lowercase hex chars (48-byte SHA-384)"
            )
        registers[mkey] = value[4:]
    known = {register for _, register in TDX_REGISTER_MAP}
    for key in measurements:
        if key not in known and not str(key).startswith("_"):
            raise SystemExit(
                f"record {rid}: unknown measurement key {key!r} -- fail closed"
            )
    return registers


def record_reference_uris(record: dict, *, vendor: str = "kubetee") -> list[str]:
    """RVPS URIs exactly as Trustee v0.23.0 derives them for this record."""
    scoped = record_target_environment(record, vendor=vendor)[0][2]
    return [f"{vendor}/{scoped}/{mkey}/digests" for mkey, _ in TDX_REGISTER_MAP]


def _record_corim_ids(record: dict) -> tuple[str, str]:
    rid = _require_record_id(record)
    return f"kubetee-tee-reference-values-{rid}", f"kubetee-{rid}-reference-values"


def build_record_corim(record: dict, *, vendor: str = "kubetee") -> bytes:
    """Deterministic canonical-CBOR CoRIM twin for one registry record.

    Pure function of the record content (no timestamps, no clock) so the same
    record always yields byte-identical CBOR -- and therefore a byte-identical
    Ed25519 detached signature. One compound reference-triple: all six
    registers must match together (RATS compound reference value).
    """
    registers = record_registers(record)
    environment = record_target_environment(record, vendor=vendor)
    corim_id, tag_id = _record_corim_ids(record)
    claims = []
    for mkey, _ in TDX_REGISTER_MAP:
        digest = bytes.fromhex(registers[mkey])
        claims.append({0: mkey, 1: {2: [[SHA384_ALG, digest]]}})
    triples = {0: [[environment, claims]]}
    comid_map = {1: {0: tag_id, 1: 1}, 4: triples}
    comid = CBORTag(506, cbor2.dumps(comid_map, canonical=True))
    corim = CBORTag(501, {0: corim_id, 1: [comid]})
    return cbor2.dumps(corim, canonical=True)


def build_reference_values_set(registry: dict, *, vendor: str = "kubetee") -> dict:
    """Derive one CoRIM entry per ACTIVE registry record (fail closed).

    Gates: every active record MUST yield valid TDX reference values
    (all-active coverage -- a record without them blocks the publication, it is
    never silently skipped), record ids and target environments MUST be unique
    (duplicate target environments would make RVPS overwrite by name), and
    unknown measurement keys are rejected. Active-ness is the signed `status`
    field: the registry build already applied hard-expiry at signing time, so
    re-deriving expiry here would use a clock the signature does not cover.
    """
    if not isinstance(registry, dict) or not isinstance(registry.get("records"), list):
        raise SystemExit("registry records are required for the reference-values set")
    entries: dict[str, dict] = {}
    seen_ids: set[str] = set()
    environment_seen: dict[str, str] = {}
    for record in registry["records"]:
        if not isinstance(record, dict):
            raise SystemExit("registry record must be a JSON object")
        rid = _require_record_id(record)
        active = record.get("status") == "active"
        if active:
            if record.get("tee") != "tdx":
                raise SystemExit(
                    f"coverage: active record {rid} has tee={record.get('tee')!r}; "
                    "CoRIM reference values cover TDX launch registers only"
                )
            environment = record_target_environment(record, vendor=vendor)
            scoped = environment[0][2]
            if scoped in environment_seen:
                raise SystemExit(
                    f"duplicate target environment {scoped!r} for records "
                    f"{environment_seen[scoped]!r} and {rid!r} -- Trustee "
                    "v0.23.0 RVPS derives URIs from vendor/model/mkey and "
                    "overwrites reference values by name"
                )
            environment_seen[scoped] = rid
        if rid in seen_ids:
            raise SystemExit(f"duplicate record id {rid!r} in registry")
        seen_ids.add(rid)
        if active:
            corim_id, tag_id = _record_corim_ids(record)
            entries[rid] = {
                "record": record,
                "corim": build_record_corim(record, vendor=vendor),
                "target_environment": record_target_environment(record, vendor=vendor),
                "uris": record_reference_uris(record, vendor=vendor),
                "corim_id": corim_id,
                "tag_id": tag_id,
            }
    return entries


def _set_record_generation(
    publication: dict,
    registry_bytes: bytes,
    record_id: str,
    corim: bytes,
    signature: bytes,
) -> str:
    """Bind one record's CoRIM artifacts to (record id, registry revision)."""
    digest = hashlib.sha256()
    digest.update(SET_GENERATION_TAG)
    digest.update(_framed(b"registry"))
    digest.update(_framed(registry_bytes))
    digest.update(publication["registry_version"].to_bytes(8, "big"))
    digest.update(bytes.fromhex(publication["registry_transition_hash"]))
    digest.update(_framed(record_id.encode()))
    digest.update(_framed(corim))
    digest.update(_framed(signature))
    return "sha256:" + digest.hexdigest()


def _set_generation(
    publication: dict,
    registry_bytes: bytes,
    items: list[tuple[str, bytes, bytes]],
) -> str:
    """Bind the whole artifact set to one exact registry revision."""
    digest = hashlib.sha256()
    digest.update(SET_GENERATION_TAG)
    digest.update(_framed(b"registry"))
    digest.update(_framed(registry_bytes))
    digest.update(publication["registry_version"].to_bytes(8, "big"))
    digest.update(bytes.fromhex(publication["registry_transition_hash"]))
    for record_id, corim, signature in sorted(items):
        digest.update(_framed(record_id.encode()))
        digest.update(_framed(corim))
        digest.update(_framed(signature))
    return "sha256:" + digest.hexdigest()


def _set_record_names(record_id: str) -> dict:
    base = f"{SET_RECORD_PREFIX}{record_id}"
    return {
        "cbor": base + ".cbor",
        "signature": base + ".cbor.sig",
        "sha256": base + ".cbor.sha256",
        "human": base + ".json",
    }


def _is_set_artifact_name(name: str) -> bool:
    """True only for artifacts OWNED by the multi-record set.

    The single-record publication manifest `tee-reference-values-publication.json`
    (written by the combined main() TDX flow into the SAME out-dir) shares the
    `tee-reference-values-` prefix and a `.json` suffix but is a legitimate
    SIBLING, not a set artifact/orphan: reconciliation must never delete it and
    the stray scan must never reject it.
    """
    if name == CORIM_MANIFEST_NAME:
        return False
    if not name.startswith(SET_RECORD_PREFIX):
        return False
    return name.endswith((".cbor", ".cbor.sig", ".cbor.sha256", ".json"))


def _record_reference_twin(
    record: dict,
    corim: bytes,
    signature: bytes,
    publication: dict,
    *,
    vendor: str = "kubetee",
) -> dict:
    rid = _require_record_id(record)
    registers = record_registers(record)
    corim_id, tag_id = _record_corim_ids(record)
    uris = record_reference_uris(record, vendor=vendor)
    return {
        "schema": "kubetee.tee-reference-values/1",
        "version": 1,
        "status": "active",
        "key_id": KEY_ID,
        "record": {"id": rid, "model": record.get("model"), "tee": record.get("tee")},
        "corim": {
            "encoding": "application/corim-cbor+diagnostic; canonical CBOR (RFC 8949)",
            "outer_tag": 501,
            "comid_tag": 506,
            "digest_alg": "sha384",
            "corim_id": corim_id,
            "tag_id": tag_id,
            "tag_version": 1,
            "sha256": hashlib.sha256(corim).hexdigest(),
            "bytes": len(corim),
            "signature": {
                "alg": "ed25519",
                "key_id": KEY_ID,
                "sig": base64.b64encode(signature).decode(),
            },
        },
        "target_environment": record_target_environment_dict(record, vendor=vendor),
        "reference_values": [
            {"uri": uri, "register": mkey, "value": "hex:" + registers[mkey]}
            for (mkey, _), uri in zip(TDX_REGISTER_MAP, uris)
        ],
        "publication": publication,
        "rvps": {
            "note": (
                "Record-scoped target environment (model#<record-id>) because "
                "Trustee v0.23.0 RVPS derives URIs from vendor/model/mkey and "
                "overwrites reference values by name. Ingestion messages are "
                "PREPARED only -- no live RVPS registration is performed or "
                "claimed."
            ),
        },
    }


def record_target_environment_dict(record: dict, *, vendor: str = "kubetee") -> dict:
    """Human/JSON spelling of `record_target_environment`."""
    environment = record_target_environment(record, vendor=vendor)
    return {"class": {"vendor": environment[0][1], "model": environment[0][2]}}


def write_reference_values_set(
    out_dir: Path,
    registry: dict,
    registry_bytes: bytes,
    *,
    key_pem: bytes,
    verification_key: bytes | None = None,
    registry_verification_key: bytes | None = None,
    vendor: str = "kubetee",
) -> dict:
    """Atomically publish one revision-bound CoRIM + sidecars per active record.

    All-or-rollback: every replaced file is restored and every reconciled
    (removed-record) artifact is recreated on failure. After staging, the
    published set is re-read through `read_reference_values_set` (which
    verifies every detached signature and the registry revision binding) and
    rolled back if that fails. Artifacts of records that left the active set
    are DELETED -- the set is always reconciled to exactly the active records.
    """
    if not isinstance(registry_bytes, (bytes, bytearray)):
        raise SystemExit(
            "registry bytes are required -- the CoRIM set is bound to one registry revision"
        )
    registry_bytes = bytes(registry_bytes)
    publication = verify_registry_publication(
        registry, verification_key=registry_verification_key
    )
    try:
        if json.loads(registry_bytes) != registry:
            raise SystemExit(
                "registry bytes do not match the verified registry document"
            )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit(
            "registry bytes do not match the verified registry document"
        ) from exc
    entries = build_reference_values_set(registry, vendor=vendor)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    payloads: dict[Path, bytes] = {}
    manifest_records: dict[str, dict] = {}
    signed: list[tuple[str, bytes, bytes]] = []
    artifact_file_names = {SET_MANIFEST_NAME, REGISTRY_ARTIFACT_NAME, CORIM_MANIFEST_NAME}
    for rid in sorted(entries):
        entry = entries[rid]
        corim = entry["corim"]
        signature = _ed25519_sign(corim, key_pem)
        names = _set_record_names(rid)
        sha256 = hashlib.sha256(corim).hexdigest()
        sha_bytes = (f"{sha256}  {names['cbor']}\n").encode()
        record = entry["record"]
        twin = _record_reference_twin(
            record, corim, signature, publication, vendor=vendor
        )
        twin_bytes = (json.dumps(twin, indent=2) + "\n").encode()
        data = {
            "cbor": corim,
            "signature": signature,
            "sha256": sha_bytes,
            "human": twin_bytes,
        }
        manifest_records[rid] = {
            "record": {
                "id": rid,
                "model": record.get("model"),
                "tee": record.get("tee"),
            },
            "target_environment": record_target_environment_dict(record, vendor=vendor),
            "uris": entry["uris"],
            "corim_id": entry["corim_id"],
            "tag_id": entry["tag_id"],
            "generation": _set_record_generation(
                publication, registry_bytes, rid, corim, signature
            ),
            "artifacts": {
                logical: {
                    "name": names[logical],
                    "sha256": hashlib.sha256(payload).hexdigest(),
                    "bytes": len(payload),
                }
                for logical, payload in data.items()
            },
        }
        for logical, payload in data.items():
            payloads[out_dir / names[logical]] = payload
        artifact_file_names.update(names.values())
        signed.append((rid, corim, signature))
    if len(artifact_file_names) != 3 + 4 * len(entries):
        raise SystemExit(
            "CoRIM set artifact file names collide -- refusing to publish"
        )
    manifest = {
        "schema": SET_SCHEMA,
        "publication": publication,
        "registry": {
            "name": REGISTRY_ARTIFACT_NAME,
            "sha256": hashlib.sha256(registry_bytes).hexdigest(),
            "bytes": len(registry_bytes),
        },
        "record_ids": sorted(entries),
        "records": manifest_records,
        "generation": _set_generation(publication, registry_bytes, signed),
        "compatibility_note": (
            "One CoRIM generation per active registry record, with a "
            "record-scoped target environment (model#<record-id>): Trustee "
            "v0.23.0 RVPS derives URIs from vendor/model/mkey and overwrites "
            "reference values by name, so shared environments would clobber "
            "each other and break compound register pairing. The set is "
            "reconciled to exactly the active records on every publish and "
            "bound to one registry revision (version + transition hash + exact "
            "registry bytes)."
        ),
    }
    payloads[out_dir / SET_MANIFEST_NAME] = (json.dumps(manifest, indent=2) + "\n").encode()
    payloads[out_dir / REGISTRY_ARTIFACT_NAME] = registry_bytes

    doomed = [
        path
        for path in sorted(out_dir.iterdir())
        if _is_set_artifact_name(path.name) and path.name not in {
            target.name for target in payloads
        }
    ]
    previous = {
        path: path.read_bytes() if path.exists() else None
        for path in [*payloads, *doomed]
    }

    def restore(target: Path, old: bytes | None) -> None:
        if old is None:
            target.unlink(missing_ok=True)
            return
        fd, name = tempfile.mkstemp(prefix=f".{target.name}.rollback.", dir=out_dir)
        rollback = Path(name)
        with os.fdopen(fd, "wb") as stream:
            stream.write(old)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(rollback, target)

    staged: dict[Path, Path] = {}
    replaced: list[Path] = []
    deleted: list[Path] = []
    try:
        for target, data in payloads.items():
            fd, name = tempfile.mkstemp(prefix=f".{target.name}.", dir=out_dir)
            temporary = Path(name)
            staged[target] = temporary
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        try:
            for target, temporary in staged.items():
                os.replace(temporary, target)
                replaced.append(target)
            for target in doomed:
                target.unlink()
                deleted.append(target)
            read_reference_values_set(
                out_dir,
                verification_key=verification_key,
                registry_verification_key=registry_verification_key,
            )
        except BaseException:
            for target in reversed(replaced):
                restore(target, previous[target])
            for target in reversed(deleted):
                restore(target, previous[target])
            raise
    finally:
        for temporary in staged.values():
            temporary.unlink(missing_ok=True)
    return manifest


def read_reference_values_set(
    out_dir: Path,
    *,
    verification_key: bytes | None = None,
    registry_verification_key: bytes | None = None,
) -> dict:
    """Resolve and authenticate the multi-record set (fail closed).

    Check order is a trust boundary: detached Ed25519 signatures are verified
    BEFORE anything may be ingested; then sidecar digests, then the registry
    revision/transition binding, then generation ids, then all-active coverage,
    then duplicate target environments, and finally a stale-sidecar scan that
    refuses any orphan artifact (e.g. a removed record's files).
    """
    out_dir = Path(out_dir)
    try:
        manifest = json.loads((out_dir / SET_MANIFEST_NAME).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"CoRIM set manifest is unusable: {exc}") from exc
    if manifest.get("schema") != SET_SCHEMA:
        raise SystemExit("CoRIM set manifest schema mismatch")
    publication = _publication_fields(manifest.get("publication"))
    registry_pointer = manifest.get("registry")
    if (not isinstance(registry_pointer, dict)
            or set(registry_pointer) != {"name", "sha256", "bytes"}
            or registry_pointer.get("name") != REGISTRY_ARTIFACT_NAME
            or not _hex32(registry_pointer.get("sha256"))
            or isinstance(registry_pointer.get("bytes"), bool)
            or not isinstance(registry_pointer.get("bytes"), int)):
        raise SystemExit("CoRIM set registry pointer is malformed")
    records = manifest.get("records")
    record_ids = manifest.get("record_ids")
    if (not isinstance(records, dict)
            or not isinstance(record_ids, list)
            or sorted(records) != record_ids):
        raise SystemExit("CoRIM set record_ids do not match the record entries")

    resolved: dict[str, dict] = {}
    for rid, entry in records.items():
        _require_record_id({"id": rid})
        if not isinstance(entry, dict):
            raise SystemExit(f"CoRIM set entry {rid} is malformed")
        names = _set_record_names(rid)
        pointers = entry.get("artifacts")
        if not isinstance(pointers, dict) or set(pointers) != {"cbor", "signature", "sha256", "human"}:
            raise SystemExit(f"CoRIM set entry {rid} artifact set is incomplete")
        data = {}
        for logical, pointer in pointers.items():
            if (not isinstance(pointer, dict)
                    or set(pointer) != {"name", "sha256", "bytes"}
                    or pointer.get("name") != names[logical]
                    or not _hex32(pointer.get("sha256"))
                    or isinstance(pointer.get("bytes"), bool)
                    or not isinstance(pointer.get("bytes"), int)):
                raise SystemExit(f"CoRIM set entry {rid} {logical} pointer is malformed")
            try:
                payload = (out_dir / names[logical]).read_bytes()
            except OSError as exc:
                raise SystemExit(f"CoRIM set artifact {names[logical]} is missing") from exc
            if (len(payload) != pointer["bytes"]
                    or hashlib.sha256(payload).hexdigest() != pointer["sha256"]):
                raise SystemExit(f"CoRIM set entry {rid} {logical} digest/length mismatch")
            data[logical] = payload
        signature = data["signature"]
        if len(signature) != 64:
            raise SystemExit(f"CoRIM set entry {rid} detached signature must be 64 bytes")
        _verify_corim_signature(data["cbor"], signature, verification_key)
        expected_sha = (
            hashlib.sha256(data["cbor"]).hexdigest() + f"  {names['cbor']}\n"
        ).encode()
        if data["sha256"] != expected_sha:
            raise SystemExit(f"CoRIM set entry {rid} stale sidecar digest mismatch")
        resolved[rid] = {
            "corim": data["cbor"],
            "signature": signature,
            "human_bytes": data["human"],
            "uris": entry.get("uris"),
            "target_environment": entry.get("target_environment"),
            "generation": entry.get("generation"),
        }

    registry_bytes = (out_dir / REGISTRY_ARTIFACT_NAME).read_bytes()
    if (len(registry_bytes) != registry_pointer["bytes"]
            or hashlib.sha256(registry_bytes).hexdigest() != registry_pointer["sha256"]):
        raise SystemExit("CoRIM set registry artifact digest/length mismatch")
    try:
        registry = json.loads(registry_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit("CoRIM set registry artifact is not valid JSON") from exc
    registry_publication = verify_registry_publication(
        registry, verification_key=registry_verification_key
    )
    if registry_publication != publication:
        raise SystemExit(
            "CoRIM set registry revision/transition_hash mismatch between the "
            "manifest binding and the served registry"
        )

    for rid, entry in records.items():
        human = json.loads(resolved[rid]["human_bytes"])
        corim_meta = human.get("corim") or {}
        signature_meta = corim_meta.get("signature") or {}
        if (human.get("publication") != publication
                or corim_meta.get("sha256") != hashlib.sha256(resolved[rid]["corim"]).hexdigest()
                or corim_meta.get("bytes") != len(resolved[rid]["corim"])
                or signature_meta.get("alg") != "ed25519"
                or signature_meta.get("sig") != base64.b64encode(resolved[rid]["signature"]).decode()):
            raise SystemExit(f"CoRIM set entry {rid} human twin describes a different generation")
        resolved[rid]["human"] = human

    for rid in record_ids:
        expected_generation = _set_record_generation(
            publication,
            registry_bytes,
            rid,
            resolved[rid]["corim"],
            resolved[rid]["signature"],
        )
        if resolved[rid]["generation"] != expected_generation:
            raise SystemExit(f"CoRIM set entry {rid} generation mismatch")
    expected_set_generation = _set_generation(
        publication,
        registry_bytes,
        [(rid, resolved[rid]["corim"], resolved[rid]["signature"]) for rid in record_ids],
    )
    if manifest.get("generation") != expected_set_generation:
        raise SystemExit("CoRIM set generation mismatch")

    active_ids = sorted(
        record["id"]
        for record in registry.get("records", [])
        if isinstance(record, dict) and record.get("status") == "active"
    )
    if sorted(records) != active_ids:
        raise SystemExit(
            f"coverage: CoRIM set covers {sorted(records)} but the active "
            f"registry records are {active_ids}"
        )

    environment_seen = {}
    for rid in record_ids:
        target = resolved[rid]["target_environment"]
        if not isinstance(target, dict) or set(target) != {"class"}:
            raise SystemExit(f"CoRIM set entry {rid} target environment is malformed")
        scoped = (target.get("class") or {}).get("model")
        if not isinstance(scoped, str) or not scoped:
            raise SystemExit(f"CoRIM set entry {rid} target environment is malformed")
        if scoped in environment_seen:
            raise SystemExit(
                f"duplicate target environment {scoped!r} for records "
                f"{environment_seen[scoped]!r} and {rid!r} -- RVPS would "
                "overwrite reference values by name"
            )
        environment_seen[scoped] = rid
        record = next(
            (
                item
                for item in registry["records"]
                if isinstance(item, dict) and item.get("id") == rid
            ),
            None,
        )
        if record is None:
            raise SystemExit(f"coverage: no registry record for CoRIM set entry {rid}")
        vendor = (target.get("class") or {}).get("vendor")
        if not isinstance(vendor, str) or not vendor:
            raise SystemExit(f"CoRIM set entry {rid} target environment is malformed")
        if (record_target_environment_dict(record, vendor=vendor) != target
                or record_reference_uris(record, vendor=vendor) != resolved[rid]["uris"]):
            raise SystemExit(f"CoRIM set entry {rid} target environment mismatch")

    expected_names = {
        SET_MANIFEST_NAME,
        REGISTRY_ARTIFACT_NAME,
        *(
            pointer["name"]
            for entry in records.values()
            for pointer in entry["artifacts"].values()
        ),
    }
    strays = sorted(
        path.name
        for path in out_dir.iterdir()
        if _is_set_artifact_name(path.name) and path.name not in expected_names
    )
    if strays:
        raise SystemExit(f"stale sidecar artifact(s) not in the set manifest: {strays}")

    return {
        "manifest": manifest,
        "registry": registry_bytes,
        "records": resolved,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--envelope", type=Path, required=True,
                    help="live evidence envelope JSON (from /kubetee/evidence or /v1/attestation)")
    ap.add_argument("--provenance", type=Path, required=True,
                    help="provenance JSON (image digest, source commit, CI run)")
    ap.add_argument("--model", default="sglang-kimi-k3-1-pro",
                    help="CoRIM model class (the model, never a node/deployment suffix)")
    ap.add_argument("--vendor", default="kubetee")
    ap.add_argument("--signing-key", help="Ed25519 PEM (prefer env var in CI)")
    ap.add_argument("--signing-key-file", type=Path, help="Ed25519 PEM file (offline)")
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--json-name", default="tee-measurements-sglang.tdx.json")
    ap.add_argument("--require-signature", action="store_true",
                    help="fail closed if no signing key -- never emit an unsigned draft "
                         "(a draft is not evidence)")
    a = ap.parse_args()

    env = json.loads(a.envelope.read_text())
    meta = json.loads(a.provenance.read_text())
    tee = meta.get("tee", "tdx")
    not_before = meta.get("not_before", env.get("issued_at", ""))

    verify_report_data_binding(env)
    verified_snp = verify_snp_report_authenticity(env) if tee == "snp" else None
    record = build_record(
        env,
        meta,
        tee=tee,
        not_before=not_before,
        verified_snp=verified_snp,
    )

    key_pem = None
    if a.signing_key:
        key_pem = a.signing_key.encode() if a.signing_key.startswith("-----") else Path(a.signing_key).read_bytes()
    elif a.signing_key_file:
        key_pem = a.signing_key_file.read_bytes()
    elif os.environ.get("TEE_MEASUREMENTS_SIGNING_KEY"):
        key_pem = os.environ["TEE_MEASUREMENTS_SIGNING_KEY"].encode()

    if key_pem:
        record = sign_record(record, key_pem)
    elif a.require_signature:
        # Fail closed BEFORE writing -- a generated-but-unsigned record is a draft,
        # not evidence; never let it reach the auto-publish path.
        raise SystemExit("signing key required (--require-signature) but none provided -- "
                         "refusing to emit an unsigned draft")
    else:
        record["signature"] = {
            "_note": "PENDING-SIGNATURE -- unsigned draft is NOT evidence",
            "alg": "ed25519", "key_id": KEY_ID,
            "canonicalization": "RFC8785-without-signature-member",
            "sig": "PENDING-SIGNATURE",
        }

    # A TDX CoRIM cannot be published without its detached Ed25519 twin. Stage
    # no output at all when a draft-only invocation lacks the required signer.
    if tee == "tdx" and not key_pem:
        raise SystemExit("TDX publication requires a signing key for the CoRIM detached signature")

    a.out_dir.mkdir(parents=True, exist_ok=True)
    (a.out_dir / a.json_name).write_text(json.dumps(record, indent=2) + "\n")

    # CoRIM twin (TDX only -- SNP has no CoRIM in this pipeline yet). The four
    # legacy files are compatibility projections, not an atomically visible set;
    # the verified manifest reader resolves one authoritative generation.
    if tee == "tdx":
        regs = extract_tdx_registers(env["quote"])
        corim = build_corim(a.vendor, a.model, regs,
                            f"kubetee-tee-reference-values-{a.model.replace('sglang-', '')}-tdx",
                            f"kubetee-{a.model}-tdx-reference-values")
        registry_path = a.out_dir / "tee-measurements-registry.json"
        registry = json.loads(registry_path.read_text()) if registry_path.exists() else None
        registry_bytes = registry_path.read_bytes() if registry_path.exists() else None
        if registry is None or registry_bytes is None:
            raise SystemExit(
                f"{registry_path} is required in --out-dir -- TDX CoRIM "
                "publication is bound to one signed registry revision"
            )
        assert key_pem is not None  # narrowed by the fail-closed guard above
        record_path = a.out_dir / a.json_name
        write_corim_publication(
            a.out_dir,
            corim,
            _ed25519_sign(corim, key_pem),
            registry=registry,
            registry_bytes=registry_bytes,
            record_name=a.json_name,
            record_bytes=record_path.read_bytes(),
        )
        # Multi-record CoRIM set: one deterministic, revision-bound CoRIM +
        # sidecars for EVERY active registry record, reconciled atomically
        # (fail-closed coverage gate -- an active record without valid TDX
        # reference values blocks publication).
        write_reference_values_set(
            a.out_dir,
            registry,
            registry_bytes,
            key_pem=key_pem,
            vendor=a.vendor,
        )

    print(f"published {a.out_dir / a.json_name} tee={tee} signed={key_pem is not None}")
    if tee == "tdx":
        for k, v in extract_tdx_registers(env["quote"]).items():
            print(f"  {k} = {v}")


if __name__ == "__main__":
    main()
