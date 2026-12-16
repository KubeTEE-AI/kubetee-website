#!/usr/bin/env bash
# Offline signing of registry revision 7 (Pierre).
# Every check runs before the key is read; any failure stops the run.
# Nothing is committed, pushed or published here.
#
#   KUBETEE_REGISTRY_VERIFY_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc \
#     captures/registry-v7/tools/sign_v7.sh <expected-commit> <signing-key.pem> <nim-dir>
#
# <expected-commit>: the PR head you reviewed (the full sha from the PR page).
# <nim-dir>: `nim/` of the internal repository at the commit the backends run
#   (its agent-policy/out InitData files and digests.json, and the serving manifests).
# Writes public/.well-known/tee-measurements-registry.json (signed revision 7) and stops.
# Committing that file to the PR and merging to main IS the publication:
# deploy.yml publishes main to https://kubetee.ai on every push.
set -euo pipefail

PY=/opt/homebrew/bin/python3.14          # an interpreter with `cryptography`
PROD_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc   # kubetee-measurements-2026-11-25 public x
V6_TRANSITION=abc34e6541a3a594e45df0a94752266cf1a0fc9cfb7387163d311f2dc9810b81
LIVE_URL=https://kubetee.ai/.well-known/tee-measurements-registry.json
V7=captures/registry-v7
TEST_DOC=$V7/test-signed/tee-measurements-registry.v7.TEST-SIGNED.json

usage="usage: sign_v7.sh <expected-commit> <signing-key.pem> <nim-dir>"
expected=${1:?$usage}
key=${2:?$usage}
nim=$(cd "${3:?$usage}" && pwd)
root=$(git rev-parse --show-toplevel)
cd "$root"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

step() { printf '\n== %s\n' "$*"; }

step "0. signature self-check is mandatory"
[ "${KUBETEE_REGISTRY_VERIFY_X:-}" = "$PROD_X" ] || {
  echo "KUBETEE_REGISTRY_VERIFY_X must be set to the production public x ($PROD_X)"; exit 1; }
"$PY" -c 'import cryptography' || { echo "$PY has no cryptography"; exit 1; }
[ -f "$key" ] || { echo "signing key file not found: $key"; exit 1; }

step "0b. no record is on the manifest's never-sign list"
"$PY" - "$V7/manifest.json" entries <<'PY'
import json, sys
from pathlib import Path
never = {n["mrconfigid"]: n["reason"] for n in json.load(open(sys.argv[1])).get("never_sign", [])}
stop = 0
for path in sorted(Path(sys.argv[2]).glob("*.json")):
    rec = json.loads(path.read_text())
    digest = rec["measurements"].get("mrconfigid", "").removeprefix("hex:")
    if rec.get("status") == "active" and digest in never:
        print(f"DO NOT SIGN: {rec['id']}: {never[digest]}")
        stop = 1
sys.exit(stop)
PY
echo "none"

step "1. worktree is at the reviewed commit and clean"
[ "$(git rev-parse HEAD)" = "$expected" ] || { echo "HEAD $(git rev-parse HEAD) != expected $expected"; exit 1; }
[ -z "$(git status --porcelain)" ] || { git status --short; echo "worktree is not clean"; exit 1; }
echo "HEAD $expected, clean"

step "2. the live registry is still v6 ${V6_TRANSITION:0:8} and equals public/"
"$PY" - "$LIVE_URL" public/.well-known/tee-measurements-registry.json "$V6_TRANSITION" <<'PY'
import hashlib, json, ssl, sys, urllib.request
ctx = ssl.create_default_context(); ctx.minimum_version = ssl.TLSVersion.TLSv1_3
live = urllib.request.urlopen(sys.argv[1], context=ctx, timeout=30).read()
local, want = open(sys.argv[2], "rb").read(), sys.argv[3]
doc = json.loads(live)
assert doc["version"] == 6, f"live version {doc['version']}"
assert doc["chain"]["transition_hash"] == want, f"live transition {doc['chain']['transition_hash']}"
assert hashlib.sha256(live).digest() == hashlib.sha256(local).digest(), "public/ differs from the live registry"
print("live = public/ = v6", want[:8])
PY
cp public/.well-known/tee-measurements-registry.json "$work/published-v6.json"

step "3. regenerate all of entries/ from the published v6, the capture and the InitData, and diff"
(cd "$V7" && "$PY" -I tools/make_v7_entries.py manifest.json ../../public/.well-known/tee-measurements-registry.json "$nim" "$work/entries")
diff -r "$work/entries" entries
echo "entries/ regenerates byte for byte; every active MRCONFIGID = SHA-384 of its InitData = digests.json; images = serving manifests"

step "4. the capture re-verifies: committed collateral, then Intel's current collateral"
mkdir "$work/collateral"
(cd "$V7" && "$PY" -I tools/reverify_v7.py manifest.json "$nim" collateral --offline)
(cd "$V7" && "$PY" -I tools/reverify_v7.py manifest.json "$nim" "$work/collateral")

step "5. sign (builder self-checks chain and signature)"
"$PY" scripts/build-tee-measurements-registry.py \
  --entries-dir entries \
  --previous public/.well-known/tee-measurements-registry.json \
  --signing-key-file "$key" \
  --out "$work/signed.json" | tee "$work/build.log"
grep -q '^registry signature self-check: VERIFIED$' "$work/build.log" || { echo "no signature self-check"; exit 1; }
grep -q '^registry chain self-check: VERIFIED$' "$work/build.log" || { echo "no chain self-check"; exit 1; }

step "6. signed records equal the reviewed TEST-signed records; revision 6's records are unchanged"
"$PY" - "$work/signed.json" "$TEST_DOC" "$work/published-v6.json" "$V6_TRANSITION" <<'PY'
import json, sys
signed, test, v6 = (json.load(open(p)) for p in sys.argv[1:4])
want = sys.argv[4]
assert "test_only" not in signed, "the real document must not carry the TEST marker"
assert signed["records"] == test["records"], "records differ from the reviewed TEST-signed build"
assert signed["version"] == 7 and signed["chain"]["previous_transition_hash"] == want
assert signed["chain"]["previous_version"] == 6
by_id = {r["id"]: r for r in signed["records"]}
assert len(by_id) == len(signed["records"]) == 10, sorted(by_id)
for old in v6["records"]:
    assert by_id.get(old["id"]) == old, f"revision 6 record {old['id']} changed or is missing"
new = sorted(set(by_id) - {r["id"] for r in v6["records"]})
assert len(new) == 1 and by_id[new[0]]["status"] == "active", f"expected one added, active record: {new}"
added = new[0]
assert signed["policy"] == v6["policy"], "policy differs from revision 6"
active = sorted(r["id"] for r in signed["records"] if r["status"] == "active")
retired = sorted(r["id"] for r in signed["records"] if r["status"] == "retired")
assert len(active) == 6 and len(retired) == 4, (active, retired)
print("10 records (6 active, 4 retired), identical to the TEST build; revision 6's 9 records unchanged;")
print("version 7; chained to v6", want[:8])
for rid in active:
    print("  active ", rid, "(added)" if rid == added else "")
for rid in retired:
    print("  retired", rid)
PY
cp "$work/signed.json" public/.well-known/tee-measurements-registry.json

step "done: public/.well-known/tee-measurements-registry.json is the signed revision 7 (NOT published)"
echo "Publishing = committing this file to the PR and merging to main (deploy.yml publishes main)."
echo "Do not raise KUBETEE_REGISTRY_MIN_REVISION in the same step."
