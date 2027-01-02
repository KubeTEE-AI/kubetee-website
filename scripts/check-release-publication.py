#!/usr/bin/env python3
"""Verify the signed SNP publication and admit an exact release candidate.

Admits only when the full image reference, launch measurement (when supplied)
and host_data are present in one entry. Publication version or lifecycle labels
are not used as admission checks. The document's Ed25519 signature is always
verified first. No signing private key or cluster credential is used.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import ssl
import sys
import urllib.request

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_measurements  # noqa: E402

DEFAULT_DOCUMENT = "https://kubetee.ai/.well-known/tee-measurements.json"
DEFAULT_KEY = Path(__file__).resolve().parent.parent / "public/.well-known/tee-measurements-signing-key-2026.json"


def b64d(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def load_publisher():
    path = Path(__file__).resolve().parent / "publish-tee-measurements.py"
    spec = importlib.util.spec_from_file_location("release_publication_publisher", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_document_signature(document: dict, key_document: dict) -> None:
    if not isinstance(document, dict) or not isinstance(key_document, dict):
        raise ValueError("document and signing key must be JSON objects")
    version = document.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("published document has no positive version")
    signature = document.get("signature")
    if not isinstance(signature, dict) or set(signature) != {
        "alg", "key_id", "canonicalization", "sig"
    }:
        raise ValueError("document signature shape is invalid")
    if signature["alg"] != "ed25519":
        raise ValueError("document signing algorithm is not Ed25519")
    if signature["canonicalization"] != "RFC8785-without-signature-member":
        raise ValueError("unexpected document signature canonicalization")
    if key_document.get("key_id") != signature["key_id"]:
        raise ValueError("document names an unexpected signing key")
    der = b64d(key_document["spki_der_base64url"])
    if "sha256:" + hashlib.sha256(der).hexdigest() != key_document.get("spki_sha256"):
        raise ValueError("published signing-key SPKI digest mismatch")
    public = Ed25519PublicKey.from_public_bytes(der[-32:])
    unsigned = {name: value for name, value in document.items() if name != "signature"}
    try:
        public.verify(b64d(signature["sig"]), load_publisher().jcs(unsigned))
    except InvalidSignature as exc:
        raise ValueError("document Ed25519 signature verification failed") from exc


def load_json(location: str):
    if location.startswith("https://"):
        context = ssl.create_default_context()
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        context.maximum_version = ssl.TLSVersion.TLSv1_3
        request = urllib.request.Request(
            location,
            headers={"Accept": "application/json", "Cache-Control": "no-cache", "User-Agent": "kubetee-release-gate/1"},
        )
        with urllib.request.urlopen(request, context=context, timeout=30) as response:
            if response.status != 200:
                raise ValueError(f"document endpoint returned {response.status}")
            return json.load(response)
    return json.loads(Path(location).read_text())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-ref", required=True)
    parser.add_argument("--host-data", required=True)
    parser.add_argument("--measurement", help="require one exact measurement; otherwise list all for this image+host_data")
    parser.add_argument("--min-version", type=int, default=0,
                        help="also require this document version, to wait for a revision just signed")
    parser.add_argument("--document", default=DEFAULT_DOCUMENT)
    parser.add_argument("--signing-key", type=Path, default=DEFAULT_KEY)
    parser.add_argument(
        "--require-current", action="store_true",
        help="also require the top-level current production record to name this "
             "image_ref, host_data and measurement (exit 3 when it names another one, "
             "or when the release is signed on several and --measurement names none)",
    )
    parser.add_argument(
        "--require-kernel-cmdline", action="store_true",
        help="also require the document to publish snp.guest.kernel_cmdline, the "
             "preimage of the signed kernel_cmdline_sha256 (exit 4 when it does not)",
    )
    args = parser.parse_args()
    try:
        document = load_json(args.document)
        verify_document_signature(document, json.loads(args.signing_key.read_text()))
        entries = release_measurements.accepted_release_entries(document)
        if document["version"] < args.min_version:
            print(f"NOT PUBLISHED YET: the document is version {document['version']}, not {args.min_version}")
            return 1
        matches = [
            entry for entry in entries
            if entry["image_ref"] == args.image_ref
            and entry["host_data"] == args.host_data
            and (args.measurement is None or entry["measurement"] == args.measurement)
        ]
        if not matches:
            print(f"NOT ADMITTED: no signed release entry for {args.image_ref} host_data={args.host_data}")
            return 1
        for entry in matches:
            print(
                "ADMITTED: signed release entry: "
                f"image_ref={entry['image_ref']} measurement={entry['measurement']} "
                f"host_data={entry['host_data']} pods={len(entry['pods'])}"
            )
        if args.require_current:
            current_image = document["provenance"]["image_ref"]
            current_host_data = document["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"]
            current_measurement = document["snp"]["launch_measurement"]["sha384"]
            named = f"{current_image} host_data={current_host_data} measurement={current_measurement}"
            if (current_image, current_host_data) != (args.image_ref, args.host_data):
                print(f"NOT CURRENT: the production record names {named}")
                return 3
            # The same release can run in guests with another launch measurement.
            # The document cannot say which one runs, so a caller that names none
            # gets an answer only while there is one.
            if {entry["measurement"] for entry in matches} != {current_measurement}:
                print(
                    f"NOT CURRENT: the production record names {named}; the release is also signed on "
                    "another launch measurement, so name the one production runs with --measurement"
                    if args.measurement is None
                    else f"NOT CURRENT: the production record names {named}"
                )
                return 3
            print(f"CURRENT: the production record names {named}")
        if args.require_kernel_cmdline:
            # Imported here: the checks above keep their imports as they were.
            import production_promotion
            guest = document["snp"]["guest"]
            if "kernel_cmdline" not in guest:
                print("NO KERNEL COMMAND LINE: the document publishes only its hash")
                return 4
            production_promotion.check_kernel_cmdline(document)
            print(f"KERNEL COMMAND LINE: published, hashes to {guest['kernel_cmdline_sha256']}")
        return 0
    except Exception as exc:
        print(f"NOT ADMITTED: publication verification failed: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
