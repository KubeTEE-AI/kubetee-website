"""Workflow contract for promoting a verified release to the current record."""
from __future__ import annotations

from pathlib import Path
import re

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parent.parent / ".github/workflows/promote-production-release.yml"
# v4.1.4; the workflow pins the cosign binary itself with cosign-release.
COSIGN_INSTALLER = "sigstore/cosign-installer@881c63bd87e38389154debd8331404ce7ca8a3ab"
IDENTITY = "https://github.com/KubeTEE-AI/litellm/.github/workflows/build-litellm-overlay.yaml@refs/heads/kubetee-prod"


def load():
    return yaml.safe_load(WORKFLOW.read_text())


def assert_no_self_references(environment):
    for name, value in environment.items():
        assert value not in (f"${name}", f"${{{name}}}", f'"${name}"'), name


def test_inputs_are_bound_once_into_job_variables_and_never_expanded_in_scripts():
    document = load()
    assert document["run-name"] == "promote-production-release ${{ inputs.request_id }}"
    triggers = document.get("on", document.get(True))
    assert set(triggers) == {"workflow_dispatch"}
    recompute = document["jobs"]["recompute"]["env"]
    promote = document["jobs"]["promote"]["env"]
    assert recompute["CANDIDATE_IMAGE_REF"] == "${{ inputs.image_ref }}"
    assert recompute["REQUESTED_HOST_DATA"] == "${{ inputs.host_data }}"
    assert recompute["FLEET_COMMIT"] == "${{ inputs.fleet_commit }}"
    assert document["jobs"]["provenance"]["env"]["CANDIDATE_IMAGE_REF"] == "${{ inputs.image_ref }}"
    assert document["jobs"]["guest"]["env"]["KERNEL_CMDLINE"] == "${{ inputs.kernel_cmdline }}"
    assert promote["RECOMPUTED_HOST_DATA"] == "${{ needs.recompute.outputs.host_data }}"
    assert promote["BUILD_RUN"] == "${{ needs.provenance.outputs.build_run }}"
    assert promote["GUEST_UPDATE"] == "${{ needs.guest.outputs.update }}"
    assert promote["PINNED_GUEST_UPDATES"] == "${{ needs.guest.outputs.pinned_updates }}"
    for environment in (recompute, promote, document["jobs"]["provenance"]["env"], document["jobs"]["guest"]["env"]):
        assert_no_self_references(environment)
    for job in document["jobs"].values():
        for step in job["steps"]:
            assert "${{ inputs." not in step.get("run", ""), step.get("name")
            assert "${{ needs." not in step.get("run", ""), step.get("name")
    text = WORKFLOW.read_text()
    assert '--image-ref "$CANDIDATE_IMAGE_REF"' in text
    assert '--host-data "$RECOMPUTED_HOST_DATA"' in text


def test_only_the_promote_step_sees_the_signing_key_and_it_is_the_staging_signer():
    document = load()
    jobs = document["jobs"]
    assert jobs["recompute"]["environment"] == "fleet-kubetee-read"
    assert jobs["recompute"]["permissions"] == {"contents": "read"}
    assert "environment" not in jobs["provenance"]
    assert jobs["provenance"]["permissions"] == {"contents": "read"}
    assert "secrets." not in yaml.safe_dump(jobs["provenance"])
    promote = jobs["promote"]
    assert promote["environment"] == "staging-release-signing"
    assert promote["needs"] == ["recompute", "provenance", "guest"]
    assert promote["concurrency"]["group"] == "measure-release-publication"
    keyed = [step["name"] for step in promote["steps"] if "TEE_MEASUREMENTS_SIGNING_KEY" in yaml.safe_dump(step)]
    assert keyed == ["Authenticate every production replica, promote and sign"]
    assert "measurements-signing" not in WORKFLOW.read_text().replace("staging-release-signing", "")
    for name in ("recompute", "provenance", "guest"):
        assert "TEE_MEASUREMENTS_SIGNING_KEY" not in yaml.safe_dump(jobs[name])
    assert "FLEET_KUBETEE_READ_DEPLOY_KEY" not in yaml.safe_dump(promote)


def test_a_new_launch_class_is_recomputed_without_secrets_and_gates_the_promotion():
    document = load()
    triggers = document.get("on", document.get(True))
    kernel_cmdline = triggers["workflow_dispatch"]["inputs"]["kernel_cmdline"]
    assert kernel_cmdline["required"] is False
    assert kernel_cmdline["default"] == ""
    guest = document["jobs"]["guest"]
    # It runs for every promotion: it also finds out whether the candidate was
    # measured on another pinned Kata release than the document describes.
    assert "if" not in guest
    steps = {step["name"]: step for step in guest["steps"]}
    given = steps["Recompute the launch measurement from the given command line"]
    pinned = steps["Recompute the pinned Kata release the candidate was measured on"]
    assert given["if"] == "inputs.kernel_cmdline != ''"
    assert pinned["if"] == "inputs.kernel_cmdline == ''"
    assert '--candidate-image-ref "$CANDIDATE_IMAGE_REF"' in pinned["run"]
    assert '--candidate-host-data "$REQUESTED_HOST_DATA"' in pinned["run"]
    # What each step hands over is what the job hands over.
    assert guest["outputs"] == {
        "update": "${{ steps.recompute.outputs.update }}",
        "pinned_updates": "${{ steps.pinned.outputs.updates }}",
    }
    assert (given["id"], pinned["id"]) == ("recompute", "pinned")
    assert 'echo "update=' in given["run"] and 'echo "updates=' in pinned["run"]
    assert "environment" not in guest
    assert guest["permissions"] == {"contents": "read"}
    assert "secrets." not in yaml.safe_dump(guest)
    run = "\n".join(step.get("run", "") for step in guest["steps"])
    assert 'test "$GITHUB_REF" = "refs/heads/main"' in run
    assert "python3 scripts/recompute-snp-launch.py" in run
    assert '--kernel-cmdline "$KERNEL_CMDLINE"' in run
    promote = document["jobs"]["promote"]
    # A failed, cancelled or skipped recomputation never reaches the signer.
    condition = " ".join(promote["if"].split())
    assert "!cancelled()" in condition
    assert "needs.recompute.result == 'success'" in condition
    assert "needs.provenance.result == 'success'" in condition
    assert "needs.guest.result == 'success'" in condition
    assert "skipped" not in condition
    text = WORKFLOW.read_text()
    assert '--guest-update "$RUNNER_TEMP/guest-update.json"' in text
    assert '--pinned-guest-updates "$RUNNER_TEMP/pinned-guest-updates.json"' in text
    assert "tests/test_recompute_snp_launch.py" in text


def test_provenance_is_cosign_verified_against_the_kubetee_prod_identity():
    text = WORKFLOW.read_text()
    steps = load()["jobs"]["provenance"]["steps"]
    installer = next(step for step in steps if "cosign-installer" in step.get("uses", ""))
    assert installer["uses"] == COSIGN_INSTALLER
    run = "\n".join(step.get("run", "") for step in steps)
    assert "cosign verify-attestation --type slsaprovenance" in run
    assert run.count(f'--certificate-identity "{IDENTITY}"') == 2
    assert run.count("--certificate-github-workflow-trigger push") == 2
    assert run.count("--certificate-github-workflow-ref refs/heads/kubetee-prod") == 2
    assert '--certificate-github-workflow-sha "$SOURCE_COMMIT"' in run
    assert "attested-provenance.py" in run
    assert "certificate-identity-regexp" not in text


def test_the_fleet_tree_is_read_at_a_main_commit_in_deployed_mode():
    steps = load()["jobs"]["recompute"]["steps"]
    fleet = next(step for step in steps if step.get("with", {}).get("repository") == "pamanseau/fleet-kubetee")
    assert fleet["with"]["ref"] == "main"
    assert fleet["with"]["persist-credentials"] is False
    run = "\n".join(step.get("run", "") for step in steps)
    assert 'test "$GITHUB_REF" = "refs/heads/main"' in run
    assert "python3 -S publisher/scripts/recompute-production-host-data.py" in run
    assert "--deployed" in run
    assert "git push" not in run


def test_publication_reads_back_the_current_record_after_pages():
    text = WORKFLOW.read_text()
    deploy = "gh workflow run deploy.yml --ref main"
    readback = "- name: Read back public publication before declaring success"
    assert text.index(deploy) < text.index(readback)
    assert text.count("--require-current") == 2
    assert "derive-production-release.py" not in text and "measure-release.py" not in text


def test_the_read_backs_name_the_launch_measurement_the_live_reports_carry():
    steps = {step["name"]: step for step in load()["jobs"]["promote"]["steps"]}
    sign = steps["Authenticate every production replica, promote and sign"]["run"]
    assert '["measurement"]' in sign and 'echo "measurement=$MEASUREMENT" >> "$GITHUB_OUTPUT"' in sign
    assert '[[ "$MEASUREMENT" =~ ^[0-9a-f]{96}$ ]]' in sign
    for name in (
        "Independently admit the new current record from the signed file",
        "Read back public publication before declaring success",
    ):
        assert steps[name]["env"]["MEASUREMENT"] == "${{ steps.promote.outputs.measurement }}", name
        assert '--measurement "$MEASUREMENT"' in steps[name]["run"], name
        assert "--require-current" in steps[name]["run"], name
    # A release that is already current is read back as well.
    assert "if" not in steps["Read back public publication before declaring success"]


@pytest.mark.parametrize("workflow", ["promote-production-release.yml", "recompute-kata-releases.yml"])
def test_no_step_may_fail_and_every_action_is_pinned_by_commit(workflow):
    text = (WORKFLOW.parent / workflow).read_text()
    assert "continue-on-error" not in text
    used = [step["uses"] for job in yaml.safe_load(text)["jobs"].values() for step in job["steps"] if "uses" in step]
    assert used
    for action in used:
        assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", action), action


def test_the_command_line_of_the_current_release_is_published_like_a_promotion():
    document = load()
    text = WORKFLOW.read_text()
    steps = {step["name"]: step for step in document["jobs"]["promote"]["steps"]}
    sign = steps["Authenticate every production replica, promote and sign"]
    # The signer step accepts exactly these outcomes of the promotion script.
    assert "promote|publish-kernel-cmdline|already-current)" in sign["run"]
    # Every revision that was signed is validated, checked, committed and deployed.
    for name in (
        "Validate the complete signed document",
        "Independently admit the new current record from the signed file",
        "Require a published command line to match its signed hash",
        "Commit and publish only the signed record",
        "Deploy the signed record through GitHub Pages",
    ):
        assert steps[name]["if"] == "steps.promote.outputs.action != 'already-current'", name
    assert "steps.promote.outputs.action == 'promote'" not in text
    order = list(steps)
    assert order.index("Require a published command line to match its signed hash") < order.index(
        "Commit and publish only the signed record"
    )
    assert "production_promotion.check_kernel_cmdline(document)" in steps[
        "Require a published command line to match its signed hash"
    ]["run"]
    commit = steps["Commit and publish only the signed record"]
    assert commit["env"] == {"ACTION": "${{ steps.promote.outputs.action }}"}
    assert 'git commit -m "attestation: promote production current record to $CANDIDATE_IMAGE_REF"' in commit["run"]
    assert 'git commit -m "attestation: publish the kernel command line of $CANDIDATE_IMAGE_REF"' in commit["run"]
    assert commit["run"].count("git add ") == 1
    assert "git add public/.well-known/tee-measurements.json" in commit["run"]
    # The release was current before, so the read-back looks for the new field.
    readback = steps["Read back public publication before declaring success"]
    assert readback["env"]["ACTION"] == "${{ steps.promote.outputs.action }}"
    assert 'if [ "$ACTION" = "publish-kernel-cmdline" ]; then' in readback["run"]
    assert "EXTRA=(--require-kernel-cmdline)" in readback["run"]
    assert '--require-current "${EXTRA[@]}"' in readback["run"]
    # The command line still reaches only the job without environment or secret.
    for name, job in document["jobs"].items():
        if name != "guest":
            assert "KERNEL_CMDLINE" not in yaml.safe_dump(job.get("env", {})), name
