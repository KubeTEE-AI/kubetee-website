"""Workflow contracts for production derivation and verify-only checks."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import time

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github/workflows"
DERIVE = WORKFLOWS / "derive-production-release.yml"
VERIFY = WORKFLOWS / "verify-release.yml"
WITHDRAW = WORKFLOWS / "withdraw-release-measurement.yml"


def load(path):
    return yaml.safe_load(path.read_text())


def triggers(document):
    # PyYAML reads the bare key `on` as boolean True.
    return document.get("on", document.get(True))


def assert_no_self_references(environment):
    for name, value in environment.items():
        assert value not in (f"${name}", f"${{{name}}}", f'"${name}"'), name


def test_derivation_binds_each_input_once_into_job_variables():
    document = load(DERIVE)
    recompute = document["jobs"]["recompute"]["env"]
    sign = document["jobs"]["sign"]["env"]
    assert recompute["CANDIDATE_IMAGE_REF"] == "${{ inputs.image_ref }}"
    assert recompute["REQUESTED_HOST_DATA"] == "${{ inputs.host_data }}"
    assert recompute["FLEET_COMMIT"] == "${{ inputs.fleet_commit }}"
    assert sign["CANDIDATE_IMAGE_REF"] == "${{ inputs.image_ref }}"
    assert sign["REQUESTED_HOST_DATA"] == "${{ inputs.host_data }}"
    assert sign["RECOMPUTED_HOST_DATA"] == "${{ needs.recompute.outputs.host_data }}"
    assert sign["FLEET_COMMIT_ON_MAIN"] == "${{ needs.recompute.outputs.on_main }}"
    assert_no_self_references(recompute)
    assert_no_self_references(sign)
    text = DERIVE.read_text()
    for job in document["jobs"].values():
        for step in job["steps"]:
            assert "${{ inputs." not in step.get("run", ""), step.get("name")
    assert '--host-data "$REQUESTED_HOST_DATA"' in text
    assert '--recomputed-host-data "$RECOMPUTED_HOST_DATA"' in text


def test_fleet_code_runs_without_the_signing_key_and_signing_needs_recomputation():
    document = load(DERIVE)
    recompute = document["jobs"]["recompute"]
    sign = document["jobs"]["sign"]
    assert recompute["environment"] == "fleet-kubetee-read"
    assert recompute["permissions"] == {"contents": "read"}
    assert "TEE_MEASUREMENTS_SIGNING_KEY" not in yaml.safe_dump(recompute)
    assert sign["needs"] == ["recompute", "approve"]
    assert sign["environment"] == "staging-release-signing"
    keyed = [step["name"] for step in sign["steps"]
             if "TEE_MEASUREMENTS_SIGNING_KEY" in yaml.safe_dump(step)]
    assert keyed == ["Derive and sign the production entry"]
    assert "FLEET_KUBETEE_READ_DEPLOY_KEY" not in yaml.safe_dump(sign)


def test_recompute_installs_the_sealed_encoder_tools_pinned_before_recomputing():
    # Fleet's sealed production encoder renders the chart with helm and reads
    # it with PyYAML; Fleet's own pin workflow installs the same pins.
    steps = load(DERIVE)["jobs"]["recompute"]["steps"]
    names = [step.get("name", "") for step in steps]
    install = names.index("Install checksum-pinned helm and PyYAML")
    assert names.index("Set up Python") < install < names.index("Recompute production host_data at the Fleet commit")
    step = steps[install]
    assert step["env"]["HELM_VERSION"] == "v4.3.2"
    assert re.fullmatch(r"[0-9a-f]{64}", step["env"]["HELM_SHA256"])
    assert '| sha256sum -c -' in step["run"]
    assert "python3 -m pip install pyyaml==6.0.2" in step["run"]
    assert "secrets." not in yaml.safe_dump(step)


def test_fleet_checkout_is_read_only_and_main_only():
    document = load(DERIVE)
    steps = document["jobs"]["recompute"]["steps"]
    fleet = next(step for step in steps if step.get("with", {}).get("repository") == "pamanseau/fleet-kubetee")
    assert fleet["with"]["ref"] == "main"
    assert fleet["with"]["fetch-depth"] == 0
    assert fleet["with"]["persist-credentials"] is False
    assert fleet["with"]["ssh-key"] == "${{ secrets.FLEET_KUBETEE_READ_DEPLOY_KEY }}"
    run = "\n".join(step.get("run", "") for step in steps)
    assert 'test "$GITHUB_REF" = "refs/heads/main"' in run
    assert "--main-ref refs/remotes/origin/main" in run
    assert "python3 -S publisher/scripts/recompute-production-host-data.py" in run
    assert "git push" not in run


def test_derivation_publishes_like_measure_release_and_reads_back():
    text = DERIVE.read_text()
    assert "workflow_dispatch" in text and "workflow_call" not in text
    assert "run-name: derive-production-release ${{ inputs.request_id }}" in text
    deploy = "gh workflow run deploy.yml --ref main"
    readback = "- name: Read back public publication before declaring success"
    assert text.index(deploy) < text.index(readback)
    assert "continue-on-error" not in text
    assert re.search(r"group: measure-release-publication", text)


def test_verify_release_is_read_only_and_holds_no_secret():
    document = load(VERIFY)
    text = VERIFY.read_text()
    assert document["permissions"] == {"contents": "read"}
    job = document["jobs"]["verify"]
    assert job["permissions"] == {"contents": "read"}
    assert "environment" not in job
    assert "secrets." not in text
    assert "TEE_MEASUREMENTS_SIGNING_KEY" not in text
    for forbidden in ("measure-release.py", "derive-production-release.py", "git push", "contents: write"):
        assert forbidden not in text
    assert triggers(document)["workflow_call"]["inputs"]["evidence_host"]["default"] == "llm.kubetee.ai"
    assert triggers(document)["workflow_call"]["inputs"]["expected_pods"]["default"] == "3"
    environment = job["env"]
    assert environment["CANDIDATE_IMAGE_REF"] == "${{ inputs.image_ref }}"
    assert environment["CANDIDATE_HOST_DATA"] == "${{ inputs.host_data }}"
    assert_no_self_references(environment)
    checkout = job["steps"][0]["with"]
    assert checkout["repository"] == "KubeTEE-AI/kubetee-website"
    assert checkout["ref"] == "main"


def test_a_pull_request_head_is_checked_out_read_only_only_when_named_and_validated_first():
    document = load(DERIVE)
    recompute = document["jobs"]["recompute"]
    steps = recompute["steps"]
    fleet = [step for step in steps if step.get("with", {}).get("repository") == "pamanseau/fleet-kubetee"]
    assert [step["if"] for step in fleet] == ["inputs.fleet_pull_request == ''",
                                               "inputs.fleet_pull_request != ''"]
    pull = fleet[1]["with"]
    assert pull["ref"] == "refs/pull/${{ inputs.fleet_pull_request }}/head"
    assert pull["fetch-depth"] == 0 and pull["persist-credentials"] is False
    assert pull["ssh-key"] == "${{ secrets.FLEET_KUBETEE_READ_DEPLOY_KEY }}"
    names = [step.get("name", "") for step in steps]
    validate = names.index("Refuse any ref but main and malformed inputs")
    assert validate < names.index("Check out the Fleet pull request head read-only")
    assert '[[ "$FLEET_PULL_REQUEST" =~ ^([1-9][0-9]{0,6})?$ ]]' in steps[validate]["run"]
    assert recompute["env"]["FLEET_PULL_REQUEST"] == "${{ inputs.fleet_pull_request }}"
    sign = document["jobs"]["sign"]["env"]
    assert sign["FLEET_PULL_REQUEST"] == "${{ inputs.fleet_pull_request }}"
    assert sign["RECOMPUTED_PULL_REQUEST"] == "${{ needs.recompute.outputs.pull_request }}"
    text = DERIVE.read_text()
    assert 'PR_ARGS=(--pull-request "$FLEET_PULL_REQUEST" --head-ref HEAD)' in text
    assert '--recomputed-pull-request "$RECOMPUTED_PULL_REQUEST"' in text


def test_a_reviewer_approves_a_pull_request_head_or_a_withdrawn_entry_before_signing():
    jobs = load(DERIVE)["jobs"]
    approve = jobs["approve"]
    assert approve["needs"] == "recompute"
    assert approve["environment"] == "measurements-signing"
    assert approve["if"] == "${{ inputs.fleet_pull_request != '' || inputs.allow_withdrawn == 'true' }}"
    assert "secrets." not in yaml.safe_dump(approve)
    # An approval may take days: it must not hold or cancel the other signers.
    assert "concurrency" not in approve
    # Signing without an approval is possible only for a request that needs none.
    assert jobs["sign"]["if"] == (
        "${{ !cancelled() && needs.recompute.result == 'success' && "
        "(needs.approve.result == 'success' || (needs.approve.result == 'skipped' && "
        "inputs.fleet_pull_request == '' && inputs.allow_withdrawn != 'true')) }}"
    )


def test_signing_refuses_a_stale_recomputation_first():
    jobs = load(DERIVE)["jobs"]
    assert jobs["recompute"]["outputs"]["read_at"] == "${{ steps.request.outputs.read_at }}"
    assert jobs["recompute"]["steps"][0]["id"] == "request"
    first = jobs["sign"]["steps"][0]
    assert first["name"] == "Refuse a stale recomputation"
    assert first["env"]["READ_AT"] == "${{ needs.recompute.outputs.read_at }}"


def test_only_a_request_that_was_approved_has_the_one_hour_limit():
    # A request for main waits in the signers' queue behind measurements that
    # may take most of an hour each; an approval must not outlive an hour.
    first = load(DERIVE)["jobs"]["sign"]["steps"][0]
    assert first["env"]["MAX_AGE"] == "${{ needs.approve.result == 'success' && '3600' || '10800' }}"


def test_the_derivation_reads_back_the_measurement_it_signed():
    # The same release may have an older entry with another measurement.
    steps = {step["name"]: step for step in load(DERIVE)["jobs"]["sign"]["steps"]}
    assert "measurement=" in steps["Derive and sign the production entry"]["run"]
    for name in ("Independently admit the exact candidate from the signed file",
                 "Read back public publication before declaring success"):
        assert steps[name]["env"] == {"SIGNED_MEASUREMENT": "${{ steps.derive.outputs.measurement }}"}, name
        assert '--measurement "$SIGNED_MEASUREMENT"' in steps[name]["run"], name


@pytest.mark.parametrize("path, job, output, limit", [
    (DERIVE, "sign", "recompute", 3600), (DERIVE, "sign", "recompute", 10800), (WITHDRAW, "withdraw", "deployed", 3600),
])
@pytest.mark.parametrize("age, fresh", [(0, True), (-100, True), (100, False), ("future", False), (None, False)])
def test_the_freshness_step_fails_closed(path, job, output, limit, age, fresh):
    # A number is the distance from the limit, except 0: read just now.
    age = {None: None, "future": -60, 0: 0}[age] if age in (None, "future", 0) else limit + age
    step = next(step for step in load(path)["jobs"][job]["steps"] if "READ_AT" in step.get("env", {}))
    assert step["env"]["READ_AT"] == f"${{{{ needs.{output}.outputs.read_at }}}}"
    read_at = "" if age is None else str(int(time.time()) - age)
    result = subprocess.run(["bash", "-e", "-c", step["run"]], capture_output=True, text=True,
                            env={"PATH": os.environ["PATH"], "READ_AT": read_at, "MAX_AGE": str(limit)})
    assert (result.returncode == 0) is fresh, result.stderr


def test_a_signed_but_undeployed_entry_is_deployed_by_the_next_run():
    steps = {step["name"]: step for step in load(DERIVE)["jobs"]["sign"]["steps"]}
    assert steps["Deploy the signed record through GitHub Pages"]["if"] == (
        "steps.derive.outputs.action != 'already-admitted'")
    assert steps["Commit and publish only the signed record"]["if"] == "steps.derive.outputs.action == 'sign'"
    assert "sign|deploy|already-admitted)" in steps["Derive and sign the production entry"]["run"]


def test_no_signer_cancels_another_that_waits():
    # GitHub keeps one waiting job in a group by default and cancels the rest.
    users = [path.name for path in sorted(WORKFLOWS.glob("*.yml"))
             if "group: measure-release-publication" in path.read_text()]
    assert users == ["derive-production-release.yml", "measure-release.yml", "promote-production-release.yml",
                     "publish-gateway-config.yml", "withdraw-release-measurement.yml"]
    for name in users:
        document = load(WORKFLOWS / name)
        holders = [document, *document["jobs"].values()]
        groups = [holder["concurrency"] for holder in holders if "concurrency" in holder]
        assert {"group": "measure-release-publication", "cancel-in-progress": False, "queue": "max"} in groups, name
