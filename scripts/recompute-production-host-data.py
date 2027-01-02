#!/usr/bin/env python3
"""Recompute the production host_data of a LiteLLM candidate from Fleet main.

Reads a read-only checkout of pamanseau/fleet-kubetee. The requested commit
must be an ancestor of (or equal to) the checkout's main. The exact tree of
that commit (``scripts/`` and ``litellm/production``) is extracted into a
sandbox with ``git archive``; the checkout itself is never modified. In the
sandbox the candidate pin is applied with Fleet's own
``scripts/update-measured-pin.py`` and the identity is read with
``scripts/release-inputs.py``, the same procedure litellm-measured-pin.yml uses
to predict it. Fleet's scripts are standard-library only and run with
``python3 -S`` and a minimal environment, so they cannot reach this job's
GitHub output files or tokens.

With ``--pull-request N --head-ref REF`` the commit is instead the head of an
open Fleet pull request into main, for a production change that keeps the
image, signed before it is merged: REF must resolve to the commit, main must
be an ancestor of it (the branch is up to date), and every path it changes
against main must be under ``litellm/production`` (so ``scripts/`` is main's),
except the workload record Fleet derives from the InitData.
It is read like a deployed commit (no substitution) and reported with
``on_main=false``.

A dispatcher-supplied host_data is accepted only when it equals the value
recomputed here. A commit that already pins the candidate (a production
layout change that keeps the image) has no pin to substitute, and Fleet's
update-measured-pin.py refuses a pin equal to the current one, so that commit
is read as deployed instead, with the deployed checks below. With
``--deployed`` no pin is substituted: the commit must
already pin the candidate (a merged production pin), and the full InitData
SHA-384 and the compressed blob SHA-256 are also reported for the promotion
of the current record. Standard library only. No key or credential is read.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

FLEET_PRODUCTION_DIR = "infrastructure/kubetee/infrastructure/litellm/production"
FLEET_STAGING_DIR = "infrastructure/kubetee/infrastructure/litellm/staging"
# Fleet derives this record from the InitData and requires it in every pull
# request that changes one. The recompute never reads it.
PULL_REQUEST_DERIVED_RECORDS = (
    "infrastructure/kubetee/infrastructure/trustee/approvals/snp-workload-records.json",
)
# The only files a pull request signed before merge may change: data, never
# code. The recompute imports the production directory's encode-initdata.py,
# so anything else (and any mode other than a plain file) is refused.
PULL_REQUEST_DATA_SUFFIXES = (
    ".yaml", ".yml", ".toml", ".json", ".rego", ".rego.in", ".tpl", ".txt", ".md", ".jwk",
)
PULL_REQUEST_FILE_MODES = ("100644", "000000")
IMAGE_REPOSITORY = "ghcr.io/kubetee-ai/litellm-database"
_IMAGE_REF = re.compile(
    r"ghcr\.io/kubetee-ai/litellm-database:([A-Za-z0-9._+-]+@sha256:[0-9a-f]{64})"
)
_HEX64 = re.compile(r"[0-9a-f]{64}")
_COMMIT = re.compile(r"[0-9a-f]{40}")


def _git(fleet_dir: Path, *args: str, stdout=subprocess.PIPE) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(fleet_dir), *args],
        stdout=stdout, stderr=subprocess.PIPE, check=False,
    )


def _minimal_env(home: Path) -> dict[str, str]:
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(home),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def commit_on_main(fleet_dir: Path, fleet_commit: str, main_ref: str) -> bool:
    """Return whether fleet_commit is a commit reachable from main_ref."""
    resolved = _git(fleet_dir, "rev-parse", "--verify", "--quiet", f"{fleet_commit}^{{commit}}")
    if resolved.returncode != 0 or resolved.stdout.decode().strip() != fleet_commit:
        return False
    ancestor = _git(fleet_dir, "merge-base", "--is-ancestor", fleet_commit, main_ref)
    return ancestor.returncode == 0


def commit_is_pull_request_head(
    fleet_dir: Path, fleet_commit: str, head_ref: str, main_ref: str,
    branch_namespace: str = "refs/remotes/origin/",
) -> None:
    """Raise unless fleet_commit is head_ref, is on a branch of the Fleet
    repository itself (a fork's pull request head is on none), is up to date
    with main_ref, and changes only the production directory (and the record
    Fleet derives from it, ``PULL_REQUEST_DERIVED_RECORDS``) against it, and
    only data files (``PULL_REQUEST_DATA_SUFFIXES``, plain file modes)."""
    resolved = _git(fleet_dir, "rev-parse", "--verify", "--quiet", f"{head_ref}^{{commit}}")
    if resolved.returncode != 0 or resolved.stdout.decode().strip() != fleet_commit:
        raise ValueError(f"fleet commit {fleet_commit} is not the head of the pull request ({head_ref})")
    branches = _git(fleet_dir, "for-each-ref", "--format=%(refname)", "--contains", fleet_commit, branch_namespace)
    if branches.returncode != 0 or not [
        ref for ref in branches.stdout.decode().splitlines() if ref and not ref.endswith("/HEAD")
    ]:
        raise ValueError(
            f"the pull request head {fleet_commit} is on no branch of the Fleet repository "
            "(a fork's pull request is never signed before merge)"
        )
    ancestor = _git(fleet_dir, "merge-base", "--is-ancestor", main_ref, fleet_commit)
    if ancestor.returncode != 0:
        raise ValueError(f"the pull request head {fleet_commit} is not up to date with {main_ref}")
    changed = _git(fleet_dir, "diff", "--raw", "--no-renames", "--no-abbrev", main_ref, fleet_commit)
    if changed.returncode != 0:
        raise ValueError("cannot list the pull request's changes against main")
    entries = []
    for line in changed.stdout.decode(errors="replace").splitlines():
        if not line:
            continue
        meta, _, path = line.partition("\t")
        fields = meta.split()
        if len(fields) != 5 or not path:
            raise ValueError(f"cannot read the pull request change {line!r}")
        entries.append((fields[1], path))
    paths = [path for _, path in entries]
    if not paths:
        raise ValueError("the pull request changes nothing against main")
    outside = [
        path for path in paths
        if not path.startswith(FLEET_PRODUCTION_DIR + "/") and path not in PULL_REQUEST_DERIVED_RECORDS
    ]
    if outside:
        raise ValueError(
            "a pull request may be signed before merge only when it changes nothing "
            f"outside {FLEET_PRODUCTION_DIR} (and Fleet's derived workload record): "
            f"{', '.join(sorted(outside)[:5])}"
        )
    # Fail closed: only data files, as plain files (no executable bit, no
    # symbolic link, no submodule).
    not_data = sorted(
        path for mode, path in entries
        if not path.endswith(PULL_REQUEST_DATA_SUFFIXES) or mode not in PULL_REQUEST_FILE_MODES
    )
    if not_data:
        raise ValueError(
            "a pull request signed before merge may change only data files in the production "
            f"directory, as plain files: {', '.join(not_data[:5])}"
        )


def _extract(
    fleet_dir: Path, fleet_commit: str, destination: Path, directory: str = FLEET_PRODUCTION_DIR,
) -> None:
    archive = _git(
        fleet_dir, "archive", "--format=tar", fleet_commit, "--", "scripts", directory,
    )
    if archive.returncode != 0:
        raise ValueError(
            "cannot read the Fleet tree at the commit: "
            + archive.stderr.decode(errors="replace").strip()
        )
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        for member in tar.getmembers():
            if not (member.isfile() or member.isdir()):
                raise ValueError(f"refusing non-regular Fleet archive member {member.name}")
            name = Path(member.name)
            if name.is_absolute() or ".." in name.parts:
                raise ValueError(f"refusing unsafe Fleet archive member {member.name}")
        if hasattr(tarfile, "data_filter"):
            tar.extractall(destination, filter="data")
        else:
            tar.extractall(destination)


def recompute(
    fleet_dir: Path,
    *,
    fleet_commit: str,
    image_ref: str,
    requested_host_data: str,
    main_ref: str,
    python: str = sys.executable,
) -> dict:
    """Return the recomputed identity or raise ValueError."""
    match = _IMAGE_REF.fullmatch(image_ref) if isinstance(image_ref, str) else None
    if match is None:
        raise ValueError("image_ref must contain the full LiteLLM tag and digest")
    if not isinstance(requested_host_data, str) or _HEX64.fullmatch(requested_host_data) is None:
        raise ValueError("requested host_data must be 64 lowercase hexadecimal characters")
    if not isinstance(fleet_commit, str) or _COMMIT.fullmatch(fleet_commit) is None:
        raise ValueError("fleet_commit must be a full 40-hex commit id")
    if not commit_on_main(fleet_dir, fleet_commit, main_ref):
        raise ValueError(f"fleet commit {fleet_commit} is not on {main_ref}")

    with tempfile.TemporaryDirectory(prefix="fleet-candidate-") as scratch:
        root = Path(scratch)
        tree = root / "tree"
        tree.mkdir()
        _extract(fleet_dir, fleet_commit, tree)
        production = tree / FLEET_PRODUCTION_DIR
        env = _minimal_env(root)
        current = subprocess.run(
            [python, "-S", str(tree / "scripts/release-inputs.py"),
             "--prod-dir", str(production)],
            cwd=root, env=env, capture_output=True, text=True, check=False,
        )
        if current.returncode == 0 and _pinned_image_ref(current.stdout) == image_ref:
            # A layout change that keeps the pin: there is nothing to
            # substitute, so read the commit as deployed, with its checks.
            identity = deployed(
                fleet_dir, fleet_commit=fleet_commit, image_ref=image_ref,
                requested_host_data=requested_host_data, main_ref=main_ref, python=python,
            )
            return {key: identity[key] for key in ("image_ref", "host_data", "fleet_commit", "on_main")}
        update = subprocess.run(
            [python, "-S", str(tree / "scripts/update-measured-pin.py"),
             "--prod-dir", str(production), "--new-pin", match.group(1)],
            cwd=root, env=env, capture_output=True, text=True, check=False,
        )
        if update.returncode != 0:
            raise ValueError("update-measured-pin.py refused the candidate: "
                             + (update.stderr or update.stdout).strip())
        inputs = subprocess.run(
            [python, "-S", str(tree / "scripts/release-inputs.py"),
             "--prod-dir", str(production)],
            cwd=root, env=env, capture_output=True, text=True, check=False,
        )
        if inputs.returncode != 0:
            raise ValueError("release-inputs.py refused the candidate: "
                             + (inputs.stderr or inputs.stdout).strip())
    try:
        derived = json.loads(inputs.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("release-inputs.py did not print JSON") from exc
    if not isinstance(derived, dict) or set(derived) != {"image_ref", "host_data"}:
        raise ValueError("release-inputs.py printed an unexpected identity")
    if derived["image_ref"] != image_ref:
        raise ValueError(
            f"Fleet derived image_ref {derived['image_ref']}, requested {image_ref}"
        )
    host_data = derived["host_data"]
    if not isinstance(host_data, str) or _HEX64.fullmatch(host_data) is None:
        raise ValueError("Fleet derived a malformed host_data")
    if host_data != requested_host_data:
        raise ValueError(
            "requested host_data does not equal the recomputed production "
            f"host_data: requested {requested_host_data}, recomputed {host_data}"
        )
    return {
        "image_ref": image_ref,
        "host_data": host_data,
        "fleet_commit": fleet_commit,
        "on_main": True,
    }


_CC_INIT_DATA = re.compile(r'cc_init_data: "([A-Za-z0-9+/=]*)"')


def _pinned_image_ref(stdout: str) -> str | None:
    """The image_ref Fleet's release-inputs.py reports, or None if unreadable."""
    try:
        identity = json.loads(stdout)
    except json.JSONDecodeError:
        return None
    return identity.get("image_ref") if isinstance(identity, dict) else None


def deployed(
    fleet_dir: Path,
    *,
    fleet_commit: str,
    image_ref: str,
    requested_host_data: str,
    main_ref: str,
    python: str = sys.executable,
    head_ref: str | None = None,
    branch_namespace: str = "refs/remotes/origin/",
    directory: str = FLEET_PRODUCTION_DIR,
) -> dict:
    """Return the identity production pins at a Fleet main commit, or raise.

    ``directory`` selects the environment (production unless named).

    With ``head_ref`` the commit is a pull request head instead (see
    ``commit_is_pull_request_head``) and ``on_main`` is False.

    No pin is substituted: the commit must already pin ``image_ref``. Besides
    Fleet's own ``release-inputs.py`` result, the full InitData SHA-384 and the
    SHA-256 of the compressed ``cc_init_data`` blob are computed here from the
    extracted files, and the blob must decompress to exactly that InitData.
    """
    if not isinstance(image_ref, str) or _IMAGE_REF.fullmatch(image_ref) is None:
        raise ValueError("image_ref must contain the full LiteLLM tag and digest")
    if not isinstance(requested_host_data, str) or _HEX64.fullmatch(requested_host_data) is None:
        raise ValueError("requested host_data must be 64 lowercase hexadecimal characters")
    if not isinstance(fleet_commit, str) or _COMMIT.fullmatch(fleet_commit) is None:
        raise ValueError("fleet_commit must be a full 40-hex commit id")
    if head_ref is not None:
        commit_is_pull_request_head(fleet_dir, fleet_commit, head_ref, main_ref, branch_namespace)
    elif not commit_on_main(fleet_dir, fleet_commit, main_ref):
        raise ValueError(f"fleet commit {fleet_commit} is not on {main_ref}")

    with tempfile.TemporaryDirectory(prefix="fleet-deployed-") as scratch:
        root = Path(scratch)
        tree = root / "tree"
        tree.mkdir()
        _extract(fleet_dir, fleet_commit, tree, directory)
        production = tree / directory
        inputs = subprocess.run(
            [python, "-S", str(tree / "scripts/release-inputs.py"),
             "--prod-dir", str(production)],
            cwd=root, env=_minimal_env(root), capture_output=True, text=True, check=False,
        )
        if inputs.returncode != 0:
            raise ValueError("release-inputs.py refused the deployed tree: "
                             + (inputs.stderr or inputs.stdout).strip())
        toml = (production / "initdata-litellm.toml").read_bytes()
        generated = (production / "values-generated.yaml").read_text()
    try:
        derived = json.loads(inputs.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("release-inputs.py did not print JSON") from exc
    if not isinstance(derived, dict) or set(derived) != {"image_ref", "host_data"}:
        raise ValueError("release-inputs.py printed an unexpected identity")
    if derived["image_ref"] != image_ref:
        raise ValueError(f"Fleet main pins {derived['image_ref']}, requested {image_ref}")
    sha384 = hashlib.sha384(toml).hexdigest()
    if derived["host_data"] != sha384[:64]:
        raise ValueError("Fleet's host_data is not the prefix of the InitData SHA-384")
    if sha384[:64] != requested_host_data:
        raise ValueError(
            "requested host_data does not equal the deployed production host_data: "
            f"requested {requested_host_data}, deployed {sha384[:64]}"
        )
    blobs = _CC_INIT_DATA.findall(generated)
    if len(blobs) != 1:
        raise ValueError("values-generated.yaml must carry exactly one cc_init_data blob")
    blob = base64.b64decode(blobs[0], validate=True)
    if gzip.decompress(blob) != toml:
        raise ValueError("cc_init_data does not decompress to initdata-litellm.toml")
    return {
        "image_ref": image_ref,
        "host_data": sha384[:64],
        "host_data_sha384": sha384,
        "compressed_blob_sha256": hashlib.sha256(blob).hexdigest(),
        "fleet_commit": fleet_commit,
        "on_main": head_ref is None,
    }


def main_tuple(
    fleet_dir: Path, *, main_ref: str, python: str = sys.executable,
    directory: str = FLEET_PRODUCTION_DIR,
) -> dict:
    """Return the identity Fleet main deploys now from ``directory``, or raise.

    Used by the withdrawal, for production and staging: the document's
    current/previous fields change only at promotion, after the roll, so a
    tuple an environment runs or is rolling onto is found here, from Fleet
    main itself, with the same checks as ``deployed``.
    """
    resolved = _git(fleet_dir, "rev-parse", "--verify", "--quiet", f"{main_ref}^{{commit}}")
    if resolved.returncode != 0:
        raise ValueError(f"cannot resolve {main_ref} in the Fleet checkout")
    commit = resolved.stdout.decode().strip()
    with tempfile.TemporaryDirectory(prefix="fleet-main-") as scratch:
        root = Path(scratch)
        tree = root / "tree"
        tree.mkdir()
        _extract(fleet_dir, commit, tree, directory)
        inputs = subprocess.run(
            [python, "-S", str(tree / "scripts/release-inputs.py"),
             "--prod-dir", str(tree / directory)],
            cwd=root, env=_minimal_env(root), capture_output=True, text=True, check=False,
        )
    if inputs.returncode != 0:
        raise ValueError("release-inputs.py refused Fleet main: " + (inputs.stderr or inputs.stdout).strip())
    try:
        derived = json.loads(inputs.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("release-inputs.py did not print JSON") from exc
    if not isinstance(derived, dict) or set(derived) != {"image_ref", "host_data"}:
        raise ValueError("release-inputs.py printed an unexpected identity")
    return deployed(
        fleet_dir, fleet_commit=commit, image_ref=derived["image_ref"],
        requested_host_data=derived["host_data"], main_ref=main_ref, python=python,
        directory=directory,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fleet-dir", type=Path, required=True)
    parser.add_argument("--fleet-commit", default="")
    parser.add_argument("--image-ref", default="")
    parser.add_argument("--host-data", default="")
    parser.add_argument(
        "--main-tuple", action="store_true",
        help="report the production and staging identities Fleet main deploys now (no candidate arguments)",
    )
    parser.add_argument("--main-ref", default="refs/remotes/origin/main")
    parser.add_argument("--github-output", type=Path)
    parser.add_argument(
        "--deployed", action="store_true",
        help="read the identity the commit already pins instead of applying the candidate pin",
    )
    parser.add_argument(
        "--pull-request", default="",
        help="Fleet pull request number: sign its up-to-date head before merge (needs --head-ref)",
    )
    parser.add_argument("--head-ref", default="", help="ref that names the pull request head")
    parser.add_argument("--branch-namespace", default="refs/remotes/origin/",
                        help="refs that hold the Fleet repository's own branches")
    args = parser.parse_args()
    try:
        if args.main_tuple:
            if args.fleet_commit or args.image_ref or args.host_data or args.deployed \
                    or args.pull_request or args.head_ref:
                raise ValueError("--main-tuple takes no candidate, --deployed or pull request arguments")
            fleet_dir = args.fleet_dir.resolve()
            result = main_tuple(fleet_dir, main_ref=args.main_ref)
            staging = main_tuple(fleet_dir, main_ref=args.main_ref, directory=FLEET_STAGING_DIR)
            result["staging_image_ref"] = staging["image_ref"]
            result["staging_host_data"] = staging["host_data"]
        elif not (args.fleet_commit and args.image_ref and args.host_data):
            raise ValueError("--fleet-commit, --image-ref and --host-data are required")
        elif args.pull_request or args.head_ref:
            if not args.pull_request.isdigit() or args.pull_request.startswith("0") or not args.head_ref:
                raise ValueError("--pull-request needs a positive number and --head-ref")
            if args.deployed:
                raise ValueError("--pull-request and --deployed are exclusive")
            result = deployed(
                args.fleet_dir.resolve(),
                fleet_commit=args.fleet_commit,
                image_ref=args.image_ref,
                requested_host_data=args.host_data,
                main_ref=args.main_ref,
                head_ref=args.head_ref,
                branch_namespace=args.branch_namespace,
            )
            result["pull_request"] = int(args.pull_request)
        else:
            result = (deployed if args.deployed else recompute)(
                args.fleet_dir.resolve(),
                fleet_commit=args.fleet_commit,
                image_ref=args.image_ref,
                requested_host_data=args.host_data,
                main_ref=args.main_ref,
            )
    except Exception as exc:
        print(f"RECOMPUTATION REFUSED: {exc}", file=sys.stderr)
        return 1
    print("RECOMPUTED: " + json.dumps(result, sort_keys=True))
    if args.github_output is not None:
        with args.github_output.open("a") as output:
            output.write(f"image_ref={result['image_ref']}\n")
            output.write(f"host_data={result['host_data']}\n")
            if args.deployed or args.main_tuple:
                output.write(f"host_data_sha384={result['host_data_sha384']}\n")
                output.write(f"compressed_blob_sha256={result['compressed_blob_sha256']}\n")
            if args.main_tuple:
                output.write(f"staging_image_ref={result['staging_image_ref']}\n")
                output.write(f"staging_host_data={result['staging_host_data']}\n")
            output.write(f"fleet_commit={result['fleet_commit']}\n")
            output.write("on_main=" + ("true" if result["on_main"] else "false") + "\n")
            output.write(f"pull_request={result.get('pull_request', '')}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
