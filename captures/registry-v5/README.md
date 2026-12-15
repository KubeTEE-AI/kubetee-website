# Registry revision 5: REAX-1.4, H3-Image and H3 video added, MiMo retired

> **Draft, not signed with the production key.** `test-signed/` holds a candidate
> signed with a throwaway local TEST key (`test-signed/TEST-KEY.pub.x`); it carries a
> signed `test_only` marker and must never be served. **Merging this PR to `main` IS
> the publication**: `deploy.yml` deploys `main` to https://kubetee.ai on every push.
> `public/.well-known/tee-measurements-registry.json` is unchanged in this draft, as in
> revision 4's PR (#50), where the signed file was the signer's own last commit.

## What changes

Version 5, chained to the published version 4 (`transition_hash 45aec84e…81c5`).
`entries/` holds the full record set; all eight files are written by
`tools/make_v5_entries.py`.

| Record | Change | MRCONFIGID |
|---|---|---|
| `reax-1.4-reax14-e032d409053a-r48508093542-1-initdata-9d3de4f4` | added, `decisionmodels/reax-1.4` | `9d3de4f4…965b` |
| `minimax-h3-image-vllm-omni-v0.34.0-kubetee-14d4fb9b76a5-202612100740-initdata-0ea758e8` | added, `minimaxai/minimax-h3-image` | `0ea758e8…f972` |
| `minimax-h3-vllm-omni-v0.34.0-kubetee-14d4fb9b76a5-202612100740-initdata-46cd3059` | added, `minimaxai/minimax-h3` (video) | `46cd3059…816a` |
| `kimi-k3.1-pro-mtls-evidence-freshgpu-3117f580-20261127-initdata-ed5d68f2` | stays active; registers unchanged; provenance records the observation on both backends | `ed5d68f2…5399` |
| `kimi-k3.1-pro-kimi-k31-granian-mtls-45497390909-b8f8015d` | retired: both Kimi backends run `ed5d68f2` | `0484a58e…6e0b` |
| `mimo-v2.6-pro-mtls-evidence-3117f580-20261125-d12bfac` | retired: model retired 2026-12-10 | `0484a58e…6e0b` |
| `mimo-v2.6-pro-mtls-evidence-3117f580-20261125-lub30040` | retired: model retired 2026-12-10 | `0484a58e…6e0b` |
| `mimo-v2.6-pro-mtls-evidence-freshgpu-3117f580-20261127-initdata-e76d27ac` | retired: model retired 2026-12-10 | `e76d27ac…e63e` |

After the change: 4 active records (Kimi K3.1 Pro, REAX-1.4, H3-Image, H3 video), 4 retired.

**How retirement is expressed.** `status: "retired"` plus a `retired` note
(`{"on", "reason"}`), the record staying in the document. The builder accepts
`retired` as a status, the policy says a record with status in `{deprecated, revoked,
retired}` never matches, and both matchers skip it (the gateway's
`_match_registry_record`, the verifier's `match_any_active_record_with_identity`).
The builder runs without `--prune`, as for revision 4, so the retired records stay
visible with their reason. No other record changes: retention (current and previous
generation per chain) drops nothing.

`model` follows the existing records: the model's own name, without the gateway's
`-tee` suffix; the gateway name is in `provenance.gateway_model`. `role` and
`initdata.role` are the envelope's `subject` and `role`; `subject` is the keyset
subject the backend serves.

## How the added records are derived (observed, not derived)

Every register of an added record is read from a live, nonce-bound quote of that
backend. `tools/make_v5_entries.py` writes nothing unless all of these hold:

- the capture verified (verdict PASS; TDX TCB, QE and TDX module status `UpToDate`),
  its quote digest, canonical digest, registers and the exact trailing zero padding
  (307 bytes) recompute from the raw quote, it is `kubetee.tdx-evidence/1` TDX
  evidence from a fresh-nonce mint, and the verified statement carries the
  request's nonce;
- MRCONFIGID in the quote = SHA-384 of the backend's InitData = the value in
  `digests.json` = the manifest's value;
- `image_ref` is the one image the backend's serving manifest names, and the
  capture's runtime class is the record's;
- for the Kimi record: quotes from both backends (lu-b300-39 and lu-b300-40) show
  all six registers exactly as the record declares them;
- after the change no two active records declare the same registers, no
  `xiaomi/mimo-v2.6-pro` record is active, and every active MRCONFIGID is the
  SHA-384 of an InitData the manifest names (so the old Kimi record cannot stay
  active by mistake).

The InitData files come from KubeTEE's internal repository (`nim/agent-policy/out`
at `1403dbd7`); only their digests are published. The image references were also
read back from the running pods (image ID and `cc_init_data` digest per pod), and
match.

H3-Image and H3 video run the same image with the same VM size, so their MRTD and
RTMR0-3 are equal; their records differ in MRCONFIGID.

## The captures (`source-captures/`)

Each was taken through a public gateway only, with a normal client request and a
fresh `X-KubeTEE-Nonce` (`tools/capture_v5.py`, the method of kubetee-website#42
generalised to non-chat request shapes); no backend pod was contacted. Each
directory holds the decoded evidence envelope, the verification and `capture.json`
(nonce, gateway, path, model, time); response headers are not kept.
`tools/verify_tdx_capture.py` (kubetee-website#42's verifier, unchanged) against
Intel's collateral (`collateral/`, fetched 2026-12-10T17:57Z) gives **34 PASS,
3 INFO, 0 FAIL** for each, including the Intel PCK chain to the pinned Intel SGX
Root CA, CRLs, QE identity, TCB info, quote signature, `report_data` binding to the
nonce, keyset digest, CCEL replay of RTMR0-3 and MRCONFIGID = SHA-384(InitData).

| Capture | Gateway, path | Quote sha256 | MRCONFIGID | RTMR0 | TCB / QE / module |
|---|---|---|---|---|---|
| `reax-1-4-20261210T175724Z` (tx-b200-16) | `llm.kubetee.ai` `/v1/systemone` | `cf0964df…9e34` | `9d3de4f4` | `d1954605` | UpToDate ×3 |
| `minimax-h3-image-20261210T175747Z` (tx-b200-16) | `llm.kubetee.ai` `/v1/images/generations` | `a7a8030f…0988` | `0ea758e8` | `2cb33358` | UpToDate ×3 |
| `minimax-h3-20261210T180112Z` (tx-b200-16) | `staging-llm.kubetee.ai` `/v1/videos` | `febddd6e…6006` | `46cd3059` | `2cb33358` | UpToDate ×3 |
| `kimi-k3-1-pro-lu-b300-39-20261210T175827Z` | `llm.kubetee.ai` `/v1/chat/completions` | `56382a8f…45bb` | `ed5d68f2` | `14f01287` | UpToDate ×3 |
| `kimi-k3-1-pro-lu-b300-40-20261210T180433Z` | `staging-llm.kubetee.ai` `/v1/chat/completions` | `45e17e61…6f33` | `ed5d68f2` | `14f01287` | UpToDate ×3 |

Common to all five: MRTD `382d7bb6…9ca0`, RTMR1 `97fa8ac2…0227`, RTMR2 `77903a48…bff9`,
RTMR3 zero, TD attributes without DEBUG, FMSPC `00a06d080000`.

- H3 video has a model row on the staging gateway only, which routes to the same
  backend; the capture was one 4-second text-to-video create (no cheaper call carries
  backend evidence: a status read of an unknown video id answers 404).
- The two Kimi backends share one model group. Pods are told apart by the platform
  instance ID in each quote's PCK certificate (two distinct values), never by the
  endpoint name. Requests without a session id go to the least-busy row; the
  lu-b300-40 capture was sent while ordinary requests were in flight on lu-b300-39.
  This is the first quote from lu-b300-39 in any revision: it measures exactly what
  revision 4 declared for it.

`results/reverify-offline.txt` re-runs the verifier on every capture with the
committed collateral; `results/reverify-fresh-collateral.txt` with collateral
fetched again from Intel. Both: 5/5 OK, same digests, registers, PIID and statuses.

## Gateway (KubeTEE-AI/litellm `kubetee-prod`)

`results/compat-v5.txt` runs the gateway's own functions (`tools/compat_v5.py`, the
cell of revision 4's `compat_g2.py`; `tools/run_compat_v5.sh` is the exact
invocation) for kubetee.17 (`a756e12a9a6`) and kubetee.18 (`246143f36df`), the
published v4 and this candidate, floor 2, and three per-backend MRCONFIGID maps
(`KUBETEE_BACKEND_ACCEPTED_MRCONFIGIDS`): the production value in the fleet
repository at the time of the run, the same map plus the three new backends, and no
map. The new backends are given placeholder `api_base` hosts (`*.backend.invalid`),
which the map cell keys the same way. Rows with a replaced MRCONFIGID change the
quote bytes in memory (its signature then fails, which these functions do not
check): they test the two gates only.

| Gateway, registry, map | Kimi lu-b300-39 and lu-b300-40 | REAX-1.4, H3-Image, H3 video | Quotes with an old or another backend's InitData |
|---|---|---|---|
| kubetee.17 or .18, v4, production map | 0 trips | `mrconfigid-drift` + `registry-no-match` | Kimi and MiMo quotes with `0484a58e` or `e76d27ac` still match their v4 records; the others are refused |
| **kubetee.17 or .18, this revision, map plus the new backends** | **0 trips** | **0 trips** (their records match) | **refused by both gates, retired records included** |
| kubetee.17 or .18, this revision, production map | 0 trips | `mrconfigid-drift` (record matches) | refused |
| kubetee.17 or .18, this revision, no map | `mrconfigid-drift` (record matches) | `mrconfigid-drift` (record matches) | refused |

As in revision 4, the registry match and the per-backend MRCONFIGID map are two
independent gates: a new backend shows no trip once this revision is live and the
map lists its digest.

## Verifier (KubeTEE-AI/kubetee-attestation-verifier `main` `36e360a`)

`results/rust-verifier-v5.txt` (`tools/registry_v5.rs` with `tools/rust-cases-v5.json`,
run as a test of the library):

- the candidate's signature verifies with the TEST key and not with the production
  key; history [v4, candidate] links at floors none, 2 and 4, and floor 5 rejects the
  served v4;
- the five real quotes match their records (both Kimi quotes the Kimi record), all
  `Unpinned` (records without `machine_identity`, as in revision 4);
- the 2026-12-08 Kimi and MiMo quotes (old InitData), MiMo with its revision 4
  InitData, REAX registers with H3 video's InitData, Kimi registers with REAX's, H3
  video with a canary's InitData digest and H3-Image with `0484a58e` match no record.

## Generator checks

`results/mutation-tests.txt` (`tools/mutations_v5.py`): the baseline regenerates all
eight entries byte for byte; 34 altered inputs (InitData text or file, `digests.json`,
manifest MRCONFIGID and image values, serving manifest images, swapped captures,
reused or unknown ids, a MiMo or the old Kimi record left active, a Kimi observation
missing one backend, quote bytes in MRTD, RTMR0, RTMR1 or MRCONFIGID, the padding,
verdict and TCB statuses, TEE type, runtime class, nonce, epoch-cache evidence,
the previous revision) are each refused with nothing written.

The repository's own test suite (`python -m pytest`) passes on this branch.

## Signing and publishing (Pierre, offline)

Merge nothing on kubetee-website while a release chain is publishing.

1. Review this PR at its head commit.
2. In a clean checkout of the PR branch at that commit, with the signing key file of
   `kubetee-measurements-2026-11-25` and the internal repository's `nim/` at the
   commit the backends run:
   ```bash
   KUBETEE_REGISTRY_VERIFY_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc \
     captures/registry-v5/tools/sign_v5.sh <head-commit> <path-to-signing-key.pem> <path-to>/nim
   ```
   The script stops on any failed check before the key is read: wrong commit or
   unclean tree; a live registry that is not v4 `45aec84e` or differs from `public/`;
   `entries/` that does not regenerate byte for byte (any InitData, `digests.json` or
   image that differs stops it here); a capture that does not re-verify against the
   committed collateral or against Intel's current collateral; then, after signing,
   a missing signature or chain self-check, or signed records that differ from the
   TEST candidate.
3. It writes the signed document to `public/.well-known/tee-measurements-registry.json`
   and stops. Commit that one file to this PR and push. Merging the PR publishes it.

Do not raise `KUBETEE_REGISTRY_MIN_REVISION` in the same step.

## Reproduce

From `captures/registry-v5`, with `<nim>` the internal repository's `nim/`:

```bash
python3 -I tools/make_v5_entries.py manifest.json ../../public/.well-known/tee-measurements-registry.json <nim> <out-dir>
python3 -I tools/mutations_v5.py <nim>
python3 -I tools/reverify_v5.py manifest.json <nim> collateral --offline
KUBETEE_REGISTRY_VERIFY_X=$(cat test-signed/TEST-KEY.pub.x) python3 -I tools/build_test_signed.py ../../entries ../../public/.well-known/tee-measurements-registry.json <test-key.pem> <out.json>
tools/run_compat_v5.sh <python-with-pydantic> <kubetee.17-overlay> <kubetee.18-overlay> <production-map.json>
# Rust: copy tools/registry_v5.rs to the verifier's tests/, then
V5_BASE=$PWD V5_CASES=$PWD/tools/rust-cases-v5.json V5_REGISTRY=... V4_REGISTRY=... V5_PUBKEY=... V4_PUBKEY=... cargo test --test registry_v5 -- --nocapture
```

A rebuilt TEST candidate differs from `test-signed/` in `issued_at` and the signature
(the TEST key is not kept); its records are the same.
