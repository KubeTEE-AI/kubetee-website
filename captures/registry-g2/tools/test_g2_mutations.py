#!/usr/bin/env python3
"""make_g2_entries.py must refuse every altered input, and regenerate entries/ exactly.

  test_g2_mutations.py <initdata-dir>

Run from captures/registry-g2. Each case copies this directory and the v3 entries
to a temporary place, changes one thing, and expects exit status 1 with nothing
written. The baseline must write the two committed entries byte for byte.
"""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path.cwd()
REPO = HERE.parents[1]
TOOL = HERE / "tools/make_g2_entries.py"
KIMI = "source-captures/kimi-k3-1-pro-20261208T170016Z"
MIMO = "source-captures/mimo-v2-6-pro-20261208T170855Z"


def edit_json(path: Path, fn) -> None:
    doc = json.loads(path.read_text())
    fn(doc)
    path.write_text(json.dumps(doc, indent=2))


def edit_quote(path: Path, fn) -> None:
    def apply(env):
        raw = bytearray(base64.b64decode(env["quote"] + "=" * (-len(env["quote"]) % 4)))
        fn(raw)
        env["quote"] = base64.b64encode(bytes(raw)).decode()
    edit_json(path, apply)


def flip(raw: bytearray, at: int) -> None:
    raw[at] ^= 1


CASES = {
    "InitData text altered": lambda w, i: (i / "kimi-k3-1-pro.initdata.toml").write_bytes(
        (i / "kimi-k3-1-pro.initdata.toml").read_bytes() + b"\n"),
    "InitData file missing": lambda w, i: (i / "mimo-v2-6-pro-dallas.initdata.toml").unlink(),
    "new MRCONFIGID equals the old one": lambda w, i: edit_json(
        w / "manifest.json", lambda m: m["records"][0].update(mrconfigid=m["old_mrconfigid"])),
    "two records share one MRCONFIGID": lambda w, i: edit_json(
        w / "manifest.json", lambda m: m["records"][1].update(mrconfigid=m["records"][0]["mrconfigid"])),
    "new MRCONFIGID upper case": lambda w, i: edit_json(
        w / "manifest.json", lambda m: m["records"][0].update(mrconfigid=m["records"][0]["mrconfigid"].upper())),
    "Kimi record fed the MiMo capture": lambda w, i: edit_json(
        w / "manifest.json", lambda m: m["records"][0]["register_source"].update(dir=MIMO)),
    "base record unknown": lambda w, i: edit_json(
        w / "manifest.json", lambda m: m["records"][0].update(base_record="nope")),
    "base record is the other model": lambda w, i: edit_json(
        w / "manifest.json", lambda m: m["records"][0].update(base_record=m["records"][1]["base_record"])),
    "new id already exists": lambda w, i: edit_json(
        w / "manifest.json", lambda m: m["records"][0].update(id=m["records"][0]["base_record"])),
    "base record retired": lambda w, i: edit_json(
        w / "v3" / "kimi-k3.1-pro-kimi-k31-granian-mtls-45497390909-b8f8015d.json",
        lambda e: e.update(status="retired")),
    "padding count changed": lambda w, i: edit_json(
        w / "manifest.json", lambda m: m["records"][0]["register_source"].update(accept_zero_padding=306)),
    "non-zero byte in the padding": lambda w, i: edit_quote(w / KIMI / "envelope.json", lambda r: r.__setitem__(-1, 1)),
    "RTMR0 byte flipped in the quote": lambda w, i: edit_quote(w / KIMI / "envelope.json", lambda r: flip(r, 48 + 328)),
    "MRTD byte flipped in the quote": lambda w, i: edit_quote(w / MIMO / "envelope.json", lambda r: flip(r, 48 + 136)),
    "MRCONFIGID byte flipped in the quote": lambda w, i: edit_quote(w / KIMI / "envelope.json", lambda r: flip(r, 48 + 184)),
    "verdict FAIL": lambda w, i: edit_json(w / KIMI / "verification.json", lambda v: v.update(verdict="FAIL")),
    "TDX TCB OutOfDate": lambda w, i: edit_json(w / MIMO / "verification.json", lambda v: v.update(tcb_status="OutOfDate")),
    "TDX module status OutOfDate": lambda w, i: edit_json(
        w / KIMI / "verification.json", lambda v: v.update(tdx_module_status="OutOfDate")),
    "envelope tee snp": lambda w, i: edit_json(w / MIMO / "envelope.json", lambda e: e.update(tee="snp")),
    "base record RTMR1 differs": lambda w, i: edit_json(
        w / "v3" / "mimo-v2.6-pro-mtls-evidence-3117f580-20261125-d12bfac.json",
        lambda e: e["measurements"].update(rtmr1="hex:" + "00" * 48)),
}


def run(case: str | None, initdata: Path) -> tuple[int, str, Path]:
    tmp = Path(tempfile.mkdtemp())
    work = tmp / "g2"
    shutil.copytree(HERE, work, ignore=shutil.ignore_patterns("results", "test-signed", "tools"))
    v3 = work / "v3"
    v3.mkdir()
    for p in (REPO / "entries").glob("*.json"):
        if "-initdata-" not in p.name:  # the entries this tool writes
            shutil.copy(p, v3)
    idir = tmp / "initdata"
    shutil.copytree(initdata, idir)
    if case:
        CASES[case](work, idir)
    out = tmp / "out"
    r = subprocess.run([sys.executable, "-I", str(TOOL), str(work / "manifest.json"), str(v3), str(idir), str(out)],
                       capture_output=True, text=True)
    text = (r.stdout + r.stderr).replace(str(tmp), "<tmp>").strip()
    return r.returncode, text, out


def main() -> int:
    initdata = Path(sys.argv[1])
    failures = 0
    code, text, out = run(None, initdata)
    committed = {p.name: p.read_bytes() for p in (REPO / "entries").glob("*-initdata-*.json")}
    written = {p.name: p.read_bytes() for p in out.glob("*.json")} if out.exists() else {}
    ok = code == 0 and written == committed and len(committed) == 2
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'} baseline: writes the 2 committed entries byte for byte")
    for case in CASES:
        code, text, out = run(case, initdata)
        ok = code == 1 and not out.exists()
        failures += not ok
        reasons = [x.strip().split(": ", 1)[-1] for x in text.splitlines()[1:]]
        print(f"{'PASS' if ok else 'FAIL'} {case}: refused -> " + " | ".join(reasons))
    print(f"{len(CASES) + 1 - failures}/{len(CASES) + 1} as expected")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
