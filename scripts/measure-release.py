#!/usr/bin/env python3
"""Authenticate staging evidence and publish exact release measurements."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import http.client
import importlib.util
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_measurements  # noqa: E402


def _load_publisher():
    path = Path(__file__).resolve().parent / "publish-tee-measurements.py"
    spec = importlib.util.spec_from_file_location("measure_release_publisher", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


publisher = _load_publisher()


def raw_report(envelope) -> bytes:
    encoded = envelope["evidence"]["snp"]["raw_report"]
    if not isinstance(encoded, str):
        raise ValueError("SNP raw_report is not a string")
    return base64.b64decode("".join(encoded.split()))


def entries_from_captures(
    captures,
    *,
    image_ref: str,
    expected_host_data: str,
    expected_pod_count: int,
) -> list[dict]:
    """Return one entry per launch class after AMD+v2 verification.

    captures is an iterable of (envelope, captured_at_RFC3339). Exactly the
    expected distinct pod set must be present. A pod reporting two different
    launch measurements is an error, never evidence for either one.
    """
    if not isinstance(expected_pod_count, int) or expected_pod_count < 1:
        raise ValueError("expected_pod_count must be positive")
    observations = {}
    for envelope, captured_at in captures:
        publisher.verify_report_data_binding(envelope)
        publisher.verify_snp_report_authenticity(envelope)
        raw = raw_report(envelope)
        host_data = raw[0xC0:0xE0].hex()
        if host_data != expected_host_data:
            raise ValueError(
                f"report host_data mismatch: got {host_data}, expected {expected_host_data}"
            )
        pod = envelope.get("pod")
        measurement = raw[0x90:0xC0].hex()
        previous = observations.get(pod)
        if previous is not None and previous["measurement"] != measurement:
            raise ValueError(f"conflicting measurements for pod {pod}")
        observations[pod] = {
            "measurement": measurement,
            "captured_at": captured_at,
        }
    if len(observations) != expected_pod_count:
        raise ValueError(
            f"expected {expected_pod_count} distinct pods with candidate evidence, "
            f"got {len(observations)}: {sorted(observations)}"
        )
    groups = {}
    for pod, observation in observations.items():
        groups.setdefault(observation["measurement"], []).append(
            (pod, observation["captured_at"])
        )
    entries = []
    for measurement, pods in sorted(groups.items()):
        entries.append({
            "image_ref": image_ref,
            "measurement": measurement,
            "host_data": expected_host_data,
            "measured_at": max(timestamp for _, timestamp in pods),
            "pods": sorted(pod for pod, _ in pods),
        })
    # Independent structural validation before any signing step.
    release_measurements.accepted_release_entries({"release_measurements": entries})
    return entries


def publish_release_entries(document, entries, signing_key_pem: bytes) -> dict:
    """Add/release candidates, bump one revision and re-sign the whole record."""
    if not signing_key_pem:
        raise ValueError("a signing key is required; unsigned drafts are not evidence")
    version = document.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("published document has no positive version")
    updated = document
    for entry in entries:
        updated = release_measurements.add_release_measurement(updated, entry)
    updated["version"] = version + 1
    updated.pop("signature", None)
    return publisher.sign_record(updated, signing_key_pem)


def fetch_envelope(host: str):
    """Fetch fresh v2 evidence over TLS 1.3 only, never HTTP or older TLS."""
    nonce = secrets.token_hex(32)
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    raw = socket.create_connection((host, 443), timeout=30)
    tls = context.wrap_socket(raw, server_hostname=host)
    connection = http.client.HTTPSConnection(host, 443, timeout=90)
    connection.sock = tls
    connection.request(
        "GET",
        f"/v1/attestation?nonce={nonce}",
        headers={"Host": host, "Accept": "application/json"},
    )
    response = connection.getresponse()
    body = response.read()
    connection.close()
    if response.status != 200:
        raise ValueError(f"attestation endpoint returned {response.status}")
    envelope = json.loads(body)
    if envelope.get("nonce") != nonce:
        raise ValueError("attestation nonce echo mismatch")
    captured_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return envelope, captured_at


def is_candidate_capture(envelope, expected_host_data: str) -> bool:
    """Authenticate one report; return whether it carries the candidate host_data.

    During a rollout the endpoint still answers from replicas of the previous
    release. Their authenticated reports are not candidate evidence and must
    not stay in the capture set, or every later attempt would refuse the whole
    set on that stale report and the collector could never succeed.
    """
    publisher.verify_report_data_binding(envelope)
    publisher.verify_snp_report_authenticity(envelope)
    return raw_report(envelope)[0xC0:0xE0].hex() == expected_host_data


def collect_entries(args, fetch=None, clock=time.monotonic, sleep=time.sleep):
    fetch = fetch_envelope if fetch is None else fetch
    deadline = clock() + args.deadline_seconds
    captures = []
    attempt = 0
    while True:
        attempt += 1
        try:
            envelope, captured_at = fetch(args.evidence_host)
            if is_candidate_capture(envelope, args.host_data):
                captures.append((envelope, captured_at))
            else:
                print(
                    f"evidence attempt {attempt}: pod {envelope.get('pod')} still serves "
                    "another release; ignoring it while the rollout converges",
                    flush=True,
                )
            # Raw reports stay in process memory only; the published document
            # and output contain just the public release summaries.
            return entries_from_captures(
                captures,
                image_ref=args.image_ref,
                expected_host_data=args.host_data,
                expected_pod_count=args.expected_pods,
            )
        except Exception as exc:
            if clock() >= deadline:
                raise RuntimeError(
                    f"no complete {args.expected_pods}-pod candidate evidence set "
                    f"after {args.deadline_seconds}s: {exc}"
                ) from exc
            print(f"evidence attempt {attempt}: {exc}; retrying", flush=True)
            sleep(args.gap_seconds)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-ref", required=True)
    parser.add_argument("--host-data", required=True)
    parser.add_argument("--evidence-host", required=True)
    parser.add_argument("--expected-pods", type=int, default=3)
    parser.add_argument("--deadline-seconds", type=int, default=7200)
    parser.add_argument("--gap-seconds", type=float, default=10.0)
    parser.add_argument("--document", type=Path, default=Path(__file__).resolve().parent.parent / "public/.well-known/tee-measurements.json")
    parser.add_argument("--signing-key-file", type=Path)
    parser.add_argument("--withdrawals", type=Path, default=Path(__file__).resolve().parent.parent / "measurements-withdrawals.json",
                        help="record of withdrawn entries; a withdrawn release is not measured again")
    args = parser.parse_args()
    try:
        if not 1 <= args.deadline_seconds <= 3 * 3600:
            raise ValueError("deadline_seconds must be between 1 and 10800")
        if release_measurements.is_withdrawn(
                json.loads(args.withdrawals.read_text()),
                image_ref=args.image_ref, host_data=args.host_data):
            raise ValueError(
                "this image_ref and host_data were withdrawn before; remove the rows from "
                "measurements-withdrawals.json in a reviewed pull request to measure them again"
            )
        key_pem = os.environ.get("TEE_MEASUREMENTS_SIGNING_KEY", "").encode()
        if args.signing_key_file is not None:
            key_pem = args.signing_key_file.read_bytes()
        if not key_pem:
            raise ValueError("TEE_MEASUREMENTS_SIGNING_KEY or --signing-key-file is required")
        entries = collect_entries(args)
        document = json.loads(args.document.read_text())
        published = publish_release_entries(document, entries, key_pem)
        args.document.write_text(json.dumps(published, indent=2) + "\n")
        print(json.dumps({
            "version": published["version"],
            "document": str(args.document),
            "added": entries,
        }, indent=2))
        return 0
    except Exception as exc:
        print(f"measurement publication failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
