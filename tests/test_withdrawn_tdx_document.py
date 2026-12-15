"""The single-record TDX document is withdrawn and must not come back.

`/.well-known/tee-measurements-sglang.tdx.json` named one backend register set
as `active` after the signed registry had retired it. Backend measurements are
published only in the registry.
"""
import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
WELL_KNOWN = ROOT / "public" / ".well-known"
REGISTRY = WELL_KNOWN / "tee-measurements-registry.json"
WORKFLOW = ROOT / ".github/workflows/measure-sign-publish.yml"
WITHDRAWN_DOCUMENT = "tee-measurements-sglang.tdx.json"
WITHDRAWN = (WITHDRAWN_DOCUMENT, "tee-measurements-sglang.tdx.schema.json")


def _guard_step() -> dict:
    document = yaml.safe_load(WORKFLOW.read_text())
    return document["jobs"]["preflight"]["steps"][0]


def _run_guard(tee: str, json_name: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", "-c", _guard_step()["run"]],
        env={"PATH": os.environ["PATH"], "TEE": tee, "JSON_NAME": json_name},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("name", WITHDRAWN)
def test_withdrawn_tdx_document_is_not_published(name):
    assert not (WELL_KNOWN / name).exists()


def test_no_other_document_names_a_register_set_the_registry_retired():
    records = json.loads(REGISTRY.read_text())["records"]
    active = {r["measurements"]["mrconfigid"] for r in records if r["status"] == "active"}
    retired = {r["measurements"]["mrconfigid"] for r in records if r["status"] != "active"} - active
    assert retired, "the registry is expected to keep its retired records"
    digests = {value.removeprefix("hex:") for value in retired}
    for path in sorted(WELL_KNOWN.rglob("*.json")):
        if path == REGISTRY:
            continue
        text = path.read_text()
        for digest in digests:
            assert digest not in text, f"{path.relative_to(ROOT)} names retired {digest[:16]}"


def test_publish_workflow_reads_the_guard_inputs_from_the_environment():
    step = _guard_step()
    assert step["env"] == {"TEE": "${{ inputs.tee }}", "JSON_NAME": "${{ inputs.json_name }}"}
    assert "${{" not in step["run"]


@pytest.mark.parametrize(
    ("tee", "json_name"),
    [
        ("tdx", WITHDRAWN_DOCUMENT),
        ("tdx", "tee-measurements.json"),
        ("snp", WITHDRAWN_DOCUMENT),
        ("", "tee-measurements.json"),
    ],
)
def test_publish_workflow_refuses_the_withdrawn_tdx_publication(tee, json_name):
    result = _run_guard(tee, json_name)
    assert result.returncode == 1
    assert result.stdout.startswith("::error::Refused")


def test_publish_workflow_still_accepts_the_snp_gateway_document():
    result = _run_guard("snp", "tee-measurements.json")
    assert result.returncode == 0
    assert result.stdout == ""


def test_signing_job_runs_only_after_the_guard():
    document = yaml.safe_load(WORKFLOW.read_text())
    signing = document["jobs"]["measure-sign-publish"]
    assert signing["needs"] == "preflight"
    assert signing["environment"] == "measurements-signing"
    assert "environment" not in document["jobs"]["preflight"]
