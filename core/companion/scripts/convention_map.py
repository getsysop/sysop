#!/usr/bin/env python3
"""convention_map.py — `/review-close` Step 2b: run the consumer's convention-map program, or cut the map.

A consumer that keeps its path-routed rules in its convention map can name a program that cuts,
for one review target, the map sections that govern the paths the target changed. It is declared
in `CLAUDE.md`:

    ## Convention sections

    map: scripts/map_cut.py review

The value is a repository-relative `.py` path, then any plain words to pass first. Run from the
main checkout's top level:

    python3 sysop/scripts/convention_map.py check
    python3 sysop/scripts/convention_map.py run "<target>" "<default branch>"

`check`, once per close. Exit 0 with `MAP: none` when nothing is declared and the project has no
convention map. Exit 3 with `MAP: <the declaration>` when a program is declared and may run, or
with `MAP: built-in (<the maps>)` when none is declared and `.claude/convention_map.project.md` or
`.claude/convention_map.md` exists: `run` then cuts the copy itself. Exit 2 with `STOP:` when the
declaration cannot be used: the block is malformed, the path is not a plain repository-relative
`.py` file inside the checkout (a symlink included), a word is not plain, or the project's
`## Unattended close class` admits the program's path. An unattended merge could then rewrite
the program that cuts what every later reviewer reads, so the class must exclude it.

`run`, once per target (`<target>` is the branch, or `unpushed-main`). It checks as `check`
does, refuses a linked worktree and a program whose bytes differ from the default branch's
committed copy, removes this target's earlier copy, then runs

    python3 -I <program> <words> <target> <default branch>

from the top level, with a time limit and without the script's own directory on the import path
(`-I`). `<target>` and `<default branch>` are names, not refs: the program reads them as
`refs/heads/<name>` in a git revision (`unpushed-main` names no branch: its commits are
`refs/remotes/origin/<default branch>..refs/heads/<default branch>`), since git resolves a bare name to a same-named tag
first. The contract the program meets: it writes
`sysop/runtime/2b-conventions-map-<the first 12 hex of sha256(target)>.md` in this checkout and
prints `COPY: <that path> (<n> characters)`; on failure it exits non-zero. This script prints
the program's other output lines, then, once the copy exists, is non-empty and is exactly `n`
characters, ends the copy on a blank line and its `END OF COPY <12 hex>` line (the short last
line a reviewer's receipt quotes; `n` still counts the program's text alone), prints
`COPY: <absolute path> (<n> characters)`, and exits 0. Anything else (a non-zero
exit, the time limit, no `COPY:` line, another path, a missing, empty or mis-sized copy) is
`STOP:` with exit 2, and the close stops: a review with no map would be a weaker gate that
reports nothing.

**The built-in cut**, when no program is declared: `run` reads the overlay and the shipped map
beneath it, as `security_map_filter.py` reads the security maps, and keeps every section the
target's diff may reach by that script's strict rule. A `##` section is dropped only when its
heading parses as `## <globs> — <Name>` with nothing but backticked globs, commas and spaces in
the glob field, every glob concrete, and none matches the diff; a
placeholder glob (`<api module>`) or a heading it cannot parse keeps its section, and so does the
text above a map's first section. The diff basis is `gate_verdict.py`'s, the security twin's. It
writes the same copy path a program writes, prints a `MATCHED:`, `OMITTED:`, `PLACEHOLDER:` or
`UNMATCHABLE:` line for each section the rule named, then the `COPY:` line, and exits 0. A copy
that keeps no `##` section (only the text above each map's first one) closes its text with a line
saying so. Every copy then ends on a blank line and its `END OF COPY` line, and `COPY:` counts the
text before it.

`path <target>`, for a step that hands a copy cut earlier (`4a-fix`'s re-check, a resume): exit 0
with `COPY: <path>` when this target's copy exists and is non-empty, else exit 3 with `ABSENT:`.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _key_value import CLASS_KEYS, CLASS_TITLE, section_pairs_in  # noqa: E402
from convention_size import CONFIG_TITLE, Malformed, Unreadable, config, load  # noqa: E402
import security_map_filter as smf  # noqa: E402  (convention_size imports it too)
from gate_verdict import Refuse  # noqa: E402

TIMEOUT = 300
# The convention maps the built-in cut reads: the consumer overlay, then the shipped map beneath it.
MAPS = (".claude/convention_map.project.md", ".claude/convention_map.md")
NOTHING_KEPT = "No `##` section of the convention map reaches this target's diff.\n"
# Segments may start with a dot (`.claude/tools/cut.py`, a governing home no unattended merge can
# change); `.` and `..` are refused separately.
PROGRAM = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_.][A-Za-z0-9_.-]*)*\.py")
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
COPY = re.compile(r"COPY: (.+) \(([0-9]+) characters\)")
_ENV = {k: v for k, v in os.environ.items()
        if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}


def stop(line: str) -> NoReturn:
    print(f"STOP: {line}")
    sys.exit(2)


def top_level() -> Path:
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                       env=_ENV)
    if r.returncode or not r.stdout.strip():
        stop("not inside a git checkout; run from the main checkout's top level")
    top = Path(r.stdout.strip())
    if top.resolve() != Path.cwd().resolve():
        stop(f"run from the main checkout's top level ({top}), not {Path.cwd()}")
    dirs = subprocess.run(["git", "rev-parse", "--absolute-git-dir", "--git-common-dir"],
                          capture_output=True, text=True, env=_ENV).stdout.split("\n")
    if len(dirs) < 2 or Path(dirs[0]).resolve() != (top / dirs[1]).resolve():
        stop(f"{top} is a linked worktree; run from the main checkout, whose copy of the "
             "program is the one that runs")
    return top


def copy_path(top: Path, target: str) -> Path:
    digest = hashlib.sha256(target.encode("utf-8")).hexdigest()[:12]
    return top / "sysop" / "runtime" / f"2b-conventions-map-{digest}.md"


def declaration(top: Path) -> tuple[str, list[str]] | None:
    """(program, words) from `## Convention sections`, or None. Stops on anything unusable."""
    try:
        text = load(top / "CLAUDE.md")
        value = config(text)["map"]
    except (Malformed, Unreadable) as e:
        stop(str(e))
    if not value:
        return None
    program, *words = value.split()
    if not PROGRAM.fullmatch(program) or {".", ".."} & set(program.split("/")):
        stop(f"`## {CONFIG_TITLE}`: map must start with a repository-relative .py path: {program!r}")
    bad = [w for w in words if not WORD.fullmatch(w)]
    if bad:
        stop(f"`## {CONFIG_TITLE}`: map's words must be plain (letters, digits, `_.-`): {bad!r}")
    path = top / program
    if path.is_symlink() or not path.is_file() or path.resolve() != top.resolve() / program:
        stop(f"`## {CONFIG_TITLE}`: map's program {program} is not a regular file in this "
             "checkout (a symlink is refused)")
    # The class is checked against the path as git tracks it: on a case-insensitive filesystem a
    # miscased `map:` line names the same file under a spelling the class's `allow:` misses.
    tracked = subprocess.run(["git", "-c", "core.ignorecase=false", "ls-files", "-z", "--",
                              f":(literal){program}"], cwd=top, capture_output=True, text=True,
                             env=_ENV).stdout.split("\0")
    if program not in tracked:
        stop(f"`## {CONFIG_TITLE}`: map's program {program} is not tracked under that spelling; "
             "write the path exactly as `git ls-files` prints it")
    try:
        declared = section_pairs_in(text, CLASS_TITLE, CLASS_KEYS,
                                    repeatable=("allow", "exclude")) is not None
    except ValueError as e:
        stop(f"cannot read `## {CLASS_TITLE}` to check the map program against it: {e}")
    if declared:
        import close_run  # only to read a class: it needs PyYAML, and a project with none does not
        try:
            cls = close_run.read_class(top)
        except close_run.Refuse as e:
            stop(f"cannot read `## {CLASS_TITLE}` to check the map program against it: {e}")
        if not close_run.path_problem(cls, program):
            stop(f"`## {CLASS_TITLE}` admits {program}, the program that cuts every reviewer's "
                 f"map copy, so an unattended merge could rewrite it: add it to an `exclude:` line")
    return program, words


def present_maps(top: Path) -> list[str]:
    """The convention maps the built-in cut would read, as `security_map_filter.cut` finds them."""
    return [rel for rel in MAPS if (top / rel).is_file()]


def cmd_check() -> int:
    top = top_level()
    found = declaration(top)
    if found is None:
        maps = present_maps(top)
        if not maps:
            print("MAP: none")
            return 0
        print(f"MAP: built-in ({', '.join(maps)})")
        return 3
    print("MAP: " + " ".join([found[0], *found[1]]))
    return 3


def cmd_run(target: str, default: str) -> int:
    for label, value in (("target", target), ("default branch", default)):
        ok = value == "unpushed-main" and label == "target" or (
            value and value != "@" and not value.startswith("-") and "@{" not in value and subprocess.run(
                ["git", "check-ref-format", "--branch", value], capture_output=True,
                env=_ENV).returncode == 0)
        if not ok:
            stop(f"{label} is not a plain branch name: {value!r}")
    top = top_level()
    found = declaration(top)
    if found is None:
        if not present_maps(top):
            stop(f"no `map:` in `## {CONFIG_TITLE}` and no convention map; run `check` first, "
                 "and `run` only on its exit 3")
        return builtin_run(top, target, default)
    program, words = found
    # Compared as git objects, not bytes: a checkout conversion (`core.autocrlf`, an `eol` or
    # `ident` attribute) changes the bytes of a file git itself calls unmodified.
    committed = subprocess.run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{default}:{program}"],
                               cwd=top, capture_output=True, text=True, env=_ENV)
    if committed.returncode:
        stop(f"{program} is not committed on {default}; only the default branch's program runs")
    here = subprocess.run(["git", "hash-object", f"--path={program}", "--", program], cwd=top,
                          capture_output=True, text=True, env=_ENV)
    if here.returncode or here.stdout.strip() != committed.stdout.strip():
        stop(f"{program} in this checkout differs from {default}'s committed copy (a branch "
             f"checked out, or an uncommitted edit); only {default}'s runs")
    copy = copy_path(top, target)
    try:
        copy.unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        stop(f"cannot remove the earlier copy {copy}: {e}")
    argv = [sys.executable, "-I", program, *words, target, default]
    try:
        r = subprocess.run(argv, cwd=top, capture_output=True, text=True, timeout=TIMEOUT,
                           env=_ENV, errors="replace")
    except subprocess.TimeoutExpired:
        stop(f"{program} ran past {TIMEOUT} seconds for {target}")
    except OSError as e:
        stop(f"{program} could not be run: {e}")
    if r.returncode:
        err = (r.stderr.strip() or r.stdout.strip())[-500:]
        stop(f"{program} exited {r.returncode} for {target}: {err}")
    lines = r.stdout.splitlines()
    copies = [m for m in map(COPY.fullmatch, lines) if m]
    if len(copies) != 1:
        stop(f"{program} printed {len(copies)} `COPY: <path> (<n> characters)` lines for "
             f"{target}; the contract is one")
    printed, n = Path(copies[0].group(1)), int(copies[0].group(2))
    if not printed.is_absolute():
        printed = top / printed
    if printed.resolve() != copy.resolve():
        stop(f"{program} wrote {printed}, not {copy}, the copy this target's receipt reads")
    try:
        body = copy.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        stop(f"cannot read {copy}: {e}")
    if not body.strip():
        stop(f"{copy} is empty")
    if len(body) != n:
        stop(f"{copy} holds {len(body)} characters; {program} said {n}")
    try:
        smf.write(copy, smf.end_copy(body, copy.name), prefix=".2b-conventions-map-")
    except Refuse as e:
        stop(str(e))
    for line in lines:
        if not COPY.fullmatch(line):
            print(line)
    print(f"COPY: {copy} ({n} characters)")
    return 0


def builtin_run(top: Path, target: str, default: str) -> int:
    """The built-in cut: `security_map_filter.cut` over the convention maps, into this target's
    copy, the path a declared program writes."""
    copy = copy_path(top, target)
    try:
        copy.unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        stop(f"cannot remove the earlier copy {copy}: {e}")
    c = smf.Cut()
    try:
        tip, base = smf.ends(target, default)
        smf.cut(top, MAPS, base, tip, c)
        kept = c.kept
        if not c.sections_kept:
            kept = kept + [NOTHING_KEPT]
        text = "".join(kept)
        smf.write(copy, smf.end_copy(text, copy.name), prefix=".2b-conventions-map-")
    except Refuse as e:
        for line in c.whole:
            print(line)
        stop(f"the built-in cut failed for {target}: {e}")
    for line in c.whole:
        print(line)
    for label, items in (("MATCHED", c.matched), ("OMITTED", c.omitted),
                         ("PLACEHOLDER", c.placeholder), ("UNMATCHABLE", c.unmatchable)):
        for item in items:
            print(f"{label}: {item}")
    print(f"COPY: {copy} ({len(text)} characters)")
    return 0


def cmd_path(target: str) -> int:
    """For a step that hands an earlier cut (a re-check, a resume): the target's copy, if any."""
    copy = copy_path(top_level(), target)
    if copy.is_file() and copy.stat().st_size:
        print(f"COPY: {copy}")
        return 0
    print(f"ABSENT: {copy}")
    return 3


def main(argv: list) -> int:
    if argv == ["check"]:
        return cmd_check()
    if len(argv) == 2 and argv[0] == "path":
        return cmd_path(argv[1])
    if len(argv) == 3 and argv[0] == "run":
        return cmd_run(argv[1], argv[2])
    print("usage: convention_map.py check | run <target> <default branch> | path <target>",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
