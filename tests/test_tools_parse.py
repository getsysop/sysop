"""Every tracked `tools/**/*.py` compiles (Phase 542).

`tools/phase253_mutations.py` did not parse from the commit that added it (Phase 253) to
Phase 542: a single-quoted string held `Phase 248's`. Nothing imports it and nothing ran
it, so the suite never saw it; Phase 542 found it only because its census walked
`tools/` with `ast.parse`. The scripts here are maintainer-side evidence a later phase
may re-run, and one that cannot run is no evidence. `compile()` rather than
`py_compile`, which writes `__pycache__`.

**The skip is keyed on a sentinel `tools/` does not decide.** `REVIEW_CHECKLIST.md` is
mirror-excluded, as `tools/` is, so its absence means the mirror. Keying the skip on
`TOOLS` itself let a retargeted constant skip the module in the source repo too, green
(Phase 542's round, lens A), the defect `test_mirror_skip_discipline.py` records for its
own sentinel.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS = REPO_ROOT / "tools"
SENTINEL = REPO_ROOT / "REVIEW_CHECKLIST.md"
# The source-repo test's own sentinel, deliberately not SENTINEL: keyed on the same file, a
# SENTINEL retargeted at a mirror-excluded path that does not exist here would skip both.
SOURCE_SENTINEL = REPO_ROOT / "CLAUDE.md"
MIRROR_SKIP = "REVIEW_CHECKLIST.md is absent: the mirror, where tools/ is stripped"


def _tracked_tools_scripts() -> list[Path]:
    assert (REPO_ROOT / "tests" / Path(__file__).name).resolve() == Path(__file__).resolve(), (
        f"REPO_ROOT is {REPO_ROOT}, which does not hold this module under tests/"
    )
    if not SENTINEL.is_file():
        pytest.skip(MIRROR_SKIP)
    assert TOOLS.is_dir(), f"{TOOLS} is missing in the source repo"
    out = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "-z", "--", "tools/*.py"],
        capture_output=True, text=True, check=True,
    ).stdout
    return [REPO_ROOT / p for p in out.split("\0") if p]


def _syntax_errors(paths: list[Path]) -> list[str]:
    bad = []
    for path in paths:
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec", dont_inherit=True)
        except SyntaxError as exc:
            bad.append(f"{path}:{exc.lineno}: {exc.msg}")
    return bad


def test_every_tracked_tools_script_compiles():
    paths = _tracked_tools_scripts()
    assert len(paths) > 100, f"only {len(paths)} tools scripts found; the listing is wrong"
    bad = _syntax_errors(paths)
    assert not bad, "tools scripts that do not compile:\n  " + "\n  ".join(bad)


def test_the_listing_runs_in_the_source_repo():
    # The mirror's skip must not become every tree's skip. The sentinel is checked against
    # what the mirror strips BEFORE the skip: retargeted at a path in neither tree, it would
    # otherwise skip this module everywhere (the order `test_mirror_skip_discipline.py`
    # gives its own sentinel, for the same reason).
    from test_mirror_skip_discipline import _excluded_paths

    excluded = _excluded_paths()
    for sentinel in (SENTINEL, SOURCE_SENTINEL):
        assert sentinel.relative_to(REPO_ROOT).as_posix() in excluded, (
            f"the skip sentinel {sentinel} is not a top-level path the mirror strips"
        )
    assert SENTINEL != SOURCE_SENTINEL
    if not SOURCE_SENTINEL.is_file():
        pytest.skip("CLAUDE.md is absent: the mirror, where tools/ is stripped")
    assert SENTINEL.is_file(), f"{SENTINEL} is missing in the source repo, so the listing skips"
    try:
        paths = _tracked_tools_scripts()
    except pytest.skip.Exception as exc:
        pytest.fail(f"the tools listing skipped in the source repo: {exc}")
    assert len(paths) > 100


def test_the_whole_listing_is_checked(tmp_path, monkeypatch):
    # A broken file LAST in a listing of 101 must fail the real test rather than pass or
    # skip; a skip raised inside `pytest.raises` would propagate as a skip, so it is caught
    # by name. Runs in the mirror too: nothing here reads tools/.
    good = []
    for i in range(101):
        path = tmp_path / f"ok{i:03}.py"
        path.write_text("ROWS = [\"Phase 248's close\"]\n", encoding="utf-8")
        good.append(path)
    broken = tmp_path / "planted.py"
    broken.write_text("ROWS = [\n    'matched NO file at Phase 248's close'),\n]\n", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "_tracked_tools_scripts", lambda: [*good, broken])
    try:
        test_every_tracked_tools_script_compiles()
    except pytest.skip.Exception as exc:
        pytest.fail(f"the check skipped instead of failing: {exc}")
    except AssertionError as exc:
        assert "planted.py:2" in str(exc) and "ok000.py" not in str(exc), str(exc)
    else:
        pytest.fail("a listing ending in a file that does not compile passed")
