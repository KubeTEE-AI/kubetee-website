from __future__ import annotations

import base64
from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import jsonschema
import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "public" / ".well-known" / "tee-measurements.schema.json"
CURRENT_RECORD_PATH = ROOT / "public" / ".well-known" / "tee-measurements.json"


TEST_IMAGE = (
    "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.1@sha256:"
    + "01" * 32
)
TEST_PODS = [
    "staging-test-a.example.invalid",
    "staging-test-b.example.invalid",
    "staging-test-c.example.invalid",
]


def release_entry(
    sequence: int = 1,
    *,
    measured_at: str = "2026-12-02T00:00:00Z",
    pods: list[str] | None = None,
) -> dict:
    return {
        "image_ref": TEST_IMAGE.replace("test.1", f"test.{sequence}"),
        "measurement": f"{sequence:02x}" * 48,
        "host_data": f"{sequence + 1:02x}" * 32,
        "measured_at": measured_at,
        "pods": list(TEST_PODS if pods is None else pods),
    }


def load_api():
    from scripts import release_measurements

    return release_measurements


def test_three_staging_pods_and_all_three_candidate_fields_gate_admission():
    api = load_api()
    entry = release_entry()
    document = {"release_measurements": [entry]}

    assert api.accepted_release_entries(document) == [entry]
    assert api.release_is_admitted(
        document,
        image_ref=entry["image_ref"],
        measurement=entry["measurement"],
        host_data=entry["host_data"],
    )
    assert not api.release_is_admitted(
        document,
        image_ref=entry["image_ref"],
        measurement="ff" * 48,
        host_data=entry["host_data"],
    )
    assert not api.release_is_admitted(
        document,
        image_ref=entry["image_ref"] + "-wrong",
        measurement=entry["measurement"],
        host_data=entry["host_data"],
    )
    assert not api.release_is_admitted(
        document,
        image_ref=entry["image_ref"],
        measurement=entry["measurement"],
        host_data="ff" * 32,
    )


def legacy_document() -> dict:
    current = release_entry(1)
    previous = release_entry(2, measured_at="2026-12-01T00:00:00Z")
    return {
        "status": "revoked",
        "not_before": current["measured_at"],
        "provenance": {"image_ref": current["image_ref"]},
        "snp": {
            "launch_measurement": {"sha384": current["measurement"]},
            "host_data": {
                "sha384_uncompressed_initdata_toml_prefix32": current["host_data"],
            },
        },
        "attestation": {
            "observed_pod_identities": {
                pod: {"verified_at": f"2026-12-02T00:00:0{index}Z"}
                for index, pod in enumerate(TEST_PODS, start=1)
            },
        },
        "previous": {
            "image_ref": previous["image_ref"],
            "measurement": previous["measurement"],
            "host_data": {
                "sha384_uncompressed_initdata_toml_prefix32": previous["host_data"],
            },
            "not_before": previous["measured_at"],
            "pods": previous["pods"],
        },
    }


def test_v11_current_and_previous_are_read_fallbacks_without_trusting_status():
    api = load_api()
    document = legacy_document()

    entries = api.accepted_release_entries(document)

    assert entries == [
        release_entry(1, measured_at="2026-12-02T00:00:03Z"),
        release_entry(2, measured_at="2026-12-01T00:00:00Z"),
    ]
    for entry in entries:
        assert api.release_is_admitted(
            document,
            image_ref=entry["image_ref"],
            measurement=entry["measurement"],
            host_data=entry["host_data"],
        )


@pytest.mark.parametrize("document", [None, {}, {"release_measurements": None}])
def test_missing_or_incomplete_documents_are_rejected_consistently(document):
    api = load_api()

    with pytest.raises(ValueError):
        api.accepted_release_entries(document)


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("measurement", "01" * 47),
        ("measurement", "AA" * 48),
        ("host_data", "02" * 31),
        ("host_data", "BB" * 32),
    ],
)
def test_release_entry_rejects_bad_measurement_and_host_data_hashes(field, bad_value):
    api = load_api()
    entry = release_entry()
    entry[field] = bad_value

    with pytest.raises(ValueError, match=field):
        api.accepted_release_entries({"release_measurements": [entry]})


@pytest.mark.parametrize(
    "bad_image_ref",
    [
        "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.1",
        "ghcr.io/kubetee-ai/litellm-database@sha256:" + "01" * 32,
        "example.invalid/kubetee-ai/litellm-database:0.0.0-test.1@sha256:"
        + "01" * 32,
    ],
)
def test_release_entry_requires_the_full_litellm_tag_and_digest(bad_image_ref):
    api = load_api()
    entry = release_entry()
    entry["image_ref"] = bad_image_ref

    with pytest.raises(ValueError, match="image_ref"):
        api.accepted_release_entries({"release_measurements": [entry]})


@pytest.mark.parametrize(
    "bad_timestamp",
    [
        "2026-12-02",
        "2026-12-02T00:00:00",
        "2026-12-02 00:00:00Z",
        "2026-02-30T00:00:00Z",
        "2026-12-02T00:00:00+25:00",
    ],
)
def test_release_entry_rejects_non_rfc3339_measurement_times(bad_timestamp):
    api = load_api()
    entry = release_entry(measured_at=bad_timestamp)

    with pytest.raises(ValueError, match="measured_at"):
        api.accepted_release_entries({"release_measurements": [entry]})


def test_release_entry_accepts_rfc3339_offsets_and_fractional_seconds():
    api = load_api()
    entry = release_entry(measured_at="2026-12-02T02:00:00.123456+02:00")

    assert api.accepted_release_entries({"release_measurements": [entry]}) == [entry]


@pytest.mark.parametrize(
    "probe",
    [
        lambda document: document.update(release_measurements={}),
        lambda document: document.update(release_measurements=[]),
        lambda document: document["release_measurements"][0].pop("pods"),
        lambda document: document["release_measurements"][0].update(pods=[]),
        lambda document: document["release_measurements"][0].update(
            pods=[TEST_PODS[0], TEST_PODS[0]]
        ),
        lambda document: document["release_measurements"][0].update(
            pods=["INVALID.example.invalid"]
        ),
        lambda document: document["release_measurements"][0].update(
            pods=[{"invalid": "SYNTHETIC-TEST-ONLY-non-string-pod"}]
        ),
        lambda document: document["release_measurements"][0].update(
            raw_report="SYNTHETIC-TEST-ONLY-raw-bytes-must-not-be-published"
        ),
        lambda document: document["release_measurements"][0].update(
            signing_key="SYNTHETIC-TEST-ONLY-secret-must-not-be-published"
        ),
    ],
    ids=(
        "wrong-array-type",
        "empty-array",
        "missing-pods",
        "empty-pods",
        "duplicate-pod",
        "invalid-pod",
        "non-string-pod",
        "raw-report",
        "secret",
    ),
)
def test_release_allowlist_rejects_malformed_entries_and_extra_evidence(probe):
    api = load_api()
    document = {"release_measurements": [release_entry()]}
    probe(document)

    with pytest.raises(ValueError):
        api.accepted_release_entries(document)


@pytest.mark.parametrize(
    ("changed_field", "changed_value", "message"),
    [
        (None, None, "duplicate"),
        ("measured_at", "2026-12-02T01:00:00Z", "ambiguous duplicate"),
        ("pods", TEST_PODS[:2], "ambiguous duplicate"),
    ],
)
def test_duplicate_release_identity_is_rejected(changed_field, changed_value, message):
    api = load_api()
    entry = release_entry()
    duplicate = deepcopy(entry)
    if changed_field is not None:
        duplicate[changed_field] = changed_value

    with pytest.raises(ValueError, match=message):
        api.accepted_release_entries({"release_measurements": [entry, duplicate]})


def test_add_release_measurement_keeps_latest_five_without_mutating_input():
    api = load_api()
    original = {
        "release_measurements": [
            release_entry(
                sequence,
                measured_at=f"2026-11-{sequence:02d}T00:00:00Z",
            )
            for sequence in range(1, 6)
        ],
    }
    before = deepcopy(original)
    candidate = release_entry(6, measured_at="2026-12-02T00:00:00Z")

    updated = api.add_release_measurement(original, candidate)

    assert original == before
    assert [entry["image_ref"] for entry in updated["release_measurements"]] == [
        release_entry(sequence)["image_ref"] for sequence in range(6, 1, -1)
    ]
    assert updated["release_measurements"][0] == candidate


def test_add_release_measurement_replaces_the_same_identity_without_ambiguity():
    api = load_api()
    existing = release_entry(1, measured_at="2026-11-01T00:00:00Z")
    replacement = release_entry(
        1,
        measured_at="2026-12-02T00:00:00Z",
        pods=[
            "replacement-test-a.example.invalid",
            "replacement-test-b.example.invalid",
            "replacement-test-c.example.invalid",
        ],
    )
    other = release_entry(2, measured_at="2026-11-02T00:00:00Z")

    updated = api.add_release_measurement(
        {"release_measurements": [existing, other]}, replacement
    )

    assert updated["release_measurements"] == [replacement, other]
    assert len({
        (
            entry["image_ref"],
            entry["measurement"],
            entry["host_data"],
        )
        for entry in updated["release_measurements"]
    }) == 2


def test_retention_protects_current_and_previous_even_for_v11_previous_metadata():
    api = load_api()
    document = legacy_document()
    # The live v11 previous projection has no measurement or pod list. Match its
    # image and host_data conservatively; never invent a previous measurement.
    del document["previous"]["measurement"]
    del document["previous"]["pods"]
    document["release_measurements"] = [
        release_entry(
            sequence,
            measured_at=f"2026-01-{sequence:02d}T00:00:00Z",
        )
        for sequence in range(1, 9)
    ]

    updated = api.add_release_measurement(
        document,
        release_entry(9, measured_at="2026-12-02T00:00:00Z"),
    )

    retained_sequences = [
        int(entry["image_ref"].split("test.", 1)[1].split("@", 1)[0])
        for entry in updated["release_measurements"]
    ]
    assert retained_sequences == [9, 8, 7, 6, 5, 2, 1]
    assert len(updated["release_measurements"]) == 7


def schema_validator():
    schema = json.loads(SCHEMA_PATH.read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.FormatChecker()
    )


def schema_document() -> dict:
    document = json.loads(CURRENT_RECORD_PATH.read_text())
    document["release_measurements"] = [
        release_entry(1, measured_at="2026-12-02T00:00:00Z"),
        release_entry(2, measured_at="2026-12-01T00:00:00Z"),
    ]
    return document


def test_schema_validates_realistic_two_release_three_pod_example():
    errors = list(schema_validator().iter_errors(schema_document()))

    assert not errors, "\n".join(
        f"{list(error.absolute_path)}: {error.message}" for error in errors
    )


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("measurement", "01" * 47),
        ("host_data", "AA" * 32),
    ],
)
def test_schema_rejects_bad_allowlist_hashes(field, bad_value):
    document = schema_document()
    document["release_measurements"][0][field] = bad_value

    assert not schema_validator().is_valid(document)


def test_schema_rejects_duplicate_release_entries_and_pod_names():
    exact_duplicate = schema_document()
    exact_duplicate["release_measurements"].append(
        deepcopy(exact_duplicate["release_measurements"][0])
    )
    duplicate_pod = schema_document()
    duplicate_pod["release_measurements"][0]["pods"] = [
        TEST_PODS[0], TEST_PODS[0], TEST_PODS[1],
    ]

    assert not schema_validator().is_valid(exact_duplicate)
    assert not schema_validator().is_valid(duplicate_pod)


@pytest.mark.parametrize(
    "probe",
    [
        lambda entry: entry.pop("measured_at"),
        lambda entry: entry.update(
            image_ref="ghcr.io/kubetee-ai/litellm-database:0.0.0-test.1"
        ),
        lambda entry: entry.update(measured_at="not-a-test-timestamp"),
        lambda entry: entry.update(
            raw_report="SYNTHETIC-TEST-ONLY-raw-bytes-must-not-be-published"
        ),
    ],
    ids=("missing-field", "tag-only-image", "bad-timestamp", "raw-report"),
)
def test_schema_enforces_the_complete_allowlist_entry_shape(probe):
    document = schema_document()
    probe(document["release_measurements"][0])

    assert not schema_validator().is_valid(document)


def load_publisher():
    path = ROOT / "scripts" / "publish-tee-measurements.py"
    spec = importlib.util.spec_from_file_location("release_allowlist_publisher", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_existing_sign_record_covers_allowlist_and_rejects_tampering():
    api = load_api()
    publisher = load_publisher()
    document = api.add_release_measurement(
        {"release_measurements": [release_entry(1)]},
        release_entry(2, measured_at="2026-12-02T00:00:00Z"),
    )
    key = Ed25519PrivateKey.from_private_bytes(bytes(range(1, 33)))
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )

    signed = publisher.sign_record(deepcopy(document), pem)
    encoded_signature = signed["signature"]["sig"]
    signature = base64.urlsafe_b64decode(
        encoded_signature + "=" * (-len(encoded_signature) % 4)
    )
    unsigned = {name: value for name, value in signed.items() if name != "signature"}
    key.public_key().verify(signature, publisher.jcs(unsigned))

    signed["release_measurements"][0]["host_data"] = "ff" * 32
    tampered = {name: value for name, value in signed.items() if name != "signature"}
    with pytest.raises(InvalidSignature):
        key.public_key().verify(signature, publisher.jcs(tampered))
