#!/usr/bin/env python3
"""Offline compatibility table: gateway registry code x registry document x floor.

Each cell imports the real `kubetee_attestation.py` from one gateway source tree
in a fresh interpreter (litellm's CustomLogger stubbed), with the cell's
KUBETEE_REGISTRY_PUBLIC_KEY / KUBETEE_REGISTRY_MIN_REVISION, and calls the
module's own functions in the order the gateway uses them:
`_verify_registry_signature` -> `_verify_registry_chain(doc, floor)` ->
`_match_registry_record(registers, records)` per captured backend, then
`_verify_backend_evidence(envelope, doc)` for the breaker's view.

  compat_table.py <out.json> --code NAME=DIR ... --registry NAME=PATH=PUBKEY ... \
      --floor N ... --envelope NAME=PATH ...
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

CELL = r"""
import json, os, sys, types
code_dir, registry_path, envelopes = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
litellm = types.ModuleType("litellm"); integ = types.ModuleType("litellm.integrations")
cl = types.ModuleType("litellm.integrations.custom_logger")
class CustomLogger:  # stub: the registry functions never touch it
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
for name, path in envelopes.items():
    env = json.load(open(path))
    regs = ka._extract_registers(env)
    row = {"registers_rtmr0": (regs.get("rtmr0") or "")[:16]}
    if out["accepted"]:
        matched, detail = ka._match_registry_record(regs, doc["records"])
        row["match"] = {"ok": matched, "detail": detail}
        trips, gaps = ka._verify_backend_evidence(env, doc)
        row["breaker"] = {"trips": trips, "gaps": gaps}
    else:
        row["match"] = {"ok": False, "detail": "document not accepted; gateway keeps last good registry"}
    out["backends"][name] = row
print(json.dumps(out))
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--code", action="append", required=True)
    ap.add_argument("--registry", action="append", required=True)
    ap.add_argument("--floor", action="append", required=True)
    ap.add_argument("--envelope", action="append", required=True)
    a = ap.parse_args()
    envelopes = dict(e.split("=", 1) for e in a.envelope)
    cells = []
    for code in a.code:
        code_name, code_dir = code.split("=", 1)
        for registry in a.registry:
            reg_name, reg_path, pubkey = registry.split("=", 2)
            for floor in a.floor:
                env = {k: v for k, v in os.environ.items() if not k.startswith("KUBETEE_")}
                env.update({"KUBETEE_REGISTRY_PUBLIC_KEY": pubkey, "KUBETEE_REGISTRY_MIN_REVISION": floor,
                            "PYTHONDONTWRITEBYTECODE": "1"})
                result = subprocess.run([sys.executable, "-I", "-c", CELL, code_dir, reg_path,
                                         json.dumps(envelopes)], capture_output=True, text=True, env=env)
                if result.returncode != 0:
                    cell = {"error": result.stderr.strip()[-2000:]}
                else:
                    cell = json.loads(result.stdout.strip().splitlines()[-1])
                cell.update({"code": code_name, "registry": reg_name, "floor": int(floor)})
                cells.append(cell)
                matches = {n: (b["match"]["ok"], str(b["match"]["detail"])[:90]) for n, b in cell.get("backends", {}).items()}
                print(f"{code_name:6} {reg_name:8} floor {floor}: accepted={cell.get('accepted')} "
                      f"chain={cell.get('chain', {}).get('reason', cell.get('error', ''))[:80]} {matches}")
    with open(a.out, "w") as handle:
        json.dump(cells, handle, indent=1)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
