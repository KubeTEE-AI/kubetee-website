#!/usr/bin/env python3
"""Build the TEST-signed revision candidate with a TEST marker inside the signed document.

  build_test_signed.py <entries-dir> <previous-registry.json> <test-key.pem> <out.json>

Uses the production builder's own functions (scripts/build-tee-measurements-registry.py)
so the document has exactly the shape Pierre's run produces, plus one top-level
member, `test_only`, covered by the signature and the chain's content hash. Requires
KUBETEE_REGISTRY_VERIFY_X (the TEST key's public x): the signature self-check is
mandatory. Never use this for the real signature: the real run is the builder itself.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MARKER = ("TEST-SIGNED, NOT FOR PUBLICATION. Signed with a throwaway local test key, not "
          "kubetee-measurements-2026-11-25; key_id below is the builder's constant. "
          "captures/registry-v5/README.md")


def main() -> int:
    if not os.environ.get("KUBETEE_REGISTRY_VERIFY_X"):
        raise SystemExit("KUBETEE_REGISTRY_VERIFY_X must be set: the signature self-check is mandatory")
    spec = importlib.util.spec_from_file_location("builder", ROOT / "scripts/build-tee-measurements-registry.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    ap = argparse.ArgumentParser()
    ap.add_argument("entries_dir", type=Path)
    ap.add_argument("previous", type=Path)
    ap.add_argument("key", type=Path)
    ap.add_argument("out", type=Path)
    a = ap.parse_args()
    entries = builder.load_entries(argparse.Namespace(entry=None, entries_dir=a.entries_dir))
    registry = builder.build_registry(entries)
    registry = {"test_only": MARKER, **registry}
    registry = builder.attach_chain(registry, json.loads(a.previous.read_text()))
    builder.verify_chain(registry)
    registry = builder.sign_registry(registry, a.key.read_bytes())
    builder.verify_registry(registry)
    a.out.write_text(json.dumps(registry, indent=2) + "\n")
    print(f"wrote {a.out}: version {registry['version']}, {len(entries)} records, test_only marker set")
    return 0


if __name__ == "__main__":
    sys.exit(main())
