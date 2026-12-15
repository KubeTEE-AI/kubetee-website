#!/usr/bin/env python3
"""Publish a signed release entry's attested configuration and sign the index.

Runs in the website's protected signing environment after the ``recompute``
job rendered the two documents from the Fleet commit. Before the key is read:

- the PUBLIC tee-measurements.json and the repository copy must carry a valid
  signature, and the repository copy must hold a release entry for the exact
  image_ref and host_data (a configuration is published only for a signed
  tuple);
- the documents must form the chain again here: sha384(initdata.toml)[:32] is
  host_data, the InitData role is the environment's and its gateway container
  pins image_ref and KUBETEE_CONFIG_SHA256 = sha256(config.yaml);
- artifacts already on disk for that host_data must be byte-identical (they
  are immutable once published).

Then it writes ``public/.well-known/tee-gateway-configs/<host_data>/`` and the
next index revision, signed with the existing signer. A host_data that is
already indexed with the same documents is not signed again.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gateway_configs  # noqa: E402
import release_measurements  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {filename}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load("gateway_config_checker", "check-release-publication.py")
recompute_tools = _load("gateway_config_recompute", "recompute-gateway-config.py")


def _run_id(value: str) -> int:
    if not value.isdigit() or value.startswith("0"):
        raise ValueError("website run id must be a positive decimal integer")
    return int(value)


def _write_immutable(path: Path, data: bytes) -> None:
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"{path} already exists with other bytes; published documents are immutable")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def publish(*, environment: str, image_ref: str, host_data: str, fleet_commit: str,
            pin_substituted: bool, initdata: bytes, config: bytes, website_run_id: int,
            public_document: dict, repository_document: dict, key_document: dict,
            index_path: Path, public_root: Path, key_pem: bytes | None, now: datetime) -> tuple[str, dict]:
    checker.verify_document_signature(public_document, key_document)
    checker.verify_document_signature(repository_document, key_document)
    for document in (public_document, repository_document):
        entries = release_measurements.accepted_release_entries(document)
        if not any(e["image_ref"] == image_ref and e["host_data"] == host_data for e in entries):
            raise ValueError(f"no signed release entry for {image_ref} host_data={host_data}")
    chain = gateway_configs.verify_chain(initdata, config, host_data=host_data,
                                         environment=environment, image_ref=image_ref)
    entry = gateway_configs.build_entry(
        chain, environment=environment, fleet_commit=fleet_commit, pin_substituted=pin_substituted,
        website_run_id=website_run_id, published_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    index = None
    if index_path.exists():
        index = json.loads(index_path.read_text())
        checker.verify_document_signature(index, key_document)
    publisher = checker.load_publisher()
    action, updated = gateway_configs.add_entry(
        index, entry, key_id=publisher.KEY_ID,
        key_url="https://kubetee.ai/.well-known/tee-measurements-signing-key-2026.json")
    initdata_path, config_path = gateway_configs.artifact_paths(host_data)
    if action == "already-published":
        for relative, data in ((initdata_path, initdata), (config_path, config)):
            target = public_root / relative.lstrip("/")
            if not target.is_file() or target.read_bytes() != data:
                raise ValueError(f"{relative} is indexed but its published bytes differ or are missing")
        return action, gateway_configs.find(index, host_data)
    if not key_pem:
        raise ValueError("TEE_MEASUREMENTS_SIGNING_KEY or --signing-key-file is required")
    for relative, data in ((initdata_path, initdata), (config_path, config)):
        _write_immutable(public_root / relative.lstrip("/"), data)
    signed = publisher.sign_record(updated, key_pem)
    gateway_configs.validate_index(signed)
    checker.verify_document_signature(signed, key_document)
    index_path.write_text(json.dumps(signed, indent=2) + "\n")
    return action, entry


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--environment", required=True, choices=sorted(gateway_configs.ROLE_BY_ENVIRONMENT))
    parser.add_argument("--image-ref", required=True)
    parser.add_argument("--host-data", required=True)
    parser.add_argument("--fleet-commit", required=True)
    parser.add_argument("--pin-substituted", required=True, choices=("true", "false"))
    parser.add_argument("--initdata-gz-b64-file", type=Path, required=True)
    parser.add_argument("--config-gz-b64-file", type=Path, required=True)
    parser.add_argument("--website-run-id", required=True)
    parser.add_argument("--public-document", default=checker.DEFAULT_DOCUMENT)
    parser.add_argument("--document", type=Path, default=PUBLIC / ".well-known/tee-measurements.json")
    parser.add_argument("--index", type=Path, default=PUBLIC / ".well-known/tee-gateway-configs.json")
    parser.add_argument("--public-root", type=Path, default=PUBLIC)
    parser.add_argument("--signing-key", type=Path, default=checker.DEFAULT_KEY)
    parser.add_argument("--signing-key-file", type=Path, help="private key PEM (tests only)")
    parser.add_argument("--result-file", type=Path, required=True)
    args = parser.parse_args()
    try:
        initdata = recompute_tools.unpack(args.initdata_gz_b64_file.read_text().strip(),
                                          gateway_configs.MAX_INITDATA_BYTES)
        config = recompute_tools.unpack(args.config_gz_b64_file.read_text().strip(),
                                        gateway_configs.MAX_CONFIG_BYTES)
        key_pem = os.environ.get("TEE_MEASUREMENTS_SIGNING_KEY", "").encode() or None
        if args.signing_key_file is not None:
            key_pem = args.signing_key_file.read_bytes()
        action, entry = publish(
            environment=args.environment, image_ref=args.image_ref, host_data=args.host_data,
            fleet_commit=args.fleet_commit, pin_substituted=args.pin_substituted == "true",
            initdata=initdata, config=config, website_run_id=_run_id(args.website_run_id),
            public_document=checker.load_json(args.public_document),
            repository_document=json.loads(args.document.read_text()),
            key_document=json.loads(args.signing_key.read_text()),
            index_path=args.index, public_root=args.public_root, key_pem=key_pem,
            now=datetime.now(timezone.utc))
    except Exception as exc:
        print(f"CONFIGURATION PUBLICATION REFUSED: {exc}", file=sys.stderr)
        return 1
    args.result_file.write_text(json.dumps({"action": action, "entry": entry}) + "\n")
    print(("ALREADY PUBLISHED: " if action == "already-published" else "PUBLISHED: ")
          + json.dumps(entry, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
