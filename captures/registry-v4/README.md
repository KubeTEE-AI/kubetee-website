# TDX backend registry v4 candidate: captures, test-signed build, signing steps

> **NOT FOR PUBLICATION.** `test-signed/` holds a registry signed with a
> throwaway local TEST key, not `kubetee-measurements-2026-11-25`. Its
> `signature.key_id` still reads `kubetee-measurements-2026-11-25` because the
> builder hardcodes it; the signature verifies only under `test-signed/TEST-KEY.pub.x`
> and is rejected under the pinned production key. Nothing under `public/` changes
> in this branch. Publication is Pierre's offline signature, below.

Plan: `docs/plans/v2-tls-possession/PLAN.md` (root workspace), "Gateway
attestation batch", remaining order step (1).

## What is here

| Path | What |
|---|---|
| `<model>-<UTC>/envelope.json` | decoded `X-KubeTEE-Backend-Evidence` envelope (public evidence: quote, event log, statement, keyset) |
| `<model>-<UTC>/headers.json` | the gateway's response headers plus the request's model and nonce. No request headers, no key; `x-litellm-key-spend` removed |
| `<model>-<UTC>/verification.json` | `tools/verify_tdx_capture.py` output: every check, registers, PCK/PIID, TCB status |
| `initdata.toml` | InitData TOML decoded from the pods' `cc_init_data` annotation (identical on all three pods) |
| `pods.json` | `kubectl get pod` read-back: node, image, image ID, annotation digest |
| `collateral/` | the public Intel collateral the verifications used (root CA, CRLs, PCS QE identity, TCB info), each with fetch headers and sha256 |
| `logs/` | capture logs of both runs (17:00Z run by Pierre, 17:06Z run by the worker), key-free |
| `manifest.json` | input to `tools/make_v4_entries.py`: one object per register set |
| `entries/` | the v4 record set: 2 new identity records + the 3 v3 records with `status: "retired"` |
| `test-signed/tee-measurements-registry.v4.TEST-SIGNED.json` | v4 built from `entries/` with the TEST key |
| `test-signed/TEST-KEY.pub.x` | the TEST key's public `x` (base64url). The private key stayed in the worker's scratch directory |
| `results/compat-table.{json,md}` | the plan's compatibility table, rerun on the real captures |
| `results/rust-verifier-report.txt` | `kubetee-attestation-verifier` (`main` `a91c52f`) run on the real captures |
| `tools/` | capture, verification, entry, table, re-verification and Rust harness sources |

## The captures (all three verify; one pod is missing)

Each was taken through the public gateway only: `POST https://llm.kubetee.ai/v1/chat/completions`
with a fresh `X-KubeTEE-Nonce`; evidence `source: fresh-nonce`. No backend pod was
contacted. `verify_tdx_capture.py` result for each: **28 PASS, 4 INFO, 0 FAIL**
(Intel PCK chain to the Intel SGX Root CA `44a0196b…74d3`, root and PCK CRLs, QE
report signature and attestation-key binding, quote signature, PCS QE identity and
TDX TCB info, `report_data = SHA-256(statement) || nonce`, keyset digest, CCEL replay
of RTMR0-3 (23 records, 22 extended), MRCONFIGID = SHA-384(InitData)).

| | Kimi K3.1 Pro, lu-b300-40 | Kimi K3.1 Pro, lu-b300-40 | MiMo v2.6 Pro, tx-b200-16 |
|---|---|---|---|
| Capture | `kimi-k3-1-pro-20261208T170016Z` | `kimi-k3-1-pro-20261208T170649Z` | `mimo-v2-6-pro-20261208T170855Z` |
| Pod | `kimi-k3-1-pro-sglang-b300-cc-0` | same | `mimo-v2-6-pro-mopd-sglang-b200-cc-0` |
| Quote sha256 | `1440468eabb1359a2aa00af0d8a695843676deecec626cacad00a1b1a4caa5a0` | `d8f099e7c286e16c97b20a49b3969fae3dc4ef90d8fd657d6460dc22c57f814a` | `9b166d71ec11eb0c5a4227ab6800e848e33618a5189affe9ec8d343a3465f6b3` |
| PIID (Platform CA PCK) | `a41586c446ffbdf5b41e1b8781292405` | `a41586c446ffbdf5b41e1b8781292405` | `c726a6afbdb596aa189a1bad948b2d33` |
| PCK leaf sha256 | `db3735eb08dc8c0edf2d84aee0750d32d0a8b0ee816d19f3a9a46c8599b72bf2` | same | `fdf98b30f7d040ec595c90fbcfd44369b88efde80fc29264a0d74f559371d628` |
| FMSPC | `00a06d080000` | same | `00a06d080000` |
| TCB / QE / TDX module | UpToDate / UpToDate / UpToDate | same | UpToDate / UpToDate / UpToDate |
| TEE TCB SVN | `09030600000000000000000000000000` | same | `09030400000000000000000000000000` |
| RTMR0 | `14f01287aefb3ac196451163aa8cf68cc1635083b24eb317256288815a5b48bbe7cdf2e2395ebf0474b3e528d2004014` | same | `e5f1d7d291f34258fec25a5ba409a9b3a7a17d7057756fa556b22fad5e8d76d47f50be3d294d210e85039bacc57b1e19` |
| Keyset digest | `72d2d811…584a` | same | `d35faee2…005e` |

Common to all three:

| Field | Value |
|---|---|
| Image | `ghcr.io/kubetee-ai/sglang:mtls-evidence-freshgpu-initdata-3117f580-20261127@sha256:d0fe5c4296261a9293cdb3c66bf3845087dd7d8eb9f02927d0f77629925edd0f` |
| InitData SHA-384 = MRCONFIGID | `0484a58e5927efd31bf871c74bcc9f1768f4335bb92340176989b3c5b320f9341d772b9e3e9c4fe4d824613cc19e6e0b` |
| MRTD | `382d7bb61e152a5cc6eb22922a4dc9d33025211e24ec199fe38d6233c39cd86bf633e3c4f6e62393cf7ce6da91069ca0` |
| RTMR1 | `97fa8ac275f656b876de7c68709608bfe6ace60b58a3b8fb6e990c15bd8711ce8807ed86956f39b62afb9a9daee80227` |
| RTMR2 | `77903a48ffcc66809d3f01a9853186ac08bc0081d06e4d05a0e0307450188e08d9f21b9c77e6747df0a90e65d7e3bff9` |
| RTMR3 | all zero |
| Envelope `role` | `image-gen` |

**Missing: Kimi on lu-b300-39** (`kimi-k3-1-pro39-sglang-b300-cc-0`). All 14 Kimi
answers across both runs carried `x-litellm-model-id 3d6d3700-786d-4e7a-a3bc-7450d4c09209`
and the lu-b300-40 PIID. The pro39 row (`nim/scripts/litellm-kimi-k3-1-pro39-model-new.py`)
has the same `model_name` and `litellm_params.model` as the lu-b300-40 row and differs only in
`api_base`, so a client cannot target it: LiteLLM routes by group name, team model or
`litellm_params.model`, never by model id. 14 answers in a row from one of two deployments
means the pro39 row is very likely not in rotation (blocked, removed, or ordered after the
other). The worker's read of `GET /v1/model/info` was refused by its permission check and was
not attempted another way. See "Capture the missing pod" below.

## Record shape: one record per register set

Kimi on lu-b300-40 today measures exactly the registers v3 recorded for lu-b300-39
(RTMR0 `14f01287…`), and MiMo on tx-b200-16 measures exactly v3's `d12bfac` record. RTMR0
follows the VM shape and host firmware, so the two Kimi nodes very likely measure the same.
Two active records with the same registers and different `machine_identity` are rejected as
`registry-ambiguous-match` by litellm #37 and as ambiguous by the Rust matcher. So v4 has
**one record per register set**, and its `machine_identity.active` lists every PIID of the
nodes that measure it. `make_v4_entries.py` enforces this: every capture in a record must
have the primary's registers, or the record is refused (tested with a MiMo capture added to
the Kimi record: refused).

v4 records (`entries/`):

| Record | Status | PIIDs | Supersedes |
|---|---|---|---|
| `kimi-k3.1-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | active | `a41586c446ffbdf5b41e1b8781292405` (lu-b300-40) | `kimi-k3.1-pro-kimi-k31-granian-mtls-45497390909-b8f8015d` |
| `mimo-v2.6-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | active | `c726a6afbdb596aa189a1bad948b2d33` (tx-b200-16) | `mimo-v2.6-pro-mtls-evidence-3117f580-20261125-d12bfac` |
| `kimi-k3.1-pro-kimi-k31-granian-mtls-45497390909-b8f8015d` | retired | none | |
| `mimo-v2.6-pro-mtls-evidence-3117f580-20261125-d12bfac` | retired | none | |
| `mimo-v2.6-pro-mtls-evidence-3117f580-20261125-lub30040` | retired (MiMo no longer runs on lu-b300-40) | none | |

Both new records carry `machine_custody` `{custodian: kubetee-hardware-inventory,
inventory_ref: https://inventory.kubetee.ai/tdx/instances}` and `machine_identity.capture`
`{source: verified-intel-pck-collateral, pck_ca: platform-ca, verifier: intel-dcap}`.

Test-signed v4: `version 4`, chain `previous_transition_hash d1af6b46ce1517bdaacd9c07c97939086086c2c74abfa67d341aa0ba38985b14`
(= live v3), builder self-checks `registry chain self-check: VERIFIED` and
`registry signature self-check: VERIFIED`.

**If lu-b300-39 is captured later:** add its capture to the Kimi object's `captures` in
`manifest.json`. If its registers match, the record's `active` list gets its PIID. If they
differ, the record is refused and lu-b300-39 needs its own record (that is not ambiguous,
because the registers differ).

## Compatibility table (rerun on the real captures)

Python gateway code in a fresh process per cell (`tools/compat_table.py`): `kubetee.8` =
litellm #61 merge `e9dc88b4` (its `kubetee_attestation.py` is byte-identical to the deployed
`kubetee-prod` `4367f510`); `litellm-37` = `feat/attestation` `cca0de7a`. `live-v3` is the
published registry with the production key; `v4-TEST` is `test-signed/` with the TEST key.
"Floor" is `KUBETEE_REGISTRY_MIN_REVISION`.

| Code | Registry | Floor | Signature | Document accepted (chain) | Kimi lu-b300-40 17:00:16Z | Kimi lu-b300-40 17:06:49Z | MiMo tx-b200-16 17:08:55Z | Breaker trips |
|---|---|---|---|---|---|---|---|---|
| kubetee.8 | live-v3 | 2 | valid | yes: registry-anti-rollback: chain-links revision 3 floor 2 | match `kimi-k3.1-pro-kimi-k31-granian-mtls-45497390909-b8f8015d` | match `kimi-k3.1-pro-kimi-k31-granian-mtls-45497390909-b8f8015d` | match `mimo-v2.6-pro-mtls-evidence-3117f580-20261125-d12bfac` | none |
| kubetee.8 | live-v3 | 4 | valid | no: registry-anti-rollback: revision 3 below accepted floor 4 | no: document not accepted; gateway keeps last good registry | no: document not accepted; gateway keeps last good registry | no: document not accepted; gateway keeps last good registry | not run (document rejected) |
| kubetee.8 | v4-TEST | 2 | valid | yes: registry-anti-rollback: chain-links revision 4 floor 2 | match `kimi-k3.1-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | match `kimi-k3.1-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | match `mimo-v2.6-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | none |
| kubetee.8 | v4-TEST | 4 | valid | yes: registry-anti-rollback: chain-links revision 4 floor 4 | match `kimi-k3.1-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | match `kimi-k3.1-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | match `mimo-v2.6-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | none |
| litellm-37 | live-v3 | 2 | valid | yes: registry-anti-rollback: chain-links revision 3 floor 2 | no: tdx-identity-required: active record kimi-k3.1-pro-kimi-k31-granian-mtls-45497390909-b8f8015d needs direct machine_identity and machine_custody | no: tdx-identity-required: active record kimi-k3.1-pro-kimi-k31-granian-mtls-45497390909-b8f8015d needs direct machine_identity and machine_custody | no: tdx-identity-required: active record kimi-k3.1-pro-kimi-k31-granian-mtls-45497390909-b8f8015d needs direct machine_identity and machine_custody | none |
| litellm-37 | live-v3 | 4 | valid | no: registry-anti-rollback: revision 3 below accepted floor 4 | no: document not accepted; gateway keeps last good registry | no: document not accepted; gateway keeps last good registry | no: document not accepted; gateway keeps last good registry | not run (document rejected) |
| litellm-37 | v4-TEST | 2 | valid | yes: registry-anti-rollback: chain-links revision 4 floor 2 | match `kimi-k3.1-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | match `kimi-k3.1-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | match `mimo-v2.6-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | none |
| litellm-37 | v4-TEST | 4 | valid | yes: registry-anti-rollback: chain-links revision 4 floor 4 | match `kimi-k3.1-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | match `kimi-k3.1-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | match `mimo-v2.6-pro-mtls-evidence-freshgpu-initdata-3117f580-20261127-v4` | none |

- Live v3 still matches today's registers under kubetee.8 code, as the plan said.
- #37 code rejects every v3 record (`tdx-identity-required`), so #37 cannot ship before v4.
- v4 is accepted by both code versions at floor 2 and floor 4. Floor 4 rejects v3
  (rollback protection works once v4 is live).
- No breaker trips anywhere: the envelopes report `role: image-gen`, which is the
  default expected role. Both gateways run with `KUBETEE_BACKEND_EXPECTED_ROLE` and
  `KUBETEE_BREAKER_ENFORCE` unset (read back from the `litellm` and `staging-litellm`
  deployments on context `kubetee`, read-only). So the plan's predicted
  `role-mismatch` is **not** observed with today's backends. It would appear only if a
  backend began reporting another role (e.g. `nim-terminator`, which the v4 records use
  as their registry `role`) while the default stays `image-gen`. No staging probe was
  sent: staging rows point at the same backends.

## Rust verifier (`results/rust-verifier-report.txt`)

`kubetee-attestation-verifier` `main` `a91c52f`, test `tools/registry_v4_capture.rs`:

- v3 signature valid under the production key; v4 valid under the TEST key and rejected
  under the production key.
- `verify_history`: `[v3, v4]` OK to revision 4 at floors none/2/3; floor 4 rejects the
  served v3; `[v4]` alone passes floor 4; floor 5 rejects everything.
- Kimi 17:00:16Z: v4 registry match, **`PASS tdx-machine-identity a41586c446ffbdf5b41e1b8781292405`**.
- MiMo 17:08:55Z: v4 registry match, **`PASS tdx-machine-identity c726a6afbdb596aa189a1bad948b2d33`**.
- Both against v3: registry match, identity `Unpinned`.
- Kimi 17:06:49Z (second quote, **same node, same PIID, same registers**): v4 registry
  match, then **`FAIL tdx-machine-identity: capture.quote_sha256 does not match verified
  collateral`**.

### Verifier change needed before v4 identity passes on live traffic

`src/tdx_identity.rs` `match_tdx_machine_identity` requires
`record.machine_identity.capture.quote_sha256 == collateral.quote_sha256`, and separately
`sha256(evidence.quote) == collateral.quote_sha256`. Every fresh-nonce quote has new bytes,
so a record passes identity only for the one quote it was captured from. On live traffic
client-side identity is therefore always FAIL, for every record, whatever PIIDs it lists.
(The cross-collateral negative tests also stop at this check, so the PIID comparison itself
is not yet exercised on real data.)

The change: treat `capture.quote_sha256` as provenance (validate its format, never compare
it to the observed quote). Keep `sha256(evidence.quote) == collateral.quote_sha256`, which
binds the verified Intel collateral to the quote being judged, then require the collateral's
PIID to be in `active` and not in `revoked`. That makes identity depend on the machine (PIID)
rather than on one historical quote. It belongs in its own verifier PR with tests: a fresh
quote from a listed PIID passes, an unlisted or revoked PIID fails, a collateral/quote
mismatch fails.

**Is v4 worth signing before that change?** Yes for the gateway side: #37 checks the
identity structure, not the quote digest, and needs v4 before it can deploy at all (table
above); v4 also arms the floor-4 rollback guard. The records do not change when the verifier
changes (the `capture` block stays valid provenance), so the verifier fix does not force a
v5. What v4 does not give before the fix is client-side PIID PASS on live traffic. Wait for
the lu-b300-39 capture first if it is near: adding its PIID later is another revision (v5).

## Not verified, or refused

- **lu-b300-39 not captured** (see above). Its PIID is not in v4.
- **`GET /v1/model/info` refused** by the worker's permission check (needed to see the pro39
  row's state). Not attempted another way.
- **GPU evidence**: the envelope carries only a summary and `evidence_digest`; the full NVIDIA
  evidence is not served through the gateway, so it was not verified.
- **Backend TLS key possession**: the keyset commits the backend's TLS SPKI hash and the keyset
  digest is quote-bound (verified), but possession on the backend's own TLS connection is not
  observable from the gateway path.
- **TCB status is as of 2026-12-08.** `tools/reverify_captures.py` with an empty collateral
  directory re-checks against Intel's current collateral (run before signing, below).

## Capture the missing pod (Pierre, only after the pro39 row serves)

1. Check the pro39 row as admin: `GET https://llm.kubetee.ai/v1/model/info`, find the row whose
   `litellm_params.api_base` is `https://kimi-k3-1-pro39.eu-lu-luxembourg-133.inference.kubetee.ai:8443/v1`,
   and see whether it is blocked or missing. Unblocking it is a separate, approved gateway write.
2. Then capture until a second Kimi PIID answers (every answer is saved; pods are told apart by
   the PIID in the quote, not by the endpoint):

```bash
cd ~/VisualStudioCode/kubetee/worktrees/kubetee-website_registry-v4/captures/registry-v4
python3 -I tools/capture_backends.py https://llm.kubetee.ai /Users/pamanseau/VisualStudioCode/kubetee/kubetee/.env LITELLM_API_KEY raw-prod --max-attempts 12 "moonshotai/kimi-k3.1-pro=2"
```

About 1 min per request. It exits 0 once two distinct Kimi PIIDs answered, 1 otherwise (all
answers are still saved under `raw-prod/`). Then verify the new capture with
`tools/verify_tdx_capture.py`, add it to the Kimi `captures` in `manifest.json`, and rerun
`tools/make_v4_entries.py manifest.json ../../entries entries`.

## Signing (Pierre, offline)

Run in this worktree (branch `feat/registry-v4-test-signed`), with the Homebrew Python that has
`cryptography` (see `scripts/PUBLISH-REGISTRY-CHAINED.md`).

**1. Compare before signing.** Re-verify every capture against Intel's current collateral, and
check that the records you sign are the ones in `entries/`:

```bash
cd ~/VisualStudioCode/kubetee/worktrees/kubetee-website_registry-v4/captures/registry-v4
python3 -I tools/reverify_captures.py manifest.json "$(mktemp -d)"
```

Want three `OK` lines, exit 0, with exactly these values:

| Backend | Quote sha256 | PIID | RTMR0 |
|---|---|---|---|
| Kimi lu-b300-40 (primary) | `1440468eabb1359a2aa00af0d8a695843676deecec626cacad00a1b1a4caa5a0` | `a41586c446ffbdf5b41e1b8781292405` | `14f01287…4014` |
| Kimi lu-b300-40 (second) | `d8f099e7c286e16c97b20a49b3969fae3dc4ef90d8fd657d6460dc22c57f814a` | `a41586c446ffbdf5b41e1b8781292405` | `14f01287…4014` |
| MiMo tx-b200-16 | `9b166d71ec11eb0c5a4227ab6800e848e33618a5189affe9ec8d343a3465f6b3` | `c726a6afbdb596aa189a1bad948b2d33` | `e5f1d7d2…1e19` |

And in each new `entries/*-v4.json`: `image_ref` ends `@sha256:d0fe5c4296261a9293cdb3c66bf3845087dd7d8eb9f02927d0f77629925edd0f`,
`initdata.sha384` and `measurements.mrconfigid` are `0484a58e…6e0b`, and `machine_identity.active`
holds exactly the PIIDs above. The live published registry must still be version 3 with
`transition_hash d1af6b46ce1517bdaacd9c07c97939086086c2c74abfa67d341aa0ba38985b14`.

**2. Sign** (writes `public/.well-known/tee-measurements-registry.json`; nothing is published
until the normal site publish step):

```bash
cd ~/VisualStudioCode/kubetee/worktrees/kubetee-website_registry-v4
KUBETEE_REGISTRY_VERIFY_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc /opt/homebrew/bin/python3.14 scripts/build-tee-measurements-registry.py --entries-dir captures/registry-v4/entries --previous public/.well-known/tee-measurements-registry.json --signing-key-file "$HOME/kubetee-signing-keys/kubetee-measurements-2026-11-25.pem" --out public/.well-known/tee-measurements-registry.json
```

Want `chain: linking to previous revision version=3 transition=d1af6b46…`, `registry chain
self-check: VERIFIED`, `registry signature self-check: VERIFIED`, and 5 records (2 active,
3 retired).

**3. Check the signed output** carries the same records as the test-signed build (only
`issued_at`, `chain` hashes and `signature` may differ; a rebuild was checked to give
identical records):

```bash
python3 -c 'import json; a=json.load(open("captures/registry-v4/test-signed/tee-measurements-registry.v4.TEST-SIGNED.json")); b=json.load(open("public/.well-known/tee-measurements-registry.json")); assert a["records"]==b["records"]; assert b["version"]==4 and b["chain"]["previous_transition_hash"]=="d1af6b46ce1517bdaacd9c07c97939086086c2c74abfa67d341aa0ba38985b14"; print("records identical, version 4, chained to v3")'
```

Do not raise `KUBETEE_REGISTRY_MIN_REVISION` in the same step: that is a separate gateway change
after v4 is served.

## Reproduce

```bash
cd captures/registry-v4
python3 -I tools/reverify_captures.py manifest.json collateral --offline      # committed collateral, no network
python3 -I tools/make_v4_entries.py manifest.json ../../entries entries     # v3 entries are the repository's entries/
```
