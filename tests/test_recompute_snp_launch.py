"""Recomputation of an SNP launch measurement for a new kernel command line."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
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


def test_the_release_is_pinned_for_the_kata_version_the_document_names():
    release = recompute.release_for(LIVE)
    assert release["url"] == (
        "https://github.com/kata-containers/kata-containers/releases/download/4.4.0/"
        "kata-static-4.4.0-amd64.tar.zst"
    )
    assert release["sha256"] == "ccbc0cbc591089d0c57012b78da64b23ef43e0bac0f869dc7bfebe8588c33986"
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
        "launch_measurement": MEASUREMENT,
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
    got = recompute.measure(Path("/t/sev-snp-measure"), Path("/fw.fd"), Path("/vmlinuz"), "console=hvc0",
                            vcpus=9, vcpu_type="EPYC-v4")
    assert got == MEASUREMENT
    argv, kwargs = calls[0]
    assert argv == ["/t/sev-snp-measure", "--mode", "snp", "--vcpus", "9", "--vcpu-type", "EPYC-v4",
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


def test_the_tool_installs_without_unpinned_dependencies(monkeypatch, tmp_path):
    # The SNP path of sev-snp-measure needs only the standard library; its
    # declared cryptography dependency would be an input no digest pins.
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(recompute.subprocess, "run", fake_run)
    tool = recompute.install_tool(tmp_path / "sev_snp_measure-0.0.13.tar.gz", tmp_path / "venv")
    installs = [argv for argv in calls if "install" in argv]
    assert len(installs) == 1
    assert "--no-deps" in installs[0]
    assert installs[0][-1] == str(tmp_path / "sev_snp_measure-0.0.13.tar.gz")
    assert tool == tmp_path / "venv" / "bin" / "sev-snp-measure"
