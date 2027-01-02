"""Withdrawal of one dropped release entry from the signed allowlist."""
from __future__ import annotations

import base64
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest
import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import release_measurements  # noqa: E402

WITHDRAW = ROOT / "scripts/withdraw-release-measurement.py"
WORKFLOW = ROOT / ".github/workflows/withdraw-release-measurement.yml"
KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(1, 33)))

MEASUREMENT = "0a" * 48
PODS = ["staging-a.example.invalid", "staging-b.example.invalid", "staging-c.example.invalid"]


def image(sequence):
    return f"ghcr.io/kubetee-ai/litellm-database:0.0.0-test.{sequence}@sha256:" + f"{sequence:02x}" * 32


def entry(sequence, host_data=None, **changes):
    value = {
        "image_ref": image(sequence),
        "measurement": MEASUREMENT,
        "host_data": host_data or f"{sequence:02x}" * 32,
        "measured_at": f"2026-12-{sequence:02d}T00:00:00Z",
        "pods": list(PODS),
    }
    value.update(changes)
    return value


CURRENT = entry(3, "c3" * 32)
PREVIOUS = entry(2, "c2" * 32)
DROPPED = entry(4, "d4" * 32)
STAGING = entry(5, "54" * 32)
ELSEWHERE = (image(7), "77" * 32)
STAGING_TUPLE = (STAGING["image_ref"], STAGING["host_data"])


def withdraw(record, entry_or_name, *, deployed=ELSEWHERE, staging=STAGING_TUPLE):
    image_ref, host_data = (
        (entry_or_name["image_ref"], entry_or_name["host_data"])
        if isinstance(entry_or_name, dict) else entry_or_name
    )
    return release_measurements.withdraw_release_measurement(
        record, image_ref=image_ref, host_data=host_data, deployed=deployed, staging=staging,
    )


def derived(sequence, host_data):
    value = entry(sequence, host_data)
    value["derivation"] = {
        "kind": release_measurements.DERIVATION_KIND,
        "staging_host_data": "5" + "a" * 63,
        "staging_measured_at": value["measured_at"],
        "derived_at": "2026-12-19T00:00:00Z",
        "fleet_repository": release_measurements.FLEET_REPOSITORY,
        "fleet_commit": "f" * 40,
        "initdata_path": release_measurements.PRODUCTION_INITDATA_PATH,
        "website_run_id": 1,
    }
    return value


EARLY = derived(6, "e6" * 32)


def document(*entries, version=30):
    return {
        "version": version,
        "provenance": {"image_ref": CURRENT["image_ref"]},
        "snp": {
            "launch_measurement": {"sha384": MEASUREMENT},
            "host_data": {"sha384_uncompressed_initdata_toml_prefix32": CURRENT["host_data"]},
        },
        "previous": {
            "image_ref": PREVIOUS["image_ref"],
            "host_data": {"sha384_uncompressed_initdata_toml_prefix32": PREVIOUS["host_data"]},
        },
        "release_measurements": list(entries or [DROPPED, STAGING, CURRENT, PREVIOUS]),
    }


def test_a_dropped_entry_is_withdrawn_and_nothing_else_changes():
    before = document()
    after, withdrawn = withdraw(before, DROPPED)
    assert withdrawn == [DROPPED]
    assert after["release_measurements"] == [STAGING, CURRENT, PREVIOUS]
    assert {k: v for k, v in after.items() if k != "release_measurements"} == {
        k: v for k, v in before.items() if k != "release_measurements"
    }
    assert before == document(), "the input must not be modified"
    assert not release_measurements.release_is_admitted(
        after, image_ref=DROPPED["image_ref"], measurement=MEASUREMENT, host_data=DROPPED["host_data"],
    )


@pytest.mark.parametrize("protected", [CURRENT, PREVIOUS])
def test_current_and_previous_production_are_never_withdrawn(protected):
    with pytest.raises(ValueError, match="current or previous production"):
        withdraw(document(), protected)


@pytest.mark.parametrize(
    "image_ref, host_data, message",
    [
        (DROPPED["image_ref"], "ee" * 32, "no signed release entry"),
        (image(9), DROPPED["host_data"], "no signed release entry"),
        ("ghcr.io/kubetee-ai/litellm-database:mutable", DROPPED["host_data"], "full LiteLLM tag"),
        (DROPPED["image_ref"], "D4" * 32, "64 lowercase"),
    ],
)
def test_unknown_or_malformed_names_are_refused(image_ref, host_data, message):
    with pytest.raises(ValueError, match=message):
        withdraw(document(), (image_ref, host_data))


def test_every_launch_measurement_of_the_name_is_withdrawn():
    # A platform upgrade gives the same release a second launch measurement.
    twin = dict(DROPPED, measurement="0b" * 48)
    after, withdrawn = withdraw(document(DROPPED, twin, STAGING, CURRENT, PREVIOUS), DROPPED)
    assert withdrawn == [DROPPED, twin]
    assert after["release_measurements"] == [STAGING, CURRENT, PREVIOUS]


def test_one_protected_launch_measurement_protects_the_name():
    twin = dict(CURRENT, measurement="0b" * 48)
    with pytest.raises(ValueError, match="current or previous production"):
        withdraw(document(twin, STAGING, CURRENT, PREVIOUS), CURRENT)


def test_the_list_is_never_emptied():
    lone = document(EARLY)
    lone["provenance"]["image_ref"] = image(8)
    with pytest.raises(ValueError, match="empty"):
        withdraw(lone, EARLY)


def test_a_derived_early_entry_is_withdrawn_and_reported_unpromoted():
    before = document(EARLY, STAGING, CURRENT, PREVIOUS)
    unpromoted = release_measurements.unpromoted_derived_entries
    assert unpromoted(before, keep=(image(9), "99" * 32)) == [EARLY]
    assert unpromoted(before, keep=(EARLY["image_ref"], EARLY["host_data"])) == []
    # Another early entry of the same image (an earlier head of the same
    # change) is an orphan too, not a sibling to stay silent about.
    assert unpromoted(before, keep=(EARLY["image_ref"], "99" * 32)) == [EARLY]
    after, withdrawn = withdraw(before, EARLY)
    assert withdrawn == [EARLY]
    assert after["release_measurements"] == [STAGING, CURRENT, PREVIOUS]


def test_a_legacy_document_without_the_array_is_refused():
    legacy = document()
    del legacy["release_measurements"]
    with pytest.raises(ValueError, match="no release_measurements"):
        withdraw(legacy, DROPPED)


def test_the_tuple_fleet_main_deploys_is_never_withdrawn():
    with pytest.raises(ValueError, match="Fleet main deploys to production"):
        withdraw(document(), DROPPED, deployed=(DROPPED["image_ref"], DROPPED["host_data"]))


def test_the_tuple_fleet_main_deploys_to_staging_is_never_withdrawn():
    with pytest.raises(ValueError, match="Fleet main deploys to staging"):
        withdraw(document(), STAGING)


def test_a_dropped_newest_measurement_is_withdrawn_once_staging_left_it():
    # Staging went back to an older, already signed release: the newest
    # measurement is the dropped one, and the older one is what staging runs.
    back = (DROPPED["image_ref"], DROPPED["host_data"])
    after, withdrawn = withdraw(document(), STAGING, staging=back)
    assert withdrawn == [STAGING]
    with pytest.raises(ValueError, match="Fleet main deploys to staging"):
        withdraw(document(), DROPPED, staging=back)


def test_the_staging_basis_of_a_remaining_production_entry_is_never_withdrawn():
    basis = entry(6, "5" + "a" * 63)
    with pytest.raises(ValueError, match="derived from it"):
        withdraw(document(EARLY, basis, STAGING, CURRENT, PREVIOUS), basis)
    after, _ = withdraw(document(EARLY, basis, STAGING, CURRENT, PREVIOUS), EARLY)
    after, withdrawn = withdraw(after, basis)
    assert withdrawn == [basis]
    assert after["release_measurements"] == [STAGING, CURRENT, PREVIOUS]


def test_the_withdrawal_record_is_validated_and_appended():
    record = release_measurements.record_withdrawal(
        {"withdrawn": []}, DROPPED, withdrawn_at="2026-12-19T00:00:00Z", request_id="w-1")
    assert release_measurements.is_withdrawn(record, host_data=DROPPED["host_data"])
    assert not release_measurements.is_withdrawn(record, host_data=STAGING["host_data"])
    for broken in ({}, {"withdrawn": {}}, {"withdrawn": [{"image_ref": "x"}]}, {"withdrawn": [], "extra": 1}):
        with pytest.raises(ValueError):
            release_measurements.validate_withdrawals(broken)


def test_the_repository_withdrawal_record_is_valid():
    release_measurements.validate_withdrawals(json.loads((ROOT / "measurements-withdrawals.json").read_text()))


# --- CLI ---------------------------------------------------------------------

def private_pem():
    return KEY.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    )


def signed(record):
    spec = importlib.util.spec_from_file_location(
        "withdrawal_test_publisher", ROOT / "scripts/publish-tee-measurements.py")
    publisher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(publisher)
    return publisher.sign_record(deepcopy(record), private_pem())


def invoke(tmp_path, public, repository, image_ref, host_data, deployed=ELSEWHERE, request_id="w-1",
           staging=STAGING_TUPLE, key=True):
    der = KEY.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    (tmp_path / "key.json").write_text(json.dumps({
        "key_id": "kubetee-measurements-2026-11-25",
        "spki_der_base64url": base64.urlsafe_b64encode(der).decode().rstrip("="),
        "spki_sha256": "sha256:" + hashlib.sha256(der).hexdigest(),
    }))
    (tmp_path / "private.pem").write_bytes(private_pem() if key else b"")
    (tmp_path / "public.json").write_text(json.dumps(public))
    (tmp_path / "repository.json").write_text(json.dumps(repository))
    if not (tmp_path / "withdrawals.json").exists():
        (tmp_path / "withdrawals.json").write_text('{"withdrawn": []}\n')
    return subprocess.run(
        [sys.executable, str(WITHDRAW), "--image-ref", image_ref, "--host-data", host_data,
         "--deployed-image-ref", deployed[0], "--deployed-host-data", deployed[1],
         "--staging-image-ref", staging[0], "--staging-host-data", staging[1],
         "--request-id", request_id, "--withdrawals", str(tmp_path / "withdrawals.json"),
         "--public-document", str(tmp_path / "public.json"),
         "--document", str(tmp_path / "repository.json"),
         "--signing-key", str(tmp_path / "key.json"),
         "--signing-key-file", str(tmp_path / "private.pem"),
         "--result-file", str(tmp_path / "result.json")],
        capture_output=True, text=True,
    )


def test_cli_signs_a_new_version_without_the_entry(tmp_path):
    live = signed(document())
    result = invoke(tmp_path, live, live, DROPPED["image_ref"], DROPPED["host_data"])
    assert result.returncode == 0, result.stderr
    written = json.loads((tmp_path / "repository.json").read_text())
    assert written["version"] == live["version"] + 1
    assert written["signature"] != live["signature"]
    assert DROPPED not in written["release_measurements"]
    assert json.loads((tmp_path / "result.json").read_text()) == {"action": "withdraw", "entries": [DROPPED]}
    rows = json.loads((tmp_path / "withdrawals.json").read_text())["withdrawn"]
    assert [(row["image_ref"], row["host_data"], row["request_id"]) for row in rows] == [
        (DROPPED["image_ref"], DROPPED["host_data"], "w-1")]
    assert rows[0]["measurement"] == MEASUREMENT


def test_cli_resumes_a_withdrawal_that_was_signed_but_never_deployed(tmp_path):
    # The first run pushed the signed revision and stopped before the deploy:
    # the repository copy and the record have the withdrawal, the public
    # document does not. The second run signs nothing and lets the deploy run.
    public = signed(document())
    first = invoke(tmp_path, public, public, DROPPED["image_ref"], DROPPED["host_data"])
    assert first.returncode == 0, first.stderr
    pushed = json.loads((tmp_path / "repository.json").read_text())
    record = (tmp_path / "withdrawals.json").read_text()
    again = invoke(tmp_path, public, pushed, DROPPED["image_ref"], DROPPED["host_data"],
                   request_id="w-2", key=False)
    assert again.returncode == 0, again.stderr
    assert json.loads((tmp_path / "result.json").read_text()) == {"action": "already-withdrawn", "entries": []}
    assert json.loads((tmp_path / "repository.json").read_text()) == pushed
    assert (tmp_path / "withdrawals.json").read_text() == record


def test_cli_does_not_resume_a_withdrawal_that_was_never_recorded(tmp_path):
    public = signed(document())
    repository = signed(document(STAGING, CURRENT, PREVIOUS, version=31))
    result = invoke(tmp_path, public, repository, DROPPED["image_ref"], DROPPED["host_data"])
    assert result.returncode == 1
    assert "no signed release entry" in result.stderr
    assert not (tmp_path / "result.json").exists()


def test_cli_withdraws_only_an_entry_that_is_public(tmp_path):
    public = signed(document(STAGING, CURRENT, PREVIOUS))
    repository = signed(document(version=31))
    result = invoke(tmp_path, public, repository, DROPPED["image_ref"], DROPPED["host_data"])
    assert result.returncode == 1
    assert "no signed release entry" in result.stderr
    assert not (tmp_path / "result.json").exists()


def test_cli_refuses_a_repository_copy_older_than_the_public_document(tmp_path):
    public = signed(document(version=31))
    repository = signed(document(version=30))
    result = invoke(tmp_path, public, repository, DROPPED["image_ref"], DROPPED["host_data"])
    assert result.returncode == 1
    assert "older" in result.stderr
    assert json.loads((tmp_path / "repository.json").read_text()) == repository


def test_cli_refuses_a_tampered_public_document(tmp_path):
    live = signed(document())
    tampered = deepcopy(live)
    tampered["release_measurements"].pop(0)
    result = invoke(tmp_path, tampered, live, STAGING["image_ref"], STAGING["host_data"])
    assert result.returncode == 1
    assert "signature" in result.stderr
    assert not (tmp_path / "result.json").exists()


def test_cli_refuses_current_production(tmp_path):
    live = signed(document())
    result = invoke(tmp_path, live, live, CURRENT["image_ref"], CURRENT["host_data"])
    assert result.returncode == 1
    assert "current or previous production" in result.stderr
    assert json.loads((tmp_path / "repository.json").read_text()) == live


def test_cli_refuses_the_tuple_fleet_main_deploys(tmp_path):
    live = signed(document())
    result = invoke(tmp_path, live, live, DROPPED["image_ref"], DROPPED["host_data"],
                    deployed=(DROPPED["image_ref"], DROPPED["host_data"]))
    assert result.returncode == 1
    assert "Fleet main deploys" in result.stderr
    assert json.loads((tmp_path / "repository.json").read_text()) == live
    assert json.loads((tmp_path / "withdrawals.json").read_text()) == {"withdrawn": []}


def test_cli_refuses_the_tuple_fleet_main_deploys_to_staging(tmp_path):
    live = signed(document())
    result = invoke(tmp_path, live, live, STAGING["image_ref"], STAGING["host_data"])
    assert result.returncode == 1
    assert "Fleet main deploys to staging" in result.stderr
    assert json.loads((tmp_path / "repository.json").read_text()) == live


def test_cli_refuses_a_malformed_request_id(tmp_path):
    live = signed(document())
    result = invoke(tmp_path, live, live, DROPPED["image_ref"], DROPPED["host_data"], request_id="a b")
    assert result.returncode == 1
    assert "request_id" in result.stderr


# --- workflow contract -------------------------------------------------------

def test_workflow_is_a_human_dispatch_that_signs_once_and_reads_back():
    document = yaml.safe_load(WORKFLOW.read_text())
    on = document.get("on", document.get(True))
    assert set(on) == {"workflow_dispatch"}
    deployed = document["jobs"]["deployed"]
    assert deployed["environment"] == "fleet-kubetee-read"
    assert "TEE_MEASUREMENTS_SIGNING_KEY" not in yaml.safe_dump(deployed)
    assert "--main-tuple" in yaml.safe_dump(deployed)
    for name in ("staging_image_ref", "staging_host_data", "read_at"):
        assert deployed["outputs"][name], name
    # The reviewer sees what the approval is for before giving it.
    request, *_, shown = deployed["steps"]
    for name in ("WITHDRAW_HOST_DATA", "WITHDRAW_IMAGE_REF", "REQUEST_ID"):
        assert f'[[ "${name}" =~ ^' in request["run"], name
    assert shown["name"] == "What the reviewer is asked to approve"
    assert "$GITHUB_STEP_SUMMARY" in shown["run"]
    for name in ("$WITHDRAW_IMAGE_REF", "$WITHDRAW_HOST_DATA"):
        assert name in shown["run"], name
    approve = document["jobs"]["approve"]
    assert approve["needs"] == "deployed" and "if" not in approve
    assert approve["environment"] == "measurements-signing"
    assert "concurrency" not in approve and "secrets." not in yaml.safe_dump(approve)
    job = document["jobs"]["withdraw"]
    assert job["needs"] == ["deployed", "approve"] and "if" not in job
    assert job["environment"] == "staging-release-signing"
    withdraw_step = next(step for step in job["steps"] if step["name"] == "Withdraw and sign")["run"]
    for flag in ("--deployed-image-ref", "--deployed-host-data", "--staging-image-ref",
                 "--staging-host-data", "--request-id", "--withdrawals"):
        assert flag in withdraw_step
    commit = next(step for step in job["steps"] if step["name"] == "Commit and publish only the signed record")
    assert "measurements-withdrawals.json" in commit["run"]
    assert job["concurrency"]["group"] == "measure-release-publication"
    keyed = [step["name"] for step in job["steps"] if "TEE_MEASUREMENTS_SIGNING_KEY" in yaml.safe_dump(step)]
    assert keyed == ["Withdraw and sign"]
    names = [step["name"] for step in job["steps"]]
    assert names.index("Refuse any ref but main and malformed inputs") < names.index("Withdraw and sign")
    assert names.index("Withdraw and sign") < names.index("Commit and publish only the signed record")
    assert names.index("Refuse a stale reading of Fleet main") < names.index("Withdraw and sign")
    assert names[-1] == "Read back the public withdrawal before declaring success"
    # A resumed withdrawal signs and commits nothing, but deploys and reads back.
    conditions = {step["name"]: step.get("if") for step in job["steps"]}
    signed_only = "steps.withdraw.outputs.action == 'withdraw'"
    assert conditions["Commit and publish only the signed record"] == signed_only
    assert conditions["Deploy the signed record through GitHub Pages"] is None
    assert conditions["The signed file no longer admits the entry"] is None
    assert conditions[names[-1]] is None
    for step in job["steps"] + deployed["steps"]:
        assert "${{ inputs." not in step.get("run", ""), step["name"]
        uses = step.get("uses")
        if uses:
            assert "@" in uses and len(uses.split("@", 1)[1].split()[0]) == 40, uses
    assert "--require-hashes" in WORKFLOW.read_text()
    assert "continue-on-error" not in WORKFLOW.read_text()
