#!/usr/bin/env bash
# Offline signing of registry revision 4: the old and the new backend InitData (Pierre).
# Every check runs before the key is touched; any failure stops the run.
# Nothing is committed, pushed or published here.
#
#   KUBETEE_REGISTRY_VERIFY_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc \
#     captures/registry-g2/tools/sign_g2.sh <expected-commit> <signing-key.pem> <initdata-dir>
#
# <expected-commit>: the PR head you reviewed (the full sha from the PR page).
# <initdata-dir>: a directory holding kimi-k3-1-pro.initdata.toml and
#   mimo-v2-6-pro-dallas.initdata.toml exactly as the backends will run them
#   (nim/agent-policy/out in the internal repository at the commit the backends will run).
# Writes public/.well-known/tee-measurements-registry.json (signed revision 4) and stops.
# Committing that file to the PR and merging to main IS the publication:
# deploy.yml publishes main to https://kubetee.ai on every push.
set -euo pipefail

PY=/opt/homebrew/bin/python3.14          # an interpreter with `cryptography`
PROD_X=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc   # kubetee-measurements-2026-11-25 public x
V3_TRANSITION=d1af6b46ce1517bdaacd9c07c97939086086c2c74abfa67d341aa0ba38985b14
LIVE_URL=https://kubetee.ai/.well-known/tee-measurements-registry.json
TEST_DOC=captures/registry-g2/test-signed/tee-measurements-registry.v4-g2.TEST-SIGNED.json

usage="usage: sign_g2.sh <expected-commit> <signing-key.pem> <initdata-dir>"
expected=${1:?$usage}
key=${2:?$usage}
initdata=${3:?$usage}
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

step "2. regenerate the two new entries from the captures and the InitData, and diff"
mkdir "$work/v3" "$work/new"
for f in entries/*.json; do case "$f" in *-initdata-*) ;; *) cp "$f" "$work/v3/" ;; esac; done
(cd captures/registry-g2 && "$PY" -I tools/make_g2_entries.py manifest.json "$work/v3" "$initdata" "$work/new")
for f in "$work"/new/*.json; do cmp "$f" "entries/$(basename "$f")"; done
[ "$(ls entries/*-initdata-*.json | wc -l)" -eq 2 ] && [ "$(ls "$work"/new/*.json | wc -l)" -eq 2 ] || {
  echo "expected exactly 2 new entries"; exit 1; }
echo "entries/ regenerates byte for byte; MRCONFIGID = SHA-384 of each InitData"

step "3. the v3 entries are the published v3 records, unchanged"
"$PY" - "$work/v3" public/.well-known/tee-measurements-registry.json <<'PY'
import importlib.util, json, sys, argparse
spec = importlib.util.spec_from_file_location("b", "scripts/build-tee-measurements-registry.py")
b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)
mine = b.load_entries(argparse.Namespace(entry=None, entries_dir=sys.argv[1]))
assert mine == json.load(open(sys.argv[2]))["records"], "entries/ (v3 part) differs from the published v3 records"
print(f"{len(mine)} v3 records identical to the published ones")
PY

step "4. the live registry is still v3 ${V3_TRANSITION:0:8} and equals public/"
"$PY" - "$LIVE_URL" public/.well-known/tee-measurements-registry.json "$V3_TRANSITION" <<'PY'
import hashlib, json, ssl, sys, urllib.request
ctx = ssl.create_default_context(); ctx.minimum_version = ssl.TLSVersion.TLSv1_3
live = urllib.request.urlopen(sys.argv[1], context=ctx, timeout=30).read()
local, want = open(sys.argv[2], "rb").read(), sys.argv[3]
doc = json.loads(live)
assert doc["version"] == 3, f"live version {doc['version']}"
assert doc["chain"]["transition_hash"] == want, f"live transition {doc['chain']['transition_hash']}"
assert hashlib.sha256(live).digest() == hashlib.sha256(local).digest(), "public/ differs from the live registry"
print("live = public/ = v3", want[:8])
PY

step "5. sign (builder self-checks chain and signature)"
"$PY" scripts/build-tee-measurements-registry.py \
  --entries-dir entries \
  --previous public/.well-known/tee-measurements-registry.json \
  --signing-key-file "$key" \
  --out "$work/signed.json" | tee "$work/build.log"
grep -q '^registry signature self-check: VERIFIED$' "$work/build.log" || { echo "no signature self-check"; exit 1; }
grep -q '^registry chain self-check: VERIFIED$' "$work/build.log" || { echo "no chain self-check"; exit 1; }

step "6. signed records equal the reviewed TEST-signed records"
"$PY" - "$work/signed.json" "$TEST_DOC" "$V3_TRANSITION" <<'PY'
import json, sys
signed, test, want = json.load(open(sys.argv[1])), json.load(open(sys.argv[2])), sys.argv[3]
assert "test_only" not in signed, "the real document must not carry the TEST marker"
assert signed["records"] == test["records"], "records differ from the reviewed TEST-signed build"
assert signed["version"] == 4 and signed["chain"]["previous_transition_hash"] == want
assert len(signed["records"]) == 5 and all(r["status"] == "active" for r in signed["records"])
print("5 active records, identical to the TEST build; version 4; chained to v3", want[:8])
PY
cp "$work/signed.json" public/.well-known/tee-measurements-registry.json

step "done: public/.well-known/tee-measurements-registry.json is the signed revision 4 (NOT published)"
echo "Publishing = committing this file to the PR and merging to main (deploy.yml publishes main)."
echo "Do not raise KUBETEE_REGISTRY_MIN_REVISION in the same step."
