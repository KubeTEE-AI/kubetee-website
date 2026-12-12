#!/usr/bin/env python3
"""Write the complete revision 6 entry set (fail closed).

Revision 6 = make_v5_entries.py plus one list, `keep`: active records carried
unchanged into the new revision. A kept record must be active, its MRCONFIGID
must be the SHA-384 of the InitData its policy generates today, and every
serving manifest it names must pin exactly its image. Nothing about it is
re-observed, so no capture is needed for it.

  make_v6_entries.py <manifest.json> <published-v5.json> <nim-dir> <out-entries-dir>

<published-v5.json> is the signed revision 5 as served (public/.well-known/...).
<nim-dir> is `nim/` of KubeTEE's internal repository at the commit the backends
run: its `agent-policy/out/<policy>.initdata.toml`, `agent-policy/out/digests.json`
and the serving manifests. The InitData text is read, never copied: only its
SHA-384 is published.

The output is every record of revision 5, one `<id>.json` per record, written
as `json.dumps(record, indent=2)`, the format of the repository's `entries/`:

  * every revision 5 record, unchanged, unless the manifest retires it
    (`status: "retired"` plus a `retired` note) or records an observation for it
    (provenance only; its registers must equal the observed quotes exactly);
  * one added record per manifest `add` item, all six registers taken from the
    verified quotes.

Checks, every one fatal (nothing is written when any fails):
  * the published document is the manifest's previous version and transition hash;
  * each capture verified (verdict PASS; TDX TCB, QE and TDX module status
    UpToDate), its quote digest, canonical digest, padding and registers
    recompute from the raw quote, it is TDX evidence, and every capture of one
    record has the same six registers;
  * MRCONFIGID = SHA-384(<policy>.initdata.toml) = digests.json = manifest;
  * the added record's image_ref is the image its serving manifest names, and
    the capture's runtime class is the record's;
  * retired and observed ids exist and are active in revision 5; ids are new;
  * after the change, no two active records declare the same registers, every
    model the manifest retires has no active record, and every MRCONFIGID of an
    active record is the SHA-384 of an InitData named in the manifest.
"""
from __future__ import annotations

import base64
import copy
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
ANNOTATION = "io.katacontainers.config.hypervisor.cc_init_data"
EVIDENCE = "KubeTEE-AI/kubetee-website captures/registry-v6/{dir}/"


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
    listed = json.loads((nim / "agent-policy" / "out" / "digests.json").read_text()).get(policy, {})
    if listed.get("initdata_sha384") != digest:
        problems.append(f"{who}: digests.json {policy} != SHA-384({policy}.initdata.toml)")
    return digest


def serving_images(path: Path) -> list[str]:
    """Every container image a serving manifest names (uncommented `image:` lines)."""
    if not path.is_file():
        return []
    return re.findall(r"^\s+image:\s*(\S+)\s*$", path.read_text(), re.M)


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
    manifest_path, v4_path, nim, out_dir = (Path(p) for p in sys.argv[1:])
    base = manifest_path.parent
    m = json.loads(manifest_path.read_text())
    v4 = json.loads(v4_path.read_text())
    problems: list[str] = []
    if v4.get("version") != m["previous"]["version"] or \
            (v4.get("chain") or {}).get("transition_hash") != m["previous"]["transition_hash"]:
        problems.append("published document is not the manifest's previous revision")
    records = [copy.deepcopy(r) for r in v4["records"]]
    by_id = {r["id"]: r for r in records}
    known_digests: set[str] = set()

    for item in m.get("keep", []):
        r = by_id.get(item["id"])
        who = f"keep {item['id']}"
        if r is None or r.get("status") != "active":
            problems.append(f"{who}: not an active record of the previous revision")
            continue
        digest = initdata_digest(nim, item["initdata_policy"], problems, who)
        known_digests.add(digest or "")
        if digest != declared(r).get("mrconfigid") or r["initdata"]["sha384"] != digest:
            problems.append(f"{who}: record MRCONFIGID != SHA-384({item['initdata_policy']}.initdata.toml)")
        for name in item["serving_manifests"]:
            if serving_images(nim / name) != [r["image_ref"]]:
                problems.append(f"{who}: {name} does not name exactly the record's image")

    for item in m["retire"]:
        r = by_id.get(item["id"])
        if r is None or r.get("status") != "active":
            problems.append(f"retire {item['id']}: not an active revision 5 record")
            continue
        r["status"] = "retired"
        r["retired"] = {"on": m["retired_on"], "reason": item["reason"]}

    for item in m["observe"]:
        r = by_id.get(item["id"])
        who = f"observe {item['id']}"
        if r is None or r.get("status") != "active":
            problems.append(f"{who}: not an active revision 5 record")
            continue
        digest = initdata_digest(nim, item["initdata_policy"], problems, who)
        known_digests.add(digest or "")
        regs_r = declared(r)
        if set(regs_r) != set(REGISTER_OFFSETS):
            problems.append(f"{who}: record does not declare exactly the six registers")
            continue
        if digest != regs_r["mrconfigid"] or r["initdata"]["sha384"] != digest:
            problems.append(f"{who}: record MRCONFIGID != SHA-384({item['initdata_policy']}.initdata.toml)")
        for name in item["serving_manifests"]:
            if serving_images(nim / name) != [r["image_ref"]]:
                problems.append(f"{who}: {name} does not name exactly the record's image")
        blocks = []
        nodes = set()
        for cap in item["captures"]:
            c, p = check_capture(base, cap)
            problems += [f"{who}: {x}" for x in p]
            if c["regs"] != regs_r:
                problems.append(f"{who}: {cap['dir']} registers differ from the record: "
                                f"{sorted(k for k in regs_r if regs_r[k] != c['regs'].get(k))}")
            if c["envelope"].get("runtime_class") != r["runtime_class"]:
                problems.append(f"{who}: {cap['dir']} runtime class differs from the record")
            nodes.add(cap["node"])
            blocks.append(observed_block(c, cap))
        if set(item["require_nodes"]) - nodes:
            problems.append(f"{who}: no capture from {sorted(set(item['require_nodes']) - nodes)}")
        r["measurements"]["_capture"] = item["capture_note"]
        r["provenance"]["mrconfigid_observed"] = True
        r["provenance"]["observed_after_restart"] = blocks

    for item in m["add"]:
        rid = item["id"]
        who = f"add {rid}"
        if rid in by_id:
            problems.append(f"{who}: id already used by a revision 5 record")
            continue
        digest = initdata_digest(nim, item["initdata_policy"], problems, who)
        known_digests.add(digest or "")
        if not HEX96.fullmatch(item["mrconfigid"]) or digest != item["mrconfigid"]:
            problems.append(f"{who}: manifest MRCONFIGID != SHA-384({item['initdata_policy']}.initdata.toml)")
        if serving_images(nim / item["serving_manifest"]) != [item["image_ref"]]:
            problems.append(f"{who}: {item['serving_manifest']} does not name exactly image {item['image_ref']}")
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
            if c["regs"]["mrconfigid"] != item["mrconfigid"]:
                problems.append(f"{who}: {cap['dir']} MRCONFIGID {c['regs']['mrconfigid'][:8]} != manifest")
            if c["envelope"].get("runtime_class") != item["runtime_class"]:
                problems.append(f"{who}: {cap['dir']} runtime class {c['envelope'].get('runtime_class')}")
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
            "image_ref": item["image_ref"],
            "captured_at": first["meta"]["captured_at"],
            "initdata": {
                "algorithm": "sha384",
                "annotation": ANNOTATION,
                "role": env.get("role"),
                "kbs_url": item["kbs_url"],
                "sha384": item["mrconfigid"],
                "text": "not published; MRCONFIGID is its SHA-384",
            },
            "measurements": {
                "_capture": ("Observed. All six registers are read from the verified quote named in "
                             "provenance; MRCONFIGID equals the SHA-384 of the backend's InitData."),
                **{k: "hex:" + first["regs"][k] for k in ORDER},
            },
            "provenance": {
                "image_ref": item["image_ref"],
                "gateway_model": item["gateway_model"],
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
    for model in m["retire_models"]:
        if any(r["model"] == model for r in active):
            problems.append(f"model {model} still has an active record")

    if problems:
        print("REFUSED, nothing written:", file=sys.stderr)
        for x in problems:
            print("  " + x, file=sys.stderr)
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    for r in records:
        (out_dir / f"{r['id']}.json").write_text(json.dumps(r, indent=2) + "\n")
        print(f"wrote [{r['status']}] {r['id']}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
