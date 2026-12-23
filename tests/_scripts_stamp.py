"""The scripts stamp: one digest of `core/companion/scripts/`, carried twice.

`close_arms.py`'s `SCRIPTS_DIGEST` holds it, and `/review-close`'s `begin` line passes it as
`scripts=<digest>`. A consumer whose plugin skills and installed `sysop/scripts/` come from
different Sysop commits then stops at `begin`, where it used to run new skill text against an
older script and lose what that script did not read (`Q-765`).

The digest covers every tracked file in the directory, by name and bytes, with
`SCRIPTS_DIGEST`'s own value blanked, so the constant can live in a file it covers. Any change
to a script moves it; `tests/test_scripts_stamp.py` then fails until

    python3 tests/_scripts_stamp.py --write

rewrites both copies.
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPTS_REL = "core/companion/scripts"
CLOSE_ARMS = REPO / SCRIPTS_REL / "close_arms.py"
SKILL = REPO / "core/skills/review-close/SKILL.md"

CONSTANT_RE = re.compile(r'^SCRIPTS_DIGEST = "([0-9a-f]*)"$', re.M)
# The stamp on the skill's one `begin` line: right after the quoted flags.
BEGIN_RE = re.compile(r'^(python3 sysop/scripts/close_arms\.py begin "<flags>" )scripts=([0-9a-f]*) ', re.M)


def tracked() -> list[str]:
    out = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z", "--", SCRIPTS_REL],
                         capture_output=True, check=True).stdout
    names = [n.decode() for n in out.split(b"\0") if n]
    if not names:
        raise SystemExit(f"git ls-files lists nothing under {SCRIPTS_REL}")
    return sorted(names)


def blank(text: str) -> str:
    found = CONSTANT_RE.findall(text)
    if len(found) != 1:
        raise SystemExit(f"{CLOSE_ARMS} holds {len(found)} SCRIPTS_DIGEST lines, not 1")
    return CONSTANT_RE.sub('SCRIPTS_DIGEST = ""', text)


def compute() -> str:
    h = hashlib.sha256()
    for rel in tracked():
        data = (REPO / rel).read_bytes()
        if REPO / rel == CLOSE_ARMS:
            data = blank(data.decode("utf-8")).encode("utf-8")
        name = rel[len(SCRIPTS_REL) + 1:].encode("utf-8")
        h.update(name + b"\0" + str(len(data)).encode() + b"\0" + data)
    return h.hexdigest()[:16]


def constant() -> str:
    found = CONSTANT_RE.findall(CLOSE_ARMS.read_text(encoding="utf-8"))
    return found[0] if len(found) == 1 else ""


def skill_stamps() -> list[str]:
    return [m.group(2) for m in BEGIN_RE.finditer(SKILL.read_text(encoding="utf-8"))]


def write() -> str:
    digest = compute()
    arms = CLOSE_ARMS.read_text(encoding="utf-8")
    blank(arms)
    CLOSE_ARMS.write_text(CONSTANT_RE.sub(f'SCRIPTS_DIGEST = "{digest}"', arms), encoding="utf-8")
    skill = SKILL.read_text(encoding="utf-8")
    if len(BEGIN_RE.findall(skill)) != 1:
        raise SystemExit(f"{SKILL} holds {len(BEGIN_RE.findall(skill))} stamped begin lines, not 1")
    SKILL.write_text(BEGIN_RE.sub(lambda m: f"{m.group(1)}scripts={digest} ", skill), encoding="utf-8")
    return digest


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        print(f"scripts={write()}")
    elif sys.argv[1:] == []:
        print(f"scripts={compute()}")
    else:
        raise SystemExit("usage: python3 tests/_scripts_stamp.py [--write]")
