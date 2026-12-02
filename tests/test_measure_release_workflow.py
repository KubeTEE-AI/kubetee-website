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
    text = WORKFLOW.read_text()
    assert "--deadline-seconds 1200" in text
    assert "--gap-seconds 5" in text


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
