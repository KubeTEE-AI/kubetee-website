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
import kata_releases  # noqa: E402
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


def is_current(document, **changes):
    return production_promotion.is_current(
        document, **{"image_ref": IMAGE, "host_data": HOST_DATA, "measurement": MEASUREMENT, **changes})


def ends_differently(value):
    """The same value but for its last hex digit."""
    return value[:-1] + ("0" if value[-1] != "0" else "1")


def document_with_candidate(measurement=MEASUREMENT, base=LIVE):
    # The synthetic candidate must survive retention as the real allowlist grows.
    measured_at = (
        max(release_measurements._parse_rfc3339(entry["measured_at"])
            for entry in base["release_measurements"])
        + timedelta(seconds=1)
    ).isoformat().replace("+00:00", "Z")
    document = release_measurements.add_release_measurement(base, {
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
    assert is_current(updated)
    with pytest.raises(ValueError, match="already the current"):
        promote(updated)


def test_a_release_on_another_launch_measurement_is_not_the_current_record():
    updated = promote()
    assert not is_current(updated, measurement=NEW_MEASUREMENT)
    # Not even one that only ends differently.
    assert not is_current(updated, measurement=ends_differently(MEASUREMENT))
    assert not is_current(updated, host_data=ends_differently(HOST_DATA))
    assert not is_current(updated, image_ref=ends_differently(IMAGE))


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
NEW_CMDLINE = 'dm-mod.create="dm-verity,,,ro,0 8 verity 1 /dev/vda1 /dev/vda2" root=/dev/dm-0 kata.test=new console=hvc0'
NEW_CMDLINE_SHA256 = production_promotion.kernel_cmdline_sha256(NEW_CMDLINE)
# The command line of the current record in the tests below. They put its hash
# into the document under test, so they hold whatever the live document says.
CURRENT_CMDLINE = 'dm-mod.create="dm-verity,,,ro,0 8 verity 1 /dev/vda1 /dev/vda2" root=/dev/dm-0 kata.test=current console=hvc0'
CURRENT_CMDLINE_SHA256 = production_promotion.kernel_cmdline_sha256(CURRENT_CMDLINE)
PODS = ("litellm-x-aaaaa", "litellm-x-bbbbb", "litellm-x-ccccc")


def _hex(value):
    return value.split(":", 1)[1]


def recomputed(**changes):
    guest, launch = LIVE["snp"]["guest"], LIVE["snp"]["launch_measurement"]
    update = {
        "kata_version": guest["kata_version"],
        "launch_measurement": NEW_MEASUREMENT,
        "kernel_cmdline": NEW_CMDLINE,
        "kernel_cmdline_sha256": NEW_CMDLINE_SHA256,
        "firmware_sha256": _hex(guest["firmware_sha256"]),
        "kernel_sha256": _hex(guest["kernel_sha256"]),
        "vcpus": guest["effective_vcpus"],
        "vcpu_type": guest["cpu_family"],
        "tool_artifact_sha256": _hex(launch["tool_artifact_sha256"]),
    }
    update.update(changes)
    return update


def restated(**changes):
    """A recomputation of the current measurement from the current command line."""
    return recomputed(**{
        "launch_measurement": MEASUREMENT,
        "kernel_cmdline": CURRENT_CMDLINE,
        "kernel_cmdline_sha256": CURRENT_CMDLINE_SHA256,
        **changes,
    })


def committed_to_current_cmdline(document, *, published):
    """The document with its guest block committed to CURRENT_CMDLINE."""
    document = deepcopy(document)
    document.pop("signature", None)
    guest = document["snp"]["guest"]
    guest["kernel_cmdline_sha256"] = "sha256:" + CURRENT_CMDLINE_SHA256
    guest["kernel_cmdline_terminator"] = "nul"
    guest.pop("kernel_cmdline", None)
    if published:
        guest["kernel_cmdline"] = CURRENT_CMDLINE
    return document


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
    # The command line itself is published next to its hash.
    assert updated["snp"]["guest"]["kernel_cmdline"] == NEW_CMDLINE
    assert updated["snp"]["guest"]["kernel_cmdline_terminator"] == "nul"
    # Only the command line and the measurement move in the launch description.
    for key, value in before["snp"]["guest"].items():
        if key not in ("kernel_cmdline", "kernel_cmdline_sha256", "kernel_cmdline_terminator", "agent_policy_ref"):
            assert updated["snp"]["guest"][key] == value, key
    for key, value in before["snp"]["launch_measurement"].items():
        if key != "sha384":
            assert updated["snp"]["launch_measurement"][key] == value, key
    assert is_current(updated, measurement=NEW_MEASUREMENT)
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


def test_a_recomputation_for_an_unchanged_measurement_must_restate_the_command_line():
    # Another command line cannot give the same measurement: the recomputation
    # is wrong or was made for another release.
    with pytest.raises(ValueError, match="unchanged"):
        promote(guest_update=recomputed(launch_measurement=MEASUREMENT))


def test_a_promotion_that_restates_the_command_line_publishes_it():
    before = committed_to_current_cmdline(document_with_candidate(), published=False)
    updated = promote(before, guest_update=restated())
    guest = updated["snp"]["guest"]
    assert guest["kernel_cmdline"] == CURRENT_CMDLINE
    assert guest["kernel_cmdline_sha256"] == "sha256:" + CURRENT_CMDLINE_SHA256
    assert guest["kernel_cmdline_terminator"] == "nul"
    assert updated["snp"]["launch_measurement"] == before["snp"]["launch_measurement"]
    signed = promote_cli.measure_release.publisher.sign_record(updated, key_pem())
    jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker()).validate(signed)


def test_a_promotion_without_a_recomputation_keeps_the_published_command_line():
    before = committed_to_current_cmdline(document_with_candidate(), published=True)
    updated = promote(before)
    assert updated["snp"]["guest"]["kernel_cmdline"] == CURRENT_CMDLINE
    assert updated["snp"]["guest"]["kernel_cmdline_sha256"] == "sha256:" + CURRENT_CMDLINE_SHA256


def test_a_new_command_line_replaces_the_published_one_together_with_its_hash():
    before = committed_to_current_cmdline(
        document_with_candidate(measurement=NEW_MEASUREMENT), published=True,
    )
    updated = promote(before, observations=new_class_observations(), guest_update=recomputed())
    assert updated["snp"]["guest"]["kernel_cmdline"] == NEW_CMDLINE
    assert updated["snp"]["guest"]["kernel_cmdline_sha256"] == "sha256:" + NEW_CMDLINE_SHA256
    production_promotion.check_kernel_cmdline(updated)


def test_a_published_command_line_that_does_not_match_its_hash_stops_every_promotion():
    before = committed_to_current_cmdline(document_with_candidate(), published=True)
    before["snp"]["guest"]["kernel_cmdline"] = CURRENT_CMDLINE + " extra=1"
    with pytest.raises(ValueError, match="does not hash"):
        promote(before)
    before = committed_to_current_cmdline(document_with_candidate(), published=True)
    before["snp"]["guest"]["kernel_cmdline_terminator"] = "none"
    with pytest.raises(ValueError, match="terminating NUL"):
        promote(before)


def test_the_repository_document_publishes_only_a_command_line_that_matches_its_hash():
    production_promotion.check_kernel_cmdline(LIVE)
    guest = LIVE["snp"]["guest"]
    if "kernel_cmdline" in guest:
        production_promotion.check_publishable_kernel_cmdline(guest["kernel_cmdline"])
        assert guest["kernel_cmdline_sha256"] == "sha256:" + production_promotion.kernel_cmdline_sha256(
            guest["kernel_cmdline"]
        )


@pytest.mark.parametrize("cmdline, named", [
    ("console=hvc0 agent.aa_kbc_params=cc_kbc::https://user:hunter2@kbs.example.invalid", "user information"),
    ("console=hvc0 registry=docker://robot@registry.example.invalid/image", "user information"),
    ("console=hvc0 agent.registry_password=hunter2", "'agent.registry_password'"),
    ("console=hvc0 kbs_token=abc", "'kbs_token'"),
    ("console=hvc0 API-KEY=abc", "'API-KEY'"),
    ("console=hvc0 luks.secret=abc", "'luks.secret'"),
])
def test_a_command_line_that_looks_like_it_carries_a_credential_is_never_published(cmdline, named):
    with pytest.raises(ValueError, match="published") as refused:
        production_promotion.check_publishable_kernel_cmdline(cmdline)
    assert named in str(refused.value)
    # The refusal names the parameter, never its value.
    assert "hunter2" not in str(refused.value) and "abc" not in str(refused.value)
    update = recomputed(
        kernel_cmdline=cmdline, kernel_cmdline_sha256=production_promotion.kernel_cmdline_sha256(cmdline),
    )
    with pytest.raises(ValueError, match="guest update kernel_cmdline is refused"):
        promote_new_class(guest_update=update)


def test_an_ordinary_guest_command_line_is_publishable():
    production_promotion.check_publishable_kernel_cmdline(
        "tsc=reliable no_timer_check rcupdate.rcu_expedited=1 i8042.direct=1 cryptomgr.notests "
        "root=/dev/dm-0 dm-mod.create=\"dm-verity,,,ro,0 190464 verity 1 PARTUUID=98475355-01 "
        "PARTUUID=98475355-02 4096 4096 23808 0 sha256 " + "ab" * 32 + " " + "cd" * 32 + "\" "
        "kata.extension.coco.verity_params=root_hash=" + "ef" * 32 + ",salt=" + "01" * 32 + " "
        "agent.aa_kbc_params=cc_kbc::https://kbs.kubetee.ai agent.guest_components_rest_api=attestation "
        "console=hvc0"
    )


@pytest.mark.parametrize("update", [
    {key: value for key, value in recomputed().items() if key != "kernel_cmdline_sha256"},
    {key: value for key, value in recomputed().items() if key != "kernel_cmdline"},
    {**recomputed(), "note": "an unknown field"},
    # A command line that is not the one the hash names.
    {**recomputed(), "kernel_cmdline": "console=hvc0"},
    recomputed(kernel_cmdline=["console=hvc0"]),
    recomputed(kernel_cmdline=""),
    recomputed(kernel_cmdline="console=hvc0\nroot=/dev/vda1"),
    recomputed(kernel_cmdline="x" * 2048),
    recomputed(kernel_cmdline_sha256="ZZ" * 32),
    recomputed(kernel_cmdline_sha256="sha256:" + NEW_CMDLINE_SHA256),
    recomputed(launch_measurement="16" * 47),
    recomputed(firmware_sha256="19" * 31),
    recomputed(vcpus=True),
    recomputed(vcpus="9"),
    recomputed(vcpus=0),
    recomputed(vcpu_type=""),
    {key: value for key, value in recomputed().items() if key != "kata_version"},
    recomputed(kata_version=""),
    recomputed(kata_version=450),
    recomputed(kata_version="4.5.0/../4.4.0"),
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
    assert json.loads((tmp_path / "result.json").read_text()) == {
        "action": "promote", "version": signed["version"] + 1, "measurement": MEASUREMENT,
    }
    promoted = json.loads((tmp_path / "document.json").read_text())
    promote_cli.checker.verify_document_signature(promoted, key_document)
    assert promoted["provenance"]["image_ref"] == IMAGE
    assert promoted["version"] == signed["version"] + 1

    (tmp_path / "public.json").write_text(json.dumps(promoted))
    assert promote_cli.main() == 0
    assert json.loads((tmp_path / "result.json").read_text()) == {
        "action": "already-current", "measurement": MEASUREMENT,
    }
    assert json.loads((tmp_path / "document.json").read_text()) == promoted

    # Current is what the live reports say, so without them nothing is reported.
    (tmp_path / "result.json").unlink()
    for unproven in (observations()[:2], new_class_observations(), observations(**{PODS[0]: {"host_data": "2a" * 32}})):
        monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: unproven)
        assert promote_cli.main() == 1
        assert not (tmp_path / "result.json").exists()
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
    assert promoted["snp"]["guest"]["kernel_cmdline"] == NEW_CMDLINE
    jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker()).validate(promoted)


# A release whose guests start on another Kata version. Every value that
# describes that guest comes from one pinned release, or the promotion refuses.
# The tests put their own version into the document, so they hold whatever
# version the live document names; both directions are a promotion (the second
# is a rollback). The promotion runs them against the live document before it
# signs, so they must also hold for every document that can follow it.
VERSION_CHANGES = [("4.4.0", "4.5.0"), ("4.5.0", "4.4.0")]


def listed_on(document, version, *, every=False):
    """The document with its current release, or every one, also signed on this version."""
    measurement = kata_releases.KATA_RELEASES[version]["launch_measurement"]
    document = deepcopy(document)
    document.pop("signature", None)
    current = document["provenance"]["image_ref"]
    listed = {release_measurements._release_identity(entry) for entry in document["release_measurements"]}
    for entry in list(document["release_measurements"]):
        identity = (entry["image_ref"], measurement, entry["host_data"])
        if (every or entry["image_ref"] == current) and identity not in listed:
            listed.add(identity)
            document["release_measurements"].append({**deepcopy(entry), "measurement": measurement})
    return document


def documents_that_can_follow():
    documents = {"live": LIVE}
    for _, version in VERSION_CHANGES:
        documents[f"current release also on {version}"] = listed_on(LIVE, version)
        documents[f"every release also on {version}"] = listed_on(LIVE, version, every=True)
        documents[f"current record on {version}"] = on_kata(LIVE, version)
        documents[f"current record moved to {version}"] = on_kata(listed_on(LIVE, version, every=True), version)
    return documents


def on_kata(document, version):
    """The document with a current record that runs on this pinned release."""
    release = kata_releases.KATA_RELEASES[version]
    document = deepcopy(document)
    document.pop("signature", None)
    old = document["snp"]["launch_measurement"]["sha384"]
    document["snp"]["launch_measurement"]["sha384"] = release["launch_measurement"]
    # A release that is listed on both versions keeps one entry.
    entries = {}
    for entry in document["release_measurements"]:
        if entry["measurement"] == old:
            entry["measurement"] = release["launch_measurement"]
        entries.setdefault(release_measurements._release_identity(entry), entry)
    document["release_measurements"] = list(entries.values())
    document["snp"]["guest"].update({
        "kata_version": version,
        "kata_commit": release["commit"],
        "firmware_sha256": "sha256:" + release["firmware_sha256"],
        "kernel_sha256": "sha256:" + release["kernel_sha256"],
        "effective_vcpus": release["vcpus"],
        "cpu_family": release["vcpu_type"],
        "kernel_cmdline": release["kernel_cmdline"],
        "kernel_cmdline_sha256": "sha256:" + production_promotion.kernel_cmdline_sha256(release["kernel_cmdline"]),
        "kernel_cmdline_terminator": "nul",
        "composition_ref": f"https://github.com/kata-containers/kata-containers/blob/{version}/versions.yaml",
    })
    return document


def kata_update(version, **changes):
    """What the guest job hands over for a pinned release."""
    release = kata_releases.KATA_RELEASES[version]
    update = {
        "kata_version": version,
        "launch_measurement": release["launch_measurement"],
        "kernel_cmdline": release["kernel_cmdline"],
        "kernel_cmdline_sha256": production_promotion.kernel_cmdline_sha256(release["kernel_cmdline"]),
        "firmware_sha256": release["firmware_sha256"],
        "kernel_sha256": release["kernel_sha256"],
        "vcpus": release["vcpus"],
        "vcpu_type": release["vcpu_type"],
        "tool_artifact_sha256": _hex(LIVE["snp"]["launch_measurement"]["tool_artifact_sha256"]),
    }
    update.update(changes)
    return update


def version_change_document(old, new, base=LIVE):
    """Production runs on ``old``; the candidate was measured on ``new``."""
    return document_with_candidate(
        measurement=kata_releases.KATA_RELEASES[new]["launch_measurement"], base=on_kata(base, old),
    )


def promote_version_change(old, new, base=LIVE, **changes):
    arguments = {
        "observations": new_class_observations(kata_releases.KATA_RELEASES[new]["launch_measurement"]),
        "guest_update": kata_update(new),
    }
    arguments.update(changes)
    return promote(version_change_document(old, new, base), **arguments)


@pytest.mark.parametrize("old, new", VERSION_CHANGES)
@pytest.mark.parametrize("base", documents_that_can_follow().values(), ids=documents_that_can_follow())
def test_a_pinned_kata_version_change_becomes_current_as_a_whole(old, new, base):
    before, release = version_change_document(old, new, base), kata_releases.KATA_RELEASES[new]
    updated = promote_version_change(old, new, base)
    # Exactly the guest a document that always ran on the new version describes.
    expected = on_kata(before, new)["snp"]["guest"]
    expected["agent_policy_ref"] = updated["snp"]["guest"]["agent_policy_ref"]
    assert updated["snp"]["guest"] == expected
    assert updated["snp"]["launch_measurement"] == {
        **before["snp"]["launch_measurement"], "sha384": release["launch_measurement"],
    }
    # Both guests stay in the allowlist, and both records stay protected.
    assert updated["release_measurements"] == before["release_measurements"]
    assert {kata_releases.KATA_RELEASES[old]["launch_measurement"], release["launch_measurement"]} <= {
        entry["measurement"] for entry in updated["release_measurements"]
    }
    signed = promote_cli.measure_release.publisher.sign_record(updated, key_pem())
    jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker()).validate(signed)


@pytest.mark.parametrize("old, new", VERSION_CHANGES)
def test_a_kata_version_change_without_a_recomputation_is_refused(old, new):
    with pytest.raises(ValueError, match="need a reviewed update"):
        promote_version_change(old, new, guest_update=None)


def test_a_kata_version_without_a_pin_is_refused():
    with pytest.raises(ValueError, match="no pinned Kata release"):
        promote_version_change("4.4.0", "4.5.0", guest_update=kata_update("4.5.0", kata_version="4.6.0"))


@pytest.mark.parametrize("old, new", VERSION_CHANGES)
@pytest.mark.parametrize("field", ["firmware_sha256", "kernel_sha256", "vcpus", "vcpu_type", "kernel_cmdline"])
def test_a_mix_of_old_and_new_guest_values_is_refused(old, new, field):
    other = {"firmware_sha256": "19" * 32, "vcpus": 17}.get(field, kata_releases.KATA_RELEASES[old][field])
    changes = {field: other}
    if field == "kernel_cmdline":
        changes["kernel_cmdline_sha256"] = production_promotion.kernel_cmdline_sha256(other)
    with pytest.raises(ValueError, match="only as a whole"):
        promote_version_change(old, new, guest_update=kata_update(new, **changes))


def test_another_measurement_tool_is_refused_with_a_new_kata_version():
    with pytest.raises(ValueError, match="tool_artifact_sha256"):
        promote_version_change("4.4.0", "4.5.0", guest_update=kata_update("4.5.0", tool_artifact_sha256="1b" * 32))


def test_a_launch_value_that_is_not_the_pinned_one_is_refused_even_when_the_pods_report_it():
    # The pods, the recomputation and the allowlist agree, the pin does not.
    document = document_with_candidate(measurement=NEW_MEASUREMENT, base=on_kata(LIVE, "4.4.0"))
    with pytest.raises(ValueError, match="only as a whole"):
        promote(document, observations=new_class_observations(),
                guest_update=kata_update("4.5.0", launch_measurement=NEW_MEASUREMENT))


@pytest.mark.parametrize("old, new", VERSION_CHANGES)
def test_a_new_kata_version_is_refused_when_a_pod_still_runs_the_old_guest(old, new):
    mixed = new_class_observations(kata_releases.KATA_RELEASES[new]["launch_measurement"])
    mixed[1]["measurement"] = kata_releases.KATA_RELEASES[old]["launch_measurement"]
    with pytest.raises(ValueError, match="more than one launch measurement"):
        promote_version_change(old, new, observations=mixed)
    # And when every pod still runs it: the recomputation describes no live pod.
    with pytest.raises(ValueError, match="live reports"):
        promote_version_change(old, new, observations=new_class_observations(
            kata_releases.KATA_RELEASES[old]["launch_measurement"]))


def test_a_kata_version_that_is_only_claimed_is_never_published():
    # The guests did not change, so nothing may say that their version did.
    current = kata_releases.KATA_RELEASES["4.4.0"]["launch_measurement"]
    document = document_with_candidate(measurement=current, base=on_kata(LIVE, "4.4.0"))
    claimed = kata_update("4.4.0", kata_version="4.5.0")
    with pytest.raises(ValueError, match="only as a whole|another Kata version"):
        promote(document, observations=new_class_observations(current), guest_update=claimed)
    promoted = promote(document, observations=new_class_observations(current), guest_update=kata_update("4.4.0"))
    with pytest.raises(ValueError, match="only as a whole|another Kata version"):
        production_promotion.publish_kernel_cmdline(promoted, guest_update=claimed)


def test_a_document_that_names_the_wrong_version_for_its_measurement_is_not_extended():
    # Its measurement is the one pinned for 4.5.0. Publishing that release's
    # command line under the name 4.4.0 would sign the contradiction.
    document = document_with_candidate(
        measurement=kata_releases.KATA_RELEASES["4.5.0"]["launch_measurement"], base=on_kata(LIVE, "4.5.0"),
    )
    document["snp"]["guest"]["kata_version"] = "4.4.0"
    with pytest.raises(ValueError, match="another Kata version"):
        production_promotion.publish_kernel_cmdline(document, guest_update=kata_update("4.5.0"))


@pytest.mark.parametrize("old, new", VERSION_CHANGES)
def test_the_recomputation_is_chosen_by_what_the_live_pods_report(old, new):
    updates = [kata_update(new)]
    live = new_class_observations(kata_releases.KATA_RELEASES[new]["launch_measurement"])
    assert production_promotion.pinned_guest_update(updates, live) == kata_update(new)
    # The pods still run the guest the document describes: nothing to describe.
    unchanged = new_class_observations(kata_releases.KATA_RELEASES[old]["launch_measurement"])
    assert production_promotion.pinned_guest_update(updates, unchanged) is None
    # Some pods on each version describe no single guest.
    assert production_promotion.pinned_guest_update(updates, [live[0], *unchanged[1:]]) is None
    # No recomputation gives what they report: none is chosen, promote() refuses.
    assert production_promotion.pinned_guest_update(updates, new_class_observations()) is None
    assert production_promotion.pinned_guest_update([], live) is None
    for malformed in ({"not": "a list"}, "text", [kata_update(new), "text"], [kata_update(new)] * 2):
        with pytest.raises(ValueError, match="recomputations"):
            production_promotion.pinned_guest_update(malformed, live)


def test_cli_promotes_a_new_kata_version_from_the_pinned_recomputations(tmp_path, monkeypatch):
    _cli_key(tmp_path)
    signed = promote_cli.measure_release.publisher.sign_record(version_change_document("4.4.0", "4.5.0"), key_pem())
    (tmp_path / "public.json").write_text(json.dumps(signed))
    (tmp_path / "document.json").write_text(json.dumps(signed))
    new = kata_releases.KATA_RELEASES["4.5.0"]["launch_measurement"]
    monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: new_class_observations(new))
    updates = tmp_path / "updates.json"
    argv = _cli_argv(tmp_path) + ["--pinned-guest-updates", str(updates)]
    monkeypatch.setattr(sys, "argv", argv)

    updates.write_text("[]")
    assert promote_cli.main() == 1
    assert json.loads((tmp_path / "document.json").read_text()) == signed

    updates.write_text(json.dumps([kata_update("4.5.0")]))
    assert promote_cli.main() == 0
    promoted = json.loads((tmp_path / "document.json").read_text())
    assert promoted["snp"]["launch_measurement"]["sha384"] == new
    assert promoted["snp"]["guest"]["kata_version"] == "4.5.0"
    jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker()).validate(promoted)

    # One source of the guest description at a time.
    (tmp_path / "guest.json").write_text(json.dumps(recomputed()))
    monkeypatch.setattr(sys, "argv", argv + ["--guest-update", str(tmp_path / "guest.json")])
    with pytest.raises(SystemExit):
        promote_cli.main()


def test_cli_ignores_a_pinned_recomputation_the_pods_do_not_need(tmp_path, monkeypatch):
    _cli_key(tmp_path)
    signed = promote_cli.measure_release.publisher.sign_record(document_with_candidate(), key_pem())
    (tmp_path / "public.json").write_text(json.dumps(signed))
    (tmp_path / "document.json").write_text(json.dumps(signed))
    monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: observations())
    other = next(version for version, release in kata_releases.KATA_RELEASES.items()
                 if release["launch_measurement"] != MEASUREMENT)
    (tmp_path / "updates.json").write_text(json.dumps([kata_update(other)]))
    monkeypatch.setattr(sys, "argv", _cli_argv(tmp_path) + ["--pinned-guest-updates", str(tmp_path / "updates.json")])
    assert promote_cli.main() == 0
    promoted = json.loads((tmp_path / "document.json").read_text())
    assert promoted["snp"]["guest"]["kata_version"] == LIVE["snp"]["guest"]["kata_version"]


def test_every_value_of_another_kata_version_is_published_from_its_pin(monkeypatch):
    # The two pinned releases share their firmware and vCPU count, so a made-up
    # third one shows that these are published too.
    pin = {
        **kata_releases.KATA_RELEASES["4.5.0"],
        "commit": "1c" * 20, "firmware_sha256": "1d" * 32, "kernel_sha256": "1e" * 32,
        "vcpus": 17, "launch_measurement": "1f" * 48, "kernel_cmdline": "console=hvc0 init=/sbin/made-up",
    }
    shared = [name for name in pin if name != "vcpu_type" and any(
        pin[name] == release[name] for release in kata_releases.KATA_RELEASES.values())]
    assert not {"commit", "firmware_sha256", "kernel_sha256", "vcpus", "launch_measurement", "kernel_cmdline"} & set(shared)
    monkeypatch.setitem(kata_releases.KATA_RELEASES, "9.9.9", pin)
    updated = promote_version_change("4.4.0", "9.9.9")
    guest = updated["snp"]["guest"]
    assert updated["snp"]["launch_measurement"]["sha384"] == pin["launch_measurement"]
    assert {name: guest[name] for name in (
        "kata_version", "kata_commit", "firmware_sha256", "kernel_sha256", "effective_vcpus", "cpu_family",
        "kernel_cmdline", "kernel_cmdline_sha256", "composition_ref",
    )} == {
        "kata_version": "9.9.9",
        "kata_commit": pin["commit"],
        "firmware_sha256": "sha256:" + pin["firmware_sha256"],
        "kernel_sha256": "sha256:" + pin["kernel_sha256"],
        "effective_vcpus": 17,
        "cpu_family": pin["vcpu_type"],
        "kernel_cmdline": pin["kernel_cmdline"],
        "kernel_cmdline_sha256": "sha256:" + production_promotion.kernel_cmdline_sha256(pin["kernel_cmdline"]),
        "composition_ref": "https://github.com/kata-containers/kata-containers/blob/9.9.9/versions.yaml",
    }
    signed = promote_cli.measure_release.publisher.sign_record(updated, key_pem())
    jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker()).validate(signed)


@pytest.mark.parametrize("old, new", VERSION_CHANGES)
def test_a_live_measurement_that_only_ends_differently_from_the_recomputed_one_is_refused(old, new):
    # The allowlist names what the pods report, so only the comparison with the
    # recomputation can refuse it.
    live = ends_differently(kata_releases.KATA_RELEASES[new]["launch_measurement"])
    document = document_with_candidate(measurement=live, base=on_kata(LIVE, old))
    with pytest.raises(ValueError, match="is not the one the live reports carry"):
        promote(document, observations=new_class_observations(live), guest_update=kata_update(new))


# The same release, image and InitData unchanged, whose guests restarted on
# another Kata version: the record describes a guest nobody runs any more.
def restarted_document(old, new, *, listed=True):
    """The candidate is the current record on ``old`` and may be listed on ``new``."""
    values = {version: kata_releases.KATA_RELEASES[version]["launch_measurement"] for version in (old, new)}
    current = promote(
        document_with_candidate(measurement=values[old], base=on_kata(LIVE, old)),
        observations=new_class_observations(values[old]),
    )
    return document_with_candidate(measurement=values[new], base=current) if listed else current


def on(version):
    return new_class_observations(kata_releases.KATA_RELEASES[version]["launch_measurement"])


@pytest.mark.parametrize("old, new", VERSION_CHANGES)
def test_the_current_release_on_another_kata_version_becomes_current_again(old, new):
    before = restarted_document(old, new)
    old_value, new_value = (kata_releases.KATA_RELEASES[version]["launch_measurement"] for version in (old, new))
    assert is_current(before, measurement=old_value) and not is_current(before, measurement=new_value)
    updated = promote(before, observations=on(new), guest_update=kata_update(new))
    assert is_current(updated, measurement=new_value) and not is_current(updated, measurement=old_value)
    assert updated["version"] == before["version"] + 1
    assert updated["release_measurements"] == before["release_measurements"]
    expected = on_kata(before, new)["snp"]
    assert updated["snp"] == expected
    # The release itself did not change: the record before it is the same one.
    assert updated["provenance"] == before["provenance"]
    assert updated["previous"]["image_ref"] == IMAGE
    assert updated["previous"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"] == HOST_DATA
    assert updated["previous"]["version"] == before["version"]
    # Later entries evict neither: a server can still go back.
    crowded = updated
    for index in range(7):
        crowded = document_with_candidate(measurement=f"{0x60 + index:02x}" * 48, base=crowded)
    for value in (old_value, new_value):
        assert release_measurements.release_is_admitted(
            crowded, image_ref=IMAGE, measurement=value, host_data=HOST_DATA)
    signed = promote_cli.measure_release.publisher.sign_record(updated, key_pem())
    jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker()).validate(signed)
    # And back again.
    returned = promote(updated, observations=on(old), guest_update=kata_update(old))
    assert is_current(returned, measurement=old_value)
    assert returned["snp"] == on_kata(before, old)["snp"]


@pytest.mark.parametrize("old, new", VERSION_CHANGES)
def test_the_current_release_stays_listed_on_the_version_it_may_restart_on(old, new):
    # Signed before its replicas restart. Releases signed after it must not
    # evict it while the record still names the old version: production, or a
    # rollback to it, would run on a guest that the document does not list.
    crowded = restarted_document(old, new)
    for index in range(7):
        crowded = release_measurements.add_release_measurement(crowded, {
            "image_ref": IMAGE.replace("test.9", f"test.{20 + index}"),
            "measurement": kata_releases.KATA_RELEASES[new]["launch_measurement"],
            "host_data": f"{0x40 + index:02x}" * 32,
            "measured_at": f"2099-01-01T00:00:0{index}Z",
            "pods": ["s-a", "s-b", "s-c"],
        })
    for version in (old, new):
        assert release_measurements.release_is_admitted(
            crowded, image_ref=IMAGE, host_data=HOST_DATA,
            measurement=kata_releases.KATA_RELEASES[version]["launch_measurement"])
    # The same image with another InitData is another release: it ages out.
    other = release_measurements.add_release_measurement(restarted_document(old, new), {
        "image_ref": IMAGE, "measurement": MEASUREMENT, "host_data": "3a" * 32,
        "measured_at": "2020-01-01T00:00:00Z", "pods": ["s-a", "s-b", "s-c"],
    })
    assert not release_measurements.release_is_admitted(
        other, image_ref=IMAGE, measurement=MEASUREMENT, host_data="3a" * 32)


@pytest.mark.parametrize("old, new", VERSION_CHANGES)
def test_the_current_release_on_another_kata_version_follows_the_rules_of_a_new_release(old, new):
    listed = restarted_document(old, new)
    with pytest.raises(ValueError, match="need a reviewed update"):
        promote(listed, observations=on(new))
    with pytest.raises(ValueError, match="not an entry of the signed document"):
        promote(restarted_document(old, new, listed=False), observations=on(new), guest_update=kata_update(new))
    with pytest.raises(ValueError, match="more than one launch measurement"):
        promote(listed, observations=[on(new)[0], *on(old)[1:]], guest_update=kata_update(new))
    with pytest.raises(ValueError, match="already the current"):
        promote(listed, observations=on(old))


@pytest.mark.parametrize("old, new", VERSION_CHANGES)
def test_cli_never_reports_a_release_that_restarted_on_another_kata_version_as_current(old, new, tmp_path, monkeypatch):
    key_document = _cli_key(tmp_path)
    signed = promote_cli.measure_release.publisher.sign_record(restarted_document(old, new), key_pem())
    (tmp_path / "public.json").write_text(json.dumps(signed))
    (tmp_path / "document.json").write_text(json.dumps(signed))
    updates = tmp_path / "updates.json"
    argv = _cli_argv(tmp_path)
    value = kata_releases.KATA_RELEASES[new]["launch_measurement"]
    monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: on(new))

    # Without its recomputation it is refused, not reported as current.
    updates.write_text("[]")
    for arguments in (argv, argv + ["--pinned-guest-updates", str(updates)]):
        monkeypatch.setattr(sys, "argv", arguments)
        assert promote_cli.main() == 1
        assert not (tmp_path / "result.json").exists()
        assert json.loads((tmp_path / "document.json").read_text()) == signed

    updates.write_text(json.dumps([kata_update(new)]))
    # While the servers restart one by one there is no single guest to describe.
    monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: [on(new)[0], *on(old)[1:]])
    assert promote_cli.main() == 1
    assert json.loads((tmp_path / "document.json").read_text()) == signed

    monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: on(new))
    assert promote_cli.main() == 0
    assert json.loads((tmp_path / "result.json").read_text()) == {
        "action": "promote", "version": signed["version"] + 1, "measurement": value,
    }
    promoted = json.loads((tmp_path / "document.json").read_text())
    promote_cli.checker.verify_document_signature(promoted, key_document)
    assert promoted["snp"]["guest"]["kata_version"] == new
    assert promoted["snp"]["launch_measurement"]["sha384"] == value

    # The same dispatch again signs nothing.
    (tmp_path / "public.json").write_text(json.dumps(promoted))
    assert promote_cli.main() == 0
    assert json.loads((tmp_path / "result.json").read_text()) == {"action": "already-current", "measurement": value}
    assert json.loads((tmp_path / "document.json").read_text()) == promoted


# The current release's command line can be published without a new release:
# one signed revision that adds the preimage of a hash that is already signed.
def current_document(*, published=False):
    """A document whose current record is the test candidate."""
    return committed_to_current_cmdline(promote(), published=published)


def test_publishing_the_command_line_adds_one_field_and_one_version():
    before = current_document()
    updated = production_promotion.publish_kernel_cmdline(before, guest_update=restated())
    assert updated["snp"]["guest"]["kernel_cmdline"] == CURRENT_CMDLINE
    assert updated["version"] == before["version"] + 1
    assert "signature" not in updated
    expected = deepcopy(before)
    expected["version"] += 1
    expected["snp"]["guest"]["kernel_cmdline"] = CURRENT_CMDLINE
    assert updated == expected
    signed = promote_cli.measure_release.publisher.sign_record(updated, key_pem())
    jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker()).validate(signed)
    assert is_current(signed)


def test_a_command_line_that_is_already_published_is_not_signed_again():
    assert production_promotion.publish_kernel_cmdline(
        current_document(published=True), guest_update=restated(),
    ) is None


@pytest.mark.parametrize("update, message", [
    # Another command line than the one the signed hash names.
    (recomputed(launch_measurement=MEASUREMENT), "unchanged"),
    # A recomputation that does not give the signed measurement.
    (restated(launch_measurement=NEW_MEASUREMENT), "live reports"),
    (restated(firmware_sha256="19" * 32), "only the kernel command line"),
    (restated(kernel_sha256="1a" * 32), "only the kernel command line"),
    (restated(vcpus=17), "only the kernel command line"),
    (restated(tool_artifact_sha256="1b" * 32), "only the kernel command line"),
    ({key: value for key, value in restated().items() if key != "kernel_cmdline"}, "guest update"),
    ("not a recomputation", "guest update"),
])
def test_publishing_another_command_line_or_measurement_is_refused(update, message):
    with pytest.raises(ValueError, match=message):
        production_promotion.publish_kernel_cmdline(current_document(), guest_update=update)


def test_the_schema_takes_the_command_line_only_with_its_nul_terminator():
    validator = jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker())
    signed = promote_cli.measure_release.publisher.sign_record(current_document(published=True), key_pem())
    validator.validate(signed)

    def refused(change):
        document = deepcopy(signed)
        change(document["snp"]["guest"])
        return not validator.is_valid(document)

    assert refused(lambda guest: guest.update(kernel_cmdline_terminator="none"))
    assert refused(lambda guest: guest.pop("kernel_cmdline_terminator"))
    assert refused(lambda guest: guest.update(kernel_cmdline=""))
    assert refused(lambda guest: guest.update(kernel_cmdline="console=hvc0\nroot=/dev/vda1"))
    assert refused(lambda guest: guest.update(kernel_cmdline="caf\u00e9"))
    assert refused(lambda guest: guest.update(kernel_cmdline="x" * 2048))
    assert refused(lambda guest: guest.update(kernel_cmdline=["console=hvc0"]))
    assert refused(lambda guest: guest.update(kernel_command_line="console=hvc0"))
    # A document that publishes only the hash stays valid, with either terminator.
    without = deepcopy(signed)
    del without["snp"]["guest"]["kernel_cmdline"]
    validator.validate(without)
    without["snp"]["guest"]["kernel_cmdline_terminator"] = "none"
    validator.validate(without)


def test_cli_publishes_the_command_line_of_the_current_release_once(tmp_path, monkeypatch):
    key_document = _cli_key(tmp_path)
    signed = promote_cli.measure_release.publisher.sign_record(current_document(), key_pem())
    (tmp_path / "public.json").write_text(json.dumps(signed))
    (tmp_path / "document.json").write_text(json.dumps(signed))
    monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: observations())

    # A recomputation with another command line is refused and nothing is written.
    (tmp_path / "guest.json").write_text(json.dumps(recomputed(launch_measurement=MEASUREMENT)))
    argv = _cli_argv(tmp_path) + ["--guest-update", str(tmp_path / "guest.json")]
    monkeypatch.setattr(sys, "argv", argv)
    assert promote_cli.main() == 1
    assert json.loads((tmp_path / "document.json").read_text()) == signed
    assert not (tmp_path / "result.json").exists()

    # So is a good one while production runs on another launch measurement.
    (tmp_path / "guest.json").write_text(json.dumps(restated()))
    monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: new_class_observations())
    assert promote_cli.main() == 1
    assert json.loads((tmp_path / "document.json").read_text()) == signed
    assert not (tmp_path / "result.json").exists()
    monkeypatch.setattr(promote_cli, "collect", lambda **kwargs: observations())

    assert promote_cli.main() == 0
    assert json.loads((tmp_path / "result.json").read_text()) == {
        "action": "publish-kernel-cmdline", "version": signed["version"] + 1, "measurement": MEASUREMENT,
    }
    published = json.loads((tmp_path / "document.json").read_text())
    promote_cli.checker.verify_document_signature(published, key_document)
    assert published["snp"]["guest"]["kernel_cmdline"] == CURRENT_CMDLINE
    assert published["provenance"] == signed["provenance"]
    assert published["release_measurements"] == signed["release_measurements"]
    assert published["attestation"] == signed["attestation"]

    # The same dispatch again signs nothing.
    (tmp_path / "public.json").write_text(json.dumps(published))
    assert promote_cli.main() == 0
    assert json.loads((tmp_path / "result.json").read_text()) == {
        "action": "already-current", "measurement": MEASUREMENT,
    }
    assert json.loads((tmp_path / "document.json").read_text()) == published

    # Without a recomputation the current release is still reported, not signed.
    (tmp_path / "public.json").write_text(json.dumps(signed))
    (tmp_path / "document.json").write_text(json.dumps(signed))
    monkeypatch.setattr(sys, "argv", _cli_argv(tmp_path))
    assert promote_cli.main() == 0
    assert json.loads((tmp_path / "result.json").read_text()) == {
        "action": "already-current", "measurement": MEASUREMENT,
    }
    assert json.loads((tmp_path / "document.json").read_text()) == signed
