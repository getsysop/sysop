"""Phase 504 (`Q-473`, with `Q-472`'s conventions half): Step 2b's convention set is derived.

`/review-close` Step 2b handed its convention gate `## Prevention Conventions` and
`## Testing Patterns` "plus any other section step 0 identified", and step 0 printed no list, so
a consumer's own rule section (a `## Conventions` holding evidence rules) was never handed to
the gate. `convention_size.py` with no argument now derives the set: every `## ` section except
the ones `WORKFLOW.md` § 6.1 names as describing the project or configuring a skill. On Wade's
ruling (2026-11-24) the exclusions were § 6.1's names only, with no consumer setting; Phase 515
added `## Convention sections`' `exclude:` lines on his ruling of 2026-12-07
(`tests/test_convention_map.py`).

`--write` cuts the copy the write-once arm hands every agent, so no model retypes it (#868).

These pin: the exclusion list against § 6.1's two tables, the matching rule, the cut's
exactness, and the refusals that keep a mistyped call from reading as an empty set.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "core/companion/scripts"
SCRIPT = SCRIPTS / "convention_size.py"
WORKFLOW = REPO / "core/companion/docs/WORKFLOW.md"
RULE_BEARING = {"Prevention Conventions", "Testing Patterns"}

sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(REPO / "tests"))
import convention_size  # noqa: E402
from skill_runner_text import text_of  # noqa: E402
from _copy_end import digest, sections_of  # noqa: E402


def run(cwd, *args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True,
                          text=True)


def section_6_1_headings() -> set:
    """Every `## <name>` a row of § 6.1's tables starts with."""
    text = WORKFLOW.read_text(encoding="utf-8")
    start = text.index("### 6.1 What CLAUDE.md should contain")
    end = text.index("\n### ", start + 1)
    return set(re.findall(r"^\| `## ([^`]+)` \|", text[start:end], re.M))


def test_the_exclusions_are_exactly_section_6_1_less_its_two_rule_sections():
    named = section_6_1_headings()
    assert RULE_BEARING <= named, named
    assert len(named) >= 20, named  # both tables were read, not one
    assert set(convention_size.DESCRIPTIVE) == named - RULE_BEARING, (
        "convention_size.DESCRIPTIVE and WORKFLOW.md § 6.1's tables disagree: a heading § 6.1 "
        "adds is handed to the convention gate until it is listed, and one listed that § 6.1 "
        f"never named is hidden from it. Only in the script: "
        f"{sorted(set(convention_size.DESCRIPTIVE) - named)}; only in § 6.1: "
        f"{sorted(named - RULE_BEARING - set(convention_size.DESCRIPTIVE))}")


@pytest.mark.parametrize("heading, kept", [
    ("Task Workflow (pointer)", False),
    ("Task Workflow", False),          # the reference consumer writes it without the note
    ("key files", False),              # case is not a distinction
    ("Commands", False),
    ("Prevention Conventions", True),
    ("Testing Patterns", True),
    ("Conventions", True),             # a consumer's own rule section
    ("Commands for agents", True),     # a longer name is another section
    ("Architecture (legacy rules)", False),
])
def test_a_heading_is_excluded_by_its_name_without_a_trailing_note(heading, kept):
    text = f"# P\n\n## {heading}\n\nbody\n"
    got, excluded = convention_size.derive(text)
    assert (got == [heading]) is kept, (got, excluded)
    assert (excluded == []) is kept, (got, excluded)


def test_derive_skips_a_quoted_heading_and_names_each_section_once():
    text = ("# P\n\n## Rules\n\na\n\n```md\n## Quoted\n```\n\n## Commands\n\nmake\n\n"
            "## Rules\n\nb\n<!--\n## Hidden\n-->\n")
    assert convention_size.derive(text) == (["Rules"], [("Commands", convention_size.DESCRIPTIVE["Commands"])])


def _claude(tmp_path, text):
    (tmp_path / "CLAUDE.md").write_text(text, encoding="utf-8")


DOC = ("# Project\n\n"
       "## Prevention Conventions\n\n- one\n\n### Sub\n\n- two\n\n"
       "## Commands\n\n- make\n\n"
       "## Evidence rules\n\n- cite\n\n```md\n## Not a heading\n```\n\n"
       "## Prevention Conventions\n\n- three, a second occurrence\n\n"
       "# Appendix\n\nnot in any section\n")


def test_write_copies_exactly_the_measured_spans_in_file_order(tmp_path):
    _claude(tmp_path, DOC)
    out = tmp_path / "sysop/runtime/2b-conventions.md"
    r = run(tmp_path, "--write", "sysop/runtime/2b-conventions.md")
    assert r.returncode == 0, r.stderr
    total = int(re.search(r"^\s*(\d+)  TOTAL$", r.stdout, re.M).group(1))
    copy = out.read_text(encoding="utf-8")
    # The sections are the `TOTAL`; the copy then ends on a blank line and its short end line,
    # the line a reviewer's receipt quotes, whose digest covers the copy's name and the sections.
    body, end = copy[:total], copy[total:]
    assert end == f"\nEND OF COPY {digest(body, out.name)}\n", end
    assert f"WROTE sysop/runtime/2b-conventions.md ({total} characters)" in r.stdout
    assert "## Commands" not in body and "# Appendix" not in body and "not in any section" not in body
    # Verbatim and in the file's order: the copy is the file with the left-out runs removed.
    expected = DOC[DOC.index("## Prevention Conventions"):DOC.index("## Commands")] \
        + DOC[DOC.index("## Evidence rules"):DOC.index("# Appendix")]
    assert body == expected
    assert "## Not a heading" in body  # a quoted heading is the section's text, not a boundary


def test_a_measurement_and_a_write_agree_with_the_explicit_names(tmp_path):
    """The derived set measures what passing its names would: one reader, two entries."""
    _claude(tmp_path, DOC)
    derived = run(tmp_path).stdout
    explicit = run(tmp_path, "Prevention Conventions", "Evidence rules").stdout
    assert [ln for ln in derived.splitlines() if not ln.startswith("EXCLUDED")] == explicit.splitlines()
    assert "EXCLUDED  ## Commands   (describes the project (WORKFLOW.md § 6.1))" in derived


@pytest.mark.parametrize("argv", [["--write"], ["--write", ""], ["--write", "a.md", "Rules"],
                                  ["Rules", "--write", "a.md"]])
def test_write_takes_one_path_and_no_section_names(tmp_path, argv):
    _claude(tmp_path, DOC)
    r = run(tmp_path, *argv)
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert r.stdout == ""
    assert not (tmp_path / "a.md").exists()


def test_a_write_over_an_unreadable_claude_md_writes_nothing(tmp_path):
    r = run(tmp_path, "--write", "out.md")
    assert r.returncode == 1 and "CLAUDE.md could not be read" in r.stderr
    assert not (tmp_path / "out.md").exists()


SKILL = REPO / "core/skills/review-close/SKILL.md"


def test_the_step_stops_on_an_older_script_and_on_a_write_that_did_not_happen():
    """The skew both stops exist for: an older `convention_size.py` refuses no argument (exit
    1), and reads `--write <path>` as two absent sections, `TOTAL 0`, exit 0, writing nothing.
    The measurement runs first, so its exit-1 stop is the guard; the `WROTE` stop is the second."""
    flat = " ".join(text_of(SKILL).split())
    measure = flat.index("python3 sysop/scripts/convention_size.py ```")
    assert flat.index("**Exit 1: stop and show its output.** A script older than this step "
                      "refuses a call with no section name", measure) - measure < 200
    write = flat.index("python3 sysop/scripts/convention_size.py --write sysop/runtime/2b-conventions.md")
    assert flat.index("**No `WROTE` line, or a length that is not the `TOTAL`: stop and show its "
                      "output.**", write) - write < 200


def test_section_6_1_tells_a_consumer_what_the_gate_reads():
    text = WORKFLOW.read_text(encoding="utf-8")
    start = text.index("### 6.1 What CLAUDE.md should contain")
    section = text[start:text.index("\n### ", start + 1)]
    assert ("**What the convention gate reads.** `/review-close` Step 2b hands its convention gate "
            "every `##` section of CLAUDE.md except the ones the two tables in this section name, "
            "other than `## Prevention Conventions` and `## Testing Patterns`.") in section


def test_step_1_forbids_widening_the_set_by_judgement():
    """The judgement-chosen tail was the defect: a set the runner widens by hand is one the
    lookup and the record did not key on, and one the measurement did not size."""
    flat = " ".join(text_of(SKILL).split())
    assert ("**Do not add or drop a section by judgement:** the lookup above and the record in "
            "step 4 key on this set.") in flat


# ── Phase 504's rounds: doubtful lines are named, never silently read either way ────────────
# Round 1 (lens A) found a column-0 reader folding an indented or setext rule heading into an
# excluded section silently; round 2 (lens C) found the CommonMark-ish reader that replaced it
# cutting sections on false setext underlines and list-nested headings, just as silently. Wade
# (2026-11-24): keep the column-0 reader and name every doubtful line on stderr.

@pytest.mark.parametrize("doubtful, line", [
    ("  ## Testing Patterns\n- never mock the db\n", 5),
    ("Testing Patterns\n----------------\n- never mock the db\n", 6),
    ("- wrapped\n  rule text\n===\n- never mock the db\n", 7),
], ids=["indented", "setext", "false-setext-under-a-list-item"])
def test_a_doubtful_heading_is_read_as_text_and_named(tmp_path, doubtful, line):
    text = f"## Commands\n\nmake test\n\n{doubtful}"
    _claude(tmp_path, text)
    r = run(tmp_path)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines()[-1].split() == ["0", "TOTAL"], r.stdout  # all under Commands
    assert f"NOTE: CLAUDE.md line {line} may be a heading to another reader" in r.stderr, r.stderr


def test_a_list_nested_heading_does_not_cut_a_kept_section(tmp_path):
    """Round 2's H2: `  ## Commands` inside a list item became an excluded section."""
    text = "## Rules\n\n- Logging:\n\n  ## Commands\n\n  never log secrets\n- always parameterize SQL\n"
    _claude(tmp_path, text)
    r = run(tmp_path)
    assert r.stdout.splitlines()[-1].split() == [str(len(text)), "TOTAL"], r.stdout
    assert "EXCLUDED" not in r.stdout
    assert "line 5 may be a heading" in r.stderr


def test_an_empty_heading_still_opens_a_kept_section(tmp_path):
    """`## ` with no name is a heading at column 0: it ends the section above and opens one."""
    _claude(tmp_path, "## Commands\nmake\n## \n- never Y\n")
    r = run(tmp_path, "--write", "c.md")
    assert "## (a heading with no name)" in r.stdout, r.stdout
    assert sections_of((tmp_path / "c.md").read_text(encoding="utf-8"), "c.md") == "## \n- never Y\n"


def test_a_list_item_over_a_rule_line_is_not_a_heading():
    kept, _ = convention_size.derive("## Rules\n\n- one\n---\n\n- two\n")
    assert kept == ["Rules"]


def test_a_byte_order_mark_does_not_hide_the_first_heading(tmp_path):
    """F2: a BOM before a line-1 `## ` dropped that section; the copy holds no BOM."""
    (tmp_path / "CLAUDE.md").write_bytes("﻿## Prevention Conventions\n- never X\n".encode("utf-8"))
    r = run(tmp_path, "--write", "c.md")
    assert re.search(r"^\s*\d+  ## Prevention Conventions$", r.stdout, re.M), r.stdout
    raw = (tmp_path / "c.md").read_bytes()
    assert sections_of(raw.decode("utf-8"), "c.md").encode("utf-8") == b"## Prevention Conventions\n- never X\n"
    assert not raw.startswith(b"\xef\xbb\xbf")


def test_the_copy_is_utf8_verbatim_and_wrote_names_its_real_length(tmp_path):
    """F3: a copy written in another encoding kept its character count, so only the bytes show
    it, and `WROTE` must report the sections' length as written, which is the `TOTAL`; the end
    line after them is not counted."""
    body = "## Rules\n- never — § 6.1 “quoted” ✓\n"
    _claude(tmp_path, body)
    r = run(tmp_path, "--write", "c.md")
    raw = (tmp_path / "c.md").read_bytes()
    assert raw.startswith(body.encode("utf-8"))
    assert sections_of(raw.decode("utf-8"), "c.md") == body
    assert f"WROTE c.md ({len(body)} characters)" in r.stdout


def test_a_copy_whose_text_ends_without_a_newline_still_ends_on_a_blank_line(tmp_path):
    """A `CLAUDE.md` with no final newline: the writer supplies the newline before the blank line
    and the end line, and the digest covers the text as measured."""
    text = "## Rules\n- never X"
    _claude(tmp_path, text)
    r = run(tmp_path, "--write", "c.md")
    assert f"WROTE c.md ({len(text)} characters)" in r.stdout, r.stdout
    assert (tmp_path / "c.md").read_text(encoding="utf-8") == f"{text}\n\nEND OF COPY {digest(text, 'c.md')}\n"


def test_an_empty_set_is_written_empty_so_the_receipt_still_stops(tmp_path):
    """A copy with no section gets no end line: an end line alone would be a copy the receipt
    accepts, where an empty one stops."""
    _claude(tmp_path, "# Title\n\nno sections here\n")
    r = run(tmp_path, "--write", "c.md")
    assert "WROTE c.md (0 characters)" in r.stdout, r.stdout
    assert (tmp_path / "c.md").read_bytes() == b""


def test_a_name_that_extends_another_is_measured_once(tmp_path):
    """F5: `## Rules #` (name `Rules`) also matched the pattern for `## Rules # #`."""
    text = "## Rules #\n- never X\n\n## Rules # #\n- never Y\n"
    _claude(tmp_path, text)
    r = run(tmp_path, "--write", "c.md")
    assert r.stdout.splitlines()[-2:] == [f"{len(text):>8}  TOTAL", f"WROTE c.md ({len(text)} characters)"], r.stdout
    assert sections_of((tmp_path / "c.md").read_text(encoding="utf-8"), "c.md") == text


def test_gate_verdict_refuses_beside_an_older_convention_size(tmp_path):
    """F4: an `--update` can keep a modified older `convention_size.py`, which measures its
    arguments on import and has no `derive`. The lookup exits 2 with a message, printing
    nothing of the old program's."""
    d = tmp_path / "scripts"
    d.mkdir()
    for n in ("gate_verdict.py", "close_arms.py", "security_map_filter.py", "security_partition.py"):
        (d / n).write_text((SCRIPTS / n).read_text(encoding="utf-8"), encoding="utf-8")
    (d / "convention_size.py").write_text(
        "import sys\nprint('0  ## lookup   (absent)')\nSECTIONS = sys.argv[1:]\n", encoding="utf-8")
    probe = ("import sys; sys.path.insert(0, sys.argv[1]); import gate_verdict as g\n"
             "try:\n    g.sources('convention', [])\nexcept g.Refuse as e:\n    print('REFUSED', e)\n")
    r = subprocess.run([sys.executable, "-I", "-c", probe, str(d)], cwd=tmp_path,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("REFUSED convention_size.py beside this script is older than it"), r.stdout
    assert "## lookup" not in r.stdout


def test_the_lookup_keys_a_bom_and_crlf_file_as_the_measurement_reads_it(tmp_path):
    """Round 2 (lens C): `gate_verdict.py` reading with plain UTF-8 kept the BOM and the `\r`,
    so the no-name key named other sections than the measurement and the explicit key."""
    import gate_verdict
    (tmp_path / "CLAUDE.md").write_bytes("\ufeff## Rules\r\n- a\r\n## Commands\r\nmake\r\n".encode("utf-8"))
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    cwd = Path.cwd()
    os.chdir(tmp_path)
    try:
        assert gate_verdict.sources("convention", []) == gate_verdict.sources("convention", ["Rules"])
    finally:
        os.chdir(cwd)


def test_the_runner_reports_the_measurement_notes():
    """A doubtful line is named only on stderr; the close must carry it to the person."""
    flat = " ".join(text_of(SKILL).split())
    assert ("Report each `NOTE:` it prints under Step 8's `Conventions:` line: a line it names as "
            "one that may be a heading is read as text, so any rules under it are counted with the "
            "section above, which may be excluded.") in flat


# ── Round 3 (lens D): the no-argument form names what a block hides ──────────────────────────

def test_a_heading_a_mispaired_fence_hides_is_named(tmp_path):
    """A list item's fence opening on its marker line, closed by an indented ``` that the shared
    reader reads as an opener, hides `## Prevention Conventions` until a later bare fence. The
    two-name call named it; the derived call must too."""
    _claude(tmp_path, "## Commands\n- ```bash\n  make\n  ```\n\n## Prevention Conventions\nNever push.\n\n"
                      "```bash\nls\n```\n\n## Testing\nx\n")
    r = run(tmp_path)
    assert "NOTE: CLAUDE.md line 6 is a `## Prevention Conventions` heading inside a fenced block" in r.stderr, r.stderr


def test_a_quoted_heading_whose_name_a_section_carries_is_not_named(tmp_path):
    _claude(tmp_path, "## Rules\n- a\n\n```md\n## Rules\n## Commands\n```\n\n## Commands\nmake\n")
    assert run(tmp_path).stderr == ""


def test_a_heading_inside_an_html_block_is_named_and_still_read(tmp_path):
    _claude(tmp_path, "## Prevention Conventions\nUse tabs.\n<div>\n## Commands\nNever push to main.\n</div>\n")
    r = run(tmp_path)
    assert "NOTE: CLAUDE.md line 4 is a heading inside what may be an HTML block" in r.stderr, r.stderr
    assert "EXCLUDED  ## Commands" in r.stdout


def test_a_closing_run_alone_is_an_empty_heading():
    assert convention_size.derive("## #\n- never Y\n")[0] == [""]
