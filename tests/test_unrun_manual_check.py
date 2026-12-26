"""Phase 566 — `Q-817` and `Q-818`: what a person still owes before the merge reaches Step 3c's
ask, and a drive runs the branch's code.

`Q-817`: a consumer's executor wrote "Manual check for `/review-close`" as bold text inside
`## Resolution`. `smoke_detect.py` finds a procedure by its heading, so the close asked nothing
and archived the task. The executors now write such a check under `## Manual smoke required`,
and `/document-work` under `## Before merge` when no body carries it.

`Q-818`: Step 3c runs before the merge, so an approved branch's code is only in its workspace.
The drive option said nothing about where to run.

The first half runs the shipped detector on each shape; the second pins the instructions.
Every remote here is a local bare repository. No fixture names a real URL.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _prose_guard_helpers import flat  # noqa: E402
from test_review_close_smoke_gate import _run, _signals  # noqa: E402
from test_review_close_smoke_held_and_tip import _field, _index, _task, _tree  # noqa: E402
from test_review_close_smoke_index_reads import DOC_X, LOCK, _branch  # noqa: E402
from test_smoke_detect_executor_result import PROC  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CLAIM = REPO / "core/skills/claim-task/SKILL.md"
BUILD = REPO / "core/skills/auto-build/SKILL.md"
DOCWORK = REPO / "core/skills/document-work/SKILL.md"
SIGNALS = REPO / "core/skills/review-close/steps/3c-signals.md"
LOCATE = REPO / "core/companion/scripts/workspace_locate.py"
RESUME = REPO / "core/skills/review-close/steps/prepare-resume.md"

HEADING = "## Manual smoke required"
CHECK = "Run `/report-issues` with no arguments. Pass: none of the six is listed.\n"
RESOLUTION = "## Resolution\n\nThe legend is fixed.\n\n"
PROSE = f"# X\n\n{RESOLUTION}The dry run was not run here. **Manual check for `/review-close`:** {CHECK}"
FOLLOW_UPS = "\n**Follow-ups:** one vocabulary mismatch.\n"
UNDER_HEADING = (f"# X\n\n{RESOLUTION}{FOLLOW_UPS}\n## Test decision\n\nno test because docs.\n\n"
                 f"{HEADING}\n\n{CHECK}")


def _out(tmp_path: Path, body: str, doc: str | None = None) -> str:
    repo = _tree(tmp_path, index=_index(_task("FEAT-X", smoke=False)), bodies={"FEAT-X.md": "# X\n"},
                 pending={"feat-x.md": doc} if doc else None, locks={"FEAT-X.lock": LOCK})
    _branch(repo, body=body)
    return _run(repo, [], branches=["feat/x"])


def test_a_check_left_in_prose_is_never_asked(tmp_path):
    """The defect's premise. If the detector ever reads prose, the item's reason is gone."""
    assert _out(tmp_path, PROSE).splitlines()[0] == "NO_SMOKE_REQUIRED"


def test_the_prescribed_heading_is_asked_and_carries_only_the_check(tmp_path):
    out = _out(tmp_path, UNDER_HEADING)
    assert _signals(out) == 1, out
    assert CHECK.strip() in out
    assert "Follow-ups" not in out and "The legend is fixed" not in out, out


def test_another_procedures_pass_rides_on_the_ask_and_does_not_replace_it(tmp_path):
    out = _out(tmp_path, UNDER_HEADING + "\n## Smoke result\n\nPASS\n\nRan the export procedure.\n")
    assert _signals(out) == 1, out
    [line] = _field(out, "EXECUTOR RESULT")
    assert line.startswith("PASS"), line
    asked = out.split("---SIGNAL---")[1].split("---EXECUTOR RESULT")[0]
    assert CHECK.strip() in asked and "Ran the export procedure" not in asked, out


def test_a_check_written_in_both_carriers_is_asked_twice(tmp_path):
    """Why `/document-work` leaves a check alone when the body has it."""
    doc = DOC_X + f"\n## Before merge\n\n{CHECK}"
    assert _signals(_out(tmp_path / "both", UNDER_HEADING, doc)) == 2
    assert _signals(_out(tmp_path / "doc", "# X\n", doc)) == 1


def test_a_failed_run_with_no_procedure_heading_is_never_asked(tmp_path):
    """Why the item covers a check whose last run did not pass, not only one nobody ran."""
    out = _out(tmp_path, f"# X\n\n{RESOLUTION}\n## Smoke result\n\nFAIL — step 1\n")
    assert out.splitlines()[0] == "NO_SMOKE_REQUIRED", out


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _locate(repo: Path, branch: str) -> str:
    return subprocess.run([sys.executable, str(LOCATE), branch], cwd=repo, check=True,
                          capture_output=True, text=True).stdout.strip()


def test_a_merged_branchs_held_doc_reads_as_the_rule_quotes_it(tmp_path):
    """The rule sends a `NOT MERGING:` signal to the main checkout on these exact words."""
    held = "---\nbranch: feat/old\nroadmap_ids: []\nheld_since: 2026-12-01\nhold: \"a rollout\"\n---\n\n" + PROC
    repo = _tree(tmp_path, index=_index(_task("FEAT-X", smoke=False)), bodies={"FEAT-X.md": "# X\n"},
                 pending={"feat-old.md": held})
    _git(repo, "branch", "feat/old")
    [note] = _field(_run(repo, [], branches=[]), "NOT MERGING")
    assert "`feat/old` is already in HEAD" in note, note
    assert _locate(repo, "feat/old") == "workspace=<none> shape=<none>"
    assert "says the branch `is already in HEAD`: the main checkout." in _where()


def test_a_clone_back_on_the_default_branch_is_still_located(tmp_path):
    """Why the rule reads the directory's commit: the locator's answer is not enough."""
    repo = tmp_path / "my repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "-c", "user.name=a", "-c", "user.email=a@example.com", "commit", "-q", "--allow-empty", "-m", "i")
    _git(repo, "branch", "feat/x")
    clone = tmp_path / "my repo-feat-x"
    _git(tmp_path, "clone", "-q", "-b", "main", str(repo), str(clone))
    _git(clone, "branch", "feat/x")
    locks = repo / "sysop/runtime/locks"
    locks.mkdir(parents=True)
    (locks / "FEAT-X.lock").write_text(
        f"task_id: FEAT-X\nbranch: feat/x\nmode: clone\nworkspace: {clone}\n", encoding="utf-8")
    line = _locate(repo, "feat/x")
    found = line.removeprefix("workspace=").rsplit(" shape=", 1)[0]     # as the rule reads it
    assert line.endswith(" shape=clone") and Path(found).samefile(clone), line
    _git(repo, "-c", "user.name=a", "-c", "user.email=a@example.com", "commit", "-q", "--allow-empty", "-m", "j")
    _git(repo, "branch", "-f", "feat/x")
    _git(clone, "fetch", "-q", "origin", "refs/heads/feat/x:refs/heads/feat/x")
    tip = _git(repo, "rev-parse", "refs/heads/feat/x").strip()

    def head() -> str:                      # the bare `HEAD` line; origin/HEAD is listed as well
        lines = [ln.split("\t") for ln in _git(repo, "ls-remote", found, "HEAD").splitlines()]
        assert "refs/remotes/origin/HEAD" in [ref for _, ref in lines], lines
        [sha] = [sha for sha, ref in lines if ref == "HEAD"]
        return sha
    assert head() != tip
    _git(clone, "checkout", "-q", "feat/x")
    assert head() == tip
    assert ('the line `git ls-remote "<directory>" HEAD` ends in a bare `HEAD` must carry the commit '
            '`git rev-parse "refs/heads/<branch>"` prints here.') in _where()


def test_a_merged_pr_is_not_taken_as_in_the_local_checkout(tmp_path):
    """`ALREADY MERGED: PR #` is read from the recorded head, so the checkout itself is asked,
    and after a fetch: against a tracking ref as old as the checkout the count is 0 too."""
    ident = ("-c", "user.name=a", "-c", "user.email=a@example.com", "commit", "-q", "--allow-empty", "-m")
    up = tmp_path / "up"
    up.mkdir()
    _git(up, "init", "-q", "-b", "main")
    _git(up, *ident, "i")
    _git(tmp_path, "clone", "-q", "-b", "main", str(up), "r")
    repo = tmp_path / "r"
    _git(up, *ident, "the squash")
    fetch, count = ('git fetch origin "refs/heads/<default branch>"',
                    'git rev-list --count HEAD..FETCH_HEAD')
    assert f"`{fetch}` must succeed, and then `{count}` must print `0`" in _where()

    def run(cmd):
        return _git(repo, *cmd.replace("<default branch>", "main").replace('"', "").split()[1:]).strip()
    # A refspec without the branch leaves the tracking ref behind, so the count reads FETCH_HEAD.
    _git(repo, "config", "remote.origin.fetch", "+refs/heads/other:refs/remotes/origin/other")
    run(fetch)
    assert _git(repo, "rev-list", "--count", "HEAD..refs/remotes/origin/main").strip() == "0"
    assert run(count) == "1"
    _git(repo, "merge", "-q", "--ff-only", "FETCH_HEAD")
    assert run(count) == "0"


def _item(path: Path, opener: str, closer: str) -> str:
    text = path.read_text(encoding="utf-8")
    assert text.count(opener) == 1, opener
    start = text.index(opener)
    return flat(text[start:text.index(closer, start)])


def _where() -> str:
    return _item(SIGNALS, "**Where a drive runs.**", "\nAsk signals one at a time")


OPENER = "**Put what a person still owes before the merge under a heading.**"
ITEMS = {
    "claim-task": (CLAIM, "6c. " + OPENER, "\n7. **Commit**"),
    "auto-build": (BUILD, "5‑unrun. " + OPENER, "\n5b. **Invoke"),
}
TAILS = {
    "claim-task": " A review batch has no body: quote each in your final message as `UNRUN CHECK: <the steps, "
                  "what a pass looks like, and whether it is due before or after the merge>`.",
    "auto-build": " Write it before item 5b commits.\\",
}


def _shared(name: str) -> str:
    item = _item(*ITEMS[name]).split(". ", 1)[1].strip()
    assert item.endswith(TAILS[name]), item[-220:]
    return item.removesuffix(TAILS[name])


def test_the_two_executors_say_the_same_thing():
    assert _shared("claim-task") == _shared("auto-build")


def test_an_executor_puts_what_is_owed_under_the_heading():
    item = _shared("claim-task")
    assert "a manual check or a step that the task, its plan or its test decision requires before the merge" in item
    assert "that is not done, or whose last run did not pass on the final code" in item
    assert "Write it in the same copy of the body as `## Test decision`" in item
    assert f"a section of its own headed exactly `{HEADING}`" in item
    assert "and before any `## Smoke result` and `## Plan`" in item
    assert "goes under `## After merge`, with none of that list's phrases in its headings" in item
    assert "Do not set `manual_smoke:`" in item


def test_an_executor_leaves_out_what_nobody_owes():
    """Each heading is a question at the close and parks an unattended one."""
    out = _shared("claim-task").split("**Nor do these:** ")[1].split(". ")[0]
    for kind in ("declines or says is not a merge gate", "a person has waived", "CI runs", "`## User ops`",
                 "that can wait until after the merge", "`TIMEOUT:`", "`KILLED:`", "a UI-verify note on its own"):
        assert kind in out, (kind, out)
    assert "A browser check the task itself requires does need the section" in _shared("claim-task")


def test_a_batchs_check_reaches_the_pending_doc():
    """A review batch has no body, so the item, Steps 8 and 8c, and the doc's rule carry its check."""
    report = _item(CLAIM, "**Then print any `IGNORED-REF:` lines", "\n\n")
    assert "Print any `UNRUN CHECK:` line (item 6c) there too" in report
    assert "`/document-work` must put it in the pending doc: nothing else carries it to the close." in report
    assert "any `UNRUN CHECK:`, `IGNORED-REF:` or `PRE-EXISTING:` line it quoted" in _item(CLAIM, "- **`EXECUTED`**: re-run Step 8's", "\n- ")
    rule = _item(DOCWORK, "**A condition that must be met before the merge never goes in `hold:`**", "\n\n")
    assert "that is not done or whose last run did not pass on the final code, is such a condition" in rule
    assert "never leave it as prose" in rule
    assert "leave it there, because one written in both is asked twice" in rule
    assert "each `UNRUN CHECK:` line due before the merge that an executor's final message quoted; one due after it is a `hold:`" in rule
    assert "a UI-verify note on its own are not such conditions" in rule


def test_a_drive_runs_where_the_branchs_code_is():
    rule = _where()
    order = ["An `ALREADY MERGED:` line", "A `BRANCH:` line: that branch's workspace.",
             "Any other `NOT MERGING:` line, or, with no `BRANCH:` line, a `READ: workspace of` line or a `KEY:` line "
             "whose doc is outside the main checkout: nowhere. Do not offer the drive.",
             "None of these lines: the main checkout."]
    assert "first match wins" in rule
    assert "When the person picks the drive, check that place first,**" in rule
    assert "A `shape=worktree` one is on the branch. Any other can be a clone" in rule
    at = [rule.index(s) for s in order]
    assert at == sorted(at), at
    assert 'python3 sysop/scripts/workspace_locate.py "<branch>"' in rule
    assert "everything between `workspace=` and ` shape=`" in rule
    assert "Drive a branch's procedure in its workspace, never in the main checkout" in rule
    assert ("**When a check fails or cannot run, there is no directory, or the procedure needs what that place lacks or a tool "
            "that cannot reach it, do not start the drive:** say why, and ask the signal again without this option") in rule


def test_a_drive_leaves_the_workspace_as_it_was():
    rule = _where()
    assert "A drive there commits nothing, and you copy nothing in. When it ends, passed or not," in rule
    assert "delete the files it created and undo the tracked edits it made, and nothing else" in rule


def test_the_person_is_told_the_branch_is_not_merged():
    option = _item(SIGNALS, '- **"I\'ll drive the smoke"**', '\n- **"Already ran it manually')
    assert "Offer it only where *Where a drive runs* below names a place" in option
    assert "say in this option's description that the branch is not merged and the drive runs there" in option
    prepare = _item(RESUME, "   - **Step 3c:** record each signal as its own question", "\n\n")
    assert "and the options step 2 offers it." in prepare
    assert ('For a drive in a branch\'s workspace, add `Option note: "I\'ll drive the smoke" runs in the '
            "branch's own workspace; the branch is not merged.`") in prepare


def test_a_resume_asks_again_live_when_a_drive_cannot_start():
    text = flat(RESUME.read_text(encoding="utf-8"))
    assert "its ask again when the drive cannot start," in text
    assert "Do not ask its step 2 again, except for a drive that cannot start:" in text
