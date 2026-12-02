# Signed release-measurement allowlist

`scripts/release_measurements.py` provides the publication and admission
primitives for the optional top-level `release_measurements` array in
`public/.well-known/tee-measurements.json`. It uses only the Python standard
library, performs no I/O, and does not deploy anything. A normal staging deploy
does not call it; measurement collection and publication are separate steps.

## Entry and production membership

Each entry contains only:

- `image_ref`: the full LiteLLM image tag **and** `@sha256:` digest;
- `measurement`: the 96-lowercase-hex SNP launch measurement;
- `host_data`: the 64-lowercase-hex Kata InitData host-data prefix;
- `measured_at`: an RFC3339 timestamp with a timezone;
- `pods`: the distinct pod identities whose measurements agreed.

The staging publisher must check its expected pod set before constructing an
entry. The current staging release requires measurements from all three staging
pods; the generic helper deliberately accepts any non-empty distinct pod list.
Raw reports, private keys, tokens and other evidence are not valid entry fields.

Production preflight must require all three candidate values exactly:

```python
from scripts.release_measurements import release_is_admitted

if not release_is_admitted(
    signed_document,
    image_ref=candidate_full_tag_and_digest,
    measurement=candidate_launch_measurement,
    host_data=candidate_host_data,
):
    raise SystemExit("candidate is not in the signed release allowlist")
```

Malformed documents raise `ValueError`; a valid document without an exact match
returns `False`. Neither outcome may be treated as admission. When the array is
present, only its entries participate: `status`, current/previous labels, and
version numbers are not lifecycle gates.

For read compatibility when the array is absent,
`accepted_release_entries(document)` projects the legacy root current record
from `provenance`, `snp`, and `attestation.observed_pod_identities`. It also
projects legacy `previous` metadata only when that metadata independently
contains `measurement`, `pods`, and `not_before`. The stock v11 `previous`
projection has no launch measurement and therefore cannot admit a candidate by
itself; publication must not copy or invent one. New publications use the
array.

## Add/replace and retention

```python
from scripts.release_measurements import add_release_measurement

unsigned_revision = add_release_measurement(current_document, {
    "image_ref": (
        "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.1@sha256:"
        + "03" * 32
    ),
    "measurement": "01" * 48,
    "host_data": "02" * 32,
    "measured_at": "2026-12-02T00:00:00Z",
    "pods": [
        "staging-pod-a.example.invalid",
        "staging-pod-b.example.invalid",
        "staging-pod-c.example.invalid",
    ],
})
```

The helper returns a deep copy and leaves its inputs unchanged. An existing
entry with the same `(image_ref, measurement, host_data)` identity is replaced
by the new timestamp and pod evidence rather than duplicated. Readers reject
both duplicate identities and ambiguous duplicates whose timestamps or pods
differ.

Entries are ordered newest first. Retention keeps the latest five plus any
older entries matching the root current or previous production identity. For
v11 `previous`, which lacks a measurement, protection conservatively matches its
full `image_ref` and `host_data`; this is retention only, never admission.

Validate the result against
`public/.well-known/tee-measurements.schema.json`, then pass it to the existing
`publish-tee-measurements.py::sign_record`. The signer already covers every
field except `signature` with RFC8785 + Ed25519, so the allowlist is signed
without a new key, signature format, or signer dependency. Do not publish the
previous signature after changing the array.

## Verification

```bash
/opt/homebrew/bin/python3.14 -m pytest tests/test_release_measurements.py -q
/opt/homebrew/bin/python3.14 -m pytest -q
```

The tests use synthetic `test` images and `example.invalid` pod identities and
exercise three-pod agreement, exact membership, v11 fallback, replacement,
last-five plus current/previous protection, schema validation, signing and
signature tamper rejection.
