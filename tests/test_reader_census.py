"""Guards for `tools/reader_census.py` — the `Q-409` campaign's measuring instrument.

`tools/` has no shipped runner, so a maintainer-side script's only way into CI is a test module
that imports it — a checker nothing runs is a checker that rots.

**And `tools/` is stripped from the public mirror** (`tools/make_public_mirror.sh`), where the
same suite is a required check, so everything here loads LAZILY and skips when the script is
absent. That accommodation is `tests/test_skill_audit_refs.py`'s, restated by
`tests/test_ledger_stats.py`. This module's first cut imported at module level and errored at
COLLECTION on a `tools`-less tree — it would have reddened the next snapshot PR, which is
`tests/test_skill_audit_refs.py`'s own documented Phase-160 incident repeated. Its docstring also
credited the pattern to `tools/skill_audit_check.py`, **a file that has never existed in this
repo's history**; the round caught both, and the fabricated citation is the worse of the two.

What these assert, in order of what they are worth:

1. **The block list rebuilds the file byte-for-byte.** This is the census's completeness claim and
   it is the one that has already caught something — a first cut computed it as an arithmetic
   identity (block lengths plus a blank count) and the arithmetic was wrong twice over: it
   double-counted the 116 blank lines inside fenced blocks, and the `rstrip()` that split a
   trailing comment off a command was silently eating the whitespace between them. Both errors
   left a tidy-looking sum. Rebuilding the bytes is the only form of the claim that an error
   cannot satisfy by cancelling.
2. **`--check` reports an unclassified block and a stale verdict.** Verdicts are keyed by the
   SHA-256 of the block's text, so an edited block loses its verdict rather than keeping one that
   describes text that is gone, and the tool must say so.
3. **The parser's own discriminators still discriminate.** The quote-aware trailing-comment
   scanner and the info-string gate are each small enough to look obviously right and were each
   wrong on first contact with this file.

**What this module no longer asserts (Phase 499, `Q-787`, Wade's ruling of 2026-11-18).** The
`Q-409` campaign closed at P5 (Phase 438), and the checks that compared the live
`review-close/SKILL.md` with its frozen record went with it: every block carries a verdict, no
verdict is stale, and `tools/CONTEXT_THINNING_SPEC.md` § 8.1 publishes the figures the census
computes. Each had been an advisory warning on every run since the split, so it was noise, and
`Q-786` showed a real drift sitting behind one. The verdict file and the spec stay as history.
§ 7.2's authoring figures are still kept current, and their check is hard again.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from _case_pins import (
    case_pin_problems,
    parametrize_shape_problems,
    unpinned_list_problems,
)

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "reader_census.py"

#: `tools/` is mirror-excluded, so the whole module stands down where it is absent rather than
#: erroring at collection. Skipping is the only correct behaviour here: the thing under test is
#: not part of the published tree.
pytestmark = pytest.mark.skipif(
    not SCRIPT.exists(),
    reason="tools/reader_census.py is maintainer-side and mirror-excluded",
)

if SCRIPT.exists():
    sys.path.insert(0, str(REPO / "tools"))
    from reader_census import (  # noqa: E402
        AUTHORED_OVERRIDES_CONSTRUCTION,
        CONSTRUCTION_RUNNER,
        VERDICTS_ALLOWED,
        Block,
        _trailing_comment,
        classify,
        enumerate_blocks,
        reconstruct,
        SKILLS,
        VERDICTS,
    )
    CENSUSED = sorted(p.stem for p in VERDICTS.glob("*.json"))
else:  # pragma: no cover - the mirror tree
    CENSUSED = []


def test_there_is_at_least_one_censused_skill():
    """Without this the parametrized tests below pass by iterating over nothing — the vacuity
    class this repo keeps re-finding (Phase 157's guards, Phase 84's silent aborts)."""
    assert CENSUSED, "no tools/reader_census/<skill>.json — every test below would be a no-op"
    assert "review-close" in CENSUSED, (
        "review-close is the campaign's first target and its census is the worked instance; "
        "losing it would leave these guards running over some other skill and reporting green"
    )


@pytest.mark.parametrize("skill", CENSUSED)
def test_the_block_list_rebuilds_the_file_exactly(skill):
    path = SKILLS / skill / "SKILL.md"
    exact, where = reconstruct(path, enumerate_blocks(path))
    assert exact, f"{skill}: the block list does not rebuild SKILL.md — {where}"


def test_the_parser_holds_on_every_skill_file_not_just_the_censused_one():
    """The parser was written against `review-close` and guarded only there.

    A one-file instrument that has only ever met one file is not known to work; the campaign's
    order is `review-close` → `security-audit` → `claim-task` → `codebase-review` → `auto-build`,
    and a parser defect found at skill four is a defect that has been shipping since skill one.
    Widened to all 23 shipped skills plus the 11 `_shared` bodies, which between them carry every
    markdown construct this repo writes — measured clean at 34 of 34 when this was added.

    This asserts only the REBUILD, not verdicts: an uncensused skill has no verdicts to be stale.
    """
    targets = sorted(SKILLS.glob("*/SKILL.md")) + sorted((SKILLS / "_shared").glob("*.md"))
    assert len(targets) >= 30, f"population collapsed to {len(targets)} — the glob is wrong"
    broken = []
    for path in targets:
        exact, where = reconstruct(path, enumerate_blocks(path))
        if not exact:
            broken.append(f"{path.relative_to(SKILLS)}: {where}")
    assert not broken, "the block list does not rebuild:\n  " + "\n  ".join(broken)


def test_reconstruct_actually_detects_a_divergence():
    """The negative control for the rebuild — without it the whole completeness claim is vacuous.

    Found by this phase's own author-side battery, which was the point of running one: replacing
    `reconstruct`'s comparison with `if True` and with a length-only comparison BOTH survived
    every other test in this module. `test_the_block_list_rebuilds_the_file_exactly` can only
    report that the check passed; it cannot tell a passing check from a disarmed one, and a
    disarmed one is indistinguishable from a clean parse — the same shape Phase 292 recorded
    twice ("a bounded scan that finds nothing reports the same thing as an absence").

    Two mutations, because the two survivors were different: content changing at equal length,
    and length changing. A length-only comparison passes the first; a `return True` passes both.
    """
    path = SKILLS / "review-close" / "SKILL.md"
    blocks = enumerate_blocks(path)
    assert reconstruct(path, blocks)[0], "precondition: the real list rebuilds"

    same_length = list(blocks)
    i = next(n for n, b in enumerate(same_length) if b.kind == "prose" and len(b.text) > 40)
    b = same_length[i]
    same_length[i] = Block(b.section, b.kind, b.start, b.end, "X" * len(b.text))
    exact, where = reconstruct(path, same_length)
    assert not exact, "a length-preserving content change is not detected — the check is vacuous"
    assert "line" in where, where

    dropped = [x for n, x in enumerate(blocks) if n != i]
    assert not reconstruct(path, dropped)[0], "a dropped block is not detected"

    # The TAIL arm — everything after the last block — is a separate code path from the gap
    # arm, and the round found it uncontrolled: removing its sentinel survived every other
    # test. It passes today only by accident of content, because this file happens to end in a
    # classified block; any censused skill ending in a fence or a command line loses that luck.
    truncated = blocks[:-1]
    exact, where = reconstruct(path, truncated)
    assert not exact, "a block dropped from the END of the list is not detected"
    assert "belongs to no block" in where, where


def _sandbox(tmp_path):
    """A throwaway copy of the repo, so a control can mutate it and run the real entry point."""
    work = tmp_path / "repo"
    shutil.copytree(REPO, work, symlinks=True, ignore=shutil.ignore_patterns(
        ".git", ".venv", ".pytest_cache", "__pycache__", "*.pyc", "node_modules"))
    return work


def _check(work):
    r = subprocess.run([sys.executable, "tools/reader_census.py", "--check"],
                       capture_output=True, text=True, cwd=work)
    return r.returncode, r.stdout + r.stderr


def _clean_sandbox(tmp_path):
    """A sandbox whose verdict file matches its `SKILL.md` exactly, and `--check` says so.

    Phase 499 (`Q-787`). The live tree has unclassified blocks and stale verdicts since the split,
    and the checks that kept it clean are retired, so `--check` exits 1 there whatever a control
    plants. Both `--check` controls below passed on that alone: each asserted exit 1 and a phrase
    the live tree already prints. This drops the sandbox's stale entries and gives every
    unclassified block a fixture verdict, then asserts exit 0, so a control's exit 1 is its own.
    """
    work = _sandbox(tmp_path)
    p = work / "tools" / "reader_census" / "review-close.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    blocks = enumerate_blocks(work / "core" / "skills" / "review-close" / "SKILL.md")
    d = {k: v for k, v in d.items() if k in {b.sha for b in blocks}}
    for b in blocks:
        if classify(b, d)[0] == "unclassified":
            d[b.sha] = {"verdict": "runner", "why": "a fixture verdict for the clean baseline"}
    p.write_text(json.dumps(d, indent=1, sort_keys=True), encoding="utf-8")
    rc, out = _check(work)
    assert rc == 0, f"the cleaned sandbox still fails --check, so no control here can:\n{out}"
    return work


def test_the_stale_arm_can_actually_fail(tmp_path):
    """The negative control for `--check`'s stale arm — and the SECOND time this phase wrote
    it, because the first one was vacuous in the way it existed to prevent.

    The round disarmed the arm with `"stale": []` and every test stayed green. The first fix for
    that re-implemented the staleness computation *inside the test* and asserted on its own
    arithmetic, so emptying the real list in `census()` still passed — the fix reproduced the
    defect it was written to close, which is this repo's most-repeated shape. This version drives
    the real entry point over a real mutated tree, so it can only pass if `census()` itself
    reports the stale verdict. It starts from `_clean_sandbox`, so the exit 1 is the planted one.
    """
    work = _clean_sandbox(tmp_path)
    p = work / "tools" / "reader_census" / "review-close.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["0123456789abcdef"] = {"verdict": "editor", "why": "keyed to text that is not in the file"}
    p.write_text(json.dumps(d, indent=1, sort_keys=True), encoding="utf-8")

    rc, out = _check(work)
    assert rc == 1, f"--check exited {rc} with a stale verdict present:\n{out}"
    # The COUNT, not the phrase: the live tree prints the phrase with hundreds of stale verdicts,
    # so the phrase alone passed over an uncleaned sandbox (Phase 499's battery, C04).
    assert "\n  1 verdict(s) no longer match any block" in out, out


def test_the_rebuild_result_reaches_the_report(monkeypatch):
    """`census()` must PROPAGATE `reconstruct`'s answer, not restate it.

    The round mutated `"exact": exact` to `"exact": True` and nothing failed, because
    `test_the_block_list_rebuilds_the_file_exactly` calls `reconstruct` directly and never looks
    at what `census()` did with the result. The wiring between the two was asserted nowhere.
    """
    import reader_census as rc_mod

    monkeypatch.setattr(rc_mod, "reconstruct", lambda path, blocks: (False, "forced divergence"))
    c = rc_mod.census("review-close")
    assert c["exact"] is False, "census() does not propagate reconstruct's verdict"
    assert c["divergence"] == "forced divergence"


@pytest.mark.parametrize("skill", CENSUSED)
def test_every_recorded_verdict_is_one_of_the_three(skill):
    recorded = json.loads((VERDICTS / f"{skill}.json").read_text(encoding="utf-8"))
    bad = {s: v.get("verdict") for s, v in recorded.items()
           if v.get("verdict") not in VERDICTS_ALLOWED}
    assert not bad, f"{skill}: verdicts outside {VERDICTS_ALLOWED}: {bad}"


@pytest.mark.parametrize("skill", CENSUSED)
def test_every_recorded_verdict_says_why(skill):
    """A verdict with no reason cannot be audited, and `editor` is the verdict that licenses a
    deletion — `tools/CONTEXT_THINNING_SPEC.md` § 10 (maintainer-side; never ships) calls a
    wrongly relocated rule worse than a deleted one."""
    recorded = json.loads((VERDICTS / f"{skill}.json").read_text(encoding="utf-8"))
    thin = [s for s, v in recorded.items()
            if len((v.get("why") or "").split()) < 3 or len((v.get("why") or "").strip()) < 12]
    assert not thin, (
        f"{skill}: {len(thin)} verdict(s) carry no auditable reason — the round satisfied the "
        f"previous form of this check by setting every `why` to \"x\". A reason names the "
        f"deciding feature. {thin[:5]}"
    )


def shadowed_verdict_problems(blocks, recorded) -> list[str]:
    """Authored verdicts that the construction rule would swallow — ONE predicate, shared.

    Before `Q-511` this was "nothing may be recorded for a by-construction block", because
    `classify` answered from the kind and never reached `verdicts`. Shape (a) made the rule a
    default for `code` and `heading`, so the check splits in two rather than being deleted:

    * On `fence-delim` and `frontmatter` NOTHING may be recorded. The rule is still absolute
      there, so a verdict would still lose silently — and for `frontmatter` it would describe a
      relocation prohibition 7 forbids outright.
    * On `code` and `heading` an authored `runner` may not be recorded. `editor` and `mixed`
      now win, but `runner` merely restates what construction already answers, and a second
      copy of an answer is the staleness class this census is keyed by sha to avoid.

    Written as a predicate the controls drive, not as inline comparisons — the retired ratchet's
    `editor_mass_problems` (Phase 297, removed by Phase 388; `git log -S`) carried the record of
    what inline arithmetic cost when the control re-asserted its own mutation.
    """
    problems = []
    absolute = CONSTRUCTION_RUNNER - AUTHORED_OVERRIDES_CONSTRUCTION
    hard = sorted({b.sha for b in blocks if b.kind in absolute and b.sha in recorded})
    if hard:
        problems.append(
            f"{len(hard)} authored verdict(s) sit on {sorted(absolute)} blocks, where the "
            f"construction rule is absolute and would ignore them: {hard[:5]}"
        )
    redundant = sorted({b.sha for b in blocks
                        if b.kind in AUTHORED_OVERRIDES_CONSTRUCTION
                        and (recorded.get(b.sha) or {}).get("verdict") == "runner"})
    if redundant:
        problems.append(
            f"{len(redundant)} authored `runner` verdict(s) sit on "
            f"{sorted(AUTHORED_OVERRIDES_CONSTRUCTION)} blocks, restating what construction "
            f"already answers: {redundant[:5]}"
        )
    return problems


@pytest.mark.parametrize("skill", CENSUSED)
def test_the_construction_rule_never_swallows_an_authored_verdict(skill):
    """A recorded verdict must either be applied or be refused — never quietly lost.

    `Q-511` changed which of those two `code` and `heading` get. What did not change is that
    there is no third outcome: if a verdict is recorded where `classify` cannot reach it,
    either the rule or the verdict is wrong and neither should lose quietly.
    """
    recorded = json.loads((VERDICTS / f"{skill}.json").read_text(encoding="utf-8"))
    blocks = enumerate_blocks(SKILLS / skill / "SKILL.md")
    problems = shadowed_verdict_problems(blocks, recorded)
    assert not problems, f"{skill}: " + "\n".join(problems)


@pytest.mark.parametrize("kind,verdict,expect", [
    ("frontmatter", "editor", True),   # prohibition 7 — may not be relocated at any size
    ("frontmatter", "runner", True),
    ("fence-delim", "mixed", True),    # a delimiter carries no prose to misaddress
    ("code", "runner", True),          # restates construction; a staleable second copy
    ("heading", "runner", True),
    ("code", "editor", False),         # Q-511 shape (a): these are the ones that now win
    ("code", "mixed", False),
    ("heading", "editor", False),
    ("heading", "mixed", False),
    ("prose", "editor", False),        # never construction; untouched by any of this
])
def test_the_shadowed_verdict_guard_is_not_vacuous(kind, verdict, expect):
    """The negative control, driving the REAL predicate rather than re-asserting it.

    Ten rows because the guard now has two arms and an off-switch, and a control that only
    exercised the arm the tree happens to populate would pass over a rule that had lost the
    other one. The `expect=False` rows are the ones that would have FAILED before `Q-511`.
    """
    b = Block("§x", kind, 1, 1, f"a {kind} block")
    problems = shadowed_verdict_problems([b], {b.sha: {"verdict": verdict, "why": "control"}})
    assert bool(problems) is expect, (kind, verdict, problems)


def test_the_trailing_comment_scanner_is_quote_aware():
    """`#` is a comment character and also a parameter-expansion operator, a sed address and a
    URL fragment. A scanner that cannot tell them apart splits a command in half and reports the
    right-hand side as relocatable editor text."""
    assert _trailing_comment("git status   # why") == 13
    assert _trailing_comment("# whole line") == 0
    assert _trailing_comment("echo ${VAR#prefix}") == -1, "parameter expansion is not a comment"
    assert _trailing_comment("sed -n '1,#p' f") == -1, "a `#` inside single quotes is data"
    assert _trailing_comment('echo "a # b"') == -1, "a `#` inside double quotes is data"
    assert _trailing_comment("curl http://x/y#frag") == -1, "no whitespace before `#`"
    assert _trailing_comment("echo a\\ # b") == 8, "an escaped space still ends the word"


def test_a_markdown_heading_in_an_unlabelled_fence_is_not_a_shell_comment():
    """The three unlabelled fences in `review-close/SKILL.md` are a sub-agent prompt, a report
    line and the Step 8 report template — markdown, where `#` opens a heading. A first cut split
    on `#` regardless and reported six of that prompt's own section headings as command-block
    comments, which is exactly the text class the campaign is hunting for."""
    blocks = enumerate_blocks(SKILLS / "review-close" / "SKILL.md")
    prompt_headings = [b for b in blocks
                       if b.kind == "comment-run" and b.text.strip().startswith("## ")
                       and "Instructions" in b.text]
    assert not prompt_headings, (
        "a markdown heading inside an unlabelled fence is being counted as a shell comment: "
        f"{[f'L{b.start}' for b in prompt_headings]}"
    )


def test_classify_reports_its_basis_rather_than_folding_it_in():
    """The by-construction rule disposes of most of the blocks. A census that reported it as
    reading would be claiming an authored judgement it never made."""
    code = Block("§x", "code", 1, 1, "git status")
    prose = Block("§x", "prose", 2, 2, "Some prose.")
    assert classify(code, {}) == ("runner", "construction")
    assert classify(prose, {}) == ("unclassified", "unclassified")
    assert classify(prose, {prose.sha: {"verdict": "editor"}}) == ("editor", "read")


def test_an_authored_verdict_overrides_construction_for_code_and_headings():
    """`Q-511` shape (a), as EXECUTED rather than as described.

    The filing's second half is what made it a defect rather than a limit: the honest verdict
    was not merely ignored, it was *unrecordable*, so the dishonest state was the only green
    one. This asserts the recorded verdict now reaches the number — and that the basis says
    `read`, because a census that reported an authored judgement as `construction` would be
    understating how much of itself was read.
    """
    code = Block("§x", "code", 1, 1, ": this line executes nothing and argues for a rule")
    head = Block("§x", "heading", 2, 2, "#### Why this rule exists")
    for b in (code, head):
        assert classify(b, {}) == ("runner", "construction"), "no verdict: construction still"
        assert classify(b, {b.sha: {"verdict": "editor"}}) == ("editor", "read")
        assert classify(b, {b.sha: {"verdict": "mixed"}}) == ("mixed", "read")
        # `runner` agrees with construction; the basis must not be laundered into a reading.
        assert classify(b, {b.sha: {"verdict": "runner"}}) == ("runner", "construction")


def test_construction_is_still_absolute_for_delimiters_and_frontmatter():
    """The omission from `AUTHORED_OVERRIDES_CONSTRUCTION` is the argument, so it is asserted.

    A fence delimiter carries no prose to misaddress. Frontmatter is prohibition 7 in
    `tools/CONTEXT_THINNING_SPEC.md` § 9.1 — untouchable at any size — so an `editor` verdict
    on it would book relocatable mass against text no transform may move, which is the
    campaign's own definition of a number that cannot be spent.
    """
    for kind in ("fence-delim", "frontmatter"):
        b = Block("§x", kind, 1, 1, "---")
        for v in ("editor", "mixed", "runner"):
            assert classify(b, {b.sha: {"verdict": v}}) == ("runner", "construction"), kind
    assert CONSTRUCTION_RUNNER - AUTHORED_OVERRIDES_CONSTRUCTION == {"fence-delim", "frontmatter"}


SPEC = REPO / "tools" / "CONTEXT_THINNING_SPEC.md"


# The sections the campaign took, in the spelling `reader_census` reports as `section`. Phase
# 499 (`Q-787`) retired the § 8.1 figure checks and rosters that read this dict; it stays because
# `tests/test_thinning_transforms.py::test_every_copy_of_the_campaign_section_map_agrees` imports
# it as the third copy of the campaign's section map, beside the two in `tools/`.
_CAMPAIGN_SECTIONS = {
    "3b": "## Step 3b: Prepare Worktrees for Merge",
    "4c": "### 4c. Consolidate Pending Documentation",
    "2b": "### 2b. Prevention Convention Check",
    "2d": "### 2d. Test-Decision Verification (verify the record)",
}


def literal_collection_problems(src: str, name: str, node_type, live) -> list[str]:
    """`name` must be assigned EXACTLY ONCE at module level, from a literal of `node_type`.

    ROUND FINDINGS (guards lens, HIGH 3 and HIGH 4), and they are the same defect twice.

    HIGH 4: the first version of this check did `next((n.value for n in tree.body if ...))` and
    took the FIRST assignment. Appending a second, derived one later in the module left the
    literal decoy satisfying the check while the derived value was what the guard actually read —
    measured: a rostered heading renamed in `SKILL.md` reported a problem under the literal roster
    and was SILENT under the derived one, with the module green. `per_section_problems` in this
    same file (retired by Phase 499) had already closed exactly this class
    (`if len(rows) > 1: return [...]`, because "a stray copy earlier in the document became the
    guarded row") and the new check did not inherit it. Counting, not `next()`, is the fix.

    HIGH 3: `_RETIRED_PINS` in `tests/test_review_close_escape_and_skip_claims.py` shipped with no
    such check at all, in the same commit that wrote one for the roster here. `dict(FALSE_RATIONALES)`
    made the pin agree with its subject by construction, and dropping an entry then passed. So the
    predicate is a shared function over an AST node type rather than a roster-specific test.
    """
    tree = ast.parse(src)
    assigns = [n.value for n in tree.body
               if isinstance(n, ast.Assign)
               and any(getattr(t, "id", None) == name for t in n.targets)]
    if len(assigns) != 1:
        return [f"{name} is assigned {len(assigns)} times at module level; exactly one is allowed "
                f"— a second assignment is what the reader actually gets, and a literal decoy "
                f"above it satisfies every check below"]
    node = assigns[0]
    if node_type is ast.Set:
        ok = (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "frozenset"
              and len(node.args) == 1 and isinstance(node.args[0], ast.Set))
        elts = node.args[0].elts if ok else []
        shape = "frozenset({...}) over a literal set"
    else:
        ok = isinstance(node, ast.Dict)
        elts = node.keys if ok else []
        shape = "a literal dict"
    if not ok:
        return [f"{name} is not {shape}; it is {ast.dump(node)[:160]}. A collection DERIVED from "
                f"the thing it is checked against agrees by construction and asserts nothing"]
    bad = [ast.dump(e)[:60] for e in elts
           if not (isinstance(e, ast.Constant) and isinstance(e.value, str))]
    if bad:
        return [f"{name} carries {len(bad)} non-literal member(s): {bad}"]
    if len(elts) != len(live):
        return [f"{name}'s literal has {len(elts)} members but the imported value has {len(live)} "
                f"— a duplicate key, or the literal is not what the module ends up with"]
    return []


@pytest.mark.parametrize("src,expect", [
    ('X = frozenset({"a", "b"})', False),
    ('X = frozenset(compute()) - set(other)', True),                       # derived outright
    ('X = frozenset({"a", "b"})\nX = frozenset(compute())', True),         # HIGH 4: a second one
    ('X = frozenset({"a", NAME})', True),                                  # a non-literal member
    ('X = frozenset({"a"})', True),                                        # literal/live disagree
    ('Y = frozenset({"a", "b"})', True),                                   # not assigned at all
])
def test_the_literal_check_is_not_vacuous(src, expect):
    """The negative control the first version of this guard did not have.

    Its absence is what let the lens neuter the check outright with 67 tests passing.
    """
    problems = literal_collection_problems(src, "X", ast.Set, {"a", "b"})
    assert bool(problems) is expect, f"{src!r} -> {problems!r}"


#: How many parametrized controls this module carries. An EXACT pin, not a floor.
#:
#: `Q-518`, Phase 301, and this constant is the round's correction of the phase's own first fix.
#: The predecessor was `checked >= 8` against 13 live lists — five whole controls deletable before
#: it spoke. The first replacement was `checked >= len(_CASE_PINS)`, which measured **worse** in
#: two ways the record originally described as a strengthening: `len(_CASE_PINS)` is 7, so the
#: bound went DOWN from 8, and the `missing` assertion immediately above already guarantees all
#: seven pinned tests were reached — so `checked >= 7` can never fail once that line passes. It
#: was dead code wearing a number.
#:
#: Exact, because the population it protects cannot be pinned any other way. Five of these
#: controls are `ast.Name`-driven (`CENSUSED` x4, `_PINNED_TESTS` x1 since Phase 327) and carry
#: no inline rows, so `_CASE_PINS` cannot reach them (a fourth inline list, the rebuild-exit
#: control's two rows, was added by Phase 499's round); deleting the first seven left the
#: predecessor red and left the first replacement silent. Raising this when a control is added is
#: a one-line, reviewable edit — the trade `CORE_BUDGET_BYTES` makes in `tests/test_close_arms.py`.
#: Phase 388 removed two, the ratchet's and the slack bounds', with the ratchet. Phase 499
#: (`Q-787`) removed five with the census advisories: two `CENSUSED`, `_PUBLISHED_FIGURE_GROUPS`'s,
#: and the inline lists of the stale-message pin and the roster partition.
_PARAMETRIZE_DECORATOR_COUNT = 9

#: The case rows that may not leave this module, keyed by the test they control.
#:
#: `Q-518`, Phase 301, and the whole reason this exists: the guard below used to assert
#: `len(cases.elts) >= 2`. Against lists of 5, 6, 9 and 10 rows that licenses deleting 3, 4, 7
#: and 8 rows invisibly, and the guard's own docstring enumerated three working bypasses that
#: used exactly that. Confirmed by execution at Phase 301's open: deleting two ratchet rows and
#: widening `if total > ceiling` to `* 3` gives `7211 passed, 201 skipped` — the whole repo,
#: zero failures — while permitting `editor`+`mixed` to grow 105,968 → 317,904 silently.
#:
#: **The value format is `test name: (columns, rows)`.** `columns` is `None` to pin whole rows,
#: or a column index to pin a projection — used once, for the one list whose second column is
#: free prose that a reword should not redden.
#:
#: **What this pin does NOT claim.** It is not an equality pin and it does not cover every row.
#: It covers the rows that are the ONLY row killing some mutation of the predicate they drive;
#: a list may still lose a row that is redundant coverage of an already-pinned arm. That bound
#: is deliberate — an equality pin reddens on every legitimate addition and gets edited to pass
#: — but it means the count is not the check and reading it as one is the mistake this entry
#: was filed about.
_CASE_PINS = {
    # Two arms and `Q-511`'s off-switch. Without the `False` rows the override silently stops
    # winning; without the `True` rows the arms stop firing.
    "test_the_shadowed_verdict_guard_is_not_vacuous": (None, (
        ("frontmatter", "editor", True),   # prohibition 7 — the absolute-kind arm
        ("code", "runner", True),          # the redundant-verdict arm
        ("code", "editor", False),         # Q-511 shape (a): the override that now wins
        ("heading", "mixed", False),       # the same override on the other kind
        ("prose", "editor", False),        # never construction — the arm must not over-reach
    )),
    # One row per arm of `literal_collection_problems`; none is redundant with another.
    "test_the_literal_check_is_not_vacuous": (None, (
        ('X = frozenset({"a", "b"})', False),
        ('X = frozenset(compute()) - set(other)', True),
        ('X = frozenset({"a", "b"})\nX = frozenset(compute())', True),
        ('X = frozenset({"a", NAME})', True),
        ('X = frozenset({"a"})', True),
        ('Y = frozenset({"a", "b"})', True),
    )),
    # Phase 499's round: the `False` row is the only one killing a dropped `not c["exact"]`; the
    # `True` row is what shows that exit is the rebuild's.
    "test_check_fails_on_an_inexact_rebuild_alone": (None, ((False, 1), (True, 0))),
    # The pin's own control, closing the loop its docstring describes. Columns 0 and 1 — the
    # find/replace pair is the mutation; column 2 is the prose reason and may be reworded.
    # Without this entry the control's "its rows are subject to the pin it is testing" sentence
    # is a claim the tree does not support, which is the shape this module keeps paying for.
    "test_the_case_pin_actually_bites": ((0, 1), (
        ('\n    ("code", "editor", False),         # Q-511 shape (a): these are the ones that now win\n', "\n"),
        ('\n    ("frontmatter", "editor", True),   # prohibition 7 — may not be relocated at any size\n',
         '\n    ("frontmatter", "editor", False),   # prohibition 7 — may not be relocated at any size\n'),
        ('\n    ("code", "editor", False),         # Q-511 shape (a): these are the ones that now win\n',
         '\n    ("code", "editor", bool(0)),         # Q-511 shape (a): these are the ones that now win\n'),
        ("\ndef test_the_literal_check_is_not_vacuous(src, expect):",
         "\ndef test_the_literal_check_is_not_vacuous_RENAMED(src, expect):"),
    )),
}


def pin_guard_problems(source: str, pins: dict) -> list[str]:
    """The whole pin guard, as ONE function the guard test and every control call.

    Phase 327's round: the partition was wired into the guard test while its control called
    `unpinned_list_problems` directly, so deleting the wiring left every test green and reopened
    the deletion bypass the partition closes. A control that drives a part is not a control on
    the whole.
    """
    return (case_pin_problems(source, pins) + unpinned_list_problems(source, pins)
            + parametrize_shape_problems(source, _PARAMETRIZE_DECORATOR_COUNT, globals()))


def test_no_parametrized_case_list_here_can_be_silently_emptied():
    """Ported from `tests/test_thinning_transforms.py` after the round found it missing HERE.

    ROUND FINDING (guards lens, HIGH 5). Every predicate in this module is controlled, and every
    control is an inline parametrize list that nothing pins. The lens deleted rows and neutered
    the arms they covered, three ways, with the suite green:

      * flip `slack >= sections[smallest]` to `>` AND delete this phase's exact-equality row
      * empty `test_the_roster_partition_is_not_vacuous`'s list AND drop the `unaccounted` arm
      * delete two `editor_mass_problems` rows AND neuter `if total > ceiling`

    The sibling module learned this after "the round removed twelve cases with the suite green"
    and the lesson was not carried to the module this phase actually edited. Checking a constant
    is not checking the parametrization: this reads the DECORATOR's argument out of the AST.

    **`Q-518`, Phase 301: all three of those bypasses still worked, because this guard counted.**
    It closed the EMPTYING case — the one in its own name — and none of the three
    ROW-DELETION cases it enumerates, since `len(cases.elts) >= 2` cannot see three of five rows
    leave. The count check stays below (a list emptied to one row is still a defect worth its own
    message); the content pin in `case_pin_problems` is what makes the enumerated bypasses die.
    """
    source = Path(__file__).read_text(encoding="utf-8")
    problems = pin_guard_problems(source, _CASE_PINS)
    assert not problems, "\n\n".join(problems)


@pytest.mark.parametrize("find,replace,why", [
    # Phase 388 retired the ratchet these rows first targeted (its rows went with it), so they
    # target the shadowed-verdict control's pinned rows instead.
    # (1) the deletion case — the one `len(cases.elts) >= 2` cannot see, and the whole filing.
    ('\n    ("code", "editor", False),         # Q-511 shape (a): these are the ones that now win\n', "\n",
     "a pinned row DELETED, leaving nine of ten — invisible to any count"),
    # (2) the in-place inversion. A count pin is satisfied by this and so is an equality pin
    # over row COUNT; only comparing the row's value sees it.
    ('\n    ("frontmatter", "editor", True),   # prohibition 7 — may not be relocated at any size\n',
     '\n    ("frontmatter", "editor", False),   # prohibition 7 — may not be relocated at any size\n',
     "a pinned row INVERTED in place — prohibition 7's arm flipped to expect no problem"),
    # (3) the evaluability escape. A row that stops being a literal stops being comparable, and
    # the extractor must report that as missing rather than skip it.
    ('\n    ("code", "editor", False),         # Q-511 shape (a): these are the ones that now win\n',
     '\n    ("code", "editor", bool(0)),         # Q-511 shape (a): these are the ones that now win\n',
     "a pinned row converted to a computed expression — `literal_eval` cannot read it"),
    # (4) the whole control going away, which the `test not in found` arm exists for. Phase 499
    # retired the roster partition control this row first renamed.
    ("\ndef test_the_literal_check_is_not_vacuous(src, expect):",
     "\ndef test_the_literal_check_is_not_vacuous_RENAMED(src, expect):",
     "a pinned control RENAMED, so its rows are no longer reachable under the pinned name"),
])
def test_the_case_pin_actually_bites(find, replace, why):
    """The control, driving the REAL predicate over a tampered module SOURCE.

    `Q-518`, Phase 301. The module's own precedent for this shape was
    `test_the_whole_message_pin_sees_every_literal` (retired by Phase 499 with the message it
    pinned), and its docstring said why: a control that
    mutates a value the predicate has already returned is a tautology about `str.__add__` and
    proves nothing about the predicate. This writes each mutation into a copy of this module's
    source and runs `case_pin_problems` on it, so it can only pass if the pin sees the edit.

    **Where the regress stops, stated rather than left implicit.** This control is itself
    parametrized, and its rows are therefore subject to the pin it is testing — deleting them is
    caught by `_CASE_PINS`, and neutering the pin is caught by these rows. Breaking both takes
    two edits in one diff, which is the point at which a guard stops being a mechanism and a
    reviewer has to read. Every layer below this one was a single-token edit with the suite
    green, which is what `Q-518` measured.
    """
    body = Path(__file__).read_text(encoding="utf-8")
    assert body.count(find) == 1, (
        f"the injection point for {why!r} is not unique ({body.count(find)} occurrence(s)) — "
        f"this control is testing nothing until it is re-anchored")
    tampered = body.replace(find, replace)
    assert pin_guard_problems(tampered, _CASE_PINS), (
        f"the pin did not see {why}. A pin that cannot see this edit is the count check it "
        f"replaced, wearing a longer docstring."
    )


#: A module constant because `parametrize_shape_problems` sizes a named list and refuses a call.
_PINNED_TESTS = sorted(_CASE_PINS)


def test_the_composite_drives_its_shape_term():
    """Round 2 deleted `parametrize_shape_problems` from `pin_guard_problems` with the module
    green: the tamper rows drive the content term and the per-entry control the partition, and
    nothing drove the third. A NAME-driven control added (count off by one, no inline rows) and a
    name-driven list sliced to nothing each reach that term alone."""
    source = Path(__file__).read_text(encoding="utf-8")
    added = source + '\n@pytest.mark.parametrize("x", _PINNED_TESTS)\ndef test_extra(x): pass\n'
    assert pin_guard_problems(added, _CASE_PINS), "an extra control went uncounted"
    # Anchored on REAL newlines, which this literal spells `\\n`, so it cannot match itself.
    anchor = '\n@pytest.mark.parametrize("dropped", _PINNED_TESTS)\ndef test_a_deleted'
    assert source.count(anchor) == 1, "re-anchor this control"
    sliced = source.replace(anchor, anchor.replace("_PINNED_TESTS)", "_PINNED_TESTS[:0])"))
    assert pin_guard_problems(sliced, _CASE_PINS), "a sliced control list went unseen"
    # And the per-entry control's population is the whole pin table, not a prefix of it.
    assert _PINNED_TESTS == sorted(_CASE_PINS)


@pytest.mark.parametrize("dropped", _PINNED_TESTS)
def test_a_deleted_pin_entry_is_seen_even_with_its_rows_gone(dropped):
    """Phase 327 (`Q-592` line 27): the tamper rows above reached three of the seven entries.

    Two of four since Phase 499 (`Q-787`): it retired the stale-message and roster-partition
    entries, and its round added the rebuild-exit control's.

    Deleting any one entry from `_CASE_PINS` must report, whichever it is, because every inline
    list here is pinned. Driven over `_PINNED_TESTS` (the sorted keys) rather than an inline list, so adding a
    pin brings its own case with it.
    """
    source = Path(__file__).read_text(encoding="utf-8")
    fewer = {k: v for k, v in _CASE_PINS.items() if k != dropped}
    problems = pin_guard_problems(source, fewer)
    assert any(p.startswith(f"{dropped}:") for p in problems), (
        f"deleting the {dropped!r} pin entry went unseen — the deleted-entry bypass is open")


def test_the_census_script_runs_clean_as_a_subprocess():
    """`--check` is the form a human runs and the form a future CI step would call; importing the
    module is not the same thing as the entry point working.

    Exit 1 is accepted on the live tree since Phase 499 (`Q-787`): it reports unclassified blocks
    and stale verdicts, and the campaign that kept those at zero is closed. What stays hard is
    that the tool runs and its rebuild is exact.
    """
    r = subprocess.run(
        [sys.executable, str(REPO / "tools" / "reader_census.py"), "--check", "--kinds"],
        capture_output=True, text=True, cwd=REPO,
    )
    problems = _check_run_problems(r.returncode, r.stdout, r.stderr)
    assert not problems, f"{problems}\n{r.stdout}\n{r.stderr}"


def _check_run_problems(rc: int, stdout: str, stderr: str = "") -> list[str]:
    """What makes a live `--check` run a FAILURE.

    Exit 1 is `--check` reporting unclassified or stale verdicts, which the live tree has carried
    since the closed campaign's split and no check reads (Phase 499, `Q-787`). Any other non-zero
    exit is the script failing to run, and a run whose rebuild is not exact has stopped describing
    the file. Both are failures.
    """
    problems = []
    if rc not in (0, 1):
        problems.append(f"reader_census.py --check exited {rc}: the instrument did not run")
    # Per RUN, not per skill: with one censused skill (`review-close.json`, today) they are the
    # same. A second censused skill could hide a diverging rebuild behind an exact one; count
    # the "exact" lines against the censused skills when that skill is added.
    if "rebuild from blocks: exact" not in stdout:
        problems.append("the rebuild is not exact: the census no longer describes the file")
    if "Traceback" in stderr:
        # Lens 3, V3: a crash AFTER the rebuild line still exits 1, which the split above
        # would otherwise read as a report.
        problems.append("reader_census.py --check crashed: an exit 1 with a traceback is not a finding")
    return problems


def test_the_live_check_test_fails_on_a_crashed_run(monkeypatch):
    """Phase 499's round (X02): with the live test's `problems` replaced by `[]` the module stayed
    green, because the control below drives `_check_run_problems` and nothing ran the test."""
    crashed = subprocess.CompletedProcess(
        args=[], returncode=2, stdout="rebuild from blocks: exact\n",
        stderr="Traceback (most recent call last):\n  boom\n")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: crashed)
    with pytest.raises(AssertionError, match="did not run"):
        test_the_census_script_runs_clean_as_a_subprocess()


def test_a_crashed_check_run_is_a_failure():
    """Control for the split above (Phase 381 battery, V06): the live run exits 0 or 1, so a
    widened exit test passes there; only a driven crash shows it."""
    exact = "rebuild from blocks: exact"
    assert _check_run_problems(2, exact) and _check_run_problems(1, "Traceback")
    assert not _check_run_problems(1, exact) and not _check_run_problems(0, exact)
    assert _check_run_problems(1, exact, "Traceback (most recent call last):\n  boom")


def test_check_exits_non_zero_when_something_is_unclassified(tmp_path):
    """`--check`'s FAILING arm, which no test reached — the round mutated `return 1 if ...` to
    `return 0` and nothing noticed. A gate asserted only in its passing direction is not a gate;
    the module docstring calls this "what the test module wires into the suite". It starts
    from `_clean_sandbox`, so the exit 1 is the planted paragraph's."""
    work = _clean_sandbox(tmp_path)
    skill = work / "core" / "skills" / "review-close" / "SKILL.md"
    skill.write_text(skill.read_text(encoding="utf-8")
                     + "\n\nA paragraph no verdict covers.\n", encoding="utf-8")
    r = subprocess.run([sys.executable, "tools/reader_census.py", "--check"],
                       capture_output=True, text=True, cwd=work)
    assert r.returncode == 1, (
        f"--check exited {r.returncode} over an unclassified block:\n{r.stdout}")
    # The count, for the reason the stale control gives: the live tree is unclassified too.
    assert "UNCLASSIFIED: 1 blocks," in r.stdout, r.stdout


def test_the_report_says_DIVERGES_when_the_rebuild_fails():
    """The other half of the same shape: `rebuilt = "exact"` unconditionally survived the
    round's battery, because the string is printed and never asserted."""
    path = SKILLS / "review-close" / "SKILL.md"
    blocks = enumerate_blocks(path)
    broken = [b for n, b in enumerate(blocks) if n != 5]
    exact, where = reconstruct(path, broken)
    assert not exact
    assert where and "line" in where, f"the divergence message is empty or unhelpful: {where!r}"


def _census_with(monkeypatch, *, exact: bool):
    """`reader_census` with `census()` reporting a clean file whose rebuild is `exact` or not.

    Clean, because the live tree is not: with stale or unclassified entries present, `--check`
    exits 1 whatever the rebuild did, so the rebuild's own arm is never what decides.
    """
    import reader_census as rc_mod

    real = rc_mod.census

    def fake(skill):
        c = dict(real(skill))
        c.update(unclassified=[], stale=[], exact=exact,
                 divergence=None if exact else "forced divergence at line 1")
        return c

    monkeypatch.setattr(rc_mod, "census", fake)
    return rc_mod


def test_the_report_prints_DIVERGES(monkeypatch, capsys):
    """Phase 499's round (X06): `rebuilt = "exact"` unconditionally survived, because the test
    above drives `reconstruct` and never the report that prints its answer."""
    rc_mod = _census_with(monkeypatch, exact=False)
    rc_mod._report(rc_mod.census("review-close"))
    assert "rebuild from blocks: DIVERGES — forced divergence at line 1" in capsys.readouterr().out


@pytest.mark.parametrize("exact,expect", [(False, 1), (True, 0)])
def test_check_fails_on_an_inexact_rebuild_alone(monkeypatch, capsys, exact, expect):
    """Phase 499's round (X04): dropping `or not c["exact"]` from `--check`'s exit survived; the
    `True` row shows the exit 1 is the rebuild's, not the fake's."""
    rc_mod = _census_with(monkeypatch, exact=exact)
    monkeypatch.setattr(sys, "argv", ["reader_census.py", "--check", "--skill", "review-close"])
    assert rc_mod.main() == expect
    capsys.readouterr()


# --- `Q-506`: § 7.2's authoring figures were read by nothing -------------------------------

_Q_ID = re.compile(r"\bQ-[0-9]+")
_BR_ISSUE = re.compile(r"BeanRider ISSUE-[0-9]{4}")

_SEVEN_TWO_ROW = re.compile(
    r"§ 7\.2 current state, at HEAD:\s+"
    r"Q- ids across core/ ([\d,]+)\s+·\s+"
    r"BeanRider mentions ([\d,]+)\s+·\s+"
    r"BeanRider ISSUE ids ([\d,]+)"
)


def _seven_two_figures(root: Path = REPO):
    """The three counts § 7.2 publishes, derived the way its own bullets describe them.

    A fourth, `Q-` ids in `review-close/SKILL.md`, was dropped by Phase 496 (`Q-786`): Phase 433's
    scrub made zero its intended value, so the non-vacuity arm below fired on every run and its
    early return hid a drift in the core figure (604 published, 632 in the tree).

    `core/` is walked for FILES and decoded as text, rather than shelled out to `grep -r`: seven
    `__pycache__` blobs otherwise contribute a *"Binary file … matches"* line each. A figure whose
    value depends on whether stale bytecode is on disk is not a figure.

    `root` is a parameter so a control can point this at a fixture whose answer is known. Without
    it, replacing this whole body with today's four constants passed every control — the
    "source of truth" mutation class, and the one survivor of this phase's first corrected battery.
    """
    skill = (root / "core/skills/review-close/SKILL.md").read_text(encoding="utf-8")
    core_ids = 0
    for f in sorted((root / "core").rglob("*")):
        if not f.is_file() or "__pycache__" in f.parts:
            continue
        try:
            core_ids += len(_Q_ID.findall(f.read_text(encoding="utf-8")))
        except (UnicodeDecodeError, OSError):
            continue
    return (core_ids, skill.count("BeanRider"), len(_BR_ISSUE.findall(skill)))


def test_the_authoring_figures_are_derived_from_the_tree(tmp_path):
    """Control: the deriving arm must READ, not recite.

    Points `_seven_two_figures` at a fixture whose three answers are known by construction. A body
    replaced with the repo's current constants ignores `root` and returns the wrong tuple here,
    which is what closes the source-of-truth class. It also pins the two things the prose claims
    about the walk: `__pycache__` is skipped, and an undecodable file is passed over rather than
    crashing the count.
    """
    skill_dir = tmp_path / "core/skills/review-close"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "Q-1 and Q-22 and Q-1 again. BeanRider ISSUE-0001, BeanRider ISSUE-0002, BeanRider.",
        encoding="utf-8")
    (tmp_path / "core/other.md").write_text("Q-7 Q-8", encoding="utf-8")
    pyc = tmp_path / "core/__pycache__"
    pyc.mkdir()
    (pyc / "stale.pyc").write_text("Q-999 Q-998 Q-997", encoding="utf-8")
    (tmp_path / "core/blob.bin").write_bytes(b"\xff\xfe Q-555")
    # skill: Q-1, Q-22, Q-1 = 3 ; other.md: 2 ; pycache and undecodable excluded => core 5
    assert _seven_two_figures(root=tmp_path) == (5, 3, 2)


def seven_two_problems(spec: str, computed: tuple) -> list[str]:
    """The real comparison, as a FUNCTION so a control can drive it over mutated input.

    Extracted after this phase's round found the first version's control VACUOUS: it re-ran the
    regex on its own mutation and asserted `n + 1 != n`, which is arithmetically always true, and
    never called the guard at all. Four mutations that killed the gate outright — comparing the
    computed tuple to itself, returning no problems, hard-coding the figures, neutering the
    duplicate-row arm — were caught by NONE of it.

    The sibling `per_section_problems` (retired by Phase 499) already carried this exact lesson,
    including a docstring recording the identical prior failure. Inheriting that guard's shape
    without its lesson is what produced this one, twice in one phase: the duplicate-row arm was
    the first.
    A comparison written inline in a test body cannot be driven by a control; that is the whole
    reason this is a function.
    """
    rows = list(_SEVEN_TWO_ROW.finditer(spec))
    if not rows:
        return ["§ 7.2's `current state, at HEAD:` row is gone or reshaped — it is the only thing "
                "reading that section's figures, and `Q-506` is about what happens without it"]
    # EXACTLY one, for the reason the retired per-section guard carried: `re.search` takes the FIRST
    # match, so a second row left by a half-applied update sits there drifted and unread. This
    # phase's author-side battery demonstrated it — a drifted row appended AFTER the real one
    # passed, while the same row placed BEFORE it failed.
    if len(rows) != 1:
        return [f"{len(rows)} `§ 7.2 current state` rows in the spec; exactly one may exist, or "
                f"the guard silently reads whichever comes first"]
    published = tuple(int(g.replace(",", "")) for g in rows[0].groups())
    # Non-vacuity: published 0 against a computed 0 would agree over an empty population, which is
    # the shape `Q-506` is a symptom of rather than a cure for.
    if not all(c > 0 for c in computed):
        return [f"§ 7.2's derived population is empty somewhere: {computed} — the comparison "
                f"would pass by agreeing about nothing"]
    labels = ("Q- ids across core/", "BeanRider mentions", "BeanRider ISSUE ids")
    return [f"{lab}: published {p:,}, computed {c:,}"
            for lab, p, c in zip(labels, published, computed) if p != c]


def test_the_spec_publishes_the_authoring_figures_it_computes():
    """§ 7.2's three figures must be what the tree holds — `Q-506`.

    Hard since Phase 499 (`Q-787`, Wade's ruling): it was an advisory warning, and `Q-786` showed
    a drift in its core figure sitting behind one. A commit that adds a `Q-` id under `core/`
    updates the row in the same commit.

    Filed by Phase 294's round: only two modules open this spec, and NEITHER reads § 7.2, so its
    four load-bearing counts rot exactly as the originals did. Phase 295 then moved two more with
    its own splits, which is the second demonstration in two phases.

    It does NOT claim the surrounding prose is correct — only that these three numbers describe
    this tree.
    """
    problems = seven_two_problems(SPEC.read_text(encoding="utf-8"), _seven_two_figures())
    assert not problems, (
        "§ 7.2's published authoring figures disagree with the tree:\n  "
        + "\n  ".join(problems)
        + "\n\nRe-derive with `tools/phase294_figures.py` (maintainer-side; never ships) and "
          "update the `§ 7.2 current state` row in the same commit."
    )


def test_the_authoring_test_fails_on_a_drifted_row(tmp_path, monkeypatch):
    """The hard § 7.2 test must go red on a drifted row, run as itself.

    Phase 499's battery (S02): with the test hard and the live row current, replacing its
    `problems` with `[]` left the module green, because every control above drives
    `seven_two_problems` and none drives the test. This runs the test over a copy of the spec
    whose first figure is one off.
    """
    text = SPEC.read_text(encoding="utf-8")
    row = _SEVEN_TWO_ROW.search(text)
    assert row, "no § 7.2 row to drift; the test itself says what that means"
    # Every figure in turn (the round's X01: no control drifted the third).
    labels = ("Q- ids across core/", "BeanRider mentions", "BeanRider ISSUE ids")
    assert len(labels) == row.re.groups
    for group, label in enumerate(labels, 1):
        lo, hi = row.span(group)
        drifted = tmp_path / f"spec{group}.md"
        drifted.write_text(text[:lo] + f"{int(row.group(group).replace(',', '')) + 1:,}"
                           + text[hi:], encoding="utf-8")
        monkeypatch.setattr(sys.modules[__name__], "SPEC", drifted)
        with pytest.raises(AssertionError, match=label):
            test_the_spec_publishes_the_authoring_figures_it_computes()


def test_every_tools_script_a_remedy_here_names_exists():
    """A remedy naming a file that does not exist is a remedy nobody can follow.

    `tools/phase295_figures.py` was named as the way to re-derive § 7.2's four figures and has
    **never existed in this repository's history** — those figures come from
    `tools/phase294_figures.py`, which prints all four. Same fabricated-citation class this
    module's docstring already records once, where a first cut credited the lazy-import pattern
    to `tools/skill_audit_check.py`, another file that never existed.

    **Scoped to ASSERTION MESSAGES, not to the file.** A first cut read the whole source and
    failed on its own docstring — which names both nonexistent scripts, correctly, as the
    history of this defect. A guard about dangling citations that cannot survive a record of
    the citations it fixed is the wrong guard: prose may name a file that is gone, a remedy
    may not.
    """
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    named: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert) or node.msg is None:
            continue
        for sub in ast.walk(node.msg):
            if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                named |= set(re.findall(r"tools/[A-Za-z0-9_./-]+\.(?:py|sh|md)", sub.value))
    assert named, "no tools/ path named in any assertion message — the guard finds nothing"
    missing = sorted(n for n in named if not (REPO / n).exists())
    assert not missing, (
        f"{len(missing)} tools/ path(s) named in a remedy here do not exist: {missing}. "
        f"A remedy message is only as good as the command it names."
    )


def test_a_drifted_authoring_row_is_reported():
    """Control: a row disagreeing with the tree must be REFUSED, driving the real arm."""
    spec = SPEC.read_text(encoding="utf-8")
    computed = _seven_two_figures()
    row = _SEVEN_TWO_ROW.search(spec)
    assert row, "no row to drift"
    drifted = spec.replace(row.group(0),
                           row.group(0).replace(f"BeanRider mentions {computed[1]}",
                                                f"BeanRider mentions {computed[1] + 7}"), 1)
    assert drifted != spec, "the control mutated nothing"
    assert seven_two_problems(drifted, computed), "a drifted row was accepted"


def test_a_duplicated_authoring_row_is_reported():
    """Control: a SECOND row — before or after the real one — must be refused either way.

    Both orders, because the defect this closes was order-dependent: the first version passed a
    drifted duplicate placed after the real row and failed the same one placed before it.
    """
    spec = SPEC.read_text(encoding="utf-8")
    computed = _seven_two_figures()
    row = _SEVEN_TWO_ROW.search(spec).group(0)
    bogus = ("§ 7.2 current state, at HEAD:  Q- ids across core/ 1 "
             "· BeanRider mentions 1 · BeanRider ISSUE ids 1")
    for label, replacement in (("after", row + "\n" + bogus), ("before", bogus + "\n" + row)):
        assert seven_two_problems(spec.replace(row, replacement, 1), computed), (
            f"a duplicate row placed {label} the real one was accepted"
        )


def test_an_empty_authoring_population_is_reported():
    """Control: agreeing about nothing is not agreement.

    The row must be ZEROED TOO. A first version passed the live row against a zeroed population,
    where the ordinary drift comparison reports a problem anyway — so removing the non-vacuity arm
    left that control green and the mutation survived. The failure this arm exists for is a zeroed
    row agreeing with a zeroed tree, and only that input reaches it.
    """
    spec = SPEC.read_text(encoding="utf-8")
    row = _SEVEN_TWO_ROW.search(spec).group(0)
    zeroed = re.sub(r"(?<= )\d[\d,]*(?=(\s|$))", "0", row)
    assert zeroed != row, "the control zeroed nothing"
    problems = seven_two_problems(spec.replace(row, zeroed, 1), (0, 0, 0))
    assert problems, "a zeroed row against an empty population was accepted"
    assert "empty" in problems[0], (
        f"refused, but not by the non-vacuity arm — message was {problems[0]!r}"
    )


def test_a_missing_authoring_row_is_reported():
    """Control: the guard must not fall silent when its own row is deleted.

    Asserts the MESSAGE, not just that something was returned. Without that, neutering the
    missing-row arm still reports a problem — the exactly-one arm catches `rows == []` as a count
    of zero — and the control cannot tell the two apart, which is how it survived its own
    mutation.
    """
    spec = SPEC.read_text(encoding="utf-8")
    row = _SEVEN_TWO_ROW.search(spec).group(0)
    problems = seven_two_problems(spec.replace(row, "(row removed)", 1), _seven_two_figures())
    assert problems, "a spec with no `§ 7.2 current state` row was accepted"
    assert "gone or reshaped" in problems[0], (
        f"refused, but not by the missing-row arm — message was {problems[0]!r}"
    )


def test_the_section_map_fork_guard_is_not_vacuous():
    """`test_every_copy_of_the_campaign_section_map_agrees` has no control of its own.

    Phase 300's round killed every mutation to the map's SUBJECT — removing `2d` from any of the
    three copies, one-character heading drift, a phantom id — and then neutered the guard itself
    two ways (`distinct = {}`, dropping a copy from `copies`) with the suite green. The guard is
    load-bearing for every phase in the ratified bundle plan and was red-on-arrival in this very
    phase, which is the strongest evidence it works and no evidence at all that it cannot be
    switched off.
    """
    import test_thinning_transforms as TT
    ref = {"3b": "a", "4c": "b"}
    assert TT.section_map_problems({"x": ref, "y": dict(ref)}, ref) == []
    assert TT.section_map_problems({"x": ref, "y": {"3b": "a"}}, ref), "a forked copy passed"
    assert TT.section_map_problems({"x": ref, "y": {}}, ref), "an empty copy passed"


# ─────────────────────────────────────────────────────────────────────────────
# The convention's other two surfaces — `Q-504`'s dimension half.
#
# The ratchet above is mechanical and self-evidently wired. These are the two places
# the convention is WRITTEN, and prose is what goes stale: a destination that stops
# existing, or a round dimension deleted in a tidying pass, both leave the ratchet
# guarding one skill while the rule it enforces has quietly stopped being stated.
RATIONALE_REFERENCE_SKILLS = ("review-close", "claim-task", "security-audit", "codebase-review")
RATIONALE_SECTION = "## Where new rationale goes"

# Both constants above are the guard's subject, and the round's guards lens disarmed each with
# a one-token edit that left the module green: `RATIONALE_SECTION = "#"` (every `REFERENCE.md`
# contains a `#`) and `RATIONALE_REFERENCE_SKILLS = ("review-close",)`, which stops checking
# `Q-504`'s entire deliverable. Unlike the three declared constant-edit no-ops, those make an
# arm assert NOTHING rather than assert a looser bound, so they are pinned rather than declared.
assert RATIONALE_SECTION.startswith("## ") and len(RATIONALE_SECTION) > 12, (
    "RATIONALE_SECTION no longer names a heading; a short or prefix-weakened value is "
    "satisfied by any markdown file and the destination check stops checking"
)
assert len(RATIONALE_REFERENCE_SKILLS) >= 4, (
    "the destination check covers fewer than the four skills `CLAUDE.md` round dimension 10 "
    "names. Narrowing this set is how `Q-504`'s sibling deliverable stops being guarded — "
    "if a skill genuinely leaves the convention, remove it from CLAUDE.md in the same commit "
    "and this bound with it."
)


def test_every_named_skill_has_a_reference_destination():
    """A rule that says "author it over there" needs a *there* for each skill it binds.

    Phase 290's finding was an invoker that shipped to nobody; this is the same defect
    pointed the other way — a convention naming a destination that does not exist reads as
    binding and enforces nothing. `CLAUDE.md`'s dimension 10 names these four skills, so
    these four must each carry the section that receives the text.
    """
    missing = []
    for slug in RATIONALE_REFERENCE_SKILLS:
        ref = REPO / "core/skills" / slug / "REFERENCE.md"
        if not ref.is_file():
            missing.append(f"{slug}: no REFERENCE.md")
            continue
        if RATIONALE_SECTION not in ref.read_text(encoding="utf-8"):
            missing.append(f"{slug}: REFERENCE.md has no `{RATIONALE_SECTION}` section")
    assert not missing, (
        "`CLAUDE.md` round dimension 10 sends new rationale to a skill's `REFERENCE.md`, "
        "and for these skills there is nowhere for it to go:\n  " + "\n  ".join(missing)
    )


def test_the_round_dimension_is_stated_in_claude_md():
    """The recall half of `Q-504`, and the half that can be deleted without anything failing.

    Kept deliberately narrow: it asserts the dimension is stated and that it still names the
    skills the sibling guard checks, not the wording. A guard pinned to prose gets deleted
    when the prose is legitimately rewritten — the over-strictness direction Phase 288's
    round measured — so what is pinned here is the JOIN between the two surfaces.
    """
    claude_md = REPO / "CLAUDE.md"
    if not claude_md.is_file():
        pytest.skip("CLAUDE.md is maintainer-side and excluded from the public mirror")
    text = claude_md.read_text(encoding="utf-8")
    assert "Round dimension 10" in text, (
        "`CLAUDE.md` no longer states round dimension 10. The ratchet in this module is the "
        "mechanical half of `Q-504`; without the dimension, a phase that adds rationale to a "
        "skill with no census — three of the four — is read by nobody and caught by nothing."
    )
    dimension = text[text.index("Round dimension 10"):][:2000]
    unnamed = [s for s in RATIONALE_REFERENCE_SKILLS if f"`{s}`" not in dimension]
    assert not unnamed, (
        f"round dimension 10 no longer names {unnamed}, but "
        "`test_every_named_skill_has_a_reference_destination` still demands a destination "
        "for them — the two surfaces have drifted apart, and one of them is wrong"
    )


def test_every_reference_destination_is_reachable_from_its_runner():
    """A destination nobody is pointed at is Phase 290's defect one step further along.

    `review-close/SKILL.md` has carried an "Editing this skill rather than running it?" pointer
    since its `REFERENCE.md` was written. The three siblings Phase 297 added shipped without
    one, so an editor opening those runners got no signal the destination existed — found by
    the round's execution lens, which noted the sibling test's own docstring cites Phase 290's
    "invoker that shipped to nobody" while committing the same defect.

    The pointer must also be EARLY: a reader who has to scroll past the procedure to learn
    where rationale goes has already started writing it in the runner.
    """
    unreachable = []
    for slug in RATIONALE_REFERENCE_SKILLS:
        body = (REPO / "core/skills" / slug / "SKILL.md").read_text(encoding="utf-8")
        if "REFERENCE.md" not in body:
            unreachable.append(f"{slug}: SKILL.md never mentions REFERENCE.md")
            continue
        line = body[:body.index("REFERENCE.md")].count("\n") + 1
        if line > 40:
            unreachable.append(f"{slug}: the pointer is at line {line}, past the opening")
    assert not unreachable, (
        "skill runners that do not point at their editor reference:\n  "
        + "\n  ".join(unreachable)
    )
