#!/usr/bin/env python3
"""Publish the NVIDIA SkillSpector result of the onboarding skill next to the skill index.

Reads the JSON report of the gate scan and writes
public/.well-known/skills/skillspector.json: the scanner and its version, the
gate, the SHA-256 of every scanned file, the date and the result. The gate is
the one the Skills Hub uses, plus the reviewed baseline:

    skillspector scan public/.well-known/skills/kubetee --no-llm \
        --fail-on-findings --fail-on-incomplete --min-coverage 100 \
        --baseline .skillspector-baseline.yaml --format json --output scan.json
    python3 scripts/skill-scan-result.py scan.json

The skill reads this file before it installs anything (its first block, Step 0
and the update script): `version`, `result.gate` ("passed") and `files` are a
contract with every published copy of the skill, so keep those fields.

Run both after every change to the skill (after scripts/sync-skill-index.py).
`--check` only verifies that the published file matches the report and the
files on disk; .github/workflows/skill-scan.yml runs it on every change. A
report that does not pass the gate is refused: nothing is written for it.
"""

import argparse
import datetime
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / "public" / ".well-known" / "skills" / "kubetee"
INDEX = ROOT / "public" / ".well-known" / "skills" / "index.json"
RESULT = ROOT / "public" / ".well-known" / "skills" / "skillspector.json"
REQUIREMENTS = ROOT / "requirements-skill-scan.in"
GATE = "--no-llm --fail-on-findings --fail-on-incomplete --min-coverage 100 --baseline .skillspector-baseline.yaml"
REPO = "https://github.com/KubeTEE-AI/kubetee-website"


def pinned_scanner_version():
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        if line.startswith("skillspector=="):
            return line.split("==", 1)[1].strip()
    sys.exit("requirements-skill-scan.in pins no skillspector version")


def expected(report, date):
    """The result this report stands for, or exit with the reason it does not pass."""
    completeness = report.get("analysis_completeness") or {}
    problems = []
    if report.get("execution_successful") is not True:
        problems.append("the scan did not run to the end")
    if report.get("issues"):
        problems.append("%d active finding(s)" % len(report["issues"]))
    if completeness.get("is_complete") is not True or completeness.get("coverage_percent") != 100.0:
        problems.append("coverage is %s%% (%s)" % (completeness.get("coverage_percent"), completeness.get("status")))
    metadata = report.get("metadata") or {}
    version = metadata.get("skillspector_version")
    if version != pinned_scanner_version():
        problems.append("the report is from SkillSpector %s, not the pinned %s" % (version, pinned_scanner_version()))
    if metadata.get("llm_requested") is not False:
        problems.append("the report is not from a --no-llm scan")
    skill = json.loads(INDEX.read_text(encoding="utf-8"))["skills"][0]
    scanned = sorted(c["path"] for c in report.get("components") or [])
    missing = sorted(set(skill["files"]) - set(scanned))
    if missing:
        problems.append("the scan did not cover " + ", ".join(missing))
    if problems:
        sys.exit("the gate did not pass: " + "; ".join(problems))
    files = {}
    for path in scanned:
        files[path] = hashlib.sha256((SKILL_DIR / path).read_bytes()).hexdigest()
    for path in skill["files"]:
        if files[path] != skill["file_sha256"][path]:
            sys.exit("%s differs from the skill index: run scripts/sync-skill-index.py first" % path)
    return {
        "skill": skill["name"],
        "version": skill["version"],
        "scanner": {
            "name": "NVIDIA SkillSpector",
            "version": version,
            "source": "https://github.com/NVIDIA/SkillSpector",
            "package": "https://pypi.org/project/skillspector/%s/" % version,
        },
        "mode": "static analysis only (--no-llm)",
        "gate": GATE,
        "date": date,
        "result": {
            "gate": "passed",
            "coverage_percent": 100,
            "active_findings": 0,
            "findings_accepted_by_review": report.get("suppressed_count", 0),
            "baseline": REPO + "/blob/main/.skillspector-baseline.yaml",
        },
        "files": files,
        "workflow": REPO + "/actions/workflows/skill-scan.yml",
        "note": "The result of an automated scan of exactly these files. It is not a guarantee and not an endorsement by NVIDIA.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("report", help="the JSON report of the gate scan")
    parser.add_argument("--check", action="store_true", help="verify the published result, write nothing")
    args = parser.parse_args()
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    if args.check:
        if not RESULT.exists():
            sys.exit("%s is missing: run scripts/skill-scan-result.py" % RESULT.relative_to(ROOT))
        published = json.loads(RESULT.read_text(encoding="utf-8"))
        if published != expected(report, published.get("date")):
            sys.exit("%s does not match this scan: run scripts/skill-scan-result.py" % RESULT.relative_to(ROOT))
        print("published result matches: kubetee %s, SkillSpector %s" % (published["version"], published["scanner"]["version"]))
        return
    result = expected(report, datetime.date.today().isoformat())
    RESULT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("published", RESULT.relative_to(ROOT))


if __name__ == "__main__":
    main()
