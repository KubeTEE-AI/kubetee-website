#!/usr/bin/env python3
"""Offline gateway check: gateway code x registry x accepted-MRCONFIGID map.

Each cell imports the real `kubetee_attestation.py` of one gateway source tree in
a fresh interpreter (litellm's CustomLogger stubbed) with the cell's environment,
and runs, per backend envelope, the gateway's own functions in its order:
`_verify_registry_signature` -> `_verify_registry_chain(doc, floor)` ->
`_check_mrconfigid` (the per-backend set, or the single default) ->
`_match_registry_record` -> `_verify_backend_evidence` (the breaker's trips).

An envelope is NAME=PATH=API_BASE[=NEW_MRCONFIGID]. With NEW_MRCONFIGID the
quote's MRCONFIGID bytes are replaced in memory: the quote signature no longer
verifies, which these functions do not check; such a row tests the registry
match and the MRCONFIGID gate only.

compat_v7.py of revision 7, unchanged. The cell of captures/registry-v6/tools/compat_v6.py
plus one column: `only`, the
ids of every record the quote matches when the gateway's `_match_registry_record`
is given the records one at a time (it returns the first match, so this shows
that a quote matches one record and no other, and never a retired one).
tools/run_compat_v8.sh is the invocation of results/compat-v8.*.

  compat_v8.py <out.json> --code NAME=DIR ... --registry NAME=PATH=PUBKEY ... \
      --map NAME=JSON|- ... --floor N --envelope ...
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

CELL = r"""
import base64, json, sys, types
code_dir, registry_path, envelopes = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
litellm = types.ModuleType("litellm"); integ = types.ModuleType("litellm.integrations")
cl = types.ModuleType("litellm.integrations.custom_logger")
class CustomLogger:
    def __init__(self, *a, **k): pass
cl.CustomLogger = CustomLogger
sys.modules.update({"litellm": litellm, "litellm.integrations": integ,
                    "litellm.integrations.custom_logger": cl})
sys.path.insert(0, code_dir)
import kubetee_attestation as ka
doc = json.load(open(registry_path))
out = {"signature": ka._verify_registry_signature(doc)}
ok, reason = ka._verify_registry_chain(doc, ka._registry_min_revision_env())
out["chain"] = {"ok": ok, "reason": reason}
out["accepted"] = bool(out["signature"] and ok)
out["backends"] = {}
for name, spec in envelopes.items():
    env = json.load(open(spec["path"]))
    env["api_base"] = spec["api_base"]
    if spec.get("new"):
        raw = bytearray(base64.b64decode(env["quote"] + "=" * (-len(env["quote"]) % 4)))
        raw[48 + 184:48 + 232] = bytes.fromhex(spec["new"])
        env["quote"] = base64.b64encode(bytes(raw)).decode()
    regs = ka._extract_registers(env)
    row = {"mrconfigid": (regs.get("mrconfigid") or "")[:8], "rtmr0": (regs.get("rtmr0") or "")[:8]}
    if hasattr(ka, "_check_mrconfigid"):
        trip, accepted = ka._check_mrconfigid(env, regs)
        row["mrconfigid_gate"] = trip or f"accepted ({accepted['source']} {accepted['index']}/{accepted['of']})"
    else:
        row["mrconfigid_gate"] = "single expected value (no per-backend map in this code)"
    if out["accepted"]:
        matched, detail = ka._match_registry_record(regs, doc["records"])
        row["match"] = {"ok": matched, "detail": detail}
        row["only"] = [r["id"] for r in doc["records"] if ka._match_registry_record(regs, [r])[0]]
    else:
        row["match"] = {"ok": False, "detail": "document not accepted; gateway keeps last good registry"}
        row["only"] = []
    trips, gaps = ka._verify_backend_evidence(env, doc if out["accepted"] else None)
    row["trips"] = trips
    out["backends"][name] = row
print(json.dumps(out))
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--code", action="append", required=True)
    ap.add_argument("--registry", action="append", required=True)
    ap.add_argument("--map", action="append", required=True)
    ap.add_argument("--floor", required=True)
    ap.add_argument("--envelope", action="append", required=True)
    a = ap.parse_args()
    envelopes = {}
    for e in a.envelope:
        parts = e.split("=")
        envelopes[parts[0]] = {"path": parts[1], "api_base": parts[2], "new": parts[3] if len(parts) > 3 else None}
    cells = []
    for code in a.code:
        code_name, code_dir = code.split("=", 1)
        for registry in a.registry:
            reg_name, reg_path, pubkey = registry.split("=", 2)
            for m in a.map:
                map_name, map_value = m.split("=", 1)
                env = {k: v for k, v in os.environ.items() if not k.startswith("KUBETEE_")}
                env.update({"KUBETEE_REGISTRY_PUBLIC_KEY": pubkey, "KUBETEE_REGISTRY_MIN_REVISION": a.floor,
                            "PYTHONDONTWRITEBYTECODE": "1"})
                if map_value != "-":
                    env["KUBETEE_BACKEND_ACCEPTED_MRCONFIGIDS"] = map_value
                result = subprocess.run([sys.executable, "-I", "-c", CELL, code_dir, reg_path,
                                         json.dumps(envelopes)], capture_output=True, text=True, env=env)
                if result.returncode != 0:
                    cell = {"error": result.stderr.strip()[-2000:]}
                else:
                    cell = json.loads(result.stdout.strip().splitlines()[-1])
                cell.update({"code": code_name, "registry": reg_name, "map": map_name, "floor": int(a.floor)})
                cells.append(cell)
                print(f"\n{code_name} x {reg_name} x map {map_name}: accepted={cell.get('accepted')} "
                      f"{cell.get('chain', {}).get('reason', cell.get('error', ''))[:90]}")
                for n, b in cell.get("backends", {}).items():
                    print(f"  {n:24} cfg {b['mrconfigid']} gate: {b['mrconfigid_gate'][:60]:60} "
                          f"match: {b['match']['ok']!s:5} {str(b['match']['detail'])[:70]}  "
                          f"records matched one at a time={len(b['only'])}  trips={len(b['trips'])}")
    with open(a.out, "w") as handle:
        json.dump(cells, handle, indent=1)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
