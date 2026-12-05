#!/usr/bin/env python3
"""Publish public/SKILL.md through the Agent Skills well-known index.

Stamps the frontmatter version into Step 0's THIS_COPY, copies the skill to
public/.well-known/skills/kubetee/SKILL.md and records its
version and SHA-256 in public/.well-known/skills/index.json. Run it after every
edit to public/SKILL.md, after bumping the frontmatter `version`: installed
copies compare that version with the index before each use, so a change
without a bump never reaches them. `--check` only verifies.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

PUBLIC = Path(__file__).resolve().parents[1] / "public"
SKILL = PUBLIC / "SKILL.md"
COPY = PUBLIC / ".well-known" / "skills" / "kubetee" / "SKILL.md"
INDEX = PUBLIC / ".well-known" / "skills" / "index.json"


def frontmatter_field(text: str, field: str) -> str:
    match = re.match(r"---\n(.*?)\n---\n", text, flags=re.DOTALL)
    found = re.search(rf'(?m)^{field}: "?(.*?)"?$', match.group(1)) if match else None
    if found is None:
        sys.exit(f"SKILL.md has no {field} in its frontmatter")
    return found.group(1)


def published(ref: str) -> bytes | None:
    result = subprocess.run(["git", "show", f"{ref}:public/SKILL.md"], capture_output=True, cwd=PUBLIC.parent)
    return result.stdout if result.returncode == 0 else None


def expected_index(data: bytes) -> dict:
    text = data.decode("utf-8")
    return {
        "skills": [
            {
                "name": frontmatter_field(text, "name"),
                "description": frontmatter_field(text, "description"),
                "files": ["SKILL.md"],
                "version": frontmatter_field(text, "version"),
                "sha256": hashlib.sha256(data).hexdigest(),
                "canonical_url": "https://kubetee.ai/SKILL.md",
            }
        ]
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish public/SKILL.md through the well-known skill index.")
    parser.add_argument("--check", action="store_true", help="verify only, write nothing")
    parser.add_argument("--base", default="origin/main", help="git ref of the published skill")
    args = parser.parse_args()

    data = SKILL.read_bytes()
    version = frontmatter_field(data.decode("utf-8"), "version")
    stamped = re.sub(rb'(?m)^THIS_COPY = "[^"]*"$', b'THIS_COPY = "' + version.encode() + b'"', data)
    if stamped != data:
        if args.check:
            sys.exit('Step 0\'s THIS_COPY differs from the frontmatter version: run scripts/sync-skill-index.py')
        SKILL.write_bytes(stamped)
        data = stamped
    base = published(args.base)
    if base is not None and base != data:
        if frontmatter_field(base.decode("utf-8"), "version") == frontmatter_field(data.decode("utf-8"), "version"):
            sys.exit(f"SKILL.md changed since {args.base} but its version did not: bump it")

    index = expected_index(data)
    if args.check:
        problems = []
        if not COPY.exists() or COPY.read_bytes() != data:
            problems.append(f"{COPY.relative_to(PUBLIC.parent)} differs from public/SKILL.md")
        if not INDEX.exists() or json.loads(INDEX.read_text(encoding="utf-8")) != index:
            problems.append(f"{INDEX.relative_to(PUBLIC.parent)} is out of date")
        for problem in problems:
            print(problem, file=sys.stderr)
        if problems:
            print("run scripts/sync-skill-index.py", file=sys.stderr)
        return 1 if problems else 0

    COPY.parent.mkdir(parents=True, exist_ok=True)
    COPY.write_bytes(data)
    INDEX.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    print("published", index["skills"][0]["name"], index["skills"][0]["version"], index["skills"][0]["sha256"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
