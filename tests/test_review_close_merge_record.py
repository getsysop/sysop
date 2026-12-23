"""`Q-648`: a `direct` close's merge record, and the next close that lands a branch by it.

A `direct` close that merged a branch at Step 4a and stopped before Step 6 left the next close
nothing that said so: it rejected the branch (no commits past its base), closed no batch, and kept
the branch until a person deleted it. Step 4a item 5 now writes `refs/sysop/merged-by-close/<branch>`
at the merged tip (`feature_branch.py merged`), step 0b lands a branch whose record equals its tip
inside the default branch, and Step 6 forgets it (`feature_branch.py forget`). `/sitrep` reads the
same record. These tests run the shipped scripts on Phase 478's stopped-close fixture, with a bare
`origin` (step 0b's `ls-remote` needs one), and read the commands out of the skill text.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

import test_sitrep_batch_merged as M
from skill_runner_text import text_of
from test_sitrep_batch_merged import BRANCH, _batch, _git, _survey

REPO_ROOT = Path(__file__).resolve().parents[1]
CLOSE = REPO_ROOT / "core" / "skills" / "review-close" / "SKILL.md"
TEXT = text_of(CLOSE)
SMOKE = REPO_ROOT / "core" / "companion" / "scripts" / "smoke_detect.py"
RECORD = f"refs/sysop/merged-by-close/{BRANCH}"


def _fb(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "sysop/scripts/feature_branch.py", *args], cwd=root,
                          capture_output=True, text=True, env=M._env())


def _landed(root: Path) -> str:
    return _fb(root, "landed", BRANCH, "main").stdout.strip()


def _stopped(tmp_path: Path, merge: str = "rebase", hold: bool = False) -> Path:
    """Phase 478's stopped close, with a bare `origin` holding `main` from before the close."""
    claimed = M._claimed

    def with_origin(tp: Path):
        root, ws = claimed(tp)
        origin = tp / "origin.git"
        _git(tp, "init", "-q", "--bare", "-b", "main", str(origin))
        _git(root, "remote", "add", "origin", str(origin))
        _git(root, "push", "-q", "origin", "main")
        return root, ws

    M._claimed = with_origin
    try:
        return M._stopped(tmp_path, merge, hold)
    finally:
        M._claimed = claimed


def _item5() -> str:
    start = TEXT.index("5. **Record the merge, once item 2 merged the branch**")
    return TEXT[start:TEXT.index("#### Sysop-written shared append files", start)]


def _forget_rule() -> str:
    start = TEXT.index("**Then forget the merge records**")
    return TEXT[start:TEXT.index("**`direct` policy — per-branch cleanup** is an arm.", start)]


def _command(section: str) -> str:
    found = re.search(r" *```bash\n *(python3 sysop/scripts/feature_branch\.py [^\n]+)\n *```",
                      section)
    assert found, section
    return found.group(1)


def _record(root: Path) -> subprocess.CompletedProcess:
    """Step 4a item 5's command as the skill writes it, under `direct`."""
    cmd = (_command(_item5()).replace("<branch>", BRANCH).replace("<merge target>", "main")
           .replace("<default branch>", "main"))
    return subprocess.run(shlex.split(cmd), cwd=root, capture_output=True, text=True,
                          env=M._env())


def _route_doc(root: Path) -> None:
    """Step 4b and 4c ran: the batch is closed and the doc routed and committed."""
    M._run(root, "bash", "sysop/scripts/close_batch.sh", "--merge-target", "main", "7")
    for doc in (root / "sysop" / "runtime" / "pending-docs").glob("*.md"):
        doc.unlink()
    (root / "CHANGELOG.md").write_text("entry\n", encoding="utf-8")
    _git(root, "add", "CHANGELOG.md")
    _git(root, "commit", "-qm", "docs: consolidate documentation for 1 merged branches")


# ── the skill text ────────────────────────────────────────────────────────────

def test_item_5_follows_item_4_and_writes_the_record_after_every_merge():
    item4 = TEXT.index("4. If the merge conflicts, **route by which file conflicted**")
    item5 = TEXT.index("5. **Record the merge, once item 2 merged the branch**")
    assert item4 < item5, "the record follows item 4, so a resolved conflict's merge is recorded"
    rule = _item5()
    assert "(either arm, after any conflict item 4 resolved; never for a branch item 1 recorded `merged — …`)" in rule
    assert _command(rule) == ('python3 sysop/scripts/feature_branch.py merged "<branch>" '
                              '"<merge target>" "<default branch>"')
    assert "**Exit 1, 2 or 3**: stop and show its line." in rule


def test_step_0b_names_the_record_and_sends_it_to_2_after():
    start = TEXT.index("0b. **Landed check.**")
    step = TEXT[start:TEXT.index("\n1. `python3 sysop/scripts/feature_branch.py base", start)]
    assert "or the line names a `merge record` (Step 4a item 5). The verdict" in step
    assert "On a line naming a `merge record`, Step 2d's `2‑after` reads its tasks." in step
    after = TEXT[TEXT.index("**2‑after. The `## After merge` read.**"):]
    after = after[:after.index("\n")]
    assert after.endswith("A branch Step 2a approved as landed is not read, unless step 0b's "
                          "line named a `merge record`: then run this arm alone for each task it "
                          "claims, reading each body from `<default branch>`, which the merge "
                          "gave it.")


def test_step_8_and_step_2d_name_the_exception():
    assert ("or that Step 2a approved as landed unless step 0b's line named a\n"
            "               `merge record`.") in TEXT
    assert ("except one approved as landed (Step 2a step 0b; `2‑after` names its one exception)"
            in TEXT)


def test_a_stop_in_step_4d_prints_the_after_merge_line():
    """After Step 4c nothing names the branch's tasks, so the next close cannot print them."""
    arm = (CLOSE.parent / "steps" / "4d-direct.md").read_text(encoding="utf-8")
    assert ("**A stop anywhere in this arm prints Step 8's `After merge:` line in its report, for "
            "each branch whose doc Step 4c routed.**" in arm)
    # A held doc keeps its lock, so the next close's `2‑after` reads that branch (agy, #1077).
    assert "A branch whose doc Step 4c held is read by the next close." in arm
    assert arm.index("**A stop anywhere in this arm") < arm.index("Rule B safe-push sequence")


def test_step_4b_takes_only_a_record_landed_branch_as_an_operand():
    start = TEXT.index("### 4b. Close Merged Batches")
    step = TEXT[start:TEXT.index("### 4c.", start)]
    assert ("Write every branch Step 4a merged, and each one step 0b's line landed by a "
            "`merge record`, as its own operand") in step
    assert "whose branches Step 4a actually merged this run or step 0b landed by a `merge record`" in step
    # A branch landed by a stamp alone stays out: see the test below.
    assert "Record it `merged — already in <ref>` for Steps 4c, 6 and 8." in TEXT


def test_a_stamped_claim_with_no_commits_lands_without_naming_a_record(tmp_path):
    """The population Step 4b must not take: a claim with no commits whose held doc a close
    stamped lands by the stamp alone, and `close_batch.sh` would close its batch with nothing
    worked (round 1, lens B, reproduced)."""
    root, ws = M._claimed(tmp_path)
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    _git(root, "remote", "add", "origin", str(origin))
    _git(root, "push", "-q", "origin", "main")
    doc = root / "sysop" / "runtime" / "pending-docs" / "review-batch-7.md"
    doc.parent.mkdir(parents=True)
    doc.write_text(f'---\nbranch: {BRANCH}\nhold: "x"\nreview_task_ids: [TASK-0007]\n'
                   "roadmap_ids: []\n---\nbody\n", encoding="utf-8")
    _git(root, "worktree", "remove", str(ws))
    M._run(root, sys.executable, "sysop/scripts/pending_doc_hold.py", "check", "--stamp")
    line = _landed(root)
    assert line.startswith("LANDED: in main — ") and "merge record" not in line, line


def test_step_6_forgets_before_either_policy_arm_and_for_a_kept_branch():
    rule = _forget_rule()
    # Keyed on step 0b's line, not on item 1's record: a recorded PR head can land the same
    # branch first (`merged — PR #<N>`), and its record must still go (round 1, lens B).
    assert rule.startswith("**Then forget the merge records**, under both policies, for every "
                           "branch Step 4a merged and every branch whose step 0b line named a "
                           "`merge record`, a branch retained for a held doc included")
    assert TEXT.index("**HARD RULE — do not delete a branch whose pending-doc") < TEXT.index(
        "**Then forget the merge records**") < TEXT.index(
        "**`direct` policy — per-branch cleanup** is an arm.")
    assert _command(rule).startswith('python3 sysop/scripts/feature_branch.py forget "<branch>"')


# ── the writer ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("merge", ["rebase", "no-ff"])
def test_the_shipped_item_5_command_records_the_merged_tip(tmp_path, merge):
    root = _stopped(tmp_path, merge)
    r = _record(root)
    tip = _git(root, "rev-parse", f"refs/heads/{BRANCH}")
    assert r.returncode == 0 and r.stdout.strip() == f"RECORDED: {BRANCH} at {tip[:12]}", r
    assert _git(root, "rev-parse", RECORD) == tip


def test_a_pr_merge_target_records_nothing(tmp_path):
    root = _stopped(tmp_path)
    r = _fb(root, "merged", BRANCH, "merge/review-close-1", "main")
    assert r.returncode == 0 and r.stdout.startswith("NOT RECORDED: the merge target"), r
    assert _git(root, "for-each-ref", "refs/sysop/merged-by-close/") == ""


def test_a_branch_the_default_branch_does_not_contain_is_refused(tmp_path):
    root = _stopped(tmp_path)
    _git(root, "checkout", "-q", BRANCH)
    _git(root, "commit", "-q", "--allow-empty", "-m", "past main")
    _git(root, "checkout", "-q", "main")
    r = _fb(root, "merged", BRANCH, "main", "main")
    assert r.returncode == 1 and r.stdout.startswith("NOT RECORDED: main does not contain"), r
    assert _git(root, "for-each-ref", "refs/sysop/merged-by-close/") == ""


def test_a_gone_branch_s_record_does_not_block_a_new_one_on_its_path(tmp_path):
    """Refs are paths: a record left for a deleted `review/batch-7/x` would refuse
    `review/batch-7`'s, and the close would stop at item 5."""
    root = _stopped(tmp_path)
    _git(root, "update-ref", f"{RECORD}/x", _git(root, "rev-parse", "main"))
    r = _record(root)
    assert r.returncode == 0 and r.stdout.startswith("RECORDED: "), r
    assert _git(root, "for-each-ref", "--format=%(refname)", "refs/sysop/merged-by-close/") == RECORD


@pytest.mark.parametrize("args,code", [(("<branch>", "main", "main"), 3),
                                       (("nope", "main", "main"), 2),
                                       (("main", "main", "main"), 2)])
def test_the_writer_s_refusals(tmp_path, args, code):
    root = _stopped(tmp_path)
    assert _fb(root, "merged", *args).returncode == code


# ── step 0b ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("merge", ["rebase", "no-ff"])
def test_a_recorded_branch_lands_with_its_doc_and_after_it_is_routed(tmp_path, merge):
    root = _stopped(tmp_path, merge)
    assert _landed(root) == ("NOT LANDED — main contains it, but no doc naming it carries "
                             "held_since:")
    _record(root)
    tip = _git(root, "rev-parse", f"refs/heads/{BRANCH}")[:12]
    assert _landed(root) == f"LANDED: in main — merge record {tip}; held doc review-batch-7.md"
    _route_doc(root)  # a stop at Step 4d: the doc is gone
    assert _landed(root) == f"LANDED: in main — merge record {tip}"


def test_step_3c_reads_the_record_s_landed_line():
    """`smoke_detect.py` runs `landed` and takes only lines its own pattern matches."""
    pattern = re.search(r're\.match\(r"(LANDED: [^"]+)", _out\)', SMOKE.read_text()).group(1)
    assert re.match(pattern, "LANDED: in main — merge record 0123456789ab")


def test_rule_b_s_merge_first_keeps_a_recorded_branch_landed(tmp_path):
    """Rule B merges an advanced `origin` in rather than rebasing (Phase 379), so the
    recorded tip stays inside `main`."""
    root = _stopped(tmp_path)
    _record(root)
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(tmp_path / "origin.git"), str(other))
    _git(other, "commit", "-q", "--allow-empty", "-m", "an autonomous advance")
    _git(other, "push", "-q", "origin", "main")
    _git(root, "fetch", "-q", "origin", "refs/heads/main")
    _git(root, "merge", "--no-edit", "-q", "-m", "merge origin/main (autonomous advance)",
         "refs/remotes/origin/main")
    assert _landed(root).startswith("LANDED: in main — merge record ")


def test_a_commit_after_the_record_is_reviewed_again(tmp_path):
    root = _stopped(tmp_path)
    _record(root)
    _git(root, "checkout", "-q", BRANCH)
    (root / "more.txt").write_text("more", encoding="utf-8")
    _git(root, "add", "more.txt")
    _git(root, "commit", "-qm", "more")
    _git(root, "checkout", "-q", "main")
    assert _landed(root).startswith("NOT LANDED — main contains it, but") is False
    assert _landed(root).startswith("NOT LANDED"), _landed(root)


def test_a_reset_main_drops_the_record_s_landing(tmp_path):
    root = _stopped(tmp_path)
    _record(root)
    _git(root, "reset", "-q", "--hard", "origin/main")
    assert _landed(root).startswith("NOT LANDED"), _landed(root)
    for doc in (root / "sysop" / "runtime" / "pending-docs").glob("*.md"):
        doc.unlink()
    # A record outside the default branch does not stand in for a doc.
    assert _landed(root) == ("NOT LANDED — no pending doc names it, in sysop/runtime/"
                             "pending-docs/ or in a workspace of the branch")


def test_a_claim_with_a_doc_and_no_commit_has_no_record(tmp_path):
    """Phase 544's negative population prints the stopped close's line, and no step wrote it
    a record: step 1 rejects it before Step 4a."""
    root, ws = M._claimed(tmp_path)
    doc = ws / "sysop" / "runtime" / "pending-docs" / "review-batch-7.md"
    doc.parent.mkdir(parents=True)
    doc.write_text(f"---\nbranch: {BRANCH}\nreview_task_ids: [TASK-0007]\n---\nbody\n",
                   encoding="utf-8")
    M._run(root, sys.executable, "sysop/scripts/pending_doc_collect.py", "collect", str(ws), BRANCH)
    _git(root, "worktree", "remove", str(ws))
    assert _git(root, "for-each-ref", "refs/sysop/") == ""
    # With an `origin`, so `landed` reaches the stamp-or-record guard (agy, #1077).
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    _git(root, "remote", "add", "origin", str(origin))
    _git(root, "push", "-q", "origin", "main")
    assert _landed(root) == ("NOT LANDED — main contains it, but no doc naming it carries "
                             "held_since:"), _landed(root)


# ── Step 6 ────────────────────────────────────────────────────────────────────

def test_the_shipped_step_6_command_forgets_it_and_sweeps_a_gone_branch_s(tmp_path):
    root = _stopped(tmp_path)
    _record(root)
    _git(root, "branch", "gone")
    _fb(root, "merged", "gone", "main", "main")
    _git(root, "branch", "kept")
    _fb(root, "merged", "kept", "main", "main")
    _git(root, "branch", "-D", "gone")
    cmd = _command(_forget_rule()).replace('"<branch>" "<branch>"', f'"{BRANCH}"')
    r = subprocess.run(shlex.split(cmd), cwd=root, capture_output=True, text=True, env=M._env())
    assert r.returncode == 0, r
    assert sorted(r.stdout.splitlines()) == sorted(
        [f"FORGOTTEN: {BRANCH}", "FORGOTTEN: gone", "FORGET: 2 record(s) removed"]), r.stdout
    assert _git(root, "for-each-ref", "--format=%(refname)", "refs/sysop/merged-by-close/") == \
        "refs/sysop/merged-by-close/kept"
    assert _landed(root).startswith("NOT LANDED")
    assert _fb(root, "forget", "<branch>").returncode == 3


# ── /sitrep ───────────────────────────────────────────────────────────────────

def test_sitrep_still_routes_a_recorded_batch_to_close_batch_first(tmp_path):
    """Round 1, lens A: `landed` asks origin over `ls-remote` and this survey does not, so a
    `/review-close`-only route looped when origin's copy had moved; `close_batch.sh` first
    cannot, and with a record the close's Step 4b reads the batch `already-merged`."""
    root = _stopped(tmp_path, hold=True)
    before = _batch(_survey(root))["next_action"]
    _record(root)
    rb = _batch(_survey(root))
    assert rb["state"] == M.MERGED and rb["next_action"] == before, rb
    assert rb["next_action"].startswith("bash sysop/scripts/close_batch.sh 7")
    assert "pending_doc_hold.py" in rb["next_action"], rb["next_action"]
    assert any("the next close lands it by that close's merge record, unless origin's copy"
               in n for n in rb["notes"]), rb["notes"]


def test_sitrep_reads_a_recorded_batch_merged_once_the_doc_is_routed(tmp_path):
    """Phase 544's residual: with the doc routed, `/sitrep` read the batch `in progress`."""
    root = _stopped(tmp_path)
    for doc in (root / "sysop" / "runtime" / "pending-docs").glob("*.md"):
        doc.unlink()
    assert _batch(_survey(root))["state"] != M.MERGED
    _record(root)
    rb = _batch(_survey(root))
    assert rb["state"] == M.MERGED, rb
    assert rb["next_action"].startswith("bash sysop/scripts/close_batch.sh 7"), rb
    assert any("a close's merge record names its tip" in n for n in rb["notes"]), rb["notes"]


def test_sitrep_routes_a_recorded_branch_with_its_batch_closed_to_the_close(tmp_path):
    """A stop at Step 4d: the batch is `Merged` and the doc routed. Without the record the
    branch reads as an orphan to investigate."""
    root = _stopped(tmp_path)
    _route_doc(root)
    kinds = {d["kind"] for d in _survey(root)["discrepancies"]}
    assert "orphan branch" in kinds, kinds
    _record(root)
    got = _survey(root)
    kept = [d for d in got["discrepancies"] if d["kind"] == "branch kept for a pending doc"]
    assert len(kept) == 1 and "a close's merge record names its tip" in kept[0]["detail"], kept
    assert kept[0]["suggestion"] == "/review-close"
    assert got["recommended_next"]["command"] == "/review-close"
    assert "lands it by its merge record" in got["recommended_next"]["reason"]


@pytest.mark.parametrize("name, indexed", [("tech/tech-0001", True), ("hand-cut", False)])
def test_sitrep_routes_a_recorded_task_or_hand_cut_branch_to_the_close(tmp_path, name, indexed):
    """agy on #1077: a task branch whose task Step 4c marked done, and a branch of no task
    shape, were skipped before the record was read, so a stop at Step 4d read as idle."""
    root = _stopped(tmp_path)
    _route_doc(root)
    _git(root, "branch", name, BRANCH)
    if indexed:
        index = root / "tasks" / "index.yml"
        index.write_text(index.read_text(encoding="utf-8").replace(
            "tasks: []", f"tasks:\n  - {{id: TECH-0001, title: t, status: done, branch: {name}, "
            "body: archive/TECH-0001.md, phase: 1}"), encoding="utf-8")
        _git(root, "add", "tasks/index.yml")
        _git(root, "commit", "-qm", "close TECH-0001")
        _git(root, "branch", "-f", name, "main")
    _git(root, "branch", "-D", BRANCH)
    before = [d for d in _survey(root)["discrepancies"] if name in d["detail"]]
    assert before == [], before
    assert _fb(root, "merged", name, "main", "main").returncode == 0
    got = _survey(root)
    kept = [d for d in got["discrepancies"] if d["kind"] == "branch kept for a pending doc"]
    assert len(kept) == 1 and f"branch {name} has no lock" in kept[0]["detail"], kept
    assert "no index entry" not in kept[0]["detail"]
    assert kept[0]["suggestion"].endswith("/review-close")
    assert got["recommended_next"]["command"] == "/review-close", got["recommended_next"]


def test_sitrep_and_step_0b_agree_on_the_record(tmp_path):
    import sitrep_survey as ss
    root = _stopped(tmp_path)
    _route_doc(root)
    assert ss._merged_into_default(root, BRANCH, None, None, False) == ""
    _record(root)
    assert ss._merged_into_default(root, BRANCH, None, None, False) == "main"
    assert _landed(root).startswith("LANDED: in main — merge record ")


def test_a_record_the_tip_has_left_lands_nothing_in_either_reader(tmp_path):
    """Round 1, lens A's surviving mutant: the record must EQUAL the tip. Here the tip moved
    to a later `main`, so it is still inside the default branch, but not at the record."""
    import sitrep_survey as ss
    root = _stopped(tmp_path)
    _record(root)
    (root / "later.txt").write_text("later", encoding="utf-8")
    _git(root, "add", "later.txt")
    _git(root, "commit", "-qm", "later")
    _git(root, "branch", "-f", BRANCH, "main")
    assert _landed(root) == ("NOT LANDED — main contains it, but no doc naming it carries "
                             "held_since:"), _landed(root)
    assert ss._merge_record(root, BRANCH) is False


def test_a_reset_main_and_the_default_branch_land_nothing_in_sitrep(tmp_path):
    import sitrep_survey as ss
    root = _stopped(tmp_path)
    _record(root)
    assert ss._merge_record(root, BRANCH) is True
    _git(root, "update-ref", "refs/sysop/merged-by-close/main", "main")
    assert ss._merge_record(root, "main") is False
    _git(root, "reset", "-q", "--hard", "origin/main")
    assert ss._merge_record(root, BRANCH) is False


def test_a_failed_write_exits_2(tmp_path):
    root = _stopped(tmp_path)
    held = root / ".git" / "refs" / "sysop" / "merged-by-close" / "review"
    held.mkdir(parents=True)
    (held / "batch-7.lock").write_text("", encoding="utf-8")
    r = _record(root)
    assert r.returncode == 2, r
    assert "RECORDED" not in r.stdout, r.stdout


def test_sitrep_s_kept_branch_says_the_record(tmp_path):
    root = _stopped(tmp_path, hold=True)
    M._run(root, "bash", "sysop/scripts/close_batch.sh", "--merge-target", "main", "7")
    kept = [d for d in _survey(root)["discrepancies"]
            if d["kind"] == "branch kept for a pending doc"]
    assert len(kept) == 1 and "rejects it" in kept[0]["detail"], kept
    _record(root)
    kept = [d for d in _survey(root)["discrepancies"]
            if d["kind"] == "branch kept for a pending doc"]
    assert len(kept) == 1, kept
    assert ("A close's merge record names its tip, so the next close lands it and deletes it"
            in kept[0]["detail"]), kept
