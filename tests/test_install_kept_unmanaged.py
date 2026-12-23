"""`--update` keeps a `sysop/scripts` file that is the consumer's, out of the lock.

Two shapes. An edited copy this update does not install (a `--ref` back to a release
that predates the script, or a release that dropped it) used to be removed by the
obsolete-path sweep with one `remove:` line; it now stays, unmanaged, with a `⚠ keep:` line.
And a file the old lock did not list (the copy kept above, or the consumer's own file at a
name Sysop later ships) used to be overwritten by `copy_file` at exit 0 when an update
shipped that name; it now stays unless `--accept-upstream` names it. `--force` and a
full → loop downgrade remove as before.

They drive `install.sh` from a scratch source (copied from this checkout's working tree and
committed), never from this checkout: `reconstruct_old_install` registers temporary worktrees
in the source repo.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
_GIT_ISOLATION = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}

NEW = "sysop/scripts/zz_new.sh"
NEW_SRC = "core/companion/scripts/zz_new.sh"
UPSTREAM = "#!/bin/bash\necho upstream\n"
EDIT = "# consumer edit\n"
KEEP_UNSHIPPED = (f"⚠ keep: {NEW} (consumer-modified since ", "and this update does not install it, "
                  "so it is yours and no longer managed; git rm it if you do not want it)")
ROW_UNSHIPPED = f"⊘  {NEW}   (edited; this update does not install it; git rm it if you do not want it)"
KEEP_UNLISTED = (f"⚠ keep: {NEW} (your last install did not manage it, and it differs from this "
                 f"update's copy, so it is yours and not updated; use --accept-upstream {NEW} to "
                 "take Sysop's)")
ROW_UNLISTED = (f"⊘  {NEW}   (not in your last install; differs from this update's copy; "
                "--accept-upstream to take Sysop's)")
BLOCK = "kept as yours, no longer managed"


def _env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env["PATH"]
    env.update(_GIT_ISOLATION)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _git(cwd, *args):
    return subprocess.run(["git", *args], cwd=str(cwd), check=True, capture_output=True,
                          text=True, env=_env()).stdout.strip()


def _identity(repo):
    _git(repo, "config", "user.email", "test@test")
    _git(repo, "config", "user.name", "test")
    _git(repo, "config", "commit.gpgsign", "false")


def _commit(repo, msg):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", msg, "--allow-empty")


def _run(src, target, *extra):
    res = subprocess.run(
        ["bash", str(src / "install.sh"), str(target), *extra, "--yes"],
        capture_output=True, text=True, env=_env(), cwd=str(target),
        stdin=subprocess.DEVNULL, timeout=900,
    )
    out = res.stdout + res.stderr
    assert res.returncode == 0, out
    return out


def _managed(tgt):
    return json.loads((tgt / ".claude" / "sysop.lock").read_text())["managed_paths"]


def _close_arms():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "close_arms_552", REPO_ROOT / "core/companion/scripts/close_arms.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _lock_text(tgt):
    return (tgt / ".claude" / "sysop.lock").read_text()


@pytest.fixture(scope="module")
def pristine(tmp_path_factory):
    """Source A (this tree), then B (A + zz_new.sh); the target installed at B."""
    base = tmp_path_factory.mktemp("kept_unmanaged")
    src = base / "src"
    src.mkdir()
    shutil.copy2(REPO_ROOT / "install.sh", src / "install.sh")
    for d in ("core", "packs"):
        shutil.copytree(REPO_ROOT / d, src / d,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".venv"))
    _git(src, "init", "-q", "-b", "main")
    _identity(src)
    _commit(src, "source A")
    (src / NEW_SRC).write_text(UPSTREAM)
    _commit(src, "source B adds zz_new.sh")

    tgt = base / "tgt"
    tgt.mkdir()
    _git(tgt, "init", "-q", "-b", "main")
    _identity(tgt)
    (tgt / "README.md").write_text("# scratch\n")
    _commit(tgt, "seed")
    _run(src, tgt, "--packs", "", "--no-arm-hooks")
    _commit(tgt, "installed at B")
    assert NEW in _managed(tgt)
    return src, tgt


@pytest.fixture
def setup(pristine, tmp_path):
    src0, tgt0 = pristine
    src = tmp_path / "src"
    subprocess.run(["git", "clone", "-q", str(src0), str(src)], check=True,
                   capture_output=True, env=_env())
    _identity(src)
    tgt = tmp_path / "tgt"
    shutil.copytree(tgt0, tgt, symlinks=True)
    yield src, tgt
    left = [ln for ln in _git(src, "worktree", "list", "--porcelain").splitlines()
            if ln.startswith("worktree ")][1:]
    for line in left:
        subprocess.run(["git", "-C", str(src), "worktree", "remove", "--force",
                        line[len("worktree "):]], capture_output=True, env=_env())
    assert not left, left


def _a(src):
    return _git(src, "rev-parse", "HEAD~1")


def _edit(tgt, commit=True):
    p = tgt / NEW
    p.write_text(p.read_text() + EDIT)
    if commit:
        _commit(tgt, "consumer edit")
    return p.read_text()


def _assert_kept_unshipped(out, tgt, text):
    assert (tgt / NEW).read_text() == text, out
    assert KEEP_UNSHIPPED[0] in out and KEEP_UNSHIPPED[1] in out, out
    assert ROW_UNSHIPPED in out and BLOCK in out, out
    assert f"remove: {NEW}" not in out, out
    assert "zz_new" not in _lock_text(tgt), _lock_text(tgt)


def test_a_ref_back_keeps_an_edited_copy_the_release_lacks(setup):
    src, tgt = setup
    text = _edit(tgt)
    out = _run(src, tgt, "--update", "--ref", _a(src))
    _assert_kept_unshipped(out, tgt, text)


def test_a_release_that_drops_the_script_keeps_the_edited_copy(setup):
    src, tgt = setup
    text = _edit(tgt)
    _git(src, "rm", "-q", NEW_SRC)
    _commit(src, "source C drops zz_new.sh")
    out = _run(src, tgt, "--update")
    _assert_kept_unshipped(out, tgt, text)


def test_an_uncommitted_edit_is_snapshotted_and_kept(setup):
    src, tgt = setup
    text = _edit(tgt, commit=False)
    out = _run(src, tgt, "--update", "--ref", _a(src))
    assert "snapshot commit:" in out, out
    _assert_kept_unshipped(out, tgt, text)


def test_an_unedited_copy_the_release_lacks_is_still_removed(setup):
    src, tgt = setup
    out = _run(src, tgt, "--update", "--ref", _a(src))
    assert f"remove: {NEW}" in out, out
    assert not (tgt / NEW).exists()
    assert "⚠ keep:" not in out and BLOCK not in out, out


def test_a_dry_run_plans_the_keep_and_writes_nothing(setup):
    src, tgt = setup
    text = _edit(tgt)
    lock = _lock_text(tgt)
    out = _run(src, tgt, "--update", "--ref", _a(src), "--dry-run")
    assert KEEP_UNSHIPPED[1] in out and ROW_UNSHIPPED in out, out
    assert (tgt / NEW).read_text() == text
    assert _lock_text(tgt) == lock


def test_force_removes_the_edited_copy_as_before(setup):
    src, tgt = setup
    _edit(tgt)
    out = _run(src, tgt, "--update", "--ref", _a(src), "--force")
    assert f"remove: {NEW}" in out, out
    assert not (tgt / NEW).exists()


def test_accept_upstream_naming_a_kept_copy_says_there_is_nothing_to_take(setup):
    src, tgt = setup
    text = _edit(tgt)
    out = _run(src, tgt, "--update", "--ref", _a(src), "--accept-upstream", NEW)
    _assert_kept_unshipped(out, tgt, text)
    assert (f"accept-upstream: {NEW} is not in this update, so there is no copy to take; it "
            "stays as yours (git rm it to remove it)") in out, out
    assert f"accept-upstream: {NEW} not in preserved set" not in out, out


def _keep_then_commit(src, tgt):
    text = _edit(tgt)
    _run(src, tgt, "--update", "--ref", _a(src))
    _commit(tgt, "update to A")
    return text


def test_a_later_update_that_does_not_ship_it_leaves_the_kept_copy_alone(setup):
    src, tgt = setup
    text = _keep_then_commit(src, tgt)
    out = _run(src, tgt, "--update", "--ref", _a(src))
    assert (tgt / NEW).read_text() == text
    assert NEW not in out and BLOCK not in out, out


def test_an_update_that_ships_the_name_again_keeps_the_kept_copy(setup):
    src, tgt = setup
    text = _keep_then_commit(src, tgt)
    out = _run(src, tgt, "--update")
    assert (tgt / NEW).read_text() == text, out
    assert KEEP_UNLISTED in out and ROW_UNLISTED in out and BLOCK in out, out
    assert f"copy: {NEW_SRC}" not in out, out
    assert NEW not in _managed(tgt)
    # The skills expect this release's copy, so `begin` names the kept one.
    assert json.loads(_lock_text(tgt)).get("kept_behind_upstream") == [NEW]
    assert [k.split(" ", 1)[0] for k in _close_arms().kept_scripts(tgt)] == [NEW]


def test_accept_upstream_takes_sysops_copy_of_an_unlisted_file(setup):
    src, tgt = setup
    _keep_then_commit(src, tgt)
    out = _run(src, tgt, "--update", "--accept-upstream", NEW)
    assert (tgt / NEW).read_text() == UPSTREAM, out
    assert NEW in _managed(tgt)
    assert "⚠ keep:" not in out and "stale --accept-upstream" not in out, out


def test_an_unlisted_file_equal_to_this_updates_copy_is_managed_again(setup):
    src, tgt = setup
    _keep_then_commit(src, tgt)
    (tgt / NEW).write_text(UPSTREAM)
    _commit(tgt, "consumer drops the edit")
    out = _run(src, tgt, "--update")
    assert NEW in _managed(tgt)
    assert "⚠ keep:" not in out and BLOCK not in out, out


def test_the_consumers_own_hook_at_a_newly_shipped_name_is_kept(setup):
    src, tgt = setup
    own = "#!/bin/bash\n# the consumer's own pre-zz\n"
    (tgt / "sysop/scripts/hooks/pre-zz").write_text(own)
    _commit(tgt, "consumer's own hook")
    (src / "core/companion/git-hooks/pre-zz").write_text("#!/bin/bash\n# Sysop's\n")
    _commit(src, "source D ships pre-zz")
    out = _run(src, tgt, "--update")
    assert (tgt / "sysop/scripts/hooks/pre-zz").read_text() == own, out
    assert ("⚠ keep: sysop/scripts/hooks/pre-zz (your last install did not manage it, and it "
            "differs from this update's copy, so it is yours and not updated; move it aside and "
            "re-run to take Sysop's)") in out, out
    assert "--accept-upstream sysop/scripts/hooks/pre-zz" not in out, out
    assert "sysop/scripts/hooks/pre-zz" not in _managed(tgt)
    assert "pre-zz" not in json.dumps(json.loads(_lock_text(tgt)).get("kept_behind_upstream"))


def test_a_full_to_loop_downgrade_still_removes_an_edited_lifecycle_script(setup):
    src, tgt = setup
    rel = "sysop/scripts/backfill_completed_dates.py"
    p = tgt / rel
    p.write_text(p.read_text() + "# consumer edit\n")
    _commit(tgt, "consumer edit")
    out = _run(src, tgt, "--update", "--mode", "loop")
    assert f"remove: {rel}" in out, out
    assert not p.exists()
    assert "⚠ keep:" not in out, out


def test_force_overwrites_an_unlisted_file_as_before(setup):
    src, tgt = setup
    _keep_then_commit(src, tgt)
    out = _run(src, tgt, "--update", "--force")
    assert (tgt / NEW).read_text() == UPSTREAM, out
    assert "⚠ keep:" not in out, out


def test_a_lock_listing_no_paths_keeps_nothing_as_unlisted(setup):
    """With no `managed_paths` every file would read as unlisted: the rule reads nothing."""
    src, tgt = setup
    lock = tgt / ".claude" / "sysop.lock"
    data = json.loads(lock.read_text())
    del data["managed_paths"]
    lock.write_text(json.dumps(data, indent=2) + "\n")
    _edit(tgt)
    out = _run(src, tgt, "--update")
    assert "⚠ keep:" not in out and BLOCK not in out, out
    assert f"⚠ preserved: {NEW}" in out, out


def test_accept_upstream_after_an_unlisted_keep_takes_sysops_copy(setup):
    """The keep line's own advice, followed on the next run: the lock is now at a release that
    ships the name, so the old install's copy exists and Phase 24b's block must not preserve it."""
    src, tgt = setup
    _keep_then_commit(src, tgt)
    out = _run(src, tgt, "--update")
    assert KEEP_UNLISTED in out, out
    _commit(tgt, "update to B, kept")
    out = _run(src, tgt, "--update", "--accept-upstream", NEW)
    assert (tgt / NEW).read_text() == UPSTREAM, out
    assert NEW in _managed(tgt)
    assert f"⚠ preserved: {NEW}" not in out and "⚠ keep:" not in out, out
    assert "kept_behind_upstream" not in _lock_text(tgt)


def test_dropping_a_pack_keeps_its_edited_script(setup):
    """The old install's copy of a dropped pack's script is in the shadow (the old lock's
    packs are rebuilt too), so the sweep can tell an edited one from an untouched one."""
    src, tgt = setup
    _run(src, tgt, "--update", "--packs", "python")
    _commit(tgt, "add the python pack")
    rel = "sysop/scripts/shared_cli.py"
    p = tgt / rel
    text = p.read_text() + EDIT
    p.write_text(text)
    _commit(tgt, "consumer edit")
    out = _run(src, tgt, "--update", "--packs", "nextjs-react")
    assert p.read_text() == text, out
    assert f"⚠ keep: {rel} (consumer-modified since " in out, out
    assert f"remove: {rel}" not in out, out
    assert rel not in _managed(tgt)


def test_dropping_a_pack_still_removes_its_untouched_script(setup):
    src, tgt = setup
    _run(src, tgt, "--update", "--packs", "python")
    _commit(tgt, "add the python pack")
    out = _run(src, tgt, "--update", "--packs", "nextjs-react")
    assert "remove: sysop/scripts/shared_cli.py" in out, out
    assert not (tgt / "sysop/scripts/shared_cli.py").exists()


def test_a_downgrade_keeps_an_edited_script_that_is_not_a_lifecycle_path(setup):
    src, tgt = setup
    text = _edit(tgt)
    _git(src, "rm", "-q", NEW_SRC)
    _commit(src, "source C drops zz_new.sh")
    out = _run(src, tgt, "--update", "--mode", "loop")
    _assert_kept_unshipped(out, tgt, text)


def test_a_one_line_append_counts_as_one_added_line(setup):
    src, tgt = setup
    _edit(tgt)
    out = _run(src, tgt, "--update", "--ref", _a(src))
    assert f"{NEW}  (+1 / -0 vs old Sysop install)" in out, out


def test_accept_upstream_never_copies_into_a_directory_at_an_unlisted_path(setup):
    """`cp` into a directory writes `<dir>/<name>` and would record the directory; a link or a
    non-file is moved aside by hand, like a hook, and the flag is not reported stale."""
    src, tgt = setup
    _keep_then_commit(src, tgt)
    (tgt / NEW).unlink()
    (tgt / NEW).mkdir()
    (tgt / NEW / "mine.txt").write_text("mine\n")
    _commit(tgt, "a directory at the name")
    out = _run(src, tgt, "--update", "--accept-upstream", NEW)
    assert sorted(p.name for p in (tgt / NEW).iterdir()) == ["mine.txt"], out
    assert (f"⚠ keep: {NEW} (your last install did not manage it, and it differs from this "
            "update's copy, so it is yours and not updated; move it aside and re-run to take "
            "Sysop's)") in out, out
    assert NEW not in _managed(tgt)
    assert "stale --accept-upstream" not in out and "Is a directory" not in out, out
