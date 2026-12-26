"""`/review-close`'s Bash timeout and the split re-run of a killed command (Phase 503).

`Q-331`: the skill named no Bash `timeout`, so a runner could leave both verification passes at
the tool's 120 s default, while `/auto-fix` and `/auto-judge` pass `timeout: 600000`. `Q-332`:
the could-not-measure arm ended at "stop" with no sanctioned way forward, and was named after one
cause (upstream #602: an out-of-memory kill is not a timeout). Wade ruled (2026-11-24) that the
one way forward is a split into a marker expression and its negation; after the round showed the
construction fails when the base selection comes from `PYTEST_ADDOPTS` or a `conftest.py`, he
ruled that the legs' collections must equal the command's, and that a kill at Step 3 is recorded
and the close continues. `Q-788`: Step 3's run-level item-5 stop read "no source produced a
command list", which a surface detected but gated out appeared to satisfy.

Step 3's words are pinned verbatim in `test_review_close_reference_pins.py`, and the arm's spans
by hash in `test_fix_in_branch_tier.py`. These tests name the properties those pins protect, each
by the whole sentence that carries it, so a contradiction placed beside a phrase cannot satisfy
them.
"""

import re
from pathlib import Path

from skill_runner_text import text_of

REPO = Path(__file__).resolve().parent.parent
SKILLS = REPO / "core" / "skills"
CLOSE = SKILLS / "review-close"
SKILL = text_of(CLOSE / "SKILL.md")  # spliced: the arms read where the runner reads them
FAILURE = (CLOSE / "steps" / "4a-post-failure.md").read_text(encoding="utf-8")
PRESCAN = (CLOSE / "steps" / "4a-post-prescan.md").read_text(encoding="utf-8")
PREPARE = (CLOSE / "steps" / "prepare-resume.md").read_text(encoding="utf-8")
WORKFLOW = (REPO / "core" / "companion" / "docs" / "WORKFLOW.md").read_text(encoding="utf-8")


from _prose_guard_helpers import flat_stripped as flat  # noqa: E402


def section(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i:text.index(end, i)]


STEP_3 = flat(section(SKILL, "## Step 3: Run Verification", "## Step 3b"))
POST = flat(section(SKILL, "### 4a-post.", "### 4b."))
F = flat(FAILURE)


def test_both_passes_and_the_pre_scan_pass_the_siblings_timeout():
    assert "Pass `timeout: 600000` to each Bash tool call (10 min)" in STEP_3
    # 4a-post inherits Step 3's invocation rules by an enumerated list; the timeout must be on it.
    assert re.search(r"Everything Step 3 says about invocation still holds and is not restated: "
                     r"the `timeout: 600000`", POST)
    # At 3a itself, between the scan's command block and the paragraph after it.
    block = flat(section(SKILL, "3a. **Run the Sysop pre-scan", "**This is a Sysop-owned gate"))
    assert block.endswith("``` Pass `timeout: 600000` to the Bash tool call, as for item 3's list.")
    for sibling in ("auto-fix", "auto-judge"):
        text = (SKILLS / sibling / "SKILL.md").read_text(encoding="utf-8")
        assert "timeout: 600000" in text, f"/{sibling} no longer names the value this skill copies"


def test_the_claim_time_verification_runs_pass_it_too():
    for skill in ("claim-task", "auto-build"):
        text = flat(text_of(SKILLS / skill / "SKILL.md"))
        assert "Pass `timeout: 600000` to each Bash tool call (10 min). A command the tool kills" in text, skill
        assert ("`KILLED: <command> — <cause>`, write the same in the envelope's `UNMEASURED:` line, "
                "and change no code for it.") in text, skill
        # The orchestrator relays the line, or the report shows an unmeasured run as executed.
        assert "measured nothing. With no value and no quoted line," in text and "`UNMEASURED: not reported`" in text, skill
    assert "Treat any other non-zero exit like an implementation finding — fix the cause," in flat(text_of(SKILLS / "claim-task" / "SKILL.md"))
    # /auto-build treats a non-zero exit as a finding to fix; a kill must be carved out of that.
    build = flat(text_of(SKILLS / "auto-build" / "SKILL.md"))
    assert ("A command the tool kills answered nothing and is not a finding: report it in your final "
            "message as `TIMEOUT: <command>`, or `KILLED: <command> — <cause>`, write the same in "
            "the envelope's `UNMEASURED:` line, and change no code for it. Treat any other non-zero exit like an implementation finding:") in build


def test_a_kill_at_step_3_is_recorded_and_the_close_continues():
    assert re.search(r"A command killed before it answered, in the foreground or as a background job, "
                     r"answers nothing: report `TIMEOUT: <command>` on Step 8's pre-merge slot when "
                     r"the timeout killed it, `KILLED: <command> — <cause>` when anything else did "
                     r"\(low memory, a cancellation\), not as a failure\. Leave it not run, and continue:"
                     r" `4a-post` runs it again on the merged tree, where "
                     r"a killed test command can be split\.", STEP_3)
    row = flat(section(SKILL, "Verification:  pre-merge", "merged-tree (4a-post)"))
    assert "| TIMEOUT: <command> | KILLED: <command> — <cause>: not run; 4a-post runs it>" in row
    assert "Item 5's ask, a silently denied command and a killed one leave Step 3 not run," in STEP_3
    assert "**Step 3:** item 5's ask, a silently denied command, or a killed one records no question." in flat(PREPARE)


def test_the_runner_never_appends_a_command_of_its_own():
    """A background `<gate> > f 2>&1; echo …` reported exit 0 while the file said `1 failed`.
    The compounds Step 3 prescribes itself (`cd frontend && …`) stay as written."""
    assert ("Run it as written: never append a command of your own (`; echo \"$?\"`), whose status "
            "would then be the one reported.") in STEP_3
    assert "followed by another command" not in STEP_3
    assert "`cd frontend && npm run build && npm run test`" in STEP_3


def test_the_arm_names_the_class_and_still_stops():
    assert ("A command killed before it answered, by the Bash tool's timeout or by anything else "
            "(low memory, a cancellation), in the foreground or as a background job, answers "
            "nothing.") in POST
    assert ("or `KILLED: <command> — <cause>` for a kill the timeout did not make, and then stop "
            "per item 4,") in POST
    i = POST.index("could not be measured is neither a pass nor a failure")
    assert "then stop per item 4" in POST[i:i + 1600]
    assert "item 4's arm says how a killed test command may be re-run" in POST
    assert "or reported `TIMEOUT` or `KILLED`, once item 3" in POST


def test_the_split_runs_before_anything_that_reads_a_failure():
    """A kill is not a failure. The fix-commit test drops a kept `4a-fix` commit and re-runs;
    reached on a kill, it rewrites history on no evidence."""
    split = FAILURE.index("**A command reported `TIMEOUT` or `KILLED` starts here")
    assert split < FAILURE.index("**If `4a-fix` kept a fix commit, test it before anything below**")
    assert split < FAILURE.index("**Under `--headless`, neither arm below can be established")
    assert split < FAILURE.index("**The inherited-failure arm fires only when all three hold.**")
    assert "goes to the fix-commit test and the arms below only from a run that failed" in F
    # A whole re-run is for a kill whose cause has gone, never a second timeout at the same one.
    assert ("A `KILLED` command may first be re-run whole, once, when what killed it has gone (a "
            "concurrent job that has ended): its answer is the command's, and Step 8 says it took "
            "two attempts.") in F


def test_the_split_is_a_marker_expression_and_its_negation():
    assert ('re-run it as two legs only when it is a pytest command: `-m "<X>"` and '
            '`-m "not (<X>)"`, every other argument unchanged.') in F
    # A second -m replaces the first (measured, pytest 9.0.3), so an existing selection is
    # joined with `and`, from whichever source pytest reads it.
    assert ('A second `-m` replaces the first, so if the command already passes `-m "<E>"`, or else '
            "`PYTEST_ADDOPTS` or the configuration's `addopts` does, the legs are "
            '`-m "(<E>) and (<X>)"` and `-m "(<E>) and not (<X>)"`.') in F
    assert ("A wrapper script that does not pass `-m` and `--collect-only` through to pytest is not "
            "a pytest command here.") in F


def test_the_legs_collections_must_equal_the_commands_before_they_run():
    """The construction fails where the runner cannot see the base selection; the comparison
    does not (Wade, 2026-11-24, after the round's fixture)."""
    i = F.index("**First, compare collections.**")
    assert i < F.index("**Then run each leg**")
    assert ("Run the command and each leg with `--collect-only -q --verbosity=-1` added, which prints "
            "one test ID per line whatever verbosity the configuration sets, every other argument "
            "unchanged. Each leg must collect at least one test, no test may be in two legs, and "
            "together the legs must collect exactly the command's tests. Anything else, such as a "
            "`-m` default a `conftest.py` sets: the split measured nothing. Choose another "
            "expression, or the kill stands: stop.") in F
    assert ("split that leg the same way, by another expression joined to its own with `and`, "
            "collections compared again.") in F


def test_each_leg_outcome_has_its_own_disposition():
    assert ("**Every leg exits 0:** report `PARTITIONED:` on Step 8's `Verification:` line, naming "
            "each leg's selection, count the command once, and continue to item 5 unless another command "
            "failed.") in F
    assert "A re-run of this step, such as Rule B's, runs the same legs, collections compared again." in F
    assert "A leg you cannot split, such as a single test, leaves the kill standing: stop." in F
    # A failing leg waits for the others: the pre-existing ask must not proceed on half a suite.
    assert ("**A leg exits non-zero and names failing tests:** the command failed, once every other "
            "leg has answered, by exiting 0 or naming its own failures. Until then the kill stands.") in F
    assert ("**A leg exits non-zero and names no failing test** (a whole-run check such as a coverage "
            "floor that a leg fails on its own): the split measured nothing. Choose another "
            "expression, or stop on the kill.") in F
    assert ("**No other split counts.** Test paths, two positive selections, or any command with no "
            "such selection (a build, a lint): nothing proves the legs cover the whole command, so "
            "the kill stands: stop.") in F
    assert ("Under `--headless` the split runs too, and a leg the permission mode denies leaves the "
            "kill standing.") in F


def test_step_8_names_each_shape():
    row = flat(section(SKILL, "Verification:  pre-merge", "pre-scan <clean"))
    assert "| KILLED: <command> — <cause>: the same, for a kill the timeout did not make" in row
    assert ("| PARTITIONED: <command> — <K> legs (each leg's selection), each exited 0, their "
            "collections equal to the command's.") in row
    assert "`<command>: 2 attempts, the first KILLED — <cause>` for a whole re-run." in row
    pre = flat(section(SKILL, "pre-scan <clean", "— 4a-post item 3a."))
    assert "| could not run — killed: <cause>" in pre


def test_a_killed_pre_scan_reaches_its_arm_and_continues():
    assert "**A non-zero exit, a kill, or no `sysop/scripts/run_checks.sh` to run**" in POST
    assert "or the pre-scan under 3a's **Non-zero** arm (a killed scan continues)" in POST
    f = flat(PRESCAN)
    kill = f.index("**Killed before it answered**, by the Bash tool's timeout or by anything else")
    assert kill < f.index("**The environment cannot run it")
    assert "Report `pre-scan: could not run — killed: <cause>` and continue as that arm says." in f


def test_a_surface_gated_out_produces_no_command_for_the_run_level_stop():
    """`Q-788`. The stop fires on a run that arms nothing while touching code; an unclaimed
    code file beside an armed command stays a report (`RC-3-3`)."""
    assert ("**A detected surface produces a command only for the files it claims:** with no "
            "declared list, if item 3's gate over those lists together would arm no command "
            "while one of them holds a code file, no source produced one, so ask here.") in STEP_3
    assert ("A code file left unclaimed beside an armed command goes on `Unverified surfaces:` "
            "and is not this stop.") in STEP_3


def test_the_spec_names_the_could_not_measure_disposition():
    step = flat(section(WORKFLOW, "5b. **Run verification — the merged-tree pass**", "\n6. "))
    assert ("A command killed before it answered is neither a pass nor a failure: it is reported "
            "`TIMEOUT` (the Bash tool's timeout) or `KILLED` (anything else, such as low memory) and "
            "the close stops, unless it is a pytest command that, re-run as one marker expression "
            "and its negation whose collections together equal the command's, exits 0 in every leg "
            "(`PARTITIONED`).") in step
    assert ("The pre-merge pass reports a kill the same way and continues, leaving the command to "
            "this pass; a killed pre-scan is reported as not run, and the close continues.") in step
