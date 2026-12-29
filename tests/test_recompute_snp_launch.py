"""Recomputation of an SNP launch measurement for a new kernel command line."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import kata_releases  # noqa: E402
import production_promotion  # noqa: E402

SCRIPT = ROOT / "scripts" / "recompute-snp-launch.py"
spec = importlib.util.spec_from_file_location("recompute_snp_launch_test_subject", SCRIPT)
recompute = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = recompute
spec.loader.exec_module(recompute)

LIVE = json.loads((ROOT / "public/.well-known/tee-measurements.json").read_text())

# Computed independently with: printf 'console=hvc0\0' | shasum -a 256
CONSOLE_WITH_NUL_SHA256 = "0a0015416b442243f76541c2464fc551b922b1b15b69d8c98443b53f9febf10f"
MEASUREMENT = "16" * 48


def test_the_command_line_hash_covers_the_terminating_nul():
    assert recompute.cmdline_sha256("console=hvc0") == CONSOLE_WITH_NUL_SHA256
    assert recompute.cmdline_sha256("console=hvc0") != hashlib.sha256(b"console=hvc0").hexdigest()


@pytest.mark.parametrize("cmdline", ["", "a\nb", "a\x00b", "a\tb", "caf\u00e9", "a\x7fb", "x" * 2048])
def test_a_command_line_the_kernel_would_not_take_is_refused(cmdline):
    with pytest.raises(ValueError, match="kernel command line"):
        recompute.cmdline_sha256(cmdline)


def test_the_longest_command_line_fits_with_its_nul():
    assert len(recompute.cmdline_sha256("x" * 2047)) == 64


# The digest GitHub publishes for each release's archive, and its tag's commit.
OFFICIAL = {
    "4.4.0": ("ccbc0cbc591089d0c57012b78da64b23ef43e0bac0f869dc7bfebe8588c33986",
              "f9cbda4d235b345340bf461e4aaba8c89e841d8d"),
    "4.5.0": ("959bbddf993cfb1d6ea2be6f1247f580d0ce6a27e6e1f63a9622b0cb751e10ad",
              "9320643bebdd1a668e3924dca2763521047f418c"),
}


def test_every_kata_release_is_pinned_as_a_whole():
    assert set(kata_releases.KATA_RELEASES) == set(OFFICIAL)
    for version, release in kata_releases.KATA_RELEASES.items():
        assert set(release) == {
            "commit", "url", "sha256", "firmware", "firmware_sha256", "kernel", "kernel_sha256",
            "vcpus", "vcpu_type", "kernel_cmdline", "launch_measurement",
        }, version
        assert (release["sha256"], release["commit"]) == OFFICIAL[version]
        assert release["url"] == (
            f"https://github.com/kata-containers/kata-containers/releases/download/{version}/"
            f"kata-static-{version}-amd64.tar.zst"
        )
        production_promotion.check_publishable_kernel_cmdline(release["kernel_cmdline"])
    # The live reports tell the versions apart, so no two may share a value.
    measurements = [release["launch_measurement"] for release in kata_releases.KATA_RELEASES.values()]
    assert len(set(measurements)) == len(measurements)


def test_the_live_document_describes_a_pinned_release():
    guest = LIVE["snp"]["guest"]
    release = recompute.release_for(LIVE)
    assert guest["kata_commit"] == release["commit"]
    assert guest["firmware_sha256"] == "sha256:" + release["firmware_sha256"]
    assert guest["kernel_sha256"] == "sha256:" + release["kernel_sha256"]
    assert guest["cpu_family"] == release["vcpu_type"]
    # A changed kernel parameter gives another measurement on the same version.
    if LIVE["snp"]["launch_measurement"]["sha384"] == release["launch_measurement"]:
        assert guest["effective_vcpus"] == release["vcpus"]
        assert guest["kernel_cmdline_sha256"] == "sha256:" + recompute.cmdline_sha256(release["kernel_cmdline"])


def test_the_schema_takes_the_cpu_model_of_every_pinned_release_and_no_other():
    schema = json.loads((ROOT / "public/.well-known/tee-measurements.schema.json").read_text())
    models = json.dumps(schema["properties"]["snp"]["properties"]["guest"]["properties"]["cpu_family"])
    assert sorted(json.loads(models)["enum"]) == sorted(
        {release["vcpu_type"] for release in kata_releases.KATA_RELEASES.values()}
    )


def test_a_kata_version_without_a_pin_is_refused():
    other = deepcopy(LIVE)
    other["snp"]["guest"]["kata_version"] = "9.9.9"
    with pytest.raises(ValueError, match="no pinned Kata release"):
        recompute.release_for(other)


def test_the_tool_is_the_one_the_document_names():
    assert recompute.tool_release(LIVE) == ("sev-snp-measure", "0.0.13")
    other = deepcopy(LIVE)
    other["snp"]["launch_measurement"]["tool"] = "something-else"
    with pytest.raises(ValueError, match="sev-snp-measure"):
        recompute.tool_release(other)
    other = deepcopy(LIVE)
    other["snp"]["launch_measurement"]["tool_source"] = "https://example.invalid/sev-snp-measure/0.0.13/"
    with pytest.raises(ValueError, match="tool_source"):
        recompute.tool_release(other)


def test_the_recomputation_names_exactly_what_the_promotion_checks():
    update = recompute.build_update(LIVE, measurement=MEASUREMENT, cmdline="console=hvc0")
    assert set(update) == production_promotion.GUEST_UPDATE_FIELDS
    assert production_promotion._validated_guest_update(update) == update
    guest, launch = LIVE["snp"]["guest"], LIVE["snp"]["launch_measurement"]
    assert update == {
        "kata_version": guest["kata_version"],
        "launch_measurement": MEASUREMENT,
        "kernel_cmdline": "console=hvc0",
        "kernel_cmdline_sha256": CONSOLE_WITH_NUL_SHA256,
        "firmware_sha256": guest["firmware_sha256"].split(":", 1)[1],
        "kernel_sha256": guest["kernel_sha256"].split(":", 1)[1],
        "vcpus": guest["effective_vcpus"],
        "vcpu_type": guest["cpu_family"],
        "tool_artifact_sha256": launch["tool_artifact_sha256"].split(":", 1)[1],
    }


def _completed(stdout, returncode=0, stderr=""):
    return lambda argv, **kwargs: subprocess.CompletedProcess(argv, returncode, stdout=stdout, stderr=stderr)


def test_the_tool_runs_with_exact_arguments_and_its_output_is_parsed_strictly(monkeypatch):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, stdout=MEASUREMENT + "\n", stderr="")

    monkeypatch.setattr(recompute.subprocess, "run", fake_run)
    got = recompute.measure(Path("/t/sev_snp_measure-0.0.13"), Path("/fw.fd"), Path("/vmlinuz"), "console=hvc0",
                            vcpus=9, vcpu_type="EPYC-v4")
    assert got == MEASUREMENT
    argv, kwargs = calls[0]
    # The interpreter that runs this script, isolated from the environment, the
    # user site and the current directory, on the unpacked source alone.
    assert argv[:4] == [sys.executable, "-I", "-c", recompute._RUN_TOOL]
    assert argv[4:] == ["/t/sev_snp_measure-0.0.13", "--mode", "snp", "--vcpus", "9", "--vcpu-type", "EPYC-v4",
                        "--ovmf", "/fw.fd", "--kernel", "/vmlinuz", "--append", "console=hvc0",
                        "--output-format", "hex"]
    assert kwargs.get("shell") in (None, False)
    for output in ("16" * 47 + "\n", "", "XX" * 48 + "\n", (MEASUREMENT + "\n") * 2, "measurement: " + MEASUREMENT):
        monkeypatch.setattr(recompute.subprocess, "run", _completed(output))
        with pytest.raises(ValueError, match="measurement"):
            recompute.measure(Path("/t"), Path("/f"), Path("/k"), "console=hvc0", vcpus=9, vcpu_type="EPYC-v4")
    monkeypatch.setattr(recompute.subprocess, "run", _completed("", returncode=2, stderr="boom"))
    with pytest.raises(ValueError, match="sev-snp-measure failed"):
        recompute.measure(Path("/t"), Path("/f"), Path("/k"), "console=hvc0", vcpus=9, vcpu_type="EPYC-v4")


def test_an_artifact_with_another_digest_is_refused(tmp_path):
    artifact = tmp_path / "artifact"
    artifact.write_bytes(b"not the release")
    with pytest.raises(ValueError, match="SHA-256"):
        recompute.require_sha256(artifact, "00" * 32, "Kata release")
    recompute.require_sha256(artifact, hashlib.sha256(b"not the release").hexdigest(), "Kata release")


def _source_archive(path, members):
    """A gzip tar like the tool's source archive; members are (name, content or TarInfo)."""
    with tarfile.open(path, "w:gz") as archive:
        for name, content in members:
            if isinstance(content, tarfile.TarInfo):
                archive.addfile(content)
                continue
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return path


TOOL_SOURCE = [
    ("sev_snp_measure-0.0.13/pyproject.toml", b'[build-system]\nrequires = ["setuptools>=42"]\n'),
    ("sev_snp_measure-0.0.13/sevsnpmeasure/__init__.py", b""),
    ("sev_snp_measure-0.0.13/sevsnpmeasure/cli.py",
     b"import sys\n\n\ndef main():\n    print('16' * 48)\n    print(' '.join(sys.argv[1:]), file=sys.stderr)\n    return 0\n"),
]


def test_the_tool_runs_from_its_hash_checked_source_and_nothing_is_built(monkeypatch, tmp_path):
    # The archive the document names is the code that runs. No virtual
    # environment, no pip, no build backend: nothing a digest does not pin.
    archive = _source_archive(tmp_path / "sev_snp_measure-0.0.13.tar.gz", TOOL_SOURCE)
    real_run = subprocess.run
    monkeypatch.setattr(recompute.subprocess, "run", lambda *args, **kwargs: pytest.fail("nothing may run to unpack"))
    tool = recompute.unpack_tool(archive, tmp_path / "tool")
    assert tool == (tmp_path / "tool").resolve() / "sev_snp_measure-0.0.13"
    assert (tool / "sevsnpmeasure" / "cli.py").is_file()
    source = SCRIPT.read_text()
    assert '"pip"' not in source and '"venv"' not in source and "setuptools" not in source

    # The unpacked source really runs, with exactly the tool's arguments.
    monkeypatch.setattr(recompute.subprocess, "run", real_run)
    assert recompute.measure(tool, Path("/fw.fd"), Path("/vmlinuz"), "console=hvc0 quiet",
                             vcpus=9, vcpu_type="EPYC-v4") == MEASUREMENT

    # Unpacking again replaces what was there.
    (tool / "sevsnpmeasure" / "extra.py").write_text("raise SystemExit(1)\n")
    recompute.unpack_tool(archive, tmp_path / "tool")
    assert not (tool / "sevsnpmeasure" / "extra.py").exists()


def _link(name, target, kind):
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = target
    return info


@pytest.mark.parametrize("extra, message", [
    ([("../escape.py", b"x = 1\n")], "outside its tree"),
    ([("/absolute.py", b"x = 1\n")], "outside its tree"),
    ([("sev_snp_measure-0.0.13/link", _link("sev_snp_measure-0.0.13/link", "/etc/passwd", tarfile.SYMTYPE))],
     "not a plain file"),
    ([("sev_snp_measure-0.0.13/hard", _link("sev_snp_measure-0.0.13/hard", "sev_snp_measure-0.0.13/pyproject.toml",
                                            tarfile.LNKTYPE))], "not a plain file"),
    ([("other-1.0/sevsnpmeasure/cli.py", b"")], "one sevsnpmeasure package"),
])
def test_an_archive_that_is_not_a_plain_source_tree_is_refused(tmp_path, extra, message):
    archive = _source_archive(tmp_path / "tool.tar.gz", TOOL_SOURCE + extra)
    with pytest.raises(ValueError, match=message):
        recompute.unpack_tool(archive, tmp_path / "tool")
    assert not (tmp_path / "escape.py").exists()


def test_an_archive_without_the_tool_package_is_refused(tmp_path):
    archive = _source_archive(tmp_path / "tool.tar.gz", TOOL_SOURCE[:1])
    with pytest.raises(ValueError, match="one sevsnpmeasure package"):
        recompute.unpack_tool(archive, tmp_path / "tool")


def _with_cmdline(cmdline, *, published=True, measurement=MEASUREMENT):
    """The live document, committed to a test command line and measurement."""
    document = deepcopy(LIVE)
    guest = document["snp"]["guest"]
    guest["kernel_cmdline_sha256"] = "sha256:" + recompute.cmdline_sha256(cmdline)
    guest["kernel_cmdline_terminator"] = "nul"
    guest.pop("kernel_cmdline", None)
    if published:
        guest["kernel_cmdline"] = cmdline
    document["snp"]["launch_measurement"]["sha384"] = measurement
    return document


def test_the_published_command_line_is_read_only_when_it_matches_its_hash():
    assert recompute.published_cmdline(_with_cmdline("console=hvc0")) == "console=hvc0"
    with pytest.raises(ValueError, match="publishes no snp.guest.kernel_cmdline"):
        recompute.published_cmdline(_with_cmdline("console=hvc0", published=False))
    other = _with_cmdline("console=hvc0")
    other["snp"]["guest"]["kernel_cmdline"] = "console=hvc0 init=/bin/sh"
    with pytest.raises(ValueError, match="does not hash"):
        recompute.published_cmdline(other)
    other = _with_cmdline("console=hvc0")
    other["snp"]["guest"]["kernel_cmdline_terminator"] = "none"
    with pytest.raises(ValueError, match="terminating NUL"):
        recompute.published_cmdline(other)


def _run_main(monkeypatch, tmp_path, document, *arguments, measured=MEASUREMENT):
    """Run the CLI with the downloads and the tool replaced; return (status, measured command lines)."""
    path = tmp_path / "document.json"
    path.write_text(json.dumps(document))
    seen = []
    monkeypatch.setattr(recompute, "download", lambda url, destination: destination)
    monkeypatch.setattr(recompute, "tool_artifact_url", lambda document: "https://example.invalid/tool.tar.gz")
    monkeypatch.setattr(recompute, "require_sha256", lambda *args, **kwargs: None)
    monkeypatch.setattr(recompute, "extract", lambda *args, **kwargs: [tmp_path / "firmware", tmp_path / "kernel"])
    monkeypatch.setattr(recompute, "unpack_tool", lambda artifact, destination: tmp_path / "tool-source")

    def fake_measure(tool, firmware, kernel, cmdline, **kwargs):
        seen.append((cmdline, kwargs))
        return measured

    monkeypatch.setattr(recompute, "measure", fake_measure)
    monkeypatch.setattr(sys, "argv", [
        "recompute-snp-launch.py", "--document", str(path), "--work-dir", str(tmp_path / "work"), *arguments,
    ])
    return recompute.main(), seen


def test_without_a_command_line_the_published_one_is_measured_and_must_reproduce_the_document(
    monkeypatch, tmp_path, capsys,
):
    document = _with_cmdline("console=hvc0 root=/dev/vda1")
    status, seen = _run_main(monkeypatch, tmp_path, document)
    assert status == 0
    assert seen == [("console=hvc0 root=/dev/vda1", {
        "vcpus": document["snp"]["guest"]["effective_vcpus"],
        "vcpu_type": document["snp"]["guest"]["cpu_family"],
    })]
    output = capsys.readouterr().out
    assert "MATCH: the published command line reproduces snp.launch_measurement.sha384 " + MEASUREMENT in output

    # Another measurement than the signed one is a failure, not a new value.
    status, _ = _run_main(monkeypatch, tmp_path, document, measured="17" * 48)
    assert status == 1
    captured = capsys.readouterr()
    assert "MATCH" not in captured.out
    assert "not the document's " + MEASUREMENT in captured.err


def test_without_a_command_line_a_document_that_publishes_none_is_refused(monkeypatch, tmp_path, capsys):
    status, seen = _run_main(monkeypatch, tmp_path, _with_cmdline("console=hvc0", published=False))
    assert status == 1 and seen == []
    assert "pass --kernel-cmdline" in capsys.readouterr().err


def test_an_empty_command_line_is_refused_and_never_replaced_by_the_published_one(monkeypatch, tmp_path):
    status, seen = _run_main(monkeypatch, tmp_path, _with_cmdline("console=hvc0"), "--kernel-cmdline", "")
    assert status == 1 and seen == []


def test_a_given_command_line_is_measured_and_written_for_the_promotion(monkeypatch, tmp_path, capsys):
    # The promotion's own path: a new command line may give a new measurement.
    document = _with_cmdline("console=hvc0")
    status, seen = _run_main(
        monkeypatch, tmp_path, document,
        "--kernel-cmdline", "console=hvc0 quiet", "--output", str(tmp_path / "update.json"),
        measured="17" * 48,
    )
    assert status == 0
    assert [cmdline for cmdline, _ in seen] == ["console=hvc0 quiet"]
    update = json.loads((tmp_path / "update.json").read_text())
    assert update["kernel_cmdline"] == "console=hvc0 quiet"
    assert update["kernel_cmdline_sha256"] == recompute.cmdline_sha256("console=hvc0 quiet")
    assert update["launch_measurement"] == "17" * 48
    assert set(update) == production_promotion.GUEST_UPDATE_FIELDS
    assert "MATCH" not in capsys.readouterr().out


IMAGE = "ghcr.io/kubetee-ai/litellm-database:0.0.0-test.9@sha256:" + "09" * 32
HOST_DATA = "0a" * 32


def _with_candidate(current, *measured):
    """A document on Kata ``current`` whose candidate was measured on ``measured``."""
    document = deepcopy(LIVE)
    release = kata_releases.KATA_RELEASES[current]
    document["snp"]["launch_measurement"]["sha384"] = release["launch_measurement"]
    document["snp"]["guest"].update(kata_version=current, effective_vcpus=release["vcpus"])
    values = [kata_releases.KATA_RELEASES[version]["launch_measurement"] if version in kata_releases.KATA_RELEASES
              else version for version in measured]
    document["release_measurements"] += [{
        "image_ref": IMAGE, "measurement": value, "host_data": HOST_DATA,
        "measured_at": "2026-12-29T00:00:00Z", "pods": ["s-a", "s-b", "s-c"],
    } for value in values]
    return document


CANDIDATE = ("--candidate-image-ref", IMAGE, "--candidate-host-data", HOST_DATA)


@pytest.mark.parametrize("current, measured, wanted", [
    ("4.4.0", ["4.5.0"], ["4.5.0"]),
    # A rollback goes the same way back.
    ("4.5.0", ["4.4.0"], ["4.4.0"]),
    # Measured before and after the upgrade: the live pods decide later.
    ("4.4.0", ["4.4.0", "4.5.0"], ["4.5.0"]),
    # An ordinary release, or a value no pin explains: nothing to recompute.
    ("4.4.0", ["4.4.0"], []),
    ("4.4.0", ["17" * 48], []),
    ("4.4.0", [], []),
])
def test_the_candidates_signed_entries_name_the_releases_to_recompute(
    monkeypatch, tmp_path, current, measured, wanted,
):
    document = _with_candidate(current, *measured)
    value = kata_releases.KATA_RELEASES[wanted[0]]["launch_measurement"] if wanted else MEASUREMENT
    status, seen = _run_main(monkeypatch, tmp_path, document, *CANDIDATE,
                             "--output", str(tmp_path / "updates.json"), measured=value)
    assert status == 0
    updates = json.loads((tmp_path / "updates.json").read_text())
    assert [update["kata_version"] for update in updates] == wanted
    # Nothing is downloaded or measured for an ordinary release.
    assert len(seen) == len(wanted)
    for update, (cmdline, kwargs) in zip(updates, seen):
        release = kata_releases.KATA_RELEASES[update["kata_version"]]
        assert cmdline == release["kernel_cmdline"]
        assert kwargs == {"vcpus": release["vcpus"], "vcpu_type": release["vcpu_type"]}
        assert production_promotion._validated_guest_update(update) == update


def test_the_current_release_that_restarted_on_another_kata_version_names_that_version():
    document = _with_candidate("4.4.0", "4.4.0", "4.5.0")
    document["provenance"]["image_ref"] = IMAGE
    document["snp"]["host_data"]["sha384_uncompressed_initdata_toml_prefix32"] = HOST_DATA
    assert recompute.candidate_versions(document, image_ref=IMAGE, host_data=HOST_DATA) == ["4.5.0"]


@pytest.mark.parametrize("version", sorted(kata_releases.KATA_RELEASES))
def test_a_recomputed_value_that_only_ends_differently_from_the_pinned_one_is_refused(version):
    pinned = kata_releases.KATA_RELEASES[version]["launch_measurement"]
    assert recompute.build_pinned_update(LIVE, version, measurement=pinned)["launch_measurement"] == pinned
    for other in (pinned[:-1] + ("0" if pinned[-1] != "0" else "1"), pinned[:12] + "0" * 84):
        with pytest.raises(ValueError, match="not the pinned"):
            recompute.build_pinned_update(LIVE, version, measurement=other)


@pytest.mark.parametrize("other", [{"host_data": "0b" * 32}, {"image_ref": IMAGE.replace("test.9", "test.8")}])
def test_an_entry_of_another_release_names_nothing_to_recompute(other):
    document = _with_candidate("4.4.0", "4.5.0")
    document["release_measurements"][-1].update(other)
    assert recompute.candidate_versions(document, image_ref=IMAGE, host_data=HOST_DATA) == []


def test_a_pinned_release_is_recomputed_from_its_own_archive_firmware_and_kernel(monkeypatch, tmp_path):
    release = kata_releases.KATA_RELEASES["4.5.0"]
    checked, extracted = [], []
    path = tmp_path / "document.json"
    path.write_text(json.dumps(_with_candidate("4.4.0")))
    monkeypatch.setattr(recompute, "download", lambda url, destination: destination)
    monkeypatch.setattr(recompute, "tool_artifact_url", lambda document: "https://example.invalid/tool.tar.gz")
    monkeypatch.setattr(recompute, "require_sha256", lambda file, expected, what: checked.append((what, expected)))
    monkeypatch.setattr(recompute, "extract", lambda tarball, members, destination: extracted.append(
        (tarball.name, members)) or [tmp_path / "firmware", tmp_path / "kernel"])
    monkeypatch.setattr(recompute, "unpack_tool", lambda artifact, destination: tmp_path / "tool-source")
    monkeypatch.setattr(recompute, "measure", lambda *args, **kwargs: release["launch_measurement"])
    monkeypatch.setattr(sys, "argv", ["recompute-snp-launch.py", "--document", str(path),
                                      "--work-dir", str(tmp_path / "work"), "--kata-version", "4.5.0"])
    assert recompute.main() == 0
    assert extracted == [("kata-static-4.5.0-amd64.tar.zst", [release["firmware"], release["kernel"]])]
    assert checked == [
        ("the Kata release tarball", release["sha256"]),
        ("the SNP firmware", release["firmware_sha256"]),
        ("the guest kernel", release["kernel_sha256"]),
        ("the sev-snp-measure artifact", LIVE["snp"]["launch_measurement"]["tool_artifact_sha256"].split(":", 1)[1]),
    ]


def test_a_pinned_release_that_gives_another_measurement_is_refused(monkeypatch, tmp_path, capsys):
    status, _ = _run_main(monkeypatch, tmp_path, _with_candidate("4.4.0", "4.5.0"), *CANDIDATE,
                          "--output", str(tmp_path / "updates.json"), measured="17" * 48)
    assert status == 1
    assert not (tmp_path / "updates.json").exists()
    assert "not the pinned" in capsys.readouterr().err
    status, seen = _run_main(monkeypatch, tmp_path, _with_candidate("4.4.0"), "--kata-version", "4.6.0")
    assert status == 1 and seen == []
    assert "no pinned Kata release" in capsys.readouterr().err


@pytest.mark.parametrize("arguments", [
    CANDIDATE[:2],
    CANDIDATE[2:],
    (*CANDIDATE, "--kernel-cmdline", "console=hvc0"),
    (*CANDIDATE, "--kata-version", "4.5.0"),
    ("--kata-version", "4.5.0", "--kernel-cmdline", "console=hvc0"),
])
def test_only_one_source_of_the_guest_is_taken(monkeypatch, tmp_path, arguments):
    with pytest.raises(SystemExit):
        _run_main(monkeypatch, tmp_path, _with_candidate("4.4.0", "4.5.0"), *arguments)


def test_ci_recomputes_every_pinned_release_from_the_official_archive():
    import yaml
    workflow = yaml.safe_load((ROOT / ".github/workflows/recompute-kata-releases.yml").read_text())
    triggers = workflow.get("on", workflow.get(True))
    assert set(triggers) == {"pull_request"}
    # The script itself and everything of this repository that it imports.
    assert set(triggers["pull_request"]["paths"]) == {
        ".github/workflows/recompute-kata-releases.yml",
        "scripts/gateway_configs.py",
        "scripts/kata_releases.py",
        "scripts/production_promotion.py",
        "scripts/recompute-snp-launch.py",
        "scripts/release_measurements.py",
    }
    local = {path.stem for path in (ROOT / "scripts").glob("*.py")}
    imported, unread = set(), ["recompute-snp-launch"]
    while unread:
        name = unread.pop()
        imported.add(name)
        found = re.findall(r"^\s*(?:import|from) (\w+)", (ROOT / "scripts" / f"{name}.py").read_text(), re.M)
        unread += [module for module in found if module in local and module not in imported]
    assert {f"scripts/{name}.py" for name in imported} <= set(triggers["pull_request"]["paths"])
    assert workflow["permissions"] == {"contents": "read"}
    job = workflow["jobs"]["recompute"]
    assert sorted(job["strategy"]["matrix"]["kata_version"]) == sorted(kata_releases.KATA_RELEASES)
    assert "environment" not in job and "secrets." not in yaml.safe_dump(workflow)
    assert '--kata-version "$KATA_VERSION"' in job["steps"][-1]["run"]
