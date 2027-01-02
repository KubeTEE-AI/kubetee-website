"""The website recomputes production host_data from a Fleet commit on main."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts/recompute-production-host-data.py"
spec = importlib.util.spec_from_file_location("recompute_test_subject", SCRIPT)
recompute = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recompute)

PRODUCTION = recompute.FLEET_PRODUCTION_DIR
IMAGE = "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.7@sha256:" + "07" * 32
STAGING = recompute.FLEET_STAGING_DIR
STAGING_IMAGE = "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.9@sha256:" + "09" * 32
STAGING_TOML = 'role = "staging-litellm"\npin = %r\n' % STAGING_IMAGE.split(":", 1)[1]

# Stand-ins for Fleet's scripts with the same command-line contract. The
# update stub records the pin in the TOML; release-inputs hashes it.
UPDATE_STUB = '''
import argparse, os, pathlib, sys
parser = argparse.ArgumentParser()
parser.add_argument("--prod-dir", type=pathlib.Path)
parser.add_argument("--new-pin")
args = parser.parse_args()
leaked = sorted(name for name in os.environ if name.startswith("GITHUB_") or "TOKEN" in name)
if leaked:
    sys.exit("environment leaked into Fleet code: %s" % leaked)
toml = args.prod_dir / "initdata-litellm.toml"
toml.write_text(toml.read_text() + "pin = %r\\n" % args.new_pin)
'''
INPUTS_STUB = '''
import argparse, hashlib, json, pathlib, re
parser = argparse.ArgumentParser()
parser.add_argument("--prod-dir", type=pathlib.Path)
args = parser.parse_args()
data = (args.prod_dir / "initdata-litellm.toml").read_bytes()
pin = re.findall(r"pin = '(.*)'", data.decode())[-1]
print(json.dumps({"image_ref": "ghcr.io/kubetee-ai/litellm-database:" + pin,
                  "host_data": hashlib.sha384(data).hexdigest()[:64]}))
'''


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
        env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
             "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"},
    ).stdout.strip()


@pytest.fixture()
def fleet(tmp_path):
    repo = tmp_path / "fleet"
    (repo / "scripts").mkdir(parents=True)
    (repo / PRODUCTION).mkdir(parents=True)
    (repo / "scripts/update-measured-pin.py").write_text(UPDATE_STUB)
    (repo / "scripts/release-inputs.py").write_text(INPUTS_STUB)
    (repo / PRODUCTION / "initdata-litellm.toml").write_text('role = "litellm"\n')
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "fleet")
    return repo


def expected_host_data(toml_text):
    return hashlib.sha384((toml_text + "pin = %r\n" % IMAGE.split(":", 1)[1]).encode()).hexdigest()[:64]


def test_main_commit_recomputes_the_production_host_data_without_touching_the_checkout(fleet):
    commit = git(fleet, "rev-parse", "HEAD")
    host_data = expected_host_data('role = "litellm"\n')
    before = git(fleet, "status", "--porcelain")
    result = recompute.recompute(
        fleet, fleet_commit=commit, image_ref=IMAGE,
        requested_host_data=host_data, main_ref="main",
    )
    assert result == {"image_ref": IMAGE, "host_data": host_data,
                      "fleet_commit": commit, "on_main": True}
    assert git(fleet, "status", "--porcelain") == before == ""
    assert (fleet / PRODUCTION / "initdata-litellm.toml").read_text() == 'role = "litellm"\n'


def test_an_older_main_commit_is_recomputed_from_its_own_tree(fleet):
    old = git(fleet, "rev-parse", "HEAD")
    (fleet / PRODUCTION / "initdata-litellm.toml").write_text('role = "litellm"\nnew = 1\n')
    git(fleet, "commit", "-q", "-am", "newer")
    result = recompute.recompute(
        fleet, fleet_commit=old, image_ref=IMAGE,
        requested_host_data=expected_host_data('role = "litellm"\n'), main_ref="main",
    )
    assert result["fleet_commit"] == old


def test_a_commit_that_is_not_on_main_is_refused(fleet):
    git(fleet, "checkout", "-q", "-b", "topic")
    (fleet / PRODUCTION / "initdata-litellm.toml").write_text('role = "attacker"\n')
    git(fleet, "commit", "-q", "-am", "topic")
    topic = git(fleet, "rev-parse", "HEAD")
    with pytest.raises(ValueError, match="not on main"):
        recompute.recompute(
            fleet, fleet_commit=topic, image_ref=IMAGE,
            requested_host_data=expected_host_data('role = "attacker"\n'), main_ref="main",
        )


def test_an_unknown_commit_is_refused(fleet):
    with pytest.raises(ValueError, match="not on main"):
        recompute.recompute(
            fleet, fleet_commit="ab" * 20, image_ref=IMAGE,
            requested_host_data="00" * 32, main_ref="main",
        )


def test_a_dispatcher_host_data_that_differs_from_the_recomputation_is_refused(fleet):
    commit = git(fleet, "rev-parse", "HEAD")
    with pytest.raises(ValueError, match="does not equal the recomputed"):
        recompute.recompute(
            fleet, fleet_commit=commit, image_ref=IMAGE,
            requested_host_data="00" * 32, main_ref="main",
        )


def test_fleet_deriving_another_image_is_refused(fleet):
    (fleet / "scripts/release-inputs.py").write_text(
        INPUTS_STUB.replace(
            '"ghcr.io/kubetee-ai/litellm-database:" + pin',
            '"' + IMAGE.replace("test.7", "test.8") + '"',
        )
    )
    git(fleet, "commit", "-q", "-am", "other image")
    commit = git(fleet, "rev-parse", "HEAD")
    with pytest.raises(ValueError, match="Fleet derived image_ref"):
        recompute.recompute(
            fleet, fleet_commit=commit, image_ref=IMAGE,
            requested_host_data=expected_host_data('role = "litellm"\n'), main_ref="main",
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"fleet_commit": "HEAD"},
        {"fleet_commit": "abc123"},
        {"image_ref": "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.7"},
        {"requested_host_data": "AB" * 32},
    ],
)
def test_malformed_inputs_are_refused_before_git(fleet, changes):
    arguments = {"fleet_commit": "ab" * 20, "image_ref": IMAGE,
                 "requested_host_data": "00" * 32, "main_ref": "main"}
    arguments.update(changes)
    with pytest.raises(ValueError):
        recompute.recompute(fleet, **arguments)


def test_cli_writes_outputs_only_on_success(fleet, tmp_path):
    commit = git(fleet, "rev-parse", "HEAD")
    output = tmp_path / "github-output"
    env = {**os.environ, "GITHUB_OUTPUT": str(output), "GH_TOKEN": "SYNTHETIC-TEST-ONLY"}
    argv = [sys.executable, "-S", str(SCRIPT), "--fleet-dir", str(fleet), "--main-ref", "main",
            "--fleet-commit", commit, "--image-ref", IMAGE, "--github-output", str(output)]
    refused = subprocess.run(argv + ["--host-data", "00" * 32], capture_output=True, text=True, env=env)
    assert refused.returncode == 1
    assert "REFUSED" in refused.stderr
    assert not output.exists()
    host_data = expected_host_data('role = "litellm"\n')
    accepted = subprocess.run(argv + ["--host-data", host_data], capture_output=True, text=True, env=env)
    assert accepted.returncode == 0, accepted.stderr
    assert output.read_text() == (
        f"image_ref={IMAGE}\nhost_data={host_data}\nfleet_commit={commit}\non_main=true\npull_request=\n"
    )


@pytest.mark.skipif("KUBETEE_FLEET_DIR" not in os.environ, reason="needs a fleet-kubetee checkout")
def test_real_fleet_main_reproduces_the_predicted_29_production_host_data():
    fleet = Path(os.environ["KUBETEE_FLEET_DIR"])
    commit = os.environ.get("KUBETEE_FLEET_COMMIT") or git(fleet, "rev-parse", "origin/main")
    result = recompute.recompute(
        fleet, fleet_commit=commit,
        image_ref=("ghcr.io/kubetee-ai/litellm-database:1.110.2-kubetee.29"
                   "@sha256:aac5260385e8976e013c592298facc4767f0242bcb96451ad90d8cf825b71e54"),
        requested_host_data="bd78dea08eb90c76eb1cabd83d1b97417f5f057d49627bf61de08dfd47b538e1",
        main_ref="origin/main",
    )
    assert result["on_main"] is True
    print(json.dumps(result))


def deployed_fleet(fleet, toml_text=None, blob_toml=None):
    """Pin IMAGE on main the way a merged production pin PR does."""
    import base64
    import gzip
    toml_text = toml_text or 'role = "litellm"\npin = %r\n' % IMAGE.split(":", 1)[1]
    (fleet / PRODUCTION / "initdata-litellm.toml").write_text(toml_text)
    blob = base64.b64encode(gzip.compress((blob_toml or toml_text).encode(), mtime=0)).decode()
    (fleet / PRODUCTION / "values-generated.yaml").write_text(
        "# Generated by encode-initdata.py; contains no credentials.\n"
        f'io.katacontainers.config.hypervisor.cc_init_data: "{blob}"\n'
    )
    staging_blob = base64.b64encode(gzip.compress(STAGING_TOML.encode(), mtime=0)).decode()
    (fleet / STAGING).mkdir(exist_ok=True)
    (fleet / STAGING / "initdata-litellm.toml").write_text(STAGING_TOML)
    (fleet / STAGING / "values-generated.yaml").write_text(f'cc_init_data: "{staging_blob}"\n')
    git(fleet, "add", ".")
    git(fleet, "commit", "-q", "-m", "pin")
    return git(fleet, "rev-parse", "HEAD"), toml_text, blob


def test_deployed_mode_reads_the_pinned_identity_and_hashes_without_substitution(fleet):
    import base64
    commit, toml_text, blob = deployed_fleet(fleet)
    sha384 = hashlib.sha384(toml_text.encode()).hexdigest()
    result = recompute.deployed(
        fleet, fleet_commit=commit, image_ref=IMAGE,
        requested_host_data=sha384[:64], main_ref="main",
    )
    assert result == {
        "image_ref": IMAGE,
        "host_data": sha384[:64],
        "host_data_sha384": sha384,
        "compressed_blob_sha256": hashlib.sha256(base64.b64decode(blob)).hexdigest(),
        "fleet_commit": commit,
        "on_main": True,
    }
    assert git(fleet, "status", "--porcelain") == ""


def test_deployed_mode_refuses_a_commit_that_pins_another_release(fleet):
    commit = git(fleet, "rev-parse", "HEAD")
    with pytest.raises(ValueError):
        recompute.deployed(
            fleet, fleet_commit=commit, image_ref=IMAGE,
            requested_host_data="00" * 32, main_ref="main",
        )
    commit, toml_text, _ = deployed_fleet(fleet)
    with pytest.raises(ValueError, match="does not equal the deployed"):
        recompute.deployed(
            fleet, fleet_commit=commit, image_ref=IMAGE,
            requested_host_data="00" * 32, main_ref="main",
        )


def test_deployed_mode_refuses_a_blob_that_is_not_the_initdata(fleet):
    commit, toml_text, _ = deployed_fleet(fleet, blob_toml='role = "attacker"\n')
    with pytest.raises(ValueError, match="does not decompress"):
        recompute.deployed(
            fleet, fleet_commit=commit, image_ref=IMAGE,
            requested_host_data=hashlib.sha384(toml_text.encode()).hexdigest()[:64], main_ref="main",
        )


def test_deployed_cli_writes_the_hashes(fleet, tmp_path):
    commit, toml_text, _ = deployed_fleet(fleet)
    sha384 = hashlib.sha384(toml_text.encode()).hexdigest()
    output = tmp_path / "github-output"
    result = subprocess.run(
        [sys.executable, "-S", str(SCRIPT), "--deployed", "--fleet-dir", str(fleet),
         "--main-ref", "main", "--fleet-commit", commit, "--image-ref", IMAGE,
         "--host-data", sha384[:64], "--github-output", str(output)],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    lines = output.read_text().splitlines()
    assert f"host_data_sha384={sha384}" in lines
    assert any(line.startswith("compressed_blob_sha256=") for line in lines)


def test_main_tuple_cli_reports_what_fleet_main_deploys(fleet, tmp_path):
    commit, toml_text, _ = deployed_fleet(fleet)
    sha384 = hashlib.sha384(toml_text.encode()).hexdigest()
    output = tmp_path / "github-output"
    result = subprocess.run(
        [sys.executable, "-S", str(SCRIPT), "--main-tuple", "--fleet-dir", str(fleet),
         "--main-ref", "main", "--github-output", str(output)],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    lines = output.read_text().splitlines()
    assert f"image_ref={IMAGE}" in lines
    assert f"host_data={sha384[:64]}" in lines
    assert f"fleet_commit={commit}" in lines
    staging = hashlib.sha384(STAGING_TOML.encode()).hexdigest()
    assert f"staging_image_ref={STAGING_IMAGE}" in lines
    assert f"staging_host_data={staging[:64]}" in lines


def test_main_tuple_cli_refuses_a_staging_blob_that_is_not_its_initdata(fleet, tmp_path):
    deployed_fleet(fleet)
    (fleet / STAGING / "initdata-litellm.toml").write_text(STAGING_TOML + "later = 1\n")
    git(fleet, "commit", "-q", "-am", "staging drift")
    output = tmp_path / "github-output"
    result = subprocess.run(
        [sys.executable, "-S", str(SCRIPT), "--main-tuple", "--fleet-dir", str(fleet),
         "--main-ref", "main", "--github-output", str(output)],
        capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "does not decompress" in result.stderr
    assert not output.exists()


def test_main_tuple_cli_takes_no_candidate(fleet, tmp_path):
    deployed_fleet(fleet)
    result = subprocess.run(
        [sys.executable, "-S", str(SCRIPT), "--main-tuple", "--fleet-dir", str(fleet),
         "--main-ref", "main", "--image-ref", IMAGE],
        capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "--main-tuple takes no candidate" in result.stderr


def refuse_same_pin(fleet):
    """Fleet's update-measured-pin.py refuses a pin the commit already carries."""
    (fleet / "scripts/update-measured-pin.py").write_text(
        'import sys\nsys.exit("REFUSED: new pin equals the current pin")\n'
    )
    git(fleet, "commit", "-q", "-am", "same-pin refusal")
    return git(fleet, "rev-parse", "HEAD")


def test_a_layout_change_that_keeps_the_pin_is_read_from_the_commit(fleet):
    _, toml_text, _ = deployed_fleet(fleet, toml_text='role = "litellm"\nlayout = "sealed"\npin = %r\n'
                                     % IMAGE.split(":", 1)[1])
    commit = refuse_same_pin(fleet)
    host_data = hashlib.sha384(toml_text.encode()).hexdigest()[:64]
    result = recompute.recompute(
        fleet, fleet_commit=commit, image_ref=IMAGE,
        requested_host_data=host_data, main_ref="main",
    )
    assert result == {"image_ref": IMAGE, "host_data": host_data,
                      "fleet_commit": commit, "on_main": True}


def test_a_layout_change_that_keeps_the_pin_gets_the_deployed_checks(fleet):
    _, toml_text, _ = deployed_fleet(fleet)
    commit = refuse_same_pin(fleet)
    with pytest.raises(ValueError, match="does not equal the deployed"):
        recompute.recompute(
            fleet, fleet_commit=commit, image_ref=IMAGE,
            requested_host_data="00" * 32, main_ref="main",
        )
    _, toml_text, _ = deployed_fleet(fleet, blob_toml='role = "attacker"\n')
    with pytest.raises(ValueError, match="does not decompress"):
        recompute.recompute(
            fleet, fleet_commit=git(fleet, "rev-parse", "HEAD"), image_ref=IMAGE,
            requested_host_data=hashlib.sha384(toml_text.encode()).hexdigest()[:64], main_ref="main",
        )


@pytest.mark.skipif("KUBETEE_FLEET_DIR" not in os.environ, reason="needs a fleet-kubetee checkout")
def test_real_fleet_main_reads_the_deployed_29_production_identity():
    fleet = Path(os.environ["KUBETEE_FLEET_DIR"])
    commit = os.environ.get("KUBETEE_FLEET_COMMIT") or git(fleet, "rev-parse", "origin/main")
    result = recompute.deployed(
        fleet, fleet_commit=commit,
        image_ref=("ghcr.io/kubetee-ai/litellm-database:1.110.2-kubetee.29"
                   "@sha256:aac5260385e8976e013c592298facc4767f0242bcb96451ad90d8cf825b71e54"),
        requested_host_data="bd78dea08eb90c76eb1cabd83d1b97417f5f057d49627bf61de08dfd47b538e1",
        main_ref="origin/main",
    )
    assert result["host_data_sha384"].startswith(result["host_data"])
    print(json.dumps(result))


# --- a pull request head, signed before merge --------------------------------

def pull_request_fleet(fleet, toml_text='role = "litellm"\nchanged = true\n', extra=None):
    """main pins IMAGE; topic changes production only (or also `extra`)."""
    deployed_fleet(fleet)
    git(fleet, "checkout", "-q", "-b", "topic")
    pin = IMAGE.split(":", 1)[1]
    toml = toml_text + "pin = %r\n" % pin
    (fleet / PRODUCTION / "initdata-litellm.toml").write_text(toml)
    import base64, gzip
    blob = base64.b64encode(gzip.compress(toml.encode(), mtime=0)).decode()
    (fleet / PRODUCTION / "values-generated.yaml").write_text(f'cc_init_data: "{blob}"\n')
    for path, text in (extra or {}).items():
        (fleet / path).write_text(text)
    git(fleet, "add", ".")
    git(fleet, "commit", "-q", "-m", "production change")
    return git(fleet, "rev-parse", "HEAD"), hashlib.sha384(toml.encode()).hexdigest()[:64]


def test_an_up_to_date_pull_request_head_that_changes_only_production_is_read(fleet):
    head, host_data = pull_request_fleet(fleet)
    result = recompute.deployed(
        fleet, fleet_commit=head, image_ref=IMAGE, requested_host_data=host_data,
        main_ref="main", head_ref="topic", branch_namespace="refs/heads/",
    )
    assert result["host_data"] == host_data
    assert result["on_main"] is False


def test_a_pull_request_that_also_changes_scripts_is_refused(fleet):
    head, host_data = pull_request_fleet(fleet, extra={"scripts/release-inputs.py": INPUTS_STUB + "\n# x\n"})
    with pytest.raises(ValueError, match="changes nothing outside"):
        recompute.deployed(fleet, fleet_commit=head, image_ref=IMAGE, requested_host_data=host_data,
                           main_ref="main", head_ref="topic", branch_namespace="refs/heads/")


def test_a_pull_request_may_carry_the_derived_workload_record(fleet):
    # Fleet's own tests require every InitData change to carry this record.
    record = recompute.PULL_REQUEST_DERIVED_RECORDS[0]
    (fleet / record).parent.mkdir(parents=True, exist_ok=True)
    head, host_data = pull_request_fleet(fleet, extra={record: "{}\n"})
    result = recompute.deployed(
        fleet, fleet_commit=head, image_ref=IMAGE, requested_host_data=host_data,
        main_ref="main", head_ref="topic", branch_namespace="refs/heads/",
    )
    assert result["host_data"] == host_data


@pytest.mark.parametrize("name", ["derive.py", "other.json", "snp-workload-records.json.md"])
def test_a_pull_request_that_changes_anything_else_beside_the_record_is_refused(fleet, name):
    record = Path(recompute.PULL_REQUEST_DERIVED_RECORDS[0])
    (fleet / record).parent.mkdir(parents=True, exist_ok=True)
    head, host_data = pull_request_fleet(fleet, extra={str(record.with_name(name)): "{}\n"})
    with pytest.raises(ValueError, match="changes nothing outside"):
        recompute.deployed(fleet, fleet_commit=head, image_ref=IMAGE, requested_host_data=host_data,
                           main_ref="main", head_ref="topic", branch_namespace="refs/heads/")


def test_an_executable_workload_record_is_refused(fleet):
    record = recompute.PULL_REQUEST_DERIVED_RECORDS[0]
    (fleet / record).parent.mkdir(parents=True, exist_ok=True)
    head, host_data = pull_request_fleet(fleet, extra={record: "{}\n"})
    (fleet / record).chmod(0o755)
    git(fleet, "add", ".")
    git(fleet, "commit", "-q", "-m", "mode")
    head = git(fleet, "rev-parse", "HEAD")
    with pytest.raises(ValueError, match="may change only data files"):
        recompute.deployed(fleet, fleet_commit=head, image_ref=IMAGE, requested_host_data=host_data,
                           main_ref="main", head_ref="topic", branch_namespace="refs/heads/")


@pytest.mark.parametrize("name", ["encode-initdata.py", "tools/compose-bundle.sh", "helper.so", "notes.cfg"])
def test_a_pull_request_that_changes_anything_but_data_is_refused(fleet, name):
    (fleet / PRODUCTION / "tools").mkdir(exist_ok=True)
    head, host_data = pull_request_fleet(fleet, extra={f"{PRODUCTION}/{name}": "# changed\n"})
    with pytest.raises(ValueError, match="may change only data files"):
        recompute.deployed(fleet, fleet_commit=head, image_ref=IMAGE, requested_host_data=host_data,
                           main_ref="main", head_ref="topic", branch_namespace="refs/heads/")


def test_a_pull_request_that_makes_a_data_file_executable_is_refused(fleet):
    head, host_data = pull_request_fleet(fleet, extra={f"{PRODUCTION}/extra.yaml": "a: 1\n"})
    (fleet / PRODUCTION / "extra.yaml").chmod(0o755)
    git(fleet, "add", ".")
    git(fleet, "commit", "-q", "-m", "mode")
    head = git(fleet, "rev-parse", "HEAD")
    with pytest.raises(ValueError, match="may change only data files"):
        recompute.deployed(fleet, fleet_commit=head, image_ref=IMAGE, requested_host_data=host_data,
                           main_ref="main", head_ref="topic", branch_namespace="refs/heads/")


def test_a_pull_request_behind_main_is_refused(fleet):
    head, host_data = pull_request_fleet(fleet)
    git(fleet, "checkout", "-q", "main")
    (fleet / "README").write_text("main moved\n")
    git(fleet, "add", ".")
    git(fleet, "commit", "-q", "-m", "main moved")
    with pytest.raises(ValueError, match="not up to date"):
        recompute.deployed(fleet, fleet_commit=head, image_ref=IMAGE, requested_host_data=host_data,
                           main_ref="main", head_ref="topic", branch_namespace="refs/heads/")


def test_a_commit_that_is_not_the_pull_request_head_is_refused(fleet):
    head, host_data = pull_request_fleet(fleet)
    (fleet / PRODUCTION / "notes.md").write_text("later push\n")
    git(fleet, "add", ".")
    git(fleet, "commit", "-q", "-m", "later push")
    with pytest.raises(ValueError, match="not the head of the pull request"):
        recompute.deployed(fleet, fleet_commit=head, image_ref=IMAGE, requested_host_data=host_data,
                           main_ref="main", head_ref="topic", branch_namespace="refs/heads/")


def test_a_pull_request_that_changes_the_image_is_refused(fleet):
    head, host_data = pull_request_fleet(fleet)
    other = IMAGE.replace("test.7", "test.8")
    with pytest.raises(ValueError, match="pins"):
        recompute.deployed(fleet, fleet_commit=head, image_ref=other, requested_host_data=host_data,
                           main_ref="main", head_ref="topic", branch_namespace="refs/heads/")


def test_pull_request_cli_reports_off_main_and_the_number(fleet, tmp_path):
    head, host_data = pull_request_fleet(fleet)
    output = tmp_path / "out"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--fleet-dir", str(fleet), "--fleet-commit", head,
         "--image-ref", IMAGE, "--host-data", host_data, "--main-ref", "main",
         "--pull-request", "17", "--head-ref", "topic", "--branch-namespace", "refs/heads/",
         "--github-output", str(output)],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    lines = output.read_text().splitlines()
    assert "on_main=false" in lines and "pull_request=17" in lines and f"host_data={host_data}" in lines


@pytest.mark.parametrize("extra", [["--pull-request", "17"], ["--head-ref", "topic"],
                                   ["--pull-request", "017", "--head-ref", "topic"],
                                   ["--pull-request", "17", "--head-ref", "topic", "--deployed"]])
def test_pull_request_cli_refuses_incomplete_arguments(fleet, tmp_path, extra):
    head, host_data = pull_request_fleet(fleet)
    output = tmp_path / "out"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--fleet-dir", str(fleet), "--fleet-commit", head,
         "--image-ref", IMAGE, "--host-data", host_data, "--main-ref", "main",
         "--github-output", str(output), *extra],
        capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert not output.exists()


def test_a_head_on_no_fleet_branch_is_refused(fleet):
    """A fork's pull request head exists only under refs/pull/<n>/head."""
    head, host_data = pull_request_fleet(fleet)
    git(fleet, "update-ref", "refs/pull/17/head", head)
    git(fleet, "checkout", "-q", "main")
    git(fleet, "branch", "-q", "-D", "topic")
    with pytest.raises(ValueError, match="on no branch of the Fleet repository"):
        recompute.deployed(fleet, fleet_commit=head, image_ref=IMAGE, requested_host_data=host_data,
                           main_ref="main", head_ref="refs/pull/17/head", branch_namespace="refs/heads/")
