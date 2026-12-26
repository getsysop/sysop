"""Phase 569 (`Q-830`): an executor commits before its checks, with a `Checks-Pending:` line, and
`/review-close` and `/document-work` stop on a branch whose last commit still has it.

The scripts are run on real repositories. The prose tests pin order and anchors, not whole
paragraphs, except the item text, which `PINNED_SPANS` hash-pins in `test_fix_in_branch_tier.py`.
"""
import subprocess
import sys
from pathlib import Path

import pytest

from tests._prose_guard_helpers import flat
from tests.skill_runner_text import text_of

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "core/companion/scripts"
CLAIM = (ROOT / "core/skills/claim-task/SKILL.md").read_text(encoding="utf-8")
BUILD = (ROOT / "core/skills/auto-build/SKILL.md").read_text(encoding="utf-8")
CLOSE = text_of(ROOT / "core/skills/review-close/SKILL.md")
DOCWORK = (ROOT / "core/skills/document-work/SKILL.md").read_text(encoding="utf-8")


def git(repo, *args):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "-c", "commit.gpgsign=false", *args],
        cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    (r / "a.py").write_text("x = 1\n", encoding="utf-8")
    git(r, "add", "a.py")
    git(r, "commit", "-qm", "base")
    git(r, "switch", "-qc", "tech/t-1")
    (r / "a.py").write_text("x = 2\n", encoding="utf-8")
    return r


def run(repo, script, *args):
    p = subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=repo,
                       capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def base(repo):
    return run(repo, "feature_branch.py", "base", "tech/t-1", "main")


def probe(repo):
    return run(repo, "trailer_probe.py", "T-1", "main")


MARKED = "tech: do it (T-1)\n\nChecks-Pending: T-1\n"
DONE = "tech: do it (T-1)\n\nDoc-Work: T-1\n"


def test_the_changed_file_list_is_empty_until_the_early_commit(repo):
    """The defect: what item 4 and a project's Ratchet read before item 3a existed."""
    listing = ("diff", "--name-only", "refs/heads/main...HEAD")
    assert git(repo, *listing) == ""
    git(repo, "commit", "-qam", MARKED)
    assert git(repo, *listing) == "a.py"


def test_a_marked_tip_stops_both_readers(repo):
    git(repo, "commit", "-qam", MARKED)
    git(repo, "commit", "-q", "--allow-empty", "--amend", "-m", MARKED)
    named = git(repo, "log", "-1", "--format=%h %s")
    rc, out, _ = probe(repo)
    git(repo, "switch", "-q", "main")  # where a close runs `base`: HEAD is not the branch
    assert (rc, out) == base(repo)[:2], "one answer, one remedy, from both readers"
    first, remedy = out.splitlines()
    assert (rc, first) == (4, f"CHECKS PENDING: {named}")
    for step in ("pre-merge checks", "commit on top", "`--allow-empty`", "/document-work"):
        assert step in remedy


@pytest.mark.parametrize("message", [
    MARKED + "\nCo-Authored-By: x <x@example.invalid>\n",
    MARKED + "Co-Authored-By: x <x@example.invalid>\n",
    "tech: do it (T-1)\n\nChecks-Pending:\n",
    "  tech: do it (T-1)\n\n  Checks-Pending: T-1\n",
    "tech: do it (T-1)\n\nchecks-pending: T-1\n",
], ids=["a paragraph below it", "a trailer beside it", "no id", "an indented heredoc", "lower case"])
def test_the_line_is_found_wherever_it_is_a_line(repo, message):
    git(repo, "commit", "-qam", message)
    assert base(repo)[0] == 4 and probe(repo)[0] == 4


@pytest.mark.parametrize("message", [
    DONE, "tech: do it (T-1)\n\nIt drops the `Checks-Pending:` line.\n",
    "tech: read Checks-Pending: lines (T-1)\n",
], ids=["finished", "quoted in prose", "in the subject"])
def test_an_unmarked_tip_gets_its_base(repo, message):
    git(repo, "commit", "-qam", message)
    rc, out, _ = base(repo)
    assert (rc, out) == (0, f"BASE: {git(repo, 'rev-parse', 'main')}\n")
    assert probe(repo)[0] == 0


def test_the_amend_clears_it(repo):
    git(repo, "commit", "-qam", MARKED)
    (repo / "b.py").write_text("y = 1\n", encoding="utf-8")
    git(repo, "add", "b.py")
    git(repo, "commit", "-q", "--amend", "--no-edit")
    assert base(repo)[0] == 4, "a later --no-edit amend keeps the line on"
    git(repo, "commit", "-q", "--amend", "-m", DONE)
    assert base(repo)[0] == 0
    assert probe(repo)[1].startswith("CARRIED: ")


def test_a_commit_on_top_clears_it_and_one_below_does_not_matter(repo):
    git(repo, "commit", "-qam", MARKED)
    git(repo, "commit", "-q", "--allow-empty", "-m", "a person finished it")
    assert base(repo)[0] == 0 and probe(repo)[0] == 0


def test_the_stated_remedy_works_and_an_empty_commit_is_enough(repo):
    git(repo, "commit", "-qam", MARKED)
    git(repo, "commit", "-q", "--allow-empty", "-m", "tech: checks done (T-1)")
    assert base(repo)[0] == 0 and probe(repo)[1].startswith("NOT CARRIED: ")


def test_bringing_the_default_branch_in_does_not_clear_it(repo):
    git(repo, "commit", "-qam", MARKED)
    git(repo, "switch", "-q", "main")
    (repo / "m.py").write_text("m = 1\n", encoding="utf-8")
    git(repo, "add", "m.py")
    git(repo, "commit", "-qm", "main moves")
    git(repo, "switch", "-q", "tech/t-1")
    git(repo, "merge", "-q", "--no-edit", "main")
    assert base(repo)[0] == 4 and probe(repo)[0] == 4


def test_a_line_on_the_default_branch_marks_no_branch_cut_there(repo):
    """A squash message can carry the line onto `main`."""
    git(repo, "stash", "-q")
    git(repo, "switch", "-q", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", MARKED)
    assert probe(repo)[0] == 0
    git(repo, "branch", "-f", "tech/t-1", "main")
    assert base(repo)[0] == 0
    git(repo, "switch", "-q", "tech/t-1")
    assert probe(repo)[0] == 1


def test_an_earlier_trailer_does_not_hide_a_marked_tip(repo):
    """The answers run commits on a branch whose first commit already carries `Doc-Work:`."""
    git(repo, "commit", "-qam", DONE)
    git(repo, "commit", "-q", "--allow-empty", "-m", MARKED)
    assert probe(repo)[0] == 4


def test_the_probe_still_says_no_commits_on_a_fresh_branch(repo):
    git(repo, "stash", "-q")
    assert probe(repo)[0] == 1


def order(text, *anchors):
    at = [text.index(a) for a in anchors]
    assert at == sorted(at), list(zip(anchors, at))
    return at


def test_both_executors_commit_before_the_first_check_and_unmark_after_the_last():
    start = CLAIM.index("**START OF EXECUTOR PROMPT**")
    order(CLAIM[start:], "3a. **Commit before the checks.**", "4. **Post-fix convention verification",
          "5. **Run the consumer's pre-merge", "6. **Post-fix UI verification.**", "7. **Commit** — a SINGLE commit",
          "without the `Checks-Pending:` line")
    order(BUILD, "3a. **Commit before the checks.**", "4. **Post-fix convention verification**",
          "4b. **Run the consumer's pre-merge", "5. **Post-fix UI verification**",
          "5b. **Invoke `/document-work --non-interactive`**",
          "rewriting its message without the `Checks-Pending:` line")


@pytest.mark.parametrize("text", [CLAIM, BUILD], ids=["claim-task", "auto-build"])
def test_the_item_starts_its_own_line_and_keeps_its_marker(text):
    before, item = text.split("3a. **Commit before the checks.**", 1)
    item = flat(item.split("\n4. ", 1)[0])
    assert before.endswith("\\\n"), "a hard break, or the item runs into the paragraph above"
    for need in ("never", "`git commit --amend --no-edit` before you run a check again",
                 "`Checks-Pending: <", "`/review-close` skips a branch whose last commit has"):
        assert need in item


def test_the_answers_run_amends_only_its_own_commit():
    addendum = CLAIM.split("**START OF ANSWERS ADDENDUM**", 1)[1].split("**END OF ANSWERS", 1)[0]
    assert "**Make a new commit** in item 3a, and amend only that one in item 7." in addendum
    assert "Do not amend or rewrite the first executor's commit" in addendum


def test_the_close_skips_and_document_work_stops():
    step = next(l for l in CLOSE.splitlines() if l.startswith("1. `python3 sysop/scripts/feature_branch.py base"))
    assert "**Exit 4** (`CHECKS PENDING:`)" in step
    assert "**SKIP — checks pending**, handled as step 0's is" in step
    assert step.index("**Exit 4**") < step.index("close_arms.py reviewed"), "before anything is recorded"
    read = next(l for l in DOCWORK.splitlines() if l.startswith("**Read the line it prints:"))
    assert "`CHECKS PENDING:` (exit 4): stop as Step 0 says." in read
    assert "(paused work present, checks pending, clone not" in CLOSE, "not a Step 2b target"


@pytest.mark.parametrize("text,hook,own", [
    (CLAIM, "fix it and commit again, never with `--no-verify`", "amend only the commit this run made"),
    (BUILD, "never pass `--no-verify`", "on the commit this run made and no other"),
], ids=["claim-task", "auto-build"])
def test_the_early_commit_keeps_the_hook_the_history_and_the_secrets(text, hook, own):
    item = text.split("3a. **Commit before the checks.**", 1)[1].split("\n4. ", 1)[0]
    assert hook in item and own in item
    assert "by name" in item and "secret" in item
    assert "`git log -1 --format=%B` must show" in item


def test_a_resumed_run_with_nothing_left_to_commit_can_still_commit():
    item = CLAIM.split("3a. **Commit before the checks.**", 1)[1].split("\n4. ", 1)[0]
    assert "When an earlier run already committed all the work, commit with `--allow-empty`." in item


def test_what_the_early_commit_must_not_change():
    """Lens B's unheld mutants: a finding is fixed and not noted, and both reports name the commit."""
    assert "Fix regressions before item 7." in CLAIM
    assert "and fix any regressions." in BUILD
    arm = next(l for l in CLAIM.splitlines() if l.startswith("**On `STATUS: BLOCKED`**"))
    assert "or committed with a `Checks-Pending:` line" in arm
    assert BUILD.count("envelope parse error AND no finished work found (a commit and a pending doc") == 2


def test_a_stopped_run_and_the_last_commit_are_both_read_for_the_marker():
    blocked = next(l for l in CLAIM.splitlines() if l.startswith("- **`BLOCKED`**: the claimed work"))
    assert "still has its `Checks-Pending:` line" in blocked
    final = CLAIM.split("7. **Commit** — a SINGLE commit", 1)[1].split("```", 1)[0]
    assert "git log -1 --format=%B" in final
    assert "has the `Doc-Work:` line and no `Checks-Pending:` line" in final


def test_document_work_stops_before_it_can_edit_or_commit():
    """Steps 1b and 1c edit files, and Step 2 then commits on top, which clears the marker."""
    order(DOCWORK, "**Then check that no stopped executor's work is here**",
          'trailer_probe.py "<TASK_ID>" "<default branch>"',
          "**`CHECKS PENDING:` (exit 4): stop, and edit, commit and write nothing.**",
          "## Step 1b: Simplify Pass", "## Step 1c: UI Verification", "## Step 2: Commit Code Changes")
    step = DOCWORK.split("**Then check that no stopped", 1)[1].split("## Step 1b", 1)[0]
    assert "Write `none` for `<TASK_ID>` when no task ID resolves" in step
    assert "**Exit 0 or 1: go on;**" in step and "**Any other exit: stop and show its stderr**" in step
    assert "Under `--non-interactive`, end\nthe run as failed" in step


def test_a_moved_branch_that_is_marked_is_never_offered_for_merge():
    arm = (ROOT / "core/skills/review-close/steps/4a-moved.md").read_text(encoding="utf-8")
    order(arm, "**First, in every mode**, run `python3 sysop/scripts/feature_branch.py base",
          "**Exit 4** (`CHECKS PENDING:`)", "4a-SKIP it without asking",
          "**Any other non-zero exit**: stop and show its stderr.", "- **Attended**")


def test_every_amend_that_can_meet_an_empty_commit_allows_one(repo):
    """A resumed run and the printed remedy both make empty commits, and git refuses to amend one."""
    git(repo, "commit", "-qam", "work")
    git(repo, "commit", "-q", "--allow-empty", "-m", MARKED)
    with pytest.raises(subprocess.CalledProcessError):
        git(repo, "commit", "-q", "--amend", "-m", DONE)
    git(repo, "commit", "-q", "--amend", "--allow-empty", "-m", DONE)
    assert probe(repo)[1].startswith("CARRIED: ")
    final = CLAIM.split("7. **Commit** — a SINGLE commit", 1)[1].split("```", 1)[0]
    assert "with `--allow-empty` when it is an empty one" in final
    assert "`git commit --amend --no-edit --allow-empty --trailer" in DOCWORK


def test_the_probe_answers_with_no_task_id(repo):
    git(repo, "commit", "-qam", MARKED)
    assert run(repo, "trailer_probe.py", "none", "main")[0] == 4
    assert run(repo, "trailer_probe.py", "", "main")[0] == 3
