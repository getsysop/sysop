"""`close_index.py --merge-target` commits Step 4c's index flips and body moves itself.

Until this build `/review-close` Step 4c item 4 staged the flips and the `git mv` renames and
item 7 committed them, with the tracker write mutex released in between. A claim's
`claim_task.sh --commit-claim` in that window committed the whole `tasks/index.yml` — the close's
`done` flips and `archive/` body paths — while the renames stayed staged, so the default branch
named archive bodies its tree still held under `open/` (the validator rejects it), and item 7's
index check failed with the flips already on the branch. The reverse was the same mechanism
pointed the other way: the close's commit carried a claim's uncommitted Step 4a flip from disk,
and a claim that then stopped (`--release` never commits) left the task `in_progress` with no
lock on the default branch.

These tests hold the fix: the commit is made inside the mutex, from `HEAD`'s index plus this
close's flips, in a temporary git index, after validating the tree it commits. They run the
shipped scripts as `install.sh` lays them out, in a throwaway repository.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from skill_runner_text import text_of
from test_claim_commit_mutex import needs_interpreter

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "core" / "companion" / "scripts"
SKILL = REPO_ROOT / "core" / "skills" / "review-close" / "SKILL.md"
_DISCOVERY = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")
COPIED = ("claim_task.sh", "_git_lib.sh", "validate_tasks.py", "default_branch.sh", "_log.py",
          "_tracker_lock.py", "close_index.py")


def _task(tid, status, body=True):
    t = {"id": tid, "title": tid, "status": status, "kind": "tech", "effort": "Low",
         "priority": "medium", "phase": 1, "user_action": False}
    if body:
        t["body"] = f"open/{tid}.md"
    return t


def _dump(data):
    return yaml.safe_dump(data, sort_keys=False, default_flow_style=False, allow_unicode=True,
                          width=120)


def _env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in _DISCOVERY}
    venv = REPO_ROOT / ".venv" / "bin"
    if venv.is_dir():
        env["PATH"] = f"{venv}{os.pathsep}{env.get('PATH', '')}"
    env.update(extra)
    return env


def _git(root, *args, check=True):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          env=_env(), check=check)


@pytest.fixture
def repo(tmp_path):
    """A primary checkout on `main`: TECH-0001 claimed (lock held), TECH-0002 open."""
    main = tmp_path / "main"
    (main / "tasks" / "open").mkdir(parents=True)
    (main / "sysop" / "scripts").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(main)], check=True,
                   capture_output=True, env=_env())
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"),
                 ("commit.gpgsign", "false")):
        _git(main, "config", k, v)
    (main / ".gitignore").write_text("sysop/runtime/\n.venv/\n__pycache__/\n")
    index = {"schema_version": 1,
             "phases": [{"number": 1, "title": "p", "current_focus": True,
                         "status": "in_progress"}],
             "tasks": [_task("TECH-0001", "in_progress"), _task("TECH-0002", "open")]}
    (main / "tasks" / "index.yml").write_text(_dump(index))
    for tid in ("TECH-0001", "TECH-0002"):
        (main / "tasks" / "open" / f"{tid}.md").write_text(f"# {tid}\n\nbody\n")
    for name in COPIED:
        (main / "sysop" / "scripts" / name).write_bytes((SCRIPTS / name).read_bytes())
    locks = main / "sysop" / "runtime" / "locks"
    locks.mkdir(parents=True)
    (locks / "TECH-0001.lock").write_text("branch: feat\n")
    _git(main, "add", "-A")
    _git(main, "commit", "-qm", "init")
    return main


def _close(root, *args):
    return subprocess.run([sys.executable, "sysop/scripts/close_index.py", *args], cwd=root,
                          capture_output=True, text=True, env=_env(), timeout=120)


def _status_at(root, rev, tid):
    data = yaml.safe_load(_git(root, "show", f"{rev}:tasks/index.yml").stdout)
    return next(t for t in data["tasks"] if t["id"] == tid)["status"]


def _disk_status(root, tid):
    data = yaml.safe_load((root / "tasks" / "index.yml").read_text(encoding="utf-8"))
    return next(t for t in data["tasks"] if t["id"] == tid)["status"]


def _flip_on_disk(root, tid, status):
    """A claim's Step 4a: the flip written to disk, not committed."""
    p = root / "tasks" / "index.yml"
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    next(t for t in data["tasks"] if t["id"] == tid)["status"] = status
    p.write_text(_dump(data))


def _row(out, key):
    m = re.search(rf"^{key}: (.*)$", out, re.M)
    return m.group(1) if m else None


def _tree(root, rev="HEAD"):
    return set(_git(root, "ls-tree", "-r", "--name-only", rev, "--", "tasks/").stdout.split())


def test_the_close_commits_the_flip_and_the_move_together(repo):
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 0, r.stderr
    sha = _row(r.stdout, "INDEX_COMMIT")
    assert sha and re.fullmatch(r"[0-9a-f]{40}", sha), r.stdout
    assert _git(repo, "rev-parse", "HEAD").stdout.strip() == sha
    assert _git(repo, "log", "-1", "--format=%s").stdout.strip() == "docs: close TECH-0001"
    assert _status_at(repo, "HEAD", "TECH-0001") == "done"
    assert "tasks/archive/TECH-0001.md" in _tree(repo)
    assert "tasks/open/TECH-0001.md" not in _tree(repo)
    # Nothing of the close is left staged or unstaged: the real index follows the commit.
    assert _git(repo, "status", "--porcelain", "--", "tasks/").stdout == ""
    assert not list((repo / ".git").glob("sysop-close-index.*")), "temporary index left behind"


@needs_interpreter
def test_a_claim_committed_after_the_close_takes_only_its_own_flip(repo):
    """The forward leg: on the old flow this claim commit carried TECH-0001's `done` and
    `archive/` body path while the renames stayed staged."""
    assert _close(repo, "--merge-target", "main", "TECH-0001").returncode == 0
    (repo / "sysop" / "runtime" / "locks" / "TECH-0002.lock").write_text("branch: feat2\n")
    c = subprocess.run(["bash", "sysop/scripts/claim_task.sh", "--commit-claim", "TECH-0002"],
                       cwd=repo, capture_output=True, text=True, env=_env(), timeout=120)
    assert c.returncode == 0, c.stderr
    diff = _git(repo, "show", "--format=", "-U0", "HEAD", "--", "tasks/index.yml").stdout
    changed = [ln for ln in diff.splitlines() if ln[:1] in "+-" and ln[:3] not in ("+++", "---")]
    assert changed == ["-  status: open", "+  status: in_progress"], changed
    v = subprocess.run([sys.executable, "sysop/scripts/validate_tasks.py"], cwd=repo,
                       capture_output=True, text=True, env=_env())
    assert v.returncode == 0, v.stdout + v.stderr
    assert _git(repo, "status", "--porcelain", "--", "tasks/").stdout == ""


def test_the_commit_is_made_while_the_tracker_mutex_is_held(repo):
    """A claim waits on the mutex, so the commit must land before the release: a hook run by
    the commit sees the lock file."""
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\n[ -e sysop/runtime/tracker.write.lock ] || "
                    "{ echo NO-LOCK-DURING-COMMIT >&2; exit 1; }\n")
    hook.chmod(0o755)
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 0, r.stderr
    assert not (repo / "sysop" / "runtime" / "tracker.write.lock").exists()


def test_a_claims_uncommitted_flip_on_disk_stays_out_of_the_close_commit(repo):
    """The reverse leg, and the case the disk validator used to stop on: the flip is made
    before the claim's lock exists."""
    _flip_on_disk(repo, "TECH-0002", "in_progress")
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 0, r.stderr
    assert _status_at(repo, "HEAD", "TECH-0002") == "open"
    assert _status_at(repo, "HEAD", "TECH-0001") == "done"
    assert _disk_status(repo, "TECH-0002") == "in_progress"
    assert _disk_status(repo, "TECH-0001") == "done"
    # The flip is left unstaged, for its own writer to commit.
    assert _git(repo, "status", "--porcelain", "--", "tasks/").stdout == " M tasks/index.yml\n"
    # Item 7's clean check leaves tasks/index.yml out, and passes over this state.
    gate = _git(repo, "diff", "--quiet", "--", ".", ":(exclude)tasks/index.yml", check=False)
    assert gate.returncode == 0


def test_another_staged_file_is_left_staged_and_out_of_the_commit(repo):
    (repo / "foreign.txt").write_text("someone else's\n")
    _git(repo, "add", "foreign.txt")
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 0, r.stderr
    files = _git(repo, "show", "--name-only", "--format=", "HEAD").stdout.split()
    assert "foreign.txt" not in files
    assert _git(repo, "status", "--porcelain", "--", "foreign.txt").stdout == "A  foreign.txt\n"


def test_a_body_edited_earlier_in_the_close_is_archived_with_the_edit(repo):
    (repo / "tasks" / "open" / "TECH-0001.md").write_text("# TECH-0001\n\nedited in close\n")
    assert _close(repo, "--merge-target", "main", "TECH-0001").returncode == 0
    assert "edited in close" in _git(repo, "show", "HEAD:tasks/archive/TECH-0001.md").stdout


def test_a_rerun_after_the_commit_commits_nothing(repo):
    assert _close(repo, "--merge-target", "main", "TECH-0001").returncode == 0
    head = _git(repo, "rev-parse", "HEAD").stdout
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 0, r.stderr
    assert _row(r.stdout, "INDEX_COMMIT") == "(none: main already holds every flip)"
    assert _git(repo, "rev-parse", "HEAD").stdout == head


def test_a_failed_commit_commits_nothing_and_a_rerun_commits_it(repo):
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho HOOK-REFUSES\nexit 1\n")
    hook.chmod(0o755)
    head = _git(repo, "rev-parse", "HEAD").stdout
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 1
    assert "HOOK-REFUSES" in r.stderr and "nothing was committed" in r.stderr
    assert _row(r.stdout, "INDEX_COMMIT") is None
    assert _git(repo, "rev-parse", "HEAD").stdout == head
    assert not list((repo / ".git").glob("sysop-close-index.*"))
    hook.unlink()
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 0, r.stderr
    assert _status_at(repo, "HEAD", "TECH-0001") == "done"
    assert "tasks/archive/TECH-0001.md" in _tree(repo)
    assert "tasks/open/TECH-0001.md" not in _tree(repo)
    assert _git(repo, "status", "--porcelain", "--", "tasks/").stdout == ""


def test_a_tree_the_validator_rejects_is_not_committed(repo):
    # TECH-0002 is in_progress at HEAD with no lock: the committed tree would fail Invariant 9.
    _flip_on_disk(repo, "TECH-0002", "in_progress")
    _git(repo, "commit", "-qam", "claim without a lock")
    head = _git(repo, "rev-parse", "HEAD").stdout
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 1
    assert "validate_tasks.py exited" in r.stderr and "nothing was committed" in r.stderr
    assert _git(repo, "rev-parse", "HEAD").stdout == head


@pytest.mark.parametrize("move", ["branch", "detach"])
def test_a_checkout_not_on_the_merge_target_changes_nothing(repo, move):
    if move == "branch":
        _git(repo, "checkout", "-q", "-b", "other")
    else:
        _git(repo, "checkout", "-q", "--detach")
    before = (repo / "tasks" / "index.yml").read_bytes()
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 1 and "Nothing was changed" in r.stderr, r.stderr
    assert (repo / "tasks" / "index.yml").read_bytes() == before
    assert _git(repo, "status", "--porcelain", "--", "tasks/").stdout == ""
    assert (repo / "sysop" / "runtime" / "locks" / "TECH-0001.lock").exists()


def test_a_merge_in_progress_changes_nothing(repo):
    (repo / ".git" / "MERGE_HEAD").write_text(_git(repo, "rev-parse", "HEAD").stdout)
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 1 and "MERGE_HEAD" in r.stderr, r.stderr
    assert _disk_status(repo, "TECH-0001") == "in_progress"


def test_an_id_head_does_not_hold_changes_nothing(repo):
    p = repo / "tasks" / "index.yml"
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    data["tasks"].append(_task("TECH-0003", "in_progress", body=False))
    p.write_text(_dump(data))
    r = _close(repo, "--merge-target", "main", "TECH-0003")
    assert r.returncode == 1 and "TECH-0003" in r.stderr and "Nothing was changed" in r.stderr
    assert _disk_status(repo, "TECH-0003") == "in_progress"


def test_under_pr_the_commit_lands_on_the_integration_branch(repo):
    main_sha = _git(repo, "rev-parse", "main").stdout
    _git(repo, "checkout", "-q", "-b", "merge/review-close-x", "refs/heads/main")
    r = _close(repo, "--merge-target", "merge/review-close-x", "TECH-0001")
    assert r.returncode == 0, r.stderr
    assert _git(repo, "rev-parse", "main").stdout == main_sha
    assert _status_at(repo, "merge/review-close-x", "TECH-0001") == "done"


def test_without_the_flag_it_stages_and_does_not_commit(repo):
    """An older skill copy passes no --merge-target, and its item 7 commits the staged flip."""
    head = _git(repo, "rev-parse", "HEAD").stdout
    r = _close(repo, "TECH-0001")
    assert r.returncode == 0, r.stderr
    assert _row(r.stdout, "INDEX_COMMIT") is None
    assert _git(repo, "rev-parse", "HEAD").stdout == head
    staged = _git(repo, "diff", "--cached", "--name-status", "-M").stdout
    assert "tasks/index.yml" in staged and "R100" in staged


@pytest.mark.parametrize("bad", [[""], ["-x"], ["<merge target>"]])
def test_a_merge_target_that_is_not_a_branch_name_is_refused(repo, bad):
    r = _close(repo, "--merge-target", *bad, "TECH-0001")
    assert r.returncode != 0
    assert _disk_status(repo, "TECH-0001") == "in_progress"


def _step4c():
    text = text_of(SKILL)
    return text[text.index("### 4c. "):text.index("### 4d. ")]


def test_step_4c_passes_the_merge_target_and_its_clean_check_leaves_the_index_out():
    s = _step4c()
    assert 'python3 sysop/scripts/close_index.py --merge-target "<merge target>" "<roadmap id>"' in s
    assert "close_index.py --keep-locks --merge-target \"<merge target>\"" in s
    assert "git diff --quiet -- . ':(exclude)tasks/index.yml' && git diff --cached --quiet" in s
    # The old check reads the index flip in item 7's commit, where it no longer is.
    assert "git show --stat HEAD | grep -q 'tasks/index.yml'" not in s
    assert "INDEX_COMMIT:" in s


def test_a_rerun_on_a_later_day_keeps_the_completed_date(repo):
    assert _close(repo, "--merge-target", "main", "TECH-0001").returncode == 0
    p = repo / "tasks" / "index.yml"
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    next(t for t in data["tasks"] if t["id"] == "TECH-0001")["completed_date"] = "2001-01-01"
    p.write_text(_dump(data))
    _git(repo, "commit", "-qam", "an earlier close's date")
    head = _git(repo, "rev-parse", "HEAD").stdout
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 0, r.stderr
    assert _git(repo, "rev-parse", "HEAD").stdout == head
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    assert next(t for t in data["tasks"] if t["id"] == "TECH-0001")["completed_date"] == "2001-01-01"


def _stub_validator(repo, shell):
    """Replace the fixture's validator with a stub that runs `shell` and passes: the one point
    between the script's read of HEAD and its commit where a test can move HEAD."""
    stub = repo / "sysop" / "scripts" / "validate_tasks.py"
    stub.write_text("import subprocess, sys\n"
                    f"subprocess.run({shell!r}, shell=True, check=True, cwd={str(repo)!r})\n"
                    "sys.exit(0)\n")


def test_a_commit_landed_since_the_read_is_not_reverted(repo):
    """The commit's tree is HEAD's plus this close's paths: on a HEAD another writer moved,
    committing it would revert that writer's commit."""
    _stub_validator(repo, "git commit -q --allow-empty -m 'another writer'")
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 1 and "HEAD moved since this run read it" in r.stderr, r.stderr
    assert _git(repo, "log", "-1", "--format=%s").stdout.strip() == "another writer"


def test_a_checkout_moved_before_the_commit_is_refused(repo):
    _stub_validator(repo, "git checkout -q -b elsewhere")
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 1 and "moved to elsewhere" in r.stderr, r.stderr
    assert _git(repo, "log", "-1", "--format=%s", "elsewhere").stdout.strip() == "init"


def test_a_branch_that_moved_past_the_commit_is_reported(repo):
    """Checked, not assumed: the branch must sit on a commit whose parent is the HEAD read."""
    hook = repo / ".git" / "hooks" / "post-commit"
    hook.write_text('#!/bin/sh\n[ -n "$INNER" ] && exit 0\nINNER=1 git commit -q --allow-empty '
                    '-m after\n')
    hook.chmod(0o755)
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 1 and "reconcile" in r.stderr, r.stderr


def test_a_failed_commit_leaves_a_claims_flip_unstaged(repo):
    """Nothing the disk copy carries for another writer is staged on the way to the commit, so
    a later commit of what is staged cannot take it either."""
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    _flip_on_disk(repo, "TECH-0002", "in_progress")
    assert _close(repo, "--merge-target", "main", "TECH-0001").returncode == 1
    assert _git(repo, "diff", "--cached", "--", "tasks/index.yml").stdout == ""


@needs_interpreter
def test_a_rerun_commits_the_move_a_claim_left_out(repo):
    """A failed commit releases the mutex with the flips written and the moves staged; a commit
    of the index alone then lands the flip without the move. The re-run must commit the move,
    not report that the branch already holds every flip.

    Since Phase 526 (`Q-804`) a claim's `--commit-claim` no longer makes that commit: it commits
    HEAD's index with only its own flip, so the close's flip stays out (asserted first). The
    state still arises from an older `claim_task.sh` or a person's `git add` + commit, which
    this test makes by hand."""
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    assert _close(repo, "--merge-target", "main", "TECH-0001").returncode == 1
    hook.unlink()
    (repo / "sysop" / "runtime" / "locks" / "TECH-0002.lock").write_text("branch: feat2\n")
    c = subprocess.run(["bash", "sysop/scripts/claim_task.sh", "--commit-claim", "TECH-0002"],
                       cwd=repo, capture_output=True, text=True, env=_env(), timeout=120)
    assert c.returncode == 0, c.stderr
    assert _status_at(repo, "HEAD", "TECH-0002") == "in_progress"
    assert _status_at(repo, "HEAD", "TECH-0001") == "in_progress", "the claim took the close's flip"
    _git(repo, "add", "tasks/index.yml")
    _git(repo, "commit", "-qm", "an older claim's whole-index commit", "--", "tasks/index.yml")
    assert _status_at(repo, "HEAD", "TECH-0001") == "done"
    assert "tasks/open/TECH-0001.md" in _git(repo, "ls-tree", "-r", "--name-only", "HEAD").stdout
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 0 and "INDEX_COMMIT: (none" not in r.stdout, r.stdout + r.stderr
    tree = _git(repo, "ls-tree", "-r", "--name-only", "HEAD").stdout
    assert "tasks/archive/TECH-0001.md" in tree and "tasks/open/TECH-0001.md" not in tree


def test_a_filtered_index_is_read_and_stored_through_its_filters(repo):
    """A clean/smudge filter on the index: the raw blob is not YAML, so a raw read refused
    every close. The commit reads HEAD's copy smudged and stores it cleaned."""
    tr = "tr 'A-Za-z' 'N-ZA-Mn-za-m'"
    _git(repo, "config", "filter.rot.clean", tr)
    _git(repo, "config", "filter.rot.smudge", tr)
    (repo / ".gitattributes").write_text("tasks/index.yml filter=rot\n")
    # `--renormalize`: a plain `add` of an unchanged file re-cleans it only when git reads it
    # as racily clean (its mtime against the index's), so under load the blob stayed plain YAML
    # and the precondition below failed (Phase 525's suite and its round, lens B).
    _git(repo, "add", ".gitattributes")
    _git(repo, "add", "--renormalize", "tasks/index.yml")
    _git(repo, "commit", "-qm", "rot")
    raw = _git(repo, "cat-file", "blob", "HEAD:tasks/index.yml").stdout
    assert "status: open" not in raw  # the filter is live: the stored blob is not plain YAML
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 0, r.stderr
    smudged = _git(repo, "cat-file", "--filters", "HEAD:tasks/index.yml").stdout
    entry = next(t for t in yaml.safe_load(smudged)["tasks"] if t["id"] == "TECH-0001")
    assert entry["status"] == "done"


def test_the_moved_body_keeps_heads_mode_not_the_disks(repo):
    _git(repo, "config", "core.fileMode", "false")
    (repo / "tasks" / "open" / "TECH-0001.md").chmod(0o755)
    assert _close(repo, "--merge-target", "main", "TECH-0001").returncode == 0
    mode = _git(repo, "ls-tree", "HEAD", "--", "tasks/archive/TECH-0001.md").stdout.split()[0]
    assert mode == "100644"


def test_a_later_day_rerun_after_a_failed_commit_commits_the_disks_date(repo):
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    assert _close(repo, "--merge-target", "main", "TECH-0001").returncode == 1
    hook.unlink()
    p = repo / "tasks" / "index.yml"
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    next(t for t in data["tasks"] if t["id"] == "TECH-0001")["completed_date"] = "2026-01-02"
    p.write_text(_dump(data))
    assert _close(repo, "--merge-target", "main", "TECH-0001").returncode == 0
    head = yaml.safe_load(_git(repo, "show", "HEAD:tasks/index.yml").stdout)
    assert str(next(t for t in head["tasks"] if t["id"] == "TECH-0001")["completed_date"]) \
        == "2026-01-02"


def test_a_symlinked_index_is_refused_as_a_link(repo):
    (repo / "data").mkdir()
    _git(repo, "mv", "tasks/index.yml", "data/index.yml")
    (repo / "tasks" / "index.yml").symlink_to("../data/index.yml")
    _git(repo, "add", "tasks/index.yml")
    _git(repo, "commit", "-qm", "link")
    r = _close(repo, "--merge-target", "main", "TECH-0001")
    assert r.returncode == 1 and "symbolic link" in r.stderr, r.stderr
