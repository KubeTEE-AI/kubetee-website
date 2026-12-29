#!/usr/bin/env python3
"""Withdraw one dropped release from the signed allowlist.

A production entry is signed before its rollout (derive-production-release).
When that rollout never happens, the entry would otherwise stay admitted until
retention ages it out. This script removes exactly one release, named by its
full ``image_ref`` and ``host_data`` (every launch measurement it has), and
re-signs the document as a new version.

It verifies the Ed25519 signature of the PUBLIC document and of the repository
copy, requires the repository copy to be the same or a newer revision, and
refuses (``release_measurements.withdraw_release_measurement``) an unknown
name, the current or previous production release, the tuples Fleet main deploys
to production and staging now (``--deployed-*``, ``--staging-*``, recomputed by
the workflow from Fleet main with the read-only deploy key), the staging entry
a remaining production entry was derived from, and a withdrawal that would
empty the list. The entry must also be in the public document, so only a
published entry can be withdrawn. Every refusal exits non-zero before the
signing key is read and leaves the document untouched. A withdrawal is recorded
in ``measurements-withdrawals.json`` so that nothing signs the same entry again
unless a request says so explicitly.

A run that stopped after its signed revision was pushed and before it was
deployed is resumed by the same request: the repository copy no longer has the
entry and the record names it, so nothing is signed again (action
``already-withdrawn``) and the workflow only deploys and reads back.

Withdrawal reaches a client only when it fetches the new version: a client that
keeps an older signed version keeps admitting the entry. Clients that persist
the reference version floor (``--min-reference-version``) refuse older
versions once they have seen this one.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_measurements  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {filename}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load("withdraw_release_checker", "check-release-publication.py")
measure_release = _load("withdraw_release_measure", "measure-release.py")


def already_withdrawn(repository_document: dict, withdrawals: dict, *, image_ref: str,
                      host_data: str) -> bool:
    """Return whether an earlier run signed this withdrawal into the repository."""
    recorded = any(
        (row["image_ref"], row["host_data"]) == (image_ref, host_data)
        for row in release_measurements.validate_withdrawals(withdrawals)
    )
    return (
        recorded
        and not release_measurements.named_entries(
            repository_document, image_ref=image_ref, host_data=host_data)
    )


def plan(public_document: dict, repository_document: dict, withdrawals: dict, *, image_ref: str,
         host_data: str, deployed: tuple[str, str], staging: tuple[str, str]):
    """Return (action, unsigned revision or None, withdrawn entries) or raise ValueError.

    Both documents must already be signature-verified by the caller.
    """
    public_version = public_document.get("version")
    repository_version = repository_document.get("version")
    if (
        not isinstance(public_version, int)
        or isinstance(public_version, bool)
        or not isinstance(repository_version, int)
        or isinstance(repository_version, bool)
        or repository_version < public_version
    ):
        raise ValueError("the repository document is older than the public document")
    if already_withdrawn(repository_document, withdrawals, image_ref=image_ref, host_data=host_data):
        return "already-withdrawn", None, []
    name = {"image_ref": image_ref, "host_data": host_data, "deployed": deployed, "staging": staging}
    _, published = release_measurements.withdraw_release_measurement(public_document, **name)
    revision, withdrawn = release_measurements.withdraw_release_measurement(repository_document, **name)
    if len(withdrawn) != len(published) or any(entry not in published for entry in withdrawn):
        raise ValueError("the repository entry differs from the published entry")
    revision["version"] = repository_version + 1
    revision.pop("signature", None)
    return "withdraw", revision, withdrawn


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-ref", required=True)
    parser.add_argument("--host-data", required=True)
    parser.add_argument("--deployed-image-ref", required=True,
                        help="image_ref Fleet main deploys to production (never withdrawn)")
    parser.add_argument("--deployed-host-data", required=True,
                        help="host_data Fleet main deploys to production (never withdrawn)")
    parser.add_argument("--staging-image-ref", required=True,
                        help="image_ref Fleet main deploys to staging (never withdrawn)")
    parser.add_argument("--staging-host-data", required=True,
                        help="host_data Fleet main deploys to staging (never withdrawn)")
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--withdrawals", type=Path, default=ROOT / "measurements-withdrawals.json")
    parser.add_argument("--public-document", default=checker.DEFAULT_DOCUMENT)
    parser.add_argument("--document", type=Path, default=ROOT / "public/.well-known/tee-measurements.json")
    parser.add_argument("--signing-key", type=Path, default=checker.DEFAULT_KEY)
    parser.add_argument("--signing-key-file", type=Path, help="private key PEM (tests only)")
    parser.add_argument("--result-file", type=Path, required=True)
    args = parser.parse_args()
    try:
        key_document = json.loads(args.signing_key.read_text())
        public_document = checker.load_json(args.public_document)
        checker.verify_document_signature(public_document, key_document)
        repository_document = json.loads(args.document.read_text())
        checker.verify_document_signature(repository_document, key_document)
        withdrawals = json.loads(args.withdrawals.read_text())
        release_measurements.validate_withdrawals(withdrawals)
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", args.request_id):
            raise ValueError("request_id must be 1-80 characters of [A-Za-z0-9._-]")
        action, revision, withdrawn = plan(
            public_document, repository_document, withdrawals,
            image_ref=args.image_ref, host_data=args.host_data,
            deployed=(args.deployed_image_ref, args.deployed_host_data),
            staging=(args.staging_image_ref, args.staging_host_data),
        )
        if action == "already-withdrawn":
            args.result_file.write_text(json.dumps({"action": action, "entries": []}) + "\n")
            print("ALREADY WITHDRAWN in the repository copy: nothing to sign, deploy it")
            return 0
        key_pem = os.environ.get("TEE_MEASUREMENTS_SIGNING_KEY", "").encode()
        if args.signing_key_file is not None:
            key_pem = args.signing_key_file.read_bytes()
        if not key_pem:
            raise ValueError("TEE_MEASUREMENTS_SIGNING_KEY or --signing-key-file is required")
        signed = measure_release.publisher.sign_record(revision, key_pem)
        if release_measurements.named_entries(signed, image_ref=args.image_ref, host_data=args.host_data):
            raise ValueError("the signed revision still contains the withdrawn entry")
        record = withdrawals
        withdrawn_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for entry in withdrawn:
            record = release_measurements.record_withdrawal(
                record, entry, request_id=args.request_id, withdrawn_at=withdrawn_at,
            )
        args.document.write_text(json.dumps(signed, indent=2) + "\n")
        args.withdrawals.write_text(json.dumps(record, indent=2) + "\n")
        args.result_file.write_text(json.dumps({"action": action, "entries": withdrawn}) + "\n")
        print(json.dumps({"version": signed["version"], "withdrawn": withdrawn}, indent=2))
        return 0
    except Exception as exc:
        print(f"WITHDRAWAL REFUSED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
