"""Phase 218 — `/review-close` Step 2b's reviewer prompt: the live-state skew warning
(`Q-268`) and the paste/retrieve threshold (`Q-270`), which Phase 496 (`Q-485` leg 3) replaced
with retrieval for every target.

Both are prompt text, so the guards here are text guards — with one discipline the
review governor keeps having to re-learn: **a text guard that a synonym satisfies is not
a guard.** Each assertion below names the specific claim, and the negative assertions
name the specific way the fix has already been softened once in this repo's history
(a sentence relocated but left behind at its old site, so both readings ship).
"""
from __future__ import annotations

import re
from pathlib import Path
from skill_runner_text import text_of

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL = REPO_ROOT / "core" / "skills" / "review-close" / "SKILL.md"


def _body() -> str:
    return text_of(SKILL)


def _flat(text: str) -> str:
    """Whitespace-flattened, so a wrapped sentence is still findable. A line-oriented
    search cannot see a claim that wrapped, which is how a shipped falsehood survived
    three correction passes in Phase 217."""
    return re.sub(r"\s+", " ", text)


# ── Q-268: the skew warning covers live state, not only git state ──

def test_the_prompt_warns_about_live_state_skew_not_only_git_skew():
    """The only skew warning was git-shaped — merge-base semantics, phantom deletions.
    An agent that measures external state on a branch whose migration has already been
    applied reads the branch's own effects as evidence the task body is false."""
    flat = _flat(_body())
    assert "## Time skew — the diff is a point in time; live state is not" in _body()
    assert ("Live state may already reflect this branch's effects: its migrations may be "
            "applied, its scripts may have been run") in flat
    assert ("check whether the diff itself is what changed the thing you measured") in flat
    assert "Say which side of the branch's effects your measurement was taken on." in flat


def test_the_skew_warning_tells_the_agent_what_to_do_when_it_cannot_tell():
    """Without this, the rule degrades to 'be careful', which is the shape that produced
    four confident false BLOCKED findings in the reported run. The default must be
    stated, and it must be the non-blocking one.

    Presence is not enough. The round kept this sentence and appended *"That said, if the
    measurement looks wrong to you, report it as a violation anyway"* — green, and the
    stated default inverted. A rule and its contradiction shipping together is worse than
    neither, because the agent picks."""
    flat = _flat(_body())
    assert ("If you cannot tell which side, say so rather than reporting a violation."
            in flat)
    skew = flat[flat.index("## Time skew"):flat.index("## Prevention Conventions")]
    for contradiction in ("anyway", "That said", "even so", "regardless", "in doubt, report"):
        assert contradiction not in skew, (
            f"the Time skew block carries a clause that undoes its own default: "
            f"{contradiction!r}"
        )


def test_the_conventions_paste_requirement_carries_no_escape_clause():
    """Same shape: the verbatim requirement kept, and *"a condensed summary of the
    subsection headings is acceptable"* appended. Green, and the requirement gone."""
    flat = _flat(_body())
    # Re-pointed by `Q-342` (widened paste), and by Phase 504 (`Q-473`: the derived set).
    i = flat.index("paste EVERY section step 1's measurement printed")
    window = flat[i:i + 700]
    for escape in ("condensed", "summary of the subsection", "is acceptable",
                   "abbreviated", "you may omit"):
        assert escape not in window, (
            f"the verbatim conventions requirement has an escape clause: {escape!r}"
        )


def test_the_retrieval_route_is_not_countermanded():
    """And again: the `git show` / `git diff` route kept, *"In practice do not run either
    command"* appended."""
    flat = _flat(_body())
    i = flat.index("Everything you need is reachable without moving `HEAD`")
    window = flat[i:i + 600]
    for countermand in ("do not run either", "In practice do not", "avoid running"):
        assert countermand not in window, (
            f"the retrieval route is countermanded in the same paragraph: {countermand!r}"
        )


def test_the_git_skew_warning_was_not_replaced_by_the_live_state_one():
    """Two different hazards. Adding the second by deleting the first would reopen the
    phantom-deletion class internal tracker #241 closed."""
    flat = _flat(_body())
    assert "Merge-base-relative — this is what the branch ADDED" in flat
    assert "Do not report missing content as removed." in flat


# ── Q-270 → Q-485 leg 3: the diff goes by retrieval, never by paste ──
#
# Phase 218 (`Q-270`) set a 1,000-line paste-or-retrieve threshold. Phase 496 (`Q-485` leg 3,
# upstream #629/#632/#633) dropped the paste arm on Wade's answer: every agent reads a checkout
# pinned at its target, the paste cost the orchestrator one copy per fleet, and a line count
# crossed the harness's byte cap. The `2b-large-diff` arm went with it. These guards pin the
# rule that replaced the threshold, and that no reading of the old one ships beside it.

REFERENCE = REPO_ROOT / "core" / "skills" / "review-close" / "REFERENCE.md"
FIX_STEP = REPO_ROOT / "core" / "skills" / "review-close" / "steps" / "4a-fix.md"


def _step_one_diff_rule(flat: str) -> str:
    """Step 2b step 1's diff paragraphs: from the rule's lead to the baseline item."""
    i = flat.index("**Hand every agent its diff by retrieval, never by paste, whatever its size.**")
    return flat[i:flat.index("2. **Capture the primary-tree baseline", i)]


def test_the_diff_goes_by_retrieval_whatever_its_size():
    rule = _step_one_diff_rule(_flat(_body()))
    assert "Each agent reads it from the checkout item 3 pins at its target." in rule
    assert ("write the target's `--stat` summary — `git diff <base> refs/heads/<branch> --stat` "
            "for a feature branch, `git diff origin/<default branch>...HEAD --stat` for the "
            "unpushed-main group") in rule
    assert "then the one retrieval command below on its own line" in rule


def test_no_reading_of_the_paste_threshold_ships():
    """Both readings shipping is the failure this module was written against: a paste arm
    left at one site while another says retrieval, and the agent picks."""
    texts = {"SKILL.md (spliced)": _body(), "steps/4a-fix.md": FIX_STEP.read_text(encoding="utf-8")}
    texts.update({f"steps/{p.name}": p.read_text(encoding="utf-8")
                  for p in sorted((SKILL.parent / "steps").glob("*.md"))})
    for name, text in texts.items():
        flat = _flat(text)
        for stale in ("1,000-line", "1,000 lines", "paste the diff verbatim",
                      "If a diff is pasted above", "refs/heads/<branch> | wc -l",
                      "...HEAD | wc -l", "Paste or retrieve",
                      # Phase 496's round (lens B): two step 1 sentences that still read the
                      # paste, and the openers that called the `--stat` block a diff.
                      "Retrieve the full diff", "the same rule as the diff threshold below",
                      "Review the diff below", "per path in the `--stat` list",
                      "2b-large-diff", "<full unified diff"):
            assert stale not in flat, f"{name} still carries the paste threshold: {stale!r}"
    assert not (SKILL.parent / "steps" / "2b-large-diff.md").exists()


def test_exactly_one_explicit_retrieval_command_per_target_shape():
    rule = _step_one_diff_rule(_flat(_body()))
    # Phase 496's round (lenses A and B): the pinned commit, not the live branch ref, so the
    # diff and the files the reviewer reads in its pinned checkout are one revision.
    feature = ('`python3 sysop/scripts/git_ro.py "<absolute path to the pinned checkout>" '
               'diff <base> <PIN>`')
    group = ('`python3 sysop/scripts/git_ro.py "<absolute path to the pinned checkout>" '
             'diff origin/<default branch>...<PIN>`')
    assert rule.count(feature) == 1 and rule.count(group) == 1, rule
    # Two retrieval commands, one per target shape, and no third diff command offered.
    assert rule.count("python3 sysop/scripts/git_ro.py") == 2, rule
    for cmd in (feature, group):
        assert "HEAD" not in cmd
    assert "**Emit exactly one of these to the agent, and no other diff command:**" in rule
    assert "Do not offer a second form beside it" in rule
    assert "and never with `HEAD` on either end.**" in rule


def test_the_prompt_requires_the_hunks_and_says_how_to_page_them():
    flat = _flat(_body())
    i = flat.index("## Diff <the target's `--stat` summary, then step 1's retrieval command "
                   "on its own line>")
    block = flat[i:flat.index("## Time skew", i)]
    assert ("Run the retrieval command and read the hunks before reviewing — a `--stat` line "
            "is a file list, not a review.") in block
    # Phase 496's round (lenses A and B, both reproduced): `--stat` shortens long paths and
    # writes renames as `a => b` outside a terminal, and `-- <that>` printed nothing at exit 0.
    assert ("If its output is cut short or saved to a file, run it again with `--name-status` "
            "added to list the paths, then once per listed line with `-- <path>` at the end "
            "(both paths of an `R` line). Never page from the `--stat` lines: they shorten long "
            "paths. An empty result for a listed path is a failed read; say so.") in block
    assert "The diff above is everything you need" not in flat


def test_the_fix_recheck_takes_the_same_retrieval_form():
    flat = _flat(FIX_STEP.read_text(encoding="utf-8"))
    assert ("`## Diff` carries `git diff <fix-sha>^ <fix-sha> --stat`, then the retrieval command "
            "`python3 sysop/scripts/git_ro.py \"<absolute path to the pinned checkout>\" diff "
            "<fix-sha>^ <fix-sha>`, as Step 2b step 1 says.") in flat


def test_the_diff_basis_is_still_never_substituted_as_an_argument():
    """Kept from the threshold's guard: the table defines the basis as a WHOLE command, so
    `git diff <diff-basis>` expands to `git diff git diff ...` and fatals."""
    body = _body()
    assert "git diff <diff-basis>" not in body
    assert "git diff --stat <diff-basis>" not in body


def test_the_reference_keeps_the_measurement_and_its_caveat():
    """Dimension 10: the rationale left the runner for `REFERENCE.md`, and it must still name
    its population, agree with it, and say what was never measured."""
    flat = _flat(REFERENCE.read_text(encoding="utf-8"))
    i = flat.index("## Step 2b — the diff by retrieval")
    sec = flat[i:flat.index("## Step 2d — provenance", i)]
    assert "88, 224, 272, 273, 332, 366, 641, 2141, 2376 and 13,606 lines" in sec
    m = re.search(r"(\w+) of (\w+) under (\d+) lines", sec)
    assert m, "the summary clause is gone"
    words = {"seven": 7, "eight": 8, "nine": 9, "ten": 10, "six": 6}
    values = [88, 224, 272, 273, 332, 366, 641, 2141, 2376, 13606]
    assert words[m.group(2)] == len(values)
    assert words[m.group(1)] == sum(1 for v in values if v < int(m.group(3)))
    assert ("nobody had measured whether a retrieval-only reviewer finds what a pasted-diff "
            "reviewer finds") in sec
    assert "The orchestrator pays for a paste twice, once per fleet." in sec
    assert "A line count is not a byte count." in sec
    assert "never `HEAD`" in sec


def test_the_do_not_mutate_paragraph_still_gives_a_retrieval_route():
    """Removing the dangling sentence must not remove the reason the paragraph is
    survivable: an agent told not to move `HEAD` needs to be told how to read anyway."""
    flat = _flat(_body())
    assert ("Everything you need is reachable without moving `HEAD`: read any revision's "
            "file content with `git show <sha>:<path>` and any revision's changes with "
            "`git diff <base>...<tip>`.") in flat
    assert "no `git checkout`, `switch`, `reset`, `stash`," in flat


def test_the_prompt_still_pastes_the_conventions_section_verbatim():
    """The threshold is about the diff. Nothing here weakens the requirement that the
    agent routes against the project's own conventions text, unfiltered.

    Re-pointed by `Q-342` (widened paste). The requirement it guards is the same
    one and now covers more: every section in the rule-bearing set, verbatim,
    each under its own heading.
    """
    flat = _flat(_body())
    # Phase 504 (`Q-473`): the set is what step 1's measurement printed.
    assert ("paste EVERY section step 1's measurement printed, from CLAUDE.md "
            "verbatim — each under its own original `## <name>` heading, including "
            "every subsection. Do not pre-filter, merge or rename sections or "
            "subsections") in flat
