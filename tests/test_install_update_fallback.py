"""Integration tests for install.sh's unreachable-ancestor update fallback
(Phase 99, tester round).

When `install.sh --update` cannot reconstruct the OLD install (the lock's
sysop_commit is unreachable — e.g. force-pushed off every ref, as in the tester
snapshot-mirror update flow, where a plain `git fetch` can't restore it), Phase
24b previously hard-aborted. That made the documented tester update flow
unusable for a consumer who never touched a managed script.

The fallback proceeds WHEN the pre-update snapshot found no dirty managed paths
(nothing uncommitted to preserve), warning about the one case it cannot verify
without the ancestor: a *committed* edit to a managed script. It still aborts
when managed paths ARE dirty (the ISSUE-0024/0025 preservation guarantee).

These drive the real installer against scratch git consumers (the
test_install_*.py pattern).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL_SH = REPO_ROOT / "install.sh"
BOGUS_SHA = "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef"  # valid-format, unreachable


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _install(target, *extra):
    env = dict(os.environ)
    env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env["PATH"]
    return subprocess.run(
        ["bash", str(INSTALL_SH), str(target), *extra, "--yes"],
        capture_output=True, text=True, env=env,
    )


def _installed_with_unreachable_ancestor(root):
    """Fresh-install, then rewrite the lock's sysop_commit to an unreachable SHA
    (the force-pushed-away state) so the next --update cannot reconstruct."""
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@test")
    _git(root, "config", "user.name", "test")
    _git(root, "config", "commit.gpgsign", "false")
    _git(root, "commit", "-qm", "init", "--allow-empty")
    r = _install(root, "--packs", "")
    assert r.returncode == 0, r.stdout + r.stderr
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "sysop install")
    lock = root / ".claude/sysop.lock"
    data = json.loads(lock.read_text())
    data["sysop_commit"] = BOGUS_SHA
    lock.write_text(json.dumps(data, indent=2))
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "bogus lock (unreachable ancestor)")
    return root


def test_unreachable_ancestor_clean_tree_proceeds(tmp_path):
    target = _installed_with_unreachable_ancestor(tmp_path / "c")
    r = _install(target, "--update")
    combined = r.stdout + r.stderr
    assert r.returncode == 0, f"clean-tree update should proceed:\n{combined}"
    assert "committed-edit detection skipped" in combined, combined


def test_unreachable_ancestor_dirty_managed_path_aborts(tmp_path):
    """Non-tautological guard: the fallback does NOT blanket-skip preservation.
    A dirty in-scope managed path with an unreachable ancestor still aborts."""
    target = _installed_with_unreachable_ancestor(tmp_path / "c")
    script = target / "sysop/scripts/run_checks.sh"
    script.write_text(script.read_text() + "\n# local edit\n")  # uncommitted
    r = _install(target, "--update")
    combined = r.stdout + r.stderr
    assert r.returncode == 1, f"dirty-tree update should abort:\n{combined}"
    assert "requires a recoverable ancestor" in combined, combined


def test_accept_upstream_does_not_pass_the_dirty_abort_and_is_not_offered(tmp_path):
    """Phase 551: the abort listed `--accept-upstream <relpath>` as a way through, but the
    flag changes nothing at this check: what lets a re-run through is the pre-update
    snapshot, which has already committed the edit. Naming the dirty script still aborts,
    the options no longer offer the flag, and option 3 says what the snapshot did."""
    target = _installed_with_unreachable_ancestor(tmp_path / "c")
    script = target / "sysop/scripts/run_checks.sh"
    script.write_text(script.read_text() + "\n# local edit\n")  # uncommitted
    r = _install(target, "--update", "--accept-upstream", "sysop/scripts/run_checks.sh")
    combined = r.stdout + r.stderr
    assert r.returncode == 1, combined
    assert "requires a recoverable ancestor" in combined, combined
    options = combined[combined.index("Options:"):]
    assert "sysop-update.sh --accept-upstream" not in options, options
    assert "this run committed your edits as the" in options, options
    assert "pre-update snapshot" in options and "restore your edits from that commit" in options, options
    # Option 3 is true: the snapshot committed the edit, so a re-run finds a clean tree,
    # takes the clean-tree fallback, and the edit stays in the snapshot commit.
    snap = subprocess.run(["git", "-C", str(target), "log", "--format=%H %s"],
                          capture_output=True, text=True).stdout.splitlines()
    snap = [ln.split()[0] for ln in snap if "pre-update snapshot" in ln]
    assert len(snap) == 1, snap
    r2 = _install(target, "--update")
    assert r2.returncode == 0, r2.stdout + r2.stderr
    assert "committed-edit detection skipped" in r2.stdout + r2.stderr
    held = subprocess.run(["git", "-C", str(target), "show",
                           f"{snap[0]}:sysop/scripts/run_checks.sh"],
                          capture_output=True, text=True).stdout
    assert "# local edit" in held


def test_under_dry_run_option_3_says_to_commit_first(tmp_path):
    """`--dry-run` commits no snapshot, so option 3 says to commit the edits first and names
    no snapshot commit (the agy review); nothing is written."""
    target = _installed_with_unreachable_ancestor(tmp_path / "c")
    script = target / "sysop/scripts/run_checks.sh"
    script.write_text(script.read_text() + "\n# local edit\n")  # uncommitted
    head = subprocess.run(["git", "-C", str(target), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout
    r = _install(target, "--update", "--dry-run")
    combined = r.stdout + r.stderr
    assert r.returncode == 1, combined
    options = combined[combined.index("Options:"):]
    assert "commit your edits to the managed paths" in options, options
    assert "DRY-RUN" not in options and "pre-update snapshot" not in options, options
    assert subprocess.run(["git", "-C", str(target), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout == head
