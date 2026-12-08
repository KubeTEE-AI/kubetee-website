#!/usr/bin/env python3
"""Mutation tests: every tampered input must FAIL at the check that guards it.

  test_mutations.py <capture-dir> <collateral-dir> <initdata.toml> <manifest.json>

Runs offline against the committed collateral. Each case copies the capture or
the collateral, changes one thing, and asserts the verifier's verdict is FAIL
with the named check failing (verify_tdx_capture.py), or that
make_v4_entries.py refuses the record. Exit 1 if any case does not fail as
expected, or if the untouched capture does not PASS.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

TOOLS = Path(__file__).resolve().parent
VERIFIER = TOOLS / "verify_tdx_capture.py"
CAPTURE, COLLATERAL, INITDATA, MANIFEST = (Path(p).resolve() for p in sys.argv[1:5])
ENVELOPE = json.loads((CAPTURE / "envelope.json").read_text())
NONCE = json.loads((CAPTURE / "headers.json").read_text())["request"]["x-kubetee-nonce"]
RAW = base64.b64decode(ENVELOPE["quote"] + "=" * (-len(ENVELOPE["quote"]) % 4))
PADDING = len(RAW) - 636 - int.from_bytes(RAW[632:636], "little")
BODY = 48
failures: list[str] = []


def run(envelope: dict, collateral: Path, nonce: str = NONCE, padding: int = PADDING) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        env_path, out = Path(tmp) / "envelope.json", Path(tmp) / "out.json"
        env_path.write_text(json.dumps(envelope))
        proc = subprocess.run([sys.executable, "-I", str(VERIFIER), str(env_path), nonce, str(collateral),
                               str(out), "--initdata-toml", str(INITDATA), "--offline",
                               "--accept-zero-padding", str(padding)],
                              capture_output=True, text=True)
        if "Traceback" in proc.stderr:
            return {"verdict": "CRASH", "checks": [], "stderr": proc.stderr[-400:]}
        return json.loads(out.read_text())


def expect_fail(name: str, result: dict, check: str) -> None:
    failed = [c["check"] for c in result.get("checks", []) if c["result"] == "FAIL"]
    ok = result.get("verdict") == "FAIL" and check in failed
    print(f"{'ok  ' if ok else 'MISS'} {name}: verdict={result.get('verdict')} failed={failed}")
    if not ok:
        failures.append(name)


def with_quote(mutate) -> dict:
    q = bytearray(RAW)
    mutate(q)
    return dict(ENVELOPE, quote=base64.b64encode(bytes(q)).decode())


def flip(offset: int):
    def mutate(q: bytearray) -> None:
        q[offset] ^= 0x01
    return mutate


def collateral_copy(tmp: Path) -> Path:
    target = tmp / "collateral"
    shutil.copytree(COLLATERAL, target)
    return target


def cache_entry(collateral: Path, url_part: str) -> tuple[Path, Path]:
    for meta in collateral.glob("*.json"):
        if url_part in json.loads(meta.read_text())["url"]:
            return meta.with_suffix(".bin"), meta
    raise SystemExit(f"no cached collateral for {url_part}")


def load_make_entries():
    spec = importlib.util.spec_from_file_location("make_v4_entries", TOOLS / "make_v4_entries.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    baseline = run(ENVELOPE, COLLATERAL)
    print(f"{'ok  ' if baseline['verdict'] == 'PASS' else 'MISS'} untouched capture: verdict={baseline['verdict']}")
    if baseline["verdict"] != "PASS":
        failures.append("untouched capture")

    # Earlier mutations (register, QE report, nonce, statement, event log).
    expect_fail("mrtd byte flipped", run(with_quote(flip(BODY + 136)), COLLATERAL), "quote-signature")
    expect_fail("rtmr2 byte flipped", run(with_quote(flip(BODY + 424)), COLLATERAL), "quote-signature")
    qe_report_at = 636 + 128 + 6
    expect_fail("QE report byte flipped", run(with_quote(flip(qe_report_at + 10)), COLLATERAL), "qe-report-signature")
    expect_fail("wrong nonce", run(ENVELOPE, COLLATERAL, nonce="00" * 32), "report-data-binding")
    expect_fail("statement edited", run(dict(ENVELOPE, report_data_statement=ENVELOPE["report_data_statement"]
                                             .replace('"purpose"', '"purpos"')), COLLATERAL), "report-data-binding")
    log = base64.b64decode(ENVELOPE["event_log"] + "=" * (-len(ENVELOPE["event_log"]) % 4))
    expect_fail("event log truncated", run(dict(ENVELOPE, event_log=base64.b64encode(log[:len(log) // 2]).decode()),
                                           COLLATERAL), "ccel-replay-rtmr0-3")

    # B2: TD attributes with DEBUG set.
    def debug(q: bytearray) -> None:
        q[BODY + 120] |= 0x01
    expect_fail("TD attributes DEBUG set", run(with_quote(debug), COLLATERAL), "td-attributes-not-debug")

    # B5: no keyset.
    expect_fail("envelope without keyset", run({k: v for k, v in ENVELOPE.items() if k != "keyset"}, COLLATERAL),
                "keyset-digest-bound")

    # B6: padding.
    def nonzero_pad(q: bytearray) -> None:
        q[-1] = 0x01
    expect_fail("non-zero trailing byte", run(with_quote(nonzero_pad), COLLATERAL), "evidence-well-formed")
    expect_fail("one extra zero byte", run(with_quote(lambda q: q.extend(b"\x00")), COLLATERAL),
                "evidence-well-formed")
    expect_fail("padding not declared", run(ENVELOPE, COLLATERAL, padding=0), "evidence-well-formed")

    # Invalid attestation key (not a P-256 point): a FAIL, never a traceback.
    def bad_key(q: bytearray) -> None:
        q[636 + 64:636 + 128] = b"\xff" * 64
    expect_fail("attestation key not on the curve", run(with_quote(bad_key), COLLATERAL), "attestation-key-valid")

    with tempfile.TemporaryDirectory() as tmp:
        # B1: a different, self-signed "Intel SGX Root CA" in the collateral cache.
        collateral = collateral_copy(Path(tmp))
        root_bin, _ = cache_entry(collateral, "RootCA.cer")
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Intel SGX Root CA"),
                          x509.NameAttribute(x509.NameOID.ORGANIZATION_NAME, "Intel Corporation")])
        now = dt.datetime.now(dt.timezone.utc)
        fake = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(1).not_valid_before(now - dt.timedelta(days=1))
                .not_valid_after(now + dt.timedelta(days=30)).sign(key, hashes.SHA256()))
        root_bin.write_bytes(fake.public_bytes(serialization.Encoding.DER))
        expect_fail("root CA replaced", run(ENVELOPE, collateral), "intel-root-ca-pinned")

    with tempfile.TemporaryDirectory() as tmp:
        # B4: TCB info whose issuer chain is a valid Intel chain with the wrong signer (PCK Platform CA).
        collateral = collateral_copy(Path(tmp))
        _, crl_meta = cache_entry(collateral, "pckcrl")
        _, tcb_meta = cache_entry(collateral, "/tdx/certification/v4/tcb")
        crl_chain = json.loads(crl_meta.read_text())["headers"]["sgx-pck-crl-issuer-chain"]
        tcb = json.loads(tcb_meta.read_text())
        for header in ("tcb-info-issuer-chain", "sgx-tcb-info-issuer-chain"):
            if header in tcb["headers"]:
                tcb["headers"][header] = crl_chain
        tcb_meta.write_text(json.dumps(tcb))
        expect_fail("TCB info signed by a non-TCB-signing cert", run(ENVELOPE, collateral), "tcb-info-signer-subject")
        assert urllib.parse.unquote(crl_chain)  # header stays URL-encoded PEM

    # B3 / B7: make_v4_entries refuses tampered or non-UpToDate verification.json.
    make = load_make_entries()
    manifest = json.loads(MANIFEST.read_text())
    record = next(r for r in manifest for c in r["captures"]
                  if (MANIFEST.parent / c["envelope"]).resolve().parent == CAPTURE)
    capture = next(c for c in record["captures"] if (MANIFEST.parent / c["envelope"]).resolve().parent == CAPTURE)
    toml = INITDATA.read_bytes()
    verification = json.loads((CAPTURE / "verification.json").read_text())
    cases = {
        "verification.json quote_sha256 tampered": {"quote_sha256": "sha256:" + "00" * 32},
        "verification.json rtmr0 tampered": {"registers": dict(verification["registers"], rtmr0="00" * 48)},
        "TCB status OutOfDate": {"tcb_status": "OutOfDate"},
        "QE TCB status OutOfDate": {"qe_tcb_status": "OutOfDate"},
        "TDX module status OutOfDate": {"tdx_module_status": "OutOfDate"},
    }
    _, _, problems = make.check_capture(MANIFEST.parent, capture, toml)
    print(f"{'ok  ' if not problems else 'MISS'} make_v4_entries accepts the untouched capture: {problems}")
    if problems:
        failures.append("make_v4_entries untouched")
    for name, change in cases.items():
        with tempfile.TemporaryDirectory() as tmp:
            tampered = Path(tmp) / "verification.json"
            tampered.write_text(json.dumps(dict(verification, **change)))
            case = dict(capture, verification=str(tampered))
            _, _, problems = make.check_capture(MANIFEST.parent, case, toml)
            print(f"{'ok  ' if problems else 'MISS'} make_v4_entries refuses: {name}: {problems}")
            if not problems:
                failures.append(name)

    print(f"\n{len(failures)} case(s) did not fail as expected: {failures}" if failures else "\nall mutations fail closed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
