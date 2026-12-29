"""Admission rules for production entries derived from staging measurements."""
from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import jsonschema
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import production_derivation  # noqa: E402
import release_measurements  # noqa: E402

LIVE = ROOT / "public/.well-known/tee-measurements.json"
SCHEMA = ROOT / "public/.well-known/tee-measurements.schema.json"
DERIVE = ROOT / "scripts/derive-production-release.py"
KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(1, 33)))

IMAGE = "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.7@sha256:" + "07" * 32
OTHER_IMAGE = "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.8@sha256:" + "08" * 32
MEASUREMENT = "0a" * 48
OTHER_MEASUREMENT = "0b" * 48
STAGING_HOST_DATA = "0c" * 32
PRODUCTION_HOST_DATA = "0d" * 32
FLEET_COMMIT = "0e" * 20
PODS = ["staging-a.example.invalid", "staging-b.example.invalid", "staging-c.example.invalid"]


def staging_entry(**changes):
    entry = {
        "image_ref": IMAGE,
        "measurement": MEASUREMENT,
        "host_data": STAGING_HOST_DATA,
        "measured_at": "2026-12-03T11:58:45Z",
        "pods": list(PODS),
    }
    entry.update(changes)
    return entry


def document(*entries, version=20):
    return {"version": version, "release_measurements": list(entries or [staging_entry()])}


def request(**changes):
    arguments = {
        "image_ref": IMAGE,
        "requested_host_data": PRODUCTION_HOST_DATA,
        "recomputed_image_ref": IMAGE,
        "recomputed_host_data": PRODUCTION_HOST_DATA,
        "measurement": None,
        "fleet_commit": FLEET_COMMIT,
        "recomputed_fleet_commit": FLEET_COMMIT,
        "fleet_commit_on_main": True,
        "website_run_id": 4242,
        "derived_at": "2026-12-03T13:00:00Z",
    }
    arguments.update(changes)
    return arguments


def plan(public=None, repository=None, **changes):
    public = document() if public is None else public
    repository = deepcopy(public) if repository is None else repository
    return production_derivation.plan(public, repository, **request(**changes))


def test_staging_measured_image_gets_a_production_entry_with_provenance():
    action, entry = plan()
    assert action == "sign"
    assert entry == {
        "image_ref": IMAGE,
        "measurement": MEASUREMENT,
        "host_data": PRODUCTION_HOST_DATA,
        "measured_at": "2026-12-03T11:58:45Z",
        "pods": PODS,
        "derivation": {
            "kind": "production-initdata-from-staging-measurement",
            "staging_host_data": STAGING_HOST_DATA,
            "staging_measured_at": "2026-12-03T11:58:45Z",
            "fleet_repository": "pamanseau/fleet-kubetee",
            "fleet_commit": FLEET_COMMIT,
            "initdata_path": "infrastructure/kubetee/infrastructure/litellm/production/initdata-litellm.toml",
            "website_run_id": 4242,
            "derived_at": "2026-12-03T13:00:00Z",
        },
    }
    updated = release_measurements.add_release_measurement(document(), entry)
    assert release_measurements.release_is_admitted(
        updated, image_ref=IMAGE, measurement=MEASUREMENT, host_data=PRODUCTION_HOST_DATA
    )


@pytest.mark.parametrize(
    ("public", "changes", "message"),
    [
        (document(staging_entry(image_ref=OTHER_IMAGE)), {}, "no directly measured entry"),
        (document(staging_entry()), {"image_ref": OTHER_IMAGE, "recomputed_image_ref": OTHER_IMAGE},
         "no directly measured entry"),
        (document(staging_entry()), {"measurement": OTHER_MEASUREMENT}, "no directly measured entry"),
        (document(staging_entry(pods=PODS[:2])), {}, "at least 3 pods"),
        (document(staging_entry(), staging_entry(measurement=OTHER_MEASUREMENT, host_data="0f" * 32)),
         {}, "several measured launch classes"),
        (document(), {"requested_host_data": "0f" * 32}, "does not equal the host_data recomputed"),
        (document(), {"recomputed_host_data": "0f" * 32}, "does not equal the host_data recomputed"),
        (document(), {"recomputed_image_ref": OTHER_IMAGE}, "recomputed image_ref differs"),
        (document(), {"recomputed_fleet_commit": "0f" * 20}, "another Fleet commit"),
        (document(), {"fleet_commit_on_main": False}, "not on pamanseau/fleet-kubetee main"),
        (document(), {"fleet_commit_on_main": "true"}, "not on pamanseau/fleet-kubetee main"),
    ],
    ids=(
        "missing-staging-entry", "different-image", "different-measurement",
        "too-few-staging-pods", "ambiguous-launch-class", "dispatcher-host-data-mismatch",
        "recomputed-host-data-mismatch", "recomputed-image-mismatch", "recomputed-commit-mismatch",
        "fleet-commit-not-on-main", "on-main-must-be-boolean",
    ),
)
def test_refusals_produce_no_entry(public, changes, message):
    with pytest.raises(ValueError, match=message):
        plan(public, **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"image_ref": "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.7"},
        {"image_ref": "example.invalid/other:1@sha256:" + "07" * 32},
        {"requested_host_data": "0D" * 32},
        {"requested_host_data": "0d" * 16},
        {"recomputed_host_data": None},
        {"measurement": "0a" * 32},
        {"fleet_commit": "0e" * 10},
        {"fleet_commit": "main"},
        {"website_run_id": 0},
        {"website_run_id": True},
        {"website_run_id": "4242"},
        {"derived_at": "yesterday"},
    ],
)
def test_malformed_inputs_produce_no_entry(changes):
    with pytest.raises(ValueError):
        plan(**changes)


def test_a_derived_entry_cannot_seed_another_derivation():
    _, derived = plan()
    public = document(derived)
    with pytest.raises(ValueError, match="no directly measured entry"):
        plan(public, recomputed_host_data="0f" * 32, requested_host_data="0f" * 32)


def test_an_exact_tuple_already_signed_needs_no_new_signature():
    existing = staging_entry(host_data=PRODUCTION_HOST_DATA, measured_at="2026-12-01T22:42:47Z")
    action, entry = plan(document(staging_entry(), existing))
    assert action == "already-admitted"
    assert entry == existing


def test_a_production_host_data_equal_to_staging_signs_nothing_new():
    action, entry = plan(recomputed_host_data=STAGING_HOST_DATA, requested_host_data=STAGING_HOST_DATA)
    assert (action, entry) == ("already-admitted", staging_entry())
    with pytest.raises(ValueError, match="already carries this host_data"):
        production_derivation.production_entry(
            staging_entry(), host_data=STAGING_HOST_DATA, fleet_commit=FLEET_COMMIT,
            website_run_id=1, derived_at="2026-12-03T13:00:00Z",
        )


def test_the_repository_copy_must_not_be_older_than_the_public_document():
    with pytest.raises(ValueError, match="older than the public document"):
        plan(document(version=20), document(version=19))


def test_the_staging_entry_must_be_public_not_only_in_the_repository():
    with pytest.raises(ValueError, match="no directly measured entry"):
        plan(document(staging_entry(image_ref=OTHER_IMAGE)), document(staging_entry(), version=21))


def test_live_candidate_29_derives_the_predicted_production_tuple():
    live = json.loads(LIVE.read_text())
    image = (
        "ghcr.io/kubetee-ai/litellm-database:1.110.2-kubetee.29"
        "@sha256:aac5260385e8976e013c592298facc4767f0242bcb96451ad90d8cf825b71e54"
    )
    production = "bd78dea08eb90c76eb1cabd83d1b97417f5f057d49627bf61de08dfd47b538e1"
    # Keep this test independent of later publications: drop a signed .29
    # production entry and restore the .29 staging entry if it aged out. Date
    # the restored basis just after the newest live entry, or retention drops
    # the derived entry as soon as a newer release is published.
    newest = max(
        datetime.strptime(existing["measured_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        for existing in live["release_measurements"]
    )
    staging_29 = {
        "image_ref": image,
        "measurement": (
            "20f0e183b7844cc835118d804699ab8b6cdab297414d8f54d70331378ff0d7fd"
            "d8a7548a0253ba561bec21e13a0dcc67"
        ),
        "host_data": "a34e7ab2a5e071c7d9c5b2b7296ec3353ab298a79b106191e2d69a364179c610",
        "measured_at": (newest + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pods": ["litellm-75b8c6d988-7dfm8", "litellm-75b8c6d988-ptvtk", "litellm-bd4bcbfc9-fs79f"],
    }
    live["release_measurements"] = [
        existing for existing in live["release_measurements"]
        if existing["image_ref"] != image
    ] + [staging_29]
    action, entry = production_derivation.plan(live, deepcopy(live), **request(
        image_ref=image, recomputed_image_ref=image,
        requested_host_data=production, recomputed_host_data=production,
    ))
    assert action == "sign"
    assert entry["measurement"] == (
        "20f0e183b7844cc835118d804699ab8b6cdab297414d8f54d70331378ff0d7fd"
        "d8a7548a0253ba561bec21e13a0dcc67"
    )
    assert entry["derivation"]["staging_host_data"] == (
        "a34e7ab2a5e071c7d9c5b2b7296ec3353ab298a79b106191e2d69a364179c610"
    )
    updated = release_measurements.add_release_measurement(live, entry)
    validator = jsonschema.Draft202012Validator(
        json.loads(SCHEMA.read_text()), format_checker=jsonschema.FormatChecker()
    )
    assert list(validator.iter_errors(updated)) == []
    assert release_measurements.release_is_admitted(
        updated, image_ref=image, measurement=entry["measurement"], host_data=production,
    )
    # The current production tuple stays admitted during the rollout.
    assert release_measurements.release_is_admitted(
        updated, image_ref=live["provenance"]["image_ref"],
        measurement=live["snp"]["launch_measurement"]["sha384"],
        host_data=live["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"],
    )


@pytest.mark.parametrize(
    "probe",
    [
        lambda d: d.pop("fleet_commit"),
        lambda d: d.update(kind="measured-in-production"),
        lambda d: d.update(fleet_repository="KubeTEE-AI/fleet-kubetee"),
        lambda d: d.update(initdata_path="litellm/staging/initdata-litellm.toml"),
        lambda d: d.update(staging_host_data="0D" * 32),
        lambda d: d.update(staging_measured_at="2026-12-03T12:00:00Z"),
        lambda d: d.update(website_run_id=-1),
        lambda d: d.update(raw_report="SYNTHETIC-TEST-ONLY"),
    ],
    ids=("missing-field", "kind", "repository", "path", "host-data", "measured-at",
         "run-id", "extra-field"),
)
def test_readers_and_schema_reject_malformed_provenance(request, probe):
    _, entry = plan()
    probe(entry["derivation"])
    with pytest.raises(ValueError):
        release_measurements.accepted_release_entries({"release_measurements": [entry]})
    if request.node.callspec.id == "measured-at":
        return  # cross-field equality is enforced by readers, not expressible in the schema
    live = json.loads(LIVE.read_text())
    live["release_measurements"].insert(0, entry)
    validator = jsonschema.Draft202012Validator(
        json.loads(SCHEMA.read_text()), format_checker=jsonschema.FormatChecker()
    )
    assert not validator.is_valid(live)


def derived(sequence, derived_at):
    measured = staging_entry(
        image_ref=IMAGE.replace("test.7", f"test.{sequence}"),
        measured_at=f"2026-11-{sequence:02d}T00:00:00Z",
    )
    action, entry = production_derivation.plan(
        document(measured), document(measured),
        **request(
            image_ref=measured["image_ref"], recomputed_image_ref=measured["image_ref"],
            requested_host_data=f"{sequence:02x}" * 32, recomputed_host_data=f"{sequence:02x}" * 32,
            derived_at=derived_at,
        ),
    )
    assert action == "sign"
    return entry


def test_retention_keeps_the_two_newest_production_entries_beyond_five():
    first = derived(1, "2026-11-01T01:00:00Z")
    second = derived(2, "2026-11-02T01:00:00Z")
    third = derived(3, "2026-11-03T01:00:00Z")
    newer = [
        staging_entry(
            image_ref=IMAGE.replace("test.7", f"test.{sequence}"),
            host_data=f"{sequence:02x}" * 32,
            measured_at=f"2026-12-{sequence:02d}T00:00:00Z",
        )
        for sequence in range(10, 15)
    ]
    state = {"release_measurements": [first, second, *newer[:4]]}
    state = release_measurements.add_release_measurement(state, third)
    state = release_measurements.add_release_measurement(state, newer[4])
    kept = state["release_measurements"]
    assert kept[:5] == list(reversed(newer))
    assert third in kept and second in kept
    assert first not in kept


def held_release(sequence):
    """A staging measurement and the early production entry derived from it."""
    image = f"ghcr.io/kubetee-ai/litellm-database:0.0.0-test.{sequence}@sha256:" + f"{sequence:02x}" * 32
    staging = staging_entry(
        image_ref=image, host_data=f"{0x50 + sequence:02x}" * 32,
        measured_at=f"2026-12-{sequence:02d}T00:00:00Z",
    )
    early = production_derivation.production_entry(
        staging, host_data=f"{0xd0 + sequence:02x}" * 32, fleet_commit=FLEET_COMMIT,
        website_run_id=sequence, derived_at=f"2026-12-{sequence:02d}T01:00:00Z",
    )
    return staging, early


def test_retention_keeps_a_release_that_rolled_but_was_never_promoted():
    # Release 3 rolled, its promotion was refused, so the current record still
    # names release 1. Releases held after it must not push it out: production
    # runs it, and nothing in the document says so.
    basis, current = held_release(1)
    state = {
        "release_measurements": [basis, current],
        "provenance": {"image_ref": current["image_ref"]},
        "snp": {
            "launch_measurement": {"sha384": current["measurement"]},
            "host_data": {"sha384_uncompressed_initdata_toml_prefix32": current["host_data"]},
        },
    }
    live = held_release(3)
    for sequence in range(3, 12):
        for added in held_release(sequence):
            state = release_measurements.add_release_measurement(state, added)
    assert all(entry in state["release_measurements"] for entry in (basis, current, *live))


def test_retention_keeps_the_staging_basis_of_every_kept_production_entry():
    # Production stays on release 1 while four later releases are measured on
    # staging, each with an early production entry, and none is promoted. A
    # configuration change that keeps release 1's image must still derive.
    staging, production = held_release(1)
    held = {
        "version": 20,
        "provenance": {"image_ref": production["image_ref"]},
        "snp": {
            "launch_measurement": {"sha384": production["measurement"]},
            "host_data": {"sha384_uncompressed_initdata_toml_prefix32": production["host_data"]},
        },
        "release_measurements": [production, staging],
    }
    for sequence in range(2, 6):
        for entry in held_release(sequence):
            held = release_measurements.add_release_measurement(held, entry)
    kept = held["release_measurements"]
    assert production in kept
    assert staging in kept
    assert production_derivation.staging_basis(held, image_ref=production["image_ref"]) == staging
    for entry in kept:
        if release_measurements.is_derived(entry):
            assert production_derivation.staging_basis(held, image_ref=entry["image_ref"])
    # Still bounded: once a later release is current, the ones it overtook age
    # out, each with the staging entry no kept production entry needs.
    promoted = held_release(5)[1]
    held["provenance"]["image_ref"] = promoted["image_ref"]
    held["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"] = promoted["host_data"]
    for entry in held_release(6):
        held = release_measurements.add_release_measurement(held, entry)
    kept = held["release_measurements"]
    assert promoted in kept
    assert not any(entry in kept for entry in held_release(2))
    assert len(kept) <= 9


def b64url(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def signed(record):
    publisher = load_publisher()
    return publisher.sign_record(deepcopy(record), private_pem())


def private_pem():
    return KEY.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def load_publisher():
    spec = importlib.util.spec_from_file_location(
        "derivation_test_publisher", ROOT / "scripts/publish-tee-measurements.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def invoke(tmp_path, public, repository, *extra, **changes):
    der = KEY.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    (tmp_path / "key.json").write_text(json.dumps({
        "key_id": "kubetee-measurements-2026-11-25",
        "spki_der_base64url": b64url(der),
        "spki_sha256": "sha256:" + hashlib.sha256(der).hexdigest(),
    }))
    (tmp_path / "private.pem").write_bytes(private_pem())
    (tmp_path / "public.json").write_text(json.dumps(public))
    (tmp_path / "repository.json").write_text(json.dumps(repository))
    values = {
        "--image-ref": IMAGE, "--host-data": PRODUCTION_HOST_DATA,
        "--fleet-commit": FLEET_COMMIT, "--recomputed-image-ref": IMAGE,
        "--recomputed-host-data": PRODUCTION_HOST_DATA,
        "--recomputed-fleet-commit": FLEET_COMMIT, "--fleet-commit-on-main": "true",
        "--website-run-id": "4242",
    }
    values.update(changes)
    argv = [sys.executable, str(DERIVE), "--public-document", str(tmp_path / "public.json"),
            "--document", str(tmp_path / "repository.json"),
            "--signing-key", str(tmp_path / "key.json"),
            "--signing-key-file", str(tmp_path / "private.pem"),
            "--result-file", str(tmp_path / "result.json")]
    for name, value in values.items():
        argv += [name, value]
    return subprocess.run(argv + list(extra), capture_output=True, text=True)


def test_cli_signs_a_new_revision_with_the_derived_entry(tmp_path):
    live = signed(document())
    result = invoke(tmp_path, live, live)
    assert result.returncode == 0, result.stderr
    written = json.loads((tmp_path / "repository.json").read_text())
    assert written["version"] == live["version"] + 1
    assert written["signature"] != live["signature"]
    assert json.loads((tmp_path / "result.json").read_text())["action"] == "sign"
    assert release_measurements.release_is_admitted(
        written, image_ref=IMAGE, measurement=MEASUREMENT, host_data=PRODUCTION_HOST_DATA
    )


def test_cli_asks_for_the_deploy_of_an_entry_that_was_signed_but_never_published(tmp_path):
    # The first run pushed the signed revision and stopped before the deploy.
    public = signed(document())
    first = invoke(tmp_path, public, public)
    assert first.returncode == 0, first.stderr
    pushed = json.loads((tmp_path / "repository.json").read_text())
    again = invoke(tmp_path, public, pushed)
    assert again.returncode == 0, again.stderr
    assert json.loads((tmp_path / "result.json").read_text())["action"] == "deploy"
    assert json.loads((tmp_path / "repository.json").read_text()) == pushed
    done = invoke(tmp_path, pushed, pushed)
    assert done.returncode == 0, done.stderr
    assert json.loads((tmp_path / "result.json").read_text())["action"] == "already-admitted"


def test_cli_warns_about_an_orphaned_early_entry_of_the_same_image(tmp_path):
    orphan = production_derivation.production_entry(
        staging_entry(), host_data="9d" * 32, fleet_commit=FLEET_COMMIT,
        website_run_id=1, derived_at="2026-12-04T00:00:00Z",
    )
    live = signed(document(staging_entry(), orphan))
    result = invoke(tmp_path, live, live)
    assert result.returncode == 0, result.stderr
    warnings = [line for line in result.stdout.splitlines() if line.startswith("::warning ")]
    assert len(warnings) == 1
    assert IMAGE in warnings[0] and "9d" * 32 in warnings[0]


def withdrawn_record(tmp_path):
    path = tmp_path / "withdrawals.json"
    path.write_text(json.dumps({"withdrawn": [{
        "image_ref": IMAGE, "host_data": PRODUCTION_HOST_DATA, "measurement": MEASUREMENT,
        "withdrawn_at": "2026-12-19T00:00:00Z", "request_id": "w-1",
    }]}))
    return str(path)


def test_cli_refuses_to_sign_a_withdrawn_entry_again(tmp_path):
    live = signed(document())
    result = invoke(tmp_path, live, live, "--withdrawals", withdrawn_record(tmp_path))
    assert result.returncode == 1
    assert "withdrawn before" in result.stderr
    assert json.loads((tmp_path / "repository.json").read_text()) == live
    assert not (tmp_path / "result.json").exists()


def test_cli_signs_a_withdrawn_entry_only_with_allow_withdrawn(tmp_path):
    live = signed(document())
    result = invoke(tmp_path, live, live, "--withdrawals", withdrawn_record(tmp_path), "--allow-withdrawn")
    assert result.returncode == 0, result.stderr
    assert json.loads((tmp_path / "result.json").read_text())["action"] == "sign"


@pytest.mark.parametrize(
    "changes",
    [
        {"--host-data": "0f" * 32},
        {"--fleet-commit-on-main": "false"},
        {"--recomputed-fleet-commit": "0f" * 20},
        {"--website-run-id": "01"},
        {"--image-ref": OTHER_IMAGE, "--recomputed-image-ref": OTHER_IMAGE},
        {"--image-ref": "not-an-image"},
    ],
)
def test_cli_refusals_leave_the_document_unchanged_and_write_no_payload(tmp_path, changes):
    live = signed(document())
    result = invoke(tmp_path, live, live, **changes)
    assert result.returncode == 1
    assert "REFUSED" in result.stderr
    assert json.loads((tmp_path / "repository.json").read_text()) == live
    assert not (tmp_path / "result.json").exists()


def test_cli_refuses_an_unsigned_or_tampered_public_document(tmp_path):
    live = signed(document())
    tampered = deepcopy(live)
    tampered["release_measurements"][0]["pods"] = PODS + ["staging-d.example.invalid"]
    result = invoke(tmp_path, tampered, live)
    assert result.returncode == 1
    assert "signature" in result.stderr
    assert not (tmp_path / "result.json").exists()


# --- a production change signed before its pull request is merged ------------

def test_a_pull_request_head_recomputed_off_main_is_signed():
    action, entry = plan(fleet_commit_on_main=False, fleet_pull_request=17, recomputed_pull_request=17)
    assert action == "sign"
    assert entry["derivation"]["fleet_commit"] == FLEET_COMMIT
    assert set(entry["derivation"]) == release_measurements._DERIVATION_FIELDS


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"fleet_commit_on_main": False}, "not on pamanseau/fleet-kubetee main"),
        ({"fleet_commit_on_main": False, "fleet_pull_request": 17}, "another pull request"),
        ({"fleet_commit_on_main": False, "fleet_pull_request": 17, "recomputed_pull_request": 18},
         "another pull request"),
        ({"fleet_commit_on_main": True, "fleet_pull_request": 17, "recomputed_pull_request": 17},
         "not yet on main"),
        ({"fleet_commit_on_main": True, "recomputed_pull_request": 17}, "not requested"),
        ({"fleet_commit_on_main": False, "fleet_pull_request": 0, "recomputed_pull_request": 0}, "positive"),
        ({"fleet_commit_on_main": False, "fleet_pull_request": True, "recomputed_pull_request": True},
         "positive"),
    ],
)
def test_pull_request_provenance_must_agree_with_the_recomputation(changes, message):
    with pytest.raises(ValueError, match=message):
        plan(**changes)


def test_cli_signs_a_pull_request_head(tmp_path):
    live = signed(document())
    result = invoke(tmp_path, live, live, **{
        "--fleet-commit-on-main": "false", "--fleet-pull-request": "17", "--recomputed-pull-request": "17",
    })
    assert result.returncode == 0, result.stderr
    written = json.loads((tmp_path / "repository.json").read_text())
    assert release_measurements.release_is_admitted(
        written, image_ref=IMAGE, measurement=MEASUREMENT, host_data=PRODUCTION_HOST_DATA
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"--fleet-commit-on-main": "false", "--fleet-pull-request": "17", "--recomputed-pull-request": ""},
        {"--fleet-commit-on-main": "false", "--fleet-pull-request": "017", "--recomputed-pull-request": "017"},
        {"--fleet-commit-on-main": "maybe"},
    ],
)
def test_cli_refuses_inconsistent_pull_request_provenance(tmp_path, changes):
    live = signed(document())
    result = invoke(tmp_path, live, live, **changes)
    assert result.returncode == 1
    assert "REFUSED" in result.stderr
    assert not (tmp_path / "result.json").exists()


NEWEST = ROOT / "scripts/newest-staging-measurement.py"


@pytest.mark.parametrize("entries, expected", [
    ([staging_entry()], MEASUREMENT),
    # After a platform upgrade the same release is measured again: the newest
    # measurement counts, in whatever order the entries stand.
    ([staging_entry(), staging_entry(measurement=OTHER_MEASUREMENT, measured_at="2026-12-29T00:00:00Z")],
     OTHER_MEASUREMENT),
    # Another image never counts.
    ([staging_entry(image_ref=OTHER_IMAGE)], ""),
])
def test_the_newest_staging_measurement_of_an_image(tmp_path, entries, expected):
    live = signed(document(*entries))
    invoke(tmp_path, live, live)
    result = subprocess.run(
        [sys.executable, str(NEWEST), "--image-ref", IMAGE, "--document", str(tmp_path / "public.json"),
         "--signing-key", str(tmp_path / "key.json")], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout == expected + "\n"


def test_the_newest_staging_measurement_is_read_from_a_signed_document_only(tmp_path):
    live = signed(document())
    invoke(tmp_path, live, live)
    tampered = deepcopy(live)
    tampered["release_measurements"][0]["measurement"] = OTHER_MEASUREMENT
    (tmp_path / "public.json").write_text(json.dumps(tampered))
    result = subprocess.run(
        [sys.executable, str(NEWEST), "--image-ref", IMAGE, "--document", str(tmp_path / "public.json"),
         "--signing-key", str(tmp_path / "key.json")], capture_output=True, text=True)
    assert result.returncode == 1
    assert result.stdout == ""


@pytest.mark.parametrize("entries", [
    # Measured while the replicas ran on two platforms: neither has enough pods.
    [staging_entry(pods=PODS[:2]), staging_entry(measurement=OTHER_MEASUREMENT, pods=PODS[2:])],
    [staging_entry(), staging_entry(measurement=OTHER_MEASUREMENT, measured_at="2026-12-29T00:00:00Z",
                                    pods=PODS[:2])],
])
def test_an_unfinished_newest_measurement_is_an_error_not_an_older_answer(entries):
    with pytest.raises(ValueError, match="measure staging again"):
        production_derivation.newest_staging_measurement(document(*entries), image_ref=IMAGE)


def test_two_newest_measurements_at_once_name_none():
    both = document(staging_entry(), staging_entry(measurement=OTHER_MEASUREMENT))
    with pytest.raises(ValueError, match="several"):
        production_derivation.newest_staging_measurement(both, image_ref=IMAGE)
