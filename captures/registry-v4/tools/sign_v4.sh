#!/usr/bin/env bash
# Offline signing of registry v4 (Pierre). Every check runs before the key is touched,
# and any failure stops the run. Nothing is committed, pushed or published here.
#
#   KUBETEE_REGISTRY_VERIFY_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc \
#     captures/registry-v4/tools/sign_v4.sh <expected-commit> <signing-key.pem>
#
# <expected-commit>: the PR head you reviewed (the full sha from the PR page).
# Writes public/.well-known/tee-measurements-registry.json (signed v4) and stops.
# Committing that file to the PR and merging to main IS the publication:
# deploy.yml publishes main to https://kubetee.ai on every push.
set -euo pipefail

PY=/opt/homebrew/bin/python3.14          # an interpreter with `cryptography`
PROD_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc   # kubetee-measurements-2026-11-25 public x
V3_TRANSITION=d1af6b46ce1517bdaacd9c07c97939086086c2c74abfa67d341aa0ba38985b14
LIVE_URL=https://kubetee.ai/.well-known/tee-measurements-registry.json

expected=${1:?usage: sign_v4.sh <expected-commit> <signing-key.pem>}
key=${2:?usage: sign_v4.sh <expected-commit> <signing-key.pem>}
root=$(git rev-parse --show-toplevel)
cd "$root"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

step() { printf '\n== %s\n' "$*"; }

step "0. signature self-check is mandatory"
[ "${KUBETEE_REGISTRY_VERIFY_X:-}" = "$PROD_X" ] || {
  echo "KUBETEE_REGISTRY_VERIFY_X must be set to the production public x ($PROD_X)"; exit 1; }
"$PY" -c 'import cryptography' || { echo "$PY has no cryptography"; exit 1; }

step "1. worktree is at the reviewed commit and clean"
[ "$(git rev-parse HEAD)" = "$expected" ] || { echo "HEAD $(git rev-parse HEAD) != expected $expected"; exit 1; }
[ -z "$(git status --porcelain)" ] || { git status --short; echo "worktree is not clean"; exit 1; }
echo "HEAD $expected, clean"

step "2. regenerate entries/ from the captures and diff"
(cd captures/registry-v4 && "$PY" -I tools/make_v4_entries.py manifest.json ../../entries "$work/entries" >/dev/null)
diff -r "$work/entries" captures/registry-v4/entries
echo "entries/ regenerates byte for byte"

step "3. re-verify every capture against Intel's current collateral"
mkdir "$work/collateral"
(cd captures/registry-v4 && "$PY" -I tools/reverify_captures.py manifest.json "$work/collateral")

step "4. the live registry is still v3 ${V3_TRANSITION:0:8} and equals public/"
curl -fsS --proto =https --tlsv1.2 -m 30 "$LIVE_URL" -o "$work/live.json"
"$PY" - "$work/live.json" public/.well-known/tee-measurements-registry.json "$V3_TRANSITION" <<'PY'
import hashlib, json, sys
live, local, want = open(sys.argv[1], "rb").read(), open(sys.argv[2], "rb").read(), sys.argv[3]
doc = json.loads(live)
assert doc["version"] == 3, f"live version {doc['version']}"
assert doc["chain"]["transition_hash"] == want, f"live transition {doc['chain']['transition_hash']}"
assert hashlib.sha256(live).digest() == hashlib.sha256(local).digest(), "public/ differs from the live registry"
print("live = public/ = v3", want[:8])
PY

step "5. sign (builder self-checks chain and signature)"
"$PY" scripts/build-tee-measurements-registry.py \
  --entries-dir captures/registry-v4/entries \
  --previous public/.well-known/tee-measurements-registry.json \
  --signing-key-file "$key" \
  --out "$work/signed.json" | tee "$work/build.log"
grep -q '^registry signature self-check: VERIFIED$' "$work/build.log" || { echo "no signature self-check"; exit 1; }
grep -q '^registry chain self-check: VERIFIED$' "$work/build.log" || { echo "no chain self-check"; exit 1; }

step "6. signed records equal the reviewed TEST-signed records"
"$PY" - "$work/signed.json" captures/registry-v4/test-signed/tee-measurements-registry.v4.TEST-SIGNED.json "$V3_TRANSITION" <<'PY'
import json, sys
signed, test, want = json.load(open(sys.argv[1])), json.load(open(sys.argv[2])), sys.argv[3]
assert "test_only" not in signed, "the real document must not carry the TEST marker"
assert signed["records"] == test["records"], "records differ from the reviewed TEST-signed build"
assert signed["version"] == 4 and signed["chain"]["previous_transition_hash"] == want
print("records identical; version 4; chained to v3", want[:8])
PY
cp "$work/signed.json" public/.well-known/tee-measurements-registry.json

step "done: public/.well-known/tee-measurements-registry.json is the signed v4 (NOT published)"
echo "Publishing = committing this file to PR #42 and merging to main (deploy.yml publishes main)."
echo "Do not raise KUBETEE_REGISTRY_MIN_REVISION in the same step."
