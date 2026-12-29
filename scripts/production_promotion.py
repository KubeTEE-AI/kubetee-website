"""Promote a verified production release to the document's current record.

The top-level record of ``tee-measurements.json`` (``provenance``, ``snp``,
``attestation``, ``not_before``) names the release that production serves, and
``previous`` names the one before it. ``release_measurements`` is the
allowlist; this module never adds to it and never removes from it, so neither
the new current nor the new previous entry can be evicted by a promotion.

A promotion is allowed only when:

* the exact (image_ref, measurement, host_data) tuple is already an entry of
  the signature-verified document (directly measured or derived);
* every expected production pod was observed through an AMD-authenticated
  report carrying the candidate host_data and one launch measurement;
* that launch measurement equals the one the current record already names.
  A changed launch measurement means changed guest launch inputs (vCPUs,
  kernel command line, firmware, Kata assets). The ``snp.guest`` and
  ``snp.launch_measurement`` descriptions then change only with a
  ``guest_update``: a recomputation of the launch measurement with the tool
  the document names, over the published firmware and kernel it names, at its
  vCPU count and CPU model, for a new kernel command line. It must equal the
  measurement every pod reported, so only the command line can have changed.
  The one other change of launch inputs that is accepted is another Kata
  version: then the firmware, kernel, vCPUs, CPU model, command line and
  measurement must all be the ones ``kata_releases.py`` pins for that
  version, and the promotion rewrites the guest description from that pin.
  An unknown version, a mix of old and new values, or a version change that
  the live reports do not show is refused. The recomputation carries the
  command line itself, and the promotion publishes it as
  ``snp.guest.kernel_cmdline`` next to its hash, so a reader can repeat the
  recomputation. A recomputation for an unchanged measurement is accepted
  when it restates the command line the document already commits to;
* no observed CHIP_ID is listed as revoked;
* the provenance comes from the image's verified SLSA attestation.

Pure functions, no I/O. Every refusal raises ``ValueError`` before any
document is produced, so a refused request leaves nothing to sign.
"""

from __future__ import annotations

import base64
from copy import deepcopy
import hashlib
import json
import re
from typing import Any

import gateway_configs
import kata_releases
import release_measurements

DOCUMENT_URL = "https://kubetee.ai/.well-known/tee-measurements.json"
SITE = "https://kubetee.ai"
SOURCE_REPOSITORY = "https://github.com/KubeTEE-AI/litellm"
IMAGE_REPOSITORY = "ghcr.io/kubetee-ai/litellm-database"
BASE_REPOSITORY = "ghcr.io/berriai/litellm-database"
EVIDENCE_HOST = "llm.kubetee.ai"

_HEX40 = re.compile(r"[0-9a-f]{40}")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEX96 = re.compile(r"[0-9a-f]{96}")
_HEX128 = re.compile(r"[0-9a-f]{128}")
_POD = re.compile(r"[0-9a-z][0-9a-z.-]+")
_BUILD_RUN = re.compile(r"https://github\.com/KubeTEE-AI/litellm/actions/runs/[1-9][0-9]*")
_CONFIG_SOURCE = re.compile(r"git\+https://github\.com/KubeTEE-AI/litellm@([0-9a-f]{40})")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_VCPU_TYPE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,31}")
_KATA_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")

GUEST_UPDATE_FIELDS = frozenset({
    "kata_version", "launch_measurement", "kernel_cmdline", "kernel_cmdline_sha256", "firmware_sha256",
    "kernel_sha256", "vcpus", "vcpu_type", "tool_artifact_sha256",
})

# x86 COMMAND_LINE_SIZE is 2048 bytes including the terminating NUL.
MAX_KERNEL_CMDLINE = 2047
# The command line is published in a signed public document. Kata builds it
# from its own configuration, the guest image's dm-verity parameters and the
# pod's kernel_params annotation, none of which is secret, and the host that
# starts the guest reads it anyway. These two shapes would mean a credential
# was put there by mistake; publishing it would make the mistake permanent.
_URL_USERINFO = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^/\s@]*@")
_CREDENTIAL_NAME = re.compile(r"passw|secret|token|credential|api[_-]?key|private[_-]?key", re.IGNORECASE)


def kernel_cmdline_sha256(cmdline: Any) -> str:
    """SHA-256 of the command line and its terminating NUL, as SNP measures it."""
    if not isinstance(cmdline, str) or not 1 <= len(cmdline) <= MAX_KERNEL_CMDLINE:
        raise ValueError(f"the kernel command line must be 1 to {MAX_KERNEL_CMDLINE} characters")
    if any(not 0x20 <= ord(character) <= 0x7E for character in cmdline):
        raise ValueError("the kernel command line must be printable ASCII on one line")
    return hashlib.sha256(cmdline.encode("ascii") + b"\0").hexdigest()


def check_publishable_kernel_cmdline(cmdline: str) -> None:
    """Refuse a command line that looks like it carries a credential.

    This keeps such a value out of the signed, published document. It does not
    keep it private: the command line is a workflow dispatch input, and the
    public run log shows it before this check runs. The message names the
    parameter, never its value.
    """
    if _URL_USERINFO.search(cmdline) is not None:
        raise ValueError(
            "the kernel command line has a URL with user information: it is published, "
            "so it must not carry a credential"
        )
    for parameter in cmdline.split(" "):
        name = parameter.split("=", 1)[0]
        if _CREDENTIAL_NAME.search(name) is not None:
            raise ValueError(
                f"the kernel command line parameter {name!r} is named like a credential: "
                "the command line is published, so it must not carry one"
            )


def _validated_guest_update(update: Any) -> dict[str, Any]:
    """Check the shape of a recomputation; raise before anything is used."""
    if not isinstance(update, dict) or set(update) != GUEST_UPDATE_FIELDS:
        raise ValueError("guest update must name exactly " + ", ".join(sorted(GUEST_UPDATE_FIELDS)))
    for name in ("kernel_cmdline_sha256", "firmware_sha256", "kernel_sha256", "tool_artifact_sha256"):
        if not isinstance(update[name], str) or _HEX64.fullmatch(update[name]) is None:
            raise ValueError(f"guest update {name} must be 64 lowercase hex characters")
    try:
        digest = kernel_cmdline_sha256(update["kernel_cmdline"])
        check_publishable_kernel_cmdline(update["kernel_cmdline"])
    except ValueError as exc:
        raise ValueError(f"guest update kernel_cmdline is refused: {exc}") from exc
    if digest != update["kernel_cmdline_sha256"]:
        raise ValueError("guest update kernel_cmdline does not hash to its kernel_cmdline_sha256")
    if not isinstance(update["launch_measurement"], str) or _HEX96.fullmatch(update["launch_measurement"]) is None:
        raise ValueError("guest update launch_measurement must be 96 lowercase hex characters")
    vcpus = update["vcpus"]
    if not isinstance(vcpus, int) or isinstance(vcpus, bool) or not 1 <= vcpus <= 512:
        raise ValueError("guest update vcpus must be an integer from 1 to 512")
    if not isinstance(update["vcpu_type"], str) or _VCPU_TYPE.fullmatch(update["vcpu_type"]) is None:
        raise ValueError("guest update vcpu_type is malformed")
    if not isinstance(update["kata_version"], str) or _KATA_VERSION.fullmatch(update["kata_version"]) is None:
        raise ValueError("guest update kata_version is malformed")
    return dict(update)


def _check_guest_update(document: dict[str, Any], update: dict[str, Any], measurement: str) -> None:
    """Accept a recomputation only for this measurement, and only for a new
    command line or for another Kata version exactly as it is pinned."""
    if update["launch_measurement"] != measurement:
        raise ValueError(
            f"the recomputed launch measurement {update['launch_measurement']} is not "
            f"the one the live reports carry ({measurement})"
        )
    guest = document["snp"]["guest"]
    if update["kata_version"] != guest.get("kata_version"):
        _check_pinned_kata_version(document, update)
        return
    named = {
        "firmware_sha256": guest.get("firmware_sha256"),
        "kernel_sha256": guest.get("kernel_sha256"),
        "tool_artifact_sha256": document["snp"]["launch_measurement"].get("tool_artifact_sha256"),
    }
    for name, value in named.items():
        if value != "sha256:" + update[name]:
            raise ValueError(
                f"the recomputation used another {name} than the document names: "
                "only the kernel command line may change through a guest update"
            )
    if update["vcpus"] != guest.get("effective_vcpus") or update["vcpu_type"] != guest.get("cpu_family"):
        raise ValueError(
            "the recomputation used another vCPU count or model than the document names: "
            "only the kernel command line may change through a guest update"
        )


def _check_pinned_kata_version(document: dict[str, Any], update: dict[str, Any]) -> None:
    """Accept another Kata version only with every value its pin names."""
    version = update["kata_version"]
    release = kata_releases.KATA_RELEASES.get(version)
    if release is None:
        raise ValueError(f"no pinned Kata release for kata_version {version!r}")
    for name in ("launch_measurement", "kernel_cmdline", "firmware_sha256", "kernel_sha256", "vcpus", "vcpu_type"):
        if update[name] != release[name]:
            raise ValueError(
                f"the recomputation's {name} is not the one pinned for Kata {version}: "
                "another Kata version is accepted only as a whole"
            )
    if document["snp"]["launch_measurement"].get("tool_artifact_sha256") != "sha256:" + update["tool_artifact_sha256"]:
        raise ValueError("the recomputation used another tool_artifact_sha256 than the document names")


def pinned_guest_update(updates: Any, observations: Any) -> dict[str, Any] | None:
    """Return the recomputation whose launch measurement the live reports carry.

    ``updates`` are the recomputations of the pinned Kata releases the
    candidate was measured on and the document does not describe. There can be
    two, so only the live reports decide. ``None`` when none of them is what
    the pods report: then the guests did not change, or ``promote`` refuses.
    It also checks the choice.
    """
    if not isinstance(updates, list):
        raise ValueError("the pinned recomputations must be a list")
    by_measurement: dict[str, dict[str, Any]] = {}
    for update in updates:
        if not isinstance(update, dict) or not isinstance(update.get("launch_measurement"), str):
            raise ValueError("the pinned recomputations must each name a launch_measurement")
        if update["launch_measurement"] in by_measurement:
            raise ValueError("two pinned recomputations name one launch_measurement")
        by_measurement[update["launch_measurement"]] = update
    live = {observation["measurement"] for observation in observations}
    return by_measurement.get(live.pop()) if len(live) == 1 else None


def _check_same_cmdline(document: dict[str, Any], update: dict[str, Any]) -> None:
    """Accept a recomputation for an unchanged measurement only as a restatement."""
    if update["kata_version"] != document["snp"]["guest"].get("kata_version"):
        raise ValueError("the launch measurement is unchanged, but the recomputation names another Kata version")
    if document["snp"]["guest"].get("kernel_cmdline_sha256") != "sha256:" + update["kernel_cmdline_sha256"]:
        raise ValueError(
            "the launch measurement is unchanged, but the recomputation used another "
            "kernel command line than the one the document commits to"
        )


def check_kernel_cmdline(document: dict[str, Any]) -> None:
    """Require a published command line to be the one its hash commits to."""
    guest = document["snp"]["guest"]
    if "kernel_cmdline" not in guest:
        return
    if guest.get("kernel_cmdline_terminator") != "nul":
        raise ValueError("a published kernel command line is hashed with its terminating NUL")
    if guest.get("kernel_cmdline_sha256") != "sha256:" + kernel_cmdline_sha256(guest["kernel_cmdline"]):
        raise ValueError("snp.guest.kernel_cmdline does not hash to snp.guest.kernel_cmdline_sha256")


def _publish_guest(snp: dict[str, Any], update: dict[str, Any]) -> None:
    """Describe the guest of a recomputation that ``promote`` accepted."""
    version = update["kata_version"]
    if version != snp["guest"].get("kata_version"):
        release = kata_releases.KATA_RELEASES[version]
        snp["guest"].update({
            "kata_version": version,
            "kata_commit": release["commit"],
            "firmware_sha256": "sha256:" + release["firmware_sha256"],
            "kernel_sha256": "sha256:" + release["kernel_sha256"],
            "effective_vcpus": release["vcpus"],
            "cpu_family": release["vcpu_type"],
            "composition_ref": f"https://github.com/kata-containers/kata-containers/blob/{version}/versions.yaml",
        })
    _publish_cmdline(snp, update)


def _publish_cmdline(snp: dict[str, Any], update: dict[str, Any]) -> None:
    snp["guest"]["kernel_cmdline_sha256"] = "sha256:" + update["kernel_cmdline_sha256"]
    snp["guest"]["kernel_cmdline"] = update["kernel_cmdline"]
    snp["guest"]["kernel_cmdline_terminator"] = "nul"


def publish_kernel_cmdline(document: dict[str, Any], *, guest_update: Any) -> dict[str, Any] | None:
    """Return the unsigned next revision that publishes the current command line.

    For the release that is already current. ``document`` must already be
    signature-verified by the caller. The recomputation must reproduce the
    launch measurement the document names, over the firmware, kernel, vCPUs,
    CPU model and tool it names, and its command line must hash to the
    ``kernel_cmdline_sha256`` the document already carries: the revision adds
    the preimage of a hash that is already signed, and changes nothing else.
    Returns ``None`` when the document already publishes that command line.
    """
    update = _validated_guest_update(guest_update)
    version = document.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("document has no positive version")
    _, current_measurement, _ = _current_identity(document)
    _check_guest_update(document, update, current_measurement)
    _check_same_cmdline(document, update)
    guest = document["snp"]["guest"]
    if guest.get("kernel_cmdline") == update["kernel_cmdline"] and guest.get("kernel_cmdline_terminator") == "nul":
        return None
    entries = release_measurements.accepted_release_entries(document)
    updated = deepcopy(document)
    updated.pop("signature", None)
    _publish_cmdline(updated["snp"], update)
    updated["version"] = version + 1
    check_kernel_cmdline(updated)
    if release_measurements.accepted_release_entries(updated) != entries:
        raise ValueError("publishing the command line must not change release_measurements")
    return updated


def _require(pattern: re.Pattern[str], value: Any, name: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise ValueError(f"{name} is malformed")
    return value


def _split_image_ref(image_ref: Any) -> tuple[str, str]:
    if (
        not isinstance(image_ref, str)
        or release_measurements._IMAGE_REF.fullmatch(image_ref) is None
    ):
        raise ValueError("image_ref must contain the full LiteLLM tag and digest")
    tag, digest = image_ref.split(":", 1)[1].split("@", 1)
    return tag, digest


def provenance_from_attestations(envelopes: list[dict[str, Any]], *, image_ref: str) -> dict[str, str]:
    """Return build_run, source_commit and base_image from SLSA provenance.

    ``envelopes`` are the DSSE envelopes printed by ``cosign verify-attestation
    --type slsaprovenance`` after it verified them against the kubetee-prod
    build identity. Every verified statement must name the exact image digest
    and tag and agree on one build; anything else is refused.
    """
    tag, digest = _split_image_ref(image_ref)
    if not isinstance(envelopes, list) or not envelopes:
        raise ValueError("no verified SLSA provenance attestation")
    found = set()
    for envelope in envelopes:
        if not isinstance(envelope, dict) or envelope.get("payloadType") != "application/vnd.in-toto+json":
            raise ValueError("attestation is not an in-toto DSSE envelope")
        try:
            statement = json.loads(base64.b64decode(envelope["payload"], validate=True))
            subjects = statement["subject"]
            predicate = statement["predicate"]
            builder = predicate["builder"]["id"]
            source = predicate["invocation"]["configSource"]["uri"]
            parameters = predicate["invocation"]["parameters"]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"attestation statement is malformed: {exc}") from exc
        if statement.get("predicateType") != "https://slsa.dev/provenance/v0.2":
            raise ValueError("attestation is not SLSA provenance v0.2")
        if predicate.get("buildType") != "kubetee-litellm-overlay/v1":
            raise ValueError("attestation names an unexpected build type")
        if subjects != [{"name": IMAGE_REPOSITORY, "digest": {"sha256": digest.split(":", 1)[1]}}]:
            raise ValueError("attestation subject is not the exact candidate digest")
        if parameters.get("tag") != tag:
            raise ValueError("attestation names another image tag")
        _require(_BUILD_RUN, builder, "builder id")
        match = _CONFIG_SOURCE.fullmatch(source) if isinstance(source, str) else None
        if match is None:
            raise ValueError("attestation configSource is not a KubeTEE-AI/litellm commit")
        base_digest = _require(_DIGEST, parameters.get("baseDigest"), "baseDigest")
        found.add((builder, match.group(1), f"{BASE_REPOSITORY}@{base_digest}"))
    if len(found) != 1:
        raise ValueError("verified attestations disagree about the build")
    build_run, source_commit, base_image = found.pop()
    return {"build_run": build_run, "source_commit": source_commit, "base_image": base_image}


def _current_identity(document: dict[str, Any]) -> tuple[str, str, str]:
    try:
        return (
            document["provenance"]["image_ref"],
            document["snp"]["launch_measurement"]["sha384"],
            document["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"],
        )
    except (KeyError, TypeError) as exc:
        raise ValueError("document has no complete current production record") from exc


def is_current(document: dict[str, Any], *, image_ref: str, host_data: str, measurement: str) -> bool:
    """Return whether the current record describes this release as it runs.

    ``measurement`` is the one the live reports carry. The same image and
    InitData in a guest with another launch measurement (another Kata version,
    another command line) is not current: the record describes a guest that no
    replica runs any more.
    """
    return _current_identity(document) == (image_ref, measurement, host_data)


def live_identity(
    document: dict[str, Any], observations: Any, *, host_data: str, expected_pods: int = 3,
) -> tuple[str, list[dict[str, str]]]:
    """Return the one launch measurement the live reports carry, and the pods."""
    attestation = document.get("attestation")
    if not isinstance(attestation, dict) or not isinstance(attestation.get("machine_identity"), dict):
        raise ValueError("document has no machine identity record")
    revoked = {
        entry["chip_id"] for entry in attestation["machine_identity"].get("revoked", [])
        if isinstance(entry, dict) and isinstance(entry.get("chip_id"), str)
    }
    return _validate_observations(
        observations, host_data=host_data, expected_pods=expected_pods, revoked=revoked,
    )


def _validate_observations(
    observations: Any, *, host_data: str, expected_pods: int, revoked: set[str]
) -> tuple[str, list[dict[str, str]]]:
    if not isinstance(expected_pods, int) or isinstance(expected_pods, bool) or expected_pods < 1:
        raise ValueError("expected_pods must be positive")
    if not isinstance(observations, list):
        raise ValueError("observations must be a list")
    by_pod: dict[str, dict[str, str]] = {}
    for observation in observations:
        if not isinstance(observation, dict) or set(observation) != {
            "pod", "chip_id", "measurement", "host_data", "report_sha256", "verified_at",
        }:
            raise ValueError("observation has an unexpected shape")
        pod = _require(_POD, observation["pod"], "pod")
        _require(_HEX128, observation["chip_id"], "chip_id")
        _require(_HEX96, observation["measurement"], "measurement")
        _require(_HEX64, observation["report_sha256"], "report_sha256")
        release_measurements._parse_rfc3339(observation["verified_at"])
        if observation["host_data"] != host_data:
            raise ValueError(f"pod {pod} serves host_data {observation['host_data']}, not the candidate")
        if observation["chip_id"] in revoked:
            raise ValueError(f"pod {pod} runs on a revoked CHIP_ID")
        known = by_pod.get(pod)
        if known is not None and (
            known["measurement"] != observation["measurement"]
            or known["chip_id"] != observation["chip_id"]
        ):
            raise ValueError(f"pod {pod} reported two identities")
        by_pod[pod] = dict(observation)
    if len(by_pod) != expected_pods:
        raise ValueError(f"expected {expected_pods} distinct production pods, observed {sorted(by_pod)}")
    measurements = {observation["measurement"] for observation in by_pod.values()}
    if len(measurements) != 1:
        raise ValueError("production pods report more than one launch measurement")
    return measurements.pop(), [by_pod[pod] for pod in sorted(by_pod)]


def promote(
    document: dict[str, Any],
    *,
    image_ref: Any,
    host_data: Any,
    host_data_sha384: Any,
    compressed_blob_sha256: Any,
    fleet_commit: Any,
    provenance: dict[str, str],
    observations: Any,
    expected_pods: int = 3,
    guest_update: Any = None,
) -> dict[str, Any]:
    """Return the unsigned next revision with the candidate as current.

    ``document`` must already be signature-verified by the caller. The
    previous current record becomes ``previous``; ``release_measurements`` is
    kept byte for byte. ``guest_update`` is the recomputation described in the
    module docstring, required exactly when the launch measurement changes.
    The current release whose guests restarted with another launch measurement
    is promoted by the same rules; ``previous`` then names the same release.
    """
    tag, digest = _split_image_ref(image_ref)
    _require(_HEX64, host_data, "host_data")
    _require(_HEX96, host_data_sha384, "host_data_sha384")
    if host_data_sha384[:64] != host_data:
        raise ValueError("host_data is not the 32-byte prefix of the InitData SHA-384")
    _require(_HEX64, compressed_blob_sha256, "compressed_blob_sha256")
    _require(_HEX40, fleet_commit, "fleet_commit")
    if not isinstance(provenance, dict) or set(provenance) != {"build_run", "source_commit", "base_image"}:
        raise ValueError("provenance must name build_run, source_commit and base_image")
    _require(_BUILD_RUN, provenance["build_run"], "build_run")
    _require(_HEX40, provenance["source_commit"], "source_commit")
    if (
        not isinstance(provenance["base_image"], str)
        or not provenance["base_image"].startswith(BASE_REPOSITORY + "@")
        or _DIGEST.fullmatch(provenance["base_image"].split("@", 1)[1]) is None
    ):
        raise ValueError("base_image is malformed")

    version = document.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("document has no positive version")
    current_image, current_measurement, current_host_data = _current_identity(document)
    entries = release_measurements.accepted_release_entries(document)
    measurement, pods = live_identity(
        document, observations, host_data=host_data, expected_pods=expected_pods,
    )
    if is_current(document, image_ref=image_ref, host_data=host_data, measurement=measurement):
        raise ValueError("the candidate is already the current production record")
    if guest_update is not None:
        guest_update = _validated_guest_update(guest_update)
    if measurement != current_measurement:
        if guest_update is None:
            raise ValueError(
                f"launch measurement changed from {current_measurement} to {measurement}: "
                "the snp.guest and snp.launch_measurement descriptions need a reviewed update"
            )
        _check_guest_update(document, guest_update, measurement)
    elif guest_update is not None:
        _check_guest_update(document, guest_update, measurement)
        _check_same_cmdline(document, guest_update)
    if not release_measurements.release_is_admitted(
        document, image_ref=image_ref, measurement=measurement, host_data=host_data,
    ):
        raise ValueError("the candidate tuple is not an entry of the signed document")

    old = deepcopy(document)
    updated = deepcopy(document)
    updated.pop("signature", None)
    updated["previous"] = {
        "version": version,
        "not_before": old["not_before"],
        "image_ref": current_image,
        "source_commit": old["provenance"]["source_commit"],
        "build_run": old["provenance"]["build_run"],
        "host_data": {
            "sha384_uncompressed_initdata_toml": old["snp"]["host_data"]["sha384_uncompressed_initdata_toml"],
            "sha384_uncompressed_initdata_toml_prefix32": current_host_data,
        },
    }
    provenance_record = updated["provenance"]
    provenance_record["source_commit"] = provenance["source_commit"]
    provenance_record["base_image"] = provenance["base_image"]
    provenance_record["image_ref"] = image_ref
    provenance_record["amd64_manifest_digest"] = digest
    provenance_record["build_run"] = provenance["build_run"]
    provenance_record["cosign_bundle"] = provenance["build_run"] + "/artifacts"

    snp = updated["snp"]
    snp["host_data"]["sha384_uncompressed_initdata_toml"] = "sha384:" + host_data_sha384
    snp["host_data"]["sha384_uncompressed_initdata_toml_prefix32"] = host_data
    snp["host_data"]["compressed_blob_sha256"] = "sha256:" + compressed_blob_sha256
    snp["images"] = {"litellm": image_ref, "fetch-secrets": image_ref}
    # The public copy of the exact InitData behind host_data (publish-gateway-config
    # writes it before a production pin exists). The Fleet repository is private,
    # so a link into it is one a reader cannot open.
    snp["guest"]["agent_policy_ref"] = f"{SITE}{gateway_configs.ARTIFACT_ROOT}/{host_data}/initdata.toml"
    if guest_update is not None:
        snp["launch_measurement"]["sha384"] = guest_update["launch_measurement"]
        _publish_guest(snp, guest_update)
    check_kernel_cmdline(updated)

    chips = sorted({pod["chip_id"] for pod in pods})
    latest = max(pods, key=lambda pod: (release_measurements._parse_rfc3339(pod["verified_at"]), pod["pod"]))
    identity = updated["attestation"]["machine_identity"]
    identity["active"] = [{"type": "amd-sev-snp-chip-id", "chip_id": chip} for chip in chips]
    identity["capture"] = {
        "captured_at": latest["verified_at"],
        "source": "authenticated-snp-attestation-report",
        "report_sha256": "sha256:" + latest["report_sha256"],
    }
    updated["attestation"]["observed_pod_identities"] = {
        pod["pod"]: {
            "verified_at": pod["verified_at"],
            "reference": f"{DOCUMENT_URL}#attestation.machine_identity.active.{chips.index(pod['chip_id'])}",
            "signature_checked": True,
        }
        for pod in pods
    }
    updated["attestation"]["all_replicas_verified"] = True
    updated["not_before"] = min(
        (pod["verified_at"] for pod in pods), key=release_measurements._parse_rfc3339,
    )
    updated["version"] = version + 1

    # Retention is untouched: the array is the same, and both the new current
    # and the new previous identity are protected from later eviction.
    if release_measurements.accepted_release_entries(updated) != entries:
        raise ValueError("promotion must not change release_measurements")
    new_identity = _current_identity(updated)
    if not any(release_measurements._release_identity(entry) == new_identity for entry in entries):
        raise ValueError("the new current record has no allowlist entry")
    # The old current entry is matched by its full identity, not its image: after
    # a layout change that kept the image, the record before it shares the image
    # and ages out like any previous record.
    old_identity = (current_image, current_measurement, current_host_data)
    for entry in entries:
        if release_measurements._release_identity(entry) != old_identity:
            continue
        if release_measurements._is_protected_production_entry(entry, old):
            if not release_measurements._is_protected_production_entry(entry, updated):
                raise ValueError("promotion would leave the old production entry unprotected")
    return updated
