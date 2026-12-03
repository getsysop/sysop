"""Phase 505 — `Q-628`: an executor's `## Smoke result` reaches Step 3c's ask.

An executor that ran a task's manual smoke wrote its evidence only into the claim's run
directory, which Step 4c deletes before any PR exists (upstream #784). The executor now
records it in the task body (`tasks/schema.md` § *Smoke result*), and `smoke_detect.py`
prints it inside the signal it speaks for: an `EXECUTOR RESULT:` line with the verdict read
off the section's first line, and the section itself after the procedure, under
`---EXECUTOR RESULT <id>---`. It is evidence beside the ask, never an answer: it raises no
signal of its own and does not change the procedure's `KEY:`.

Every remote here is a local bare repository. No fixture names a real URL.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_review_close_smoke_gate import _run, _signals, _sources  # noqa: E402
from test_review_close_smoke_held_and_tip import _field, _index, _keys, _task, _tree  # noqa: E402
from test_review_close_smoke_index_reads import DOC_X, LOCK, PROC, _branch  # noqa: E402

RESULT = ("## Smoke result\n\nPASS\n\n2026-11-25. Ran steps 1-3 against staging.\n\n"
          "    $ export --all\n    # smoke test run: ok\n    wrote 12 rows\n")


def _out(tmp_path: Path, body: str, *, smoke: bool = True, pending=None, locks=None) -> str:
    repo = _tree(tmp_path, index=_index(_task("FEAT-X", smoke=smoke)),
                 bodies={"FEAT-X.md": "# X\n"}, pending=pending,
                 locks={"FEAT-X.lock": LOCK} if locks is None else locks)
    _branch(repo, body=body)
    return _run(repo, [], branches=["feat/x"])


def _result_blocks(out: str) -> list[str]:
    """Each `---EXECUTOR RESULT <id>---` block's text, up to the next marker or the end."""
    blocks, cur = [], None
    for ln in out.splitlines():
        if ln.startswith("---EXECUTOR RESULT "):
            cur = [ln]
            blocks.append(cur)
        elif ln.startswith("---SIGNAL---"):
            cur = None
        elif cur is not None:
            cur.append(ln)
    return ["\n".join(b) for b in blocks]


def test_a_recorded_pass_rides_inside_the_procedures_signal(tmp_path):
    out = _out(tmp_path, PROC + "\n" + RESULT)
    assert _signals(out) == 1, out
    assert _sources(out) == ["tasks/index.yml § FEAT-X"], out
    [line] = _field(out, "EXECUTOR RESULT")
    assert line.startswith("PASS — FEAT-X, recorded in `open/FEAT-X.md`, read from feat/x@"), line
    [block] = _result_blocks(out)
    assert block.splitlines()[0] == "---EXECUTOR RESULT FEAT-X---"
    assert "Ran steps 1-3 against staging." in block and "wrote 12 rows" in block
    # The procedure's own text stops at the result heading: the result is not asked.
    signal = out.split("---SIGNAL---")[1].split("---EXECUTOR RESULT")[0]
    assert "Drive the export end to end." in signal and "Smoke result" not in signal


@pytest.mark.parametrize("first, verdict", [
    ("PASS", "PASS"),
    ("FAIL — step 2 returned a 400", "FAIL"),
    ("fail: org policy", "FAIL"),
    ("Pass", "PASS"),
    ("PASSED", "UNREADABLE"),
    ("Ran it, looked fine.", "UNREADABLE"),
    ("**PASS**", "UNREADABLE"),
    ("PASS or FAIL — <the failing step>", "UNREADABLE"),   # the schema's template, unfilled
    ("PASS/FAIL", "UNREADABLE"),
    ("Pass? Not run — staging was down", "UNREADABLE"),
    ("PASS — steps 1-2; step 3 FAILED", "UNREADABLE"),
    ("FAILED", "UNREADABLE"),
])
def test_the_verdict_is_read_off_the_first_line_and_never_guessed(tmp_path, first, verdict):
    out = _out(tmp_path, PROC + f"\n## Smoke result\n\n{first}\n\nDetails.\n")
    [line] = _field(out, "EXECUTOR RESULT")
    assert line.split(" — ")[0] == verdict, line


def test_an_empty_result_section_is_unreadable(tmp_path):
    out = _out(tmp_path, PROC + "\n## Smoke result\n")
    assert _field(out, "EXECUTOR RESULT")[0].startswith("UNREADABLE — "), out


def test_the_result_heading_alone_raises_no_signal(tmp_path):
    """Not a procedure heading: an undeclared task whose body holds only a result is silent."""
    out = _out(tmp_path, "# X\n\n" + RESULT, smoke=False)
    assert out.splitlines() == ["NO_SMOKE_REQUIRED"], out


def test_a_declared_task_with_only_a_result_is_still_asked_and_carries_it(tmp_path):
    out = _out(tmp_path, "# X\n\n" + RESULT)
    assert _signals(out) == 1, out
    assert "no procedure heading matched" in out, out
    assert _field(out, "EXECUTOR RESULT")[0].startswith("PASS — FEAT-X"), out


def test_indented_output_quoting_a_procedure_phrase_raises_nothing(tmp_path):
    """RESULT's pasted output holds `# smoke test run`, indented four spaces as the schema says."""
    out = _out(tmp_path, PROC + "\n" + RESULT)
    assert _signals(out) == 1, out


def test_a_fenced_result_heading_is_not_read(tmp_path):
    body = PROC + "\n## Plan\n\n```markdown\n## Smoke result\n\nPASS\n```\n"
    out = _out(tmp_path, body)
    assert _field(out, "EXECUTOR RESULT") == [], out
    assert _result_blocks(out) == [], out


def test_an_unclosed_fence_hides_no_result_heading(tmp_path):
    """As for the procedure: a fence still open at the end of the file fences nothing."""
    out = _out(tmp_path, PROC + "\n```text\nunterminated\n\n## Smoke result\n\nPASS\n")
    assert _field(out, "EXECUTOR RESULT")[0].startswith("PASS — FEAT-X"), out


@pytest.mark.parametrize("heading, read", [
    ("## Smoke result (2026-11-25)", True),
    ("### smoke   result", True),
    ("## Staging smoke result (2026-10-15)", False),   # a consumer's post-merge record shape
    ("## Smoke results", False),
    ("    ## Smoke result", False),                     # four spaces: code, not a heading
])
def test_which_headings_are_read_as_a_result(tmp_path, heading, read):
    out = _out(tmp_path, PROC + f"\n{heading}\n\nPASS\n")
    assert bool(_field(out, "EXECUTOR RESULT")) is read, out


def test_a_result_does_not_change_the_procedures_key(tmp_path):
    """An answer recorded against the procedure must still cover it once a result is added."""
    doc = {"feat-x.md": DOC_X}
    without = _keys(_out(tmp_path / "a", PROC, pending=doc))
    with_result = _keys(_out(tmp_path / "b", PROC + "\n" + RESULT, pending=doc))
    assert without and without == with_result


def test_the_result_section_ends_at_the_next_heading_of_its_level(tmp_path):
    out = _out(tmp_path, PROC + "\n" + RESULT + "\n## Plan\n\nThe plan's own text.\n")
    [block] = _result_blocks(out)
    assert "wrote 12 rows" in block and "The plan's own text." not in block, block


def test_two_results_are_both_shown_never_merged(tmp_path):
    body = PROC + "\n## Smoke result\n\nFAIL — 400\n\n## Smoke result\n\nPASS\n"
    out = _out(tmp_path, body)
    assert [ln.split(" — ")[0] for ln in _field(out, "EXECUTOR RESULT")] == ["FAIL", "PASS"], out
    assert len(_result_blocks(out)) == 2, out


def test_a_doc_restating_the_procedure_carries_the_tasks_result(tmp_path):
    """The doc's signal hides the body's identical text, so the doc's signal carries the result."""
    doc = {"feat-x.md": DOC_X + "\n" + PROC.split("\n", 2)[2]}
    out = _out(tmp_path, PROC + "\n" + RESULT, pending=doc, locks={})
    assert _sources(out) == ["sysop/runtime/pending-docs/feat-x.md"], out
    assert _field(out, "EXECUTOR RESULT")[0].startswith("PASS — FEAT-X"), out


def test_a_doc_with_no_ids_carries_the_result_of_the_task_its_branch_links(tmp_path):
    """A doc on an approved branch may carry no `roadmap_ids`; restating the procedure, it still
    hides the body's signal, so it speaks for the tasks its branch links (here by a lock)."""
    doc = {"feat-x.md": "---\nbranch: feat/x\n---\n# Summary\n\n" + PROC.split("\n", 2)[2]}
    out = _out(tmp_path, PROC + "\n" + RESULT, pending=doc)
    assert _sources(out) == ["sysop/runtime/pending-docs/feat-x.md"], out
    assert _field(out, "EXECUTOR RESULT")[0].startswith("PASS — FEAT-X"), out


def test_a_task_the_signal_speaks_for_with_no_record_is_named_none(tmp_path):
    """A doc naming two tasks, one with a PASS: the other's NONE line keeps "every line reads
    PASS" from holding for a procedure half of which nobody ran."""
    idx = _index(_task("FEAT-X"), _task("FEAT-Y"))
    doc = ("---\nbranch: feat/x\nroadmap_ids: [FEAT-X, FEAT-Y]\n---\n# Summary\n\n"
           "## Manual smoke required\n1. Drive X and Y end to end.\n")
    repo = _tree(tmp_path, index=idx, bodies={"FEAT-X.md": "# X\n", "FEAT-Y.md": "# Y\n"},
                 pending={"feat-x.md": doc})
    _branch(repo, body="# X\n\n" + RESULT)
    out = _run(repo, [], branches=["feat/x"])
    doc_block = out.split("---SIGNAL---")[1]
    lines = [ln for ln in doc_block.splitlines() if ln.startswith("EXECUTOR RESULT: ")]
    assert [ln.split(" — ")[0] for ln in lines] == ["EXECUTOR RESULT: PASS", "EXECUTOR RESULT: NONE"], out
    assert lines[1] == "EXECUTOR RESULT: NONE — FEAT-Y, no `## Smoke result` read for it", out


def test_a_signal_whose_tasks_have_no_record_prints_no_result_line(tmp_path):
    """No NONE line without a result: the output an older script printed is unchanged."""
    out = _out(tmp_path, PROC)
    assert _field(out, "EXECUTOR RESULT") == [], out


def test_another_tasks_result_is_not_shown(tmp_path):
    """A result rides only on a signal that speaks for its task."""
    idx = _index(_task("FEAT-X"), _task("FEAT-Y", smoke=False))
    lock_y = LOCK.replace("FEAT-X", "FEAT-Y")
    repo = _tree(tmp_path, index=idx, bodies={"FEAT-X.md": "# X\n", "FEAT-Y.md": "# Y\n"},
                 locks={"FEAT-X.lock": LOCK, "FEAT-Y.lock": lock_y})
    _branch(repo, body=PROC)
    _git_body_y(repo)
    out = _run(repo, [], branches=["feat/x"])
    assert _signals(out) == 1 and _field(out, "EXECUTOR RESULT") == [], out


def _git_body_y(repo: Path) -> None:
    from test_review_close_smoke_held_and_tip import _git
    _git(repo, "checkout", "-q", "feat/x")
    (repo / "tasks/open/FEAT-Y.md").write_text("# Y\n\n" + RESULT, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "y result")
    _git(repo, "checkout", "-q", "main")
