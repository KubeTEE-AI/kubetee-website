#!/usr/bin/env python3
"""Write the case list of tools/registry_v8.rs from the manifest and the candidate.

  make_rust_cases.py <manifest.json> <v8-candidate.json> <published-v7.json> > rust-cases-v8.json

Run from captures/registry-v8. The added record's id, MRCONFIGID and capture are
read from the candidate and the manifest, so the list follows a new capture
without an edit. The kept records' captures (revision 5's in
`../registry-v5/source-captures`, DeepSeek's of revision 6, REAX-1.5's of
revision 7), the Kimi lu-b300-40 quote of this revision (`results/kimi-40-check`,
the 4.4.0 guest beside the new record), the REAX-1.4 quote (its record is
retired here) and the two 2026-12-08 quotes (`../registry-g2/source-captures`)
are fixed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

C5 = "../registry-v5/source-captures/"
C6 = "../registry-v6/source-captures/"
C7 = "../registry-v7/source-captures/"
G2 = "../registry-g2/source-captures/"
K40_TODAY = sorted(p.as_posix() for p in Path("results/kimi-40-check").iterdir() if p.is_dir())[0]
KIMI = "kimi-k3.1-pro-mtls-evidence-freshgpu-"
KEPT = [  # (name, capture directory, record id prefix)
    ("kimi lu-b300-40, 4.4.0 guest, this revision's quote", K40_TODAY, KIMI),
    ("kimi lu-b300-39, 4.4.0 guest, 2026-12-10 quote", C5 + "kimi-k3-1-pro-lu-b300-39-20261210T175827Z", KIMI),
    ("kimi lu-b300-40, 4.4.0 guest, 2026-12-10 quote", C5 + "kimi-k3-1-pro-lu-b300-40-20261210T180433Z", KIMI),
    ("reax-1.5", C7 + "reax-1-5-20261216T111410Z", "reax-1.5-"),
    ("h3-image", C5 + "minimax-h3-image-20261210T175747Z", "minimax-h3-image-"),
    ("h3 video", C5 + "minimax-h3-20261210T180112Z", "minimax-h3-vllm-omni-"),
    ("deepseek-1214", C6 + "deepseek-v4-1-flash-1214-20261215T063845Z", "deepseek-v4.1-flash-1214-"),
]
REAX14 = C5 + "reax-1-4-20261210T175724Z"
CANARY = "69a50a27bb74ce87e2d4522d22bed1fcd2588a6f13df2eb1354e31137ed9fc0bb0ebee80ec8dc34668034be9b8734be5"
RETIRED = "0484a58e5927efd31bf871c74bcc9f1768f4335bb92340176989b3c5b320f9341d772b9e3e9c4fe4d824613cc19e6e0b"


def case(name: str, directory: str, expect: str, mrconfigid: str | None = None) -> dict:
    out = {"name": name, "envelope": f"{directory}/envelope.json", "verification": f"{directory}/verification.json"}
    if mrconfigid:
        out["mrconfigid"] = mrconfigid
    out["expect"] = expect
    return out


def main() -> int:
    manifest, candidate, v7 = (json.load(open(p)) for p in sys.argv[1:4])
    old = {r["id"] for r in v7["records"]}
    added = [r for r in candidate["records"] if r["id"] not in old]
    assert len(added) == 1 and len(manifest["add"]) == 1, "one added record expected"
    new, item = added[0], manifest["add"][0]
    label, capture = item["id_prefix"], item["captures"][0]["dir"]
    cfg_new = new["initdata"]["sha384"]
    active = {r["id"]: r for r in candidate["records"] if r["status"] == "active"}
    reax14 = next(r for r in candidate["records"] if r["id"].startswith("reax-1.4-"))
    assert reax14["status"] == "retired", "REAX-1.4 is retired in revision 8"

    def kept(prefix: str) -> dict:
        found = [r for rid, r in active.items() if rid.startswith(prefix) and rid != new["id"]]
        assert len(found) == 1, prefix
        return found[0]

    def launch(rec: dict) -> dict:  # the five launch registers, without MRCONFIGID
        return {k: v for k, v in rec["measurements"].items() if k in ("mrtd", "rtmr0", "rtmr1", "rtmr2", "rtmr3")}

    def crossed(rec: dict) -> str:
        # A quote with the added record's launch registers and another record's
        # InitData is that record's own quote only when both boot the same guest
        # stack (as REAX-1.4 and REAX-1.5 did in revision 7). The 4.5.0 Kimi guest
        # differs from every other record in RTMR1 and RTMR2, so each crossing is
        # expected to match nothing; this is computed, not assumed.
        return rec["id"] if launch(rec) == launch(new) else "no-match"

    def crossed_back(rec: dict) -> str:
        return new["id"] if launch(rec) == launch(new) else "no-match"

    pairs = (KEPT[0], KEPT[3], KEPT[6])
    cases = [case(f"{label} (real quote, lu-b300-39, 4.5.0 guest)", capture, new["id"])]
    cases += [case(f"{name} (real quote)", d, kept(prefix)["id"]) for name, d, prefix in KEPT]
    cases += [case("reax-1.4 (real quote; its record is retired in revision 8)", REAX14, "no-match")]
    cases += [case(f"{label} registers + {name} InitData", capture, crossed(kept(prefix)), kept(prefix)["initdata"]["sha384"])
              for name, _, prefix in pairs]
    cases += [case(f"{label} registers + REAX-1.4 InitData (retired record)", capture, "no-match",
                   reax14["initdata"]["sha384"]),
              case(f"{label} registers + canary InitData", capture, "no-match", CANARY),
              case(f"{label} registers + the retired InitData 0484a58e", capture, "no-match", RETIRED)]
    cases += [case(f"{name} registers + {label} InitData", d, crossed_back(kept(prefix)), cfg_new)
              for name, d, prefix in pairs]
    cases += [case("kimi before the restart (2026-12-08 quote, retired record)",
                   G2 + "kimi-k3-1-pro-20261208T170016Z", "no-match"),
              case("mimo before the restart (2026-12-08 quote, retired record)",
                   G2 + "mimo-v2-6-pro-20261208T170855Z", "no-match")]
    print(json.dumps(cases, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
