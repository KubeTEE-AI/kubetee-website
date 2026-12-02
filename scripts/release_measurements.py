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
_POD_NAME = re.compile(r"[0-9a-z][0-9a-z.-]+")


def _validate_entries(entries: Any) -> None:
    if not isinstance(entries, list) or not entries:
        raise ValueError("release_measurements must be a non-empty array")
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != _ENTRY_FIELDS:
            raise ValueError(
                "release entries must contain only image_ref, measurement, "
                "host_data, measured_at and pods"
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


def _is_protected_production_entry(
    entry: dict[str, Any], document: dict[str, Any]
) -> bool:
    identity = _release_identity(entry)
    try:
        current = (
            document["provenance"]["image_ref"],
            document["snp"]["launch_measurement"]["sha384"],
            document["snp"]["host_data"][
                "sha384_uncompressed_initdata_toml_prefix32"
            ],
        )
    except (KeyError, TypeError):
        current = None
    if identity == current:
        return True

    previous = document.get("previous")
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
    updated["release_measurements"] = entries[:5] + [
        existing
        for existing in entries[5:]
        if _is_protected_production_entry(existing, updated)
    ]
    return updated
