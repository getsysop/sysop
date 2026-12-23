"""`/review-close`'s changed-file list names a rename's old path as well as its new one.

Step 3, `4a-post` item 2 and `4a-fix` item 2 run one command,
`git diff --name-only --no-renames origin/<default branch>...HEAD`. Git pairs renames by default,
and a paired rename is listed under its new name only, so before the flag a code file renamed to a
doc-shaped name (`hooks/pre-commit` → `pre-commit.sample`, `foo.py` → `foo.py.bak`) read as a
doc-only diff, and a file moved out of `frontend/` dropped `frontend/` from the list that arms
item 3's surface gate.

Every test here runs the command **as each site ships it**, lifted from the skill text, in a
fixture repository. A retyped constant would stay green on a site that lost the flag.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from skill_runner_text import text_of

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "core" / "skills" / "review-close" / "SKILL.md"
FIX_STEP = REPO / "core" / "skills" / "review-close" / "steps" / "4a-fix.md"

_FENCE = re.compile(r"^[ \t]*```bash[ \t]*\n(.*?)^[ \t]*```[ \t]*$", re.S | re.M)


def _scope_blocks(path: Path) -> list[str]:
    """Each bash fence in `path` that ends in the `NO_ORIGIN_MAIN` fallback, as one shell line:
    comments dropped, continuations joined, indentation removed."""
    out = []
    for body in _FENCE.findall(path.read_text(encoding="utf-8")):
        if 'echo "NO_ORIGIN_MAIN"' not in body:
            continue
        lines = [ln.strip() for ln in body.splitlines()]
        code = " ".join(ln.rstrip("\\").strip() for ln in lines if ln and not ln.startswith("#"))
        out.append(code)
    return out


def _sites() -> list[tuple[str, str]]:
    skill = _scope_blocks(SKILL)
    fix = _scope_blocks(FIX_STEP)
    assert len(skill) == 2, f"SKILL.md: expected Step 3's and 4a-post's blocks, found {len(skill)}"
    assert len(fix) == 1, f"4a-fix.md: expected one merged-diff block, found {len(fix)}"
    return [("step3", skill[0]), ("4a-post", skill[1]), ("4a-fix", fix[0])]


SITES = _sites()


def _env(home: Path) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")
           and not k.startswith("GIT_CONFIG")}
    env.update(HOME=str(home), GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    return env


def _git(repo: Path, env: dict, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env)
    assert r.returncode == 0, f"git {' '.join(args)}: {r.stderr}"
    return r.stdout


@pytest.fixture
def renamed(tmp_path):
    """A repo whose `origin/main` is the base and whose `HEAD` renames two code files to
    doc-shaped names, moves a stylesheet out of `frontend/`, and deletes one file outright."""
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "repo"
    env = _env(home)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, env=env)
    (repo / "hooks").mkdir()
    (repo / "hooks" / "pre-commit").write_text("#!/bin/sh\nexit 0\n")
    (repo / "frontend").mkdir()
    (repo / "frontend" / "x.css").write_text("a { color: red }\n")
    (repo / "foo.py").write_text("print(1)\n")
    (repo / "dead.py").write_text("print(2)\n")
    (repo / "README.md").write_text("doc\n")
    _git(repo, env, "add", "-A")
    _git(repo, env, "commit", "-qm", "base")
    _git(repo, env, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / "docs").mkdir()
    _git(repo, env, "mv", "hooks/pre-commit", "hooks/pre-commit.sample")
    _git(repo, env, "mv", "foo.py", "foo.py.bak")
    _git(repo, env, "mv", "frontend/x.css", "docs/x.css")
    _git(repo, env, "rm", "-q", "dead.py")
    _git(repo, env, "commit", "-qm", "renames")
    return repo, env


def _run(cmd: str, repo: Path, env: dict) -> list[str]:
    cmd = cmd.replace("<default branch>", "main")
    r = subprocess.run(["bash", "-c", cmd], cwd=str(repo), capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout.split()


@pytest.mark.parametrize("site,cmd", SITES, ids=[s for s, _ in SITES])
def test_a_rename_is_listed_under_both_names(site, cmd, renamed):
    repo, env = renamed
    listed = _run(cmd, repo, env)
    for old in ("hooks/pre-commit", "foo.py", "frontend/x.css"):
        assert old in listed, f"{site}: a rename's old path {old} is missing from {listed}"
    for new in ("hooks/pre-commit.sample", "foo.py.bak", "docs/x.css"):
        assert new in listed, f"{site}: a rename's new path {new} is missing from {listed}"


@pytest.mark.parametrize("site,cmd", SITES, ids=[s for s, _ in SITES])
def test_a_copy_detecting_config_does_not_pair_them_again(site, cmd, renamed):
    """`diff.renames=copies` in the consumer's config is overridden by the flag."""
    repo, env = renamed
    _git(repo, env, "config", "diff.renames", "copies")
    listed = _run(cmd, repo, env)
    assert {"hooks/pre-commit", "foo.py", "frontend/x.css"} <= set(listed), (site, listed)


@pytest.mark.parametrize("site,cmd", SITES, ids=[s for s, _ in SITES])
def test_the_list_holds_nothing_but_changed_paths(site, cmd, renamed):
    """The control: a plain deletion was always listed, and the flag adds no other kind of path
    — the list is exactly the old and new names plus the deletion."""
    repo, env = renamed
    assert sorted(_run(cmd, repo, env)) == sorted([
        "dead.py", "docs/x.css", "foo.py", "foo.py.bak", "frontend/x.css",
        "hooks/pre-commit", "hooks/pre-commit.sample",
    ]), site


def test_without_the_flag_the_old_paths_go_missing(renamed):
    """The defect the flag fixes, measured on the same fixture: the paired form lists none of
    the three old paths, so the hook and `foo.py` read doc-shaped and `frontend/` is absent."""
    repo, env = renamed
    paired = _run(SITES[0][1].replace(" --no-renames", ""), repo, env)
    assert not {"hooks/pre-commit", "foo.py", "frontend/x.css"} & set(paired), paired
    assert not any(p.startswith("frontend/") for p in paired), paired


def test_the_reference_states_the_flag_with_the_rule():
    """`REFERENCE.md` § `RC-3-7` is what Step 3 tells an editor to read before weakening the
    command, so its rule sentence names the flag, and its rationale names what pairing loses."""
    ref = (REPO / "core" / "skills" / "review-close" / "REFERENCE.md").read_text(encoding="utf-8")
    start = ref.index("## `RC-3-7`")
    section = ref[start:ref.index("## `RC-3-8`", start)]
    rule = section[section.index("**The rule.**"):section.index("**What its loss would change.**")]
    assert "`git diff --name-only --no-renames\n<base>...HEAD`" in rule, rule
    assert "**no rename\npairing**" in rule, rule
    assert "pre-commit.sample" in section and "`frontend/`" in section, section


def test_item_5s_run_level_list_names_a_rename_under_both_names(renamed):
    """Item 5's run-level stop reads each approved branch's own list. Paired while `4a-post`'s
    was not, a renamed code file with no command source passed Step 3 and stopped the close
    only after the merges, the outcome item 5's run-level reading exists to prevent."""
    text = text_of(SKILL)
    para = text[text.index("**The item-5 stop is about the run, not about this pass"):]
    para = para[:para.index("\n\n")]
    cmds = re.findall(r"`(git diff --name-only[^`]*<base> refs/heads/<branch>)`", para)
    assert len(cmds) == 1, cmds
    repo, env = renamed
    base = _git(repo, env, "rev-parse", "refs/remotes/origin/main").strip()
    cmd = cmds[0].replace("<base>", base).replace("<branch>", "main")
    listed = _run(cmd, repo, env)
    assert {"hooks/pre-commit", "foo.py", "frontend/x.css"} <= set(listed), listed
