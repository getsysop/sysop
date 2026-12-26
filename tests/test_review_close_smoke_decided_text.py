"""Hash pins over the `/review-close` text Phase 330 decided (`Q-568`, `Q-528`, `Q-580`,
`Q-609`), in the shape `test_review_loop_decided_text.py` uses for Phase 329's.

The behaviour these spans describe is executed elsewhere
(`test_review_close_smoke_held_and_tip.py`, `test_prescan_merge_gate.py`). What a test
cannot execute is the prose the runner acts on: the four answer options, the halt rule
that asks transient from structural, the filing and its stop path, what gets recorded
and what never is, and the Exit 0 arm's markers. A substring check survives a negation or
a contradicting sentence beside the right one; a hash over the decided span does not. A
re-wrap or a list-marker swap keeps a hash, and anchors carry no list marker.

**A red here is not necessarily a defect.** If the edit is a deliberate change to one of
these rules, move its pin in the same commit (regenerate with `_print_pins()`) and say so
in the phase record.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from _reversal import slice_between
from test_fix_in_branch_tier import (_ARM_DIGEST, _anchor_count, _pin_hash, _pin_liveness, _pin_norm,
                                     _pin_quoted, _pin_span)
from skill_runner_text import text_of

REPO = Path(__file__).resolve().parents[1]
CLOSE = REPO / "core" / "skills" / "review-close" / "SKILL.md"
SCHEMA = REPO / "core" / "companion" / "tasks" / "schema.md"

# label: (path, start, end, fenced). Starts carry no list marker. `fenced` marks a span that
# belongs inside its fence (a template); `_pin_liveness` checks it both ways.
SPANS: dict[str, tuple[Path, object, object, bool]] = {
    "3c output contract": (CLOSE, "If the output's first line is `NO_SMOKE_REQUIRED`",
                           "**2. For each signal, call `AskUserQuestion`.**", False),
    "3c options": (CLOSE, "**2. For each signal, call `AskUserQuestion`.**", "**3. Halt rules.**", False),
    "3c halt rules": (CLOSE, "**3. Halt rules.**", "**4. Record outcomes for Step 8.** The tally", False),
    "3c record": (CLOSE, "**4. Record outcomes for Step 8.** The tally",
                  # Phase 411's round (lens B, F12): to the refusal's span, fence close included.
                  "A `REFUSING:` line records nothing and changes nothing.", False),
    "3c refusal": (CLOSE, "A `REFUSING:` line records nothing and changes nothing.",
                   "## Step 3b: Prepare Worktrees for Merge", False),
    # Round 1 (lens 2): prose this phase decided, outside every span, took a contrary rule with
    # the phase's guards green. These three spans and the widened refusal span close that for
    # the phase's own text; older Step 3c prose stays unpinned (round 2, `Q-560`'s class).
    "3c intro": (CLOSE, "Some features can't be verified by automated checks", "\n\n", False),
    "3c step-1 output": (CLOSE, "Its first line is either `NO_SMOKE_REQUIRED`", "\n\n", False),
    "3c linkage": (CLOSE, _pin_quoted("**Task linkage also has two sources"), "\n\n", False),
    "4a-post exit 0": (CLOSE, "**Exit 0** — **not automatically clean", "**Non-zero** —", False),
    "step 8 manual smoke": (CLOSE, "Manual smoke:  <N confirmed", "\nVerification:", True),
    "step 8 pre-scan": (CLOSE, "pre-scan <clean | clean, but not every check",
                        "| ran via the consumer's list", True),
    "schema skill behavior": (SCHEMA, "**Skill behavior** (`/review-close` Step 3c", "\n\n", False),
    # Phase 351 (`Q-627`): where a waived smoke FAIL's output is recorded, per Step 4d shape.
    "4d smoke FAIL in the PR": (CLOSE, "**When Step 3c recorded a `failed-waived` signal, the PR carries its output.**",
                                "\n\n", False),
    "schema where the procedure lives": (SCHEMA, "**Where the procedure lives.**", "\n\n", False),
    "schema field optional": (SCHEMA, "Field is purely optional.", "\n\n", False),
}

PINS = {
    # Regenerate with:  .venv/bin/python3 -c "import sys; sys.path.insert(0,'tests'); import test_review_close_smoke_decided_text as T; T._print_pins()"
    "3c output contract": "51a98fd91a2e3c97",  # Phase 505 (Q-628, Wade 2026-11-25): the EXECUTOR RESULT: line and its block are defined, evidence never an answer; round 1: a NONE line, the accept wording only on a PASS that names this procedure's steps, a prepare's Option note; Phase 492 (Q-739): PREVIOUSLY ANSWERED covers a landed branch, and the LANDED CHECK line is defined (the ALREADY MERGED block line is the arm's, round 1); Phase 411 (P5): the span runs through the signal arm's stub and its `loaded` header (`steps/3c-signals.md`), its digest hashed as `<digest>` (the battery's C02); Phase 359: a body is read as it will merge, a fenced `#` ends no section (`Q-638`, `Q-639`)
    "3c options": "81206a3aa837903b",  # Phase 566 (Q-817, Q-818): where a drive runs, and the ask again when it cannot; Phase 505 (Q-628, Wade 2026-11-25): the result is presented with the signal, and option 2 keeps its label while its description covers accepting a quoted PASS; round 1: a NONE line, the accept wording only on a PASS that names this procedure's steps, a prepare's Option note; Phase 492 (Q-739): the ALREADY MERGED: line is defined and presented with the signal; Phase 362: under --dry-run, three options, record and file nothing, a halt ends the dry run. Before it, Phase 351
    "3c halt rules": "f97a37dca2e23ecf",  # Phase 525's round (lens B): the Stop filing says to leave a remaining index difference; Phase 525's round (lens A): an `is not at a commit` error may follow a landed commit; Phase 525 (`Q-804`): the Stop filing commits through `close_index.py --file smoke`, from HEAD's index plus the filed ids, and drops `/add-task` Step 5.3's working-tree validator; Phase 505 (Q-628, round 1): the face-value line names a human accepting an executor's quoted PASS; Phase 422 (`Q-665`): the Stop filing commit is chained after `git_check.py head-is "<default branch>"`, in place of a hand-read of HEAD; Phase 351
    "3c record": "d223f68d29301154",  # Phase 411's round (lens B, F12): the span runs to the refusal, the recorder's closing fence included; Phase 351
    "3c refusal": "9c6bb6aa4c00b52c",  # Phase 357: the new-project note points a post-merge procedure at `## After merge` (`Q-313`)
    "3c intro": "2076398e30e5eafa",  # Phase 351
    "3c step-1 output": "c59c69994350f6ba",
    "3c linkage": "e60739eb7794096e",  # Phase 421 (`Q-665`): the approved branches are passed as arguments; Phase 386: the heredoc it names became a shipped script (`Q-409` P3)
    "4a-post exit 0": "b3fd27c1660675ed",  # Phase 503's round 1 (lens B M2): the stub's trigger names a kill and its closing sentence a killed scan, which continue. Phase 430's round (lens A): the stub's lead names only what loads the arm. Phase 430 (P5): the span ends at the Non-zero arm, now in `steps/4a-post-prescan.md`, so it holds the stub and the arm's header too
    "step 8 manual smoke": "c137a9a7592c1d81",  # Phase 492 (Q-739): carries the LANDED CHECK line; Phase 359: names the MERGE NOT READ: line
    "step 8 pre-scan": "c94d934f525d174f",
    "schema skill behavior": "1995be8d61749699",  # Phase 492 (Q-739): a landed branch's recorded answer is honoured and its unanswered signal is asked, marked; Phase 373: a held doc links no task on its own `hold:` too, and any approved tip can release a hold (Phases 351, 353); the read is unchanged
    "4d smoke FAIL in the PR": "6f11ec8c51347c94",  # Phase 351
    "schema where the procedure lives": "72845116e3405a1a",  # Phase 566 (Q-817, Q-818): an executor writes an unrun check here; Phase 359: a body is read as it will merge, a fenced `#` ends no section (`Q-638`, `Q-639`)
    "schema field optional": "4a70efd8916ede15",  # Phase 359: a body is read as it will merge, a fenced `#` ends no section (`Q-638`, `Q-639`)
}


def _located(label: str) -> tuple[str, str, int]:
    path, start, end, _ = SPANS[label]
    text = text_of(path)
    span = slice_between(text, start, end, label)
    return text, span, text.index(span)


def _span(label: str) -> str:
    """The slice, with the context `_pin_span` puts back (first-line indentation, and the
    enclosing fence's opener)."""
    text, span, at = _located(label)
    span = _pin_span(SPANS[label][0], text, at, span)
    assert len(_pin_norm(span)) > 60, f"{label}: the pinned span is nearly empty — anchors drifted"
    return span


def _pinned(label: str) -> str:
    """What a pin hashes: the span, with any arm digest written as `<digest>`. A span over a
    spliced step file holds its `loaded` digest, which a legal re-wrap of the arm moves; the
    digest has its own test (Phase 411's battery, C02; `test_fix_in_branch_tier._pinned`)."""
    return _ARM_DIGEST.sub(r"\1<digest>", _span(label))


def _print_pins() -> None:
    for label in SPANS:
        print(f'    "{label}": "{_pin_hash(_pinned(label))}",')


@pytest.mark.parametrize("label", sorted(SPANS))
def test_the_decided_smoke_gate_text_is_pinned(label: str) -> None:
    got = _pin_hash(_pinned(label))
    assert label in PINS, f'{label}: no pin recorded; add "{label}": "{got}"'
    assert got == PINS[label], (
        f"{label} changed (hash {got}, pinned {PINS[label]}). Phase 330 decided this text. "
        "If the edit is deliberate, move the pin in the same commit and record why; if not, "
        "it is the reversal this pin exists to stop.")


@pytest.mark.parametrize("label", sorted(SPANS))
def test_every_span_start_anchor_is_unique(label: str) -> None:
    path, start, _, _ = SPANS[label]
    assert _anchor_count(text_of(path), start) == 1, label


@pytest.mark.parametrize("label", sorted(SPANS))
def test_every_span_is_live(label: str) -> None:
    text, _, at = _located(label)
    problem = _pin_liveness(SPANS[label][0], text, at, SPANS[label][3])
    assert problem is None, f"{label} {problem}"


def test_every_pin_has_a_span() -> None:
    assert set(PINS) == set(SPANS), set(PINS) ^ set(SPANS)
