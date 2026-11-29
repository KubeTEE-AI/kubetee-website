#!/usr/bin/env python3
"""Build + sign the KubeTEE per-model TEE measurement REGISTRY (the one allowlist).

The registry is a SINGLE signed `.well-known/tee-measurements-registry.json` whose
`records[]` enumerate every deployed measured instance (model + image + registers).
A gateway or client needing to decide "is this observed TEE evidence legitimate?"
does NOT pin a per-model / per-image reference. It verifies the registry against
the pinned signing-key fingerprint and checks the observed registers match
**ANY active (non-expired) record**. Deploying a new measured model is one more
`records[]` entry + a re-sign -- never a code/env/doc pin on the verifier.

Per-record lifecycle (current + previous generation per chain, user decision
2026-11-26 — REPLACES the earlier 90-day clock, which was retired as overkill:
measurements change only at a rollout, so time-based re-capture was pure churn):
  * A record's GENERATION is its immutable `image_ref`; its CHAIN is
    (model, role, tee). The top 2 generations per chain (current + previous)
    stay ACTIVE so BOTH verify during AND after a rollout — the old generation
    keeps matching until the rollout completes, and doubles as the rollback
    window. A record leaves the allowlist only when a 3rd newer generation
    lands in its chain (`--prune`), or it is hard-expired / deprecated /
    revoked. Multiple records per generation (per-node RTMR0 captures,
    re-captures) are all kept while that generation is in the window.
  * `valid_until` is OPTIONAL and manual-only (e.g. throwaway canaries):
    absent = no expiry. A record past `valid_until`, or with
    `status: "deprecated"` / `"revoked"` / `"retired"`, never matches.
  * `supersedes` (optional metadata) names the record id this replaces.

Usage (offline sign; the private key never enters the repo or cluster):
  build-tee-measurements-registry.py \
      --entry entry-kimi.json --entry entry-mimo.json \
      --signing-key-file ~/kubetee-signing-keys/kubetee-measurements-2026-11-25.pem \
      --out public/.well-known/tee-measurements-registry.json

  # re-capture / add a model later, re-sign the whole registry:
  build-tee-measurements-registry.py --entries-dir entries/ --signing-key-file ... 

  # apply retention (current+previous per chain) + drop deprecated/expired:
  build-tee-measurements-registry.py --entries-dir entries/ --prune --signing-key-file ... 
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import ipaddress
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

KEY_ID = "kubetee-measurements-2026-11-25"
KEY_URL = "https://kubetee.ai/.well-known/tee-measurements-signing-key-2026.json"

# -- registry anti-rollback: signed transition-hash chain (Phase 6, §3.2) -------
# Each published revision carries a `chain` member binding it to the previous
# revision's transition hash (Contrast-style manifest history):
#   content_hash        = sha256(jcs(doc minus signature and chain))
#   transition_hash     = sha256(TAG || framed(content_hash) || framed(previous_transition_hash))
# where framed(x) = u64-be length || x and TAG is the ASCII domain-separation
# string below. The Ed25519 signature covers the doc INCLUDING `chain`, so the
# history cannot be spliced onto a signed record-set. A verifier that has ever
# seen a transition hash / revision keeps it as its floor and rejects anything
# served below it. Byte-identical construction to
# kubetee-attestation-verifier (src/registry.rs) -- the known-answer vector in
# tests/test_registry_chain.py pins the cross-language agreement.
TRANSITION_TAG = b"kubetee.registry.transition/1"
GENESIS_PREVIOUS = "00" * 32
CHAIN_ALGORITHM = "sha256"
# Retention: the top RETENTION_GENERATIONS (current + previous) immutable image
# generations per chain stay active so BOTH verify through and after a rollout
# (user decision 2026-11-26: measurements change only at rollout; the 90-day
# clock was retired as overkill).
RETENTION_GENERATIONS = 2

SCHEMA = "kubetee.tee-measurements-registry/1"

# Fields every entry must carry (identity + what is measured). `model`/`image_ref`
# are provenance/traceability for a human -- they are NOT part of the match (a
# match is same-tee + registers + active/not-expired; no per-model pin).
REQUIRED_ENTRY_FIELDS = (
    "id", "model", "tee", "runtime_class", "image_ref",
    "measurements", "initdata", "captured_at",
)


def jcs(obj) -> bytes:
    """RFC 8785 (JCS) bytes -- the exact serialization the registry signs over.
    Sorted keys, no whitespace, UTF-8. Identical to publish-tee-measurements.py."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _framed(part: bytes) -> bytes:
    return len(part).to_bytes(8, "big") + part


def content_hash(registry: dict) -> str:
    """sha256 over the JCS of the doc minus `signature` and `chain` (hex)."""
    unsigned = {k: v for k, v in registry.items() if k not in ("signature", "chain")}
    return hashlib.sha256(jcs(unsigned)).hexdigest()


def transition_hash(content_hex: str, previous_transition_hex: str) -> str:
    """sha256 over TAG || framed(content_hash) || framed(previous) (hex)."""
    preimage = TRANSITION_TAG + _framed(content_hex.encode()) + _framed(previous_transition_hex.encode())
    return hashlib.sha256(preimage).hexdigest()


def attach_chain(registry: dict, previous: dict | None) -> dict:
    """Bind `registry` to the previously published revision and stamp `chain`.

    - version = previous version + 1 (genesis: 1).
    - previous_transition_hash = the previous revision's chain.transition_hash.
      A predecessor WITHOUT a chain (pre-Phase-6 revision) is a chain bootstrap:
      the new revision chains from GENESIS and says so (`bootstrap: true`) --
      the pre-chain revision's content is still covered by the registry
      signature history, it just has no computable transition hash.
    - content_hash is computed BEFORE `chain` exists (it excludes `chain`), and
      `version` is set first so it is inside the hashed content.
    """
    if previous is None:
        version, prev_trans, bootstrap = 1, GENESIS_PREVIOUS, True
    else:
        version = int(previous.get("version") or 0) + 1
        prev_chain = previous.get("chain") or {}
        prev_trans = prev_chain.get("transition_hash") or GENESIS_PREVIOUS
        bootstrap = not prev_chain.get("transition_hash")
    registry["version"] = version
    c = content_hash(registry)
    t = transition_hash(c, prev_trans)
    chain = {
        "algorithm": CHAIN_ALGORITHM,
        "content_hash": c,
        "previous_transition_hash": prev_trans,
        "transition_hash": t,
    }
    if previous is not None:
        chain["previous_version"] = int(previous.get("version") or 0)
    if bootstrap and previous is not None:
        chain["bootstrap"] = True
    registry["chain"] = chain
    return registry


def verify_chain(registry: dict) -> None:
    """Self-check the chain member before writing (fail closed)."""
    chain = registry.get("chain") or {}
    for k in ("content_hash", "previous_transition_hash", "transition_hash"):
        v = chain.get(k) or ""
        if len(v) != 64 or any(c not in "0123456789abcdef" for c in v):
            raise SystemExit(f"chain.{k} missing or not 64 lowercase hex chars")
    c = content_hash(registry)
    if c != chain["content_hash"]:
        raise SystemExit(f"chain.content_hash mismatch: computed {c}, served {chain['content_hash']}")
    t = transition_hash(chain["content_hash"], chain["previous_transition_hash"])
    if t != chain["transition_hash"]:
        raise SystemExit(f"chain.transition_hash mismatch: computed {t}, served {chain['transition_hash']}")
    print("registry chain self-check: VERIFIED")


def _b64e(b: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


# --- explicit machine identity + custody schemas (fail closed) ----------------
# A registry entry MAY carry instance identity plus separate provenance custody.
# SNP pins the authenticated CHIP_ID. TDX pins the raw 16-byte PIID from verified
# Intel PCK collateral. Both use strict typed shapes; host labels and unverified
# metadata are never identity. Absence of both fields remains legacy UNPINNED.
_MACHINE_IDENTITY_SCHEMA = "kubetee.snp-instance-identities/1"
_MACHINE_IDENTITY_TYPE = "amd-sev-snp-chip-id"
_AUTHENTICATED_CAPTURE_SOURCE = "authenticated-snp-attestation-report"
_TDX_MACHINE_IDENTITY_SCHEMA = "kubetee.tdx-instance-identities/1"
_TDX_MACHINE_IDENTITY_TYPE = "intel-tdx-platform-instance-id"
_TDX_CAPTURE_SOURCE = "verified-intel-pck-collateral"
_TDX_PCK_CAS = ("platform-ca", "processor-ca")
_TDX_VERIFIERS = ("intel-dcap", "intel-trust-authority")


def _is_lower_hex(value: object, length: int) -> bool:
    return (
        isinstance(value, str)
        and len(value) == length
        and all(character in "0123456789abcdef" for character in value)
    )


_RFC3339_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})\Z"
)
_ABSOLUTE_URI_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:[!-~]+\Z")


def _validate_tdx_timestamp(value: object, *, rid: str, field: str) -> None:
    if not isinstance(value, str) or _RFC3339_RE.fullmatch(value) is None:
        raise SystemExit(
            f"entry {rid}: {field} must be RFC3339 with T separator and timezone"
        )
    try:
        parsed = _parse_ts(value)
    except (TypeError, ValueError):
        raise SystemExit(f"entry {rid}: {field} must be an RFC3339 timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise SystemExit(f"entry {rid}: {field} must include a timezone")


def _numeric_host_candidate(host: str) -> bool:
    without_dot = host[:-1] if host.endswith(".") else host
    last = without_dot.rsplit(".", 1)[-1]
    return bool(last) and (
        all("0" <= character <= "9" for character in last)
        or (
            last[:2].lower() == "0x"
            and all(character in "0123456789abcdefABCDEF" for character in last[2:])
        )
    )


def _valid_uri_authority(scheme: str, remainder: str) -> bool:
    special = scheme.lower() in ("http", "https")
    hierarchical = remainder[2:] if remainder.startswith("//") else None
    if special and hierarchical is None:
        return False
    if hierarchical is None:
        return True
    authority = re.split(r"[/\?#]", hierarchical, maxsplit=1)[0]
    if not authority:
        return False
    host_port = authority.rsplit("@", 1)[-1]
    if host_port.startswith("["):
        close = host_port.find("]")
        if close < 0:
            return False
        host = host_port[1:close]
        suffix = host_port[close + 1:]
        if not suffix:
            port = None
        elif suffix.startswith(":"):
            port = suffix[1:]
        else:
            return False
        if "%" in host:
            return False
        try:
            ipaddress.IPv6Address(host)
        except ValueError:
            return False
    else:
        if host_port.count(":") > 1:
            return False
        if ":" in host_port:
            host, port = host_port.rsplit(":", 1)
        else:
            host, port = host_port, None
        if "%" in host or any(
            not (character.isalnum() or character in ".-_") for character in host
        ):
            return False
        if _numeric_host_candidate(host):
            try:
                address = ipaddress.IPv4Address(host)
            except ValueError:
                return False
            if str(address) != host:
                return False
    if not host:
        return False
    if port is not None and (
        not port
        or any(not "0" <= character <= "9" for character in port)
        or int(port) > 65535
    ):
        return False
    return True


def _validate_tdx_inventory_ref(value: object, *, rid: str) -> None:
    error = f"entry {rid}: machine_custody.inventory_ref must be a valid absolute URI"
    if not isinstance(value, str) or _ABSOLUTE_URI_RE.fullmatch(value) is None:
        raise SystemExit(error)
    if (
        not value.isascii()
        or "\\" in value
        or re.search(r"%(?![0-9A-Fa-f]{2})", value)
        or any(ord(character) < 0x21 or ord(character) > 0x7E for character in value)
    ):
        raise SystemExit(error)
    scheme, remainder = value.split(":", 1)
    if not _valid_uri_authority(scheme, remainder):
        raise SystemExit(error)
    try:
        parts = urlsplit(value)
        # Accessing port is required: urlsplit defers invalid-port validation.
        _ = parts.port
        # urlsplit catches malformed IPv6 and invalid bracket syntax. A
        # hierarchical URI with // must also have a nonempty authority.
        if remainder.startswith("//") and not parts.netloc:
            raise SystemExit(error)
        if scheme.lower() in ("http", "https") and not parts.hostname:
            raise SystemExit(error)
    except (TypeError, ValueError):
        raise SystemExit(error) from None


def _validate_tdx_machine_identity(entry: dict) -> None:
    """Validate TDX PIID publication shape without claiming live verification.

    required always has active identities. optional permits active=[] only for
    a verified Processor CA capture (UNAVAILABLE downstream, never PASS). Any
    Platform CA capture needs a PIID, any Processor CA PIID is malformed, and
    active/revoked overlap is inconsistent in every mode.
    """
    identity = entry["machine_identity"]
    rid = entry.get("id", "?")
    if not isinstance(identity, dict) or set(identity) != {
        "schema", "policy", "active", "revoked", "capture"
    }:
        raise SystemExit(f"entry {rid}: TDX machine identity has an invalid typed shape")
    custody = entry["machine_custody"]
    if not isinstance(custody, dict) or set(custody) != {"custodian", "inventory_ref"}:
        raise SystemExit(f"entry {rid}: TDX machine custody has an invalid typed shape")
    if any(
        not isinstance(custody[field], str) or not custody[field].strip()
        for field in ("custodian", "inventory_ref")
    ):
        raise SystemExit(f"entry {rid}: TDX machine custody fields must be nonempty")
    _validate_tdx_inventory_ref(custody["inventory_ref"], rid=rid)
    if identity["policy"] not in ("required", "optional"):
        raise SystemExit(f"entry {rid}: TDX machine identity policy has an invalid value")
    active = identity["active"]
    revoked = identity["revoked"]
    if not isinstance(active, list):
        raise SystemExit(f"entry {rid}: TDX machine identity active must be a list")
    if not isinstance(revoked, list):
        raise SystemExit(f"entry {rid}: TDX machine identity revoked must be a list")
    capture = identity["capture"]
    if not isinstance(capture, dict) or set(capture) != {
        "captured_at", "source", "pck_ca", "quote_sha256", "verifier"
    }:
        raise SystemExit(f"entry {rid}: TDX machine identity capture has an invalid typed shape")
    _validate_tdx_timestamp(capture["captured_at"], rid=rid, field="capture.captured_at")
    if capture["source"] != _TDX_CAPTURE_SOURCE:
        raise SystemExit(f"entry {rid}: capture.source must be {_TDX_CAPTURE_SOURCE}")
    if capture["verifier"] not in _TDX_VERIFIERS:
        raise SystemExit(f"entry {rid}: capture.verifier must identify an Intel verifier")
    digest = capture["quote_sha256"]
    if (
        not isinstance(digest, str)
        or not digest.startswith("sha256:")
        or not _is_lower_hex(digest.removeprefix("sha256:"), 64)
    ):
        raise SystemExit(
            f"entry {rid}: capture.quote_sha256 must be 'sha256:' + 64 lowercase hex"
        )
    pck_ca = capture["pck_ca"]
    if pck_ca not in _TDX_PCK_CAS:
        raise SystemExit(f"entry {rid}: TDX capture.pck_ca has an invalid value")
    if pck_ca == "platform-ca" and not active:
        raise SystemExit(f"entry {rid}: Platform CA without a PIID is rejected")
    if pck_ca == "processor-ca" and active:
        raise SystemExit(f"entry {rid}: a PIID on a Processor CA PCK is malformed")
    if identity["policy"] == "required" and not active:
        raise SystemExit(f"entry {rid}: required TDX identity needs a nonempty active allowlist")

    def check_piid(entry_map: dict, *, is_revoked: bool) -> str:
        required = {"type", "platform_instance_id"} | (
            {"revoked_at", "reason"} if is_revoked else set()
        )
        if not isinstance(entry_map, dict) or set(entry_map) != required:
            raise SystemExit(f"entry {rid}: TDX machine identity entry has an invalid typed shape")
        if entry_map["type"] != _TDX_MACHINE_IDENTITY_TYPE:
            raise SystemExit(f"entry {rid}: identity type must be {_TDX_MACHINE_IDENTITY_TYPE}")
        piid = entry_map["platform_instance_id"]
        if not _is_lower_hex(piid, 32):
            raise SystemExit(
                f"entry {rid}: platform_instance_id must be raw 16-byte lowercase hex (32 hex)"
            )
        if is_revoked:
            if not isinstance(entry_map["reason"], str) or not entry_map["reason"].strip():
                raise SystemExit(f"entry {rid}: revocation reason must be nonempty")
            _validate_tdx_timestamp(entry_map["revoked_at"], rid=rid, field="revoked_at")
        return piid

    active_piids = {check_piid(entry_map, is_revoked=False) for entry_map in active}
    revoked_piids = {check_piid(entry_map, is_revoked=True) for entry_map in revoked}
    if active_piids & revoked_piids:
        raise SystemExit(f"entry {rid}: PIID cannot be active and revoked at once")


def validate_machine_identity(entry: dict) -> None:
    """Fail-closed validation of `machine_identity` + `machine_custody`."""
    identity = entry.get("machine_identity")
    custody = entry.get("machine_custody")
    if identity is None and custody is None:
        if entry.get("tee") == "tdx" and (
            "machine_identity" in entry or "machine_custody" in entry
        ):
            raise SystemExit("explicit null TDX identity/custody is malformed, not legacy UNPINNED")
        return
    rid = entry.get("id", "?")
    if identity is None or custody is None:
        raise SystemExit(
            f"entry {rid}: machine_identity and machine_custody are inseparable "
            "-- custody is required as a separate provenance object"
        )
    if (
        entry.get("tee") == "tdx"
        and isinstance(identity, dict)
        and identity.get("schema") == _TDX_MACHINE_IDENTITY_SCHEMA
    ):
        _validate_tdx_machine_identity(entry)
        return
    if entry.get("tee") != "snp":
        raise SystemExit(
            f"entry {rid}: unsupported machine identity schema/tee pairing "
            "(SNP CHIP_ID requires tee=snp; TDX PIID requires tee=tdx)"
        )
    if not isinstance(identity, dict) or set(identity) != {
        "schema", "policy", "active", "revoked", "capture"
    }:
        raise SystemExit(f"entry {rid}: machine identity has an invalid typed shape")
    if identity["schema"] != _MACHINE_IDENTITY_SCHEMA:
        raise SystemExit(f"entry {rid}: machine identity schema mismatch")
    if identity["policy"] != "required":
        raise SystemExit(f"entry {rid}: machine identity policy must be required")
    if not isinstance(custody, dict) or set(custody) != {"custodian", "inventory_ref"}:
        raise SystemExit(f"entry {rid}: machine custody has an invalid typed shape")
    if any(
        not isinstance(custody[field], str) or not custody[field].strip()
        for field in ("custodian", "inventory_ref")
    ):
        raise SystemExit(f"entry {rid}: machine custody fields must be nonempty")

    active = identity["active"]
    revoked = identity["revoked"]
    if not isinstance(active, list) or not active:
        raise SystemExit(f"entry {rid}: machine identity requires a nonempty active list")
    if not isinstance(revoked, list):
        raise SystemExit(f"entry {rid}: machine identity revoked must be a list")

    def check(entry_map: dict, *, is_revoked: bool) -> str:
        required = {"type", "chip_id"} | ({"revoked_at", "reason"} if is_revoked else set())
        if not isinstance(entry_map, dict) or set(entry_map) != required:
            raise SystemExit(f"entry {rid}: machine identity entry has an invalid typed shape")
        if entry_map["type"] != _MACHINE_IDENTITY_TYPE:
            raise SystemExit(f"entry {rid}: machine identity entry type must be {_MACHINE_IDENTITY_TYPE}")
        if not _is_lower_hex(entry_map["chip_id"], 128):
            raise SystemExit(f"entry {rid}: machine identity chip_id must be 64-byte lowercase hex")
        if is_revoked and any(
            not isinstance(entry_map[field], str) or not entry_map[field].strip()
            for field in ("revoked_at", "reason")
        ):
            raise SystemExit(f"entry {rid}: revoked_at and reason metadata must be nonempty")
        return entry_map["chip_id"]

    active_chips = {check(entry_map, is_revoked=False) for entry_map in active}
    revoked_chips = {check(entry_map, is_revoked=True) for entry_map in revoked}
    overlap = active_chips & revoked_chips
    if overlap:
        raise SystemExit(
            f"entry {rid}: authenticated CHIP_ID cannot be active and revoked at once"
        )
    capture = identity["capture"]
    if not isinstance(capture, dict) or set(capture) != {
        "captured_at", "source", "report_sha256"
    }:
        raise SystemExit(f"entry {rid}: machine identity capture metadata has an invalid shape")
    if not isinstance(capture["captured_at"], str) or not capture["captured_at"].strip():
        raise SystemExit(f"entry {rid}: machine identity requires capture.captured_at")
    _parse_ts(capture["captured_at"])
    if capture["source"] != _AUTHENTICATED_CAPTURE_SOURCE:
        raise SystemExit(
            f"entry {rid}: capture.source must be {_AUTHENTICATED_CAPTURE_SOURCE} "
            "(host labels are never identity)"
        )
    # `capture.report_sha256` is the LITERAL `sha256:` prefix plus exactly 64
    # lowercase hex and nothing else — the same contract as Rust
    # (strip_prefix("sha256:") + 64 lowercase hex, uppercase rejected, never
    # normalized) and the `sha256Name` schema pattern (^sha256:[0-9a-f]{64}$).
    # No coercion and no optional prefix: a bare digest, a double prefix,
    # wrong-case prefix or hex, or any extra characters all fail closed.
    digest = capture["report_sha256"]
    if (
        not isinstance(digest, str)
        or not digest.startswith("sha256:")
        or not _is_lower_hex(digest.removeprefix("sha256:"), 64)
    ):
        raise SystemExit(
            f"entry {rid}: capture.report_sha256 must be 'sha256:' + 64 lowercase hex"
        )


def _parse_ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def _fmt_ts(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _validate_tdx_record_fields(entry: dict) -> None:
    """Reject malformed selection fields before a TDX record can be published."""
    rid = entry.get("id", "?")
    if entry.get("tee") != "tdx":
        raise SystemExit(f"entry {rid}: tee must be exactly 'tdx'")
    if entry.get("status") not in ("active", "deprecated", "revoked", "retired"):
        raise SystemExit(
            f"entry {rid}: status must be an explicit active, deprecated, revoked, or retired string"
        )
    if "valid_until" in entry:
        _validate_tdx_timestamp(entry["valid_until"], rid=rid, field="valid_until")
    measurements = entry.get("measurements")
    if not isinstance(measurements, dict) or not measurements:
        raise SystemExit(f"entry {rid}: measurements must be a nonempty object")
    for name, value in measurements.items():
        if not isinstance(value, str) or not value:
            raise SystemExit(
                f"entry {rid}: measurements.{name} must be a nonempty string"
            )
        if not name.startswith("_"):
            normalized = value.removeprefix("hex:")
            if not value.strip() or not normalized.strip():
                raise SystemExit(
                    f"entry {rid}: measurements.{name} must have a "
                    "non-whitespace value after one optional 'hex:' prefix"
                )


def normalize_entry(entry: dict) -> dict:
    """Validate + derive lifecycle status onto one record entry.

    `valid_until` is OPTIONAL (manual hard-expiry only, e.g. throwaway canaries)
    — never auto-stamped. Absent = no expiry. An explicitly-past `valid_until`
    materializes as status=deprecated (the matcher skips it either way).
    """
    if not isinstance(entry, dict):
        raise SystemExit("registry entry must be an object")
    if not isinstance(entry.get("id"), str) or not entry["id"]:
        raise SystemExit("registry entry id must be a nonempty string")
    if entry.get("tee") == "tdx" and "attestation" in entry:
        raise SystemExit(
            "entry {}: TDX machine_identity and machine_custody must be direct "
            "record fields, not entry.attestation".format(entry["id"])
        )
    missing = [k for k in REQUIRED_ENTRY_FIELDS if k not in entry]
    if missing:
        raise SystemExit(f"entry {entry.get('id', '?')}: missing {missing}")
    if entry.get("tee") == "tdx":
        _validate_tdx_record_fields(entry)
    _parse_ts(entry["captured_at"])  # must be RFC3339
    validate_machine_identity(entry)  # fail closed on identity/custody shape
    valid_until = entry.get("valid_until")
    if valid_until:
        _parse_ts(valid_until)
    if entry.get("status") not in ("active", "deprecated", "revoked", "retired"):
        entry["status"] = "active"
    if entry["status"] == "active" and valid_until and _parse_ts(valid_until) <= dt.datetime.now(dt.timezone.utc):
        entry["status"] = "deprecated"  # manual hard-expiry reached
    return entry


def load_entries(args) -> list[dict]:
    entries: list[dict] = []
    if args.entries_dir:
        for p in sorted(Path(args.entries_dir).glob("*.json")):
            entries.append(json.loads(p.read_text()))
    for p in args.entry or []:
        entries.append(json.loads(Path(p).read_text()))
    if not entries:
        raise SystemExit("no entries given (--entry or --entries-dir)")
    ids = [e.get("id") for e in entries]
    if len(ids) != len(set(ids)):
        raise SystemExit(f"duplicate record ids: {ids}")
    return [normalize_entry(e) for e in entries]


def _chain_key(rec: dict) -> tuple:
    """Supersession chain: one (model, role, tee) family rolls versions together."""
    return (rec.get("model"), rec.get("role"), rec.get("tee"))


def _generation(rec: dict) -> str:
    """One GENERATION = one immutable image (content-addressed `image_ref`).

    Per-node RTMR0 captures and re-captures of the SAME image share a
    generation (all kept together while that generation is in the window).
    """
    return str(rec.get("image_ref") or rec.get("id"))


def retention(entries: list[dict]) -> list[dict]:
    """Keep the top RETENTION_GENERATIONS (current + previous) per chain.

    Newest-first by `captured_at`; all records of an in-window generation are
    kept (per-node captures), and only the records of generations older than
    the window are dropped. This is what makes mid-rollout verification work:
    a new generation is captured and published BEFORE the rollout, so the
    previous generation must stay matchable until the rollout completes.
    """
    chains: dict[tuple, list[dict]] = {}
    for e in entries:
        chains.setdefault(_chain_key(e), []).append(e)
    keep: list[dict] = []
    dropped: list[str] = []
    for chain in sorted(chains, key=str):
        recs = sorted(chains[chain], key=lambda e: str(e.get("captured_at", "")), reverse=True)
        gens: list[str] = []
        for e in recs:
            g = _generation(e)
            if g not in gens:
                gens.append(g)
        in_window = set(gens[:RETENTION_GENERATIONS])
        for e in recs:
            if _generation(e) in in_window:
                keep.append(e)
            else:
                dropped.append(f"{e['id']} (generation {len(gens) - gens.index(_generation(e))} of {len(gens)} in chain {'/'.join(map(str, chain))})")
    if dropped:
        print(f"retention: dropped {len(dropped)} record(s) beyond current+previous per chain:")
        for d in dropped:
            print(f"  {d}")
    return keep


def prune(entries: list[dict]) -> list[dict]:
    """Retention housekeeping: apply current+previous per chain, drop dead records."""
    dead = [e for e in entries if e["status"] != "active"]
    if dead:
        print(f"pruned (deprecated/revoked/hard-expired): {[e['id'] for e in dead]}")
    alive = [e for e in entries if e["status"] == "active"]
    return retention(alive)


def build_registry(entries: list[dict]) -> dict:
    return {
        "schema": SCHEMA,
        "version": 1,
        "key_id": KEY_ID,
        "key_url": KEY_URL,
        "issued_at": _fmt_ts(dt.datetime.now(dt.timezone.utc)),
        "policy": {
            "match": "any-active-record",
            "match_note": (
                "Observed TEE evidence is legitimate iff its registers match ANY "
                "record with status=active and now < valid_until (when set), for "
                "the same `tee`. No per-model / per-image pin on the verifier."
            ),
            "retention": {
                "generations_per_chain": RETENTION_GENERATIONS,
                "chain": "model + role + tee (a chain rolls versions together)",
                "generation": "one immutable image_ref (content-addressed)",
                "note": (
                    "current + previous generation per chain stay ACTIVE so BOTH "
                    "verify during AND after a rollout (the old generation keeps "
                    "matching until the rollout completes, and is the rollback "
                    "window). A record leaves the allowlist only when a 3rd newer "
                    "generation lands in its chain (rebuild with --prune), or it "
                    "is hard-expired / deprecated / revoked. Measurements change "
                    "only at a rollout: there is no time-based re-capture."
                ),
            },
            "hard_expiry": (
                "valid_until is OPTIONAL and manual-only (e.g. throwaway canaries); "
                "absent = no expiry. A record past valid_until, or with status in "
                "{deprecated, revoked, retired}, never matches."
            ),
        },
        "records": entries,
    }


def sign_registry(registry: dict, key_pem: bytes) -> dict:
    unsigned = {k: v for k, v in registry.items() if k != "signature"}
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
    except ModuleNotFoundError as e:
        raise SystemExit(
            f"missing signing dependency ({e}) -- `pip install cryptography` in the "
            "interpreter running this script, or use the Homebrew python "
            "(/opt/homebrew/bin/python3.14, which ships it). The chain build and "
            "self-check already passed; only signing needs this dependency."
        ) from None
    key = load_pem_private_key(key_pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("signing key is not Ed25519")
    sig = key.sign(jcs(unsigned))
    registry["signature"] = {
        "alg": "ed25519",
        "key_id": KEY_ID,
        "canonicalization": "RFC8785-without-signature-member",
        "sig": _b64e(sig),
    }
    return registry


def verify_registry(registry: dict) -> None:
    """Self-check the signature before writing (never emit an unsigned/unverified
    registry -- it is the trust root for the gate)."""
    sig = registry.get("signature") or {}
    if sig.get("sig") in (None, "PENDING-SIGNATURE"):
        raise SystemExit("registry is unsigned -- refusing to write")
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    import base64
    x = os.environ.get("KUBETEE_REGISTRY_VERIFY_X")  # optional public-x self-check
    if x:
        der = bytes.fromhex("302a300506032b6570032100") + base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))
        pub = load_der_public_key(der)
        unsigned = {k: v for k, v in registry.items() if k != "signature"}
        pub.verify(base64.urlsafe_b64decode(sig["sig"] + "=" * (-len(sig["sig"]) % 4)), jcs(unsigned))
        print("registry signature self-check: VERIFIED")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--entry", action="append", type=Path,
                    help="a per-record entry JSON (repeatable)")
    ap.add_argument("--entries-dir", type=Path,
                    help="directory of per-record entry JSON files")
    ap.add_argument("--prune", action="store_true",
                    help="apply retention (current+previous per chain) and drop deprecated/expired records")
    ap.add_argument("--signing-key", help="Ed25519 PEM string")
    ap.add_argument("--signing-key-file", type=Path, help="Ed25519 PEM file (offline)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--previous", type=Path,
                    help="the previously published registry JSON (for the "
                         "transition-hash chain). Defaults to the current "
                         "contents of --out when present.")
    ap.add_argument("--require-signature", action="store_true", default=True,
                    help="fail closed if no signing key (default on)")
    a = ap.parse_args()

    entries = load_entries(a)
    if a.prune:
        entries = prune(entries)

    registry = build_registry(entries)

    # Anti-rollback chain: link this revision to the previously published one.
    previous = None
    prev_path = a.previous or (a.out if a.out.exists() else None)
    if prev_path and prev_path.exists():
        previous = json.loads(prev_path.read_text())
        print(f"chain: linking to previous revision "
              f"version={previous.get('version')} "
              f"transition={(previous.get('chain') or {}).get('transition_hash', '(pre-chain bootstrap)')}")
    else:
        print("chain: genesis revision (previous_transition_hash = 64 zeros)")
    registry = attach_chain(registry, previous)
    verify_chain(registry)

    key_pem = None
    if a.signing_key:
        key_pem = a.signing_key.encode() if a.signing_key.startswith("-----") else Path(a.signing_key).read_bytes()
    elif a.signing_key_file:
        key_path = Path(a.signing_key_file).expanduser()
        if not key_path.is_file():
            raise SystemExit(
                f"signing key file not found: {key_path} -- pass --signing-key-file "
                "/path/to/key.pem (the offline Ed25519 key). If it printed a path, "
                "check the flag value is not empty (an unset $VAR expands to nothing)."
            )
        key_pem = key_path.read_bytes()
    elif os.environ.get("TEE_MEASUREMENTS_SIGNING_KEY"):
        key_pem = os.environ["TEE_MEASUREMENTS_SIGNING_KEY"].encode()

    if not key_pem:
        raise SystemExit("signing key required -- the registry is the trust root; "
                         "never emit an unsigned one")

    registry = sign_registry(registry, key_pem)
    verify_registry(registry)

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(registry, indent=2) + "\n")
    print(f"wrote {a.out} with {len(entries)} record(s):")
    for e in entries:
        # valid_until is OPTIONAL (spec §5: reserved for manual hard-expiry); absent = no expiry.
        print(f"  [{e.get('status', '?')}] {e.get('id', '?'):32} "
              f"model={e.get('model', '?')} valid_until={e.get('valid_until', '(none)')}")


if __name__ == "__main__":
    main()
