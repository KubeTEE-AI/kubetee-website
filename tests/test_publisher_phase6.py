from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import jsonschema
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
WELL_KNOWN = ROOT / "public" / ".well-known"
SCHEMA_PATH = WELL_KNOWN / "tee-measurements.schema.json"
CURRENT_RECORD_PATH = WELL_KNOWN / "tee-measurements.json"
PUBLISHER_PATH = ROOT / "scripts" / "publish-tee-measurements.py"
# All evidence fixtures are GENERATED SYNTHETIC test data (see
# tests/synthetic_snp_evidence.py). No production identity, chip id or raw
# attestation report is checked in or referenced.
import synthetic_snp_evidence  # noqa: E402
publisher_spec = importlib.util.spec_from_file_location("phase6_publisher", PUBLISHER_PATH)
publisher = importlib.util.module_from_spec(publisher_spec)
sys.modules["phase6_publisher"] = publisher
publisher_spec.loader.exec_module(publisher)


def schema_validator():
    schema = json.loads(SCHEMA_PATH.read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())


def assert_valid(validator, document):
    errors = sorted(validator.iter_errors(document), key=lambda error: list(error.absolute_path))
    assert not errors, "\n".join(
        f"{list(error.absolute_path)}: {error.message}" for error in errors
    )


def current_record():
    return json.loads(CURRENT_RECORD_PATH.read_text())


def test_current_v2_record_binding_validates():
    document = current_record()
    assert document["snp"]["report_data"]["schema"] == "kubetee.attestation.v2"
    assert_valid(schema_validator(), document)


def test_v1_report_data_keyset_statement_compatibility():
    document = current_record()
    statement = '{"keyset_digest":"sha256:<hex>","nonce":"<64-hex>","purpose":"kubetee.attestation.v1"}'
    document["snp"]["report_data"] = {
        "schema": "kubetee.attestation.v1",
        "purpose": "kubetee.attestation.v1",
        "algorithm": "sha256-rfc8785-statement-then-32-zero-bytes",
        "statement": statement,
        "size": 64,
        "keyset_digest": "sha256-rfc8785-keyset",
        "nonce": "caller-supplied-64-lowercase-hex",
        "certificate_anchor": "vcek-amd-snp",
        "report_versions": [3, 4, 5],
        "vlek_supported": False,
    }
    assert_valid(schema_validator(), document)


def test_v1_report_data_still_requires_its_keyset_digest():
    document = current_record()
    report_data = document["snp"]["report_data"]
    report_data.update({
        "schema": "kubetee.attestation.v1",
        "purpose": "kubetee.attestation.v1",
        "algorithm": "sha256-rfc8785-statement-then-32-zero-bytes",
    })
    report_data.pop("keyset_digest", None)
    assert not schema_validator().is_valid(document)


def machine_identity_document():
    document = current_record()
    document["attestation"]["machine_identity"] = {
        "schema": "kubetee.snp-instance-identities/1",
        "policy": "required",
        "active": [{
            "type": "amd-sev-snp-chip-id",
            "chip_id": "00" * 64,
        }],
        "revoked": [{
            "type": "amd-sev-snp-chip-id",
            "chip_id": "11" * 64,
            "revoked_at": "2026-11-29T00:00:00Z",
            "reason": "inventory decommission",
        }],
        "capture": {
            "captured_at": "2026-11-28T18:35:10Z",
            "source": "authenticated-snp-attestation-report",
            "report_sha256": "sha256:" + "22" * 32,
        },
    }
    document["attestation"]["machine_custody"] = {
        "custodian": "kubetee-hardware-inventory",
        "inventory_ref": "https://inventory.kubetee.ai/snp/instances",
    }
    return document


def test_snp_machine_identity_extension_validates():
    assert_valid(schema_validator(), machine_identity_document())


def test_active_only_initial_machine_identity_validates_with_empty_revocations():
    document = machine_identity_document()
    document["attestation"]["machine_identity"]["revoked"] = []
    assert_valid(schema_validator(), document)


def test_snp_machine_identity_rejects_empty_or_malformed_instances():
    def empty_active(document):
        document["attestation"]["machine_identity"]["active"] = []
        return document

    def wrong_revoked_instance_type(document):
        document["attestation"]["machine_identity"]["revoked"][0]["type"] = "host-label"
        return document

    def missing_revocation_reason(document):
        del document["attestation"]["machine_identity"]["revoked"][0]["reason"]
        return document

    def wrong_instance_type(document):
        document["attestation"]["machine_identity"]["active"][0]["type"] = "host-label"
        return document

    def missing_custody(document):
        del document["attestation"]["machine_custody"]
        return document

    def uppercase_chip_id(document):
        document["attestation"]["machine_identity"]["active"][0]["chip_id"] = "AA" * 64
        return document

    def short_chip_id(document):
        document["attestation"]["machine_identity"]["revoked"][0]["chip_id"] = "00" * 63
        return document

    validator = schema_validator()
    for probe in (
        empty_active,
        wrong_instance_type,
        wrong_revoked_instance_type,
        missing_revocation_reason,
        missing_custody,
        uppercase_chip_id,
        short_chip_id,
    ):
        assert not validator.is_valid(probe(machine_identity_document()))


def synthetic_v2_envelope():
    """Clearly synthetic, correctly signed v2 evidence (generated, not stored)."""
    return synthetic_snp_evidence.synthetic_v2_envelope()


def test_synthetic_evidence_is_marked_synthetic_and_carries_no_production_identity():
    envelope = synthetic_v2_envelope()
    assert "SYNTHETIC" in envelope["_fixture"]
    raw = base64.b64decode(envelope["evidence"]["snp"]["raw_report"])
    chip_id = raw[0x1A0:0x1E0]
    assert chip_id == synthetic_snp_evidence.SYNTHETIC_CHIP_ID
    assert chip_id.startswith(b"SYNTHETIC-TEST-ONLY"), (
        "the CHIP_ID must be a clearly synthetic marker, never a production identity"
    )
    fixture_dir = ROOT / "tests" / "fixtures"
    offenders = (
        sorted(path.name for path in fixture_dir.glob("live_evidence*"))
        if fixture_dir.exists()
        else []
    )
    assert not offenders, f"production evidence fixture(s) present: {offenders}"


def test_synthetic_v2_raw_report_binding_and_authenticated_capture_ignore_host_labels(monkeypatch):
    synthetic_snp_evidence.trust_synthetic_ark(publisher, monkeypatch)
    envelope = synthetic_v2_envelope()
    envelope["host_labels"] = {"chip_id": "ff" * 64}
    raw = base64.b64decode(envelope["evidence"]["snp"]["raw_report"])
    chip_id = raw[0x1A0:0x1E0].hex()

    publisher.verify_report_data_binding(envelope)
    authenticated = publisher.verify_snp_report_authenticity(envelope)
    meta = machine_identity_document()
    identity = meta["attestation"]["machine_identity"]
    identity["active"][0]["chip_id"] = "ff" * 64
    identity["capture"]["report_sha256"] = "sha256:" + "ff" * 32

    record = publisher.build_record(
        envelope,
        meta,
        tee="snp",
        not_before=meta["not_before"],
        verified_snp=authenticated,
    )

    assert record["snp"]["report_data"]["algorithm"] == (
        "hashlib.sha384(v2-tag || framed(pkix) || framed(nonce) || framed(context)) "
        "|| 16 zero bytes"
    )
    captured = record["attestation"]["machine_identity"]
    assert captured["active"] == [{
        "type": "amd-sev-snp-chip-id",
        "chip_id": chip_id,
    }]
    assert captured["capture"] == {
        "captured_at": identity["capture"]["captured_at"],
        "source": "authenticated-snp-attestation-report",
        "report_sha256": "sha256:" + hashlib.sha256(raw).hexdigest(),
    }


def test_unsigned_synthetic_1184_byte_report_cannot_enter_authenticated_path():
    report = bytearray(1184)
    report[0x1A0:0x1E0] = bytes(range(64))
    report_b64 = base64.urlsafe_b64encode(report).decode().rstrip("=")
    envelope = {
        "evidence": {
            "snp": {"raw_report": report_b64, "cert_chain": []},
            "quote": report_b64,
        },
    }
    with pytest.raises(SystemExit, match="AMD|certificate|chain"):
        publisher.verify_snp_report_authenticity(envelope)

    with pytest.raises(SystemExit, match="verified|authenticat"):
        publisher.build_record(
            envelope,
            machine_identity_document(),
            tee="snp",
            not_before="2026-11-29T00:00:00Z",
        )


def test_synthetic_report_with_tampered_chip_id_fails_amd_signature_verification(monkeypatch):
    synthetic_snp_evidence.trust_synthetic_ark(publisher, monkeypatch)
    envelope = synthetic_v2_envelope()
    raw = bytearray(base64.b64decode(envelope["evidence"]["snp"]["raw_report"]))
    raw[0x1A0] ^= 1
    envelope["evidence"]["snp"]["raw_report"] = base64.b64encode(raw).decode()
    envelope["evidence"]["snp"]["raw_report_sha256"] = hashlib.sha256(raw).hexdigest()
    with pytest.raises(SystemExit, match="signature"):
        publisher.verify_snp_report_authenticity(envelope)


def test_publisher_identity_metadata_validation_and_active_only_record(monkeypatch):
    synthetic_snp_evidence.trust_synthetic_ark(publisher, monkeypatch)
    envelope = synthetic_v2_envelope()
    verified = publisher.verify_snp_report_authenticity(envelope)
    base = machine_identity_document()
    base["attestation"]["machine_identity"]["revoked"] = []
    record = publisher.build_record(
        envelope,
        base,
        tee="snp",
        not_before=base["not_before"],
        verified_snp=verified,
    )
    assert record["attestation"]["machine_identity"]["revoked"] == []
    assert "machine_custody" not in record["attestation"]["machine_identity"]
    assert record["attestation"]["machine_custody"] == base["attestation"]["machine_custody"]

    def missing_custody(document):
        del document["attestation"]["machine_custody"]

    def missing_revocations(document):
        del document["attestation"]["machine_identity"]["revoked"]

    def wrong_revocation_type(document):
        document["attestation"]["machine_identity"]["revoked"] = [{
            "type": "host-label",
            "chip_id": "11" * 64,
            "revoked_at": "2026-11-29T00:00:00Z",
            "reason": "retired",
        }]

    def uppercase_revocation(document):
        document["attestation"]["machine_identity"]["revoked"] = [{
            "type": "amd-sev-snp-chip-id",
            "chip_id": "AA" * 64,
            "revoked_at": "2026-11-29T00:00:00Z",
            "reason": "retired",
        }]

    def missing_revoked_at(document):
        document["attestation"]["machine_identity"]["revoked"] = [{
            "type": "amd-sev-snp-chip-id",
            "chip_id": "11" * 64,
            "reason": "retired",
        }]

    def wrong_identity_schema(document):
        document["attestation"]["machine_identity"]["schema"] = "wrong"

    for probe in (
        missing_custody,
        missing_revocations,
        wrong_revocation_type,
        uppercase_revocation,
        missing_revoked_at,
        wrong_identity_schema,
    ):
        invalid = machine_identity_document()
        probe(invalid)
        with pytest.raises(SystemExit, match="identity|custody|revok|schema"):
            publisher.build_record(
                envelope,
                invalid,
                tee="snp",
                not_before=invalid["not_before"],
                verified_snp=verified,
            )


def test_v2_binding_uses_sha384_not_sha3_384():
    envelope = synthetic_v2_envelope()
    statement = json.loads(envelope["bindings"]["report_data_statement"])
    pkix = base64.urlsafe_b64decode(
        statement["pkix_pubkey_b64url"] + "=" * (-len(statement["pkix_pubkey_b64url"]) % 4)
    )
    framed = b"".join(
        len(part).to_bytes(8, "big") + part
        for part in (
            pkix,
            bytes.fromhex(statement["nonce"]),
            statement["context"].encode(),
        )
    )
    preimage = publisher.V2_REPORT_DATA_TAG + framed
    raw = base64.b64decode(envelope["evidence"]["snp"]["raw_report"])
    assert raw[0x50:0x90] == hashlib.sha384(preimage).digest() + bytes(16)
    assert raw[0x50:0x90] != hashlib.sha3_384(preimage).digest() + bytes(16)

    document = current_record()
    document["snp"]["report_data"]["algorithm"] = (
        "hashlib.sha384(v2-tag || framed(pkix) || framed(nonce) || framed(context)) "
        "|| 16 zero bytes"
    )
    assert_valid(schema_validator(), document)


CORIM_ARTIFACT_NAMES = (
    "tee-reference-values.cbor",
    "tee-reference-values.cbor.sig",
    "tee-reference-values.cbor.sha256",
    "tee-reference-values.json",
)
CORIM_MANIFEST_NAME = "tee-reference-values-publication.json"


def valid_registry():
    return json.loads((WELL_KNOWN / "tee-measurements-registry.json").read_text())


TEST_CORIM_PRIVATE_KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
TEST_CORIM_PUBLIC_KEY = TEST_CORIM_PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.Raw,
    serialization.PublicFormat.Raw,
)


def write_test_corim(out_dir, corim, signature=None, *, registry=None):
    if signature is None:
        signature = TEST_CORIM_PRIVATE_KEY.sign(corim)
    return publisher.write_corim_publication(
        out_dir,
        corim,
        signature,
        registry=valid_registry() if registry is None else registry,
        verification_key=TEST_CORIM_PUBLIC_KEY,
    )


def replace_test_signature(out_dir, signature):
    """Keep every non-cryptographic projection consistent with a bad signature."""
    corim = (out_dir / "tee-reference-values.cbor").read_bytes()
    (out_dir / "tee-reference-values.cbor.sig").write_bytes(signature)
    human_path = out_dir / "tee-reference-values.json"
    human = json.loads(human_path.read_text())
    human["corim"]["signature"]["sig"] = base64.b64encode(signature).decode()
    human_bytes = (json.dumps(human, indent=2) + "\n").encode()
    human_path.write_bytes(human_bytes)
    manifest_path = out_dir / CORIM_MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text())
    for logical, data in (("signature", signature), ("human", human_bytes)):
        manifest["artifacts"][logical].update({
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
        })
    manifest["generation"] = publisher._corim_generation(
        manifest["publication"],
        corim,
        signature,
    )
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")


def artifact_bytes(tmp_path):
    return {
        name: (tmp_path / name).read_bytes()
        for name in (*CORIM_ARTIFACT_NAMES, CORIM_MANIFEST_NAME)
    }


def test_corim_writer_replaces_stale_sidecars_and_binds_verified_registry(tmp_path):
    old_corim = b"old-corim"
    old_signature = bytes([1]) * 64
    new_corim = b"new-corim-from-current-record"
    new_signature = TEST_CORIM_PRIVATE_KEY.sign(new_corim)
    (tmp_path / "tee-reference-values.cbor").write_bytes(old_corim)
    (tmp_path / "tee-reference-values.cbor.sig").write_bytes(old_signature)
    (tmp_path / "tee-reference-values.cbor.sha256").write_text(
        hashlib.sha256(old_corim).hexdigest() + "  tee-reference-values.cbor\n"
    )
    human = {
        "schema": "kubetee.tee-reference-values/1",
        "version": 1,
        "status": "active",
        "key_id": publisher.KEY_ID,
        "corim": {
            "sha256": hashlib.sha256(old_corim).hexdigest(),
            "bytes": len(old_corim),
            "signature": {
                "alg": "ed25519",
                "key_id": publisher.KEY_ID,
                "sig": base64.b64encode(old_signature).decode(),
            },
        },
        "publication": {
            "registry_version": 1,
            "registry_transition_hash": "00" * 32,
        },
    }
    (tmp_path / "tee-reference-values.json").write_text(json.dumps(human) + "\n")
    registry = valid_registry()

    publisher.write_corim_publication(
        tmp_path,
        new_corim,
        new_signature,
        registry=registry,
        verification_key=TEST_CORIM_PUBLIC_KEY,
    )

    assert (tmp_path / "tee-reference-values.cbor").read_bytes() == new_corim
    assert (tmp_path / "tee-reference-values.cbor.sig").read_bytes() == new_signature
    assert (tmp_path / "tee-reference-values.cbor.sha256").read_text() == (
        hashlib.sha256(new_corim).hexdigest() + "  tee-reference-values.cbor\n"
    )
    twin = json.loads((tmp_path / "tee-reference-values.json").read_text())
    assert twin["corim"]["sha256"] == hashlib.sha256(new_corim).hexdigest()
    assert twin["corim"]["bytes"] == len(new_corim)
    assert twin["corim"]["signature"]["sig"] == base64.b64encode(new_signature).decode()
    assert twin["publication"] == {
        "registry_version": registry["version"],
        "registry_transition_hash": registry["chain"]["transition_hash"],
    }
    manifest = json.loads((tmp_path / CORIM_MANIFEST_NAME).read_text())
    assert manifest["publication"] == twin["publication"]
    resolved = publisher.read_corim_publication(
        tmp_path,
        verification_key=TEST_CORIM_PUBLIC_KEY,
    )
    assert resolved["corim"] == new_corim
    assert resolved["signature"] == new_signature
    assert resolved["human"] == twin


def test_corim_publication_requires_complete_valid_registry_signature_and_chain(tmp_path):
    missing_version = valid_registry()
    del missing_version["version"]
    missing_transition = valid_registry()
    del missing_transition["chain"]["transition_hash"]
    invalid_signature = valid_registry()
    invalid_signature["issued_at"] = "2020-01-01T00:00:00Z"
    invalid_chain = valid_registry()
    invalid_chain["chain"]["content_hash"] = "00" * 32
    unsigned = valid_registry()
    del unsigned["signature"]
    chainless = valid_registry()
    del chainless["chain"]

    for registry in (
        None,
        {},
        missing_version,
        missing_transition,
        invalid_signature,
        invalid_chain,
        unsigned,
        chainless,
    ):
        with pytest.raises(SystemExit, match="registry|chain|signature"):
            publisher.write_corim_publication(
                tmp_path, b"must-not-publish", bytes([9]) * 64, registry=registry
            )
    assert list(tmp_path.iterdir()) == []


def test_corim_publication_rejects_stale_registry_revision(tmp_path):
    registry = valid_registry()
    write_test_corim(tmp_path, b"generation-one")
    human_path = tmp_path / "tee-reference-values.json"
    human = json.loads(human_path.read_text())
    human["publication"]["registry_version"] = registry["version"] + 1
    human_path.write_text(json.dumps(human))
    before = (tmp_path / "tee-reference-values.cbor").read_bytes()

    with pytest.raises(SystemExit, match="stale|rollback"):
        write_test_corim(tmp_path, b"generation-two")
    assert (tmp_path / "tee-reference-values.cbor").read_bytes() == before


def test_corim_reader_rejects_pointer_generation_mismatch_and_stale_sidecar(tmp_path):
    write_test_corim(tmp_path, b"generation-one")
    manifest_path = tmp_path / CORIM_MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text())
    manifest["artifacts"]["cbor"]["sha256"] = "00" * 32
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(SystemExit, match="digest|generation|mismatch"):
        publisher.read_corim_publication(
            tmp_path,
            verification_key=TEST_CORIM_PUBLIC_KEY,
        )

    write_test_corim(tmp_path, b"generation-two")
    (tmp_path / "tee-reference-values.cbor.sha256").write_text("stale-sidecar\n")
    with pytest.raises(SystemExit, match="sidecar|digest|mismatch"):
        publisher.read_corim_publication(
            tmp_path,
            verification_key=TEST_CORIM_PUBLIC_KEY,
        )


@pytest.mark.parametrize("tamper", ("garbage", "bit-flip"))
def test_corim_reader_rejects_garbage_or_tampered_detached_signature(tmp_path, tamper):
    corim = b"tamper-test-generation"
    signature = TEST_CORIM_PRIVATE_KEY.sign(corim)
    write_test_corim(tmp_path, corim, signature)
    if tamper == "garbage":
        bad_signature = bytes([0xA5]) * 64
    else:
        bad_signature = bytes([signature[0] ^ 1]) + signature[1:]
    replace_test_signature(tmp_path, bad_signature)

    with pytest.raises(SystemExit, match="Ed25519|signature"):
        publisher.read_corim_publication(
            tmp_path,
            verification_key=TEST_CORIM_PUBLIC_KEY,
        )
    # The pinned production key must reject it too.
    with pytest.raises(SystemExit, match="Ed25519|signature"):
        publisher.read_corim_publication(tmp_path)


def test_corim_reader_accepts_signed_generation_with_explicit_test_public_key(tmp_path):
    corim = b"correctly-signed-test-generation"
    signature = TEST_CORIM_PRIVATE_KEY.sign(corim)
    write_test_corim(tmp_path, corim, signature)

    resolved = publisher.read_corim_publication(
        tmp_path,
        verification_key=TEST_CORIM_PUBLIC_KEY,
    )

    assert resolved["corim"] == corim
    assert resolved["signature"] == signature


def test_corim_writer_rolls_back_every_file_when_a_rename_fails(tmp_path, monkeypatch):
    write_test_corim(tmp_path, b"published-generation-one")
    before = artifact_bytes(tmp_path)
    real_replace = publisher.os.replace
    failed = False

    def fail_human_rename_once(source, target):
        nonlocal failed
        if Path(target).name == "tee-reference-values.json" and not failed:
            failed = True
            raise OSError("injected human-twin rename failure")
        return real_replace(source, target)

    monkeypatch.setattr(publisher.os, "replace", fail_human_rename_once)
    with pytest.raises(OSError, match="injected human-twin rename failure"):
        write_test_corim(tmp_path, b"generation-two")

    assert artifact_bytes(tmp_path) == before
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted(before)


def test_corim_writer_rolls_back_when_verification_finds_stale_sidecar(tmp_path, monkeypatch):
    write_test_corim(tmp_path, b"generation-one")
    before = artifact_bytes(tmp_path)
    real_replace = publisher.os.replace

    def corrupt_sha_after_manifest_rename(source, target):
        result = real_replace(source, target)
        if Path(target).name == CORIM_MANIFEST_NAME:
            (tmp_path / "tee-reference-values.cbor.sha256").write_bytes(b"stale-sidecar\n")
        return result

    monkeypatch.setattr(publisher.os, "replace", corrupt_sha_after_manifest_rename)
    with pytest.raises(SystemExit, match="publication verification failed|sidecar|digest|mismatch"):
        write_test_corim(tmp_path, b"generation-two")

    assert artifact_bytes(tmp_path) == before
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted(before)
