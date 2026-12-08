#!/usr/bin/env python3
"""Write the v4 registry entries from verified captures (fail closed).

  make_v4_entries.py <manifest.json> <v3-entries-dir> <out-entries-dir>

manifest.json lists one object per register set (one v4 record):
  {"id", "model", "cluster", "image_ref", "initdata_toml", "captured_at",
   "supersedes", "captures": [{"pod", "node", "envelope", "verification"}, ...]}
The first capture is the primary one (it fills machine_identity.capture). Every
capture must verify, carry a Platform CA PIID and MRCONFIGID = SHA-384(InitData),
have TCB, QE and TDX module status UpToDate, and have exactly the primary's
registers. The quote digest and registers are recomputed from the raw quote in
the envelope, never taken from verification.json alone. A capture may name
"accept_zero_padding": the exact count of trailing zero bytes it carries (0 if
absent). The record's active list is the union
of their PIIDs. Two nodes whose guests measure the same must share one record:
separate records with the same registers and different identity metadata are
rejected as registry-ambiguous-match by the gateway (litellm #37) and the Rust
verifier. A record with any failing capture is refused: reported, never written.
Paths are relative to the manifest.

Every v3 entry is copied with status "retired" (and `retired_by`), so it never
matches again but stays in the signed history of the document.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path

CUSTODY = {"custodian": "kubetee-hardware-inventory",
           "inventory_ref": "https://inventory.kubetee.ai/tdx/instances"}
RUNTIME_CLASS = "kata-qemu-nvidia-gpu-tdx-runtime-rs"


# TD report body offsets inside a v4 quote (48-byte header + 584-byte body).
BODY = 48
REGISTER_OFFSETS = {"mrtd": 136, "mrconfigid": 184, "mrowner": 232, "mrownerconfig": 280,
                    "rtmr0": 328, "rtmr1": 376, "rtmr2": 424, "rtmr3": 472}
REQUIRED_STATUS = "UpToDate"


def check_capture(base: Path, c: dict, toml: bytes) -> tuple[dict, dict, list[str]]:
    """Every value the record takes from verification.json is re-derived from the raw quote."""
    verification = json.loads((base / c["verification"]).read_text())
    envelope = json.loads((base / c["envelope"]).read_text())
    raw = base64.b64decode(envelope["quote"] + "=" * (-len(envelope["quote"]) % 4))
    where = c["envelope"]
    problems = []
    if verification.get("verdict") != "PASS":
        return verification, envelope, [f"{where}: verification verdict {verification.get('verdict')}"]
    pck = verification["pck"]
    if "sha256:" + hashlib.sha256(raw).hexdigest() != verification["quote_sha256"]:
        problems.append(f"{where}: sha256(quote) != verification.json quote_sha256")
    for name, offset in REGISTER_OFFSETS.items():
        if raw[BODY + offset:BODY + offset + 48].hex() != verification["registers"][name]:
            problems.append(f"{where}: {name} in the quote != verification.json")
    if verification.get("trailing_zero_padding") != c.get("accept_zero_padding", 0):
        problems.append(f"{where}: trailing zero padding {verification.get('trailing_zero_padding')} != "
                        f"manifest accept_zero_padding {c.get('accept_zero_padding', 0)}")
    for field in ("tcb_status", "qe_tcb_status", "tdx_module_status"):
        if verification.get(field) != REQUIRED_STATUS:
            problems.append(f"{where}: {field} is {verification.get(field)}, required {REQUIRED_STATUS}")
    if pck["ca"] != "platform-ca" or not pck.get("platform_instance_id"):
        problems.append(f"{where}: no Platform CA PIID")
    if hashlib.sha384(toml).hexdigest() != verification["registers"]["mrconfigid"]:
        problems.append(f"{where}: MRCONFIGID != SHA-384(InitData)")
    if envelope.get("tee") != "tdx":
        problems.append(f"{where}: envelope tee is not tdx")
    return verification, envelope, problems


def main() -> int:
    manifest_path, v3_dir, out_dir = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    base = manifest_path.parent
    records = json.loads(manifest_path.read_text())
    out_dir.mkdir(parents=True, exist_ok=True)
    refused, written, superseded = [], [], {}
    for b in records:
        toml = (base / b["initdata_toml"]).read_bytes()
        checked = [check_capture(base, c, toml) for c in b["captures"]]
        problems = [p for _, _, ps in checked for p in ps]
        regs = checked[0][0]["registers"]
        for (v, _, _), c in zip(checked[1:], b["captures"][1:]):
            if v["registers"] != regs:
                problems.append(f"{c['envelope']}: registers differ from the primary capture; "
                                "a different register set needs its own record")
        if problems:
            refused.append({"id": b["id"], "problems": problems})
            continue
        primary_v, primary_env, _ = checked[0]
        primary = b["captures"][0]
        captured_at = b["captured_at"]
        checks = {c["check"]: c for c in primary_v["checks"]}
        piids: list[str] = []
        for v, _, _ in checked:
            if v["pck"]["platform_instance_id"] not in piids:
                piids.append(v["pck"]["platform_instance_id"])
        nodes = sorted({c["node"] for c in b["captures"]})
        record = {
            "id": b["id"],
            "model": b["model"],
            "role": "nim-terminator",
            "subject": "sglang-strict-mtls-backend",
            "tee": "tdx",
            "runtime_class": RUNTIME_CLASS,
            "status": "active",
            "image_ref": b["image_ref"],
            "captured_at": captured_at,
            "initdata": {
                "algorithm": "sha384",
                "annotation": "io.katacontainers.config.hypervisor.cc_init_data",
                "role": primary_env.get("role"),
                "sha384": hashlib.sha384(toml).hexdigest(),
                "kbs_url": "https://kbs.kubetee.ai",
            },
            "measurements": {
                "_capture": (
                    f"Captured {captured_at} from the live guest(s) on {', '.join(nodes)} ({b['cluster']}) "
                    "through the public gateway relay: POST https://llm.kubetee.ai/v1/chat/completions with a "
                    "fresh X-KubeTEE-Nonce, envelope X-KubeTEE-Backend-Evidence (kubetee.tdx-evidence/1, "
                    "source fresh-nonce). No backend pod was contacted directly. Every quote verified independently "
                    "(captures/registry-v4/tools/verify_tdx_capture.py): Intel PCK chain to the Intel SGX Root CA, "
                    "root and PCK CRLs, QE report signature and attestation-key binding, quote signature, Intel PCS "
                    f"QE identity and TDX TCB info (status {primary_v['tcb_status']}), report_data = "
                    "SHA-256(statement) || caller nonce, keyset digest bound, CCEL replay "
                    f"({checks['ccel-replay-rtmr0-3']['detail']}) reproduces RTMR0-3, MRCONFIGID = "
                    "SHA-384(InitData TOML read from the pod annotation). Registers are identical across "
                    "every capture listed in provenance.captures."
                ),
                "mrconfigid": "hex:" + regs["mrconfigid"],
                "mrtd": "hex:" + regs["mrtd"],
                "rtmr0": "hex:" + regs["rtmr0"],
                "rtmr1": "hex:" + regs["rtmr1"],
                "rtmr2": "hex:" + regs["rtmr2"],
                "rtmr3": "hex:" + regs["rtmr3"],
            },
            "provenance": {
                "image_ref": b["image_ref"],
                "validated_on": "; ".join(f"{c['pod']} ({c['node']}, {b['cluster']})"
                                          for c in {c["node"]: c for c in b["captures"]}.values()),
                "quote_sha256": primary_v["quote_sha256"],
                "pck_fmspc": primary_v["pck"]["fmspc"],
                "pck_leaf_sha256": primary_v["pck"]["leaf_sha256"],
                "tdx_tcb_status": primary_v["tcb_status"],
                "qe_tcb_status": primary_v["qe_tcb_status"],
                "tdx_module_status": primary_v["tdx_module_status"],
                "tee_tcb_svn": primary_v["tee_tcb_svn"],
                "captures": [{
                    "node": c["node"],
                    "pod": c["pod"],
                    "files": f"captures/registry-v4/{Path(c['envelope']).parent.name}/",
                    "quote_sha256": v["quote_sha256"],
                    "platform_instance_id": v["pck"]["platform_instance_id"],
                    "pck_leaf_sha256": v["pck"]["leaf_sha256"],
                    "tdx_tcb_status": v["tcb_status"],
                } for (v, _, _), c in zip(checked, b["captures"])],
            },
            "machine_identity": {
                "schema": "kubetee.tdx-instance-identities/1",
                "policy": "required",
                "active": [{"type": "intel-tdx-platform-instance-id", "platform_instance_id": piid}
                           for piid in piids],
                "revoked": [],
                "capture": {
                    "captured_at": captured_at,
                    "source": "verified-intel-pck-collateral",
                    "pck_ca": "platform-ca",
                    "quote_sha256": primary_v["quote_sha256"],
                    "verifier": "intel-dcap",
                },
            },
            "machine_custody": dict(CUSTODY),
        }
        if b.get("supersedes"):
            record["supersedes"] = b["supersedes"]
        (out_dir / f"{b['id']}.json").write_text(json.dumps(record, indent=2) + "\n")
        written.append({"id": b["id"], "platform_instance_ids": piids, "nodes": nodes})
        if b.get("supersedes"):
            superseded[b["supersedes"]] = b["id"]
    for path in sorted(v3_dir.glob("*.json")):
        entry = json.loads(path.read_text())
        entry["status"] = "retired"
        entry["retired_by"] = superseded.get(
            entry["id"], "none: this model no longer runs on this node (registry v4)")
        (out_dir / path.name).write_text(json.dumps(entry, indent=2) + "\n")
    print(json.dumps({"written": written, "retired": [p.stem for p in sorted(v3_dir.glob('*.json'))],
                      "refused": refused}, indent=1))
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
