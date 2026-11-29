#!/usr/bin/env python3
"""Multi-record CoRIM reference-values SET publication tests.

Covers the safe multi-record publication contract:
  * byte reproducibility (deterministic canonical CBOR, deterministic Ed25519,
    no timestamps) for the per-record CoRIM artifacts and sidecars;
  * detached Ed25519 signature verification before any consumer may ingest;
  * stale-sidecar / orphan-artifact detection (fail closed);
  * registry revision / transition-hash mismatch rejection (CoRIM bytes are
    bound to one exact registry revision);
  * duplicate target environments fail closed (Trustee v0.23.0 RVPS derives
    URIs from vendor/model/mkey and OVERWRITES reference values by name, so
    two records sharing a target environment silently clobber each other and
    break compound per-record register pairing);
  * removed-record deletion / reconciliation semantics (an artifact set is
    reconciled to exactly the active registry records on every publish).

All identities, keys and measurements here are synthetic test fixtures.
No production identity is published.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
PUBLISHER_PATH = ROOT / "scripts" / "publish-tee-measurements.py"
REGISTRY_BUILDER_PATH = ROOT / "scripts" / "build-tee-measurements-registry.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


publisher = load_module("set_publisher", PUBLISHER_PATH)
registry_builder = load_module("set_registry_builder", REGISTRY_BUILDER_PATH)

# Synthetic test-only key (never a production identity).
PRIVATE_KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(5, 37)))
PUBLIC_KEY = PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.Raw,
    serialization.PublicFormat.Raw,
)
PRIVATE_PEM = PRIVATE_KEY.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
)

REGISTER_KEYS = ("mrtd", "rtmr0", "rtmr1", "rtmr2", "rtmr3", "mrconfigid")


def make_record(
    record_id: str,
    *,
    model: str = "xiaomi/mimo-v2.6-pro",
    tee: str = "tdx",
    status: str = "active",
    measurements=None,
) -> dict:
    """Synthetic registry record; register values derive deterministically."""
    if measurements is None:
        measurements = {
            key: "hex:" + hashlib.sha384(f"{record_id}:{key}".encode()).hexdigest()
            for key in REGISTER_KEYS
        }
    return {
        "id": record_id,
        "model": model,
        "tee": tee,
        "role": "image-gen",
        "runtime_class": "kata-qemu-nvidia-gpu-tdx",
        "image_ref": f"ghcr.io/kubetee-ai/sglang:test@sha256:{hashlib.sha256(record_id.encode()).hexdigest()}",
        "measurements": measurements,
        "initdata": {"sha384": "00" * 48},
        "captured_at": "2026-11-29T00:00:00Z",
        "status": status,
    }


def make_registry(records: list[dict]) -> tuple[dict, bytes]:
    """Build a correctly signed + chained registry around synthetic records."""
    document = {
        "schema": registry_builder.SCHEMA,
        "version": 1,
        "key_id": registry_builder.KEY_ID,
        "key_url": "https://example.invalid/test-only-registry-key",
        "issued_at": "2026-11-29T00:00:00Z",
        "policy": {"match": "any-active-record"},
        "records": records,
    }
    registry = registry_builder.attach_chain(document, None)
    registry = registry_builder.sign_registry(registry, PRIVATE_PEM)
    registry_bytes = (json.dumps(registry, indent=2) + "\n").encode()
    assert json.loads(registry_bytes) == registry
    return registry, registry_bytes


def write_set(out_dir: Path, records: list[dict] | None = None):
    if records is None:
        records = [make_record("rec-a"), make_record("rec-b")]
    registry, registry_bytes = make_registry(records)
    manifest = publisher.write_reference_values_set(
        out_dir,
        registry,
        registry_bytes,
        key_pem=PRIVATE_PEM,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
    )
    return manifest, registry, registry_bytes


def read_set(out_dir: Path):
    return publisher.read_reference_values_set(
        out_dir,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
    )


def artifact_names(record_id: str) -> tuple[str, ...]:
    return (
        f"tee-reference-values-{record_id}.cbor",
        f"tee-reference-values-{record_id}.cbor.sig",
        f"tee-reference-values-{record_id}.cbor.sha256",
        f"tee-reference-values-{record_id}.json",
    )


# ---------------------------------------------------------------------------
# byte reproducibility
# ---------------------------------------------------------------------------

def test_record_corim_bytes_are_deterministic():
    record = make_record("rec-a")
    first = publisher.build_record_corim(record)
    second = publisher.build_record_corim(dict(record))
    assert first == second, "same record must serialize to identical CoRIM bytes"
    assert first != publisher.build_record_corim(make_record("rec-b"))


def test_full_set_publication_is_byte_reproducible(tmp_path):
    dir_one, dir_two = tmp_path / "one", tmp_path / "two"
    write_set(dir_one)
    write_set(dir_two)
    names_one = sorted(p.name for p in dir_one.iterdir())
    names_two = sorted(p.name for p in dir_two.iterdir())
    assert names_one == names_two
    for name in names_one:
        assert (dir_one / name).read_bytes() == (dir_two / name).read_bytes(), (
            f"{name} is not byte reproducible"
        )


# ---------------------------------------------------------------------------
# per-record coverage + revision binding
# ---------------------------------------------------------------------------

def test_set_covers_every_active_record_with_sidecars_and_revision_binding(tmp_path):
    manifest, registry, registry_bytes = write_set(tmp_path)
    active_ids = sorted(
        r["id"] for r in registry["records"] if r.get("status") == "active"
    )
    assert sorted(manifest["record_ids"]) == active_ids
    assert sorted(manifest["records"]) == active_ids
    assert manifest["publication"] == {
        "registry_version": registry["version"],
        "registry_transition_hash": registry["chain"]["transition_hash"],
    }
    assert manifest["registry"] == {
        "name": "tee-measurements-registry.json",
        "sha256": hashlib.sha256(registry_bytes).hexdigest(),
        "bytes": len(registry_bytes),
    }
    for record_id in active_ids:
        for name in artifact_names(record_id):
            assert (tmp_path / name).exists(), f"missing {name}"
        corim = (tmp_path / f"tee-reference-values-{record_id}.cbor").read_bytes()
        signature = (tmp_path / f"tee-reference-values-{record_id}.cbor.sig").read_bytes()
        entry = manifest["records"][record_id]
        assert entry["generation"] == publisher._set_record_generation(
            manifest["publication"], registry_bytes, record_id, corim, signature
        )
    resolved = read_set(tmp_path)
    assert resolved["registry"] == registry_bytes
    assert sorted(resolved["records"]) == active_ids


def test_corim_generation_binds_registry_bytes():
    publication = {"registry_version": 3, "registry_transition_hash": "ab" * 32}
    corim, signature = b"corim-bytes", bytes([1]) * 64
    bound_one = publisher._set_generation(
        publication, b"registry-revision-one", [( "rec-a", corim, signature)]
    )
    bound_two = publisher._set_generation(
        publication, b"registry-revision-two", [("rec-a", corim, signature)]
    )
    assert bound_one != bound_two, "CoRIM bytes must be bound to the registry revision"


# ---------------------------------------------------------------------------
# detached signature verification (before ingestion)
# ---------------------------------------------------------------------------

def test_read_rejects_tampered_detached_signature(tmp_path):
    write_set(tmp_path)
    record_id = "rec-a"
    sig_path = tmp_path / f"tee-reference-values-{record_id}.cbor.sig"
    bad_signature = bytearray(sig_path.read_bytes())
    bad_signature[0] ^= 1
    sig_path.write_bytes(bytes(bad_signature))
    # Keep every non-cryptographic pointer consistent so ONLY the detached
    # Ed25519 signature check can reject this generation.
    manifest_path = tmp_path / publisher.SET_MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text())
    manifest["records"][record_id]["artifacts"]["signature"].update({
        "sha256": hashlib.sha256(bytes(bad_signature)).hexdigest(),
        "bytes": len(bad_signature),
    })
    human_path = tmp_path / f"tee-reference-values-{record_id}.json"
    human = json.loads(human_path.read_text())
    human["corim"]["signature"]["sig"] = base64.b64encode(bytes(bad_signature)).decode()
    human_path.write_text(json.dumps(human, indent=2) + "\n")
    manifest["records"][record_id]["artifacts"]["human"].update({
        "sha256": hashlib.sha256(human_path.read_bytes()).hexdigest(),
        "bytes": human_path.stat().st_size,
    })
    registry_bytes = (tmp_path / "tee-measurements-registry.json").read_bytes()
    manifest["generation"] = publisher._set_generation(
        manifest["publication"],
        registry_bytes,
        [
            (
                rid,
                (tmp_path / f"tee-reference-values-{rid}.cbor").read_bytes(),
                (tmp_path / f"tee-reference-values-{rid}.cbor.sig").read_bytes(),
            )
            for rid in manifest["record_ids"]
        ],
    )
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    with pytest.raises(SystemExit, match="signature"):
        read_set(tmp_path)


# ---------------------------------------------------------------------------
# stale-sidecar detection
# ---------------------------------------------------------------------------

def test_read_rejects_orphan_and_stale_sidecars(tmp_path):
    write_set(tmp_path)
    orphan = tmp_path / "tee-reference-values-ghost-record.cbor"
    orphan.write_bytes(b"orphan-from-a-removed-record")
    with pytest.raises(SystemExit, match="stale sidecar"):
        read_set(tmp_path)
    orphan.unlink()

    sha_path = tmp_path / "tee-reference-values-rec-a.cbor.sha256"
    sha_path.write_text("00" * 32 + "  tee-reference-values-rec-a.cbor\n")
    with pytest.raises(SystemExit, match="stale sidecar|digest"):
        read_set(tmp_path)


# ---------------------------------------------------------------------------
# registry revision / transition-hash mismatch
# ---------------------------------------------------------------------------

def test_write_rejects_registry_bytes_from_a_different_revision(tmp_path):
    registry_one, _ = make_registry([make_record("rec-a")])
    _, registry_two_bytes = make_registry([make_record("rec-a"), make_record("rec-b")])
    with pytest.raises(SystemExit, match="registry bytes|revision"):
        publisher.write_reference_values_set(
            tmp_path,
            registry_one,
            registry_two_bytes,
            key_pem=PRIVATE_PEM,
            verification_key=PUBLIC_KEY,
            registry_verification_key=PUBLIC_KEY,
        )
    assert list(tmp_path.iterdir()) == []


def test_read_rejects_manifest_bound_to_a_different_revision_or_transition(tmp_path):
    write_set(tmp_path)
    manifest_path = tmp_path / publisher.SET_MANIFEST_NAME
    registry_bytes = (tmp_path / "tee-measurements-registry.json").read_bytes()

    def rebind_and_recompute(tamper):
        manifest = json.loads(manifest_path.read_text())
        tamper(manifest)
        manifest["generation"] = publisher._set_generation(
            manifest["publication"],
            registry_bytes,
            [
                (
                    rid,
                    (tmp_path / f"tee-reference-values-{rid}.cbor").read_bytes(),
                    (tmp_path / f"tee-reference-values-{rid}.cbor.sig").read_bytes(),
                )
                for rid in manifest["record_ids"]
            ],
        )
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    rebind_and_recompute(
        lambda m: m["publication"].update({"registry_transition_hash": "ff" * 32})
    )
    with pytest.raises(SystemExit, match="revision|transition"):
        read_set(tmp_path)

    rebind_and_recompute(
        lambda m: m["publication"].update({"registry_version": m["publication"]["registry_version"] + 1})
    )
    with pytest.raises(SystemExit, match="revision|transition"):
        read_set(tmp_path)


# ---------------------------------------------------------------------------
# duplicate target environments
# ---------------------------------------------------------------------------

def test_duplicate_target_environments_fail_closed(tmp_path):
    same_identity = [make_record("rec-a"), make_record("rec-a", measurements={k: "hex:" + "11" * 48 for k in REGISTER_KEYS})]
    with pytest.raises(SystemExit, match="duplicate target environment"):
        publisher.write_reference_values_set(
            tmp_path, *make_registry(same_identity)[:2],
            key_pem=PRIVATE_PEM, verification_key=PUBLIC_KEY,
            registry_verification_key=PUBLIC_KEY,
        )

    for bad_id in ("rec#a", "rec/a", ""):
        with pytest.raises(SystemExit, match="record id|target environment"):
            publisher.build_reference_values_set({"records": [make_record(bad_id)]})

    with pytest.raises(SystemExit, match="target environment"):
        publisher.build_reference_values_set(
            {"records": [make_record("rec-a", model="m#x")]}
        )


def test_same_model_records_get_distinct_record_scoped_environments():
    """The live collision case: two per-node captures of one model (different
    RTMR0) must NOT share RVPS URIs -- RVPS overwrites by name."""
    one = make_record("rec-a")
    two = make_record("rec-b")
    entries = publisher.build_reference_values_set({"records": [one, two]})
    env_one = publisher.record_target_environment(one)
    env_two = publisher.record_target_environment(two)
    assert env_one != env_two
    uris_one = publisher.record_reference_uris(one)
    uris_two = publisher.record_reference_uris(two)
    assert not set(uris_one) & set(uris_two)
    assert entries["rec-a"]["uris"] == uris_one
    assert entries["rec-b"]["uris"] == uris_two


# ---------------------------------------------------------------------------
# removed-record deletion / reconciliation semantics
# ---------------------------------------------------------------------------

def test_removed_record_artifacts_are_deleted_and_reconciled(tmp_path):
    write_set(tmp_path, [make_record("rec-a"), make_record("rec-b")])
    for name in artifact_names("rec-b"):
        assert (tmp_path / name).exists()

    manifest, registry, _ = write_set(tmp_path, [make_record("rec-a")])
    assert sorted(manifest["records"]) == ["rec-a"]
    for name in artifact_names("rec-b"):
        assert not (tmp_path / name).exists(), f"stale artifact survived: {name}"
    for name in artifact_names("rec-a"):
        assert (tmp_path / name).exists()
    read_set(tmp_path)  # reconciled set must verify

    # A record that leaves the active set via revocation is reconciled too.
    write_set(tmp_path, [make_record("rec-a"), make_record("rec-b", status="revoked")])
    assert not (tmp_path / "tee-reference-values-rec-b.cbor").exists()

    # A leftover artifact is never silently tolerated.
    (tmp_path / "tee-reference-values-rec-b.cbor").write_bytes(b"stale")
    with pytest.raises(SystemExit, match="stale sidecar"):
        read_set(tmp_path)


def test_manifest_covering_a_removed_record_fails_the_coverage_gate(tmp_path):
    write_set(tmp_path, [make_record("rec-a"), make_record("rec-b")])
    manifest_path = tmp_path / publisher.SET_MANIFEST_NAME
    registry_bytes = (tmp_path / "tee-measurements-registry.json").read_bytes()
    manifest = json.loads(manifest_path.read_text())
    manifest["record_ids"].remove("rec-b")
    manifest["records"].pop("rec-b")
    manifest["generation"] = publisher._set_generation(
        manifest["publication"],
        registry_bytes,
        [
            (
                rid,
                (tmp_path / f"tee-reference-values-{rid}.cbor").read_bytes(),
                (tmp_path / f"tee-reference-values-{rid}.cbor.sig").read_bytes(),
            )
            for rid in manifest["record_ids"]
        ],
    )
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    with pytest.raises(SystemExit, match="coverage|active"):
        read_set(tmp_path)


# ---------------------------------------------------------------------------
# all-active coverage gate
# ---------------------------------------------------------------------------

def test_active_record_without_tdx_registers_fails_the_coverage_gate(tmp_path):
    incomplete = make_record("rec-b")
    incomplete["measurements"].pop("rtmr3")
    with pytest.raises(SystemExit, match="coverage|register"):
        write_set(tmp_path, [make_record("rec-a"), incomplete])
    assert list(tmp_path.iterdir()) == []

    non_tdx = make_record("rec-b", tee="snp")
    with pytest.raises(SystemExit, match="coverage|register"):
        write_set(tmp_path, [make_record("rec-a"), non_tdx])


# ---------------------------------------------------------------------------
# atomicity
# ---------------------------------------------------------------------------

def test_set_writer_rolls_back_writes_and_deletions_on_failure(tmp_path, monkeypatch):
    write_set(tmp_path, [make_record("rec-a"), make_record("rec-b")])
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    real_replace = publisher.os.replace
    failed = False

    def fail_manifest_rename_once(source, target):
        nonlocal failed
        if Path(target).name == publisher.SET_MANIFEST_NAME and not failed:
            failed = True
            raise OSError("injected set-manifest rename failure")
        return real_replace(source, target)

    monkeypatch.setattr(publisher.os, "replace", fail_manifest_rename_once)
    with pytest.raises(OSError, match="injected set-manifest rename failure"):
        write_set(tmp_path, [make_record("rec-a")])  # rec-b must be reconciled away

    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


# ---------------------------------------------------------------------------
# combined out-dir: single-record publication manifest + multi-record set
#
# The combined main() TDX flow writes BOTH the single-record publication
# manifest (`tee-reference-values-publication.json`) and the multi-record set
# into ONE out-dir. The set must never treat the legitimate sibling manifest
# as a set artifact/orphan: not deleted by reconciliation, not rejected by the
# reader's stray scan, and removed-record reconciliation must delete only
# artifacts OWNED by the set.
# ---------------------------------------------------------------------------

def test_is_set_artifact_name_ignores_the_single_record_publication_manifest():
    assert not publisher._is_set_artifact_name(publisher.CORIM_MANIFEST_NAME), (
        "tee-reference-values-publication.json is the single-record sibling "
        "manifest, never a set artifact/orphan"
    )
    assert publisher._is_set_artifact_name("tee-reference-values-rec-a.cbor")
    assert publisher._is_set_artifact_name("tee-reference-values-rec-a.cbor.sig")
    assert publisher._is_set_artifact_name("tee-reference-values-rec-a.cbor.sha256")
    assert publisher._is_set_artifact_name("tee-reference-values-rec-a.json")
    assert not publisher._is_set_artifact_name("tee-reference-values.cbor")
    assert not publisher._is_set_artifact_name("tee-measurements-registry.json")


def write_single_publication(tmp_path, registry, registry_bytes):
    corim = b"single-record-corim-twin"
    publisher.write_corim_publication(
        tmp_path,
        corim,
        PRIVATE_KEY.sign(corim),
        registry=registry,
        registry_bytes=registry_bytes,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
    )
    return corim


def test_write_set_leaves_the_single_record_publication_manifest_intact(tmp_path):
    registry, registry_bytes = make_registry([make_record("rec-a"), make_record("rec-b")])
    write_single_publication(tmp_path, registry, registry_bytes)
    publisher.write_reference_values_set(
        tmp_path,
        registry,
        registry_bytes,
        key_pem=PRIVATE_PEM,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
    )
    sibling = tmp_path / publisher.CORIM_MANIFEST_NAME
    assert sibling.exists(), "the set writer deleted the sibling publication manifest"
    resolved = read_set(tmp_path)
    assert sorted(resolved["records"]) == ["rec-a", "rec-b"]
    single = publisher.read_corim_publication(
        tmp_path,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
    )
    assert single["corim"] == b"single-record-corim-twin"


def test_read_set_accepts_the_single_record_publication_manifest_sibling(tmp_path):
    registry, registry_bytes = make_registry([make_record("rec-a"), make_record("rec-b")])
    publisher.write_reference_values_set(
        tmp_path,
        registry,
        registry_bytes,
        key_pem=PRIVATE_PEM,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
    )
    write_single_publication(tmp_path, registry, registry_bytes)
    read_set(tmp_path)  # combined dir must verify -- the sibling is not a stray


def test_removed_record_reconciliation_deletes_only_set_owned_artifacts(tmp_path):
    registry, registry_bytes = make_registry([make_record("rec-a"), make_record("rec-b")])
    write_single_publication(tmp_path, registry, registry_bytes)
    publisher.write_reference_values_set(
        tmp_path,
        registry,
        registry_bytes,
        key_pem=PRIVATE_PEM,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
    )
    second_registry, second_bytes = make_registry_chained([make_record("rec-a")], registry)
    # Mirror the combined main() flow: the single publication is re-bound to
    # the new registry revision BEFORE the set reconciles removed records.
    write_single_publication(tmp_path, second_registry, second_bytes)
    publisher.write_reference_values_set(
        tmp_path,
        second_registry,
        second_bytes,
        key_pem=PRIVATE_PEM,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
    )
    for name in artifact_names("rec-b"):
        assert not (tmp_path / name).exists(), f"stale set artifact survived: {name}"
    for name in artifact_names("rec-a"):
        assert (tmp_path / name).exists()
    # Everything NOT owned by the set must survive reconciliation untouched.
    for name in (
        publisher.CORIM_MANIFEST_NAME,
        *publisher.CORIM_ARTIFACT_NAMES.values(),
        publisher.REGISTRY_ARTIFACT_NAME,
        publisher.SET_MANIFEST_NAME,
    ):
        assert (tmp_path / name).exists(), f"reconciliation deleted a non-set artifact: {name}"
    read_set(tmp_path)
    publisher.read_corim_publication(
        tmp_path,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
    )


# --- end-to-end combined main() TDX flow ------------------------------------

def synthetic_tdx_quote() -> bytes:
    """Deterministic synthetic TDX quote v4 body; every register is test data."""
    quote = bytearray(1024)
    for name, (offset, length) in publisher.REGISTER_FIELDS.items():
        quote[offset:offset + length] = hashlib.sha384(
            f"synthetic-tdx-register:{name}".encode()
        ).digest()
    return bytes(quote)


def synthetic_tdx_envelope(statement: str) -> dict:
    report_data = hashlib.sha256(statement.encode()).digest() + bytes(32)
    quote = publisher._b64e(synthetic_tdx_quote())
    return {
        "report_data_statement": statement,
        "quote": quote,
        "evidence": {
            "quote": quote,
            "quote_report_data": base64.b64encode(report_data).decode(),
        },
    }


def synthetic_tdx_provenance() -> dict:
    return {
        "tee": "tdx",
        "not_before": "2026-11-29T00:00:00Z",
        "initdata": {"sha384": "00" * 48},
        "guest": {"runtime_class": "kata-qemu-nvidia-gpu-tdx"},
    }


def make_registry_chained(records: list[dict], previous: dict) -> tuple[dict, bytes]:
    document = {
        "schema": registry_builder.SCHEMA,
        "key_id": registry_builder.KEY_ID,
        "key_url": "https://example.invalid/test-only-registry-key",
        "issued_at": "2026-11-29T00:00:00Z",
        "policy": {"match": "any-active-record"},
        "records": records,
    }
    registry = registry_builder.attach_chain(document, previous)
    registry = registry_builder.sign_registry(registry, PRIVATE_PEM)
    registry_bytes = (json.dumps(registry, indent=2) + "\n").encode()
    assert json.loads(registry_bytes) == registry
    return registry, registry_bytes


def run_combined_main(out_dir: Path, registry, registry_bytes, monkeypatch):
    """Drive the real main() TDX flow into one out-dir (single + set)."""
    (out_dir / publisher.REGISTRY_ARTIFACT_NAME).write_bytes(registry_bytes)
    envelope_path = out_dir / "synthetic-tdx-envelope.json"
    provenance_path = out_dir / "synthetic-tdx-provenance.json"
    envelope_path.write_text(json.dumps(synthetic_tdx_envelope("synthetic epoch statement")) + "\n")
    provenance_path.write_text(json.dumps(synthetic_tdx_provenance()) + "\n")
    key_path = out_dir / "synthetic-test-signing-key.pem"
    key_path.write_bytes(PRIVATE_PEM)
    monkeypatch.setattr(
        publisher,
        "REGISTRY_SIGNING_KEY_B64URL",
        base64.urlsafe_b64encode(PUBLIC_KEY).decode().rstrip("="),
    )
    monkeypatch.setattr(sys, "argv", [
        "publish-tee-measurements.py",
        "--envelope", str(envelope_path),
        "--provenance", str(provenance_path),
        "--signing-key-file", str(key_path),
        "--out-dir", str(out_dir),
    ])
    publisher.main()


def test_combined_main_tdx_flow_publishes_single_and_multi_manifests_to_one_out_dir(
    tmp_path, monkeypatch
):
    registry, registry_bytes = make_registry([make_record("rec-a"), make_record("rec-b")])
    run_combined_main(tmp_path, registry, registry_bytes, monkeypatch)

    # (a) the single-record publication manifest is intact and verifiable
    assert (tmp_path / publisher.CORIM_MANIFEST_NAME).exists()
    single = publisher.read_corim_publication(
        tmp_path,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
    )
    assert single["manifest"]["schema"] == publisher.CORIM_PUBLICATION_SCHEMA
    # (b) the multi-record set resolves alongside it
    resolved = read_set(tmp_path)
    assert sorted(resolved["records"]) == ["rec-a", "rec-b"]

    # (c) a second publish that removes rec-b reconciles ONLY set-owned files
    second_registry, second_bytes = make_registry_chained([make_record("rec-a")], registry)
    run_combined_main(tmp_path, second_registry, second_bytes, monkeypatch)
    for name in artifact_names("rec-b"):
        assert not (tmp_path / name).exists(), f"stale set artifact survived: {name}"
    assert (tmp_path / publisher.CORIM_MANIFEST_NAME).exists()
    for name in publisher.CORIM_ARTIFACT_NAMES.values():
        assert (tmp_path / name).exists(), f"reconciliation deleted a non-set artifact: {name}"
    publisher.read_corim_publication(
        tmp_path,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
    )
    resolved = read_set(tmp_path)
    assert sorted(resolved["records"]) == ["rec-a"]
