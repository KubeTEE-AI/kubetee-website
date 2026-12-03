#!/usr/bin/env python3
"""Read build provenance from verified SLSA attestations of the candidate.

Input is the output of ``cosign verify-attestation --type slsaprovenance``
(one DSSE envelope per line), produced only after cosign verified each
envelope against the kubetee-prod build identity. Writes build_run,
source_commit and base_image to the GitHub output file. Standard library
only; no key or credential is read.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import production_promotion  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-ref", required=True)
    parser.add_argument("--attestations", type=Path, required=True)
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()
    try:
        envelopes = [
            json.loads(line)
            for line in args.attestations.read_text().splitlines()
            if line.strip()
        ]
        provenance = production_promotion.provenance_from_attestations(
            envelopes, image_ref=args.image_ref,
        )
    except Exception as exc:
        print(f"PROVENANCE REFUSED: {exc}", file=sys.stderr)
        return 1
    print("PROVENANCE: " + json.dumps(provenance, sort_keys=True))
    if args.github_output is not None:
        with args.github_output.open("a") as output:
            for key in ("build_run", "source_commit", "base_image"):
                output.write(f"{key}={provenance[key]}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
