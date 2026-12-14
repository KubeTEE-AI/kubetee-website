#!/usr/bin/env python3
"""Write the case list of tools/registry_v6.rs from the manifest and the candidate.

  make_rust_cases.py <manifest.json> <v6-candidate.json> <published-v5.json> > rust-cases-v6.json

The added record's id, MRCONFIGID and capture are read from the candidate and the
manifest, so the list follows a new capture without an edit. Revision 5's
captures (`../registry-v5/source-captures`) and the two 2026-12-08 quotes
(`../registry-g2/source-captures`) are fixed.
"""
from __future__ import annotations

import json
import sys

V5 = "../registry-v5/source-captures/"
G2 = "../registry-g2/source-captures/"
KEPT = [  # (name, revision 5 capture, record id prefix)
    ("kimi lu-b300-39", "kimi-k3-1-pro-lu-b300-39-20261210T175827Z", "kimi-k3.1-pro-mtls-evidence-freshgpu-"),
    ("kimi lu-b300-40", "kimi-k3-1-pro-lu-b300-40-20261210T180433Z", "kimi-k3.1-pro-mtls-evidence-freshgpu-"),
    ("reax-1.4", "reax-1-4-20261210T175724Z", "reax-1.4-"),
    ("h3-image", "minimax-h3-image-20261210T175747Z", "minimax-h3-image-"),
    ("h3 video", "minimax-h3-20261210T180112Z", "minimax-h3-vllm-omni-"),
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
    manifest, candidate, v5 = (json.load(open(p)) for p in sys.argv[1:4])
    old = {r["id"] for r in v5["records"]}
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

    cases = [case(f"{label} (real quote)", capture, new["id"])]
    cases += [case(f"{name} (real quote)", V5 + d, kept(prefix)["id"]) for name, d, prefix in KEPT]
    cases += [case(f"{label} registers + {name} InitData", capture, "no-match", kept(prefix)["initdata"]["sha384"])
              for name, _, prefix in (KEPT[1], KEPT[2])]
    cases += [case(f"{label} registers + canary InitData", capture, "no-match", CANARY),
              case(f"{label} registers + the retired InitData 0484a58e", capture, "no-match", RETIRED)]
    cases += [case(f"{name} registers + {label} InitData", V5 + d, "no-match", cfg_new) for name, d, _ in KEPT[1:]]
    cases += [case("kimi before the restart (2026-12-08 quote, retired record)",
                   G2 + "kimi-k3-1-pro-20261208T170016Z", "no-match"),
              case("mimo before the restart (2026-12-08 quote, retired record)",
                   G2 + "mimo-v2-6-pro-20261208T170855Z", "no-match")]
    print(json.dumps(cases, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
