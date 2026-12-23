"""`/review-close` Step 7 commits the friction entry it writes, and only that.

Step 7 used to say only "append the entry": nothing committed `sysop/SYSOP_ISSUES.md`, so under
`pr` the entry was stranded on the default branch after Step 6's reset (internal tracker #311),
and the next close's Step 1b `tracked-clean` read it as a person's edit. Attended, that asks;
under `--prepare`, `--headless` or `--unattended` it stops, so one attended friction entry parked
the next unattended night.

Under `pr` it still commits nothing: unattended closes run only under `pr`, and the unattended
class always excludes `sysop/`, so a committed entry would ride the next PR and park the land after
the PR opened (the phase's round). Under `direct` the fix is three shipped commands around the
append: a check before it (`git_check.py head-is` and `tracked-clean`, both of which ship and have
their own tests), a pathspec commit of the log alone chained after `head-is` (Rule A), and
`tracked-clean` again after it. These tests extract both commands from the skill as
it ships, write the placeholders out, and run them in fixture repositories with the shipped
`git_check.py`, so a reworded command is tested as the runner will meet it. Each fixture state is
one the commit must refuse or leave alone: another tracked edit, a person's edit to the log
itself, a non-default branch, an untracked log, and an untracked bystander that must stay out.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from skill_runner_text import text_of

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL = REPO_ROOT / "core" / "skills" / "review-close" / "SKILL.md"
SCRIPTS = REPO_ROOT / "core" / "companion" / "scripts"
SETTINGS = REPO_ROOT / "core" / "companion" / ".claude" / "settings.json"
LOG = "sysop/SYSOP_ISSUES.md"

# CI runners have no git identity, and a developer's global config can sign or hook commits.
ENV = {k: v for k, v in os.environ.items()
       if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}
ENV.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid",
           GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

SEED = ("# Sysop issues\n\n```markdown\n## ISSUE-NNNN — template\n```\n\n---\n\n"
        "<!-- Entries below. Newest first. -->\n\n## ISSUE-0001 — first (2026-01-01)\n\nbody\n")
ENTRY = "\n## ISSUE-0002 — second (2026-02-01)\n\n**Status:** Open\n"


def _skill() -> str:
    return text_of(SKILL)


def _step(n: int) -> str:
    text = _skill()
    start = text.index(f"## Step {n}:")
    end = text.find("\n## ", start + 1)
    return text[start:end if end != -1 else len(text)]


def _bash_blocks(section: str) -> list[str]:
    return [b.strip() for b in re.findall(r"```bash\n(.*?)```", section, re.S)]


def _check_command() -> str:
    [cmd] = [b for b in _bash_blocks(_step(7)) if "tracked-clean" in b and "&&" in b]
    return cmd.replace("<default branch>", "main")


def _commit_command() -> str:
    [cmd] = [b for b in _bash_blocks(_step(7)) if "git commit" in b]
    return cmd.replace("<default branch>", "main").replace("<log path>", LOG)


def _recheck_command() -> str:
    [cmd] = [b for b in _bash_blocks(_step(7)) if b == "python3 sysop/scripts/git_check.py tracked-clean"]
    return cmd


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, env=ENV, capture_output=True, text=True)


def _sh(cwd: Path, cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", cmd], cwd=cwd, env=ENV, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    seed = tmp_path / "seed"
    seed.mkdir()
    _git(seed, "init", "-q", "-b", "main")
    (seed / "sysop" / "scripts").mkdir(parents=True)
    for name in ("git_check.py", "_closed_tasks.py"):
        shutil.copy2(SCRIPTS / name, seed / "sysop" / "scripts" / name)
    (seed / LOG).write_text(SEED, encoding="utf-8")
    (seed / "app.py").write_text("x = 1\n", encoding="utf-8")
    _git(seed, "add", "-A")
    assert _git(seed, "commit", "-qm", "base").returncode == 0
    _git(seed, "remote", "add", "origin", str(origin))
    assert _git(seed, "push", "-q", "origin", "main").returncode == 0
    return seed


def _append(repo: Path) -> None:
    """Step 7 item 5: immediately after the marker."""
    p = repo / LOG
    marker = "<!-- Entries below. Newest first. -->\n"
    p.write_text(p.read_text(encoding="utf-8").replace(marker, marker + ENTRY, 1), encoding="utf-8")


def _head(repo: Path) -> str:
    return _git(repo, "rev-parse", "HEAD").stdout.strip()


def test_clean_default_branch_commits_the_log_alone_and_does_not_push(repo: Path):
    (repo / "scratch.txt").write_text("untracked bystander\n", encoding="utf-8")
    base = _head(repo)
    check = _sh(repo, _check_command())
    assert check.returncode == 0, check.stdout + check.stderr
    assert check.stdout.count("OK:") == 2, check.stdout
    _append(repo)
    commit = _sh(repo, _commit_command())
    assert commit.returncode == 0, commit.stdout + commit.stderr
    assert _git(repo, "rev-list", "--count", f"{base}..HEAD").stdout.strip() == "1"
    changed = _git(repo, "show", "--name-only", "--format=", "HEAD").stdout.split()
    assert changed == [LOG], changed
    assert "ISSUE-0002" in _git(repo, "show", f"HEAD:{LOG}").stdout
    # Unpushed: origin still holds the base, and the bystander is still untracked.
    assert _git(repo, "rev-parse", "refs/remotes/origin/main").stdout.strip() == base
    assert _git(repo, "status", "--porcelain").stdout.strip() == "?? scratch.txt"
    # The next close's Step 1b passes.
    after = _sh(repo, _recheck_command())
    assert after.returncode == 0, after.stdout


@pytest.mark.parametrize("state", ["other-tracked-edit", "staged-edit", "log-edited-first"])
def test_an_edited_tracked_tree_refuses_before_the_append(repo: Path, state: str):
    if state == "other-tracked-edit":
        (repo / "app.py").write_text("x = 2\n", encoding="utf-8")
    elif state == "staged-edit":
        (repo / "app.py").write_text("x = 3\n", encoding="utf-8")
        _git(repo, "add", "app.py")
    else:  # a person's own edit to the log, which a pathspec commit would carry
        with (repo / LOG).open("a", encoding="utf-8") as f:
            f.write("a person's note\n")
    check = _sh(repo, _check_command())
    assert check.returncode == 1, check.stdout + check.stderr
    last = check.stdout.strip().splitlines()[-1]
    assert last.startswith("STOP:"), check.stdout


def test_a_non_default_branch_refuses(repo: Path):
    _git(repo, "checkout", "-qb", "merge/review-close-x")
    check = _sh(repo, _check_command())
    assert check.returncode == 1, check.stdout + check.stderr
    assert "not refs/heads/main" in check.stdout, check.stdout


def test_an_untracked_log_is_not_added_and_the_commit_fails(repo: Path):
    _git(repo, "rm", "-q", "--cached", LOG)
    assert _git(repo, "commit", "-qm", "untrack the log").returncode == 0
    base = _head(repo)
    check = _sh(repo, _check_command())
    assert check.returncode == 0, check.stdout  # untracked files never fail tracked-clean
    _append(repo)
    commit = _sh(repo, _commit_command())
    assert commit.returncode != 0, commit.stdout
    assert _head(repo) == base
    assert _git(repo, "ls-files", "--", LOG).stdout == ""


def test_the_commands_match_the_seeded_allow_list():
    """Under `dontAsk` a command no allow rule matches is denied silently."""
    allow = json.loads(SETTINGS.read_text(encoding="utf-8"))["permissions"]["allow"]
    assert "Bash(python3 sysop/scripts/git_check.py:*)" in allow
    assert 'Bash(git commit -m "docs: *)' in allow
    head, commit = (part.strip() for part in _commit_command().split("&&"))
    assert head == 'python3 sysop/scripts/git_check.py head-is "main"', head
    assert commit == f'git commit -m "docs: review-close friction capture" -- "{LOG}"', commit
    for part in _check_command().split("&&"):
        assert part.strip().startswith("python3 sysop/scripts/git_check.py "), part


def test_a_branch_switch_after_the_check_does_not_get_the_commit(repo: Path):
    """Rule A: the `[good]` prompt waits on a person between the check and the commit."""
    assert _sh(repo, _check_command()).returncode == 0
    _append(repo)
    _git(repo, "checkout", "-qb", "feat/other")
    commit = _sh(repo, _commit_command())
    assert commit.returncode == 1 and "STOP: HEAD is" in commit.stdout, commit.stdout
    assert _git(repo, "log", "-1", "--format=%s", "feat/other").stdout.strip() == "base"


def test_a_hook_that_edits_the_log_is_caught_by_the_second_check(repo: Path):
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\necho hooked >> {LOG}\n", encoding="utf-8")
    hook.chmod(0o755)
    assert _sh(repo, _check_command()).returncode == 0
    _append(repo)
    assert _sh(repo, _commit_command()).returncode == 0
    recheck = _sh(repo, _recheck_command())
    assert recheck.returncode == 1 and LOG in recheck.stdout, recheck.stdout


from _prose_guard_helpers import flat_stripped as _flat  # noqa: E402


# The decided wording, exact: a needle test let 15 of 31 wording mutants through (the round).
STEP7_SENTENCES = (
    "4. **Under `direct`, before the first append of either kind, ask whether this step may "
    "commit what it writes**",
    "Both print `OK:`: commit the entries once they are appended, as the paragraph after the "
    "`[good]` prompt says. Any other result: append them, leave them uncommitted, and put the last "
    "line it printed on Step 8's `Friction:` row. Run it before the append: the append is itself a "
    "tracked edit. **Under `pr`, run nothing here and commit nothing**: leave the entries "
    "uncommitted and put `pr: the next attended close commits it` on the row.",
    "5. **Append the entry** newest-first: immediately after the `<!-- Entries below. Newest "
    "first. -->` marker; with no marker, immediately above the first entry heading as "
    "`/report-issues` reads one (a column-0 `## ISSUE-` or `## GOOD-` heading with a digit id, "
    "outside a fenced block); with neither, at the end of the file. Never after a bare `---`: the "
    "log holds many.",
    "**Then, under `direct`, commit what this step appended, when item 4 printed `OK:` twice.** "
    "One commit of the log alone, with `<default branch>` and the path step 1 resolved written out:",
    "Exit 0 after a commit: put the commit's short SHA on Step 8's `Friction:` row; the next close "
    "pushes it. Otherwise put the last line each printed on the row: the entries, or a hook's edit "
    "to them, are left uncommitted. Never `git add` the log to make it commit, and never push here.",
)


@pytest.mark.parametrize("sentence", STEP7_SENTENCES)
def test_step7_keeps_its_decided_wording(sentence: str):
    assert sentence in _flat(_step(7)), sentence


def test_step7_checks_before_it_appends_and_never_adds_or_pushes():
    step = _step(7)
    assert step.index("git_check.py tracked-clean") < step.index("**Append the entry**")
    assert step.index("**Append the entry**") < step.index("git commit -m")
    assert "or after the `---` separator" not in step
    for block in _bash_blocks(step):
        assert "git add" not in block and "git push" not in block, block
        assert "--no-verify" not in block, block


def test_step8_reports_whether_the_entry_was_committed():
    assert "committed <short SHA> | uncommitted:" in _step(8)


def test_step4a_makes_a_friction_log_conflict_abort_and_skip():
    assert ("**A conflict in the friction log (`sysop/SYSOP_ISSUES.md`) is abort-and-skip**, unless "
            "the branch's side only adds entries the merge target already holds word for word: then "
            "keep the target's side. Otherwise it is usually two entries given one number, which a "
            "person renumbers.") in _flat(_skill())


def test_a_gate_command_fails_by_its_own_exit_status():
    flat = _flat(_skill())
    assert ("**A command fails by its own exit status:** run each one bare, never piped into "
            "`tail`, `head` or `grep`, whose exit status replaces the command's") in flat
    assert ("A command failed when its own exit status is non-zero, so run each one as Step 3 "
            "does, never through a pipe.") in flat


def test_rule_a_lists_the_step7_commit():
    guard = (REPO_ROOT / "core" / "skills" / "_shared" / "main-push-guard.md").read_text(encoding="utf-8")
    assert "| `/review-close` Step 7 (`direct` policy) | the friction-log commit | the default branch |" in guard


@pytest.mark.parametrize("skill", ["report-issues", "share-wins", "contribute-convention"])
def test_the_siblings_print_the_step_1b_warning(skill: str):
    flat = _flat(text_of(REPO_ROOT / "core" / "skills" / skill / "SKILL.md"))
    assert "same contract as every other Sysop skill" not in flat
    assert ("(uncommitted — commit them before a headless or unattended /review-close, which stops "
            "on them)") in flat
