#!/usr/bin/env python3
"""make_v5_entries.py must refuse every altered input, and regenerate entries/ exactly.

  mutations_v5.py <nim-dir>

Run from captures/registry-v5. Each case copies this directory, the published
revision 4 and the needed part of <nim-dir> to a temporary place, changes one
thing, and expects exit status 1 with nothing written. The baseline must write
the repository's entries/ byte for byte (all 8 files, nothing else).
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
TOOL = HERE / "tools/make_v5_entries.py"
PUBLISHED = REPO / "public/.well-known/tee-measurements-registry.json"
RX = "source-captures/reax-1-4-20261210T175724Z"
HI = "source-captures/minimax-h3-image-20261210T175747Z"
HV = "source-captures/minimax-h3-20261210T180112Z"
K40 = "source-captures/kimi-k3-1-pro-lu-b300-40-20261210T180433Z"
OUT = "agent-policy/out"
KIMI_ID = "kimi-k3.1-pro-mtls-evidence-freshgpu-3117f580-20261127-initdata-ed5d68f2"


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


def manifest(w: Path, fn) -> None:
    edit_json(w / "manifest.json", fn)


def add(m: dict, i: int) -> dict:
    return m["add"][i]


def dup_add(m: dict) -> None:
    extra = dict(m["add"][1], id="minimax-h3-image-duplicate")
    m["add"].append(extra)


def kimi_record(doc: dict) -> dict:
    return next(r for r in doc["records"] if r["id"] == KIMI_ID)


CASES = {
    "InitData text altered": lambda w, n, p: (n / OUT / "reax-1-4-dallas.initdata.toml").write_bytes(
        (n / OUT / "reax-1-4-dallas.initdata.toml").read_bytes() + b"\n"),
    "InitData file missing": lambda w, n, p: (n / OUT / "minimax-h3-dallas.initdata.toml").unlink(),
    "digests.json disagrees with the InitData": lambda w, n, p: edit_json(
        n / OUT / "digests.json", lambda d: d["minimax-h3-image-dallas"].update(initdata_sha384="00" * 48)),
    "manifest MRCONFIGID of another backend": lambda w, n, p: manifest(
        w, lambda m: add(m, 0).update(mrconfigid=add(m, 2)["mrconfigid"])),
    "manifest MRCONFIGID upper case": lambda w, n, p: manifest(
        w, lambda m: add(m, 0).update(mrconfigid=add(m, 0)["mrconfigid"].upper())),
    "serving manifest names another image": lambda w, n, p: (n / "reax-1-4-b200-dallas-cc.yaml").write_text(
        (n / "reax-1-4-b200-dallas-cc.yaml").read_text().replace("@sha256:1d53", "@sha256:1d54")),
    "image_ref of another backend": lambda w, n, p: manifest(
        w, lambda m: add(m, 1).update(image_ref=add(m, 0)["image_ref"])),
    "REAX record fed the H3-Image capture": lambda w, n, p: manifest(
        w, lambda m: add(m, 0)["captures"][0].update(dir=HI)),
    "added id already exists": lambda w, n, p: manifest(w, lambda m: add(m, 0).update(id=KIMI_ID)),
    "retired id unknown": lambda w, n, p: manifest(w, lambda m: m["retire"][0].update(id="nope")),
    "one id retired twice": lambda w, n, p: manifest(w, lambda m: m["retire"].append(dict(m["retire"][0]))),
    "a MiMo record left active": lambda w, n, p: manifest(w, lambda m: m["retire"].pop(2)),
    "the old Kimi record left active": lambda w, n, p: manifest(w, lambda m: m["retire"].pop(3)),
    "Kimi observation without lu-b300-40": lambda w, n, p: manifest(
        w, lambda m: m["observe"][0]["captures"].pop(1)),
    "Kimi observation fed the REAX capture": lambda w, n, p: manifest(
        w, lambda m: m["observe"][0]["captures"][1].update(dir=RX)),
    "Kimi record RTMR0 differs from the quotes": lambda w, n, p: edit_json(
        p, lambda d: kimi_record(d)["measurements"].update(rtmr0="hex:" + "00" * 48)),
    "Kimi serving manifest names another image": lambda w, n, p: (n / "kimi-k3-1-pro39-sglang-b300-cc.yaml").write_text(
        (n / "kimi-k3-1-pro39-sglang-b300-cc.yaml").read_text().replace("@sha256:d0fe", "@sha256:d0ff")),
    "two active records with the same registers": lambda w, n, p: manifest(w, dup_add),
    "previous transition hash differs": lambda w, n, p: manifest(
        w, lambda m: m["previous"].update(transition_hash="00" * 32)),
    "published document is another version": lambda w, n, p: edit_json(p, lambda d: d.update(version=3)),
    "padding count changed": lambda w, n, p: manifest(
        w, lambda m: add(m, 0)["captures"][0].update(accept_zero_padding=306)),
    "non-zero byte in the padding": lambda w, n, p: edit_quote(w / RX / "envelope.json", lambda r: r.__setitem__(-1, 1)),
    "RTMR0 byte flipped in the quote": lambda w, n, p: edit_quote(w / RX / "envelope.json", lambda r: flip(r, 48 + 328)),
    "MRTD byte flipped in the quote": lambda w, n, p: edit_quote(w / HV / "envelope.json", lambda r: flip(r, 48 + 136)),
    "MRCONFIGID byte flipped in the quote": lambda w, n, p: edit_quote(w / HI / "envelope.json", lambda r: flip(r, 48 + 184)),
    "Kimi quote RTMR1 byte flipped": lambda w, n, p: edit_quote(w / K40 / "envelope.json", lambda r: flip(r, 48 + 376)),
    "verdict FAIL": lambda w, n, p: edit_json(w / RX / "verification.json", lambda v: v.update(verdict="FAIL")),
    "TDX TCB OutOfDate": lambda w, n, p: edit_json(w / HV / "verification.json", lambda v: v.update(tcb_status="OutOfDate")),
    "QE TCB OutOfDate": lambda w, n, p: edit_json(w / HI / "verification.json", lambda v: v.update(qe_tcb_status="OutOfDate")),
    "TDX module status OutOfDate": lambda w, n, p: edit_json(
        w / K40 / "verification.json", lambda v: v.update(tdx_module_status="OutOfDate")),
    "envelope tee snp": lambda w, n, p: edit_json(w / HV / "envelope.json", lambda e: e.update(tee="snp")),
    "capture nonce differs from the verified statement": lambda w, n, p: edit_json(
        w / RX / "capture.json", lambda c: c.update(nonce="00" * 32)),
    "evidence from the shared epoch cache": lambda w, n, p: edit_json(
        w / HI / "capture.json", lambda c: c.update(evidence_source="cache")),
    "runtime class differs": lambda w, n, p: edit_json(
        w / HV / "envelope.json", lambda e: e.update(runtime_class="kata-qemu-tdx-runtime-rs")),
}


def copy_nim(src: Path, dst: Path) -> None:
    (dst / OUT).mkdir(parents=True)
    for f in (src / OUT).iterdir():
        if f.name.endswith(".initdata.toml") or f.name == "digests.json":
            shutil.copy(f, dst / OUT / f.name)
    m = json.loads((HERE / "manifest.json").read_text())
    names = [a["serving_manifest"] for a in m["add"]] + [x for o in m["observe"] for x in o["serving_manifests"]]
    for name in names:
        shutil.copy(src / name, dst / name)


def run(case: str | None, nim: Path) -> tuple[int, str, Path]:
    tmp = Path(tempfile.mkdtemp())
    work = tmp / "v5"
    shutil.copytree(HERE, work, ignore=shutil.ignore_patterns("results", "test-signed", "tools", "collateral"))
    published = tmp / "published.json"
    shutil.copy(PUBLISHED, published)
    ndir = tmp / "nim"
    copy_nim(nim, ndir)
    if case:
        CASES[case](work, ndir, published)
    out = tmp / "out"
    r = subprocess.run([sys.executable, "-I", str(TOOL), str(work / "manifest.json"), str(published), str(ndir), str(out)],
                       capture_output=True, text=True)
    text = (r.stdout + r.stderr).replace(str(tmp), "<tmp>").strip()
    return r.returncode, text, out


def main() -> int:
    nim = Path(sys.argv[1])
    failures = 0
    code, text, out = run(None, nim)
    committed = {p.name: p.read_bytes() for p in (REPO / "entries").glob("*.json")}
    written = {p.name: p.read_bytes() for p in out.glob("*.json")} if out.exists() else {}
    ok = code == 0 and written == committed and len(committed) == 8
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'} baseline: writes the 8 committed entries byte for byte")
    for case in CASES:
        code, text, out = run(case, nim)
        ok = code == 1 and not out.exists()
        failures += not ok
        reasons = [x.strip() for x in text.splitlines()[1:]]
        print(f"{'PASS' if ok else 'FAIL'} {case}: refused -> " + " | ".join(reasons))
    print(f"{len(CASES) + 1 - failures}/{len(CASES) + 1} as expected")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
