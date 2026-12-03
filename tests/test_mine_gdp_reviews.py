"""`docs/analysis/mine_gdp_reviews.py` counts findings and conventions as the source writes them.

The source project kept its conventions as bullets under CLAUDE.md
§ Prevention Conventions until 2026-10-31, then moved them into its convention
map overlay's § Rule catalog, leaving a prose sentence that names the old
heading. The miner used to split on that heading as a substring, so after the
move it landed on the prose sentence and counted the 7 bullets that followed
it as the conventions. These tests build that history in a scratch repository
shaped like the real files (category subheads, catalog entries with bold text
in their bodies and nested sub-bullets, local rules in the overlay before the
move, a rule name that appears in plain prose before it is promoted), and pin:

- a prose mention of a heading is not the section; nor is a fenced one, and
  a section ends at the next level-1 or level-2 heading outside a fence;
- after the move, the count keeps its old meaning: the catalog entries that
  were Prevention Conventions bullets just before the move, plus entries added
  after it, and not the former Testing Patterns entries; the whole catalog is
  reported beside it;
- every refusal fires as a message, never a traceback;
- first appearances are the earliest bold mention in either file's history;
- every filed task row counts whatever its status, and rows above a file's
  first round heading belong to no round;
- `covered_class_analysis.py`, which needs the old layout's category
  subheads, raises on the new layout and still reads the old one.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ANALYSIS = Path(__file__).resolve().parent.parent / "docs" / "analysis"
OVERLAY = ".claude/convention_map.project.md"
DISCOVERY_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")

PREVENTION = ["Fetch calls", "`'use client'` directive", "Logger f-strings"]
TESTING_ENTRIES = ["Frontend tests", "Local DB probe (not a merge gate)."]
ADDED_AFTER_MOVE = "Build lanes never run smoke steps"
NESTED = "Never assert live data values."

# Before the move: the shape of the real CLAUDE.md — an intro and blockquote, then
# `### <category>` subheads over `- **Name**: text` bullets; Testing Patterns holds
# bold paragraphs and one bullet.
CLAUDE_BEFORE = f"""# CLAUDE.md

## Prevention Conventions

Rules derived from recurring code review findings.

> **File-specific lookup:** See `.claude/convention_map.md`.

### Frontend
- **{PREVENTION[0]}**: use the abortable fetch hook.
- **{PREVENTION[1]}**: client components carry the directive.

### Backend
- **{PREVENTION[2]}**: pass arguments to the logger, never an f-string.

## Testing Patterns

**Frontend**: vitest beside the component.

**{TESTING_ENTRIES[1]}** Run it locally.

- **{NESTED}** Assert shapes, not live values.

## Task Workflow

- **Not a convention**: a bullet in a later section.
"""

# After the move: the sections are gone and a prose sentence names the old heading,
# followed by bullets of its own — the real file's shape that the substring split
# counted as 7 conventions. The added rule's name appears here in plain prose, before
# it is ever written in bold.
CLAUDE_AFTER = f"""# CLAUDE.md

## Finding the conventions for a file

The rules that were `## Prevention Conventions` and `## Testing Patterns` here live in the convention map.
Planned there: {ADDED_AFTER_MOVE}.

- **Where the rules are.** Edit the overlay.
- **How to find a path's rules.** Match its globs.

## Task Workflow

- **Not a convention**: a bullet in a later section.
"""

# Before the move the overlay holds local, path-scoped rules in bold, one of which is
# later promoted into CLAUDE.md: its overlay mention is the earlier appearance.
OVERLAY_BEFORE = f"""# Convention map — project overlay

## `src/**`

- **Local only rule**: applies to this path.
- **{PREVENTION[2]}**: a local rule here before it was promoted.
"""

LATER_PROSE = "\nEvery rule's full text is under `## Rule catalog` below.\n"


def _catalog(names: list[str], intro: str = "") -> str:
    bullets = []
    for n in names:
        bullets.append(f"- **{n}**: full text, with **bold** words inside it.")
        if n == PREVENTION[0]:
            bullets.append(f"  - **{NESTED}** A nested sub-bullet is detail, not an entry.")
        if n == TESTING_ENTRIES[1]:
            # The real catalog's one fence: indented two spaces under an entry, closer included.
            bullets.append("  ```bash\n  ## run it locally, not a heading\n  ```")
    body = "\n".join(bullets)
    return f"""# Convention map — project overlay

## `src/**`

- **{PREVENTION[0]}**
{intro}
## Rule catalog

The full text of every rule a section names by reference.

{body}

## Coverage ledger

- **Not a rule**: a bullet in a later section.
"""


AT_MOVE = PREVENTION + TESTING_ENTRIES
LATER = AT_MOVE + [ADDED_AFTER_MOVE]


def _git(repo: Path, *args: str, date: str | None = None) -> str:
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(repo.parent),
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{date}T12:00:00Z"
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *args],
        check=True, capture_output=True, text=True, env=env,
    ).stdout


def _commit(repo: Path, files: dict[str, str], date: str) -> None:
    for rel, text in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", f"commit {date}", date=date)


def _repo(tmp_path: Path, name: str) -> Path:
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, "init", "-q")
    return repo


def _load(filename: str, repo: Path, out: Path, monkeypatch):
    # Named with the extension: the mirror's token census accepts the file name, not the bare stem.
    for var in DISCOVERY_VARS:
        monkeypatch.delenv(var, raising=False)
    spec = importlib.util.spec_from_file_location("analysis_script_under_test", ANALYSIS / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "GDP", repo)
    monkeypatch.setattr(mod, "OUT", out)
    return mod


@pytest.fixture
def history(tmp_path: Path) -> Path:
    """A source repo: conventions in CLAUDE.md, then moved to the catalog, then one added."""
    repo = _repo(tmp_path, "source")
    _commit(repo, {"CLAUDE.md": CLAUDE_BEFORE.replace(
        f"- **{PREVENTION[2]}**: pass arguments to the logger, never an f-string.\n", ""),
        OVERLAY: OVERLAY_BEFORE}, "2026-03-02")
    _commit(repo, {"CLAUDE.md": CLAUDE_BEFORE}, "2026-04-15")
    _commit(repo, {"CLAUDE.md": CLAUDE_AFTER, OVERLAY: _catalog(AT_MOVE)}, "2026-10-31")
    # A later prose mention of the heading also changes its occurrence count, so
    # `git log -S` lists this commit too: the move is the FIRST commit it lists.
    _commit(repo, {OVERLAY: _catalog(LATER, LATER_PROSE)}, "2026-11-05")
    return repo


@pytest.fixture
def miner(history: Path, tmp_path: Path, monkeypatch):
    return _load("mine_gdp_reviews.py", history, tmp_path / "out.json", monkeypatch)


# ---- where a section is ----

def test_a_prose_mention_of_the_heading_is_not_the_section(miner):
    assert miner.section(CLAUDE_AFTER, miner.PREVENTION_HEADING) is None
    body = miner.section(CLAUDE_BEFORE, miner.PREVENTION_HEADING)
    assert body is not None and miner.bullet_names(body) == PREVENTION


def test_the_heading_must_be_the_whole_line(miner):
    longer = CLAUDE_AFTER + "\n## Prevention Conventions moved to the map\n\n- **Stray**: x\n"
    assert miner.section(longer, miner.PREVENTION_HEADING) is None
    trailing_space = CLAUDE_BEFORE.replace("## Prevention Conventions\n", "## Prevention Conventions  \n")
    body = miner.section(trailing_space, miner.PREVENTION_HEADING)
    assert body is not None and miner.bullet_names(body) == PREVENTION


def test_fences_hide_headings_both_ways(miner):
    text = ("# Map\n\n```markdown\n~~~\n## Rule catalog\n- **Example**: in a fence\n```\n\n"
            "## Rule catalog\n\n- **Real**: one\n\n~~~\n## Not an end\n~~~\n\n- **Also real**: two\n\n"
            "## Next\n- **Outside**: x\n")
    assert miner.bullet_names(miner.section(text, miner.CATALOG_HEADING)) == ["Real", "Also real"]


def test_a_level_one_heading_ends_the_section(miner):
    text = "## Rule catalog\n\n- **Real**: one\n\n# Appendix\n\n- **Outside**: x\n"
    assert miner.bullet_names(miner.section(text, miner.CATALOG_HEADING)) == ["Real"]


# ---- which entries count ----

def test_after_the_move_the_count_keeps_its_old_meaning(miner):
    names, catalog_count = miner.convention_names()
    assert names == PREVENTION + [ADDED_AFTER_MOVE]
    assert catalog_count == len(LATER)          # nested sub-bullets are not entries
    assert not set(TESTING_ENTRIES) & set(names)


def test_before_the_move_the_bullets_are_read_and_no_catalog_is_reported(miner, history):
    (history / "CLAUDE.md").write_text(CLAUDE_BEFORE)
    assert miner.convention_names() == (PREVENTION, None)


# ---- every refusal is a message ----

def test_a_layout_with_neither_source_raises(miner, history):
    (history / OVERLAY).write_text(OVERLAY_BEFORE)
    with pytest.raises(SystemExit, match="cannot count conventions"):
        miner.convention_names()


def test_a_missing_overlay_raises(miner, history):
    (history / OVERLAY).unlink()
    with pytest.raises(SystemExit, match="cannot count conventions"):
        miner.convention_names()


def test_a_catalog_holding_no_convention_raises(miner, history):
    (history / OVERLAY).write_text(_catalog(TESTING_ENTRIES))
    with pytest.raises(SystemExit, match="no convention matched"):
        miner.convention_names()


def test_a_catalog_with_no_committed_history_raises(tmp_path, monkeypatch):
    repo = _repo(tmp_path, "uncommitted")
    _commit(repo, {"CLAUDE.md": CLAUDE_AFTER, OVERLAY: OVERLAY_BEFORE}, "2026-10-01")
    (repo / OVERLAY).write_text(_catalog(LATER))
    mod = _load("mine_gdp_reviews.py", repo, tmp_path / "out.json", monkeypatch)
    with pytest.raises(SystemExit, match="history never added"):
        mod.convention_names()


def test_a_move_whose_parent_had_no_prevention_section_raises(tmp_path, monkeypatch):
    repo = _repo(tmp_path, "no-parent-section")
    _commit(repo, {"CLAUDE.md": CLAUDE_AFTER, OVERLAY: OVERLAY_BEFORE}, "2026-10-01")
    _commit(repo, {OVERLAY: _catalog(LATER)}, "2026-10-31")
    mod = _load("mine_gdp_reviews.py", repo, tmp_path / "out.json", monkeypatch)
    with pytest.raises(SystemExit, match="cannot read both sides"):
        mod.convention_names()


def test_a_first_mention_that_is_not_the_heading_raises(tmp_path, monkeypatch):
    # The first commit `-S` lists only names the heading in prose; the catalog comes later.
    repo = _repo(tmp_path, "prose-first")
    _commit(repo, {"CLAUDE.md": CLAUDE_BEFORE, OVERLAY: OVERLAY_BEFORE}, "2026-04-15")
    _commit(repo, {OVERLAY: OVERLAY_BEFORE + LATER_PROSE}, "2026-10-20")
    _commit(repo, {"CLAUDE.md": CLAUDE_AFTER, OVERLAY: _catalog(AT_MOVE)}, "2026-10-31")
    mod = _load("mine_gdp_reviews.py", repo, tmp_path / "out.json", monkeypatch)
    with pytest.raises(SystemExit, match="cannot read both sides"):
        mod.convention_names()


def test_a_move_in_the_root_commit_raises_a_message(tmp_path, monkeypatch):
    repo = _repo(tmp_path, "root-move")
    _commit(repo, {"CLAUDE.md": CLAUDE_AFTER, OVERLAY: _catalog(LATER)}, "2026-10-31")
    mod = _load("mine_gdp_reviews.py", repo, tmp_path / "out.json", monkeypatch)
    with pytest.raises(SystemExit, match="cannot read both sides"):
        mod.convention_names()


def test_a_bullet_renamed_at_the_move_raises(tmp_path, monkeypatch):
    repo = _repo(tmp_path, "renamed")
    _commit(repo, {"CLAUDE.md": CLAUDE_BEFORE, OVERLAY: OVERLAY_BEFORE}, "2026-04-15")
    renamed = [PREVENTION[0], PREVENTION[1], "Logger arguments"] + TESTING_ENTRIES
    _commit(repo, {"CLAUDE.md": CLAUDE_AFTER, OVERLAY: _catalog(renamed)}, "2026-10-31")
    mod = _load("mine_gdp_reviews.py", repo, tmp_path / "out.json", monkeypatch)
    with pytest.raises(SystemExit, match="not in the catalog by the same name"):
        mod.convention_names()


# ---- dates ----

def test_first_appearances_take_the_earliest_bold_mention_in_either_history(miner):
    names, _ = miner.convention_names()
    assert miner.first_appearances(names) == {
        PREVENTION[0]: "2026-03-02",
        PREVENTION[1]: "2026-03-02",
        PREVENTION[2]: "2026-03-02",       # the overlay's local rule, before CLAUDE.md's 04-15
        ADDED_AFTER_MOVE: "2026-11-05",    # bold first on 11-05; plain prose on 10-31 does not count
    }


# ---- findings ----

ARCHIVE = """# Archive

## Round 1 (2026-03-03) — Code Quality Review

- [x] **TASK-1**: done 🔴
- [ ] **TASK-2**: open 🟢
- [/] **TASK-3**: in progress 🟡
- [~] **TASK-4**: dropped 🟢
- plain note, not a task row

## Round 2 (2026-03-04) — OWASP Security Audit

- [x] **TASK-5**: a security finding 🟡

## Round 1 Cont'd (Batches 9) — Code Quality Review

- [x] **TASK-6**: written after Round 2, still Round 1's 🟢

## Review Follow-ups (2026-03-05)

- [x] **TASK-7**: under no round 🟢

## Round 9 Continued

- [x] **TASK-8**: continues a round that never appeared 🟢
"""

OPEN = """# Review tasks

## Deferred

- [x] **TASK-1**: done 🔴 — re-listed above the first round heading

## Round 3 (2026-03-06) — OWASP Security Audit

- [/] **TASK-9**: in progress 🔴
"""


def test_every_filed_row_counts_under_the_heading_it_sits_beneath(miner, history):
    (history / "review_tasks_archive.md").write_text(ARCHIVE)
    (history / "review_tasks.md").write_text(OPEN)
    rounds = {r["round"]: r for r in miner.merge_rounds(miner.parse_rounds())}
    assert sorted(rounds) == [1, 2, 3]
    assert (rounds[1]["findings"], rounds[1]["critical"], rounds[1]["medium"], rounds[1]["low"]) == (5, 1, 1, 3)
    assert (rounds[1]["type"], rounds[1]["date"]) == ("quality", "2026-03-03")
    assert (rounds[2]["findings"], rounds[2]["type"]) == (1, "security")
    assert (rounds[3]["findings"], rounds[3]["critical"]) == (1, 1)


def test_the_run_writes_both_counts(miner, history, tmp_path):
    _commit(history, {"review_tasks_archive.md": ARCHIVE, "review_tasks.md": OPEN}, "2026-03-05")
    assert miner.main() == 0
    out = json.loads((tmp_path / "out.json").read_text())
    assert out["convention_count"] == 4 and out["conventions_dated"] == 4
    assert out["rule_catalog_count"] == len(LATER)
    assert sum(r["findings"] for r in out["rounds"]) == 7


# ---- the study ----

COVERED_CLASS_STUDY = ANALYSIS / "covered_class_analysis.py"


def _skip_without_the_study():
    # The public mirror strips docs/analysis/covered_class_analysis.py (a covered_class_
    # artifact; tools/make_public_mirror.sh), so the study's tests skip there. The path is
    # built from ANALYSIS, which tests/test_mirror_skip_discipline.py cannot see.
    if not COVERED_CLASS_STUDY.is_file():
        pytest.skip("docs/analysis/covered_class_analysis.py is mirror-excluded and absent on this tree")


def test_the_study_skip_stays_off_in_the_source_repo():
    """The skip above is for the public mirror. In the source repo it must not fire, or the
    study's tests would skip in CI with nothing red. The sentinel is a second mirror-excluded
    file, so the skip cannot hide its own loss."""
    if not (ANALYSIS.parent.parent / "tests" / "test_mirror_leak_gate.py").is_file():
        pytest.skip("the public mirror, where this skip is meant to fire")
    try:
        _skip_without_the_study()
    except pytest.skip.Exception as e:
        pytest.fail(f"a mirror skip fired in the source repo: {e}")


def test_the_covered_class_study_refuses_the_new_layout(history, tmp_path, monkeypatch):
    _skip_without_the_study()
    study = _load("covered_class_analysis.py", history, tmp_path / "cc.json", monkeypatch)
    with pytest.raises(SystemExit, match="no '## Prevention Conventions' section"):
        study.parse_conventions()
    (history / "CLAUDE.md").write_text(CLAUDE_AFTER + "\n## Prevention Conventions, retired\n\n### X\n- **Stray**: x\n")
    with pytest.raises(SystemExit, match="no '## Prevention Conventions' section"):
        study.parse_conventions()
    (history / "CLAUDE.md").write_text(CLAUDE_BEFORE.replace("## Prevention Conventions\n",
                                                             "## Prevention Conventions \n"))
    assert [(c["name"], c["category"]) for c in study.parse_conventions()] == [
        (PREVENTION[0], "Frontend"), (PREVENTION[1], "Frontend"), (PREVENTION[2], "Backend"),
    ]
