# Signed release-measurement allowlist

`scripts/release_measurements.py` provides the publication and admission
primitives for the optional top-level `release_measurements` array in
`public/.well-known/tee-measurements.json`. It uses only the Python standard
library, performs no I/O, and does not deploy anything. A normal staging deploy
does not call it; measurement collection and publication are separate steps.

## Entry and production membership

Each entry contains:

- `image_ref`: the full LiteLLM image tag **and** `@sha256:` digest;
- `measurement`: the 96-lowercase-hex SNP launch measurement;
- `host_data`: the 64-lowercase-hex Kata InitData host-data prefix;
- `measured_at`: an RFC3339 timestamp with a timezone;
- `pods`: the distinct pod identities whose measurements agreed;
- `derivation` (optional, production entries signed before rollout only):
  see below.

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

## Production entries derived from staging

Staging InitData declares role `staging-litellm` and production declares
`litellm`, so a staging guest never reports the production `host_data`, and
`measure-release.yml` can sign only the staging tuple. The launch measurement
is the same in both environments (same vCPUs, kernel command line and Kata
assets). `derive-production-release.yml` signs the production tuple before
rollout, in two jobs:

1. `recompute` (environment `fleet-kubetee-read`, holds only a read-only deploy
   key for `pamanseau/fleet-kubetee`, never the signing key) checks out Fleet
   `main`, requires the requested commit to be an ancestor of `main`, extracts
   that commit's `scripts/` and `litellm/production` with `git archive` into a
   sandbox, applies the candidate pin with Fleet's `update-measured-pin.py` and
   reads the identity with `release-inputs.py`
   (`scripts/recompute-production-host-data.py`). Fleet's scripts run with
   `python3 -S` and a minimal environment. The dispatcher's `host_data` must
   equal the recomputed value.
2. `sign` (environment `staging-release-signing`, the existing key) verifies
   the signature of the public document and of the repository copy, then
   applies `scripts/production_derivation.py`: the public document must hold a
   directly measured entry (no `derivation`) for the exact `image_ref`, with at
   least three distinct pods and one launch measurement (or the one the caller
   names). A derived entry never seeds another derivation. When every rule
   holds, `scripts/derive-production-release.py` adds this entry with the
   existing retention, bumps the version and re-signs with the existing signer:

```json
{
  "image_ref": "<same as the staging entry>",
  "measurement": "<staging measurement>",
  "host_data": "<recomputed production host_data>",
  "measured_at": "<staging measured_at>",
  "pods": ["<the staging pods that measured it>"],
  "derivation": {
    "kind": "production-initdata-from-staging-measurement",
    "staging_host_data": "<staging entry host_data>",
    "staging_measured_at": "<staging entry measured_at>",
    "fleet_repository": "pamanseau/fleet-kubetee",
    "fleet_commit": "<40-hex commit on main>",
    "initdata_path": "infrastructure/kubetee/infrastructure/litellm/production/initdata-litellm.toml",
    "website_run_id": 123,
    "derived_at": "<signing time>"
  }
}
```

An exact tuple that is already signed is not signed again. Every refusal exits
non-zero before the key is read and writes no payload.

Consumers keep treating every entry as allowlist membership. `derivation` is
optional and ignored by membership checks: `check-release-publication.py` and
`release_is_admitted` compare only the three identity fields, and the
gm-miner reference cache (`attestd/src/kubetee_verify/reference.rs`) reads only
`image_ref`, `measured_at`, `pods`, `measurement` and `host_data` of each entry.
Readers here validate `derivation` strictly when it is present.

### A production change signed before its pull request is merged

A production change that keeps the image (new values or InitData, so a new
host_data) reaches Fleet `main` through a pull request, and Fleet deploys
`main` as soon as it is merged. To sign that tuple before the merge, Fleet
dispatches `derive-production-release.yml` with `fleet_pull_request` set and
`fleet_commit` equal to the pull request head. The `recompute` job then checks
out `refs/pull/<n>/head` instead of `main` and
`recompute-production-host-data.py --pull-request <n> --head-ref HEAD` refuses
unless:

- the checked-out head is exactly `fleet_commit` (a later push makes the
  request stale);
- the commit is on a branch of the Fleet repository itself (a fork's pull
  request head exists only under `refs/pull/<n>/head` and is refused);
- `main` is an ancestor of the head (the branch is up to date, so the merge
  deploys this tree);
- every path the head changes against `main` is under `litellm/production`,
  so Fleet's `scripts/` are `main`'s; the one exception is the workload record
  Fleet derives from the InitData (`PULL_REQUEST_DERIVED_RECORDS`), which its
  tests require in the same pull request and which the recompute never reads;
- every one of those paths is a data file (`.yaml`, `.yml`, `.toml`, `.json`,
  `.rego`, `.rego.in`, `.tpl`, `.txt`, `.md`, `.jwk`) with a plain file mode:
  the recompute imports the production directory's `encode-initdata.py`, so
  a pull request that changed code there would run its own checker;
- the commit already pins the requested image (nothing is substituted), with
  the deployed checks (`cc_init_data` decompresses to the InitData).

A pull request head is signed only after the `approve` job, which runs in
`measurements-signing`: its required reviewer approves every signature of a
branch, so whoever holds the Fleet dispatch token cannot get a branch signed
alone. Requests for `main` (the release chain) need no approval. The approval
is a job of its own, without a concurrency group, so a request that waits for
it does not hold up the other signers. Signing refuses a recomputation older
than an hour, or than three hours for a request that needs no approval, which
may wait behind two staging measurements: re-run all jobs then.

`measure-release.yml` measures only the staging gateway, with three pods,
whatever its caller asks. It does not check that `image_ref` names the image
the measured InitData pins: the signed launch measurement and `host_data` come
from the reports, the `image_ref` beside them from the caller.

A platform upgrade gives the same release a new launch measurement. Fleet reads
the one staging measured last (`scripts/newest-staging-measurement.py`) and
passes it as `measurement` to the publication check and to the derivation: an
entry signed before the upgrade is not taken for the guest that starts after
it. Staging has to be measured again after an upgrade for this to work, and
nothing does that by itself: Fleet's staging step finds the release signed
already. A new image is measured like any release. To go on with an image that
was measured before the upgrade, restart all three staging replicas and then
dispatch `measure-release.yml` by hand for the staging tuple. The script fails
while the newest measurement has fewer than three pods, as after measuring
while the replicas still ran on both platforms.

A request that finds its entry signed in the repository but not yet public (an
earlier run stopped between the push and the deployment) signs nothing and
only deploys and reads back.

It reports `on_main=false` and the number; `production_derivation.plan`
accepts `on_main=false` only together with that same pull request number.
The entry is the same derived entry: `derivation.fleet_commit` names the pull
request head. The website does not see whether the pull request is still open or who
approved it (its deploy key cannot read the GitHub API): Fleet checks that the
dispatcher is the repository owner and that the pull request is open, into
main and from the repository before it dispatches, so this mode trusts the
holder of Fleet's dispatch token as the main-commit mode does. A signed head
that is never merged can be withdrawn (below).

## Withdrawal of a dropped entry

`withdraw-release-measurement.yml` (workflow_dispatch only) removes one release
named by its full `image_ref` and `host_data`, with every launch measurement it
has, bumps the version and re-signs with the same key and signer
(`scripts/withdraw-release-measurement.py`,
`release_measurements.withdraw_release_measurement`).

- The `deployed` job (environment `fleet-kubetee-read`, read-only deploy key,
  no signing key) recomputes the production and staging tuples Fleet `main`
  deploys now (`recompute-production-host-data.py --main-tuple`). The
  document's current/previous fields change only at promotion, after the roll,
  so this is what protects a tuple production runs or is rolling onto. The
  signing job refuses a reading older than an hour. Do not approve a
  withdrawal while a release is rolling out.
- The `approve` job runs in `measurements-signing`: its required reviewer
  approves every withdrawal. The summary of the `deployed` job names the
  release to withdraw and the two tuples Fleet `main` deploys.
- It refuses an unknown name, an entry that is not in the public document, the
  current or previous production release, the two tuples Fleet `main` deploys,
  the staging entry a remaining production entry was derived from (withdraw
  that production entry first), and a withdrawal that would empty the list,
  all before the key is read. It then requires the signed file and the public
  document to stop admitting the tuple.
- A run that stopped after its push and before the deployment is resumed by
  the same request: it signs nothing, deploys and reads back.
- Each withdrawal is appended to `measurements-withdrawals.json` (repository
  root, not published). `derive-production-release.py` refuses to sign a
  withdrawn tuple again unless dispatched with `allow_withdrawn: true`, which
  also needs the reviewer. `measure-release.py` refuses it before it collects
  any evidence and has no such input: to measure a withdrawn release again,
  remove its rows from the record on `main`.
- The configuration published for the release (`tee-gateway-configs/`) and its row
  in the index stay: they say what the release was, not that it is admitted.
- Every derivation prints a workflow warning for each derived entry that is
  neither current nor previous production nor the requested tuple: an early
  entry orphaned by a staging re-roll, or by a new head of the same change.
  Nothing withdraws them automatically.

Nothing in the release chain dispatches the withdrawal.

A withdrawal reaches a client only when the client fetches the new version.
The document carries no `not_after`, so an older signed version stays valid to
a client that has not seen the newer one; a client that persists the reference
version floor (`--min-reference-version`) refuses the older version once it has
seen the withdrawal.

## Verify-only post-rollout check

`verify-release.yml` (workflow_call and workflow_dispatch, `contents: read`, no
environment, no secret) runs `scripts/verify-release.py` against a deployed
gateway. It authenticates every report (AMD chain and v2 binding) and fails at
once on an unsigned (measurement, host_data) pair, on a candidate host_data
with an unlisted measurement, or on a pod that leaves the candidate tuple.
Reports from the previous, still signed release are tolerated while the
rollout converges; success needs `expected_pods` distinct candidate pods
followed by consecutive candidate reports. It never signs or writes.

## Promotion of the current production record

`promote-production-release.yml` (workflow_dispatch, run name
`promote-production-release <request_id>`) is the last step of Fleet's
automated `litellm-release` chain, dispatched only after `verify-release.yml`
proved every production replica serves the exact signed tuple. It makes that
release the document's top-level current record and moves the old one to
`previous`, in four jobs:

1. `recompute` (environment `fleet-kubetee-read`, no signing key) runs
   `recompute-production-host-data.py --deployed`: the Fleet commit must be on
   `main` and must already pin the image. It computes host_data, the full
   InitData SHA-384 and the SHA-256 of the compressed `cc_init_data` blob from
   the extracted files, and requires the blob to decompress to the InitData.
2. `provenance` (no environment, no secret) runs `cosign verify-attestation
   --type slsaprovenance` against the kubetee-prod build identity and reads
   the build run, source commit and base image from the verified statement
   (`attested-provenance.py`); a second `cosign verify` binds the image
   signature to that source commit.
3. `guest` (no environment, no secret) recomputes a launch measurement the
   document does not describe yet. Without `kernel_cmdline` it looks for the
   candidate's signed entries that carry the measurement of another pinned
   Kata release and recomputes each of those from its pin ("Another Kata
   version" below); for an ordinary release there is none, and it downloads
   nothing. When the dispatch passes
   `kernel_cmdline`, the exact QEMU `-append` the production guests boot
   with, `recompute-snp-launch.py` downloads the Kata release the document
   names (`snp.guest.kata_version`, tarball SHA-256 pinned per version),
   requires the SNP firmware and guest kernel to have the SHA-256 values in
   `snp.guest`, installs the `sev-snp-measure` artifact whose SHA-256 is
   `snp.launch_measurement.tool_artifact_sha256` (with `--no-deps`: its SNP
   path needs only the standard library), and recomputes the launch
   measurement at the document's vCPU count and CPU model. The command line
   hash covers the terminating NUL (`kernel_cmdline_terminator: nul`). The
   recomputation carries the command line itself. It is refused when it is
   not printable ASCII on one line of at most 2047 characters, or when it has
   a URL with user information or a parameter named like a credential: the
   command line is published, so it must hold nothing secret.
4. `promote` (environment `staging-release-signing`) verifies the public and
   repository documents and authenticates fresh evidence from all three
   production replicas. When the current record already names the image, the
   host_data and the launch measurement those reports carry, it returns
   `already-current` without signing. Otherwise it applies
   `scripts/production_promotion.py`: the exact tuple must already be an
   entry, every pod must report the candidate host_data with one launch
   measurement, and no CHIP_ID may be revoked. That measurement must equal the
   one the current record names, unless the `guest` job recomputed exactly the
   measurement every pod reported, over the firmware, kernel, vCPUs, CPU model
   and tool the document already names: only the kernel command line can
   then have changed, and the promotion also rewrites
   `snp.launch_measurement.sha384`, `snp.guest.kernel_cmdline_sha256` and
   `snp.guest.kernel_cmdline`, the command line itself. A recomputation for
   an unchanged measurement is accepted only when it restates the command
   line the document already commits to; the promotion then publishes it.
   The one other change of launch inputs it accepts is another pinned Kata
   version, described below; anything else is refused and needs a reviewed
   edit of `snp.guest`. It updates `provenance`,
   `snp.host_data`, `snp.images`, `snp.guest.agent_policy_ref`,
   `attestation.machine_identity` and `observed_pod_identities`, sets
   `not_before` to the earliest verification, bumps the version and re-signs.
   `release_measurements` is never changed, so a promotion evicts nothing,
   and retention keeps protecting both current and previous afterwards.

The job then validates the schema, requires a published command line to hash
to `snp.guest.kernel_cmdline_sha256`, commits, dispatches `deploy.yml` and
reads the public document back with `check-release-publication.py
--measurement <the live one> --require-current`. Exit 3 means that the tuple
is allowlisted but the current record names another release, or the same
release on another launch measurement. A caller that passes no `--measurement`
for a release that is signed on more than one also gets exit 3, because the
document alone cannot say which one runs; dispatch the promotion then, it asks
the live replicas.

### Another Kata version

The launch measurement covers the firmware, the guest kernel, the kernel
command line, the vCPU count and the CPU model, so a guest that starts on
another Kata version has another measurement. `scripts/kata_releases.py` pins
each version as a whole: the commit of the release tag, the SHA-256 of the
official archive, the firmware and kernel hashes, the vCPUs, the CPU model,
the command line and the measurement they give. `recompute-kata-releases.yml`
recomputes every pinned measurement from its archive on each pull request
that changes the pins, the script or a module it imports.

A release on another version goes through the same steps. Staging is measured
from its live reports, and the production entry is derived from that
measurement. If the same image was measured on two versions, the derivation
needs `measurement` to name one. The promotion then describes the new guest
only when all of this holds:

- every production replica reports one launch measurement, and it is the one
  pinned for that version;
- the `guest` job recomputed that measurement in the same run;
- the firmware, kernel, vCPUs, CPU model and command line of the recomputation
  are the pinned ones, and the tool is the one the document names;
- the exact tuple is already an entry of the signed document.

It rewrites `kata_version`, `kata_commit`, `firmware_sha256`,
`kernel_sha256`, `effective_vcpus`, `cpu_family`, `composition_ref` and the
command line in `snp.guest`, and `snp.launch_measurement.sha384`, all from the
pin. An unknown version, a mix of old and new values, replicas on both
versions, or a version that the live reports do not show is refused. Going
back to an earlier pinned version is the same promotion, so keep that
version's pin.

The current release can restart on another version without any change of its
image or InitData. The record then describes a guest that no replica runs, so
the release does not count as current: the same dispatch promotes it again, by
the same rules, and `previous` names the same release. Without an entry for
the new measurement, or while the replicas run on both versions, it is
refused. Sign that entry before the first replica restarts: until then a
client that checks the reports refuses the replica. Retention keeps the
current release's image and host_data on every launch measurement it is signed
on, so releases signed later do not evict that entry.

During the rollout, replicas of both versions answer. Each report matches its
own entry: the new one is published before the rollout starts, and the
current one stays until the promotion and is protected as `previous` after
it. `snp` describes the old guest until the promotion.

To add a version, add its record to `scripts/kata_releases.py`, its version
to the matrix of `recompute-kata-releases.yml` and its CPU model to
`tee-measurements.schema.json`. Recompute one by hand with:

```bash
python3 scripts/recompute-snp-launch.py --document public/.well-known/tee-measurements.json \
  --kata-version 4.5.0 --work-dir /tmp/snp-launch
```

### The kernel command line

`snp.guest.kernel_cmdline` is the exact command line the production guests
boot with. It is optional in the schema, and a document that carries it must
also carry `kernel_cmdline_terminator: nul`. `snp.guest.kernel_cmdline_sha256`
is the SHA-256 of its bytes followed by one NUL byte, so the two fields can
never disagree in a signed document: the promotion, the workflow and
`check-release-publication.py --require-kernel-cmdline` each check it.

It changes only together with its hash, through the `guest` job. A promotion
that passes no `kernel_cmdline` keeps the published one, and it is refused
when the live reports carry another launch measurement.

To publish the command line of the release that is already current, dispatch
the workflow for that release with `kernel_cmdline`. The `guest` job must
reproduce the signed launch measurement from it, and its hash must equal the
signed `kernel_cmdline_sha256`. The `promote` job then signs one revision
that adds the field and bumps the version (action `publish-kernel-cmdline`),
after the live reports showed that production still runs on that launch
measurement. The same dispatch a second time signs nothing.

It holds nothing secret: Kata builds it from its configuration, the
dm-verity parameters of the guest image and the pod's kernel parameters, and
the host that starts the guest reads it.

The `kernel_cmdline` dispatch input is public from the moment it is entered.
This repository's run log shows the inputs of a dispatch, and the `guest` job
passes the command line on to the `promote` job as a job output, which is how
it reaches the signer. So nothing secret may ever be typed there. The
promotion refuses a command line with URL user information or a parameter
named like a credential; that keeps such a value out of the signed document,
and it does not take it back out of the run log.

## Recompute the launch measurement

Anyone can recompute `snp.launch_measurement.sha384` from public inputs: the
Kata release the document names, and the command line it publishes. You need
Python 3.11 or later, `curl`, `zstd`, `tar` and `jq`.

With the script from this repository, which needs only the standard library:

```bash
git clone https://github.com/KubeTEE-AI/kubetee-website.git && cd kubetee-website
curl -fsS https://kubetee.ai/.well-known/tee-measurements.json -o /tmp/tee-measurements.json
python3 scripts/recompute-snp-launch.py --document /tmp/tee-measurements.json --work-dir /tmp/snp-launch
```

It ends with `MATCH: the published command line reproduces
snp.launch_measurement.sha384 <96 hex>` and exit status 0, or with
`RECOMPUTATION REFUSED` and exit status 1.

What each download is checked against:

| Download | Checked against |
|---|---|
| Firmware and kernel, taken from the Kata release tarball | `snp.guest.firmware_sha256` and `snp.guest.kernel_sha256` in the signed document |
| `sev-snp-measure` source archive, from PyPI | `snp.launch_measurement.tool_artifact_sha256` in the signed document |
| Kata release tarball, from GitHub | the SHA-256 pinned per Kata version in `scripts/kata_releases.py` |

The document names the Kata version, not the tarball, so the tarball's hash
and the names of the two files inside it are this repository's own pin. The result
does not rest on that pin: the firmware and the kernel that are measured must
have the hashes the document names, whatever tarball they came from.

The tool is not built or installed. The script unpacks the source archive the
document names and runs that source with the Python that runs the script, so
no build tool or dependency that no hash pins takes part.

Check the document's signature as well, and that the command line is the one
its signed hash names. This needs the `cryptography` package. Install the
locked set this repository tests with into a virtual environment (many
systems refuse `pip install` outside one):

```bash
python3 -m venv /tmp/kubetee-check
/tmp/kubetee-check/bin/pip install --require-hashes --no-deps -r requirements-test.txt
/tmp/kubetee-check/bin/python scripts/check-release-publication.py --document /tmp/tee-measurements.json \
  --image-ref "$(jq -r .provenance.image_ref /tmp/tee-measurements.json)" \
  --host-data "$(jq -r .snp.host_data.sha384_uncompressed_initdata_toml_prefix32 /tmp/tee-measurements.json)" \
  --measurement "$(jq -r .snp.launch_measurement.sha384 /tmp/tee-measurements.json)" \
  --require-current --require-kernel-cmdline
```

By hand, with the stock `sev-snp-measure` tool and `jq`:

```bash
D=/tmp/tee-measurements.json
KATA="$(jq -r .snp.guest.kata_version "$D")"

# The command line hashes to the signed value (the hash covers one NUL byte).
( jq -j .snp.guest.kernel_cmdline "$D"; printf '\0' ) | sha256sum
jq -r .snp.guest.kernel_cmdline_sha256 "$D"

# Firmware and kernel from the Kata release; their SHA-256 are in snp.guest.
# The kernel's file name belongs to the release: scripts/kata_releases.py.
KERNEL=vmlinuz-6.18.62-211   # 4.5.0: vmlinuz-6.18.62-216
curl -fLO "https://github.com/kata-containers/kata-containers/releases/download/${KATA}/kata-static-${KATA}-amd64.tar.zst"
zstd -dc "kata-static-${KATA}-amd64.tar.zst" | tar -xf - \
  ./opt/kata/share/ovmf/AMDSEV.fd "./opt/kata/share/kata-containers/${KERNEL}"
sha256sum opt/kata/share/ovmf/AMDSEV.fd "opt/kata/share/kata-containers/${KERNEL}"
jq -r '.snp.guest.firmware_sha256, .snp.guest.kernel_sha256' "$D"

# The tool the document names: its source archive from PyPI, checked against
# the document, unpacked and run as it is. Nothing is built or installed; its
# SNP mode needs only the standard library.
TOOL_SHA="$(jq -r '.snp.launch_measurement.tool_artifact_sha256 | sub("^sha256:"; "")' "$D")"
TOOL_API="$(jq -r '.snp.launch_measurement.tool_source | sub("^https://pypi.org/project/"; "https://pypi.org/pypi/") + "json"' "$D")"
curl -fsSL -o sev-snp-measure.tar.gz \
  "$(curl -fsS "$TOOL_API" | jq -r --arg h "$TOOL_SHA" '.urls[] | select(.digests.sha256 == $h) | .url')"
echo "${TOOL_SHA}  sev-snp-measure.tar.gz" | sha256sum -c -
mkdir tool && tar -xzf sev-snp-measure.tar.gz -C tool --strip-components=1
PYTHONPATH="$PWD/tool" python3 -m sevsnpmeasure.cli --mode snp \
  --vcpus "$(jq -r .snp.guest.effective_vcpus "$D")" \
  --vcpu-type "$(jq -r .snp.guest.cpu_family "$D")" \
  --ovmf opt/kata/share/ovmf/AMDSEV.fd \
  --kernel "opt/kata/share/kata-containers/${KERNEL}" \
  --append "$(jq -r .snp.guest.kernel_cmdline "$D")" \
  --output-format hex
jq -r .snp.launch_measurement.sha384 "$D"
```

The last two lines are equal. By hand, the firmware, the kernel and the
tool archive are each compared with a hash in the document; the tarball is
not, and does not need to be.

The command line also names the guest root image. Its `dm-mod.create`
parameter is a dm-verity table; the two hex values after `sha256` are the
root hash and the salt of the root filesystem the guest mounts:

```bash
jq -r .snp.guest.kernel_cmdline "$D" | grep -o 'dm-mod.create="[^"]*"' \
  | tr -d '"' | awk '{print "root hash:", $(NF-1); print "salt:", $NF}'
```

Because the command line is part of the launch measurement, a guest that
reports this measurement booted with exactly this root hash.

## Collection during a rollout

`measure-release.py` authenticates every report and ignores the ones that
carry another host_data: during the serialized staging rollout the endpoint
still answers from replicas of the previous release. A stale report is never
kept in the capture set, so it cannot make the collector refuse every later
attempt; the deadline (`deadline_seconds`, default 1200 s, the chain asks for
2700 s) still requires the full expected pod set.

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
older entries matching the root current or previous production identity, plus
every production entry derived after the current one (by
`derivation.derived_at`), and at least the two most recent of them.
Every kept derived entry also keeps the staging entry it was derived from: a
later change that keeps the image derives from that same measurement.
The root current record changes only at the promotion, after the roll, and a
promotion can be refused. Until it succeeds, production may run any entry
derived after the current one, so none of them ages out; the next promotion or
a withdrawal releases them. For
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

## Attested configuration of a signed release

A signed entry proves which InitData a replica booted with (its SNP report's
HOST_DATA is the first 32 bytes of the SHA-384 of the InitData TOML). The
gateway's configuration file is pinned one step further: the Kata agent policy
inside the InitData (`[data]."policy.rego"`, its single `policy_data := <JSON>`
block) pins the `litellm` container's environment, including
`KUBETEE_CONFIG_SHA256`, the SHA-256 of the exact `config.yaml` bytes. The
startup script, pinned as the container's argv by the same policy, refuses any
other file and starts LiteLLM with the verified copy.

`publish-gateway-config.yml` (workflow_dispatch, run name
`publish-gateway-config <request_id>`, dispatched by Fleet's
`litellm-config-publication.yml` once a tuple is signed) publishes, for each
signed `{image_ref, host_data}`:

```
/.well-known/tee-gateway-configs/<host_data>/initdata.toml   sha384(...)[:32] = host_data
/.well-known/tee-gateway-configs/<host_data>/config.yaml     sha256(...) = pinned KUBETEE_CONFIG_SHA256
/.well-known/tee-gateway-configs.json                        signed, append-only index
```

1. `recompute` (environment `fleet-kubetee-read`, no signing key) extracts the
   Fleet commit's `scripts/` and `litellm/<environment>` with `git archive`,
   reads the tuple with Fleet's `release-inputs.py`, applies the candidate pin
   with `update-measured-pin.py` for a production image release whose pin PR
   does not exist yet (as the derivation does), renders `config.yaml` with
   Fleet's `scripts/attested-config.py render` (helm and PyYAML at Fleet's CI
   pins) and checks the chain itself (`scripts/recompute-gateway-config.py`).
2. `sign` (environment `staging-release-signing`) requires a valid signature on
   the public and repository `tee-measurements.json`, an entry for the exact
   tuple, the chain again (`scripts/gateway_configs.py`) and byte-identical
   bytes for any document already on disk; then writes the documents, signs
   the next index revision with the existing signer, validates it against
   `tee-gateway-configs.schema.json`, verifies the local tree end to end,
   commits, deploys and reads the public copy back
   (`scripts/check-gateway-config.py`: exit 0 verified, 2 not published, 1
   anything else).

The index is a separate document, not new members of `release_measurements`
entries: the pinned verifier and the gm-miner reference cache reject unknown
entry keys, and `tee-measurements.json` prunes old entries while every
published configuration must stay resolvable. Documents are content-addressed
by host_data and never removed. The hardware report is the trust root; the
index signature is publisher provenance.

```bash
python3 scripts/check-gateway-config.py --environment production \
  --host-data <64-hex host_data> --image-ref <image_ref>
```
