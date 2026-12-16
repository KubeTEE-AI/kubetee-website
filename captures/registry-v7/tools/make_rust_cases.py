#!/usr/bin/env python3
"""Write the case list of tools/registry_v7.rs from the manifest and the candidate.

  make_rust_cases.py <manifest.json> <v7-candidate.json> <published-v6.json> > rust-cases-v7.json

The added record's id, MRCONFIGID and capture are read from the candidate and the
manifest, so the list follows a new capture without an edit. The kept records'
captures (revision 5's in `../registry-v5/source-captures`, the DeepSeek one of
revision 6 in `../registry-v6/source-captures`) and the two 2026-12-08 quotes
(`../registry-g2/source-captures`) are fixed.
"""
from __future__ import annotations

import json
import sys

C5 = "../registry-v5/source-captures/"
C6 = "../registry-v6/source-captures/"
G2 = "../registry-g2/source-captures/"
KEPT = [  # (name, capture directory, record id prefix)
    ("kimi lu-b300-39", C5 + "kimi-k3-1-pro-lu-b300-39-20261210T175827Z", "kimi-k3.1-pro-mtls-evidence-freshgpu-"),
    ("kimi lu-b300-40", C5 + "kimi-k3-1-pro-lu-b300-40-20261210T180433Z", "kimi-k3.1-pro-mtls-evidence-freshgpu-"),
    ("reax-1.4", C5 + "reax-1-4-20261210T175724Z", "reax-1.4-"),
    ("h3-image", C5 + "minimax-h3-image-20261210T175747Z", "minimax-h3-image-"),
    ("h3 video", C5 + "minimax-h3-20261210T180112Z", "minimax-h3-vllm-omni-"),
    ("deepseek-1214", C6 + "deepseek-v4-1-flash-1214-20261215T063845Z", "deepseek-v4.1-flash-1214-"),
]
CANARY = "69a50a27bb74ce87e2d4522d22bed1fcd2588a6f13df2eb1354e31137ed9fc0bb0ebee80ec8dc34668034be9b8734be5"
RETIRED = "0484a58e5927efd31bf871c74bcc9f1768f4335bb92340176989b3c5b320f9341d772b9e3e9c4fe4d824613cc19e6e0b"


def case(name: str, directory: str, expect: str, mrconfigid: str | None = None) -> dict:
    out = {"name": name, "envelope": f"{directory}/envelope.json", "verification": f"{directory}/verification.json"}
    if mrconfigid:
        out["mrconfigid"] = mrconfigid
    out["expect"] = expect
    return out


def main() -> int:
    manifest, candidate, v6 = (json.load(open(p)) for p in sys.argv[1:4])
    old = {r["id"] for r in v6["records"]}
    added = [r for r in candidate["records"] if r["id"] not in old]
    assert len(added) == 1 and len(manifest["add"]) == 1, "one added record expected"
    new, item = added[0], manifest["add"][0]
    label, capture = item["id_prefix"], item["captures"][0]["dir"]
    cfg_new = new["initdata"]["sha384"]
    active = {r["id"]: r for r in candidate["records"] if r["status"] == "active"}

    def kept(prefix: str) -> dict:
        found = [r for rid, r in active.items() if rid.startswith(prefix)]
        assert len(found) == 1, prefix
        return found[0]

    def launch(rec: dict) -> dict:  # the five launch registers, without MRCONFIGID
        return {k: v for k, v in rec["measurements"].items() if k in ("mrtd", "rtmr0", "rtmr1", "rtmr2", "rtmr3")}

    def crossed(rec: dict) -> str:
        # A quote with these launch registers and the other record's InitData is
        # that record's own quote when the two backends boot the same guest stack
        # (REAX-1.4 and REAX-1.5: same engine image family, one GPU): MRCONFIGID
        # alone separates them, so the expected result is a match of that record.
        return rec["id"] if launch(rec) == launch(new) else "no-match"

    cases = [case(f"{label} (real quote)", capture, new["id"])]
    cases += [case(f"{name} (real quote)", d, kept(prefix)["id"]) for name, d, prefix in KEPT]
    cases += [case(f"{label} registers + {name} InitData", capture, crossed(kept(prefix)), kept(prefix)["initdata"]["sha384"])
              for name, _, prefix in (KEPT[1], KEPT[2], KEPT[5])]
    cases += [case(f"{label} registers + canary InitData", capture, "no-match", CANARY),
              case(f"{label} registers + the retired InitData 0484a58e", capture, "no-match", RETIRED)]
    cases += [case(f"{name} registers + {label} InitData", d, new["id"] if crossed(kept(prefix)) != "no-match" else "no-match",
                   cfg_new) for name, d, prefix in KEPT[1:]]
    cases += [case("kimi before the restart (2026-12-08 quote, retired record)",
                   G2 + "kimi-k3-1-pro-20261208T170016Z", "no-match"),
              case("mimo before the restart (2026-12-08 quote, retired record)",
                   G2 + "mimo-v2-6-pro-20261208T170855Z", "no-match")]
    print(json.dumps(cases, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
