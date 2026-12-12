#!/usr/bin/env python3
"""Copy one raw capture of capture_v6.py into source-captures/ (public subset).

  export_capture.py <raw-capture-dir> <gateway-model> <dest-dir>

Copies envelope.json and verification.json byte for byte and writes capture.json
with what re-verification needs: the request's nonce, gateway, path and model,
the capture time and the evidence source. Response headers are not copied
(they name internal backend endpoints and carry account data).
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

raw, model, dest = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
headers = json.loads((raw / "headers.json").read_text())
lower = {k.lower(): v for k, v in headers["response_headers"].items()}
stamp = raw.name.rsplit("-", 1)[-1]
captured_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.strptime(stamp, "%Y%m%dT%H%M%SZ"))
dest.mkdir(parents=True, exist_ok=False)
for name in ("envelope.json", "verification.json"):
    shutil.copyfile(raw / name, dest / name)
(dest / "capture.json").write_text(json.dumps({
    "captured_at": captured_at,
    "gateway": headers["request"]["gateway"],
    "path": headers["request"]["path"],
    "model": model,
    "nonce": headers["request"]["x-kubetee-nonce"],
    "status": headers["status"],
    "evidence_source": lower.get("x-kubetee-backend-evidence-source"),
    "evidence_schema": lower.get("x-kubetee-backend-evidence-schema"),
}, indent=1) + "\n")
print(f"exported {raw.name} -> {dest}")
