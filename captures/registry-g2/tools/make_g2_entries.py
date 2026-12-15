#!/usr/bin/env python3
"""Write the registry entries for the new backend InitData (fail closed).

  make_g2_entries.py <manifest.json> <v3-entries-dir> <initdata-dir> <out-entries-dir>

For each manifest record, the new entry is the v3 record `base_record` with one
register changed: MRCONFIGID becomes the SHA-384 of the backend's new InitData.
Nothing else in the guest changes at that restart (same image, runtime class,
kernel parameters and VM size), so MRTD and RTMR0-3 stay as observed today.

Checks, every one fatal:
  * the source capture verified (verdict PASS; TCB, QE and TDX module status
    UpToDate), and its quote digest and registers recompute from the raw quote;
  * its trailing zero padding is exactly the manifest's count;
  * its six registers equal the v3 base record's six registers, and its
    MRCONFIGID is the old value: the live backend matched that record;
  * the new MRCONFIGID is SHA-384(<initdata-dir>/<initdata_policy>.initdata.toml),
    differs from the old one and from every other entry's MRCONFIGID.
The InitData text is read, never copied: only its digest is published.

Paths in the manifest are relative to the manifest. Entries in <v3-entries-dir>
whose id is one this manifest produces are ignored, so the repository's entries/
can be passed as it is. The v3 entries are not
changed: the revision is additive (old and new values both match).
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import sys
from pathlib import Path

BODY = 48  # TD report body offset inside a v4 quote
REGISTER_OFFSETS = {"mrtd": 136, "mrconfigid": 184, "rtmr0": 328, "rtmr1": 376, "rtmr2": 424, "rtmr3": 472}
REQUIRED_STATUS = "UpToDate"
HEX96 = re.compile(r"[0-9a-f]{96}")


def strip(value: str) -> str:
    return value.removeprefix("hex:").lower()


def check_source(base: Path, src: dict) -> tuple[dict, list[str]]:
    d = base / src["dir"]
    verification = json.loads((d / "verification.json").read_text())
    envelope = json.loads((d / "envelope.json").read_text())
    raw = base64.b64decode(envelope["quote"] + "=" * (-len(envelope["quote"]) % 4))
    problems = []
    if verification.get("verdict") != "PASS":
        problems.append(f"{d}: verdict {verification.get('verdict')}")
    if "sha256:" + hashlib.sha256(raw).hexdigest() != verification.get("quote_sha256"):
        problems.append(f"{d}: sha256(quote) != verification.json quote_sha256")
    canonical = 636 + int.from_bytes(raw[632:636], "little")  # header + body + sig length + sig data
    pad = len(raw) - canonical
    if pad < 0 or any(raw[canonical:]):
        problems.append(f"{d}: quote shorter than its declared length, or non-zero bytes after it")
    if "sha256:" + hashlib.sha256(raw[:canonical]).hexdigest() != verification.get("canonical_quote_sha256"):
        problems.append(f"{d}: sha256(canonical quote) != verification.json canonical_quote_sha256")
    if pad != src["accept_zero_padding"] or verification.get("trailing_zero_padding") != pad:
        problems.append(f"{d}: trailing zero padding {pad} != manifest {src['accept_zero_padding']}")
    regs = {}
    for name, offset in REGISTER_OFFSETS.items():
        regs[name] = raw[BODY + offset:BODY + offset + 48].hex()
        if regs[name] != verification["registers"].get(name):
            problems.append(f"{d}: {name} in the quote != verification.json")
    for field in ("tcb_status", "qe_tcb_status", "tdx_module_status"):
        if verification.get(field) != REQUIRED_STATUS:
            problems.append(f"{d}: {field} is {verification.get(field)}, required {REQUIRED_STATUS}")
    if envelope.get("tee") != "tdx":
        problems.append(f"{d}: envelope tee is not tdx")
    return {"regs": regs, "verification": verification}, problems


def main() -> int:
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    manifest_path, v3_dir, initdata_dir, out_dir = (Path(p) for p in sys.argv[1:])
    base = manifest_path.parent
    manifest = json.loads(manifest_path.read_text())
    old = manifest["old_mrconfigid"]
    produced = {r["id"] for r in manifest["records"]}
    v3 = {}
    for p in sorted(v3_dir.glob("*.json")):
        e = json.loads(p.read_text())
        if e["id"] not in produced:  # this tool's own earlier output is not a base
            v3[e["id"]] = e
    problems: list[str] = []
    out: list[dict] = []
    new_values = [r["mrconfigid"] for r in manifest["records"]]
    if len(set(new_values)) != len(new_values):
        problems.append("two manifest records share one MRCONFIGID")
    for r in manifest["records"]:
        rid = r["id"]
        if rid in v3:
            problems.append(f"{rid}: id already used by an existing entry")
        b = v3.get(r["base_record"])
        if b is None or b.get("status", "active") != "active":
            problems.append(f"{rid}: base record {r['base_record']} missing or not active")
            continue
        bm = {k: strip(v) for k, v in b["measurements"].items() if not k.startswith("_")}
        if set(bm) != set(REGISTER_OFFSETS):
            problems.append(f"{rid}: base record does not declare exactly {sorted(REGISTER_OFFSETS)}")
            continue
        if bm["mrconfigid"] != old:
            problems.append(f"{rid}: base record MRCONFIGID is not the old value")
        src, p = check_source(base, r["register_source"])
        problems += [f"{rid}: {x}" for x in p]
        if src["regs"] != bm:
            diff = sorted(k for k in bm if bm[k] != src["regs"].get(k))
            problems.append(f"{rid}: source capture registers differ from the base record: {diff}")
        new = r["mrconfigid"]
        if not HEX96.fullmatch(new) or new == old:
            problems.append(f"{rid}: new MRCONFIGID malformed or equal to the old value")
        if any(strip(e["measurements"].get("mrconfigid", "")) == new for e in v3.values()):
            problems.append(f"{rid}: new MRCONFIGID already in an existing entry")
        toml = initdata_dir / f"{r['initdata_policy']}.initdata.toml"
        if not toml.is_file():
            problems.append(f"{rid}: {toml} not found")
        elif hashlib.sha384(toml.read_bytes()).hexdigest() != new:
            problems.append(f"{rid}: SHA-384({toml.name}) != manifest MRCONFIGID")
        v = src["verification"]
        s = r["register_source"]
        regs = dict(src["regs"], mrconfigid=new)
        out.append({
            "id": rid,
            "model": b["model"],
            "role": b["role"],
            "subject": b["subject"],
            "tee": "tdx",
            "runtime_class": b["runtime_class"],
            "status": "active",
            "image_ref": manifest["image_ref"],
            "captured_at": s["captured_at"],
            "initdata": {
                "algorithm": "sha384",
                "annotation": b["initdata"]["annotation"],
                "role": b["initdata"]["role"],
                "kbs_url": b["initdata"]["kbs_url"],
                "sha384": new,
                "text": "not published; MRCONFIGID is its SHA-384",
            },
            "measurements": {
                "_capture": ("Derived. MRTD and RTMR0-3 observed in the quote named in provenance; "
                             "MRCONFIGID is the SHA-384 of the backend's new InitData, not yet observed."),
                **{k: "hex:" + regs[k] for k in ("mrconfigid", "mrtd", "rtmr0", "rtmr1", "rtmr2", "rtmr3")},
            },
            "provenance": {
                "image_ref": manifest["image_ref"],
                "mrconfigid_observed": False,
                "derived_from": r["base_record"],
                "registers_observed": {
                    "captured_at": s["captured_at"],
                    "quote_sha256": v["quote_sha256"],
                    "canonical_quote_sha256": v["canonical_quote_sha256"],
                    "tdx_tcb_status": v["tcb_status"],
                    "qe_tcb_status": v["qe_tcb_status"],
                    "tdx_module_status": v["tdx_module_status"],
                    "evidence": s["evidence"],
                },
                "derivation": ("At this restart the backend changes only its InitData: same image, "
                               "runtime class, kernel parameters and VM size. A capture after the "
                               "restart replaces this record."),
            },
        })
    if problems:
        print("REFUSED, nothing written:", file=sys.stderr)
        for x in problems:
            print("  " + x, file=sys.stderr)
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    for e in out:
        (out_dir / f"{e['id']}.json").write_text(json.dumps(e, indent=2) + "\n")
        print(f"wrote {e['id']}.json (base {e['provenance']['derived_from']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
