#!/usr/bin/env python3
"""make_v7_entries.py must refuse every altered input, and regenerate entries/ exactly.

  mutations_v7.py <nim-dir>

Run from captures/registry-v7. Each case copies this directory, the published
revision 6 and the needed part of <nim-dir> to a temporary place, changes one
thing, and expects exit status 1 with nothing written. The baseline must write
the repository's entries/ byte for byte (revision 6's files plus the added one,
nothing else).

The added record's capture, policy and serving manifest are read from
manifest.json, so the suite follows a new capture without an edit.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path.cwd()
REPO = HERE.parents[1]
TOOL = HERE / "tools/make_v7_entries.py"
PUBLISHED = REPO / "public/.well-known/tee-measurements-registry.json"
C5_CAPTURES = REPO / "captures/registry-v5/source-captures"
C6_CAPTURES = REPO / "captures/registry-v6/source-captures"
MANIFEST = json.loads((HERE / "manifest.json").read_text())
ADD = MANIFEST["add"][0]
DS = ADD["captures"][0]["dir"]
POLICY = ADD["initdata_policy"]
SERVING = ADD["serving_manifest"]
KIMI_CAPTURE = "kimi-k3-1-pro-lu-b300-40-20261210T180433Z"
REAX_CAPTURE = "reax-1-4-20261210T175724Z"
DEEPSEEK_CAPTURE = "deepseek-v4-1-flash-1214-20261215T063845Z"
OUT = "agent-policy/out"
KIMI_ID = "kimi-k3.1-pro-mtls-evidence-freshgpu-3117f580-20261127-initdata-ed5d68f2"
MIMO_ID = "mimo-v2.6-pro-mtls-evidence-freshgpu-3117f580-20261127-initdata-e76d27ac"
KIMI_POLICY = "kimi-k3-1-pro"
KIMI_SERVING = "kimi-k3-1-pro-sglang-b300-cc.yaml"
REAX_SERVING = "reax-1-4-b200-dallas-cc.yaml"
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


def other_capture(w: Path, name: str, captures: Path = C5_CAPTURES) -> None:
    """Feed the added record an earlier revision's capture of another backend."""
    shutil.copytree(captures / name, w / "source-captures" / name)
    manifest(w, lambda m: add(m)["captures"][0].update(dir=f"source-captures/{name}"))


def set_annotation(n: Path, initdata: bytes) -> None:
    sub(n / SERVING, r"^(\s+" + re.escape(ANNOTATION) + r":\s*)\"?[A-Za-z0-9+/=]+\"?\s*$",
        lambda match: match.group(1) + '"' + base64.b64encode(gzip.compress(initdata)).decode() + '"')


def other_image_digest(path: Path) -> None:
    """Change one hex digit of the digest the serving manifest pins its image by."""
    sub(path, r"^(\s+image:\s*\S+@sha256:)([0-9a-f])",
        lambda match: match.group(1) + ("0" if match.group(2) != "0" else "1"))


def kept_initdata_of_another_image(n: Path) -> None:
    """A kept backend's InitData no longer names the record's image (digests.json follows)."""
    toml = n / OUT / "reax-1-4-dallas.initdata.toml"
    text, count = re.subn(r"@sha256:([0-9a-f])", lambda match: "@sha256:" + ("0" if match.group(1) != "0" else "1"),
                          toml.read_text())
    assert count >= 1
    toml.write_text(text)
    edit_json(n / OUT / "digests.json",
              lambda d: d["reax-1-4-dallas"].update(initdata_sha384=hashlib.sha384(toml.read_bytes()).hexdigest()))


def redeployed_without_a_new_capture(n: Path) -> None:
    """<nim-dir> describes a new InitData, consistently; the capture is the old one."""
    toml = n / OUT / f"{POLICY}.initdata.toml"
    toml.write_bytes(toml.read_bytes() + b"\n# changed\n")
    edit_json(n / OUT / "digests.json",
              lambda d: d[POLICY].update(initdata_sha384=hashlib.sha384(toml.read_bytes()).hexdigest()))
    set_annotation(n, toml.read_bytes())


CASES = {
    "redeployed with a new InitData, capture not taken again": lambda w, n, p: redeployed_without_a_new_capture(n),
    "InitData text altered": lambda w, n, p: (n / OUT / f"{POLICY}.initdata.toml").write_bytes(
        (n / OUT / f"{POLICY}.initdata.toml").read_bytes() + b"\n"),
    "InitData file missing": lambda w, n, p: (n / OUT / f"{POLICY}.initdata.toml").unlink(),
    "digests.json disagrees with the InitData": lambda w, n, p: edit_json(
        n / OUT / "digests.json", lambda d: d[POLICY].update(initdata_sha384="00" * 48)),
    "digests.json names another backend's digest": lambda w, n, p: edit_json(
        n / OUT / "digests.json", lambda d: d[POLICY].update(initdata_sha384=d[KIMI_POLICY]["initdata_sha384"])),
    "digests.json digest in upper case": lambda w, n, p: edit_json(
        n / OUT / "digests.json", lambda d: d[POLICY].update(initdata_sha384=d[POLICY]["initdata_sha384"].upper())),
    "digests.json has no entry for the policy": lambda w, n, p: edit_json(
        n / OUT / "digests.json", lambda d: d.pop(POLICY)),
    "digests.json does not list the serving manifest": lambda w, n, p: edit_json(
        n / OUT / "digests.json", lambda d: d[POLICY].update(manifests=["another.yaml"])),
    "manifest InitData policy of another backend": lambda w, n, p: manifest(
        w, lambda m: add(m).update(initdata_policy=KIMI_POLICY)),
    "manifest serving manifest of another backend": lambda w, n, p: manifest(
        w, lambda m: add(m).update(serving_manifest=KIMI_SERVING)),
    "serving manifest names another image than the InitData": lambda w, n, p: other_image_digest(n / SERVING),
    "serving manifest names a second image": lambda w, n, p: sub(
        n / SERVING, r"^(\s+)(image:\s*\S+)\s*$", r"\1\2\n\1image: docker.io/library/busybox:1.38.0"),
    "serving manifest image not pinned by digest": lambda w, n, p: sub(
        n / SERVING, r"^(\s+image:\s*\S+)@sha256:[0-9a-f]{64}\s*$", r"\1"),
    "serving manifest annotation holds another InitData": lambda w, n, p: set_annotation(
        n, (n / OUT / f"{KIMI_POLICY}.initdata.toml").read_bytes()),
    "serving manifest runtime class differs": lambda w, n, p: sub(
        n / SERVING, r"^(\s+runtimeClassName:\s*)\S+\s*$", r"\1kata-qemu-tdx-runtime-rs"),
    "serving manifest requests another number of GPUs": lambda w, n, p: sub(
        n / SERVING, r"^(\s+nvidia\.com/[\w.-]+:\s*)\"?\d+\"?\s*$", r'\1"64"'),
    "serving manifest KUBETEE_EVIDENCE_GPU_COUNT is another number": lambda w, n, p: sub(
        n / SERVING, r"^(\s+- name:\s*KUBETEE_EVIDENCE_GPU_COUNT\s*\n\s+value:\s*)\"?\d+\"?", r'\1"64"'),
    "serving manifest loads another checkpoint": lambda w, n, p: (
        sub(n / SERVING, r'snapshot_download\("[^"]+"', 'snapshot_download("example/another-checkpoint"')
        if ADD.get("checkpoint_loader") == "snapshot_download"
        else sub(n / SERVING, r"^(\s+- --model-path=)\S+\s*$", r"\1example/another-checkpoint")),
    "serving manifest downloads another checkpoint revision": lambda w, n, p: (
        sub(n / SERVING, r'(snapshot_download\("[^"]+", revision=")[0-9a-f]', r"\g<1>f")
        if ADD.get("checkpoint_loader") == "snapshot_download"
        else manifest(w, lambda m: add(m).update(checkpoint="example/another-checkpoint"))),
    "manifest gpu_count is another number": lambda w, n, p: manifest(w, lambda m: add(m).update(gpu_count=64)),
    "GPU evidence counts another number of GPUs": lambda w, n, p: edit_json(
        w / DS / "envelope.json", lambda e: e["gpu"].update(count=64)),
    "GPU evidence without a count": lambda w, n, p: edit_json(
        w / DS / "envelope.json", lambda e: e["gpu"].pop("count")),
    "GPU evidence echoes another nonce": lambda w, n, p: edit_json(
        w / DS / "envelope.json", lambda e: e["gpu"].update(nonce_echoed="00" * 32)),
    "added record fed the Kimi capture": lambda w, n, p: other_capture(w, KIMI_CAPTURE),
    "added record fed the REAX-1.4 capture": lambda w, n, p: other_capture(w, REAX_CAPTURE),
    "added record fed the DeepSeek capture": lambda w, n, p: other_capture(w, DEEPSEEK_CAPTURE, C6_CAPTURES),
    "added record without a capture": lambda w, n, p: manifest(w, lambda m: add(m).update(captures=[])),
    "one record added twice (same id)": lambda w, n, p: manifest(w, lambda m: m["add"].append(dict(add(m)))),
    "two active records with the same registers": lambda w, n, p: manifest(
        w, lambda m: m["add"].append(dict(add(m), id_prefix=add(m)["id_prefix"] + "-again"))),
    "an active record missing from keep": lambda w, n, p: manifest(w, lambda m: m["keep"].pop(1)),
    "kept id unknown": lambda w, n, p: manifest(w, lambda m: m["keep"][0].update(id="nope")),
    "a retired record listed in keep": lambda w, n, p: manifest(
        w, lambda m: m["keep"].append({"id": MIMO_ID, "initdata_policy": "mimo-v2-6-pro-dallas",
                                       "serving_manifests": [KIMI_SERVING]})),
    "one id kept twice": lambda w, n, p: manifest(w, lambda m: m["keep"].append(dict(m["keep"][0]))),
    "kept record: InitData text altered": lambda w, n, p: (n / OUT / f"{KIMI_POLICY}.initdata.toml").write_bytes(
        (n / OUT / f"{KIMI_POLICY}.initdata.toml").read_bytes() + b"\n"),
    "kept record: serving manifest names another image": lambda w, n, p: other_image_digest(n / REAX_SERVING),
    "kept record: InitData and digests.json of another image, consistently": lambda w, n, p: kept_initdata_of_another_image(n),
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
    work = tmp / "v7"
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
    count = len(json.loads(PUBLISHED.read_text())["records"]) + len(MANIFEST["add"])
    ok = r.returncode == 0 and written == committed and len(committed) == count
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'} baseline: writes the {count} committed entries byte for byte")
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
