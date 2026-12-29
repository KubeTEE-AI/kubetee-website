#!/usr/bin/env python3
"""Make a verified production release the document's current record.

Runs in the website's staging-release-signing environment after Fleet's
release chain verified every production replica. It verifies the Ed25519
signature of the PUBLIC document and of the repository copy and authenticates
fresh evidence from every production replica (AMD VCEK chain and the v2
report_data binding). When the current record already names the candidate with
the launch measurement those reports carry, it signs nothing; otherwise it
applies ``production_promotion.promote`` and re-signs the whole document with
the existing signer. The current release whose guests restarted on another
pinned Kata version is therefore promoted like a new release, or refused.
``release_measurements`` is never changed. Every refusal exits non-zero before
the signing key is read and leaves the document untouched.

For a release that is already current, a recomputation (``--guest-update``)
that restates the command line the document already commits to adds
``snp.guest.kernel_cmdline`` in one signed revision
(``production_promotion.publish_kernel_cmdline``); nothing else changes.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import production_promotion  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {filename}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load("promote_release_checker", "check-release-publication.py")
measure_release = _load("promote_release_measure", "measure-release.py")


def observe(envelope, captured_at: str) -> dict[str, str]:
    """Authenticate one report and return its public identity summary."""
    measure_release.publisher.verify_report_data_binding(envelope)
    verified = measure_release.publisher.verify_snp_report_authenticity(envelope)
    raw = verified.raw
    return {
        "pod": envelope.get("pod"),
        "chip_id": verified.chip_id,
        "measurement": raw[0x90:0xC0].hex(),
        "host_data": raw[0xC0:0xE0].hex(),
        "report_sha256": verified.sha256,
        "verified_at": captured_at,
    }


def collect(*, host: str, host_data: str, expected_pods: int, deadline_seconds: int,
            gap_seconds: float, fetch=measure_release.fetch_envelope,
            clock=time.monotonic, sleep=time.sleep) -> list[dict[str, str]]:
    """Return one authenticated observation per pod, all on the candidate.

    Production has already converged when this runs, so a report with any
    other host_data is a failure, not rollout noise.
    """
    deadline = clock() + deadline_seconds
    observations: dict[str, dict[str, str]] = {}
    attempt = 0
    while len(observations) < expected_pods:
        attempt += 1
        try:
            envelope, captured_at = fetch(host)
        except Exception as exc:  # transport only
            if clock() >= deadline:
                raise ValueError(f"evidence unavailable at the deadline: {exc}") from exc
            print(f"evidence attempt {attempt}: {exc}; retrying", flush=True)
            sleep(gap_seconds)
            continue
        try:
            observation = observe(envelope, captured_at)
        except (Exception, SystemExit) as exc:  # the publisher signals failure with SystemExit
            raise ValueError(f"attestation report failed verification: {exc}") from exc
        if observation["host_data"] != host_data:
            raise ValueError(
                f"pod {observation['pod']} serves host_data {observation['host_data']}, "
                "not the verified candidate"
            )
        known = observations.get(observation["pod"])
        if known is not None and (
            known["measurement"] != observation["measurement"]
            or known["chip_id"] != observation["chip_id"]
        ):
            raise ValueError(f"pod {observation['pod']} reported two identities")
        observations.setdefault(observation["pod"], observation)
        if len(observations) >= expected_pods:
            break
        if clock() >= deadline:
            raise ValueError(
                f"only {len(observations)} of {expected_pods} production pods answered "
                f"within {deadline_seconds}s: {sorted(observations)}"
            )
        sleep(gap_seconds)
    return list(observations.values())


def _signing_key(args: argparse.Namespace) -> bytes:
    """Read the signing key; called only after every check has passed."""
    key_pem = os.environ.get("TEE_MEASUREMENTS_SIGNING_KEY", "").encode()
    if args.signing_key_file is not None:
        key_pem = args.signing_key_file.read_bytes()
    if not key_pem:
        raise ValueError("TEE_MEASUREMENTS_SIGNING_KEY or --signing-key-file is required")
    return key_pem


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-ref", required=True)
    parser.add_argument("--host-data", required=True)
    parser.add_argument("--host-data-sha384", required=True)
    parser.add_argument("--compressed-blob-sha256", required=True)
    parser.add_argument("--fleet-commit", required=True)
    parser.add_argument("--build-run", required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--base-image", required=True)
    parser.add_argument("--expected-pods", type=int, default=3)
    parser.add_argument("--deadline-seconds", type=int, default=600)
    parser.add_argument("--gap-seconds", type=float, default=5.0)
    parser.add_argument("--public-document", default=checker.DEFAULT_DOCUMENT)
    parser.add_argument("--document", type=Path, default=ROOT / "public/.well-known/tee-measurements.json")
    parser.add_argument("--signing-key", type=Path, default=checker.DEFAULT_KEY)
    parser.add_argument("--signing-key-file", type=Path, help="private key PEM (tests only)")
    parser.add_argument("--result-file", type=Path, required=True)
    guest = parser.add_mutually_exclusive_group()
    guest.add_argument(
        "--pinned-guest-updates", type=Path,
        help="JSON list from recompute-snp-launch.py --candidate-image-ref: the pinned Kata "
             "releases the candidate was measured on; the live reports choose the one to describe",
    )
    guest.add_argument(
        "--guest-update", type=Path,
        help="JSON recomputation from recompute-snp-launch.py: for a changed launch "
             "measurement, or to publish the command line of the current release",
    )
    args = parser.parse_args()
    try:
        if not 1 <= args.deadline_seconds <= 3600:
            raise ValueError("deadline_seconds must be between 1 and 3600")
        key_document = json.loads(args.signing_key.read_text())
        public_document = checker.load_json(args.public_document)
        checker.verify_document_signature(public_document, key_document)
        repository_document = json.loads(args.document.read_text())
        checker.verify_document_signature(repository_document, key_document)
        if repository_document["version"] < public_document["version"]:
            raise ValueError("the repository document is older than the public document")
        guest_update = None if args.guest_update is None else json.loads(args.guest_update.read_text())
        # Current is what production runs now, so the live reports come first.
        observations = collect(
            host=production_promotion.EVIDENCE_HOST,
            host_data=args.host_data,
            expected_pods=args.expected_pods,
            deadline_seconds=args.deadline_seconds,
            gap_seconds=args.gap_seconds,
        )
        measurement, _ = production_promotion.live_identity(
            repository_document, observations, host_data=args.host_data, expected_pods=args.expected_pods,
        )
        if production_promotion.is_current(
            repository_document, image_ref=args.image_ref, host_data=args.host_data, measurement=measurement,
        ):
            # The release is current. The only revision left to make is to
            # publish the command line its signed hash already commits to.
            updated = None
            if guest_update is not None:
                updated = production_promotion.publish_kernel_cmdline(
                    repository_document, guest_update=guest_update,
                )
            if updated is None:
                args.result_file.write_text(
                    json.dumps({"action": "already-current", "measurement": measurement}) + "\n"
                )
                print(f"ALREADY CURRENT: {args.image_ref} host_data={args.host_data} measurement={measurement}")
                return 0
            signed = measure_release.publisher.sign_record(updated, _signing_key(args))
            args.document.write_text(json.dumps(signed, indent=2) + "\n")
            args.result_file.write_text(json.dumps({
                "action": "publish-kernel-cmdline", "version": signed["version"], "measurement": measurement,
            }) + "\n")
            print(json.dumps({
                "version": signed["version"],
                "current": signed["provenance"]["image_ref"],
                "kernel_cmdline_sha256": signed["snp"]["guest"]["kernel_cmdline_sha256"],
                "published_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }, indent=2))
            return 0
        if args.pinned_guest_updates is not None:
            guest_update = production_promotion.pinned_guest_update(
                json.loads(args.pinned_guest_updates.read_text()), observations,
            )
        updated = production_promotion.promote(
            repository_document,
            image_ref=args.image_ref,
            host_data=args.host_data,
            host_data_sha384=args.host_data_sha384,
            compressed_blob_sha256=args.compressed_blob_sha256,
            fleet_commit=args.fleet_commit,
            provenance={
                "build_run": args.build_run,
                "source_commit": args.source_commit,
                "base_image": args.base_image,
            },
            observations=observations,
            expected_pods=args.expected_pods,
            guest_update=guest_update,
        )
        signed = measure_release.publisher.sign_record(updated, _signing_key(args))
        args.document.write_text(json.dumps(signed, indent=2) + "\n")
        args.result_file.write_text(json.dumps({
            "action": "promote", "version": signed["version"], "measurement": measurement,
        }) + "\n")
        print(json.dumps({
            "version": signed["version"],
            "current": signed["provenance"]["image_ref"],
            "previous": signed["previous"]["image_ref"],
            "pods": sorted(signed["attestation"]["observed_pod_identities"]),
            "promoted_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }, indent=2))
        return 0
    except Exception as exc:
        print(f"PRODUCTION PROMOTION REFUSED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
