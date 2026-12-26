"""Phase 568 (`Q-827`, the executor leg; Wade's rulings of 2026-12-25).

- A killed check is named in the envelope's `UNMEASURED:` line and does not stop the auto-mode chain.
- A line that is missing is reported as not stated, and is not a malformed envelope.
- A failure proved to predate the branch is fixed or filed; one not proved is the branch's.

The parser's half is in `tests/test_parse_subagent_envelope.py`. `tests/test_fix_in_branch_tier.py`
pins the rules' text whole; these say what each sentence is for, and hold the envelope lines, which no
pin covers.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
TEXT = {n: (REPO / "core/skills" / n / "SKILL.md").read_text(encoding="utf-8") for n in ("claim-task", "auto-build")}
CLAIM, BUILD = TEXT["claim-task"], TEXT["auto-build"]
OPENER = "**To call a failure older than this branch, prove all three.**"
OLD = {"claim-task": ("5a. " + OPENER, "\\\n5b. ", "<CLAIM_ID>", "item 2b"),
       "auto-build": ("4b‑old. " + OPENER, "\\\n4c. ", "<TASK_ID>", "item 3‑tier")}
GATES = {"claim-task": "\n5. **Run the consumer's pre-merge", "auto-build": "\n4b. **Run the consumer's pre-merge"}


def _cut(text: str, start: str, end: str) -> str:
    assert text.count(start) == 1, (text.count(start), start)
    return text.split(start, 1)[1].split(end, 1)[0]


def _old(name: str) -> str:
    start, end, probe, tier = OLD[name]
    return _cut(TEXT[name], start, end).replace(probe, "<ID>").replace(tier, "<TIER>")


def _envelope(name: str) -> str:
    prompt = _cut(TEXT[name], *{"claim-task": ("**START OF EXECUTOR PROMPT**", "**END OF EXECUTOR PROMPT**"),
                                "auto-build": ("**START OF EXECUTION AGENT PROMPT**", "**END OF EXECUTION AGENT PROMPT**")}[name])
    [block] = [b for b in re.findall(r"```yaml\n(.*?)\n```", prompt, re.S) if b.startswith("TASK:")]
    return block


def test_the_two_executors_judge_an_old_failure_alike():
    assert _old("claim-task") == _old("auto-build")


def test_an_old_failure_is_proved_at_the_fork_point():
    rule = _old("claim-task")
    assert "Otherwise it is this branch's." in rule
    assert "`git merge-base refs/heads/<default branch> HEAD`" in rule
    assert 'git worktree add --detach "${TMPDIR:-/tmp}/sysop-fork-probe-<ID>"' in rule
    assert "**The same failure, with the same error, is there at the fork point**" in rule
    assert "and the same command from that directory" in rule and "never a directory" in rule
    # A leftover makes the add refuse, so the way out has to come with it.
    assert "When the add refuses because an earlier run left a probe there, remove that one the same way and add again." in rule
    assert "not a bare exit code, a collection error or a run that stopped early" in rule
    assert "**The probe ran its own code.**" in rule and "means it tested the wrong tree" in rule
    # The probe borrows the branch's dependencies, so a branch that upgraded one breaks both trees.
    assert "When this branch changed something the probe shares" in rule
    assert "**A finding from a check of changed files only is never old.**" in rule


def test_an_old_failure_is_fixed_or_filed_and_never_dropped():
    rule = _old("claim-task")
    assert "gets <TIER>'s outcome 1 or 2, never 3:" in rule
    assert "with the command, what failed and the fork-point commit in the task's body" in rule
    assert "`PRE-EXISTING: <command>, also fails at <commit>, filed as <TASK-ID>`" in rule
    assert "does not stop `STATUS: EXECUTED`" in rule
    # /auto-build's two `FAILED` sentences yield to the item, or the ruling is dead there.
    assert "with the stderr in `ERROR`, unless item 4b‑old proves the failure old" in BUILD
    assert "A failure item 4b‑old proved old and filed is not one of these." in BUILD


@pytest.mark.parametrize("name", sorted(TEXT))
def test_the_envelope_asks_for_the_killed_checks(name):
    [line] = [ln for ln in _envelope(name).splitlines() if ln.startswith("UNMEASURED:")]
    item = GATES[name].strip().split(".", 1)[0]
    assert line == (f"UNMEASURED: <each item {item} command whose last run was killed, as its TIMEOUT: or KILLED: "
                    'line, all on this one line joined by " ; "; else "none">')
    gate = _cut(TEXT[name], GATES[name], "\\\n" + OLD[name][0])
    assert "write the same in the envelope's `UNMEASURED:` line" in gate


def test_a_line_that_is_missing_is_reported_and_is_not_malformed():
    report = _cut(CLAIM, "**Then print what no check measured, under the report below.**", "\n\n")
    notes = _cut(BUILD, "**Then copy what no check measured.**", "\n\n")
    for text in (report, notes):
        assert "the `UNMEASURED:` line of its return text" in text
        # The quoted lines come first, whatever the field says: the field can be missing, or name one kill of two.
        assert text.index("every `TIMEOUT:` and `KILLED:` line") < text.index("`unmeasured`")
        assert "With no value and no quoted line," in text and "`UNMEASURED: not reported`" in text
    assert "An unstated value is not a malformed envelope" in report
    assert "(missing keys other than `UNMEASURED:`," in BUILD


def test_the_killed_checks_are_printed_whatever_the_status():
    for arm in ("**On `STATUS: BLOCKED`**", "**On `STATUS: FAILED`**"):
        assert "any `PRE-EXISTING:` line and what no check measured, as above" in _cut(CLAIM, arm, "\n\n"), arm
    [collect] = [ln for ln in BUILD.splitlines() if ln.startswith("1. Collect that agent's result.")]
    assert "**When the status is `FAILED` too**, recovered or not, copy what no check measured" in collect


def test_auto_build_reports_failed_only_when_the_fix_did_not_work():
    budget = _cut(BUILD, "7. On exception or test failure", "\n\n")
    assert "If it still fails, or it was item 5b's `/document-work`, which is not retried, emit envelope with `STATUS: FAILED`" in budget


def test_auto_build_holds_the_value_before_it_deletes_the_file():
    [collect] = [ln for ln in BUILD.splitlines() if ln.startswith("1. Collect that agent's result.")]
    assert collect.index("Hold the file's `unmeasured` value") < collect.index("`rm -f sysop/runtime/subagent-envelopes/")
    assert "Then take the `unmeasured` value item 1 held" in BUILD
    assert "copy what no check measured" in _cut(BUILD, "Its follow-on lines apply as well:", "\n\n")


def test_a_killed_check_does_not_stop_the_chain():
    chain = _cut(CLAIM, "**Auto-mode chaining.**", "\n\n")
    assert "**A killed or unreported check does not skip the chain, and neither does a `PRE-EXISTING:` line:**" in chain
    skips = _cut(chain, "Skip the chain when", "That catalogue's other two rows")
    assert not re.search(r"TIMEOUT|KILLED|UNMEASURED|PRE-EXISTING", skips, re.I)


def test_the_answers_run_reports_its_own_notes():
    row = _cut(CLAIM, "- **`EXECUTED`**: re-run Step 8's stranded-body check", "\n- ")
    assert "any `UNRUN CHECK:`, `IGNORED-REF:` or `PRE-EXISTING:` line it quoted" in row
    assert "what no check of its own measured, read from its message and envelope as Step 8 does" in row
    arms = _cut(CLAIM, "- **`NO_COMMIT` or `REWRITTEN`**", "\n\nEvery arm but")
    blocked, failed = _cut(arms, "- **`BLOCKED`**:", "\n- "), arms.split("- **`FAILED` or `MALFORMED`**:", 1)[1]
    for arm in (blocked, failed):
        assert "`PRE-EXISTING:` line" in arm and "what no check measured" in arm
    assert "the uncommitted files" in blocked


def test_each_status_says_when_it_applies():
    meanings = _cut(CLAIM, "- **`EXECUTED`**: the plan is implemented and committed.", "\n\nPrint your step outputs")
    blocked = _cut(meanings, "- **`BLOCKED`**:", "\n- ")
    assert "cannot be finished without an answer only the human has" in blocked
    # A claimed migration or auth task is ordinary work; only an uncalled-for one stops.
    assert "a never-list change that neither the task nor its approved plan calls for" in blocked
    assert "a check still fails that you could neither fix nor prove old" in _cut(meanings + "\n- ", "- **`FAILED`**:", "\n- ")
    assert "is never `BLOCKED`" in blocked and "name in your final message what you left uncommitted" in blocked


def test_a_batch_records_in_its_commit_message():
    rule = _cut(CLAIM, "**A review batch (`BATCH-<N>`) has no body file.**", "\n\n")
    assert "items 2b, 3 and 6b" in rule and "item 7's commit message" in rule and "Skip item 3's read-back" in rule
    readback = _cut(CLAIM, "**Then verify the record the executor was told to write,", "\n\n")
    assert "**Review batches skip this read-back:**" in readback
