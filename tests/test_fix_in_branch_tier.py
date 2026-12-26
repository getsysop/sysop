"""Drift guards for the fix-by-default rule (Phase 323, `Q-591`; replaces Phase 276's tier).

The rule is stated in three prompt bodies, recorded by one task-body heading, and
checked at one gate. Every one of those places can be edited independently.

**What changed, and why these guards changed with it.** Phase 276 shipped a three-tier
fallthrough (fix in-branch under a narrow bound, extend an open task, file), and Phase
278 added a filing bar that sent anything unable to name what it blocked to a
`tasks/notes.md` ledger. Phase 322's re-measurement found the open queue growing anyway,
at close to three findings per close, and Wade decided the opposite of the pre-written
tightening: **fix by default, close-time review as the safety net, three outcomes (fix,
task, drop), the notes ledger retired, and net open work per close as the measure.**
The never-list is exactly migrations, production writes, and auth or payment logic --
Wade's choice, over keeping prompt bodies, declared security files and the gate-weakening
backstop. So the guards below pin the new rule in both directions: the default is to
fix, and the parking paths the old rule prescribed must not come back.

Two deliberate negative guards survive from Phase 276:

* `test_validator_gains_no_also_fixed_invariant` pins a *decision not to build*.
  `tasks/schema.md` argues against a warn-only validator invariant for both of the
  reasons that apply to `## Also fixed` at once.
* `test_also_fixed_arm_is_not_silenced_by_the_doc_only_skip` pins the one thing the
  arm gets wrong if it is written carelessly: Step 2d's doc-only skip would otherwise
  silence it on precisely the branches most likely to carry an in-branch doc fix.
"""
from __future__ import annotations

import re
import subprocess
import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _prose_guard_helpers import carries, locate  # noqa: E402

import pytest

from _reversal import assert_no_reversal, slice_between
from skill_runner_text import fold_steps, text_of

REPO_ROOT = Path(__file__).resolve().parent.parent

CLAIM = REPO_ROOT / "core" / "skills" / "claim-task" / "SKILL.md"
BUILD = REPO_ROOT / "core" / "skills" / "auto-build" / "SKILL.md"
DOCWORK = REPO_ROOT / "core" / "skills" / "document-work" / "SKILL.md"
CLOSE = REPO_ROOT / "core" / "skills" / "review-close" / "SKILL.md"
JUDGE = REPO_ROOT / "core" / "skills" / "auto-judge" / "SKILL.md"
FIX = REPO_ROOT / "core" / "skills" / "auto-fix" / "SKILL.md"
SCHEMA = REPO_ROOT / "core" / "companion" / "tasks" / "schema.md"
VALIDATOR = REPO_ROOT / "core" / "companion" / "scripts" / "validate_tasks.py"
BASELINE = REPO_ROOT / "tools" / "FIX_IN_BRANCH_BASELINE.md"
CLAUDE_MD = REPO_ROOT / "CLAUDE.md"

# The three sites an executor actually reads. document-work is here because it is
# also invoked directly, outside either executor, and it is the site that *decides*
# to file -- Step 3b only verifies that an already-named follow-up exists.
RULE_SITES = [
    pytest.param(CLAIM, id="claim-task"),
    pytest.param(BUILD, id="auto-build"),
    pytest.param(DOCWORK, id="document-work"),
]


def read(p: Path) -> str:
    return text_of(p)

def live_prose(text: str, start: str, end: str, name: str) -> str:
    """A slice with fenced blocks and blockquotes REMOVED.

    Phase 280's round walked twelve mutations through `needle in slice` checks, and
    the two cheapest did not touch the live text at all: gut the rules, then park
    every pinned needle in a `> **Superseded drafting note**` blockquote, or inside a
    ```text fence labelled "a rule this step does NOT follow". Both are legal Markdown
    that a reader plainly does not execute, and both left every pin green.

    So a needle only counts where an executing reader would actually meet it.
    """
    block = re.sub(r"<!--.*?-->", "", slice_between(text, start, end, name), flags=re.S)
    out, fenced = [], False
    for ln in block.split("\n"):
        s = ln.strip()
        if s.startswith("```") or s.startswith("~~~"):
            fenced = not fenced
            continue
        if fenced or s.startswith(">"):
            continue
        out.append(ln)
    return "\n".join(out)


def require_maintainer_side(p: Path) -> str:
    """Read a mirror-excluded file, or skip.

    `CLAUDE.md`, `tools/FIX_IN_BRANCH_BASELINE.md` and `tools/baselines/` are all
    stripped from the public snapshot (`tools/` never ships). On that tree these
    files are absent through no fault of anyone who can see it, and the snapshot
    runs the same required `pytest` check -- so a hard read here reddens a repo
    nobody can fix from. Per tests/test_mirror_skip_discipline.py's rule, skip.
    """
    if not p.is_file():
        pytest.skip(f"{p.name} is mirror-excluded and absent on this tree")
    return p.read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# The rule itself -- fix by default (Phase 323)
# --------------------------------------------------------------------------

# Each site's rule block: (path, start anchor, end anchor). Sliced rather than read
# whole, because every assertion below is about THIS rule and a file-wide read is
# satisfied by an unrelated mention elsewhere in the same file.
RULE_BLOCKS = {
    "claim-task": (
        CLAIM,
        "2b. **When the work surfaces something adjacent, fix it here",
        "\n3. **Persist the `## Test decision`**",
    ),
    "auto-build": (
        BUILD,
        "3‑tier. **When the work surfaces something adjacent, fix it here",
        "\n3‑record. **Persist the `## Test decision`**",
    ),
    "document-work": (
        DOCWORK,
        "**Before filing one, fix it if you can",
        "\nA fix or a drop puts no",
    ),
}


def rule_block(name: str) -> str:
    """The rule as an executing reader meets it: fences and blockquotes removed.

    `live_prose` rather than a bare slice, so a needle parked in a blockquote or a
    fence labelled "a rule this step does NOT follow" does not count. The one fence the
    claim-task block legitimately carries is the `questions.md` shape, which is read
    separately by `questions_shape()`.
    """
    path, start, end = RULE_BLOCKS[name]
    return live_prose(read(path), start, end, f"{name} rule block")


def raw_rule_block(name: str) -> str:
    path, start, end = RULE_BLOCKS[name]
    return slice_between(read(path), start, end, f"{name} rule block")


@pytest.mark.parametrize("name", sorted(RULE_BLOCKS))
def test_fixing_is_the_stated_default(name: str) -> None:
    """The reversal Phase 323 made, pinned where each executor reads it."""
    block = rule_block(name)
    assert "that is the default" in block or "filing is not the default" in block, (
        f"{name}: the rule no longer states that fixing is the default. Without it the "
        "three outcomes read as a menu, and a menu drifts back to filing."
    )
    assert "nothing is parked" in block, (
        f"{name}: the rule lost 'nothing is parked'. Parking is the failure the "
        "re-measurement measured: findings moved between piles and the open work grew."
    )


@pytest.mark.parametrize("name", sorted(RULE_BLOCKS))
def test_the_three_outcomes_are_present_and_ordered(name: str) -> None:
    """Fix, then task, then drop -- by position AND by the visible numeral."""
    block = rule_block(name)
    fix_at = block.find("**Fix it in this branch**")
    task_at = block.find("**File a task**")
    drop_at = block.find("**Drop it**")
    assert -1 not in (fix_at, task_at, drop_at), (
        f"{name} is missing one of the three outcomes (fix={fix_at}, task={task_at}, drop={drop_at})."
    )
    assert fix_at < task_at < drop_at, f"{name}: the outcomes are out of order"
    # An executor reads the numeral, not the byte offset. Three literal `1.`s state
    # three first choices -- the Phase 276 decision on the markdown auto-numbering idiom,
    # kept because these files are read as raw text.
    markers = [block[block.rfind("\n", 0, at) + 1:at].strip() for at in (fix_at, task_at, drop_at)]
    assert [m.replace(")", ".") for m in markers] == ["1.", "2.", "3."], f"{name}: the outcomes are numbered {markers!r}"


@pytest.mark.parametrize("name", sorted(RULE_BLOCKS))
def test_the_never_list_is_exactly_the_decided_three(name: str) -> None:
    """Migrations, production writes, auth or payment logic -- no more, no fewer.

    Both directions are the decision. Losing a category puts a migration in a branch
    under review that cannot make it safe. Re-adding one of the categories Wade chose
    to drop (prompt bodies, declared security files, the gate-weakening backstop)
    rebuilds the narrow bound the re-measurement retired, one clause at a time.
    Bounded by the sentence, so an exception appended inside it is read.
    """
    m = re.search(r"\*\*Never, at any size:\*\*(.*?production[^.]*\.)", _WS_NORM.sub(" ", rule_block(name)))
    assert m, f"{name}: the never-list or its 'at any size' qualifier is gone"
    clause = m.group(1).lower()
    for cat in ("migration", "production", "auth", "payment"):
        assert cat in clause, f"{name}: the never-list lost {cat!r}"
    for dropped in ("prompt", "security-critical", "gate", "money-path", "eval"):
        assert dropped not in clause, (
            f"{name}: the never-list gained {dropped!r}. Wade decided on 2026-09-23 that "
            "the list is exactly migrations, production writes, and auth or payment logic."
        )
    for escape in ("unless the", "though a one-line", "except when", "use judgment", "is fine"):
        assert escape not in clause, f"{name}: the never-list carries an escape clause ({escape!r})"


_WS_NORM = re.compile(r"\s+")


# The four reasons a finding cannot be fixed now. Each is a different kind of block, and
# losing one either forces a fix nobody can make safely here or, if one is widened,
# reopens filing as the easy path.
CANNOT_REASONS = {
    "design decision": "it needs a design decision or a human action",
    "too large": "it is too large to review in this branch",
    "never-list": "it is on the never-list",
}


@pytest.mark.parametrize("name", sorted(RULE_BLOCKS))
@pytest.mark.parametrize("label,needle", sorted(CANNOT_REASONS.items()))
def test_a_task_is_only_for_what_cannot_be_fixed_now(name: str, label: str, needle: str) -> None:
    block = rule_block(name)
    assert "**File a task** only when it cannot be fixed now" in block, (
        f"{name}: filing is no longer conditional on the finding being unfixable now."
    )
    assert needle in block, f"{name}: the 'cannot be fixed now' list lost {label!r} ({needle!r})"
    # The list as one sentence, so a fifth reason ("or it is inconvenient") cannot join it
    # with every pinned reason still present.
    assert carries(block, "only when it cannot be fixed now: it needs a design decision or a human "
                          "action, it is too large to review in this branch, or it is on the never-list."), (
        f"{name}: the 'cannot be fixed now' list is no longer exactly the decided reasons"
    )


@pytest.mark.parametrize("name", sorted(RULE_BLOCKS))
def test_a_task_extends_before_it_adds(name: str) -> None:
    """Phase 276's tier 2 survives as a rule inside the task outcome."""
    assert carries(rule_block(name), "Add it to an existing open task in that module before opening a new entry."), (
        f"{name}: the task outcome no longer extends an existing open task first, so "
        "one module's findings become several entries against the same code."
    )


@pytest.mark.parametrize("name", sorted(RULE_BLOCKS))
def test_a_drop_is_only_for_what_is_not_wrong(name: str) -> None:
    block = rule_block(name)
    # The whole sentence, period included: a criterion appended inside it ("..., or it
    # would take long to fix.") widens the drop into a discard path and keeps every
    # shorter needle green.
    assert carries(block, "**Drop it** when nothing is wrong: nothing is broken today, it is a "
                          "preference or a hypothetical, or it is already handled."), (
        f"{name}: the drop criteria are no longer exactly the four decided ones."
    )
    assert "**Drop it** when nothing is wrong" in block, (
        f"{name}: the drop outcome is no longer limited to findings that are not wrong. "
        "A drop licensed by anything wider discards real defects silently."
    )
    assert "not in a ledger" in block, (
        f"{name}: the drop outcome no longer routes a real future condition to the site. "
        "Without it a future condition has nowhere to go but a ledger again."
    )


# How each site handles a finding an answer would unblock. Three sites, three shapes,
# because the three are run by agents with different access to a human.
ASK_ROUTING = {
    "claim-task": ("`<ARTIFACT_DIR>/questions.md`", "this run has nobody to ask. File the task in the worktree with the question and both candidate fixes"),
    "auto-build": ("this run has nobody to ask, so file the task", "write the question into its body"),
    "document-work": ("ask with `AskUserQuestion`", "Under `--non-interactive`, or when no answer comes, file the task"),
}


@pytest.mark.parametrize("name", sorted(ASK_ROUTING))
def test_each_site_routes_the_question_for_who_can_answer_it(name: str) -> None:
    block = rule_block(name)
    assert "**When an answer from the human would make it fixable**" in block, (
        f"{name}: the rule lost the ask-before-file case. Without it a finding one "
        "answer away from a fix is filed, and the next session re-derives the question."
    )
    for needle in ASK_ROUTING[name]:
        assert needle in block, f"{name}: the question routing lost {needle!r}"


def questions_shape() -> str:
    """The `questions.md` entry shape the claim-task executor is told to write."""
    block = raw_rule_block("claim-task")
    m = re.search(r"(```|~~~)markdown\n(.*?)\1", block, re.S)
    assert m, "claim-task's rule block no longer carries the questions.md shape"
    return textwrap.dedent(m.group(2))


def test_the_questions_shape_carries_what_the_orchestrator_needs() -> None:
    """Step 8 reports each entry, so each has to name the task it was filed as."""
    shape = questions_shape()
    assert shape.startswith("## "), "a questions.md entry no longer opens with a `## ` heading"
    for field in ("filed as:", "where:", "question:", "recommended:"):
        assert re.search(r"(?m)^[-*+] " + re.escape(field), shape), f"the questions.md shape lost {field!r}"


def test_claim_task_step_8_reports_then_asks_a_human() -> None:
    """Step 8 reports the executor's questions, then asks them on option A or a resume.

    Phase 323 shipped report-only after two rounds disqualified in-branch ask-and-fix: first
    the orchestrator was told to edit files, then a follow-up executor could report a failed
    fix as success. `Q-593` recorded what a build must carry, and Phase 345 built it as Steps
    8b and 8c on Wade's answers of 2026-09-29. The orchestrator still never fixes; it asks,
    records and spawns.
    """
    text = read(CLAIM)
    step = slice_between(
        text, "**Then report the questions the executor filed.**", "\n\nThen:\n", "claim-task Step 8 report"
    )
    for needle, why in [
        ("`<ARTIFACT_DIR>/questions.md`", "the file the executor writes"),
        ("filed on the branch as a task carrying the question", "where the finding went"),
        ("`filed as:` id", "the task id the human answers on"),
        ("Do not answer or fix them yourself; this skill never implements.", "the orchestrator boundary"),
        ("on option A, or on any `--resume`", "who is asked"),
        ("**On a fresh option-B run, do not ask**", "option B staying unattended"),
        ("/claim-task <CLAIM_ID> --resume <RUN_ID>", "the command that asks under option B"),
    ]:
        assert carries(step, needle), f"claim-task Step 8's report lost {why} ({needle!r})"
    at = text.index("**Then report the questions the executor filed.**")
    assert text.index("**If that printed `MISSING` or `TEMPLATE`, stop and say so") < at < text.index("## Claim complete: <CLAIM_ID>")

    s8c = text[text.index("### Step 8c: Spawn the answers executor"):]
    for needle, why in [
        ("**verbatim from START to END**", "the full Step 7e prompt, not an inline one"),
        ("`answers` for `<ENVELOPE_PHASE>`", "its own envelope phase"),
        ("never `exec.json`, which is the first executor's", "not reading the first executor's result"),
        ("re-run Step 8's stranded-body check and its test-decision read-back", "the read-back after it commits"),
        ("Handle it as `FAILED`", "a success claim the branch contradicts"),
        ("**Do not rewrite `classification.md`.**", "a BLOCKED park that does not re-run the first executor"),
        ("**No auto-retry.**", "no retry on failure"),
        ("**do not spawn again.**", "a recorded spawn is read, not repeated (round 1)"),
        ("**write nothing to `questions.md`**", "the answers run is not asked again (round 1)"),
        ("records the spawn in `answers-started.md`, and prints the branch tip", "the start record, named where it is made (round 2, X08)"),
    ]:
        assert carries(s8c, needle), f"claim-task Step 8c lost {why} ({needle!r})"
    s8b = slice_between(text, "### Step 8b: Ask the executor's questions", "### Step 8c", "claim-task Step 8b")
    for needle, why in [
        ("**List first:**", "the listing decides whether to ask (round 1)"),
        ("**On `ASK=no`, do not ask.**", "a final record stops the ask (round 1)"),
        ("Build the menu from the listing, not from reading the file", "one parse for the menu and the record"),
        ("**If the record exits non-zero, print the answers you collected and stop**", "answers are never silently lost"),
        ("**A result that says the human may be away**", "a timed-out menu is not an answer (round 2)"),
        ("**is not an answer**, even when it names an option", "a pre-highlighted Fix is not a decision"),
        ("After a record, run Step 8c, whatever the count. After `ASK=no`, do not:", "8c runs only after a record (round 2, X02)"),
        ("If it exits non-zero, report its error and do not ask.", "the listing's failure arm (round 2)"),
    ]:
        assert carries(s8b, needle), f"claim-task Step 8b lost {why} ({needle!r})"
    # Guards lens, R20: after 8c the tip is the answers commit, and amending the executor's
    # commit would rewrite below it.
    assert carries(text, "**amend** the branch's tip commit (the executor's, or Step 8c's)")
    s7pre = slice_between(text, "### Step 7-pre", "### Step 7a", "claim-task Step 7-pre")
    rows = ["| `answers-outcome.md` reads `answers_status: BLOCKED` | **Step 8b** |",
            "| `answers-outcome.md` present | **Step 8** |",
            "| `answers.md` present | **Step 8c** |",
            "| `outcome.md` reads `executor_status: EXECUTED` and `questions.md` holds a `## ` entry |",
            "| `outcome.md` present | **Step 8** |"]
    at = [s7pre.find(r) for r in rows]
    assert -1 not in at, f"Step 7-pre lost an answers row: {[r for r, i in zip(rows, at) if i < 0]}"
    assert at == sorted(at), "Step 7-pre's answers rows are out of order; the table is first-match"


def test_document_work_commits_what_step_3_fixes() -> None:
    """Step 2 is `/document-work`'s last commit; a Step 3 fix has to commit itself.

    Round finding 2 on Phase 323: a fix made under the new rule in Step 3 would sit
    uncommitted, and `/review-close` Step 1a classifies a dirty worktree `dirty` and skips
    the branch.
    """
    block = raw_rule_block("document-work")
    for needle in ("so commit it yourself", "`Doc-Work: <TASK_ID>` trailer", "re-stamp `branch_tip:`"):
        assert needle in block, f"document-work's rule block lost {needle!r}"


@pytest.mark.parametrize("name", sorted(RULE_BLOCKS))
def test_the_rule_retires_the_ledger(name: str) -> None:
    block = rule_block(name)
    assert "`tasks/notes.md` is retired" in block and "write nothing to it" in block, (
        f"{name}: the rule no longer retires the notes ledger, so an executor that "
        "remembers the old rule has nothing telling it the file is closed."
    )
    # Named once, to retire it. A second mention inside the block is a destination --
    # "when unsure, a note in `tasks/notes.md` is fine" keeps every other pin green.
    assert block.count("notes.md") == 1, (
        f"{name}: the rule block names `notes.md` {block.count('notes.md')} times. It is "
        "named once, to retire it; any other mention routes findings back to it."
    )
    assert "theirs to clear; leave it alone" in block, (
        f"{name}: the rule no longer protects a consumer's existing ledger. Retirement "
        "must not delete one; each consumer clears its own."
    )


# Strings only the retired rule used. Each one returning is a piece of the parking path
# coming back, and each is the kind of edit a reader "restoring" the old rule would make.
RETIRED_RULE = (
    "name what the filing blocks",
    "Everything else goes to `tasks/notes.md`",
    "append those lines to `<WORKTREE_PATH>/tasks/notes.md`",
    "on the order of 20 lines",
    "no more than a few per branch",
    "When you are between tiers 1 and 2, take 2",
    "The bound is the design, not a formality.",
    "print the exact line in your final message",
)


@pytest.mark.parametrize("path", RULE_SITES)
@pytest.mark.parametrize("phrase", RETIRED_RULE)
def test_the_retired_rule_does_not_come_back(path: Path, phrase: str) -> None:
    assert phrase not in read(path), (
        f"{path.name} carries {phrase!r}, a clause of the rule Phase 323 retired. "
        "Fix-by-default replaced the tier bound, the filing bar and the notes ledger."
    )


# Where `notes.md` may still be named in each executor-facing file. The rule block names
# it to retire it; claim-task's Step 8 stranded-body probe partitions it out because
# `/add-task` still promotes from an existing ledger. Anywhere else, a mention is a new
# instruction about the file -- the shape a "restore the old rule" edit takes when it is
# reworded rather than copied, which `RETIRED_RULE` cannot see.
LEDGER_SPANS = {
    "claim-task": [
        RULE_BLOCKS["claim-task"][1:],
        ("# The pathspec stays exactly `tasks/`.",
         "**An untracked body is not `STRANDED`"),
    ],
    "auto-build": [RULE_BLOCKS["auto-build"][1:]],
    "document-work": [RULE_BLOCKS["document-work"][1:]],
}


@pytest.mark.parametrize("name", sorted(LEDGER_SPANS))
def test_no_other_part_of_an_executor_file_names_the_ledger(name: str) -> None:
    text = read(RULE_BLOCKS[name][0])
    allowed = []
    for start, end in LEDGER_SPANS[name]:
        a = text.index(start)
        allowed.append((a, text.index(end, a)))
    stray = [m.start() for m in re.finditer(r"notes\.md", text)
             if not any(a <= m.start() < b for a, b in allowed)]
    assert not stray, (
        f"{name}: `notes.md` is named outside the rule block"
        + (" and the stranded probe" if name == "claim-task" else "")
        + f", at {[text.count(chr(10), 0, s) + 1 for s in stray]}. The ledger is retired; a "
        "new mention is a new instruction about it."
    )
    assert allowed and all(b > a for a, b in allowed), "an allowed span is empty -- vacuous"


def test_the_close_arm_never_list_is_exactly_the_decided_three() -> None:
    """The gate's copy of the never-list, held to the same decision as the executors'."""
    arm = slice_between(read(CLOSE), "**2\u2011also. The `## Also fixed` arm", "**3. On a clean match", "2-also arm")
    m = re.search(r"\*\*No line concerns a never-list item without a recorded approval\.\*\*([^.]*\.)", arm)
    assert m, "the arm's check 2 is gone or reworded"
    clause = m.group(1).lower()
    for cat in ("migration", "production", "auth", "payment"):
        assert cat in clause, f"the arm's never-list lost {cat!r}"
    for dropped in ("prompt", "security-critical", "money-path"):
        assert dropped not in clause, f"the arm's never-list gained {dropped!r}"
    for retired in ("never-tier-1", "on the order of 20 lines", "a few per branch", "§ G is explicit"):
        assert retired not in arm, f"the arm carries {retired!r}, a clause of the retired tier bound"


@pytest.mark.parametrize("name", sorted(RULE_BLOCKS))
def test_the_rule_block_carries_no_reversal_vocabulary(name: str) -> None:
    """Presence checks cannot see a sentence added beside a pinned one that cancels it.

    `extra` is this rule's own softenings -- each restores filing, parking, or the
    narrow bound while leaving every pinned string byte-perfect.
    """
    # The RAW block, not `rule_block()`: that strips blockquotes, and a reversal written as a
    # `>` line is still read by an executor. The round's T09 walked through exactly that.
    assert_no_reversal(
        raw_rule_block(name),
        f"{name} rule block",
        extra=(
            "file first",
            "when in doubt, file",
            "prefer filing",
            "filing is never wrong",
            "keep the fix small",
            "only in files the task",
            "a note is fine",
            "park it",
            "leave it for later",
            "at your discretion",
            "use judgment",
            "if you like",
            "whichever fits best",
            "take 2",
            "may go to",
            "worth filing",
            "rough guide",
        ),
    )


@pytest.mark.parametrize("name", sorted(RULE_BLOCKS))
def test_the_fix_records_under_also_fixed(name: str) -> None:
    """An in-branch fix with no record is indistinguishable from unplanned scope."""
    assert "`## Also fixed`" in rule_block(name), (
        f"{name} no longer tells the executor to record the fix under `## Also fixed`. "
        "Without the record, /review-close Step 2a sees a diff hunk the task body does "
        "not explain -- correctly a finding."
    )


@pytest.mark.parametrize(
    "path,ordering_site",
    [
        pytest.param(CLAIM, "Sequence item 3's body write", id="claim-task"),
        pytest.param(BUILD, "Sequence item 3-record's body write", id="auto-build"),
    ],
)
def test_the_placement_rule_names_both_neighbouring_headings(path: Path, ordering_site: str) -> None:
    """The ordering clause must survive, spans intact.

    Phase 276 shipped this sentence into claim-task with three backtick spans EATEN
    by an unquoted heredoc -- each `#`-leading span ran as a command substitution and
    then a comment, and vanished. Keyed to the ordering clause, since that is what the
    eaten spans destroyed and what no other guard reads.
    """
    text = read(path)
    m = re.search(r"placed after [^.]*?`## Test decision`[^.]*?`## Plan` section", text)
    assert m, (
        f"{path.name}: the placement rule at {ordering_site} no longer reads 'placed "
        "after … `## Test decision` … before any `## Plan` section'. If you edited this "
        "file through an UNQUOTED heredoc, check for eaten spans."
    )


@pytest.mark.parametrize(
    "path,start,end,marker,name",
    [
        pytest.param(CLAIM, "- Do **NOT** flip `status:` fields", "- Do **NOT** push to origin",
                     "item 2b's **second** outcome, not the default: fix first",
                     "claim-task filing demotion", id="claim-task"),
        pytest.param(BUILD, "- ADDING a new task entry", "\n\n",
                     "Sequence item 3‑tier's **second** outcome, not the default: fix first",
                     "auto-build filing demotion", id="auto-build"),
    ],
)
def test_the_hard_constraints_keep_filing_second(path: Path, start: str, end: str, marker: str, name: str) -> None:
    """The constraint sentence sits OUTSIDE the rule block and needs its own pin."""
    block = slice_between(read(path), start, end, name)
    assert marker in block, f"{name}: the hard constraint no longer puts filing second"
    assert_no_reversal(block, name, extra=("file first", "usually the right", "filing is never wrong"))


def test_document_work_step_3b_is_named_as_a_filed_task_gate() -> None:
    """Step 3b cannot see an in-branch fix, and must not be relied on as if it could."""
    assert "that gate is a filed-task gate" in read(DOCWORK), (
        "document-work no longer states that Step 3b sees only filed tasks. It fires on "
        "<PREFIX>-<NAME> tokens; a fix or a drop emits none, so a reader who takes it as "
        "the backstop for in-branch fixes is wrong by construction."
    )


def test_document_work_keeps_its_carve_out_count() -> None:
    """Two carve-outs to its do-not-modify rule: filing a body, and `## Also fixed`."""
    text = read(DOCWORK)
    assert "with two exceptions, both named below" in text
    assert "it is not a further exception to the do-not-modify rule above" in text, (
        "document-work no longer says the retired ledger is outside its carve-outs. A "
        "reader who remembers the ledger reads its absence from the list as an oversight."
    )

# --------------------------------------------------------------------------
# The schema
# --------------------------------------------------------------------------

def test_also_fixed_is_declared_in_the_body_layout() -> None:
    assert re.search(r"^## Also fixed$", read(SCHEMA), re.M), (
        "tasks/schema.md no longer declares `## Also fixed` in the per-task body layout."
    )


def test_also_fixed_is_ordered_before_plan() -> None:
    """Same hazard `## Test decision` is ordered around: a fence can quote the heading."""
    text = read(SCHEMA)
    fence = re.search(r"```markdown\n# FEAT-EXAMPLE\n(.*?)```", text, re.S)
    assert fence, "the per-task body layout fence moved or changed shape"
    body = fence.group(1)
    also = body.find("## Also fixed")
    plan = body.find("## Plan")
    assert also != -1 and plan != -1, (also, plan)
    assert also < plan, (
        "`## Also fixed` must be ordered BEFORE `## Plan` in the body layout. The "
        "plan section is a fenced block that can quote either heading, so a "
        "first-match heading reader has to meet the real section first -- the same "
        "reason `## Test decision` sits where it does."
    )


def test_the_schema_section_carries_no_reversal_vocabulary() -> None:
    """The copy a body author reads, guarded like the executors' copies.

    The round turned "match this heading by **search, not equality**" into "by exact
    equality" -- inverting the one requirement the pre-existing `(PR N)` headings make
    non-negotiable -- and appended "a warn-only version is still worth building and
    should be added" directly to the paragraph refusing the validator invariant. Both
    survived: every guard here read the executors' files or a fixed phrase.
    """
    section = slice_between(read(SCHEMA), "### Also fixed", "### User ops", "schema Also fixed section")
    assert "**search, not equality**" in section, (
        "tasks/schema.md no longer requires a search match. `## Also fixed (PR 1)` is a "
        "real heading in a live corpus; equality misses it silently."
    )
    assert_no_reversal(
        section, "schema § Also fixed",
        extra=("still worth building", "should be added", "exact equality",
               "enforced nowhere", "may look", "nowhere automatically"),
    )


def test_schema_states_both_reasons_for_no_invariant() -> None:
    """One reason alone would not settle it; the section is refused for both."""
    text = read(SCHEMA)
    m = re.search(
        r"\*\*The validator does not check this, and will not\*\*, for both of the reasons(.{0,900})",
        text, re.S,
    )
    assert m, "tasks/schema.md lost the paragraph refusing an `## Also fixed` invariant"
    body = m.group(1)
    assert "inside the worktree" in body, "lost the branch-visibility reason"
    assert "optional by design" in body, "lost the optionality reason"


# --------------------------------------------------------------------------
# The gate
# --------------------------------------------------------------------------

def test_review_close_carries_the_also_fixed_arm() -> None:
    assert "The `## Also fixed` arm" in read(CLOSE), (
        "/review-close lost the `## Also fixed` arm. Step 2d is the only gate that "
        "reads the branch tip, so it is the only place the record can be checked at all."
    )


@pytest.mark.parametrize(
    "label,needle",
    [
        ("paths are in the diff", "A line that names paths names at least one in the diff"),
        ("never-list is checked", "No line concerns a never-list item without a recorded approval"),
        ("the set is reviewable", "The fixes are reviewable here"),
    ],
)
def test_also_fixed_arm_checks_all_three_things(label: str, needle: str) -> None:
    assert carries(read(CLOSE), needle), (
        f"the `## Also fixed` arm lost its {label!r} check. A record nobody verifies "
        "against the diff is a record that can assert a fix that never happened."
    )


def test_also_fixed_arm_treats_absence_as_normal() -> None:
    """The opposite of the test-decision arm above it, and easy to get backwards."""
    text = read(CLOSE)
    assert "Absence is never a finding here" in text, (
        "the `## Also fixed` arm no longer states that absence is not a finding. The "
        "section is optional; most branches carry no adjacent fix. Carrying the "
        "test-decision arm's `missing` halt across would fire on nearly every branch."
    )


def test_also_fixed_arm_is_not_silenced_by_the_doc_only_skip() -> None:
    """The skip is scoped to test-decision verification, and must stay scoped."""
    text = read(CLOSE)
    assert "including a task item 0\n       skipped" in text.replace("\n", "\n       ") or "including a task item 0 skipped" in text, (
        "the `## Also fixed` arm no longer overrides Step 2d's doc-only skip. That "
        "skip exists because a docs branch carrying `no test because Z` needs no test "
        "hunt; applied to this arm it would silence it on exactly the branches most "
        "likely to carry a tier-1 fix, since a doc correction is the archetypal one."
    )


def test_the_arm_names_the_pattern_it_actually_matches_on() -> None:
    """Writer and reader can drift apart with every prose guard green.

    The round renamed the heading in document-work's tier text to `## Adjacent fixes`
    and renamed the arm's pattern to `adjacent\\s+fixes`, independently, and nothing
    reddened: one guard pinned the arm's LABEL, another pinned the prose ABOUT the
    match. Neither read the regex the arm tells a reviewer to use.
    """
    arm = slice_between(read(CLOSE), "**2\u2011also. The `## Also fixed` arm", "**3. On a clean match", "2-also arm")
    assert r"`also\s+fixed`" in arm, (
        "the `## Also fixed` arm no longer names the pattern `also\\s+fixed`. If the "
        "arm's pattern and the heading the executors are told to write drift apart, "
        "the arm reads every branch as carrying no record -- and its absence branch is "
        "silent by design, so the drift never surfaces."
    )


def test_the_arm_matches_the_heading_by_search_not_equality() -> None:
    """`## Also fixed (PR 1)` is a real heading in a live consumer corpus.

    Found by this phase's author-side rule-4 pass, which greps the real artefact
    rather than a fixture: gdp-query-system carried eight of these headings across
    seven bodies before the rule existed, two of them with a `(PR N)` suffix. An
    arm written to compare the heading for equality would silently miss those.
    """
    text = read(CLOSE)
    assert "**search, not an equality test**" in text, (
        "the `## Also fixed` arm no longer states that the heading match is a search. "
        "A live consumer corpus carries `## Also fixed (PR 1)`; equality misses it, and "
        "the arm's absence branch is silent, so the miss would never surface."
    )


def test_the_arm_judges_against_the_bound_in_force_not_todays() -> None:
    """A changing convention is judged as of the claim, and the false carve-out stays gone.

    An earlier draft granted a waiver on the ground that the heading "predated any
    rule". The round showed that backwards: the consumer's own copy of this tier
    landed two days before its first `## Also fixed`, so every existing section was
    written under a bound. The waiver's effect would have been a SECOND silencer on
    an arm whose other branch is already silent by design.
    """
    text = read(CLOSE)
    assert "**Judge checks 2 and 3 against today's rule.**" in text, (
        "the `## Also fixed` arm lost its judge-by-today rule. The as-of-claim rule it replaced "
        "(Phase 323) named a bound no shipped text states any more."
    )
    assert "A section that predates this rule is not a finding." not in text, (
        "the false pre-rule carve-out is back. Its stated ground -- that the heading "
        "predated any rule -- was refuted by timestamps: the tier reached the consumer "
        "two days before the first heading appeared there."
    )


def test_schema_refuses_the_corroboration_reading_of_the_eight_headings() -> None:
    """The eight pre-existing headings are the rule's output, not evidence for it.

    The next reader meets the same eight headings and makes the same inference this
    phase made -- that a convention emerged independently and therefore had demand.
    The timestamps say otherwise: the tier reached that consumer's CLAUDE.md two days
    before its first heading appeared. The schema has to say so, or the false reading
    regenerates from the same data.
    """
    text = read(SCHEMA)
    assert "already in use before it was written down here" in text, (
        "tasks/schema.md no longer records that `## Also fixed` was in use before this "
        "section declared it. That fact is what makes the search-not-equality rule "
        "non-arbitrary."
    )
    assert "not independent corroboration and must not be read as any" in text, (
        "tasks/schema.md no longer refuses the corroboration reading of the eight "
        "pre-existing headings. Phase 276 made exactly that inference and shipped it "
        "as 'the strongest evidence the design is right'; the round refuted it with "
        "one timestamp query. Without this sentence the next reader repeats it."
    )


def test_the_arm_carries_no_reversal_vocabulary() -> None:
    """Every check in the arm can be preserved verbatim and cancelled by the next sentence.

    The round wrote eleven such mutations against the arm and all eleven survived: the
    doc-only override kept its needle while the following sentence said the skip DOES
    carry; check 1 kept its wording and became "informational"; the halt became "noted
    for Step 8 and does not join item 3's halt". Step 2d as a whole has carried this
    layer since Phase 249 -- but the arm is sliced out of it here so the failure names
    the arm rather than the step.
    """
    arm = slice_between(read(CLOSE), "**2\u2011also. The `## Also fixed` arm", "**3. On a clean match", "2-also arm")
    assert_no_reversal(
        arm,
        "review-close 2-also arm",
        exempt=(
            "The section is optional by design (`tasks/schema.md` § *Also fixed*)",
        ),
        extra=(
            "informational",
            "does not join item 3's halt",
            "prompt for judgment",
            "do not raise a finding",
            "when time allows",
            "carries here too",
            "fold it into the test-decision totals",
            "prefer \"waive\" over \"hold for fix\"",
            "apply checks 2 and 3 to every section regardless",
            "in spirit",
            "unless the diff shows hunks",
            "raise it as `missing`",
            # Phase 280. Its battery kept every pinned needle in check 3 and added
            # "judging each section's alone is equally valid" beside it -- restoring
            # the per-section reading that undercounts the section-G number.
            "equally valid",
        ),
    )


def test_the_schema_never_list_is_exactly_the_decided_three() -> None:
    """The list a consumer reads when authoring a body, guarded like the executors'."""
    text = read(SCHEMA)
    m = re.search(r"\*\*What may never go in it,\*\* at any size:(.*?)\n\n", text, re.S)
    assert m, "tasks/schema.md lost its `What may never go in it` never-list"
    clause = m.group(1).lower()
    for cat in ("migration", "production", "auth", "payment"):
        assert cat in clause, f"tasks/schema.md's never-list lost {cat!r}"
    for dropped in ("prompt", "security-critical", "money-path"):
        assert dropped not in clause, f"tasks/schema.md's never-list gained {dropped!r}"
    assert "outside the rule by category, not by size" in text, (
        "tasks/schema.md no longer says the never-list excludes by CATEGORY. Without "
        "that, a correct one-line fix to a migration reads as admissible."
    )


@pytest.mark.parametrize(
    "path,start,end,name",
    [
        pytest.param(JUDGE, "**This is narrower than the fix-by-default rule",
                     "</if>", "auto-judge reconciliation", id="auto-judge"),
        pytest.param(FIX, "These limits are **tighter than the fix-by-default rule",
                     "**Report format**", "auto-fix reconciliation", id="auto-fix"),
    ],
)
def test_the_reconciliation_clauses_are_not_reversed(path: Path, start: str, end: str, name: str) -> None:
    """Both clauses say the shipped limit stays NARROWER. One sentence flips that.

    The round appended "Where the two could both apply, the tier wins" to auto-judge --
    flatly contradicting the shipped sentence two clauses later -- and turned auto-fix's
    "Do not read the tier as widening this scan" into "Read the tier as widening this
    scan where the fix is mechanical". Both left the guarded needles intact.
    """
    block = slice_between(read(path), start, end, name)
    assert_no_reversal(
        block, name,
        extra=("the rule wins", "as widening this scan where", "rule takes precedence"),
    )


def test_step_8_tallies_the_arm_separately() -> None:
    assert "Tally the `## Also fixed` arm separately" in read(CLOSE), (
        "Step 8 no longer tallies the arm. It is the tier's measurement surface as "
        "well as its gate: without the tally, a close where no branch carried the "
        "section reads identically to a close where nobody looked."
    )


# --------------------------------------------------------------------------
# The decision not to build a validator invariant
# --------------------------------------------------------------------------

def test_validator_gains_no_also_fixed_invariant(tmp_path: Path) -> None:
    """Pins a decision, not code -- and pins it on BEHAVIOUR, not on source text.

    Phase 58b shipped a warn-only body-heading invariant; Phase 234 retired it for
    reading the filesystem while the record lives on the branch. `## Also fixed`
    inherits that defect AND is optional, so a presence check cannot tell failure from
    the normal case either. An author following the brief rather than the tree would
    add it back.

    The first cut of this guard grepped the source for `also[_\\s-]*fixed`. The round
    defeated it with the shape a careful author is MOST likely to write -- a copy of
    this file's own live `_MANUAL_SMOKE_HEADING_RE` idiom, where `also` and `fixed` are
    separated by `\\s+` inside a regex literal and the character class never matches.
    Two more bypasses followed (a `[Aa]lso[ ]+fixed` class, implicit string
    concatenation). Grepping for an implementation is guessing at its spelling; running
    it is not. So: build a body with no `## Also fixed`, validate it, and assert
    nothing warns about the heading. Any implementation that warns on absence fails,
    however it is spelled.
    """
    import subprocess

    # Fixture shape taken from tests/test_validate_tasks.py::_VALID_INDEX -- the source
    # of truth for what this validator accepts -- not from my model of it. A fixture
    # built from memory proves only that the author is self-consistent, and the first
    # cut of this test used one: it produced four schema ERRORS and validated nothing.
    tasks = tmp_path / "tasks"
    (tasks / "open").mkdir(parents=True)
    (tasks / "open" / "FEAT-NO-ALSO.md").write_text(
        "# FEAT-NO-ALSO\n\n## Context\nNo adjacent fix was made on this branch.\n",
        encoding="utf-8",
    )
    (tasks / "index.yml").write_text(
        "schema_version: 1\n\n"
        "phases:\n"
        "  - number: 1\n"
        '    title: "Active phase"\n'
        "    status: in_progress\n"
        "    current_focus: true\n\n"
        "tasks:\n"
        "  - id: FEAT-NO-ALSO\n"
        '    title: "A task whose branch fixed nothing extra"\n'
        "    phase: 1\n"
        "    status: open\n"
        "    effort: Low\n"
        "    user_action: false\n"
        "    depends_on: []\n"
        "    surfaced_by: []\n"
        "    body: tasks/open/FEAT-NO-ALSO.md\n",
        encoding="utf-8",
    )
    r = subprocess.run(
        [sys.executable, str(VALIDATOR), "--path", str(tasks)],
        capture_output=True, text=True,
    )
    out = r.stdout + r.stderr

    # The fixture must be VALID, or this test asserts nothing about warnings.
    assert "0 errors" in out, (
        "the fixture no longer validates, so the warning assertion below is vacuous. "
        f"Rebuild it from tests/test_validate_tasks.py::_VALID_INDEX.\n{out}"
    )
    # Assert on the COUNT, not on wording. The round defeated a wording assertion with
    # a warning that said "body lacks the adjacent-fix heading" -- true to the defect,
    # and containing neither "also" nor "fixed". A count cannot be spelled around.
    assert "0 warnings" in out, (        f"validator output was:\n{r.stdout}\n{r.stderr}"
    )


# --------------------------------------------------------------------------
# Reconciliation with the two shipped scope-limit rules
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "path,needle,why",
    [
        pytest.param(
            JUDGE, "This is narrower than the fix-by-default rule and stays narrower on purpose.",
            "an architectural task's blast radius is the thing under review",
            id="auto-judge",
        ),
        pytest.param(
            FIX, "tighter than the fix-by-default rule",
            "a sibling scan admits only the convention already being enforced",
            id="auto-fix",
        ),
    ],
)
def test_scope_limit_rules_state_their_relation_to_the_tier(path: Path, needle: str, why: str) -> None:
    """Two shipped rules restrict scope; without this, a reader gets two unrelated rules."""
    assert carries(read(path), needle), (
        f"{path.name} no longer states how its scope limit relates to the "
        f"fix-by-default rule ({why}). Both rules are live and one is narrower; a "
        "reader who meets them separately has no way to know which governs."
    )


# --------------------------------------------------------------------------
# The authoritative spec, which described the sequences this rule changed
# --------------------------------------------------------------------------

WORKFLOW = REPO_ROOT / "core" / "companion" / "docs" / "WORKFLOW.md"
GUIDE = REPO_ROOT / "core" / "companion" / "docs" / "WORKFLOW_GUIDE.md"


@pytest.mark.parametrize(
    "path,needle,why",
    [
        pytest.param(
            WORKFLOW, "fix-by-default rule",
            "step 10 enumerates the Step 7e executor sequence and gained item 2b",
            id="workflow-executor",
        ),
        pytest.param(
            WORKFLOW, "`2\u2011also` arm",
            "the Step 2d bullet enumerates that step's verifications and gained an arm",
            id="workflow-2also",
        ),
        pytest.param(
            GUIDE, "Fix it in the branch — that is the default.",
            "the guide's 'Record the test decision' section is the human-readable twin",
            id="guide",
        ),
    ],
)
def test_the_workflow_spec_describes_the_tier(path: Path, needle: str, why: str) -> None:
    """CLAUDE.md calls WORKFLOW.md the authoritative spec; it has to know about this.

    Found by the round, which derived the population from the tree instead of from
    this module's own TIER_SITES list. Both files enumerate, step by step, the two
    sequences this rule changed, and neither mentioned it. The repo has a standing
    class for exactly this -- Phase 145 backfilled § 8.4 for the same reason, and
    Phase 161 found three retired behaviours still documented as live.
    """
    assert carries(read(path), needle), f"{path.name} does not describe the rule: {why}"


# --------------------------------------------------------------------------
# Sysop's own adoption, and the measurement
# --------------------------------------------------------------------------

def claude_md_stanza() -> str:
    text = require_maintainer_side(CLAUDE_MD)
    m = re.search(r"- \*\*Fix by default \(Phase 323[^\n]*", text)
    assert m, (
        "CLAUDE.md lost the Sysop-side fix-by-default stanza. Sysop closes phases inline "
        "rather than through /claim-task + /review-close, so the shipped skill change does "
        "not apply here -- this stanza is the only thing that does."
    )
    return m.group(0)


def test_claude_md_carries_the_sysop_side_rule() -> None:
    stanza = claude_md_stanza()
    for needle, why in [
        ("**(1) Fix it in this phase**", "the default outcome"),
        ("**(2) File a `Q-NNN`** only when it cannot be fixed now", "filing as the exception"),
        ("**(3) Drop it** when nothing is wrong", "the drop outcome"),
        ("**When an answer from Wade would make it fixable, ask as a menu", "the ask step"),
        ("**`REVIEW_CHECKLIST.md` § *Notes* is gone**", "the retired ledger"),
        ("`PHASE_LOG.md` entry is the `## Also fixed` equivalent", "this repo's record of an in-branch fix"),
        ("**The measure is net open work per close**", "the measure"),
    ]:
        assert needle in stanza, f"CLAUDE.md's stanza lost {why} ({needle!r})"
    m = re.search(r"\*\*Never in-branch, at any size:\*\*([^.]*\.)", stanza)
    assert m, "CLAUDE.md's stanza lost its never-list"
    clause = m.group(1).lower()
    for cat in ("migration", "production", "auth", "payment"):
        assert cat in clause, f"the Sysop-side never-list lost {cat!r}"
    for dropped in ("prompt", "security", "gate", "core/skills"):
        assert dropped not in clause, f"the Sysop-side never-list gained {dropped!r}"
    assert_no_reversal(stanza, "CLAUDE.md fix-by-default stanza",
                       extra=("is a guideline", "file first", "a note is fine"))
    # § Notes named once, to say it is gone. A second mention is a destination.
    assert stanza.count("§ *Notes*") == 1, (
        f"CLAUDE.md's stanza names § *Notes* {stanza.count('§ *Notes*')} times; it is named "
        "once, to say it is gone, and any other mention routes findings back to it."
    )
    for retired in ("name what it blocks**", "Everything else goes to `REVIEW_CHECKLIST.md` § *Notes*",
                    "on the order of 20 lines"):
        assert retired not in stanza, f"CLAUDE.md's stanza carries the retired clause {retired!r}"


def test_baseline_record_exists_and_states_the_new_measure() -> None:
    text = require_maintainer_side(BASELINE)
    assert "tripwire" in text.lower()
    assert "do not restate the gdp figures as sysop figures" in text.lower(), (
        "tools/FIX_IN_BRANCH_BASELINE.md lost the warning against restating GDP's "
        "numbers as Sysop's. The two denominators are different populations."
    )
    assert "## The measure from Phase 323 on — net open work per close" in text, (
        "the baseline file no longer defines the measure fix-by-default is judged on."
    )
    assert "tools/baselines/net_open_per_close.py" in text


@pytest.mark.parametrize(
    "script",
    ["fix_in_branch_baseline_sysop.py", "fix_in_branch_baseline_consumer.py", "net_open_per_close.py"],
)
def test_baseline_scripts_are_importable(script: str) -> None:
    """A measure whose script no longer parses cannot be taken again."""
    path = REPO_ROOT / "tools" / "baselines" / script
    if not path.is_file():
        pytest.skip(f"{script} lives under mirror-excluded tools/ and is absent here")
    r = subprocess.run(
        [sys.executable, "-c", f"compile(open({str(path)!r}).read(), {script!r}, 'exec')"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, f"{script} does not compile:\n{r.stderr}"


def _net_open():
    path = REPO_ROOT / "tools" / "baselines" / "net_open_per_close.py"
    if not path.is_file():
        pytest.skip("net_open_per_close.py lives under mirror-excluded tools/")
    import importlib.util
    spec = importlib.util.spec_from_file_location("net_open_per_close", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


_LOG = """## Phase 1 (executed)

### Also fixed
- a
- b
  - a nested sub-point, not an item
1. c

```
this opener is never closed inside Phase 1
## Also fixed
- not a real item either
## Phase 2 (executed)

````markdown
### Also fixed
- quoted inside a real fence, not an item
````

#### Also fixed, in branch
- d
### Next heading
- not under the section
"""


def test_the_fix_counter_counts_every_section_and_skips_what_is_quoted() -> None:
    """The instrument's reading, pinned on a fixture that carries both of its hazards.

    `PHASE_LOG.md` has unclosed openers: a CommonMark reader runs one to EOF and read 18
    of the file's 32 `Also fixed` headings as fenced on 2026-09-23. It also quotes the
    heading inside real fences (Phase 280's two headings, 21 phantom items). The scoped
    reading must take the first hazard as text and the second as quoted.
    """
    mod = _net_open()
    # Scoped: a, b, c from Phase 1 (the indented marker is a sub-point, not an item);
    # the Phase-1 opener closes nowhere before `## Phase 2`, so it is text and the
    # `## Also fixed` after it contributes its one item; the ````markdown fence is real
    # and its quoted heading is skipped; d. 3 + 1 + 1.
    assert mod.also_fixed_items(_LOG, scope=mod.PHASE_HEAD) == 5
    # Fence-blind takes the quoted section as well, and that section (depth 3) runs on
    # past the depth-4 heading, so it takes d a second time: 3 + 1 + 2 + 1.
    assert mod.also_fixed_items(_LOG, fences=False) == 7
    # CommonMark with no scope: the Phase-1 opener runs until the bare ```` closer in
    # Phase 2 and hides everything between, so the Phase-1 section (depth 3) runs on
    # through the hidden lines and past the depth-4 heading: a, b, c, d, and d again.
    # Wrong in both directions at once, which is why the scoped reading exists.
    assert mod.also_fixed_items(_LOG) == 5
    # Phases 302 and 305 write the heading as a code span of itself. The first cut missed
    # both (4 items), which is how its 276-321 reading came out 2 under Phase 322's.
    assert mod.also_fixed_items("### `## Also fixed`\n- x\n- y\n") == 2
    # An explicit none-marker in any of its spellings is zero entries, not one.
    assert mod.also_fixed_items("### Also fixed\n- None\n") == 0
    assert mod.also_fixed_items("### Also fixed\n- _(none)._\n") == 0


# --------------------------------------------------------------------------
# The retired ledger -- what still reads it, and what must not write it
# --------------------------------------------------------------------------

ADDTASK = REPO_ROOT / "core" / "skills" / "add-task" / "SKILL.md"
TASKS_README = REPO_ROOT / "core" / "companion" / "tasks" / "README.md"
INSTALLER = REPO_ROOT / "install.sh"


@pytest.mark.parametrize(
    "path,needle,why",
    [
        pytest.param(WORKFLOW, "`tasks/notes.md` is retired and never written",
                     "the authoritative spec enumerates the Step 7e sequence", id="workflow"),
        pytest.param(WORKFLOW, "`questions.md` in the run directory",
                     "the spec names where an executor's question goes", id="workflow-questions"),
        pytest.param(GUIDE, "`tasks/notes.md` is retired",
                     "the guide is the human-readable twin shipped to consumers", id="guide"),
    ],
)
def test_the_spec_surfaces_describe_the_retirement(path: Path, needle: str, why: str) -> None:
    assert carries(read(path), needle), f"{path.name} does not describe the retired ledger: {why}"


@pytest.mark.parametrize("path", [pytest.param(WORKFLOW, id="workflow"), pytest.param(GUIDE, id="guide")])
def test_the_spec_surfaces_name_the_ledger_only_to_retire_it(path: Path) -> None:
    """A spec sentence routing a finding to the ledger restores it for every reader."""
    text = read(path)
    hits = [m.start() for m in re.finditer(r"`tasks/notes\.md`", text)]
    assert hits, f"{path.name} no longer names the ledger at all -- vacuous"
    stray = [text[max(0, h - 60):h + 40] for h in hits
             if not text.startswith("`tasks/notes.md` is retired", h)]
    assert not stray, f"{path.name} names `tasks/notes.md` other than to retire it: {stray!r}"


def ledger_section() -> str:
    return slice_between(
        read(TASKS_README),
        "## The notes ledger (`notes.md`) — retired",
        "## Migrating from `product_roadmap.md`",
        "tasks/README.md notes-ledger section",
    )


def test_the_readme_retires_the_ledger() -> None:
    section = ledger_section()
    for needle, why in [
        ("**It is retired: no skill writes to it any more.**", "the retirement"),
        ("**An existing ledger is the consumer's to clear, and nothing deletes it.**", "the no-delete contract"),
        ("Triage each line as fix, task or drop", "how a consumer clears it"),
        ("`/add-task` Step 2 dedups against it", "the reader that remains"),
        ("No nesting, no sub-bullets, no sections", "the shape the union resolution rests on"),
        ("`install.sh` never created it and never deletes it", "the ownership contract"),
    ]:
        assert needle in section, f"tasks/README.md's ledger section lost {why} ({needle!r})"


def test_the_ledger_section_carries_no_reversal_vocabulary() -> None:
    assert_no_reversal(
        ledger_section(), "tasks/README.md notes-ledger section",
        extra=("sub-bullet is fine", "nest freely", "append new", "still write", "may still add",
               "may still append", "still append", "append a note", "delete the file",
               "remove the ledger", "when unsure"),
    )


def test_the_installer_does_not_seed_the_ledger() -> None:
    """A decision NOT to build, pinned: the installer neither creates nor deletes it."""
    # `read`, not `require_maintainer_side`: install.sh ships.
    assert "notes.md" not in read(INSTALLER), (
        "install.sh now references the notes ledger. It never created the file, and "
        "retirement must not delete a consumer's existing one."
    )


def test_add_task_dedups_against_the_ledger() -> None:
    """Existing ledgers persist until each consumer clears them, so the reader stays."""
    assert "**Search `tasks/notes.md` too, tolerating its absence** — that is the retired notes ledger" in read(ADDTASK)


def test_add_task_promotion_removes_the_promoted_line() -> None:
    """One finding, one record. A promoted note left behind is a second record."""
    text = read(ADDTASK)
    assert "delete that line from `notes.md` in the same run" in text
    assert "The one write outside that rule is deleting a promoted line" in text

# --------------------------------------------------------------------------
# The readers, and the conflict the ledger causes
# --------------------------------------------------------------------------

def test_review_close_counts_three_shared_append_files() -> None:
    """Three files, and the lead sentence must not contradict the third's bullet.

    The first cut changed the count and left the lead reading "Never resolve
    **either** by stripping the markers and keeping both sides" -- an absolute
    prohibition, two paragraphs above a bullet saying the union IS the resolution
    for this one file. An agent reading top-down aborts on the only file where the
    union is required.
    """
    text = read(CLOSE)
    assert "Three tracked files are appended to across branches" in text, (
        "/review-close no longer counts three shared append files, or has gone back to "
        "the `by *every* branch` framing -- which is false of `tasks/notes.md`: only a "
        "branch that wrote a note appends to it."
    )
    assert "`tasks/notes.md` is the one exception" in " ".join(text.split()), (
        "the lead sentence's never-union rule no longer carves out the ledger, so the "
        "section contradicts its own third bullet."
    )


def ledger_bullet() -> str:
    """The ledger's own bullet in `/review-close`'s shared-append-files section.

    Sliced, not read file-wide, and the reason is that a file-wide version of the
    check below shipped and was walked in the same session that wrote it:
    `byte-identical` occurs three times in `review-close/SKILL.md`, one of them at
    `:1729` predating this phase entirely, so deleting the ledger's own trap left
    the assertion green. Third instance of that class in one phase.
    """
    return slice_between(
        read(CLOSE),
        # `Q-495`: `[-*+]`, because a uniform bullet-marker swap is rendering-identical
        # and reddened this anchor — a guard about the NOTES LEDGER, not about bullets.
        re.compile(r"[-*+] \*\*`tasks/notes\.md`\*\* — the retired notes ledger"),
        "**Resolve `tasks/index.yml` from the merge stages, structurally.**",
        "review-close notes-ledger bullet",
    )


def test_the_ledger_resolution_states_its_own_precondition() -> None:
    """'Keep both sides' is safe HERE and corrupting one bullet above.

    The section's opening rule is *never* resolve by stripping markers and
    keeping both sides. The ledger is the exception, so the exception has to
    carry the property that makes it one and the stop condition for when that
    property no longer holds -- otherwise it reads as a blanket relaxation of
    the rule stated three paragraphs earlier.
    """
    bullet = ledger_bullet()
    assert carries(bullet, "**This is the one of the three where keeping both sides IS the resolution**"), (
        "/review-close no longer marks the ledger as the exception to its own "
        "never-keep-both-sides rule."
    )
    assert "**Two properties make the union safe, and BOTH must hold" in bullet, (
        "the ledger's union resolution no longer states its preconditions."
    )
    assert "Neither side DELETED a line" in bullet, (
        "the union rule lost its DELETE arm -- the one this workflow creates itself. "
        "`/add-task` Step 2 promotes a note by removing its line; union that against "
        "another branch's append and the promoted note comes back, duplicating a filed "
        "task. A delete leaves the file perfectly flat, so the flatness check cannot "
        "see it. Reproduced, not reasoned."
    )
    # Phase 425 (`Q-629`): the check is one command now, which reads the stages itself, so the
    # diff3 fourth-marker trap (a strip of the marked file) has no file to strip.
    assert "python3 sysop/scripts/resolve_append_conflict.py notes" in bullet, (
        "the delete check is stated without the command that performs it. A precondition "
        "an operator cannot check is a precondition nobody checks."
    )
    assert "byte-identical" in bullet, (
        "the union rule lost its measured trap: the identical-line collapse that produces "
        "no conflict for anyone to resolve."
    )


def notes_section_problems(text: str) -> list[str]:
    """Every spelling of a revived `## Notes` section, or of a ledger line parked without one.

    Phase 327's round renamed it `## notes`, wrote it as a setext heading and as a bold lead,
    and changed the bullet and separator of a parked line; each passed the first cut. A
    heading whose text only CONTAINS the word (`## Release Notes checklist`) is not the ledger,
    and going red on it is the over-strictness that gets a guard deleted.
    """
    problems = []
    title = r"(?:sysop[- ]side\s+|sysop\s+)?notes(?![a-z0-9])"
    for pattern, shape in (
        (rf"^#{{1,6}}\s+{title}", "a Notes heading"),
        (rf"^{title}.*\n[=-]+\s*$", "a setext Notes heading"),
        (rf"^(?:\*\*|__){title}", "a bold Notes lead"),
        (r"^\s*[-*+]\s+20\d\d-\d\d-\d\d\s*(?:·|—|-|\|)", "a dated ledger line"),
    ):
        for m in re.finditer(pattern, text, re.M | re.I):
            problems.append(f"{shape}: {m.group(0).splitlines()[0]!r}")
    return problems


def test_the_sysop_notes_section_is_gone() -> None:
    """`REVIEW_CHECKLIST.md` § Notes, the ledger this repo froze, was emptied by `Q-592` and
    DELETED by Phase 327, on Wade's call at Phase 326's open: delete it and pin its absence
    rather than keep an empty marker. An empty `## Notes` heading is a destination waiting for
    the first finding the retired filing bar would have parked there. These replace the three
    tests that pinned it frozen, last and single.
    """
    text = require_maintainer_side(REPO_ROOT / "REVIEW_CHECKLIST.md")
    problems = notes_section_problems(text)
    assert not problems, (
        f"REVIEW_CHECKLIST.md carries the retired notes ledger again: {problems!r}. It was "
        "retired by fix-by-default (Phase 323) and the section deleted by Phase 327: a finding "
        "is fixed, filed as a `Q-NNN`, or dropped."
    )


@pytest.mark.parametrize("revived", [
    "## Notes — frozen 2026-09-23, not queued\n",
    "### notes\n",
    "## Sysop notes\n",
    "Notes\n-----\n",
    "**Notes**\n",
    "- 2026-09-24 · `x` · surfaced by Phase 328 · parked\n",
    "* 2026-09-24 — parked\n",
    # Every other alternative of each arm, one row each (round 2 narrowed each unseen).
    "# Notes\n", "###### Notes\n", "##\tNotes\n", "## Sysop-side notes\n",
    "Notes\n=====\n", "Notes\n--\n", "__Notes__\n",
    "+ 2026-09-24 · parked\n", "- 2026-09-24 - parked\n", "- 2026-09-24 | parked\n",
    "  - 2026-09-24 · an indented parked line\n",
])
def test_every_spelling_of_the_ledger_is_seen(revived: str) -> None:
    assert notes_section_problems("## Planned phases\n\n" + revived), revived


@pytest.mark.parametrize("innocent", [
    "## Release Notes checklist\n",
    "- [ ] <!-- id: Q-999 --> **(Filed 2026-09-24)** a real entry\n",
    "See `_shared/permission-guard.md` § Notes for skill authors.\n",
])
def test_an_innocent_mention_is_not_the_ledger(innocent: str) -> None:
    assert notes_section_problems(innocent) == [], innocent


def test_the_readme_skills_table_lists_every_queue_writer() -> None:
    """The round deleted the `/auto-build` row this phase added, with the suite green."""
    text = read(TASKS_README)
    table = slice_between(text, "## How skills use it", "## Rules", "tasks/README.md skills table")
    for skill in ("`/auto-build`", "`/claim-task <ID>`", "`/add-task`", "`/document-work`"):
        assert skill in table, (
            f"tasks/README.md's skills table no longer lists {skill}. A missing writer "
            "reads as a skill that does not touch the queue, which is how the "
            "`/auto-build` gap this phase closed arose in the first place."
        )


def test_the_ledger_bullet_carries_no_reversal_vocabulary() -> None:
    """The union licence is the most dangerous prose this phase shipped.

    It is the ONE place in `/review-close` that permits a resolution the section
    otherwise forbids absolutely, and it sits beside `tasks/index.yml`, where the
    same resolution corrupts silently and validates green. The round softened it
    (*"or simply take whichever side is longer if the difference looks cosmetic"*)
    and extended the licence to `review_tasks.md` -- both with every pinned string
    intact, because the bullet had presence checks and no screen.
    """
    bullet = ledger_bullet()
    assert "review_tasks.md" not in bullet, (
        "the ledger's union licence now names `review_tasks.md`. That file is an "
        "indented structure -- extending the licence to it is exactly the corruption "
        "the section exists to prevent."
    )
    assert_no_reversal(
        bullet, "review-close notes-ledger bullet",
        extra=(
            "whichever side is longer",
            "looks cosmetic",
            "if the difference",
            "keep both sides anyway",
            "usually safe",
            "as it is for",
            "no need to check",
            "you can skip the",
        ),
    )


def test_the_stranded_probe_excludes_the_ledger() -> None:
    """The F2 fix, guarded -- it shipped without one and the battery walked it out.

    `/claim-task` Step 8's stranded-body probe is `git diff --name-only HEAD --
    tasks/` in the MAIN checkout, and `/add-task` -- which never commits -- deletes a
    line from `tasks/notes.md` there when it promotes a note. Without the exclusion
    that promotion reports `STRANDED`, whose disposition tells the human an executor
    wrote body edits to the wrong tree and **skips the auto-mode chain**. Reproduced
    against the shipped probe by the round; reproduced again after the fix, both
    directions (promotion clean, a real stranded body still reported).
    """
    text = read(CLAIM)
    assert '"--", "tasks/"],' in text, (
        "/claim-task Step 8's stranded probe no longer diffs exactly `tasks/`. "
        "`test_claim_task_step7_contracts.py` pins that pathspec because anything "
        "narrower stops seeing a stranded body -- this phase's FIRST fix for the "
        "false-STRANDED bug added `:(exclude)tasks/notes.md` there and was caught by it."
    )
    assert 'bodies = [p for p in changed if p != "tasks/notes.md"]' in text, (
        "the probe no longer partitions the ledger out of the STRANDED verdict. An "
        "/add-task promotion then reports STRANDED and the auto-mode chain stops, with "
        "a disposition that is false in all three of its claims for a note."
    )
    assert "NOTES PENDING" in text, (
        "the ledger's own arm is gone, so an uncommitted note is either a false halt or "
        "a silence. It still needs committing; it is just not stranded."
    )
    assert "partitioned out of the verdict, and the pathspec is deliberately NOT narrowed" in text, (
        "the partition lost the reason it is a partition rather than an exclusion, which "
        "is the half that stops a future author 'simplifying' it back into the pathspec."
    )


def test_no_other_shared_append_file_gains_the_union_licence() -> None:
    """The licence must not spread to the two files where the union corrupts.

    `ledger_bullet()` screens the ledger's own bullet. The round showed the licence
    can be granted from the NEIGHBOURING bullet instead -- `review_tasks.md` gaining
    "resolvable by union as `tasks/notes.md` is" sits outside that slice and passed
    everything. So the screen is applied to the whole section, minus the one bullet
    that legitimately carries it.
    """
    section = slice_between(
        read(CLOSE),
        "#### Sysop-written shared append files",
        "**Resolve `tasks/index.yml` from the merge stages, structurally.**",
        "review-close shared-append-files section",
    )
    outside = section.replace(ledger_bullet(), "")
    for phrase in ("union", "keeping both sides IS", "keep both sides"):
        assert phrase not in outside, (
            f"the union licence has spread outside the ledger's bullet ({phrase!r}). "
            "`tasks/index.yml` and `review_tasks.md` are indented structures -- for them "
            "that resolution splits an entry across hunks and validates green, which is "
            "the corruption this whole section exists to prevent."
        )


# --------------------------------------------------------------------------
# The tally counts EVERY section, not the first (`Q-464` half 2, Phase 280)
#
# The defect was in the reader, never the writer: `/claim-task`'s option-C
# writer re-emits a two-section body with both sections intact, and Step 2d
# then took the first match. `## Also fixed` lines per branch is one of the
# three numbers section G judges the tier on, and a first-match reader moves
# it DOWN -- the direction that reads as the tier behaving.
#
# The fixture below is not invented. It is the heading order of the one live
# two-section body in the consumer corpus as of 2026-09-10
# (`tasks/open/FEAT-PRICING-LAUNCH-OFFER.md`), reduced to its shape: the
# `(PR 1)` section comes FIRST and its whole content is an explicit `_(none)_`
# marker, an unrelated `## Filed (PR 1)` section sits between the two, and the
# `(PR 0)` section that carries the actual fix entries comes SECOND. Measured
# against that file, a first-match reader reports 0 lines where the body
# carries 2 -- a 100% undercount on the only body in the corpus that can
# produce one. Two closes have already read that body at a branch tip; they
# did not under-report because the arm did not exist yet (Phase 276). Being
# in `open/` proves nothing either way -- a multi-PR task stays there across
# closes. Next exposure is PR 2 of 4.
# --------------------------------------------------------------------------

# The live body's shape, reduced. Heading ORDER is the load-bearing part.
_TWO_SECTION_BODY = """# FEAT-EXAMPLE

## Test decision (PR 0, 2026-09-08)

- test `tests/test_a.py::test_one` proves the thing.

## Also fixed (PR 1)

_(none)_ — every edit is in the plan's scope; the extraction and the helper are
in-scope design items, not adjacent fixes. Money-path files carry no tier-1 fix by rule.

## Filed (PR 1)

_(none)_ — no adjacent defect surfaced that was not already owned by an open task.

## Also fixed (PR 0)

- `src/thing.py::compute` docstring — its enumeration of roles was stale; corrected
  during the in-scope sweep. Doc-only correction, no test gate.
- `docs/configuration.md` — the row named a default the resolver stopped using.

## Plan

```markdown
The reviewed plan, verbatim. It discusses this very rule, so it quotes the heading:

## Also fixed
- a fabricated line naming `never/touched.py`, which is INSIDE a fence.
```
"""

# ATX indented by up to 3 spaces is still a heading; 4+ is a code block.
_HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.*)$")
# A setext underline: `===` is depth 1, `---` is depth 2. It applies to the line ABOVE.
_SETEXT = re.compile(r"^ {0,3}(=+|-+)\s*$")
_ALSO = re.compile(r"also\s+fixed", re.I)


def _fence_spans(lines: list[str]) -> list[bool]:
    """True for every line inside a fence, tracked the way Step 8's `fence_mark` is.

    A closer uses the same character, is at least as long as the opener, AND carries
    no info string. The first cut of this helper dropped the last clause -- the same
    omission the arm's prose carried -- and it reported a live consumer body as ending
    inside a fence when its fences are balanced: a ```json line nested inside a ```
    fence was read as that fence's closer, inverting the model from there on.

    The round corrected the attribution this docstring used to carry, and **Phase 281
    then made the corrected version stale too** -- which is why this paragraph now names
    no line numbers. The rule is NOT in `fence_mark`, which still only reports that a
    line IS a marker. It used to live inline in `strip_sections`' caller and nowhere
    else, which is what `Q-468` reported; Phase 281 closed that by giving BOTH walkers a
    `fence_closes` predicate, so Step 8 now carries it too. The shape is pinned
    structurally by `tests/test_fence_closer_structure.py` rather than by a line
    citation, because the round walked a substring pin from both the caller and the
    definition.
    """
    inside = [False] * len(lines)
    marker = ""
    for i, ln in enumerate(lines):
        s = ln.strip()
        m = re.match(r"^(`{3,}|~{3,})", s)
        closes = bool(
            m and m.group(1)[0] == marker[:1]
            and len(m.group(1)) >= len(marker)
            and not s.strip(m.group(1)[0])      # no info string
        ) if marker else False
        if not marker and m:
            marker = m.group(1)
            inside[i] = True
            continue
        if marker:
            inside[i] = True
            if closes:
                marker = ""
    return inside


def _heading(lines: list[str], i: int, fenced: list[bool]) -> "tuple[int, str] | None":
    """`(depth, text)` if line *i* is a heading, else None. ATX or setext.

    Both non-ATX shapes were found by the round, and both fail in the OVER-counting
    direction: a terminator model anchored to a column-0 `#` misses them, the section
    over-runs into the next one, and the tally reports the next section's entries too.
    """
    if fenced[i]:
        return None
    m = _HEADING.match(lines[i])
    if m:
        return len(m.group(1)), m.group(2)
    # setext: this line is text and the NEXT line underlines it.
    if i + 1 < len(lines) and not fenced[i + 1] and lines[i].strip():
        u = _SETEXT.match(lines[i + 1])
        if u and not _HEADING.match(lines[i]):
            return (1 if u.group(1)[0] == "=" else 2), lines[i].strip()
    return None


def _is_setext_underline(lines: list[str], i: int, fenced: list[bool]) -> bool:
    """True if line *i* is the underline of a setext heading on line i-1."""
    return (
        i > 0
        and not fenced[i]
        and bool(_SETEXT.match(lines[i]))
        and bool(lines[i - 1].strip())
        and not _HEADING.match(lines[i - 1])
    )


def _sections(body: str, first_only: bool) -> list[list[str]]:
    """Every `also fixed` section outside a fence, or just the first (the defect)."""
    lines = body.split("\n")
    fenced = _fence_spans(lines)
    out: list[list[str]] = []
    for i in range(len(lines)):
        h = _heading(lines, i, fenced)
        if not h or not _ALSO.search(h[1]):
            continue
        depth = h[0]
        start = i + 2 if _is_setext_underline(lines, i + 1, fenced) else i + 1
        content: list[str] = []
        for k in range(start, len(lines)):
            if _is_setext_underline(lines, k, fenced):
                continue          # consumed with its text line below
            nh = _heading(lines, k, fenced)
            if nh and nh[0] <= depth:
                break
            content.append(lines[k])
        out.append(content)
        if first_only:
            break
    return out


def _unterminated(body: str) -> bool:
    """True if the body ends inside a fence -- the shape the arm must REPORT, not guess."""
    lines = body.split("\n")
    marker = ""
    for ln in lines:
        s = ln.strip()
        m = re.match(r"^(`{3,}|~{3,})", s)
        if not marker:
            if m:
                marker = m.group(1)
            continue
        if m and m.group(1)[0] == marker[0] and len(m.group(1)) >= len(marker) \
                and not s.strip(m.group(1)[0]):
            marker = ""
    return bool(marker)


# A top-level list item: `-`, `*`, `+` or `1.`, at column 0..3. NOT a continuation
# line and NOT a nested sub-item -- both belong to the entry above them.
_ITEM = re.compile(r"^ {0,3}(?:[-*+]|\d{1,9}[.)])\s+\S")


def _fix_lines(content: list[str]) -> int:
    """A line is a TOP-LEVEL list item, per the arm's own rule.

    The first cut of this helper was `ln.startswith("- ")`, which disagreed with
    the shipped prose two ways at once on the phase's own live-derived fixture:
    it missed `*`/`+`/numbered entries entirely (an UNDERCOUNT, the direction the
    arm exists to close) and the prose, read literally as "physical line", would
    have over-counted wrapped entries by 2x.

    "Top-level" is relative to the FIRST item in the section, not to column 0: a
    sub-item indented under a column-0 parent sits at indent 2, which any fixed
    `^ {0,3}` test accepts. Continuation lines and nested sub-items belong to the
    entry above them.
    """
    base = None
    n = 0
    for ln in content:
        m = _ITEM.match(ln)
        if not m:
            continue
        indent = len(ln) - len(ln.lstrip())
        if base is None:
            base = indent
        if indent <= base:
            n += 1
    return n


def _tally(body: str, first_only: bool) -> int:
    return sum(_fix_lines(c) for c in _sections(body, first_only))


def test_the_fixture_actually_discriminates() -> None:
    """The anti-vacuity clause, and it is the reason this pair of tests is worth anything.

    Phase 279 shipped a guard that asserted a PROPERTY a quarter of its subject
    satisfied exactly as well as the whole, and nothing would ever have reported
    the difference. So before asserting that the all-sections tally is right, assert
    that a first-match tally is WRONG on this body -- otherwise both counters agree,
    the fixture proves nothing, and the guard below is green over a reverted rule.
    """
    first = _tally(_TWO_SECTION_BODY, first_only=True)
    every = _tally(_TWO_SECTION_BODY, first_only=False)
    assert first != every, (
        "the fixture no longer discriminates: a first-match reader and an "
        "all-sections reader return the same tally over it, so neither guard below "
        "can fail and the rule they exist to pin is unpinned."
    )
    assert (first, every) == (0, 2), (
        f"the live body's measured shape was first-match=0, all-sections=2; this "
        f"fixture now gives {first} and {every}. If the fixture changed on purpose, "
        f"re-derive both numbers and say where from."
    )


def test_the_none_marker_section_contributes_zero_not_its_prose() -> None:
    """The over-count direction, which corrupts the same section-G number.

    The live `(PR 1)` section's whole content is `_(none)_` plus two lines of prose
    explaining why. Counting prose lines would report 3 where the author recorded
    none -- and the tally would then read as the tier doing MORE than it did.
    """
    sections = _sections(_TWO_SECTION_BODY, first_only=False)
    assert len(sections) == 2, f"expected 2 sections in the fixture, got {len(sections)}"
    assert _fix_lines(sections[0]) == 0, (
        "the `_(none)_` section is being counted as carrying fix entries. A line is a "
        "fix entry; an author who considered the question and recorded nothing "
        "contributes zero, not the length of their explanation."
    )
    assert _fix_lines(sections[1]) == 2, "the second section's two fix entries were lost"


def test_the_fenced_quotation_is_counted_by_neither_reader() -> None:
    """The `## Plan` fence quotes the heading, and the arm forbids reading it.

    This is the arm's worst outcome rather than a miscount: a fence-blind reader
    finds a heading that is a QUOTATION, reads the line under it as a record, and
    raises a check-1 finding against `never/touched.py` -- a path the branch
    legitimately never touched. A fabricated finding.
    """
    for content in _sections(_TWO_SECTION_BODY, first_only=False):
        assert not any("never/touched.py" in ln for ln in content), (
            "a fenced `## Also fixed` inside the `## Plan` section was read as a real "
            "section. The plan is held verbatim in a fence and a plan discussing this "
            "rule quotes the heading."
        )


def test_a_subheading_inside_a_section_does_not_terminate_it() -> None:
    """Same-or-shallower, which is the terminator the arm now states.

    The baseline file's own Sysop-side instrument already terminates this way, and
    for the same stated reason: the undercount is the direction that corrupts this
    measurement, so a `####` sub-heading has to stay INSIDE its section.
    """
    body = (
        "## Also fixed\n"
        "- `a.py` — one.\n"
        "\n"
        "#### A sub-heading the author added\n"
        "- `b.py` — two.\n"
        "\n"
        "## Plan\n"
        "- not a fix entry.\n"
    )
    sections = _sections(body, first_only=False)
    assert len(sections) == 1
    assert _fix_lines(sections[0]) == 2, (
        "a `####` sub-heading terminated its parent section, so the entries below it "
        "were lost. The terminator is same-or-shallower depth."
    )


@pytest.mark.parametrize(
    "label,needle",
    [
        ("iterate every section", "Find **every** section under a heading matching"),
        ("do not stop at the first", "do not stop at the first match"),
        ("the terminator is stated", "ends at the next heading of the **same or shallower** depth"),
        ("the checks run over each section", "Run all three over each section you found"),
        ("the bound is judged on the sum", "**Judge the summed set**"),
        ("the tally sums", "sums every section found"),
        ("a two-section branch counts once", "still counts once in the first field"),
        ("a `_(none)_` section is zero", "contributes **zero**"),
    ],
)
def test_the_arm_iterates_rather_than_taking_the_first_match(label: str, needle: str) -> None:
    """`Q-464` half 2. Each needle is a separate way to restore the undercount.

    Reads LIVE PROSE, not the raw slice: the round gutted every rule here and parked
    all eight needles in a superseded-draft blockquote, then in a labelled fence, and
    both passed. A needle in text a reader does not execute disposes of nothing.
    """
    arm = live_prose(
        read(CLOSE),
        "**2‑also. The `## Also fixed` arm",
        "### 2e. Claim-Artifact Report",
        "2-also arm through item 4",
    )
    assert carries(arm, needle), (
        f"the `## Also fixed` arm lost its {label!r} rule. A first-match reader "
        "undercounts `## Also fixed` lines per branch -- fixes per close, the number "
        "the fix-by-default rule is judged on beside net open work -- and under-reads "
        "how much a branch carries for review."
    )


def test_the_step_8_template_says_all_sections() -> None:
    """The template is the line a human actually reads; the prose above it is not.

    Guarded separately because the two can drift: Phase 280 found the prose and the
    template BOTH saying "the section", and fixing only one would leave the operator
    filling in a field whose own text still asks for a single section's count.
    """
    # The round: this asserted the string was somewhere in a 3,000-line file, so
    # reverting the template and parking the phrase in a fence elsewhere passed. Read
    # the template LINE.
    lines = [l for l in read(CLOSE).split("\n") if l.startswith("Also fixed:")]
    assert len(lines) == 1, (
        f"expected exactly one `Also fixed:` report-template line, found {len(lines)}. "
        "Two would let a reader fill in whichever they met first."
    )
    assert "N lines total across ALL its sections" in lines[0], (
        "the Step 8 `Also fixed:` template no longer says the line count spans every "
        f"section. The template is what an operator fills in. Line is: {lines[0]!r}"
    )
    assert "N branches carrying a section" in lines[0], (
        "the template's branch field changed. `N sections found` would restore the "
        "denominator inflation the arm's item 4 exists to prevent."
    )


def test_a_nested_info_string_fence_is_not_read_as_a_closer() -> None:
    """The omission that inverts the fence model, and it fabricates rather than drops.

    Derived from a live consumer body (`tasks/open/FIX-DRAFTER-JSON-PREAMBLE.md`), which
    nests a ```json line inside a ``` fence -- one body in 912, scanned. A reader that
    accepts an info-string line as a closer believes it has LEFT the fence while still
    inside it, and then reads the fence's own remaining lines as real sections. That is
    the fabricated-finding direction, which the arm calls its worst outcome.

    The round refuted this test's original docstring, which said the shipped Step 8
    verifier already carried the rule. At the time it did not -- it closed a fence on
    any same-char marker of sufficient length, info string or not -- and that was filed
    as `Q-468` and **closed by Phase 281**, which gave both of /claim-task's walkers a
    shared `fence_closes` predicate. What survives unchanged is this arm's reason for
    stating the rule itself rather than pointing at another skill: a rule held by
    pointing at someone else's code moves when that code does, which is exactly what
    happened to the two line numbers this paragraph used to carry.
    """
    body = "\n".join([
        "## Context",
        "",
        "```",
        "a fenced example that itself shows a json block:",
        "```json",
        '{"k": 1}',
        "```",                      # <- the REAL closer of the outer fence
        "",
        "## Also fixed",
        "- `src/real.py` — a genuine entry, outside every fence.",
        "",
    ])
    sections = _sections(body, first_only=False)
    assert len(sections) == 1, (
        f"expected exactly 1 real section, got {len(sections)}. An info-string line "
        "read as a closer inverts the model and changes which headings are visible."
    )
    assert _fix_lines(sections[0]) == 1
    assert any("src/real.py" in ln for ln in sections[0])


def test_the_arm_states_the_info_string_clause() -> None:
    """Pinned in the prose, because the prose is what an agent executes here.

    There is no shipped code for this arm -- a human or an agent reads the paragraph
    and builds the parser. A fence rule stated three-quarters correctly produces a
    parser that is wrong on real input, which is exactly what happened when this
    phase's own helper was written from the paragraph as it stood.
    """
    arm = live_prose(
        read(CLOSE),
        "**2‑also. The `## Also fixed` arm",
        "**3. On a clean match",
        "2-also arm",
    )
    assert carries(arm, "carrying no info string"), (
        "the `## Also fixed` arm's fence rule no longer says a closer carries no info "
        "string. Without it a nested ```json line reads as a closer, the reader believes "
        "it has left the fence, and the fence's own contents are reported as a record."
    )


def test_the_tally_paragraph_carries_no_reversal_vocabulary() -> None:
    """Item 4 sits OUTSIDE the arm's reversal slice, and the battery proved it matters.

    `test_the_arm_carries_no_reversal_vocabulary` ends at "**3. On a clean match", so
    the tally paragraph -- where the two summing rules actually live -- had pins and no
    reversal layer. Phase 280's author-side battery walked two mutations through it:
    both kept every pinned needle and added a sentence beside it licensing the
    first-match count ("judging each section's alone is equally valid", "reporting the
    first section's count alone is acceptable when the others are short"). That is
    verbatim the move that walked 38 of 53 mutations through Phase 247's first guards.

    Scoped to its own slice rather than widening the arm's, so a failure names the
    tally rather than the whole step.
    """
    tally = slice_between(
        read(CLOSE),
        "**4. Record outcomes for Step 8.**",
        "### 2e. Claim-Artifact Report",
        "Step 2d item 4 (the tally)",
    )
    assert_no_reversal(
        tally,
        "review-close Step 2d item 4",
        extra=(
            # Both from this phase's own battery. Neither is generic enough for
            # REVERSAL_VOCAB -- they soften THIS rule and would be noise elsewhere.
            "equally valid",
            # `where convenient` was here and the round showed it a genuine false red --
            # it hits ordinary formatting prose ("where convenient, keep the three
            # numbers on one line"). `equally valid` already kills the mutation it was
            # added for, so it is dropped rather than kept with an exemption.
            "the first section's count alone",
            "fold it into the `Test decisions:` line",
        ),
    )


# --------------------------------------------------------------------------
# What the round forced in (Phase 280, lens 1)
# --------------------------------------------------------------------------

def test_a_setext_heading_terminates_a_section() -> None:
    """`Plan` underlined by `---` is a real H2 and the first model could not see it.

    Over-count direction: the section over-ran into `## Plan` and the tally reported
    the plan's bullets as fix entries -- the same section-G number, pushed the other
    way, which is precisely what item 4 argues corrupts the ratio.
    """
    body = "## Also fixed\n- `a.py` — one.\n\nPlan\n----\n- not a fix entry.\n- nor this.\n"
    sections = _sections(body, first_only=False)
    assert len(sections) == 1
    assert _fix_lines(sections[0]) == 1, (
        "a setext `Plan` heading did not terminate the section, so the plan's own "
        "bullets were counted as fix entries."
    )


def test_an_indented_atx_heading_terminates_a_section() -> None:
    """CommonMark allows up to three spaces of indentation; four makes a code block."""
    body = "## Also fixed\n- `a.py` — one.\n\n   ## Plan\n- not a fix entry.\n"
    sections = _sections(body, first_only=False)
    assert _fix_lines(sections[0]) == 1, (
        "an ATX heading indented by three spaces was not recognised, so the section "
        "over-ran. Four or more spaces WOULD be a code block; three is a heading."
    )


@pytest.mark.parametrize("marker,label", [
    ("-", "dash"), ("*", "star"), ("+", "plus"), ("1.", "numbered"),
])
def test_every_list_marker_counts_as_a_fix_entry(marker: str, label: str) -> None:
    """`- ` only was an UNDERCOUNT, the direction this arm exists to close.

    A section written with `*` bullets carries real entries; a reader that knows only
    `-` tallies it as zero and the branch reads as having fixed nothing.
    """
    body = f"## Also fixed\n{marker} `a.py` — one.\n{marker} `b.py` — two.\n\n## Plan\n"
    assert _tally(body, first_only=False) == 2, f"{label} bullets were not counted"


def test_a_wrapped_entry_counts_once_not_per_physical_line() -> None:
    """The over-count the literal reading of "a line" produces on real input.

    The live corpus wraps entries across three and four physical lines. Counting
    physical lines reports 2x on the phase's own fixture.
    """
    body = (
        "## Also fixed\n"
        "- `src/thing.py::compute` docstring — its enumeration of roles was stale;\n"
        "  corrected during the in-scope sweep. Doc-only correction, no test gate,\n"
        "  verified by reading the five call sites.\n"
        "  - a nested sub-item, which belongs to the entry above it.\n"
        "\n## Plan\n"
    )
    assert _tally(body, first_only=False) == 1, (
        "a wrapped entry with a nested sub-item counted as more than one fix."
    )


def test_an_unterminated_fence_is_detectable_rather_than_guessed() -> None:
    """The shape the arm must REPORT. Silence here picks the worst answer by default.

    A reader that stays inside to EOF loses every real section and says nothing,
    because the arm's absence branch is silent by design. /claim-task Step 8 detects
    the same condition and prints a NOTE; the arm now says to surface it.
    """
    body = "## Plan\n\n```\nan example that never closes\n\n## Also fixed\n- `a.py` — real.\n"
    assert _unterminated(body), "the unterminated fence was not detected"
    assert _tally(body, first_only=False) == 0, (
        "control: a fence-tracking reader DOES lose the entries here -- which is why "
        "the arm must report the condition instead of returning a silent zero."
    )
    ok = "## Also fixed\n- `a.py` — real.\n\n## Plan\n\n```\nclosed\n```\n"
    assert not _unterminated(ok), "false positive on a balanced body"


@pytest.mark.parametrize("label,needle,end", [
    ("states the fence rule itself",
     "A fence opens on ``` or `~~~` and closes on a marker using the **same character**", "**3. On a clean match"),
    # Both rows below were re-pointed by Phase 281, when `Q-468` closed. They used to
    # pin two FACTS about the tree at the time -- that Step 8's walker had no
    # info-string check, and that `claim-task/SKILL.md:1395` was the one shipped site
    # carrying the rule. Phase 281 made both false by fixing Step 8, so pinning them
    # verbatim would have forced the arm to keep asserting something untrue. What the
    # reviewer actually forced in was the DURABLE half of each -- do not hold this rule
    # by pointing at another skill, and do name where the rule lives -- so that is what
    # is pinned now. This is a re-point, not a softening: a fix that deleted either
    # sentence outright still reddens.
    ("retracts the Step 8 pointer",
     "a rule held only by pointing at another skill's code moves when that code does",
     "**3. On a clean match"),
    ("names where the rule lives",
     "delegate the closer decision to one `fence_closes` predicate per block",
     "**3. On a clean match"),
    ("reports an unterminated fence", "unbalanced fences in", "**3. On a clean match"),
    ("covers setext and indented ATX", "a line of text underlined by `===`", "**3. On a clean match"),
    # The count rule lives in item 4, which is PAST the arm's slice end. Sliced to 2e
    # instead of widening the arm's own slice, so a failure still names where it looked.
    ("counts items, not physical lines",
     "**A line is a list ITEM, not a physical line**", "### 2e. Claim-Artifact Report"),
    ("accepts every list marker", "`-`, `*`, `+`, or `1.`", "### 2e. Claim-Artifact Report"),
])
def test_the_arm_carries_what_the_round_forced_in(label: str, needle: str, end: str) -> None:
    arm = live_prose(
        read(CLOSE),
        "**2‑also. The `## Also fixed` arm",
        end,
        "2-also arm",
    )
    assert carries(arm, needle), (
        f"the `## Also fixed` arm lost its {label!r} rule. Every one of these was "
        "forced in by an independent reviewer that executed the arm's instructions "
        "rather than reading them; each has a demonstrated wrong answer behind it."
    )


def test_the_arm_no_longer_claims_step_8_gets_fences_right() -> None:
    """The false claim this phase shipped, pinned so it cannot come back.

    The first cut said "the shipped `fence_mark` gets it right; only this summary of
    it was short". Both halves were false: the rule is not in `fence_mark`, and Step
    8's walker does not carry it anywhere. The claim was the phase's stated reason for
    not fixing a real defect in a shipped gate.
    """
    text = read(CLOSE)
    assert "the shipped `fence_mark` gets it right" not in text, (
        "the refuted claim is back. `fence_mark` reports only that a line IS a marker; "
        "the closer decision -- same character, at least as long, AND no info string -- "
        "lives in `fence_closes`, one copy per shipped block, pinned structurally by "
        "tests/test_fence_closer_structure.py. This was `Q-468`, closed by Phase 281."
    )
    assert "Track fences the way `/claim-task`'s Step 8 verifier does" not in text, (
        "the arm points at Step 8's fence model again. Following it reproduces the "
        "info-string defect this arm exists to avoid."
    )


def test_the_disposition_bullets_carry_no_reversal_vocabulary() -> None:
    """The un-guarded window the round found BETWEEN the two reversal slices.

    `test_the_arm_carries_no_reversal_vocabulary` ends at `**3. On a clean match`;
    `test_the_tally_paragraph_carries_no_reversal_vocabulary` starts at `**4. Record
    outcomes`. Item 3 and the five disposition bullets sit between them, covered by
    neither -- and the round's M03 landed exactly there: every pin intact, plus "the
    sections are duplicates of one another in every case observed, so counting the
    first alone is the reading to use". That sentence reverses the whole arm from a
    position no guard was looking at.
    """
    block = slice_between(
        read(CLOSE),
        "**3. On a clean match",
        "**4. Record outcomes for Step 8.**",
        "Step 2d item 3 + the disposition bullets",
    )
    assert_no_reversal(
        block,
        "review-close Step 2d item 3 + dispositions",
        exempt=(
            # Shipped text: the fourth disposition exists precisely to say nothing was owed.
            "The branch stays approved and **nothing is waived**",
        ),
        extra=(
            "duplicates of one another",
            "counting the first alone",
            "the first section alone",
            "a first-match reading",
            "either reading serves",
        ),
    )


_ARM_REPUDIATION = (
    "is overstated", "that was wrong", "was too strict", "no longer holds",
    "remains the right instruction", "superseded", "that claim is",
)


@pytest.mark.parametrize("label,needle", [
    ("do not hold the rule by pointing at another skill",
     "a rule held only by pointing at another skill's code moves when that code does"),
    ("name where the rule lives",
     "delegate the closer decision to one `fence_closes` predicate per block"),
])
def test_the_re_pointed_rows_are_not_quoted_only_to_be_repudiated(label: str, needle: str) -> None:
    """Round lens 1, MEDIUM 3 — the companion to the presence rows above.

    Phase 281 re-pointed two of those rows onto the durable half of each rule and recorded
    that as "a re-point, not a softening". The lens then walked both by keeping the needles
    and inverting the sentence around them: *"That remains the right instruction, and the
    claim that «a rule held only by pointing at another skill's code moves when that code
    does» is overstated — follow Step 8's walker, which is authoritative."* Both needles
    present; deleting one outright was the only mutation killed.

    Substring presence is a **reversion** guard: it proves the text is wired to the file,
    not that the file asserts it. This row reads the sentence the needle sits in, which is
    where the reversal lives. Same fix as `/auto-build`'s verdict arm, same round.
    """
    arm = live_prose(read(CLOSE), "**2‑also. The `## Also fixed` arm", "**3. On a clean match",
                     "2-also arm")
    # `Q-495`: tolerant, and it names the needle when it moves. `str.index` raised a bare
    # `ValueError("substring not found")` when the shipped sentence was re-wrapped.
    m = locate(arm, needle)
    i = m.start()
    start = max(arm.rfind(". ", 0, i), arm.rfind("\n\n", 0, i)) + 1
    end = arm.find(". ", m.end())
    sentence = arm[start:end if end != -1 else len(arm)].lower()
    found = [v for v in _ARM_REPUDIATION if v in sentence]
    assert not found, (
        f"the `## Also fixed` arm still contains the {label!r} needle, but the sentence "
        f"carrying it repudiates it ({found!r}):\n\n  {sentence.strip()[:400]}\n\n"
        "A rule quoted only to be overturned is not a rule."
    )


# --------------------------------------------------------------------------
# Verbatim pins over the decided text (Phase 323's round)
# --------------------------------------------------------------------------
#
# The round's guards lens walked 39 of 50 mutations through the semantic guards above.
# Nearly all of them were one move: keep every pinned phrase, and widen the rule with a
# clause or a sentence in new words ("…, CI configuration, dependency manifests, and auth",
# "Drop it as well when a fix would take more than an hour"). A phrase guard cannot see
# that, and `_reversal`'s docstring records 25 of 25 out-of-vocabulary softenings surviving
# the same way. The rule text here is Wade's decision, stated at a dozen sites. So each span
# is pinned whole: its whitespace-normalized SHA-256 must equal the one recorded below. Any
# edit, including a correct one, fails until the hash is updated in the same commit. That
# cost is the point: an edit to a ratified rule should be visible in review, not silent.
# Normalization absorbs re-wraps, `N)` for `N.`, and `*`/`+` for `-` list markers, which
# the lens showed are legitimate rewrites a raw pin would false-kill.
#
# `_pin_norm`, `_pin_span` and `_pin_liveness` are shared with
# `test_review_loop_decided_text.py` and `test_review_close_smoke_decided_text.py`, so a
# change here re-derives every hash in all three modules; `test_pin_normalizer.py` holds
# the controls for all of them.

import hashlib  # noqa: E402

from _prose_guard_helpers import _fence_state  # noqa: E402

_WS = re.compile(r"\s+")
# A list marker is followed by a space, a tab, or the end of the line (CommonMark 5.2), so
# `(Step 8),` wrapped to a line start is prose, not an item.
_PIN_MARKER = re.compile(r"^([-+*]|\d{1,9}[.)])(?=[ \t]|$)")
_PIN_HEADING = re.compile(r"^#{1,6}(?=[ \t]|$)")
# What may precede an anchor on its line and still be layout: indentation, a quote prefix,
# a list marker.
_PIN_LEAD = re.compile(r"^[ \t]*(?:>[ \t]?)*[ \t]*(?:(?:[-+*]|\d{1,9}[.)])(?:[ \t]+|$))?$")
_PIN_LAYOUT = re.compile(r"[ \t]*(?:>[ \t]?)*[ \t]*(?:(?:[-+*]|\d{1,9}[.)])[ \t]+)?")


def _pin_quote(body: str) -> tuple[int, int, str]:
    """(blockquote depth, indentation inside the quote, the rest) of a de-indented line."""
    depth, rest = 0, body
    while rest.startswith(">"):
        depth += 1
        rest = rest[1:]
        if rest.startswith(" "):
            rest = rest[1:]
        nxt = rest.lstrip(" ")
        if nxt.startswith(">") and len(rest) - len(nxt) <= 3:
            rest = nxt
    inner = rest.lstrip(" ")
    return depth, len(rest) - len(inner), inner


def _pin_lines(lines: list[str]) -> list[tuple[str, str]]:
    """(kind, record) per line; kind is `blank`, `fence`, `start` or `cont`.

    A `start` line opens a block, so its indentation is structure and is recorded; a `cont`
    line continues a paragraph, where a re-wrap may move it, so only its words are. Tabs
    count to CommonMark's tab stop of 4. Every line of a fenced block, its opener and closer
    included, is recorded whole: a closer moved out of its list item re-fences the rest of
    the document. A line opens a block after a blank, a fence or a heading; as a list item
    with content, a heading, a table row or an HTML comment; or when it deepens a quote.
    """
    fenced = [f for _, f in _fence_state(lines)]
    out: list[tuple[str, str]] = []
    after_para, quote = False, 0
    for i, raw in enumerate(lines):
        line = raw.expandtabs(4)
        body = line.lstrip(" ")
        indent = len(line) - len(body)
        if fenced[i]:
            out.append(("fence", "{}|{}".format(indent, _WS.sub(" ", body.strip()))))
            after_para = False
            continue
        if not body.strip():
            out.append(("blank", ""))
            after_para = False
            continue
        depth, inner_indent, inner = _pin_quote(body)
        inner = inner.rstrip()
        if not inner:
            # A bare `>` is a blank line inside the quote: it ends the paragraph.
            out.append(("start", "{}|{}|0|".format(indent, depth)))
            after_para, quote = False, depth
            continue
        mark = _PIN_MARKER.match(inner)
        rest = inner[mark.end():] if mark else ""
        item = bool(mark and rest.strip())
        closed = _PIN_HEADING.match(inner) or inner.startswith(("|", "<!--"))
        if after_para and not (item or closed or depth > quote):
            out.append(("cont", _WS.sub(" ", inner)))
            continue
        gap = ""
        if mark:
            marker = mark.group(1)
            marker = "-" if marker in "-+*" else marker[:-1] + "."
            # The gap after the marker sets the item's content column, which decides whether
            # a child block below is a paragraph or code; five or more opens code at once.
            gap = str(len(rest) - len(rest.lstrip(" ")))
            inner = marker + " " + rest.strip()
        record = "{}|{}|{}|{}{}".format(indent, depth, inner_indent, gap, _WS.sub(" ", inner))
        out.append(("start", record))
        after_para, quote = not closed, depth
    return out


def _pin_norm(text: str) -> str:
    """Whitespace-normalized, but structure-preserving.

    Each block start keeps its own indentation (and quote depth), each fenced line is kept
    whole, and only paragraph continuation lines are folded into the line above -- which is
    all a re-wrap changes. A removed blank line between two paragraphs is structure too.
    """
    out = []
    for kind, record in _pin_lines(text.split("\n")):
        if kind == "start":
            out.append("\n" + record)
        elif kind == "fence":
            out.append("\nF" + record)
        elif kind == "cont":
            out.append(" " + record)
    return "".join(out).strip()


def _pin_hash(text: str) -> str:
    return hashlib.sha256(_pin_norm(text).encode("utf-8")).hexdigest()[:16]


# A trailing block of its own, so it cannot change how the span's first line parses.
_PIN_INSIDE = "\u2026 span starts inside a paragraph"


# A moved program is appended to its span as a fenced block, never raw: `_pin_norm` keeps a
# fenced line whole, but reads raw program lines as paragraph continuations and folds away
# their indentation, so a dedent that changes what the program does kept the hash (Phase
# 387's round: 111 of close_check.py's 114 indented lines). The fence is longer than any
# fence a program could hold, so no program line can close it.
_PROGRAM_FENCE = "`" * 10


def _pin_program(program: str) -> str:
    assert _PROGRAM_FENCE not in program, "a pinned program holds the fence that wraps it"
    return "\n\n" + _PROGRAM_FENCE + "python\n" + program.rstrip("\n") + "\n" + _PROGRAM_FENCE + "\n"


def _pin_span(path: Path, text: str, at: int, span: str) -> str:
    """What a pin hashes: *span*, sliced from *text* at offset *at*, with the context a
    slice drops put back.

    * The first line's lead (indentation, quote prefix, list marker) is restored when that
      line opens a block: indenting it four spaces makes a code block (Phase 328's P5).
    * An anchor inside a paragraph, where a re-wrap may move it, gets the layout of the
      line that opened the paragraph instead: indenting that line makes the whole
      paragraph code. It is also marked as inside, so a span that opened a paragraph and
      is joined to the one above (its blank line deleted) moves the pin.
    * A span that starts inside a fence carries the fence's opener line, so its closer
      reads as a closer and removing the fence moves the hash.
    * A last line that is only the next item's marker is dropped, so a swap there is legal.

    HTML files get the slice alone: indentation and fences mean nothing there.
    """
    if path.suffix != ".md":
        return span
    tail = span[span.rfind("\n") + 1:]
    if tail.strip() and _PIN_LEAD.match(tail):
        span = span[:len(span) - len(tail)]
    lines = text.split("\n")
    ln = text.count("\n", 0, at)
    lead = text[text.rfind("\n", 0, at) + 1:at]
    kinds = _pin_lines(lines[:ln + 1])
    kind = kinds[ln][0]
    if _PIN_LEAD.match(lead) and kind != "cont":
        span = lead + span
    else:
        # The anchor sits inside a paragraph (or a code line): the span starts with the
        # layout of the line that opened that block, which is what a re-indent changes.
        # The mark says so: deleting the blank line above a span that opens a paragraph
        # makes it a continuation of the paragraph above, and that must move the pin.
        j = ln
        while j > 0 and kinds[j][0] == "cont":
            j -= 1
        span = _PIN_LAYOUT.match(lines[j]).group(0) + span + "\n\n" + _PIN_INSIDE
    opener = _pin_opener(lines, ln) if kind == "fence" else None
    if opener is not None:
        span = lines[opener] + "\n" + span
    return span


def _pin_opener(lines: list[str], ln: int) -> int | None:
    """The index of the opener of the fence line *ln* sits inside, or None.

    `_fence_state` marks an opener, its body and its closer alike, so a blank line is
    woven in after each line: its state says whether a fence is still open after that line.
    """
    woven = [x for line in lines[:ln] for x in (line, "")]
    open_after = [f for i, f in _fence_state(woven) if i % 2]
    if not open_after or not open_after[-1]:
        return None
    j = len(open_after) - 1
    while j > 0 and open_after[j - 1]:
        j -= 1
    return j


def _comment_open(before: str, markdown: bool) -> bool:
    """Is an HTML comment open at the end of *before*? Read in order, not by counting.

    Phase 335's round (lens 5, G1) disabled a whole pinned block with `<!-- retired` before it
    and `-->` after it, balanced by a literal `` `-->` `` in prose earlier in the file: the
    counts matched, so the span read as live. In markdown a code span is literal text, never a
    comment delimiter, so code spans (and fences, whose backtick runs pair the same way) are
    removed first; then the delimiters are walked in order.
    """
    t = before
    if markdown:
        lines = before.split("\n")
        fenced = dict(_fence_state(lines))
        t = "\n".join(l for n, l in enumerate(lines) if not fenced.get(n, False))
        # A code span never crosses a blank line: an unmatched backtick earlier in the file must
        # not pair with a run past the comment and swallow it (the first cut of this fix did).
        t = re.sub(r"(`+)(?:(?!\1)(?!\n[ \t]*\n)[^`]|`(?!\1))*?\1", "", t, flags=re.S)
    open_, i = False, 0
    while True:
        j = t.find("-->" if open_ else "<!--", i)
        if j < 0:
            return open_
        open_, i = not open_, j + (3 if open_ else 4)


def _pin_liveness(path: Path, text: str, at: int, fenced_ok: bool) -> str | None:
    """Why a span a reader should meet is not live, or None.

    A wrapper outside the anchors keeps every hash: an HTML comment opened before the span,
    or (in markdown) a fence around a span that is not a template. *fenced_ok* marks a
    span that belongs inside its fence; it is checked both ways, so a stale mark fails too.
    """
    before = text[:at]
    # Either reading. The count is the conservative one a fenced prompt needs (a `<!--` pasted
    # into an agent's prompt is not "literal" to the agent); the in-order scan is the one a
    # balanced decoy cannot fool. Neither is sufficient alone.
    if before.count("<!--") != before.count("-->") or _comment_open(before, path.suffix == ".md"):
        return "sits inside an HTML comment"
    if path.suffix != ".md":
        return None
    ln = text.count("\n", 0, at)
    inside = dict(_fence_state(text.split("\n")[:ln + 1])).get(ln, False)
    if inside and not fenced_ok:
        return "sits inside a fenced block"
    if fenced_ok and not inside:
        return "is marked as fenced but is not; drop the mark"
    return None


WORKFLOW_HTML = REPO_ROOT / "docs" / "workflow.html"

def _pin_quoted(phrase: str) -> re.Pattern:
    """An anchor for a phrase inside a blockquote: its words may re-wrap onto a new `> `
    line, which `anchor()` refuses on purpose (its docstring: a site that needs it says so).
    The phrase carries no `>`; `_pin_span` restores the quote prefix as the line's lead."""
    gap = r"(?:[ \t]*\n[ \t]{0,3}(?:>[ \t]?)+[ \t]*|[ \t]+)"
    return re.compile(gap.join(re.escape(word) for word in phrase.split()))


# label: (path, start, end, maintainer_side)
PINNED_SPANS = {
    # Anchors here carry no list marker: `_pin_span` restores a marker lead and drops a
    # trailing one, so a `N.`/`N)` or `-`/`*` swap keeps both the slice and the hash.
    "claim-task rule block": (CLAIM, RULE_BLOCKS["claim-task"][1], "**Persist the `## Test decision`**", False),
    "auto-build rule block": (BUILD, RULE_BLOCKS["auto-build"][1], RULE_BLOCKS["auto-build"][2], False),
    "document-work rule block": (DOCWORK, RULE_BLOCKS["document-work"][1], RULE_BLOCKS["document-work"][2], False),
    # Phase 566's round (lens A, M05): the only text that carries a review batch's `UNRUN CHECK:`
    # to `/document-work` sat under no pin.
    "claim-task Step 8 executor notes": (CLAIM, "**Then print any `IGNORED-REF:` lines", "**Then report the questions the executor filed.**", False),
    "claim-task Step 8 report": (CLAIM, "**Then report the questions the executor filed.**", "\n\nThen:\n", False),
    # Phase 345 (`Q-593`): Step 8's ask, on Wade's four answers of 2026-09-29.
    "claim-task Step 8 ask gate": (CLAIM, "**Then ask them: run Step 8b", "\n\nThen:\n", False),
    "claim-task Step 8b ask": (CLAIM, "Step 8 sends a run here on option A", "Then run the block again with one pair", False),
    "claim-task Step 8b leave rule": (CLAIM, "Then run the block again with one pair", "**If the record exits non-zero", False),
    "claim-task Step 8c spawn arms": (CLAIM, "**`SPAWN=no`**: go back to Step 8's report.", "**START OF ANSWERS ADDENDUM**", False),
    "claim-task Step 8c addendum": (CLAIM, "**START OF ANSWERS ADDENDUM**", "**END OF ANSWERS ADDENDUM**", False),
    "claim-task Step 8c outcomes": (CLAIM, "**`EXECUTED`**: re-run Step 8's", "Every arm but `BLOCKED` then returns", False),
    # Round 1 of Phase 345 (guards lens): every prose site outside a pin walked.
    "claim-task Step 8c read": (CLAIM, "When it returns, read `sysop/runtime/subagent-envelopes/<CLAIM_ID>.answers.json`", "Then record the outcome:", False),
    "claim-task 7-pre answers rows": (CLAIM, "| `classification.md` reads `verdict: BLOCKED` | **7c** |", "| `plan-only.md` present |", False),
    "claim-task auto-mode chaining": (CLAIM, "**Auto-mode chaining.**", "**On `STATUS: BLOCKED`**", False),
    "claim-task 7c park callers": (CLAIM, "**If any finding is `blocker` — park. Do not spawn the executor.**", "supplies its own `<PARK_REASON>`:", False),
    "claim-task hard constraints": (CLAIM, "Do **NOT** invoke the Agent tool — this run is a leaf", "### Required final-message format", False),
    "claim-task record item": (CLAIM, "**Persist the `## Test decision`**", "**Post-fix convention verification", False),
    "claim-task stranded probe": (CLAIM, "# The pathspec stays exactly `tasks/`.", "**An untracked body is not `STRANDED`", False),
    "auto-build record item": (BUILD, "3\u2011record. **Persist the `## Test decision`**", "**Post-fix convention verification", False),
    # Phase 371 (`Q-661`): Wade's answer of 2026-10-10, an `UNREADABLE` record fails the task.
    # Its round's guard lens walked 14 of 21 defect rows past the guards, each an edit to this paragraph.
    "auto-build 1-record outcomes": (BUILD, "**On `MISSING` or `TEMPLATE` (exit 1), this task's Step 8 status becomes `FAILED`**",
                                     "**Do not write the record yourself from `PLAN_TEXT[<TASK_ID>]`.**", False),
    "document-work carve-out": (DOCWORK, "**Do NOT** modify `PROJECT_STATUS.md`", "**Before filing one, fix it if you can", False),
    "add-task never-does": (ADDTASK, "## What this skill never does", "## Permissions", False),
    "tasks README skills table": (TASKS_README, "| Skill | Reads | Writes |", "## Rules", False),
    # Phase 505 (`Q-628`, Wade 2026-11-25): an executor that ran a manual smoke records it in the
    # body, never only in the run directory Step 4c deletes; the reaper was left unchanged, so
    # these two items and the schema section are the whole fix.
    "claim-task 7e smoke record": (CLAIM, "**If you ran the task's manual smoke procedure, record it in the body",
                                   "**Commit** — a SINGLE commit", False),
    "auto-build 7c smoke record": (BUILD, "**If you ran the task's manual smoke procedure, record it in the body",
                                   "**Invoke `/document-work --non-interactive`**", False),
    "schema smoke result": (SCHEMA, "### Smoke result", "**Optional, and written by exactly one thing:**", False),
    "review-close REFERENCE ledger note": (REPO_ROOT / "core" / "skills" / "review-close" / "REFERENCE.md",
                                           "### The retired notes ledger's conflict bullet", "## Step 4a-fix — provenance", False),
    "WORKFLOW 2-also bullet": (WORKFLOW, "Verify any **`## Also fixed` record**", "Verify the recorded **test decision**", False),
    "monograph tier-3 paragraph": (WORKFLOW_HTML, "Tier 3 then needed a bar of its own", "</p>", False),
    "auto-build hard constraints": (BUILD, "Do **NOT** invoke the Agent tool — the orchestrator has already done", "### Required final-message format", False),
    # Phase 357's round (lens B) reversed check 1 and the `2‑after` read from items 3 and 4,
    # past the old end anchor, with every guard green; the span now runs to the next step.
    "review-close 2-also arm": (CLOSE, "**2\u2011also. The `## Also fixed` arm.**", "### 2e. Claim-Artifact Report", False),
    # Phase 425's round (lens B, M1): the span runs on over the index section, its exits and the
    # body-file rule, which no pin covered once the arm's digest was re-made.
    "review-close shared-append section": (CLOSE, "Three tracked files are appended to across branches",
                                           "Then **gate what is staged**", False),
    # Phase 388 (`Q-409` P2): the arm receipt and its pilot arm, on Wade's answers of 2026-10-19.
    # Phase 393 (`Q-409` P4b): `begin` moved out of Step 1-pre to its own section.
    "review-close receipt begin": (CLOSE, "## Open the close's arm receipt",
                                   "## `--prepare` and `--resume <run-id>`", False),
    # Phase 393's round (lens B): the `pr` stub sat after the `4d-direct` marker, outside every
    # span, and "Skip this arm", a wrong file and a dropped `--request-review` clause all passed;
    # so did deleting the arm's own stop for `--request-review`, which predates the phase.
    "review-close 4d pr stub": (CLOSE, "#### `pr` policy", "**First, record that this arm loaded**", False),
    "review-close 4d-pr request-review stop": (CLOSE, "**Under `--request-review`, stop here**",
                                               "**Step 2 — wait for checks, merge, then gate on PR *state*.**", False),
    "review-close 4-pre policy command": (CLOSE, "run this from the main checkout's top level, with the close id `begin` printed written out:",
                                          "Two values; **default `direct`**", False),
    # Phase 415 (`Q-409` P5): Step 4-pre's `pr` shapes moved to `steps/4-pre-pr.md`. Two spans tile
    # the step from the policy bullets to Step 4a, so no rule in it sits between pins (its round's
    # lens B: the policy bullets, conditions 1-5 with the skip sentence, the integration branch's
    # paragraph and comments and the HARD RULE's pattern were all editable unseen). The first runs
    # through the stub into the arm's header; the second through the arm and the branch guard.
    "review-close 4-pre pr stub": (CLOSE, "Two values; **default `direct`**",
                                   "**PR-reuse probe (run first).**", False),
    "review-close 4-pre pr shapes and branch guard": (CLOSE, "**PR-reuse probe (run first).**",
                                                      "### 4a. Merge Approved Feature Branches", False),
    "review-close 4d arm and stub": (CLOSE, "How the assembled work reaches `main` depends on the merge policy from Step 4-pre. Run,",
                                     "Once all merges and doc consolidation are complete", False),
    # Phase 418 (`Q-409` P5): Step 4b's non-empty set moved to `steps/4b-batches.md`. Step 4b was
    # under no pin before; one span runs from its heading to Step 4c's, through the stub and the
    # spliced arm, so no rule in the step sits between pins (Phase 416's lesson).
    "review-close step 4b": (CLOSE, "### 4b. Close Merged Batches",
                             "### 4c. Consolidate Pending Documentation", False),
    "review-close 4a conflicts and stub": (CLOSE, "If the merge conflicts, **route by which file conflicted**",
                                           "Three tracked files are appended to across branches", False),
    "review-close Step 8 arm check": (CLOSE, "**Fill `Arms:` from the arm receipt**",
                                      "If `$ARGUMENTS` contains `--prepare` or `--resume`, the section", False),
    "schema Also fixed": (SCHEMA, "### Also fixed", "### User ops", False),
    "tasks README ledger": (TASKS_README, "## The notes ledger (`notes.md`) — retired", "## Migrating from `product_roadmap.md`", False),
    "add-task dedup": (ADDTASK, "## Step 2 — Dedup", "## Step 3 — Draft", False),
    "WORKFLOW step 10 rule": (WORKFLOW, "applies the **fix-by-default rule**", ", persists the `## Test decision`", False),
    "GUIDE rule paragraph": (GUIDE, "**Fix it in the branch — that is the default.**", "**Record the test decision.**", False),
    "auto-judge reconciliation": (JUDGE, "**This is narrower than the fix-by-default rule", "</if>", False),
    "auto-fix reconciliation": (FIX, "These limits are **tighter than the fix-by-default rule", "**Report format**", False),
    "monograph addendum": (WORKFLOW_HTML, "<strong>Addendum (2026-09-23).</strong>", "</p>", False),
    "CLAUDE.md conventions": (CLAUDE_MD, "## Conventions for working in this repo", "## Things NOT to do", True),
    # Phase 328 (`Q-459`): the close-time extension of the same rule, decided by Wade's three
    # menu answers of 2026-09-24. Its round walked 23 meaning-changing rewordings through the
    # structural predicates in `test_review_close_fix_at_close.py`; a hash sees every one.
    "review-close 4a-fix step": (CLOSE, "### 4a-fix. Fix the Close's Notes", "### 4a-post. Verify the Merged Tree", False),
    # Phase 397 (`Q-409` P5): Step 3b's two exit arms, on Wade's answers of 2026-10-20. Each
    # span runs from its stub's exit-0 lead through the arm spliced at its marker.
    "review-close 3b collect-exit stub": (CLOSE, "**Exit 0: go on to (b).**", "b. **ONLY WHEN `SHAPE=worktree`**", False),
    "review-close 3b rollback stub": (CLOSE, "**Exit 0: the worktree is removed; go on to item 2.**", "**2. Remove the workspace", False),
    "review-close 2b NOTES block": (CLOSE, "     Then, whatever the verdict:", "     Be thorough.", False),
    # Phase 482 (`Q-735`, Wade 2026-11-09): the file arm pages and asks for the `READ:` receipt.
    "review-close 2b receipt read rule": (CLOSE, "     Your file tool may refuse a file this size", "     ## Instructions", False),
    "review-close 2b notes collect": (CLOSE, "Collect all verdicts **and every `NOTES:` line**", "**Record outcomes for Step 8.** Tally", False),
    # Item 4's lead is inside the span on purpose: round 2 planted "a fix commit is never the
    # failure; keep it" there, outside a span that began at the arm.
    "review-close 4a-post fix arm": (CLOSE, "**On failure, stop — unless the failure is one this close inherited", "   **The inherited-failure arm fires", False),
    # Phase 419's round (lens B): item 3's `TIMEOUT` blockquote (from the paragraph before it, since a
    # blockquote re-wrap splits any anchor inside it) and 3a's dispositions, which the
    # 4a-post stub restates (a `TIMEOUT` loads the arm; 3a's could-not-run and absent-script
    # arms continue). Both sat under no pin, so either side of that agreement could move alone.
    "review-close 4a-post timeout": (CLOSE, "**Zero commands on a doc-only assembled diff is a different case", "3a. **Run the Sysop pre-scan on the merged tree**", False),
    "review-close 4a-post 3a dispositions": (CLOSE, "**Four dispositions, and only one is a stop:**", "**De-duplication — does any resolved command REACH", False),
    "review-close 4d filing pointer": (CLOSE, "**First, file the notes `4a-fix` routed to a task**", "How the assembled work reaches `main`", False),
    "review-close 4a PR-reuse lead": (CLOSE, "**Skip this step entirely under the Step 4-pre PR-reuse shape**", "For each approved feature branch (oldest first)", False),
    "review-close Step 8 close notes": (CLOSE, "Close notes:   <N collected", "Orchestrator artifacts:", False),
    "review-close 2b twin substitutions": (CLOSE, "The prompt is step 3's, with four substitutions", "Everything else is carried verbatim", False),
    "WORKFLOW 5a item": (WORKFLOW, "5a. **Fix the close's notes**", "\n5b. **Run verification", False),
    # Phase 335 (`Q-570`): Wade's pick, the per-agent scratch directory. Its round's guard lens
    # walked 18 of 40 softenings through the prose predicates in `test_reviewer_scratch_dirs.py`
    # ("make it once for the close and write that one `$SCRATCH` into every prompt", with the
    # bold "is one per agent too" kept). Each span runs from its opener to the next lead.
    # Phase 496 (`Q-485` leg 3, Wade's answer of 2026-11-18): every target's diff by retrieval.
    # Phase 496's round (lens A): the prompt's `## Diff` block was pinned only by substrings
    # and the core budget; a same-size softening with a fallback form survived every guard.
    "review-close 2b prompt diff block": (CLOSE, "<the target's `--stat` summary, then step 1's retrieval command",
                                          "## Time skew — the diff is a point in time", False),
    "review-close 2b diff by retrieval": (CLOSE, "**Hand every agent its diff by retrieval, never by paste",
                                          "**Capture the primary-tree baseline", False),
    "review-close 2b placement": (CLOSE, "**Create each reviewer's checkout AT the target's commit",
                                  "   Then spawn an Agent with:", False),
    "review-close 2b write clause": (CLOSE, "     Do NOT create new files either",
                                     "3b. **Spawn the security twin", False),
    "review-close 2b twin spawn": (CLOSE, "Spawn one Agent per surviving target",
                                   "The prompt is step 3's, with four substitutions", False),
    # Phase 394 (`Q-667`): both verdict lookups, on Wade's 2026-10-20 answers (both gates), each
    # before anything is read for the target (its round 2).
    "review-close 2b lookup": (CLOSE, "**First, look up a recorded verdict for the target",
                               "**The set is every section the measurement below prints**", False),
    "review-close 2b twin lookup": (CLOSE, "**First, look up the target's security verdict",
                                    "**Gate and copy — spawn only when the map's globs reach this target", False),
    # Phase 395 (`Q-666`): the security copy's cut, on Wade's 2026-10-20 answers: drop only a
    # section whose globs are all concrete and miss the diff, keep every placeholder section,
    # hand the agent the left-out headings and the full copy; one matcher for gate and copy;
    # the arm measures the cut copy; an uncomputed gate stops.
    "review-close 2b twin gate and copy": (CLOSE, "**Gate and copy — spawn only when the map's globs reach this target",
                                           "See `REFERENCE.md` § *Step 2b — the security copy*.", False),
    # Phase 406 (`Q-409` P5, Step 2b): each arm's stub and its text, from the sentence that
    # routes to the stub, on Wade's answers of 2026-10-21. Phase 403's round found a stub under
    # no pin; none of these three runs was pinned at base either. Spliced, each span runs on
    # through its step file.
    "review-close 2b no-conventions stub and arm": (CLOSE, "**Exit 1: stop and show its output.** A script older than this step",
                                                    "**At or below 10,000, paste it into every prompt**", False),
    # The twin's stub sits between the gate's exits and the spawn its `SPAWN` routes to.
    "review-close 2b twin-spawn stub": (CLOSE, "**Do NOT capture a second baseline.**",
                                        "Spawn one Agent per surviving target", False),
    # Its battery (F09): the twin's verbatim carry and its `BLOCKED` authority sat under no pin
    # at base, and the move carried the hole into the arm.
    "review-close 2b twin carry and authority": (CLOSE, "Everything else is carried verbatim, and the two",
                                                 "**Under `--prepare`, a `VERDICT: BLOCKED` in item 4", False),
    "review-close 2b leak stub and arm": (CLOSE, _pin_quoted("After that, and after step 4 collects the verdicts, assert all five are clean"),
                                          _pin_quoted("**If your harness offers no `isolation` parameter"), False),
    # Its round 1 (lens B) inverted every restatement of the rule outside `SKILL.md` silently, and
    # its round 2 (lens B) the rest of the section and the docstring's exit table: whole spans now.
    # Phase 534 (`Q-333`, Wade's eight answers of 2026-12-12): the stub and the `2b-fix` arm it loads.
    "review-close 2b-fix stub and arm": (CLOSE, "**Then settle each target step 4 found `VERDICT: BLOCKED` or void, if there is one.**",
                                         "### 2c.", False),
    "review-close REFERENCE security copy": (REPO_ROOT / "core" / "skills" / "review-close" / "REFERENCE.md",
                                             "## Step 2b — the security copy", "## Step 2b — the diff by retrieval", False),
    "security_map_filter docstring rule": (REPO_ROOT / "core" / "companion" / "scripts" / "security_map_filter.py",
                                           "**The gate reads leniently.**", "import hashlib", False),
    "WORKFLOW security_map_filter row": (WORKFLOW, "| `security_map_filter.py <TARGET> <DEFAULT_BRANCH>` |",
                                         "| `claim_artifacts.py", False),
    "adversarial-review scratch bullet": (REPO_ROOT / "core" / "skills" / "_shared" / "adversarial-review.md",
                                          "**Give each concurrent reviewer its own `TMPDIR`.**",
                                          "**Why this is a rule here and not a caveat below.**", False),
    # Phase 347 (`Q-618`), on Wade's answer of 2026-09-30: keep the rule to the spawner, pin it.
    # Its round deleted and inverted it with every column green.
    "adversarial-review heavy-job rule": (REPO_ROOT / "core" / "skills" / "_shared" / "adversarial-review.md",
                                          "**Your full suite may run beside the lenses.**",
                                          "**Reviewers must not mutate the working tree**", False),
    # Phase 337 (`Q-569` + `Q-578`), Wade's pick of 2026-09-27: where §6's entries end, the
    # rotation dedupe's join key, where a missing class heading is judged, and item 5's
    # post-write check with its exit contract. The check's code is inside its span, so a change
    # to what it compares moves the pin as a change to the prose does. Its round reversed the
    # rule from OUTSIDE the first spans (the §6 writer, the Rotation check line, item 7's
    # commit, Step 8's rows), so the spans now run from the §6 writer to the contract's end, and
    # item 7 and Step 8's documentation rows have their own.
    "review-close 4c rotation boundary": (CLOSE, "**PROJECT_STATUS.md §6**: Generate a one-line entry",
                                          _pin_quoted("**The changelog contract — one file, one grammar"), False),
    "review-close 4c changelog contract": (CLOSE, _pin_quoted("**The changelog contract — one file, one grammar"),
                                           _pin_quoted("**Why the second condition.**"), False),
    # Phase 403 (`Q-409` P5, Step 4c): 1b's stub, and the sentence that sends a non-zero count to
    # it, on Wade's answer of 2026-10-21 (a literal code). Its round (lens A) walked the Exit 2
    # stop, the load-once clause and a "non-zero is NOT-MERGED" rewrite through every guard.
    # Spliced, the marker is the arm's text, so the span runs on through `steps/4c-unmerged.md`:
    # its round (lens B) turned the arm's unresolvable-ref stop and its "neither test is
    # authoritative" rule into "treat it as merged" past every guard, an unpinned hole the move
    # carried from the base.
    "review-close 4c unmerged stub and arm": (CLOSE, "**`0` means merged. A non-zero count is not yet a verdict**",
                                              _pin_quoted("**Quote the `^` operand."), False),
    "review-close 4c post-write check": (CLOSE, "**Check what the writes above did, before the pending-docs are deleted.**",
                                         "**Stage, then commit**: `docs: consolidate", False),
    "review-close 4c stage and commit": (CLOSE, "**Stage, then commit**: `docs: consolidate",
                                         "### 4d. Land on", False),
    # Phase 524 (`Q-767`, Wade 2026-12-09: commit at item 4, both legs): item 4's script commits
    # the flips and body moves on `--merge-target`, from HEAD's index, inside the mutex.
    "review-close 4c index commit": (CLOSE, "**tasks/index.yml**: For each ID in `roadmap_ids`",
                                     "**UI_Iterations.md** (ui-iteration type only)", False),
    "review-close Step 8 documentation rows": (CLOSE, "Documentation written:", "✓ UI_Iterations.md:", False),
}
# Phase 333 (`Q-588`): Wade's 2026-09-25 menu decisions on the two review skills' reviewer
# placement -- a denied `git worktree add` falls back to no isolation, and a refused removal is
# forced only over the runner's own `.venv` symlink. Its round walked meaning-changing rewrites
# ("unless the user says to continue anyway") through the prose predicates that stood here first.
# Round 2 then walked two more around narrow pins -- a sentence BEFORE a pin that started mid-
# paragraph, and a paragraph AFTER a pin that ended on a bare blank line -- so each pin now runs
# from its paragraph's opener to the NEXT paragraph's lead, and anything inserted anywhere in
# between lands inside the hash.
REVIEW_SKILL_PATHS = {
    "codebase-review": REPO_ROOT / "core" / "skills" / "codebase-review" / "SKILL.md",
    "security-audit": REPO_ROOT / "core" / "skills" / "security-audit" / "SKILL.md",
}
# The lead of the paragraph that follows the containment/placement paragraph in each skill.
_AFTER_PLACEMENT = {"codebase-review": "**Sub-agent return contract (`_shared/fanout-evidence.md`).**",
                    "security-audit": "**Do-not-report list (dispatch-side FP guard"}
for _skill, _path in REVIEW_SKILL_PATHS.items():
    PINNED_SPANS.update({
        f"{_skill} placement paragraph": (
            _path, "**This rule has been measured failing, so send it AND check afterwards.**",
            _AFTER_PLACEMENT[_skill], False),
        # Phase 335: the containment rule's lead and pasted block, up to where the placement
        # paragraph's pin begins, so the two pins meet.
        f"{_skill} containment rule": (
            _path, "**Containment rule — paste into every agent's prompt",
            "**This rule has been measured failing, so send it AND check afterwards.**", False),
        f"{_skill} pre-flight stop and worktree note": (
            _path, "If any are missing, stop with", "If `$ARGUMENTS` contains `--skip-permission-guard`", False),
    })
# Phase 338 (`Q-581`, Wade's menu answer 2026-09-27: record the folded set). A mark names the
# round's scope, and records only the in-scope findings, so a deferred finding comes back. Its
# round walked meaning-changing sentences past pins that began at the new text: one line placed
# above the Step 7 block, and the out-of-scope bullet above the pointer. So each pin now runs
# from the step's heading (or the result bullets' first line) to the next heading.
PINNED_SPANS.update({
    "security-audit 3c mark pointer": (
        REVIEW_SKILL_PATHS["security-audit"], "**`findings` (in-scope)**",
        "## Step 4: Deduplicate and Organize", False),
    "security-audit Step 7 mark": (
        REVIEW_SKILL_PATHS["security-audit"], "## Step 7: Commit Generated Tasks",
        "## Step 8: Convention Candidate Extraction", False),
    "security-audit Step 4 marker sentence": (
        REVIEW_SKILL_PATHS["security-audit"],
        "**Ingested findings (Step 3c) dedup against prior-round *closed* tasks too",
        "**Rejected / won't-fix / false-positive**", False),
})

# Phase 339 (`Q-613`): the collision grade `unknown` and its rank, between `possible` and
# `likely` (the maintainer's call). These skill sentences are read by the model, so no
# execution test sees them; the code paths they describe are run by
# `tests/test_overlap_unknown_e2e.py`.
ROADMAP = REPO_ROOT / "core" / "skills" / "roadmap" / "SKILL.md"
PINNED_SPANS.update({
    "auto-build Step 1 inflight grades": (
        BUILD, "the `inflight=<verdict>` field is its collision risk against work building",
        "The list is already sorted **unblocker-first", False),
    "auto-build Step 4 overlap records": (
        BUILD, "Build each line from a `# overlap` record", "This is **advisory, not a veto**", False),
    "roadmap 2b none and unknown": (
        ROADMAP, "A `none` verdict means *no declared overlap*",
        "If `scope_overlap.py` is missing or its permission rule absent", False),
    "roadmap collision marker": (
        ROADMAP, "**Collision marker (only under `--in-flight`, from Step 2b):**", "**Group by kind**", False),
    "roadmap Run-it clear": (
        ROADMAP, "The 💥 marker warns; it never removes the task", "## Design notes", False),
    "claim-task Step 2 verdicts": (
        CLAIM, "prints a note naming that task's workspace, and grades that task `unknown`",
        "The primitive is **non-blocking by construction**", False),
    "roadmap 2b fields": (
        ROADMAP, "Read the JSON `max_verdict`", "Cache the result per task id", False),
    "WORKFLOW overlap advisory": (
        WORKFLOW, "**\"Is this task safe to claim right now?\"**", "**Running more in parallel", False),
    "WORKFLOW scope_overlap row": (
        WORKFLOW, "| `scope_overlap.py <TASK_ID>` |", "| `security_partition.py` |", False),
})

# Phase 344 (`Q-571` + `Q-316`, on Wade's menu answers of 2026-09-28): where /auto-build's
# planner puts its plan, and where the executor puts the plan it revised. Both replaced
# channels a spawned agent could not use -- a message before the hand-back, and
# `ExitPlanMode`.
PINNED_SPANS.update({
    "auto-build planner writes plan.md": (
        BUILD, "### Write the plan to disk", "The file's contents, with no enclosing fence:", False),
    "auto-build item 2 revised plan": (
        BUILD, "**Write the revised plan to `<CLAIM_DIR>/revised-plan.md`**", "**Implement** per the revised plan.", False),
    # Round 1 (lens 1) deleted "Hold the printed absolute path" and "On `File exists`,
    # re-run" from 6a, and handed 6b the path instead of the contents, with every guard green.
    "auto-build 6a mint": (
        BUILD, "**First, mint each task's artifact directory**", "**Then capture each task's pre-plan HEAD.**", False),
    "auto-build 6b reviewer prompt": (
        BUILD, "`prompt`: the **Adversarial-Reviewer Agent Prompt** in Step 7b", "When each reviewer returns", False),
    # Round 2 (lens 4): the Step 8 note's "does not change the status" and /sitrep's
    # auto-build-park sentence were each reversible with every guard green.
    "auto-build revised-plan check": (
        BUILD, "**Then check that `<CLAIM_DIR>/revised-plan.md` exists.**",
        "If the queue still has unstarted batch tasks", False),
    "sitrep auto-build park row": (
        REPO_ROOT / "core" / "skills" / "sitrep" / "SKILL.md",
        "**Rows `6a`, `6b`, `6d` and `6e` withhold the `--resume` line",
        "**Rows `6a`–`6f` report a stall; they never assert one from absence.**", False),
})

# Phase 348 (`Q-621` + `Q-605`): what "will not parse" means to the runner that writes Step 4c's
# parse, and the reason the doc template quotes `branch:`. Nothing else reads either sentence.
PINNED_SPANS.update({
    "review-close 4c arm 3 parse failure": (
        CLOSE, "\"Will not parse\" is any exception `yaml.safe_load` raises",
        "Move it to `sysop/runtime/pending-docs/quarantine/` with", False),
    "document-work branch quoting": (
        DOCWORK, "with this YAML frontmatter, keeping `branch:` quoted", "```yaml", False),
    # Phase 540 (`Q-674`'s #938 leg, Wade's menu of 2026-12-14): a re-stamp rewrites the doc whole.
    "document-work re-stamp rewrites the doc": (
        DOCWORK, _pin_quoted("**A re-stamp rewrites the doc whole, never `branch_tip:` alone.**"),
        _pin_quoted("**Full SHA, unabbreviated, and unquoted is fine**"), False),
    # Round 2: the gate's new exit had no instruction telling the runner to stop on it.
    "review-close 3c non-zero exit stops": (
        CLOSE, "**If it exits non-zero, stop the close and show its stderr**",
        "If the output's first line is `NO_SMOKE_REQUIRED`", False),
})

# Phase 356 (`Q-635`): a named task ID lifts the current-focus filter, and only that filter
# (Wade, 2026-09-30). The Step 1 paragraph states the scope, and the span runs on through the
# "Subset vs. lane shift" note to the heredoc fence; the Step 4 sentence is the only
# instruction that carries the heredoc's `lane=` marker to the human.
PINNED_SPANS.update({
    "auto-build Step 1 named subset": (
        BUILD, "**Explicit-subset restriction (optional):**", "```bash", False),
    "auto-build Step 4 out-of-lane cell": (
        BUILD, "Write a task whose Step 1 row carries", "For an imported-provenance task whose fields", False),
    # Round 1 (execution lens): six of eight prose mutations walked through, the Step 0 bullet
    # reversed to "lifts every eligibility filter" among them, and all three doc restatements.
    "auto-build Step 0 subset bullet": (
        BUILD, "**Task IDs** — any token matching the schema ID grammar", "**`--dry-run`**", False),
    "auto-build Step 1 launch-lane filter": (
        BUILD, "**Launch-lane filter:**", "**Explicit-subset restriction (optional):**", False),
    "auto-build Step 1 lane field": (
        BUILD, "The last field, `lane=`, is `focus` or", "On a subset run, also carry every `EXCLUDED`", False),
    "WORKFLOW auto-build subset": (
        WORKFLOW, "An explicit task-ID argument list (`/auto-build FEAT-A TECH-B`", "**Apply batch-sizing rule**", False),
    "WORKFLOW_GUIDE auto-build subset": (
        GUIDE, "Pass explicit task IDs — `/auto-build FEAT-A TECH-B`", "It then pre-claims each task", False),
    "roadmap Run-it out-of-lane": (
        ROADMAP, "The line is a handoff, not a guarantee", "Where a recorded decision in `tasks/decisions.md`", False),
    "auto-build usage subset": (
        BUILD, "TASK-ID ... — restrict the batch to an explicit task subset", "--dry-run — preview batch", False),
    "auto-build zero candidates message": (
        BUILD, "No claimable tasks in the current-focus phase (`<active_phase>`)", "If zero candidates remain **with** a subset", False),
})

# Phase 357, on Wade's rulings of 2026-09-30: `Q-630` (check 1 halts only when none of a line's
# paths is in the diff), `Q-631` (`4a-post`'s `pr` ask on a pre-existing failure, and the
# WORKFLOW note that a gate must not depend on local credentials), `Q-313` (`## After merge`,
# reported at Step 8 and gated nowhere) and `Q-118` (/sitrep names failed tasks, routes none).
SITREP = REPO_ROOT / "core" / "skills" / "sitrep" / "SKILL.md"
PINNED_SPANS.update({
    # Round (lens B): the ask arm's neighbours took "proceed without asking" with every guard
    # green, so the span runs from the fix-arm pin's end to item 5.
    "review-close 4a-post pre-existing ask": (
        CLOSE, "   **The inherited-failure arm fires", "**Confirm the gate left the tree clean**", False),
    "review-close Step 8 verification row": (
        CLOSE, "Verification:  pre-merge <ran", "Unverified surfaces:", False),
    "review-close Step 8 after-merge row": (
        CLOSE, "Also fixed:     <N branches carrying a section", "Close notes:   <N collected", False),
    "WORKFLOW local-credentials note": (
        WORKFLOW, "**A gate must not depend on local credentials", "**A gate that scans a commit range", False),
    "schema After merge": (SCHEMA, "### After merge\n", "### Solo", False),
    "schema manual smoke after-merge rule": (
        SCHEMA, "**A procedure that can only run after the merge is not a manual smoke**",
        "**The heading-independent declarations**", False),
    "add-task manual_smoke field": (ADDTASK, "**`manual_smoke`**", "**`solo`**", False),
    "schema template After merge": (SCHEMA, "<optional; steps a human runs once the work has merged.", "## User ops (do these first)", False),
    "schema User ops after-merge pointer": (
        SCHEMA, "**Why the pre-merge smoke gate ignores this heading.**",
        _pin_quoted("**This section exists because four shipped sites asserted the opposite**"), False),
    "sitrep failed-in-merged section": (
        SITREP, "**`FAILED IN MERGED BATCHES` is a report section", "The `/clear` nudge fires", False),
})

# Phase 361, on Wade's menu answer of 2026-10-06 (GDP's autopilot brief, Ask 1): what
# `/auto-build --unattended` waives and what it does not, the halt marker that stops the next
# unattended run, and the agent name passed to `claim_task.sh`. Model-read prose; the name's
# validation is executed by `tests/test_claim_task_sh.py::TestAgentName`.
PINNED_SPANS.update({
    "auto-build Step 0 unattended bullets": (
        BUILD, "**`--dry-run`** → select batch", "Unrecognized argument → print usage", False),
    "auto-build usage unattended": (
        BUILD, "Usage: /auto-build [N]", "**Read the halt marker before anything else.**", False),
    "auto-build Step 0 halt marker": (
        BUILD, "**Read the halt marker before anything else.**", "## Step 1: Read Queue", False),
    "auto-build Step 4 unattended": (
        BUILD, "Ask the human: \"proceed?\"", "## Step 5: Sequential Pre-Claim", False),
    "auto-build 5.2 agent name": (
        BUILD, "# 5.2 — create worktree + lock.", "# 5.3 — validate schema invariants", False),
    "auto-build Step 5 unattended abort": (
        BUILD, "**Unattended abort.**", "## Step 6: Per-Task Plan", False),
    # Round (guards lens): the halt marker fires on Step 5's aborts and STOPs, and
    # the texts that define them sat outside every pin; so did the Step 4 heading.
    "auto-build Step 4 heading": (
        BUILD, "## Step 4: Confirm with Human", "Print the batch composition table:", False),
    "auto-build 5.4 stop": (
        BUILD, "# 5.4 — commit the claim", "bash sysop/scripts/claim_task.sh --commit-claim", False),
    "auto-build Step 5 abort handling": (
        BUILD, "**Abort handling:**", "**Unattended abort.**", False),
    # Round 2 (guards lens): six meaning reversals landed just outside the spans
    # above, in sentences this phase added or now relies on, and the new /sitrep row
    # was read by nothing.
    "auto-build frontmatter hint": (BUILD, "argument-hint: ", "model: ", False),
    "auto-build Step 2 overlap is soft": (
        BUILD, "**In-flight overlap is a soft signal", "**Imported-provenance re-estimate:**", False),
    "auto-build Step 4 overlap advisory": (
        BUILD, "This is **advisory, not a veto**", "When Step 1 emitted no `# overlap` lines", False),
    "auto-build Done criteria": (
        BUILD, "## Done (v1 success criteria)", "Phase-6d `blocker` classification parks", False),
    "sitrep halt-marker discrepancy row": (
        SITREP, "| Unattended auto-build halted |", "| Input unreadable |", False),
    "auto-build Step 8 unattended": (
        BUILD, "**Under `--unattended`, print Step 4's output first, unchanged:**",
        "## Done (v1 success criteria)", False),
})

# Phase 362 (Wade's menu answer, 2026-10-07): a `--dry-run` close runs Steps 1, 2, 3 and 3c and
# only Step 3b's read-only step 0. The closing paragraph used to say "Steps 1-3 only", which
# includes Step 3b's collect and worktree removal, and no Step 3b write had an arm of its own.
# Round 1 (guards lens) walked contrary sentences past spans that covered only the arm, so 1b's
# span runs to Step 1c and the closing paragraph's to the end of the file. Round 2 found 3b's
# widened span (through step 0's heredoc) and a frontmatter pin false-killing legal edits to code
# comments and the description, so 3b's span stops at step 0's heading and the frontmatter pin is
# gone. A contrary sentence added outside every span still passes: no span covers the whole file.
PINNED_SPANS.update({
    "review-close 1b dry-run arm": (
        CLOSE, "**Under `--dry-run`, commit nothing in this step:**",
        "### 1c. Drain Archive State Before Rebasing", False),
    "review-close 3a dry-run arm": (
        CLOSE, "**A line left unanswered makes the verdict SKIP",
        'python3 sysop/scripts/feature_branch.py keep-ignored "<workspace>" "<path>" "<commit or copy>"', False),
    "review-close 3b dry-run arm": (
        CLOSE, "**Under `--dry-run`, run step 0 only, which writes nothing:**",
        "**0. Locate the branch's workspace**", False),
    "review-close 3c dry-run answers": (
        CLOSE, "Ask signals one at a time;", "**3. Halt rules.**", False),
    "review-close dry-run paragraph": (
        CLOSE, "If `$ARGUMENTS` contains `--dry-run`, run Steps 1, 2, 3 and 3c", re.compile(r"\Z"), False),
})

# Phase 549 (wade-cms/sysop#1088, on Wade's menu of 2026-12-19): each executor runs a flat
# `## Pre-merge verification` list as `### Always` and skips only on a missing section. The
# prose test in `tests/test_premerge_flat_list.py` cannot see a rewording ("do not run",
# "skipping"), which its round showed, so the item is pinned whole.
PINNED_SPANS.update({
    "claim-task 7e pre-merge gates": (
        CLAIM, "**Run the consumer's pre-merge verification gates.**",
        "**Check for gitignored files your work reads.**", False),
    "auto-build 7c pre-merge gates": (
        BUILD, "**Run the consumer's pre-merge verification gates.**",
        "**Check for gitignored files your work reads.**", False),
})

# Phase 569 (`Q-830`, on Wade's two menus of 2026-12-25): the executors commit before their checks and
# mark the commit; the close and `/document-work` stop on the mark.
PINNED_SPANS.update({
    "claim-task 7e early commit": (CLAIM, "**Commit before the checks.**", "**Post-fix convention verification", False),
    "claim-task 7e final commit": (CLAIM, "**Commit** — a SINGLE commit", "<optional body prose>", False),
    "auto-build 7c early commit": (BUILD, "**Commit before the checks.**", "**Post-fix convention verification", False),
    "auto-build 7c unmark": (BUILD, "**Invoke `/document-work --non-interactive`**, once", "and enforce the follow-up stub check", False),
})

# Phase 568 (`Q-827`'s executor leg, on Wade's menu of 2026-12-25): a killed check is reported and
# does not stop the chain, and what each status and a review batch's record mean.
PINNED_SPANS.update({
    "claim-task 7e batch record": (
        CLAIM, "**A review batch (`BATCH-<N>`) has no body file.**", "Read your three inputs from disk", False),
    "claim-task 7e status meanings": (
        CLAIM, "**`EXECUTED`**: the plan is implemented and committed.", "Print your step outputs as prose ABOVE", False),
    "auto-build refill notes": (
        BUILD, "**Then copy any `IGNORED-REF:` lines the agent quoted", "**Then check that `<CLAIM_DIR>/revised-plan.md` exists.**", False),
    "auto-build 7c failure budget": (
        BUILD, "On exception or test failure →", "### Hard constraints", False),
})

# Phase 363 (`Q-603` + `Q-651` + `Q-652`, on Wade's answers of 2026-10-07): the `--prepare` /
# `--resume` section before Step 1, Step 6's check for commits made after Step 4d's push, and
# 4d-1's integration-shape recovery. The per-step `--prepare` arms are not pinned here: each sits
# just outside a span another phase decided, and `tests/test_review_close_prepare_resume.py`
# asserts each is present inside its own step.
PINNED_SPANS.update({
    "review-close prepare/resume section": (
        CLOSE, "## `--prepare` and `--resume <run-id>`",
        "## `--request-review` and `--land <run-id>`", False),
    # Phase 365: the Step 4d split (`Q-411`), on Wade's 2026-10-08 rulings (spec § 8).
    "review-close request-review/land section": (
        CLOSE, "## `--request-review` and `--land <run-id>`", "## Step 1: Gather State", False),
    "review-close awaiting stop": (
        CLOSE, "## A close waiting for its second reader", "## Open the close's arm receipt", False),
    "review-close step 6 pushed-from gate": (
        CLOSE, "**Then check for commits made after Step 4d's push**",
        "**Narrower", False),
    # Phase 416 (`Q-409` P5): Step 6's three policy runs moved to step files. One span holds the
    # whole step, read spliced, so the moved text sits under it too; its round (lens B) found the
    # SKIP'd, 4a-SKIP'd and rejected lists, the worktree guard and the `rmdir` unpinned when the
    # span ended at the SKIP'd list.
    "review-close 6 arm and stubs": (
        CLOSE, "## Step 6: Clean Up", "## Step 7: Friction Capture", False),
    # Phase 416's round (lens A): the stuck stop carries the close id and leaves Step 8's `check`
    # to the recovery, whose Step 6 `arm` needs the receipt, so the span starts at the report.
    "review-close 4d-1 integration recovery": (
        CLOSE, "**Report** the PR URL and the name of each check that failed, was cancelled or is still running",
        "**In the PR-reuse shape the recovery is different", False),
})

# Phase 563 (`Q-826` (a) and (b), on Wade's rulings of 2026-12-23): Step 4d's wait, gate and merge
# are separate calls. The first span runs from "one block per call" through the last route.
PINNED_SPANS.update({
    "review-close 4d gate": (
        CLOSE, "Otherwise substitute the printed number for",
        _pin_quoted("**Why this reads `statusCheckRollup`"), False),
    "review-close 4d at a 0": (
        CLOSE, _pin_quoted("**What to do at a `0`.**"),
        _pin_quoted("**Why there is no polling loop here.**"), False),
    "review-close 4d-1 trigger": (
        CLOSE, "**The trigger is PR state, never the merge command's exit status or stderr.**",
        "**First ask whether each failing check ever ran", False),
})

# Phase 377 (`Q-663`, on Wade's rulings at Phases 374 and 377): the give-back skills stage under
# `sysop/runtime/giveback/`, which the seeded `Edit` rule admits under `dontAsk`, and each
# pre-flight states what `dontAsk` does to its bookkeeping edit.
_GIVEBACK = {name: REPO_ROOT / "core" / "skills" / name / "SKILL.md"
             for name in ("report-issues", "contribute-convention", "share-wins", "release")}
_SKIP_GUARD = "If `$ARGUMENTS` contains `--skip-permission-guard`"
_GH_PARA = "`gh auth status` and the `gh repo view` visibility probe are **not** listed as"
PINNED_SPANS.update({
    # Through the `Write` bullet (round 1, lens 2: a sentence added to it walked past a pin
    # that ended before it).
    "report-issues giveback staging": (
        _GIVEBACK["report-issues"], "**Resolve the body file's path first, in a call of its own:**",
        "Keep the `--title` a plain one-line summary", False),
    "contribute-convention giveback staging": (
        _GIVEBACK["contribute-convention"], "**Resolve the body file's path first, in a call of its own:**",
        "Keep the `--title` a plain one-line summary", False),
    "share-wins giveback staging": (
        _GIVEBACK["share-wins"], "**Resolve the body file's path first, in a call of its own:**",
        "Post it, binding the file", False),
    "release tag message staging": (
        _GIVEBACK["release"], "First resolve the message file's path, in a call of its own:",
        "Then run as one block:", False),
    "release notes staging": (
        _GIVEBACK["release"], "Resolve the notes file's path, in a call of its own",
        "Create the release against the **current repo**", False),
    # From the paragraph's opener (round 1, lens 2: a sentence inserted before the old start).
    "report-issues dontAsk edit rules": (_GIVEBACK["report-issues"], _GH_PARA, _SKIP_GUARD, False),
    "share-wins dontAsk edit rules": (_GIVEBACK["share-wins"], _GH_PARA, _SKIP_GUARD, False),
    "contribute-convention dontAsk edit rules": (
        _GIVEBACK["contribute-convention"], _GH_PARA, _SKIP_GUARD, False),
    "release dontAsk edit rules": (
        _GIVEBACK["release"], "Editing `CHANGELOG.md` uses the `Edit`/`Write` tool, which the seeded",
        _SKIP_GUARD, False),
    "release changelog denial stop": (
        _GIVEBACK["release"], "If the write is denied, stop and say so: nothing has been tagged.",
        "**\"Prepend\" means", False),
})

# Phase 377, round 2 (Wade's answer: pin the decided text outside the staging sites).
_DOCS_INSTALL = REPO_ROOT / "docs" / "install-and-update.md"
PINNED_SPANS.update({
    "onboard dontAsk write claim": (
        REPO_ROOT / "core" / "skills" / "onboard" / "SKILL.md", "`/onboard` needs **no new Bash rules.**",
        re.compile(r"\Z"), False),
    "add-task dontAsk write claim": (
        ADDTASK, "`/add-task` needs **no new Bash rules.**", re.compile(r"\Z"), False),
    "intake dontAsk write claim": (
        REPO_ROOT / "core" / "skills" / "intake" / "SKILL.md", "`/intake` needs **no new Bash rules.**",
        "## Two-leg done, restated", False),
    "install doc dontAsk edit rules": (
        _DOCS_INSTALL, "Under the interactive modes the same gaps cost you a prompt", "## Repo layout", False),
    "WORKFLOW 8.6 giveback row": (
        WORKFLOW, "| `sysop/runtime/giveback/<name>.md` |", "| `../<project>-<task-id>/` |", False),
    "WORKFLOW 8.2a file-edit rules": (
        WORKFLOW, "**file-edit** rules, the template's non-`Bash` rules",
        "When a new skill needs a permission rule", False),
})

PINNED_SPANS.update({
    # Phase 380 (`Q-664`): half A with no human, on Wade's rulings (spec § 13 (aj)-(ba)).
    "review-close STOPPED gate": (
        CLOSE, "**Unless `$ARGUMENTS` contains `--land`**, if a STOPPED exists, stop:",
        "## Open the close's arm receipt", False),
    "review-close prepare agent selection": (
        CLOSE, "**With `--agent <name>`**, before Step 1, read `CLAUDE.md`'s `## Merge policy`",
        "**Ask nothing; record instead.**", False),
    "review-close prepare agent hold": (
        CLOSE, "**With `--agent <name>`**, also hold the branch",
        "**Every other stop halts the prepare:**", False),
    "review-close unattended resume": (
        CLOSE, "### Under `--resume <run-id> --request-review --agent <name> --unattended`",
        "### Under `--land <run-id>`\n", False),
    "review-close empty-WS exit 6": (
        CLOSE, "**When step 0 printed `shape=<none>`, also run `python3 sysop/scripts/pending_doc_collect.py staleness",
        "**0b. Only when `SHAPE=worktree`", False),
    "WORKFLOW half A with no human": (
        WORKFLOW, "**Half A with no human.** *Both sessions run under `dontAsk`*", "**Unattended close gate**", False),
    # Phase 398 (`Q-676`): the model defaults at the front door, on Wade's answers of 2026-10-20.
    "intake model defaults": (
        REPO_ROOT / "core" / "skills" / "intake" / "SKILL.md",
        "**On the fresh and adopting branches below, show the model defaults", "Then branch:", False),
    "onboard model defaults": (
        REPO_ROOT / "core" / "skills" / "onboard" / "SKILL.md",
        "Before the plan, show the model defaults,", "State the plan in one short block", False),
    # Phase 409 (opened as 407, `Q-686`): a `branch:` with no local branch stops the close, on Wade's ruling
    # of 2026-10-21; the bare-name retry is the reading this pin exists to stop.
    "review-close 4c no local branch stop": (
        CLOSE, "**If `refs/heads/<branch>` does not resolve, stop and ask",
        "**If `branch:` is ABSENT, quarantine the doc", False),
})

PINNED_SPANS.update({
    # Phase 420 (`Q-665`): Wade's ruling at Phase 380's open (seed the record-path rules AND have
    # the guard detect `dontAsk` and name what stays unsupported), in the shape he chose on
    # 2026-10-24 (one rule per path, never `locks/`; overlays and CLAUDE.md left out); and the
    # matcher facts Phase 420 measured, which `Q-079` had held open.
    "permission guard dontAsk detection": (
        REPO_ROOT / "core" / "skills" / "_shared" / "permission-guard.md",
        "**Detect `dontAsk`.** It is in force when", "For each rule in the skill's *required* list", False),
    "permission guard dontAsk note": (
        REPO_ROOT / "core" / "skills" / "_shared" / "permission-guard.md",
        "When step 3b found `dontAsk` in force", "If all required rules are satisfied", False),
    "permission guard quoting measured": (
        REPO_ROOT / "core" / "skills" / "_shared" / "permission-guard.md",
        "Quoting was measured under `dontAsk`", "Three authoring rules", False),
    "WORKFLOW quoting measured": (
        WORKFLOW, "**Quoting — measured, Phase 420.**",
        "So the accurate claim is that Phase 153 removed", False),
})

# Phase 421 (`Q-665`): the explicit headless flag, on Wade's ruling at 421's open; its round
# (lens B) changed the paragraph's trigger and every guard stayed green.
PINNED_SPANS.update({
    "review-close headless flag": (
        CLOSE, "**If `$ARGUMENTS` contains `--headless`**", "## A close waiting for its second reader", False),
})

# Phase 423 (`Q-711`, Wade 2026-10-26): the answer is to document, not to narrow, so the paragraph
# saying the allow-list is not a sandbox is the decided text (its round, lens B, ran three
# mutations through it with every guard green).
PINNED_SPANS.update({
    "permission guard not a sandbox": (
        REPO_ROOT / "core" / "skills" / "_shared" / "permission-guard.md",
        "**The allow-list is not a sandbox.**", "**Correction", False),
})

# Phase 426 (`Q-713`): a placed reviewer runs each `git_ro.py` line alone. Step 2b's prompt is
# the only copy: the security twin and the 4a-fix re-check take it with "nothing else changed".
PINNED_SPANS.update({
    "review-close 2b run alone": (
        CLOSE, "     Run each wrapper line alone:", "     Do not modify the pinned checkout", False),
    "review-close 2b one call per entry": (
        CLOSE, "     Do not modify the pinned checkout", "     ## Target", False),
    # Its round (both lenses): the do-not-mutate block still said "you will write a loop"; the
    # span starts at the block so lens A's Y02 (its `git show` line piped) cannot pass either.
    "review-close 2b one call per file": (
        CLOSE, "     Do NOT mutate repository state", "     Do NOT create new files either", False),
    # Its round (battery run 3, S01): the shared doc's `dontAsk` bullet carries the same rule.
    "adversarial-review dontAsk bullet": (
        REPO_ROOT / "core" / "skills" / "_shared" / "adversarial-review.md",
        "**Under `dontAsk`, both halves keep their rule", "**Give each concurrent reviewer its own `TMPDIR`.**", False),
})

# Phase 429 (`Q-409` P5, Step 4a): the published arm moved to `steps/4a-published.md`. Items 1-3
# were pinned in part, by `test_squash_provenance.py`'s recorded-head spans; this one covers
# them whole, from the PR-reuse lead's end to item 4's conflict routing, read spliced: the item
# that decides published, the stub, the arm and the core's one-line item 3.
# Phase 477's round (lens B, Z02): Step 2a step 1's reviewed-commit record sat under no pin, and
# "records" made "only under `--prepare`, records" left every guard green.
PINNED_SPANS.update({
    "review-close 2a step 1": (
        CLOSE, '`python3 sysop/scripts/feature_branch.py base "<branch>" "<default branch>"` prints `BASE: <sha>`',
        "`git diff <base> refs/heads/<branch> --stat` — scope of changes", False),
})

PINNED_SPANS.update({
    "review-close 4a items 1-3": (
        CLOSE, "For each approved feature branch (oldest first)",
        "If the merge conflicts, **route by which file conflicted**", False),
})

# Phase 429's round (lens B): the rest of Step 4a, from the shared-append section's end to
# `### 4a-fix.`, sat under no pin: the validator gate before either arm's `--continue`, its exit
# 1 / exit 2 split, and the 4a-SKIP section. With the pins above it tiles Step 4a below its
# heading line.
PINNED_SPANS.update({
    "review-close 4a validator gate and skip": (
        CLOSE, "Then **gate what is staged**", "### 4a-fix.", False),
})

# Phase 442 (`Q-718`): a reviewer's scripts start in its own scratch directory, its arguments are
# checked before any `git -C`, it sets `GIT_TERMINAL_PROMPT=0`, and one that touched the spawner's
# checkout stops and restores nothing. Phase 435's lens pushed from the main repo without them.
PINNED_SPANS.update({
    "adversarial-review reviewer scripts": (
        REPO_ROOT / "core" / "skills" / "_shared" / "adversarial-review.md",
        "**A reviewer's scripts start in its own scratch directory",
        "**Worktree isolation, where the harness offers it.**", False),
})

# Phase 487 (`Q-746`, Wade's rulings of 2026-11-13): Step 5 keys every item to the merge commit,
# counts the smoke command and the healthcheck only after its builds succeeded, checks each deployed
# service's revision where the platform shows it, and reads a failed build, or a fired trigger with no
# build of the merge commit, as `broken`; Step 8's `Staging:` row names the SHA and each revision. A
# healthcheck alone passed on the previous revision.
PINNED_SPANS.update({
    "review-close Step 5": (CLOSE, "## Step 5: Verify Staging Deployment", "## Step 6: Clean Up", False),
    "review-close Step 8 staging row": (CLOSE, "Staging:       <", "Superseded PRs:", False),
    # The two consumer-facing restatements, which the author battery found unpinned.
    "WORKFLOW verify deployment": (WORKFLOW, "**Verify deployment** —", "**Clean up** —", False),
    "WORKFLOW post-deploy row": (WORKFLOW, "| `## Post-deploy verification` |", "| `## Pending documentation routing` |", False),
    "configuration post-deploy row": (REPO_ROOT / "docs" / "configuration.md", "| `## Post-deploy verification` |", "| `## Pending documentation routing` |", False),
    # Phase 503's round (lens A's survivors M1, M2, M2b, M3): 3a's opening paragraph and its
    # timeout line, and the spec's could-not-measure rider, were under no pin.
    "review-close 4a-post 3a timeout": (CLOSE, "**Run the Sysop pre-scan on the merged tree**", "**This is a Sysop-owned gate", False),
    "WORKFLOW 5b could-not-measure": (WORKFLOW, "A command killed before it answered is neither a pass nor a failure", "`_shared/main-push-guard.md` Rule B re-runs *this* step", False),
})

PIN_HASHES = {
    "review-close 4d gate": "60f3f16ef0fcc5d0",  # Phase 563 (`Q-826`): the wait, the gate and the merge are separate calls; first pin
    "review-close 4d at a 0": "97be1b7ce032a8ff",  # Phase 563 (`Q-826`): resumes at command 4, not 5; first pin
    "review-close 4d-1 trigger": "57c548c43dba2c10",  # Phase 563 (`Q-826`): command 4b sends a close here before the merge; first pin
    "claim-task 7e pre-merge gates": "fc4d56ba0fce8613",  # Phase 568 (`Q-827`, Wade 2026-12-25): killed checks, old failures, statuses and batches; Phase 549 (#1088): a flat list runs as `### Always`; skip only on a missing section
    "claim-task 7e batch record": "ab82e7e3bfe7280a",  # Phase 568 (`Q-827`, Wade 2026-12-25): killed checks, old failures, statuses and batches
    "claim-task 7e status meanings": "10b361f9af856bda",  # Phase 569 (`Q-830`): the early commit and its marker; Phase 568 (`Q-827`, Wade 2026-12-25): killed checks, old failures, statuses and batches
    "auto-build refill notes": "27aaa7378d56df09",  # Phase 568 (`Q-827`, Wade 2026-12-25): killed checks, old failures, statuses and batches
    "auto-build 7c failure budget": "f65496030cb99d67",  # Phase 568 (`Q-827`, Wade 2026-12-25): killed checks, old failures, statuses and batches
    "claim-task 7e early commit": "b243de78baf31f31",  # Phase 569's round: the marker is checked before Step 1b, past merges; Phase 569 (`Q-830`): the early commit and its marker
    "claim-task 7e final commit": "e2d84c217075e0f7",  # Phase 569, agy's review: a failed base stops, an empty commit can be amended; Phase 569 (`Q-830`): the early commit and its marker
    "auto-build 7c early commit": "98458eb5219bea61",  # Phase 569's round: the marker is checked before Step 1b, past merges; Phase 569 (`Q-830`): the early commit and its marker
    "auto-build 7c unmark": "f457beb8664f1037",  # Phase 569 (`Q-830`): the early commit and its marker
    "auto-build 7c pre-merge gates": "8c80d8555a0d352b",  # Phase 568 (`Q-827`, Wade 2026-12-25): killed checks, old failures, statuses and batches; Phase 549 (#1088): the same rule in /auto-build Step 7c item 4b
    "review-close 4a-post 3a timeout": "5ce63bfc3412ddbc",  # Phase 503 (`Q-331`): 3a passes `timeout: 600000`; first pin, from its round (lens A M2, M2b)
    "WORKFLOW 5b could-not-measure": "ba2186ed54530b34",  # Phase 503 (`Q-332`, Wade 2026-11-24): the rider, with the collection condition and both continues; first pin, from its round (lens A M3)
    "review-close Step 5": "edf8751ca7064122",  # Phase 523 (`Q-703`): its default-branch operands read `refs/heads/<default branch>`; nothing else moved. Phase 487's round 3: the digest and time reads state their pass conditions, the skip names the files Step 2 reviewed; Phase 487 (Wade 2026-11-13, after round 2): builds listed twice by SHA, a commit containing the merge counts, a failed read is broken, the skip needs an empty listing; Phase 487's round 2 prep: the push's files, the whole range under direct; its round (both lenses): builds from the fired triggers, each deployed service, a shown commit or image decides, `(by time)`, full SHA; Phase 487 (`Q-746`, Wade 2026-11-13): the merge commit's builds gate the healthcheck, the serving revision is checked where shown; first pin
    "review-close Step 8 staging row": "175e15628dee8f78",  # Phase 487 (after round 2): each deployed service, `(by time)` or `not shown`; Phase 487's round (lens A): each service's revision, `(by time)`; Phase 487 (`Q-746`): the row names the merge SHA and the revision, or why it is broken; first pin
    "WORKFLOW verify deployment": "6c965c6bc0ec2013",  # Phase 487 (`Q-746`): § 2.8 item 9 names the merge commit's builds and the merged revision; first pin, from its author battery (M8 survived)
    "WORKFLOW post-deploy row": "7b72687daf6ac6eb",  # Phase 487 (`Q-746`): the smoke command runs after the merge commit's deploy builds succeed; first pin
    "configuration post-deploy row": "12723e41bd0d5c27",  # Phase 487 (`Q-746`): the same row on the public page; first pin, from its author battery (M9 survived)
    "review-close 2a step 1": "406becc8b6dd15b2",  # Phase 569's round: the marker is checked before Step 1b, past merges; Phase 569 (`Q-830`): the early commit and its marker; Phase 544's round (lens B, F7): the recovery goes in the reason written out for this branch. Phase 544's round (lens A, F1 and F2): the reject keys on `<base>..<branch>` (step 1's log leaves out recorded-head commits), and the batch recovery only under `direct`, with the doc in the main checkout and no worktree. Phase 544 (`Q-779`, Wade 2026-12-16: text only): an empty log is `reject — no commits`, and step 0b's contains-it line puts 4a-post's `direct` batch recovery and the `2‑after` sections in the reason. Phase 539 (`Q-729`'s Step 2b leg; its round, lens B, found this pin unmoved): step 1's `<base>` also goes to Step 4a item 1, and the base-command note says "from the base" (it can now be past the fork point). Phase 477's round (lens B, Z02): the reviewed-commit record after `base` Phase 477's round (lens B, Z02): the reviewed-commit record after `base`
    "review-close 4a items 1-3": "021160a5a9c317ef",  # Phase 569, agy's review: a failed base stops, an empty commit can be amended; Phase 569's round: the marker is checked before Step 1b, past merges; Phase 539 (`Q-729`'s Step 2b leg, Wade 2026-12-14; round 1's lens B found this pin unmoved): item 1's command takes the default branch and Step 2's `<base>`, a resume writes `close_run.py reviewed`'s `BASE:` (round 2, on Wade's menu: never recompute it), a landed branch runs `base`, and `UNREVIEWED:` 4a-SKIPs the branch. Phase 536, agy review (Wade: fix all): a STOP leaves the merge for a person and names flatten/drop; Phase 536, agy review (Wade: fix all): a STOP leaves the merge for a person and names flatten/drop; drop follows a merge that never started. Phase 536 round 2 (spliced arm: the STOP names `status:` only; drop routes exit 3 and follows a stop). Phase 536's round (`Q-640`, Wade's flatten ruling): the arm stub, item 4's abort and the shared-append continue name `flatten`/`drop`. Phase 536 (`Q-640`, Wade 2026-12-12): the spliced published arm merges the recorded head `-s ours` before the branch, so its stale-status test and `--since` route went; trailers go on each merge. Phase 523's round (`Q-703`, lens B): item 2's local-only rebase upstream and `--onto` newbase read `refs/heads/<merge target>`; nothing else moved. Phase 488's round (lens B, dimension 10): item 3 points at item 0 without restating it; Phase 488 (`Q-750`): item 3 runs nothing; Step 6's `pr` item 0 comments, once the integration PR exists; Phase 477 (`Q-737`, Wade 2026-11-08): round 2 (ruled 2026-11-09): the spliced arm says a sole skip stops at 4a-post; its round: the spliced `4a-moved` arm puts the UNRECORDED rule before the ask (lens B) and says what a stale doc costs; item 1 runs `close_arms.py tip` for a branch item 2 will merge, and its `4a-moved` stub; Phase 469 (`Q-766`'s continuation): item 1's bullet names a body the target moved between `open/` and `deferred/`, which `RE-ADDED:` already reports; the routing is unchanged. Phase 452 (`Q-547`, Wade 2026-10-31): item 1's bullet names `RE-ADDED:` lines and 4a-SKIPs them, with no merge-anyway arm. Phase 445 (`Q-547`, Wade 2026-10-30): item 1's recorded-head check runs under either policy, and a `CLOSED TASK EDITED:` bullet STOPs headless and asks attended; Phase 429's round (lens B): the stub says "follow it in full", since the arm holds the merge; (lens A): the stub names `git_check.py published`, item 1's cost is a merge commit; Phase 429 (`Q-409` P5): item 1's published answer, the stub, `steps/4a-published.md` and the one-line item 3, read spliced; first pin over the whole run (`test_squash_provenance.py` pins parts of items 1-2)
    "review-close 4a validator gate and skip": "7d4ed5ab513932df",  # Phase 536's round (`Q-640`, Wade's flatten ruling): the arm stub, item 4's abort and the shared-append continue name `flatten`/`drop`. Phase 445 (`Q-547`): "It validates `tasks/index.yml`, and the task bodies only for conflict markers"; Phase 429's round (lens B): first pin; the validator gate, its exit split and the 4a-SKIP section
    "review-close 2b run alone": "ee6c18a1a78776b2",  # Phase 426 (`Q-713`); its round (lens B 3) names `||` and `$(…)`
    "adversarial-review reviewer scripts": "72f8f60df3188e3e",  # Phase 442 (`Q-718`): first pin
    "adversarial-review dontAsk bullet": "4d1b774d91c9ddf9",  # Phase 426's round (battery run 3, S01): the reviewer runs each wrapper line alone; first pin
    "review-close 2b one call per file": "3a10f85e5b56c4f1",  # Phase 533 (`Q-338`, Wade's whole-class answer): the block gains the brace-before-a-colon paragraph. Phase 426's round (both lenses): the do-not-mutate block's "you will write a loop" became one call per file; first pin, from the block's start (lens A Y02)
    "review-close 2b one call per entry": "8d21cf0676c6db52",  # Phase 426 (`Q-713`): the do-not-modify paragraph, now one call per entry; first pin
    "permission guard not a sandbox": "a5c69b3ed481d1f2",  # Phase 423 (`Q-711`, Wade 2026-10-26: document, not narrow); first pin, from its round (lens B 3)
    "review-close headless flag": "c1b26d26d9040a6d",  # Phase 422 (`Q-665`): from Step 3b on, a denial is a stop; Phase 421 (`Q-665`): its round (lens B)
    "permission guard dontAsk detection": "1f58a7e205803e68",  # Phase 421 (`Q-665`): `--headless` named; scratch and the three project documents join the record paths; Phase 420's round (lens A): re-pinned; Phase 420 (`Q-665`)
    "permission guard dontAsk note": "6112efdb7356611c",  # Phase 503's round (lens B L4): a headless close continues when a killed pytest command's split passes; Phase 476's round (lens 2): `git_ro.py` replaces `git -C` in /review-close's steps, not every skill's; Phase 425 (`Q-629`, `Q-665`): the 4a recipe leaves the unsupported list, a plugin's step files join it with the seeded cache rule; Phase 423 (`Q-711`, Wade 2026-10-26: document, not narrow): the note says the allow-list is not a sandbox and never to wrap a denied command in Python; Phase 422 (`Q-665`): the resume runs under dontAsk; 4a's shared-append recipe and 4a-post's two failure arms are what stay unsupported; Phase 421 (`Q-665`, `Q-710`): the documents seeded, `git_ro.py`, two more commit prefixes, the resume's shell; Phase 420's round (lens A): re-pinned; Phase 420 (`Q-665`)
    "WORKFLOW quoting measured": "fb2ce85ff41d5407",  # Phase 476's round (lens 2): `/auto-build`'s orchestrator still runs denied shapes, inside its unsupported class; Phase 476 (`Q-665`): the three `case … exit` guards are gone too; Phase 431's round: the two forms are gone, the shapes are not, and it names where; Phase 431 (the cut's currency pass): the reuse probe and the fail-stops it named were replaced by Phases 421-422, so the bullet says they were and stays as the measurement; Phase 420's round (lens A): re-pinned; Phase 420 (`Q-079`)
    "permission guard quoting measured": "1a450a70ae6b43ef",  # Phase 420's round (lens A): re-pinned; Phase 420's battery (G06): the guard's authoring note restates the measured facts
    # Regenerate with:  .venv/bin/python3 -c "import sys; sys.path.insert(0,'tests'); import test_fix_in_branch_tier as T; T._print_pins()"
    # and review the diff of the SPAN you changed, not just this table.
    "claim-task rule block": "b6ea7f067199d99b",
    "auto-build rule block": "d158bf6def0a688e",
    "document-work rule block": "75aee205670de124",  # Phase 540 (`Q-674` #938 leg): the fix commit's re-stamp rewrites the doc, `summary:` covering the fix
    "claim-task Step 8 report": "40d99c73aa92f74a",
    "claim-task Step 8 ask gate": "884b01ecfbe029a5",
    "claim-task Step 8b ask": "4475c2fd3cb2243e",
    "claim-task Step 8b leave rule": "5f7feff76f531df8",
    "claim-task Step 8c spawn arms": "8547014cf8bc1d5b",  # Phase 349: own executor pin; Phase 381: it carries `effort`, never 7a's (`Q-675`)
    "claim-task Step 8c addendum": "32e551d7da44e50f",  # Phase 569 (`Q-830`): the early commit and its marker; Phase 523 (`Q-703`): its default-branch operands read `refs/heads/<default branch>`; nothing else moved.
    "claim-task Step 8c outcomes": "fdea7ac70dda2b51",  # Phase 569 (`Q-830`): the early commit and its marker; Phase 568 (agy on #1124): every arm prints the kills and old failures; Phase 568 (`Q-827`, Wade 2026-12-25): killed checks, old failures, statuses and batches; Phase 566: the answers run's `UNRUN CHECK:` line is printed too; Phase 523 (`Q-703`): its default-branch operands read `refs/heads/<default branch>`; nothing else moved. Phase 352: the FAILED listing reads past the recorded PR heads (`Q-623`)
    "claim-task Step 8c read": "9ffd642981cb354f",
    "claim-task 7-pre answers rows": "310136f6d39a3cad",
    "claim-task auto-mode chaining": "a3bf9f1e153a34f4",  # Phase 568 (`Q-827`, Wade 2026-12-25): killed checks, old failures, statuses and batches
    "claim-task 7c park callers": "5e4bbedfb452df98",
    "claim-task hard constraints": "9e52400a383bee4e",
    "claim-task record item": "efa9e2ea63f026a1",  # Phase 569's round: the marker is checked before Step 1b, past merges; Phase 569 (`Q-830`): the early commit and its marker; Phase 557 (#1108): `-A2`, so a body with a blank line under the heading shows its first line; Phase 476's round (lens 1): read the output, not the exit status — a grep miss can return as a success with `OK:` alone; (lens 2) the file check's rationale and the `-A1` provenance moved to REFERENCE.md; Phase 476 (`Q-665`): the read-back is the `git_check.py file` line /auto-build ships (since Phase 553 with its own placeholder)
    "claim-task stranded probe": "df4f230e0fab8cd2",
    "auto-build record item": "9e112aa0793e4f04",  # Phase 569's round: the marker is checked before Step 1b, past merges; Phase 569 (`Q-830`): the early commit and its marker; Phase 568: the paragraph on a version of the check that never shipped is cut, to fit the sequence's bound; Phase 557 (#1108): `-A2`, so a body with a blank line under the heading shows its first line; Phase 553 (`Q-814`): the read-back path is `<BODY_PATH_FROM_REPO_ROOT>`, with the rule for both `body:` spellings; Phase 476's round (lens 1): read the output, not the exit status — a grep miss can return as a success with `OK:` alone; Phase 421's round (lens A): a non-zero exit with no `STOP:` line is the missing section; Phase 421 (`Q-710`): the read-back is `git_check.py file … && grep`
    "auto-build 1-record outcomes": "080a55742a2cb528",
    "document-work carve-out": "ede14c90a84147d1",
    "add-task never-does": "3616d9ee9d839111",
    "tasks README skills table": "c2a6d834c5b3b91d",  # Phase 566 (Q-817, Q-818): the executor also writes `## Manual smoke required`; Phase 505 (Q-628): the /claim-task row names `## Smoke result` among the executor's records; Phase 373: names the waived smoke FAIL /review-close files since Phase 351
    "review-close REFERENCE ledger note": "a120e19078a31329",
    "WORKFLOW 2-also bullet": "c4c68ab45c8b2fa9",  # Phase 357: check 1 halts only when no path is in the diff (`Q-630`)
    "monograph tier-3 paragraph": "331943fca9321557",
    "auto-build hard constraints": "828ad2d5914aad26",
    "claim-task Step 8 executor notes": "4f26e73ddb4a7231",  # Phase 568 (`Q-827`, Wade 2026-12-25): killed checks, old failures, statuses and batches; Phase 566's round (lens A, M05): the batch's `UNRUN CHECK:` line and the notes beside it
    "claim-task 7e smoke record": "77fb7df10c216d61",  # Phase 566 (Q-817, Q-818): item 6c, an unrun manual check goes under a heading; Phase 505 (`Q-628`, Wade 2026-11-25): body, not the run directory; exact heading, PASS/FAIL first line, four-space indent, no fence line
    "auto-build 7c smoke record": "5c896a854a62284a",  # Phase 566 (Q-817, Q-818): item 5‑unrun, the same; Phase 505: the same record from /auto-build's executor
    "schema smoke result": "6bc10dcbcdab3926",  # Phase 505: the record's shape, placement, and that Step 3c shows it and never counts it
    "review-close 2-also arm": "5bd1fde4a48d0599",  # Phase 569 (`Q-830`): the early commit and its marker; Phase 568: its claim-task citation moved 14 lines; Phase 566: its claim-task citation moved one line with item 6c; Phase 525 (`Q-804`): its claim-task citation moved 8 lines with Step 4a's default-branch check; Antigravity lifecycle: re-point claim-task/SKILL.md to line 1683 after its adapter note, no rule changed. Codex lifecycle: re-point claim_record.py to line 93 after its argv check and claim-task/SKILL.md to line 1679 after its adapter note, no rule changed. Phase 505: the `claim-task/SKILL.md:1673` pointer moves to 1674, one line inserted above it (Step 7e item 6b), no rule changed; Phase 496 (`Q-485` leg 5): item 3's question carries 2-pre's `claim_artifacts.py` block on an owed missing record, asked or recorded; Phase 491 (`Q-533`): the span runs to `### 2e` and so holds Step 2d items 3 and 4; item 3 says a leg (b) pass prints its line and an unreadable named test file counts as an unreadable body, item 4 carries a leg (b) pass's `<branch>/<task id>` into the tally; the 2-also arm itself did not move. Phase 472 (`Q-734`): Step 2d's three diff reads start at the branch's `<base>` instead of three dots from local `<default branch>`; nothing else moved. Phase 469: its `claim-task/SKILL.md:1665` citation is re-pointed to 1673, where the cited line moved when `Q-768` put four timeout lines (eight lines with their blanks) above it; nothing else moved. Phase 421: its claim-task citation re-pointed (1668 -> 1665) after /claim-task's Rule A sites shrank; Phase 360: a landed branch's `## After merge` is not reprinted (Wade, 2026-10-06); Phase 386: the heredoc it names became a shipped script (`Q-409` P3)
    # Phase 335: the two stage-extract blocks write into a minted, printed `$STAGES` directory
    # instead of fixed names in the shared temp dir (a concurrent close overwrote them silently).
    # The decided resolution rules in this span are unchanged.
    "review-close shared-append section": "b838f851a5fb891a",  # Phase 536 (`Q-640`, Wade 2026-12-12): the published arm's target-side exception, its `index --since` paragraph and the resolver's exit 3 left the arm. Phase 526's round (lens A): Exit 2 names the one case that wrote the file; nothing else moved. Phase 445 (`Q-547`): a hand-resolved body is gated by `validate_tasks.py` (Invariant 13, conflict markers) before `--continue`, not by a hand search for `<<<<<<<`; Phase 425's round (lens B, M1): the span runs on to the gate, over the index section, its exits and the body-file rule (Wade, 2026-10-27: attended merges both edits, unattended parks); Phase 425 (`Q-629`): the notes ledger's union check is `resolve_append_conflict.py notes`, and its DELETE arm keeps the branch's deletes; Phase 390: moved to `steps/4a-append.md`; its round: "Step 4a item 2" and "the recipe below" for two pointers; Phase 352: the `status:` STOP gains the recorded-head exception (`Q-623`)
    "review-close 4d pr stub": "b2fe5196a27c4240",  # Phase 393's round (lens B): the stub every `pr` close loads through, and its `--request-review` exception
    "review-close 4d-pr request-review stop": "a75f65e31f394ad2",  # Phase 393's round (lens B): half A stops before Step 2; unpinned since before the phase
    "review-close receipt begin": "bc0857e2c2642ab4",  # Phase 548 (`Q-765` (b), Wade 2026-12-17: "record it, neutral words"): the `KEPT:` sentence says upstream's copy differs from the edits' base, not that upstream changed it; Phase 534 (`Q-333`, Wade 2026-12-12): `begin` lists the new `2b-fix` arm; Phase 529 (`Q-765`, Wade 2026-12-10): the line carries the `scripts=` stamp, hashed as `<digest>`, and a `KEPT:` sentence follows it; Phase 515 (`Q-736`, Wade 2026-12-07): the line names Step 2b's `2b-map` arm; Phase 496 (`Q-485` leg 3): the line drops the retired `2b-large-diff` arm; Phase 477 (`Q-737`, Wade 2026-11-08): the line names the `4a-moved` arm; Phase 470 (`Q-747`, Wade 2026-11-06): the line names Step 1b's dirty-primary arm, and 1b writes the close id; Phase 430 (P5): the line names Step 2a's and 4a-post's pre-scan arms, and 2a writes the close id; Phase 429 (P5): the line names 4a's published arm; Phase 421 (`Q-665`): `--headless` joins the flags written out; Phase 419 (P5): the line names 4a-post's failure arm, and 4a-post writes the close id; Phase 418 (P5): the line names Step 4b's arm, and its round (lens B) put 4b in the close-id list; Phase 416's round (lens A): Step 6 writes the close id; Phase 416 (P5): the line names Step 6's three arms; Phase 415 (P5): the line names Step 4-pre's `pr` arm; Phase 411 (P5): the line names Step 3c's signal arm, and Step 3c writes the close id; Phase 406 (P5): the line names Step 2b's four arms, and Step 2b writes the close id; Phase 403 (P5): the line names Step 4c's two arms, and Step 4c writes the close id; Phase 397 (P5): the line names Step 3b's two exit arms, and Step 3b writes the close id (round 1, lens A); Phase 393's round: load every printed arm first; `--agent` needs `pr`; Phase 393 (`Q-409` P4b): its own section before the flag sections, the flags written out, the flag arms; Phase 390's round: the close id is written at 4a and 4a-fix too; Phase 388: the arm receipt opens; its round: the arm list and quoted ids; Phase 390: the list gains 4a-append and 4a-fix
    "review-close 6 arm and stubs": "98a9932bf4eee089",  # Phase 569's round: the marker is checked before Step 1b, past merges; Phase 523 (`Q-703`): its default-branch operands read `refs/heads/<default branch>`; nothing else moved. Phase 494's round: the release also passes `Complete` and `Ready for Review` (lens B), leaves out a batch whose branch has a live worktree (lens A), and a `report.md` with no `Batches:` line releases nothing (both); Phase 494 (`Q-749`, Wade 2026-11-17): `6-pr-gate` ends by releasing the batch locks Step 4b kept — `review_index.py --list` first, only batches reading `Merged` passed to `close_batch.sh --merge-target <default branch>`, `present: 0` checked, `--land` reading `report.md`'s `Batches:`; Phase 488's round: item 0 names the PR that carried the commits, routes any failed command or write to the keep arm, re-reads only after the first post, and lists only commented PRs on `Superseded PRs:`; Phase 488 (`Q-750`): `6-pr-cleanup`'s item 0 comments on each open same-repo PR before item 2's delete, and keeps the branch when the lookup or the comment fails; Phase 423's round (lens A F2, lens B 2): the HARD RULE's `find` takes `-type f` and says no directory is none; Phase 423 (`Q-665`): Step 6's HARD RULE lists the pending docs with a prescribed `find`; its rationale moved to REFERENCE.md; Phase 422's round: the integration branch is the merge target written out (lens A, L5; lens B, M6); Phase 422 (`Q-665`): the reuse cleanup reads `git branch --list` only; Step 6's `rmdir` went, Step 4c's `consume` removes the empty directory; Phase 416's round (lens B): the span runs to Step 7, so the SKIP'd, 4a-SKIP'd and rejected lists, the worktree guard and the `rmdir` sit under it; Phase 416 (P5): Step 6's policy gate, its `arm`, the three stubs and the HARD RULE, read spliced
    "review-close 4-pre pr stub": "cf0a0c5ac4b43ed8",  # Phase 523 (`Q-703`): its default-branch operands read `refs/heads/<default branch>`; nothing else moved. Phase 415 (P5): the policy bullets, the merge target, the `direct` block, the stub and the arm's header
    "review-close 4-pre pr shapes and branch guard": "eeb2721af5406ea6",  # Phase 523 (`Q-703`): its default-branch operands read `refs/heads/<default branch>`, and (its round) the measured `git rebase` prose too; nothing else moved. Phase 497's round (`Q-077`): the in-place merge of origin says a friction-log conflict is two entries given one number; Phase 488's round (lens B): the fall-through paragraph names Step 6 item 0, not Step 4a item 3, as the comment's site; Phase 477 (`Q-737`, Wade 2026-11-08): its round: condition 6 runs `tip --peek` (lenses A and B); the reuse probe's condition 6, the reviewed-commit check, which takes the integration-branch shape on a mismatch; Phase 422's round: the persistence note names the merge target, not the pattern (lens A, L5); the `git_ro.py` reason moved to REFERENCE.md (lens B, dimension 10); Phase 422 (`Q-665`): the integration branch is named from the close id; the fetch is its own call; condition 3 goes through `git_ro.py`; the HARD RULE is one check, `head-is "<merge target>"`; Phase 415 (P5): the reuse probe, the integration branch and the HARD RULE
    "review-close 4-pre policy command": "74d895ec4967d242",  # Phase 415 (P5): `policy` prints the `pr` arm as a third line; Phase 393: the close id is `begin`'s; Phase 388: the policy is a command's; its round: a heading variant is refused
    "review-close 4d arm and stub": "09c48cebb0d36abe",  # Phase 403's round (lens B): the arm's digest is hashed as `<digest>`, so a re-wrap keeps the pin; Phase 393: `pr` makes `4d-pr` due; the close id is `begin`'s; Phase 388: the trigger, the stub, the arm's first command; its round: the file checks the digest; round 2: the directory is a placeholder the stub fills
    "review-close 4a conflicts and stub": "2490dbd7c080181b",  # Phase 536's round (`Q-640`, Wade's flatten ruling): the arm stub, item 4's abort and the shared-append continue name `flatten`/`drop`. Phase 497 (`Q-077`): a friction-log conflict is abort-and-skip unless the branch only re-adds entries the target holds; Phase 403's round (lens B): the arm's digest is hashed as `<digest>`, so a re-wrap keeps the pin; Phase 393: the close id is `begin`'s; Phase 390 (`Q-409` P4): `conflicts` decides the trigger, the stub, the arm's first command; its round: from the top level, at every stop, `CONFLICTED: none` stops
    "review-close Step 8 arm check": "55c054efa1120463",  # Phase 393: `--land` has a receipt now; Phase 388: the check; its round: exit 2 reaches Remaining
    "schema Also fixed": "d46e80fe1d9444f8",  # Phase 445 (`Q-547`): "retired Invariant 13" reads "retired the old Invariant 13", since 13 is now the conflict-marker scan
    "tasks README ledger": "53f05416e72bcf25",
    "add-task dedup": "96ed49b800bae922",
    "WORKFLOW step 10 rule": "c60fe97f1e01053a",
    "GUIDE rule paragraph": "0e9bb740132f779a",
    "auto-judge reconciliation": "744be3a99d184d53",
    "auto-fix reconciliation": "5a90677d023da92a",
    # Phase 346: the addendum now says /claim-task asks the executor's questions (Phase 345).
    "monograph addendum": "94c1135be6dc894c",
    "CLAUDE.md conventions": "29c7f9b2805ce157",  # Phase 536 (Wade, 2026-12-12, approved at Phase 535): the agy PR review bullet joins the conventions.
    "review-close 2b NOTES block": "287334bc6bb8aa70",
    "review-close 2b receipt read rule": "2f66922833e88d0d",  # Phase 482's round (lens A): the reviewer fills both values, left unfilled on purpose; Phase 482 (`Q-735`, Wade 2026-11-09): read in pages, then `READ: <N> lines, last: <line>` above `ROUTING:`; first pin
    "review-close 2b notes collect": "eeb8a49521be1f91",  # Phase 564 (`Q-826` (c), Wade 2026-12-23): a reply with no verdict or the wrong commit is re-run once, then void; one that names no commit counts and is not recorded; Phase 562 (`Q-825`, Wade 2026-12-23): `answered` runs first, a `FALLBACK:` verdict is void and re-run once, an `UNREADABLE:` one counts and is not recorded, and `record` takes the agent's id; Phase 534 (`Q-333`, Wade 2026-12-12): a BLOCKED target goes on through item 5 and the HARD RULE to the `2b-fix` stub instead of stopping, and a void verdict is handled as a BLOCKED one; Phase 515, on Wade's ruling (2026-12-07): step 4 passes every `READ:` line the agent gave, and the check takes the one matching the copy; Phase 504 (`Q-473`, Wade 2026-11-24: the set is derived): the record passes no section names; Phase 482's round: only an agent that returned a verdict is checked, exit 2 stops rather than voids, a void keeps its violations, receipts before records in the BLOCKED sentence; Phase 482 (`Q-735`, Wade 2026-11-09): item 4 checks each receipt with `review_pins.py receipt` before it records, and a void verdict records nothing and stops as `BLOCKED` does; Phase 479's round: `own` takes only the notice's `worktreePath`; Phase 479 (`Q-530`): item 4 records each worktree an agent's result names with `review_pins.py own`; Phase 394 (`Q-667`): a `REUSE` verdict is reviewed, and item 4 records an `APPROVED` with `NOTES: none`, before a `BLOCKED` stops the close
    # Phase 335 (`Q-570`): the re-check placement gained its `SCRATCH=$(mktemp -d …)` line, which
    # also prints both paths, and its containment check asks git for the pin's toplevel.
    # The decided fix-at-close rule in this span is unchanged.
    "review-close 4a-fix step": "ccc6916098bb4a27",  # Phase 562 (`Q-825`, Wade 2026-12-23): the re-check runs `answered`, re-runs once on `FALLBACK:`, and a second one drops the fix commit; Phase 530 (`Q-736`): map copies when Step 2b cut any, a declared program's or the built-in cut; Phase 528 (`Q-789`): the merged-diff command gains `--no-renames`, so a rename's old path is in the merged diff; nothing else moved. Phase 526's round (lens B): the index condition's reason moved out (dimension 10), and the `STOP:` example no longer blames a failed `--commit-claim`; nothing else moved. Phase 525's round (lens B): the permission bullets name `--file`, and item 6 says to leave a remaining index difference; Phase 525's round (lens A): item 6 says an `is not at a commit` error may follow a landed commit; Phase 525 (`Q-804`): the fix commit stops on a staged `tasks/index.yml`, and item 6's filing commits through `close_index.py --file notes`; Phase 515, on Wade's ruling (2026-12-07): the map copy's receipt is a plain `READ:` line, checked against all the agent's lines; Phase 515's round 2 (lens C): take only the fenced prompt text from `steps/2b-map.md`, run none of its commands; Phase 515's round (lens B): one map copy per target whose notes the commit fixes, found by `convention_map.py path`, each with its own `MAP READ <hex>:` line; Phase 515 (`Q-736`, Wade 2026-12-07): the re-check hands the same map copy and checks its `MAP READ:` line; Phase 496's round: the re-check's opener reads "Review this target's diff", since `## Diff` holds `--stat` and a command; Phase 496 (`Q-485` leg 3): the re-check's `## Diff` is `--stat` plus the retrieval command, as Step 2b step 1 now says for every size; Phase 482's re-read: item 4 says item 5 decides the receipt's exit; Phase 482's round: a void or unchecked receipt; Phase 482 (`Q-735`): the re-check's receipt is checked, and a void verdict drops the fix commit; Phase 479 (`Q-530`): the re-check records its agent's worktree with `own` before the HARD RULE; Phase 422 (`Q-665`): the fix commit is chained after `head-is "<merge target>"`; Phase 421 (`Q-665`): the re-check places its checkout with `review_pins.py add` and reads through `git_ro.py`; the scope command drops `--quiet`; Phase 420 (`Q-665`): the commit rule it names is `Bash(git commit -m "docs: *)`; Phase 403's round (lens B): the arm's digest is hashed as `<digest>`, so a re-wrap keeps the pin; Phase 393: the close id is `begin`'s; Phase 390 (`Q-409` P4): items 1-5 moved to `steps/4a-fix.md`, `notes` decides the trigger, `NOTES: none` counts 0; its round: items 6-7 stay in the core; Phase 389: the convention-gate pin carries `effort: "high"`; Phase 381: it resolves to `sonnet` (`Q-669`)
    "review-close 4a-post fix arm": "65eaa8291ff0d0df",  # Phase 503's round 2 (lens C): `--verbosity=-1` on the comparison, `PARTITIONED` continues unless another command failed, a re-run compares again; Phase 503 (Wade, 2026-11-24: complementary splits only; after its round, collections compared): the re-run of a `TIMEOUT` or `KILLED` command, read spliced ahead of the fix-commit test, a failing leg waiting for the others, and the stub naming it; Phase 497 (internal tracker #279): a command failed by its own exit status, never through a pipe; Phase 422 (`Q-665`): the left-right count goes through `git_ro.py`; under `--headless` both arms stop; Phase 419 (P5): the stub between the lead and the arm, read spliced, the fix-commit test in the arm; its round (lens A): a `TIMEOUT` and a failing `!` run load the arm, and condition 1 names `4a-post` item 2; (lens B): the stub's literal-`1` rationale dropped; Phase 357: the lead names the `pr` ask (`Q-631`)
    "review-close 4a-post timeout": "0e4a0f8e521bf3b3",  # Phase 503 (Wade, 2026-11-24: complementary splits only): the arm names the class with the `KILLED` token beside `TIMEOUT`, in the foreground or a background job, its re-run sentence points at item 4's arm, and the `run_checks` precedent and the shared-token rationale moved to `REFERENCE.md`; Phase 419's round (lens B): item 3's `TIMEOUT` blockquote, which the stub restates
    "review-close 4a-post 3a dispositions": "799a56ce92d75a25",  # Phase 503: the stub's trigger names a kill, which the arm reports under its environment arm and continues; Phase 430's round (lens A): "Four dispositions" (it said three over four bullets before this phase), the stub's lead names only what loads the arm, and the arm says `can't open file` stops, per the pre-flight; Phase 430 (P5): the three non-zero dispositions moved to `steps/4a-post-prescan.md`, read spliced, behind a stub that keeps the no-substitute rule; Phase 419's round (lens B): 3a's four dispositions, which the stub restates
    "review-close 4d filing pointer": "323aa0f05f06d2af",  # Phase 525's round (lens A): a smoke-only filing passes `--file smoke`, since the command writes its own subject; Phase 422's round (lens B, M1): a smoke-task-only filing uses item 6's chained command
    "review-close 4a PR-reuse lead": "14bbe3f08cf3eca3",
    "review-close Step 8 close notes": "fd3753248fb9afcc",  # Phase 482's round: the re-check row names `VOID — dropped`
    "review-close 2b twin substitutions": "86e7f4713443e138",  # Phase 496's round: the twin's opener reads "Review this target's diff", as step 3's now does; Phase 482 (`Q-735`): a `COPY:` path carries the paging rule and the `READ:` line; Phase 395 (`Q-666`): the `## Security map` block carries the cut copy, the left-out headings and the full copy's path; round 1: "their headings"
    "WORKFLOW 5a item": "019ee9cc432d2c20",
    # Phase 333: the placement paragraph is identical in both review skills by decision, so its
    # pair shares one hash. The pre-flight spans differ only in each skill's own one-line reason.
    "codebase-review placement paragraph": "493f07e8047e819c",
    "codebase-review pre-flight stop and worktree note": "2a51c86ad2c626fc",
    "security-audit placement paragraph": "493f07e8047e819c",
    "security-audit pre-flight stop and worktree note": "77ffb4915340c9a8",
    # Phase 335 (`Q-570`). The two containment rules are identical by decision, as the placement
    # paragraphs are, so the pair shares one hash.
    "review-close 2b prompt diff block": "d18d242222e4c647",  # Phase 496's round (lens A, both lenses on the paging defect): the prompt's `## Diff` block, `--stat` plus the retrieval command, hunks read, paging from `--name-status` with both paths of an `R` line, an empty listed path a failed read
    "review-close 2b diff by retrieval": "02da51613e53da56",  # Phase 496's round: the feature form reads `<PIN>`, not the live branch ref (lenses A and B), the step 1 sentence's paste cost moved to REFERENCE.md (dimension 10, lens B); Phase 496 (`Q-485` leg 3, Wade's answer of 2026-11-18): the paste arm and its 1,000-line threshold dropped; every target gets `--stat` plus one explicit-ref `git_ro.py` command; it replaces `review-close 2b large-diff stub and arm`, whose history was: Phase 472 (`Q-734`): the stub's threshold line, the arm's `--stat` form and the agent's retrieval command start at the branch's `<base>`; Phase 421 (`Q-665`): the retrieval command runs through `git_ro.py`; Phase 406 (P5)
    "review-close 2b placement": "d0c73820f2cb356c",  # Phase 421, Wade's answer on `Q-712` (2026-10-26): `fork-has` before the spawn; Phase 421's round (lens B, dimension 10): the bullet keeps its instruction, its reason moved to REFERENCE.md; Phase 421 (`Q-665`): `review_pins.py add` under `sysop/runtime/pins/`, reviewer git through `git_ro.py`; Phase 379: the feature-branch pin resolves with `--verify` or stops, and `${PIN:?}` is asserted before mktemp (a consumer's issue 0009)
    "review-close 2b write clause": "896dc4f13c9b40d2",  # Phase 421's round (lens B): "anywhere in the repository but your scratch directory", which is now inside it
    "review-close 2b twin spawn": "2ea6d8761b288253",  # Phase 421 (`Q-665`): the twin's scratch directory comes from `review_pins.py add`; Phase 389: `security-gate` follows `reasoning` (opus, `high`) after the replay; Phase 381: the twin pins `security-gate` (`Q-669`)
    "review-close 2b lookup": "b0bf3f0efe8b5913",  # Phase 394 (`Q-667`); Phase 504 (`Q-473`, Wade 2026-11-24): the lookup passes no section names, the script keys on the derived set
    "review-close 2b twin lookup": "38521f0c4fee36b3",  # Phase 394 (`Q-667`); Phase 395 moved its end anchor, not its text
    "review-close 2b no-conventions stub and arm": "dfd7edd40362baae",  # Phase 530's round (lens B): `MAP: none` is read where step 1 runs `check`; Phase 530 (`Q-736`, Wade 2026-12-10: every total, the built-in cut): the zero arm's map is the `2b-map` arm's copy with its receipt, and `MAP: none` names no map; Phase 515's round (lens B): the stub runs `check` whatever the `TOTAL`, and a zero can come from the consumer's own `exclude:` lines; Phase 515 (`Q-736`, Wade 2026-12-07): the zero arm's map is the copy the `2b-map` arm cuts, when the project declares a program; Phase 504's round 2 (Wade 2026-11-24: column-0 reader, doubtful lines named): the measurement's NOTE lines are reported and the zero arm reads them; Phase 504's round 1 (lens B M1, lens A F7): the zero check lists every heading, so a rule section written at `###` or `#` is named again; Phase 504 (`Q-473`, Wade 2026-11-24: derived set, § 6.1 names only): the span starts at the measurement's exit-1 stop; the zero arm reads hits against `EXCLUDED`; Phase 465 (`Q-361`): the measurement skips fenced lines, so the zero check reads each grep hit three ways; Phase 421 (`Q-665`): the heading check greps `^#+`, since `{1,6}` binds no rule; Phase 406 (P5)
    "review-close 2b leak stub and arm": "d6ded9bdc807498c",  # Phase 534 (`Q-333`): the arm's continuation names the `2b-fix` stub and re-check; Phase 479's round: `--prepare` named beside headless, the re-check's destination and its otherwise-stop, `DISCARDING:` carried; Phase 479 (`Q-530`, Wade 2026-11-09): only ours — `reap` removes `LEAK:`, `FOREIGN:` is never removed (attended asks, headless continues), `LOCKED:`/`PREDATES:`/`KEPT:` go to Step 8, the stub keys on exit 1; Phase 421's round (lens B, dimension 10): the arm's note on reading the baselines by relative path moved to REFERENCE.md; Phase 421 (`Q-665`): pins under `sysop/runtime/pins/`, `review_pins.py check` and `restore-hooks-path`; Phase 406 (P5)
    "review-close 2b-fix stub and arm": "a171e720ecf68f54",  # Phase 564 (`Q-826` (c), its round): the re-check's list names the reply check, and no verdict is already void there; Phase 538's round (lens B): item 2 names the latest `REVIEWED:` line, since Step 2a can now record two. Phase 534 (`Q-333`, Wade 2026-12-12): the menu, the fix, the re-stamp and the one re-check; its round: a rejected branch and `--headless` are not asked, a refused fix puts the edits back, the ignored-file re-run records no arm
    "review-close 2b twin-spawn stub": "3cbbb8cdf487487a",  # Phase 406 (P5)
    "review-close 2b twin carry and authority": "15db55a33feebbe4",  # Phase 534 (`Q-333`): step 4 "settles" any BLOCKED, no longer "treats it as a stop"; Phase 406 (P5): its battery's F09
    "review-close 2b twin gate and copy": "416e036b1959f6f9",  # Phase 395 (`Q-666`); round 1: `WHOLE:`/`UNMATCHABLE:` reported, exit 2 is the target's `BLOCKED` verdict; round 2: so is any other exit but 0 and 3, and where each is reported and counted
    "review-close REFERENCE security copy": "c0ffd582872491cc",  # Phase 395 (`Q-666`), rounds 1 and 2; Phase 399: a source-project path became `<api module>/routes/`
    "security_map_filter docstring rule": "bb23e11ed18f80b6",  # Phase 550 (`Q-812`): a copy handed by path ends on its `END OF COPY` line; Phase 530's round (lens A): a glob field holding prose cannot be ruled out; Phase 530 (`Q-736`): `cut` is shared with `convention_map.py`; Phase 395 (`Q-666`), round 1; round 2 widened it to the exit table
    "WORKFLOW security_map_filter row": "f5d564de7256ba16",  # Phase 550 (`Q-812`): a copy handed by path ends on its `END OF COPY` line; Phase 395 (`Q-666`), round 1
    "adversarial-review scratch bullet": "a2884d2317529826",
    "adversarial-review heavy-job rule": "66ddf2efcdc7f395",  # Phase 381: the suite runs beside the lenses (`Q-677`)
    # Phase 533 (`Q-338`, Wade's whole-class answer): both rules gain the brace-before-a-colon
    # paragraph, identical in each.
    "codebase-review containment rule": "29f03a2e789a3509",
    "security-audit containment rule": "29f03a2e789a3509",
    # Phase 337 (`Q-569` + `Q-578`).
    "review-close 4c rotation boundary": "841749f04542be3c",  # Phase 557's round (lens B): `<N>` counts docs, since the commit subject's N counts branches; Phase 489's round (lens A): the MOVE rule's restatement of the §6 shape lost its brackets, and the contract quotes both bugfix shapes, so a Consolidation bullet with no ids has one; Phase 489 (`Q-751`): the templates spell out the with-ids and no-ids shapes, with no square brackets; Phase 379: the §6 write creates an absent PROJECT_STATUS.md first (a consumer's issue 0004)
    "review-close 4c changelog contract": "370b26b91c02fac4",  # Phase 489's round 2: "the first carrying the entry's task ids", so the participle no longer attaches to the no-ids entry; Phase 489's round (lens A): the MOVE rule's restatement of the §6 shape lost its brackets, and the contract quotes both bugfix shapes, so a Consolidation bullet with no ids has one; Phase 489 (`Q-751`): the templates spell out the with-ids and no-ids shapes, with no square brackets
    "review-close 4c unmerged stub and arm": "779c701624a7a1f7",  # Phase 403 (P5): its round (lens B) ran the span on through `steps/4c-unmerged.md`, whose unresolvable-ref stop and two-test rule were unpinned at base; 1b's stub, the literal `1`, the no-count case, the Exit 2 stop and the load-once clause, and the sentence that routes a non-zero count to it (round 1, lens A)
    "review-close 4c post-write check": "7e995cce798771ec",  # Phase 557's round: the exit arm, not the core, says what a run with no `RESULT:` line does; (#1110) the check takes the routed docs' names and stops when an entry they owe was not written; Phase 524 (`Q-767`): item 4's script commits the flip and the renames, so the lead says committed, not staged; Phase 422's round: item 6 skips on an empty consolidated set (lens A, L4) and stops on `consume`'s exit 5 (lens A, M3); Phase 422 (`Q-665`): the validator is its own call, and its stop is prose; Phase 403's round (lens B): the arm's digest is hashed as `<digest>`, so a re-wrap keeps the pin; Phase 403 (P5): its round (lens A): the arm loads on the exit code and its rows read the lines, and an exit with no `RESULT:` line stops; the exit 1 and exit 2 rows moved to `steps/4c-check-exit.md`, read back spliced, behind a stub that keeps the denied-check stop; Phase 387: the span plus close_check.py (appended fenced, so its indentation counts), the heredoc moved verbatim (`Q-409` P3), the zsh loop-variable rule the move brought into the zsh guard's reach, and (round 1) the stop arm for an exit 2 with no `RESULT:` line, which is the script missing; Phase 380: its env-strip is `dict(...)`, which dontAsk admits (`Q-664`); Phase 386: the heredoc it names became a shipped script (`Q-409` P3)
    "review-close 4c stage and commit": "54b29f015ef57929",  # Phase 526's round (lens B): the `STOP:` example names a person's `git add`, not a failed `--commit-claim`; nothing else moved. Phase 525 (`Q-804`): the consolidation commit stops on a staged `tasks/index.yml`; Phase 524 (`Q-767`, Wade 2026-12-09): the index flip is in item 4's commit, so the `show --stat` check is gone; the clean check leaves `tasks/index.yml` out, since a difference there is another writer's; Phase 422's round (lens B, M1): the missing-file recovery is a chained follow-up commit, not `--amend`; Phase 422 (`Q-665`): the consolidation commit is chained after `head-is "<merge target>"`; Phase 386: the heredoc it names became a shipped script (`Q-409` P3)
    "review-close 4c index commit": "7415e979bf125ade",  # Phase 557's round (lens A): the comment says a comment-only edit is not seen; (#1105) a filing put anywhere in the list commits the disk text; Phase 525 after the round: two comments say a staged edit to a committed path is unstaged; Phase 525's round (lens A): `--file` commits the bodies of entries a claim already committed, keeps the disk order and CRLF; Phase 525 (`Q-804`): `close_index.py` gains `--file`, and its commit build is one function both modes call; Phase 524 (`Q-767`, Wade 2026-12-09): first pin; item 4 passes `--merge-target`, and `close_index.py` commits HEAD's index plus this close's flips and the body moves inside the mutex, after validating the committed tree
    "review-close Step 8 documentation rows": "ced4b7cc77fe12ee",  # Phase 353: the `HELD_BY_HOLD` row and four-row partition (`Q-625`); Phase 386: the heredoc it names became a shipped script (`Q-409` P3)
    # Phase 338 (`Q-581`).
    "security-audit 3c mark pointer": "f44401cfa8b22c23",
    "security-audit Step 7 mark": "9368b0d2da526fb2",  # Phase 526's round (lens B): the stop sentence's parenthetical blame dropped; nothing else moved.
    "security-audit Step 4 marker sentence": "35c188ed10ab07ea",
    # Phase 339 (`Q-613`).
    "auto-build Step 1 inflight grades": "cc68282c463a186b",
    "auto-build Step 4 overlap records": "2cec7d6b3e66887f",
    "roadmap 2b none and unknown": "5b3990756eb0b6f0",
    "roadmap collision marker": "732cf9853e27e66e",
    "roadmap Run-it clear": "eed08cd451c7a8a5",
    # Round 1 (guards lens): the claim-task span starts one clause earlier, at the
    # unresolved-workspace grade, and the roadmap fields instruction gains its own pin.
    # Round 2 (record lens): that clause still stated the first-cut rule; it now keeps a
    # grade only for an exact-path (`likely`) match.
    "claim-task Step 2 verdicts": "4c4f7bd3aa64f8ae",
    "roadmap 2b fields": "cc42b69a5f7520ab",
    "WORKFLOW overlap advisory": "61ff09c6ea5d397f",  # Phase 523 (`Q-703`): its default-branch operands read `refs/heads/<default branch>`; nothing else moved.
    "WORKFLOW scope_overlap row": "69801eb73f5d47d1",  # Phase 523 (`Q-703`): its default-branch operands read `refs/heads/<default branch>`; nothing else moved.
    # Phase 346: "sees your final message" -> "sees only the report you hand back" (Phase 344's channel).
    "auto-build planner writes plan.md": "9069a8d5f97b6606",
    "auto-build item 2 revised plan": "dc6b545ee1a22ef9",
    "auto-build 6a mint": "f8b8d574a3b2d994",  # Phase 476 (`Q-665`): the mint is a `python3 -` heredoc, not a `case` guard
    "auto-build 6b reviewer prompt": "f0e1f3582b322044",
    "auto-build revised-plan check": "f0d538b22fb1a02f",
    "sitrep auto-build park row": "723000be52698959",
    "review-close 4c arm 3 parse failure": "d1cc0bfcde53a6ee",
    "document-work branch quoting": "5146973d93880b89",
    "document-work re-stamp rewrites the doc": "1d4881520adc104d",  # Phase 540 (`Q-674` #938 leg): `summary:` is rewritten with `branch_tip:`, never carried over
    "review-close 3c non-zero exit stops": "673f45409f0a2ae7",  # Phase 421's round (lens A): exit 3 for an approved branch that is not a local branch; Phase 421 (`Q-665`): Step 3c is one `smoke_detect.py --branches` call; Phase 351: exit 3 for an unsubstituted <default branch>
    "auto-build Step 1 named subset": "f4329bad062d806c",  # covers the "Subset vs. lane shift" note too; re-hashed by Phase 361
    "auto-build Step 4 out-of-lane cell": "a6f32bb52c06f0d0",  # round 1: the span runs on through the Unlocks sentence
    "auto-build Step 0 subset bullet": "e18d04b93f2395a4",
    "auto-build Step 1 launch-lane filter": "60f9e282dbe0c951",
    "auto-build Step 1 lane field": "7afdb74b7608dba4",
    "WORKFLOW auto-build subset": "b308a30efea9474f",
    "WORKFLOW_GUIDE auto-build subset": "da17be4e5426626c",
    "roadmap Run-it out-of-lane": "d7efccd74885fa65",
    "auto-build usage subset": "6313ceddd3e38c55",
    "auto-build zero candidates message": "8b5a52df3e6cfcf0",
    # Phase 357.
    "review-close 4a-post pre-existing ask": "5125c5eff323637d",  # Phase 544's agy review (Wade: fix locally): the delete waits for the batch close, and the timeout line follows `close_batch.sh`. Phase 544's round (lens B, F2 and F7): "before that run if it has not run", and the person deletes each such branch with `git branch -d` once a close has routed its doc, since that close rejects and keeps it. Phase 544 (`Q-779`, Wade 2026-12-16: text only): the `direct` recovery names the batch step, `review_index.py --list --merged` then `close_batch.sh`, since the next close rejects each merged branch. Phase 422 (`Q-665`): under `--headless` both arms stop; Phase 419 (P5): read spliced from the arm; its round (lens A): condition 1 names `4a-post` item 2, not "step 2 above"
    "review-close Step 8 verification row": "f477a3c211b88274",  # Phase 503: the pre-merge `TIMEOUT`/`KILLED` slot, the `KILLED`, `PARTITIONED` and two-attempts slots, and the pre-scan's killed slot
    "review-close Step 8 after-merge row": "2a2ec3d66da68d07",  # Phase 360: a landed branch's `## After merge` is printed once (Wade, 2026-10-06)
    "WORKFLOW local-credentials note": "cd830c74563561af",
    "schema After merge": "34e3ad6889a4a556",  # Phase 544's round (lens B, F3): a third place the steps are printed, the reason for rejecting a branch a stopped `direct` close had merged. Phase 373: drops the "User ops are done by close time" universal its own § User ops refuses; the decided rule is unchanged
    "schema manual smoke after-merge rule": "ae2973dfa1f8cf77",
    "add-task manual_smoke field": "4d23921ec199c05a",
    "sitrep failed-in-merged section": "220ca9a0269450aa",
    "schema template After merge": "4026cf596c8b692e",
    "schema User ops after-merge pointer": "6e0ae2f9cabdf15a",
    "auto-build Step 0 unattended bullets": "69d3fd58de4e8fcf",  # Phase 373: only an abort that leaves the claim unverified writes the marker and ends the run, as Step 5's *Unattended abort* rules (Wade, 2026-10-07)
    "auto-build usage unattended": "2bf44b5571edf2dd",  # Phase 373: the same correction in the usage text
    "auto-build Step 0 halt marker": "69ad9b300e361d9a",
    "auto-build Step 4 unattended": "16c3492fd6df1c9c",
    "auto-build 5.2 agent name": "d7683b83956f72e5",
    "auto-build Step 5 unattended abort": "90505ab5921f7bde",
    "auto-build Step 8 unattended": "bf77eddb933b07ef",
    "auto-build Step 4 heading": "5b2c94715e769bf8",
    "auto-build 5.4 stop": "c7f926f71c17fd8f",
    "auto-build Step 5 abort handling": "fca2e6d2536bb21b",  # Phase 526's round (lens B): three sentences no longer say a failed `--commit-claim` leaves a staged flip; nothing else moved. Phase 421 (`Q-710`): the rollback check is `git checkout … && git_check.py nothing-staged`
    "auto-build frontmatter hint": "7b1322502caee8b2",
    "auto-build Step 2 overlap is soft": "1d763b336e689ef4",
    "auto-build Step 4 overlap advisory": "76ab1223f8dd437d",
    "auto-build Done criteria": "5e5e0d94d7e179ce",
    "sitrep halt-marker discrepancy row": "0814bad7fcfab680",
    "review-close 1b dry-run arm": "2254064c9beee3ee",  # Phase 526's round (lens B): both Step 1b commits name their paths after `--`; nothing else moved. Phase 525 after the round: the rotation commit names the check it chains after; Phase 525's round (lens B): Step 1b's save commit checks `nothing-staged "tasks/index.yml"` first, and so does its rotation commit; Phase 470's round (lens A): the arm re-checks whatever its commit exited; (lens B): the arm lists untracked files, offers only the stop off the default branch or beside an untracked task body, and stops under `--unattended`; the stub's `--dry-run` clause sits on the exit; Phase 470 (`Q-747`, Wade 2026-11-06): Step 1b checks every other tracked file, reported only under `--dry-run`; Phase 421 (`Q-665`): Step 1b's branches key on `close_state.py review-tasks`
    "review-close 3a dry-run arm": "ee7cd0cac652456e",  # Phase 538 (`Q-674`, and its round, lens B: a failed run leaves every line it named unanswered; a rejected or SKIPped branch is not re-stamped): the dry run skips the re-stamp too; the commit block takes a branch's paths together.
    "review-close 3b dry-run arm": "12cda19805b14856",  # Phase 470's round (lens B): the re-check does not run under `--dry-run`; Phase 470 (`Q-747`, Wade 2026-11-06): Step 3b re-checks the tracked files before the first branch, going on under `--dry-run`
    "review-close 3c dry-run answers": "efccfe1e28837152",
    "review-close dry-run paragraph": "abc23e5b294c3dfb",
    "review-close prepare/resume section": "94ab80b4089ae8d6",  # Phase 566 (Q-817, Q-818): a drive that cannot start is asked again live; Phase 564 (`Q-826` (c), Wade 2026-12-23): a reviewer whose re-run is no verdict halts the prepare; Phase 562 (`Q-825`): item 3's void verdict names step 4's second `FALLBACK:` beside the receipt; Phase 556 (`Q-824`, on Wade's 2026-12-22 menu): item 1 reads `begin`'s `ON DISK` line and names no branch workspace in a command of its own; items 5 and 6 record and report the line. Phase 541 (`Q-727`, both rounds): item 6 re-runs a branch the prepare SKIP'd as an unrecorded squash, unless `--unattended` or `--headless`, so step 0b asks; Phase 539 (`Q-729`, round 2, on Wade's menu): item 3 tells the resume to write `close_run.py reviewed`'s `BASE:` as Step 4a's `<base>` and never compute it again; Phase 538 (`Q-674`): item 5 applies a branch's `Commit` answers in one commit, then its re-stamp; Phase 537 (`Q-641`): item 4 reports a Step 1 stop with no `<DIR>`, and the side-effects line names Step 1-pre's fetch; Phase 534 (`Q-333`): a resume's re-run BLOCKED goes to the `2b-fix` stub, as in an attended close; Phase 523 (`Q-703`): its default-branch operands read `refs/heads/<default branch>`; nothing else moved. Phase 505 (Q-628, Wade 2026-11-25): item 2 records each EXECUTOR RESULT: line with its section; round 1: a NONE line, the accept wording only on a PASS that names this procedure's steps, a prepare's Option note; Phase 503: Step 3's bullet names a killed command; Phase 492 (`Q-739`): item 2 records a signal's `ALREADY MERGED:` line; Phase 482's round: a void verdict's `VOID:` line is written before any violations it listed; Phase 482 (`Q-735`): item 3's void verdict, and item 7 leaves void branches out; Phase 477 (`Q-737`, Wade 2026-11-08): its round: `finish` takes the prepare's close id (lens A, F1); item 3 copies the prepare's tips with `close_run.py reviewed`; Phase 470's round (lens B, `Q-747`): `RERUN 3` on local `<default branch>` re-runs Steps 2b and 2c; Phase 458 (`Q-764`): the reason goes on stdin through a quoted heredoc; Phase 430's round (lens A): item 2 fixes the `<step>` token the resume keys on; Phase 430 (P5): item 5 loads Step 2a step 3a's arm first when a Step 2a step 3a question is recorded, the 3c shape, without re-asking it; Phase 411 (P5): item 5 loads Step 3c's signal arm first when a Step 3c question is recorded (Wade, 2026-10-22; its round widened it to parks, named the heading and moved the rationale to REFERENCE.md), and applies it without asking step 2 again; Phase 403's round (lens B): the arm's digest is hashed as `<digest>`, so a re-wrap keeps the pin; Phase 393's round: no pointer into an arm a `--prepare --agent` run has not loaded; Phase 393 (`Q-409` P4b): the body is `steps/prepare-resume.md`, its flag-combination sentence is `begin`'s refusal, `--unattended` is read off the flags `begin` was given; Phase 363: `--prepare` / `--resume` (`Q-603`); rounds 1 and 2 reordered and narrowed the resume; Phase 365 narrowed the span to its own section and re-pinned its flag-combination sentence; Phase 380 added the `--agent` selection and hold (`Q-664`)
    "review-close request-review/land section": "0d1139053f868167",  # Phase 564 (`Q-826` (c), Wade 2026-12-23): `--unattended` item 3 parks on a re-run that is no verdict; Phase 563 (`Q-826`): item 2 routes on command 4b's note, and its stop is a stuck PR. Phase 523 (`Q-703`): its default-branch operands read `refs/heads/<default branch>`; nothing else moved. Phase 494 (`Q-749`): item 5's `report.md` carries `Batches:` for Step 6's release; Phase 483's round 2: the sentence says the park is a timeout, not that no verdict was given; Phase 483's round: the sentence keys on the printed `RE-REQUEST:` line, and the runner runs it only on the person's word, once (lens B); Phase 483 (`Q-753`): the attended park says a timeout with nothing to fix is asked again with `re-request` on the unchanged head; Phase 458 (`Q-764`): the reason goes on stdin through a quoted heredoc, and Step 8 leaves unhold's note to the human; Phase 423's round (lens A): a denial after `landed` runs what is left of Steps 7 and 8; Phase 423 (`Q-665`): the unattended land under `--headless` (a denial is a failure; owed after `landed`), and the READER sentences corrected; Phase 403's round (lens B): the arm's digest is hashed as `<digest>`, so a re-wrap keeps the pin; Phase 393's round: `4d-pr` loads with this arm; the resume is named in its file; Phase 393 (`Q-409` P4b): the body is `steps/request-review-land.md`, its flag-combination and `pr` sentences are `begin`'s refusals, `--land` loads `steps/4d-pr.md`; Phase 365: the Step 4d split (`Q-411`), Wade's 2026-10-08 rulings; Phase 366 added the --agent selection and the stop on --unattended (spec § 9, ruling (t)); Phase 375 replaced the stop with the unattended land (Wade's 2026-10-11 rulings, spec § 12); Phase 380 added the unattended resume (`Q-664`, spec § 13); Phase 386: the heredoc it names became a shipped script (`Q-409` P3)
    "review-close awaiting stop": "94e7bddd076b16dd",  # Phase 422's round: the `find` ends in `/` to follow a linked directory (lens A, L6); the Glob reason moved to REFERENCE.md (lens B, dimension 10); Phase 422 (`Q-665`): the markers are looked for with a prescribed `find`: a headless session has no Glob tool; Phase 421 (`Q-665`): the marker is looked for with the Glob tool; Phase 365: every mode but --land stops on a waiting hand-off; Phase 380 added the STOPPED stop (`Q-664`)
    "review-close step 4b": "7e7217577dc5cf35",  # Phase 526 (`Q-804`): the `Staged changes besides review_tasks.md` stop and the hand commit's `-- review_tasks.md`; its round: the stop's parenthetical no longer blames a failed `--commit-claim`, and the hand commit's rationale sentence moved out (dimension 10); nothing else moved. Phase 523's round (`Q-703`): the batch check's `merge-base --is-ancestor` reads `refs/heads/<merge target>`; nothing else moved. Phase 469 (`Q-768`): the spliced arm's three `close_batch.sh` calls each carry a Bash `timeout` line; nothing else moved. Phase 422 (`Q-665`): the hand commit is chained after `head-is "<merge target>"`; Phase 418 (P5): Step 4b, heading to heading, its arm spliced; its round (lens A): zero operands, the reuse operand, exact spelling; round 2 (lens C): the earlier-landed batch, the branch count
    "review-close step 6 pushed-from gate": "7d7189129413c297",  # Phase 523 (`Q-703`): its default-branch operands read `refs/heads/<default branch>`; nothing else moved. Phase 363: no reset over a commit made after the push (`Q-651`)
    "review-close 4d-1 integration recovery": "09d881a492739cf8",  # Phase 563 (`Q-826`): the report names a check still running too. Phase 523 (`Q-703`): its default-branch operands read `refs/heads/<default branch>`; nothing else moved. Phase 416's round (lens A): the stuck stop carries the close id and leaves Step 8's `check` to the recovery; Phase 363: recover on the stuck branch, never re-run (`Q-652`)
    # Phase 377 (`Q-663`).
    "report-issues giveback staging": "afc799fcffcf23cd",
    "contribute-convention giveback staging": "c047cba64ed7763b",
    "share-wins giveback staging": "8bdd22281e836e9a",
    "release tag message staging": "23e0987ad2e9ab10",
    "release notes staging": "94839d45f1cdd7ec",
    "report-issues dontAsk edit rules": "146b32f293195a18",
    "share-wins dontAsk edit rules": "1ada6b48af133d1b",
    "contribute-convention dontAsk edit rules": "d69882aa9cb5d200",
    "release dontAsk edit rules": "fbeaf2072e98f75f",  # Phase 421 (`Q-665`): `Edit(/CHANGELOG.md)` is seeded
    "release changelog denial stop": "154f8e875ba046ed",
    # Phase 377, round 2.
    "onboard dontAsk write claim": "a052d8311fdd701c",  # Phase 420's round (lens A): re-pinned; Phase 398: names its `--defaults` rule
    "add-task dontAsk write claim": "137590dec94b13aa",  # Phase 420's round (lens A): re-pinned
    "intake dontAsk write claim": "33b4e809b753a907",  # Phase 420's round (lens A): re-pinned; Phase 398: names its `--defaults` rule
    "install doc dontAsk edit rules": "028a7ec5d53e682b",  # Phase 431's round: the set-union sentence names `--mode loop`'s removals; Phase 431 (the cut's currency pass): the three documents /review-close writes are seeded since Phase 421, and the plugin-cache Read rule since 425; Phase 420's round (lens A): re-pinned; Phase 420 (`Q-665`): one rule per record path, never locks/
    "WORKFLOW 8.6 giveback row": "86a78bfb263816f3",
    "WORKFLOW 8.2a file-edit rules": "7f0adcb2e3a9276c",  # Phase 431 (the cut's currency pass): the /review-close documents (Phase 421) and the plugin-cache Read rule (425) join it, loop mode's pending-docs/ is named, and CHANGELOG.md leaves the not-granted list; Phase 420 (`Q-665`): the record-path rules join the give-back two
    # Phase 380 (`Q-664`): half A with no human.
    "review-close STOPPED gate": "330e19b94aed66cd",  # Phase 422 (`Q-665`): anchored on its new first sentence; the `find` above looks for it; Phase 421 (`Q-665`): the marker is looked for with the Glob tool, as AWAITING is
    "review-close prepare agent selection": "3bfe7204ddee2e03",  # Phase 393's round: the pointer to *Under `--request-review`* dropped, since that arm is not loaded under `--prepare --agent`
    "review-close prepare agent hold": "32429616629be27d",  # Phase 564 (`Q-826` (c)): the sentence after the hold halts on a re-run that is no verdict; Phase 482 (`Q-735`): a void verdict is handled as `BLOCKED` is, and its `VOID:` line is the hold's body; Phase 458 (`Q-764`): the reason goes on stdin through a quoted heredoc
    "review-close unattended resume": "23644162964817bf",  # Phase 564 (`Q-826` (c), Wade 2026-12-23): item 3 parks on a re-run that is no verdict; Phase 458 (`Q-764`): the reason goes on stdin through a quoted heredoc; Phase 393's round: the resume is named in `steps/prepare-resume.md`
    "review-close empty-WS exit 6": "62ce19674d02a4de",  # Phase 469 (`Q-738`): the hand count became `pending_doc_collect.py staleness`, which pairs a rebased branch and reads a branch's docs as a set; the exit routing is unchanged, the anchor moved with the words. Phase 397 (P5): exit 8's and 6's rows moved to step 1's arm, which the hand test now loads, and not under `--dry-run` (round 1, lens B)
    "review-close 3b collect-exit stub": "5c26e62c198c7979",  # Phase 540 (`Q-674` #938 leg): exit 6's re-run of /document-work rewrites the doc, `branch_tip:` and `summary:`; Phase 469's round (lens B): the spliced arm's Step 4c blockquote says the ancestry count WAS the test, since the collect now pairs an orphaned tip by patch; the exits and their routing are unchanged. Phase 403's round (lens B): the arm's digest is hashed as `<digest>`, so a re-wrap keeps the pin; Phase 397 (P5): the stub and `steps/3b-collect-exit.md`
    "review-close 3b rollback stub": "98270effe3d01664",  # Phase 422 (`Q-665`): Step 3b's symlink strip is `close_state.py strip-links`, the remove its own call; Phase 403's round (lens B): the arm's digest is hashed as `<digest>`, so a re-wrap keeps the pin; Phase 397 (P5): the stub and `steps/3b-rollback.md`
    "WORKFLOW half A with no human": "839845f6a1a248c4",  # Phase 431's round: "not conflicted", the arm's own word; Phase 431 (the cut's currency pass): 4a-append's conflicted task body with a clean index also parks a headless close; Phase 425 (`Q-629`, `Q-665`): Step 4a's arm runs as one script, and the plugin-cache Read rule; Phase 423's round (lens A F1, lens B 1): `awaiting` refuses a parked hand-off unless a disarm is owed; Phase 423 (`Q-665`): half B with no human, `awaiting` and the land's headless command; Phase 422 (`Q-665`): both sessions run under dontAsk; three arms still stop the resume; Phase 421 (`Q-665`): the prepare runs under dontAsk, `--headless` on both sessions, the project documents seeded; Phase 420's round: re-pinned; Rule A's `test`, the fail-stops and Step 4c's documents stand (lens B); Phase 420: the docs commit rule binds and the Sysop record paths are seeded; outside paths and unmatched shell stand; Phase 399: the heredoc blocker is gone (Phases 386-387), the other two stand
    "intake model defaults": "96416ecdb7275a49",  # rounds 1-3: above the branches; the check's own verdict
    "onboard model defaults": "bf0932711b0ab498",  # rounds 1-3: skipped after /intake; the check's own verdict
    "review-close 4c no local branch stop": "fb54bbc03e492b87",  # Phase 496 (`Q-485` leg 1's residue): no step BEFORE 4c deletes a branch; Step 4d's PR-reuse merge does, after it
}


def _located(label: str) -> tuple[Path, str, int, str]:
    path, start, end, maintainer = PINNED_SPANS[label]
    text = require_maintainer_side(path) if maintainer else read(path)
    span = slice_between(text, start, end, label)
    return path, text, text.index(span), span


def _span(label: str) -> str:
    """The slice, with the context `_pin_span` puts back (first-line indentation, and the
    enclosing fence's opener)."""
    span = _pin_span(*_located(label))
    assert len(_pin_norm(span)) > 80, f"{label}: the pinned span is nearly empty -- anchors drifted"
    return span


# Since Phase 387 (`Q-409` P3) the program inside this span is a shipped script, so its pin
# covers the span plus the program it runs.
_SPAN_PROGRAMS = {
    "review-close 4c post-write check":
        lambda: (ROOT_FOR_PROGRAMS / "core/companion/scripts/close_check.py").read_text(encoding="utf-8"),
    "review-close 4c index commit":
        lambda: (ROOT_FOR_PROGRAMS / "core/companion/scripts/close_index.py").read_text(encoding="utf-8"),
}
ROOT_FOR_PROGRAMS = Path(__file__).resolve().parents[1]


# A spliced step file's `loaded` line carries the file's digest, so a re-wrap the normalizer
# absorbs still moved the hash of every span holding an arm (Phase 403's round, lens B). The
# digest has its own test; the pin hashes the text around it.
_ARM_DIGEST = re.compile(r'(close_arms\.py loaded "<close-id>" \S+ )[0-9a-f]{16}\b')
# The `begin` line's `scripts=` stamp moves with every script change (`tests/_scripts_stamp.py`
# recomputes it, and `tests/test_scripts_stamp.py` holds it current), so the pin hashes it as
# `<digest>` too (Phase 529's round, lens A).
_SCRIPTS_STAMP = re.compile(r'(close_arms\.py begin "<flags>" scripts=)[0-9a-f]{16}\b')


def _pinned(label: str) -> str:
    """What a pin hashes: the span, plus the program a moved heredoc became (Phase 387), with
    any arm digest written as `<digest>`."""
    text = _span(label) + _pin_program(_SPAN_PROGRAMS[label]()) if label in _SPAN_PROGRAMS else _span(label)
    return _SCRIPTS_STAMP.sub(r"\1<digest>", _ARM_DIGEST.sub(r"\1<digest>", text))


def test_a_pinned_program_keeps_its_indentation():
    """The fenced append is what lets a moved program's pin see a dedent; the raw append
    folded it away (Phase 387's round)."""
    prog = "if a:\n    if b:\n        x = 1\n    y = 2\n"
    dedented = prog.replace("    y = 2", "y = 2")
    assert _pin_hash("span" + _pin_program(prog)) != _pin_hash("span" + _pin_program(dedented))


def test_a_pin_does_not_hash_an_arm_digest():
    """A re-wrap moves a step file's digest; the pin reads the text, and the digest test reads
    the digest (Phase 403's round)."""
    line = '      python3 sysop/scripts/close_arms.py loaded "<close-id>" 4c-unmerged {} "<skill directory>"'
    a, b = (_ARM_DIGEST.sub(r"\1<digest>", line.format(d)) for d in ("d29a7982a7a838c6", "b272debf8e695349"))
    assert a == b and "<digest>" in a


def _print_pins() -> None:
    for label in PINNED_SPANS:
        print(f'    "{label}": "{_pin_hash(_pinned(label))}",')


@pytest.mark.parametrize("label", sorted(PINNED_SPANS))
def test_the_decided_text_is_pinned(label: str) -> None:
    got = _pin_hash(_pinned(label))
    assert label in PIN_HASHES, f"{label}: no pin recorded; add \"{label}\": \"{got}\""
    assert got == PIN_HASHES[label], (
        f"{label} changed (hash {got}, pinned {PIN_HASHES[label]}). This text states the "
        "fix-by-default rule Wade decided on 2026-09-23, or its close-time extension (Phase 328, "
        "2026-09-24), or -- for the review-skill spans -- his reviewer-placement decisions (Phase "
        "333, 2026-09-25), or Step 4c's rotation and changelog contracts (Phase 337, 2026-09-27), or "
        "the collision grade `unknown` and its rank (Phase 339, 2026-09-27), or where /auto-build's plan and "
        "revised plan are written (Phase 344, 2026-09-28), or /claim-task's ask-and-fix (Phase 345, 2026-09-29), or the scope of /auto-build's named-task lane lift (Phase 356, 2026-09-30), or check 1's notes, the `pr` pre-existing-failure ask, `## After merge` and /sitrep's failed-task section (Phase 357, ruled 2026-09-30), or what /auto-build --unattended waives and its halt marker (Phase 361, 2026-10-06), or what a /review-close --dry-run runs (Phase 362, 2026-10-07), or the Step 4d split (Phase 365, 2026-10-08), or the --agent selection and the unattended land left off (Phase 366, 2026-10-08), or that an UNREADABLE record fails an /auto-build task (Phase 371, 2026-10-10), or the unattended land turned on (Phase 375, 2026-10-11), or the arm receipt and its pilot arm (Phase 388, 2026-10-19). The hash covers the span's words, its block structure, its first line's "
        "indentation and the fence it sits in; a re-wrap or a swap among the `-`, `*` and `+` bullet markers keeps it (a numbered list does not). If the "
        "edit is a deliberate change to that rule, update the pin in the same commit "
        "(`_print_pins()`) and say so in the phase record; if it is not, it is the widening or "
        "reversal these pins exist to stop."
    )


# The pinned spans that belong inside a fence: a prompt or report template the runner
# copies. Every other span must be live prose. Checked both ways by `_pin_liveness`.
FENCED_PINS = {"review-close 2b receipt read rule", "review-close 2b prompt diff block", "auto-build usage subset", "auto-build usage unattended", "auto-build 5.2 agent name", "auto-build 5.4 stop", "auto-build zero candidates message", "claim-task stranded probe", "review-close 2b NOTES block", "review-close Step 8 close notes",
               "review-close 2b write clause", "review-close 2b run alone",
               "review-close 2b one call per entry",
               "review-close 2b one call per file",
               "review-close Step 8 documentation rows",
               "review-close Step 8 verification row", "review-close Step 8 after-merge row", "review-close Step 8 staging row",
               "schema template After merge"}


@pytest.mark.parametrize("label", sorted(PINNED_SPANS))
def test_every_pinned_span_is_live(label: str) -> None:
    """A wrapper outside the anchors -- `<!--` before the span and `-->` after it, or a
    fence around it -- turns the rule off and keeps every hash."""
    path, text, at, _ = _located(label)
    problem = _pin_liveness(path, text, at, label in FENCED_PINS)
    assert problem is None, f"{label} {problem}"


def test_a_balanced_decoy_cannot_hide_a_comment_around_a_pin() -> None:
    """Lens 5's G1, as a control: a real `<!--` before the span, balanced by a literal
    `` `-->` `` in a code span earlier on, is still an open comment."""
    decoy = "Close a comment with `-->`.\n\n<!-- retired\n\n**The rule.**\n"
    assert _comment_open(decoy, True)
    assert not _comment_open("Open one with `<!--`.\n\n**The rule.**\n", True)
    assert not _comment_open("<!-- a -->\n**The rule.**\n", True)
    assert _comment_open("<!-- a --> <!-- b\n**The rule.**\n", False)


def _anchor_count(text: str, start) -> int:
    from _prose_guard_helpers import anchor as _anchor
    pattern = start if hasattr(start, "finditer") else _anchor(start)
    return len(list(pattern.finditer(text)))


def _anchored_spans():
    for label, (path, start, _end, maintainer) in PINNED_SPANS.items():
        yield label, path, start, maintainer
    for name, (path, start, _end) in RULE_BLOCKS.items():
        yield name + " (rule block)", path, start, False
    for path, spans in LEDGER_ALLOWED.items():
        for start, _end in spans:
            yield f"{path.name} ledger span", path, start, False


def test_every_span_start_anchor_is_unique() -> None:
    """A second copy of a start anchor, earlier in the file, becomes the slice.

    Round 2's decoy: paste the pinned span, end anchor included, into an HTML comment above
    the real one, then edit the real text. Every pin read the copy and stayed green.
    """
    dup = []
    for label, path, start, maintainer in _anchored_spans():
        if maintainer and not path.is_file():
            continue
        n = _anchor_count(read(path), start)
        if n != 1:
            dup.append(f"{label}: {start[:50]!r} occurs {n} times")
    assert not dup, f"span start anchors are not unique, so a decoy copy can stand in: {dup}"


def test_pin_normalization_absorbs_legitimate_rewrites() -> None:
    """Negative control: the rewrites the lens showed a raw pin false-kills."""
    base = "1. **Fix it** — whatever module.\n2. **File a task** only when it cannot.\n- a\n- b"
    assert _pin_hash(base) == _pin_hash("1) **Fix it** — whatever\n   module.\n2) **File a task** only when it cannot.\n* a\n+ b")
    assert _pin_hash(base) != _pin_hash(base.replace("only when", "when"))
    # Structure is not absorbed: an indented block, or a merged paragraph, is a different text.
    para = "First rule here.\n\nSecond rule here."
    assert _pin_hash(para) != _pin_hash(para.replace("\n\n", "\n"))
    assert _pin_hash(para) != _pin_hash("    First rule here.\n\n    Second rule here.")


# The shipped surface a `notes.md` mention can reach a consumer through, derived from the
# tree rather than from the sites this phase edited: the lens re-introduced the ledger at
# add-task, the tasks README's Rules, and the top-level README, none of which a
# site-listed guard read. Case-insensitive, because `tasks/NOTES.md` resolves to the same
# file on macOS and Windows.
LEDGER_ALLOWED = {
    CLAIM: [RULE_BLOCKS["claim-task"][1:], ("# The pathspec stays exactly `tasks/`.", "**An untracked body is not `STRANDED`")],
    BUILD: [RULE_BLOCKS["auto-build"][1:]],
    DOCWORK: [RULE_BLOCKS["document-work"][1:]],
    ADDTASK: [("## Step 2 — Dedup", "## Step 3 — Draft"), ("## What this skill never does", "## Permissions")],
    CLOSE: [("Three tracked files are appended to across branches", "**Resolve `tasks/index.yml` from the merge stages, structurally.**")],
    REPO_ROOT / "core" / "skills" / "review-close" / "REFERENCE.md": [("### The retired notes ledger's conflict bullet", "## Step 4a-post — provenance")],
    # Phase 425 (`Q-629`): the script Step 4a's arm runs on a conflicted ledger, a reader of it.
    REPO_ROOT / "core" / "companion" / "scripts" / "resolve_append_conflict.py": [("#!/usr/bin/env python3", "\nif __name__")],
    TASKS_README: [("| `/add-task` |", "\n"), ("## The notes ledger (`notes.md`) — retired", "## Migrating from `product_roadmap.md`")],
    WORKFLOW: [("applies the **fix-by-default rule**", ", persists the `## Test decision`")],
    GUIDE: [("**Fix it in the branch — that is the default.**", "**Record the test decision.**")],
    WORKFLOW_HTML: [("Tier 3 then needed a bar of its own", "</p>")],
    # `docs/history.md` is deliberately absent. Round 2 showed a per-sentence span there
    # false-kills a historical mention (C4), and the wholesale allowance that fixed it let an
    # instruction through (L10). The page names no ledger file today; a future historical
    # mention needs its own span here, which is a cheaper failure than a silent instruction.
}


_TEXT_SUFFIXES = (".md", ".html", ".sh", ".py", ".yml", ".yaml", ".json", ".txt", ".toml",
                  ".fragment", ".example", "")
_LEDGER_RE = re.compile(r"notes\.md|tasks/notes\b", re.I)


def _shipped_files() -> list[Path]:
    """Every text file under the shipped trees, suffix-less ones included.

    Suffix-less files are real ship paths (`core/companion/git-hooks/pre-commit`), and the
    round showed a ledger instruction there passing a suffix-filtered scan (L5).
    """
    out = [REPO_ROOT / "README.md", REPO_ROOT / "install.sh"]
    for base in ("core", "docs", "packs"):
        for p in (REPO_ROOT / base).rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix in _TEXT_SUFFIXES:
                out.append(p)
    return out


def _visible(text: str) -> str:
    """Format characters removed: `notes\u200b.md` renders as `notes.md` (the round's L7b)."""
    import unicodedata
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def test_the_ledger_is_named_only_where_it_is_retired_or_still_read() -> None:
    files = _shipped_files()
    assert len(files) > 100, f"only {len(files)} shipped files found -- the population is wrong"
    stray = []
    for p in fold_steps(files):
        text = _visible(text_of(p, errors="replace"))
        hits = [m.start() for m in _LEDGER_RE.finditer(text)]
        if not hits:
            continue
        spans = []
        for start, end in LEDGER_ALLOWED.get(p, []):
            a = text.index(start)
            spans.append((a, text.index(end, a + len(start))))
        for h in hits:
            if not any(a <= h < b for a, b in spans):
                stray.append(f"{p.relative_to(REPO_ROOT)}:{text.count(chr(10), 0, h) + 1}")
    assert not stray, (
        f"`notes.md` is named outside the places that retire it or still read it: {stray}. "
        "The ledger is retired (Phase 323); a new mention is a new instruction about it."
    )


def _scratch_repo(tmp_path: Path):
    import os
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")

    def g(*args):
        return subprocess.run(["git", *args], cwd=tmp_path, env=env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(msg, files):
        for rel, body in files.items():
            f = tmp_path / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(body, encoding="utf-8")
        g("add", "-A")
        g("commit", "-q", "-m", msg)
        return g("rev-parse", "HEAD")

    g("init", "-q", "-b", "main")
    return commit


def _run(tmp_path: Path, fn, *args) -> str:
    import contextlib
    import io
    import os
    cwd = os.getcwd()
    buf = io.StringIO()
    try:
        os.chdir(tmp_path)
        with contextlib.redirect_stdout(buf):
            fn(*args)
    finally:
        os.chdir(cwd)
    return buf.getvalue()


def test_the_sysop_reading_counts_what_the_record_says_it_counts(tmp_path: Path) -> None:
    """The instrument's `sysop()` path, run end to end on a scratch repo with no remote.

    Round 1 found `sysop()` unguarded. Round 2 found the first version of this test never
    asserted the headline figures and had an empty FROM side, so 11 of 11 arithmetic
    mutations survived it. Every printed number is asserted here, and FROM carries notes and
    fixes of its own.
    """
    mod = _net_open()
    commit = _scratch_repo(tmp_path)
    q = "- [ ] <!-- id: Q-{} --> x\n"
    n0, n1 = "- 2026-01-01 · a · n0\n", "- 2026-01-02 · a · n1\n"
    log1 = "## Phase 1 (executed)\n### Also fixed\n- z\n```\nunclosed\n"
    log2 = log1 + "## Phase 2 (executed)\n### Also fixed\n- a\n- b\n"
    base = commit("base", {"REVIEW_CHECKLIST.md": "## High\n" + q.format(1) + "## Notes\n" + n0,
                           "PHASE_LOG.md": log1})
    commit("Phase 2: work", {"REVIEW_CHECKLIST.md": "## High\n" + q.format(1) + q.format(2) + "## Notes\n" + n0 + n1,
                             "PHASE_LOG.md": log2})
    # A second PR for the same phase: one close, not two (Phase 277 shipped as four PRs).
    commit("Phase 2: follow-up PR", {"PHASE_LOG.md": log2 + "text\n"})
    commit("docs: inbound triage", {"REVIEW_CHECKLIST.md": "## High\n" + q.format(1) + q.format(2) + q.format(3)
                                    + "## Notes\n" + n0 + n1})
    commit("docs: archive Q-1", {"REVIEW_CHECKLIST.md": "## High\n" + q.format(2) + q.format(3)
                                 + "## Notes\n" + n0 + n1})
    commit("docs: a diagnostic round", {"REVIEW_CHECKLIST.md": "## High\n" + q.format(2) + q.format(3) + q.format(5)
                                        + "## Notes\n" + n0 + n1})
    to = commit("Phase 2.1: correction", {"REVIEW_CHECKLIST.md": "## High\n" + q.format(2) + q.format(3) + q.format(5)
                                          + "## Decisions\n" + q.format(4) + "- 2026-02-02 · a dated decision, not a note\n"
                                          + "## Notes\n" + n0 + n1})
    out = _run(tmp_path, mod.sysop, base, to)
    # Open work: Q1 + n0 = 2 at FROM; Q2, Q3, Q5, Q4 (§ Decisions counts) + n0, n1 = 6 at TO.
    # The dated line under § Decisions is not a note.
    assert "open work   2 -> 6  (delta +4)" in out, out
    assert "closes      2\n" in out, out                       # 2 and 2.1, not three commits
    assert "net open    +2.00 per close" in out, out
    # Scoped: the Phase-1 opener is text, so Phase 2's two items count. FROM has one.
    assert "fixes       1 -> 3  (+2, 1.00 per close)" in out, out
    # +1, -1, +1: the non-phase share is +1, not the 3 a per-commit abs would give, and it is
    # subtracted once: (4 - 1) / 2.
    assert "non-phase   +1 open work from 3 non-phase commits; net open without it +1.50 per close" in out, out
    assert "full phases 1 of the 2 closes (N.M point phases excluded): net open +4.00, fixes 2.00" in out, out


def test_the_consumer_reading_counts_every_pile(tmp_path: Path) -> None:
    """`consumer()` had no test at all; round 2 walked three mutations through it."""
    mod = _net_open()
    commit = _scratch_repo(tmp_path)

    def index(**status):
        rows = "".join(
            "  - id: {i}\n    status: {s}\n    body: open/{i}.md\n".format(i=i, s=s)
            for i, s in status.items())
        return "schema_version: 1\ntasks:\n" + rows

    notes_hdr = "# Notes\n\n## Also fixed (quoted in the ledger header)\n- not a body\n\n"
    base = commit("base", {
        "tasks/index.yml": index(A="open", B="open", H="open", C="deferred", D="in_progress", E="done"),
        "tasks/notes.md": notes_hdr + "- 2026-01-01 · a · n0\n",
        "tasks/open/A.md": "# A\n\n## Also fixed\n- one\n",
    })
    to = commit("later", {
        "tasks/index.yml": index(A="done", B="done", H="deferred", C="deferred", D="in_progress", E="done",
                                 F="open", G="open"),
        "tasks/notes.md": notes_hdr + "- 2026-01-01 · a · n0\n- 2026-01-02 · a · n1\n",
        "tasks/open/A.md": "# A\n\n## Also fixed\n- one\n- two\n",
    })
    out = _run(tmp_path, mod.consumer, str(tmp_path), base, to)
    # FROM: A, B, H open + D + C deferred = 5, + 1 note = 6. TO: F, G + D + C, H deferred = 5,
    # + 2 notes = 7. H moving to deferred is not a close and not a fall.
    assert "open work   6 -> 7  (delta +1)" in out, out
    assert "closes      2\n" in out, out                       # A and B; E was already done
    assert "net open    +0.50 per close" in out, out
    # notes.md is not a body, so its quoted heading counts nowhere.
    assert "fixes       1 -> 2  (+1, 0.50 per close)" in out, out


def test_no_test_in_this_module_carries_a_skip_marker() -> None:
    """A `@pytest.mark.skip` on the pin test disables all of it, and every other test stays green.

    Round 2's S8. The module's legitimate skips are `pytest.skip()` CALLS inside a test,
    for maintainer-side files absent from the public mirror; a marker skips the test on
    every tree, which is never what this module means.
    """
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for d in node.decorator_list:
                src = ast.unparse(d)
                if any(k in src for k in ("mark.skip", "mark.xfail", "mark.skipif")):
                    bad.append(f"{node.name}: {src}")
    assert not bad, f"skip/xfail markers in the fix-by-default guards: {bad}"
