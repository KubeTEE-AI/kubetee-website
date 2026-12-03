from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parent.parent / ".github/workflows/measure-release.yml"


def test_external_inputs_cannot_be_overwritten_by_self_references():
    document = yaml.safe_load(WORKFLOW.read_text())
    environment = document["jobs"]["measure-sign-publish"]["env"]
    assert environment["CANDIDATE_IMAGE_REF"] == "${{ inputs.image_ref }}"
    assert environment["CANDIDATE_HOST_DATA"] == "${{ inputs.host_data }}"
    for name, value in environment.items():
        if name != "TEE_MEASUREMENTS_SIGNING_KEY":
            assert value != f"${name}", f"self-referential workflow input {name}"


def test_measurement_window_covers_the_serial_three_node_rollout():
    document = yaml.safe_load(WORKFLOW.read_text())
    text = WORKFLOW.read_text()
    inputs = document.get("on", document.get(True))["workflow_dispatch"]["inputs"]
    # The manual default stays 1200 s; the automated chain asks for more.
    assert inputs["deadline_seconds"]["default"] == "1200"
    environment = document["jobs"]["measure-sign-publish"]["env"]
    assert environment["DEADLINE_SECONDS"] == "${{ inputs.deadline_seconds }}"
    assert '--deadline-seconds "$DEADLINE_SECONDS"' in text
    assert '[[ "$DEADLINE_SECONDS" =~ ^[1-9][0-9]{0,4}$ ]]' in text
    assert "--gap-seconds 5" in text


def test_callers_can_correlate_their_dispatch_with_the_run():
    document = yaml.safe_load(WORKFLOW.read_text())
    assert document["run-name"] == "measure-release ${{ inputs.request_id }}"
    environment = document["jobs"]["measure-sign-publish"]["env"]
    assert environment["REQUEST_ID"] == "${{ inputs.request_id }}"
    for step in document["jobs"]["measure-sign-publish"]["steps"]:
        assert "${{ inputs." not in step.get("run", ""), step.get("name")


def test_staging_signer_is_separate_from_manual_production_signing():
    document = yaml.safe_load(WORKFLOW.read_text())
    environment = document["jobs"]["measure-sign-publish"]["environment"]
    assert environment == "staging-release-signing"


def test_signing_waits_for_pages_before_public_admission():
    text = WORKFLOW.read_text()
    assert "actions: write" in text
    deploy = "gh workflow run deploy.yml --ref main"
    wait = "gh run watch"
    readback = "- name: Read back public publication before declaring success"
    assert deploy in text
    assert wait in text
    assert text.index(deploy) < text.index(readback)
    assert text.index(wait) < text.index(readback)
