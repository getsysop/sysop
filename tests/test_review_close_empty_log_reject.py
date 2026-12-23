"""`/review-close` on a branch a `direct` close merged and then stopped on before Step 4b.

The stopped close left the branch inside `main`, its batch `In Progress` and its doc
collected but unheld. Step 2a had no verdict for the follow-up close's empty log, and an
approval would reach Step 4b's `close_batch.sh`, whose ancestry gate passes trivially for a
branch with no commits; step 0b prints the same line for a claim that wrote its doc and made
no commit. So step 1 rejects a branch with no commits past its base, and 4a-post's `direct` recovery names the batch
step (Wade's menu of 2026-12-16: text only). These tests run the shipped scripts on Phase
478's stopped-close fixture, with the commands read out of the skill text.
"""

from __future__ import annotations

import re
import shlex
import sys
from pathlib import Path

import pytest

from skill_runner_text import text_of
from test_sitrep_batch_merged import BRANCH, _batch, _claimed, _git, _run, _stopped, _survey

REPO_ROOT = Path(__file__).resolve().parents[1]
CLOSE = REPO_ROOT / "core" / "skills" / "review-close" / "SKILL.md"
TEXT = text_of(CLOSE)


def _step1() -> str:
    """Step 2a step 1: from its `base` command to step 2."""
    start = TEXT.index('1. `python3 sysop/scripts/feature_branch.py base "<branch>"')
    return TEXT[start:TEXT.index("\n2. `git diff <base> refs/heads/<branch> --stat`", start)]


def _recovery() -> str:
    """4a-post's `direct` recovery bullet."""
    start = TEXT.index("   - **`direct`** — the merges are on local `main`, unpushed.")
    return TEXT[start:TEXT.index("\n", start)]


def _landed(root: Path) -> str:
    return _run(root, sys.executable, "sysop/scripts/feature_branch.py", "landed", BRANCH,
                "main").stdout.strip()


def test_step_1_rejects_an_empty_log_and_names_the_batch_recovery():
    step = _step1()
    rule = step.split("**When `git rev-list --count <base>..refs/heads/<branch>` prints `0`**", 1)
    assert len(rule) == 2, "the reject must key on <base>..<branch>, not on step 1's log"
    assert rule[1].startswith(", nothing is left to merge: the verdict is **reject — no commits**")
    assert "approve" not in rule[1], "a branch with nothing to merge must not be approved"
    # The batch commands go to a person only where a stopped close differs from a claim.
    for gate in ("under `direct`", "a doc in the main checkout's `sysop/runtime/pending-docs/`",
                 "Step 1a listed no worktree on it"):
        assert gate in rule[1], gate
    assert "`4a-post`'s `direct` batch recovery in the reason" in rule[1]
    assert "`2‑after` would read from its tasks' bodies, verbatim" in rule[1]


@pytest.mark.parametrize("hold", [False, True])
@pytest.mark.parametrize("merge", ["no-ff", "rebase"])
def test_the_stopped_close_prints_the_line_the_rule_names_and_an_empty_log(tmp_path, merge, hold):
    root = _stopped(tmp_path, merge, hold)
    quoted = re.search(r"step 0b also printed `(NOT LANDED — [^`]+)`", _step1()).group(1)
    assert _landed(root) == quoted.replace("<default branch>", "main")
    base = _run(root, sys.executable, "sysop/scripts/feature_branch.py", "base", BRANCH,
                "main").stdout.strip()
    assert base == f"BASE: {_git(root, 'rev-parse', f'refs/heads/{BRANCH}')}"
    assert _git(root, "rev-list", "--count", f"{base[6:]}..refs/heads/{BRANCH}") == "0"
    # The stopped close collected the doc into the main checkout and removed the worktree.
    assert (root / "sysop" / "runtime" / "pending-docs" / "review-batch-7.md").is_file()
    assert f"branch refs/heads/{BRANCH}" not in _git(root, "worktree", "list", "--porcelain")


def test_a_claim_with_no_commits_and_no_doc_prints_another_line(tmp_path):
    root, _ws = _claimed(tmp_path)
    assert _landed(root).startswith("NOT LANDED — no pending doc names it")


def test_a_claim_with_a_doc_and_no_commit_prints_the_same_line_but_fails_the_gates(tmp_path):
    """Why no approval keys on the 0b line, and why the batch commands are gated: the claim
    prints the stopped close's line, keeps its worktree, and its doc is not in the main
    checkout's pending-docs."""
    root, ws = _claimed(tmp_path)
    doc = ws / "sysop" / "runtime" / "pending-docs" / "review-batch-7.md"
    doc.parent.mkdir(parents=True)
    doc.write_text(f"---\nbranch: {BRANCH}\ndate: 2026-12-16\ntype: fix\nroadmap_ids: []\n"
                   'summary: "s"\n---\nbody\n', encoding="utf-8")
    quoted = re.search(r"step 0b also printed `(NOT LANDED — [^`]+)`", _step1()).group(1)
    assert _landed(root) == quoted.replace("<default branch>", "main")
    assert f"branch refs/heads/{BRANCH}" in _git(root, "worktree", "list", "--porcelain")
    assert not (root / "sysop" / "runtime" / "pending-docs").exists()


def test_a_branch_inside_a_recorded_head_with_an_empty_log_is_not_rejected(tmp_path):
    """Step 1's log leaves out commits a recorded PR head holds, so it is empty for a branch
    inside a head; the reject's count is not, and the branch goes on to Step 4a's `REPLAY 0`."""
    root, ws = _claimed(tmp_path)
    (ws / "fix.txt").write_text("fix", encoding="utf-8")
    _git(ws, "add", "-A")
    _git(ws, "commit", "-qm", "fix")
    _git(root, "update-ref", "refs/sysop/merged-pr-heads/5", f"refs/heads/{BRANCH}")
    base = _run(root, sys.executable, "sysop/scripts/feature_branch.py", "base", BRANCH,
                "main").stdout.strip()[6:]
    log = _run(root, sys.executable, "sysop/scripts/git_ro.py", ".", "log",
               f"{base}..refs/heads/{BRANCH}", "--not", "--glob=refs/sysop/merged-pr-heads/*",
               "--oneline").stdout.strip()
    assert log == ""
    assert _git(root, "rev-list", "--count", f"{base}..refs/heads/{BRANCH}") == "1"


def _recovery_commands() -> tuple[str, str]:
    spans = re.findall(r"`([^`]+)`", _recovery())
    listing = [s for s in spans if "review_index.py --list --merged" in s]
    closing = [s for s in spans if "close_batch.sh" in s]
    delete = [s for s in spans if s.startswith("git branch -d")]
    assert len(listing) == 1 and len(closing) == 1 and len(delete) == 1, spans
    return listing[0], closing[0], delete[0]


@pytest.mark.parametrize("doc_routed", [False, True], ids=["before the next close",
                                                           "after it routed the doc"])
def test_the_recovery_commands_close_the_batch(tmp_path, doc_routed):
    """Run as the recovery writes them. A follow-up close that ran first routed the doc
    (Step 4c 1b) and kept the rejected branch (Step 6), so the commands still work."""
    root = _stopped(tmp_path, "rebase", hold=False)
    if doc_routed:
        (root / "sysop" / "runtime" / "pending-docs" / "review-batch-7.md").unlink()
    listing, closing, delete = _recovery_commands()
    rows = _run(root, *shlex.split(listing.replace("<branch>…", BRANCH))).stdout
    batches = [r.split("\t")[0] for r in rows.splitlines() if r.split("\t")[2] != "Merged"]
    assert batches == ["7"], rows
    closing = closing.replace('"<default branch>"', "main").replace("<N>…", " ".join(batches))
    out = _run(root, *shlex.split(closing)).stdout
    assert "close-batch commit present: 1" in out, out
    assert _git(root, "log", "-1", "--pretty=%s") == "docs: close Batch 7"
    assert "`Merged`" in (root / "review_tasks.md").read_text(encoding="utf-8")
    assert not (root / "sysop" / "runtime" / "locks" / "BATCH-7.lock").exists()
    if doc_routed:  # the batch is closed and a close has routed the doc: the delete runs
        _run(root, *shlex.split(delete.replace("<branch>", BRANCH)))
        assert _git(root, "branch", "--list", BRANCH) == ""


def test_sitrep_tells_the_person_to_delete_a_kept_branch_a_close_rejected(tmp_path):
    """After `/sitrep`'s route (`close_batch.sh`), the kept-branch discrepancy names the
    follow-up close's reject and the `git branch -d`, which no close runs."""
    root = _stopped(tmp_path, "rebase", hold=False)
    _run(root, "bash", "sysop/scripts/close_batch.sh", "7")
    kept = [d for d in _survey(root)["discrepancies"]
            if d["kind"] == "branch kept for a pending doc"]
    assert len(kept) == 1, kept
    assert "A close that rejects it (no commits past its base) keeps it after routing the doc: " \
           "then delete it with `git branch -d`" in kept[0]["detail"], kept[0]["detail"]


def test_step_4_s_verdict_line_adds_no_approval():
    """Step 4 sits outside the step 1 pin; an "approve, an empty log too" there would contradict
    the reject with every other guard green (the round's lens B, M1b)."""
    assert TEXT.count("\n4. Verdict: ") == 1
    assert "\n4. Verdict: **approve** (merge to main) or **reject** (report reason, leave branch)\n" in TEXT


def test_the_recovery_deletes_the_kept_branch_once_its_doc_is_routed():
    rec = _recovery()
    assert ("once its batch is closed and a close has routed its doc, delete it with "
            "`git branch -d <branch>`") in rec
    # The timeout belongs to close_batch.sh's call, so it follows that command, not the delete.
    timeout = rec.index("Pass `timeout: 300000` to the Bash tool call")
    assert rec.index("close_batch.sh") < timeout < rec.index("git branch -d")


def test_the_recovery_carries_the_tracker_lock_timeout():
    assert ("Pass `timeout: 300000` to the Bash tool call; it can wait 120 s for the tracker lock."
            in _recovery())


def test_sitrep_reads_the_batch_in_progress_once_the_doc_is_routed(tmp_path):
    """`REFERENCE.md` § *A landed branch stays approved*: run the recovery before the
    follow-up close, because once that close routes the doc `/sitrep` loses the doc its
    `merged, close pending` route keys on. A record of the merge is the open fix."""
    root = _stopped(tmp_path, "rebase", hold=False)
    assert _batch(_survey(root))["state"] == "merged, close pending"
    (root / "sysop" / "runtime" / "pending-docs" / "review-batch-7.md").unlink()
    assert _batch(_survey(root))["state"] == "in progress"
