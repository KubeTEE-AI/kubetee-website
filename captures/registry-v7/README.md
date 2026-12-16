# Registry revision 7 candidate: add the REAX-1.5 backend

> **Ready for Pierre's review and signature. Not signed; still a draft.** The
> REAX-1.5 record is built from a live, nonce-bound quote of the backend that
> runs, captured through the staging gateway on 2026-12-16T11:14:10Z.
> `public/.well-known/tee-measurements-registry.json` is unchanged here; the
> signed file is the signer's own last commit, as in #54 and #102. If the backend
> is redeployed with another image or InitData before the signature, capture
> again first (`tools/recapture_v7.sh`).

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

| Register | Value |
|---|---|
| MRTD | `382d7bb61e152a5cc6eb22922a4dc9d33025211e24ec199fe38d6233c39cd86bf633e3c4f6e62393cf7ce6da91069ca0` |
| RTMR0 | `d1954605ebe87863936274dd101dce1c8fa33a24b7cc55c4fc81e1ed79315be1b14d7df8dbe9ca165b98bd176e8644bb` |
| RTMR1 | `97fa8ac275f656b876de7c68709608bfe6ace60b58a3b8fb6e990c15bd8711ce8807ed86956f39b62afb9a9daee80227` |
| RTMR2 | `77903a48ffcc66809d3f01a9853186ac08bc0081d06e4d05a0e0307450188e08d9f21b9c77e6747df0a90e65d7e3bff9` |
| RTMR3 | `000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000` |
| MRCONFIGID | `89e4570912b769dfdb9a8e11109cdf5412bf31dd6ad57199097800965bd15883e1b5ef27f7c18bd59bfdbe102e54fa0d` |

MRTD and RTMR0-3 equal the REAX-1.4 record's (the same engine guest stack, one
GPU); only MRCONFIGID separates the two records. MRTD, RTMR1 and RTMR2 also equal
DeepSeek's; RTMR0 differs from it. Every gateway also checks MRCONFIGID per
backend host (`KUBETEE_BACKEND_ACCEPTED_MRCONFIGIDS`), so a REAX-1.5 quote from the
REAX-1.4 host, or the other way round, trips `mrconfigid-drift` (compat below).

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

## The capture (`source-captures/reax-1-5-20261216T111410Z`)

One `POST /v1/systemone` as `decisionmodels/reax-1.5-tee` through
`staging-llm.kubetee.ai` with a fresh `X-KubeTEE-Nonce`, 2026-12-16T11:14:10Z
(`tools/recapture_v7.sh`); no backend pod was contacted. HTTP 200, evidence
`fresh-nonce`, inline; the gateway reported the trip this revision removes:
breaker OPEN, `registry-no-match` (5 active records checked).

- quote sha256 `479cccc4c962272da2fe0923272441864c0febc6abdc55c7f031c0339c7c5772`
  (canonical, without the 307 zero bytes of padding:
  `201777c6c47d466903c1014bac8b7af6d23a7b86465d6d3c21a9e91eea0769ae`)
- `tools/verify_tdx_capture.py` against Intel's collateral (`collateral/`):
  **34 PASS, 3 INFO, 0 FAIL**; TDX TCB, QE and TDX module `UpToDate`; TD
  attributes without DEBUG; PCK platform instance `c726a6af…2d33` (tx-b200-16)
- `report_data` bound to the nonce; GPU evidence: 1 GPU (BLACKWELL), nonce echoed
- MRCONFIGID in the quote = `digests.json` = SHA-384 of `reax-1-5-dallas.initdata.toml`
  = the serving manifest's `cc_init_data` annotation; the InitData names the
  serving manifest's image

## Test results

| Suite | Result |
|---|---|
| `make_v7_entries.py` | writes the 10 entries byte for byte (9 of revision 6 unchanged) |
| `mutations_v7.py` | 59/59: 58 altered inputs each refused, nothing written (`results/mutation-tests.txt`) |
| `reverify_v7.py` | PASS with the committed collateral and with collateral fetched again from Intel |
| TEST-signed build | chain and signature self-checks VERIFIED; version 7, 10 records (`test-signed/`) |
| Gateway matrix, `kubetee-prod` `860a8f3` (kubetee.30, staging; production's kubetee.29 has the same `kubetee_attestation.py`), fleet maps at `46efe61a4` (`results/compat-v7.*`) | v6-live: REAX-1.5 `registry-no-match` on every map (what both gateways show today); every kept backend matches its own record. v7-TEST: REAX-1.5 matches its record with 0 trips on the staging map, and on production once its map lists the host; every kept backend still matches its own record; crossed hosts and InitData trip `mrconfigid-drift` |
| Rust verifier `main` `b4ee830` (`results/rust-verifier-v7.txt`) | 19/19: 7 real quotes match their records; 12 crossed or old quotes match none, except the two REAX crossings, which match the other REAX record because only MRCONFIGID differs (expected; the host gate refuses them). Signature verifies with the TEST key only; history [v6, candidate] links at floors none, 2, 6; floors 7 and 8 reject the served v6 |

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
- `make_rust_cases.py`: a crossed case expects the other record's match when the
  two records' launch registers (MRTD, RTMR0-3) are equal, else no match.
- `make_rust_cases.py`, `run_compat_v7.sh`: the DeepSeek capture of revision 6
  is a kept record's evidence; the cross cases pair REAX-1.5 with REAX-1.4's
  host and InitData, and the other way round.
- `sign_v7.sh`: previous version 6 (`abc34e65…`), 10 records, 6 active.

## Steps

1. **Done 2026-12-16 13:05 EET (orchestrator):** the staging row `decisionmodels/reax-1.5-tee` (`eu_jev/reax14`,
   `api_base https://reax-1-5.na-us-dallas-132.inference.kubetee.ai:443`). The
   staging gateway accepts this backend's MRCONFIGID
   (pamanseau/fleet-kubetee#279). No KBS or cluster step was needed.
2. **Done 2026-12-16T11:14:10Z. Capture** (one request with a fresh `X-KubeTEE-Nonce`; no backend pod is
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
3. **Done.** `tools/rebuild_candidate_v7.sh <nim>`: the TEST-signed candidate (throwaway
   key), the mutation suite, re-verification and the Rust case list. Then
   `tools/run_compat_v7.sh` and the Rust verifier test (as in revision 6); the
   figures are above.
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
