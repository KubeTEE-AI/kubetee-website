"""The onboarding skill is a short core (public/SKILL.md) plus part files.

The core names each part with a line `[//]: # (part parts/<file>.md <section>)`; a part file holds
that section between `[//]: # (begin <section>)` and `[//]: # (end <section>)`. assemble() puts every
section back at its line of the core: the whole procedure as one text, in the order an agent follows
it. The tests and the changelog check read that text.
"""
import re
from pathlib import Path

PUBLIC = Path(__file__).resolve().parents[1] / "public"
SKILL = PUBLIC / "SKILL.md"
SKILL_DIR = PUBLIC / ".well-known" / "skills" / "kubetee"
PARTS_DIR = SKILL_DIR / "parts"
PART_NAME = r"parts/[a-z0-9-]+\.md"
INCLUDE = re.compile(r"(?m)^\[//\]: # \(part (%s) ([a-z0-9-]+)\)\n" % PART_NAME)
SECTION = re.compile(r"(?ms)^\[//\]: # \(begin ([a-z0-9-]+)\)\n(.*?)^\[//\]: # \(end \1\)\n")


def part_files() -> list[Path]:
    return sorted(PARTS_DIR.glob("*.md"))


def part_names() -> list[str]:
    return ["parts/" + p.name for p in part_files()]


def sections(name: str) -> dict[str, str]:
    """The sections of one part file, by name."""
    return dict(SECTION.findall((SKILL_DIR / name).read_text(encoding="utf-8")))


def problems() -> list[str]:
    """Every part file and section is named exactly once by the core, and every name resolves."""
    core = SKILL.read_text(encoding="utf-8")
    named = INCLUDE.findall(core)
    found = []
    have = {name: sections(name) for name in part_names()}
    for pair in named:
        if named.count(pair) != 1:
            found.append("SKILL.md names %s %s more than once" % pair)
        if pair[1] not in have.get(pair[0], {}):
            found.append("SKILL.md names %s %s, which does not exist" % pair)
    for name, secs in have.items():
        text = (SKILL_DIR / name).read_text(encoding="utf-8")
        if text.count("[//]: # (begin ") != len(secs) or text.count("[//]: # (end ") != len(secs):
            found.append("%s has a begin or end line without its pair" % name)
        for sec in secs:
            if (name, sec) not in named:
                found.append("%s section %s is not named by SKILL.md" % (name, sec))
    return sorted(set(found))


def assemble() -> str:
    """The core with every part section in place of the line that names it."""
    cache: dict[str, dict[str, str]] = {}

    def put(match: re.Match) -> str:
        name, sec = match.group(1), match.group(2)
        return cache.setdefault(name, sections(name))[sec]

    return INCLUDE.sub(put, SKILL.read_text(encoding="utf-8"))


if __name__ == "__main__":
    import sys
    sys.stdout.write(assemble())
