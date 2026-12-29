# Registry revision 8 candidate: Kimi K3.1 Pro on Kata 4.5.0, REAX-1.4 retired

> **TEST-signed candidate for Pierre's review and signature. Not signed with the
> production key; do not merge before the signed file is committed.** The added
> record is built from a live, nonce-bound quote of the backend that runs,
> captured through the staging gateway on 2026-12-19T23:44:01Z.
> `public/.well-known/tee-measurements-registry.json` is unchanged here; the
> signed file is the signer's own last commit, as in #54, #102 and revision 7.
> If the backend is redeployed with another image or InitData before the
> signature, capture again first (`tools/recapture_v8.sh`).

Method, layout and checks are revision 7's (`captures/registry-v7`). This
directory holds the same tools, ported to revision 8: revision 7 is the previous
document; revision 5's, 6's and 7's captures are the kept records' evidence.

## What changes

Version 8, chained to the published version 7 (`transition_hash
f5ef9e61f43b42c9fffcdfbeb7a09e0470678162d3d65bc94e43359186745840`). One added
record and one retired record. The other nine records of revision 7 stay byte
for byte unchanged, and so does the policy block. After the change: 11 records,
6 active, 5 retired.

| Record | Revision 7 | Revision 8 |
|---|---|---|
| `kimi-k3.1-pro-kata450-mtls-evidence-freshgpu-3117f580-20261127-initdata-0c1be93d` | | **active (added)**: Kimi K3.1 Pro on `lu-b300-39`, Kata 4.5.0 |
| `kimi-k3.1-pro-mtls-evidence-freshgpu-3117f580-20261127-initdata-ed5d68f2` | active | active, unchanged: Kimi K3.1 Pro on `lu-b300-40`, Kata 4.4.0 |
| `reax-1.4-reax14-e032d409053a-r48508093542-1-initdata-9d3de4f4` | active | **retired**: replaced by REAX-1.5; no gateway routes to it |
| `deepseek-v4.1-flash-1214-…-initdata-27ce8887`, `minimax-h3-image-…-initdata-0ea758e8`, `minimax-h3-vllm-omni-…-initdata-46cd3059`, `reax-1.5-…-initdata-89e45709` | active | active, unchanged |
| `kimi-k3.1-pro-kimi-k31-granian-…-b8f8015d`, three `mimo-v2.6-pro-…` | retired | retired, unchanged |

Retirement is expressed as in revision 5: `status: "retired"` plus a `retired`
note (`{"on": "2026-12-20", "reason": …}`); the record stays in the document and
nothing else in it changes. Both matchers skip it.

Added record (expected id, from `--print-expected` against the internal
repository's `nim/` at `master` `636299b4c`):
`kimi-k3.1-pro-kata450-mtls-evidence-freshgpu-3117f580-20261127-initdata-0c1be93d`

- `model` `moonshotai/kimi-k3.1-pro`, `provenance.gateway_model`
  `moonshotai/kimi-k3.1-pro-tee`, `provenance.checkpoint` `moonshotai/Kimi-K3.1-Pro`
- image `ghcr.io/kubetee-ai/sglang:mtls-evidence-freshgpu-initdata-3117f580-20261127@sha256:d0fe5c4296261a9293cdb3c66bf3845087dd7d8eb9f02927d0f77629925edd0f`
  (the kept Kimi record's image), runtime class
  `kata-qemu-nvidia-gpu-tdx-runtime-rs` as the evidence reports it (the node's
  runtime class `kata-qemu-nvidia-gpu-tdx-runtime-rs-k450` is in `guest`), node
  `lu-b300-39`, 8 GPUs
- MRCONFIGID `0c1be93d2950b70309915db78bee0fdd1b17c01b71beedf3fcb2301418a3cae81037b488e5373e4729e59bd9dd83c2df`
  (the internal repository's `digests.json`, policy `kimi-k3-1-pro`)
- `guest`: the Kata 4.5.0 install the record was observed on (version, commit,
  kata-deploy chart and image, shim, firmware, kernel and image files with
  their sha256)
- `subject` `sglang-backend`, read from the evidence keyset as for DeepSeek
  (same image); the kept Kimi record says `sglang-strict-mtls-backend`, set in
  revision 4. Neither matcher reads `subject`.

## Registers: the 4.4.0 record and the 4.5.0 record

| Register | Revision 7 Kimi record (Kata 4.4.0) | Added record (Kata 4.5.0) | |
|---|---|---|---|
| MRTD | `382d7bb61e152a5cc6eb22922a4dc9d33025211e24ec199fe38d6233c39cd86bf633e3c4f6e62393cf7ce6da91069ca0` | same | equal |
| RTMR0 | `14f01287aefb3ac196451163aa8cf68cc1635083b24eb317256288815a5b48bbe7cdf2e2395ebf0474b3e528d2004014` | same | equal |
| RTMR1 | `97fa8ac275f656b876de7c68709608bfe6ace60b58a3b8fb6e990c15bd8711ce8807ed86956f39b62afb9a9daee80227` | `cb2ddffa77e3bc31933da10bc07e96585d2aa93755c58ff7c2a56a72ba8e68d902aa6a3c1385a69d3fb451fdbea13000` | changed |
| RTMR2 | `77903a48ffcc66809d3f01a9853186ac08bc0081d06e4d05a0e0307450188e08d9f21b9c77e6747df0a90e65d7e3bff9` | `0bc711942b1a3e7c2e87354a59561b7956a2393ce742ff20caaef5c71a3626533c1972bea2ed4c375c46b87ff212fee0` | changed |
| RTMR3 | `000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000` | same | equal |
| MRCONFIGID | `ed5d68f2999a99e0df9a1537c756feab06bd6ba613e771668d6bc6f88f5c963354979cee3acd0616c8d7540a58cc5399` | `0c1be93d2950b70309915db78bee0fdd1b17c01b71beedf3fcb2301418a3cae81037b488e5373e4729e59bd9dd83c2df` | changed |

The event logs of the two quotes (`event_log` in each envelope; this revision's
quote of each backend) hold 22 events each, and 20 are identical. Only two differ:

- **RTMR1**, event 13, `EV_EFI_BOOT_SERVICES_APPLICATION` for the kernel: the
  firmware measures the guest kernel image, and Kata 4.5.0 ships another kernel
  (`vmlinuz-6.18.62-216-nvidia-gpu`; Kata 4.4.0 runs `vmlinuz-6.18.62-211-nvidia-gpu`).
- **RTMR2**, event 19, `EV_IPL` `LOADED_IMAGE::LoadOptions`: the kernel command
  line. The two installs' `kernel_verity_params` carry another root filesystem
  dm-verity `root_hash` (`2f9cc21e…6cce` for 4.5.0, `70aff1c8…f6e6` for 4.4.0);
  the event carries only a digest, so the line itself is not compared here.
- **MRTD** and **RTMR0** are equal: both installs use the same TDX firmware file
  (`OVMF.inteltdx.fd`, sha256 `2a2dc271…e499`), and the firmware's configuration
  events (the configuration volume, the TD HOB, the ACPI tables) are the same.
  **RTMR3** stays zero.
- **MRCONFIGID** changes because the InitData changes: its agent policy also
  admits the device path form of Kata 4.5.0.

## The captures

### Kimi K3.1 Pro on `lu-b300-39`, Kata 4.5.0 (`source-captures/kimi-k3-1-pro39-kata450-20261219T234401Z`)

One `POST /v1/chat/completions` as `moonshotai/kimi-k3.1-pro-tee` through
`staging-llm.kubetee.ai` with a fresh `X-KubeTEE-Nonce`, 2026-12-19T23:44:01Z
(`tools/capture_v8.py`); no backend pod was contacted. Both Kimi backends
serve that model, so the request was taken only when the response came from
the `lu-b300-39` row (`require_litellm_model_id_prefix`). HTTP 200, evidence
`fresh-nonce`, inline. The gateway reported the trip this revision removes:
breaker OPEN, `registry-no-match` (6 active records checked).

- quote sha256 `6ad74c0fca93c64d1494fc731dfee7d94c9201338db6399b2d9f817aaa5d8356`
  (canonical, without the 307 zero bytes of padding:
  `943ae888018093b35bb35603eb7e6d3cf6e001d59efd3aa4a4bbe9fccd078f47`)
- `tools/verify_tdx_capture.py` against Intel's collateral (`collateral/`):
  **34 PASS, 3 INFO, 0 FAIL**; TDX TCB, QE and TDX module `UpToDate`; TD
  attributes without DEBUG; PCK platform instance `270bcf52…ae3c` (lu-b300-39)
- `report_data` bound to the nonce; GPU evidence: 8 GPUs (BLACKWELL), nonce echoed
- MRCONFIGID in the quote = `digests.json` = SHA-384 of `kimi-k3-1-pro.initdata.toml`
  = the serving manifest's `cc_init_data` annotation; the InitData names the
  serving manifest's image

### Kimi K3.1 Pro on `lu-b300-40`, Kata 4.4.0 (`results/kimi-40-check`)

The same request a minute later, taken from the `lu-b300-40` row (fresh nonce,
2026-12-19T23:44:50Z): verified the same way (PASS, all `UpToDate`, PCK platform
instance `a41586c4…2405`). All six registers equal the kept 4.4.0 record's,
MRCONFIGID `ed5d68f2…5399` included, and the gateway reported no trip. This
quote is a check only: the kept record is unchanged.

## Test results

| Suite | Result |
|---|---|
| `make_v8_entries.py` | writes the 11 entries byte for byte (9 of revision 7 unchanged, REAX-1.4 retired, Kimi 4.5.0 added) |
| `mutations_v8.py` | 76/76: 75 altered inputs each refused, nothing written (`results/mutation-tests.txt`) |
| `reverify_v8.py` | PASS with the committed collateral and with collateral fetched again from Intel |
| TEST-signed build | chain and signature self-checks VERIFIED; version 8, 11 records (`test-signed/`) |
| Gateway matrix, `kubetee-prod` `c20628a` (train kubetee.2, both gateways), fleet maps at `b10853c` (`results/compat-v8.*`) | v7-live: Kimi 4.5.0 `registry-no-match` on every map (what both gateways show today); every kept backend matches its own record. v8-TEST: Kimi 4.5.0 matches its record with 0 trips on the staging map, and on production once its map lists the 4.5.0 InitData for `lu-b300-39` (fleet-kubetee#303); every kept backend still matches its own record; REAX-1.4 matches none (`registry-no-match`); crossed hosts and InitData match nothing |
| Rust verifier `main` `5f149bb` (`results/rust-verifier-v8.txt`) | 20/20: 8 real quotes match their records; the REAX-1.4 quote and 11 crossed or old quotes match none. Signature verifies with the TEST key only; history [v7, candidate] links at floors none, 2, 7; floors 8 and 9 reject the served v7 |
| `verify-backend` on `main` `5f149bb` (`results/verify-backend/`) | v8-TEST: Kimi 4.5.0 PASS (`registry-match` the added record), Kimi 4.4.0 PASS (`registry-match` the kept record), REAX-1.4 FAIL `registry-no-match`; its registers equal only the retired record (`results/reax-1-4-lookup.txt`). v7-live: Kimi 4.5.0 FAIL `registry-no-match` |

## Differences from revision 7's tools

- `make_v8_entries.py`: a kept record is checked against the InitData its
  serving manifests deploy (the `cc_init_data` annotation: SHA-384 = the
  record's MRCONFIGID, and it names the record's image), no longer against
  `agent-policy/out/`, because that directory was regenerated after the kept
  backends started (every InitData there changed; only the `lu-b300-39`
  manifest took the new one). A `retire` list with `retired_on` retires active
  records. An added record may name `serving_runtime_class` (the serving
  manifest's `runtimeClassName`; `runtime_class` is what the evidence reports),
  `checkpoint_downloads` (the pinned list the manifest downloads, the first
  loaded with `--model-path=`), and `guest`, carried into the record.
  `KUBETEE_EVIDENCE_GPU_COUNT` is checked only when the manifest sets it (the
  Kimi manifests do not).
- `capture_v8.py`: `--want-model-id` keeps only evidence from the named gateway
  row; `--fillers N` first starts N requests without a nonce so least-busy
  routing sends the nonce request to the other row.
- `recapture_v8.sh`: uses both, and refuses a quote whose RTMR1 equals the 4.4.0
  record's.
- `mutations_v8.py`: cases for the shared Kimi policy, the download list, the
  runtime classes, kept records' annotations and the retire list.
- `make_rust_cases.py`, `run_compat_v8.sh`: the Kimi 4.5.0 record, the Kimi 4.4.0
  quote of this revision, REAX-1.4 as retired, crossings of the two Kimi guests.
- `sign_v8.sh`: previous version 7 (`f5ef9e61…`), 11 records, 6 active, 5 retired;
  refuses any `PLACEHOLDER_`.

## Steps

1. **Done.** Staging gateway accepts the 4.5.0 InitData (fleet-kubetee#302).
2. **Done 2026-12-19T23:44:01Z. Capture** (one request with a fresh `X-KubeTEE-Nonce`; no backend pod is
   contacted; one fresh mint a minute). From `captures/registry-v8`, with `<nim>`
   the internal repository's `nim/` at the commit the backend runs:
   ```bash
   ( set -a; . <root>/.env; set +a; tools/recapture_v8.sh <nim> )
   ```
3. **Done.** `tools/rebuild_candidate_v8.sh <nim>`: the TEST-signed candidate (throwaway
   key), the mutation suite, re-verification and the Rust case list. Then
   `tools/run_compat_v8.sh` and the Rust verifier test; the figures are above.
4. **Pierre signs** (offline; below). Committing the signed file to this PR and
   merging it IS the publication.

## How Pierre signs and publishes (offline)

Merge nothing on kubetee-website while a release chain is publishing.

1. Review this PR at its head commit.
2. In a clean checkout of `feat/registry-v8-kimi-450` at that commit, with the
   signing key file of `kubetee-measurements-2026-11-25` and the internal
   repository's `nim/` at the commit the backends run:
   ```bash
   KUBETEE_REGISTRY_VERIFY_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc \
     captures/registry-v8/tools/sign_v8.sh <head-commit> <path-to-signing-key.pem> <path-to>/nim
   ```
   Every check runs before the key is read: no placeholder is left, the live
   registry is still revision 7 and equals `public/`, `entries/` regenerates
   byte for byte, the capture re-verifies (committed and fresh collateral). After
   signing, the signed records must equal the reviewed TEST-signed ones. Any
   failure stops the run.
3. It writes `public/.well-known/tee-measurements-registry.json` (signed
   revision 8) and stops. Commit that one file to this PR, push, and merge.
   Do not raise `KUBETEE_REGISTRY_MIN_REVISION` in the same step.

After publication, the gateways fetch the new revision within their cache TTL
(300 s). The Kimi 4.5.0 record matches on its next fresh evidence; a gateway
process whose breaker for that backend is already open keeps it open until the
process restarts.

## Reproduce

From `captures/registry-v8`, with `<nim>` the internal repository's `nim/`:

```bash
python3 -I tools/make_v8_entries.py manifest.json ../../public/.well-known/tee-measurements-registry.json <nim> --print-expected
python3 -I tools/make_v8_entries.py manifest.json ../../public/.well-known/tee-measurements-registry.json <nim> <out-dir>
python3 -I tools/mutations_v8.py <nim>
python3 -I tools/reverify_v8.py manifest.json <nim> collateral --offline
KUBETEE_REGISTRY_VERIFY_X=$(cat test-signed/TEST-KEY.pub.x) python3 -I tools/build_test_signed.py ../../entries ../../public/.well-known/tee-measurements-registry.json <test-key.pem> <out.json>
tools/run_compat_v8.sh <python-with-pydantic> <kubetee.2-overlay> <production-map.json> <staging-map.json>
python3 -I tools/make_rust_cases.py manifest.json test-signed/tee-measurements-registry.v8.TEST-SIGNED.json ../../public/.well-known/tee-measurements-registry.json > tools/rust-cases-v8.json
# Rust: copy tools/registry_v8.rs to the verifier's tests/, then
V8_BASE=$PWD V8_CASES=$PWD/tools/rust-cases-v8.json V8_REGISTRY=... V7_REGISTRY=... V8_PUBKEY=... V7_PUBKEY=... cargo test --test registry_v8 -- --nocapture
# verify-backend, per capture directory <d>:
kubetee-attestation-verifier verify-backend --backend-evidence <d>/envelope.json --nonce <capture.json nonce> \
  --registry test-signed/tee-measurements-registry.v8.TEST-SIGNED.json --signing-key $(cat test-signed/TEST-KEY.pub.x)
```

A rebuilt TEST candidate differs from `test-signed/` in `issued_at` and the signature
(the TEST key is not kept); its records are the same.
