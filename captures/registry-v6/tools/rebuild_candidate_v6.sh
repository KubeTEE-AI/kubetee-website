#!/usr/bin/env bash
# Rebuild everything that follows from manifest.json and ../../entries: the
# TEST-signed candidate (a new throwaway key each time, deleted on exit), the
# mutation and re-verification results, and the Rust test's case list.
# Run from captures/registry-v6, after tools/recapture_v6.sh.
#
#   tools/rebuild_candidate_v6.sh <nim-dir>
#
# The gateway matrix (tools/run_compat_v6.sh) and the Rust test need other
# checkouts and are run separately: README, Reproduce.
set -euo pipefail

PY=${PY:-/opt/homebrew/bin/python3.14}   # an interpreter with `cryptography`
nim=$(cd "${1:?usage: tools/rebuild_candidate_v6.sh <nim-dir>}" && pwd)
published=../../public/.well-known/tee-measurements-registry.json
[ -f manifest.json ] && [ -f tools/make_v6_entries.py ] || { echo "run from captures/registry-v6"; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

step() { printf '\n== %s\n' "$*"; }

step "1. entries/ is what make_v6_entries.py writes"
"$PY" -I tools/make_v6_entries.py manifest.json "$published" "$nim" "$work/entries" >/dev/null
diff -r "$work/entries" ../../entries
echo "entries/ regenerates byte for byte"

step "2. TEST-signed candidate with a new throwaway key"
"$PY" -I - "$work/test-key.pem" test-signed/TEST-KEY.pub.x <<'PY'
import base64, os, sys
from cryptography.hazmat.primitives import serialization as s
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
key = Ed25519PrivateKey.generate()
fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
os.write(fd, key.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()))
os.close(fd)
x = key.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw)
open(sys.argv[2], "w").write(base64.urlsafe_b64encode(x).rstrip(b"=").decode() + "\n")
PY
KUBETEE_REGISTRY_VERIFY_X=$(cat test-signed/TEST-KEY.pub.x) "$PY" -I tools/build_test_signed.py \
  ../../entries "$published" "$work/test-key.pem" test-signed/tee-measurements-registry.v6.TEST-SIGNED.json
rm -f "$work/test-key.pem"

step "3. generator mutation suite"
"$PY" -I tools/mutations_v6.py "$nim" > results/mutation-tests.txt || { tail -5 results/mutation-tests.txt; exit 1; }
tail -1 results/mutation-tests.txt

step "4. the capture re-verifies: committed collateral, then Intel's current collateral"
mkdir "$work/collateral"
"$PY" -I tools/reverify_v6.py manifest.json "$nim" collateral --offline | tee results/reverify-offline.txt
"$PY" -I tools/reverify_v6.py manifest.json "$nim" "$work/collateral" | tee results/reverify-fresh-collateral.txt

step "5. case list of the Rust test"
"$PY" -I tools/make_rust_cases.py manifest.json test-signed/tee-measurements-registry.v6.TEST-SIGNED.json "$published" \
  > tools/rust-cases-v6.json
"$PY" -I -c 'import json, sys; print(len(json.load(open(sys.argv[1]))), "cases")' tools/rust-cases-v6.json

step "done"
echo "Still to run: tools/run_compat_v6.sh and the Rust test (README, Reproduce)."
