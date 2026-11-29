#!/usr/bin/env python3
"""Fail-closed AMD CHIP_ID + custody schema tests for the registry builder.

Registry entries MAY carry explicit instance identity (`machine_identity`,
`kubetee.snp-instance-identities/1`) and provenance custody (`machine_custody`)
exactly as the published SNP record contract does. When either is present both
must be, and every field is validated fail-closed: a malformed identity is a
hard build failure, never a passthrough.

All CHIP_IDs below are SYNTHETIC test fixtures. No production identity is
published here (there has been no signed CHIP_ID publication at all -- see
kubetee-subnet/docs/ATTESTATION-PHASE6-TRUST-BOOTSTRAP.md §3.4).
"""
from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
REGISTRY_BUILDER_PATH = ROOT / "scripts" / "build-tee-measurements-registry.py"

spec = importlib.util.spec_from_file_location("identity_registry_builder", REGISTRY_BUILDER_PATH)
rb = importlib.util.module_from_spec(spec)
sys.modules["identity_registry_builder"] = rb
spec.loader.exec_module(rb)


def entry(**overrides) -> dict:
    base = {
        "id": "snp-gateway-test-0001",
        "model": "litellm-snp-gateway",
        "tee": "snp",
        "role": "gateway",
        "runtime_class": "kata-qemu-snp-runtime-rs",
        "image_ref": "ghcr.io/kubetee-ai/litellm-database:test@sha256:" + "ab" * 32,
        "measurements": {"launch_measurement": "hex:" + "cd" * 48},
        "initdata": {"sha384": "00" * 48},
        "captured_at": "2026-11-29T00:00:00Z",
        "status": "active",
        "machine_identity": {
            "schema": "kubetee.snp-instance-identities/1",
            "policy": "required",
            "active": [{"type": "amd-sev-snp-chip-id", "chip_id": "00" * 64}],
            "revoked": [],
            "capture": {
                "captured_at": "2026-11-29T00:00:00Z",
                "source": "authenticated-snp-attestation-report",
                "report_sha256": "sha256:" + "11" * 32,
            },
        },
        "machine_custody": {
            "custodian": "kubetee-hardware-inventory",
            "inventory_ref": "https://inventory.example.invalid/snp/instances",
        },
    }
    base.update(overrides)
    return base


def test_identity_with_custody_is_accepted():
    normalized = rb.normalize_entry(entry())
    assert normalized["machine_identity"]["active"][0]["chip_id"] == "00" * 64
    assert normalized["machine_custody"]["custodian"] == "kubetee-hardware-inventory"


def test_identity_and_custody_are_inseparable():
    without_custody = entry()
    del without_custody["machine_custody"]
    with pytest.raises(SystemExit, match="custody"):
        rb.normalize_entry(without_custody)

    without_identity = entry()
    del without_identity["machine_identity"]
    with pytest.raises(SystemExit, match="custody"):
        rb.normalize_entry(without_identity)


def test_malformed_chip_ids_are_rejected():
    for bad_chip in ("AA" * 64, "00" * 63, "00" * 65, "", 42):
        probe = entry()
        probe["machine_identity"]["active"][0]["chip_id"] = bad_chip
        with pytest.raises(SystemExit, match="chip_id|identity"):
            rb.normalize_entry(probe)


def test_unknown_identity_or_custody_fields_are_rejected():
    def probe_identity():
        e = entry()
        e["machine_identity"]["host_label"] = "node-1"
        return e

    def probe_custody():
        e = entry()
        e["machine_custody"]["note"] = "extra"
        return e

    def probe_capture():
        e = entry()
        e["machine_identity"]["capture"]["host"] = "node-1"
        return e

    for probe in (probe_identity, probe_custody, probe_capture):
        with pytest.raises(SystemExit, match="identity|custody|shape|capture"):
            rb.normalize_entry(probe())


def test_capture_must_come_from_an_authenticated_report():
    bad_source = entry()
    bad_source["machine_identity"]["capture"]["source"] = "host-label"
    with pytest.raises(SystemExit, match="capture|source|authenticated"):
        rb.normalize_entry(bad_source)

    bad_digest = entry()
    bad_digest["machine_identity"]["capture"]["report_sha256"] = "ff" * 32
    with pytest.raises(SystemExit, match="report_sha256|capture"):
        rb.normalize_entry(bad_digest)


def test_capture_report_sha256_requires_the_literal_sha256_prefix_and_64_lowercase_hex():
    # The exact contract of Rust `capture.report_sha256` validation and the
    # `sha256Name` schema pattern (^sha256:[0-9a-f]{64}$): the LITERAL
    # `sha256:` prefix plus exactly 64 lowercase hex, nothing else.
    good = entry()
    good["machine_identity"]["capture"]["report_sha256"] = "sha256:" + "ab" * 32
    rb.normalize_entry(good)

    for bad_digest in (
        "ab" * 32,                       # bare hex: missing the sha256: prefix
        "sha256:" + "AB" * 32,           # uppercase hex is never normalized
        "sha256:" + "Ab" * 32,           # mixed case hex
        "sha256:" + "ab" * 31,           # 62 hex chars (too short)
        "sha256:" + "ab" * 33,           # 66 hex chars (too long)
        "sha256:" + "ab" * 32 + "ab",    # trailing junk after the digest
        "sha256:sha256:" + "ab" * 32,    # double prefix
        "SHA256:" + "ab" * 32,           # wrong-case prefix
        "sha256;" + "ab" * 32,           # malformed separator
        "sha256:",                       # prefix only
        "",                              # empty
        None,                            # non-string
        42,                              # non-string
        ["sha256:" + "ab" * 32],         # non-string
    ):
        probe = entry()
        probe["machine_identity"]["capture"]["report_sha256"] = bad_digest
        with pytest.raises(SystemExit, match="report_sha256"):
            rb.normalize_entry(probe)


def test_revoked_entries_require_metadata_and_cannot_shadow_active():
    missing_reason = entry()
    missing_reason["machine_identity"]["revoked"] = [{
        "type": "amd-sev-snp-chip-id", "chip_id": "11" * 64,
        "revoked_at": "2026-11-29T00:00:00Z",
    }]
    with pytest.raises(SystemExit, match="revok|shape"):
        rb.normalize_entry(missing_reason)

    shadow = entry()
    shadow["machine_identity"]["revoked"] = [{
        "type": "amd-sev-snp-chip-id", "chip_id": "00" * 64,
        "revoked_at": "2026-11-29T00:00:00Z", "reason": "decommission",
    }]
    with pytest.raises(SystemExit, match="active and revoked|revok"):
        rb.normalize_entry(shadow)


def test_empty_active_identity_is_rejected():
    probe = entry()
    probe["machine_identity"]["active"] = []
    with pytest.raises(SystemExit, match="identity|active"):
        rb.normalize_entry(probe)


def test_identity_schema_and_policy_are_pinned():
    bad_schema = entry()
    bad_schema["machine_identity"]["schema"] = "kubetee.snp-instance-identities/2"
    with pytest.raises(SystemExit, match="schema|identity"):
        rb.normalize_entry(bad_schema)

    bad_policy = entry()
    bad_policy["machine_identity"]["policy"] = "optional"
    with pytest.raises(SystemExit, match="policy|identity"):
        rb.normalize_entry(bad_policy)


def test_amd_chip_id_identity_is_snp_only():
    probe = entry(tee="tdx")
    with pytest.raises(SystemExit, match="snp|tee|identity"):
        rb.normalize_entry(probe)
