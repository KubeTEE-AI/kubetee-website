from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import release_measurements  # noqa: E402
import synthetic_snp_evidence  # noqa: E402

SCRIPT = ROOT / "scripts" / "measure-release.py"
spec = importlib.util.spec_from_file_location("measure_release_test_subject", SCRIPT)
measure_release = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = measure_release
spec.loader.exec_module(measure_release)

IMAGE = "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.1@sha256:" + "03" * 32
HOST_DATA = "02" * 32
MEASUREMENT = "01" * 48
OTHER_MEASUREMENT = "04" * 48


def envelope(pod, measurement=MEASUREMENT, host_data=HOST_DATA):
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
    document["evidence"]["snp"]["raw_report"] = base64.b64encode(raw).decode()
    document["evidence"]["snp"]["raw_report_sha256"] = hashlib.sha256(raw).hexdigest()
    return document


@pytest.fixture(autouse=True)
def synthetic_chain(monkeypatch):
    synthetic_snp_evidence.trust_synthetic_ark(measure_release.publisher, monkeypatch)


def captures(*documents):
    return [
        (document, f"2099-01-01T00:00:0{index}Z")
        for index, document in enumerate(documents)
    ]


def test_three_authenticated_pods_with_the_same_identity_make_one_entry():
    entries = measure_release.entries_from_captures(
        captures(envelope("test-a"), envelope("test-b"), envelope("test-c")),
        image_ref=IMAGE,
        expected_host_data=HOST_DATA,
        expected_pod_count=3,
    )
    assert entries == [{
        "image_ref": IMAGE,
        "measurement": MEASUREMENT,
        "host_data": HOST_DATA,
        "measured_at": "2099-01-01T00:00:02Z",
        "pods": ["test-a", "test-b", "test-c"],
    }]
    release_measurements.accepted_release_entries({"release_measurements": entries})


def test_different_node_launch_classes_make_separate_allowlist_entries():
    entries = measure_release.entries_from_captures(
        captures(envelope("test-a"), envelope("test-b", OTHER_MEASUREMENT), envelope("test-c")),
        image_ref=IMAGE,
        expected_host_data=HOST_DATA,
        expected_pod_count=3,
    )
    assert len(entries) == 2
    assert entries[0]["measurement"] == MEASUREMENT
    assert entries[0]["pods"] == ["test-a", "test-c"]
    assert entries[1]["measurement"] == OTHER_MEASUREMENT
    assert entries[1]["pods"] == ["test-b"]


def test_fewer_than_the_expected_three_pods_fails_closed():
    with pytest.raises(ValueError, match="expected 3 distinct pods"):
        measure_release.entries_from_captures(
            captures(envelope("test-a"), envelope("test-b")),
            image_ref=IMAGE,
            expected_host_data=HOST_DATA,
            expected_pod_count=3,
        )


def test_a_report_from_another_initdata_release_is_rejected():
    with pytest.raises(ValueError, match="host_data"):
        measure_release.entries_from_captures(
            captures(envelope("test-a", host_data="05" * 32), envelope("test-b"), envelope("test-c")),
            image_ref=IMAGE,
            expected_host_data=HOST_DATA,
            expected_pod_count=3,
        )


def test_one_pod_cannot_claim_two_launch_identities():
    with pytest.raises(ValueError, match="conflicting measurements"):
        measure_release.entries_from_captures(
            captures(envelope("test-a"), envelope("test-a", OTHER_MEASUREMENT)),
            image_ref=IMAGE,
            expected_host_data=HOST_DATA,
            expected_pod_count=1,
        )


def test_new_signed_revision_adds_candidate_without_rewriting_production_current():
    document = json.loads((ROOT / "public/.well-known/tee-measurements.json").read_text())
    current_provenance = json.loads(json.dumps(document["provenance"]))
    current_snp = json.loads(json.dumps(document["snp"]))
    entries = measure_release.entries_from_captures(
        captures(envelope("test-a"), envelope("test-b"), envelope("test-c")),
        image_ref=IMAGE,
        expected_host_data=HOST_DATA,
        expected_pod_count=3,
    )
    published = measure_release.publish_release_entries(
        document,
        entries,
        Ed25519PrivateKey.from_private_bytes(bytes(range(1, 33))).private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )
    assert published["version"] == document["version"] + 1
    assert published["provenance"] == current_provenance
    assert published["snp"] == current_snp
    assert published["signature"] != document["signature"]
    assert release_measurements.release_is_admitted(
        published, image_ref=IMAGE, measurement=MEASUREMENT, host_data=HOST_DATA
    )


def test_the_collector_ignores_previous_release_reports_during_the_rollout():
    """A stale report must not poison the capture set for later attempts."""
    import types
    reports = iter([
        (envelope("old-a", host_data="05" * 32), "2099-01-01T00:00:00Z"),
        (envelope("test-a"), "2099-01-01T00:00:01Z"),
        (envelope("old-b", host_data="05" * 32), "2099-01-01T00:00:02Z"),
        (envelope("test-b"), "2099-01-01T00:00:03Z"),
        (envelope("test-c"), "2099-01-01T00:00:04Z"),
    ])
    args = types.SimpleNamespace(
        evidence_host="staging.example.invalid", image_ref=IMAGE, host_data=HOST_DATA,
        expected_pods=3, deadline_seconds=60, gap_seconds=0,
    )
    entries = measure_release.collect_entries(
        args, fetch=lambda host: next(reports), sleep=lambda _: None,
    )
    assert entries == [{
        "image_ref": IMAGE,
        "measurement": MEASUREMENT,
        "host_data": HOST_DATA,
        "measured_at": "2099-01-01T00:00:04Z",
        "pods": ["test-a", "test-b", "test-c"],
    }]


def test_the_collector_never_accepts_a_smaller_set_at_the_deadline():
    import types
    now = [0.0]
    reports = iter([(envelope("test-a"), "2099-01-01T00:00:00Z")]
                   + [(envelope("old-a", host_data="05" * 32), "2099-01-01T00:00:01Z")] * 10)

    def sleep(seconds):
        now[0] += 30

    args = types.SimpleNamespace(
        evidence_host="staging.example.invalid", image_ref=IMAGE, host_data=HOST_DATA,
        expected_pods=3, deadline_seconds=60, gap_seconds=1,
    )
    with pytest.raises(RuntimeError, match="no complete 3-pod candidate evidence set"):
        measure_release.collect_entries(
            args, fetch=lambda host: next(reports), clock=lambda: now[0], sleep=sleep,
        )


@pytest.mark.parametrize("image_ref, host_data, withdrawn", [
    (IMAGE, HOST_DATA, True),
    # The evidence proves host_data and never the name in the request: another
    # tag or digest beside a withdrawn host_data is the same guest.
    (IMAGE.replace("test.1", "test.2"), HOST_DATA, True),
    (IMAGE, "0f" * 32, False),
])
def test_a_withdrawn_release_is_refused_before_any_evidence_is_collected(
        tmp_path, monkeypatch, capsys, image_ref, host_data, withdrawn):
    row = {
        "image_ref": image_ref, "host_data": host_data,
        "measurement": MEASUREMENT, "withdrawn_at": "2026-12-19T00:00:00Z", "request_id": "w-1",
    }
    record = tmp_path / "withdrawals.json"
    record.write_text(json.dumps({"withdrawn": [row]}))
    collected = []

    def collect(args):
        collected.append(args.host_data)
        raise RuntimeError("stop here")

    monkeypatch.setattr(measure_release, "collect_entries", collect)
    monkeypatch.setenv("TEE_MEASUREMENTS_SIGNING_KEY", "unused")
    monkeypatch.setattr(sys, "argv", [
        "measure-release.py", "--image-ref", IMAGE, "--host-data", HOST_DATA,
        "--evidence-host", "staging.example.invalid", "--withdrawals", str(record),
    ])
    assert measure_release.main() == 1
    assert collected == ([] if withdrawn else [HOST_DATA])
    assert ("withdrawn before" in capsys.readouterr().err) is withdrawn


def test_the_repository_record_is_read_by_default():
    assert "measurements-withdrawals.json" in SCRIPT.read_text()
