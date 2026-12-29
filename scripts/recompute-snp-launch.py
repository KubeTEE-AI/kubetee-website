#!/usr/bin/env python3
"""Recompute an SNP launch measurement from a kernel command line.

Runs in promote-production-release.yml's ``guest`` job, which holds no
environment and no secret, and on any reader's machine. Every input is public:
the kernel command line the production guests boot with, and
tee-measurements.json, which names the Kata version, the SNP firmware and
guest kernel hashes, the vCPU count and model, and the measurement tool with
its artifact hash.

Without ``--kernel-cmdline`` it takes the command line the document publishes
(``snp.guest.kernel_cmdline``) and requires the recomputed measurement to equal
``snp.launch_measurement.sha384``: the check a reader runs against the signed
document (RELEASE-MEASUREMENTS.md, "Recompute the launch measurement").

With ``--kata-version`` it recomputes a pinned release (``kata_releases.py``)
instead: firmware, kernel, vCPUs, CPU model and command line come from the pin,
and the result must be the pinned launch measurement. With
``--candidate-image-ref`` and ``--candidate-host-data`` it does so for every
pinned release that the candidate's signed entries were measured on and that
the current record does not describe; for an ordinary release that is none, and
nothing is downloaded. Both write a list.

1. Download the Kata release tarball for the named version from GitHub and
   require the SHA-256 pinned for it (the digest GitHub publishes for the asset).
2. Extract the SNP firmware and the guest kernel and require the SHA-256 values
   the document (or the pin) names.
3. Download the measurement tool's source archive from PyPI, require the
   SHA-256 the document names, unpack it, and run that source over the
   firmware and kernel with the command line, at the document's vCPU count and
   model. Nothing is built or installed: the code that runs is the archive the
   document names, on the standard library alone.
4. Write the recomputation that production_promotion.promote checks. It
   carries the command line, which the promotion publishes next to its hash.

A recomputation proves only that this command line, with the named firmware,
kernel, vCPUs and tool, yields this measurement. The promotion accepts it only
when every live production report carries that measurement and every other
input equals what the signed document names, so only the command line can have
changed, or when every input is the one pinned for another Kata version. The
SNP command line is measured as SHA-256 over its bytes and one terminating NUL
(``kernel_cmdline_terminator: nul`` in the document).

What each download is checked against: the firmware, the kernel and the tool
archive against SHA-256 values in the signed document; the Kata release
tarball and the names of the firmware and kernel inside it against the pin in
``kata_releases.py``, because the document names the Kata version, not the
tarball. Needs Python 3.11 or later, ``zstd`` and ``tar``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import sys
import tarfile
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kata_releases import KATA_RELEASES  # noqa: E402
import production_promotion  # noqa: E402
import release_measurements  # noqa: E402

MAX_CMDLINE = production_promotion.MAX_KERNEL_CMDLINE
MAX_DOWNLOAD = 2 * 1024 * 1024 * 1024
_HEX64 = re.compile(r"[0-9a-f]{64}")
_HEX96 = re.compile(r"[0-9a-f]{96}")
_TOOL_SOURCE = re.compile(r"https://pypi\.org/project/sev-snp-measure/([0-9]+(?:\.[0-9]+){1,3})/")


def cmdline_sha256(cmdline: str) -> str:
    """SHA-256 of the command line and its NUL, as SNP measures it."""
    return production_promotion.kernel_cmdline_sha256(cmdline)


def published_cmdline(document: dict) -> str:
    """The command line the document publishes, checked against its hash."""
    guest = document["snp"]["guest"]
    if "kernel_cmdline" not in guest:
        raise ValueError("the document publishes no snp.guest.kernel_cmdline: pass --kernel-cmdline")
    production_promotion.check_kernel_cmdline(document)
    return guest["kernel_cmdline"]


def _digest(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.startswith("sha256:") or _HEX64.fullmatch(value[7:]) is None:
        raise ValueError(f"the document's {name} is not a sha256: digest")
    return value[7:]


def pinned_release(version: object) -> dict:
    release = KATA_RELEASES.get(version)
    if release is None:
        raise ValueError(f"no pinned Kata release for kata_version {version!r}")
    return release


def release_for(document: dict) -> dict:
    return pinned_release(document["snp"]["guest"].get("kata_version"))


def candidate_versions(document: dict, *, image_ref: str, host_data: str) -> list[str]:
    """The pinned versions the candidate was measured on, beside the current one."""
    current = document["snp"]["launch_measurement"].get("sha384")
    measured = {
        entry["measurement"] for entry in release_measurements.accepted_release_entries(document)
        if entry["image_ref"] == image_ref and entry["host_data"] == host_data
    }
    return sorted(
        version for version, release in KATA_RELEASES.items()
        if release["launch_measurement"] in measured - {current}
    )


def tool_release(document: dict) -> tuple[str, str]:
    launch = document["snp"]["launch_measurement"]
    if launch.get("tool") != "sev-snp-measure":
        raise ValueError("the document's measurement tool is not sev-snp-measure")
    match = _TOOL_SOURCE.fullmatch(str(launch.get("tool_source", "")))
    if match is None:
        raise ValueError("the document's tool_source is not a PyPI sev-snp-measure release")
    return "sev-snp-measure", match.group(1)


def build_update(document: dict, *, measurement: str, cmdline: str) -> dict:
    guest, launch = document["snp"]["guest"], document["snp"]["launch_measurement"]
    if not isinstance(measurement, str) or _HEX96.fullmatch(measurement) is None:
        raise ValueError("the recomputed measurement is not 96 lowercase hex characters")
    return production_promotion._validated_guest_update({
        "kata_version": guest.get("kata_version"),
        "launch_measurement": measurement,
        "kernel_cmdline": cmdline,
        "kernel_cmdline_sha256": cmdline_sha256(cmdline),
        "firmware_sha256": _digest(guest.get("firmware_sha256"), "firmware_sha256"),
        "kernel_sha256": _digest(guest.get("kernel_sha256"), "kernel_sha256"),
        "vcpus": guest.get("effective_vcpus"),
        "vcpu_type": guest.get("cpu_family"),
        "tool_artifact_sha256": _digest(launch.get("tool_artifact_sha256"), "tool_artifact_sha256"),
    })


def build_pinned_update(document: dict, version: str, *, measurement: str) -> dict:
    """The recomputation of a pinned release; it must give the pinned value."""
    release = pinned_release(version)
    if measurement != release["launch_measurement"]:
        raise ValueError(
            f"Kata {version} gives launch measurement {measurement}, "
            f"not the pinned {release['launch_measurement']}"
        )
    return production_promotion._validated_guest_update({
        "kata_version": version,
        "launch_measurement": measurement,
        "kernel_cmdline_sha256": cmdline_sha256(release["kernel_cmdline"]),
        "tool_artifact_sha256": _digest(
            document["snp"]["launch_measurement"].get("tool_artifact_sha256"), "tool_artifact_sha256"),
        **{name: release[name] for name in ("kernel_cmdline", "firmware_sha256", "kernel_sha256", "vcpus", "vcpu_type")},
    })


def require_sha256(path: Path, expected: str, what: str) -> None:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    if digest.hexdigest() != expected:
        raise ValueError(f"{what} has SHA-256 {digest.hexdigest()}, not {expected}")


def _context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    return context


def download(url: str, destination: Path) -> Path:
    if not url.startswith("https://"):
        raise ValueError(f"refusing a non-HTTPS download: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "kubetee-recompute-snp-launch"})
    size = 0
    with urllib.request.urlopen(request, context=_context(), timeout=120) as response, destination.open("wb") as out:
        for block in iter(lambda: response.read(1 << 20), b""):
            size += len(block)
            if size > MAX_DOWNLOAD:
                raise ValueError(f"{url} is larger than {MAX_DOWNLOAD} bytes")
            out.write(block)
    return destination


def tool_artifact_url(document: dict) -> str:
    name, version = tool_release(document)
    expected = _digest(document["snp"]["launch_measurement"].get("tool_artifact_sha256"), "tool_artifact_sha256")
    request = urllib.request.Request(f"https://pypi.org/pypi/{name}/{version}/json")
    with urllib.request.urlopen(request, context=_context(), timeout=60) as response:
        files = json.load(response).get("urls", [])
    matches = [entry["url"] for entry in files if entry.get("digests", {}).get("sha256") == expected]
    if len(matches) != 1:
        raise ValueError(f"PyPI lists no single {name} {version} artifact with SHA-256 {expected}")
    return matches[0]


def extract(tarball: Path, members: list[str], destination: Path) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    unzstd = subprocess.Popen(["zstd", "-dc", "--", str(tarball)], stdout=subprocess.PIPE)
    if unzstd.stdout is None:
        raise ValueError("zstd did not open its output pipe")
    untar = subprocess.run(["tar", "-xf", "-", "-C", str(destination), "--", *members], stdin=unzstd.stdout)
    unzstd.stdout.close()
    if unzstd.wait() != 0 or untar.returncode != 0:
        raise ValueError("the Kata release did not extract the firmware and kernel")
    return [destination / member for member in members]


TOOL_PACKAGE = "sevsnpmeasure"
MAX_TOOL_SOURCE = 16 * 1024 * 1024
# Runs the tool's command line entry point from the unpacked source. With -I
# the interpreter ignores the environment, the user site and the current
# directory, so the only code beside the standard library is that source.
_RUN_TOOL = (
    "import sys; sys.path.insert(0, sys.argv.pop(1)); "
    "from sevsnpmeasure.cli import main; sys.exit(main())"
)


def unpack_tool(artifact: Path, destination: Path) -> Path:
    """Unpack the hash-checked source archive and return its source directory.

    Nothing is built or installed, so no build tool or dependency that no
    digest pins takes part: the tool's SNP path needs only the standard
    library. Only regular files and directories inside the archive's own tree
    are written.
    """
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    root = destination.resolve()
    written = 0
    with tarfile.open(artifact, "r:gz") as archive:
        for member in archive:
            target = (root / member.name).resolve()
            if target != root and root not in target.parents:
                raise ValueError(f"the sev-snp-measure artifact has a member outside its tree: {member.name}")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                raise ValueError(f"the sev-snp-measure artifact has a member that is not a plain file: {member.name}")
            written += member.size
            if written > MAX_TOOL_SOURCE:
                raise ValueError(f"the sev-snp-measure artifact unpacks to more than {MAX_TOOL_SOURCE} bytes")
            source = archive.extractfile(member)
            if source is None:
                raise ValueError(f"the sev-snp-measure artifact member cannot be read: {member.name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read())
    sources = [path for path in sorted(root.iterdir()) if (path / TOOL_PACKAGE / "cli.py").is_file()]
    if len(sources) != 1:
        raise ValueError(f"the sev-snp-measure artifact is not a source archive with one {TOOL_PACKAGE} package")
    return sources[0]


def measure(tool: Path, firmware: Path, kernel: Path, cmdline: str, *, vcpus: int, vcpu_type: str) -> str:
    """Run the unpacked tool source ``tool`` and return the measurement."""
    argv = [
        sys.executable, "-I", "-c", _RUN_TOOL, str(tool),
        "--mode", "snp", "--vcpus", str(vcpus), "--vcpu-type", vcpu_type,
        "--ovmf", str(firmware), "--kernel", str(kernel), "--append", cmdline,
        "--output-format", "hex",
    ]
    result = subprocess.run(argv, capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise ValueError(f"sev-snp-measure failed: {result.stderr.strip()[-300:]}")
    measurement = result.stdout.rstrip("\n")
    if _HEX96.fullmatch(measurement) is None:
        raise ValueError("sev-snp-measure did not print exactly one 96-hex measurement")
    return measurement


def recompute(document: dict, release: dict, args: argparse.Namespace, *, firmware_sha256: str,
              kernel_sha256: str, vcpus: int, vcpu_type: str, cmdline: str) -> str:
    """Measure one guest from the hash-checked release archive and tool."""
    work = args.work_dir
    work.mkdir(parents=True, exist_ok=True)
    tarball = args.kata_tarball or download(release["url"], work / release["url"].rsplit("/", 1)[1])
    require_sha256(tarball, release["sha256"], "the Kata release tarball")
    firmware, kernel = extract(tarball, [release["firmware"], release["kernel"]], work / "kata")
    require_sha256(firmware, firmware_sha256, "the SNP firmware")
    require_sha256(kernel, kernel_sha256, "the guest kernel")
    if args.tool_artifact is not None:
        artifact = args.tool_artifact
    else:
        url = tool_artifact_url(document)
        artifact = download(url, work / url.rsplit("/", 1)[1])
    launch = document["snp"]["launch_measurement"]
    require_sha256(artifact, _digest(launch.get("tool_artifact_sha256"), "tool_artifact_sha256"),
                   "the sev-snp-measure artifact")
    return measure(unpack_tool(artifact, work / "tool"), firmware, kernel, cmdline,
                   vcpus=vcpus, vcpu_type=vcpu_type)


def recompute_pinned(document: dict, version: str, args: argparse.Namespace) -> dict:
    release = pinned_release(version)
    return build_pinned_update(document, version, measurement=recompute(
        document, release, args,
        **{name: release[name] for name in ("firmware_sha256", "kernel_sha256", "vcpus", "vcpu_type")},
        cmdline=release["kernel_cmdline"],
    ))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--document", type=Path, required=True)
    parser.add_argument("--kernel-cmdline", help="default: the command line the document publishes")
    parser.add_argument("--kata-version", help="recompute this pinned Kata release instead")
    parser.add_argument("--candidate-image-ref", help="recompute the pinned releases this candidate was measured on")
    parser.add_argument("--candidate-host-data", help="the candidate's 64-hex host_data")
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="write the recomputation for the promotion here")
    parser.add_argument("--kata-tarball", type=Path, help="a local copy of the release tarball (still hash-checked)")
    parser.add_argument("--tool-artifact", type=Path, help="a local copy of the tool artifact (still hash-checked)")
    args = parser.parse_args()
    if (args.candidate_image_ref is None) != (args.candidate_host_data is None):
        parser.error("--candidate-image-ref and --candidate-host-data go together")
    if sum(value is not None for value in (args.kernel_cmdline, args.kata_version, args.candidate_image_ref)) > 1:
        parser.error("name one of --kernel-cmdline, --kata-version and --candidate-image-ref")
    pinned = args.kata_version is not None or args.candidate_image_ref is not None
    try:
        document = json.loads(args.document.read_text())
        guest, launch = document["snp"]["guest"], document["snp"]["launch_measurement"]
        if pinned:
            versions = [args.kata_version] if args.kata_version is not None else candidate_versions(
                document, image_ref=args.candidate_image_ref, host_data=args.candidate_host_data)
            result = [recompute_pinned(document, version, args) for version in versions]
        else:
            # An empty value is a mistake of the caller, never a request for the default.
            cmdline = published_cmdline(document) if args.kernel_cmdline is None else args.kernel_cmdline
            cmdline_sha256(cmdline)
            measurement = recompute(
                document, release_for(document), args,
                firmware_sha256=_digest(guest.get("firmware_sha256"), "firmware_sha256"),
                kernel_sha256=_digest(guest.get("kernel_sha256"), "kernel_sha256"),
                vcpus=guest.get("effective_vcpus"), vcpu_type=guest.get("cpu_family"), cmdline=cmdline,
            )
            result = build_update(document, measurement=measurement, cmdline=cmdline)
            if args.kernel_cmdline is None and measurement != launch.get("sha384"):
                raise ValueError(
                    f"the published command line gives launch measurement {measurement}, "
                    f"not the document's {launch.get('sha384')}"
                )
    except (Exception, SystemExit) as exc:
        print(f"RECOMPUTATION REFUSED: {exc}", file=sys.stderr)
        return 1
    if args.output is not None:
        args.output.write_text(json.dumps(result, sort_keys=True) + "\n")
    if pinned and not result:
        print("NOTHING TO RECOMPUTE: the candidate was measured on no other pinned Kata release")
        return 0
    print("RECOMPUTED: " + json.dumps(result, sort_keys=True))
    if pinned:
        for update in result:
            print(f"MATCH: Kata {update['kata_version']} gives its pinned launch measurement "
                  f"{update['launch_measurement']}")
    elif args.kernel_cmdline is None:
        print(f"MATCH: the published command line reproduces snp.launch_measurement.sha384 {launch.get('sha384')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
