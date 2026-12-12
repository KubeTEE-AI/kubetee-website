#!/usr/bin/env python3
"""Re-verify every capture the manifest names, and compare with the committed result.

  reverify_v6.py <manifest.json> <nim-dir> <collateral-dir> [--offline]

Runs tools/verify_tdx_capture.py (kubetee-website#42's verifier, unchanged) on each
capture with its nonce from capture.json and its InitData from <nim-dir>. Pass an
EMPTY collateral directory to fetch Intel's current collateral (a TCB status
change since the capture shows up), or the committed `collateral/` with --offline
to reproduce the committed verification. Exit 1 if any capture fails, or its
quote digests, padding, registers, TD attributes, TCB statuses or PIID differ from
the committed verification.json.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

manifest_path, nim, collateral = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
offline = sys.argv[4:] == ["--offline"]
base = manifest_path.parent
m = json.loads(manifest_path.read_text())
verifier = Path(__file__).with_name("verify_tdx_capture.py")
items = [(i["initdata_policy"], c) for i in m["add"] + m.get("observe", []) for c in i["captures"]]
bad = 0
for policy, cap in items:
    d = base / cap["dir"]
    committed = json.loads((d / "verification.json").read_text())
    nonce = json.loads((d / "capture.json").read_text())["nonce"]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "v.json"
        cmd = [sys.executable, "-I", str(verifier), str(d / "envelope.json"), nonce, str(collateral), str(out),
               "--initdata-toml", str(nim / "agent-policy" / "out" / f"{policy}.initdata.toml"),
               "--accept-zero-padding", str(cap["accept_zero_padding"])] + (["--offline"] if offline else [])
        subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL)
        fresh = json.loads(out.read_text()) if out.exists() else {"verdict": "NO OUTPUT"}
    same = {k: fresh.get(k) == committed.get(k)
            for k in ("verdict", "quote_sha256", "canonical_quote_sha256", "trailing_zero_padding",
                      "registers", "td_attributes", "tcb_status", "qe_tcb_status", "tdx_module_status")}
    same["platform_instance_id"] = (fresh.get("pck") or {}).get("platform_instance_id") == \
        committed["pck"]["platform_instance_id"]
    mrconfigid_check = [c for c in fresh.get("checks", []) if c["check"] == "mrconfigid-equals-sha384-initdata"]
    same["mrconfigid-equals-sha384-initdata"] = bool(mrconfigid_check) and mrconfigid_check[0]["result"] == "PASS"
    ok = fresh.get("verdict") == "PASS" and all(same.values())
    bad += not ok
    print(f"{'OK  ' if ok else 'DIFF'} {cap['node']:11} {d.name:46} verdict={fresh.get('verdict')} "
          f"quote={fresh.get('quote_sha256')} tcb={fresh.get('tcb_status')}/{fresh.get('qe_tcb_status')}/"
          f"{fresh.get('tdx_module_status')}" + ("" if ok else f"  differs: {[k for k, v in same.items() if not v]}"))
sys.exit(1 if bad else 0)
