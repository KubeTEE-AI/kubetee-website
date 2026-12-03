"""Verify-only post-rollout check of every production replica."""
from __future__ import annotations

import base64
import hashlib
import importlib.util
from pathlib import Path
import sys

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import synthetic_snp_evidence  # noqa: E402

SCRIPT = ROOT / "scripts/verify-release.py"
spec = importlib.util.spec_from_file_location("verify_release_test_subject", SCRIPT)
verify_release = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = verify_release
spec.loader.exec_module(verify_release)

IMAGE = "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.9@sha256:" + "09" * 32
OLD_IMAGE = "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.8@sha256:" + "08" * 32
MEASUREMENT = "01" * 48
HOST_DATA = "02" * 32
OLD_HOST_DATA = "03" * 32
STAGING_HOST_DATA = "04" * 32


def entry(image_ref, host_data, measured_at="2026-12-03T00:00:00Z"):
    return {"image_ref": image_ref, "measurement": MEASUREMENT, "host_data": host_data,
            "measured_at": measured_at, "pods": ["a-1", "a-2", "a-3"]}


DOCUMENT = {"version": 3, "release_measurements": [
    entry(IMAGE, HOST_DATA), entry(IMAGE, STAGING_HOST_DATA), entry(OLD_IMAGE, OLD_HOST_DATA),
]}


def envelope(pod, measurement=MEASUREMENT, host_data=HOST_DATA, tamper=False):
    document = synthetic_snp_evidence.synthetic_v2_envelope()
    document["pod"] = pod
    raw = bytearray(base64.b64decode(document["evidence"]["snp"]["raw_report"]))
    raw[0x90:0xC0] = bytes.fromhex(measurement)
    raw[0xC0:0xE0] = bytes.fromhex(host_data)
    signature = synthetic_snp_evidence.chain().vcek_key.sign(
        bytes(raw[:0x2A0]), ec.ECDSA(hashes.SHA384())
    )
    r, s = utils.decode_dss_signature(signature)
    raw[0x2A0:0x2A0 + 72] = r.to_bytes(72, "little")
    raw[0x2A0 + 72:0x2A0 + 144] = s.to_bytes(72, "little")
    if tamper:
        raw[0xC0] ^= 0xFF
    document["evidence"]["snp"]["raw_report"] = base64.b64encode(raw).decode()
    document["evidence"]["snp"]["raw_report_sha256"] = hashlib.sha256(raw).hexdigest()
    return document


@pytest.fixture(autouse=True)
def synthetic_chain(monkeypatch):
    synthetic_snp_evidence.trust_synthetic_ark(verify_release.measure_release.publisher, monkeypatch)


def verifier(**changes):
    arguments = {"image_ref": IMAGE, "host_data": HOST_DATA, "expected_pods": 3, "settle_samples": 3}
    arguments.update(changes)
    return verify_release.ReleaseVerifier(DOCUMENT, **arguments)


def drive(subject, envelopes, deadline=100):
    queue = list(envelopes)
    now = [0.0]

    def fetch(_host):
        if not queue:
            now[0] = deadline + 1
            raise OSError("no more synthetic reports")
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item, "2026-12-03T00:00:00Z"

    verify_release.run(subject, host="llm.kubetee.ai", deadline_seconds=deadline, gap_seconds=0,
                       fetch=fetch, clock=lambda: now[0], sleep=lambda _s: None)


def test_rollout_converges_on_the_signed_candidate_across_old_signed_pods():
    subject = verifier()
    drive(subject, [
        envelope("old-1", host_data=OLD_HOST_DATA), envelope("new-1"),
        OSError("transient"), envelope("old-2", host_data=OLD_HOST_DATA),
        envelope("new-2"), envelope("new-3"), envelope("new-1"), envelope("new-2"),
    ])
    assert sorted(subject.candidate_pods) == ["new-1", "new-2", "new-3"]


def test_an_unsigned_tuple_fails_at_once():
    with pytest.raises(verify_release.VerificationFailure, match="unsigned tuple"):
        drive(verifier(), [envelope("new-1"), envelope("rogue", host_data="05" * 32)])


def test_a_staging_tuple_on_the_production_host_is_not_the_candidate_and_never_settles():
    with pytest.raises(verify_release.VerificationFailure, match="did not converge|unavailable"):
        drive(verifier(), [envelope("staging-x", host_data=STAGING_HOST_DATA)] * 3)


def test_the_candidate_host_data_with_an_unlisted_measurement_fails():
    with pytest.raises(verify_release.VerificationFailure, match="unsigned tuple"):
        drive(verifier(), [envelope("new-1", measurement="06" * 48)])


def test_a_pod_that_leaves_the_candidate_tuple_fails():
    with pytest.raises(verify_release.VerificationFailure, match="reported the candidate and later"):
        drive(verifier(), [envelope("new-1"), envelope("new-1", host_data=OLD_HOST_DATA)])


def test_an_unauthenticated_report_fails_without_retry():
    with pytest.raises(verify_release.VerificationFailure, match="failed verification"):
        drive(verifier(), [envelope("new-1", tamper=True), envelope("new-2")])


def test_too_few_candidate_pods_fail_at_the_deadline():
    with pytest.raises(verify_release.VerificationFailure, match="did not converge|unavailable"):
        drive(verifier(), [envelope("new-1"), envelope("new-2")] * 4)


def test_an_unsigned_candidate_cannot_be_verified():
    with pytest.raises(verify_release.VerificationFailure, match="no signed release entry"):
        verifier(host_data="05" * 32)


@pytest.mark.parametrize(
    "changes",
    [{"image_ref": "ghcr.io/kubetee-ai/litellm-database:latest"}, {"host_data": "AB" * 32},
     {"expected_pods": 0}, {"settle_samples": 0}],
)
def test_malformed_inputs_are_refused(changes):
    with pytest.raises(ValueError):
        verifier(**changes)


def test_verifier_reads_no_signing_key_and_writes_nothing():
    text = SCRIPT.read_text()
    for forbidden in ("TEE_MEASUREMENTS_SIGNING_KEY", "sign_record", "publish_release_entries",
                      "write_text", "git push"):
        assert forbidden not in text
