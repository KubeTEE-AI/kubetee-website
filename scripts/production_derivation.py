"""Admission rules for a production entry derived from a staging measurement.

Production InitData declares the role ``litellm`` and staging declares
``staging-litellm``, so a staging guest can never report the production
host_data. The launch measurement is the same in both environments (same
vCPUs, kernel command line and Kata assets). A production entry may therefore
be signed before rollout only from:

* a directly measured entry (no ``derivation``) in the signed public document
  for the exact same image, measured on at least three distinct pods; and
* a production host_data that the website recomputed itself from a Fleet
  commit on ``main``, or from the up-to-date head of a Fleet pull request into
  ``main`` that changes only the production directory (a production change
  that keeps the image, signed before it is merged). A host_data supplied by
  the dispatcher is accepted only when it equals the recomputed value.

Pure functions, no I/O. Every refusal raises ``ValueError`` before any entry
exists, so a refused request cannot leave a signing payload behind.
"""

from __future__ import annotations

from copy import deepcopy
import re
from typing import Any

import release_measurements

MIN_STAGING_PODS = 3

_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEX96 = re.compile(r"[0-9a-f]{96}")
_COMMIT = re.compile(r"[0-9a-f]{40}")


def _require(pattern: re.Pattern[str], value: Any, name: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise ValueError(f"{name} is malformed")
    return value


def validate_request(
    *,
    image_ref: Any,
    requested_host_data: Any,
    recomputed_image_ref: Any,
    recomputed_host_data: Any,
    measurement: Any,
    fleet_commit: Any,
    recomputed_fleet_commit: Any,
    fleet_commit_on_main: Any,
    fleet_pull_request: Any = None,
    recomputed_pull_request: Any = None,
) -> None:
    """Refuse malformed or inconsistent inputs before reading the document."""
    if (
        not isinstance(image_ref, str)
        or release_measurements._IMAGE_REF.fullmatch(image_ref) is None
    ):
        raise ValueError("image_ref must contain the full LiteLLM tag and digest")
    _require(_HEX64, requested_host_data, "requested host_data")
    _require(_HEX64, recomputed_host_data, "recomputed host_data")
    if measurement is not None:
        _require(_HEX96, measurement, "measurement")
    _require(_COMMIT, fleet_commit, "fleet_commit")
    if fleet_pull_request is None:
        if recomputed_pull_request is not None:
            raise ValueError("host_data was recomputed from a pull request that was not requested")
        if fleet_commit_on_main is not True:
            raise ValueError("fleet_commit is not on pamanseau/fleet-kubetee main")
    else:
        if (
            not isinstance(fleet_pull_request, int)
            or isinstance(fleet_pull_request, bool)
            or fleet_pull_request < 1
        ):
            raise ValueError("fleet_pull_request must be a positive integer")
        if recomputed_pull_request != fleet_pull_request:
            raise ValueError("host_data was recomputed from another pull request")
        if fleet_commit_on_main is not False:
            raise ValueError("a pull request head must be recomputed as not yet on main")
    if recomputed_fleet_commit != fleet_commit:
        raise ValueError("host_data was recomputed from another Fleet commit")
    if recomputed_image_ref != image_ref:
        raise ValueError("recomputed image_ref differs from the requested image_ref")
    if recomputed_host_data != requested_host_data:
        raise ValueError(
            "requested host_data does not equal the host_data recomputed from "
            f"Fleet: requested {requested_host_data}, recomputed {recomputed_host_data}"
        )


def staging_basis(
    document: dict[str, Any],
    *,
    image_ref: str,
    measurement: str | None = None,
) -> dict[str, Any]:
    """Return the directly measured entry that establishes the measurement.

    Derived entries never count: a derivation cannot seed another one.
    """
    candidates = [
        entry
        for entry in release_measurements.accepted_release_entries(document)
        if entry["image_ref"] == image_ref
        and not release_measurements.is_derived(entry)
        and len(entry["pods"]) >= MIN_STAGING_PODS
        and (measurement is None or entry["measurement"] == measurement)
    ]
    if not candidates:
        raise ValueError(
            f"no directly measured entry with at least {MIN_STAGING_PODS} pods "
            f"for {image_ref}"
            + ("" if measurement is None else f" and measurement {measurement}")
        )
    measurements = {entry["measurement"] for entry in candidates}
    if len(measurements) != 1:
        raise ValueError(
            "the image has several measured launch classes; name one measurement"
        )
    return deepcopy(max(
        candidates,
        key=lambda entry: release_measurements._parse_rfc3339(entry["measured_at"]),
    ))


def newest_staging_measurement(document: dict[str, Any], *, image_ref: str) -> str | None:
    """Return the launch measurement staging measured last for an image.

    The same release has another launch measurement after a platform upgrade.
    An entry derived before the upgrade then still names the release but no
    longer the guest that would start, so a caller compares with this one.
    None when staging never measured the image. An error when its newest
    measurement has too few pods, as after measuring while the replicas ran on
    two platforms: an older answer would name a guest that may be gone.
    """
    measured = [
        (release_measurements._parse_rfc3339(entry["measured_at"]), entry)
        for entry in release_measurements.accepted_release_entries(document)
        if entry["image_ref"] == image_ref and not release_measurements.is_derived(entry)
    ]
    if not measured:
        return None
    latest = max(when for when, _ in measured)
    newest = [entry for when, entry in measured if when == latest]
    if any(len(entry["pods"]) < MIN_STAGING_PODS for entry in newest):
        raise ValueError(
            f"the newest staging measurement has fewer than {MIN_STAGING_PODS} pods: measure staging again"
        )
    if len({entry["measurement"] for entry in newest}) != 1:
        raise ValueError("the image has several newest launch measurements")
    return newest[0]["measurement"]


def existing_entry(
    document: dict[str, Any], *, image_ref: str, measurement: str, host_data: str
) -> dict[str, Any] | None:
    """Return the entry that already admits this exact tuple, if any."""
    for entry in release_measurements.accepted_release_entries(document):
        if (
            entry["image_ref"] == image_ref
            and entry["measurement"] == measurement
            and entry["host_data"] == host_data
        ):
            return deepcopy(entry)
    return None


def production_entry(
    basis: dict[str, Any],
    *,
    host_data: str,
    fleet_commit: str,
    website_run_id: int,
    derived_at: str,
) -> dict[str, Any]:
    """Build the derived production entry and validate it on its own."""
    if basis["host_data"] == host_data:
        raise ValueError("the staging entry already carries this host_data")
    entry = {
        "image_ref": basis["image_ref"],
        "measurement": basis["measurement"],
        "host_data": host_data,
        "measured_at": basis["measured_at"],
        "pods": list(basis["pods"]),
        "derivation": {
            "kind": release_measurements.DERIVATION_KIND,
            "staging_host_data": basis["host_data"],
            "staging_measured_at": basis["measured_at"],
            "fleet_repository": release_measurements.FLEET_REPOSITORY,
            "fleet_commit": fleet_commit,
            "initdata_path": release_measurements.PRODUCTION_INITDATA_PATH,
            "website_run_id": website_run_id,
            "derived_at": derived_at,
        },
    }
    release_measurements.accepted_release_entries({"release_measurements": [entry]})
    return entry


def plan(
    public_document: dict[str, Any],
    repository_document: dict[str, Any],
    *,
    image_ref: Any,
    requested_host_data: Any,
    recomputed_image_ref: Any,
    recomputed_host_data: Any,
    measurement: Any,
    fleet_commit: Any,
    recomputed_fleet_commit: Any,
    fleet_commit_on_main: Any,
    website_run_id: Any,
    derived_at: Any,
    fleet_pull_request: Any = None,
    recomputed_pull_request: Any = None,
) -> tuple[str, dict[str, Any]]:
    """Return ("already-admitted", entry) or ("sign", new_entry).

    Both documents must already be signature-verified by the caller. The
    staging basis must be in the PUBLIC document; the new revision extends the
    repository copy, which must be the same or a newer revision and must carry
    the same basis.
    """
    validate_request(
        image_ref=image_ref,
        requested_host_data=requested_host_data,
        recomputed_image_ref=recomputed_image_ref,
        recomputed_host_data=recomputed_host_data,
        measurement=measurement,
        fleet_commit=fleet_commit,
        recomputed_fleet_commit=recomputed_fleet_commit,
        fleet_commit_on_main=fleet_commit_on_main,
        fleet_pull_request=fleet_pull_request,
        recomputed_pull_request=recomputed_pull_request,
    )
    if not isinstance(website_run_id, int) or isinstance(website_run_id, bool) or website_run_id < 1:
        raise ValueError("website_run_id must be a positive integer")
    release_measurements._parse_rfc3339(derived_at)
    public_version = public_document.get("version")
    repository_version = repository_document.get("version")
    if (
        not isinstance(public_version, int)
        or not isinstance(repository_version, int)
        or repository_version < public_version
    ):
        raise ValueError("the repository document is older than the public document")

    basis = staging_basis(public_document, image_ref=image_ref, measurement=measurement)
    if basis not in release_measurements.accepted_release_entries(repository_document):
        raise ValueError("the repository document lacks the public staging entry")
    existing = existing_entry(
        repository_document,
        image_ref=image_ref,
        measurement=basis["measurement"],
        host_data=recomputed_host_data,
    )
    if existing is not None:
        return "already-admitted", existing
    entry = production_entry(
        basis,
        host_data=recomputed_host_data,
        fleet_commit=fleet_commit,
        website_run_id=website_run_id,
        derived_at=derived_at,
    )
    retained = release_measurements.add_release_measurement(repository_document, entry)
    if entry not in retained["release_measurements"]:
        raise ValueError("retention would drop the new production entry at once")
    return "sign", entry
