"""`--update` says whether upstream also changed a consumer-modified script it keeps.

Phase 24b keeps a consumer-modified `sysop/scripts/*` or `sysop/scripts/hooks/*` file on
`--update` unless `--accept-upstream` names it. It compared the consumer's copy with the old
install's copy only, so a file upstream left alone and a file upstream rewrote under the
consumer's patch printed the same `⚠ preserved:` line, and the update exited 0 with a kept
copy the refreshed skills no longer matched (GDP's ISSUE-0323: its patched `review_pins.py`
would have been kept through the release that rewrote the script, and every `/review-close`
would then stop at `reap`). The third comparison is this update's copy against the copy the
consumer's edit was based on (the lock's `kept_base`, else the old install's copy; Phase 548):
these tests pin both answers, the byte-equal case, the `--dry-run` and `--ref`
spellings, and a sweep that no file reads "changed" when upstream moved nothing.

They drive `install.sh` from a scratch source (copied from this checkout's working tree and
committed), never from this checkout: `reconstruct_old_install` registers temporary worktrees
in the source repo.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
_GIT_ISOLATION = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}

CHANGED = "sysop/scripts/review_pins.py"
CHANGED_SRC = "core/companion/scripts/review_pins.py"
UNCHANGED = "sysop/scripts/run_checks.sh"
CONSUMER_EDIT = "\n# consumer local patch\n"
UPSTREAM_EDIT = "\n# upstream change after the install\n"

ALSO = "upstream's copy differs from the one your edit was based on"
NEUTRAL = ", so yours may lack a change this release has, or hold one it lacks"
SAME = "upstream unchanged since then"
BACK = "upstream's copy is back to the one your edit was based on"
ROW_CHANGED = "(consumer-modified; UPSTREAM DIFFERS from its base; --accept-upstream to overwrite)"
ROW_SAME = "(consumer-modified; upstream unchanged from its base; --accept-upstream to overwrite)"
BLOCK = "⚠ upstream's copy of"
HOOK = "sysop/scripts/hooks/pre-commit"
HOOK_ROW_CHANGED = "(consumer-modified hook; Sysop's git-hooks/ CHANGED; merge by hand)"
HOOK_ROW_SAME = "(consumer-modified hook; Sysop's git-hooks/ unchanged)"
HOOK_BLOCK = "⚠ Sysop's git hooks differ between your last install and this update"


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


def _append(path: Path, text: str):
    path.write_text(path.read_text() + text)


def _note(out, rel):
    """The per-file note `copy_file` printed for `rel` (preserved or matches), or None."""
    m = re.search(rf"^\s*• (?:⚠ preserved|✓ matches upstream): {re.escape(rel)} \((.*)\)$",
                  out, re.M)
    return m.group(0) if m else None


@pytest.fixture(scope="module")
def pristine(tmp_path_factory):
    base = tmp_path_factory.mktemp("preserved_upstream")
    src = base / "src"
    src.mkdir()
    shutil.copy2(REPO_ROOT / "install.sh", src / "install.sh")
    for d in ("core", "packs"):
        shutil.copytree(REPO_ROOT / d, src / d,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".venv"))
    _git(src, "init", "-q", "-b", "main")
    _identity(src)
    _commit(src, "source A")

    tgt = base / "tgt"
    tgt.mkdir()
    _git(tgt, "init", "-q", "-b", "main")
    _identity(tgt)
    (tgt / "README.md").write_text("# scratch\n")
    _commit(tgt, "seed")
    _run(src, tgt, "--packs", "", "--no-arm-hooks")
    _commit(tgt, "installed at A")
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


def _patch_both_and_move_one(src, tgt):
    """The consumer patches both scripts; upstream then changes only CHANGED."""
    _append(tgt / CHANGED, CONSUMER_EDIT)
    _append(tgt / UNCHANGED, CONSUMER_EDIT)
    _commit(tgt, "consumer patches")
    _append(src / CHANGED_SRC, UPSTREAM_EDIT)
    _commit(src, "source B")


def _assert_marked(out, src):
    changed, same = _note(out, CHANGED), _note(out, UNCHANGED)
    assert changed and ALSO in changed and "⚠ preserved:" in changed, out
    assert same and SAME in same and ALSO not in same, out
    assert f"↻  {CHANGED}   {ROW_CHANGED}" in out, out
    assert f"↻  {UNCHANGED}   {ROW_SAME}" in out, out
    assert f"{BLOCK} 1 of them differs from the one your edit was based on." in out, out
    assert NEUTRAL in changed, out
    diffs = re.findall(r"^\s+git -C (\S+) diff (\S+) -- (\S+)$", out, re.M)
    # Source A, the install's commit: HEAD~1, since `_patch_both_and_move_one` committed B.
    old = _git(src, "rev-parse", "--short=12", "HEAD~1")
    assert diffs == [(str(src), old, CHANGED_SRC)], (diffs, out)


def test_a_kept_copy_says_whether_upstream_changed_it(setup):
    src, tgt = setup
    _patch_both_and_move_one(src, tgt)
    out = _run(src, tgt, "--update", "--packs", "")
    _assert_marked(out, src)
    # Both copies are still the consumer's: the message changed, not the decision.
    assert (tgt / CHANGED).read_text().endswith(CONSUMER_EDIT)
    assert (tgt / UNCHANGED).read_text().endswith(CONSUMER_EDIT)
    # The printed command shows upstream's change and nothing of the consumer's.
    m = re.search(r"^\s+(git -C \S+ diff \S+ -- \S+)$", out, re.M)
    assert m, out
    shown = subprocess.run(m.group(1), shell=True, capture_output=True, text=True,
                           env=_env()).stdout
    assert "+# upstream change after the install" in shown, shown
    assert "consumer local patch" not in shown, shown


def test_dry_run_marks_the_same_paths(setup):
    src, tgt = setup
    _patch_both_and_move_one(src, tgt)
    out = _run(src, tgt, "--update", "--packs", "", "--dry-run")
    _assert_marked(out, src)


def test_a_copy_already_equal_to_upstream_is_not_reported_preserved(setup):
    """The consumer applied upstream's change by hand before it shipped: nothing is kept
    back, and an --accept-upstream entry for it is not reported stale."""
    src, tgt = setup
    _append(src / CHANGED_SRC, UPSTREAM_EDIT)
    _commit(src, "source B")
    shutil.copy2(src / CHANGED_SRC, tgt / CHANGED)
    _commit(tgt, "consumer takes the fix early")
    out = _run(src, tgt, "--update", "--packs", "", "--accept-upstream", CHANGED)
    note = _note(out, CHANGED)
    assert note and "✓ matches upstream:" in note, out
    assert f"preserved: {CHANGED}" not in out, out
    assert f"↻  {CHANGED} " not in out, out  # no summary row either
    assert f"accept-upstream: {CHANGED} not in preserved set" not in out, out
    assert BLOCK not in out, out
    assert (tgt / CHANGED).read_bytes() == (src / CHANGED_SRC).read_bytes()


def test_accept_upstream_still_overwrites_a_changed_file(setup):
    src, tgt = setup
    _patch_both_and_move_one(src, tgt)
    out = _run(src, tgt, "--update", "--packs", "", "--accept-upstream", CHANGED)
    assert f"↻ accept-upstream: {CHANGED}" in out, out
    assert (tgt / CHANGED).read_bytes() == (src / CHANGED_SRC).read_bytes()
    assert BLOCK not in out, out
    assert f"↻  {UNCHANGED}   {ROW_SAME}" in out, out


def test_under_ref_the_command_names_the_clone_and_the_pinned_commit(setup):
    """--ref installs from a temporary worktree the EXIT trap removes, so the printed
    command must name the persistent clone and the commit it pinned."""
    src, tgt = setup
    _patch_both_and_move_one(src, tgt)
    pinned = _git(src, "rev-parse", "--short=12", "HEAD")
    _commit(src, "source C, past the pin")
    out = _run(src, tgt, "--update", "--packs", "", "--ref", pinned)
    m = re.search(r"^\s+git -C (\S+) diff (\S+) (\S+) -- (\S+)$", out, re.M)
    assert m, out
    assert (m.group(1), m.group(3), m.group(4)) == (str(src), pinned, CHANGED_SRC), out
    assert re.match(r"[0-9a-f]{12}$", m.group(2)), out
    shown = subprocess.run(m.group(0).strip(), shell=True, capture_output=True, text=True,
                           env=_env()).stdout
    assert "+# upstream change after the install" in shown, shown


def test_no_kept_copy_reads_changed_when_upstream_moved_no_script(setup):
    """The false-positive sweep: every in-scope file is patched, and upstream's only new
    commit touches no script. The ancestor is a rebuilt install, not a checkout, so any
    installer rewrite of an in-scope file after the copy would read as an upstream change."""
    src, tgt = setup
    scripts = tgt / "sysop" / "scripts"
    patched = [p for p in sorted(scripts.iterdir()) if p.is_file() and not p.is_symlink()]
    patched += [p for p in sorted((scripts / "hooks").iterdir())
                if p.is_file() and not p.is_symlink()]
    assert len(patched) > 20, patched
    for p in patched:
        _append(p, CONSUMER_EDIT)
    _commit(tgt, "consumer patches every in-scope file")
    _append(src / "core" / "companion" / "docs" / "WORKFLOW.md", "\n<!-- moved -->\n")
    _commit(src, "source B, no script touched")
    out = _run(src, tgt, "--update", "--packs", "")
    kept = re.findall(r"^\s*• ⚠ preserved: (\S+) ", out, re.M)
    assert sorted(kept) == sorted(str(p.relative_to(tgt)) for p in patched), out
    assert ALSO not in out and "UPSTREAM DIFFERS" not in out and BLOCK not in out, out


# ── `Q-765`: the lock records each kept script upstream changed ──────────────────────

def _lock(tgt):
    import json
    return json.loads((tgt / ".claude" / "sysop.lock").read_text())


def _blob(src, commit, path):
    return _git(src, "rev-parse", f"{commit}:{path}")


def test_the_lock_records_a_kept_script_upstream_changed_and_begin_names_it(setup):
    src, tgt = setup
    _patch_both_and_move_one(src, tgt)
    out = _run(src, tgt, "--update", "--packs", "")
    assert _lock(tgt)["kept_behind_upstream"] == [CHANGED], out
    keys = list(_lock(tgt))
    assert keys.index("kept_behind_upstream") + 1 == keys.index("kept_base") == keys.index("managed_paths") - 1
    a = _git(src, "rev-parse", "HEAD~1")
    assert _lock(tgt)["kept_base"] == {CHANGED: {"commit": a, "blob": _blob(src, a, CHANGED_SRC)}}, out
    assert "The lock records each kept script (not a hook template) under kept_behind_upstream," in out, out
    # The installed `begin`, with the installed skill's own stamp, names it and goes on.
    skill = (tgt / ".claude" / "skills" / "review-close" / "SKILL.md").read_text()
    line = next(ln for ln in skill.splitlines()
                if ln.startswith("python3 sysop/scripts/close_arms.py begin "))
    words = line.split()[4:]
    res = subprocess.run([sys.executable, "sysop/scripts/close_arms.py", "begin", "", *words],
                         cwd=str(tgt), capture_output=True, text=True, env=_env())
    assert res.returncode == 0, res.stderr
    kept = [ln for ln in res.stdout.splitlines() if ln.startswith("KEPT: ")]
    assert len(kept) == 1 and kept[0].startswith(f"KEPT: {CHANGED} ("), res.stdout


def test_the_record_holds_through_an_update_that_moves_no_script(setup):
    """The second update's old install is B, against which upstream moved nothing; the
    recorded base is A's copy, so the entry holds, the note says so, and the printed diff
    starts at A rather than at B."""
    src, tgt = setup
    a = _git(src, "rev-parse", "HEAD")
    _patch_both_and_move_one(src, tgt)
    _run(src, tgt, "--update", "--packs", "")
    _commit(tgt, "update to B")
    _append(src / "core" / "companion" / "docs" / "WORKFLOW.md", "\n<!-- moved -->\n")
    _commit(src, "source C, no script touched")
    out = _run(src, tgt, "--update", "--packs", "")
    note = _note(out, CHANGED)
    assert note and ALSO in note and f"(at {a[:12]})" in note, out
    assert _lock(tgt)["kept_behind_upstream"] == [CHANGED], out
    assert _lock(tgt)["kept_base"][CHANGED]["commit"] == a, out
    diffs = re.findall(r"^\s+git -C (\S+) diff (\S+) -- (\S+)$", out, re.M)
    assert diffs == [(str(src), a[:12], CHANGED_SRC)], (diffs, out)


def test_taking_upstream_clears_the_record(setup):
    src, tgt = setup
    _patch_both_and_move_one(src, tgt)
    _run(src, tgt, "--update", "--packs", "")
    _commit(tgt, "update to B")
    out = _run(src, tgt, "--update", "--packs", "", "--accept-upstream", CHANGED)
    assert "kept_behind_upstream" not in _lock(tgt), out
    assert f"↻  {UNCHANGED}   {ROW_SAME}" in out, out   # still kept, never recorded


def test_no_record_without_an_upstream_change_or_on_a_dry_run(setup):
    src, tgt = setup
    before = (tgt / ".claude" / "sysop.lock").read_bytes()
    _patch_both_and_move_one(src, tgt)
    _run(src, tgt, "--update", "--packs", "", "--dry-run")
    assert (tgt / ".claude" / "sysop.lock").read_bytes() == before
    _run(src, tgt, "--update", "--packs", "", "--accept-upstream", CHANGED)
    assert "kept_behind_upstream" not in _lock(tgt)


def test_a_re_adopt_carries_the_record(setup):
    """`--adopt` copies nothing, so a kept copy it re-anchors still lacks upstream's change."""
    import json
    src, tgt = setup
    _patch_both_and_move_one(src, tgt)
    _run(src, tgt, "--update", "--packs", "")
    lock = _lock(tgt)
    lock["sysop_commit"] = "unknown"      # no valid anchor: the re-adopt shape
    (tgt / ".claude" / "sysop.lock").write_text(json.dumps(lock, indent=2) + "\n")
    _commit(tgt, "update to B, anchor lost")
    base = _lock(tgt)["kept_base"]
    out = _run(src, tgt, "--adopt", "--packs", "")
    assert _lock(tgt)["kept_behind_upstream"] == [CHANGED], out
    assert _lock(tgt)["kept_base"] == base, out


def test_a_re_adopt_drops_a_malformed_base_and_keeps_the_entry(setup):
    """The re-adopt checks a carried base as the update's loader does: a base that is not a
    commit and a blob id is dropped, and the entry carries as one with no recorded base."""
    import json
    src, tgt = setup
    _patch_both_and_move_one(src, tgt)
    _run(src, tgt, "--update", "--packs", "")
    lock = _lock(tgt)
    lock["sysop_commit"] = "unknown"
    lock["kept_base"] = {CHANGED: {"commit": "not-hex", "blob": "x"}}
    (tgt / ".claude" / "sysop.lock").write_text(json.dumps(lock, indent=2) + "\n")
    _commit(tgt, "update to B, anchor lost, base hand-mangled")
    out = _run(src, tgt, "--adopt", "--packs", "")
    assert _lock(tgt)["kept_behind_upstream"] == [CHANGED], out
    assert "kept_base" not in _lock(tgt), out


def test_a_re_adopt_drops_an_entry_whose_file_is_gone(setup):
    import json
    src, tgt = setup
    _patch_both_and_move_one(src, tgt)
    _run(src, tgt, "--update", "--packs", "")
    lock = _lock(tgt)
    lock["sysop_commit"] = "unknown"
    (tgt / ".claude" / "sysop.lock").write_text(json.dumps(lock, indent=2) + "\n")
    (tgt / CHANGED).unlink()
    _commit(tgt, "update to B, anchor lost, kept script deleted")
    out = _run(src, tgt, "--adopt", "--packs", "")
    assert "kept_behind_upstream" not in _lock(tgt), out


def test_a_kept_hook_template_is_not_recorded(setup):
    """No skill passes a hook template anything (git runs the armed copy), so a kept one is
    reported as kept and left out of the record (the round, lens B)."""
    src, tgt = setup
    _append(tgt / "sysop/scripts/hooks/pre-commit", CONSUMER_EDIT)
    _commit(tgt, "consumer patches the hook")
    _append(src / "core/companion/git-hooks/pre-commit", UPSTREAM_EDIT)
    _commit(src, "source B, the hook changed")
    out = _run(src, tgt, "--update", "--packs", "")
    assert f"↻  {HOOK}   {HOOK_ROW_CHANGED}" in out, out
    assert "kept_behind_upstream" not in _lock(tgt), out


# ── Phase 548 (`Q-765` (b)): the record is keyed on the kept copy's base ─────────────
# A kept copy's entry is true exactly when this update's copy differs from the copy the
# consumer's edit was based on. Keying it on which way the update moved was measured wrong
# on four of these five shapes, so each is pinned here.

def _patch_and_update_to_b(src, tgt):
    """Install at A (the fixture), patch CHANGED, upstream B changes it, update to B."""
    a = _git(src, "rev-parse", "HEAD")
    _append(tgt / CHANGED, CONSUMER_EDIT)
    _commit(tgt, "consumer patch")
    _append(src / CHANGED_SRC, UPSTREAM_EDIT)
    _commit(src, "source B")
    _run(src, tgt, "--update", "--packs", "")
    _commit(tgt, "update to B")
    assert _lock(tgt)["kept_behind_upstream"] == [CHANGED]
    return a


def test_a_move_back_to_the_base_clears_the_record(setup):
    """The filed case: kept at B, then `--ref A`. The kept copy is A's plus the patch, the
    same release as the scripts, so nothing is recorded and the note says it is back."""
    src, tgt = setup
    a = _patch_and_update_to_b(src, tgt)
    out = _run(src, tgt, "--update", "--packs", "", "--ref", a[:12])
    note = _note(out, CHANGED)
    assert note and BACK in note and ALSO not in note and f"(at {a[:12]})" in note, out
    assert BLOCK not in out, out
    assert "kept_behind_upstream" not in _lock(tgt) and "kept_base" not in _lock(tgt), out
    assert (tgt / CHANGED).read_text().endswith(CONSUMER_EDIT)


def test_a_move_back_to_a_middle_release_keeps_the_record(setup):
    """A0 → A1 → B change the file; kept from A0, updated to B, then `--ref A1`. The copy
    still lacks A1's change: a rule that dropped every backward move would lose this."""
    src, tgt = setup
    a0 = _git(src, "rev-parse", "HEAD")
    _append(tgt / CHANGED, CONSUMER_EDIT)
    _commit(tgt, "consumer patch")
    _append(src / CHANGED_SRC, "\n# a1\n")
    _commit(src, "source A1")
    a1 = _git(src, "rev-parse", "HEAD")
    _append(src / CHANGED_SRC, "\n# b\n")
    _commit(src, "source B")
    _run(src, tgt, "--update", "--packs", "")
    _commit(tgt, "update to B")
    out = _run(src, tgt, "--update", "--packs", "", "--ref", a1[:12])
    note = _note(out, CHANGED)
    assert note and ALSO in note and f"(at {a0[:12]})" in note, out
    assert _lock(tgt)["kept_behind_upstream"] == [CHANGED], out
    assert _lock(tgt)["kept_base"][CHANGED] == {"commit": a0, "blob": _blob(src, a0, CHANGED_SRC)}
    m = re.search(r"^\s+git -C (\S+) diff (\S+) (\S+) -- (\S+)$", out, re.M)
    assert m and (m.group(2), m.group(3)) == (a0[:12], a1[:12]), out


def test_a_copy_ahead_of_the_release_is_recorded_in_neutral_words(setup):
    """Updated clean to B, patched there, then `--ref A`: the kept copy holds B's change,
    which this release lacks. The mismatch is real, so it is recorded, and the note does not
    claim the copy lacks anything."""
    src, tgt = setup
    a = _git(src, "rev-parse", "HEAD")
    _append(src / CHANGED_SRC, UPSTREAM_EDIT)
    _commit(src, "source B")
    b = _git(src, "rev-parse", "HEAD")
    _run(src, tgt, "--update", "--packs", "")
    _commit(tgt, "update to B, unpatched")
    _append(tgt / CHANGED, CONSUMER_EDIT)
    _commit(tgt, "consumer patch at B")
    out = _run(src, tgt, "--update", "--packs", "", "--ref", a[:12])
    note = _note(out, CHANGED)
    assert note and ALSO in note and NEUTRAL in note and f"(at {b[:12]})" in note, out
    assert "lacks that change" not in out, out
    assert _lock(tgt)["kept_base"][CHANGED]["commit"] == b, out


def test_an_upstream_revert_to_the_base_clears_the_record(setup):
    """No move back at all: kept at B, then upstream C restores A's bytes. The kept copy's
    base is A's, so C's copy is its base and nothing is recorded."""
    src, tgt = setup
    original = (src / CHANGED_SRC).read_bytes()
    _patch_and_update_to_b(src, tgt)
    (src / CHANGED_SRC).write_bytes(original)
    _commit(src, "source C reverts B's change")
    out = _run(src, tgt, "--update", "--packs", "")
    note = _note(out, CHANGED)
    assert note and BACK in note, out
    assert "kept_behind_upstream" not in _lock(tgt), out


def test_a_move_back_that_leaves_the_file_alone_keeps_the_record(setup):
    """Kept at B, updated to C (docs only), then `--ref B`: the file is the same at B and
    C, and still differs from the base A, so the entry holds."""
    src, tgt = setup
    a = _patch_and_update_to_b(src, tgt)
    b = _git(src, "rev-parse", "HEAD")
    _append(src / "core" / "companion" / "docs" / "WORKFLOW.md", "\n<!-- c -->\n")
    _commit(src, "source C, docs only")
    _run(src, tgt, "--update", "--packs", "")
    _commit(tgt, "update to C")
    out = _run(src, tgt, "--update", "--packs", "", "--ref", b[:12])
    assert _lock(tgt)["kept_behind_upstream"] == [CHANGED], out
    assert _lock(tgt)["kept_base"][CHANGED]["commit"] == a, out


@pytest.mark.parametrize("base", [None, {"commit": "not-hex", "blob": "x"}, "a string",
                                  {"commit": "a" * 39, "blob": "b" * 40},
                                  {"commit": "A" * 40, "blob": "b" * 40}])
def test_an_entry_with_no_readable_base_carries_as_before(setup, base):
    """A lock that lists a path with no well-formed `kept_base` keeps today's carry: the
    entry holds while the update keeps the file, and is written back without a base."""
    import json
    src, tgt = setup
    _patch_and_update_to_b(src, tgt)
    lock = _lock(tgt)
    if base is None:
        del lock["kept_base"]
    else:
        lock["kept_base"] = {CHANGED: base}
    (tgt / ".claude" / "sysop.lock").write_text(json.dumps(lock, indent=2) + "\n")
    _commit(tgt, "a lock with no readable base")
    _append(src / "core" / "companion" / "docs" / "WORKFLOW.md", "\n<!-- c -->\n")
    _commit(src, "source C, docs only")
    out = _run(src, tgt, "--update", "--packs", "")
    note = _note(out, CHANGED)
    assert note and ALSO in note and "(at " not in note, out
    assert _lock(tgt)["kept_behind_upstream"] == [CHANGED], out
    assert "kept_base" not in _lock(tgt), out


def _run_from(src, target, cwd, env, *extra):
    res = subprocess.run(
        ["bash", str(src / "install.sh"), str(target), *extra, "--yes"],
        capture_output=True, text=True, env=env, cwd=str(cwd),
        stdin=subprocess.DEVNULL, timeout=900,
    )
    out = res.stdout + res.stderr
    assert res.returncode == 0, out
    return out


def test_blob_ids_do_not_follow_the_directory_the_installer_runs_from(setup, tmp_path):
    """Round 1, lens A: `git hash-object` hashed in the caller's repository's object format,
    so a move back to the base run from a SHA-256 directory kept the false entry."""
    src, tgt = setup
    a = _patch_and_update_to_b(src, tgt)
    elsewhere = tmp_path / "sha256-cwd"
    elsewhere.mkdir()
    _git(elsewhere, "init", "-q", "--object-format=sha256")
    out = _run_from(src, tgt, elsewhere, _env(), "--update", "--packs", "", "--ref", a[:12])
    note = _note(out, CHANGED)
    assert note and BACK in note, out
    assert "kept_behind_upstream" not in _lock(tgt), out


def test_a_recorded_base_that_cannot_be_compared_carries_with_its_base(setup, tmp_path):
    """Round 1, lens A: when a blob id cannot be computed, a recorded base is carried, not
    replaced by the old install's comparison (which here sees no change and would drop a
    real lag). The shim fails `git hash-object` only."""
    src, tgt = setup
    _patch_and_update_to_b(src, tgt)
    base = _lock(tgt)["kept_base"]
    _append(src / "core" / "companion" / "docs" / "WORKFLOW.md", "\n<!-- c -->\n")
    _commit(src, "source C, docs only")
    shim = tmp_path / "shim"
    shim.mkdir()
    real = shutil.which("git", path=_env()["PATH"])
    (shim / "git").write_text(
        "#!/bin/bash\nfor a in \"$@\"; do [[ $a == hash-object ]] && exit 128; done\n"
        f"exec {real} \"$@\"\n")
    (shim / "git").chmod(0o755)
    env = _env()
    env["PATH"] = f"{shim}{os.pathsep}{env['PATH']}"
    out = _run_from(src, tgt, tgt, env, "--update", "--packs", "")
    note = _note(out, CHANGED)
    assert note and ALSO in note, out
    assert _lock(tgt)["kept_behind_upstream"] == [CHANGED], out
    assert _lock(tgt)["kept_base"] == base, out


def test_a_kept_hook_beside_a_kept_script_gets_no_base(setup):
    """Hook templates have no entry, so `kept_base` names only the kept script even when a
    hook is kept in the same run (round 1, lens B's X3)."""
    src, tgt = setup
    _patch_both_and_move_one(src, tgt)
    _append(tgt / "sysop/scripts/hooks/pre-commit", CONSUMER_EDIT)
    _commit(tgt, "consumer patches the hook too")
    _append(src / "core/companion/git-hooks/pre-commit", UPSTREAM_EDIT)
    _commit(src, "source B2, the hook changed")
    out = _run(src, tgt, "--update", "--packs", "")
    assert f"↻  {HOOK}   {HOOK_ROW_CHANGED}" in out, out
    assert list(_lock(tgt)["kept_base"]) == [CHANGED], out


def test_with_no_blob_id_and_no_base_the_old_comparison_decides(setup, tmp_path):
    """With `git hash-object` failing and no recorded base, the old install's copy against
    this update's decides, and the entry is written without a base (round 1, lens B's X7)."""
    src, tgt = setup
    _patch_both_and_move_one(src, tgt)
    shim = tmp_path / "shim"
    shim.mkdir()
    real = shutil.which("git", path=_env()["PATH"])
    (shim / "git").write_text(
        "#!/bin/bash\nfor a in \"$@\"; do [[ $a == hash-object ]] && exit 128; done\n"
        f"exec {real} \"$@\"\n")
    (shim / "git").chmod(0o755)
    env = _env()
    env["PATH"] = f"{shim}{os.pathsep}{env['PATH']}"
    out = _run_from(src, tgt, tgt, env, "--update", "--packs", "")
    note = _note(out, CHANGED)
    assert note and ALSO in note and "(at " not in note, out
    assert _note(out, UNCHANGED) and SAME in _note(out, UNCHANGED), out
    assert _lock(tgt)["kept_behind_upstream"] == [CHANGED], out
    assert "kept_base" not in _lock(tgt), out


# ── Phase 551 (`Q-811`, `Q-538`): a kept hook is read against the whole git-hooks/ ───
# A populated hook descends from core/companion/git-hooks/, examples/ included, which the
# installer never copies; so a kept hook's lag is that directory's change from the old
# install to this update, shown once, and `--accept-upstream` is refused for a hook.

EXAMPLE_SRC = "core/companion/git-hooks/examples/pre-commit-python.example"
EXAMPLE_EDIT = "\n# upstream fix in an example only\n"


def _run_rc(src, target, *extra):
    res = subprocess.run(
        ["bash", str(src / "install.sh"), str(target), *extra, "--yes"],
        capture_output=True, text=True, env=_env(), cwd=str(target),
        stdin=subprocess.DEVNULL, timeout=900,
    )
    return res.returncode, res.stdout + res.stderr


def _patch_hook(tgt):
    _append(tgt / HOOK, CONSUMER_EDIT)
    _commit(tgt, "consumer populates the hook")


def _hook_diff_command(out):
    m = re.search(r"^\s+git -C (\S+) diff (\S+) (?:(\S+) )?-- core/companion/git-hooks$", out, re.M)
    assert m, out
    return m


@pytest.mark.parametrize("pinned", [False, True], ids=["working-tree", "ref"])
def test_an_examples_only_change_is_shown_for_a_kept_hook(setup, pinned):
    """#1086: the change a populated hook needs can sit in examples/ alone, which the
    skeleton comparison never saw. The note, the row and the block say so, and the printed
    command shows the examples edit."""
    src, tgt = setup
    _patch_hook(tgt)
    _append(src / EXAMPLE_SRC, EXAMPLE_EDIT)
    _commit(src, "source B, an example changed")
    extra = []
    if pinned:
        extra = ["--ref", _git(src, "rev-parse", "--short=12", "HEAD")]
        # C takes the example change back out, so a read of the clone's HEAD instead of the
        # pinned worktree would see git-hooks/ unchanged (the agy review).
        ex = src / EXAMPLE_SRC
        ex.write_text(ex.read_text()[: -len(EXAMPLE_EDIT)])
        _commit(src, "source C, past the pin, the example change reverted")
    out = _run(src, tgt, "--update", "--packs", "", *extra)
    note = _note(out, HOOK)
    assert note and re.search(r"Sysop's git-hooks/ differs from [0-9a-f]{12};", note), out
    assert f"↻  {HOOK}   {HOOK_ROW_CHANGED}" in out, out
    assert HOOK_BLOCK in out and "examples/ included" in out, out
    m = _hook_diff_command(out)
    assert m.group(1) == str(src), out
    assert (m.group(3) is not None) == pinned, out
    shown = subprocess.run(m.group(0).strip(), shell=True, capture_output=True, text=True,
                           env=_env()).stdout
    assert "+# upstream fix in an example only" in shown, shown
    assert (tgt / HOOK).read_text().endswith(CONSUMER_EDIT), "the kept hook was overwritten"


def test_an_update_that_moves_no_hook_file_shows_no_hook_block(setup):
    src, tgt = setup
    _patch_hook(tgt)
    _append(src / "core" / "companion" / "docs" / "WORKFLOW.md", "\n<!-- moved -->\n")
    _commit(src, "source B, no hook file touched")
    out = _run(src, tgt, "--update", "--packs", "")
    note = _note(out, HOOK)
    assert note and re.search(r"Sysop's git-hooks/ unchanged from [0-9a-f]{12};", note), out
    assert f"↻  {HOOK}   {HOOK_ROW_SAME}" in out, out
    assert HOOK_BLOCK not in out and "-- core/companion/git-hooks" not in out, out


def test_the_change_is_shown_once_by_the_update_that_brings_it(setup):
    """The ruled shape: no lag is stored for a hook, so an update after the one that brought
    a change compares with that update's release and shows nothing (this entry's
    second-update case, now intended)."""
    src, tgt = setup
    _patch_hook(tgt)
    _append(src / EXAMPLE_SRC, EXAMPLE_EDIT)
    _commit(src, "source B, an example changed")
    assert HOOK_BLOCK in _run(src, tgt, "--update", "--packs", "")
    _commit(tgt, "update to B")
    _append(src / "core" / "companion" / "docs" / "WORKFLOW.md", "\n<!-- moved -->\n")
    _commit(src, "source C, docs only")
    out = _run(src, tgt, "--update", "--packs", "")
    assert HOOK_BLOCK not in out and f"↻  {HOOK}   {HOOK_ROW_SAME}" in out, out
    assert "kept_behind_upstream" not in _lock(tgt), out


def test_no_hook_line_offers_accept_upstream(setup):
    """A kept script beside a kept hook keeps its offer; the hook's note and row never carry
    one, and the scripts' count leaves the hook out."""
    src, tgt = setup
    _patch_both_and_move_one(src, tgt)
    _patch_hook(tgt)
    _append(src / "core/companion/git-hooks/pre-commit", UPSTREAM_EDIT)
    _commit(src, "source B2, the hook changed too")
    out = _run(src, tgt, "--update", "--packs", "")
    hook_lines = [ln for ln in out.splitlines() if HOOK in ln and "git -C" not in ln]
    assert hook_lines and not any("accept-upstream" in ln for ln in hook_lines), hook_lines
    assert "use --accept-upstream" in _note(out, CHANGED), out
    assert "⚠ upstream's copy of 1 of them differs" in out, out
    assert "Re-run with --accept-upstream <relpath>" in out, out
    assert "Not for a hook: the update refuses --accept-upstream for one." in out, out


def test_only_hooks_kept_offers_no_accept_upstream(setup):
    src, tgt = setup
    _patch_hook(tgt)
    _append(src / EXAMPLE_SRC, EXAMPLE_EDIT)
    _commit(src, "source B, an example changed")
    out = _run(src, tgt, "--update", "--packs", "")
    assert "accept-upstream" not in out, out


@pytest.mark.parametrize("form", ["space", "equals", "dot-slash", "list", "dry-run",
                                  "other-hook", "uncommitted-edit"])
def test_accept_upstream_naming_a_hook_is_refused_before_any_write(setup, tmp_path, form):
    """#1093 / `Q-538`: the flag would copy the skeleton over a populated hook. The run stops
    with exit 2 and the tree, the hook and the lock are as they were."""
    src, tgt = setup
    _patch_hook(tgt)
    _append(src / EXAMPLE_SRC, EXAMPLE_EDIT)
    _commit(src, "source B, an example changed")
    if form == "uncommitted-edit":
        # The pre-update snapshot commits uncommitted managed edits: a refusal that ran
        # after it would move HEAD here (the round, lens A).
        _append(tgt / UNCHANGED, CONSUMER_EDIT)
    before_hook = (tgt / HOOK).read_bytes()
    before_lock = (tgt / ".claude" / "sysop.lock").read_bytes()
    before_head = _git(tgt, "rev-parse", "HEAD")
    before_status = _git(tgt, "status", "--porcelain")
    if form == "space":
        extra = ["--accept-upstream", HOOK]
    elif form == "equals":
        extra = [f"--accept-upstream={HOOK}"]
    elif form == "dot-slash":
        extra = ["--accept-upstream", f"./{HOOK}"]
    elif form == "list":
        lst = tmp_path / "accept.txt"
        lst.write_text(f"# take these\n{CHANGED}\n{HOOK}\n")
        extra = ["--accept-upstream-list", str(lst)]
    elif form == "dry-run":
        extra = ["--dry-run", "--accept-upstream", HOOK]
    elif form == "uncommitted-edit":
        extra = ["--accept-upstream", HOOK]
    else:
        extra = ["--accept-upstream", "sysop/scripts/hooks/pre-merge-commit"]
    rc, out = _run_rc(src, tgt, "--update", "--packs", "", *extra)
    assert rc == 2, out
    assert "--accept-upstream does not take a hook template:" in out, out
    assert "core/companion/git-hooks/examples/" in out and "Nothing was changed." in out, out
    assert (tgt / HOOK).read_bytes() == before_hook
    assert (tgt / ".claude" / "sysop.lock").read_bytes() == before_lock
    assert _git(tgt, "rev-parse", "HEAD") == before_head
    assert _git(tgt, "status", "--porcelain") == before_status, _git(tgt, "status", "--porcelain")


def test_an_old_flat_hooks_key_outside_a_migration_is_not_a_hook(setup):
    """Outside a migration, flat `scripts/hooks/` is the consumer's own directory: the key
    names nothing Sysop manages, so it is reported stale, not refused as a hook."""
    src, tgt = setup
    rc, out = _run_rc(src, tgt, "--update", "--packs", "", "--accept-upstream",
                      "scripts/hooks/pre-commit")
    assert rc == 0, out
    assert "accept-upstream: scripts/hooks/pre-commit not in preserved set" in out, out


def test_a_hooks_directory_git_cannot_read_is_shown_as_unread(setup, tmp_path):
    """A failed `git diff --quiet` is "could not be read", never "unchanged": the row and the
    note say so and the block still prints the command to read it by hand."""
    src, tgt = setup
    _patch_hook(tgt)
    _append(src / "core" / "companion" / "docs" / "WORKFLOW.md", "\n<!-- moved -->\n")
    _commit(src, "source B, no hook file touched")
    shim = tmp_path / "shim"
    shim.mkdir()
    real = shutil.which("git", path=_env()["PATH"])
    (shim / "git").write_text(
        "#!/bin/bash\nq=0; d=0\nfor a in \"$@\"; do [[ $a == --quiet ]] && q=1;"
        " [[ $a == core/companion/git-hooks ]] && d=1; done\n"
        "(( q && d )) && exit 128\n"
        f"exec {real} \"$@\"\n")
    (shim / "git").chmod(0o755)
    env = _env()
    env["PATH"] = f"{shim}{os.pathsep}{env['PATH']}"
    out = _run_from(src, tgt, tgt, env, "--update", "--packs", "")
    note = _note(out, HOOK)
    assert note and "could not be read" in note and "unchanged" not in note, out
    assert f"↻  {HOOK}   (consumer-modified hook; git-hooks/ change unread; merge by hand)" in out, out
    assert "whether Sysop's git hooks differ" in out, out
    _hook_diff_command(out)


def test_a_second_uncommitted_update_still_shows_the_hook_change(setup):
    """The two-pass flow runs `--update` twice with nothing committed between. The second
    run's on-disk lock is already this release, so the hook is read from the lock as
    committed, and the change still shows (the round, lens A)."""
    src, tgt = setup
    a = _git(src, "rev-parse", "HEAD")
    _patch_hook(tgt)
    _append(src / EXAMPLE_SRC, EXAMPLE_EDIT)
    _commit(src, "source B, an example changed")
    assert HOOK_BLOCK in _run(src, tgt, "--update", "--packs", "")
    out = _run(src, tgt, "--update", "--packs", "")
    note = _note(out, HOOK)
    assert note and f"Sysop's git-hooks/ differs from {a[:12]};" in note, out
    assert HOOK_BLOCK in out and f"↻  {HOOK}   {HOOK_ROW_CHANGED}" in out, out
    m = _hook_diff_command(out)
    assert m.group(2) == a[:12], out
