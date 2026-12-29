#!/usr/bin/env python3
"""Verify one relayed TDX backend capture and extract its registers and PIID.

Independent Python implementation of the Intel DCAP v4 quote checks, using only
`cryptography` and Intel's public collateral (Intel PCS v4 and the Intel SGX
Root CA distribution point). It is NOT Intel's QVL binary; the record field
`capture.verifier = "intel-dcap"` names the method (DCAP quote + PCK collateral),
and a second, independent verifier should cross-check before signing.

Checks, each fail closed (exit 1 on any FAIL):
  1. quote layout: version 4, ECDSA-P256 attestation key, TEE type TDX (0x81);
     no trailing bytes after the signature data unless --accept-zero-padding N
     names their exact count (all zero); TD attributes without DEBUG
  2. PCK chain: leaf -> Intel SGX PCK Platform/Processor CA -> Intel SGX Root CA,
     root byte-equal to the root Intel publishes AND to the pinned fingerprint
     INTEL_SGX_ROOT_CA_SHA256, subjects as Intel issues them, validity at check time
  3. CRLs: Intel root CRL and PCK CRL, signatures and nextUpdate; leaf and
     intermediate serials not revoked
  4. QE report signature by the PCK leaf key; QE report_data binds
     SHA-256(attestation key || QE auth data)
  5. quote signature by the attestation key over header || TD report body
  6. QE identity (PCS, signed by the Intel TCB signing chain, whose leaf must be
     CN=Intel SGX TCB Signing): MRSIGNER, ISVPRODID,
     masked MISCSELECT and ATTRIBUTES, ISVSVN TCB level
  7. TCB info for the PCK FMSPC (PCS, signed): TDX module MRSIGNERSEAM and
     attributes, TCB level from the PCK SGX components + PCESVN and the quote
     TEE_TCB_SVN; the status is reported, and Revoked fails
  8. PIID from the PCK leaf SGX extension (OID 1.2.840.113741.1.13.1.6),
     present exactly when the intermediate is the Platform CA
  9. report_data binding: report_data[:32] == SHA-256(statement as served),
     tail == the caller nonce (fresh mint) or 32 zero bytes (epoch)
 10. keyset binding: keyset_digest in the statement == SHA-256(JCS(keyset));
     an envelope without a keyset fails
 11. CCEL replay reproduces RTMR0-3
 12. MRCONFIGID == SHA-384(InitData TOML) || nothing (48 bytes) when a TOML is given

Usage:
  verify_tdx_capture.py <envelope.json> <nonce-hex|-> <collateral-dir> <out.json> \
      [--initdata-toml PATH] [--offline] [--accept-zero-padding N]

The quote digest (`quote_sha256`) is over the quote bytes exactly as served,
padding included, because that is what the gateway and the Rust verifier hash.
`canonical_quote_sha256` is over the quote without the padding.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import ssl
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

PCS = "https://api.trustedservices.intel.com"
ROOT_CA_URL = "https://certificates.trustedservices.intel.com/Intel_SGX_Provisioning_Certification_RootCA.cer"
ROOT_CRL_URL = "https://certificates.trustedservices.intel.com/IntelSGXRootCA.der"
SGX_EXT_OID = "1.2.840.113741.1.13.1"
# SHA-256 of the DER Intel SGX Root CA (CN=Intel SGX Root CA, O=Intel Corporation).
# Pinned: a cached or fetched root that differs is a FAIL, never a new trust anchor.
INTEL_SGX_ROOT_CA_SHA256 = "44a0196b2b99f889b8e149e95b807a350e7424964399e885a7cbb8ccfab674d3"
CN_ROOT = "Intel SGX Root CA"
CN_PCK_LEAF = "Intel SGX PCK Certificate"
CN_PCK_CAS = {"Intel SGX PCK Platform CA": "platform-ca", "Intel SGX PCK Processor CA": "processor-ca"}
CN_TCB_SIGNING = "Intel SGX TCB Signing"
TD_ATTRIBUTES_DEBUG = 0x01  # TDATTRIBUTES bit 0 (TUD.DEBUG), first byte little-endian
TDX_TEE_TYPE = 0x81

CTX = ssl.create_default_context()
CTX.minimum_version = ssl.TLSVersion.TLSv1_2  # Intel PCS; we only read public collateral

results: list[dict] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append({"check": name, "result": "PASS" if ok else "FAIL", "detail": detail})
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)
    return ok


def note(name: str, detail: str) -> None:
    results.append({"check": name, "result": "INFO", "detail": detail})
    print(f"INFO {name} {detail}", flush=True)


# ---------------------------------------------------------------- collateral --
def fetch(url: str, cache: Path, offline: bool) -> tuple[bytes, dict]:
    """GET a public Intel URL, caching body + headers so a run is reproducible."""
    name = hashlib.sha256(url.encode()).hexdigest()[:16]
    body_path, meta_path = cache / f"{name}.bin", cache / f"{name}.json"
    if offline or body_path.exists():
        return body_path.read_bytes(), json.loads(meta_path.read_text())["headers"]
    with urllib.request.urlopen(urllib.request.Request(url, headers={"user-agent": "kubetee-capture"}),
                                context=CTX, timeout=60) as response:
        body, headers = response.read(), {k.lower(): v for k, v in response.headers.items()}
    cache.mkdir(parents=True, exist_ok=True)
    body_path.write_bytes(body)
    meta_path.write_text(json.dumps({"url": url, "fetched_at": now_iso(), "headers": headers,
                                     "sha256": hashlib.sha256(body).hexdigest()}, indent=1) + "\n")
    return body, headers


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def now_iso() -> str:
    return now().strftime("%Y-%m-%dT%H:%M:%SZ")


def pem_chain(text: str) -> list[x509.Certificate]:
    return x509.load_pem_x509_certificates(text.encode())


def verify_cert_sig(cert: x509.Certificate, issuer: x509.Certificate) -> bool:
    try:
        cert.verify_directly_issued_by(issuer)
        return True
    except (ValueError, TypeError, InvalidSignature):
        return False


def raw_sig_to_der(raw: bytes) -> bytes:
    return encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:64], "big"))


def ecdsa_ok(public_key, raw_sig: bytes, data: bytes) -> bool:
    try:
        public_key.verify(raw_sig_to_der(raw_sig), data, ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False


def valid_now(cert: x509.Certificate) -> bool:
    return cert.not_valid_before_utc <= now() <= cert.not_valid_after_utc


# ------------------------------------------------------------------ DER mini --
def der_read(buf: bytes, i: int) -> tuple[int, bytes, int]:
    tag = buf[i]
    length = buf[i + 1]
    i += 2
    if length & 0x80:
        n = length & 0x7F
        length = int.from_bytes(buf[i:i + n], "big")
        i += n
    return tag, buf[i:i + length], i + length


def der_children(buf: bytes) -> list[tuple[int, bytes]]:
    out, i = [], 0
    while i < len(buf):
        tag, value, i = der_read(buf, i)
        out.append((tag, value))
    return out


def oid_str(value: bytes) -> str:
    first = value[0]
    parts, n = [first // 40, first % 40], 0
    for byte in value[1:]:
        n = (n << 7) | (byte & 0x7F)
        if not byte & 0x80:
            parts.append(n)
            n = 0
    return ".".join(map(str, parts))


def sgx_extensions(cert: x509.Certificate) -> dict:
    ext = cert.extensions.get_extension_for_oid(x509.ObjectIdentifier(SGX_EXT_OID))
    tag, seq, _ = der_read(ext.value.value, 0)
    out: dict = {}
    for _, item in der_children(seq):
        (_, oid_bytes), (vtag, value) = der_children(item)[:2]
        oid = oid_str(oid_bytes)
        key = oid[len(SGX_EXT_OID) + 1:]
        if key == "2":  # TCB: SEQUENCE of {OID, INTEGER|OCTET}
            comps = {}
            for _, sub in der_children(value):
                (_, soid), (stag, sval) = der_children(sub)[:2]
                comps[oid_str(soid)[len(SGX_EXT_OID) + 3:]] = (
                    int.from_bytes(sval, "big") if stag == 0x02 else sval.hex())
            out["tcb"] = comps
        elif key == "7":
            out["configuration"] = {oid_str(der_children(s)[0][1])[len(SGX_EXT_OID) + 3:]:
                                    der_children(s)[1][1].hex() for _, s in der_children(value)}
        else:
            out[key] = value.hex() if vtag == 0x04 else int.from_bytes(value, "big")
    return out


# --------------------------------------------------------------------- quote --
def parse_quote(q: bytes, accept_zero_padding: int = 0) -> dict:
    version = int.from_bytes(q[0:2], "little")
    key_type = int.from_bytes(q[2:4], "little")
    tee_type = int.from_bytes(q[4:8], "little")
    if version != 4:
        raise ValueError(f"unsupported quote version {version} (only v4 TDX 1.0 bodies are parsed)")
    body = q[48:48 + 584]
    f = {
        "tee_tcb_svn": body[0:16], "mrseam": body[16:64], "mrsignerseam": body[64:112],
        "seam_attributes": body[112:120], "td_attributes": body[120:128], "xfam": body[128:136],
        "mrtd": body[136:184], "mrconfigid": body[184:232], "mrowner": body[232:280],
        "mrownerconfig": body[280:328], "rtmr0": body[328:376], "rtmr1": body[376:424],
        "rtmr2": body[424:472], "rtmr3": body[472:520], "report_data": body[520:584],
    }
    p = 632
    sig_len = int.from_bytes(q[p:p + 4], "little"); p += 4
    sig_data = q[p:p + sig_len]
    padding = q[p + sig_len:]
    if len(sig_data) != sig_len:
        raise ValueError("quote signature data runs past the end of the quote")
    if any(padding):
        raise ValueError(f"{len(padding)} trailing bytes after the signature data are not all zero")
    if len(padding) != accept_zero_padding:
        raise ValueError(f"{len(padding)} trailing zero bytes after the signature data; canonical is 0, "
                         f"and only an exact count named with --accept-zero-padding is accepted "
                         f"(given {accept_zero_padding})")
    s = 0
    quote_sig, attest_key = sig_data[s:s + 64], sig_data[s + 64:s + 128]; s += 128
    cert_type = int.from_bytes(sig_data[s:s + 2], "little"); s += 2
    cert_size = int.from_bytes(sig_data[s:s + 4], "little"); s += 4
    if cert_type != 6:
        raise ValueError(f"outer certification data type {cert_type}, expected 6 (QE report)")
    qe = sig_data[s:s + cert_size]
    if len(qe) != cert_size or s + cert_size != sig_len:
        raise ValueError("QE certification data size does not match the signature data")
    t = 0
    qe_report, qe_report_sig = qe[0:384], qe[384:448]; t = 448
    auth_size = int.from_bytes(qe[t:t + 2], "little"); t += 2
    qe_auth = qe[t:t + auth_size]; t += auth_size
    inner_type = int.from_bytes(qe[t:t + 2], "little"); t += 2
    inner_size = int.from_bytes(qe[t:t + 4], "little"); t += 4
    if inner_type != 5:
        raise ValueError(f"inner certification data type {inner_type}, expected 5 (PCK chain)")
    chain_pem = qe[t:t + inner_size].rstrip(b"\x00").decode()
    return {"version": version, "key_type": key_type, "tee_type": tee_type,
            "signed": q[0:632], "canonical": q[:p + sig_len], "body": f, "quote_sig": quote_sig, "attest_key": attest_key,
            "qe_report": qe_report, "qe_report_sig": qe_report_sig, "qe_auth": qe_auth,
            "pck_chain_pem": chain_pem, "zero_padding": len(padding)}


def qe_fields(r: bytes) -> dict:
    return {"cpusvn": r[0:16], "miscselect": r[16:20], "attributes": r[48:64],
            "mrenclave": r[64:96], "mrsigner": r[128:160],
            "isvprodid": int.from_bytes(r[256:258], "little"),
            "isvsvn": int.from_bytes(r[258:260], "little"), "report_data": r[320:384]}


# ----------------------------------------------------------------- event log --
def replay_ccel(log: bytes) -> tuple[list[str], int, int]:
    rtmr = [b"\x00" * 48 for _ in range(4)]
    i, records, extended = 0, 0, 0
    # TCG_PCR_EVENT (SHA-1 format header event)
    _, _ = int.from_bytes(log[0:4], "little"), int.from_bytes(log[4:8], "little")
    size = int.from_bytes(log[28:32], "little")
    i = 32 + size
    records += 1
    while i + 12 <= len(log):
        mr = int.from_bytes(log[i:i + 4], "little")
        etype = int.from_bytes(log[i + 4:i + 8], "little")
        if mr == 0xFFFFFFFF or (mr == 0 and etype == 0):
            break
        count = int.from_bytes(log[i + 8:i + 12], "little"); i += 12
        sha384 = None
        for _ in range(count):
            alg = int.from_bytes(log[i:i + 2], "little"); i += 2
            dlen = {0x0004: 20, 0x000B: 32, 0x000C: 48, 0x000D: 64, 0x0012: 32}[alg]
            if alg == 0x000C:
                sha384 = log[i:i + dlen]
            i += dlen
        esize = int.from_bytes(log[i:i + 4], "little"); i += 4 + esize
        if i > len(log):
            raise ValueError("event log record runs past the end of the log")
        records += 1
        if etype == 0x00000003:  # EV_NO_ACTION
            continue
        if sha384 is None or not 1 <= mr <= 4:
            continue
        rtmr[mr - 1] = hashlib.sha384(rtmr[mr - 1] + sha384).digest()
        extended += 1
    return [r.hex() for r in rtmr], records, extended


# ------------------------------------------------------------------- PCS TCB --
def signed_body(raw: bytes, member: str) -> tuple[bytes, bytes]:
    text = raw.decode()
    start = text.index(f'"{member}":') + len(member) + 3
    end = text.rindex(',"signature":')
    return text[start:end].encode(), bytes.fromhex(json.loads(text)["signature"])


def issuer_chain(headers: dict, *names: str) -> list[x509.Certificate]:
    for name in names:
        if name in headers:
            return pem_chain(urllib.parse.unquote(headers[name]))
    raise ValueError(f"no issuer chain header among {names}")


def common_name(cert: x509.Certificate) -> str | None:
    names = cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
    return names[0].value if len(names) == 1 else None


def intel_subject(cert: x509.Certificate, cn: str) -> bool:
    """CN as Intel issues it, under O=Intel Corporation."""
    orgs = cert.subject.get_attributes_for_oid(x509.NameOID.ORGANIZATION_NAME)
    return common_name(cert) == cn and [o.value for o in orgs] == ["Intel Corporation"]


def verify_intel_chain(chain: list[x509.Certificate], root: x509.Certificate, label: str,
                       signer_cn: str | None = None, signer_der: bytes | None = None) -> bool:
    """Issuer chain of a PCS document: chain[0] signs it, chain[-1] is the pinned root.
    The signer must be the expected Intel certificate (by subject, or by exact DER)."""
    if signer_cn is not None:
        check(f"{label}-signer-subject", len(chain) == 2 and intel_subject(chain[0], signer_cn),
              f"{len(chain)} certificates, signer {chain[0].subject.rfc4514_string()}, want CN={signer_cn}")
    if signer_der is not None:
        check(f"{label}-signer-is-pck-ca", chain[0].public_bytes(serialization.Encoding.DER) == signer_der,
              f"signer {chain[0].subject.rfc4514_string()}")
    ok = chain[-1].public_bytes(serialization.Encoding.DER) == root.public_bytes(serialization.Encoding.DER)
    for child, parent in zip(chain, chain[1:]):
        ok = ok and verify_cert_sig(child, parent) and valid_now(child)
    ok = ok and verify_cert_sig(chain[-1], chain[-1]) and valid_now(chain[-1])
    return check(f"{label}-issuer-chain", ok, chain[0].subject.rfc4514_string())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("envelope", type=Path)
    ap.add_argument("nonce")
    ap.add_argument("collateral", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--initdata-toml", type=Path)
    ap.add_argument("--offline", action="store_true", help="use only cached collateral")
    ap.add_argument("--accept-zero-padding", type=int, default=0, metavar="N",
                    help="accept exactly N all-zero bytes after the quote signature data "
                         "(the attestation agent's buffer); default 0")
    a = ap.parse_args()
    try:
        return run(a)
    except (ValueError, KeyError, IndexError, TypeError) as error:
        # Malformed evidence or collateral: a FAIL with a reason, never a traceback or a PASS.
        check("evidence-well-formed", False, f"{type(error).__name__}: {error}")
        a.out.write_text(json.dumps({"verified_at": now_iso(), "verdict": "FAIL", "checks": results},
                                    indent=1) + "\n")
        print("VERDICT FAIL (malformed input)")
        return 1


def run(a: argparse.Namespace) -> int:

    env = json.loads(a.envelope.read_text())
    raw_quote = base64.b64decode(env["quote"] + "=" * (-len(env["quote"]) % 4))
    quote_sha256 = "sha256:" + hashlib.sha256(raw_quote).hexdigest()
    note("quote-sha256", quote_sha256)
    q = parse_quote(raw_quote, a.accept_zero_padding)
    b = q["body"]
    canonical_sha256 = "sha256:" + hashlib.sha256(q["canonical"]).hexdigest()
    check("quote-layout", q["key_type"] == 2 and q["tee_type"] == TDX_TEE_TYPE,
          f"version={q['version']} att_key_type={q['key_type']} tee_type={q['tee_type']:#x} "
          f"trailing_zero_padding={q['zero_padding']} (accepted: {a.accept_zero_padding})")
    td_attr = b["td_attributes"]
    check("td-attributes-not-debug", not td_attr[0] & TD_ATTRIBUTES_DEBUG,
          f"td_attributes={td_attr.hex()} (DEBUG is bit 0)")
    if env.get("digest"):
        check("envelope-digest", env["digest"].removeprefix("sha256:") == quote_sha256.removeprefix("sha256:"),
              f"envelope digest {env['digest']}")

    # (2) PCK chain to the Intel root
    root_der, _ = fetch(ROOT_CA_URL, a.collateral, a.offline)
    root = x509.load_der_x509_certificate(root_der)
    check("intel-root-ca-pinned", hashlib.sha256(root_der).hexdigest() == INTEL_SGX_ROOT_CA_SHA256
          and intel_subject(root, CN_ROOT),
          f"sha256 {hashlib.sha256(root_der).hexdigest()} {root.subject.rfc4514_string()} "
          f"(pinned {INTEL_SGX_ROOT_CA_SHA256})")
    chain = pem_chain(q["pck_chain_pem"])
    leaf, inter, top = chain[0], chain[1], chain[-1]
    check("pck-chain-length", len(chain) == 3, f"{len(chain)} certificates")
    check("pck-root-is-intel-root", top.public_bytes(serialization.Encoding.DER) == root_der,
          top.subject.rfc4514_string())
    chain_ok = (verify_cert_sig(leaf, inter) and verify_cert_sig(inter, top) and verify_cert_sig(top, top)
                and all(valid_now(c) for c in chain))
    check("pck-chain-signatures-and-validity", chain_ok,
          f"leaf={leaf.subject.rfc4514_string()} issuer={inter.subject.rfc4514_string()}")
    cn = common_name(inter)
    pck_ca = CN_PCK_CAS.get(cn) if cn and intel_subject(inter, cn) else None
    check("pck-ca-known", pck_ca is not None, inter.subject.rfc4514_string())
    check("pck-leaf-subject", intel_subject(leaf, CN_PCK_LEAF), leaf.subject.rfc4514_string())

    # (3) CRLs
    root_crl_der, _ = fetch(ROOT_CRL_URL, a.collateral, a.offline)
    root_crl = x509.load_der_x509_crl(root_crl_der)
    check("root-crl", root_crl.is_signature_valid(root.public_key()) and root_crl.next_update_utc > now()
          and root_crl.get_revoked_certificate_by_serial_number(inter.serial_number) is None,
          f"next_update={root_crl.next_update_utc.isoformat()} intermediate not revoked")
    ca_param = "platform" if pck_ca == "platform-ca" else "processor"
    pck_crl_der, pck_crl_headers = fetch(f"{PCS}/sgx/certification/v4/pckcrl?ca={ca_param}&encoding=der",
                                         a.collateral, a.offline)
    pck_crl = x509.load_der_x509_crl(pck_crl_der)
    crl_chain = issuer_chain(pck_crl_headers, "sgx-pck-crl-issuer-chain")
    verify_intel_chain(crl_chain, root, "pck-crl", signer_der=inter.public_bytes(serialization.Encoding.DER))
    check("pck-crl", pck_crl.is_signature_valid(inter.public_key()) and pck_crl.next_update_utc > now()
          and pck_crl.get_revoked_certificate_by_serial_number(leaf.serial_number) is None,
          f"next_update={pck_crl.next_update_utc.isoformat()} leaf serial {leaf.serial_number:x} not revoked")

    # (4) QE report
    check("qe-report-signature", ecdsa_ok(leaf.public_key(), q["qe_report_sig"], q["qe_report"]),
          "ECDSA-P256 by PCK leaf")
    qe = qe_fields(q["qe_report"])
    expected_qe_rd = hashlib.sha256(q["attest_key"] + q["qe_auth"]).digest() + b"\x00" * 32
    check("qe-report-data-binds-attestation-key", qe["report_data"] == expected_qe_rd,
          "SHA-256(attest_key || qe_auth_data) || 0^32")

    # (5) quote signature
    try:
        attest_pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b"\x04" + q["attest_key"])
    except ValueError as error:
        attest_pub = None
        check("attestation-key-valid", False, f"not a P-256 point: {error}")
    check("quote-signature", attest_pub is not None and ecdsa_ok(attest_pub, q["quote_sig"], q["signed"]),
          "ECDSA-P256 by attestation key over header || TD report body")

    # (8) SGX extensions + PIID
    sgx = sgx_extensions(leaf)
    fmspc = sgx.get("4", "")
    piid = sgx.get("6")
    note("pck-sgx-extensions", f"fmspc={fmspc} pceid={sgx.get('3')} sgx_type={sgx.get('5')} "
                               f"pcesvn={sgx['tcb'].get('17')}")
    if pck_ca == "platform-ca":
        check("piid-present-for-platform-ca", isinstance(piid, str) and len(piid) == 32,
              f"platform_instance_id={piid}")
    else:
        check("piid-absent-for-processor-ca", piid is None, f"platform_instance_id={piid}")

    # (6) QE identity
    qe_raw, qe_headers = fetch(f"{PCS}/tdx/certification/v4/qe/identity", a.collateral, a.offline)
    qe_chain = issuer_chain(qe_headers, "sgx-enclave-identity-issuer-chain", "tcb-info-issuer-chain")
    verify_intel_chain(qe_chain, root, "qe-identity", signer_cn=CN_TCB_SIGNING)
    qe_body, qe_sig = signed_body(qe_raw, "enclaveIdentity")
    check("qe-identity-signature", ecdsa_ok(qe_chain[0].public_key(), qe_sig, qe_body), "Intel TCB signing key")
    ident = json.loads(qe_body)
    check("qe-identity-fresh", dt.datetime.fromisoformat(ident["nextUpdate"].replace("Z", "+00:00")) > now(),
          f"id={ident['id']} nextUpdate={ident['nextUpdate']}")

    def masked(value: bytes, expected_hex: str, mask_hex: str) -> bool:
        mask = bytes.fromhex(mask_hex)
        return bytes(x & m for x, m in zip(value, mask)) == bytes(x & m for x, m in zip(bytes.fromhex(expected_hex), mask))

    check("qe-identity-match",
          qe["mrsigner"].hex() == ident["mrsigner"].lower() and qe["isvprodid"] == ident["isvprodid"]
          and masked(qe["miscselect"], ident["miscselect"], ident["miscselectMask"])
          and masked(qe["attributes"], ident["attributes"], ident["attributesMask"]),
          f"mrsigner={qe['mrsigner'].hex()[:16]}... isvprodid={qe['isvprodid']}")
    qe_status = next((lvl["tcbStatus"] for lvl in ident["tcbLevels"] if qe["isvsvn"] >= lvl["tcb"]["isvsvn"]), "Revoked")
    check("qe-tcb-status", qe_status != "Revoked", f"isvsvn={qe['isvsvn']} status={qe_status}")

    # (7) TCB info
    tcb_raw, tcb_headers = fetch(f"{PCS}/tdx/certification/v4/tcb?fmspc={fmspc}", a.collateral, a.offline)
    tcb_chain = issuer_chain(tcb_headers, "tcb-info-issuer-chain", "sgx-tcb-info-issuer-chain")
    verify_intel_chain(tcb_chain, root, "tcb-info", signer_cn=CN_TCB_SIGNING)
    tcb_body, tcb_sig = signed_body(tcb_raw, "tcbInfo")
    check("tcb-info-signature", ecdsa_ok(tcb_chain[0].public_key(), tcb_sig, tcb_body), "Intel TCB signing key")
    info = json.loads(tcb_body)
    check("tcb-info-applies", info.get("id") == "TDX" and info["fmspc"].lower() == fmspc.lower()
          and dt.datetime.fromisoformat(info["nextUpdate"].replace("Z", "+00:00")) > now(),
          f"id={info.get('id')} version={info.get('version')} fmspc={info['fmspc']} nextUpdate={info['nextUpdate']}")
    tdx_module = info.get("tdxModule") or {}
    check("tdx-module-signer", b["mrsignerseam"].hex() == tdx_module.get("mrsigner", "").lower()
          and masked(b["seam_attributes"], tdx_module.get("attributes", "00" * 8),
                     tdx_module.get("attributesMask", "ff" * 8)),
          f"mrsignerseam={b['mrsignerseam'].hex()[:16]}...")
    tee_svn = b["tee_tcb_svn"]
    module_status = "n/a"
    if tee_svn[1] > 0:
        mid = f"TDX_{tee_svn[1]:02X}"
        module = next((m for m in info.get("tdxModuleIdentities", []) if m["id"] == mid), None)
        ok = module is not None and b["mrsignerseam"].hex() == module["mrsigner"].lower()
        if module:
            module_status = next((lvl["tcbStatus"] for lvl in module["tcbLevels"]
                                  if tee_svn[0] >= lvl["tcb"]["isvsvn"]), "Revoked")
        check("tdx-module-identity", ok and module_status != "Revoked", f"{mid} status={module_status}")
    pck_comps = [sgx["tcb"][str(i)] for i in range(1, 17)]
    pcesvn = sgx["tcb"]["17"]
    start = 2 if tee_svn[1] > 0 else 0
    level = None
    for lvl in info["tcbLevels"]:
        t = lvl["tcb"]
        if all(p >= c["svn"] for p, c in zip(pck_comps, t["sgxtcbcomponents"])) and pcesvn >= t["pcesvn"] \
                and all(tee_svn[i] >= t["tdxtcbcomponents"][i]["svn"] for i in range(start, 16)):
            level = lvl
            break
    status = level["tcbStatus"] if level else "Revoked"
    check("tdx-tcb-level", status != "Revoked",
          f"status={status} tcbDate={level['tcbDate'] if level else '-'} "
          f"advisories={','.join(level.get('advisoryIDs', [])) if level else '-'} "
          f"tee_tcb_svn={tee_svn.hex()}")

    # (9) report_data binding
    rd = b["report_data"]
    served_rd = env.get("report_data")
    if isinstance(served_rd, list):
        check("served-report-data-equals-quote", bytes(served_rd) == rd, "")
    stmt = env.get("report_data_statement") or ""
    head_ok = hashlib.sha256(stmt.encode()).digest() == rd[:32]
    if a.nonce != "-":
        tail_ok = rd[32:] == bytes.fromhex(a.nonce)
        tail = "caller nonce"
    else:
        tail_ok = rd[32:] == b"\x00" * 32
        tail = "32 zero bytes (epoch)"
    check("report-data-binding", head_ok and tail_ok, f"SHA-256(statement) || {tail}")
    try:
        statement = json.loads(stmt)
    except ValueError:
        statement = {}
    note("report-data-statement", stmt)
    keyset = env.get("keyset")
    if keyset:
        digest = "sha256:" + hashlib.sha256(
            json.dumps(keyset, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
        check("keyset-digest-bound", statement.get("keyset_digest") == digest == (env.get("keyset_digest") or digest),
              f"{digest}; tls_public_keys={[k.get('spki_sha256') for k in keyset.get('tls_public_keys', [])]}")
    else:
        check("keyset-digest-bound", False, "envelope carries no keyset (required: it binds the backend TLS keys)")

    # (11) CCEL replay
    log_b64 = env.get("event_log") or ""
    if log_b64:
        try:
            replayed, records, extended = replay_ccel(base64.b64decode(log_b64 + "=" * (-len(log_b64) % 4)))
            quoted = [b[f"rtmr{i}"].hex() for i in range(4)]
            check("ccel-replay-rtmr0-3", replayed == quoted, f"{records} records, {extended} extended")
        except (ValueError, KeyError) as error:
            check("ccel-replay-rtmr0-3", False, f"malformed event log: {error}")
    else:
        check("ccel-replay-rtmr0-3", False, "no event log in the envelope")

    # (12) MRCONFIGID vs InitData
    if a.initdata_toml:
        toml = a.initdata_toml.read_bytes()
        check("mrconfigid-equals-sha384-initdata", hashlib.sha384(toml).digest() == b["mrconfigid"],
              f"sha384={hashlib.sha384(toml).hexdigest()}")

    failed = [r for r in results if r["result"] == "FAIL"]
    out = {
        "verified_at": now_iso(),
        "verdict": "FAIL" if failed else "PASS",
        "quote_sha256": quote_sha256,
        "canonical_quote_sha256": canonical_sha256,
        "trailing_zero_padding": q["zero_padding"],
        "registers": {k: b[k].hex() for k in ("mrtd", "mrconfigid", "mrowner", "mrownerconfig",
                                              "rtmr0", "rtmr1", "rtmr2", "rtmr3")},
        "tee_tcb_svn": tee_svn.hex(), "mrseam": b["mrseam"].hex(), "td_attributes": b["td_attributes"].hex(),
        "xfam": b["xfam"].hex(),
        "pck": {"ca": pck_ca, "fmspc": fmspc, "platform_instance_id": piid,
                "leaf_sha256": hashlib.sha256(leaf.public_bytes(serialization.Encoding.DER)).hexdigest(),
                "leaf_serial": f"{leaf.serial_number:x}"},
        "tcb_status": status, "qe_tcb_status": qe_status, "tdx_module_status": module_status,
        "statement": statement,
        "checks": results,
    }
    a.out.write_text(json.dumps(out, indent=1) + "\n")
    print(f"VERDICT {out['verdict']} ({len(failed)} failed)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
