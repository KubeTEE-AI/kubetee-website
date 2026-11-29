#!/usr/bin/env python3
"""TDX Platform Instance ID publication-schema and registry normalization tests.

Every PIID and quote digest below is a LOCAL SYNTHETIC FIXTURE generated from a
visible test marker. These are publication-shape tests only: they do not fetch
PCK collateral, parse a production certificate, or claim live TDX verification.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parent.parent
WELL_KNOWN = ROOT / "public" / ".well-known"
SCHEMA_PATH = WELL_KNOWN / "tdx-instance-identities.schema.json"
REGISTRY_BUILDER_PATH = ROOT / "scripts" / "build-tee-measurements-registry.py"

spec = importlib.util.spec_from_file_location("tdx_identity_registry_builder", REGISTRY_BUILDER_PATH)
rb = importlib.util.module_from_spec(spec)
sys.modules["tdx_identity_registry_builder"] = rb
spec.loader.exec_module(rb)

SYNTHETIC_PIID = b"SYNTHETIC-PIID!!".hex()
SYNTHETIC_REVOKED_PIID = b"REVOKED-TDX-PIID".hex()
CONFORMANCE_RAW_QUOTE = b"SYNTHETIC-TDX-WEBSITE-CONFORMANCE-RAW-QUOTE"
CONFORMANCE_FIXTURE_PATH = (
    ROOT.parent / "kubetee-attestation-verifier" / "tests" / "fixtures" /
    "website_tdx_piid_registry.json"
)


def entry(**overrides) -> dict:
    base = {
        "id": "synthetic-tdx-backend-test-0001",
        "model": "synthetic-tdx-backend",
        "tee": "tdx",
        "role": "backend",
        "runtime_class": "kata-qemu-tdx",
        "image_ref": "ghcr.io/kubetee-ai/synthetic:test@sha256:" + "ab" * 32,
        "measurements": {
            "mrtd": "hex:" + "00" * 48,
            "rtmr0": "hex:" + "11" * 48,
            "rtmr1": "hex:" + "22" * 48,
            "rtmr2": "hex:" + "33" * 48,
            "rtmr3": "hex:" + "44" * 48,
            "mrconfigid": "hex:" + "55" * 48,
        },
        "initdata": {"sha384": "00" * 48},
        "captured_at": "2026-11-29T00:00:00Z",
        "status": "active",
        "machine_identity": {
            "schema": "kubetee.tdx-instance-identities/1",
            "policy": "required",
            "active": [{
                "type": "intel-tdx-platform-instance-id",
                "platform_instance_id": SYNTHETIC_PIID,
            }],
            "revoked": [],
            "capture": {
                "captured_at": "2026-11-29T00:00:00Z",
                "source": "verified-intel-pck-collateral",
                "pck_ca": "platform-ca",
                "quote_sha256": "sha256:" + "22" * 32,
                "verifier": "intel-dcap",
            },
        },
        "machine_custody": {
            "custodian": "synthetic-kubetee-hardware-inventory",
            "inventory_ref": "https://inventory.example.invalid/tdx/instances",
        },
    }
    base.update(overrides)
    return base


def projection(document: dict) -> dict:
    return {
        key: copy.deepcopy(document[key])
        for key in ("machine_identity", "machine_custody")
        if key in document
    }


def schema_validator():
    schema = json.loads(SCHEMA_PATH.read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())


def assert_valid(validator, document):
    errors = sorted(validator.iter_errors(document), key=lambda error: list(error.absolute_path))
    assert not errors, "\n".join(
        f"{list(error.absolute_path)}: {error.message}" for error in errors
    )


def assert_rejected(document: dict, match: str):
    assert not schema_validator().is_valid(projection(document)), json.dumps(
        projection(document), sort_keys=True
    )
    with pytest.raises(SystemExit, match=match):
        rb.normalize_entry(document)


def test_platform_ca_identity_with_matching_active_piid_validates_and_normalizes():
    document = entry()
    assert_valid(schema_validator(), projection(document))

    normalized = rb.normalize_entry(copy.deepcopy(document))

    assert normalized["machine_identity"]["active"] == [{
        "type": "intel-tdx-platform-instance-id",
        "platform_instance_id": SYNTHETIC_PIID,
    }]
    assert normalized["machine_custody"] == document["machine_custody"]


def revoked_identity(piid: str = SYNTHETIC_REVOKED_PIID) -> dict:
    return {
        "type": "intel-tdx-platform-instance-id",
        "platform_instance_id": piid,
        "revoked_at": "2026-11-29T00:00:00Z",
        "reason": "synthetic test revocation",
    }


def conformance_registry() -> dict:
    """Build the exact frozen records consumed by the sibling Rust crate."""
    quote_digest = "sha256:" + hashlib.sha256(CONFORMANCE_RAW_QUOTE).hexdigest()
    required = entry(id="website-conformance-required")
    required["machine_identity"]["capture"]["quote_sha256"] = quote_digest
    required["valid_until"] = "2030-01-01T02:00:00+02:00"
    required["measurements"]["_capture_note"] = (
        "synthetic builder metadata, not a hardware expectation"
    )

    optional = entry(id="website-conformance-optional")
    optional["machine_identity"]["policy"] = "optional"
    optional["machine_identity"]["active"] = []
    optional["machine_identity"]["capture"]["pck_ca"] = "processor-ca"
    optional["machine_identity"]["capture"]["quote_sha256"] = quote_digest

    revoked = entry(id="website-conformance-revoked")
    revoked["machine_identity"]["active"][0]["platform_instance_id"] = SYNTHETIC_REVOKED_PIID
    revoked["machine_identity"]["revoked"] = [revoked_identity(SYNTHETIC_PIID)]
    revoked["machine_identity"]["capture"]["quote_sha256"] = quote_digest

    legacy = entry(id="website-conformance-legacy")
    del legacy["machine_identity"]
    del legacy["machine_custody"]

    normalized = [
        rb.normalize_entry(copy.deepcopy(record))
        for record in (required, optional, revoked, legacy)
    ]
    registry = rb.build_registry(normalized)
    # Time is not part of the record-shape contract. Freeze the envelope timestamp
    # so the checked-in fixture is deterministic while records still come from
    # the real builder, not a hand-written Rust lookalike.
    registry["issued_at"] = "2026-11-29T00:00:00Z"
    rb.attach_chain(registry, None)

    # Deterministic synthetic Ed25519 material: the Rust conformance test uses
    # the matching public key and never treats this fixture as live identity.
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private_key = Ed25519PrivateKey.from_private_bytes(b"\x24" * 32)
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return rb.sign_registry(registry, private_pem)


def test_build_registry_conformance_fixture_matches_sibling_rust_fixture():
    assert json.loads(CONFORMANCE_FIXTURE_PATH.read_text()) == conformance_registry()


@pytest.mark.parametrize("collection", ["active", "revoked"])
def test_piid_is_exactly_raw_16_byte_lowercase_hex_not_a_guid(collection):
    bad_values = (
        SYNTHETIC_PIID.upper(),
        SYNTHETIC_PIID[:-1],
        SYNTHETIC_PIID + "0",
        "00112233-4455-6677-8899-aabbccddeeff",
        "0x" + SYNTHETIC_PIID,
        "not-a-platform-instance-id",
        "",
        None,
        16,
        [SYNTHETIC_PIID],
    )
    for bad_piid in bad_values:
        document = entry()
        if collection == "active":
            document["machine_identity"][collection][0]["platform_instance_id"] = bad_piid
        else:
            document["machine_identity"][collection] = [revoked_identity()]
            document["machine_identity"][collection][0]["platform_instance_id"] = bad_piid

        assert not schema_validator().is_valid(projection(document)), (collection, bad_piid)
        with pytest.raises(SystemExit, match="platform_instance_id|32|16-byte"):
            rb.normalize_entry(document)


def test_optional_verified_processor_ca_absence_is_the_only_empty_active_shape():
    document = entry()
    identity = document["machine_identity"]
    identity["policy"] = "optional"
    identity["active"] = []
    identity["capture"]["pck_ca"] = "processor-ca"
    identity["capture"]["verifier"] = "intel-trust-authority"

    assert_valid(schema_validator(), projection(document))
    normalized = rb.normalize_entry(copy.deepcopy(document))

    # This is the publication shape from which a separate attestation verifier
    # reports UNAVAILABLE (not identity PASS) after verifying a Processor CA
    # chain with no PIID. The local builder never claims that verification.
    assert normalized["machine_identity"]["policy"] == "optional"
    assert normalized["machine_identity"]["capture"]["pck_ca"] == "processor-ca"
    assert normalized["machine_identity"]["active"] == []
    assert "identity_result" not in normalized["machine_identity"]
    assert "status" not in normalized["machine_identity"]


def test_platform_and_processor_ca_policy_combinations_fail_closed():
    optional_platform = entry()
    optional_platform["machine_identity"]["policy"] = "optional"
    assert_valid(schema_validator(), projection(optional_platform))
    normalized = rb.normalize_entry(copy.deepcopy(optional_platform))
    assert normalized["machine_identity"]["active"][0]["platform_instance_id"] == SYNTHETIC_PIID

    invalid_documents = []
    for policy in ("required", "optional"):
        platform_without_piid = entry()
        platform_without_piid["machine_identity"]["policy"] = policy
        platform_without_piid["machine_identity"]["active"] = []
        invalid_documents.append(platform_without_piid)

        processor_with_piid = entry()
        processor_with_piid["machine_identity"]["policy"] = policy
        processor_with_piid["machine_identity"]["capture"]["pck_ca"] = "processor-ca"
        invalid_documents.append(processor_with_piid)

    required_processor_absence = entry()
    required_processor_absence["machine_identity"]["active"] = []
    required_processor_absence["machine_identity"]["capture"]["pck_ca"] = "processor-ca"
    invalid_documents.append(required_processor_absence)

    for document in invalid_documents:
        assert not schema_validator().is_valid(projection(document))
        with pytest.raises(SystemExit, match="platform-ca|processor-ca|PIID|active"):
            rb.normalize_entry(document)


def test_optional_processor_ca_with_nonempty_active_is_malformed():
    document = entry()
    document["machine_identity"]["policy"] = "optional"
    document["machine_identity"]["capture"]["pck_ca"] = "processor-ca"
    assert_rejected(document, "Processor CA|processor-ca|active|PIID")


def test_capture_must_be_verified_intel_pck_collateral():
    mutations = (
        ("source", "unverified-intel-pck-collateral"),
        ("source", "host-label"),
        ("source", None),
        ("verifier", "unverified"),
        ("verifier", "coco-trustee"),
        ("verifier", "intel-dcap "),
        ("verifier", None),
        ("pck_ca", "platform"),
        ("pck_ca", "processor_ca"),
        ("pck_ca", None),
    )
    for field, bad_value in mutations:
        document = entry()
        document["machine_identity"]["capture"][field] = bad_value
        assert_rejected(document, "source|verifier|pck_ca|platform-ca|processor-ca")


def test_either_intel_verifier_label_is_accepted_with_verified_collateral():
    for verifier in ("intel-dcap", "intel-trust-authority"):
        document = entry()
        document["machine_identity"]["capture"]["verifier"] = verifier
        assert_valid(schema_validator(), projection(document))
        assert rb.normalize_entry(document)["machine_identity"]["capture"]["verifier"] == verifier


def test_quote_sha256_requires_literal_prefix_and_exactly_64_lowercase_hex():
    bad_digests = (
        "ab" * 32,
        "sha256:" + "AB" * 32,
        "sha256:" + "Ab" * 32,
        "sha256:" + "ab" * 31,
        "sha256:" + "ab" * 33,
        "sha256:" + "ab" * 32 + "ab",
        "sha256:sha256:" + "ab" * 32,
        "SHA256:" + "ab" * 32,
        "sha256;" + "ab" * 32,
        "sha256:",
        "",
        None,
        42,
        ["sha256:" + "ab" * 32],
    )
    for bad_digest in bad_digests:
        document = entry()
        document["machine_identity"]["capture"]["quote_sha256"] = bad_digest
        assert_rejected(document, "quote_sha256|sha256")

    for good_digest in ("sha256:" + "00" * 32, "sha256:" + "ab" * 32):
        document = entry()
        document["machine_identity"]["capture"]["quote_sha256"] = good_digest
        assert_valid(schema_validator(), projection(document))
        assert rb.normalize_entry(document)["machine_identity"]["capture"]["quote_sha256"] == good_digest


def test_active_piid_cannot_also_be_revoked():
    document = entry()
    document["machine_identity"]["revoked"] = [revoked_identity(SYNTHETIC_PIID)]

    # Cross-entry consistency is a registry normalization rule in addition to
    # the per-entry JSON shape. A verified PIID in revoked is never a PASS.
    assert_valid(schema_validator(), projection(document))
    with pytest.raises(SystemExit, match="active and revoked|revoked"):
        rb.normalize_entry(document)


def test_unrelated_revocation_is_preserved_without_shadowing_active_piid():
    document = entry()
    document["machine_identity"]["revoked"] = [revoked_identity()]
    assert_valid(schema_validator(), projection(document))
    normalized = rb.normalize_entry(document)
    assert normalized["machine_identity"]["revoked"][0]["platform_instance_id"] == (
        SYNTHETIC_REVOKED_PIID
    )


def test_identity_and_custody_require_exact_typed_shapes():
    invalid_documents = []
    for field in ("schema", "policy", "active", "revoked", "capture"):
        document = entry()
        del document["machine_identity"][field]
        invalid_documents.append(document)

    for bad_schema in (
        "kubetee.tdx-instance-identities/2",
        "kubetee.snp-instance-identities/1",
        None,
    ):
        document = entry()
        document["machine_identity"]["schema"] = bad_schema
        invalid_documents.append(document)

    for bad_policy in ("unverified", "", None, True):
        document = entry()
        document["machine_identity"]["policy"] = bad_policy
        invalid_documents.append(document)

    for bad_identity in (None, [], "kubetee.tdx-instance-identities/1"):
        document = entry()
        document["machine_identity"] = bad_identity
        invalid_documents.append(document)

    document = entry()
    document["machine_identity"]["host_label"] = "not-an-identity"
    invalid_documents.append(document)

    for field in ("custodian", "inventory_ref"):
        for bad_value in ("", " ", None, 42):
            document = entry()
            document["machine_custody"][field] = bad_value
            invalid_documents.append(document)

        document = entry()
        del document["machine_custody"][field]
        invalid_documents.append(document)

    for bad_custody in (None, [], "custody"):
        document = entry()
        document["machine_custody"] = bad_custody
        invalid_documents.append(document)

    document = entry()
    document["machine_custody"]["note"] = "unexpected custody field"
    invalid_documents.append(document)

    for document in invalid_documents:
        assert_rejected(document, "identity|custody|schema|policy|shape|tee|snp")


def test_active_and_revoked_entries_require_exact_intel_tdx_shape():
    invalid_documents = []
    for collection in ("active", "revoked"):
        document = entry()
        document["machine_identity"][collection] = None
        invalid_documents.append(document)

        document = entry()
        document["machine_identity"][collection] = [None]
        invalid_documents.append(document)

        document = entry()
        document["machine_identity"][collection] = [
            {"type": "intel-tdx-platform-instance-id", "platform_instance_id": SYNTHETIC_PIID}
        ]
        if collection == "revoked":
            document["machine_identity"][collection] = [revoked_identity()]
        del document["machine_identity"][collection][0]["type"]
        invalid_documents.append(document)

        for bad_type in ("amd-sev-snp-chip-id", "host-label", None):
            document = entry()
            if collection == "revoked":
                document["machine_identity"][collection] = [revoked_identity()]
            document["machine_identity"][collection][0]["type"] = bad_type
            invalid_documents.append(document)

        document = entry()
        if collection == "revoked":
            document["machine_identity"][collection] = [revoked_identity()]
        document["machine_identity"][collection][0]["unexpected"] = "field"
        invalid_documents.append(document)

    for missing_field in ("platform_instance_id", "revoked_at", "reason"):
        document = entry()
        document["machine_identity"]["revoked"] = [revoked_identity()]
        del document["machine_identity"]["revoked"][0][missing_field]
        invalid_documents.append(document)

    for field in ("revoked_at", "reason"):
        for bad_value in ("", " ", None, 42):
            document = entry()
            document["machine_identity"]["revoked"] = [revoked_identity()]
            document["machine_identity"]["revoked"][0][field] = bad_value
            invalid_documents.append(document)

    document = entry()
    document["machine_identity"]["revoked"] = [revoked_identity()]
    document["machine_identity"]["revoked"][0]["revoked_at"] = "not-a-timestamp"
    invalid_documents.append(document)

    for document in invalid_documents:
        assert_rejected(document, "identity|revok|active|type|shape|platform_instance_id|reason")


def test_capture_shape_and_timestamps_fail_closed():
    invalid_documents = []
    for bad_capture in (None, [], "capture"):
        document = entry()
        document["machine_identity"]["capture"] = bad_capture
        invalid_documents.append(document)

    for missing_field in ("captured_at", "source", "pck_ca", "quote_sha256", "verifier"):
        document = entry()
        del document["machine_identity"]["capture"][missing_field]
        invalid_documents.append(document)

    for bad_timestamp in (
        "",
        " ",
        "not-a-timestamp",
        "2026-11-29",
        "2026-11-29T00:00:00",
        None,
        42,
    ):
        document = entry()
        document["machine_identity"]["capture"]["captured_at"] = bad_timestamp
        invalid_documents.append(document)

    document = entry()
    document["machine_identity"]["capture"]["platform_instance_id"] = SYNTHETIC_PIID
    invalid_documents.append(document)

    for document in invalid_documents:
        assert_rejected(document, "capture|captured_at|shape|identity|timestamp")

    valid = entry()
    valid["machine_identity"]["capture"]["captured_at"] = "2026-11-29T02:00:00+02:00"
    assert_valid(schema_validator(), projection(valid))
    rb.normalize_entry(valid)


def test_capture_and_revocation_timestamps_must_be_rfc3339():
    for field in ("captured_at", "revoked_at"):
        for bad_timestamp in (
            "2026-11-29 00:00:00Z",
            "2026-11-29T00:00:00",
            "2026-11-29",
            "2026-11-29T25:00:00Z",
        ):
            document = entry()
            document["machine_identity"]["revoked"] = [revoked_identity()]
            if field == "captured_at":
                document["machine_identity"]["capture"][field] = bad_timestamp
            else:
                document["machine_identity"]["revoked"][0][field] = bad_timestamp
            assert_rejected(document, "RFC3339|timestamp|captured_at|revoked_at")


def test_inventory_ref_uses_the_shared_strict_absolute_uri_vectors():
    vectors = json.loads((
        ROOT.parent / "kubetee-attestation-verifier" / "tests" / "fixtures" /
        "strict_uri_vectors.json"
    ).read_text())
    for bad_uri in vectors["invalid"]:
        document = entry()
        document["machine_custody"]["inventory_ref"] = bad_uri
        try:
            rb.normalize_entry(document)
        except SystemExit as error:
            assert "inventory_ref" in str(error) or "absolute URI" in str(error), bad_uri
        else:
            pytest.fail(f"accepted invalid shared URI {bad_uri!r}")
    for good_uri in vectors["valid"]:
        document = entry()
        document["machine_custody"]["inventory_ref"] = good_uri
        normalized = rb.normalize_entry(document)
        assert normalized["machine_custody"]["inventory_ref"] == good_uri


@pytest.mark.parametrize("bad_id", [None, 42, "", [], {}])
def test_tdx_entry_id_must_be_a_nonempty_string(bad_id):
    document = entry(id=bad_id)
    with pytest.raises(SystemExit, match="id|nonempty"):
        rb.normalize_entry(document)


def test_tdx_entry_missing_id_is_rejected():
    document = entry()
    del document["id"]
    with pytest.raises(SystemExit, match="id|missing"):
        rb.normalize_entry(document)


def test_tdx_structural_fields_are_strict_on_active_and_revoked_records():
    cases = []
    for bad_tee in (None, "", "TDX", "snp", 42):
        document = entry()
        document["tee"] = bad_tee
        cases.append(("explicit-tee", document))
    document = entry()
    del document["tee"]
    cases.append(("explicit-tee", document))

    for bad_status in (None, "", "ACTIVE", "unknown", True):
        document = entry()
        document["status"] = bad_status
        cases.append(("explicit-status", document))
    document = entry()
    del document["status"]
    cases.append(("explicit-status", document))

    for bad_measurements in (
        None, {}, [], "mrtd", 42,
        {"mrtd": None}, {"mrtd": 42}, {"mrtd": True},
        {"mrtd": {}}, {"mrtd": []}, {"mrtd": ""},
        {"_capture_note": ""},
    ):
        document = entry()
        document["measurements"] = bad_measurements
        cases.append(("other", document))
    document = entry()
    del document["measurements"]
    cases.append(("other", document))

    for bad_valid_until in (
        None, 42, "", "not-a-timestamp", "2026-11-29 00:00:00Z",
        "2026-11-29T00:00:00", "2026-11-29T25:00:00Z",
    ):
        document = entry()
        document["valid_until"] = bad_valid_until
        cases.append(("other", document))

    for status in ("active", "revoked"):
        for kind, document in cases:
            document = copy.deepcopy(document)
            if kind == "other":
                document["status"] = status
            with pytest.raises(SystemExit, match="tee|status|valid_until|measurements|missing|identity|schema"):
                rb.normalize_entry(document)


def test_tdx_non_metadata_measurements_fail_closed_before_lifecycle_filtering():
    for status in ("active", "revoked"):
        for bad_value in (None, 42, True, {}, [], "", "hex:", " \t\n", "hex: \t\n"):
            document = entry()
            document["status"] = status
            document["measurements"]["mrtd"] = bad_value
            with pytest.raises(SystemExit, match="measurements.mrtd|nonempty"):
                rb.normalize_entry(document)

        missing = entry()
        missing["status"] = status
        del missing["measurements"]
        with pytest.raises(SystemExit, match="measurements|missing"):
            rb.normalize_entry(missing)


@pytest.mark.parametrize("revoked_first", [False, True])
def test_builder_rejects_revoked_empty_after_prefix_mrtd_with_legacy_sibling(revoked_first):
    revoked = entry(id="website-revoked-empty-after-prefix")
    revoked["status"] = "revoked"
    revoked["measurements"] = {"mrtd": "hex:"}
    legacy = entry(id="website-matching-legacy")
    del legacy["machine_identity"]
    del legacy["machine_custody"]
    documents = [revoked, legacy] if revoked_first else [legacy, revoked]

    with pytest.raises(SystemExit, match="measurements.mrtd|nonempty"):
        normalized = [rb.normalize_entry(copy.deepcopy(document)) for document in documents]
        rb.build_registry(normalized)


def test_tdx_nonempty_underscore_metadata_and_valid_until_are_preserved():
    document = entry()
    document["valid_until"] = "2030-01-01T02:00:00+02:00"
    document["measurements"]["_capture_note"] = "synthetic metadata, not a register"
    document["measurements"]["_prefix_only_note"] = "hex:"
    document["measurements"]["_whitespace_note"] = " \t"
    normalized = rb.normalize_entry(document)
    assert normalized["measurements"]["_capture_note"] == "synthetic metadata, not a register"
    assert normalized["measurements"]["_prefix_only_note"] == "hex:"
    assert normalized["measurements"]["_whitespace_note"] == " \t"
    assert normalized["valid_until"] == "2030-01-01T02:00:00+02:00"


def test_nested_attestation_identity_is_rejected_like_the_rust_verifier():
    document = entry()
    document["attestation"] = {
        "machine_identity": document.pop("machine_identity"),
        "machine_custody": document.pop("machine_custody"),
    }
    with pytest.raises(SystemExit, match="attestation|direct"):
        rb.normalize_entry(document)


def test_legacy_tdx_reference_without_identity_or_custody_remains_unpinned():
    document = entry()
    del document["machine_identity"]
    del document["machine_custody"]

    assert_valid(schema_validator(), projection(document))
    normalized = rb.normalize_entry(document)
    assert "machine_identity" not in normalized
    assert "machine_custody" not in normalized


def test_explicit_null_identity_pair_is_not_legacy_unpinned():
    document = entry()
    document["machine_identity"] = None
    document["machine_custody"] = None

    assert not schema_validator().is_valid(projection(document))
    with pytest.raises(SystemExit, match="identity|custody|legacy|malformed"):
        rb.normalize_entry(document)


def test_tdx_piid_identity_requires_tdx_tee():
    document = entry(tee="snp", runtime_class="kata-qemu-snp-runtime-rs")
    # The identity schema is an entry fragment; the registry normalizer owns
    # the cross-field requirement that this fragment belongs to tee=tdx.
    assert_valid(schema_validator(), projection(document))
    with pytest.raises(SystemExit, match="tdx|tee|identity|snp"):
        rb.normalize_entry(document)
