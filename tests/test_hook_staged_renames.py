"""The pre-commit hook's staged-file list keeps a staged rename.

Git pairs renames by default, so `git mv a.py b.py` plus an edit stages as `R`, and the
`--diff-filter=ACM` the hook skeleton and the python example shipped dropped it: the moved file
skipped every blocking and advisory check. Each test runs the staged-file line **as the shipped
file has it**, lifted from its text, in a fixture with a rename-and-edit staged.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
HOOKS = REPO / "core" / "companion" / "git-hooks"
SHIPPED = {
    "skeleton": (HOOKS / "pre-commit", "STAGED_FILES"),
    "python-example": (HOOKS / "examples" / "pre-commit-python.example", "STAGED"),
}


def _staged_line(path: Path, var: str) -> str:
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines()
             if re.match(rf"{var}=\$\(git diff --cached", ln)]
    assert len(lines) == 1, f"{path.name}: expected one {var}= line, found {lines}"
    return lines[0]


def _env(home: Path) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")
           and not k.startswith("GIT_CONFIG")}
    env.update(HOME=str(home), GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    return env


@pytest.fixture
def staged_rename(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "repo"
    env = _env(home)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, env=env)
    (repo / "a.py").write_text("x = 1\ny = 2\nz = 3\nw = 4\n")
    (repo / "keep.py").write_text("k = 1\n")
    (repo / "gone.py").write_text("g = 1\n")
    for args in (["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, env=env)
    subprocess.run(["git", "-C", str(repo), "mv", "a.py", "b.py"], check=True, env=env)
    (repo / "b.py").write_text("x = 1\ny = 2\nz = 3\nw = 5\n")
    (repo / "keep.py").write_text("k = 2\n")
    subprocess.run(["git", "-C", str(repo), "rm", "-q", "gone.py"], check=True, env=env)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, env=env)
    status = subprocess.run(["git", "-C", str(repo), "diff", "--cached", "--name-status"],
                            capture_output=True, text=True, env=env, check=True).stdout
    assert status.startswith("R"), f"the fixture must stage a paired rename: {status!r}"
    return repo, env


@pytest.mark.parametrize("name", sorted(SHIPPED))
def test_a_staged_rename_is_checked_under_its_new_name(name, staged_rename):
    repo, env = staged_rename
    path, var = SHIPPED[name]
    line = _staged_line(path, var)
    r = subprocess.run(["bash", "-c", f'{line}\nprintf "%s\\n" "${var}"'], cwd=str(repo),
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    listed = r.stdout.split()
    assert "b.py" in listed, f"{name}: a staged rename-and-edit is not checked: {listed}"
    assert "keep.py" in listed, f"{name}: a plain modification went missing: {listed}"
    assert "gone.py" not in listed and "a.py" not in listed, (
        f"{name}: a path the commit removes is listed, and a check would read a missing file: "
        f"{listed}")


# ── the whole python example over a move: only a move's edits are added lines ──

_LEGACY = 'def q(x):\n    return db.execute(f"SELECT * FROM t WHERE id={x}")\n'
_EXAMPLE = HOOKS / "examples" / "pre-commit-python.example"


def _repo_with_legacy(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "repo"
    env = _env(home)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, env=env)
    (repo / "src").mkdir()
    (repo / "src" / "legacy.py").write_text(_LEGACY)
    for args in (["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, env=env)
    return repo, env


def _run_example(repo: Path, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(_EXAMPLE)], cwd=str(repo), capture_output=True,
                          text=True, env=env)


def test_the_example_does_not_block_a_pure_move_of_legacy_code(tmp_path):
    """Diffed alone, the moved file's whole content read as added lines, so moving a file
    that already held a violation was blocked where editing it in place was not."""
    repo, env = _repo_with_legacy(tmp_path)
    subprocess.run(["git", "-C", str(repo), "mv", "src/legacy.py", "lib.py"], check=True, env=env)
    r = _run_example(repo, env)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_example_still_blocks_a_violation_a_move_adds(tmp_path):
    repo, env = _repo_with_legacy(tmp_path)
    subprocess.run(["git", "-C", str(repo), "mv", "src/legacy.py", "lib.py"], check=True, env=env)
    with open(repo / "lib.py", "a") as fh:
        fh.write('def r(y):\n    return db.execute(f"DELETE FROM t WHERE id={y}")\n')
    subprocess.run(["git", "-C", str(repo), "add", "lib.py"], check=True, env=env)
    status = subprocess.run(["git", "-C", str(repo), "diff", "--cached", "--name-status"],
                            capture_output=True, text=True, env=env, check=True).stdout
    assert status.startswith("R"), f"the move must stay paired for this case: {status!r}"
    r = _run_example(repo, env)
    assert r.returncode == 1 and "lib.py — f-string SQL" in r.stdout + r.stderr, r.stdout + r.stderr


# ── the pre-merge hooks' changed-file list during a real merge ──

PRE_MERGE = {
    "skeleton": HOOKS / "pre-merge-commit",
    "python-example": HOOKS / "examples" / "pre-merge-commit-python.example",
}


@pytest.mark.parametrize("name", sorted(PRE_MERGE))
def test_a_merge_that_renames_a_python_file_lists_it_as_python(name, tmp_path):
    """Paired, a merge renaming `foo.py` to `foo.py.bak` listed only `foo.py.bak`, so the
    'Python files changed' test read no Python file."""
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "repo"
    env = _env(home)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, env=env)
    (repo / "foo.py").write_text("print(1)\n")
    for args in (["add", "-A"], ["commit", "-qm", "base"], ["checkout", "-qb", "feat"],
                 ["mv", "foo.py", "foo.py.bak"], ["commit", "-qm", "move"],
                 ["checkout", "-q", "main"], ["merge", "--no-ff", "--no-commit", "feat"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, env=env,
                       capture_output=True)
    lines = [ln for ln in PRE_MERGE[name].read_text(encoding="utf-8").splitlines()
             if re.match(r"CHANGED=\$\(git diff", ln)]
    assert len(lines) == 1, lines
    r = subprocess.run(["bash", "-c", f'{lines[0]}\nprintf "%s\\n" "$CHANGED"'], cwd=str(repo),
                       capture_output=True, text=True, env=env)
    listed = r.stdout.split()
    assert "foo.py" in listed and "foo.py.bak" in listed, f"{name}: {listed}"


def test_every_check_in_the_example_reads_the_paired_diff():
    """The behaviour tests above go through B1 only; a check that diffs its file by itself
    again would read a move as all-added. So no per-file diff may bypass `staged_diff`."""
    text = _EXAMPLE.read_text(encoding="utf-8")
    code = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    direct = [ln for ln in code if re.search(r"git diff --cached\b.*\$FILE", ln)]
    assert not direct, f"a check diffs its file without the rename's source: {direct}"
    assert sum("git diff --cached -M -U0 -- ${src:+\"$src\"} \"$1\"" in ln for ln in code) == 1
    uses = sum(len(re.findall(r'\b(?:added_lines|staged_diff) "\$FILE"', ln)) for ln in code)
    assert uses >= 17, f"only {uses} checks read the paired diff"
