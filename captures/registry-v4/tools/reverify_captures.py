#!/usr/bin/env python3
"""Re-verify every capture a manifest names, and compare with the committed result.

  reverify_captures.py <manifest.json> <collateral-dir> [--offline]

Pass an EMPTY collateral directory to fetch Intel's current collateral (so a TCB
status change since the capture shows up), or the committed `collateral/` with
--offline to reproduce the committed verification byte for byte. Exit 1 if any
capture fails or its quote digest, PIID, registers or TCB status differ from the
committed verification.json.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

manifest = Path(sys.argv[1])
collateral = Path(sys.argv[2])
offline = sys.argv[3:] == ["--offline"]
base = manifest.parent
verifier = Path(__file__).with_name("verify_tdx_capture.py")
bad = 0
for record in json.loads(manifest.read_text()):
    for c in record["captures"]:
        env = base / c["envelope"]
        committed = json.loads((base / c["verification"]).read_text())
        nonce = json.loads((env.parent / "headers.json").read_text())["request"]["x-kubetee-nonce"]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "v.json"
            cmd = [sys.executable, "-I", str(verifier), str(env), nonce, str(collateral), str(out),
                   "--initdata-toml", str(base / record["initdata_toml"]),
                   "--accept-zero-padding", str(c.get("accept_zero_padding", 0))] + (["--offline"] if offline else [])
            subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL)
            fresh = json.loads(out.read_text()) if out.exists() else {"verdict": "NO OUTPUT"}
        same = {k: fresh.get(k) == committed.get(k)
                for k in ("verdict", "quote_sha256", "canonical_quote_sha256", "trailing_zero_padding",
                          "registers", "td_attributes", "tcb_status", "qe_tcb_status", "tdx_module_status")}
        same["platform_instance_id"] = (fresh.get("pck") or {}).get("platform_instance_id") == committed["pck"]["platform_instance_id"]
        ok = fresh.get("verdict") == "PASS" and all(same.values())
        bad += not ok
        print(f"{'OK  ' if ok else 'DIFF'} {c['node']:12} {env.parent.name}  verdict={fresh.get('verdict')} "
              f"quote={fresh.get('quote_sha256')} piid={(fresh.get('pck') or {}).get('platform_instance_id')} "
              f"tcb={fresh.get('tcb_status')}" + ("" if ok else f"  differs: {[k for k, v in same.items() if not v]}"))
sys.exit(1 if bad else 0)
