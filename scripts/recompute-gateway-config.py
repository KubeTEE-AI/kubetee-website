#!/usr/bin/env python3
"""Render the gateway's attested configuration from a Fleet commit on main.

Runs in the website's ``recompute`` job (read-only Fleet deploy key, never the
signing key). The exact tree of the commit (``scripts/`` and the environment's
``litellm/<environment>`` directory) is extracted into a sandbox with
``git archive``; the checkout is never modified. Fleet's own scripts then
produce the documents, exactly as recompute-production-host-data.py derives
host_data:

- ``release-inputs.py`` (``python3 -S``) reads the tuple the tree pins;
- production only: when the tree pins another image (an image release before
  its pin PR exists), ``update-measured-pin.py`` applies the candidate pin in
  the sandbox first, as the derivation of the production entry did; staging
  must already pin the candidate;
- ``attested-config.py render`` renders ``config.yaml`` through the
  environment's own encoder (helm and PyYAML) and copies the InitData.

Fleet's code runs with a minimal environment and cannot reach this job's
output files or tokens. The result is then checked here, independently of
Fleet's own check: sha384(InitData)[:32] must be the requested host_data, the
InitData role must be the environment's, the gateway container must pin the
requested image and a KUBETEE_CONFIG_SHA256 equal to sha256(config.yaml).
The two documents leave the job only as gzip+base64 job outputs.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gateway_configs  # noqa: E402

FLEET_LITELLM = "infrastructure/kubetee/infrastructure/litellm"
_spec = importlib.util.spec_from_file_location(
    "gateway_config_host_data", Path(__file__).resolve().parent / "recompute-production-host-data.py")
host_data_tools = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(host_data_tools)


def _extract(fleet_dir: Path, fleet_commit: str, environment_dir: str, destination: Path) -> None:
    archive = host_data_tools._git(
        fleet_dir, "archive", "--format=tar", fleet_commit, "--", "scripts", environment_dir)
    if archive.returncode != 0:
        raise ValueError("cannot read the Fleet tree at the commit: "
                         + archive.stderr.decode(errors="replace").strip())
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        for member in tar.getmembers():
            if not (member.isfile() or member.isdir()):
                raise ValueError(f"refusing non-regular Fleet archive member {member.name}")
            name = Path(member.name)
            if name.is_absolute() or ".." in name.parts:
                raise ValueError(f"refusing unsafe Fleet archive member {member.name}")
        tar.extractall(destination, filter="data")


def _identity(python: str, tree: Path, environment_dir: Path, env: dict) -> dict:
    result = subprocess.run(
        [python, "-S", str(tree / "scripts/release-inputs.py"), "--prod-dir", str(environment_dir)],
        cwd=tree.parent, env=env, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise ValueError("release-inputs.py refused the tree: " + (result.stderr or result.stdout).strip())
    try:
        identity = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("release-inputs.py did not print JSON") from exc
    if not isinstance(identity, dict) or set(identity) != {"image_ref", "host_data"}:
        raise ValueError("release-inputs.py printed an unexpected identity")
    return identity


def recompute(fleet_dir: Path, *, environment: str, fleet_commit: str, image_ref: str,
              host_data: str, main_ref: str, python: str = sys.executable) -> dict:
    """Return {"chain", "initdata", "config", "pin_substituted"} or raise ValueError."""
    if environment not in gateway_configs.ROLE_BY_ENVIRONMENT:
        raise ValueError("environment must be staging or production")
    if gateway_configs._IMAGE_REF.fullmatch(image_ref or "") is None:
        raise ValueError("image_ref must contain the full LiteLLM tag and digest")
    if gateway_configs._HEX64.fullmatch(host_data or "") is None:
        raise ValueError("host_data must be 64 lowercase hexadecimal characters")
    if gateway_configs._COMMIT.fullmatch(fleet_commit or "") is None:
        raise ValueError("fleet_commit must be a full 40-hex commit id")
    if not host_data_tools.commit_on_main(fleet_dir, fleet_commit, main_ref):
        raise ValueError(f"fleet commit {fleet_commit} is not on {main_ref}")
    relative = f"{FLEET_LITELLM}/{environment}"
    with tempfile.TemporaryDirectory(prefix="fleet-config-") as scratch:
        root = Path(scratch)
        tree = root / "tree"
        tree.mkdir()
        _extract(fleet_dir, fleet_commit, relative, tree)
        environment_dir = tree / relative
        env = host_data_tools._minimal_env(root)
        identity = _identity(python, tree, environment_dir, env)
        pin_substituted = False
        if identity["image_ref"] != image_ref:
            if environment != "production":
                raise ValueError(f"staging at {fleet_commit} pins {identity['image_ref']}, not {image_ref}")
            update = subprocess.run(
                [python, "-S", str(tree / "scripts/update-measured-pin.py"),
                 "--prod-dir", str(environment_dir), "--new-pin", image_ref.split(":", 1)[1]],
                cwd=root, env=env, capture_output=True, text=True, check=False)
            if update.returncode != 0:
                raise ValueError("update-measured-pin.py refused the candidate: "
                                 + (update.stderr or update.stdout).strip())
            pin_substituted = True
            identity = _identity(python, tree, environment_dir, env)
        if identity != {"image_ref": image_ref, "host_data": host_data}:
            raise ValueError(f"Fleet derives {identity}, requested image_ref={image_ref} host_data={host_data}")
        if not (tree / "scripts/attested-config.py").is_file():
            raise ValueError(f"fleet commit {fleet_commit} has no scripts/attested-config.py")
        out = root / "rendered"
        render = subprocess.run(
            [python, str(tree / "scripts/attested-config.py"), "render",
             "--env-dir", str(environment_dir), "--out", str(out)],
            cwd=root, env=env, capture_output=True, text=True, check=False)
        if render.returncode != 0:
            raise ValueError("attested-config.py refused to render: " + (render.stderr or render.stdout).strip())
        initdata = (out / "initdata.toml").read_bytes()
        config = (out / "config.yaml").read_bytes()
    chain = gateway_configs.verify_chain(
        initdata, config, host_data=host_data, environment=environment, image_ref=image_ref)
    return {"chain": chain, "initdata": initdata, "config": config, "pin_substituted": pin_substituted}


def pack(data: bytes) -> str:
    return base64.b64encode(gzip.compress(data, mtime=0)).decode()


def unpack(text: str, limit: int) -> bytes:
    data = gzip.decompress(base64.b64decode(text, validate=True))
    if len(data) > limit:
        raise ValueError("document is larger than allowed")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fleet-dir", type=Path, required=True)
    parser.add_argument("--environment", required=True, choices=sorted(gateway_configs.ROLE_BY_ENVIRONMENT))
    parser.add_argument("--fleet-commit", required=True)
    parser.add_argument("--image-ref", required=True)
    parser.add_argument("--host-data", required=True)
    parser.add_argument("--main-ref", default="refs/remotes/origin/main")
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()
    try:
        result = recompute(args.fleet_dir.resolve(), environment=args.environment,
                           fleet_commit=args.fleet_commit, image_ref=args.image_ref,
                           host_data=args.host_data, main_ref=args.main_ref)
    except Exception as exc:
        print(f"CONFIGURATION REFUSED: {exc}", file=sys.stderr)
        return 1
    print("RENDERED: " + json.dumps({**result["chain"], "pin_substituted": result["pin_substituted"]},
                                    sort_keys=True))
    if args.github_output is not None:
        with args.github_output.open("a") as output:
            output.write(f"initdata_gz_b64={pack(result['initdata'])}\n")
            output.write(f"config_gz_b64={pack(result['config'])}\n")
            output.write(f"pin_substituted={'true' if result['pin_substituted'] else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
