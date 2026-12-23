"""`Q-804`'s skill-text legs (Phase 526): the commits a skill writes in the shared primary checkout
leave another session's `tasks/index.yml` edit alone.

The script legs have behaviour tests (`test_claim_commit_from_head.py`,
`test_close_batch_foreign_staged.py`, `test_resolve_append_conflict.py`); these pin the text a
runner follows, where the fix is the command's shape.
"""
from __future__ import annotations

import re
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "core" / "skills"
AUTO_BUILD = SKILLS / "auto-build" / "SKILL.md"


def _read(rel: str) -> str:
    return (SKILLS / rel).read_text(encoding="utf-8")


def test_a_fix_at_close_never_edits_the_index() -> None:
    """(c), on Wade's answer: item 3 stages each edited file whole, so an index edit would carry
    a claim's unstaged flip; a note that needs one is filed through item 6 instead."""
    text = _read("review-close/steps/4a-fix.md")
    item2 = text[text.index("2."):text.index("\n3.")]
    assert "it does not edit `tasks/index.yml`" in item2
    assert "is filed" in item2


def test_the_dirty_primary_question_names_an_index_in_flight() -> None:
    """(f): `Commit them` runs `git add -u`, which takes another session's flip."""
    text = _read("review-close/steps/1b-dirty-primary.md")
    assert "When `tasks/index.yml` is `EDITED:`" in text
    assert "another session's claim in flight" in text


def test_the_append_gate_reads_the_staged_tree_and_adds_nothing() -> None:
    """(d): the resolver stages its own text; a `git add` after it would take a later edit."""
    text = _read("review-close/steps/4a-append.md")
    fences = "\n".join(re.findall(r"```bash\n(.*?)```", text, re.S))
    assert "python3 sysop/scripts/validate_tasks.py --staged" in fences
    assert "git add tasks/index.yml" not in fences
    assert re.search(r"validate_tasks\.py(?! --staged)\s*$", fences, re.M) is None


def test_triage_commits_name_their_one_path() -> None:
    text = _read("triage/SKILL.md")
    commits = [ln for ln in text.splitlines() if "git commit -m" in ln and ln.lstrip().startswith("git ")]
    assert len(commits) == 2, commits
    assert all(ln.rstrip().endswith("-- review_tasks.md") for ln in commits), commits


def test_review_skill_commits_check_the_index_first() -> None:
    """Both loop review skills: every commit is chained after the staged-index check, which
    loop mode ships since this phase (`test_install_loop_mode.py` pins that)."""
    for rel in ("codebase-review/SKILL.md", "security-audit/SKILL.md"):
        text = _read(rel)
        commits = [ln.strip() for ln in text.splitlines() if 'git commit -m "docs: ' in ln
                   and not ln.lstrip().startswith(("-", ">", "`Bash"))]
        assert len(commits) == 4, (rel, commits)
        for ln in commits:
            assert ln.startswith('python3 sysop/scripts/git_check.py nothing-staged "tasks/index.yml" && git commit -m "docs: '), (rel, ln)
        assert "- `Bash(python3 sysop/scripts/git_check.py:*)`" in text, rel


# ── Phase 526's round (lens B, M3): the runner text each leg rests on ───────────────────


_STAGES_INDEX = re.compile(r"git add\b[^\n`]*?(?:tasks/index\.yml|\s-u\b|\s-A\b|\s--all\b|\s\.(?:\s|$))")


def test_the_append_step_stages_nothing_in_any_spelling() -> None:
    """S1: `git add -- tasks/index.yml`, `-u` or `-A` passed the literal check above."""
    text = _read("review-close/steps/4a-append.md")
    fences = "\n".join(re.findall(r"```bash\n(.*?)```", text, re.S))
    assert _STAGES_INDEX.search(fences) is None, _STAGES_INDEX.search(fences)
    assert "Do not `git add tasks/index.yml` here" in text


def test_the_review_skills_stop_on_the_check() -> None:
    """S5: the chained check is half the rule; the runner must stop on its exit, not unstage."""
    for rel in ("codebase-review/SKILL.md", "security-audit/SKILL.md"):
        assert "If the check exits non-zero, stop and report its lines" in _read(rel), rel


def test_the_batch_close_names_its_stop() -> None:
    """S6: the step names the script's foreign-staged stop and keeps it off the recovery paths."""
    text = _read("review-close/steps/4b-batches.md")
    para = text[text.index("**If the script printed `Staged changes besides review_tasks.md`**"):]
    para = para[:para.index("\n\n")]
    assert "stop the close and report the paths it named" in para
    assert "neither recovery path below applies" in para
    hand = [ln for ln in text.splitlines() if "git commit -m" in ln and "close Batch" in ln]
    assert hand and all(ln.rstrip().endswith("-- review_tasks.md") for ln in hand), hand


def test_auto_builds_recovery_commits_the_release_with_the_script() -> None:
    """S7: the FAILED-task recovery once committed the flip with `git add` + `git commit`."""
    text = AUTO_BUILD.read_text(encoding="utf-8")
    assert "bash sysop/scripts/claim_task.sh --commit-release <TASK_ID>" in text
    assert _STAGES_INDEX.search(text) is None or "tasks/index.yml" not in _STAGES_INDEX.search(text).group(0), \
        _STAGES_INDEX.search(text)
    assert "then commit the flip)" not in text


def test_each_release_commit_carries_its_timeout_and_its_stop() -> None:
    """S8, S9, S10: 7d and 7f step 4 each pass the Bash timeout the mutex wait needs and stop on
    a non-zero exit; the abort table prints the one command, not a hand commit."""
    text = _read("claim-task/SKILL.md")
    for m in re.finditer(r"bash sysop/scripts/claim_task\.sh --commit-release <CLAIM_ID>\n\s*```", text):
        after = text[m.end():m.end() + 400]
        assert "Pass `timeout: 300000` to the Bash tool call" in after, after
        assert "On a non-zero exit, stop and report its lines." in after, after
    assert len(re.findall(r"bash sysop/scripts/claim_task\.sh --commit-release <CLAIM_ID>\n\s*```", text)) == 2
    row = next(ln for ln in text.splitlines() if ln.startswith("| **step 4** (the release commit)"))
    assert "`bash sysop/scripts/claim_task.sh --commit-release <CLAIM_ID>`" in row
    assert "git add" not in row and "two commands" not in row


def test_triage_stages_only_its_own_file() -> None:
    """S11: a `git add -A` before the pathspec commit still stages every other session's edit
    for the next plain commit."""
    text = _read("triage/SKILL.md")
    adds = re.findall(r"git add[^\n`&)]*", text)
    assert adds and all(a.strip() == "git add review_tasks.md" for a in adds), adds
