#!/usr/bin/env bash
# The gateway matrix of results/compat-v5.{txt,json}. Run from captures/registry-v5.
#
#   tools/run_compat_v5.sh <python> <kubetee.17-overlay-dir> <kubetee.18-overlay-dir> <production-map.json>
#
# <python>: an interpreter with pydantic and cryptography (the overlay imports them).
# <kubetee.N-overlay-dir>: tools/kubetee-litellm-overlay of KubeTEE-AI/litellm at the
#   train commit (kubetee.17 a756e12a9a6, kubetee.18 246143f36df).
# <production-map.json>: the production KUBETEE_BACKEND_ACCEPTED_MRCONFIGIDS value
#   (fleet-kubetee main at the time of the run).
set -euo pipefail
PY=$1; CODE17=$2; CODE18=$3; PROD_MAP=$(cat "$4")

K39=https://kimi-k3-1-pro39.eu-lu-luxembourg-133.inference.kubetee.ai:443/v1
K40=https://kimi-k3-1-pro.eu-lu-luxembourg-133.inference.kubetee.ai:443/v1
MIMO=https://mimo-v2-6-pro.na-us-dallas-132.inference.kubetee.ai:443/v1
RX=https://reax-1-4.backend.invalid:443
HI=https://minimax-h3-image.backend.invalid:443/v1
HV=https://minimax-h3.backend.invalid:443/v1
OLD=0484a58e5927efd31bf871c74bcc9f1768f4335bb92340176989b3c5b320f9341d772b9e3e9c4fe4d824613cc19e6e0b
MIMON=e76d27ac08cc7059d6bbd698851ee16a3e7de37ece1242787f7fe9ad143363184b802f654a220035430a92f7f91fe63e
REAX=9d3de4f4db7b0da53e15959f850712582f284504dcb5c3f6be81b1505a36ab5aa84d98614d4ae475892238478799965b
HIMG=0ea758e8a14e4be5b192fea02f1d29629863e58e92dffee22566a3994a8821cb78bface1dda3e07ebc097024b105f972
HVID=46cd305957baf63e8718ff9041701add46cc96054278137b3a262a805761fb7daa37b4fc53a983ba74f9b8ba0135816a
CANARY=69a50a27bb74ce87e2d4522d22bed1fcd2588a6f13df2eb1354e31137ed9fc0bb0ebee80ec8dc34668034be9b8734be5
SRC=source-captures; G2=../registry-g2/source-captures
NEW_MAP=$("$PY" -I -c "
import json, sys
m = json.loads(sys.argv[1])
m.update({'reax-1-4.backend.invalid': [sys.argv[2]], 'minimax-h3-image.backend.invalid': [sys.argv[3]],
          'minimax-h3.backend.invalid': [sys.argv[4]]})
print(json.dumps(m, separators=(',', ':')))" "$PROD_MAP" "$REAX" "$HIMG" "$HVID")

"$PY" -I tools/compat_v5.py results/compat-v5.json \
  --code "kubetee.17=$CODE17" --code "kubetee.18=$CODE18" \
  --registry v4-live=../../public/.well-known/tee-measurements-registry.json=FekS2fBdTq91Xe6IIUoGWot_ig7uybpX9vhO5WN_1Wc \
  --registry "v5-TEST=test-signed/tee-measurements-registry.v5.TEST-SIGNED.json=$(cat test-signed/TEST-KEY.pub.x)" \
  --map "production-main=$PROD_MAP" --map "production-plus-new-backends=$NEW_MAP" --map unset=- --floor 2 \
  --envelope "kimi-lu39=$SRC/kimi-k3-1-pro-lu-b300-39-20261210T175827Z/envelope.json=$K39" \
  --envelope "kimi-lu40=$SRC/kimi-k3-1-pro-lu-b300-40-20261210T180433Z/envelope.json=$K40" \
  --envelope "reax=$SRC/reax-1-4-20261210T175724Z/envelope.json=$RX" \
  --envelope "h3-image=$SRC/minimax-h3-image-20261210T175747Z/envelope.json=$HI" \
  --envelope "h3-video=$SRC/minimax-h3-20261210T180112Z/envelope.json=$HV" \
  --envelope "kimi-old-initdata=$G2/kimi-k3-1-pro-20261208T170016Z/envelope.json=$K40" \
  --envelope "mimo-old-initdata=$G2/mimo-v2-6-pro-20261208T170855Z/envelope.json=$MIMO" \
  --envelope "mimo-new-initdata=$G2/mimo-v2-6-pro-20261208T170855Z/envelope.json=$MIMO=$MIMON" \
  --envelope "reax-with-h3v-cfg=$SRC/reax-1-4-20261210T175724Z/envelope.json=$RX=$HVID" \
  --envelope "kimi-with-reax-cfg=$SRC/kimi-k3-1-pro-lu-b300-40-20261210T180433Z/envelope.json=$K40=$REAX" \
  --envelope "h3v-with-canary-cfg=$SRC/minimax-h3-20261210T180112Z/envelope.json=$HV=$CANARY" \
  --envelope "h3i-with-old-cfg=$SRC/minimax-h3-image-20261210T175747Z/envelope.json=$HI=$OLD"
