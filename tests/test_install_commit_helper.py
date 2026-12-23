"""`tests/_install_commit.py`, the installer tests' one commit helper (Phase 532, `Q-288`)."""
from __future__ import annotations

import ast
import subprocess
from pathlib import Path

import pytest
from _install_commit import commit_all  # noqa: E402

TESTS = Path(__file__).resolve().parent


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "r"
    root.mkdir()
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"],
                 ["config", "user.name", "t"]):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
    return root


def _count(root: Path) -> int:
    out = subprocess.run(["git", "rev-list", "--count", "--all"], cwd=root,
                         capture_output=True, text=True)
    return int(out.stdout.strip() or 0)


def test_a_staged_change_is_committed(tmp_path):
    root = _repo(tmp_path)
    (root / "f").write_text("x")
    commit_all(root, "one")
    assert _count(root) == 1


def test_a_clean_tree_commits_nothing_and_does_not_raise(tmp_path):
    """The no-op `--update` case the loop-mode copy would have raised on."""
    root = _repo(tmp_path)
    (root / "f").write_text("x")
    commit_all(root, "one")
    commit_all(root, "nothing to add")
    assert _count(root) == 1


def test_a_commit_that_fails_for_another_reason_raises(tmp_path):
    """`check=False` hid this: a refusing hook is not an empty stage."""
    root = _repo(tmp_path)
    hook = root / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    (root / "f").write_text("x")
    with pytest.raises(subprocess.CalledProcessError):
        commit_all(root, "refused")


def _commit_all_defs():
    for path in sorted(TESTS.glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == "_commit_all":
                yield path.name, node


def test_a_failing_stage_check_raises(tmp_path, monkeypatch):
    """Round 532: `git diff --cached --quiet` exits 1 when something is staged and 128 when
    git fails. Read as "not 0, so commit", a failure fell through to the commit."""
    import _install_commit
    root = _repo(tmp_path)
    (root / "f").write_text("x")  # staged, so a fall-through commit would succeed and show
    real = subprocess.run

    def fake(cmd, *a, **kw):
        if cmd[:2] == ["git", "diff"]:
            return subprocess.CompletedProcess(cmd, 128, b"", b"fatal: injected")
        return real(cmd, *a, **kw)
    monkeypatch.setattr(_install_commit.subprocess, "run", fake)
    with pytest.raises(subprocess.CalledProcessError):
        commit_all(root, "x")
    assert _count(root) == 0


def test_every_commit_all_copy_delegates_to_the_shared_helper():
    """The copies drifted three ways once. A new installer module whose own copy is named
    `_commit_all` reddens here; one that imports a sibling's needs no copy at all. The census
    reads that name only: a helper under another name, or a call wrapped to swallow its
    error, is outside it."""
    defs = list(_commit_all_defs())
    assert len(defs) >= 6, f"only {len(defs)} `_commit_all` definitions found; the census has gone vacuous"
    own = []
    for name, node in defs:
        calls = {n.func.id for n in ast.walk(node)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        if "commit_all" not in calls or any(
                isinstance(n, ast.Constant) and n.value == "commit" for n in ast.walk(node)):
            own.append(name)
    assert not own, (
        f"{', '.join(own)} define a `_commit_all` that does not delegate to "
        "`tests/_install_commit.py::commit_all`: call it instead of running git commit"
    )
