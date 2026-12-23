"""`claim_task.sh`'s claim and release commits are built from HEAD (`Q-804`, Phase 526).

`--commit-claim` committed the disk copy of `tasks/index.yml` (`git add` it, then a pathspec
commit), and `/claim-task` Steps 7d and 7f step 4 committed a release with
`git add tasks/index.yml && git commit`. The disk copy can hold another writer's uncommitted
edit: a second claim's Step 4a flip, or an entry a close filed with `/add-task`. Each landed
under this claim's subject; the release commit also took anything else staged. Measured on
the pre-phase script before the fix: both shapes rode `--commit-claim`, and the release
commit took another claim's flip and a foreign staged file.

Both commits now go through `index_status_commit`: HEAD's index with only this task's status
changed, built in a temporary git index, with every other difference left on disk. These
cases run the shipped script in a scratch primary checkout.
"""

from __future__ import annotations

import os
import re
import subprocess

import yaml

from test_claim_commit_mutex import (  # noqa: F401  (`repo` is a fixture)
    REPO_ROOT, _build_repo, _git, _mutex, needs_interpreter, repo,
)

TID, OTHER = "TECH-0001", "TECH-0002"
SKILL = REPO_ROOT / "core/skills/claim-task/SKILL.md"
AUTO_BUILD = REPO_ROOT / "core/skills/auto-build/SKILL.md"
CLAIM_TASK = REPO_ROOT / "core/companion/scripts/claim_task.sh"


def _run(repo, *args, env=None):
    return subprocess.run(["bash", "sysop/scripts/claim_task.sh", *args], cwd=str(repo),
                          capture_output=True, text=True, env=env)


def _load(text):
    return {t["id"]: t for t in yaml.safe_load(text)["tasks"]}


def _disk(repo):
    return _load((repo / "tasks" / "index.yml").read_text())


def _at(repo, ref="HEAD"):
    return _load(_git(repo, "show", f"{ref}:tasks/index.yml").stdout)


def _set(repo, task_id, status):
    """Change one task's status on disk the way the writers do: a safe_dump round trip."""
    p = repo / "tasks" / "index.yml"
    d = yaml.safe_load(p.read_text())
    for t in d["tasks"]:
        if t["id"] == task_id:
            t["status"] = status
    p.write_text(yaml.safe_dump(d, sort_keys=False, default_flow_style=False,
                                allow_unicode=True, width=120))


def _file_entry(repo, task_id, status="open"):
    """What `/add-task` leaves: an uncommitted entry on disk and an untracked body."""
    p = repo / "tasks" / "index.yml"
    d = yaml.safe_load(p.read_text())
    d["tasks"].append(dict(id=task_id, title=f"task {task_id}", status=status, kind="tech",
                           effort=1, priority="medium"))
    p.write_text(yaml.safe_dump(d, sort_keys=False, default_flow_style=False,
                                allow_unicode=True, width=120))


def _claimed(repo):
    """TID claimed and committed, as Step 4d leaves it, with the lock gone (as `--release`
    leaves it) so `--commit-release` can run."""
    _set(repo, TID, "in_progress")
    _git(repo, "commit", "-qam", f"claim: mark {TID} as in-progress")


def _subject(repo):
    return _git(repo, "log", "-1", "--format=%s").stdout.strip()


def _files(repo):
    return _git(repo, "show", "--name-only", "--format=", "HEAD").stdout.split()


# ── --commit-claim ───────────────────────────────────────────────────────────


@needs_interpreter
class TestTheClaimCommitHoldsOnlyItsOwnFlip:
    def test_another_claims_unstaged_flip_stays_on_disk(self, repo):
        _set(repo, TID, "in_progress")
        _set(repo, OTHER, "in_progress")  # a second claim's Step 4a flip, uncommitted
        r = _run(repo, "--commit-claim", TID)
        assert r.returncode == 0, r.stdout + r.stderr
        assert _subject(repo) == f"claim: mark {TID} as in-progress"
        head = _at(repo)
        assert head[TID]["status"] == "in_progress"
        assert head[OTHER]["status"] == "open", "another claim's flip rode this claim's commit"
        assert _disk(repo)[OTHER]["status"] == "in_progress", "the other flip was lost"
        assert _git(repo, "diff", "--cached", "--name-only").stdout.strip() == ""

    def test_a_closes_filed_entry_stays_on_disk(self, repo):
        _set(repo, TID, "in_progress")
        _file_entry(repo, "TECH-0009")
        (repo / "tasks" / "open" / "TECH-0009.md").write_text("# 9\n")
        r = _run(repo, "--commit-claim", TID)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "TECH-0009" not in _at(repo)
        assert "TECH-0009" in _disk(repo)

    def test_with_no_other_writer_the_disk_text_is_committed_as_written(self, repo):
        _set(repo, TID, "in_progress")
        disk = (repo / "tasks" / "index.yml").read_bytes()
        r = _run(repo, "--commit-claim", TID)
        assert r.returncode == 0, r.stdout + r.stderr
        assert _git(repo, "show", "HEAD:tasks/index.yml").stdout.encode() == disk
        assert _git(repo, "status", "--porcelain").stdout.strip() == ""

    def test_a_crlf_index_is_committed_as_written(self, tmp_path):
        repo = _build_repo(tmp_path)
        p = repo / "tasks" / "index.yml"
        p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))
        _git(repo, "commit", "-qam", "crlf")
        p.write_bytes(p.read_bytes().replace(b"status: open", b"status: in_progress", 1))
        disk = p.read_bytes()
        r = _run(repo, "--commit-claim", TID)
        assert r.returncode == 0, r.stdout + r.stderr
        blob = subprocess.run(["git", "cat-file", "-p", "HEAD:tasks/index.yml"],
                              cwd=str(repo), capture_output=True).stdout
        assert blob == disk

    def test_an_entry_on_disk_only_is_claimed_with_its_entry(self, repo):
        """Filed with `/add-task` and claimed before any commit: HEAD has no entry to flip,
        so the disk's entry is appended, as the old whole-file commit carried it."""
        _file_entry(repo, "TECH-0003", status="in_progress")
        r = _run(repo, "--commit-claim", "TECH-0003")
        assert r.returncode == 0, r.stdout + r.stderr
        assert _at(repo)["TECH-0003"]["status"] == "in_progress"

    def test_a_staged_foreign_file_stays_staged_and_out(self, repo):
        _set(repo, TID, "in_progress")
        (repo / "unrelated.txt").write_text("someone's staged work\n")
        _git(repo, "add", "unrelated.txt")
        assert _run(repo, "--commit-claim", TID).returncode == 0
        assert _files(repo) == ["tasks/index.yml"]
        assert _git(repo, "diff", "--cached", "--name-only").stdout.split() == ["unrelated.txt"]

    def test_a_failed_commit_leaves_nothing_staged(self, repo):
        """Route 2 of `Q-804`: a failed `--commit-claim` used to leave its flip staged, and
        the close's next plain `git commit` took it. The commit is now built in a temporary
        index, so a hook refusal leaves git's index as it was."""
        _set(repo, TID, "in_progress")
        hook = repo / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        before = _git(repo, "rev-parse", "HEAD").stdout
        r = _run(repo, "--commit-claim", TID)
        assert r.returncode == 1, r.stdout + r.stderr
        assert "git commit exited 1" in r.stderr
        assert _git(repo, "rev-parse", "HEAD").stdout == before
        assert _git(repo, "diff", "--cached", "--name-only").stdout.strip() == ""

    def test_a_commit_landing_inside_git_commit_is_named_not_passed(self, repo, tmp_path):
        """Round lens A, M2: git reads HEAD again inside `git commit`, after the re-check, so a
        commit landing in that gap becomes the claim's parent and its tree undoes it. The
        parent is checked after the commit: the run stops and names the undone commit."""
        import shutil
        _set(repo, TID, "in_progress")
        real = shutil.which("git")
        shim = tmp_path / "shim"
        shim.mkdir()
        once = shim / "once"
        (repo / "other.txt").write_text("another writer\n")
        (shim / "git").write_text(
            "#!/bin/bash\n"
            f'if [[ "$1 $2" == "commit -q" && ! -e "{once}" ]]; then : > "{once}"; '
            f'env -u GIT_INDEX_FILE "{real}" -C "{repo}" add other.txt && '
            f'env -u GIT_INDEX_FILE "{real}" -C "{repo}" commit -qm "another writer" -- other.txt; fi\n'
            f'exec "{real}" "$@"\n')
        (shim / "git").chmod(0o755)
        r = _run(repo, "--commit-claim", TID, env=dict(os.environ, PATH=f"{shim}:{os.environ['PATH']}"))
        assert once.exists(), "the shim never fired"
        assert r.returncode == 1, r.stdout + r.stderr
        assert "a commit another writer made after" in r.stderr
        assert "Committed the claim" not in r.stdout
        assert _subject(repo) == f"claim: mark {TID} as in-progress"
        assert _git(repo, "log", "-1", "--format=%s", "HEAD^").stdout.strip() == "another writer"

    def test_hook_output_without_a_newline_does_not_hide_the_outcome(self, repo):
        """Round lens A, M1: the hooks' output shares the pipe the sentinel is read from, and
        `printf 'lint ok'` glued itself onto it, so a landed claim exited 1."""
        _set(repo, TID, "in_progress")
        hook = repo / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nprintf 'lint ok' >&2\nprintf 'more' \n")
        hook.chmod(0o755)
        r = _run(repo, "--commit-claim", TID)
        assert r.returncode == 0, r.stdout + r.stderr
        assert _subject(repo) == f"claim: mark {TID} as in-progress"
        assert "lint ok" in r.stderr

    def test_a_merge_in_progress_is_refused_not_concluded(self, repo):
        _set(repo, TID, "in_progress")
        _git(repo, "checkout", "-qb", "side")
        (repo / "a.txt").write_text("side\n")
        _git(repo, "add", "a.txt")
        _git(repo, "commit", "-qm", "side")
        _git(repo, "checkout", "-q", "main")
        (repo / "a.txt").write_text("main\n")
        _git(repo, "add", "a.txt")
        _git(repo, "commit", "-qm", "main")
        _git(repo, "merge", "side", check=False)
        assert _git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD",
                    check=False).returncode == 0, "fixture did not stop mid-merge"
        before = _git(repo, "rev-parse", "HEAD").stdout
        r = _run(repo, "--commit-claim", TID)
        assert r.returncode == 1, r.stdout + r.stderr
        assert "MERGE_HEAD exists" in r.stderr
        assert _git(repo, "rev-parse", "HEAD").stdout == before

    def test_a_commit_landing_after_the_read_is_not_reverted(self, repo, tmp_path):
        """The tree is HEAD's plus this path, read before the commit. A commit another writer
        lands on the branch in between would be undone by committing that tree on top of it,
        so the script re-reads HEAD just before `git commit` and refuses (the author-side
        battery's survivor M4). A `git` shim lands the other commit right after `read-tree`."""
        import shutil
        _set(repo, TID, "in_progress")
        real = shutil.which("git")
        shim = tmp_path / "shim"
        shim.mkdir()
        once = shim / "once"
        (repo / "other.txt").write_text("another writer\n")
        (shim / "git").write_text(
            "#!/bin/bash\n"
            f'"{real}" "$@"; rc=$?\n'
            f'case " $* " in *" read-tree "*) if [[ ! -e "{once}" ]]; then : > "{once}"; '
            f'env -u GIT_INDEX_FILE "{real}" -C "{repo}" add other.txt && '
            f'env -u GIT_INDEX_FILE "{real}" -C "{repo}" commit -qm "another writer" -- other.txt; fi ;; esac\n'
            "exit $rc\n")
        (shim / "git").chmod(0o755)
        r = _run(repo, "--commit-claim", TID, env=dict(os.environ, PATH=f"{shim}:{os.environ['PATH']}"))
        assert once.exists(), "the shim never fired"
        assert r.returncode == 1, r.stdout + r.stderr
        assert "HEAD moved since this run read it" in r.stderr
        assert _subject(repo) == "another writer"
        assert "other.txt" in _files(repo)
        assert _git(repo, "diff", "--cached", "--name-only").stdout.strip() == ""


# ── --commit-release ─────────────────────────────────────────────────────────


@needs_interpreter
class TestTheReleaseCommit:
    def test_it_commits_only_this_release(self, repo):
        _claimed(repo)
        _set(repo, TID, "open")              # what `--release` leaves on disk
        _set(repo, OTHER, "in_progress")     # another claim's Step 4a flip
        (repo / "review_tasks.md").write_text("staged by someone\n")
        _git(repo, "add", "review_tasks.md")
        r = _run(repo, "--commit-release", TID)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "Committed the release of TECH-0001 on main" in r.stdout
        assert _subject(repo) == f"chore: release {TID}"
        assert _files(repo) == ["tasks/index.yml"]
        head = _at(repo)
        assert head[TID]["status"] == "open"
        assert head[OTHER]["status"] == "open"
        assert _disk(repo)[OTHER]["status"] == "in_progress"
        assert _git(repo, "diff", "--cached", "--name-only").stdout.split() == ["review_tasks.md"]

    def test_a_second_run_is_a_no_op(self, repo):
        _claimed(repo)
        _set(repo, TID, "open")
        assert _run(repo, "--commit-release", TID).returncode == 0
        before = _git(repo, "rev-parse", "HEAD").stdout
        r = _run(repo, "--commit-release", TID)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "nothing to commit" in r.stdout
        assert _git(repo, "rev-parse", "HEAD").stdout == before

    def test_nothing_to_commit_on_another_branch_is_not_a_release(self, repo, tmp_path):
        """Round lens A, M4: HEAD moved (forced) to a branch reading the task `open` read as
        "nothing to commit" with exit 0 while the default branch still held the claim."""
        import shutil
        _claimed(repo)
        _git(repo, "branch", "other", "HEAD~1")
        _set(repo, TID, "open")
        real = shutil.which("git")
        shim = tmp_path / "shim"
        shim.mkdir()
        once = shim / "once"
        (shim / "git").write_text(
            "#!/bin/bash\n"
            f'if [[ "$*" == *"MERGE_HEAD"* && ! -e "{once}" ]]; then : > "{once}"; '
            f'"{real}" -C "{repo}" checkout -qf other; fi\n'
            f'exec "{real}" "$@"\n')
        (shim / "git").chmod(0o755)
        r = _run(repo, "--commit-release", TID, env=dict(os.environ, PATH=f"{shim}:{os.environ['PATH']}"))
        assert once.exists(), "the shim never fired"
        assert r.returncode == 1, r.stdout + r.stderr
        assert "does not read as released" in r.stderr
        assert _at(repo, "main")[TID]["status"] == "in_progress"

    def test_a_task_head_reads_done_is_not_reopened(self, repo):
        """Round lens A, battery M7: the release changes `in_progress` to `open` only; a HEAD
        reading `done` (a close landed) is refused, not committed back to `open`."""
        _set(repo, TID, "done")
        _git(repo, "commit", "-qam", f"close {TID}")
        _set(repo, TID, "open")
        before = _git(repo, "rev-parse", "HEAD").stdout
        r = _run(repo, "--commit-release", TID)
        assert r.returncode == 1, r.stdout + r.stderr
        assert "which this commit does not change" in r.stderr
        assert _git(repo, "rev-parse", "HEAD").stdout == before

    def test_a_task_twice_in_head_is_refused(self, repo):
        """Round lens A, battery M9: an id twice in HEAD's index names no one entry to change."""
        _claimed(repo)
        p = repo / "tasks" / "index.yml"
        d = yaml.safe_load(p.read_text())
        d["tasks"].append(dict(next(t for t in d["tasks"] if t["id"] == TID)))
        p.write_text(yaml.safe_dump(d, sort_keys=False))
        _git(repo, "commit", "-qam", "dup")
        d["tasks"] = [t for t in d["tasks"] if t["id"] != TID] + [dict(d["tasks"][-1], status="open")]
        p.write_text(yaml.safe_dump(d, sort_keys=False))
        before = _git(repo, "rev-parse", "HEAD").stdout
        r = _run(repo, "--commit-release", TID)
        assert r.returncode == 1, r.stdout + r.stderr
        assert "more than once in HEAD's" in r.stderr
        assert _git(repo, "rev-parse", "HEAD").stdout == before

    def test_a_lock_still_present_is_refused(self, repo):
        _claimed(repo)
        _set(repo, TID, "open")
        lock = repo / "sysop" / "runtime" / "locks" / f"{TID}.lock"
        lock.parent.mkdir(parents=True)
        lock.write_text("branch: x\n")
        before = _git(repo, "rev-parse", "HEAD").stdout
        r = _run(repo, "--commit-release", TID)
        assert r.returncode == 1
        assert "still has a lock" in r.stderr and "--release" in r.stderr
        assert _git(repo, "rev-parse", "HEAD").stdout == before

    def test_a_task_the_disk_does_not_read_open_is_refused(self, repo):
        _claimed(repo)
        r = _run(repo, "--commit-release", TID)
        assert r.returncode == 1
        assert "reads TECH-0001 as 'in_progress', not 'open'" in r.stderr

    def test_off_the_default_branch_is_refused(self, repo):
        _claimed(repo)
        _set(repo, TID, "open")
        _git(repo, "checkout", "-qb", "integration")
        r = _run(repo, "--commit-release", TID)
        assert r.returncode == 1
        assert "not 'main'" in r.stderr
        assert _subject(repo) == f"claim: mark {TID} as in-progress"

    def test_a_held_mutex_refuses(self, repo):
        _claimed(repo)
        _set(repo, TID, "open")
        m = _mutex(repo)
        m.parent.mkdir(parents=True, exist_ok=True)
        m.write_text("holder_pid: 999999\nholder: someone\nwhat: a test\n")
        before = _git(repo, "rev-parse", "HEAD").stdout
        r = _run(repo, "--commit-release", TID,
                 env={**os.environ, "SYSOP_TRACKER_LOCK_WAIT": "1"})
        assert r.returncode != 0
        assert _git(repo, "rev-parse", "HEAD").stdout == before

    def test_a_batch_and_a_trailing_flag_are_refused(self, repo):
        r = _run(repo, "--commit-release", "BATCH-3")
        assert r.returncode == 1 and "batch_work.sh --release 3" in r.stderr
        r = _run(repo, "--commit-release", TID, "--force")
        assert r.returncode == 1 and "Flags must come before" in r.stderr

    def test_release_then_commit_release_is_the_whole_un_claim(self, repo):
        """End to end: claim with a lock, release, then the printed next step."""
        r = _run(repo, "--lock", TID, "feat/tech-0001")
        assert r.returncode == 0, r.stdout + r.stderr
        assert _run(repo, "--commit-claim", TID).returncode == 0
        r = _run(repo, "--release", TID)
        assert r.returncode == 0, r.stdout + r.stderr
        assert f"bash sysop/scripts/claim_task.sh --commit-release {TID}" in r.stdout
        assert "git add tasks/index.yml" not in r.stdout
        r = _run(repo, "--commit-release", TID)
        assert r.returncode == 0, r.stdout + r.stderr
        assert _at(repo)[TID]["status"] == "open"
        assert _git(repo, "status", "--porcelain", "--untracked-files=no").stdout.strip() == ""


# ── The skill text ───────────────────────────────────────────────────────────


def _fences(text):
    return re.findall(r"```bash\n(.*?)```", text, re.S)


def test_the_release_commits_run_the_script():
    """Steps 7d and 7f step 4 commit the release through `--commit-release`, never by
    staging the index by hand."""
    text = SKILL.read_text(encoding="utf-8")
    code = "\n".join(_fences(text))
    assert code.count("bash sysop/scripts/claim_task.sh --commit-release <CLAIM_ID>") == 2
    assert "git add tasks/index.yml" not in code
    assert 'git commit -m "chore: release' not in code


def test_the_plan_commit_names_its_one_path():
    """7f step 2's commit names the body, so a staged edit elsewhere stays out (`Q-804` (e));
    the pathspec form also refuses mid-merge, where a plain commit concludes the merge."""
    code = "\n".join(_fences(SKILL.read_text(encoding="utf-8")))
    assert ('git add "<BODY_PATH_AS_RESOLVED>" && git commit -m "plan: record reviewed plan '
            'for <CLAIM_ID>" -- "<BODY_PATH_AS_RESOLVED>"') in code


def test_no_shipped_hint_stages_the_whole_index():
    """The printed next steps: a line a person copies. Comments may name the old form."""
    for path in (CLAIM_TASK, REPO_ROOT / "core/companion/scripts/clear_user_action.py"):
        printed = [ln for ln in path.read_text(encoding="utf-8").splitlines()
                   if re.match(r"\s*(echo|print)\b", ln.strip()) or "print(f" in ln]
        assert printed, f"found no printed line in {path}: the guard reads nothing"
        assert not [ln for ln in printed if "git add tasks/index.yml" in ln], path
