# Registry revision 6: DeepSeek-V4.1-Flash-1214 added

> **Ready for Pierre's review and signature.** The DeepSeek record below is the record
> of the backend that runs now: captured on 2026-12-15T06:38:45Z from the pod that
> has served since 05:18Z, with the image and InitData (MRCONFIGID `27ce8887…44ad`)
> that the internal repository and the production gateway name. The image change
> announced on 2026-12-15 was dropped, and an earlier "do not sign" notice on this PR
> with it. If the backend is redeployed with another image or InitData before the
> signature, capture again first
> ([Re-capturing after a redeployment](#re-capturing-after-a-redeployment)).

> **Draft, not signed with the production key.** `test-signed/` holds a candidate
> signed with a throwaway local TEST key (`test-signed/TEST-KEY.pub.x`); it carries a
> signed `test_only` marker and must never be served. **Merging this PR to `main` IS
> the publication**: `deploy.yml` deploys `main` to https://kubetee.ai on every push.
> `public/.well-known/tee-measurements-registry.json` is unchanged in this draft, as in
> revision 5's PR (#54), where the signed file was the signer's own last commit.

## What changes

Version 6, chained to the published version 5 (`transition_hash 5cebce18…fdf2`).
`entries/` holds the full record set; all nine files are written by
`tools/make_v6_entries.py`. Eight of them are revision 5's records, byte for byte.

| Record | Change | MRCONFIGID |
|---|---|---|
| `deepseek-v4.1-flash-1214-mtls-evidence-freshgpu-3117f580-20261127-initdata-27ce8887` | added, `deepseek/deepseek-v4.1-flash-1214` | `27ce8887…44ad` |
| `kimi-k3.1-pro-mtls-evidence-freshgpu-3117f580-20261127-initdata-ed5d68f2` | unchanged, active | `ed5d68f2…5399` |
| `reax-1.4-reax14-e032d409053a-r48508093542-1-initdata-9d3de4f4` | unchanged, active | `9d3de4f4…965b` |
| `minimax-h3-image-vllm-omni-v0.34.0-kubetee-14d4fb9b76a5-202612100740-initdata-0ea758e8` | unchanged, active | `0ea758e8…f972` |
| `minimax-h3-vllm-omni-v0.34.0-kubetee-14d4fb9b76a5-202612100740-initdata-46cd3059` | unchanged, active | `46cd3059…816a` |
| the four retired records (old Kimi, three MiMo) | unchanged, retired | |

After the change: 5 active records (DeepSeek-V4.1-Flash-1214, Kimi K3.1 Pro, REAX-1.4,
H3-Image, H3 video), 4 retired. The policy block is revision 5's. The builder runs
without `--prune`, as for revisions 4 and 5.

The added record, all six registers:

| Register | Value |
|---|---|
| MRTD | `382d7bb61e152a5cc6eb22922a4dc9d33025211e24ec199fe38d6233c39cd86bf633e3c4f6e62393cf7ce6da91069ca0` |
| RTMR0 | `f80ad995e64bd161cdab34190426f63c31fe2ccc52f1cea6cb5c4dfdf654799ec9f526eb7e46a3c4bdfa640e0c06ffb4` |
| RTMR1 | `97fa8ac275f656b876de7c68709608bfe6ace60b58a3b8fb6e990c15bd8711ce8807ed86956f39b62afb9a9daee80227` |
| RTMR2 | `77903a48ffcc66809d3f01a9853186ac08bc0081d06e4d05a0e0307450188e08d9f21b9c77e6747df0a90e65d7e3bff9` |
| RTMR3 | `000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000` |
| MRCONFIGID | `27ce8887fb45efd799550d46c0b4aa52df859b00f90db7786fd3c3feced1baf7308ddc11e5a84825e6341f22941444ad` |

`model` is `deepseek/deepseek-v4.1-flash-1214`, without `-tee`, and that is the right
spelling:

- The gateway's breaker does not compare `model` with anything. `_match_registry_record`
  (kubetee.28) compares the registers a record declares and nothing else; it reads
  `model` only as a label for a record that has no `id`. The verifier library does not
  read the field.
- The live Kimi K3.1 Pro record of revision 5 is `moonshotai/kimi-k3.1-pro` for the
  gateway model `moonshotai/kimi-k3.1-pro-tee`, and the three other active records
  follow the same rule: the gateway's model name without its `-tee` suffix.
- In this repository the field names a family: the builder groups records by
  (`model`, `role`, `tee`) and the reference-value publisher names a class
  `{model}#{id}`. A `-tee` spelling would name this one family differently from all
  the others.

The gateway name is in `provenance.gateway_model`
(`deepseek/deepseek-v4.1-flash-1214-tee`). The record also names the checkpoint the
backend loads, `provenance.checkpoint` (`deepseek-ai/DeepSeek-V4.1-Flash-1214`), a
field the earlier records do not have.
`role` and `initdata.role` are the envelope's `subject` and `role`; `subject` is the
keyset subject the backend serves.

The backend runs the image of the Kimi K3.1 Pro record
(`ghcr.io/kubetee-ai/sglang:mtls-evidence-freshgpu-initdata-3117f580-20261127@sha256:d0fe5c42…dd0f`),
so MRTD, RTMR1 and RTMR2 equal Kimi's. RTMR0 differs (another VM size: 4 GPUs) and
MRCONFIGID differs (another InitData), so no quote matches both records.

## How the added record is derived (observed, not derived)

Every register of the added record is read from a live, nonce-bound quote of the
backend. `tools/make_v6_entries.py` writes nothing unless all of these hold:

- the capture verified (verdict PASS; TDX TCB, QE and TDX module status `UpToDate`),
  its quote digest, canonical digest, registers and the exact trailing zero padding
  (307 bytes) recompute from the raw quote, it is `kubetee.tdx-evidence/1` TDX
  evidence from a fresh-nonce mint, and the verified statement carries the
  request's nonce;
- MRCONFIGID in the quote = the value in `digests.json` = SHA-384 of the backend's
  InitData = SHA-384 of the InitData inside the serving manifest's `cc_init_data`
  annotation, and `digests.json` lists that serving manifest for the policy;
- the serving manifest names exactly one image, pinned as `name:tag@sha256:digest`,
  and the InitData names that same image, so `image_ref` is bound to the MRCONFIGID
  the quote carries; the runtime class of the capture, of the manifest and of the
  serving manifest is `kata-qemu-nvidia-gpu-tdx-runtime-rs`;
- the GPU evidence in the capture echoes the request's nonce and counts 4 GPUs, the
  number the serving manifest requests and sets for the evidence route; the serving
  manifest loads the record's checkpoint;
- the manifest's `keep` list names exactly the four active revision 5 records, and
  for each one MRCONFIGID is still the SHA-384 of its InitData (= `digests.json`),
  every serving manifest of that backend still names exactly the record's image, and
  the InitData names that image;
- after the change no two active records declare the same registers, every active
  MRCONFIGID is the SHA-384 of an InitData the manifest names, and the result is
  revision 5's records, each unchanged, plus the added one.

`manifest.json` names no digest, image or record id for the added record: the
expected MRCONFIGID is read from `digests.json`, the image from the serving manifest,
and the id is `<id_prefix>-<image tag without "initdata-">-initdata-<first 8 hex of
MRCONFIGID>`. What the reviewer and the signer pin is the committed `entries/` file:
`tools/sign_v6.sh` regenerates it and stops on any difference.

The InitData files come from KubeTEE's internal repository (`nim/agent-policy/out`
at `f06910f`); only their digests are published. The image, runtime class, node,
GPU count and `cc_init_data` digest were also read back from the running pod
(created 2026-12-15T04:32:40Z, Ready since 05:18:39Z, no restart) before the capture,
and match.

## The capture (`source-captures/`)

Taken through the staging gateway, with a normal chat request and a fresh
`X-KubeTEE-Nonce` (`tools/recapture_v6.sh`, which runs `tools/capture_v6.py`,
revision 5's tool); no backend pod was contacted. The staging and the production
gateway reach this backend at the same endpoint
(`dsv41-flash.na-us-dallas-132.inference.kubetee.ai`). The directory holds the decoded evidence envelope, the verification and
`capture.json` (nonce, gateway, path, model, time); response headers are not kept.
`tools/verify_tdx_capture.py` (kubetee-website#42's verifier, unchanged) against
Intel's collateral (`collateral/`, fetched 2026-12-15T06:38Z) gives **34 PASS,
3 INFO, 0 FAIL**, including the Intel PCK chain to the pinned Intel SGX Root CA,
CRLs, QE identity, TCB info, quote signature, `report_data` binding to the nonce,
keyset digest, CCEL replay of RTMR0-3 and MRCONFIGID = SHA-384(InitData).

| Capture | Gateway, path | Quote sha256 | MRCONFIGID | RTMR0 | TCB / QE / module |
|---|---|---|---|---|---|
| `deepseek-v4-1-flash-1214-20261215T063845Z` (tx-b200-16) | `staging-llm.kubetee.ai` `/v1/chat/completions` | `1807d195949b42463fb511e7cd3754d409a3e515f5f41f1c692b9311d69b32a9` | `27ce8887` | `f80ad995` | UpToDate ×3 |

Canonical quote sha256 (without the padding)
`f7910c1a17d55a0919e4e5786f4a0f37bf405a316f15d3563655147f7573a5b8`; TD attributes
without DEBUG; FMSPC `00a06d080000`; GPU evidence: 4 GPUs, nonce echoed. The platform
instance ID in the quote's PCK certificate is the one of revision 5's three captures
from tx-b200-16.

- This capture replaces two of 2026-12-14 (22:11:00Z, quote `1962c549…f3ad`, and
  22:30:12Z, quote `064f4fc2…cc3f`), taken from the previous pod of the same
  deployment. The pod was created again on 2026-12-15; the new VM has a new key set
  (keyset digest `25e6922a…09b9`, before `8b88bf3c…545b`) and the same six registers.
- The gateway served the request and reported the breaker trip that this revision
  removes: `registry-no-match` (4 active records checked). The model
  (`deepseek/deepseek-v4.1-flash-1214-tee`) is routed on the staging and on the
  production gateway.

`results/reverify-offline.txt` re-runs the verifier on the capture with the committed
collateral; `results/reverify-fresh-collateral.txt` with collateral fetched again
from Intel. Both: OK, same digests, registers, PIID and statuses.

## Gateway (KubeTEE-AI/litellm `kubetee-prod`)

`results/compat-v6.txt` runs the gateway's own functions (`tools/compat_v6.py`, the
cell of revision 5's `compat_v5.py`; `tools/run_compat_v6.sh` is the exact
invocation) for kubetee.28 (`ec2e7da487d`), the gateway both environments run, with
the published v5 and this candidate, floor 2, and three per-backend MRCONFIGID maps
(`KUBETEE_BACKEND_ACCEPTED_MRCONFIGIDS`): the production value and the staging value
in the fleet repository at the time of the run (`ab6259e`; both list the DeepSeek
backend with `27ce8887`, staging with a second digest that has no record), and no
map. (The result file has a fourth cell, the production map plus the DeepSeek
backend: it now equals the production map.)
The column `records matched one at a time` gives each record alone to
`_match_registry_record`: a quote that matches does so with exactly one record. Rows
with a replaced MRCONFIGID change the quote bytes in memory (its signature then
fails, which these functions do not check): they test the two gates only.

| Gateway, registry, map | DeepSeek-V4.1-Flash-1214 | Kimi lu-b300-39 and lu-b300-40, REAX-1.4, H3-Image, H3 video | Quotes with another backend's or an old InitData |
|---|---|---|---|
| kubetee.28, v5, production map | `registry-no-match` (what production shows today) | 0 trips | refused |
| kubetee.28, v5, staging map | `registry-no-match` (what staging shows today) | 0 trips | refused |
| **kubetee.28, this revision, production map** | **0 trips** (matches its record and no other) | **0 trips** (each matches its own record and no other) | **refused by both gates** |
| **kubetee.28, this revision, staging map** | **0 trips** | **0 trips** | **refused by both gates** |
| kubetee.28, this revision, no map | `mrconfigid-drift` (record matches) | `mrconfigid-drift` (record matches) | refused |

As in revisions 4 and 5, the registry match and the per-backend MRCONFIGID map are two
independent gates: both gateways' maps list the DeepSeek backend's digest, so the
backend shows no trip once this revision is live. The DeepSeek quote presented from a Kimi endpoint
matches the DeepSeek record (the registry is not per endpoint) and is refused by the
map gate.

## Verifier (KubeTEE-AI/kubetee-attestation-verifier `main` `36e360a`)

`results/rust-verifier-v6.txt` (`tools/registry_v6.rs` with `tools/rust-cases-v6.json`,
run as a test of the library):

- the candidate's signature verifies with the TEST key and not with the production
  key; history [v5, candidate] links at floors none, 2 and 5, and floors 6 and 7
  reject the served v5;
- the six real quotes match their records (the DeepSeek quote the new record, both
  Kimi quotes the Kimi record), all `Unpinned` (records without `machine_identity`,
  as in revisions 4 and 5);
- DeepSeek registers with Kimi's, REAX's, a canary's or the retired `0484a58e`
  InitData digest, Kimi, REAX, H3-Image and H3 video registers with DeepSeek's
  InitData digest, and the 2026-12-08 Kimi and MiMo quotes match no record.

## Generator checks

`results/mutation-tests.txt` (`tools/mutations_v6.py`): the baseline regenerates all
nine entries byte for byte; 56 altered inputs (a redeployment described consistently
by the internal repository while the capture is the old one, InitData text or file,
`digests.json` digest, case, entry or manifest list, the manifest's policy, serving
manifest, GPU count and runtime class, the serving manifest's image (another digest
than the InitData names, a second image, no digest), `cc_init_data` annotation,
runtime class, GPU request, evidence GPU count and checkpoint, the GPU evidence count
and nonce, another backend's capture, no capture, a record added twice, a duplicate
record, the `keep` list short, long, repeated or pointing at another InitData, a kept
record's InitData, image or published MRCONFIGID, quote bytes in MRTD, RTMR0-3 or MRCONFIGID, the padding, verdict
and TCB statuses, TEE type, nonce, epoch-cache evidence, the previous revision) are
each refused with nothing written.

The repository's own test suite (`python -m pytest`) passes on this branch
(595 passed, 2 skipped, in CI's layout).

## Re-capturing after a redeployment

Needed only if the backend is redeployed with another image or InitData before the
signature. Nothing in `tools/` or in `manifest.json` is edited by hand: the expected
MRCONFIGID, the image and the record id are read from the internal repository's `nim/`.

Before: the internal repository's `nim/` is at the commit the backend runs
(`agent-policy/out/digests.json`, the InitData and the serving manifest), and the
gateway used for the capture routes the model. From `captures/registry-v6`, with the
gateway key loaded in a subshell:

```bash
tools/recapture_v6.sh <nim>
```
```bash
tools/rebuild_candidate_v6.sh <nim>
```
```bash
tools/run_compat_v6.sh <python-with-pydantic> <gateway-overlay> <production-map.json> <staging-map.json> > results/compat-v6.txt
```

1. `recapture_v6.sh` prints what `nim/` says the backend runs, sends one request with a
   fresh nonce (default: the staging gateway and `LITELLM_STAGING_API_KEY`; another
   gateway and key variable are the second and third arguments), verifies the evidence
   against Intel's current collateral and stops, changing nothing, unless the quote's
   MRCONFIGID is the one `digests.json` names. It then replaces the capture, the
   collateral and the manifest's capture entry, and rewrites `entries/`: with a new
   InitData the old DeepSeek entry file is removed and the new one, with its new id,
   is written.
2. `rebuild_candidate_v6.sh` rebuilds the TEST-signed candidate with a new throwaway
   key, and re-runs the mutation suite, both re-verifications and the Rust case list.
3. `run_compat_v6.sh` needs the gateway overlay source and both MRCONFIGID maps, which
   must list the backend's digest, or the DeepSeek row shows `mrconfigid-drift`. Then
   the Rust test (Reproduce, below).
4. Update this README's figures (registers, quote digests, counts, the gateway
   version if it changed) and the PR description.

If the kernel, the firmware or the VM size changed too, MRTD or RTMR0-2 differ; that
needs no other step, since all six registers are read from the quote. The script was
run end to end twice: on 2026-12-14 against the same pod, and on 2026-12-15 after the
pod was created again (same image and InitData: same registers, new key set, new
quote). A run against a changed MRCONFIGID has not happened; the refusal when `nim/`
names another digest than the quote carries is in the mutation suite.

`manifest.json` has a `never_sign` list (MRCONFIGID and reason), empty now:
`sign_v6.sh` refuses, before any other check, while an active record carries a digest
on it. It held `27ce8887…` while the image change was planned.

## Signing and publishing (Pierre, offline)

Merge nothing on kubetee-website while a release chain is publishing.

1. Review this PR at its head commit.
2. In a clean checkout of the PR branch at that commit, with the signing key file of
   `kubetee-measurements-2026-11-25` and the internal repository's `nim/` at the
   commit the backends run:
   ```bash
   KUBETEE_REGISTRY_VERIFY_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc \
     captures/registry-v6/tools/sign_v6.sh <head-commit> <path-to-signing-key.pem> <path-to>/nim
   ```
   The script stops on any failed check before the key is read: a record on the
   manifest's never-sign list; wrong commit or unclean tree; a live registry that is not v5 `5cebce18` or differs from `public/`;
   `entries/` that does not regenerate byte for byte (any InitData, `digests.json`,
   image or serving manifest that differs stops it here, for the added backend and
   for the four kept ones); a capture that does not re-verify against the committed
   collateral or against Intel's current collateral; then, after signing, a missing
   signature or chain self-check, signed records that differ from the TEST
   candidate, or a revision 5 record that changed.
3. It writes the signed document to `public/.well-known/tee-measurements-registry.json`
   and stops: nothing is committed or published. Commit that one file to this PR and
   push:
   ```bash
   git add public/.well-known/tee-measurements-registry.json
   ```
   ```bash
   git commit -m "feat(registry): signed revision 6"
   ```
   ```bash
   git push origin attestation/registry-v6
   ```
4. Mark the PR ready and merge it. **The merge is the publication**: `deploy.yml`
   deploys `main` to https://kubetee.ai. Then compare the live file with the signed
   one; both digests must be equal:
   ```bash
   python3 -c 'import hashlib, urllib.request; print(hashlib.sha256(urllib.request.urlopen("https://kubetee.ai/.well-known/tee-measurements-registry.json").read()).hexdigest())'
   ```
   ```bash
   shasum -a 256 public/.well-known/tee-measurements-registry.json
   ```
   The gateways fetch the registry again when their cached copy expires; the DeepSeek
   backend's `registry-no-match` trip then goes away without a gateway change.

Do not raise `KUBETEE_REGISTRY_MIN_REVISION` in the same step.

## Reproduce

From `captures/registry-v6`, with `<nim>` the internal repository's `nim/`:

```bash
python3 -I tools/make_v6_entries.py manifest.json ../../public/.well-known/tee-measurements-registry.json <nim> --print-expected
python3 -I tools/make_v6_entries.py manifest.json ../../public/.well-known/tee-measurements-registry.json <nim> <out-dir>
python3 -I tools/mutations_v6.py <nim>
python3 -I tools/reverify_v6.py manifest.json <nim> collateral --offline
KUBETEE_REGISTRY_VERIFY_X=$(cat test-signed/TEST-KEY.pub.x) python3 -I tools/build_test_signed.py ../../entries ../../public/.well-known/tee-measurements-registry.json <test-key.pem> <out.json>
tools/run_compat_v6.sh <python-with-pydantic> <kubetee.28-overlay> <production-map.json> <staging-map.json>
python3 -I tools/make_rust_cases.py manifest.json test-signed/tee-measurements-registry.v6.TEST-SIGNED.json ../../public/.well-known/tee-measurements-registry.json > tools/rust-cases-v6.json
# Rust: copy tools/registry_v6.rs to the verifier's tests/, then
V6_BASE=$PWD V6_CASES=$PWD/tools/rust-cases-v6.json V6_REGISTRY=... V5_REGISTRY=... V6_PUBKEY=... V5_PUBKEY=... cargo test --test registry_v6 -- --nocapture
```

A rebuilt TEST candidate differs from `test-signed/` in `issued_at` and the signature
(the TEST key is not kept); its records are the same.
