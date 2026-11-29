"""Deterministic SYNTHETIC AMD SEV-SNP evidence for tests.

Generates a complete, internally signed `kubetee.attestation.v2` evidence
envelope in test code: a synthetic ARK -> ASK -> VCEK certificate chain
(SHA-384 signatures), a synthetic 1184-byte SNP attestation report signed by
the synthetic VCEK, and the v2 SHA-384 report_data key/nonce/context binding.

EVERYTHING here is synthetic test data:
  * CHIP_ID is the ASCII marker `SYNTHETIC-TEST-ONLY-...` -- it is not, and
    must never be, a production device identity;
  * certificate subjects are marked `SYNTHETIC TEST ONLY`;
  * the chain anchors on a synthetic root, so positive verification paths
    must opt in via `trust_synthetic_ark` (which pins ONLY the synthetic root).

No production identity, chip id, raw report, certificate or key is included.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.x509.oid import NameOID

V2_REPORT_DATA_TAG = b"kubetee.attestation.v2/ReportDataForKeyWithContext"
SNP_REPORT_LENGTH = 1184
SNP_SIGNED_BODY_LENGTH = 0x2A0
SNP_REPORT_DATA_OFFSET = 0x50
SNP_CHIP_ID_OFFSET = 0x1A0
SNP_CHIP_ID_SIZE = 64

# Clearly synthetic CHIP_ID: the ASCII marker is visible in the hex encoding
# (53594e544845544943... = "SYNTHETIC..."), so it can never be mistaken for a
# production AMD SEV-SNP chip identity.
SYNTHETIC_CHIP_ID = (
    b"SYNTHETIC-TEST-ONLY-CHIP-ID-NOT-A-REAL-DEVICE" + b"\x00" * SNP_CHIP_ID_SIZE
)[:SNP_CHIP_ID_SIZE]

_P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def _jcs(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _key(label: str) -> ec.EllipticCurvePrivateKey:
    """Deterministic P-256 key derived from a test-only label."""
    scalar = 2 + int.from_bytes(
        hashlib.sha256(b"kubetee-synthetic-test-key:" + label.encode()).digest(), "big"
    ) % (_P256_ORDER - 2)
    return ec.derive_private_key(scalar, ec.SECP256R1())


def _cert(
    subject_cn: str,
    issuer_cn: str,
    subject_key: ec.EllipticCurvePrivateKey,
    issuer_key: ec.EllipticCurvePrivateKey,
    *,
    is_ca: bool,
) -> x509.Certificate:
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject_cn)]))
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, issuer_cn)]))
        .public_key(subject_key.public_key())
        .serial_number(
            (int.from_bytes(hashlib.sha256(subject_cn.encode()).digest(), "big") & ((1 << 159) - 1)) | 1
        )
        .not_valid_before(datetime.datetime(2026, 1, 1))
        .not_valid_after(datetime.datetime(2027, 1, 1))
    )
    if is_ca:
        builder = builder.add_extension(
            x509.BasicConstraints(ca=True, path_length=None), critical=True
        )
    return builder.sign(issuer_key, hashes.SHA384())


class SyntheticSnpChain:
    """Synthetic ARK -> ASK -> VCEK chain plus the report-signing VCEK key."""

    def __init__(self) -> None:
        self.ark_key = _key("ark")
        self.ask_key = _key("ask")
        self.vcek_key = _key("vcek")
        self.ark = _cert(
            "SYNTHETIC TEST ONLY ARK - NOT AMD",
            "SYNTHETIC TEST ONLY ARK - NOT AMD",
            self.ark_key,
            self.ark_key,
            is_ca=True,
        )
        self.ask = _cert(
            "SYNTHETIC TEST ONLY ASK - NOT AMD",
            "SYNTHETIC TEST ONLY ARK - NOT AMD",
            self.ask_key,
            self.ark_key,
            is_ca=True,
        )
        self.vcek = _cert(
            "SYNTHETIC TEST ONLY VCEK - NOT AMD",
            "SYNTHETIC TEST ONLY ASK - NOT AMD",
            self.vcek_key,
            self.ask_key,
            is_ca=False,
        )

    @property
    def ark_der(self) -> bytes:
        return self.ark.public_bytes(serialization.Encoding.DER)

    @property
    def ask_der(self) -> bytes:
        return self.ask.public_bytes(serialization.Encoding.DER)

    @property
    def vcek_der(self) -> bytes:
        return self.vcek.public_bytes(serialization.Encoding.DER)

    @property
    def ark_sha256(self) -> str:
        return hashlib.sha256(self.ark_der).hexdigest()


_chain: SyntheticSnpChain | None = None


def chain() -> SyntheticSnpChain:
    global _chain
    if _chain is None:
        _chain = SyntheticSnpChain()
    return _chain


def trust_synthetic_ark(publisher_module, monkeypatch) -> None:
    """Pin ONLY the synthetic ARK root for one test.

    The publisher pins real AMD roots by fingerprint; a synthetic chain can
    only pass when the test explicitly opts into the synthetic trust anchor.
    """
    monkeypatch.setattr(
        publisher_module, "AMD_ARK_SHA256", {chain().ark_sha256}
    )


def build_report(pkix: bytes, nonce_hex: str, context: str) -> bytes:
    """Synthetic 1184-byte SNP report v5, signed by the synthetic VCEK."""
    report = bytearray(SNP_REPORT_LENGTH)
    report[0:4] = (5).to_bytes(4, "little")
    framed = b"".join(
        len(part).to_bytes(8, "big") + part
        for part in (pkix, bytes.fromhex(nonce_hex), context.encode())
    )
    report[SNP_REPORT_DATA_OFFSET:SNP_REPORT_DATA_OFFSET + 64] = (
        hashlib.sha384(V2_REPORT_DATA_TAG + framed).digest() + bytes(16)
    )
    report[SNP_CHIP_ID_OFFSET:SNP_CHIP_ID_OFFSET + SNP_CHIP_ID_SIZE] = SYNTHETIC_CHIP_ID
    signature = chain().vcek_key.sign(
        bytes(report[:SNP_SIGNED_BODY_LENGTH]), ec.ECDSA(hashes.SHA384())
    )
    r, s = utils.decode_dss_signature(signature)
    start = SNP_SIGNED_BODY_LENGTH
    report[start:start + 72] = r.to_bytes(72, "little")
    report[start + 72:start + 144] = s.to_bytes(72, "little")
    return bytes(report)


def synthetic_v2_envelope() -> dict:
    """A complete, synthetic, correctly signed `kubetee.attestation.v2` envelope."""
    tls_key = _key("tls-ephemeral")
    pkix = tls_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    nonce = hashlib.sha256(b"kubetee-synthetic-test-nonce").hexdigest()
    context = "example.invalid/tls-possession"
    pkix_b64url = _b64url(pkix)
    keyset = {
        "subject": "kubetee.attestation.v2/example.invalid",
        "not_after": "2027-01-01T00:00:00Z",
        "tls_public_keys": [
            {"domain": "example.invalid", "spki_sha256": hashlib.sha256(pkix).hexdigest()}
        ],
        "phase6_key_attestation": [
            {
                "domain": "example.invalid",
                "key_type": "tls-ephemeral",
                "pkix_pubkey_b64url": pkix_b64url,
                "purpose": "kubetee.attestation.v2",
            }
        ],
    }
    keyset_digest = "sha256:" + hashlib.sha256(_jcs(keyset)).hexdigest()
    statement = _jcs({
        "context": context,
        "keyset_digest": keyset_digest,
        "nonce": nonce,
        "pkix_pubkey_b64url": pkix_b64url,
        "purpose": "kubetee.attestation.v2",
    }).decode()
    report = build_report(pkix, nonce, context)
    report_data = report[SNP_REPORT_DATA_OFFSET:SNP_REPORT_DATA_OFFSET + 64]
    possession_signature = tls_key.sign(report_data, ec.ECDSA(hashes.SHA256()))
    return {
        "_fixture": (
            "SYNTHETIC TEST DATA -- generated by tests/synthetic_snp_evidence.py; "
            "contains no production identity, chip id or raw report"
        ),
        "nonce": nonce,
        "report_data_input": "kubetee.attestation.v2",
        "spec_version": "kubetee.attestation.v2",
        "quote": None,
        "cc_eventlog": None,
        "tee": "snp",
        "tee_type": "snp",
        "runtime_class": "kata-qemu-snp-runtime-rs",
        "pod": "synthetic-test-pod",
        "key_possession": {
            "input": "quote_report_data",
            "alg": "ecdsa-secp256r1-sha256",
            "signature_b64": base64.b64encode(possession_signature).decode(),
        },
        "keyset": keyset,
        "bindings": {
            "version": "kubetee.attestation.v2",
            "report_data_statement": statement,
            "keyset_digest": keyset_digest,
        },
        "evidence": {
            "quote_report_data": base64.b64encode(report_data).decode(),
            "event_log": None,
            "snp": {
                "schema": "kubetee.snp-evidence/1",
                "raw_report": base64.b64encode(report).decode(),
                "raw_report_len": SNP_REPORT_LENGTH,
                "raw_report_sha256": hashlib.sha256(report).hexdigest(),
                "cert_chain": [
                    {"cert_type": "VCEK", "data": list(chain().vcek_der)},
                    {"cert_type": "ASK", "data": list(chain().ask_der)},
                    {"cert_type": "ARK", "data": list(chain().ark_der)},
                ],
            },
        },
    }
