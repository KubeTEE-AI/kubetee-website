from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import release_measurements  # noqa: E402

SCRIPT = ROOT / "scripts" / "check-release-publication.py"
PUBLISHER = ROOT / "scripts" / "publish-tee-measurements.py"
KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(1, 33)))
IMAGE = "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.1@sha256:" + "03" * 32
MEASUREMENT = "01" * 48
HOST_DATA = "02" * 32


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


publisher = load_module(PUBLISHER, "release_cli_test_publisher")


def b64url(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def signed_document():
    document = release_measurements.add_release_measurement(
        json.loads((ROOT / "public/.well-known/tee-measurements.json").read_text()),
        {
            "image_ref": IMAGE,
            "measurement": MEASUREMENT,
            "host_data": HOST_DATA,
            "measured_at": "2099-01-01T00:00:00Z",
            "pods": ["test-a", "test-b", "test-c"],
        },
    )
    return publisher.sign_record(
        document,
        KEY.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )


def key_document():
    der = KEY.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return {
        "schema": "kubetee.tee-measurements-signing-key/1",
        "key_id": "kubetee-measurements-2026-11-25",
        "spki_der_base64url": b64url(der),
        "spki_sha256": "sha256:" + hashlib.sha256(der).hexdigest(),
    }


def invoke(tmp_path, document, *args):
    document_path = tmp_path / "document.json"
    document_path.write_text(json.dumps(document))
    key_path = tmp_path / "key.json"
    key_path.write_text(json.dumps(key_document()))
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--document", str(document_path),
         "--signing-key", str(key_path), *args],
        capture_output=True, text=True,
    )


def test_exact_three_field_candidate_is_admitted_after_signature_verification(tmp_path):
    result = invoke(tmp_path, signed_document(), "--image-ref", IMAGE,
                    "--measurement", MEASUREMENT, "--host-data", HOST_DATA)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ADMITTED" in result.stdout


def test_unknown_image_or_host_data_is_rejected(tmp_path):
    for field, value in (
        ("--image-ref", IMAGE.replace("test.1", "other.1")),
        ("--host-data", "04" * 32),
        ("--measurement", "04" * 48),
    ):
        result = invoke(tmp_path, signed_document(), "--image-ref", IMAGE,
                        "--measurement", MEASUREMENT, "--host-data", HOST_DATA,
                        field, value)
        assert result.returncode == 1, (field, result.stdout, result.stderr)
        assert "NOT ADMITTED" in result.stdout


def test_image_and_host_data_can_select_the_signed_measurements(tmp_path):
    result = invoke(tmp_path, signed_document(), "--image-ref", IMAGE,
                    "--host-data", HOST_DATA)
    assert result.returncode == 0, result.stdout + result.stderr
    assert MEASUREMENT in result.stdout


def test_an_older_version_than_the_signed_one_is_not_published_yet(tmp_path):
    document = signed_document()
    arguments = ["--image-ref", IMAGE, "--host-data", HOST_DATA, "--min-version"]
    for wanted, admitted in ((document["version"] - 1, True), (document["version"], True), (document["version"] + 1, False)):
        result = invoke(tmp_path, document, *arguments, str(wanted))
        assert (result.returncode == 0) is admitted, result.stdout + result.stderr
        # Fleet's probes read this line as "never signed"; an old copy is not that.
        assert "no signed release entry" not in result.stdout


def test_a_tampered_allowlist_cannot_admit_even_the_unchanged_candidate(tmp_path):
    document = signed_document()
    document["release_measurements"][0]["host_data"] = "05" * 32
    result = invoke(tmp_path, document, "--image-ref", IMAGE,
                    "--measurement", MEASUREMENT, "--host-data", HOST_DATA)
    assert result.returncode == 1
    assert "signature" in (result.stdout + result.stderr).lower()


def test_legacy_v11_current_release_remains_readable(tmp_path):
    live = json.loads((ROOT / "public/.well-known/tee-measurements.json").read_text())
    signed_live = publisher.sign_record(
        live,
        KEY.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )
    result = invoke(tmp_path, signed_live,
                    "--image-ref", live["provenance"]["image_ref"],
                    "--measurement", live["snp"]["launch_measurement"]["sha384"],
                    "--host-data", live["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"])
    assert result.returncode == 0, result.stdout + result.stderr


def test_require_current_distinguishes_an_allowlisted_from_the_current_release(tmp_path):
    document = signed_document()
    result = invoke(tmp_path, document, "--image-ref", IMAGE, "--host-data", HOST_DATA,
                    "--require-current")
    assert result.returncode == 3, result.stdout + result.stderr
    assert "NOT CURRENT" in result.stdout
    current = invoke(
        tmp_path, document,
        "--image-ref", document["provenance"]["image_ref"],
        "--host-data", document["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"],
        "--measurement", document["snp"]["launch_measurement"]["sha384"],
        "--require-current",
    )
    assert current.returncode == 0, current.stdout + current.stderr
    assert "CURRENT: the production record names" in current.stdout
    tampered = dict(document, not_before="2030-01-01T00:00:00Z")
    refused = invoke(
        tmp_path, tampered,
        "--image-ref", document["provenance"]["image_ref"],
        "--host-data", document["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"],
        "--require-current",
    )
    assert refused.returncode == 1


def test_require_current_tells_the_launch_measurements_of_one_release_apart(tmp_path):
    def document(*measurements, current):
        unsigned = signed_document()
        unsigned.pop("signature")
        template = unsigned["release_measurements"][0]
        unsigned["release_measurements"][:1] = [{**template, "measurement": value} for value in measurements]
        unsigned["provenance"]["image_ref"] = IMAGE
        unsigned["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"] = HOST_DATA
        unsigned["snp"]["launch_measurement"]["sha384"] = current
        return publisher.sign_record(unsigned, KEY.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    other = MEASUREMENT[:-1] + "2"
    release = ("--image-ref", IMAGE, "--host-data", HOST_DATA, "--require-current")
    both = document(MEASUREMENT, other, current=MEASUREMENT)
    named = invoke(tmp_path, both, *release, "--measurement", MEASUREMENT)
    assert named.returncode == 0, named.stdout + named.stderr
    assert f"measurement={MEASUREMENT}" in named.stdout.splitlines()[-1]
    # The other one is allowlisted, but the record describes another guest.
    result = invoke(tmp_path, both, *release, "--measurement", other)
    assert result.returncode == 3, result.stdout + result.stderr
    assert "NOT CURRENT" in result.stdout and "ADMITTED" in result.stdout
    # A caller that names none cannot learn from the document which one runs.
    result = invoke(tmp_path, both, *release)
    assert result.returncode == 3, result.stdout + result.stderr
    assert "NOT CURRENT" in result.stdout and "--measurement" in result.stdout
    # With one signed measurement there is nothing to tell apart.
    assert invoke(tmp_path, document(MEASUREMENT, current=MEASUREMENT), *release).returncode == 0
    assert invoke(tmp_path, document(other, current=MEASUREMENT), *release).returncode == 3


def test_require_kernel_cmdline_reads_back_the_published_command_line(tmp_path):
    import production_promotion

    cmdline = "console=hvc0 root=/dev/vda1"
    key_pem = KEY.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    )

    def document(**guest_changes):
        unsigned = signed_document()
        unsigned.pop("signature")
        guest = unsigned["snp"]["guest"]
        guest["kernel_cmdline_sha256"] = "sha256:" + production_promotion.kernel_cmdline_sha256(cmdline)
        guest["kernel_cmdline_terminator"] = "nul"
        guest.pop("kernel_cmdline", None)
        guest.update(guest_changes)
        return publisher.sign_record(unsigned, key_pem)

    arguments = ("--image-ref", IMAGE, "--host-data", HOST_DATA, "--require-kernel-cmdline")
    published = invoke(tmp_path, document(kernel_cmdline=cmdline), *arguments)
    assert published.returncode == 0, published.stdout + published.stderr
    assert "KERNEL COMMAND LINE: published" in published.stdout
    # Only the hash: admitted, but the read-back does not pass yet.
    hash_only = invoke(tmp_path, document(), *arguments)
    assert hash_only.returncode == 4, hash_only.stdout + hash_only.stderr
    assert "NO KERNEL COMMAND LINE" in hash_only.stdout
    assert invoke(tmp_path, document(), "--image-ref", IMAGE, "--host-data", HOST_DATA).returncode == 0
    # A signed command line that is not the one the hash names is refused.
    wrong = invoke(tmp_path, document(kernel_cmdline=cmdline + " init=/bin/sh"), *arguments)
    assert wrong.returncode == 1
    assert "does not hash" in wrong.stdout
