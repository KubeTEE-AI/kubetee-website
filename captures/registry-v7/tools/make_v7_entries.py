#!/usr/bin/env python3
"""Write the complete revision 7 entry set (fail closed).

  make_v7_entries.py <manifest.json> <published-v6.json> <nim-dir> <out-entries-dir>
  make_v7_entries.py <manifest.json> <published-v6.json> <nim-dir> --print-expected

<published-v6.json> is the signed revision 6 as served (public/.well-known/...).
<nim-dir> is `nim/` of KubeTEE's internal repository at the commit the backends
run: its `agent-policy/out/<policy>.initdata.toml`, `agent-policy/out/digests.json`
and the serving manifests. The InitData text is read, never copied: only its
SHA-384 is published.

The output is every record of revision 7, one `<id>.json` per record, written
as `json.dumps(record, indent=2)`, the format of the repository's `entries/`:

  * every revision 6 record, unchanged (active and retired alike);
  * one added record per manifest `add` item, all six registers taken from the
    verified quote.

The manifest names no digest, image or record id for an added record. They are
read from <nim-dir>, so a new deployment needs a new capture and no edit here:
the expected MRCONFIGID is `digests.json`'s value for the record's policy, the
image is the one image the serving manifest names, and the id is
`<id_prefix>-<image tag without "initdata-">-initdata-<first 8 hex of MRCONFIGID>`.
`--print-expected` prints these (JSON) and writes nothing.

Checks, every one fatal (nothing is written when any fails):
  * the published document is the manifest's previous version and transition hash;
  * the manifest's `keep` list names exactly the active revision 6 records; for
    each, MRCONFIGID = SHA-384(<policy>.initdata.toml) = digests.json, every
    serving manifest listed names exactly the record's image, and the InitData
    names that image (the backend still runs what the record declares);
  * each capture verified (verdict PASS; TDX TCB, QE and TDX module status
    UpToDate), its quote digest, canonical digest, padding and registers
    recompute from the raw quote, it is TDX evidence from a fresh-nonce mint, and
    the verified statement carries the request's nonce;
  * for an added record: MRCONFIGID in the quote = digests.json =
    SHA-384(<policy>.initdata.toml) = SHA-384 of the InitData inside the
    serving manifest's `cc_init_data` annotation; digests.json lists the serving
    manifest for that policy; the serving manifest names exactly one image,
    pinned as `name:tag@sha256:digest`, and the InitData names that same image
    (so the image is bound to the MRCONFIGID the quote carries); the runtime class of the capture, the manifest and the serving
    manifest's `runtimeClassName` agree; the GPU evidence echoes the request's
    nonce and counts exactly `gpu_count` GPUs, the number the serving manifest
    requests and sets as KUBETEE_EVIDENCE_GPU_COUNT; the serving manifest loads
    the manifest's `checkpoint` (`--model-path=`, or with `checkpoint_loader`
    `snapshot_download`, exactly one download of it at `checkpoint_revision`);
  * ids are new; after the change no two active records declare the same
    registers and every active MRCONFIGID is the SHA-384 of an InitData this
    manifest names; the result is revision 6's records, each unchanged, plus
    the added ones.
"""
from __future__ import annotations

import base64
import copy
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

BODY = 48  # TD report body offset inside a v4 quote
REGISTER_OFFSETS = {"mrtd": 136, "mrconfigid": 184, "rtmr0": 328, "rtmr1": 376, "rtmr2": 424, "rtmr3": 472}
ORDER = ("mrconfigid", "mrtd", "rtmr0", "rtmr1", "rtmr2", "rtmr3")
REQUIRED_STATUS = "UpToDate"
HEX96 = re.compile(r"[0-9a-f]{96}")
PINNED_IMAGE = re.compile(r"[a-z0-9./_-]+:([A-Za-z0-9._-]+)@sha256:[0-9a-f]{64}")
ANNOTATION = "io.katacontainers.config.hypervisor.cc_init_data"
EVIDENCE = "KubeTEE-AI/kubetee-website captures/registry-v7/{dir}/"


def strip(value: str) -> str:
    return value.removeprefix("hex:").lower()


def declared(rec: dict) -> dict:
    return {k: strip(v) for k, v in rec["measurements"].items() if not k.startswith("_")}


def check_capture(base: Path, cap: dict) -> tuple[dict, list[str]]:
    d = base / cap["dir"]
    problems: list[str] = []
    verification = json.loads((d / "verification.json").read_text())
    envelope = json.loads((d / "envelope.json").read_text())
    meta = json.loads((d / "capture.json").read_text())
    raw = base64.b64decode(envelope["quote"] + "=" * (-len(envelope["quote"]) % 4))
    if verification.get("verdict") != "PASS":
        problems.append(f"{cap['dir']}: verdict {verification.get('verdict')}")
    if "sha256:" + hashlib.sha256(raw).hexdigest() != verification.get("quote_sha256"):
        problems.append(f"{cap['dir']}: sha256(quote) != verification.json quote_sha256")
    canonical = 636 + int.from_bytes(raw[632:636], "little")  # header + body + sig length + sig data
    pad = len(raw) - canonical
    if pad < 0 or any(raw[canonical:]):
        problems.append(f"{cap['dir']}: quote shorter than its declared length, or non-zero bytes after it")
    if "sha256:" + hashlib.sha256(raw[:canonical]).hexdigest() != verification.get("canonical_quote_sha256"):
        problems.append(f"{cap['dir']}: sha256(canonical quote) != verification.json canonical_quote_sha256")
    if pad != cap["accept_zero_padding"] or verification.get("trailing_zero_padding") != pad:
        problems.append(f"{cap['dir']}: trailing zero padding {pad} != manifest {cap['accept_zero_padding']}")
    regs = {}
    for name, offset in REGISTER_OFFSETS.items():
        regs[name] = raw[BODY + offset:BODY + offset + 48].hex()
        if regs[name] != verification.get("registers", {}).get(name):
            problems.append(f"{cap['dir']}: {name} in the quote != verification.json")
    for field in ("tcb_status", "qe_tcb_status", "tdx_module_status"):
        if verification.get(field) != REQUIRED_STATUS:
            problems.append(f"{cap['dir']}: {field} is {verification.get(field)}, required {REQUIRED_STATUS}")
    if envelope.get("tee") != "tdx" or envelope.get("schema") != "kubetee.tdx-evidence/1":
        problems.append(f"{cap['dir']}: envelope is not kubetee.tdx-evidence/1 TDX evidence")
    if (verification.get("statement") or {}).get("nonce") != meta.get("nonce"):
        problems.append(f"{cap['dir']}: verified statement nonce != capture.json nonce")
    if meta.get("evidence_source") != "fresh-nonce":
        problems.append(f"{cap['dir']}: evidence source is not fresh-nonce")
    return {"regs": regs, "verification": verification, "envelope": envelope, "meta": meta}, problems


def initdata_digest(nim: Path, policy: str, problems: list[str], who: str) -> str | None:
    toml = nim / "agent-policy" / "out" / f"{policy}.initdata.toml"
    if not toml.is_file():
        problems.append(f"{who}: {policy}.initdata.toml not found")
        return None
    digest = hashlib.sha384(toml.read_bytes()).hexdigest()
    if listed_policy(nim, policy).get("initdata_sha384") != digest:
        problems.append(f"{who}: digests.json {policy} != SHA-384({policy}.initdata.toml)")
    return digest


def initdata_names_image(nim: Path, policy: str, image: str) -> bool:
    """The InitData (whose SHA-384 the quote carries as MRCONFIGID) names this image."""
    toml = nim / "agent-policy" / "out" / f"{policy}.initdata.toml"
    return bool(image) and toml.is_file() and image in toml.read_text()


def listed_policy(nim: Path, policy: str) -> dict:
    return json.loads((nim / "agent-policy" / "out" / "digests.json").read_text()).get(policy, {})


def manifest_text(path: Path) -> str:
    """A serving manifest without its comment lines."""
    if not path.is_file():
        return ""
    return "\n".join(line for line in path.read_text().splitlines() if not line.lstrip().startswith("#"))


def serving_images(path: Path) -> list[str]:
    """Every container image a serving manifest names (uncommented `image:` lines)."""
    return re.findall(r"^\s+image:\s*(\S+)\s*$", manifest_text(path), re.M)


def annotation_digests(path: Path) -> list[str]:
    """SHA-384 of the InitData inside every `cc_init_data` annotation (gzip, base64)."""
    out = []
    for value in re.findall(r"^\s+" + re.escape(ANNOTATION) + r":\s*\"?([A-Za-z0-9+/=]+)\"?\s*$",
                            manifest_text(path), re.M):
        try:
            out.append(hashlib.sha384(gzip.decompress(base64.b64decode(value))).hexdigest())
        except (OSError, ValueError, EOFError):
            out.append("undecodable")
    return out


def expected(nim: Path, item: dict, who: str) -> tuple[dict, list[str]]:
    """What <nim-dir> says an added record must be: MRCONFIGID, image and id."""
    problems: list[str] = []
    policy = item["initdata_policy"]
    listed = listed_policy(nim, policy)
    digest = listed.get("initdata_sha384") or ""
    if not HEX96.fullmatch(digest):
        problems.append(f"{who}: digests.json has no SHA-384 for {policy}")
    file_digest = initdata_digest(nim, policy, problems, who)
    if item["serving_manifest"] not in listed.get("manifests", []):
        problems.append(f"{who}: digests.json does not list {item['serving_manifest']} for {policy}")
    images = serving_images(nim / item["serving_manifest"])
    image = images[0] if len(images) == 1 else ""
    pinned = PINNED_IMAGE.fullmatch(image)
    if not pinned:
        problems.append(f"{who}: {item['serving_manifest']} does not name exactly one image pinned as "
                        f"name:tag@sha256:digest (it names {images})")
    if pinned and not initdata_names_image(nim, policy, image):
        problems.append(f"{who}: {policy}.initdata.toml does not name the image of {item['serving_manifest']}: "
                        "the serving manifest and the InitData describe different deployments")
    tag = pinned.group(1).replace("initdata-", "") if pinned else "unknown"
    ok = HEX96.fullmatch(digest) and digest == file_digest
    return {"mrconfigid": digest if ok else "", "image_ref": image,
            "id": f"{item['id_prefix']}-{tag}-initdata-{digest[:8]}"}, problems


def check_serving_manifest(path: Path, item: dict, want: dict, who: str) -> list[str]:
    """What the serving manifest of an added record must say."""
    text = manifest_text(path)
    name = path.name
    problems = []
    if annotation_digests(path) != [want["mrconfigid"]]:
        problems.append(f"{who}: {name} cc_init_data annotation is not the InitData of MRCONFIGID "
                        f"{want['mrconfigid'][:8] or '(unknown)'}")
    if re.findall(r"^\s+runtimeClassName:\s*(\S+)\s*$", text, re.M) != [item["runtime_class"]]:
        problems.append(f"{who}: {name} runtimeClassName is not {item['runtime_class']}")
    want = str(item["gpu_count"])
    quantities = re.findall(r"^\s+nvidia\.com/[\w.-]+:\s*\"?(\d+)\"?\s*$", text, re.M)
    if not quantities or set(quantities) != {want}:
        problems.append(f"{who}: {name} requests {quantities} GPUs, manifest gpu_count {want}")
    if re.findall(r"^\s+- name:\s*KUBETEE_EVIDENCE_GPU_COUNT\s*\n\s+value:\s*\"?(\d+)\"?\s*$", text, re.M) != [want]:
        problems.append(f"{who}: {name} KUBETEE_EVIDENCE_GPU_COUNT is not {want}")
    if item.get("checkpoint_loader") == "snapshot_download":
        # REAX engine: the startup downloads one pinned Hub revision.
        loads = re.findall(r'snapshot_download\("([^"]+)", revision="([0-9a-f]{40})"', text)
        if loads != [(item["checkpoint"], item["checkpoint_revision"])]:
            problems.append(f"{who}: {name} does not download exactly {item['checkpoint']} at "
                            f"{item['checkpoint_revision']} (it downloads {loads})")
    elif re.findall(r"^\s+- --model-path=(\S+)\s*$", text, re.M) != [item["checkpoint"]]:
        problems.append(f"{who}: {name} does not load exactly checkpoint {item['checkpoint']}")
    return problems


def observed_block(c: dict, cap: dict) -> dict:
    v = c["verification"]
    return {
        "captured_at": c["meta"]["captured_at"],
        "node": cap["node"],
        "quote_sha256": v["quote_sha256"],
        "canonical_quote_sha256": v["canonical_quote_sha256"],
        "tdx_tcb_status": v["tcb_status"],
        "qe_tcb_status": v["qe_tcb_status"],
        "tdx_module_status": v["tdx_module_status"],
        "evidence": EVIDENCE.format(dir=cap["dir"]),
    }


def main() -> int:
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    manifest_path, v6_path, nim, out_dir = (Path(p) for p in sys.argv[1:])
    base = manifest_path.parent
    m = json.loads(manifest_path.read_text())
    if sys.argv[4] == "--print-expected":
        found = [expected(nim, item, f"add {item['id_prefix']}") for item in m["add"]]
        for _, p in found:
            for x in p:
                print(x, file=sys.stderr)
        print(json.dumps([dict(want, label=item["label"]) for (want, _), item in zip(found, m["add"])], indent=1))
        return 1 if any(p for _, p in found) else 0
    v6 = json.loads(v6_path.read_text())
    problems: list[str] = []
    if v6.get("version") != m["previous"]["version"] or \
            (v6.get("chain") or {}).get("transition_hash") != m["previous"]["transition_hash"]:
        problems.append("published document is not the manifest's previous revision")
    records = [copy.deepcopy(r) for r in v6["records"]]
    by_id = {r["id"]: r for r in records}
    known_digests: set[str] = set()

    kept = [item["id"] for item in m["keep"]]
    active_v6 = {r["id"] for r in records if r.get("status") == "active"}
    if len(kept) != len(set(kept)):
        problems.append("keep: an id is listed twice")
    for rid in sorted(active_v6 - set(kept)):
        problems.append(f"keep: active revision 6 record {rid} is not listed")
    for item in m["keep"]:
        r = by_id.get(item["id"])
        who = f"keep {item['id']}"
        if r is None or r.get("status") != "active":
            problems.append(f"{who}: not an active revision 6 record")
            continue
        digest = initdata_digest(nim, item["initdata_policy"], problems, who)
        known_digests.add(digest or "")
        regs_r = declared(r)
        if set(regs_r) != set(REGISTER_OFFSETS):
            problems.append(f"{who}: record does not declare exactly the six registers")
            continue
        if digest != regs_r["mrconfigid"] or r["initdata"]["sha384"] != digest:
            problems.append(f"{who}: record MRCONFIGID != SHA-384({item['initdata_policy']}.initdata.toml)")
        if not item["serving_manifests"]:
            problems.append(f"{who}: no serving manifest")
        for name in item["serving_manifests"]:
            if serving_images(nim / name) != [r["image_ref"]]:
                problems.append(f"{who}: {name} does not name exactly the record's image")
        if not initdata_names_image(nim, item["initdata_policy"], r["image_ref"]):
            problems.append(f"{who}: {item['initdata_policy']}.initdata.toml does not name the record's image")

    for item in m["add"]:
        want, p = expected(nim, item, f"add {item['id_prefix']}")
        problems += p
        rid = want["id"]
        who = f"add {rid}"
        if rid in by_id:
            problems.append(f"{who}: id already used by another record")
            continue
        known_digests.add(want["mrconfigid"])
        problems += check_serving_manifest(nim / item["serving_manifest"], item, want, who)
        caps = []
        for cap in item["captures"]:
            c, p = check_capture(base, cap)
            problems += [f"{who}: {x}" for x in p]
            caps.append((c, cap))
        if not caps:
            problems.append(f"{who}: no capture")
            continue
        first = caps[0][0]
        for c, cap in caps:
            if c["regs"] != first["regs"]:
                problems.append(f"{who}: captures of one record measure different registers")
            if c["regs"]["mrconfigid"] != want["mrconfigid"]:
                problems.append(f"{who}: {cap['dir']} MRCONFIGID {c['regs']['mrconfigid'][:8]} is not the "
                                f"{want['mrconfigid'][:8] or '(unknown)'} that digests.json names for "
                                f"{item['initdata_policy']}: capture again (tools/recapture_v7.sh)")
            if c["envelope"].get("runtime_class") != item["runtime_class"]:
                problems.append(f"{who}: {cap['dir']} runtime class {c['envelope'].get('runtime_class')}")
            gpu = c["envelope"].get("gpu") or {}
            if str(gpu.get("count")) != str(item["gpu_count"]):  # the REAX engine reports a string
                problems.append(f"{who}: {cap['dir']} GPU evidence counts {gpu.get('count')} GPUs, "
                                f"manifest gpu_count {item['gpu_count']}")
            if gpu.get("nonce_echoed") != c["meta"].get("nonce"):
                problems.append(f"{who}: {cap['dir']} GPU evidence does not echo the request's nonce")
        env = first["envelope"]
        subject = (env.get("keyset") or {}).get("subject", "")
        rec = {
            "id": rid,
            "model": item["model"],
            "role": env.get("subject"),
            "subject": subject.removeprefix("kubetee.attestation.v1/"),
            "tee": "tdx",
            "runtime_class": item["runtime_class"],
            "status": "active",
            "image_ref": want["image_ref"],
            "captured_at": first["meta"]["captured_at"],
            "initdata": {
                "algorithm": "sha384",
                "annotation": ANNOTATION,
                "role": env.get("role"),
                "kbs_url": item["kbs_url"],
                "sha384": want["mrconfigid"],
                "text": "not published; MRCONFIGID is its SHA-384",
            },
            "measurements": {
                "_capture": ("Observed. All six registers are read from the verified quote named in "
                             "provenance; MRCONFIGID equals the SHA-384 of the backend's InitData."),
                **{k: "hex:" + first["regs"][k] for k in ORDER},
            },
            "provenance": {
                "image_ref": want["image_ref"],
                "gateway_model": item["gateway_model"],
                "checkpoint": item["checkpoint"],
                "mrconfigid_observed": True,
                "registers_observed": [observed_block(c, cap) for c, cap in caps],
            },
        }
        records.append(rec)
        by_id[rid] = rec

    active = [r for r in records if r.get("status") == "active"]
    seen: dict[tuple, str] = {}
    for r in active:
        key = tuple(sorted(declared(r).items()))
        if key in seen:
            problems.append(f"active records {seen[key]} and {r['id']} declare the same registers")
        seen[key] = r["id"]
        if declared(r).get("mrconfigid") not in known_digests:
            problems.append(f"active record {r['id']}: MRCONFIGID is not an InitData this manifest names")
    if records[:len(v6["records"])] != v6["records"] or len(records) != len(v6["records"]) + len(m["add"]):
        problems.append("the result is not revision 6's records, unchanged, plus the added ones")

    if problems:
        print("REFUSED, nothing written:", file=sys.stderr)
        for x in problems:
            print("  " + x, file=sys.stderr)
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    for r in records:
        (out_dir / f"{r['id']}.json").write_text(json.dumps(r, indent=2) + "\n")
        print(f"wrote [{r['status']}] {r['id']}.json")
    for note in m.get("never_sign", []):
        for r in records:
            if r.get("status") == "active" and declared(r).get("mrconfigid") == note["mrconfigid"]:
                print(f"NOT FOR SIGNING: {r['id']}: {note['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
