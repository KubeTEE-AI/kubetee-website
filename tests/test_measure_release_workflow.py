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


def test_collection_does_not_wait_two_hours_on_persistent_input_or_network_errors():
    text = WORKFLOW.read_text()
    assert "--deadline-seconds 300" in text
    assert "--gap-seconds 5" in text


def test_staging_signer_is_separate_from_manual_production_signing():
    document = yaml.safe_load(WORKFLOW.read_text())
    environment = document["jobs"]["measure-sign-publish"]["environment"]
    assert environment == "staging-release-signing"
