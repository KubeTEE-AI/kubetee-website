#!/usr/bin/env python3
"""Sign a production release entry derived from a staging measurement.

Runs in the website's protected signing environment, after the separate
``recompute`` job has recomputed the production host_data from Fleet main.
It verifies the Ed25519 signature of the PUBLIC document and of the repository
copy, applies ``production_derivation.plan`` and, only when every rule holds,
adds the entry with the existing retention, bumps the version and re-signs the
whole document with the existing signer. Every refusal exits non-zero before
the signing key is read and leaves the document untouched.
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
import production_derivation  # noqa: E402
import release_measurements  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {filename}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load("derive_release_checker", "check-release-publication.py")
measure_release = _load("derive_release_measure", "measure-release.py")


def _run_id(value: str) -> int:
    if not value.isdigit() or value.startswith("0"):
        raise ValueError("website run id must be a positive decimal integer")
    return int(value)


def _optional_number(value: str, name: str):
    if value == "":
        return None
    if not value.isdigit() or value.startswith("0"):
        raise ValueError(f"{name} must be empty or a positive decimal integer")
    return int(value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-ref", required=True)
    parser.add_argument("--host-data", required=True, help="host_data requested by the dispatcher")
    parser.add_argument("--measurement", default="", help="optional exact launch measurement")
    parser.add_argument("--fleet-commit", required=True)
    parser.add_argument("--recomputed-image-ref", required=True)
    parser.add_argument("--recomputed-host-data", required=True)
    parser.add_argument("--recomputed-fleet-commit", required=True)
    parser.add_argument("--fleet-commit-on-main", required=True)
    parser.add_argument("--fleet-pull-request", default="",
                        help="Fleet pull request whose head was recomputed (empty: a commit on main)")
    parser.add_argument("--recomputed-pull-request", default="")
    parser.add_argument("--website-run-id", required=True)
    parser.add_argument("--public-document", default=checker.DEFAULT_DOCUMENT)
    parser.add_argument("--document", type=Path, default=ROOT / "public/.well-known/tee-measurements.json")
    parser.add_argument("--signing-key", type=Path, default=checker.DEFAULT_KEY)
    parser.add_argument("--signing-key-file", type=Path, help="private key PEM (tests only)")
    parser.add_argument("--result-file", type=Path, required=True)
    parser.add_argument("--withdrawals", type=Path, default=ROOT / "measurements-withdrawals.json",
                        help="record of withdrawn entries (measurements-withdrawals.json)")
    parser.add_argument("--allow-withdrawn", action="store_true",
                        help="sign an entry a withdrawal removed before (reviewed dispatch only)")
    args = parser.parse_args()
    try:
        key_document = json.loads(args.signing_key.read_text())
        public_document = checker.load_json(args.public_document)
        checker.verify_document_signature(public_document, key_document)
        repository_document = json.loads(args.document.read_text())
        checker.verify_document_signature(repository_document, key_document)
        action, entry = production_derivation.plan(
            public_document,
            repository_document,
            image_ref=args.image_ref,
            requested_host_data=args.host_data,
            recomputed_image_ref=args.recomputed_image_ref,
            recomputed_host_data=args.recomputed_host_data,
            measurement=args.measurement or None,
            fleet_commit=args.fleet_commit,
            recomputed_fleet_commit=args.recomputed_fleet_commit,
            fleet_commit_on_main={"true": True, "false": False}.get(args.fleet_commit_on_main),
            fleet_pull_request=_optional_number(args.fleet_pull_request, "fleet pull request"),
            recomputed_pull_request=_optional_number(args.recomputed_pull_request, "recomputed pull request"),
            website_run_id=_run_id(args.website_run_id),
            derived_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        withdrawals = json.loads(args.withdrawals.read_text())
        if (
            action != "already-admitted"
            and release_measurements.is_withdrawn(
                withdrawals, image_ref=entry["image_ref"], host_data=entry["host_data"])
            and not args.allow_withdrawn
        ):
            raise ValueError(
                "this image_ref and host_data were withdrawn before; signing them again needs "
                "allow_withdrawn (a reviewed dispatch)"
            )
        for orphan in release_measurements.unpromoted_derived_entries(
                repository_document, keep=(entry["image_ref"], entry["host_data"])):
            print("::warning title=Unpromoted derived entry::Withdraw it if its release was dropped: "
                  + json.dumps({"image_ref": orphan["image_ref"], "host_data": orphan["host_data"]},
                               sort_keys=True))
        if action == "already-admitted":
            if production_derivation.existing_entry(
                    public_document, image_ref=entry["image_ref"],
                    measurement=entry["measurement"], host_data=entry["host_data"]) is None:
                # An earlier run pushed the signed entry and stopped before the
                # deployment: nothing to sign, but it is not published yet.
                action = "deploy"
            args.result_file.write_text(json.dumps({"action": action, "entry": entry}) + "\n")
            print(f"NOTHING TO SIGN ({action}): " + json.dumps(entry, sort_keys=True))
            return 0
        key_pem = os.environ.get("TEE_MEASUREMENTS_SIGNING_KEY", "").encode()
        if args.signing_key_file is not None:
            key_pem = args.signing_key_file.read_bytes()
        if not key_pem:
            raise ValueError("TEE_MEASUREMENTS_SIGNING_KEY or --signing-key-file is required")
        published = measure_release.publish_release_entries(repository_document, [entry], key_pem)
        if entry not in published["release_measurements"]:
            raise ValueError("the signed revision does not contain the derived entry")
        args.document.write_text(json.dumps(published, indent=2) + "\n")
        args.result_file.write_text(json.dumps({"action": action, "entry": entry}) + "\n")
        print(json.dumps({"version": published["version"], "signed": entry}, indent=2))
        return 0
    except Exception as exc:
        print(f"PRODUCTION DERIVATION REFUSED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
