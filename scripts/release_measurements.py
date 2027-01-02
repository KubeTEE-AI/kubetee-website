"""Pure helpers for the signed SNP release-measurement allowlist."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import re
from typing import Any


_IMAGE_REF = re.compile(
    r"ghcr\.io/kubetee-ai/litellm-database:[A-Za-z0-9._+-]+"
    r"@sha256:[0-9a-f]{64}"
)
_RFC3339 = re.compile(
    r"(\d{4}-\d{2}-\d{2})[Tt]"
    r"(\d{2}:\d{2}:\d{2})(\.\d+)?"
    r"([Zz]|[+-]\d{2}:\d{2})"
)


def _parse_rfc3339(value: Any) -> datetime:
    if not isinstance(value, str) or _RFC3339.fullmatch(value) is None:
        raise ValueError("measured_at must be an RFC3339 timestamp")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00").replace("z", "+00:00"))
    except ValueError as exc:
        raise ValueError("measured_at must be an RFC3339 timestamp") from exc


_ENTRY_FIELDS = frozenset({
    "image_ref", "measurement", "host_data", "measured_at", "pods",
})
_OPTIONAL_ENTRY_FIELDS = frozenset({"derivation"})
_POD_NAME = re.compile(r"[0-9a-z][0-9a-z.-]+")

# A production entry signed before rollout. Its launch measurement and pods
# come from a directly measured staging entry for the same image; its host_data
# was recomputed by the website from the production InitData in Fleet main.
DERIVATION_KIND = "production-initdata-from-staging-measurement"
FLEET_REPOSITORY = "pamanseau/fleet-kubetee"
PRODUCTION_INITDATA_PATH = (
    "infrastructure/kubetee/infrastructure/litellm/production/initdata-litellm.toml"
)
_DERIVATION_FIELDS = frozenset({
    "kind", "staging_host_data", "staging_measured_at", "fleet_repository",
    "fleet_commit", "initdata_path", "website_run_id", "derived_at",
})
# The newest derived entries are kept even without a current production record
# to compare with; see _protected_derived_entries.
_PROTECTED_DERIVED_ENTRIES = 2


def is_derived(entry: dict[str, Any]) -> bool:
    """Return whether an entry was derived rather than measured directly."""
    return "derivation" in entry


def _validate_derivation(entry: dict[str, Any]) -> None:
    derivation = entry["derivation"]
    if not isinstance(derivation, dict) or set(derivation) != _DERIVATION_FIELDS:
        raise ValueError(
            "derivation must contain exactly " + ", ".join(sorted(_DERIVATION_FIELDS))
        )
    if derivation["kind"] != DERIVATION_KIND:
        raise ValueError("unknown derivation kind")
    staging_host_data = derivation["staging_host_data"]
    if (
        not isinstance(staging_host_data, str)
        or re.fullmatch(r"[0-9a-f]{64}", staging_host_data) is None
    ):
        raise ValueError("staging_host_data must be 64 lowercase hexadecimal characters")
    if staging_host_data == entry["host_data"]:
        raise ValueError("a derived entry must not repeat the staging host_data")
    _parse_rfc3339(derivation["staging_measured_at"])
    if derivation["staging_measured_at"] != entry["measured_at"]:
        raise ValueError("a derived entry keeps the staging measured_at")
    _parse_rfc3339(derivation["derived_at"])
    if derivation["fleet_repository"] != FLEET_REPOSITORY:
        raise ValueError("derivation names an unexpected Fleet repository")
    if (
        not isinstance(derivation["fleet_commit"], str)
        or re.fullmatch(r"[0-9a-f]{40}", derivation["fleet_commit"]) is None
    ):
        raise ValueError("fleet_commit must be a 40-hex commit id")
    if derivation["initdata_path"] != PRODUCTION_INITDATA_PATH:
        raise ValueError("derivation names an unexpected InitData path")
    run_id = derivation["website_run_id"]
    if not isinstance(run_id, int) or isinstance(run_id, bool) or run_id < 1:
        raise ValueError("website_run_id must be a positive integer")


def _validate_entries(entries: Any) -> None:
    if not isinstance(entries, list) or not entries:
        raise ValueError("release_measurements must be a non-empty array")
    for entry in entries:
        if (
            not isinstance(entry, dict)
            or not _ENTRY_FIELDS <= set(entry)
            or not set(entry) <= _ENTRY_FIELDS | _OPTIONAL_ENTRY_FIELDS
        ):
            raise ValueError(
                "release entries must contain only image_ref, measurement, "
                "host_data, measured_at, pods and an optional derivation"
            )
        _parse_rfc3339(entry["measured_at"])
        if (
            not isinstance(entry["image_ref"], str)
            or _IMAGE_REF.fullmatch(entry["image_ref"]) is None
        ):
            raise ValueError("image_ref must contain the full LiteLLM tag and digest")
        if (
            not isinstance(entry["measurement"], str)
            or re.fullmatch(r"[0-9a-f]{96}", entry["measurement"]) is None
        ):
            raise ValueError("measurement must be 96 lowercase hexadecimal characters")
        if (
            not isinstance(entry["host_data"], str)
            or re.fullmatch(r"[0-9a-f]{64}", entry["host_data"]) is None
        ):
            raise ValueError("host_data must be 64 lowercase hexadecimal characters")
        pods = entry["pods"]
        if (
            not isinstance(pods, list)
            or not pods
            or any(
                not isinstance(pod, str) or _POD_NAME.fullmatch(pod) is None
                for pod in pods
            )
            or len(pods) != len(set(pods))
        ):
            raise ValueError("pods must contain distinct valid pod identities")
        if is_derived(entry):
            _validate_derivation(entry)

    seen: dict[tuple[str, str, str], dict[str, Any]] = {}
    for entry in entries:
        identity = _release_identity(entry)
        if identity in seen:
            previous = seen[identity]
            kind = (
                "duplicate"
                if entry["measured_at"] == previous["measured_at"]
                and set(entry["pods"]) == set(previous["pods"])
                else "ambiguous duplicate"
            )
            raise ValueError(f"{kind} release measurement identity")
        seen[identity] = entry


def _release_identity(entry: dict[str, Any]) -> tuple[str, str, str]:
    return entry["image_ref"], entry["measurement"], entry["host_data"]


def staging_basis_identity(entry: dict[str, Any]) -> tuple[str, str, str]:
    """Return the identity of the staging entry a derived entry came from."""
    return entry["image_ref"], entry["measurement"], entry["derivation"]["staging_host_data"]


def accepted_release_entries(document: dict[str, Any]) -> list[dict[str, Any]]:
    """Return validated release entries from the array or legacy fallback."""
    if not isinstance(document, dict):
        raise ValueError("release measurement document must be an object")
    if "release_measurements" in document:
        entries = deepcopy(document["release_measurements"])
        _validate_entries(entries)
        return entries

    try:
        observed = document["attestation"]["observed_pod_identities"]
        entries = [{
            "image_ref": document["provenance"]["image_ref"],
            "measurement": document["snp"]["launch_measurement"]["sha384"],
            "host_data": document["snp"]["host_data"][
                "sha384_uncompressed_initdata_toml_prefix32"
            ],
            "measured_at": max(
                pod["verified_at"] for pod in observed.values()
            ),
            "pods": list(observed),
        }]
        previous = document.get("previous", {})
        if "measurement" in previous:
            entries.append({
                "image_ref": previous["image_ref"],
                "measurement": previous["measurement"],
                "host_data": previous["host_data"][
                    "sha384_uncompressed_initdata_toml_prefix32"
                ],
                "measured_at": previous["not_before"],
                "pods": list(previous["pods"]),
            })
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError(
            "document has neither a valid release_measurements array nor "
            "complete legacy current/previous measurements"
        ) from exc
    _validate_entries(entries)
    return entries


def release_is_admitted(
    document: dict[str, Any],
    *,
    image_ref: str,
    measurement: str,
    host_data: str,
) -> bool:
    """Return whether the exact image, launch measurement and host data match."""
    return any(
        entry["image_ref"] == image_ref
        and entry["measurement"] == measurement
        and entry["host_data"] == host_data
        for entry in accepted_release_entries(document)
    )


def _current_production_identity(document: dict[str, Any]) -> tuple[str, str, str] | None:
    try:
        return (
            document["provenance"]["image_ref"],
            document["snp"]["launch_measurement"]["sha384"],
            document["snp"]["host_data"][
                "sha384_uncompressed_initdata_toml_prefix32"
            ],
        )
    except (KeyError, TypeError):
        return None


def _protected_derived_entries(
    entries: list[dict[str, Any]], document: dict[str, Any]
) -> set[tuple[str, str, str]]:
    """Return the derived entries production may run beside its signed records.

    A release rolls before it is promoted, and its promotion can be refused.
    Until then production runs an entry the document does not name, and that
    entry was derived after the current record's. So every later one stays; it
    leaves with the next promotion, or when it is withdrawn.
    """
    derived = sorted(
        (entry for entry in entries if is_derived(entry)),
        key=lambda item: _parse_rfc3339(item["derivation"]["derived_at"]),
        reverse=True,
    )
    identities = [_release_identity(entry) for entry in derived]
    current = _current_production_identity(document)
    later = identities.index(current) if current in identities else 0
    return set(identities[:max(later, _PROTECTED_DERIVED_ENTRIES)])


def _is_protected_production_entry(
    entry: dict[str, Any], document: dict[str, Any]
) -> bool:
    if _release_identity(entry) == _current_production_identity(document):
        return True

    previous = document.get("previous")
    # The current release can be signed on another launch measurement before its
    # replicas restart with it (another Kata version). That entry stays too.
    try:
        if (entry["image_ref"], entry["host_data"]) == (
            document["provenance"]["image_ref"],
            document["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"],
        ):
            return True
    except (KeyError, TypeError):
        pass
    if not isinstance(previous, dict):
        return False
    try:
        image_matches = entry["image_ref"] == previous["image_ref"]
        host_data_matches = entry["host_data"] == previous["host_data"][
            "sha384_uncompressed_initdata_toml_prefix32"
        ]
    except (KeyError, TypeError):
        return False
    # v11 previous metadata has no measurement. Protect its full image and host
    # data across measurements rather than fabricating an identity or evicting it.
    measurement = previous.get("measurement")
    return image_matches and host_data_matches and (
        measurement is None or entry["measurement"] == measurement
    )


def add_release_measurement(
    document: dict[str, Any],
    entry: dict[str, Any],
) -> dict[str, Any]:
    """Return a new document with an entry added and retention applied."""
    updated = deepcopy(document)
    candidate = deepcopy(entry)
    _validate_entries([candidate])
    identity = _release_identity(candidate)
    entries = [
        existing
        for existing in accepted_release_entries(updated)
        if _release_identity(existing) != identity
    ]
    entries.append(candidate)
    _validate_entries(entries)
    entries.sort(key=lambda item: _parse_rfc3339(item["measured_at"]), reverse=True)
    protected_derived = _protected_derived_entries(entries, updated)
    kept = {_release_identity(existing) for existing in entries[:5]} | {
        _release_identity(existing)
        for existing in entries[5:]
        if _is_protected_production_entry(existing, updated)
        or _release_identity(existing) in protected_derived
    }
    # A production entry is only as good as the staging measurement behind it,
    # and a later change that keeps the image derives from that same entry.
    kept |= {
        staging_basis_identity(existing)
        for existing in entries
        if is_derived(existing) and _release_identity(existing) in kept
    }
    updated["release_measurements"] = [
        existing for existing in entries if _release_identity(existing) in kept
    ]
    return updated


def named_entries(
    document: dict[str, Any], *, image_ref: str, host_data: str,
) -> list[dict[str, Any]]:
    """Return every entry of one (image_ref, host_data), whatever its measurement."""
    return [
        entry for entry in accepted_release_entries(document)
        if entry["image_ref"] == image_ref and entry["host_data"] == host_data
    ]


def withdraw_release_measurement(
    document: dict[str, Any],
    *,
    image_ref: str,
    host_data: str,
    deployed: tuple[str, str],
    staging: tuple[str, str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return (new document, withdrawn entries) without the named release.

    Withdrawal takes a dropped release out of the signed allowlist, for
    example a production entry signed before a rollout that never happened. A
    release measured before and after a platform upgrade has one entry for
    each launch measurement; all of them go. It refuses, rather than guessing,
    when the name is malformed or matches nothing, when an entry is the
    current or previous production release (promotion and rollback rely on
    both), when the name is ``deployed`` or ``staging`` (the
    ``(image_ref, host_data)`` Fleet main deploys to production and to staging
    now: the document's current/previous fields change only at promotion,
    after the roll), when an entry that stays was derived from it, or when the
    list would become empty. The caller bumps the version and re-signs;
    nothing else in the document changes.
    """
    if not isinstance(image_ref, str) or _IMAGE_REF.fullmatch(image_ref) is None:
        raise ValueError("image_ref must contain the full LiteLLM tag and digest")
    if not isinstance(host_data, str) or re.fullmatch(r"[0-9a-f]{64}", host_data) is None:
        raise ValueError("host_data must be 64 lowercase hexadecimal characters")
    if not isinstance(document, dict) or "release_measurements" not in document:
        raise ValueError("the document has no release_measurements array to withdraw from")
    entries = accepted_release_entries(document)
    withdrawn = [
        entry for entry in entries
        if entry["image_ref"] == image_ref and entry["host_data"] == host_data
    ]
    if not withdrawn:
        raise ValueError("no signed release entry has this image_ref and host_data")
    if any(_is_protected_production_entry(entry, document) for entry in withdrawn):
        raise ValueError(
            "the entry is the current or previous production release; promote or roll "
            "back first, withdrawal never removes a release production relies on"
        )
    for environment, running in (("production", deployed), ("staging", staging)):
        if (image_ref, host_data) == tuple(running):
            raise ValueError(
                f"the entry is the tuple Fleet main deploys to {environment}; withdrawal "
                f"never removes what {environment} runs or is rolling onto"
            )
    remaining = [entry for entry in entries if entry not in withdrawn]
    if not remaining:
        raise ValueError("withdrawal would leave the release allowlist empty")
    identities = {_release_identity(entry) for entry in withdrawn}
    if any(is_derived(entry) and staging_basis_identity(entry) in identities for entry in remaining):
        raise ValueError(
            "a production entry that stays was derived from it; withdraw that entry first"
        )
    _validate_entries(remaining)
    updated = deepcopy(document)
    updated["release_measurements"] = remaining
    return updated, withdrawn


# --- the record of withdrawn entries ------------------------------------------
# measurements-withdrawals.json (repository root, not published, not signed)
# lists every entry a withdrawal removed, so nothing signs it again without an
# explicit, reviewed request.

_WITHDRAWAL_FIELDS = {"image_ref", "host_data", "measurement", "withdrawn_at", "request_id"}


def validate_withdrawals(record: Any) -> list[dict[str, Any]]:
    """Return the withdrawn rows of a record, or raise ValueError."""
    if not isinstance(record, dict) or set(record) != {"withdrawn"} or not isinstance(record["withdrawn"], list):
        raise ValueError("the withdrawal record must be {\"withdrawn\": [...]}")
    for row in record["withdrawn"]:
        if not isinstance(row, dict) or set(row) != _WITHDRAWAL_FIELDS:
            raise ValueError("a withdrawal row must have exactly " + ", ".join(sorted(_WITHDRAWAL_FIELDS)))
        if _IMAGE_REF.fullmatch(row["image_ref"]) is None or re.fullmatch(r"[0-9a-f]{64}", row["host_data"]) is None:
            raise ValueError("a withdrawal row names a malformed image_ref or host_data")
    return record["withdrawn"]


def is_withdrawn(record: Any, *, host_data: str) -> bool:
    """Return whether a withdrawal removed this host_data before.

    host_data alone decides: it is what a report proves, and the InitData
    behind it pins the image, so another image_ref in a request does not make
    it another release.
    """
    return any(row["host_data"] == host_data for row in validate_withdrawals(record))


def record_withdrawal(
    record: Any, entry: dict[str, Any], *, withdrawn_at: str, request_id: str,
) -> dict[str, Any]:
    """Return a new record with the withdrawn entry appended."""
    rows = deepcopy(validate_withdrawals(record))
    rows.append({
        "image_ref": entry["image_ref"],
        "host_data": entry["host_data"],
        "measurement": entry["measurement"],
        "withdrawn_at": withdrawn_at,
        "request_id": request_id,
    })
    updated = {"withdrawn": rows}
    validate_withdrawals(updated)
    return updated


def unpromoted_derived_entries(
    document: dict[str, Any], *, keep: tuple[str, str],
) -> list[dict[str, Any]]:
    """Return derived entries that are neither current nor previous production
    and are not the ``(image_ref, host_data)`` in ``keep``: early entries whose
    release was re-rolled or dropped, or whose change got another head. They
    stay admitted until retention or a withdrawal."""
    return [
        entry for entry in accepted_release_entries(document)
        if is_derived(entry)
        and (entry["image_ref"], entry["host_data"]) != tuple(keep)
        and not _is_protected_production_entry(entry, document)
    ]
