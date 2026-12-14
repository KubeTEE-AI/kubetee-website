#!/usr/bin/env python3
"""make_v6_entries.py must refuse every altered input, and regenerate entries/ exactly.

  mutations_v6.py <nim-dir>

Run from captures/registry-v6. Each case copies this directory, the published
revision 5 and the needed part of <nim-dir> to a temporary place, changes one
thing, and expects exit status 1 with nothing written. The baseline must write
the repository's entries/ byte for byte (all 9 files, nothing else).
"""
from __future__ import annotations

import base64
import gzip
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path.cwd()
REPO = HERE.parents[1]
TOOL = HERE / "tools/make_v6_entries.py"
PUBLISHED = REPO / "public/.well-known/tee-measurements-registry.json"
V5_CAPTURES = REPO / "captures/registry-v5/source-captures"
DS = "source-captures/deepseek-v4-1-flash-1214-20261214T221100Z"
KIMI_CAPTURE = "kimi-k3-1-pro-lu-b300-40-20261210T180433Z"
REAX_CAPTURE = "reax-1-4-20261210T175724Z"
OUT = "agent-policy/out"
SERVING = "deepseek-v4-1-flash-1214-sglang-b200-cc.yaml"
KIMI_ID = "kimi-k3.1-pro-mtls-evidence-freshgpu-3117f580-20261127-initdata-ed5d68f2"
MIMO_ID = "mimo-v2.6-pro-mtls-evidence-freshgpu-3117f580-20261127-initdata-e76d27ac"
REAX_IMAGE = ("ghcr.io/kubetee-ai/reax-engine:reax14-e032d409053a-r48508093542-1"
              "@sha256:1d53073ab2c8d4954da25bc321bcd335da8e7061030088b8aee44c1881c6a7b6")
ANNOTATION = "io.katacontainers.config.hypervisor.cc_init_data"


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


def add(m: dict) -> dict:
    return m["add"][0]


def keep(m: dict, rid: str) -> dict:
    return next(k for k in m["keep"] if k["id"] == rid)


def record(doc: dict, rid: str) -> dict:
    return next(r for r in doc["records"] if r["id"] == rid)


def sub(path: Path, pattern: str, replacement: str) -> None:
    text, count = re.subn(pattern, replacement, path.read_text(), flags=re.M)
    assert count >= 1, f"{pattern} not found in {path.name}"
    path.write_text(text)


def other_capture(w: Path, name: str) -> None:
    """Feed the added record a revision 5 capture of another backend."""
    shutil.copytree(V5_CAPTURES / name, w / "source-captures" / name)
    manifest(w, lambda m: add(m)["captures"][0].update(dir=f"source-captures/{name}"))


def annotation_of_other_initdata(n: Path) -> None:
    other = gzip.compress((n / OUT / "kimi-k3-1-pro.initdata.toml").read_bytes())
    sub(n / SERVING, r"^(\s+" + re.escape(ANNOTATION) + r":\s*)\"?[A-Za-z0-9+/=]+\"?\s*$",
        lambda match: match.group(1) + '"' + base64.b64encode(other).decode() + '"')


def dup_add(m: dict) -> None:
    m["add"].append(dict(add(m), id="deepseek-v4.1-flash-1214-duplicate"))


CASES = {
    "InitData text altered": lambda w, n, p: (n / OUT / "dsv41-flash-dallas.initdata.toml").write_bytes(
        (n / OUT / "dsv41-flash-dallas.initdata.toml").read_bytes() + b"\n"),
    "InitData file missing": lambda w, n, p: (n / OUT / "dsv41-flash-dallas.initdata.toml").unlink(),
    "digests.json disagrees with the InitData": lambda w, n, p: edit_json(
        n / OUT / "digests.json", lambda d: d["dsv41-flash-dallas"].update(initdata_sha384="00" * 48)),
    "digests.json does not list the serving manifest": lambda w, n, p: edit_json(
        n / OUT / "digests.json", lambda d: d["dsv41-flash-dallas"].update(manifests=["another.yaml"])),
    "manifest MRCONFIGID of another backend": lambda w, n, p: manifest(
        w, lambda m: add(m).update(mrconfigid=record(json.loads(p.read_text()), KIMI_ID)["initdata"]["sha384"])),
    "manifest MRCONFIGID upper case": lambda w, n, p: manifest(
        w, lambda m: add(m).update(mrconfigid=add(m)["mrconfigid"].upper())),
    "manifest InitData policy of another backend": lambda w, n, p: manifest(
        w, lambda m: add(m).update(initdata_policy="kimi-k3-1-pro")),
    "serving manifest names another image": lambda w, n, p: sub(n / SERVING, r"@sha256:d0fe", "@sha256:d0ff"),
    "serving manifest names a second image": lambda w, n, p: sub(
        n / SERVING, r"^(\s+)(image:\s*\S+)\s*$", r"\1\2\n\1image: docker.io/library/busybox:1.38.0"),
    "image_ref of another backend": lambda w, n, p: manifest(w, lambda m: add(m).update(image_ref=REAX_IMAGE)),
    "serving manifest annotation holds another InitData": lambda w, n, p: annotation_of_other_initdata(n),
    "serving manifest runtime class differs": lambda w, n, p: sub(
        n / SERVING, r"^(\s+runtimeClassName:\s*)\S+\s*$", r"\1kata-qemu-tdx-runtime-rs"),
    "serving manifest requests 8 GPUs": lambda w, n, p: sub(
        n / SERVING, r"^(\s+nvidia\.com/[\w.-]+:\s*)\"4\"\s*$", r'\1"8"'),
    "serving manifest KUBETEE_EVIDENCE_GPU_COUNT is 8": lambda w, n, p: sub(
        n / SERVING, r"^(\s+- name:\s*KUBETEE_EVIDENCE_GPU_COUNT\s*\n\s+value:\s*)\"4\"", r'\1"8"'),
    "serving manifest loads another checkpoint": lambda w, n, p: sub(
        n / SERVING, r"^(\s+- --model-path=)\S+\s*$", r"\1deepseek-ai/DeepSeek-V4.1-Flash-1017"),
    "manifest gpu_count 8": lambda w, n, p: manifest(w, lambda m: add(m).update(gpu_count=8)),
    "GPU evidence counts 8 GPUs": lambda w, n, p: edit_json(
        w / DS / "envelope.json", lambda e: e["gpu"].update(count=8)),
    "GPU evidence without a count": lambda w, n, p: edit_json(
        w / DS / "envelope.json", lambda e: e["gpu"].pop("count")),
    "GPU evidence echoes another nonce": lambda w, n, p: edit_json(
        w / DS / "envelope.json", lambda e: e["gpu"].update(nonce_echoed="00" * 32)),
    "DeepSeek record fed the Kimi capture": lambda w, n, p: other_capture(w, KIMI_CAPTURE),
    "DeepSeek record fed the REAX capture": lambda w, n, p: other_capture(w, REAX_CAPTURE),
    "added record without a capture": lambda w, n, p: manifest(w, lambda m: add(m).update(captures=[])),
    "added id already exists": lambda w, n, p: manifest(w, lambda m: add(m).update(id=KIMI_ID)),
    "two active records with the same registers": lambda w, n, p: manifest(w, dup_add),
    "an active record missing from keep": lambda w, n, p: manifest(w, lambda m: m["keep"].pop(1)),
    "kept id unknown": lambda w, n, p: manifest(w, lambda m: m["keep"][0].update(id="nope")),
    "a retired record listed in keep": lambda w, n, p: manifest(
        w, lambda m: m["keep"].append({"id": MIMO_ID, "initdata_policy": "mimo-v2-6-pro-dallas",
                                       "serving_manifests": ["kimi-k3-1-pro-sglang-b300-cc.yaml"]})),
    "one id kept twice": lambda w, n, p: manifest(w, lambda m: m["keep"].append(dict(m["keep"][0]))),
    "kept record: InitData text altered": lambda w, n, p: (n / OUT / "kimi-k3-1-pro.initdata.toml").write_bytes(
        (n / OUT / "kimi-k3-1-pro.initdata.toml").read_bytes() + b"\n"),
    "kept record: serving manifest names another image": lambda w, n, p: sub(
        n / "reax-1-4-b200-dallas-cc.yaml", r"@sha256:1d53", "@sha256:1d54"),
    "kept record: InitData policy of another backend": lambda w, n, p: manifest(
        w, lambda m: keep(m, KIMI_ID).update(initdata_policy="reax-1-4-dallas")),
    "kept record: MRCONFIGID changed in the published document": lambda w, n, p: edit_json(
        p, lambda d: record(d, KIMI_ID)["measurements"].update(mrconfigid="hex:" + "00" * 48)),
    "previous transition hash differs": lambda w, n, p: manifest(
        w, lambda m: m["previous"].update(transition_hash="00" * 32)),
    "published document is another version": lambda w, n, p: edit_json(p, lambda d: d.update(version=4)),
    "padding count changed": lambda w, n, p: manifest(
        w, lambda m: add(m)["captures"][0].update(accept_zero_padding=306)),
    "non-zero byte in the padding": lambda w, n, p: edit_quote(w / DS / "envelope.json", lambda r: r.__setitem__(-1, 1)),
    "MRTD byte flipped in the quote": lambda w, n, p: edit_quote(w / DS / "envelope.json", lambda r: flip(r, 48 + 136)),
    "MRCONFIGID byte flipped in the quote": lambda w, n, p: edit_quote(w / DS / "envelope.json", lambda r: flip(r, 48 + 184)),
    "RTMR0 byte flipped in the quote": lambda w, n, p: edit_quote(w / DS / "envelope.json", lambda r: flip(r, 48 + 328)),
    "RTMR1 byte flipped in the quote": lambda w, n, p: edit_quote(w / DS / "envelope.json", lambda r: flip(r, 48 + 376)),
    "RTMR2 byte flipped in the quote": lambda w, n, p: edit_quote(w / DS / "envelope.json", lambda r: flip(r, 48 + 424)),
    "RTMR3 byte flipped in the quote": lambda w, n, p: edit_quote(w / DS / "envelope.json", lambda r: flip(r, 48 + 472)),
    "RTMR0 changed in the quote and in verification.json": lambda w, n, p: (
        edit_quote(w / DS / "envelope.json", lambda r: flip(r, 48 + 328)),
        edit_json(w / DS / "verification.json", lambda v: v["registers"].update(
            rtmr0=format(int(v["registers"]["rtmr0"][:2], 16) ^ 1, "02x") + v["registers"]["rtmr0"][2:]))),
    "verdict FAIL": lambda w, n, p: edit_json(w / DS / "verification.json", lambda v: v.update(verdict="FAIL")),
    "TDX TCB OutOfDate": lambda w, n, p: edit_json(w / DS / "verification.json", lambda v: v.update(tcb_status="OutOfDate")),
    "QE TCB OutOfDate": lambda w, n, p: edit_json(w / DS / "verification.json", lambda v: v.update(qe_tcb_status="OutOfDate")),
    "TDX module status OutOfDate": lambda w, n, p: edit_json(
        w / DS / "verification.json", lambda v: v.update(tdx_module_status="OutOfDate")),
    "envelope tee snp": lambda w, n, p: edit_json(w / DS / "envelope.json", lambda e: e.update(tee="snp")),
    "capture nonce differs from the verified statement": lambda w, n, p: edit_json(
        w / DS / "capture.json", lambda c: c.update(nonce="00" * 32)),
    "evidence from the shared epoch cache": lambda w, n, p: edit_json(
        w / DS / "capture.json", lambda c: c.update(evidence_source="cache")),
    "capture runtime class differs": lambda w, n, p: edit_json(
        w / DS / "envelope.json", lambda e: e.update(runtime_class="kata-qemu-tdx-runtime-rs")),
    "manifest runtime class differs": lambda w, n, p: manifest(
        w, lambda m: add(m).update(runtime_class="kata-qemu-tdx-runtime-rs")),
}


def copy_nim(src: Path, dst: Path) -> None:
    (dst / OUT).mkdir(parents=True)
    for f in (src / OUT).iterdir():
        if f.name.endswith(".initdata.toml") or f.name == "digests.json":
            shutil.copy(f, dst / OUT / f.name)
    m = json.loads((HERE / "manifest.json").read_text())
    names = [a["serving_manifest"] for a in m["add"]] + [x for k in m["keep"] for x in k["serving_manifests"]]
    for name in names:
        shutil.copy(src / name, dst / name)


def run(case: str | None, nim: Path) -> tuple[int, str, Path]:
    tmp = Path(tempfile.mkdtemp())
    work = tmp / "v6"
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
    written = out.exists()
    shutil.rmtree(tmp, ignore_errors=not written)
    return r.returncode, text, written


def main() -> int:
    nim = Path(sys.argv[1])
    failures = 0
    tmp = Path(tempfile.mkdtemp())
    out = tmp / "out"
    ndir = tmp / "nim"
    copy_nim(nim, ndir)
    r = subprocess.run([sys.executable, "-I", str(TOOL), str(HERE / "manifest.json"), str(PUBLISHED), str(ndir), str(out)],
                       capture_output=True, text=True)
    committed = {p.name: p.read_bytes() for p in (REPO / "entries").glob("*.json")}
    written = {p.name: p.read_bytes() for p in out.glob("*.json")} if out.exists() else {}
    shutil.rmtree(tmp)
    ok = r.returncode == 0 and written == committed and len(committed) == 9
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'} baseline: writes the 9 committed entries byte for byte")
    for case in CASES:
        code, text, wrote = run(case, nim)
        reasons = [x.strip() for x in text.splitlines()[1:]]
        ok = code == 1 and not wrote and text.startswith("REFUSED, nothing written:") and bool(reasons)
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'} {case}: refused -> " + " | ".join(reasons))
    print(f"{len(CASES) + 1 - failures}/{len(CASES) + 1} as expected")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
