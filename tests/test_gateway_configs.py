"""Publication of the gateway's attested configuration (InitData + config.yaml).

Synthetic documents only: the InitData follows the gateway's generated layout
with test images and example values; no live configuration is used.
"""
from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import jsonschema
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gateway_configs  # noqa: E402

SCHEMA = ROOT / "public/.well-known/tee-gateway-configs.schema.json"
WORKFLOW = ROOT / ".github/workflows/publish-gateway-config.yml"
KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(2, 34)))
IMAGE = "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.9@sha256:" + "09" * 32
OTHER_IMAGE = "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.10@sha256:" + "10" * 32
FLEET_COMMIT = "1f" * 20
CONFIG = (b"litellm_settings:\n  cache: false\n  turn_off_message_logging: true\n"
          b"general_settings:\n  store_prompts_in_spend_logs: false\n")


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


publish_tool = _load("gateway_config_publish_under_test", "publish-gateway-config.py")
check_tool = _load("gateway_config_check_under_test", "check-gateway-config.py")
recompute_tool = _load("gateway_config_recompute_under_test", "recompute-gateway-config.py")
publisher = _load("gateway_config_signer", "publish-tee-measurements.py")


def initdata(config=CONFIG, *, role="litellm", image=IMAGE, env_extra=(), blocks=1):
    env = ["HOME=/app", "KUBETEE_CONFIG_SHA256=" + hashlib.sha256(config).hexdigest(), *env_extra]
    data = {"containers": [
        {"OCI": {"Annotations": {"io.kubernetes.cri.container-type": "sandbox"},
                 "Process": {"User": {"UID": 65535, "GID": 65535}}}},
        {"OCI": {"Annotations": {"io.kubernetes.cri.container-name": "litellm",
                                 "io.kubernetes.cri.image-name": image},
                 "Process": {"Env": sorted(env), "Args": ["/bin/true"]}}},
    ]}
    policy = "package agent_policy\n" + ("\npolicy_data := " + json.dumps(data, indent="\t")) * blocks
    return (
        'algorithm = "sha384"\nversion = "0.1.0"\n\n[data]\n'
        f'role = "{role}"\n'
        "\"aa.toml\" = '''\n[token_configs]\n'''\n"
        "\"cdh.toml\" = '''\n[kbc]\n'''\n"
        "\"policy.rego\" = '''\n" + policy + "\n'''\n"
    ).encode()


def host_data_of(toml):
    return hashlib.sha384(toml).hexdigest()[:64]


# ----------------------------------------------------------------- the chain

def test_the_chain_from_host_data_to_config_verifies():
    toml = initdata()
    chain = gateway_configs.verify_chain(toml, CONFIG, host_data=host_data_of(toml),
                                         environment="production", image_ref=IMAGE)
    assert chain["config_sha256"] == hashlib.sha256(CONFIG).hexdigest()
    assert chain["initdata_sha384"] == hashlib.sha384(toml).hexdigest()
    assert (chain["role"], chain["image_ref"]) == ("litellm", IMAGE)


@pytest.mark.parametrize("config", [
    CONFIG.rstrip(b"\n"), CONFIG + b"\n", CONFIG.replace(b"false", b"true", 1),
    CONFIG.replace(b"\n", b"\r\n"), b"",
])
def test_any_config_byte_change_breaks_the_chain(config):
    toml = initdata()
    with pytest.raises(gateway_configs.ChainError, match="sha256"):
        gateway_configs.verify_chain(toml, config, host_data=host_data_of(toml), environment="production")


def test_host_data_is_the_first_32_bytes_of_the_sha384_of_the_exact_initdata():
    toml = initdata()
    for wrong in (host_data_of(toml + b"\n"), hashlib.sha384(toml).hexdigest()[:32] * 2,
                  hashlib.sha384(toml).hexdigest()[-64:]):
        with pytest.raises(gateway_configs.ChainError, match="host_data"):
            gateway_configs.verify_chain(toml, CONFIG, host_data=wrong, environment="production")


@pytest.mark.parametrize("toml, environment, image, message", [
    (initdata(role="staging-litellm"), "production", None, "role"),
    (initdata(), "staging", None, "role"),
    (initdata(), "production", OTHER_IMAGE, "pins"),
    (initdata(blocks=2), "production", None, "policy_data"),
    (initdata(env_extra=["KUBETEE_CONFIG_SHA256=" + "00" * 32]), "production", None, "exactly one"),
    (initdata(image="ghcr.io/kubetee-ai/litellm-database:latest"), "production", None, "tag and digest"),
    (b"not = [toml", "production", None, "TOML"),
])
def test_malformed_or_foreign_initdata_is_refused(toml, environment, image, message):
    with pytest.raises(gateway_configs.ChainError, match=message):
        gateway_configs.verify_chain(toml, CONFIG, host_data=host_data_of(toml),
                                     environment=environment, image_ref=image)


# ------------------------------------------------------- signing and reading

def b64url(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def private_pem():
    return KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


def key_document():
    der = KEY.public_key().public_bytes(serialization.Encoding.DER,
                                        serialization.PublicFormat.SubjectPublicKeyInfo)
    return {"key_id": publisher.KEY_ID, "spki_der_base64url": b64url(der),
            "spki_sha256": "sha256:" + hashlib.sha256(der).hexdigest()}


def measurements(*tuples, version=40):
    entries = [{"image_ref": image, "measurement": "0a" * 48, "host_data": host_data,
                "measured_at": "2026-12-14T00:00:00Z",
                "pods": ["a.example.invalid", "b.example.invalid", "c.example.invalid"]}
               for image, host_data in tuples]
    return publisher.sign_record({"version": version, "release_measurements": entries}, private_pem())


def do_publish(tmp_path, toml=None, config=CONFIG, *, environment="production", image=IMAGE,
               signed=None, key_pem=None, run_id=7):
    toml = initdata() if toml is None else toml
    document = measurements((image, host_data_of(toml))) if signed is None else signed
    return publish_tool.publish(
        environment=environment, image_ref=image, host_data=host_data_of(toml),
        fleet_commit=FLEET_COMMIT, pin_substituted=False, initdata=toml, config=config,
        website_run_id=run_id, public_document=document, repository_document=document,
        key_document=key_document(), index_path=tmp_path / ".well-known/tee-gateway-configs.json",
        public_root=tmp_path, key_pem=private_pem() if key_pem is None else key_pem,
        now=datetime(2026, 12, 14, 1, 2, 3, tzinfo=timezone.utc))


def read_back(tmp_path, host_data, environment="production", image=IMAGE):
    return check_tool.verify_published(base=str(tmp_path), environment=environment,
                                       host_data=host_data, image_ref=image, key_document=key_document())


def test_publication_writes_both_documents_and_a_signed_index_a_reader_verifies(tmp_path):
    toml = initdata()
    action, entry = do_publish(tmp_path, toml)
    assert action == "publish"
    host_data = host_data_of(toml)
    base = tmp_path / ".well-known/tee-gateway-configs" / host_data
    assert (base / "initdata.toml").read_bytes() == toml
    assert (base / "config.yaml").read_bytes() == CONFIG
    index = json.loads((tmp_path / ".well-known/tee-gateway-configs.json").read_text())
    jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text()),
                                    format_checker=jsonschema.FormatChecker()).validate(index)
    assert index["version"] == 1 and index["configs"] == [entry]
    assert entry["config"] == {"path": f"/.well-known/tee-gateway-configs/{host_data}/config.yaml",
                               "sha256": hashlib.sha256(CONFIG).hexdigest(), "bytes": len(CONFIG)}
    result = read_back(tmp_path, host_data)
    assert result["config_sha256"] == hashlib.sha256(CONFIG).hexdigest()
    assert result["index_version"] == 1


def test_the_index_is_append_only_and_an_identical_republication_signs_nothing(tmp_path):
    first = initdata()
    do_publish(tmp_path, first)
    index_path = tmp_path / ".well-known/tee-gateway-configs.json"
    before = index_path.read_bytes()
    action, _ = do_publish(tmp_path, first, run_id=8)
    assert action == "already-published" and index_path.read_bytes() == before
    second_config = CONFIG + b"# next release\n"
    second = initdata(second_config, role="staging-litellm")
    action, _ = do_publish(tmp_path, second, second_config, environment="staging")
    index = json.loads(index_path.read_text())
    assert action == "publish" and index["version"] == 2
    assert [e["host_data"] for e in index["configs"]] == [host_data_of(second), host_data_of(first)]
    # The older release stays resolvable.
    assert read_back(tmp_path, host_data_of(first))["host_data"] == host_data_of(first)
    assert read_back(tmp_path, host_data_of(second), "staging")["role"] == "staging-litellm"


def test_a_tuple_that_is_not_signed_publishes_nothing(tmp_path):
    toml = initdata()
    unsigned_tuple = measurements((IMAGE, "ee" * 32))
    with pytest.raises(ValueError, match="no signed release entry"):
        do_publish(tmp_path, toml, signed=unsigned_tuple)
    tampered = deepcopy(measurements((IMAGE, host_data_of(toml))))
    tampered["version"] += 1
    with pytest.raises(ValueError, match="signature"):
        do_publish(tmp_path, toml, signed=tampered)
    assert not any(tmp_path.rglob("*"))


def test_a_broken_chain_publishes_nothing_and_needs_no_key(tmp_path):
    toml = initdata()
    with pytest.raises(gateway_configs.ChainError):
        do_publish(tmp_path, toml, CONFIG + b"#", key_pem=b"")
    assert not any(tmp_path.rglob("*"))


def test_published_documents_are_immutable(tmp_path):
    toml = initdata()
    target = tmp_path / ".well-known/tee-gateway-configs" / host_data_of(toml) / "config.yaml"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"other bytes\n")
    with pytest.raises(ValueError, match="immutable"):
        do_publish(tmp_path, toml)
    assert not (tmp_path / ".well-known/tee-gateway-configs.json").exists()


def test_a_reader_refuses_tampered_documents_or_index(tmp_path):
    toml = initdata()
    do_publish(tmp_path, toml)
    host_data = host_data_of(toml)
    config_path = tmp_path / ".well-known/tee-gateway-configs" / host_data / "config.yaml"
    config_path.write_bytes(CONFIG.replace(b"false", b"true", 1))
    with pytest.raises(gateway_configs.ChainError):
        read_back(tmp_path, host_data)
    config_path.write_bytes(CONFIG)
    index_path = tmp_path / ".well-known/tee-gateway-configs.json"
    index = json.loads(index_path.read_text())
    index["configs"][0]["fleet_commit"] = "2f" * 20
    index_path.write_text(json.dumps(index))
    with pytest.raises(ValueError, match="signature"):
        read_back(tmp_path, host_data)


def test_reader_exit_codes(tmp_path):
    key = tmp_path / "key.json"
    key.write_text(json.dumps(key_document()))
    site = tmp_path / "site"
    toml = initdata()

    def run(host_data, environment="production"):
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts/check-gateway-config.py"), "--base", str(site),
             "--environment", environment, "--host-data", host_data, "--signing-key", str(key)],
            capture_output=True, text=True)

    assert run(host_data_of(toml)).returncode == 2          # no index yet
    do_publish(site, toml)
    assert run(host_data_of(toml)).returncode == 0
    assert run("ab" * 32).returncode == 2                     # no entry
    wrong_environment = run(host_data_of(toml), "staging")
    assert wrong_environment.returncode == 1 and "NOT VERIFIED" in wrong_environment.stdout


def test_publish_cli_round_trip(tmp_path):
    toml = initdata()
    document = measurements((IMAGE, host_data_of(toml)))
    (tmp_path / "measurements.json").write_text(json.dumps(document))
    (tmp_path / "key.json").write_text(json.dumps(key_document()))
    (tmp_path / "private.pem").write_bytes(private_pem())
    (tmp_path / "initdata.b64").write_text(recompute_tool.pack(toml))
    (tmp_path / "config.b64").write_text(recompute_tool.pack(CONFIG))
    site = tmp_path / "site"
    argv = [sys.executable, str(ROOT / "scripts/publish-gateway-config.py"),
            "--environment", "production", "--image-ref", IMAGE, "--host-data", host_data_of(toml),
            "--fleet-commit", FLEET_COMMIT, "--pin-substituted", "true",
            "--initdata-gz-b64-file", str(tmp_path / "initdata.b64"),
            "--config-gz-b64-file", str(tmp_path / "config.b64"), "--website-run-id", "99",
            "--public-document", str(tmp_path / "measurements.json"),
            "--document", str(tmp_path / "measurements.json"),
            "--index", str(site / ".well-known/tee-gateway-configs.json"), "--public-root", str(site),
            "--signing-key", str(tmp_path / "key.json"), "--signing-key-file", str(tmp_path / "private.pem"),
            "--result-file", str(tmp_path / "result.json")]
    result = subprocess.run(argv, capture_output=True, text=True, env={**os.environ, "TEE_MEASUREMENTS_SIGNING_KEY": ""})
    assert result.returncode == 0, result.stderr
    entry = json.loads((tmp_path / "result.json").read_text())["entry"]
    assert entry["pin_substituted"] is True and entry["website_run_id"] == 99
    assert read_back(site, host_data_of(toml))["config_bytes"] == len(CONFIG)


# --------------------------------------------- recomputation from a Fleet commit

RELEASE_INPUTS_STUB = '''
import argparse, hashlib, json, os, pathlib, re, sys
leaked = sorted(n for n in os.environ if n.startswith("GITHUB_") or "TOKEN" in n)
if leaked:
    sys.exit("environment leaked into Fleet code: %s" % leaked)
p = argparse.ArgumentParser(); p.add_argument("--prod-dir", type=pathlib.Path); a = p.parse_args()
data = (a.prod_dir / "initdata-litellm.toml").read_bytes()
image = re.findall(rb'"io.kubernetes.cri.image-name": "([^"]+)"', data)[0].decode()
print(json.dumps({"image_ref": image, "host_data": hashlib.sha384(data).hexdigest()[:64]}))
'''
UPDATE_STUB = '''
import argparse, pathlib, re
p = argparse.ArgumentParser(); p.add_argument("--prod-dir", type=pathlib.Path); p.add_argument("--new-pin"); a = p.parse_args()
toml = a.prod_dir / "initdata-litellm.toml"
text = toml.read_text()
toml.write_text(re.sub(r'litellm-database:[^"]+"', "litellm-database:" + a.new_pin + '"', text))
'''
RENDER_STUB = '''
import argparse, pathlib, shutil
p = argparse.ArgumentParser(); p.add_argument("command"); p.add_argument("--env-dir", type=pathlib.Path)
p.add_argument("--out", type=pathlib.Path); a = p.parse_args()
a.out.mkdir()
shutil.copy(a.env_dir / "initdata-litellm.toml", a.out / "initdata.toml")
shutil.copy(a.env_dir / "config-source.yaml", a.out / "config.yaml")
'''


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
        env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
             "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}).stdout.strip()


def fleet_repo(tmp_path, *, render=True, config_on_disk=CONFIG):
    repo = tmp_path / "fleet"
    (repo / "scripts").mkdir(parents=True)
    (repo / "scripts/release-inputs.py").write_text(RELEASE_INPUTS_STUB)
    (repo / "scripts/update-measured-pin.py").write_text(UPDATE_STUB)
    if render:
        (repo / "scripts/attested-config.py").write_text(RENDER_STUB)
    for environment, role in (("production", "litellm"), ("staging", "staging-litellm")):
        directory = repo / recompute_tool.FLEET_LITELLM / environment
        directory.mkdir(parents=True)
        (directory / "initdata-litellm.toml").write_bytes(initdata(role=role, image=OTHER_IMAGE))
        (directory / "config-source.yaml").write_bytes(config_on_disk)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "fleet")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    return repo, git(repo, "rev-parse", "HEAD")


def candidate_host_data(role, image):
    return host_data_of(initdata(role=role, image=image))


def test_production_release_applies_the_candidate_pin_like_the_host_data_derivation(tmp_path):
    repo, commit = fleet_repo(tmp_path)
    host_data = candidate_host_data("litellm", IMAGE)
    before = git(repo, "status", "--porcelain")
    result = recompute_tool.recompute(repo, environment="production", fleet_commit=commit,
                                      image_ref=IMAGE, host_data=host_data,
                                      main_ref="refs/remotes/origin/main")
    assert result["pin_substituted"] is True
    assert result["chain"]["host_data"] == host_data and result["config"] == CONFIG
    assert git(repo, "status", "--porcelain") == before


def test_a_tree_that_already_pins_the_image_is_read_as_is(tmp_path):
    repo, commit = fleet_repo(tmp_path)
    result = recompute_tool.recompute(repo, environment="staging", fleet_commit=commit,
                                      image_ref=OTHER_IMAGE,
                                      host_data=candidate_host_data("staging-litellm", OTHER_IMAGE),
                                      main_ref="refs/remotes/origin/main")
    assert result["pin_substituted"] is False and result["chain"]["role"] == "staging-litellm"


@pytest.mark.parametrize("environment, image, host_data, render, config, message", [
    ("staging", IMAGE, None, True, CONFIG, "staging at"),
    ("production", IMAGE, "ab" * 32, True, CONFIG, "Fleet derives"),
    ("production", IMAGE, None, False, CONFIG, "no scripts/attested-config.py"),
    ("production", IMAGE, None, True, CONFIG + b"# drift\n", "sha256"),
])
def test_recomputation_refusals(tmp_path, environment, image, host_data, render, config, message):
    repo, commit = fleet_repo(tmp_path, render=render, config_on_disk=config)
    role = gateway_configs.ROLE_BY_ENVIRONMENT[environment]
    with pytest.raises(ValueError, match=message):
        recompute_tool.recompute(repo, environment=environment, fleet_commit=commit, image_ref=image,
                                 host_data=host_data or candidate_host_data(role, image),
                                 main_ref="refs/remotes/origin/main")


def test_a_commit_off_main_is_refused(tmp_path):
    repo, commit = fleet_repo(tmp_path)
    git(repo, "checkout", "-q", "-b", "side")
    (repo / "x").write_text("x")
    git(repo, "add", "x")
    git(repo, "commit", "-q", "-m", "side")
    side = git(repo, "rev-parse", "HEAD")
    with pytest.raises(ValueError, match="not on"):
        recompute_tool.recompute(repo, environment="production", fleet_commit=side, image_ref=IMAGE,
                                 host_data=candidate_host_data("litellm", IMAGE),
                                 main_ref="refs/remotes/origin/main")


def test_pack_round_trip_and_bound():
    assert recompute_tool.unpack(recompute_tool.pack(CONFIG), 1 << 20) == CONFIG
    with pytest.raises(ValueError):
        recompute_tool.unpack(recompute_tool.pack(b"x" * 100), 10)


# ------------------------------------------------------------- the workflow

def job(text, name):
    jobs = text.split("\njobs:\n", 1)[1]
    for block in re.split(r"\n(?=  [a-z][a-z-]*:\n)", "\n" + jobs):
        if block.lstrip("\n").startswith(f"  {name}:\n"):
            return block
    raise AssertionError(name)


def test_workflow_separates_the_read_key_from_the_signing_key():
    text = WORKFLOW.read_text()
    recompute, sign = job(text, "recompute"), job(text, "sign")
    assert "environment: fleet-kubetee-read" in recompute
    assert "TEE_MEASUREMENTS_SIGNING_KEY" not in recompute and "contents: write" not in recompute
    assert "environment: staging-release-signing" in sign
    assert "FLEET_KUBETEE_READ_DEPLOY_KEY" not in sign
    assert "group: measure-release-publication" in sign
    assert 'test "$GITHUB_REF" = "refs/heads/main"' in recompute


def test_workflow_passes_inputs_only_through_the_environment_and_pins_actions():
    text = WORKFLOW.read_text()
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(("python3", "--", "git ", "gh ", "printf")):
            assert "${{" not in line, line
        if stripped.startswith("uses:") or stripped.startswith("- uses:"):
            assert re.search(r"@[0-9a-f]{40} # v", line), line


def test_workflow_publishes_only_after_local_verification_and_reads_back():
    sign = job(WORKFLOW.read_text(), "sign")
    order = [sign.index(marker) for marker in (
        "publish-gateway-config.py", "tee-gateway-configs.schema.json", "--base public",
        "git push origin HEAD:main", "gh workflow run deploy.yml", "the configuration did not become publicly readable")]
    assert order == sorted(order)
