"""The one `_commit_all` the installer tests share (Phase 532, `Q-288`).

Six modules carried their own copy, and they had drifted three ways: two committed only
when something was staged (`Q-041`, Phase 212), three passed `check=False`, and
`test_install_loop_mode.py`'s did neither, so it would raise on the first no-op
`--update` a test committed after. Each module's `_commit_all` now calls this.

**Commit only when something is staged.** A no-op `--update` that leaves the tree clean
is the correct outcome (Phase 148: a no-op update must not dirty a clean consumer tree),
so an unconditional `git commit` fails on precisely the behaviour the installer is
supposed to have. Before Phase 212 these cycles were carried by vendored `.pyc` churn:
the tree was never actually clean, so the commit always had something to make.

**Any other commit failure raises.** `check=False` tolerated the empty stage, and also
every failure that is not one: a missing identity, a refusing hook, a broken index.
Measured at Phase 532 across the five modules that reached the tolerant copies: 43
commits failed, every one `nothing to commit`, so the strict form changes no outcome
there and loses nothing.
"""
from __future__ import annotations

import subprocess
from pathlib import Path


def commit_all(root: "str | Path", msg: str) -> None:
    """Stage everything under `root` and commit it, or do nothing when nothing is staged."""
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True)
    staged = subprocess.run(["git", "diff", "--cached", "--quiet"],
                            cwd=root, capture_output=True)
    if staged.returncode == 0:
        return  # nothing to commit: the tree is already clean, which is the goal
    if staged.returncode != 1:  # 1 is "differences staged"; anything else is git failing
        raise subprocess.CalledProcessError(staged.returncode, staged.args,
                                            staged.stdout, staged.stderr)
    subprocess.run(["git", "commit", "-qm", msg], cwd=root, check=True, capture_output=True)
