# Registry revision 4: old and new backend InitData

> **Draft, not signed with the production key.** `test-signed/` holds a candidate
> signed with a throwaway local TEST key (`test-signed/TEST-KEY.pub.x`); it carries a
> signed `test_only` marker and must never be served. **Merging this PR to `main` IS
> the publication**: `deploy.yml` deploys `main` to https://kubetee.ai on every push.

Kimi K3.1 Pro (two pods) and MiMo V2.6 Pro restart onto new InitData. Their
MRCONFIGID changes from `0484a58e…6e0b` to `ed5d68f2…5399` (Kimi, both pods) and
`e76d27ac…e63e` (MiMo). Registry records pin MRCONFIGID, so before the first restart
the published registry must also accept the new values, while the old value keeps
matching until every backend has restarted.

## What changes

Version 4, chained to the published version 3 (`transition_hash d1af6b46…5b14`).
The three v3 records are unchanged and stay active. Two records are added:

| Added record | Model | MRCONFIGID | MRTD, RTMR0-3 from |
|---|---|---|---|
| `kimi-k3.1-pro-mtls-evidence-freshgpu-3117f580-20261127-initdata-ed5d68f2` | moonshotai/kimi-k3.1-pro | `ed5d68f2…5399` | v3 record `kimi-k3.1-pro-kimi-k31-granian-mtls-45497390909-b8f8015d` |
| `mimo-v2.6-pro-mtls-evidence-freshgpu-3117f580-20261127-initdata-e76d27ac` | xiaomi/mimo-v2.6-pro | `e76d27ac…e63e` | v3 record `mimo-v2.6-pro-mtls-evidence-3117f580-20261125-d12bfac` |

**How the schema expresses two values: two records.** A record's measurement is one
value per register, and both matchers (the gateway's `_match_registry_record` and the
verifier's `match_any_active_record_with_identity`) compare each declared register as
one string: a list would never match. So each backend has its v3 record (old
MRCONFIGID) and an added record (new MRCONFIGID) with the same other five registers. A
quote carries one MRCONFIGID, so it matches at most one of them; no record carries
`machine_identity`, so there is no identity metadata to disagree
(`registry-ambiguous-match` cannot occur).

The policy's retention is untouched: generation = `image_ref`, the added records are
the serving image's generation, and nothing is pruned (the builder runs without
`--prune`).

## How the added records are derived

`tools/make_g2_entries.py` builds each added record from its v3 base record and
refuses (writes nothing) unless all of these hold:

- the source capture verified (verdict PASS; TDX TCB, QE and TDX module status
  `UpToDate`), and its quote digest, canonical digest, registers and the exact
  trailing zero padding (307 bytes) recompute from the raw quote;
- its six registers equal the v3 base record's six registers, MRCONFIGID included:
  the live backend still matched that record on 2026-12-08;
- the new MRCONFIGID is SHA-384 of the InitData file the backend will run, differs
  from the old value and from every other record.

The source captures are the live quotes of kubetee-website#42 (head `662abfb`), copied
byte for byte to `source-captures/`: Kimi on lu-b300-40 at 2026-12-08T17:00:16Z, MiMo
on tx-b200-16 at 2026-12-08T17:08:55Z, both verified against Intel's collateral. The
InitData files come from KubeTEE's internal repository (`nim/agent-policy/out` on the
branch of its pull request #76 at `69ea32ac`, not yet merged); only their digests are
published. Re-derive from the merged commit before signing: `sign_g2.sh` refuses if a
digest differs. `make_g2_entries.py` reads them and never
copies them.

**Why the other five registers do not change.** The pods' live specs were compared
with the manifests the restart applies (generated from the same commit): the same
image (`…@sha256:d0fe5c42…`), runtime class, Kata annotations (kernel parameters
included) and container resources; the init container that goes away declares no
resources, so the VM size stays the same. Only the InitData annotation changes. MRTD
(firmware), RTMR0 (TD configuration), RTMR1-2 (kernel, command line) and RTMR3 (zero)
are therefore expected unchanged.

**Not observed.** No quote shows the new MRCONFIGID yet. If a restarted backend's quote
differs in any other register, the gateway reports `registry-no-match` for it: capture
it, and replace the derived record with the observed one in the next revision. Kimi on
lu-b300-39 has never been captured: like the v3 record before it, the Kimi record
assumes lu-b300-39 measures the same as lu-b300-40 (same manifest and resources).

## Gateway (KubeTEE-AI/litellm `kubetee-prod`)

`results/compat-g2.txt` runs the gateway's own functions (`tools/compat_g2.py`) for
kubetee.15 (`ebd5a64df8`) and kubetee.16 (`b839fe14ef`), the published v3 and this
candidate, and three per-backend MRCONFIGID maps (`KUBETEE_BACKEND_ACCEPTED_MRCONFIGIDS`):
the production value in the fleet repository at the time of the run, the same map
with the new digests in place of the superseded ones, and no map; floor 2. "Restarted"
rows replace the quote's MRCONFIGID bytes in memory (the quote signature then fails,
which these functions do not check): they test the two gates only.

The gateway has two independent gates for a TDX backend:

1. **MRCONFIGID gate** (`_check_mrconfigid`): the backend's own accepted set when the
   map names its `api_base` host, else the single `KUBETEE_BACKEND_EXPECTED_MRCONFIGID`.
2. **Registry match** (`_match_registry_record`): any active record whose declared
   registers, MRCONFIGID included, all equal the quote's.

The map only replaces the first gate. **A value the map accepts still needs a
record.**

| Gateway, registry, map | Today (old MRCONFIGID) | Restarted (new MRCONFIGID) | Kimi quote with MiMo's new value, and the reverse |
|---|---|---|---|
| kubetee.16, v3, map with the new digests | 0 trips | `registry-no-match` | `mrconfigid-drift` + `registry-no-match` |
| **kubetee.16, this revision, map with the new digests** | **0 trips** | **0 trips** (added record matches) | `mrconfigid-drift` + `registry-no-match` |
| kubetee.16, this revision, map as deployed (superseded `539640a4`, `dd2be721`) | 0 trips | `mrconfigid-drift` (record matches) | both trips |
| kubetee.16, this revision, map unset | 0 trips | `mrconfigid-drift` (record matches) | both trips |
| kubetee.15 (no map), this revision | 0 trips | `mrconfigid-drift` (record matches) | both trips |
| kubetee.15, v3 | 0 trips | `mrconfigid-drift` + `registry-no-match` | both trips |

A restarted backend shows no trip only with kubetee.16, a map that lists its new digest,
and this revision together. The deployed map still lists the digests that were
superseded before any pod ran them: it must carry the new ones before the first restart. A backend reporting another backend's new value is refused by both
gates.

## Verifier (KubeTEE-AI/kubetee-attestation-verifier `main` `36e360a`, #15, #16, #17 merged)

`results/rust-verifier-g2.txt` (`tools/registry_g2.rs`, run as a test of the library):

- the candidate's signature verifies with the TEST key and not with the production
  key; history [v3, candidate] links at floors 2 and 3;
- today's real Kimi and MiMo quotes match their v3 records; restarted Kimi and MiMo
  registers match the added records; all four are `Unpinned` (records without
  `machine_identity`: the verifier makes no request to Intel and prints the same
  `UNPINNED tdx-machine-identity legacy registry record` line as for v3 today);
- Kimi registers with MiMo's new MRCONFIGID, MiMo's with Kimi's, Kimi's with a
  canary's InitData digest, and each backend with its superseded digest (`539640a4`,
  `dd2be721`) match no record.

#16 changed nothing for these records: it adds identity checks for records that carry
`machine_identity`, and these do not.

## Generator checks

`results/mutation-tests.txt` (`tools/mutations_g2.py`): the baseline regenerates
both entries byte for byte; 20 altered inputs (InitData text, MRCONFIGID values,
swapped or retired base records, quote bytes in MRTD, RTMR0 or MRCONFIGID, the padding,
verdict and TCB statuses, the envelope's TEE type) are each refused with nothing
written.

## Relation to kubetee-website#42

#42 also builds a version 4 on v3 (records with Intel PIID machine identity). Only one
document can be version 4. This one does not depend on lu-b300-39 being captured or on
any identity design, so it can ship first. #42's signing script then stops at its
step 4 (the live registry is no longer v3), and #42 is rebuilt as version 5 on top of
this one, from captures taken after the restarts, also dropping the old MRCONFIGID.

## Signing and publishing (Pierre, offline)

Merge nothing on kubetee-website while a release chain is publishing.

1. Review this PR at its head commit.
2. In a clean checkout of the PR branch at that commit, with the signing key file of
   `kubetee-measurements-2026-11-25` and the internal repository's
   `nim/agent-policy/out` at the commit the backends will run (after pull request #76
   is merged):
   ```bash
   KUBETEE_REGISTRY_VERIFY_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc \
     captures/registry-g2/tools/sign_g2.sh <head-commit> <path-to-signing-key.pem> <path-to>/nim/agent-policy/out
   ```
   The script stops on any failed check before the key is read: wrong commit or
   unclean tree; entries that do not regenerate byte for byte; an InitData whose
   SHA-384 differs; v3 entries that differ from the published records; a live
   registry that is not v3 `d1af6b46`; a missing signature or chain self-check;
   signed records that differ from the TEST candidate.
3. It writes the signed document to `public/.well-known/tee-measurements-registry.json`
   and stops. Commit that one file to this PR and push. Merging the PR publishes it.

Do not raise `KUBETEE_REGISTRY_MIN_REVISION` in the same step.

## Reproduce

From `captures/registry-g2`:

```bash
python3 -I tools/make_g2_entries.py manifest.json ../../entries <initdata-dir> <out-dir>
python3 -I tools/mutations_g2.py <initdata-dir>
KUBETEE_REGISTRY_VERIFY_X=$(cat test-signed/TEST-KEY.pub.x) python3 -I tools/build_test_signed.py ../../entries ../../public/.well-known/tee-measurements-registry.json <test-key.pem> <out.json>
python3 -I tools/compat_g2.py <out.json> --code kubetee.16=<litellm>/tools/kubetee-litellm-overlay --registry ... --map ... --floor 2 --envelope ...   # see results/compat-g2.txt for the cells
```
