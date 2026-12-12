# Registry revision 6: the REAX-1.4 B200-kernels test backend (test only)

> **Draft. Not capturable, not signable yet.** The backend this revision adds has
> not booted. `manifest.json` names it with `"captures": []`, so
> `tools/make_v6_entries.py` refuses it ("no capture") and nothing is signed. No
> `entries/` change and no `public/` change are in this branch. **Merging this PR to
> `main` IS the publication** once the signed file is committed: `deploy.yml` deploys
> `main` to https://kubetee.ai on every push.

## What changes

Version 6, chained to the published version 5 (`transition_hash 5cebce18…fdf2`).

| Record | Change | MRCONFIGID |
|---|---|---|
| `reax-1.4-b200k-test-reax14-49f40d181c52-r48955821298-1-initdata-171641e1` | **added**, TEST ONLY: `decisionmodels/reax-1.4` with karpo-decision's B200 attention kernels, gateway row `decisionmodels/reax-1.4-b200k-test-tee` on **staging only** (tx-b200-16) | `171641e1…5a9200` |
| Kimi K3.1 Pro `ed5d68f2`, REAX-1.4 `9d3de4f4`, MiniMax H3-Image `0ea758e8`, MiniMax H3 `46cd3059` | kept unchanged (`keep`) | unchanged |
| the four retired records of revision 5 | unchanged | unchanged |

After the change: 5 active records, 4 retired. The test record is retired in the
revision after the A/B measurement (the pod's teardown), with `status: "retired"`
and a reason, as revision 5 retired MiMo.

The registry is one public document read by both gateways. The record is public,
but only the staging gateway accepts this backend: production's
`KUBETEE_BACKEND_ACCEPTED_MRCONFIGIDS` does not list its host and there is no
production row.

Sources (KubeTEE's internal repository, pamanseau/kubetee-ai#114): the InitData is
`nim/agent-policy/out/reax-1-4-b200k-test-dallas.initdata.toml` (only its digest is
published); the serving manifest `nim/reax-1-4-b200kernels-test-dallas-cc.yaml` pins
`ghcr.io/kubetee-ai/reax-engine:reax14-49f40d181c52-r48955821298-1@sha256:4f1b7f66…d838`
(KubeTEE-AI/reax-engine#3, workflow run 48955821298).

## Why a live capture is needed

The revision 5 rule stands: every register of an added record is **observed** in a
live, nonce-bound quote of that backend, never derived. The test pod has the live
REAX pod's VM shape on the same node (16 vCPU + 0.5, 192Gi, one B200), so its MRTD
and RTMR0-3 are expected to equal the live REAX record's (MRTD `382d7bb6`, RTMR0
`d1954605`, RTMR1 `97fa8ac2`, RTMR2 `77903a48`, RTMR3 zero). That is an expectation,
not a record: the generator takes the registers from the quote only.

## What changed in the tools (from `captures/registry-v5/tools`)

- `make_v6_entries.py`: revision 5's generator plus one list, `keep`. A kept record
  must be active in revision 5, its MRCONFIGID must be the SHA-384 of the InitData
  its policy generates today, and each serving manifest it names must pin exactly
  its image. It needs no capture. Without `keep`, revision 5's check "every active
  MRCONFIGID is an InitData this manifest names" would force fresh captures of all
  four live backends.
- `reverify_v6.py`: reads `observe` as optional.
- `sign_v6.sh`: live registry must be v5 `5cebce18`; the signed document must be
  version 6 with 9 records (5 active, 4 retired).
- `capture_v6.py`, `export_capture.py`, `verify_tdx_capture.py`,
  `build_test_signed.py`: unchanged apart from names and paths.

Dry run on the draft (internal repository `nim/` at pamanseau/kubetee-ai#114):
the four `keep` entries pass; the only refusal is `add …: no capture`.

Not ported: `mutations_v5.py`, `compat_v5.py`/`run_compat_v5.sh` and the Rust
verifier case file. Port them before signing if the reviewer wants the same
evidence set as revision 5.

## Steps once the pod is up

In order. The orchestrator does 1 to 5; Pierre does 6 and 7.

1. **Capture**, through the staging gateway only, with a normal client request and a
   fresh `X-KubeTEE-Nonce` (the route revision 5 used: it returned the REAX quote
   with status 200 before the backend was in the map or the registry). No backend
   pod is contacted. The key is read from the named environment variable, in a
   subshell, never printed:
   ```bash
   cd captures/registry-v6
   python3 -I tools/capture_v6.py https://staging-llm.kubetee.ai <ENV_NAME_OF_STAGING_KEY> \
     <raw-out-dir> spec-reax-b200k-test.json --max-attempts 3
   ```
2. **Verify** the raw capture against Intel's collateral (an empty `collateral/`
   fetches it and keeps it), with the InitData from the internal repository:
   ```bash
   python3 -I tools/verify_tdx_capture.py <raw-out-dir>/reax-1-4-b200k-test-<stamp>/envelope.json \
     <nonce from capture-log.jsonl> collateral \
     <raw-out-dir>/reax-1-4-b200k-test-<stamp>/verification.json \
     --initdata-toml <nim>/agent-policy/out/reax-1-4-b200k-test-dallas.initdata.toml \
     --accept-zero-padding 307
   ```
   Require verdict PASS, TCB / QE / TDX module UpToDate, MRCONFIGID `171641e1…`.
3. **Export** the public subset and name it in the manifest:
   ```bash
   python3 -I tools/export_capture.py <raw-out-dir>/reax-1-4-b200k-test-<stamp> \
     decisionmodels/reax-1.4-b200k-test-tee source-captures/reax-1-4-b200k-test-<stamp>
   ```
   Then set the add entry's `captures` to
   `[{"dir": "source-captures/reax-1-4-b200k-test-<stamp>", "node": "tx-b200-16", "accept_zero_padding": 307}]`.
4. **Generate** `entries/` and re-verify:
   ```bash
   python3 -I tools/make_v6_entries.py manifest.json ../../public/.well-known/tee-measurements-registry.json <nim> ../../entries
   python3 -I tools/reverify_v6.py manifest.json <nim> collateral --offline
   ```
5. **TEST-sign** the candidate (throwaway key, kept out of the repository), commit
   `test-signed/`, `entries/`, `collateral/`, `source-captures/` and `manifest.json`,
   and push:
   ```bash
   KUBETEE_REGISTRY_VERIFY_X=<test public x> python3 -I tools/build_test_signed.py \
     ../../entries ../../public/.well-known/tee-measurements-registry.json <test-key.pem> \
     test-signed/tee-measurements-registry.v6.TEST-SIGNED.json
   ```
6. **Sign (Pierre, offline)**, in a clean checkout at the reviewed head, with the
   `kubetee-measurements-2026-11-25` key and the internal repository's `nim/` at the
   commit the backends run:
   ```bash
   KUBETEE_REGISTRY_VERIFY_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc \
     captures/registry-v6/tools/sign_v6.sh <head-commit> <path-to-signing-key.pem> <path-to>/nim
   ```
   It stops before reading the key on any failed check, and after signing requires
   both self-checks and records equal to the TEST candidate.
7. Commit `public/.well-known/tee-measurements-registry.json` to the PR and push.
   **Merging publishes it.** Merge nothing on kubetee-website while a release chain
   is publishing. Do not raise `KUBETEE_REGISTRY_MIN_REVISION` in the same step.

After publication, one staging `/v1/systemone` call to the test row should show no
`X-KubeTEE-Breaker-State`, `X-KubeTEE-Backend-Mrconfigid: 171641e1…` and
`X-KubeTEE-Backend-Mrconfigid-Accepted: per-backend; 1 of 1` (with fleet-kubetee's
staging map change live).
