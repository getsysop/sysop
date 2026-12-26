"""Phase 534: what `/review-close` does after Step 2b blocks a target.

Step 2b step 4 used to list the violations and stop "until violations are fixed or explicitly
waived", and nothing said how. A consumer fixed in-branch six times and improvised each step.
Reproduced before the build, on a scratch consumer: a commit on a reviewed branch made
`review_pins.py check` print `FOREIGN:` for the branch tip (the agents baseline holds it),
`close_arms.py tip` print `MOVED:` (the `4a-moved` arm), and Step 3b's collect exit 6
(`PENDING-DOC STALE`). The `2b-fix` arm's sequence clears all three: the first fleet's checks
before the fix, `feature_branch.py fix-commit`, `close_arms.py reviewed --own-commit`,
`pending_doc_hold.py restamp --write`, then a fresh baseline before the re-check's spawn.

The behaviour tests drive the shipped scripts as subprocesses against scratch repositories.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "core" / "companion" / "scripts"
CLOSE_DIR = REPO / "core" / "skills" / "review-close"
CORE = CLOSE_DIR / "SKILL.md"
ARM = CLOSE_DIR / "steps" / "2b-fix.md"

sys.path.insert(0, str(SCRIPTS))
import close_arms  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skill_runner_text import text_of  # noqa: E402

ENV = {k: v for k, v in os.environ.items()
       if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}
ENV.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")


def git(cwd: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=ENV)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()


def script(cwd: Path, name: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPTS / name), *args], cwd=cwd,
                          capture_output=True, text=True, env=ENV)


def doc_text(branch: str, tip: str, extra: str = "") -> str:
    return (f"---\nbranch: {branch}\nbranch_tip: {tip}\n{extra}summary: adds f.py\n"
            "roadmap_ids: [T-1]\n---\nbody\n")


@pytest.fixture
def consumer(tmp_path: Path):
    """A main checkout, a linked worktree on `feat` one commit past `main`, and its doc."""
    main = tmp_path / "r"
    main.mkdir()
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"],
                 ["config", "user.name", "t"]):
        git(main, *args)
    (main / ".gitignore").write_text("sysop/runtime/\n", encoding="utf-8")
    git(main, "add", "-A")
    git(main, "commit", "-qm", "base")
    wt = tmp_path / "wt-feat"
    git(main, "worktree", "add", "-q", "-b", "feat", str(wt))
    (wt / "f.py").write_text("x = 1\n", encoding="utf-8")
    git(wt, "add", "f.py")
    git(wt, "commit", "-qm", "feat")
    reviewed = git(wt, "rev-parse", "HEAD")
    pd = wt / "sysop" / "runtime" / "pending-docs"
    pd.mkdir(parents=True)
    (pd / "feat.md").write_text(doc_text("feat", reviewed), encoding="utf-8")
    return main, wt, reviewed


def begin(main: Path) -> str:
    p = script(main, "close_arms.py", "begin", "", f"scripts={close_arms.SCRIPTS_DIGEST}",
               *sorted(close_arms.ARMS))
    assert p.returncode == 0, p.stderr
    return re.search(r"^CLOSE: (\S+)$", p.stdout, re.M).group(1)


def fix(wt: Path, main: Path, reviewed: str, *paths: str) -> subprocess.CompletedProcess:
    return script(main, "feature_branch.py", "fix-commit", str(wt), "feat", reviewed, *paths)


# --- the reproduced sequence, end to end -------------------------------------------------


def test_the_arms_sequence_clears_all_three_trips(consumer):
    main, wt, reviewed = consumer
    cid = begin(main)
    assert script(main, "close_arms.py", "reviewed", cid, "feat").returncode == 0
    assert script(main, "review_pins.py", "baseline").returncode == 0
    # The first fleet's checks run BEFORE the fix: the agents baseline holds the branch tip.
    assert script(main, "review_pins.py", "check").returncode == 0

    (wt / "f.py").write_text("x = 2\n", encoding="utf-8")
    p = fix(wt, main, reviewed, "f.py")
    assert p.returncode == 0, p.stdout + p.stderr
    new = re.search(r"^COMMITTED: feat ([0-9a-f]{40})$", p.stdout, re.M).group(1)
    assert git(wt, "rev-parse", "HEAD^") == reviewed

    # Against the old baseline the fix reads as another session's work.
    stale = script(main, "review_pins.py", "check")
    assert stale.returncode == 1 and "FOREIGN:" in stale.stdout, stale.stdout

    r = script(main, "close_arms.py", "reviewed", cid, "feat", "--own-commit")
    assert r.returncode == 0 and f"REVIEWED: feat {new}" in r.stdout, r.stdout

    ask = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed)
    assert ask.returncode == 0, ask.stdout + ask.stderr
    assert "SUMMARY: adds f.py" in ask.stdout and "ASK:" in ask.stdout
    assert f"branch_tip: {reviewed}" in (wt / "sysop/runtime/pending-docs/feat.md").read_text()
    w = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed, "--write")
    assert w.returncode == 0 and "RESTAMPED:" in w.stdout, w.stdout + w.stderr

    # The re-check's baseline, taken after the fix and before its spawn, is clean.
    assert script(main, "review_pins.py", "baseline").returncode == 0
    clean = script(main, "review_pins.py", "check")
    assert clean.returncode == 0, clean.stdout
    tip = script(main, "close_arms.py", "tip", cid, "feat")
    assert tip.returncode == 0 and f"TIP: feat {new}" in tip.stdout, tip.stdout
    col = script(main, "pending_doc_collect.py", "collect", str(wt), "feat")
    assert col.returncode == 0, col.stdout + col.stderr
    assert "PENDING-DOC STALE" not in col.stdout


def test_without_the_restamp_the_collect_still_refuses(consumer):
    """The control: the fix alone leaves the doc stale, which is what the arm's item 3 fixes."""
    main, wt, reviewed = consumer
    (wt / "f.py").write_text("x = 2\n", encoding="utf-8")
    assert fix(wt, main, reviewed, "f.py").returncode == 0
    col = script(main, "pending_doc_collect.py", "collect", str(wt), "feat")
    assert col.returncode == 6 and "PENDING-DOC STALE" in col.stdout, col.stdout


# --- restamp ------------------------------------------------------------------------------


def _fixed(consumer) -> tuple[Path, Path, str, str]:
    main, wt, reviewed = consumer
    (wt / "f.py").write_text("x = 2\n", encoding="utf-8")
    assert fix(wt, main, reviewed, "f.py").returncode == 0
    return main, wt, reviewed, git(wt, "rev-parse", "HEAD")


def test_restamp_without_write_writes_nothing(consumer):
    main, wt, reviewed, _ = _fixed(consumer)
    doc = wt / "sysop/runtime/pending-docs/feat.md"
    before = doc.read_bytes()
    p = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed)
    assert p.returncode == 0
    assert re.search(r"^DOC: .*feat\.md$", p.stdout, re.M), p.stdout
    assert doc.read_bytes() == before


def test_restamp_write_keeps_every_other_key_and_records_the_old_tip(consumer):
    import yaml
    main, wt, reviewed, new = _fixed(consumer)
    doc = wt / "sysop/runtime/pending-docs/feat.md"
    p = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed, "--write")
    assert p.returncode == 0, p.stdout + p.stderr
    fm = yaml.safe_load(doc.read_text().split("---")[1])
    assert fm["branch_tip"] == new
    assert fm["branch_tip_was"] == [reviewed]
    assert fm["summary"] == "adds f.py" and fm["roadmap_ids"] == ["T-1"]
    assert doc.read_text().endswith("---\nbody\n")


def test_a_second_restamp_appends_to_branch_tip_was(consumer):
    import yaml
    main, wt, reviewed = consumer
    older = git(main, "rev-parse", "main")
    doc = wt / "sysop/runtime/pending-docs/feat.md"
    doc.write_text(doc_text("feat", reviewed, f"branch_tip_was: ['{older}']\n"), encoding="utf-8")
    (wt / "f.py").write_text("x = 2\n", encoding="utf-8")
    assert fix(wt, main, reviewed, "f.py").returncode == 0
    assert script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed,
                  "--write").returncode == 0
    assert yaml.safe_load(doc.read_text().split("---")[1])["branch_tip_was"] == [older, reviewed]


def test_restamp_also_moves_the_main_checkouts_copy(consumer):
    main, wt, reviewed, new = _fixed(consumer)
    pd = main / "sysop" / "runtime" / "pending-docs"
    pd.mkdir(parents=True)
    (pd / "feat-main.md").write_text(doc_text("feat", reviewed), encoding="utf-8")
    p = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed, "--write")
    assert p.returncode == 0 and p.stdout.count("RESTAMPED:") == 2, p.stdout
    assert f"branch_tip: '{new}'" in (pd / "feat-main.md").read_text()


def test_restamp_refuses_a_branch_more_than_one_commit_past(consumer):
    main, wt, reviewed, _ = _fixed(consumer)
    (wt / "g.py").write_text("y = 1\n", encoding="utf-8")
    git(wt, "add", "g.py")
    git(wt, "commit", "-qm", "another")
    doc = wt / "sysop/runtime/pending-docs/feat.md"
    before = doc.read_bytes()
    p = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed, "--write")
    assert p.returncode == 5 and "REFUSED:" in p.stdout, p.stdout
    assert doc.read_bytes() == before


def test_restamp_refuses_a_doc_that_was_stale_before_the_fix(consumer):
    """A doc behind the reviewed commit was stale already: a re-stamp would hide that."""
    main, wt, reviewed, _ = _fixed(consumer)
    doc = wt / "sysop/runtime/pending-docs/feat.md"
    doc.write_text(doc_text("feat", git(main, "rev-parse", "main")), encoding="utf-8")
    before = doc.read_bytes()
    p = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed, "--write")
    assert p.returncode == 5 and "before the fix" in p.stdout, p.stdout
    assert doc.read_bytes() == before


@pytest.mark.parametrize("tip", ["1234567", "feat"])
def test_restamp_leaves_a_tip_that_is_not_a_commit_name_as_collect_does(consumer, tip):
    """A YAML number or a branch name: Step 3b's collect reports either as STALENESS UNKNOWN
    and goes on, so the re-stamp leaves it too rather than holding the branch out or calling
    a branch name CURRENT."""
    main, wt, reviewed, _ = _fixed(consumer)
    doc = wt / "sysop/runtime/pending-docs/feat.md"
    doc.write_text(doc_text("feat", tip), encoding="utf-8")
    before = doc.read_bytes()
    p = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed, "--write")
    assert p.returncode == 0 and p.stdout.startswith("UNKNOWN TIP:"), p.stdout
    assert "CURRENT:" not in p.stdout and doc.read_bytes() == before


def test_restamp_passes_another_branchs_unreadable_doc(consumer):
    """Collect passes a doc it cannot parse; the re-stamp must not hold this branch out for it."""
    main, wt, reviewed, _ = _fixed(consumer)
    (main / "sysop/runtime/pending-docs").mkdir(parents=True, exist_ok=True)
    (main / "sysop/runtime/pending-docs/other.md").write_text(
        "---\nbranch: [unclosed\n---\nbody\n", encoding="utf-8")
    p = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed, "--write")
    assert p.returncode == 0 and "UNREADABLE:" in p.stdout and "RESTAMPED:" in p.stdout, p.stdout


def test_restamp_writes_all_of_a_branchs_docs_or_none(consumer):
    """A sibling doc the rewrite would refuse is found first: no ASK, and nothing written."""
    main, wt, reviewed, _ = _fixed(consumer)
    doc = wt / "sysop/runtime/pending-docs/feat.md"
    sib = main / "sysop/runtime/pending-docs/feat--2.md"
    sib.parent.mkdir(parents=True, exist_ok=True)
    sib.write_bytes(doc_text("feat", reviewed).replace("\n", "\r\n", 1).encode())
    before, sib_before = doc.read_bytes(), sib.read_bytes()
    ask = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed)
    assert ask.returncode == 5 and "ASK:" not in ask.stdout, ask.stdout
    w = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed, "--write")
    assert w.returncode == 5 and "RESTAMPED:" not in w.stdout, w.stdout
    assert doc.read_bytes() == before and sib.read_bytes() == sib_before


def test_restamp_reports_no_doc_and_refuses_a_short_commit(consumer):
    main, wt, reviewed, _ = _fixed(consumer)
    (wt / "sysop/runtime/pending-docs/feat.md").unlink()
    p = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed)
    assert p.returncode == 0 and p.stdout.startswith("NO DOC:"), p.stdout
    short = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed[:12])
    assert short.returncode == 3, short.stdout


# --- fix-commit ---------------------------------------------------------------------------


def test_fix_commit_refuses_a_tasks_path(consumer):
    """A fix that stages a `tasks/` path can fail the project's tasks hook on a stale index."""
    main, wt, reviewed = consumer
    (wt / "tasks").mkdir()
    (wt / "tasks" / "index.yml").write_text("tasks: []\n", encoding="utf-8")
    p = fix(wt, main, reviewed, "tasks/index.yml")
    assert p.returncode == 5 and "tasks/" in p.stdout, p.stdout
    assert git(wt, "rev-parse", "HEAD") == reviewed


@pytest.mark.parametrize("case,why", [
    ("stray", "has other changes"), ("staged", "has staged changes"),
    ("nothing", "none of the named paths changed"), ("outside", "is not a path inside the workspace"),
    ("moved", "is not at the reviewed commit"), ("detached", "a detached HEAD checked out"),
])
def test_fix_commit_refuses_what_it_cannot_take_in(consumer, case, why):
    """Each case names its own refusal: an earlier one firing first is not this one working."""
    main, wt, reviewed = consumer
    (wt / "f.py").write_text("x = 2\n", encoding="utf-8")
    paths = ["f.py"]
    if case == "stray":
        (wt / ".gitignore").write_text("other\n", encoding="utf-8")
    elif case == "staged":
        git(wt, "add", "f.py")
    elif case == "nothing":
        git(wt, "checkout", "--", "f.py")
    elif case == "outside":
        paths = ["../escape.py"]
    elif case == "moved":
        (wt / "g.py").write_text("y = 1\n", encoding="utf-8")
        git(wt, "add", "g.py")
        git(wt, "commit", "-qm", "someone else")
    elif case == "detached":
        git(wt, "checkout", "-q", "--detach")
    before = git(wt, "rev-parse", "HEAD")
    p = fix(wt, main, reviewed, *paths)
    assert p.returncode == 5 and p.stdout.startswith("REFUSED:"), (case, p.stdout, p.stderr)
    assert why in p.stdout, (case, p.stdout)
    assert git(wt, "rev-parse", "HEAD") == before


def test_fix_commit_refuses_a_clone(consumer, tmp_path):
    main, wt, reviewed = consumer
    clone = tmp_path / "elsewhere"
    git(tmp_path, "clone", "-q", "-b", "feat", str(main), str(clone))
    for args in (["config", "user.email", "t@t"], ["config", "user.name", "t"]):
        git(clone, *args)
    (clone / "f.py").write_text("x = 2\n", encoding="utf-8")
    p = script(main, "feature_branch.py", "fix-commit", str(clone), "feat", reviewed, "f.py")
    assert p.returncode == 5 and "(a clone)" in p.stdout, p.stdout


def test_fix_commit_leaves_an_unnamed_untracked_file_and_commits(consumer):
    """Step 1b and 3b allow an untracked file; the fix commits only what it names."""
    main, wt, reviewed = consumer
    (wt / "f.py").write_text("x = 2\n", encoding="utf-8")
    (wt / "NOTES.txt").write_text("scratch\n", encoding="utf-8")
    p = fix(wt, main, reviewed, "f.py")
    assert p.returncode == 0 and p.stdout.startswith("COMMITTED:"), p.stdout
    assert git(wt, "show", "--name-only", "--format=", "HEAD") == "f.py"
    assert (wt / "NOTES.txt").exists()


def test_fix_commit_refuses_a_named_path_that_did_not_change(consumer):
    """An ignored or unchanged path beside a changed one: refused, never a failed `git add`."""
    main, wt, reviewed = consumer
    (wt / "f.py").write_text("x = 2\n", encoding="utf-8")
    (wt / "sysop/runtime/x.txt").write_text("ignored\n", encoding="utf-8")
    p = fix(wt, main, reviewed, "f.py", "sysop/runtime/x.txt")
    assert p.returncode == 5 and "did not change, or is ignored" in p.stdout, p.stdout
    assert git(wt, "diff", "--cached", "--name-only") == ""


def test_fix_commit_names_both_sides_of_a_rename(consumer):
    """`-z` gives a rename's source as its own field; it is a path, not a status line."""
    main, wt, reviewed = consumer
    (wt / "f.py").rename(wt / "g.py")
    git(wt, "add", "-N", "g.py")
    p = fix(wt, main, reviewed, "g.py")
    assert p.returncode == 5 and "other changes: f.py" in p.stdout, p.stdout
    p = fix(wt, main, reviewed, "g.py", "f.py")
    assert p.returncode == 0 and p.stdout.startswith("COMMITTED:"), p.stdout


def test_a_failed_commit_leaves_nothing_staged(consumer, tmp_path):
    """A hook that rejects the commit: exit 4, and the index is as it was, so a retry can run."""
    main, wt, reviewed = consumer
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "pre-commit").write_text("#!/bin/sh\necho lint failed >&2\nexit 1\n")
    (hooks / "pre-commit").chmod(0o755)
    git(wt, "config", "core.hooksPath", str(hooks))
    (wt / "f.py").write_text("x = 2\n", encoding="utf-8")
    p = fix(wt, main, reviewed, "f.py")
    assert p.returncode == 4 and "lint failed" in p.stdout, p.stdout
    assert git(wt, "diff", "--cached", "--name-only") == ""
    git(wt, "config", "--unset", "core.hooksPath")
    again = fix(wt, main, reviewed, "f.py")
    assert again.returncode == 0 and again.stdout.startswith("COMMITTED:"), again.stdout


def test_fix_commit_works_for_the_unpushed_main_group(consumer):
    """The group's workspace is the main checkout and its branch the default branch."""
    main, _, _ = consumer
    head = git(main, "rev-parse", "HEAD")
    (main / "m.py").write_text("m = 1\n", encoding="utf-8")
    p = script(main, "feature_branch.py", "fix-commit", str(main), "main", head, "m.py")
    assert p.returncode == 0 and p.stdout.startswith("COMMITTED: main "), p.stdout
    assert git(main, "rev-parse", "HEAD^") == head


# --- the trigger --------------------------------------------------------------------------


def test_exited_makes_the_arm_due(consumer):
    main, _, _ = consumer
    cid = begin(main)
    p = script(main, "close_arms.py", "exited", cid, "2b-fix", "1")
    assert p.returncode == 0 and p.stdout.strip() == "ARM: 2b-fix", p.stdout
    chk = script(main, "close_arms.py", "check", cid)
    assert "ARM NOT LOADED: 2b-fix" in chk.stdout, chk.stdout


# --- the text -----------------------------------------------------------------------------


from _prose_guard_helpers import flat_stripped as _flat  # noqa: E402


def test_step_2b_no_longer_stops_with_no_way_on():
    core = _flat(text_of(CORE))
    assert "do not proceed to Step 3 until violations are fixed or explicitly waived" not in core
    assert ("then list every violation with its file:line citation and go on through item 5 and "
            "the HARD RULE below: the `2b-fix` stub after it settles each such target, and "
            "nothing goes on to Step 2c before it does.") in core


def test_the_stub_sits_after_the_hard_rules_checks_and_before_step_2c():
    """The fix must come after the first fleet's `check`: before it, the fix reads as FOREIGN.

    The core alone, on purpose: the splice replaces the marker this checks."""
    core = CORE.read_text(encoding="utf-8")
    check = core.index("python3 sysop/scripts/review_pins.py check\n")
    leak = core.index("<!-- sysop:arm=2b-leak -->")
    stub = core.index('close_arms.py exited "<close-id>" 2b-fix 1')
    marker = core.index("<!-- sysop:arm=2b-fix -->")
    step2c = core.index("### 2c. Unpushed Main Commits")
    assert check < leak < stub < marker < step2c


def test_the_arms_commands_run_in_order():
    arm = ARM.read_text(encoding="utf-8")
    order = [arm.index(s) for s in (
        "feature_branch.py fix-commit",
        'close_arms.py reviewed "<close-id>" "<branch>" --own-commit',
        'pending_doc_hold.py restamp "<workspace>" "<branch>" "<reviewed commit>"',
        "from step 0 through step 4, then the HARD RULE's checks: step 1's diff, step 2's baseline",
    )]
    assert order == sorted(order), order


def test_the_arm_offers_fix_only_where_a_fix_can_clear_it():
    arm = _flat(ARM.read_text(encoding="utf-8"))
    for clause in (
        "every `VERDICT: BLOCKED` or void verdict the target got is a `VERDICT: BLOCKED` a reviewer "
        "returned: none is void (a verdict step 4's re-run replaced does not count), and none is the security gate's own `VERDICT: BLOCKED` for a gate "
        "that could not be computed",
        "A branch Step 2a rejected stays rejected",
        "Under `--headless`, ask nothing: each target is `Stop the close`.",
        "a branch whose workspace is a linked worktree of this repository",
        "do not hold `--dry-run`",
        "put back each file you edited for the fix, then ask item 1's question again",
        "and not that step's `exited` command",
        "this arm has not already made a fix commit for this target in this close",
        "`Hold it out of this close`: for a branch only.",
        "A result that says the person may be away is `Stop the close`.",
        "A fix that needs a file under `tasks/`, a migration, a production write, or auth or "
        "payment logic is not made here",
        "Run no `gate_verdict.py record` for this target",
        "For each test the fix commit adds, say whether it would fail with the fix reverted, and "
        "BLOCK a test that would not.",
        "item 1 asks again, and `Fix` is not offered.",
    ):
        assert clause in arm, clause


def test_step_8_reports_each_settled_target():
    core = text_of(CORE)
    assert re.search(r"^2b BLOCKED: +<each target the `2b-fix` arm settled", core, re.M)
