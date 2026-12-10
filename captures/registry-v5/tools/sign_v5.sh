#!/usr/bin/env bash
# Offline signing of registry revision 5 (Pierre).
# Every check runs before the key is read; any failure stops the run.
# Nothing is committed, pushed or published here.
#
#   KUBETEE_REGISTRY_VERIFY_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc \
#     captures/registry-v5/tools/sign_v5.sh <expected-commit> <signing-key.pem> <nim-dir>
#
# <expected-commit>: the PR head you reviewed (the full sha from the PR page).
# <nim-dir>: `nim/` of the internal repository at the commit the backends run
#   (its agent-policy/out InitData files and digests.json, and the serving manifests).
# Writes public/.well-known/tee-measurements-registry.json (signed revision 5) and stops.
# Committing that file to the PR and merging to main IS the publication:
# deploy.yml publishes main to https://kubetee.ai on every push.
set -euo pipefail

PY=/opt/homebrew/bin/python3.14          # an interpreter with `cryptography`
PROD_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc   # kubetee-measurements-2026-11-25 public x
V4_TRANSITION=45aec84e41a25a873867cf1b7a7b8f01c5365969d9cc57c1f084de104d4181c5
LIVE_URL=https://kubetee.ai/.well-known/tee-measurements-registry.json
V5=captures/registry-v5
TEST_DOC=$V5/test-signed/tee-measurements-registry.v5.TEST-SIGNED.json

usage="usage: sign_v5.sh <expected-commit> <signing-key.pem> <nim-dir>"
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

step "1. worktree is at the reviewed commit and clean"
[ "$(git rev-parse HEAD)" = "$expected" ] || { echo "HEAD $(git rev-parse HEAD) != expected $expected"; exit 1; }
[ -z "$(git status --porcelain)" ] || { git status --short; echo "worktree is not clean"; exit 1; }
echo "HEAD $expected, clean"

step "2. the live registry is still v4 ${V4_TRANSITION:0:8} and equals public/"
"$PY" - "$LIVE_URL" public/.well-known/tee-measurements-registry.json "$V4_TRANSITION" <<'PY'
import hashlib, json, ssl, sys, urllib.request
ctx = ssl.create_default_context(); ctx.minimum_version = ssl.TLSVersion.TLSv1_3
live = urllib.request.urlopen(sys.argv[1], context=ctx, timeout=30).read()
local, want = open(sys.argv[2], "rb").read(), sys.argv[3]
doc = json.loads(live)
assert doc["version"] == 4, f"live version {doc['version']}"
assert doc["chain"]["transition_hash"] == want, f"live transition {doc['chain']['transition_hash']}"
assert hashlib.sha256(live).digest() == hashlib.sha256(local).digest(), "public/ differs from the live registry"
print("live = public/ = v4", want[:8])
PY

step "3. regenerate all of entries/ from the published v4, the captures and the InitData, and diff"
(cd "$V5" && "$PY" -I tools/make_v5_entries.py manifest.json ../../public/.well-known/tee-measurements-registry.json "$nim" "$work/entries")
diff -r "$work/entries" entries
echo "entries/ regenerates byte for byte; every MRCONFIGID = SHA-384 of its InitData = digests.json; images = serving manifests"

step "4. every capture re-verifies: committed collateral, then Intel's current collateral"
mkdir "$work/collateral"
(cd "$V5" && "$PY" -I tools/reverify_v5.py manifest.json "$nim" collateral --offline)
(cd "$V5" && "$PY" -I tools/reverify_v5.py manifest.json "$nim" "$work/collateral")

step "5. sign (builder self-checks chain and signature)"
"$PY" scripts/build-tee-measurements-registry.py \
  --entries-dir entries \
  --previous public/.well-known/tee-measurements-registry.json \
  --signing-key-file "$key" \
  --out "$work/signed.json" | tee "$work/build.log"
grep -q '^registry signature self-check: VERIFIED$' "$work/build.log" || { echo "no signature self-check"; exit 1; }
grep -q '^registry chain self-check: VERIFIED$' "$work/build.log" || { echo "no chain self-check"; exit 1; }

step "6. signed records equal the reviewed TEST-signed records"
"$PY" - "$work/signed.json" "$TEST_DOC" "$V4_TRANSITION" <<'PY'
import json, sys
signed, test, want = json.load(open(sys.argv[1])), json.load(open(sys.argv[2])), sys.argv[3]
assert "test_only" not in signed, "the real document must not carry the TEST marker"
assert signed["records"] == test["records"], "records differ from the reviewed TEST-signed build"
assert signed["version"] == 5 and signed["chain"]["previous_transition_hash"] == want
active = sorted(r["id"] for r in signed["records"] if r["status"] == "active")
retired = sorted(r["id"] for r in signed["records"] if r["status"] == "retired")
assert len(signed["records"]) == 8 and len(active) == 4 and len(retired) == 4, (active, retired)
assert not any(r["model"] == "xiaomi/mimo-v2.6-pro" for r in signed["records"] if r["status"] == "active")
print("8 records (4 active, 4 retired), identical to the TEST build; version 5; chained to v4", want[:8])
for rid in active:
    print("  active ", rid)
for rid in retired:
    print("  retired", rid)
PY
cp "$work/signed.json" public/.well-known/tee-measurements-registry.json

step "done: public/.well-known/tee-measurements-registry.json is the signed revision 5 (NOT published)"
echo "Publishing = committing this file to the PR and merging to main (deploy.yml publishes main)."
echo "Do not raise KUBETEE_REGISTRY_MIN_REVISION in the same step."
