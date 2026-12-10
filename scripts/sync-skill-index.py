#!/usr/bin/env python3
"""Publish public/SKILL.md and its part files through the Agent Skills well-known index.

The skill is a short core, public/SKILL.md, plus the part files in
public/.well-known/skills/kubetee/parts/ (see scripts/skill_parts.py). The index lists every file
with its SHA-256: the core's Step 0 downloads the parts and checks them against it.

Stamps the frontmatter version into Step 0's THIS_COPY and into every
version-carrying line of the blocks (record `VERSION = "..."` lines and the
`kubetee-launcher`, `kubetee-managed` and `kubetee-helper` marker lines),
copies the skill to public/.well-known/skills/kubetee/SKILL.md, records its
version and SHA-256 in public/.well-known/skills/index.json, and writes
CHANGELOG.md next to the copy from CHANGELOG.json. Run it after every edit to
public/SKILL.md, after bumping the frontmatter `version` and adding a
CHANGELOG.json entry for it: installed copies compare that version with the
index before each use, and read the changelog to learn which parts of Step 5
to run again, so a change without both never reaches them. `--check` only
verifies.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import skill_parts

PUBLIC = Path(__file__).resolve().parents[1] / "public"
SKILL = PUBLIC / "SKILL.md"
COPY = PUBLIC / ".well-known" / "skills" / "kubetee" / "SKILL.md"
INDEX = PUBLIC / ".well-known" / "skills" / "index.json"
CHANGELOG = PUBLIC / ".well-known" / "skills" / "kubetee" / "CHANGELOG.json"
CHANGELOG_MD = PUBLIC / ".well-known" / "skills" / "kubetee" / "CHANGELOG.md"
AGENTS = ("hermes", "claude-code", "codex", "opencode", "kimi-code")
VERSION_RE = r"[0-9]+\.[0-9]+\.[0-9]+"
# Lines that carry the skill's version. Group 1 and group 2 are kept around the version.
STAMPS = (
    rb'(?m)^(THIS_COPY = ")' + VERSION_RE.encode() + rb'(")$',
    rb'(?m)^(VERSION = ")' + VERSION_RE.encode() + rb'(")$',
    rb"(kubetee-(?:launcher|managed|helper) )" + VERSION_RE.encode() + rb"()",
    rb"(managed by https://kubetee\.ai/SKILL\.md )" + VERSION_RE.encode() + rb"()",
    rb"(Part of the KubeTEE onboarding skill, version )" + VERSION_RE.encode() + rb"()",
)


def frontmatter_field(text: str, field: str) -> str:
    match = re.match(r"---\n(.*?)\n---\n", text, flags=re.DOTALL)
    found = re.search(rf'(?m)^{field}: "?(.*?)"?$', match.group(1)) if match else None
    if found is None:
        sys.exit(f"SKILL.md has no {field} in its frontmatter")
    return found.group(1)


def published(ref: str, path: str = "public/SKILL.md") -> bytes | None:
    result = subprocess.run(["git", "show", f"{ref}:{path}"], capture_output=True, cwd=PUBLIC.parent)
    return result.stdout if result.returncode == 0 else None


def parts_changed(ref: str) -> bool:
    """A part file was added, removed or changed since `ref`."""
    listed = subprocess.run(["git", "ls-tree", "-r", "--name-only", ref, "--", "public/.well-known/skills/kubetee/parts"],
                            capture_output=True, text=True, cwd=PUBLIC.parent)
    if listed.returncode != 0:
        return False
    then = {name: published(ref, name) for name in listed.stdout.split()}
    now = {str(p.relative_to(PUBLIC.parent)): p.read_bytes() for p in skill_parts.part_files()}
    return then != now


def expected_index(data: bytes) -> dict:
    text = data.decode("utf-8")
    sums = {"SKILL.md": hashlib.sha256(data).hexdigest()}
    sums.update({"parts/" + p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in skill_parts.part_files()})
    return {
        "skills": [
            {
                "name": frontmatter_field(text, "name"),
                "description": frontmatter_field(text, "description"),
                "files": list(sums),
                "version": frontmatter_field(text, "version"),
                # sha256 is the core's: copies installed before the split check SKILL.md against it.
                "sha256": sums["SKILL.md"],
                "file_sha256": sums,
                "canonical_url": "https://kubetee.ai/SKILL.md",
            }
        ]
    }


def stamp(data: bytes, version: str) -> bytes:
    for pattern in STAMPS:
        data = re.sub(pattern, lambda m: m.group(1) + version.encode() + m.group(2), data)
    return data


def headings(text: str) -> set[str]:
    """Every markdown heading (## to ######) outside code fences, without its leading #s."""
    found, fenced = set(), False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced:
            match = re.match(r"#{2,6} (.+)$", line)
            if match:
                found.add(match.group(1).strip())
    return found


def version_key(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def changelog_problems(log, text: str, version: str) -> list[str]:
    """CHANGELOG.json: newest first, one entry per version, the frontmatter version on top, and every
    part an agent must run again named exactly as a heading of SKILL.md."""
    if not isinstance(log, list) or not log:
        return ["CHANGELOG.json must be a non-empty list"]
    problems, names, seen = [], headings(text), []
    # Step 0 for Hermes maps headings through the PARTS literal of kubetee-changes.py.
    literal = re.search(r"(?ms)^PARTS = \[(.*?)\]\n", text)
    hermes_parts = set(re.findall(r'\("([^"]+)", "[a-z]+"\)', literal.group(1))) if literal else set()
    # Step 0 for coding CLIs: the shared parts, and each CLI's own "#### ... (<CLI>)" parts.
    # Its filter relies on "Default " (default setup only) and " launcher (" (launcher only).
    shared = {n for n in names if n.endswith("(coding CLIs)") or n == "KubeTEE Hub skills: the sync script"}
    labels = {"claude-code": "Claude Code", "codex": "Codex", "opencode": "OpenCode", "kimi-code": "Kimi Code"}
    cli_parts = {cli: shared | {n for n in names if n.endswith("(%s)" % label)
                                and (n.startswith("Default ") or " launcher (" in n or n.startswith("Check and record")
                                     or n.startswith("Helper file"))}
                 for cli, label in labels.items()}
    for i, entry in enumerate(log):
        where = f"CHANGELOG.json entry {i}"
        if not isinstance(entry, dict) or set(entry) != {"version", "date", "summary", "apply", "new_services"}:
            problems.append(f"{where}: needs exactly version, date, summary, apply and new_services")
            continue
        v = entry["version"]
        if not isinstance(v, str) or not re.fullmatch(VERSION_RE, v):
            problems.append(f"{where}: version {v!r} is not x.y.z")
            continue
        seen.append(v)
        if not isinstance(entry["date"], str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry["date"]):
            problems.append(f"{v}: date must be YYYY-MM-DD")
        summary = entry["summary"]
        if not isinstance(summary, str) or not summary.strip() or len(summary) > 300:
            problems.append(f"{v}: summary must be 1 to 300 characters")
        elif re.search(r"[^\x20-\x7e]", summary):
            problems.append(f"{v}: summary must be printable ASCII")
        apply = entry["apply"]
        if not isinstance(apply, dict) or set(apply) - set(AGENTS):
            problems.append(f"{v}: apply keys must be among {', '.join(AGENTS)}")
        else:
            for agent, parts in apply.items():
                if not isinstance(parts, list) or not all(isinstance(p, str) for p in parts):
                    problems.append(f"{v}: apply.{agent} must be a list of headings")
                    continue
                for part in parts:
                    if part not in names:
                        problems.append(f"{v}: apply.{agent} names {part!r}, which is no heading of SKILL.md")
                    elif agent == "hermes" and part not in hermes_parts:
                        problems.append(f"{v}: apply.hermes names {part!r}, which kubetee-changes.py does not know")
                    elif agent != "hermes" and part not in cli_parts.get(agent, set()):
                        problems.append(f"{v}: apply.{agent} names {part!r}, which is no part of that CLI")
        services = entry["new_services"]
        if not isinstance(services, list) or not all(isinstance(s, str) and s.strip() for s in services):
            problems.append(f"{v}: new_services must be a list of strings")
    if seen != sorted(seen, key=version_key, reverse=True) or len(set(seen)) != len(seen):
        problems.append("CHANGELOG.json must list each version once, newest first")
    if not seen or seen[0] != version:
        problems.append(f"CHANGELOG.json has no entry for {version} on top: add one for this version")
    return problems


def changelog_markdown(log: list) -> str:
    out = ["# KubeTEE onboarding skill: changelog", "",
           "Generated from CHANGELOG.json by scripts/sync-skill-index.py. Newest first.", ""]
    for entry in log:
        out += [f"## {entry['version']} ({entry['date']})", "", entry["summary"], ""]
        lines = [f"- Run again for {agent}: " + "; ".join(entry["apply"][agent]) + "."
                 for agent in AGENTS if entry["apply"].get(agent)]
        lines += [f"- New: {service}" for service in entry["new_services"]]
        if lines:
            out += lines + [""]
    return "\n".join(out).rstrip("\n") + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish public/SKILL.md through the well-known skill index.")
    parser.add_argument("--check", action="store_true", help="verify only, write nothing")
    parser.add_argument("--base", default="origin/main", help="git ref of the published skill")
    args = parser.parse_args()

    data = SKILL.read_bytes()
    version = frontmatter_field(data.decode("utf-8"), "version")
    stamped = stamp(data, version)
    if stamped != data:
        if args.check:
            sys.exit("a version line of SKILL.md (THIS_COPY, VERSION or a kubetee-* marker) differs from the "
                     "frontmatter version: run scripts/sync-skill-index.py")
        SKILL.write_bytes(stamped)
        data = stamped
    for part in skill_parts.part_files():
        raw = part.read_bytes()
        if stamp(raw, version) != raw:
            if args.check:
                sys.exit(f"a version line of parts/{part.name} differs from the frontmatter version: "
                         "run scripts/sync-skill-index.py")
            part.write_bytes(stamp(raw, version))
    problems = skill_parts.problems()
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    base = published(args.base)
    if base is not None and (base != data or parts_changed(args.base)):
        old_v = frontmatter_field(base.decode("utf-8"), "version")
        new_v = frontmatter_field(data.decode("utf-8"), "version")
        if old_v == new_v:
            sys.exit(f"SKILL.md or a part changed since {args.base} but the version did not: bump it")
        if re.fullmatch(VERSION_RE, old_v or "") and re.fullmatch(VERSION_RE, new_v or "") \
                and version_key(new_v) < version_key(old_v):
            sys.exit(f"SKILL.md version {new_v} is lower than {old_v} at {args.base}")

    try:
        log = json.loads(CHANGELOG.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        sys.exit(f"cannot read {CHANGELOG.relative_to(PUBLIC.parent)}: {e}")
    problems = changelog_problems(log, skill_parts.assemble(), version)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        return 1
    markdown = changelog_markdown(log)

    index = expected_index(data)
    if args.check:
        problems = []
        if not COPY.exists() or COPY.read_bytes() != data:
            problems.append(f"{COPY.relative_to(PUBLIC.parent)} differs from public/SKILL.md")
        if not INDEX.exists() or json.loads(INDEX.read_text(encoding="utf-8")) != index:
            problems.append(f"{INDEX.relative_to(PUBLIC.parent)} is out of date")
        if not CHANGELOG_MD.exists() or CHANGELOG_MD.read_text(encoding="utf-8") != markdown:
            problems.append(f"{CHANGELOG_MD.relative_to(PUBLIC.parent)} is out of date")
        for problem in problems:
            print(problem, file=sys.stderr)
        if problems:
            print("run scripts/sync-skill-index.py", file=sys.stderr)
        return 1 if problems else 0

    COPY.parent.mkdir(parents=True, exist_ok=True)
    COPY.write_bytes(data)
    INDEX.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    CHANGELOG_MD.write_text(markdown, encoding="utf-8")
    print("published", index["skills"][0]["name"], index["skills"][0]["version"], index["skills"][0]["sha256"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
