# Registry revision 7 candidate: add the REAX-1.5 backend

> **Draft. No capture yet, nothing signed, nothing published.** The added
> record is built only from a live, nonce-bound quote of the backend that runs.
> That quote is taken through the staging gateway, which can route the model
> only once its staging row exists (step 1 below). Until then `entries/` and
> `public/` are unchanged, and `tools/make_v7_entries.py` refuses with
> `no capture`.

Method, layout and checks are revision 6's (`captures/registry-v6`, #102). This
directory holds the same tools, ported to revision 7: revision 6 is the previous
document, revision 5's and revision 6's captures are the kept records' evidence.

## What changes

Version 7, chained to the published version 6 (`transition_hash
abc34e6541a3a594e45df0a94752266cf1a0fc9cfb7387163d311f2dc9810b81`). One added
record. The nine records of revision 6 (5 active, 4 retired) stay byte for byte
unchanged, and so does the policy block. After the change: 6 active, 4 retired.

Added record (expected id, from `--print-expected` against the internal
repository's `nim/` at `master` `98bd26c85`):
`reax-1.5-reax15-1d32244f3d7e-r49347764497-1-initdata-89e45709`

- `model` `decisionmodels/reax-1.5` (the gateway name without `-tee`, as for
  every other record), `provenance.gateway_model` `decisionmodels/reax-1.5-tee`,
  `provenance.checkpoint` `decisionmodels/REAX-1.5`
- image `ghcr.io/kubetee-ai/reax-engine:reax15-1d32244f3d7e-r49347764497-1@sha256:c01576438fa25e237aa6e51440477d7bf4214a5be0b90a375c4947010a2a1a7c`,
  runtime class `kata-qemu-nvidia-gpu-tdx-runtime-rs`, node `tx-b200-16`, 1 GPU
- MRCONFIGID `89e4570912b769dfdb9a8e11109cdf5412bf31dd6ad57199097800965bd15883e1b5ef27f7c18bd59bfdbe102e54fa0d`
  (the internal repository's `digests.json`, policy `reax-1-5-dallas`)
- MRTD and RTMR0-3: from the capture. Not predicted: RTMR0 differs between
  backends of one image (revision 6: DeepSeek and Kimi), so no earlier record's
  values are reused.

The REAX-1.4 record (`…-initdata-9d3de4f4`) stays active: REAX-1.4 still serves.

## Why the gateway needs this record

`_match_registry_record` (`KubeTEE-AI/litellm` `kubetee-prod` `860a8f3`)
compares every register a record declares, MRCONFIGID included. Every active
record of revision 6 declares its own MRCONFIGID, so a REAX-1.5 quote matches
none of them: the gateway reports `registry-no-match` and opens the backend's
breaker. The breaker labels responses (`X-KubeTEE-Breaker-State: OPEN`); it
blocks the row only with `KUBETEE_BREAKER_ENFORCE=1`, which neither gateway
sets. Requests are therefore served, with the trip reported, which is what makes
the capture below possible before this revision is live.

## Differences from revision 6's tools

- `make_v7_entries.py`: an added item may set `checkpoint_loader`
  `snapshot_download` and `checkpoint_revision`. The serving manifest must then
  download exactly that checkpoint at that revision
  (`snapshot_download("decisionmodels/REAX-1.5", revision="300387ea…")`)
  instead of passing `--model-path=`. The GPU evidence count is compared as
  text: the REAX engine reports `"1"`.
- `mutations_v7.py`: the checkpoint cases follow the loader; new cases feed the
  added record the REAX-1.4 and the DeepSeek capture, and change the checkpoint
  revision.
- `make_rust_cases.py`, `run_compat_v7.sh`: the DeepSeek capture of revision 6
  is a kept record's evidence; the cross cases pair REAX-1.5 with REAX-1.4's
  host and InitData, and the other way round.
- `sign_v7.sh`: previous version 6 (`abc34e65…`), 10 records, 6 active.

## Steps

1. **Orchestrator (needs Pierre's yes; a LiteLLM admin-API write):** create the
   staging row `decisionmodels/reax-1.5-tee` (`eu_jev/reax14`,
   `api_base https://reax-1-5.na-us-dallas-132.inference.kubetee.ai:443`). The
   staging gateway already accepts this backend's MRCONFIGID
   (pamanseau/fleet-kubetee#279). No KBS or cluster step is needed.
2. **Capture** (one request with a fresh `X-KubeTEE-Nonce`; no backend pod is
   contacted; one fresh mint a minute). From `captures/registry-v7`, with `<nim>`
   the internal repository's `nim/` at the commit the backend runs:
   ```bash
   ( set -a; . <root>/.env; set +a; tools/recapture_v7.sh <nim> )
   ```
   It sends `POST /v1/systemone` (one two-option question) as
   `decisionmodels/reax-1.5-tee` to `https://staging-llm.kubetee.ai`, verifies
   the quote against Intel's collateral and the InitData, requires the quote's
   MRCONFIGID to be `digests.json`'s, and writes `source-captures/`,
   `collateral/`, the manifest's capture entry and `../../entries/`.
3. `tools/rebuild_candidate_v7.sh <nim>`: the TEST-signed candidate (throwaway
   key), the mutation suite, re-verification and the Rust case list. Then
   `tools/run_compat_v7.sh` and the Rust verifier test (as in revision 6), and
   fill in the figures here.
4. **Pierre signs** (offline; below). Committing the signed file to this PR and
   merging it IS the publication.

## How Pierre signs and publishes (offline)

Merge nothing on kubetee-website while a release chain is publishing.

1. Review this PR at its head commit, after steps 2 and 3 are committed.
2. In a clean checkout of `attestation/registry-v7` at that commit, with the
   signing key file of `kubetee-measurements-2026-11-25` and the internal
   repository's `nim/` at the commit the backends run:
   ```bash
   KUBETEE_REGISTRY_VERIFY_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc \
     captures/registry-v7/tools/sign_v7.sh <head-commit> <path-to-signing-key.pem> <path-to>/nim
   ```
   Every check runs before the key is read: the live registry is still
   revision 6 and equals `public/`, `entries/` regenerates byte for byte, the
   capture re-verifies (committed and fresh collateral), and the signed records
   equal the reviewed TEST-signed ones. Any failure stops the run.
3. It writes `public/.well-known/tee-measurements-registry.json` (signed
   revision 7) and stops. Commit that one file to this PR, push, and merge.
   Do not raise `KUBETEE_REGISTRY_MIN_REVISION` in the same step.

After publication, the gateways fetch the new revision within their cache TTL
(300 s); the REAX-1.5 breaker closes on its next fresh evidence.
