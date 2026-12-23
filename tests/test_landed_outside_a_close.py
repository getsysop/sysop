"""`Q-727`: two ways a shipped branch read as `NOT LANDED`, at `/review-close` Step 2a step 0b and
in `/sitrep`.

1. **A squash from before PR heads were recorded** (GDP ISSUE-0309). A close merged the branch and
   held its doc (`held_since:`), and the PR squashed before Step 4d recorded heads: no ancestry, no
   ref. Step 0b printed `NOT LANDED`, so the close reviewed shipped work and, on approval, merged it
   `--no-ff` again; `/sitrep` read it as live work. A `git cherry` test cannot see a squash of
   several commits, so `reverted_heads.took_files` finds the first commit on the local default
   branch's first-parent line that holds the tip's version of every file the branch changed, and
   step 0b prints `UNRECORDED SQUASH:` with that commit and its `(#N)`. It is a lead for a person to
   record, never a landed verdict.
2. **A PR merged outside a close** (#907 (a) and (c)). The head is recorded, but the branch's doc is
   still in its workspace, because only Step 3b collects it and that runs after step 0b. Both readers
   now read the branch's workspaces too.

Fixtures are `test_squash_provenance.py`'s: a local bare `origin` (never a real URL), one `pr` close
squash-merged as PR #1 with its head published as `refs/pull/1/head`.
"""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_squash_provenance import (  # noqa: E402,F401
    SCRIPTS, _ENV, _clone_claim, _survey, _write_lock, _ws_lock, git, record, squashed, ss)

sys.path.insert(0, str(SCRIPTS))
import reverted_heads as rh  # noqa: E402

FB = str(SCRIPTS / "feature_branch.py")
NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
OLD = "2026-01-01T00:00:00Z"


def _landed(cwd: Path, branch: str) -> str:
    r = subprocess.run([sys.executable, FB, "landed", branch, "main"], cwd=cwd, env=_ENV,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def _doc(where: Path, branch: str, held_since: str | None = None, task: str = "T1") -> None:
    d = where / "sysop/runtime/pending-docs"
    d.mkdir(parents=True, exist_ok=True)
    stamp = f"held_since: '{held_since}'\n" if held_since else ""
    (d / f"{branch}.md").write_text(
        f'---\n{stamp}branch: "{branch}"\nroadmap_ids: [{task}]\n---\n\nwork\n', encoding="utf-8")


def _ignore_runtime(w: Path) -> None:
    """`sysop/runtime/` is ignored in every install (`ensure_runtime_gitignore`), so a doc in a
    workspace is not uncommitted work there."""
    (w / ".git/info/exclude").write_text("sysop/runtime/\n")


def _sha(w: Path, ref: str) -> str:
    return git(w, "rev-parse", ref).stdout.strip()


def _land_by_hand(w: Path, branch: str, files: dict[str, str], subject: str) -> str:
    """Cut `branch` from main, commit each file on its own, then land the whole branch on main as
    one squash commit with `subject`. Returns the squash."""
    git(w, "checkout", "-q", "-b", branch, "main")
    for name, text in files.items():
        (w / name).write_text(text)
        git(w, "add", name)
        git(w, "commit", "-qm", f"feat: {name}")
    git(w, "checkout", "-q", "main")
    squash = git(w, "commit-tree", f"{branch}^{{tree}}", "-p", "main", "-m", subject).stdout.strip()
    git(w, "update-ref", "refs/heads/main", squash)
    git(w, "reset", "-q", "--hard", "main")
    return squash


# ─────────────────────────────────────────────────────────────────────────────
# reverted_heads.took_files
# ─────────────────────────────────────────────────────────────────────────────
def test_took_files_finds_the_squash_and_its_pr(squashed):
    w, _ = squashed
    sha, pr = rh.took_files(str(w), "refs/heads/B1", "refs/heads/main")
    assert pr == "1" and git(w, "log", "-1", "--format=%s", sha).stdout.strip() == "squash (#1)"


def test_took_files_sees_a_squash_of_several_commits_that_git_cherry_cannot(squashed):
    """The consumer's two branches each had four commits, and `git cherry` printed `+` for all of
    them: a squash's patch matches none of its commits' patch-ids."""
    w, _ = squashed
    squash = _land_by_hand(w, "B4", {"a.txt": "a\n", "b.txt": "b\n"}, "land B4 (#7)")
    cherry = git(w, "cherry", "main", "B4").stdout.split()
    assert cherry.count("+") == 2 and "-" not in cherry, cherry
    assert rh.took_files(str(w), "refs/heads/B4", "refs/heads/main") == (squash, "7")


def test_took_files_names_no_pr_for_a_subject_without_one(squashed):
    w, _ = squashed
    squash = _land_by_hand(w, "B4", {"a.txt": "a\n"}, "land B4 by hand")
    assert rh.took_files(str(w), "refs/heads/B4", "refs/heads/main") == (squash, "")


def test_took_files_keeps_the_first_commit_once_main_moves_on(squashed):
    """Later commits that keep the branch's files are hits too; the squash is the first."""
    w, _ = squashed
    squash = _land_by_hand(w, "B4", {"a.txt": "a\n"}, "land B4 (#7)")
    (w / "other.txt").write_text("later\n")
    git(w, "add", "other.txt")
    git(w, "commit", "-qm", "later work")
    assert rh.took_files(str(w), "refs/heads/B4", "refs/heads/main") == (squash, "7")


def test_took_files_finds_nothing_for_unmerged_work(squashed):
    w, _ = squashed
    assert rh.took_files(str(w), "refs/heads/B2", "refs/heads/main") is None


def test_took_files_finds_nothing_once_the_branch_moved_past_the_squash(squashed):
    """A commit after the hold changes a file the squash holds: part of the branch is unshipped."""
    w, _ = squashed
    git(w, "checkout", "-q", "B1")
    (w / "w1.txt").write_text("changed after the squash\n")
    git(w, "commit", "-qam", "feat: more")
    git(w, "checkout", "-q", "main")
    assert rh.took_files(str(w), "refs/heads/B1", "refs/heads/main") is None


def test_took_files_finds_nothing_for_a_branch_of_records_only(squashed):
    """B3 holds only claim flips: no path outside tasks/ and sysop/, so no evidence either way."""
    w, _ = squashed
    assert rh.took_files(str(w), "refs/heads/B3", "refs/heads/main") is None


def test_took_files_reads_a_deleted_file_as_part_of_the_branch(squashed):
    w, _ = squashed
    (w / "gone.txt").write_text("x\n")
    git(w, "add", "gone.txt")
    git(w, "commit", "-qm", "add gone.txt")
    git(w, "checkout", "-q", "-b", "B5", "main")
    git(w, "rm", "-q", "gone.txt")
    git(w, "commit", "-qm", "remove it")
    git(w, "checkout", "-q", "main")
    assert rh.took_files(str(w), "refs/heads/B5", "refs/heads/main") is None
    git(w, "rm", "-q", "gone.txt")
    git(w, "commit", "-qm", "squash removing it (#9)")
    assert rh.took_files(str(w), "refs/heads/B5", "refs/heads/main") == (_sha(w, "main"), "9")


# ─────────────────────────────────────────────────────────────────────────────
# Step 2a step 0b: `feature_branch.py landed`
# ─────────────────────────────────────────────────────────────────────────────
def test_a_held_branch_squashed_before_recording_reads_unrecorded(squashed):
    w, _ = squashed
    _doc(w, "B1", "2026-10-10")
    squash = _sha(w, "main")
    assert _landed(w, "B1") == (
        f"UNRECORDED SQUASH: PR #1 — main took its files in {squash[:12]}, and no recorded head contains "
        "it; held doc B1.md")
    assert record(w).returncode == 0
    assert _landed(w, "B1") == "LANDED: PR #1 — held doc B1.md"


def test_an_unrecorded_line_without_a_pr_number_says_so(squashed):
    w, _ = squashed
    squash = _land_by_hand(w, "B4", {"a.txt": "a\n"}, "land B4 by hand")
    _doc(w, "B4", "2026-10-10")
    assert _landed(w, "B4") == (
        f"UNRECORDED SQUASH: main took its files in {squash[:12]}, whose subject names no PR, and no "
        "recorded head contains it; held doc B4.md")


def test_an_unstamped_doc_is_not_unrecorded(squashed):
    """No close held it, so nothing says a close merged it: review it."""
    w, _ = squashed
    _doc(w, "B1")
    assert _landed(w, "B1") == "NOT LANDED — no recorded PR head contains it, and main does not"


def test_a_branch_past_the_squash_is_not_unrecorded(squashed):
    w, _ = squashed
    _doc(w, "B1", "2026-10-10")
    git(w, "checkout", "-q", "B1")
    (w / "w1.txt").write_text("changed after the squash\n")
    git(w, "commit", "-qam", "feat: more")
    git(w, "checkout", "-q", "main")
    assert _landed(w, "B1") == "NOT LANDED — no recorded PR head contains it, and main does not"


def test_unmerged_work_is_not_unrecorded(squashed):
    w, _ = squashed
    _doc(w, "B2", "2026-10-10", task="T2")
    assert _landed(w, "B2") == "NOT LANDED — no recorded PR head contains it, and main does not"


def test_origins_copy_past_the_local_tip_is_not_unrecorded(squashed):
    w, _ = squashed
    _doc(w, "B1", "2026-10-10")
    clone = _clone_claim(w, "B1")
    git(clone, "push", "-q", "origin", "B1")
    out = _landed(w, "B1")
    assert out == (f"NOT LANDED — origin/B1 is at {_sha(clone, 'B1')[:12]}, past the local "
                   "branch, whose files main took"), out


def test_a_doc_in_the_branchs_worktree_lands_a_recorded_branch(squashed):
    """#907 (a): the PR merged outside a close, so no close collected the doc."""
    w, _ = squashed
    assert record(w).returncode == 0
    _ignore_runtime(w)
    wt = w.parent / "wt-b1"
    git(w, "worktree", "add", "-q", str(wt), "B1")
    assert _landed(w, "B1") == ("NOT LANDED — no pending doc names it, in "
                                "sysop/runtime/pending-docs/ or in a workspace of the branch")
    _doc(wt, "B1")
    assert _landed(w, "B1") == f"LANDED: PR #1 — doc B1.md in workspace {wt}"
    _ws_lock(w, "T1", "B1", wt, mode="worktree")
    assert _landed(w, "B1") == f"LANDED: PR #1 — doc B1.md in workspace {wt}", "listed once"


def test_a_workspace_doc_on_a_clone_past_the_head_is_not_landed(squashed):
    w, _ = squashed
    assert record(w).returncode == 0
    clone = _clone_claim(w, "B3")
    _ignore_runtime(clone)
    _doc(clone, "B3", task="T3")
    _ws_lock(w, "T3", "B3", clone)
    assert _landed(w, "B3") == (f"NOT LANDED — workspace {clone} is at "
                                f"{_sha(clone, 'B3')[:12]}, past every recorded head")


def test_a_workspace_doc_does_not_stand_in_for_held_since(squashed):
    """The `in <ref>` arm needs a close's stamp, which only a held doc in the main checkout has."""
    w, _ = squashed
    _ignore_runtime(w)
    git(w, "branch", "Z1", "main")
    wt = w.parent / "wt-z1"
    git(w, "worktree", "add", "-q", str(wt), "Z1")
    _doc(wt, "Z1", "2026-10-10")
    assert _landed(w, "Z1") == "NOT LANDED — main contains it, but no doc naming it carries held_since:"


def test_a_landed_workspace_branch_goes_through_the_close_unmerged(squashed):
    """#907 (a), end to end through the scripts the close runs after step 0b: Step 3b collects the
    workspace doc, Step 4a item 1 replays nothing, and Step 4c 1b's recorded-head test routes it."""
    w, _ = squashed
    assert record(w).returncode == 0
    _ignore_runtime(w)
    wt = w.parent / "wt-b1"
    git(w, "worktree", "add", "-q", str(wt), "B1")
    _doc(wt, "B1")
    assert _landed(w, "B1").startswith("LANDED: PR #1 — ")

    def run(*args):
        return subprocess.run([sys.executable, *args], cwd=w, env=_ENV, capture_output=True,
                              text=True, timeout=120)
    collect = run(str(SCRIPTS / "pending_doc_collect.py"), "collect", str(wt), "B1")
    assert collect.returncode == 0, collect.stdout + collect.stderr
    assert (w / "sysop/runtime/pending-docs/B1.md").is_file()
    base = run(FB, "base", "B1", "main")
    assert base.returncode == 0, base.stderr
    check = run(str(SCRIPTS / "pr_head_check.py"), "B1", "main", "main",
                base.stdout.split()[1])
    assert "REPLAY 0" in check.stdout, check.stdout
    assert git(w, "for-each-ref", "--contains", "refs/heads/B1", "--format=%(refname)",
               "refs/sysop/merged-pr-heads/").stdout.split() == ["refs/sysop/merged-pr-heads/1"]


# ─────────────────────────────────────────────────────────────────────────────
# /sitrep
# ─────────────────────────────────────────────────────────────────────────────
RECORD = 'record PR #1\'s head: git fetch origin "refs/pull/1/head:refs/sysop/merged-pr-heads/1"'


@pytest.mark.parametrize("started", [NOW, OLD], ids=["fresh", "old"])
def test_sitrep_routes_an_unrecorded_branch_to_the_record(squashed, monkeypatch, started):
    """Before the fix it read `in progress`, and GDP's read `ready for /review-close`."""
    w, _ = squashed
    _doc(w, "B1", "2026-10-10")
    _write_lock(w, "T1", "B1", started)
    t1 = _survey(w, monkeypatch)["T1"]
    assert t1.state == ss._MERGED_STATE, (t1.state, t1.notes)
    assert t1.next_action == f"{RECORD} and /review-close", t1.next_action
    assert any("UNRECORDED SQUASH:" in n and "(PR #1)" in n for n in t1.notes), t1.notes
    assert record(w).returncode == 0
    t1 = _survey(w, monkeypatch)["T1"]
    assert (t1.state, t1.next_action) == (ss._MERGED_STATE, "/review-close T1")


def test_sitrep_reads_unmerged_work_as_no_unrecorded_squash(squashed):
    w, _ = squashed
    _doc(w, "B2", "2026-10-10", task="T2")
    assert ss._unrecorded_squash(w, "B2", None, None, False) is None


@pytest.mark.parametrize("started", [NOW, OLD], ids=["fresh", "old"])
def test_sitrep_reads_a_workspace_doc_on_a_recorded_branch_as_merged(squashed, monkeypatch, started):
    """#907 (c). Before the fix a fresh lock read `planning` and an old one `stale`, with advice to
    remove the lock of a branch whose work had shipped."""
    w, _ = squashed
    assert record(w).returncode == 0
    _ignore_runtime(w)
    wt = w.parent / "wt-b1"
    git(w, "worktree", "add", "-q", str(wt), "B1")
    _doc(wt, "B1")
    _write_lock(w, "T1", "B1", started)
    lk = w / "sysop/runtime/locks/T1.lock"
    lk.write_text(lk.read_text() + f"workspace: {wt}\n")
    t1 = _survey(w, monkeypatch)["T1"]
    assert (t1.state, t1.next_action) == (ss._MERGED_STATE, "/review-close T1"), (t1.state, t1.notes)
    assert any("outside a close" in n for n in t1.notes), t1.notes



def test_a_workspace_doc_on_a_branch_main_holds_reads_as_step_0b_does(squashed, monkeypatch):
    """Only the PR arm takes a workspace doc. A branch main holds by ancestry, with its doc in
    its worktree, is `NOT LANDED` at step 0b, and /sitrep's direct twin agrees with it."""
    w, _ = squashed
    _ignore_runtime(w)
    git(w, "checkout", "-q", "-b", "B5", "main")
    (w / "b5.txt").write_text("b5\n")
    git(w, "add", "b5.txt")
    git(w, "commit", "-q", "-m", "b5")
    git(w, "checkout", "-q", "main")
    git(w, "merge", "-q", "--ff-only", "B5")
    wt = w.parent / "wt-b5"
    git(w, "worktree", "add", "-q", str(wt), "B5")
    _doc(wt, "B5", task="T5")
    _write_lock(w, "T5", "B5", NOW)
    lk = w / "sysop/runtime/locks/T5.lock"
    lk.write_text(lk.read_text() + f"workspace: {wt}\n")
    assert _landed(w, "B5") == "NOT LANDED — main contains it, but no doc naming it carries held_since:"
    assert _survey(w, monkeypatch)["T5"].state != ss._MERGED_STATE
    _doc(w, "B5", task="T5")
    assert ss._merged_into_default(w, "B5", None, None, False) == "main"

# ─────────────────────────────────────────────────────────────────────────────
# Step 3c: the detection reads `UNRECORDED SQUASH:` as a branch step 0b's person chose to review
# ─────────────────────────────────────────────────────────────────────────────
def test_step_3c_asks_an_unrecorded_branch_unmarked_and_without_a_note(squashed):
    from test_review_close_smoke_gate import SMOKE_SCRIPT, _signals
    w, _ = squashed
    d = w / "sysop/runtime/pending-docs"
    d.mkdir(parents=True, exist_ok=True)
    (d / "B1.md").write_text("---\nheld_since: '2026-10-10'\nbranch: B1\nroadmap_ids: [T1]\n---\n"
                             "# Summary\n\n## Manual smoke required\n1. Click it.\n",
                             encoding="utf-8")
    assert _landed(w, "B1").startswith("UNRECORDED SQUASH: ")
    r = subprocess.run([sys.executable, SMOKE_SCRIPT, "--branches", "main", "B1"], cwd=w, env=_ENV,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert _signals(r.stdout) == 1, r.stdout
    assert "LANDED CHECK:" not in r.stdout and "ALREADY MERGED: " not in r.stdout, r.stdout


# ─────────────────────────────────────────────────────────────────────────────
# The skill text
# ─────────────────────────────────────────────────────────────────────────────
def test_step_0b_routes_unrecorded_to_a_skip_or_a_question():
    from skill_runner_text import text_of
    text = text_of(SCRIPTS.parent.parent / "skills/review-close/SKILL.md")
    start = text.index("0b. **Landed check.**")
    step = text[start:text.index("\n1. ", start)]
    arm = step[step.index("**`UNRECORDED SQUASH: …`**"):step.index("**`NOT LANDED")]
    for phrase in ("**Under `--prepare`, `--headless`, `--unattended` or `--dry-run`, the verdict is "
                   "SKIP — unrecorded squash**", "excluded from Steps 3b, 4 and 6",
                   "(`Record it` / `Review it`)", "on a line naming no PR, `Record it` needs the "
                   "person to name it", 'git fetch origin "refs/pull/<N>/head:refs/sysop/'
                   'merged-pr-heads/<N>"', "Step 1-pre's `reverted_heads.py` command without "
                   "`--fetch`", "on exit 0 run this step again; on any other exit, act on it as "
                   "Step 1-pre says", "`Review it`: as `NOT LANDED`.",
                   "when the line says `<default branch> has changed its files since`, first run "
                   "`python3 sysop/scripts/feature_branch.py since \"<branch>\" \"<default branch>\" "
                   "\"<the commit the line names>\"` and show its output"):
        assert phrase in arm, phrase
    assert "still in its workspace" in step
    resume = (SCRIPTS.parent.parent / "skills/review-close/steps/prepare-resume.md").read_text()
    assert ("a branch the prepare SKIP'd as an unrecorded squash — run Steps 2a to 2e for it, so "
            "step 0b asks") in resume


# ─────────────────────────────────────────────────────────────────────────────
# The author battery's survivors, closed
# ─────────────────────────────────────────────────────────────────────────────
def test_took_files_reads_the_pr_the_subject_ends_in(squashed):
    """A revert squash quotes the reverted PR's subject: the PR is the last `(#N)`."""
    w, _ = squashed
    squash = _land_by_hand(w, "B4", {"a.txt": "a\n"}, 'Revert "feat: x (#3)" (#5)')
    assert rh.took_files(str(w), "refs/heads/B4", "refs/heads/main") == (squash, "5")


def test_unrecorded_reads_a_published_copy_at_the_local_tip(squashed):
    w, _ = squashed
    _doc(w, "B1", "2026-10-10")
    git(w, "push", "-q", "origin", "B1:refs/heads/B1")
    git(w, "fetch", "-q", "origin")
    assert _landed(w, "B1").startswith("UNRECORDED SQUASH: PR #1 — ")


def test_unrecorded_walks_the_local_default_branch_only(squashed):
    """As the `in <ref>` arm reads it (Phase 360): a squash only on `origin/main` is not read."""
    w, _ = squashed
    _doc(w, "B1", "2026-10-10")
    git(w, "reset", "-q", "--hard", "main~1")
    assert _landed(w, "B1") == "NOT LANDED — no recorded PR head contains it, and main does not"


def test_the_main_checkout_on_the_branch_is_not_read_twice(squashed):
    w, _ = squashed
    assert record(w).returncode == 0
    _ignore_runtime(w)
    _doc(w, "B1")
    git(w, "checkout", "-q", "B1")
    assert _landed(w, "B1") == "LANDED: PR #1 — held doc B1.md"


def test_a_dirty_listed_worktree_with_no_lock_is_live_work(squashed):
    w, _ = squashed
    assert record(w).returncode == 0
    _ignore_runtime(w)
    wt = w.parent / "wt-b1"
    git(w, "worktree", "add", "-q", str(wt), "B1")
    _doc(wt, "B1")
    (wt / "w1.txt").write_text("unsaved\n")
    assert _landed(w, "B1") == f"NOT LANDED — workspace {wt} has uncommitted work on it"


def test_a_failed_walk_reads_not_landed_and_says_why(squashed, tmp_path):
    w, _ = squashed
    _doc(w, "B1", "2026-10-10")
    alone = tmp_path / "scripts"
    alone.mkdir()
    for name in ("feature_branch.py", "_ignored_link.py"):
        (alone / name).write_bytes((SCRIPTS / name).read_bytes())
    (alone / "reverted_heads.py").write_text(
        "class GitFailed(Exception):\n    pass\n\n"
        "def took_files(*a):\n    raise GitFailed('git log timed out after 120 s')\n")
    r = subprocess.run([sys.executable, str(alone / "feature_branch.py"), "landed", "B1", "main"],
                       cwd=w, env=_ENV, capture_output=True, text=True, timeout=120)
    assert r.stdout.strip() == ("NOT LANDED — no recorded PR head contains it, and main does not "
                                "(where main took its files was not read: git log timed out after "
                                "120 s)"), r.stdout + r.stderr


def test_sitrep_reads_no_unrecorded_squash_without_its_conditions(squashed):
    """Each condition alone: an unstamped doc, a recorded head, and live work past the tip."""
    w, _ = squashed
    _doc(w, "B1")
    assert ss._unrecorded_squash(w, "B1", None, None, False) is None, "no held_since"
    _doc(w, "B1", "2026-10-10")
    assert ss._unrecorded_squash(w, "B1", None, None, False)[1:] == ("1", "main", "kept")
    clone = _clone_claim(w, "B1")
    git(clone, "push", "-q", "origin", "B1")
    git(w, "fetch", "-q", "origin")
    assert ss._unrecorded_squash(w, "B1", None, None, False) is None, "origin/B1 past the tip"
    git(w, "update-ref", "refs/remotes/origin/B1", "B1")
    assert ss._unrecorded_squash(w, "B1", None, None, False) is not None
    assert record(w).returncode == 0
    assert ss._unrecorded_squash(w, "B1", None, None, False) is None, "a recorded head contains it"


# ─────────────────────────────────────────────────────────────────────────────
# The round's lens A findings, closed
# ─────────────────────────────────────────────────────────────────────────────
def _squash_of_b1(w: Path) -> str:
    return git(w, "log", "-1", "--format=%H", "--grep=(#1)", "main").stdout.strip()


def _loose_objects(w: Path) -> int:
    return sum(1 for d in (w / ".git/objects").iterdir() if len(d.name) == 2
               for _ in d.iterdir())


def test_a_squash_main_reverted_is_no_lead(squashed):
    """Recording PR #1's head would land the branch with its work gone, and Step 1-pre's revert
    check is blind to a change that only adds lines."""
    w, _ = squashed
    _doc(w, "B1", "2026-10-10")
    squash = _squash_of_b1(w)
    git(w, "revert", "--no-edit", squash)
    assert rh.took_files(str(w), "refs/heads/B1", "refs/heads/main")[0] == squash
    assert rh.kept_since(str(w), "refs/heads/B1", "refs/heads/main") == "lost"
    assert _landed(w, "B1") == ("NOT LANDED — no recorded PR head contains it, and main does not; "
                                f"main took its files in {squash[:12]}, and has lost part of them "
                                "since")
    assert ss._unrecorded_squash(w, "B1", None, None, False) is None


def test_a_main_that_changed_the_files_since_keeps_the_lead_and_says_so(squashed):
    """Both consumer branches: the default branch later edited the same lines, so the merge
    conflicts. The lead stands, and the line tells the person."""
    w, _ = squashed
    _doc(w, "B1", "2026-10-10")
    for name in git(w, "diff", "--name-only", "main~1", "main").stdout.split():
        if not name.startswith(("tasks/", "sysop/")):
            (w / name).write_text("rewritten on main\n")
            git(w, "add", name)
    git(w, "commit", "-qm", "rewrite (#2)")
    assert rh.kept_since(str(w), "refs/heads/B1", "refs/heads/main") == "changed"
    out = _landed(w, "B1")
    assert out.startswith("UNRECORDED SQUASH: PR #1 — ") and \
        "; main has changed its files since; held doc B1.md" in out, out
    assert ss._unrecorded_squash(w, "B1", None, None, False)[3] == "changed"


def test_kept_since_writes_nothing_into_the_repository(squashed):
    w, _ = squashed
    git(w, "gc", "-q")
    before = _loose_objects(w)
    # The claim flips conflict in tasks/index.yml, so this merge makes a blob no commit holds.
    assert rh.kept_since(str(w), "refs/heads/B1", "refs/heads/main") == "kept"
    assert _loose_objects(w) == before
    git(w, "revert", "--no-edit", _squash_of_b1(w))
    before = _loose_objects(w)
    assert rh.kept_since(str(w), "refs/heads/B1", "refs/heads/main") == "lost"
    assert _loose_objects(w) == before


def test_a_recorded_head_that_does_not_contain_the_branch_ends_the_lead(squashed):
    """Recording the head did not land it: the record step must not be offered again."""
    w, _ = squashed
    _doc(w, "B1", "2026-10-10")
    git(w, "checkout", "-q", "B1")
    git(w, "commit", "-q", "--amend", "-m", "amended after the squash")
    git(w, "checkout", "-q", "main")
    assert _landed(w, "B1").startswith("UNRECORDED SQUASH: PR #1 — ")
    assert record(w).returncode == 0
    assert _landed(w, "B1") == (
        "NOT LANDED — no recorded PR head contains it, and main does not; main took its files in "
        f"{_squash_of_b1(w)[:12]}, but PR #1's recorded head does not contain it")
    assert ss._unrecorded_squash(w, "B1", None, None, False) is None


def test_took_files_reads_a_signed_log(squashed, tmp_path):
    """`log.showSignature` puts the signature check on stdout; GitHub signs its squashes."""
    w, _ = squashed
    key = tmp_path / "key"
    if subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
                      capture_output=True).returncode != 0:
        pytest.skip("no ssh-keygen")
    squash = _land_by_hand(w, "B4", {"a.txt": "a\n"}, "land B4 (#7)")
    git(w, "-c", "gpg.format=ssh", "-c", f"user.signingkey={key}", "commit", "-q", "--amend",
        "-S", "-m", "land B4 (#7)")
    squash = _sha(w, "main")
    git(w, "config", "log.showSignature", "true")
    assert "gpgsig" in git(w, "cat-file", "commit", squash).stdout
    assert rh.took_files(str(w), "refs/heads/B4", "refs/heads/main") == (squash, "7")


def test_took_files_gives_up_past_its_candidate_budget(squashed, monkeypatch):
    w, _ = squashed
    _land_by_hand(w, "B4", {"a.txt": "a\n"}, "land B4 (#7)")
    git(w, "checkout", "-q", "B4")
    (w / "a.txt").write_text("past the squash\n")
    git(w, "commit", "-qam", "more")
    git(w, "checkout", "-q", "main")
    (w / "a.txt").write_text("main's own\n")
    git(w, "commit", "-qam", "edit (#8)")
    assert rh.took_files(str(w), "refs/heads/B4", "refs/heads/main") is None
    monkeypatch.setattr(rh, "TOOK_CANDIDATES", 1)
    with pytest.raises(rh.GitFailed, match="none of the first 1 of the 2 commits on "
                                           "refs/heads/main's first-parent line"):
        rh.took_files(str(w), "refs/heads/B4", "refs/heads/main")


def test_took_files_checks_its_budget_before_giving_up(squashed, monkeypatch):
    """The squash is the oldest candidate: 400 later commits touching a hot file do not hide it."""
    w, _ = squashed
    squash = _land_by_hand(w, "B4", {"a.txt": "a\n"}, "land B4 (#7)")
    for i in range(2):
        (w / "a.txt").write_text(f"a\nlater {i}\n")
        git(w, "commit", "-qam", f"later {i}")
    monkeypatch.setattr(rh, "TOOK_CANDIDATES", 1)
    assert rh.took_files(str(w), "refs/heads/B4", "refs/heads/main") == (squash, "7")


def test_took_files_reads_a_rename_as_both_paths(squashed):
    """A branch that renamed a.txt to b.txt shipped only where a.txt is gone too."""
    w, _ = squashed
    _land_by_hand(w, "B6", {"a.txt": "a\n"}, "add a (#4)")
    git(w, "checkout", "-q", "-b", "B7", "main")
    git(w, "mv", "a.txt", "b.txt")
    git(w, "commit", "-qm", "rename")
    git(w, "checkout", "-q", "main")
    (w / "b.txt").write_text("a\n")
    git(w, "add", "b.txt")
    git(w, "commit", "-qm", "copy, keep a (#5)")
    assert rh.took_files(str(w), "refs/heads/B7", "refs/heads/main") is None
    git(w, "rm", "-q", "a.txt")
    git(w, "commit", "-qm", "drop a (#6)")
    assert rh.took_files(str(w), "refs/heads/B7", "refs/heads/main")[1] == "6"


def _wt_doc(w: Path, branch: str = "B1") -> Path:
    wt = w.parent / f"wt-{branch.lower()}"
    git(w, "worktree", "add", "-q", str(wt), branch)
    _doc(wt, branch)
    return wt


@pytest.mark.parametrize("how", ["lock workspace only", "linked worktree only", "relative lock"])
def test_sitrep_reads_a_workspace_doc_by_each_route_alone(squashed, monkeypatch, how):
    w, _ = squashed
    assert record(w).returncode == 0
    _ignore_runtime(w)
    if how == "linked worktree only":
        _wt_doc(w)
        _write_lock(w, "T1", "B1", NOW)
    else:
        clone = w.parent / "ws-b1"
        git(w.parent, "clone", "-q", "-b", "B1", str(w), str(clone))
        _ignore_runtime(clone)
        _doc(clone, "B1")
        _write_lock(w, "T1", "B1", NOW)
        lk = w / "sysop/runtime/locks/T1.lock"
        where = "../ws-b1" if how == "relative lock" else str(clone)
        lk.write_text(lk.read_text() + f"workspace: {where}\n")
    t1 = _survey(w, monkeypatch)["T1"]
    assert (t1.state, t1.next_action) == (ss._MERGED_STATE, "/review-close T1"), (t1.state, t1.notes)
    assert any("its PR merged outside a close" in n for n in t1.notes), t1.notes


def test_sitrep_says_a_previous_close_merged_a_held_branch(squashed, monkeypatch):
    w, _ = squashed
    assert record(w).returncode == 0
    _doc(w, "B1", "2026-10-10")
    _write_lock(w, "T1", "B1", NOW)
    t1 = _survey(w, monkeypatch)["T1"]
    assert any("is contained in recorded PR #1's head — a previous close squash-merged it" in n
               for n in t1.notes), t1.notes


def test_sitrep_routes_a_squash_naming_no_pr_to_finding_it(squashed, monkeypatch):
    w, _ = squashed
    _doc(w, "B4", "2026-10-10", task="T4")
    squash = _land_by_hand(w, "B4", {"a.txt": "a\n"}, "land B4 by hand")
    _write_lock(w, "T4", "B4", NOW)
    t4 = _survey(w, monkeypatch)["T4"]
    assert t4.next_action == (
        f"find the PR that squashed {squash[:12]} and record its head: git fetch origin "
        '"refs/pull/<PR>/head:refs/sysop/merged-pr-heads/<PR>" and /review-close'), t4.next_action


def test_a_workspace_off_the_branch_lends_it_no_doc(squashed):
    """A detached or mid-rebase workspace may hold work the branch does not."""
    w, _ = squashed
    assert record(w).returncode == 0
    _ignore_runtime(w)
    wt = _wt_doc(w)
    git(wt, "checkout", "-q", "--detach")
    (wt / "w9.txt").write_text("work off the branch\n")
    git(wt, "add", "w9.txt")
    git(wt, "commit", "-qm", "detached work")
    _write_lock(w, "T1", "B1", NOW)
    lk = w / "sysop/runtime/locks/T1.lock"
    lk.write_text(lk.read_text() + f"workspace: {wt}\n")
    assert _landed(w, "B1") == ("NOT LANDED — no pending doc names it, in sysop/runtime/pending-docs/ "
                                "or in a workspace of the branch")



# ─────────────────────────────────────────────────────────────────────────────
# Round 2's findings, closed
# ─────────────────────────────────────────────────────────────────────────────
def _masked_revert(w: Path) -> str:
    """An append-only branch, squashed as #9; then main reverts its line in a.txt and edits its
    line in b.txt. The edit conflicts, which hid the revert: the lead reads `changed`."""
    for name, text in (("a.txt", "x\n"), ("b.txt", "y\n")):
        (w / name).write_text(text)
        git(w, "add", name)
    git(w, "commit", "-qm", "base files (#8)")
    squash = _land_by_hand(w, "B8", {"a.txt": "x\nA\n", "b.txt": "y\nB\n"}, "feat (#9)")
    (w / "a.txt").write_text("x\n")
    (w / "b.txt").write_text("y\nB edited\n")
    git(w, "commit", "-qam", "revert a, edit b (#10)")
    _doc(w, "B8", "2026-10-10", task="T8")
    return squash


def test_a_revert_beside_a_conflict_is_shown_before_anyone_records(squashed, monkeypatch):
    """Round 2's HIGH: `kept_since` reads it `changed`, and recording the head would land the
    reverted line (Step 1-pre is blind to an append-only change). The close shows what main did
    after the squash first, and /sitrep sends it to the close rather than to the fetch."""
    w, _ = squashed
    squash = _masked_revert(w)
    assert rh.kept_since(str(w), "refs/heads/B8", "refs/heads/main") == "changed"
    out = _landed(w, "B8")
    assert out.startswith("UNRECORDED SQUASH: PR #9 — ") and "main has changed its files since" in out
    r = subprocess.run([sys.executable, FB, "since", "B8", "main", squash], cwd=w, env=_ENV,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert "2 files changed" in r.stdout, r.stdout
    assert ("GONE: 2 of the 2 lines the branch added are not in refs/heads/main's tip\n"
            "a.txt: 1 of 1\nb.txt: 1 of 1\n  - a.txt: A\n  - b.txt: B\n") in r.stdout, r.stdout
    _write_lock(w, "T8", "B8", NOW)
    t8 = _survey(w, monkeypatch)["T8"]
    assert (t8.state, t8.next_action) == (ss._MERGED_STATE, "/review-close T8"), t8.next_action
    assert any("shows what it changed before asking" in n for n in t8.notes), t8.notes


def test_since_says_nothing_when_main_left_the_files_alone(squashed):
    w, _ = squashed
    r = subprocess.run([sys.executable, FB, "since", "B1", "main", _squash_of_b1(w)], cwd=w,
                       env=_ENV, capture_output=True, text=True, timeout=120)
    assert (r.returncode, r.stdout) == (0, "SINCE: nothing\n"), r.stdout + r.stderr
    r = subprocess.run([sys.executable, FB, "since", "B1", "main", "<commit>"], cwd=w,
                       env=_ENV, capture_output=True, text=True, timeout=120)
    assert r.returncode == 3, r.stdout


def test_kept_since_runs_no_merge_driver_the_repository_configures(squashed):
    """A configured driver is a program, and /sitrep reaches this read; an "ours" driver also
    turned a revert into `kept`. Git runs a driver only where both sides changed the file, so
    main reverts the branch's line in a.txt and edits a.txt elsewhere too."""
    w, _ = squashed
    marker = w.parent / "driver-ran"
    (w / "a.txt").write_text("x\n")
    (w / ".gitattributes").write_text("*.txt merge=keepours\n")
    git(w, "add", "a.txt", ".gitattributes")
    git(w, "commit", "-qm", "base a (#8)")
    _land_by_hand(w, "B8", {"a.txt": "x\nA\n"}, "feat (#9)")
    (w / "a.txt").write_text("z\nx\n")
    git(w, "commit", "-qam", "revert A, add z (#10)")
    git(w, "config", "merge.keepours.driver", f"touch {marker}; true")
    clean = git(w, "merge-tree", "--write-tree", "main", "B8")
    assert clean.returncode == 0 and marker.exists(), "control: the driver runs in the repository"
    marker.unlink()
    assert rh.kept_since(str(w), "refs/heads/B8", "refs/heads/main") == "lost"
    assert not marker.exists()


def test_kept_since_reads_a_repository_whose_path_holds_a_colon(squashed, tmp_path):
    w, _ = squashed
    odd = tmp_path / "co:lon"
    git(tmp_path, "clone", "-q", str(w), str(odd))
    git(odd, "branch", "-q", "B1", "origin/B1")
    assert rh.kept_since(str(odd), "refs/heads/B1", "refs/remotes/origin/main") == "kept"


def test_a_failed_check_says_which_read_failed(squashed, tmp_path):
    w, _ = squashed
    _doc(w, "B1", "2026-10-10")
    alone = tmp_path / "scripts"
    alone.mkdir()
    for name in ("feature_branch.py", "_ignored_link.py"):
        (alone / name).write_bytes((SCRIPTS / name).read_bytes())
    (alone / "reverted_heads.py").write_text(
        "class GitFailed(Exception):\n    pass\n\n"
        "def took_files(*a):\n    return ('0123456789abcdef', '1')\n\n"
        "def kept_since(*a):\n    raise GitFailed('merge-tree: unknown option')\n")
    r = subprocess.run([sys.executable, str(alone / "feature_branch.py"), "landed", "B1", "main"],
                       cwd=w, env=_ENV, capture_output=True, text=True, timeout=120)
    assert r.stdout.strip() == ("NOT LANDED — no recorded PR head contains it, and main does not "
                                "(main took its files in 0123456789ab, but whether it still holds "
                                "them was not read: merge-tree: unknown option)"), r.stdout + r.stderr



def test_the_since_report_shows_a_bounded_number_of_lines(squashed, monkeypatch):
    w, _ = squashed
    squash = _masked_revert(w)
    monkeypatch.setattr(rh, "GONE_SHOWN", 1)
    report = rh.since_report(str(w), "refs/heads/B8", "refs/heads/main", squash)
    assert report.endswith("  - a.txt: A\n  … and 1 more\n"), report


def test_the_since_report_counts_each_added_line_once(squashed):
    """A line the branch added twice, of which the tip keeps one, is one line gone."""
    w, _ = squashed
    (w / "c.txt").write_text("x\n")
    git(w, "add", "c.txt")
    git(w, "commit", "-qm", "base c (#8)")
    squash = _land_by_hand(w, "B9", {"c.txt": "x\nA\nA\n"}, "feat (#9)")
    (w / "c.txt").write_text("x\nA\n")
    git(w, "commit", "-qam", "drop one (#10)")
    report = rh.since_report(str(w), "refs/heads/B9", "refs/heads/main", squash)
    assert "GONE: 1 of the 2 lines the branch added" in report and "c.txt: 1 of 2" in report, report


# ─────────────────────────────────────────────────────────────────────────────
# The agy PR review's findings, closed
# ─────────────────────────────────────────────────────────────────────────────
def test_sitrep_takes_no_doc_from_a_workspace_off_the_branch(squashed, monkeypatch):
    """As step 0b reads it: a detached lock workspace lends the branch no doc."""
    w, _ = squashed
    assert record(w).returncode == 0
    _ignore_runtime(w)
    wt = _wt_doc(w)
    git(wt, "checkout", "-q", "--detach")
    _write_lock(w, "T1", "B1", NOW)
    lk = w / "sysop/runtime/locks/T1.lock"
    lk.write_text(lk.read_text() + f"workspace: {wt}\n")
    assert ss._claim_docs(w, "B1", None, None) == []
    assert _survey(w, monkeypatch)["T1"].state != ss._MERGED_STATE


def test_since_reads_a_flag_shaped_commit_as_a_commit(squashed, tmp_path):
    """`feature_branch.py since` is allow-listed: its operand must never reach git as an option."""
    w, _ = squashed
    target = tmp_path / "written"
    r = subprocess.run([sys.executable, FB, "since", "B1", "main", f"--output={target}"], cwd=w,
                       env=_ENV, capture_output=True, text=True, timeout=120)
    assert r.returncode == 2 and not target.exists(), r.stdout + r.stderr


def test_the_since_report_reads_added_lines_that_begin_with_plus_signs(squashed):
    w, _ = squashed
    (w / "c.txt").write_text("x\n")
    git(w, "add", "c.txt")
    git(w, "commit", "-qm", "base c (#8)")
    squash = _land_by_hand(w, "B9", {"c.txt": "x\n++i;\n"}, "feat (#9)")
    (w / "c.txt").write_text("x\n")
    git(w, "commit", "-qam", "revert (#10)")
    report = rh.since_report(str(w), "refs/heads/B9", "refs/heads/main", squash)
    assert "GONE: 1 of the 1 lines" in report and "  - c.txt: ++i;" in report, report


def test_the_since_report_prints_a_line_that_is_not_utf8(squashed):
    w, _ = squashed
    (w / "c.txt").write_bytes(b"x\n")
    git(w, "add", "c.txt")
    git(w, "commit", "-qm", "base c (#8)")
    git(w, "checkout", "-q", "-b", "B9", "main")
    (w / "c.txt").write_bytes(b"x\n\xff\xfe latin\n")
    git(w, "commit", "-qam", "bytes")
    git(w, "checkout", "-q", "main")
    git(w, "merge", "-q", "--squash", "B9")
    git(w, "commit", "-qm", "feat 2 (#11)")
    squash = _sha(w, "main")
    (w / "c.txt").write_bytes(b"x\n")
    git(w, "commit", "-qam", "revert (#12)")
    r = subprocess.run([sys.executable, FB, "since", "B9", "main", squash], cwd=w,
                       env=dict(_ENV, PYTHONIOENCODING="utf-8"), capture_output=True, timeout=120)
    assert r.returncode == 0 and b"\\xff\\xfe latin" in r.stdout, r.stdout + r.stderr


def test_took_files_reads_a_merge_commit_on_the_first_parent_line(squashed):
    """A `direct` close merges with --no-ff: the files arrive in the merge commit."""
    w, _ = squashed
    git(w, "checkout", "-q", "-b", "B6", "main")
    (w / "m.txt").write_text("m\n")
    git(w, "add", "m.txt")
    git(w, "commit", "-qm", "m")
    git(w, "checkout", "-q", "-b", "integration", "main")
    git(w, "merge", "-q", "--squash", "B6")
    git(w, "commit", "-qm", "integrate")
    git(w, "checkout", "-q", "main")
    git(w, "merge", "-q", "--no-ff", "-m", "Merge integration (#12)", "integration")
    assert rh.took_files(str(w), "refs/heads/B6", "refs/heads/main") == (_sha(w, "main"), "12")


def test_sitrep_reports_no_missing_doc_for_a_workspace_doc_of_another_name(squashed, monkeypatch):
    w, _ = squashed
    assert record(w).returncode == 0
    _ignore_runtime(w)
    clone = w.parent / "ws-b1"
    git(w.parent, "clone", "-q", "-b", "B1", str(w), str(clone))
    _ignore_runtime(clone)
    d = clone / "sysop/runtime/pending-docs"
    d.mkdir(parents=True)
    (d / "other-name.md").write_text('---\nbranch: "B1"\nroadmap_ids: [T1]\n---\n\nwork\n')
    _write_lock(w, "T1", "B1", NOW)
    lk = w / "sysop/runtime/locks/T1.lock"
    lk.write_text(lk.read_text() + "workspace: ../ws-b1\n")
    t1 = _survey(w, monkeypatch)["T1"]
    assert t1.state == ss._MERGED_STATE, t1.notes
    assert not any("no pending-doc found" in n for n in t1.notes), t1.notes
