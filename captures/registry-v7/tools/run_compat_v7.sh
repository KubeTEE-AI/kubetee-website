#!/usr/bin/env bash
# The gateway matrix of results/compat-v7.{txt,json}. Run from captures/registry-v7.
#
#   tools/run_compat_v7.sh <python> <gateway-overlay-dir> <production-map.json> <staging-map.json>
#
# <python>: an interpreter with pydantic and cryptography (the overlay imports them).
# <gateway-overlay-dir>: tools/kubetee-litellm-overlay of KubeTEE-AI/litellm
#   `kubetee-prod` at the commit the gateways run (staging kubetee.30 at the
#   time of writing; name the train in the result).
# <production-map.json>, <staging-map.json>: the KUBETEE_BACKEND_ACCEPTED_MRCONFIGIDS
#   values of the two gateways (fleet repository main at the time of the run). The
#   staging map lists the REAX-1.5 backend (fleet-kubetee#279); the production
#   map does not yet.
#
# The `api_base` of each Dallas backend is read from the staging map by its
# MRCONFIGID, so the per-backend lookup is exercised with the real keys. The
# added record's MRCONFIGID and capture are read from the candidate and the
# manifest: after a new capture this script runs unchanged, once the staging
# map lists the new digest.
set -euo pipefail
PY=$1; CODE=$2; PROD_MAP=$(cat "$3"); STAGING_MAP=$(cat "$4")

K39=https://kimi-k3-1-pro39.eu-lu-luxembourg-133.inference.kubetee.ai:443/v1
K40=https://kimi-k3-1-pro.eu-lu-luxembourg-133.inference.kubetee.ai:443/v1
MIMO=https://mimo-v2-6-pro.na-us-dallas-132.inference.kubetee.ai:443/v1
OLD=0484a58e5927efd31bf871c74bcc9f1768f4335bb92340176989b3c5b320f9341d772b9e3e9c4fe4d824613cc19e6e0b
KIMI=ed5d68f2999a99e0df9a1537c756feab06bd6ba613e771668d6bc6f88f5c963354979cee3acd0616c8d7540a58cc5399
REAX=9d3de4f4db7b0da53e15959f850712582f284504dcb5c3f6be81b1505a36ab5aa84d98614d4ae475892238478799965b
HIMG=0ea758e8a14e4be5b192fea02f1d29629863e58e92dffee22566a3994a8821cb78bface1dda3e07ebc097024b105f972
HVID=46cd305957baf63e8718ff9041701add46cc96054278137b3a262a805761fb7daa37b4fc53a983ba74f9b8ba0135816a
CANARY=69a50a27bb74ce87e2d4522d22bed1fcd2588a6f13df2eb1354e31137ed9fc0bb0ebee80ec8dc34668034be9b8734be5
C5=../registry-v5/source-captures; C6=../registry-v6/source-captures; G2=../registry-g2/source-captures
DSK=27ce8887fb45efd799550d46c0b4aa52df859b00f90db7786fd3c3feced1baf7308ddc11e5a84825e6341f22941444ad
TEST_DOC=test-signed/tee-measurements-registry.v7.TEST-SIGNED.json
# The added record: its MRCONFIGID from the candidate, its capture from the manifest.
RX15=$("$PY" -I -c "
import json, sys
old = {r['id'] for r in json.load(open(sys.argv[2]))['records']}
added = [r for r in json.load(open(sys.argv[1]))['records'] if r['id'] not in old]
assert len(added) == 1, 'one added record expected'
print(added[0]['initdata']['sha384'])" "$TEST_DOC" ../../public/.well-known/tee-measurements-registry.json)
NEW=$("$PY" -I -c "
import json, sys
print(json.load(open(sys.argv[1]))['add'][0]['captures'][0]['dir'])" manifest.json)/envelope.json

host_of() {  # the one staging-map key that accepts this MRCONFIGID (it may accept others too)
  "$PY" -I -c "
import json, sys
hosts = [h for h, digests in json.loads(sys.argv[1]).items() if sys.argv[2] in digests]
assert len(hosts) == 1, f'{len(hosts)} staging-map keys accept {sys.argv[2][:8]}'
print(f'https://{hosts[0]}:443/v1')" "$STAGING_MAP" "$1"
}
RX=$(host_of "$REAX"); HI=$(host_of "$HIMG"); HV=$(host_of "$HVID"); DS=$(host_of "$DSK"); R15=$(host_of "$RX15")
PLUS_MAP=$("$PY" -I -c "
import json, sys
production, staging = json.loads(sys.argv[1]), json.loads(sys.argv[2])
production.update({h: [sys.argv[3]] for h, d in staging.items() if sys.argv[3] in d})
print(json.dumps(production, separators=(',', ':')))" "$PROD_MAP" "$STAGING_MAP" "$RX15")

"$PY" -I tools/compat_v7.py results/compat-v7.json \
  --code "gateway=$CODE" \
  --registry v6-live=../../public/.well-known/tee-measurements-registry.json=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc \
  --registry "v7-TEST=$TEST_DOC=$(cat test-signed/TEST-KEY.pub.x)" \
  --map "production-main=$PROD_MAP" --map "staging-main=$STAGING_MAP" \
  --map "production-plus-reax-1.5=$PLUS_MAP" --map unset=- --floor 2 \
  --envelope "reax-1.5=$NEW=$R15" \
  --envelope "deepseek-1214=$C6/deepseek-v4-1-flash-1214-20261215T063845Z/envelope.json=$DS" \
  --envelope "kimi-lu39=$C5/kimi-k3-1-pro-lu-b300-39-20261210T175827Z/envelope.json=$K39" \
  --envelope "kimi-lu40=$C5/kimi-k3-1-pro-lu-b300-40-20261210T180433Z/envelope.json=$K40" \
  --envelope "reax=$C5/reax-1-4-20261210T175724Z/envelope.json=$RX" \
  --envelope "h3-image=$C5/minimax-h3-image-20261210T175747Z/envelope.json=$HI" \
  --envelope "h3-video=$C5/minimax-h3-20261210T180112Z/envelope.json=$HV" \
  --envelope "reax-1.5-at-reax-1.4-host=$NEW=$RX" \
  --envelope "reax-1.5-with-reax-1.4-cfg=$NEW=$R15=$REAX" \
  --envelope "reax-1.5-with-canary-cfg=$NEW=$R15=$CANARY" \
  --envelope "reax-1.5-with-old-cfg=$NEW=$R15=$OLD" \
  --envelope "reax-1.4-with-reax-1.5-cfg=$C5/reax-1-4-20261210T175724Z/envelope.json=$RX=$RX15" \
  --envelope "kimi-with-reax-1.5-cfg=$C5/kimi-k3-1-pro-lu-b300-40-20261210T180433Z/envelope.json=$K40=$RX15" \
  --envelope "deepseek-with-reax-1.5-cfg=$C6/deepseek-v4-1-flash-1214-20261215T063845Z/envelope.json=$DS=$RX15" \
  --envelope "kimi-old-initdata=$G2/kimi-k3-1-pro-20261208T170016Z/envelope.json=$K40" \
  --envelope "mimo-old-initdata=$G2/mimo-v2-6-pro-20261208T170855Z/envelope.json=$MIMO"
