"""Phase 515 (`Q-736`, inbound #1042): `## Convention sections` and the convention-map copy.

The derived convention set (Phase 504) kept a consumer's process prose and never reached the
zero-total arm, where that consumer's own program had cut its convention map, so its path-routed
rules reached no reviewer. On Wade's rulings (2026-12-07): `exclude:` lines leave a named section
out of the set; `map:` names a program `convention_map.py` runs per target, from the main
checkout with `python3 -I`, on the consumer's existing contract; a program the unattended close
class admits is refused; any failure stops the close.

These pin the block's reading, the wrapper's refusals and contract checks, the receipt's
receipt's one-line-per-file match, the verdict key's cover of the program, and the prepare/resume carry.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "core/companion/scripts"
WRAPPER = SCRIPTS / "convention_map.py"
SIZE = SCRIPTS / "convention_size.py"
PINS = SCRIPTS / "review_pins.py"
SKILL = REPO / "core/skills/review-close"

sys.path.insert(0, str(SCRIPTS))
import close_run  # noqa: E402
import convention_size  # noqa: E402
from _copy_end import digest, receipt_for, sections_of  # noqa: E402

ENV = {k: v for k, v in os.environ.items()
       if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}
GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]

# A program on the contract: writes this target's copy and prints its COPY: line. Words before the
# target are echoed into the copy, so a test can see what it was given.
GOOD = '''import hashlib, os, sys
words, target, default = sys.argv[1:-2], sys.argv[-2], sys.argv[-1]
d = hashlib.sha256(target.encode()).hexdigest()[:12]
p = os.path.join("sysop", "runtime", f"2b-conventions-map-{d}.md")
os.makedirs(os.path.dirname(p), exist_ok=True)
body = f"# map for {target} on {default} with {words}\\n- a rule\\n"
open(p, "w", encoding="utf-8").write(body)
print("MATCHED: 1 section(s)")
print(f"COPY: {os.path.abspath(p)} ({len(body)} characters)")
'''


def git(cwd, *args):
    return subprocess.run(["git", *GIT_ID, *args], cwd=cwd, capture_output=True, text=True,
                          env=ENV, check=True)


def repo(tmp_path, claude: str, program: str | None = GOOD, path="scripts/lookup.py") -> Path:
    root = tmp_path / "r"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / "CLAUDE.md").write_text(claude, encoding="utf-8")
    if program is not None:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(program, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    return root


def wrap(root, *args):
    return subprocess.run([sys.executable, str(WRAPPER), *args], cwd=root, capture_output=True,
                          text=True, env=ENV)


MAP = "# P\n\n## Conventions\n\n- cite\n\n## Convention sections\n\nmap: scripts/lookup.py review\n"
CLASS = ("\n## Unattended close class\n\nblast_radius: single-file\nallow: scripts/** tasks/index.yml\n"
         "exclude: {excl}\n")


# ── the block, read by convention_size ──────────────────────────────────────────────────────────

def test_exclude_leaves_a_named_section_out_and_says_why():
    text = ("## Conventions\n\n- a\n\n## Process notes\n\n- b\n\n"
            "## Convention sections\n\nexclude: process notes\n")
    kept, excluded = convention_size.derive(text)
    assert kept == ["Conventions"]
    assert ("Process notes", "declared in ## Convention sections") in excluded
    assert ("Convention sections", "configures a skill (WORKFLOW.md § 6.1)") in excluded


def test_an_exclusion_that_names_no_section_is_a_note_not_a_drop():
    notes: list = []
    kept, _ = convention_size.derive("## Conventions\n\n- a\n\n## Convention sections\n\n"
                                     "exclude: Conventionz\n", notes)
    assert kept == ["Conventions"]
    assert any("'Conventionz', which names no section" in n for n in notes), notes


def test_no_block_derives_the_set_it_did_before():
    text = "## Conventions\n\n- a\n\n## Process notes\n\n- b\n"
    assert convention_size.derive(text)[0] == ["Conventions", "Process notes"]
    assert convention_size.config(text) == {"exclude": [], "map": ""}


def test_the_heading_is_found_as_the_measurement_finds_it():
    cfg = convention_size.config("## Convention Sections (local)\n\nexclude: A\n\n## A\n\nx\n")
    assert cfg["exclude"] == ["A"]


@pytest.mark.parametrize("block, why", [
    ("foo: 1\n", "not a `key: value` line"),
    ("map: a.py\nmap: b.py\n", "map is given twice"),
    ("exclude:\n", "exclude has no value"),
])
def test_a_malformed_block_stops_the_measurement(tmp_path, block, why):
    (tmp_path / "CLAUDE.md").write_text(f"## A\n\nx\n\n## Convention sections\n\n{block}",
                                        encoding="utf-8")
    r = subprocess.run([sys.executable, str(SIZE)], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 1 and why in r.stderr, (r.returncode, r.stderr)


def test_two_blocks_stop_the_measurement():
    with pytest.raises(convention_size.Malformed, match="2 `## Convention sections` sections"):
        convention_size.config("## Convention sections\n\nexclude: a\n\n"
                               "## Convention sections\n\nexclude: b\n")


# ── check ───────────────────────────────────────────────────────────────────────────────────────

def test_check_with_nothing_declared_is_no_arm(tmp_path):
    root = repo(tmp_path, "## Conventions\n\n- a\n", program=None)
    r = wrap(root, "check")
    assert (r.returncode, r.stdout.strip()) == (0, "MAP: none"), r


def test_check_with_a_program_is_the_arm(tmp_path):
    root = repo(tmp_path, MAP)
    r = wrap(root, "check")
    assert (r.returncode, r.stdout.strip()) == (3, "MAP: scripts/lookup.py review"), r


def test_a_program_the_unattended_class_admits_is_refused(tmp_path):
    root = repo(tmp_path, MAP + CLASS.format(excl="CLAUDE.md"))
    r = wrap(root, "check")
    assert r.returncode == 2 and "admits scripts/lookup.py" in r.stdout and "exclude:" in r.stdout, r


def test_a_program_the_class_excludes_may_run(tmp_path):
    root = repo(tmp_path, MAP + CLASS.format(excl="scripts/lookup.py"))
    assert wrap(root, "check").returncode == 3


def test_a_malformed_class_stops_rather_than_skipping_the_check(tmp_path):
    root = repo(tmp_path, MAP + "\n## Unattended close class\n\nnonsense line\n")
    r = wrap(root, "check")
    assert r.returncode == 2 and "cannot read `## Unattended close class`" in r.stdout, r


@pytest.mark.parametrize("value, why", [
    ("../outside.py", "repository-relative .py path"),
    ("/abs/lookup.py", "repository-relative .py path"),
    ("scripts/lookup.sh", "repository-relative .py path"),
    ("scripts/lookup.py --root /", "plain"),
    ("scripts/missing.py", "not a regular file"),
])
def test_an_unusable_declaration_stops(tmp_path, value, why):
    root = repo(tmp_path, MAP.replace("scripts/lookup.py review", value))
    r = wrap(root, "check")
    assert r.returncode == 2 and why in r.stdout, r


def test_a_symlinked_program_is_refused(tmp_path):
    root = repo(tmp_path, MAP.replace("scripts/lookup.py", "scripts/link.py"))
    (root / "scripts" / "link.py").symlink_to("lookup.py")
    r = wrap(root, "check")
    assert r.returncode == 2 and "symlink" in r.stdout, r


def test_check_runs_only_from_the_top_level(tmp_path):
    root = repo(tmp_path, MAP)
    r = wrap(root / "scripts", "check")
    assert r.returncode == 2 and "top level" in r.stdout, r


# ── run ─────────────────────────────────────────────────────────────────────────────────────────

def _copy(root, target):
    return root / "sysop" / "runtime" / \
        f"2b-conventions-map-{hashlib.sha256(target.encode()).hexdigest()[:12]}.md"


def test_run_passes_words_target_and_branch_and_checks_the_copy(tmp_path):
    root = repo(tmp_path, MAP)
    r = wrap(root, "run", "feat/x", "main")
    assert r.returncode == 0, r
    copy = _copy(root, "feat/x")
    body = sections_of(copy.read_text(encoding="utf-8"), copy.name)
    assert "for feat/x on main with ['review']" in body
    # The program's own text is what `COPY:` counts; the end line comes after its size check.
    assert r.stdout.splitlines()[-1] == f"COPY: {copy} ({len(body)} characters)"
    assert "MATCHED: 1 section(s)" in r.stdout


def test_run_removes_the_target_s_earlier_copy_first(tmp_path):
    root = repo(tmp_path, MAP, program="import sys\nsys.exit(0)\n")
    stale = _copy(root, "feat/x")
    stale.parent.mkdir(parents=True)
    stale.write_text("an earlier close's copy\n", encoding="utf-8")
    r = wrap(root, "run", "feat/x", "main")
    assert r.returncode == 2 and not stale.exists(), r


@pytest.mark.parametrize("program, why", [
    ("import sys\nprint('COULD NOT MEASURE: x', file=sys.stderr)\nsys.exit(2)\n", "exited 2"),
    ("print('nothing')\n", "printed 0 `COPY:"),
    (GOOD.replace("({len(body)} characters)", "({len(body) + 1} characters)"), "holds"),
    (GOOD.replace('body = f"', 'body = "" or f"').replace('open(p, "w", encoding="utf-8").write(body)',
                                                          'open(p, "w").write(" \\n")'), "is empty"),
    (GOOD.replace('f"2b-conventions-map-{d}.md"', '"elsewhere.md"'), "the copy this target's receipt reads"),
    # Two COPY lines: the contract is one, even when both name the right file.
    (GOOD + 'print(f"COPY: {os.path.abspath(p)} ({len(body)} characters)")\n', "printed 2"),
    # The right copy written, another file named: the receipt would read a copy no one printed.
    (GOOD.replace('print(f"COPY: {os.path.abspath(p)} ({len(body)} characters)")',
                  'q = p + ".other"\nopen(q, "w", encoding="utf-8").write(body)\n'
                  'print(f"COPY: {os.path.abspath(q)} ({len(body)} characters)")'),
     "the copy this target's receipt reads"),
])
def test_a_broken_program_stops_the_close(tmp_path, program, why):
    root = repo(tmp_path, MAP, program=program)
    r = wrap(root, "run", "feat/x", "main")
    assert r.returncode == 2 and r.stdout.startswith("STOP:") and why in r.stdout, r


def test_the_program_cannot_import_a_project_module(tmp_path):
    prog = "import helper\n" + GOOD
    root = repo(tmp_path, MAP, program=prog)
    (root / "scripts" / "helper.py").write_text("X = 1\n", encoding="utf-8")
    r = wrap(root, "run", "feat/x", "main")
    assert r.returncode == 2 and "ModuleNotFoundError" in r.stdout, r


@pytest.mark.parametrize("target", ["-x", "a b", "feat/../x", ""])
def test_run_refuses_a_target_that_is_not_a_plain_branch(tmp_path, target):
    root = repo(tmp_path, MAP)
    r = wrap(root, "run", target, "main")
    assert r.returncode == 2 and "plain branch name" in r.stdout, r


def test_run_without_a_declaration_stops(tmp_path):
    root = repo(tmp_path, "## Conventions\n\n- a\n", program=None)
    r = wrap(root, "run", "feat/x", "main")
    assert r.returncode == 2 and "run `check` first" in r.stdout, r


# ── the receipt ─────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tail", ["", "\n\n\n", "\r"])
def test_a_program_copy_keeps_its_text_whole_before_the_end_line(tmp_path, tail):
    """A declared program's text is the copy's text exactly, whether it lacks a final newline or
    ends in blank lines or a lone `\\r` (which is not a newline): the end line is added after it,
    never in place of any of it."""
    prog = GOOD.replace('\\n- a rule\\n"', '\\n- a rule' + tail.encode("unicode_escape").decode() + '"')
    assert prog != GOOD or tail == "\n"
    root = repo(tmp_path, MAP, program=prog)
    r = wrap(root, "run", "feat/x", "main")
    assert r.returncode == 0, r
    # Bytes, as `review_pins.py` reads a copy: text mode would turn a lone `\r` into a newline.
    copy = _copy(root, "feat/x")
    body = sections_of(copy.read_bytes().decode("utf-8"), copy.name)
    assert body.endswith("\n- a rule" + tail), repr(body[-40:])
    assert r.stdout.splitlines()[-1].endswith(f"({len(body)} characters)")


def test_two_targets_copies_of_the_same_text_end_differently(tmp_path):
    """`4a-fix`'s re-check hands one agent the map copy of each target its commit fixes, and two
    targets whose cuts kept the same sections hold the same text. The end line digests the copy's
    file name too, so the two `READ:` lines differ and each copy's check finds its own."""
    same = GOOD.replace('body = f"# map for {target} on {default} with {words}\\n- a rule\\n"',
                        'body = "# map\\n- a rule\\n"')
    assert same != GOOD
    root = repo(tmp_path, MAP, program=same)
    copies = []
    for target in ("feat/x", "feat/y"):
        assert wrap(root, "run", target, "main").returncode == 0
        copies.append(_copy(root, target))
    texts = [c.read_text(encoding="utf-8") for c in copies]
    assert [sections_of(x, c.name) for x, c in zip(texts, copies)] == ["# map\n- a rule\n"] * 2
    assert texts[0] != texts[1]
    both = receipt_for(texts[0]) + receipt_for(texts[1])
    for c in copies:
        r = _receipt(root, c, both)
        assert r.returncode == 0 and "RECEIPT OK" in r.stdout, (c, r)


def _receipt(root, path, body):
    return subprocess.run([sys.executable, str(PINS), "receipt", str(path)], cwd=root, input=body,
                          capture_output=True, text=True, env=ENV)


def test_a_map_copy_takes_the_read_line_that_matches_it(tmp_path):
    """Wade's ruling (2026-12-07): a plain `READ:` line per file; each copy's check takes the one
    line among the reviewer's that matches it."""
    root = repo(tmp_path, MAP)
    assert wrap(root, "run", "feat/x", "main").returncode == 0
    copy = _copy(root, "feat/x")
    conv = root / "sysop" / "runtime" / "2b-conventions.md"
    text = copy.read_text(encoding="utf-8")
    n = len(text.splitlines())
    assert n >= 4, text
    # The conventions copy has as many lines as the map copy, so only the two end lines tell its
    # READ: line from the map copy's: each end line carries its own copy's digest.
    body = "## Conventions\n" + "- cite\n" * (n - 3)
    conv.write_text(f"{body}\nEND OF COPY {digest(body, conv.name)}\n", encoding="utf-8")
    assert len(conv.read_text(encoding="utf-8").splitlines()) == n
    mine, theirs = receipt_for(text), receipt_for(conv.read_text(encoding="utf-8"))
    for path in (copy, conv):
        r = _receipt(root, path, theirs + mine)
        assert r.returncode == 0 and "RECEIPT OK" in r.stdout, (path, r)
    none = _receipt(root, copy, theirs + "READ: 9 lines, last: other\n")
    assert none.returncode == 1 and "none of its 2 READ: lines matches it" in none.stdout, none
    twice = _receipt(root, copy, mine * 2)
    assert twice.returncode == 1 and "2 READ: lines match it" in twice.stdout, twice
    labelled = _receipt(root, copy, "MAP " + mine)
    assert labelled.returncode == 1 and "no READ: line" in labelled.stdout, labelled


def test_another_name_in_runtime_takes_no_receipt(tmp_path):
    root = repo(tmp_path, MAP)
    other = root / "sysop" / "runtime" / "2b-conventions-map-xyz.md"
    other.parent.mkdir(parents=True)
    other.write_text("x\n", encoding="utf-8")
    r = _receipt(root, other, "READ: 1 lines, last: x\n")
    assert r.returncode == 2 and "is not a copy Step 2b wrote" in r.stdout, r


# ── the verdict key and the resume carry ────────────────────────────────────────────────────────

def _key(root):
    code = ("import sys; sys.path.insert(0, %r); import gate_verdict; "
            "print(gate_verdict.map_program())" % str(SCRIPTS))
    return subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True,
                          env=ENV)


def test_the_verdict_key_covers_the_program_and_is_unchanged_without_one(tmp_path):
    root = repo(tmp_path, MAP)
    first = _key(root)
    assert first.returncode == 0 and first.stdout.startswith(":map:"), first
    (root / "scripts" / "lookup.py").write_text(GOOD + "# changed\n", encoding="utf-8")
    assert _key(root).stdout != first.stdout
    (tmp_path / "p").mkdir()
    plain = repo(tmp_path / "p", "## Conventions\n\n- a\n", program=None)
    assert _key(plain).stdout.strip() == ""


def test_the_resume_carries_map_copies_with_the_conventions_copy(tmp_path):
    (tmp_path / "2b-conventions.md").write_text("x", encoding="utf-8")
    (tmp_path / "2b-conventions-map-0123456789ab.md").write_text("m", encoding="utf-8")
    (tmp_path / "2b-conventions-map-nothex.md").write_text("n", encoding="utf-8")
    assert close_run.step_2b_names(tmp_path) == [
        "2b-conventions.md", "2b-security.md", "2b-conventions-map-0123456789ab.md"]


# ── the round's fixes (lens B: M1, M2, L1, L2, L4; NIT) ──────────────────────────────────────────

def test_run_refuses_a_branch_s_or_an_uncommitted_program(tmp_path):
    root = repo(tmp_path, MAP)
    prog = root / "scripts" / "lookup.py"
    prog.write_text(GOOD.replace("- a rule", "- DIRTY rules"), encoding="utf-8")
    r = wrap(root, "run", "feat/x", "main")
    assert r.returncode == 2 and "differs from main's committed copy" in r.stdout, r
    git(root, "checkout", "-q", "-b", "feat/x")
    git(root, "commit", "-qam", "the branch chooses its own rules")
    r = wrap(root, "run", "feat/x", "main")
    assert r.returncode == 2 and "differs from main's committed copy" in r.stdout, r
    assert not _copy(root, "feat/x").exists()


def test_run_refuses_a_linked_worktree(tmp_path):
    root = repo(tmp_path, MAP)
    wt = tmp_path / "wt"
    git(root, "worktree", "add", "-q", "--detach", str(wt))
    r = wrap(wt, "run", "feat/x", "main")
    assert r.returncode == 2 and "linked worktree" in r.stdout, r


def test_path_finds_an_earlier_cut_by_target(tmp_path):
    root = repo(tmp_path, MAP)
    absent = wrap(root, "path", "feat/x")
    assert absent.returncode == 3 and absent.stdout.startswith("ABSENT: "), absent
    assert wrap(root, "run", "feat/x", "main").returncode == 0
    found = wrap(root, "path", "feat/x")
    assert (found.returncode, found.stdout.strip()) == (0, f"COPY: {_copy(root, 'feat/x')}"), found


def test_a_program_in_a_dot_led_directory_may_run(tmp_path):
    root = repo(tmp_path, MAP.replace("scripts/lookup.py", ".claude/tools/cut.py"),
                path=".claude/tools/cut.py")
    assert wrap(root, "check").returncode == 3


@pytest.mark.parametrize("value", ["./lookup.py", "scripts/./lookup.py"])
def test_a_dot_segment_is_refused(tmp_path, value):
    root = repo(tmp_path, MAP.replace("scripts/lookup.py", value))
    assert wrap(root, "check").returncode == 2


@pytest.mark.parametrize("target", ["feat+x", "user@feat"])
def test_run_takes_a_branch_name_git_allows(tmp_path, target):
    root = repo(tmp_path, MAP)
    assert wrap(root, "run", target, "main").returncode == 0


def test_the_measurement_prints_each_note_once(tmp_path):
    (tmp_path / "CLAUDE.md").write_text("## A\n\ntext\n---\n\n```\nunclosed\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(SIZE)], cwd=tmp_path, capture_output=True, text=True)
    notes = [ln for ln in r.stderr.splitlines() if ln.startswith("NOTE:")]
    assert notes and len(notes) == len(set(notes)), r.stderr


def test_a_changed_program_reruns_step_2b_on_resume(tmp_path):
    root = repo(tmp_path, MAP)
    before = close_run.map_program_sha(root)
    assert list(before) == ["scripts/lookup.py"]
    (root / "scripts" / "lookup.py").write_text(GOOD + "# changed\n", encoding="utf-8")
    assert close_run.map_program_sha(root) != before
    (tmp_path / "q").mkdir()
    assert close_run.map_program_sha(repo(tmp_path / "q", "## A\n\nx\n", program=None)) == {}


# ── the round's fixes (lens A: M2, L3, L4, L5; test gaps) ───────────────────────────────────────

def test_a_program_named_under_another_spelling_than_git_tracks_is_refused(tmp_path):
    root = repo(tmp_path, MAP.replace("scripts/lookup.py", "Scripts/lookup.py")
                + CLASS.format(excl="CLAUDE.md"))
    r = wrap(root, "check")
    # A case-insensitive filesystem finds the file and the tracked-spelling check refuses it; a
    # case-sensitive one finds no file. Either way the class is never asked about `Scripts/`.
    assert r.returncode == 2 and ("not tracked under that spelling" in r.stdout
                                  or "not a regular file" in r.stdout), r


def test_an_untracked_program_is_refused(tmp_path):
    root = repo(tmp_path, MAP.replace("scripts/lookup.py", "scripts/new.py"))
    (root / "scripts" / "new.py").write_text(GOOD, encoding="utf-8")
    r = wrap(root, "check")
    assert r.returncode == 2 and "not tracked under that spelling" in r.stdout, r


@pytest.mark.parametrize("heading", ["## Convention sections:", "## Convention section",
                                     "##Convention sections", " ## Convention sections"])
def test_a_near_miss_heading_stops_rather_than_meaning_no_map(tmp_path, heading):
    root = repo(tmp_path, MAP.replace("## Convention sections", heading))
    r = wrap(root, "check")
    assert r.returncode == 2 and "looks like `## Convention sections`" in r.stdout, r


@pytest.mark.parametrize("target, ok", [("feat/c++", True), ("feat/ü", True),
                                         ("unpushed-main", True), ("@{-1}", False)])
def test_run_reads_branch_names_as_git_does(tmp_path, target, ok):
    root = repo(tmp_path, MAP)
    assert (wrap(root, "run", target, "main").returncode == 0) is ok


def test_the_program_runs_without_the_caller_s_git_dir(tmp_path):
    prog = GOOD.replace('body = f"# map', 'body = f"# git_dir={os.environ.get(\'GIT_DIR\')} map')
    root = repo(tmp_path, MAP, program=prog)
    env = {**ENV, "GIT_DIR": str(tmp_path / "elsewhere")}
    r = subprocess.run([sys.executable, str(WRAPPER), "run", "feat/x", "main"], cwd=root,
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0, r
    assert "git_dir=None" in _copy(root, "feat/x").read_text(encoding="utf-8")


def test_a_same_named_copy_elsewhere_is_not_the_copy(tmp_path):
    prog = GOOD.replace('print(f"COPY: {os.path.abspath(p)} ({len(body)} characters)")',
                        'q = os.path.join("sysop", "runtime", "sub", os.path.basename(p))\n'
                        'os.makedirs(os.path.dirname(q), exist_ok=True)\n'
                        'open(q, "w", encoding="utf-8").write(body)\n'
                        'print(f"COPY: {os.path.abspath(q)} ({len(body)} characters)")')
    root = repo(tmp_path, MAP, program=prog)
    r = wrap(root, "run", "feat/x", "main")
    assert r.returncode == 2 and "the copy this target's receipt reads" in r.stdout, r


def test_the_measurement_and_the_lookup_need_no_pyyaml():
    code = ("import sys; sys.path.insert(0, %r); import convention_size, gate_verdict, "
            "convention_map; print(sorted(m for m in ('yaml', 'close_run', 'pending_doc_hold') "
            "if m in sys.modules))" % str(SCRIPTS))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.stdout.strip() == "[]", (r.stdout, r.stderr)


# ── round 2's fixes (lens C) ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("setting", [("config", "core.autocrlf", "true"), ("attr", "*.py text eol=crlf"),
                                     ("attr", "*.py ident")])
def test_a_checkout_conversion_is_not_a_difference(tmp_path, setting):
    root = repo(tmp_path, MAP, program="# $Id$\n" + GOOD)
    if setting[0] == "config":
        git(root, "config", setting[1], setting[2])
    else:
        (root / ".gitattributes").write_text(setting[1] + "\n", encoding="utf-8")
        git(root, "add", ".gitattributes")
        git(root, "commit", "-qm", "attributes")
    (root / "scripts" / "lookup.py").unlink()
    git(root, "checkout", "--", "scripts/lookup.py")
    assert git(root, "status", "--porcelain").stdout == ""
    r = wrap(root, "run", "feat/x", "main")
    assert r.returncode == 0, r


def test_a_subsection_named_like_the_block_runs_with_a_note(tmp_path):
    text = "## Rules\n\n- a rule\n\n### Convention sections\n\nhow we name sections\n"
    root = repo(tmp_path, text, program=None)
    assert wrap(root, "check").returncode == 0
    notes: list = []
    assert convention_size.derive(text, notes)[0] == ["Rules"]
    assert any("is not read as `## Convention sections`" in n for n in notes), notes


@pytest.mark.parametrize("heading", ["## **Convention sections**", "## Convention-sections",
                                     "## Conventions sections"])
def test_more_h2_slips_stop(tmp_path, heading):
    root = repo(tmp_path, MAP.replace("## Convention sections", heading))
    assert wrap(root, "check").returncode == 2


def test_no_class_means_no_close_run_import(tmp_path):
    root = repo(tmp_path, MAP)
    code = ("import sys, runpy; sys.argv = ['convention_map.py', 'check']; sys.path.insert(0, %r)\n"
            "try:\n    runpy.run_path(%r, run_name='__main__')\nexcept SystemExit:\n    pass\n"
            "print('close_run' in sys.modules)" % (str(SCRIPTS), str(WRAPPER)))
    r = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, env=ENV)
    assert r.stdout.strip().splitlines()[-1] == "False", r


def test_a_previous_branch_shorthand_is_refused_even_where_git_expands_it(tmp_path):
    root = repo(tmp_path, MAP)
    git(root, "checkout", "-q", "-b", "other")
    git(root, "checkout", "-q", "main")
    assert subprocess.run(["git", "check-ref-format", "--branch", "@{-1}"], cwd=root,
                          capture_output=True, text=True).stdout.strip() == "other"
    for target in ("@{-1}", "@"):
        assert wrap(root, "run", target, "main").returncode == 2, target


def test_a_changed_program_is_a_rerun_line_on_resume(tmp_path):
    root = repo(tmp_path, MAP)
    manifest = {"default_branch": "main", "branches": {}, "run": close_run.run_inputs(root, "main")}
    assert not [ln for ln in close_run.compare(root, manifest) if "map program" in ln]
    (root / "scripts" / "lookup.py").write_text(GOOD + "# changed\n", encoding="utf-8")
    assert "RERUN 2b: the declared convention-map program changed" in close_run.compare(root, manifest)


def test_path_reads_an_empty_copy_as_absent(tmp_path):
    root = repo(tmp_path, MAP)
    copy = _copy(root, "feat/x")
    copy.parent.mkdir(parents=True)
    copy.write_text("", encoding="utf-8")
    assert wrap(root, "path", "feat/x").returncode == 3


def test_a_malformed_block_is_a_stop_line_not_a_traceback(tmp_path):
    root = repo(tmp_path, MAP + "foo: 1\n")
    r = wrap(root, "check")
    assert r.returncode == 2 and r.stdout.startswith("STOP:") and "Traceback" not in r.stderr, r


# ── the skill text ──────────────────────────────────────────────────────────────────────────────

def test_the_arm_is_marked_begun_and_known_to_close_arms():
    import close_arms
    sys.path.insert(0, str(REPO / "tests"))
    from skill_runner_text import text_of
    core = text_of(SKILL / "SKILL.md")  # the marker itself is test_close_arms' arm census
    assert " 2b-map " in next(ln for ln in core.splitlines() if "close_arms.py begin" in ln)
    assert "convention_map.py check" in core
    assert "2b-map" in close_arms.ARMS and "2b-map" in close_arms.EXIT_ARMS
    arm = (SKILL / "steps" / "2b-map.md").read_text(encoding="utf-8")
    assert "convention_map.py run" in arm and "READ: <N> lines, last:" in arm and "review_pins.py receipt" in arm


# ── Phase 530 (`Q-736`'s map-only leg): the built-in cut when no program is declared ─────────────
# Wade's rulings (2026-12-10): every `TOTAL`, by Sysop's own per-target cut. A consumer with a
# convention map and no `map:` line gets `security_map_filter.cut`'s strict glob cut of it, written
# where a program's copy goes, so the receipt, `path` and the resume carry need nothing new.

OVERLAY = ("# Project map\n\n## `src/*.py` — Source\n\n- src rule\n\n"
           "## `docs/**` — Docs\n\n- docs rule\n")
SHIPPED = ("# Pack map\n\npack preamble\n\n## `<api module>/*.py` — API\n\n- api rule\n\n"
           "## `lib/*.py` — Lib\n\n- lib rule\n")


def _mapped(tmp_path, overlay=OVERLAY, shipped=SHIPPED, claude="# P\n\n## Conventions\n\n- c\n",
            change="src/a.py", program=None):
    """A repository on `main` with the maps, and a branch `feat` that adds `change`."""
    root = repo(tmp_path, claude, program=program)
    if overlay is not None:
        (root / ".claude").mkdir(exist_ok=True)
        (root / ".claude/convention_map.project.md").write_text(overlay, encoding="utf-8")
    if shipped is not None:
        (root / ".claude").mkdir(exist_ok=True)
        (root / ".claude/convention_map.md").write_text(shipped, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "maps", "--allow-empty")
    git(root, "checkout", "-qb", "feat")
    (root / change).parent.mkdir(parents=True, exist_ok=True)
    (root / change).write_text("x = 1\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "change")
    git(root, "checkout", "-q", "main")
    return root


@pytest.mark.parametrize("overlay,shipped,listed", [
    (OVERLAY, SHIPPED, ".claude/convention_map.project.md, .claude/convention_map.md"),
    (OVERLAY, None, ".claude/convention_map.project.md"),
    (None, SHIPPED, ".claude/convention_map.md"),
])
def test_check_with_a_map_and_no_program_is_the_built_in_arm(tmp_path, overlay, shipped, listed):
    r = wrap(_mapped(tmp_path, overlay, shipped), "check")
    assert (r.returncode, r.stdout.strip()) == (3, f"MAP: built-in ({listed})"), r


def test_check_with_neither_a_program_nor_a_map_is_no_arm(tmp_path):
    r = wrap(_mapped(tmp_path, None, None), "check")
    assert (r.returncode, r.stdout.strip()) == (0, "MAP: none"), r


def test_the_built_in_cut_keeps_what_the_diff_may_reach(tmp_path):
    root = _mapped(tmp_path)
    r = wrap(root, "run", "feat", "main")
    assert r.returncode == 0, r
    copy = _copy(root, "feat")
    body = sections_of(copy.read_text(encoding="utf-8"), copy.name)
    assert "- src rule" in body                      # matched
    assert "- api rule" in body                      # a placeholder glob cannot rule a path out
    assert "pack preamble" in body                   # the text above a map's first section
    assert "- docs rule" not in body and "- lib rule" not in body  # concrete and unmatched
    assert body.index("- src rule") < body.index("- api rule")    # the overlay first
    lines = r.stdout.splitlines()
    assert "MATCHED: ## `src/*.py` — Source" in lines
    assert "OMITTED: ## `docs/**` — Docs" in lines and "OMITTED: ## `lib/*.py` — Lib" in lines
    assert lines[-1] == f"COPY: {copy} ({len(body)} characters)"


def test_the_built_in_copy_takes_the_receipt_and_path_finds_it(tmp_path):
    root = _mapped(tmp_path)
    assert wrap(root, "run", "feat", "main").returncode == 0
    copy = _copy(root, "feat")
    text = copy.read_text(encoding="utf-8")
    last = [ln for ln in text.splitlines() if ln.strip()][-1]
    ok = _receipt(root, copy, f"READ: {len(text.splitlines())} lines, last: {last}\n")
    assert ok.returncode == 0 and "RECEIPT OK" in ok.stdout, ok
    p = wrap(root, "path", "feat")
    assert (p.returncode, p.stdout.strip()) == (0, f"COPY: {copy}"), p


NOTHING = "No `##` section of the convention map reaches this target's diff.\n"


@pytest.mark.parametrize("preamble", ["", "# Project map\n\n> a note above the first section\n\n"])
def test_a_cut_that_keeps_no_section_says_so(tmp_path, preamble):
    """Lens B (Phase 530's round): every installed map opens with a `#` title and a preamble the
    cut always keeps, so a test on the kept text alone never fired on a real map."""
    root = _mapped(tmp_path, overlay=preamble + "## `docs/**` — Docs\n\n- docs rule\n", shipped=None)
    r = wrap(root, "run", "feat", "main")
    assert r.returncode == 0, r
    copy = _copy(root, "feat")
    body = sections_of(copy.read_text(encoding="utf-8"), copy.name)
    assert "- docs rule" not in body
    assert body.endswith(NOTHING), body


def test_a_cut_that_keeps_a_section_does_not_say_none_reaches(tmp_path):
    root = _mapped(tmp_path)
    assert wrap(root, "run", "feat", "main").returncode == 0
    assert NOTHING not in _copy(root, "feat").read_text(encoding="utf-8")


def test_a_map_read_whole_counts_its_sections_as_kept(tmp_path):
    root = _mapped(tmp_path, overlay="```\nnever closed\n\n## `docs/**` — Docs\n\n- docs rule\n",
                   shipped=None)
    r = wrap(root, "run", "feat", "main")
    assert r.returncode == 0 and "WHOLE: .claude/convention_map.project.md" in r.stdout, r
    body = _copy(root, "feat").read_text(encoding="utf-8")
    assert "- docs rule" in body and NOTHING not in body


def test_an_overlay_appended_to_the_shipped_map_is_cut_once(tmp_path):
    root = _mapped(tmp_path, shipped=SHIPPED + "\n" + OVERLAY)
    assert wrap(root, "run", "feat", "main").returncode == 0
    assert _copy(root, "feat").read_text(encoding="utf-8").count("- src rule") == 1


def test_a_built_in_cut_that_cannot_run_stops_and_leaves_no_copy(tmp_path):
    root = _mapped(tmp_path)
    assert wrap(root, "run", "feat", "main").returncode == 0
    r = wrap(root, "run", "feat", "no-such-branch")
    assert r.returncode == 2 and r.stdout.startswith("STOP:"), r
    assert not _copy(root, "feat").exists()


def test_a_declared_program_wins_over_the_built_in_cut(tmp_path):
    root = _mapped(tmp_path, claude=MAP, program=GOOD)
    c = wrap(root, "check")
    assert (c.returncode, c.stdout.strip()) == (3, "MAP: scripts/lookup.py review"), c
    r = wrap(root, "run", "feat", "main")
    assert r.returncode == 0, r
    assert "for feat on main with ['review']" in _copy(root, "feat").read_text(encoding="utf-8")


def test_the_verdict_key_covers_the_built_in_cut_s_code_when_a_map_exists(tmp_path):
    import gate_verdict
    key = _key(_mapped(tmp_path)).stdout.strip()
    code = ",".join(hashlib.sha256(p.read_bytes()).hexdigest() for p in gate_verdict.BUILTIN_CUT)
    assert key == f":map:built-in:{code}", key
    assert [p.name for p in gate_verdict.BUILTIN_CUT] == [
        "convention_map.py", "security_map_filter.py", "security_partition.py"]
    (tmp_path / "n").mkdir()
    assert _key(_mapped(tmp_path / "n", None, None)).stdout.strip() == ""


def test_the_step_text_names_the_built_in_arm_check_prints():
    arm = (SKILL / "steps" / "2b-map.md").read_text(encoding="utf-8")
    zero = (SKILL / "steps" / "2b-no-conventions.md").read_text(encoding="utf-8")
    assert "`MAP: built-in (<the maps>)`" in arm
    assert "placeholder in angle brackets" in arm
    # The shipped doctrine (`/security-audit`, `/codebase-review`): an unresolved placeholder
    # section binds nothing. Lens B (Phase 530's round): "apply it when it plainly describes the
    # file" revived a pack rule a consumer's overlay had restated without.
    flat = " ".join(arm.split())
    assert "binds nothing until the project replaces the placeholder: route no file to it, " \
           "and block on none of its rules." in flat
    assert "plainly describes" not in arm
    assert "`MAP: none`" in zero and "no convention map" in zero


# ── Phase 530's round (lens A) ───────────────────────────────────────────────────────────────────

FILTER = SCRIPTS / "security_map_filter.py"


def test_a_glob_field_holding_prose_cannot_be_ruled_out(tmp_path):
    """Lens A's MEDIUM: BeanRider's `## \\`ledger.beancount\\` and any code that opens it — …` was
    read as the one glob `ledger.beancount`, so the cut dropped it from a change to a module that
    opens the ledger."""
    sys.path.insert(0, str(SCRIPTS))
    import security_map_filter
    assert security_map_filter.strict("`ledger.beancount` and any code that opens it — Ledger") == []
    assert security_map_filter.strict("`a/*.py`, `b/**` — Two") == ["a/*.py", "b/**"]
    overlay = ("## `ledger.beancount` and any code that opens it — Ledger\n\n- append only\n\n"
               "## `docs/**` — Docs\n\n- docs rule\n")
    root = _mapped(tmp_path, overlay=overlay, shipped=None)
    r = wrap(root, "run", "feat", "main")
    assert r.returncode == 0, r
    body = _copy(root, "feat").read_text(encoding="utf-8")
    assert "- append only" in body and "- docs rule" not in body


def test_a_kept_placeholder_section_is_not_called_nothing(tmp_path):
    """A mutant keyed the sentence on no `MATCHED:` line, which a kept placeholder section is not."""
    root = _mapped(tmp_path, overlay=None, shipped="## `<api module>/*.py` — API\n\n- api rule\n",
                   change="other/x.py")
    r = wrap(root, "run", "feat", "main")
    assert r.returncode == 0, r
    body = _copy(root, "feat").read_text(encoding="utf-8")
    assert "- api rule" in body and NOTHING not in body
    assert "PLACEHOLDER: ## `<api module>/*.py` — API" in r.stdout.splitlines()


def test_a_glob_git_cannot_expand_is_unmatchable_and_kept(tmp_path):
    glob = "`x/" + "{a,b}" * 12 + "`"
    root = _mapped(tmp_path, overlay=f"## {glob} — Wide\n\n- wide rule\n", shipped=None,
                   change="other/x.py")
    r = wrap(root, "run", "feat", "main")
    assert r.returncode == 0, r
    assert any(ln.startswith("UNMATCHABLE: ") for ln in r.stdout.splitlines()), r.stdout
    assert "- wide rule" in _copy(root, "feat").read_text(encoding="utf-8")


def test_a_map_path_that_is_a_directory_is_no_map(tmp_path):
    root = _mapped(tmp_path, None, None)
    (root / ".claude" / "convention_map.md").mkdir(parents=True)
    (root / ".claude" / "convention_map.md" / "x").write_text("x", encoding="utf-8")
    r = wrap(root, "check")
    assert (r.returncode, r.stdout.strip()) == (0, "MAP: none"), r
    assert _key(root).stdout.strip() == ""


@pytest.mark.parametrize("overlay,shipped", [(OVERLAY, None), (None, SHIPPED)])
def test_the_key_takes_the_built_in_cut_with_either_map_alone(tmp_path, overlay, shipped):
    assert _key(_mapped(tmp_path, overlay, shipped)).stdout.startswith(":map:built-in:")


def test_whole_lines_print_before_a_later_map_stops_the_cut(tmp_path):
    """Lens A's NIT: the extraction printed `WHOLE:` only after the cut returned, so a later map's
    refusal lost it, where the pre-extraction loop had printed it first."""
    root = _mapped(tmp_path, overlay="```\nnever closed\n", shipped=None)
    (root / ".claude" / "convention_map.md").write_bytes(b"## `x` \xff\xfe bad\n")
    r = wrap(root, "run", "feat", "main")
    assert r.returncode == 2 and "WHOLE: .claude/convention_map.project.md" in r.stdout, r
    (root / ".claude" / "security_map.project.md").write_text("```\nnever closed\n", encoding="utf-8")
    (root / ".claude" / "security_map.md").write_bytes(b"## `x` \xff\xfe bad\n")
    s = subprocess.run([sys.executable, str(FILTER), "feat", "main"], cwd=root, capture_output=True,
                       text=True, env=ENV)
    assert s.returncode == 2 and "WHOLE: .claude/security_map.project.md" in s.stdout, s
