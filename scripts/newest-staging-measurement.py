#!/usr/bin/env python3
"""Print the launch measurement staging measured last for an image.

Reads the signed public document, verifies its signature first and prints one
line: the 96-hex measurement, or nothing when staging never measured the image.
It fails when the newest measurement has too few pods. Fleet's release chain passes it to the
publication check and to the derivation, so a production entry derived before
a platform upgrade is not taken for the entry of the guest that starts now.
No signing key or credential is used and nothing is written.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import production_derivation  # noqa: E402


def load_checker():
    path = Path(__file__).resolve().parent / "check-release-publication.py"
    spec = importlib.util.spec_from_file_location("newest_staging_checker", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    checker = load_checker()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-ref", required=True)
    parser.add_argument("--document", default=checker.DEFAULT_DOCUMENT)
    parser.add_argument("--signing-key", type=Path, default=checker.DEFAULT_KEY)
    args = parser.parse_args()
    try:
        document = checker.load_json(args.document)
        checker.verify_document_signature(document, json.loads(args.signing_key.read_text()))
        measurement = production_derivation.newest_staging_measurement(document, image_ref=args.image_ref)
    except Exception as exc:
        print(f"cannot name the newest staging measurement: {exc}", file=sys.stderr)
        return 1
    print(measurement or "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
