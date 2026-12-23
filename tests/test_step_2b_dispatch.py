"""`Q-342` + `Q-352` — what Step 2b hands its reviewers, and how many fleets it runs.

`Q-342`: step 1 pasted `## Prevention Conventions` alone while step 0's skip
predicate (Phase 241) read three sources, so a target could survive the gate
*because* of a rule in `## Testing Patterns` and then be reviewed against a
taxonomy that did not contain it. Option (a) — widen the paste — was taken over
the filing's preferred (c), which only makes the shipped template
self-consistent and leaves every consumer who already followed it unfixed.

`Q-352`: Step 2b routed every merging diff against the convention map and never
against `security_map.md`, so the security map's judgment layer ran at audit time
only. A second fleet now runs, glob-gated, with the same `VERDICT: BLOCKED`
authority.

**The load-bearing test is behavioural.** Step 1's threshold-measurement command
is executable prose, so it is extracted from the skill and RUN against synthetic
`CLAUDE.md` fixtures with known section sizes. A `SECTIONS` list that drops a
section, a regex whose boundary is wrong, or a heredoc that does not parse all
redden it. The remaining assertions are textual because their subject is prose,
and each names a decision taken against a stated alternative rather than a
wording.
"""
import re
import sys
from pathlib import Path as _P

sys.path.insert(0, str(_P(__file__).resolve().parent))

from _prose_guard_helpers import carries  # noqa: E402
import subprocess
import sys
import textwrap
from pathlib import Path
from _reversal import assert_no_reversal
from skill_runner_text import text_of

REPO_ROOT = Path(__file__).resolve().parents[1]
REVIEW_CLOSE = REPO_ROOT / "core/skills/review-close/SKILL.md"
CLAIM_TASK = REPO_ROOT / "core/skills/claim-task/SKILL.md"

# THE REVERSAL LAYER lives in `tests/_reversal.py` (Phase 253, `Q-367`). This module
# carried its own 13-entry copy from Phase 247 until then; the shared list is a
# superset of it minus `will do`, whose retirement is recorded in that module and in
# `Q-367`'s archive entry.


def _measurement_command():
    """Step 1's conventions-threshold measurement, lifted out of the skill.

    Since Phase 387 (`Q-409` P3) the fence runs `convention_size.py`; it used to carry a
    heredoc whose `SECTIONS = [` list the runner edited. Since Phase 504 (`Q-473`) it names
    no section: the script derives the set. Anchored on the sentence before the fence and the
    bare invocation, so rewording elsewhere does not detach the guard from its subject.
    Returns the dedented shell command, pointed at this tree's script.
    """
    text = text_of(REVIEW_CLOSE)
    m = re.search(
        r"Measure it, do not estimate it\..*?```bash\n(.*?\n)   ```", text, re.S,
    )
    assert m, "step 1's measurement fence is gone"
    body = textwrap.dedent(m.group(1))
    assert body.strip() == "python3 sysop/scripts/convention_size.py", body
    scripts = Path(__file__).resolve().parents[1] / "core" / "companion" / "scripts"
    return body.replace("python3 sysop/scripts/", f"python3 {scripts}/")


def _run_measure(tmp_path, claude_md):
    (tmp_path / "CLAUDE.md").write_text(claude_md, encoding="utf-8")
    r = subprocess.run(["bash", "-c", _measurement_command()], cwd=tmp_path,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def test_the_measurement_counts_every_convention_section_not_just_the_first(tmp_path):
    """The defect, expressed as arithmetic.

    Two rule-bearing sections § 6.1 names, a consumer's own section § 6.1 does not
    (`Q-473`: the one the two-name set never handed the gate), and a decoy `##
    Architecture` between them. The derived set is the three, and the decoy is printed
    as excluded rather than counted.
    """
    pc, tp, own, arch = "x" * 500, "y" * 300, "w" * 200, "z" * 900
    doc = (
        "# CLAUDE.md\n\n"
        f"## Prevention Conventions\n\n{pc}\n\n"
        f"## Architecture\n\n{arch}\n\n"
        f"## Testing Patterns\n\n{tp}\n\n"
        f"## Evidence rules\n\n{own}\n"
    )
    out = _run_measure(tmp_path, doc)
    nums = [int(n) for n in re.findall(r"^\s*(\d+)", out, re.M)]
    assert len(nums) == 4, out                       # three sections + TOTAL
    per_section, total = nums[:3], nums[3]
    assert total == sum(per_section), out
    assert total > 500 + 300 + 200, out              # every kept body counted
    assert total < 500 + 300 + 200 + 900, (
        f"`## Architecture` was counted -- § 6.1 names it as describing the project\n{out}"
    )
    assert "## Testing Patterns" in out and "## Evidence rules" in out, out
    assert re.search(r"^EXCLUDED  ## Architecture ", out, re.M), out


def test_a_file_of_descriptive_sections_alone_measures_zero_and_exits_0(tmp_path):
    """A project whose `CLAUDE.md` holds only sections § 6.1 names as descriptive keeps
    its rules in the convention map. The command must print a `TOTAL` of 0 and exit 0, so
    the close reaches the zero-total arm instead of stopping at step 1."""
    doc = "# CLAUDE.md\n\n## Commands\n\nmake\n\n## Task Workflow (pointer)\n\nsee it\n"
    out = _run_measure(tmp_path, doc)
    assert out.splitlines()[-1].split() == ["0", "TOTAL"], out
    assert out.count("EXCLUDED  ") == 2, out


def test_the_paste_and_the_prompt_agree_on_the_widened_set():
    """`Q-342`'s actual failure was a DISAGREEMENT between what step 1 measured,
    what it wrote, and what the prompt told the agent it had. All three move
    together or the guard is worthless. Since `Q-473` one program does all three."""
    text = text_of(REVIEW_CLOSE)
    assert carries(text, "not `## Prevention Conventions` alone")
    # The prompt block is no longer named after one section...
    assert "     ## Project conventions\n" in text
    # ...it names the set the measurement printed...
    assert "Your authority is these CLAUDE.md sections: <every `## <name>` step 1's\n     measurement printed" in text
    # ...and the write-once arm has the script cut the set, never a hand copy.
    assert "python3 sysop/scripts/convention_size.py --write sysop/runtime/2b-conventions.md" in text
    assert "with the `Write` tool" not in text[text.index("**For each remaining target:**"):text.index("3b. **Spawn the security twin")]
    # The reviewer is told there is more than one and that any of them binds.
    assert "there is more than one, and a rule in\n     any of them binds" in text
    # Refusal of the filing's own preferred option is recorded, not silent.
    ref = text_of(REVIEW_CLOSE.with_name("REFERENCE.md"))
    assert "Still refused: moving `## Testing Patterns` under `## Prevention Conventions`" in ref


def test_the_security_twin_is_a_second_fleet_with_its_own_gate():
    """`Q-352`. Five properties, each decided against a named alternative."""
    text = text_of(REVIEW_CLOSE)
    m = re.search(r"^3b\. \*\*Spawn the security twin.*?(?=^4\. Collect all verdicts)",
                  text, re.M | re.S)
    assert m, "Step 2b has no security twin (step 3b)"
    step = m.group(0)

    # (a) A second agent, not a bigger prompt -- Phase 166's ~15% lens overlap.
    assert carries(step, "A second agent, not a bigger prompt")
    # (b) Glob-gated, so the doc-and-glue majority spawns nothing extra...
    assert carries(step, "`SPAWN` only if some glob in either security map matches")
    # ...and the skip is searched, never assumed: the script searches, and its notes are reported.
    assert carries(step, "Report every `WHOLE:` and `UNMATCHABLE:` line it prints under Step 8's `Security map:` line.")
    # (c) Its own copy, cut and written by the script, never by hand (Phase 395, `Q-666`).
    # Until then this pinned the hand write's target and its `rm -f`, because a write pointed
    # at `2b-conventions.md` let a stale write from either arm satisfy the other's freshness
    # check. The script now writes both files and prints a path only after writing it, so the
    # guard moves to what the agent is handed: the `COPY:` text or path, and the `FULL:` path
    # for the left-out sections. `test_security_map_filter.py` pins the file names.
    assert carries(step, 'python3 sysop/scripts/security_map_filter.py "<target>" "<default branch>"')
    assert "write them verbatim" not in step, "step 3b writes the security copy by hand again"
    m = re.search(r"`## Project conventions` becomes `## Security map`, carrying (.*)", step)
    assert m and "`COPY:` path" in m.group(1) and "`FULL:` path" in m.group(1) and "`OMITTED:`" in m.group(1), (
        "the twin's prompt no longer carries its cut copy, the left-out headings and the full copy"
    )
    # An uncomputed gate is the target's BLOCKED verdict, collected at item 4; never a skip.
    assert carries(step, "Its security verdict is `VERDICT: BLOCKED`, with the printed message as its one violation")
    # (d) The trap: a second baseline capture would invert step 2's delta.
    assert carries(step, "Do NOT capture a second baseline")
    # (e) BLOCKED authority -- the DISPOSITION, not its vocabulary. The round
    # inverted this while preserving every string the first version of this test
    # asserted ("Step 4 treats this fleet's `BLOCKED` as ADVISORY ONLY and the
    # close proceeds") and the entire suite stayed green. The twin's power to stop
    # a close is the whole of Q-352's escalation; a guard that cannot see it
    # removed is guarding the word, not the behaviour.
    assert carries(step, "VERDICT: BLOCKED` authority")
    assert carries(step, "advisory only — was considered and refused")
    # Phase 534 (`Q-333`): Step 4 no longer stops on a BLOCKED; it settles every one through the
    # `2b-fix` arm (fix, hold, waive or stop), the twin's included.
    assert carries(step, "Step 4 already settles *any* `BLOCKED` the same way"), (
        "the twin's verdict no longer routes into Step 4's handling of a BLOCKED -- an "
        "advisory security lens is the filed state with one more line of output"
    )
    for inversion in ("advisory only and the close proceeds",
                      "as advisory only", "the close proceeds"):
        assert inversion.lower() not in step.lower().replace(
            "advisory only — was considered and refused", ""), (
            f"the twin was downgraded to advisory: {inversion!r}"
        )

    # (f) And the reach is disclosed rather than implied: on a stock install most
    # of the shipped map is placeholders, so the twin skips application code.
    assert carries(step, "carry placeholder globs")
    assert carries(step, "still carry placeholder globs"), (
        "the skip report does not distinguish an unlocalized map from a clean one"
    )

    # (g) THE REVERSAL LAYER -- see the module header. The round made this twin
    # advisory, cascaded the doc-only skip onto it, folded it back into one
    # prompt, and reinstated the second-baseline trap, all with every pinned
    # string intact and the whole suite green.
    assert_no_reversal(
        step, "Step 2b step 3b",
        exempt=("advisory only — was considered and refused",),
    )


def _cascade_note():
    text = text_of(REVIEW_CLOSE)
    i = text.index("**This skip is about step 3's agent and does not reach step 3b's**")
    return text[i:text.index("\n\n", i)]


def test_the_no_cascade_note_cannot_be_reversed_in_place():
    """The round reversed this note four separate ways (`T14`, `T17`, `T26`, and a
    licensed assumed-absence) while keeping every string the presence check pins.
    The note's whole job is to REFUSE a cascade, so the vocabulary of granting one
    must not appear in it."""
    note = _cascade_note()
    assert_no_reversal(note, "Step 2b step 0's no-cascade note")
    for grant in ("covers step 3b as well", "skip here too", "serves both fleets",
                  "one classification of the diff serves both"):
        assert grant.lower() not in note.lower(), (
            f"the doc-only skip was cascaded onto the security twin: {grant!r}"
        )


def test_a_doc_only_skip_does_not_silence_the_security_lens():
    """The cascade that would have made the twin inert on exactly the diffs it
    was added for: the security map routes documentation paths BY DESIGN (the llm
    pack routes `<prompts dir>/**/*.md`; `security_map.md` routes root operational
    docs to A02), so step 0's doc-only skip must not reach step 3b."""
    text = text_of(REVIEW_CLOSE)
    assert "This skip is about step 3's agent and does not reach step 3b's" in text
    assert "a cascade would silence the security lens" in text


def test_the_two_fleets_report_on_two_lines():
    """One tally cannot carry both: a cycle where every target skipped the
    security twin and every target passed the convention check would read exactly
    like one where both fleets ran and both approved."""
    text = text_of(REVIEW_CLOSE)
    # Whitespace-insensitive on the column gutter: the round showed that adding a
    # longer label to this report block and re-aligning the column turns a shipped
    # gate red over a pure reformat. The property is that the line EXISTS with its
    # dispositions, not that it sits at a particular column.
    assert re.search(r"^Security map: +<N checked, N reused, N skipped \(no map match\)>", text, re.M)
    assert "never folded into `Conventions:`" in text


def test_the_executor_hop_reads_both_maps():
    """`Q-352`'s other end, at ALL THREE executor sites.

    The planner reads both maps; the executors re-scanned changed lines against
    the convention map alone, so half of what the plan was written against was
    never re-checked against the diff that resulted.

    **The first version of this test read `claim-task` alone, and the fix landed
    in 1 of 3 sites.** The round's guards lens pointed `auto-build`'s step at a
    non-existent map and deleted it outright; the whole suite stayed green. Worse,
    that step describes itself as *"the same gate /claim-task Step 7e's executor
    runs internally"*, so fixing one and not the other left the shipped prose
    asserting a parity that did not exist. The autonomous path is where this
    matters most, because it is the one nobody watches.
    """
    sites = {
        "claim-task": CLAIM_TASK,
        "auto-build": REPO_ROOT / "core/skills/auto-build/SKILL.md",
        "auto-fix": REPO_ROOT / "core/skills/auto-fix/SKILL.md",
    }
    for name, path in sites.items():
        text = path.read_text(encoding="utf-8")
        assert "security_map" in text, f"{name}: no security-map read anywhere"
        lone = [
            ln.strip() for ln in text.splitlines()
            if "convention_map.md" in ln
            and "security_map" not in ln
            and ("post-fix" in ln.lower() or "re-read the applicable conventions" in ln)
        ]
        assert not lone, (
            f"{name}: a post-fix convention read names the convention map without "
            f"the security map -- Q-352's gap, reopened at a site the first version "
            f"of this guard did not read:\n  " + "\n  ".join(l[:170] for l in lone)
        )
