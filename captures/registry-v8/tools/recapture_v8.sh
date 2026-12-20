#!/usr/bin/env bash
# Take the added record's capture again and rewrite entries/ from it.
# Run from captures/registry-v8 after the backend was redeployed (new image, new
# InitData): nothing in the tools or in manifest.json needs an edit, because the
# expected MRCONFIGID, the image and the record id are read from <nim-dir>.
# recapture_v7.sh plus two checks: the response came from the gateway row the
# manifest names (`require_litellm_model_id_prefix`; least-busy routing picks
# either Kimi row, so each attempt starts 3 nonce-less requests first and retries
# up to 10 times, a minute apart), and the quote's RTMR1 differs from the kept
# 4.4.0 Kimi record's (else the request reached a 4.4.0 guest).
#
#   tools/recapture_v8.sh <nim-dir> [<gateway-base-url> [<ENV_NAME_OF_KEY>]]
#
# <nim-dir>: `nim/` of the internal repository at the commit the backend runs
#   (agent-policy/out/digests.json, the InitData files, the serving manifests).
# <gateway-base-url>: default https://staging-llm.kubetee.ai
# <ENV_NAME_OF_KEY>: the environment variable that holds the gateway API key,
#   default LITELLM_STAGING_API_KEY. Load it in a subshell; it is never printed.
#
# Steps, each one fatal:
#   1. read the expected MRCONFIGID, image and record id from <nim-dir>;
#   2. one normal client request with a fresh X-KubeTEE-Nonce through the gateway
#      (no backend pod is contacted; the gateway allows one fresh mint a minute);
#   3. verify the evidence against Intel's current collateral, with the InitData;
#   4. the quote's MRCONFIGID must be the one digests.json names: otherwise the
#      backend does not run what <nim-dir> describes, and nothing is changed;
#   5. replace the record's capture in source-captures/ and collateral/, point
#      manifest.json at it, and rewrite ../../entries with make_v8_entries.py.
# Then run tools/rebuild_candidate_v8.sh <nim-dir> (TEST-signed candidate, suites).
set -euo pipefail

PY=${PY:-/opt/homebrew/bin/python3.14}   # an interpreter with `cryptography`
usage="usage: tools/recapture_v8.sh <nim-dir> [<gateway-base-url> [<ENV_NAME_OF_KEY>]]"
nim=$(cd "${1:?$usage}" && pwd)
gateway=${2:-https://staging-llm.kubetee.ai}
key_env=${3:-LITELLM_STAGING_API_KEY}
published=../../public/.well-known/tee-measurements-registry.json
[ -f manifest.json ] && [ -f tools/make_v8_entries.py ] || { echo "run from captures/registry-v8"; exit 1; }
[ -n "$(printenv "$key_env" || true)" ] || { echo "$key_env is not set in the environment"; exit 1; }
"$PY" -c 'import cryptography' || { echo "$PY has no cryptography"; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

step() { printf '\n== %s\n' "$*"; }

step "1. what <nim-dir> says the backend runs"
"$PY" -I tools/make_v8_entries.py manifest.json "$published" "$nim" --print-expected | tee "$work/expected.json"
"$PY" -I - manifest.json "$work/expected.json" "$work" <<'PY'
import json, sys
m, want, work = json.load(open(sys.argv[1])), json.load(open(sys.argv[2])), sys.argv[3]
assert len(m["add"]) == len(want) == 1, "this script re-captures one added record"
item = m["add"][0]
open(f"{work}/spec.json", "w").write(json.dumps(dict(item["capture_request"], label=item["label"])))
open(f"{work}/policy", "w").write(item["initdata_policy"])
open(f"{work}/padding", "w").write(str(item["accept_zero_padding"]))
open(f"{work}/model", "w").write(item["gateway_model"])
open(f"{work}/row", "w").write(item["require_litellm_model_id_prefix"])
PY
policy=$(cat "$work/policy"); padding=$(cat "$work/padding"); model=$(cat "$work/model"); row=$(cat "$work/row")

step "2. one request with a fresh nonce through $gateway"
"$PY" -I tools/capture_v8.py "$gateway" "$key_env" "$work/raw" "$work/spec.json" --max-attempts 10 --want-platforms 1 \
  --want-model-id "$row" --fillers 3
raw=$(find "$work/raw" -mindepth 1 -maxdepth 1 -type d | head -1)
[ -n "$raw" ] || { echo "no evidence was captured"; exit 1; }
nonce=$("$PY" -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["request"]["x-kubetee-nonce"])' "$raw/headers.json")

step "3. verify against Intel's current collateral"
mkdir "$work/collateral"
"$PY" -I tools/verify_tdx_capture.py "$raw/envelope.json" "$nonce" "$work/collateral" "$raw/verification.json" \
  --initdata-toml "$nim/agent-policy/out/$policy.initdata.toml" --accept-zero-padding "$padding" | tail -4

step "4. the quote's MRCONFIGID is the one digests.json names"
"$PY" -I - "$raw/verification.json" "$work/expected.json" <<'PY'
import json, sys
v, want = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))[0]
got = v["registers"]["mrconfigid"]
assert v["verdict"] == "PASS", v["verdict"]
assert got == want["mrconfigid"], (
    f"the backend's quote has MRCONFIGID {got[:8]}, digests.json names {want['mrconfigid'][:8]}: "
    "the backend does not run what <nim-dir> describes; nothing was changed")
print("MRCONFIGID", got[:8], "=", "digests.json; TCB", v["tcb_status"], v["qe_tcb_status"], v["tdx_module_status"])
PY
"$PY" -I - "$raw/verification.json" "$published" <<'PY'
import json, sys
v, doc = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
old = [r for r in doc["records"] if r["id"] == "kimi-k3.1-pro-mtls-evidence-freshgpu-3117f580-20261127-initdata-ed5d68f2"]
assert len(old) == 1, "the kept 4.4.0 Kimi record is not in the published document"
assert v["registers"]["rtmr1"] != old[0]["measurements"]["rtmr1"].removeprefix("hex:"), \
    "RTMR1 equals the 4.4.0 record's: the request reached a 4.4.0 guest; nothing was changed"
print("RTMR1", v["registers"]["rtmr1"][:8], "differs from the 4.4.0 record's")
PY

step "5. replace the capture, the collateral, the manifest entry and entries/"
name=$(basename "$raw")
"$PY" -I - manifest.json "$name" <<'PY'
import json, shutil, sys
from pathlib import Path
path, name = Path(sys.argv[1]), sys.argv[2]
m = json.loads(path.read_text())
item = m["add"][0]
for old in item["captures"]:
    shutil.rmtree(path.parent / old["dir"], ignore_errors=True)
item["captures"] = [{"dir": f"source-captures/{name}", "node": item["node"],
                     "accept_zero_padding": item["accept_zero_padding"]}]
path.write_text(json.dumps(m, indent=2) + "\n")
PY
"$PY" -I tools/export_capture.py "$raw" "$model" "source-captures/$name"
rm -rf collateral && cp -R "$work/collateral" collateral
"$PY" -I tools/make_v8_entries.py manifest.json "$published" "$nim" "$work/entries"
"$PY" -I - "$work/entries" ../../entries <<'PY'
import shutil, sys
from pathlib import Path
new, entries = Path(sys.argv[1]), Path(sys.argv[2])
for old in entries.glob("*.json"):
    if not (new / old.name).exists():
        old.unlink()
        print("removed", old.name)
for f in new.glob("*.json"):
    if not (entries / f.name).exists() or (entries / f.name).read_bytes() != f.read_bytes():
        print("wrote  ", f.name)
    shutil.copyfile(f, entries / f.name)
PY

step "done: source-captures/$name"
echo "Next: tools/rebuild_candidate_v8.sh $nim"
echo "Then tools/run_compat_v8.sh and the Rust test (README, Reproduce), and update the README's figures."
