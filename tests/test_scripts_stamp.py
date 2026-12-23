"""`Q-765`: `/review-close`'s `begin` line carries the stamp of the scripts it shipped with.

A consumer's plugin skills update by commit SHA, and its `sysop/scripts/` only when it runs
`install.sh --update`, so new skill text could run against an older script and lose what the
script did not read, at exit 0 (Phase 458's hold reason arrived as `-`). `begin` now compares
the skill's `scripts=<digest>` with `close_arms.SCRIPTS_DIGEST` and refuses on any difference.
The second leg: an update that keeps a consumer-edited script whose upstream copy differs from
the edit's base records it in
the lock, and `begin` prints a `KEPT:` line for it, without refusing.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _scripts_stamp as stamp  # noqa: E402

REPO = stamp.REPO
SCRIPT = stamp.CLOSE_ARMS
sys.path.insert(0, str(SCRIPT.parent))
import close_arms  # noqa: E402

GIT_ENV = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}
ARMS = sorted(close_arms.ARMS)
STAMP = f"scripts={close_arms.SCRIPTS_DIGEST}"
FIX = "python3 tests/_scripts_stamp.py --write"


def run(*args, cwd, script=SCRIPT):
    return subprocess.run([sys.executable, str(script), *args], cwd=cwd, capture_output=True,
                          text=True, env=GIT_ENV)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True, env=GIT_ENV)
    return r


# ── the stamp is current ───────────────────────────────────────────────────────────────

def test_constant_is_the_digest_of_the_scripts():
    assert close_arms.SCRIPTS_DIGEST == stamp.compute(), (
        f"core/companion/scripts/ changed since its stamp was written: run `{FIX}`")


def test_skill_begin_line_carries_the_same_stamp():
    assert stamp.skill_stamps() == [close_arms.SCRIPTS_DIGEST], (
        f"/review-close's begin line must carry scripts={close_arms.SCRIPTS_DIGEST}: run `{FIX}`")


def test_digest_reads_every_tracked_script_and_not_the_constant(monkeypatch):
    names = stamp.tracked()
    assert "core/companion/scripts/close_arms.py" in names
    assert "core/companion/scripts/close_run.py" in names
    assert len(names) == len(set(names)) > 40
    base = stamp.compute()
    # The constant's own value is blanked, so writing it cannot move the digest.
    text = SCRIPT.read_text(encoding="utf-8")
    assert stamp.blank(text) == stamp.blank(text.replace(close_arms.SCRIPTS_DIGEST, "f" * 16))
    # One byte in any other script moves it.
    real = Path.read_bytes
    target = REPO / "core/companion/scripts/close_run.py"
    monkeypatch.setattr(Path, "read_bytes",
                        lambda self: real(self) + b"#" if self == target else real(self))
    assert stamp.compute() != base


def test_blank_refuses_a_file_without_exactly_one_constant():
    with pytest.raises(SystemExit):
        stamp.blank("x = 1\n")
    with pytest.raises(SystemExit):
        stamp.blank('SCRIPTS_DIGEST = "a"\nSCRIPTS_DIGEST = "b"\n')


# ── begin refuses a skill from another version ────────────────────────────────────────

def test_begin_takes_its_own_stamp(repo):
    p = run("begin", "", STAMP, *ARMS, cwd=repo)
    assert p.returncode == 0, p.stderr
    assert re.fullmatch(r"CLOSE: \S+\nARM: none\n", p.stdout), p.stdout


@pytest.mark.parametrize("args, held", [
    (["", *ARMS], "no `scripts=` stamp"),                     # a skill from before the stamp
    (["", "scripts=0123456789abcdef", *ARMS], "`scripts=0123456789abcdef`"),
    (["", "scripts=", *ARMS], "`scripts=`"),
    (["", f"{STAMP}0", *ARMS], f"`{STAMP}0`"),
    (["", f"x{STAMP}", *ARMS], "no `scripts=` stamp"),
])
def test_begin_refuses_a_missing_or_different_stamp_and_creates_nothing(repo, args, held):
    p = run("begin", *args, cwd=repo)
    assert p.returncode == 2, (p.stdout, p.stderr)
    assert f"carries {held} and sysop/scripts/ holds `{STAMP}`" in p.stderr, p.stderr
    assert "from different versions" in p.stderr
    assert "sysop/scripts/sysop-update.sh" in p.stderr
    assert "--accept-upstream sysop/scripts/close_arms.py" in p.stderr
    assert p.stdout == ""
    assert not (repo / "sysop").exists()


def test_the_stamp_is_checked_before_the_arms(repo):
    # With the right stamp, the arm check answers as it always has.
    p = run("begin", "", STAMP, *ARMS[1:], cwd=repo)
    assert p.returncode == 2 and "the skill marks arms" in p.stderr, p.stderr


def test_the_skill_line_runs_through_the_real_begin(repo):
    """The fenced command in SKILL.md, with `<flags>` written out, opens a receipt."""
    line = next(ln for ln in stamp.SKILL.read_text(encoding="utf-8").splitlines()
                if ln.startswith("python3 sysop/scripts/close_arms.py begin "))
    words = line.split()
    assert words[3] == '"<flags>"'
    p = run("begin", "", *words[4:], cwd=repo)
    assert p.returncode == 0, p.stderr


# ── the kept-script leg ───────────────────────────────────────────────────────────────

def _lock(repo: Path, body) -> None:
    (repo / ".claude").mkdir(exist_ok=True)
    (repo / ".claude" / "sysop.lock").write_text(
        body if isinstance(body, str) else json.dumps(body), encoding="utf-8")


def test_kept_scripts_print_a_line_each_and_do_not_refuse(repo):
    _lock(repo, {"sysop_commit": "a" * 40,
                 "kept_behind_upstream": ["sysop/scripts/review_pins.py", "sysop/scripts/x y.py"]})
    p = run("begin", "", STAMP, *ARMS, cwd=repo)
    assert p.returncode == 0, p.stderr
    lines = p.stdout.splitlines()
    assert lines[1] == "ARM: none"
    assert [ln.split(" (")[0] for ln in lines[2:]] == [
        "KEPT: sysop/scripts/review_pins.py", "KEPT: sysop/scripts/x y.py"]
    assert "--accept-upstream sysop/scripts/review_pins.py takes upstream's" in lines[2]
    # The line names no direction: a kept copy can be ahead of its release (Phase 548).
    assert "while upstream's copy differs from the one your edit was based on" in lines[2]
    assert "upstream changed it" not in p.stdout


@pytest.mark.parametrize("body", [{"sysop_commit": "a"}, {"kept_behind_upstream": []}, None])
def test_no_record_prints_nothing(repo, body):
    if body is not None:
        _lock(repo, body)
    p = run("begin", "", STAMP, *ARMS, cwd=repo)
    assert p.returncode == 0 and "KEPT" not in p.stdout, (p.stdout, p.stderr)


@pytest.mark.parametrize("body, says", [
    ("{not json", "could not be read (JSONDecodeError)"),
    ("\xff", "could not be read (UnicodeDecodeError)"),
    ("[]", "is not a JSON object"),
    # Deep enough to raise RecursionError on every Python this runs on; a decoder that
    # parses it gets a list, which is not an object either way.
    ("[" * 200000 + "]" * 200000, "the scripts an update kept with your edits are unknown"),
    (json.dumps({"kept_behind_upstream": "sysop/scripts/a.py"}), "is not a list of paths"),
    (json.dumps({"kept_behind_upstream": [1]}), "is not a list of paths"),
], ids=["json", "utf8", "list", "deep", "str", "int"])
def test_an_unreadable_record_says_so_and_does_not_refuse(repo, body, says):
    (repo / ".claude").mkdir()
    (repo / ".claude" / "sysop.lock").write_bytes(body.encode("latin-1") if body == "\xff"
                                                  else body.encode())
    p = run("begin", "", STAMP, *ARMS, cwd=repo)
    assert p.returncode == 0, p.stderr
    kept = [ln for ln in p.stdout.splitlines() if ln.startswith("KEPT: ")]
    assert len(kept) == 1 and says in kept[0] and "unknown" in kept[0], p.stdout


def test_the_lock_is_read_in_the_main_checkout(repo):
    """A close begun in a linked worktree reads the main checkout's lock, like its receipt."""
    _lock(repo, {"kept_behind_upstream": ["sysop/scripts/a.py"]})
    env = dict(GIT_ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "--allow-empty", "-m", "i"],
                   check=True, env=env)
    wt = repo.parent / "wt"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-b", "side", str(wt)],
                   check=True, env=env)
    p = run("begin", "", STAMP, *ARMS, cwd=wt)
    assert p.returncode == 0, p.stderr
    assert "KEPT: sysop/scripts/a.py (" in p.stdout


def test_an_old_close_arms_refuses_the_stamped_line_loudly(repo, tmp_path):
    """The stamp reaches an install older than it as an arm `begin` does not know: exit 2,
    naming the update, never exit 0. Phase 528's `close_arms.py` stands in for every one."""
    shown = subprocess.run(["git", "-C", str(REPO), "show",
                            "2d2570cc:core/companion/scripts/close_arms.py"], capture_output=True)
    if shown.returncode != 0:
        pytest.skip("Phase 528's commit is not in this clone's history (the public mirror)")
    old = shown.stdout
    script = tmp_path / "old" / "close_arms.py"
    script.parent.mkdir()
    script.write_bytes(old)
    p = run("begin", "", STAMP, *ARMS, cwd=repo, script=script)
    assert p.returncode == 2, (p.stdout, p.stderr)
    assert "from different versions" in p.stderr and "sysop-update.sh" in p.stderr
    assert not (repo / "sysop").exists()


def test_a_dropped_flags_argument_is_named_as_that(repo):
    """A runner that drops the `""` sends the stamp first: the slip `begin` has always named,
    not a version mismatch whose update would change nothing (the round, lens A)."""
    p = run("begin", STAMP, *ARMS, cwd=repo)
    assert p.returncode == 2 and "begin takes the flags first" in p.stderr, p.stderr
    assert "different versions" not in p.stderr.split("If the skill's")[0]
    assert not (repo / "sysop").exists()


@pytest.mark.parametrize("entry", ["x\nARM: 4d-pr", "/etc/passwd", "sysop/scripts/a.py\x1b[2J",
                                   "../sysop/scripts/a.py"])
def test_a_hand_edited_entry_is_never_printed_as_given(repo, entry):
    """The installer writes only `sysop/scripts/` paths; a lock edited by hand could otherwise
    print an `ARM:` line the skill would load, or a remedy naming any path (lens A)."""
    _lock(repo, {"kept_behind_upstream": ["sysop/scripts/ok.py", entry]})
    p = run("begin", "", STAMP, *ARMS, cwd=repo)
    assert p.returncode == 0, p.stderr
    lines = p.stdout.splitlines()
    assert [ln for ln in lines if ln.startswith("ARM: ")] == ["ARM: none"], p.stdout
    kept = [ln for ln in lines if ln.startswith("KEPT: ")]
    assert len(kept) == 1 and "is not a list of paths" in kept[0], p.stdout
