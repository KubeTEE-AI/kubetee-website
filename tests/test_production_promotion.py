"""Promotion of a verified production release to the current record."""
from __future__ import annotations

import base64
from copy import deepcopy
from datetime import timedelta
import importlib.util
import json
from pathlib import Path
import sys

import jsonschema
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import production_promotion  # noqa: E402
import release_measurements  # noqa: E402

SCRIPT = ROOT / "scripts" / "promote-production-release.py"
spec = importlib.util.spec_from_file_location("promote_release_test_subject", SCRIPT)
promote_cli = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = promote_cli
spec.loader.exec_module(promote_cli)

LIVE = json.loads((ROOT / "public/.well-known/tee-measurements.json").read_text())
SCHEMA = json.loads((ROOT / "public/.well-known/tee-measurements.schema.json").read_text())
MEASUREMENT = LIVE["snp"]["launch_measurement"]["sha384"]
IMAGE = "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.9@sha256:" + "09" * 32
HOST_DATA = "0a" * 32
HOST_DATA_SHA384 = HOST_DATA + "0b" * 16
BLOB = "0c" * 32
FLEET_COMMIT = "0d" * 20
PROVENANCE = {
    "build_run": "https://github.com/KubeTEE-AI/litellm/actions/runs/123",
    "source_commit": "0e" * 20,
    "base_image": "ghcr.io/berriai/litellm-database@sha256:" + "0f" * 32,
}
CHIPS = ["c" + "1" * 127, "a" + "2" * 127, "b" + "3" * 127]
KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(1, 33)))


def key_pem():
    return KEY.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    )


def document_with_candidate(measurement=MEASUREMENT):
    # The synthetic candidate must survive retention as the real allowlist grows.
    measured_at = (
        max(release_measurements._parse_rfc3339(entry["measured_at"])
            for entry in LIVE["release_measurements"])
        + timedelta(seconds=1)
    ).isoformat().replace("+00:00", "Z")
    document = release_measurements.add_release_measurement(LIVE, {
        "image_ref": IMAGE,
        "measurement": measurement,
        "host_data": HOST_DATA,
        "measured_at": measured_at,
        "pods": ["staging-a", "staging-b", "staging-c"],
    })
    assert release_measurements.release_is_admitted(
        document, image_ref=IMAGE, measurement=measurement, host_data=HOST_DATA,
    )
    return document


def observations(**changes):
    result = []
    for index, pod in enumerate(("litellm-x-aaaaa", "litellm-x-bbbbb", "litellm-x-ccccc")):
        observation = {
            "pod": pod,
            "chip_id": CHIPS[index],
            "measurement": MEASUREMENT,
            "host_data": HOST_DATA,
            "report_sha256": f"{index + 1:02x}" * 32,
            "verified_at": f"2026-12-03T01:00:0{index}Z",
        }
        observation.update(changes.get(pod, {}))
        result.append(observation)
    return result


def promote(document=None, **changes):
    arguments = {
        "image_ref": IMAGE,
        "host_data": HOST_DATA,
        "host_data_sha384": HOST_DATA_SHA384,
        "compressed_blob_sha256": BLOB,
        "fleet_commit": FLEET_COMMIT,
        "provenance": dict(PROVENANCE),
        "observations": observations(),
        "expected_pods": 3,
    }
    arguments.update(changes)
    return production_promotion.promote(
        document_with_candidate() if document is None else document, **arguments,
    )


def test_promotion_moves_current_to_previous_and_keeps_the_allowlist():
    before = document_with_candidate()
    updated = promote(before)
    assert updated["version"] == before["version"] + 1
    assert "signature" not in updated
    assert updated["release_measurements"] == before["release_measurements"]
    assert updated["previous"] == {
        "version": before["version"],
        "not_before": before["not_before"],
        "image_ref": before["provenance"]["image_ref"],
        "source_commit": before["provenance"]["source_commit"],
        "build_run": before["provenance"]["build_run"],
        "host_data": {
            "sha384_uncompressed_initdata_toml": before["snp"]["host_data"]["sha384_uncompressed_initdata_toml"],
            "sha384_uncompressed_initdata_toml_prefix32": before["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"],
        },
    }
    assert updated["provenance"]["image_ref"] == IMAGE
    assert updated["provenance"]["amd64_manifest_digest"] == "sha256:" + "09" * 32
    assert updated["provenance"]["build_run"] == PROVENANCE["build_run"]
    assert updated["provenance"]["cosign_bundle"] == PROVENANCE["build_run"] + "/artifacts"
    assert updated["provenance"]["source_commit"] == PROVENANCE["source_commit"]
    assert updated["provenance"]["base_image"] == PROVENANCE["base_image"]
    assert updated["snp"]["images"] == {"litellm": IMAGE, "fetch-secrets": IMAGE}
    assert updated["snp"]["host_data"]["sha384_uncompressed_initdata_toml"] == "sha384:" + HOST_DATA_SHA384
    assert updated["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"] == HOST_DATA
    assert updated["snp"]["host_data"]["compressed_blob_sha256"] == "sha256:" + BLOB
    # A public link a reader can open, not one into the private Fleet repository.
    assert updated["snp"]["guest"]["agent_policy_ref"] == (
        "https://kubetee.ai/.well-known/tee-gateway-configs/" + HOST_DATA + "/initdata.toml"
    )
    # Guest launch inputs and the launch measurement are untouched.
    assert updated["snp"]["launch_measurement"] == before["snp"]["launch_measurement"]
    for key in ("kernel_sha256", "firmware_sha256", "effective_vcpus", "kernel_cmdline_sha256"):
        assert updated["snp"]["guest"][key] == before["snp"]["guest"][key]
    identity = updated["attestation"]["machine_identity"]
    assert [entry["chip_id"] for entry in identity["active"]] == sorted(CHIPS)
    assert identity["capture"] == {
        "captured_at": "2026-12-03T01:00:02Z",
        "source": "authenticated-snp-attestation-report",
        "report_sha256": "sha256:" + "03" * 32,
    }
    pods = updated["attestation"]["observed_pod_identities"]
    assert sorted(pods) == ["litellm-x-aaaaa", "litellm-x-bbbbb", "litellm-x-ccccc"]
    assert pods["litellm-x-aaaaa"]["reference"].endswith("#attestation.machine_identity.active.2")
    assert pods["litellm-x-bbbbb"]["reference"].endswith("#attestation.machine_identity.active.0")
    assert all(pod["signature_checked"] is True for pod in pods.values())
    assert updated["not_before"] == "2026-12-03T01:00:00Z"


def test_the_promoted_and_signed_document_validates_and_protects_current_and_previous():
    before = document_with_candidate()
    signed = promote_cli.measure_release.publisher.sign_record(promote(before), key_pem())
    jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker()).validate(signed)
    assert release_measurements.release_is_admitted(
        signed, image_ref=IMAGE, measurement=MEASUREMENT, host_data=HOST_DATA,
    )
    old = (before["provenance"]["image_ref"], MEASUREMENT,
           before["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"])
    # Newer measured entries cannot evict either production record.
    crowded = signed
    for index in range(7):
        crowded = release_measurements.add_release_measurement(crowded, {
            "image_ref": IMAGE.replace("test.9", f"test.{20 + index}"),
            "measurement": MEASUREMENT,
            "host_data": f"{0x40 + index:02x}" * 32,
            "measured_at": f"2026-12-04T00:00:0{index}Z",
            "pods": ["s-a", "s-b", "s-c"],
        })
    identities = {release_measurements._release_identity(entry) for entry in crowded["release_measurements"]}
    assert (IMAGE, MEASUREMENT, HOST_DATA) in identities
    assert old in identities


def test_a_release_that_is_already_current_is_reported_and_never_promoted_twice():
    updated = promote()
    assert production_promotion.is_current(updated, image_ref=IMAGE, host_data=HOST_DATA)
    with pytest.raises(ValueError, match="already the current"):
        promote(updated)


@pytest.mark.parametrize("changes, message", [
    ({"observations": observations(**{"litellm-x-bbbbb": {"host_data": "05" * 32}})}, "not the candidate"),
    ({"observations": observations()[:2]}, "expected 3 distinct"),
    ({"observations": observations(**{"litellm-x-bbbbb": {"measurement": "06" * 48}})}, "more than one launch"),
    ({"observations": observations(**{
        pod: {"measurement": "06" * 48} for pod in ("litellm-x-aaaaa", "litellm-x-bbbbb", "litellm-x-ccccc")
    })}, "launch measurement changed"),
    ({"host_data_sha384": "07" * 48}, "prefix"),
    ({"image_ref": IMAGE.replace("@sha256:", ":")}, "full LiteLLM tag"),
    ({"fleet_commit": "HEAD"}, "fleet_commit"),
    ({"provenance": {**PROVENANCE, "build_run": "https://github.com/other/repo/actions/runs/1"}}, "build_run"),
    ({"provenance": {**PROVENANCE, "base_image": "docker.io/other@sha256:" + "0f" * 32}}, "base_image"),
])
def test_refusals_happen_before_any_document_exists(changes, message):
    with pytest.raises(ValueError, match=message):
        promote(**changes)


def test_an_unsigned_tuple_cannot_become_current():
    with pytest.raises(ValueError, match="not an entry"):
        promote(deepcopy(LIVE))


def test_a_revoked_chip_cannot_become_current():
    document = document_with_candidate()
    document["attestation"]["machine_identity"]["revoked"] = [{
        "type": "amd-sev-snp-chip-id", "chip_id": CHIPS[1],
        "revoked_at": "2026-12-01T00:00:00Z", "reason": "test",
    }]
    with pytest.raises(ValueError, match="revoked"):
        promote(document)


# A release whose guest boots with another kernel command line has another
# launch measurement. The promotion may describe it only from a recomputation
# (sev-snp-measure over the published Kata firmware and kernel) that equals
# every live report, over the same firmware, kernel, vCPUs, CPU model and tool
# the signed document already names.
NEW_MEASUREMENT = "16" * 48
NEW_CMDLINE_SHA256 = "17" * 32
PODS = ("litellm-x-aaaaa", "litellm-x-bbbbb", "litellm-x-ccccc")


def _hex(value):
    return value.split(":", 1)[1]


def recomputed(**changes):
    guest, launch = LIVE["snp"]["guest"], LIVE["snp"]["launch_measurement"]
    update = {
        "launch_measurement": NEW_MEASUREMENT,
        "kernel_cmdline_sha256": NEW_CMDLINE_SHA256,
        "firmware_sha256": _hex(guest["firmware_sha256"]),
        "kernel_sha256": _hex(guest["kernel_sha256"]),
        "vcpus": guest["effective_vcpus"],
        "vcpu_type": guest["cpu_family"],
        "tool_artifact_sha256": _hex(launch["tool_artifact_sha256"]),
    }
    update.update(changes)
    return update


def new_class_observations(measurement=NEW_MEASUREMENT):
    return observations(**{pod: {"measurement": measurement} for pod in PODS})


def promote_new_class(**changes):
    arguments = {"observations": new_class_observations(), "guest_update": recomputed()}
    arguments.update(changes)
    return promote(document_with_candidate(measurement=NEW_MEASUREMENT), **arguments)


def test_a_recomputed_command_line_change_becomes_current():
    before = document_with_candidate(measurement=NEW_MEASUREMENT)
    updated = promote(before, observations=new_class_observations(), guest_update=recomputed())
    assert updated["snp"]["launch_measurement"]["sha384"] == NEW_MEASUREMENT
    assert updated["snp"]["guest"]["kernel_cmdline_sha256"] == "sha256:" + NEW_CMDLINE_SHA256
    # Only the command line and the measurement move in the launch description.
    for key, value in before["snp"]["guest"].items():
        if key not in ("kernel_cmdline_sha256", "agent_policy_ref"):
            assert updated["snp"]["guest"][key] == value, key
    for key, value in before["snp"]["launch_measurement"].items():
        if key != "sha384":
            assert updated["snp"]["launch_measurement"][key] == value, key
    assert production_promotion.is_current(updated, image_ref=IMAGE, host_data=HOST_DATA)
    assert updated["previous"]["image_ref"] == before["provenance"]["image_ref"]
    assert updated["release_measurements"] == before["release_measurements"]


def test_the_recomputed_promotion_validates_signed_and_protects_both_records():
    before = document_with_candidate(measurement=NEW_MEASUREMENT)
    updated = promote(before, observations=new_class_observations(), guest_update=recomputed())
    signed = promote_cli.measure_release.publisher.sign_record(updated, key_pem())
    jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker()).validate(signed)
    old = (before["provenance"]["image_ref"], MEASUREMENT,
           before["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"])
    crowded = signed
    for index in range(7):
        crowded = release_measurements.add_release_measurement(crowded, {
            "image_ref": IMAGE.replace("test.9", f"test.{20 + index}"),
            "measurement": NEW_MEASUREMENT,
            "host_data": f"{0x40 + index:02x}" * 32,
            "measured_at": f"2026-12-04T00:00:0{index}Z",
            "pods": ["s-a", "s-b", "s-c"],
        })
    identities = {release_measurements._release_identity(entry) for entry in crowded["release_measurements"]}
    assert (IMAGE, NEW_MEASUREMENT, HOST_DATA) in identities
    assert old in identities


def test_a_changed_measurement_without_a_recomputation_is_still_refused():
    with pytest.raises(ValueError, match="need a reviewed update"):
        promote_new_class(guest_update=None)


def test_a_recomputation_that_disagrees_with_the_live_reports_is_refused():
    with pytest.raises(ValueError, match="live reports"):
        promote_new_class(guest_update=recomputed(launch_measurement="18" * 48))


@pytest.mark.parametrize("changes", [
    {"firmware_sha256": "19" * 32},
    {"kernel_sha256": "1a" * 32},
    {"vcpus": 17},
    {"vcpu_type": "EPYC-Genoa"},
    {"tool_artifact_sha256": "1b" * 32},
])
def test_a_recomputation_over_other_launch_inputs_is_refused(changes):
    with pytest.raises(ValueError, match="only the kernel command line"):
        promote_new_class(guest_update=recomputed(**changes))


def test_a_recomputation_needs_a_changed_measurement():
    with pytest.raises(ValueError, match="unchanged"):
        promote(guest_update=recomputed(launch_measurement=MEASUREMENT))


@pytest.mark.parametrize("update", [
    {key: value for key, value in recomputed().items() if key != "kernel_cmdline_sha256"},
    {**recomputed(), "kernel_cmdline": "console=hvc0"},
    recomputed(kernel_cmdline_sha256="ZZ" * 32),
    recomputed(kernel_cmdline_sha256="sha256:" + NEW_CMDLINE_SHA256),
    recomputed(launch_measurement="16" * 47),
    recomputed(firmware_sha256="19" * 31),
    recomputed(vcpus=True),
    recomputed(vcpus="9"),
    recomputed(vcpus=0),
    recomputed(vcpu_type=""),
    "not a recomputation",
])
def test_a_malformed_recomputation_is_refused(update):
    with pytest.raises(ValueError, match="guest update"):
        promote_new_class(guest_update=update)


OTHER_LAYOUT_HOST_DATA = "1e" * 32


def same_image_layout_history():
    """Current and previous records share one image: a layout change kept the pin."""
    document = document_with_candidate()
    current_image = document["provenance"]["image_ref"]
    newest = max(release_measurements._parse_rfc3339(entry["measured_at"])
                 for entry in document["release_measurements"])
    document = release_measurements.add_release_measurement(document, {
        "image_ref": current_image,
        "measurement": MEASUREMENT,
        "host_data": OTHER_LAYOUT_HOST_DATA,
        "measured_at": (newest + timedelta(seconds=1)).isoformat().replace("+00:00", "Z"),
        "pods": ["staging-d", "staging-e", "staging-f"],
    })
    document["previous"] = {
        "version": document["version"] - 1,
        "not_before": document["not_before"],
        "image_ref": current_image,
        "source_commit": document["provenance"]["source_commit"],
        "build_run": document["provenance"]["build_run"],
        "host_data": {
            "sha384_uncompressed_initdata_toml": "sha384:" + OTHER_LAYOUT_HOST_DATA + "1f" * 16,
            "sha384_uncompressed_initdata_toml_prefix32": OTHER_LAYOUT_HOST_DATA,
        },
    }
    return document


def test_a_new_release_can_follow_a_layout_change_that_kept_the_image():
    before = same_image_layout_history()
    entries = {release_measurements._release_identity(entry): entry for entry in before["release_measurements"]}
    old_current = production_promotion._current_identity(before)
    old_previous = (before["previous"]["image_ref"], MEASUREMENT, OTHER_LAYOUT_HOST_DATA)
    assert old_current[0] == old_previous[0]
    assert release_measurements._is_protected_production_entry(entries[old_current], before)
    assert release_measurements._is_protected_production_entry(entries[old_previous], before)
    updated = promote(before)
    # The old current record becomes previous and stays protected; the record
    # before it ages out like any previous record, even though it shares the image.
    assert release_measurements._is_protected_production_entry(entries[old_current], updated)
    assert not release_measurements._is_protected_production_entry(entries[old_previous], updated)
    assert updated["release_measurements"] == before["release_measurements"]


def test_promotion_refuses_to_leave_the_old_current_entry_unprotected(monkeypatch):
    before = document_with_candidate()
    old_current = production_promotion._current_identity(before)
    protected = release_measurements._is_protected_production_entry

    def forgets_the_old_current(entry, document):
        if (document.get("version") == before["version"] + 1
                and release_measurements._release_identity(entry) == old_current):
            return False
        return protected(entry, document)

    monkeypatch.setattr(release_measurements, "_is_protected_production_entry", forgets_the_old_current)
    with pytest.raises(ValueError, match="old production entry unprotected"):
        promote(before)


def attestation(**changes):
    statement = {
        "_type": "https://in-toto.io/Statement/v0.1",
        "subject": [{"name": "ghcr.io/kubetee-ai/litellm-database", "digest": {"sha256": "09" * 32}}],
        "predicateType": "https://slsa.dev/provenance/v0.2",
        "predicate": {
            "buildType": "kubetee-litellm-overlay/v1",
            "builder": {"id": PROVENANCE["build_run"]},
            "invocation": {
                "configSource": {"uri": "git+https://github.com/KubeTEE-AI/litellm@" + PROVENANCE["source_commit"]},
                "entryPoint": ".github/workflows/build-litellm-overlay.yaml",
                "parameters": {"baseDigest": "sha256:" + "0f" * 32, "baseTag": "0.0.0", "tag": "0.0.0-test.9"},
            },
        },
    }
    for path, value in changes.items():
        target = statement
        *parents, leaf = path.split(".")
        for parent in parents:
            target = target[parent]
        target[leaf] = value
    return {
        "payloadType": "application/vnd.in-toto+json",
        "payload": base64.b64encode(json.dumps(statement).encode()).decode(),
        "signatures": [{"sig": "synthetic"}],
    }


def test_provenance_comes_from_the_verified_attestation_of_the_exact_digest():
    assert production_promotion.provenance_from_attestations(
        [attestation(), attestation()], image_ref=IMAGE,
    ) == PROVENANCE


@pytest.mark.parametrize("changes, message", [
    ({"predicate.invocation.parameters.tag": "0.0.0-test.8"}, "another image tag"),
    ({"subject": [{"name": "ghcr.io/kubetee-ai/litellm-database", "digest": {"sha256": "08" * 32}}]}, "exact candidate"),
    ({"predicate.builder.id": "https://github.com/evil/litellm/actions/runs/1"}, "builder"),
    ({"predicate.invocation.configSource.uri": "git+https://github.com/evil/litellm@" + "0e" * 20}, "configSource"),
    ({"predicateType": "https://slsa.dev/provenance/v1"}, "v0.2"),
])
def test_provenance_from_another_build_is_refused(changes, message):
    with pytest.raises(ValueError, match=message):
        production_promotion.provenance_from_attestations([attestation(**changes)], image_ref=IMAGE)


def test_disagreeing_attestations_are_refused():
    with pytest.raises(ValueError, match="disagree"):
        production_promotion.provenance_from_attestations(
            [attestation(), attestation(**{"predicate.builder.id": PROVENANCE["build_run"][:-1] + "4"})],
            image_ref=IMAGE,
        )
    with pytest.raises(ValueError, match="no verified"):
        production_promotion.provenance_from_attestations([], image_ref=IMAGE)


def test_the_collector_requires_every_pod_on_the_candidate(monkeypatch):
    reports = iter(observations() + observations())
    monkeypatch.setattr(promote_cli, "observe", lambda envelope, captured_at: envelope)
    fetched = []

    def fetch(host):
        fetched.append(host)
        return next(reports), "unused"

    result = promote_cli.collect(
        host="llm.kubetee.ai", host_data=HOST_DATA, expected_pods=3,
        deadline_seconds=60, gap_seconds=0, fetch=fetch, sleep=lambda _: None,
    )
    assert sorted(item["pod"] for item in result) == ["litellm-x-aaaaa", "litellm-x-bbbbb", "litellm-x-ccccc"]
    assert set(fetched) == {"llm.kubetee.ai"}

    stale = iter(observations(**{"litellm-x-aaaaa": {"host_data": "05" * 32}}))
    with pytest.raises(ValueError, match="not the verified candidate"):
        promote_cli.collect(
            host="llm.kubetee.ai", host_data=HOST_DATA, expected_pods=3,
            deadline_seconds=60, gap_seconds=0, fetch=lambda host: (next(stale), "t"),
            sleep=lambda _: None,
        )


def test_the_collector_retries_transport_only_until_the_deadline(monkeypatch):
    now = [0.0]

    def fetch(host):
        raise OSError("connection reset")

    def sleep(seconds):
        now[0] += 30

    with pytest.raises(ValueError, match="evidence unavailable at the deadline"):
        promote_cli.collect(
            host="llm.kubetee.ai", host_data=HOST_DATA, expected_pods=3,
            deadline_seconds=60, gap_seconds=1, fetch=fetch, clock=lambda: now[0], sleep=sleep,
        )


def _cli_key(tmp_path):
    key_document = {
        "schema": "kubetee.tee-measurements-signing-key/1",
        "key_id": "kubetee-measurements-2026-11-25",
    }
    der = KEY.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    import hashlib
    key_document["spki_der_base64url"] = base64.urlsafe_b64encode(der).decode().rstrip("=")
    key_document["spki_sha256"] = "sha256:" + hashlib.sha256(der).hexdigest()
    (tmp_path / "key.json").write_text(json.dumps(key_document))
    (tmp_path / "signing.pem").write_bytes(key_pem())
    return key_document


def _cli_argv(tmp_path):
    return [
        "promote", "--image-ref", IMAGE, "--host-data", HOST_DATA,
        "--host-data-sha384", HOST_DATA_SHA384, "--compressed-blob-sha256", BLOB,
        "--fleet-commit", FLEET_COMMIT, "--build-run", PROVENANCE["build_run"],
        "--source-commit", PROVENANCE["source_commit"], "--base-image", PROVENANCE["base_image"],
        "--public-document", str(tmp_path / "public.json"),
        "--document", str(tmp_path / "document.json"),
        "--signing-key", str(tmp_path / "key.json"),
        "--signing-key-file", str(tmp_path / "signing.pem"),
        "--result-file", str(tmp_path / "result.json"),
    ]


def test_cli_signs_once_and_reports_already_current(tmp_path, monkeypatch):
    key_document = _cli_key(tmp_path)
    signed = promote_cli.measure_release.publisher.sign_record(document_with_candidate(), key_pem())
    (tmp_path / "public.json").write_text(json.dumps(signed))
    (tmp_path / "document.json").write_text(json.dumps(signed))
    monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: observations())
    argv = _cli_argv(tmp_path)
    monkeypatch.setattr(sys, "argv", argv)
    assert promote_cli.main() == 0
    assert json.loads((tmp_path / "result.json").read_text())["action"] == "promote"
    promoted = json.loads((tmp_path / "document.json").read_text())
    promote_cli.checker.verify_document_signature(promoted, key_document)
    assert promoted["provenance"]["image_ref"] == IMAGE
    assert promoted["version"] == signed["version"] + 1

    (tmp_path / "public.json").write_text(json.dumps(promoted))
    monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: pytest.fail("no evidence needed"))
    assert promote_cli.main() == 0
    assert json.loads((tmp_path / "result.json").read_text()) == {"action": "already-current"}
    assert json.loads((tmp_path / "document.json").read_text()) == promoted

    # A refused promotion never writes the document.
    (tmp_path / "document.json").write_text(json.dumps(signed))
    (tmp_path / "public.json").write_text(json.dumps(signed))
    monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: observations()[:2])
    assert promote_cli.main() == 1
    assert json.loads((tmp_path / "document.json").read_text()) == signed


def test_cli_promotes_a_new_launch_class_only_with_its_recomputation(tmp_path, monkeypatch):
    key_document = _cli_key(tmp_path)
    signed = promote_cli.measure_release.publisher.sign_record(
        document_with_candidate(measurement=NEW_MEASUREMENT), key_pem(),
    )
    (tmp_path / "public.json").write_text(json.dumps(signed))
    (tmp_path / "document.json").write_text(json.dumps(signed))
    monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: new_class_observations())

    # Without a recomputation the changed measurement is refused, nothing written.
    monkeypatch.setattr(sys, "argv", _cli_argv(tmp_path))
    assert promote_cli.main() == 1
    assert json.loads((tmp_path / "document.json").read_text()) == signed

    (tmp_path / "guest.json").write_text(json.dumps(recomputed()))
    monkeypatch.setattr(sys, "argv", _cli_argv(tmp_path) + ["--guest-update", str(tmp_path / "guest.json")])
    assert promote_cli.main() == 0
    promoted = json.loads((tmp_path / "document.json").read_text())
    promote_cli.checker.verify_document_signature(promoted, key_document)
    assert promoted["snp"]["launch_measurement"]["sha384"] == NEW_MEASUREMENT
    assert promoted["snp"]["guest"]["kernel_cmdline_sha256"] == "sha256:" + NEW_CMDLINE_SHA256
