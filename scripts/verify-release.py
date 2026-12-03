#!/usr/bin/env python3
"""Verify, without signing, that every production replica serves a signed tuple.

Post-rollout check for the production gateway. It never reads a signing key
and never writes a document. Each attestation report is authenticated (AMD
VCEK chain and the kubetee.attestation.v2 report_data binding) before its
launch measurement and host_data are read. The run fails at once when:

* the candidate (image_ref, host_data) has no entry in the signed document;
* any authenticated report carries a (measurement, host_data) pair that no
  signed entry lists;
* a report with the candidate host_data carries a measurement that the
  candidate's signed entries do not list;
* a pod that already reported the candidate later reports another tuple, or
  reports two measurements.

While the rollout converges, reports from the previous, still signed release
are tolerated. Success needs at least ``expected_pods`` distinct pods on the
candidate tuple followed by ``settle_samples`` consecutive candidate reports.
Otherwise the run fails at the deadline.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_measurements  # noqa: E402


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {filename}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load("verify_release_checker", "check-release-publication.py")
measure_release = _load("verify_release_measure", "measure-release.py")

_HEX64 = re.compile(r"[0-9a-f]{64}")
_HOST = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")
_POD = re.compile(r"[0-9a-z][0-9a-z.-]+")


class VerificationFailure(Exception):
    """A served identity contradicts the signed document. Never retried."""


class ReleaseVerifier:
    def __init__(self, document, *, image_ref, host_data, expected_pods, settle_samples):
        if (
            not isinstance(image_ref, str)
            or release_measurements._IMAGE_REF.fullmatch(image_ref) is None
        ):
            raise ValueError("image_ref must contain the full LiteLLM tag and digest")
        if not isinstance(host_data, str) or _HEX64.fullmatch(host_data) is None:
            raise ValueError("host_data must be 64 lowercase hexadecimal characters")
        if not isinstance(expected_pods, int) or expected_pods < 1:
            raise ValueError("expected_pods must be positive")
        if not isinstance(settle_samples, int) or settle_samples < 1:
            raise ValueError("settle_samples must be positive")
        entries = release_measurements.accepted_release_entries(document)
        self.signed_pairs = {(entry["measurement"], entry["host_data"]) for entry in entries}
        self.candidate_measurements = {
            entry["measurement"]
            for entry in entries
            if entry["image_ref"] == image_ref and entry["host_data"] == host_data
        }
        if not self.candidate_measurements:
            raise VerificationFailure(
                f"no signed release entry for {image_ref} host_data={host_data}"
            )
        self.host_data = host_data
        self.expected_pods = expected_pods
        self.settle_samples = settle_samples
        self.candidate_pods: dict[str, str] = {}
        self.previous_release_pods: set[str] = set()
        self.consecutive = 0

    def observe(self, envelope) -> bool:
        """Authenticate one report. Return True once verification is complete."""
        try:
            measure_release.publisher.verify_report_data_binding(envelope)
            measure_release.publisher.verify_snp_report_authenticity(envelope)
            raw = measure_release.raw_report(envelope)
        except (Exception, SystemExit) as exc:  # the publisher signals failure with SystemExit
            raise VerificationFailure(f"attestation report failed verification: {exc}") from exc
        pod = envelope.get("pod")
        if not isinstance(pod, str) or _POD.fullmatch(pod) is None:
            raise VerificationFailure("attestation report names no valid pod")
        measurement = raw[0x90:0xC0].hex()
        host_data = raw[0xC0:0xE0].hex()
        if (measurement, host_data) not in self.signed_pairs:
            raise VerificationFailure(
                f"pod {pod} serves an unsigned tuple: measurement={measurement} "
                f"host_data={host_data}"
            )
        if host_data == self.host_data:
            if measurement not in self.candidate_measurements:
                raise VerificationFailure(
                    f"pod {pod} serves the candidate host_data with measurement "
                    f"{measurement}, which the candidate's entries do not list"
                )
            known = self.candidate_pods.get(pod)
            if known is not None and known != measurement:
                raise VerificationFailure(f"pod {pod} reported two measurements")
            self.candidate_pods[pod] = measurement
            self.consecutive += 1
        else:
            if pod in self.candidate_pods:
                raise VerificationFailure(
                    f"pod {pod} reported the candidate and later host_data={host_data}"
                )
            self.previous_release_pods.add(pod)
            self.consecutive = 0
        return (
            len(self.candidate_pods) >= self.expected_pods
            and self.consecutive >= self.settle_samples
        )

    def summary(self) -> str:
        return (
            f"candidate pods {sorted(self.candidate_pods)}, previous-release pods "
            f"{sorted(self.previous_release_pods)}, consecutive candidate reports "
            f"{self.consecutive}"
        )


def run(verifier: ReleaseVerifier, *, host: str, deadline_seconds: int, gap_seconds: float,
        fetch=measure_release.fetch_envelope, clock=time.monotonic, sleep=time.sleep) -> None:
    deadline = clock() + deadline_seconds
    attempt = 0
    while True:
        attempt += 1
        try:
            envelope, _ = fetch(host)
        except Exception as exc:  # transport only; identity failures are not retried
            if clock() >= deadline:
                raise VerificationFailure(
                    f"evidence unavailable at the deadline: {exc}; {verifier.summary()}"
                ) from exc
            print(f"evidence attempt {attempt}: {exc}; retrying", flush=True)
            sleep(gap_seconds)
            continue
        if verifier.observe(envelope):
            return
        if clock() >= deadline:
            raise VerificationFailure(
                f"rollout did not converge on the signed candidate within "
                f"{deadline_seconds}s: {verifier.summary()}"
            )
        sleep(gap_seconds)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-ref", required=True)
    parser.add_argument("--host-data", required=True)
    parser.add_argument("--evidence-host", required=True)
    parser.add_argument("--expected-pods", type=int, default=3)
    parser.add_argument("--settle-samples", type=int, default=12)
    parser.add_argument("--deadline-seconds", type=int, default=2400)
    parser.add_argument("--gap-seconds", type=float, default=5.0)
    parser.add_argument("--document", default=checker.DEFAULT_DOCUMENT)
    parser.add_argument("--signing-key", type=Path, default=checker.DEFAULT_KEY)
    args = parser.parse_args()
    try:
        if _HOST.fullmatch(args.evidence_host) is None:
            raise ValueError("evidence_host must be a DNS hostname")
        if not 1 <= args.deadline_seconds <= 3 * 3600:
            raise ValueError("deadline_seconds must be between 1 and 10800")
        document = checker.load_json(args.document)
        checker.verify_document_signature(document, json.loads(args.signing_key.read_text()))
        verifier = ReleaseVerifier(
            document,
            image_ref=args.image_ref,
            host_data=args.host_data,
            expected_pods=args.expected_pods,
            settle_samples=args.settle_samples,
        )
        run(verifier, host=args.evidence_host,
            deadline_seconds=args.deadline_seconds, gap_seconds=args.gap_seconds)
    except Exception as exc:
        print(f"NOT VERIFIED: {exc}")
        return 1
    print(
        f"VERIFIED: every observed replica of {args.evidence_host} serves the signed "
        f"tuple for {args.image_ref} host_data={args.host_data}; {verifier.summary()}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
