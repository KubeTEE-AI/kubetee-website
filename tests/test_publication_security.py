from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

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


publisher = load_module("security_publisher", PUBLISHER_PATH)
registry_builder = load_module("security_registry_builder", REGISTRY_BUILDER_PATH)

PRIVATE_KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(1, 33)))
PUBLIC_KEY = PRIVATE_KEY.public_key().public_bytes(
    serialization.Encoding.Raw,
    serialization.PublicFormat.Raw,
)
PRIVATE_PEM = PRIVATE_KEY.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
)


def signed_registry(version: int = 3) -> tuple[dict, bytes]:
    """Build a linked, correctly signed test registry without live artifacts."""
    previous = None
    registry = None
    for _ in range(version):
        document = {
            "schema": registry_builder.SCHEMA,
            "version": 1,
            "key_id": registry_builder.KEY_ID,
            "key_url": "https://example.invalid/test-only-registry-key",
            "issued_at": "2026-11-29T00:00:00Z",
            "policy": {"match": "any-active-record"},
            "records": [],
        }
        registry = registry_builder.attach_chain(document, previous)
        registry = registry_builder.sign_registry(registry, PRIVATE_PEM)
        previous = copy.deepcopy(registry)
    # Deliberately not the writer's normal rendering: exact input bytes matter.
    return registry, json.dumps(registry, indent=4).encode()


def write_generation(
    out_dir: Path,
    *,
    corim: bytes = b"signed-test-corim",
    registry: dict | None = None,
    registry_bytes: bytes | None = None,
    record_bytes: bytes | None = None,
):
    if registry is None:
        registry, registry_bytes = signed_registry()
    return publisher.write_corim_publication(
        out_dir,
        corim,
        PRIVATE_KEY.sign(corim),
        registry=registry,
        registry_bytes=registry_bytes,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
        record_name="tee-measurements-sglang.tdx.json",
        record_bytes=record_bytes,
    )


def read_generation(out_dir: Path):
    return publisher.read_corim_publication(
        out_dir,
        verification_key=PUBLIC_KEY,
        registry_verification_key=PUBLIC_KEY,
    )


def test_publication_includes_exact_registry_bytes_in_artifacts_and_generation(tmp_path):
    registry, registry_bytes = signed_registry()
    corim = b"registry-bound-corim"

    write_generation(
        tmp_path,
        corim=corim,
        registry=registry,
        registry_bytes=registry_bytes,
    )

    registry_path = tmp_path / "tee-measurements-registry.json"
    assert registry_path.read_bytes() == registry_bytes
    manifest = json.loads((tmp_path / publisher.CORIM_MANIFEST_NAME).read_text())
    pointer = manifest["artifacts"]["registry"]
    assert pointer == {
        "name": "tee-measurements-registry.json",
        "sha256": hashlib.sha256(registry_bytes).hexdigest(),
        "bytes": len(registry_bytes),
    }
    signature = (tmp_path / "tee-reference-values.cbor.sig").read_bytes()
    assert manifest["generation"] == publisher._corim_generation(
        manifest["publication"], corim, signature, registry_bytes
    )
    assert read_generation(tmp_path)["registry"] == registry_bytes
