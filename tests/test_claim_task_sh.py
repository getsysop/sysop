"""Integration tests for core/companion/scripts/claim_task.sh (Phase 84).

`claim_task.sh` creates an isolated workspace (worktree / branch / clone) for a
task and optionally writes a `sysop/runtime/locks/<TASK_ID>.lock`. These tests drive the
real script against scratch git repos and lock: the arg/flag guards (which fire
before the git check), the already-locked refusal (never overwrite a live
lock), the lock-body schema (a populated `expires:` — the anti-malformed-lock
invariant), the `--branch` and default worktree happy paths, and the Phase-32
canonical-lock-location invariant (a lock created from inside a worktree lands
under the *main* repo's `sysop/runtime/locks/`, resolved via `git rev-parse --git-common-dir`).
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "core/companion/scripts/claim_task.sh"
VALIDATE = REPO_ROOT / "core/companion/scripts/validate_tasks.py"


# Isolate from a contributor's global/system git config. This is load-bearing
# for test_worktree_claim_does_not_rearm_the_main_repo_hooks, not hygiene: with
# a global `core.hooksPath` set, a restored #202 auto-arm would hit
# install_hooks.sh's skip branch, write nothing, and leave the sentinel intact —
# so the regression test would pass with the bug fully present. The equivalent
# slip in test_install_hooks_sh.py merely reddens the suite; here it goes
# silently green, which is the worse direction. GDP — the reporter of #202 —
# runs with core.hooksPath configured, so this is the reporter's own machine.
_GIT_ISOLATION = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=str(cwd), check=True, capture_output=True,
                   env={**os.environ, **_GIT_ISOLATION})


def _repo(root, commit=True):
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-c", "init.defaultBranch=main", "init", "-q", str(root)],
                   check=True, capture_output=True)
    _git(root, "config", "user.email", "test@test")
    _git(root, "config", "user.name", "test")
    _git(root, "config", "commit.gpgsign", "false")  # ignore a contributor's global signing
    if commit:
        (root / "README.md").write_text("# seed\n")
        _git(root, "add", "-A")
        _git(root, "commit", "-qm", "seed")
    return root


def _git_out(cwd, *args):
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True,
                          env={**os.environ, **_GIT_ISOLATION}).stdout.strip()


def _run(cwd, *args, env=None):
    e = dict(os.environ)
    e.update(_GIT_ISOLATION)
    if env:
        e.update(env)
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        cwd=str(cwd), capture_output=True, text=True, env=e,
    )


def _py3_bin(tmp_path):
    """A bin dir whose `python3` is this test's interpreter — guaranteed PyYAML.

    `claim_task.sh --release` invokes bare `python3` for the index.yml flip; the
    system `python3` on PATH may or may not carry PyYAML, so we pin it to
    `sys.executable` (the pytest interpreter, which has PyYAML — the rest of the
    suite needs it) to make the happy-path flip deterministic across machines.
    """
    b = tmp_path / "pybin"
    b.mkdir(exist_ok=True)
    shim = b / "python3"
    shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    shim.chmod(0o755)
    return b


def _no_yaml_py3_bin(tmp_path):
    """A bin dir whose `python3` always fails — forces the pre-flight degradation
    (the `python3 -c "import yaml"` probe returns non-zero).

    Note what this models after Phase 182: the repos built here carry no venv,
    so this is a host where *nothing* can import yaml — still the fail-closed
    case. A venv-only host is no longer, and is covered in
    tests/test_claim_task_venv_python.py with a faithful yaml-less interpreter
    (this shim cannot distinguish a gate that probes from one that merely runs).
    """
    b = tmp_path / "pybad"
    b.mkdir(exist_ok=True)
    shim = b / "python3"
    shim.write_text("#!/bin/sh\nexit 1\n")
    shim.chmod(0o755)
    return b


def _path_env(py_bin):
    """PATH with *py_bin* prepended so the subprocess `python3` resolves there."""
    return {"PATH": f"{py_bin}:{os.environ['PATH']}"}


# A schema-valid single-task index whose only task is in_progress — round-trips
# to a *validator-consistent* open state after --release (no lock/status desync).
_VALID_INDEX_INPROGRESS = """\
schema_version: 1

phases:
  - number: 1
    title: "Active phase"
    status: in_progress
    current_focus: true

tasks:
  - id: FEAT-LOCKED
    title: "Task currently in progress"
    phase: 1
    status: in_progress
    effort: Medium
    user_action: false
    depends_on: []
    surfaced_by: []
    body: tasks/open/FEAT-LOCKED.md
"""


class TestRelease:
    """`--release` reverses a claim: worktree removal + index.yml status flip
    (in_progress → open, PyYAML round-trip) + lock release, ordered so any early
    exit leaves a validator-consistent state."""

    def _setup_claimed(self, tmp_path, status="in_progress"):
        """A repo with FEAT-X claimed: index at *status*, plus a real lock +
        worktree from the claim script (which is pure bash — needs no python)."""
        repo = _repo(tmp_path / "repo")
        tasks = repo / "tasks"
        tasks.mkdir()
        (tasks / "index.yml").write_text(
            "schema_version: 1\ntasks:\n"
            f"  - id: FEAT-X\n    status: {status}\n",
            encoding="utf-8",
        )
        r = _run(repo, "--lock", "FEAT-X", "feat/x", env={"WORKTREE_PREFIX": "wt"})
        assert r.returncode == 0, r.stderr
        assert (tmp_path / "wt-feat-x").is_dir()
        assert (repo / "sysop/runtime/locks" / "FEAT-X.lock").is_file()
        return repo

    def test_full_reversal(self, tmp_path):
        py = _py3_bin(tmp_path)
        repo = self._setup_claimed(tmp_path)
        wt = tmp_path / "wt-feat-x"
        r = _run(repo, "--release", "FEAT-X", env=_path_env(py))
        assert r.returncode == 0, r.stderr + r.stdout
        assert not wt.exists(), "worktree not removed"
        assert not (repo / "sysop/runtime/locks" / "FEAT-X.lock").exists(), "lock not removed"
        idx = (repo / "tasks" / "index.yml").read_text()
        assert "status: open" in idx
        assert "in_progress" not in idx
        # Branch is kept by default (a claim leaves it; so does un-claim).
        _git(repo, "show-ref", "--verify", "refs/heads/feat/x")

    def test_delete_branch_flag(self, tmp_path):
        py = _py3_bin(tmp_path)
        repo = self._setup_claimed(tmp_path)
        r = _run(repo, "--release", "--delete-branch", "FEAT-X", env=_path_env(py))
        assert r.returncode == 0, r.stderr
        got = subprocess.run(["git", "show-ref", "--verify", "refs/heads/feat/x"],
                             cwd=str(repo), capture_output=True)
        assert got.returncode != 0, "branch should be deleted with --delete-branch"

    def test_delete_branch_keeps_the_checked_out_branch_past_a_same_named_tag(self, tmp_path):
        """`Q-686`: `--abbrev-ref HEAD` prints `heads/feat/x` under a tag `feat/x`, so the
        current-branch guard missed the branch HEAD stands on and `branch -D` was attempted."""
        py = _py3_bin(tmp_path)
        repo = _repo(tmp_path / "repo")
        tasks = repo / "tasks"
        tasks.mkdir()
        (tasks / "index.yml").write_text(
            "schema_version: 1\ntasks:\n  - id: FEAT-X\n    status: in_progress\n", encoding="utf-8")
        _git(repo, "branch", "feat/x")
        assert _run(repo, "--lock", "FEAT-X", "feat/x").returncode == 0
        _git(repo, "worktree", "remove", str(tmp_path / "repo-feat-x"))
        _git(repo, "tag", "feat/x", "main")
        _git(repo, "checkout", "-q", "feat/x")
        r = _run(repo, "--release", "--delete-branch", "FEAT-X", env=_path_env(py))
        assert "is the current branch — not deleting it" in r.stdout, r.stdout + r.stderr
        _git(repo, "show-ref", "--verify", "refs/heads/feat/x")

    def test_unlocked_task_refuses_and_mutates_nothing(self, tmp_path):
        repo = _repo(tmp_path / "repo")
        tasks = repo / "tasks"
        tasks.mkdir()
        (tasks / "index.yml").write_text(
            "schema_version: 1\ntasks:\n  - id: FEAT-X\n    status: open\n")
        # No lock exists → refuses before any python (no PATH shim needed).
        r = _run(repo, "--release", "FEAT-X")
        assert r.returncode == 1
        assert "not locked" in r.stderr
        assert "status: open" in (tasks / "index.yml").read_text()

    def test_never_removes_main_worktree(self, tmp_path):
        # Crown-jewel safety (mirrors cleanup_worktrees.sh, Phase 84): a lock
        # whose recorded workspace IS the main repo must not delete it — but the
        # lock + status are still cleaned up.
        py = _py3_bin(tmp_path)
        repo = _repo(tmp_path / "repo")
        tasks = repo / "tasks"
        tasks.mkdir()
        (tasks / "index.yml").write_text(
            "schema_version: 1\ntasks:\n  - id: FEAT-X\n    status: in_progress\n")
        locks = repo / "sysop/runtime/locks"
        locks.mkdir(parents=True)
        (locks / "FEAT-X.lock").write_text(
            f"task_id: FEAT-X\nstatus: in_progress\nbranch: feat/x\nworkspace: {repo}\n")
        r = _run(repo, "--release", "FEAT-X", env=_path_env(py))
        assert r.returncode == 0, r.stderr
        assert "refusing to remove" in r.stdout
        assert (repo / "README.md").exists(), "main worktree was damaged"
        assert not (locks / "FEAT-X.lock").exists(), "lock should still be released"
        assert "status: open" in (tasks / "index.yml").read_text()

    def test_dirty_worktree_aborts_intact_then_force_succeeds(self, tmp_path):
        py = _py3_bin(tmp_path)
        repo = self._setup_claimed(tmp_path)
        wt = tmp_path / "wt-feat-x"
        (wt / "README.md").write_text("uncommitted change\n")  # dirty a tracked file
        # Without --force: git refuses; the whole claim must survive untouched.
        r = _run(repo, "--release", "FEAT-X", env=_path_env(py))
        assert r.returncode == 1
        assert wt.is_dir(), "worktree removed despite dirty state"
        assert (repo / "sysop/runtime/locks" / "FEAT-X.lock").is_file(), "lock cleared on abort"
        assert "status: in_progress" in (repo / "tasks" / "index.yml").read_text()
        # With --force: the reversal completes.
        r2 = _run(repo, "--release", "--force", "FEAT-X", env=_path_env(py))
        assert r2.returncode == 0, r2.stderr
        assert not wt.exists()
        assert not (repo / "sysop/runtime/locks" / "FEAT-X.lock").exists()
        assert "status: open" in (repo / "tasks" / "index.yml").read_text()

    def test_refuses_when_run_from_inside_the_worktree(self, tmp_path):
        py = _py3_bin(tmp_path)
        repo = self._setup_claimed(tmp_path)
        wt = tmp_path / "wt-feat-x"
        r = _run(wt, "--release", "FEAT-X", env=_path_env(py))  # cwd = the worktree
        assert r.returncode == 1
        assert "inside the worktree" in r.stderr
        assert wt.is_dir(), "worktree removed from under the caller"
        assert (repo / "sysop/runtime/locks" / "FEAT-X.lock").is_file()
        assert "status: in_progress" in (repo / "tasks" / "index.yml").read_text()

    def test_no_pyyaml_anywhere_degrades_without_mutating(self, tmp_path):
        # index.yml present, PATH python3 can't import yaml, AND there is no
        # project venv to fall back to → print the manual reversal and touch
        # nothing (removing the lock alone would desync).
        #
        # Phase 182 narrowed this contract rather than retiring it: fail-closed
        # is still right when NO interpreter has PyYAML. What stopped counting
        # as that case is a venv-only host, which the sibling below covers.
        repo = self._setup_claimed(tmp_path)
        assert not (repo / ".venv").exists(), "fixture invalid: repo has a venv"
        wt = tmp_path / "wt-feat-x"
        bad = _no_yaml_py3_bin(tmp_path)
        r = _run(repo, "--release", "FEAT-X", env=_path_env(bad))
        assert r.returncode == 1
        assert "PyYAML" in r.stderr
        assert wt.is_dir()
        assert (repo / "sysop/runtime/locks" / "FEAT-X.lock").is_file()
        assert "status: in_progress" in (repo / "tasks" / "index.yml").read_text()

    def test_venv_pyyaml_is_found_so_the_release_completes(self, tmp_path):
        """The sibling: same yaml-less PATH, but the project venv can. Phase 165
        documented "activate the venv and re-run" as the remedy here; upstream
        #321 is the demand event that overturned it."""
        repo = self._setup_claimed(tmp_path)
        venv_bin = repo / ".venv" / "bin"
        venv_bin.mkdir(parents=True)
        shim = venv_bin / "python3"
        shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        shim.chmod(0o755)
        bad = _no_yaml_py3_bin(tmp_path)
        r = _run(repo, "--release", "FEAT-X", env=_path_env(bad))
        assert r.returncode == 0, r.stderr + r.stdout
        assert not (tmp_path / "wt-feat-x").exists(), "worktree not removed"
        assert not (repo / "sysop/runtime/locks" / "FEAT-X.lock").exists()
        assert "status: open" in (repo / "tasks" / "index.yml").read_text()

    def test_no_index_still_releases_worktree_and_lock(self, tmp_path):
        # A lock/branch-only claim, or a consumer with no queue: no flip to do,
        # but the worktree + lock are still released.
        py = _py3_bin(tmp_path)
        repo = _repo(tmp_path / "repo")
        r0 = _run(repo, "--lock", "FEAT-X", "feat/x", env={"WORKTREE_PREFIX": "wt"})
        assert r0.returncode == 0, r0.stderr
        wt = tmp_path / "wt-feat-x"
        r = _run(repo, "--release", "FEAT-X", env=_path_env(py))
        assert r.returncode == 0, r.stderr
        assert not wt.exists()
        assert not (repo / "sysop/runtime/locks" / "FEAT-X.lock").exists()

    def test_already_open_clears_stale_lock(self, tmp_path):
        # index says open but a lock lingers (a stale claim): --release clears it.
        py = _py3_bin(tmp_path)
        repo = _repo(tmp_path / "repo")
        tasks = repo / "tasks"
        tasks.mkdir()
        (tasks / "index.yml").write_text(
            "schema_version: 1\ntasks:\n  - id: FEAT-X\n    status: open\n")
        locks = repo / "sysop/runtime/locks"
        locks.mkdir(parents=True)
        (locks / "FEAT-X.lock").write_text(
            "task_id: FEAT-X\nstatus: in_progress\nbranch: feat/x\nworkspace: \n")
        r = _run(repo, "--release", "FEAT-X", env=_path_env(py))
        assert r.returncode == 0, r.stderr
        assert "already open" in r.stdout
        assert not (locks / "FEAT-X.lock").exists(), "stale lock not cleared"

    def test_does_not_clobber_done_task(self, tmp_path):
        # Data-integrity guard: a lock lingering on a completed task is cleared,
        # but the task must NOT be revived to open. A future refactor of the flip
        # to an unconditional t["status"]="open" would revive done work — this
        # test reddens on that regression.
        py = _py3_bin(tmp_path)
        repo = _repo(tmp_path / "repo")
        tasks = repo / "tasks"
        tasks.mkdir()
        (tasks / "index.yml").write_text(
            "schema_version: 1\ntasks:\n  - id: FEAT-X\n    status: done\n")
        locks = repo / "sysop/runtime/locks"
        locks.mkdir(parents=True)
        (locks / "FEAT-X.lock").write_text(
            "task_id: FEAT-X\nstatus: in_progress\nbranch: feat/x\nworkspace: \n")
        r = _run(repo, "--release", "FEAT-X", env=_path_env(py))
        assert r.returncode == 0, r.stderr
        assert "not in_progress" in r.stdout
        assert "status: done" in (tasks / "index.yml").read_text(), "done task was clobbered"
        assert not (locks / "FEAT-X.lock").exists(), "stale lock not cleared"

    def test_task_not_in_index_still_clears_lock(self, tmp_path):
        py = _py3_bin(tmp_path)
        repo = _repo(tmp_path / "repo")
        tasks = repo / "tasks"
        tasks.mkdir()
        (tasks / "index.yml").write_text(
            "schema_version: 1\ntasks:\n  - id: OTHER\n    status: open\n")
        locks = repo / "sysop/runtime/locks"
        locks.mkdir(parents=True)
        (locks / "FEAT-X.lock").write_text(
            "task_id: FEAT-X\nstatus: in_progress\nbranch: feat/x\nworkspace: \n")
        r = _run(repo, "--release", "FEAT-X", env=_path_env(py))
        assert r.returncode == 0, r.stderr
        assert "not found" in r.stdout
        assert not (locks / "FEAT-X.lock").exists()

    def test_trailing_flag_after_id_errors_and_mutates_nothing(self, tmp_path):
        repo = self._setup_claimed(tmp_path)
        r = _run(repo, "--release", "FEAT-X", "--force")  # flag AFTER the id
        assert r.returncode == 1
        assert "before <TASK_ID>" in r.stderr
        assert (tmp_path / "wt-feat-x").is_dir(), "worktree touched despite the guard"
        assert (repo / "sysop/runtime/locks" / "FEAT-X.lock").is_file()

    def test_leaves_validator_consistent_state(self, tmp_path):
        # The core no-desync proof: after --release, validate_tasks.py is clean.
        py = _py3_bin(tmp_path)
        repo = _repo(tmp_path / "repo")
        tasks = repo / "tasks"
        (tasks / "open").mkdir(parents=True)
        (tasks / "index.yml").write_text(_VALID_INDEX_INPROGRESS, encoding="utf-8")
        (tasks / "open" / "FEAT-LOCKED.md").write_text(
            "# FEAT-LOCKED\n\n## Context\nx\n", encoding="utf-8")
        (repo / "sysop" / "scripts").mkdir(parents=True, exist_ok=True)
        shutil.copy(VALIDATE, repo / "sysop" / "scripts" / "validate_tasks.py")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "tasks")
        r0 = _run(repo, "--lock", "FEAT-LOCKED", "feat/locked", env={"WORKTREE_PREFIX": "wt"})
        assert r0.returncode == 0, r0.stderr
        r = _run(repo, "--release", "FEAT-LOCKED", env=_path_env(py))
        assert r.returncode == 0, r.stderr + r.stdout
        assert "Queue validates." in r.stdout, r.stdout


class TestArgGuards:
    """Flag/arg validation precedes the git-repo check — needs no repo."""

    def test_unknown_flag_exits_1(self, tmp_path):
        r = _run(tmp_path, "--bogus", "T-1", "feat/x")
        assert r.returncode == 1
        assert "Unknown flag: --bogus" in r.stderr

    def test_no_args_prints_usage_exits_1(self, tmp_path):
        r = _run(tmp_path)
        assert r.returncode == 1
        assert "Usage: claim_task.sh" in r.stderr

    def test_missing_branch_name_exits_1(self, tmp_path):
        r = _run(tmp_path, "T-1")
        assert r.returncode == 1
        assert "Usage: claim_task.sh" in r.stderr

    def test_not_a_git_repo_exits_1(self, tmp_path):
        # Args present, but cwd is not a git repo.
        non_git = tmp_path / "plain"
        non_git.mkdir()
        r = _run(non_git, "T-1", "feat/x")
        assert r.returncode == 1
        assert "Not inside a git repository" in r.stderr


class TestLockRefusal:
    def test_already_locked_refuses(self, tmp_path):
        repo = _repo(tmp_path / "repo")
        locks = repo / "sysop/runtime/locks"
        locks.mkdir(parents=True)
        (locks / "T-1.lock").write_text(
            "task_id: T-1\nstatus: in_progress\nagent: someone-else\nbranch: feat/held\n"
        )
        r = _run(repo, "--lock", "T-1", "feat/x")
        assert r.returncode == 1
        assert "Task T-1 is already locked" in r.stdout
        # The existing lock body is echoed so the operator sees who holds it.
        assert "agent: someone-else" in r.stdout
        # No branch was created — the refusal fires before any mutation.
        got = subprocess.run(["git", "show-ref", "--verify", "refs/heads/feat/x"],
                             cwd=str(repo), capture_output=True)
        assert got.returncode != 0, "branch was created despite the lock refusal"



def _run_shimmed(cwd, shell, shim, *args, env=None):
    """Run the script under *shell* with *shim* defined and exported first, so the
    script inherits it (bash imports exported functions). The wrapper `exec`s, so
    `$$` in the shim is the script's own shell."""
    e = dict(os.environ)
    e.update(_GIT_ISOLATION)
    if env:
        e.update(env)
    quoted = " ".join(f'"{a}"' for a in args)
    return subprocess.run([shell, "-c", f'{shim}\nexec {shell} "{SCRIPT}" {quoted}'],
                          cwd=str(cwd), capture_output=True, text=True, env=e, timeout=120)


_SHELLS = ["bash", pytest.param("/bin/bash", marks=pytest.mark.skipif(
    not os.path.exists("/bin/bash"), reason="no /bin/bash"))]


class TestTheLockWriteIsCreateThenWrite:
    """The task lock went in with one redirect, `( set -C; printf … > "$LOCK_FILE" )`,
    so a create that succeeded and a write that failed (a full disk, a quota, a
    file-size limit) left an EMPTY lock, and the `-e` test that follows read it as a
    rival: "claimed by another agent while this claim was setting up", with no rival
    anywhere, and an empty lock every reader then parsed as a lock with no fields.
    Reproduced on bash 5.3 and 3.2 before the fix (rc 1, the rival message, a 0-byte
    lock). `ulimit -f 0` alone fails the claim's git work first, so the shim applies
    it inside the write: a `printf` function that sets the limit in the write's own
    subshell, then calls the builtin, which fails with EFBIG for real. Every shim
    matches the write's own call, `printf '%s\\n' "$LOCK_CONTENT"` (two arguments, the
    second the body), not the `printf` that builds the body from one argument a line."""

    EFBIG = ('printf() { case "$#:${2:-}" in 2:*task_id:*) : >| "$FIRED"; trap "" XFSZ; '
             'ulimit -f 0;; esac; builtin printf "$@"; }\nexport -f printf')

    @pytest.mark.parametrize("shell", _SHELLS)
    def test_a_write_that_fails_after_the_create_is_a_write_failure(self, tmp_path, shell):
        repo = _repo(tmp_path / "repo")
        fired = tmp_path / "fired"
        r = _run_shimmed(repo, shell, self.EFBIG, "--branch", "--lock", "T-1", "feat/x",
                         "A", env={"FIRED": str(fired)})
        assert fired.exists(), "the shim never ran inside the lock write"
        assert r.returncode == 1, r.stdout + r.stderr
        assert "the write itself failed" in r.stderr, r.stderr
        assert "claimed by another agent" not in r.stderr, r.stderr
        assert not (repo / "sysop/runtime/locks/T-1.lock").exists(), (
            "the empty lock the failed write left reads as a claim with no fields")
        # The branch was made before the write; the recovery still names it.
        assert "git branch -D" in r.stderr, r.stderr
        # bash 3.2 flushed a failed `printf`'s buffer onto the caller's stdout.
        assert "task_id: T-1" not in r.stdout, r.stdout

    @pytest.mark.parametrize("shell", _SHELLS)
    @pytest.mark.parametrize("sig", ["INT", "TERM", "HUP"])
    def test_a_signal_to_the_process_group_during_the_write_does_not_kill_the_claim(
            self, tmp_path, shell, sig):
        """INT, TERM and HUP are ignored from before the create to the end of the
        write, so a signal cannot land between the two and strand an empty lock. A
        Ctrl-C or a hangup reaches the whole process group, so the shim, running
        inside the write, signals group 0 (the claim runs in a session of its own):
        the script, the write's subshell and the shim's `sleep` all receive it. The
        claim must survive and finish with a full lock. Without the ignore every case
        dies, and the group form is the one that also leaves a 0-byte lock."""
        repo = _repo(tmp_path / "repo")
        fired = tmp_path / "fired"
        shim = (f'printf() {{ case "$#:${{2:-}}" in 2:*task_id:*) : >| "$FIRED"; kill -{sig} 0; '
                'sleep 0.2;; esac; builtin printf "$@"; }\nexport -f printf')
        e = dict(os.environ, **_GIT_ISOLATION, FIRED=str(fired))
        r = subprocess.run(
            [shell, "-c", f'{shim}\nexec {shell} "{SCRIPT}" --branch --lock T-1 feat/x A'],
            cwd=str(repo), capture_output=True, text=True, env=e, timeout=120,
            start_new_session=True)
        assert fired.exists(), "the shim never ran inside the lock write"
        assert r.returncode == 0, f"rc={r.returncode}\n{r.stdout}{r.stderr}"
        assert "Lock created" in r.stdout, r.stdout
        lock = (repo / "sysop/runtime/locks/T-1.lock").read_text()
        assert "task_id: T-1" in lock and "expires:" in lock, lock

    @pytest.mark.parametrize("shell", _SHELLS)
    @pytest.mark.parametrize("sig", ["INT", "TERM", "HUP"])
    def test_a_signal_ignored_at_entry_stays_ignored_after_the_write(
            self, tmp_path, shell, sig):
        """A claim started as a background job has SIGINT ignored. On bash 5.x
        `trap - INT` makes it live, so the restore after the write goes one signal at
        a time and leaves an ignored one alone. The shim signals the script from the
        `cat` that prints the new lock, after the restore; the claim must finish.
        Measured on bash 5.3.9 and 3.2.57, `trap -` revives only SIGINT on bash 5, so
        only the INT case on bash 5 can fail here; TERM and HUP run for a bash that
        differs."""
        import signal as sigmod
        repo = _repo(tmp_path / "repo")
        fired = tmp_path / "fired"
        shim = ('cat() { if [[ "$BASH_SUBSHELL" -eq 0 && "$*" == *T-1.lock* ]]; then '
                f': >| "$FIRED"; builtin kill -{sig} $$; fi; command cat "$@"; }}\n'
                'export -f cat')
        signum = getattr(sigmod, f"SIG{sig}")
        e = dict(os.environ, **_GIT_ISOLATION, FIRED=str(fired))
        r = subprocess.run(
            [shell, "-c", f'{shim}\nexec {shell} "{SCRIPT}" --branch --lock T-1 feat/x A'],
            cwd=str(repo), capture_output=True, text=True, env=e, timeout=120,
            preexec_fn=lambda: sigmod.signal(signum, sigmod.SIG_IGN))
        assert fired.exists(), "the shim never ran after the lock write"
        assert r.returncode == 0, f"died on an ignored SIG{sig} (rc={r.returncode})"
        assert "Next steps" in r.stdout, r.stdout

    @pytest.mark.parametrize("shell", _SHELLS)
    @pytest.mark.parametrize("sig", ["INT", "TERM", "HUP"])
    def test_a_default_signal_is_live_again_after_the_write(self, tmp_path, shell, sig):
        """The other half of the restore: a signal with its default disposition must
        kill the claim again once the write is done. Without the restore it stays
        ignored for the rest of the run, and every entry-ignored case above passes."""
        import signal as sigmod
        repo = _repo(tmp_path / "repo")
        fired = tmp_path / "fired"
        shim = ('cat() { if [[ "$BASH_SUBSHELL" -eq 0 && "$*" == *T-1.lock* ]]; then '
                f': >| "$FIRED"; builtin kill -{sig} $$; fi; command cat "$@"; }}\n'
                'export -f cat')
        r = _run_shimmed(repo, shell, shim, "--branch", "--lock", "T-1", "feat/x", "A",
                         env={"FIRED": str(fired)})
        assert fired.exists(), "the shim never ran after the lock write"
        assert r.returncode == -getattr(sigmod, f"SIG{sig}"), (
            f"SIG{sig} did not kill the claim after the write (rc={r.returncode})")

    def test_the_signals_are_ignored_before_the_create_and_restored_after_the_write(self):
        """The `printf` shim fires inside the write, so it cannot see a window between
        the create and the ignore; this pins the order."""
        body = SCRIPT.read_text()
        ignore = body.index("  trap '' INT TERM HUP\n  LOCK_WRITE=taken")
        create = body.index('( set -C; : > "$LOCK_FILE" )')
        write = body.index('>| "$LOCK_FILE" ) >/dev/null 2>&1')
        restore = body.index('_tracker_lock_restore_traps "$LOCK_SAVED_INT" '
                             '"$LOCK_SAVED_TERM" "$LOCK_SAVED_HUP"')
        assert ignore < create < write < restore
        assert "trap - INT" not in body[ignore:restore]

    @pytest.mark.parametrize("shell", _SHELLS)
    def test_a_real_file_size_limit_reaches_the_write_failure_arm(self, tmp_path, shell):
        """No shim: `ulimit -f 1` with SIGXFSZ ignored, and a checkout path long enough
        that the lock body passes the limit while the branch's git writes do not. bash
        3.2 builds a heredoc in a temp file, so the old heredoc for the lock body
        failed there first, with no cleanup text; the body is a `printf` now."""
        # A checkout path of about 850 characters, whatever the temp root's length (it
        # is shorter on Linux): the lock body is then over 1 KiB on its `workspace:` line alone.
        pad = max(0, 850 - len(str(tmp_path)))
        parts = [c * 200 for c in "defg"][: pad // 201] + ["h" * (pad % 201 or 1)]
        repo = _repo(tmp_path.joinpath(*parts) / "repo")
        assert len(str(repo)) >= 840, len(str(repo))
        e = dict(os.environ, **_GIT_ISOLATION)
        r = subprocess.run(
            [shell, "-c", f'trap "" XFSZ; ulimit -f 1; exec {shell} "{SCRIPT}" '
                          '--branch --lock T-1 feat/x A'],
            cwd=str(repo), capture_output=True, text=True, env=e, timeout=120)
        assert r.returncode == 1, r.stdout + r.stderr
        assert "the write itself failed" in r.stderr, r.stderr
        assert "here document" not in r.stderr, r.stderr
        assert "git branch -D" in r.stderr, r.stderr
        assert not (repo / "sysop/runtime/locks/T-1.lock").exists()

    def test_a_clone_claim_that_pushed_names_the_remote_branch_to_delete(self, tmp_path):
        """`--clone` pushes the branch to origin before the lock write, so the
        cleanup lines on a failed write must name that ref too."""
        repo = _repo(tmp_path / "repo")
        bare = tmp_path / "origin.git"
        subprocess.run(["git", "-c", "init.defaultBranch=main", "init", "--bare", "-q",
                        str(bare)], check=True, capture_output=True)
        _git(repo, "remote", "add", "origin", str(bare))
        _git(repo, "push", "-q", "origin", "main")
        fired = tmp_path / "fired"
        r = _run_shimmed(repo, "bash", self.EFBIG, "--clone", "--lock", "T-1", "feat/x",
                         "A", env={"FIRED": str(fired)})
        assert fired.exists(), r.stdout + r.stderr
        assert r.returncode == 1, r.stdout + r.stderr
        assert "Pushed 'feat/x' to origin" in r.stdout, r.stdout
        assert 'git push origin --delete "feat/x"' in r.stderr, r.stderr

    def test_a_clone_claim_that_found_the_branch_on_origin_names_no_delete(self, tmp_path):
        """The branch was on origin before this run (same commit), so the run pushed
        nothing and must not tell the operator to delete someone's remote branch."""
        repo = _repo(tmp_path / "repo")
        bare = tmp_path / "origin.git"
        subprocess.run(["git", "-c", "init.defaultBranch=main", "init", "--bare", "-q",
                        str(bare)], check=True, capture_output=True)
        _git(repo, "remote", "add", "origin", str(bare))
        _git(repo, "push", "-q", "origin", "main")
        _git(repo, "branch", "feat/x")
        _git(repo, "push", "-q", "origin", "refs/heads/feat/x:refs/heads/feat/x")
        fired = tmp_path / "fired"
        r = _run_shimmed(repo, "bash", self.EFBIG, "--clone", "--lock", "T-1", "feat/x",
                         "A", env={"FIRED": str(fired)})
        assert fired.exists(), r.stdout + r.stderr
        assert r.returncode == 1, r.stdout + r.stderr
        assert "already on origin" in r.stdout, r.stdout
        assert "push origin --delete" not in r.stderr, r.stderr

    def test_a_branch_claim_names_no_remote_branch(self, tmp_path):
        repo = _repo(tmp_path / "repo")
        fired = tmp_path / "fired"
        r = _run_shimmed(repo, "bash", self.EFBIG, "--branch", "--lock", "T-1", "feat/x",
                         "A", env={"FIRED": str(fired)})
        assert fired.exists() and r.returncode == 1, r.stdout + r.stderr
        assert "push origin --delete" not in r.stderr, r.stderr


@pytest.mark.parametrize("name", ["claim_task.sh", "batch_work.sh"])
def test_an_older_git_lib_without_the_restore_helper_is_refused_first(tmp_path, name):
    """`--update` keeps a consumer-modified `_git_lib.sh`, so a new script can sit
    beside an older library. Without the restore helper `claim_task.sh` failed with
    `command not found` (exit 127) after its lock and branch existed; both scripts
    now refuse before anything is written."""
    repo = _repo(tmp_path / "repo")
    sd = tmp_path / "scripts"
    sd.mkdir()
    shutil.copy(SCRIPT.parent / name, sd / name)
    lib = (SCRIPT.parent / "_git_lib.sh").read_text()
    start = lib.index("_tracker_lock_restore_traps() {")
    stop = lib.index("\n}\n", start) + 3
    (sd / "_git_lib.sh").write_text(lib[:start] + lib[stop:])
    args = ["--branch", "--lock", "T-1", "feat/x", "A"] if name == "claim_task.sh" else ["1"]
    r = subprocess.run(["bash", str(sd / name), *args], cwd=str(repo), capture_output=True,
                       text=True, env=dict(os.environ, **_GIT_ISOLATION), timeout=120)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "has no _tracker_lock_restore_traps" in r.stderr, r.stderr
    assert not (repo / "sysop/runtime").exists(), "something was written first"
    assert _git_out(repo, "branch", "--list", "feat/x") == ""

class TestLockRefusesABatch:
    """`Q-120`(b): `--release` refuses a review batch, so `--lock` must too, or this
    script writes a claim it will not reverse. `batch_work.sh` owns a batch's lock."""

    def test_batch_ids_refused_before_any_write(self, tmp_path):
        repo = _repo(tmp_path / "repo")
        for tid, n in (("BATCH-7", "7"), ("batch-7", "7"), ("7", "7")):
            r = _run(repo, "--branch", "--lock", tid, "review/batch-7")
            assert r.returncode == 1, (tid, r.stdout, r.stderr)
            assert "is a review batch" in r.stderr, tid
            assert f"bash sysop/scripts/batch_work.sh {n}" in r.stderr, tid
            assert not (repo / "sysop/runtime/locks").exists(), tid
            got = subprocess.run(["git", "show-ref", "--verify", "refs/heads/review/batch-7"],
                                 cwd=str(repo), capture_output=True)
            assert got.returncode != 0, f"{tid}: branch created despite the refusal"

    def test_a_zero_padded_id_names_the_number_batch_work_reads(self, tmp_path):
        repo = _repo(tmp_path / "repo")
        r = _run(repo, "--branch", "--lock", "batch-07", "review/batch-7")
        assert r.returncode == 1
        assert "bash sysop/scripts/batch_work.sh 7\n" in r.stderr, r.stderr

    def test_a_task_id_is_still_locked(self, tmp_path):
        # The control: the refusal is keyed to the batch shape, not to --lock.
        repo = _repo(tmp_path / "repo")
        r = _run(repo, "--branch", "--lock", "BATCHY-7", "feat/x")
        assert r.returncode == 0, r.stderr
        assert (repo / "sysop/runtime/locks" / "BATCHY-7.lock").is_file()

    def test_without_lock_a_batch_shaped_id_is_not_refused(self, tmp_path):
        # Wade's ruling scoped the refusal to --lock: a plain branch writes no claim.
        repo = _repo(tmp_path / "repo")
        r = _run(repo, "--branch", "BATCH-7", "review/batch-7")
        assert r.returncode == 0, r.stderr


class TestBranchMode:
    def test_branch_mode_creates_branch_and_warns(self, tmp_path):
        repo = _repo(tmp_path / "repo")
        r = _run(repo, "--branch", "T-1", "feat/x", "Agent-7")
        assert r.returncode == 0, r.stderr
        assert "Created branch 'feat/x'" in r.stdout
        assert "no filesystem isolation" in r.stdout
        _git(repo, "show-ref", "--verify", "refs/heads/feat/x")  # raises if absent

    def test_existing_branch_is_idempotent(self, tmp_path):
        repo = _repo(tmp_path / "repo")
        _git(repo, "branch", "feat/x")
        r = _run(repo, "--branch", "T-1", "feat/x")
        assert r.returncode == 0, r.stderr
        assert "already exists" in r.stdout


class TestLockSchema:
    def test_lock_body_has_populated_expires(self, tmp_path):
        # --branch --lock writes a lock without a worktree (the cheap seam).
        repo = _repo(tmp_path / "repo")
        r = _run(repo, "--branch", "--lock", "T-1", "feat/x", "Agent-7")
        assert r.returncode == 0, r.stderr
        lock = (repo / "sysop/runtime/locks" / "T-1.lock").read_text()
        assert "status: in_progress" in lock
        assert "agent: Agent-7" in lock
        assert "branch: feat/x" in lock
        assert "mode: branch" in lock
        # The anti-malformed-lock invariant: expires is a real ISO-8601 stamp,
        # never blank (nothing treats a blank expires as malformed, but the
        # validator's expired-placeholder warning cannot read one).
        m = re.search(r"^expires: (.+)$", lock, re.MULTILINE)
        assert m, "no expires line"
        assert re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$", m.group(1)), \
            f"expires not ISO-8601: {m.group(1)!r}"


class TestAgentName:
    """Phase 361: the agent name lands in the lock as `agent: <name>`, and
    `/auto-build --agent` exists so a later reader can tell its own claims from
    a human's by equality. A name that adds a line, changes the YAML, or can be
    trimmed differently by two readers is refused before anything is written."""

    @pytest.mark.parametrize("name", [
        "auto\nbranch: evil",   # a newline adds a field to the lock
        "a: b",                  # `: ` re-keys the value for a YAML reader
        "x #y",                  # `#` starts a YAML comment
        "two words",             # a space one reader trims and another keeps
        "-lead",                 # must start with a letter or digit
        "a" * 65,                # over the 64-character bound
        "<AGENT_NAME>",          # an unsubstituted skill placeholder
        # Phase 361 round (guards lens): each refused character on its own, with
        # no space beside it, or widening the class for one of them walks through.
        "a:b", "a#b", "a=b", "a\tb", "a\rb", 'a"b', "a'b", "a$b", "a\\b",
        "a\nb", "a/b", "a,b", "a;b",  # a lone newline adds a lock line
        "_lead", ".lead",        # the first character is a letter or digit
        "café", "\uff21",        # a non-ASCII letter, a fullwidth A
    ])
    def test_a_bad_name_is_refused_before_any_write(self, tmp_path, name):
        repo = _repo(tmp_path / "repo")
        r = _run(repo, "--branch", "--lock", "T-1", "feat/x", name)
        assert r.returncode != 0
        assert "AGENT_NAME must be one token" in r.stderr
        assert not (repo / "sysop/runtime/locks" / "T-1.lock").exists()
        branches = subprocess.run(
            ["git", "branch", "--list", "feat/x"], cwd=str(repo),
            capture_output=True, text=True, check=True,
            env={**os.environ, **_GIT_ISOLATION},
        ).stdout.strip()
        assert branches == "", "the branch was created before the refusal"

    @pytest.mark.parametrize("name", ["autopilot", "Agent-7", "a.b_c@d+e-f", "7" * 64])
    def test_a_good_name_is_written_verbatim(self, tmp_path, name):
        repo = _repo(tmp_path / "repo")
        r = _run(repo, "--branch", "--lock", "T-1", "feat/x", name)
        assert r.returncode == 0, r.stderr
        lock = (repo / "sysop/runtime/locks" / "T-1.lock").read_text()
        assert f"\nagent: {name}\n" in lock

    @pytest.mark.parametrize("name", ["two words", "a:b", "<AGENT_NAME>"])
    def test_the_default_worktree_mode_refuses_before_any_write(self, tmp_path, name):
        """`/auto-build` Step 5.2 runs `--lock` with no mode flag, which is the
        worktree mode: nothing above exercised it."""
        repo = _repo(tmp_path / "repo")
        r = _run(repo, "--lock", "T-1", "feat/x", name)
        assert r.returncode != 0
        assert "AGENT_NAME must be one token" in r.stderr
        assert not (repo / "sysop/runtime/locks" / "T-1.lock").exists()
        assert not (tmp_path / "repo-t-1").exists(), "the worktree was created first"
        wt = subprocess.run(
            ["git", "worktree", "list", "--porcelain"], cwd=str(repo),
            capture_output=True, text=True, check=True,
            env={**os.environ, **_GIT_ISOLATION},
        ).stdout
        assert wt.count("worktree ") == 1, wt

    def test_the_default_worktree_mode_writes_the_name(self, tmp_path):
        repo = _repo(tmp_path / "repo")
        r = _run(repo, "--lock", "T-1", "feat/x", "autopilot")
        assert r.returncode == 0, r.stderr
        lock = (repo / "sysop/runtime/locks" / "T-1.lock").read_text()
        assert "\nagent: autopilot\n" in lock
        assert (tmp_path / "repo-t-1").is_dir()

    def test_the_default_still_passes_its_own_check(self, tmp_path):
        repo = _repo(tmp_path / "repo")
        r = _run(repo, "--branch", "--lock", "T-1", "feat/x")
        assert r.returncode == 0, r.stderr
        lock = (repo / "sysop/runtime/locks" / "T-1.lock").read_text()
        assert "\nagent: anonymous\n" in lock


class TestWorktreeMode:
    def test_default_worktree_mode_creates_worktree(self, tmp_path):
        repo = _repo(tmp_path / "repo")
        r = _run(repo, "T-2", "feat/y", env={"WORKTREE_PREFIX": "wt"})
        assert r.returncode == 0, r.stderr
        assert "Created worktree" in r.stdout
        wt = tmp_path / "wt-t-2"  # ../<prefix>-<task-lowercased>
        assert wt.is_dir(), f"worktree not created at {wt}"
        head = subprocess.run(["git", "symbolic-ref", "--short", "HEAD"],
                              cwd=str(wt), capture_output=True, text=True)
        assert head.stdout.strip() == "feat/y"

    def test_worktree_claim_does_not_rearm_the_main_repo_hooks(self, tmp_path):
        # Upstream #202 / Phase 150. Before the fix, claim_task.sh ran
        # install_hooks.sh from inside the new worktree; worktrees share
        # $GIT_COMMON_DIR/hooks, so the shipped skeleton landed on top of the
        # consumer's armed pre-commit in the MAIN checkout — silently.
        repo = _repo(tmp_path / "repo")
        armed = repo / ".git" / "hooks" / "pre-commit"
        armed.parent.mkdir(parents=True, exist_ok=True)
        armed.write_text("#!/bin/sh\n# the consumer's real checks\nexit 1\n")

        # Both preconditions the old code path needed, so this is not vacuous:
        # a template to copy, and install_hooks.sh present at the path it probed.
        tmpl_dir = repo / "sysop" / "scripts" / "hooks"
        tmpl_dir.mkdir(parents=True, exist_ok=True)
        (tmpl_dir / "pre-commit").write_text("#!/bin/sh\n# shipped skeleton\nexit 0\n")
        shutil.copy(REPO_ROOT / "core/companion/scripts/install_hooks.sh",
                    repo / "sysop" / "scripts" / "install_hooks.sh")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "sysop payload")

        r = _run(repo, "T-202", "feat/hooks", env={"WORKTREE_PREFIX": "wt"})
        assert r.returncode == 0, r.stderr
        assert (tmp_path / "wt-t-202").is_dir(), "worktree was not created"
        assert "the consumer's real checks" in armed.read_text(), (
            "claim_task.sh armed the shipped skeleton over the consumer's "
            "pre-commit in the main checkout (upstream #202)"
        )
        assert not list(armed.parent.glob("pre-commit.bak.*")), \
            "install_hooks.sh ran at all — it backed the hook up before overwriting"

    def test_lock_from_worktree_lands_in_main_repo(self, tmp_path):
        # Phase 32 canonical-location invariant: a lock created while cwd is a
        # linked worktree resolves sysop/runtime/locks/ under the MAIN repo via
        # git-common-dir — not under the worktree.
        main = _repo(tmp_path / "main")
        wt = tmp_path / "wt"
        _git(main, "worktree", "add", "-q", "-b", "feat/w", str(wt))
        r = _run(wt, "--branch", "--lock", "T-3", "feat/z")
        assert r.returncode == 0, r.stderr
        assert (main / "sysop/runtime/locks" / "T-3.lock").is_file(), "lock did not land in main repo"
        assert not (wt / "sysop/runtime/locks" / "T-3.lock").exists(), "lock leaked into the worktree"


# ─── Phase 159b: --entry-state, the third-entry-state authority ─────────────
#
# /claim-task Step 2 used to adjudicate re-entry in prose, and it disagreed
# with the batch path: a roadmap re-invocation hard-failed at four independent
# guards while `In Progress` + no lock was explicitly resumable for batches.
# --entry-state moves that decision into testable, allow-ruled code.
#
# `resumable` is NOT an identity claim — see the block above the flag in
# claim_task.sh. It means "index says claimed, nothing holds it".

_ES_INDEX = """\
schema_version: 1
tasks:
  - id: FEAT-0001
    status: open
  - id: FEAT-0002
    status: in_progress
  - id: FEAT-0003
    status: done
  - id: FEAT-0004
    status: deferred
"""


def _es_repo(tmp_path, index=_ES_INDEX):
    repo = _repo(tmp_path / "r")
    tasks = repo / "tasks"
    tasks.mkdir(exist_ok=True)
    (tasks / "index.yml").write_text(index)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "tasks")
    return repo


def _es(repo, task_id, tmp_path):
    return _run(repo, "--entry-state", task_id, env=_path_env(_py3_bin(tmp_path)))


class TestEntryState:
    def test_open_task_is_claimable(self, tmp_path):
        repo = _es_repo(tmp_path)
        r = _es(repo, "FEAT-0001", tmp_path)
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == "claimable"

    def test_in_progress_without_lock_is_resumable(self, tmp_path):
        """The third entry state. Before Phase 159b this shape hard-failed at
        four guards, which is why the skill's own BLOCKED advice ('re-run
        /claim-task <TASK_ID>') could not work."""
        repo = _es_repo(tmp_path)
        r = _es(repo, "FEAT-0002", tmp_path)
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == "resumable"

    def test_lock_makes_it_held_even_when_status_is_in_progress(self, tmp_path):
        repo = _es_repo(tmp_path)
        locks = repo / "sysop" / "runtime" / "locks"
        locks.mkdir(parents=True)
        (locks / "FEAT-0002.lock").write_text("task_id: FEAT-0002\nagent: someone\n")
        r = _es(repo, "FEAT-0002", tmp_path)
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == "held", "a locked task reported as resumable"

    def test_lock_wins_over_an_open_status(self, tmp_path):
        """Lock is checked BEFORE the index. An `open` row with a live lock is
        the lock/status desync /sitrep flags — reporting it `claimable` would
        hand out a task someone is holding."""
        repo = _es_repo(tmp_path)
        locks = repo / "sysop" / "runtime" / "locks"
        locks.mkdir(parents=True)
        (locks / "FEAT-0001.lock").write_text("task_id: FEAT-0001\n")
        r = _es(repo, "FEAT-0001", tmp_path)
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == "held"

    def test_lock_on_a_task_absent_from_the_index_still_reports_held(self, tmp_path):
        """Pins the ordering: the lock probe must not require an index hit."""
        repo = _es_repo(tmp_path)
        locks = repo / "sysop" / "runtime" / "locks"
        locks.mkdir(parents=True)
        (locks / "GHOST-0001.lock").write_text("task_id: GHOST-0001\n")
        r = _es(repo, "GHOST-0001", tmp_path)
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == "held"

    def test_done_and_deferred_report_closed_with_the_status(self, tmp_path):
        repo = _es_repo(tmp_path)
        assert _es(repo, "FEAT-0003", tmp_path).stdout.strip() == "closed:done"
        assert _es(repo, "FEAT-0004", tmp_path).stdout.strip() == "closed:deferred"

    def test_unknown_id_is_absent(self, tmp_path):
        repo = _es_repo(tmp_path)
        r = _es(repo, "FEAT-9999", tmp_path)
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == "absent"

    def test_batch_id_is_refused_and_points_at_batch_work(self, tmp_path):
        """Mirrors --release. A batch's claim state is in review_tasks.md, so
        answering from tasks/index.yml would report `absent` for every batch
        that exists — roadmap-correct, batch-wrong, the Phase-29 shape."""
        repo = _es_repo(tmp_path)
        for tid in ("BATCH-5", "batch-5", "BaTcH-5"):
            r = _es(repo, tid, tmp_path)
            assert r.returncode == 1, f"{tid} was not refused"
            assert "review_tasks.md" in r.stderr
            assert "absent" not in r.stdout

    def test_missing_index_exits_2(self, tmp_path):
        repo = _repo(tmp_path / "r")
        r = _es(repo, "FEAT-0001", tmp_path)
        assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)

    def test_missing_pyyaml_anywhere_exits_3(self, tmp_path):
        """Fail-closed when NO interpreter has PyYAML — narrowed, not retired,
        by Phase 182: the repo built here carries no venv, so this is still that
        case. The venv-only host is the sibling below."""
        repo = _es_repo(tmp_path)
        assert not (repo / ".venv").exists(), "fixture invalid: repo has a venv"
        r = _run(repo, "--entry-state", "FEAT-0001",
                 env=_path_env(_no_yaml_py3_bin(tmp_path)))
        assert r.returncode == 3, (r.returncode, r.stdout, r.stderr)

    def test_venv_pyyaml_is_found_so_the_gate_answers(self, tmp_path):
        """Step 2's first command must not die on a PEP-668 host. Upstream #321:
        the claim never started, and exit 3's contract is 'stop'."""
        repo = _es_repo(tmp_path)
        venv_bin = repo / ".venv" / "bin"
        venv_bin.mkdir(parents=True)
        shim = venv_bin / "python3"
        shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        shim.chmod(0o755)
        r = _run(repo, "--entry-state", "FEAT-0001",
                 env=_path_env(_no_yaml_py3_bin(tmp_path)))
        assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
        assert r.stdout.strip() == "claimable", (r.stdout, r.stderr)

    def test_unreadable_index_exits_4_not_a_bogus_token(self, tmp_path):
        """A malformed index must not degrade into `absent` — that would read as
        'no such task' and send the caller to /next-task for a task that is
        really there."""
        repo = _es_repo(tmp_path, index="tasks: [ this is not: valid: yaml\n")
        r = _es(repo, "FEAT-0001", tmp_path)
        assert r.returncode == 4, (r.returncode, r.stdout, r.stderr)
        assert r.stdout.strip() not in {"absent", "claimable", "resumable"}

    def test_entry_state_mutates_nothing(self, tmp_path):
        """Read-only triage. It runs before a claim is decided, so a write here
        would be a claim nobody asked for."""
        repo = _es_repo(tmp_path)
        before = subprocess.run(["git", "status", "--porcelain"], cwd=str(repo),
                                capture_output=True, text=True).stdout
        idx_before = (repo / "tasks" / "index.yml").read_text()
        for tid in ("FEAT-0001", "FEAT-0002", "FEAT-0003", "FEAT-9999"):
            _es(repo, tid, tmp_path)
        after = subprocess.run(["git", "status", "--porcelain"], cwd=str(repo),
                               capture_output=True, text=True).stdout
        assert before == after, "--entry-state dirtied the tree"
        assert (repo / "tasks" / "index.yml").read_text() == idx_before
        assert not (repo / "sysop" / "runtime" / "locks").exists(), "wrote a lock"

    def test_resolves_the_main_repos_locks_from_inside_a_worktree(self, tmp_path):
        """Phase 32 invariant, same as the claim path: a worktree must see the
        main checkout's locks or every resume from a worktree reports the task
        free while another session holds it."""
        repo = _es_repo(tmp_path)
        locks = repo / "sysop" / "runtime" / "locks"
        locks.mkdir(parents=True)
        (locks / "FEAT-0002.lock").write_text("task_id: FEAT-0002\n")
        wt = tmp_path / "wt"
        _git(repo, "worktree", "add", "-q", "-b", "feat/w", str(wt))
        r = _run(wt, "--entry-state", "FEAT-0002", env=_path_env(_py3_bin(tmp_path)))
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == "held", "worktree read a different lock registry"


class TestEntryStateRoundFixes:
    """Behaviours added when the Phase 159b adversarial round found nine
    surviving mutations and three triage defects in the first draft."""

    def test_closed_task_with_a_stale_lock_reports_closed_not_held(self, tmp_path):
        """Lock-before-index mis-triaged this: a done task with a leftover lock
        reported `held` → "another session owns this claim", sending the
        operator to takeover when the real action is stale-lock cleanup."""
        repo = _es_repo(tmp_path)
        locks = repo / "sysop" / "runtime" / "locks"
        locks.mkdir(parents=True)
        (locks / "FEAT-0003.lock").write_text("task_id: FEAT-0003\n")
        r = _es(repo, "FEAT-0003", tmp_path)
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == "closed:done"

    def test_bare_integer_is_refused_as_a_batch(self, tmp_path):
        """`/claim-task 116` is the exact claim-kind confusion the <CLAIM_ID>
        vocabulary exists to remove. Returning `absent` for it is the same
        "reads as not claimed" answer for every batch that Phase 156 fixed."""
        repo = _es_repo(tmp_path)
        r = _es(repo, "116", tmp_path)
        assert r.returncode == 1, (r.returncode, r.stdout, r.stderr)
        assert "review batch" in r.stderr
        assert "BATCH-116.lock" in r.stderr, "should name the normalised lock path"
        assert "absent" not in r.stdout

    def test_interpreter_stderr_cannot_pollute_the_token(self, tmp_path):
        """The contract is one token on stdout. `2>&1` merged interpreter noise
        into it — a consumer sitecustomize.py, a printing .pth, a conda/mise
        shim or a future PyYAML DeprecationWarning would each break it."""
        repo = _es_repo(tmp_path)
        sc = tmp_path / "sc"
        sc.mkdir()
        (sc / "sitecustomize.py").write_text(
            'import sys\nsys.stderr.write("interpreter noise\\n")\n')
        env = _path_env(_py3_bin(tmp_path))
        env["PYTHONPATH"] = str(sc)
        r = _run(repo, "--entry-state", "FEAT-0002", env=env)
        assert r.returncode == 0, r.stderr
        assert r.stdout == "resumable\n", repr(r.stdout)
        assert "interpreter noise" in r.stderr, "the noise should still be visible"

    def test_reads_the_main_repos_index_from_inside_a_worktree(self, tmp_path):
        """Claims are committed on main (Step 4d), so a worktree asking "can I
        claim this?" must get main's answer. Repointing this at $REPO_ROOT
        survived the first guard suite because the fixture worktree's index was
        identical to main's — so this test makes them differ."""
        repo = _es_repo(tmp_path)
        wt = tmp_path / "wt"
        _git(repo, "worktree", "add", "-q", "-b", "feat/w", str(wt))
        # Diverge the worktree's copy: it says open, main still says done.
        (wt / "tasks" / "index.yml").write_text(
            _ES_INDEX.replace("  - id: FEAT-0003\n    status: done",
                              "  - id: FEAT-0003\n    status: open"))
        r = _run(wt, "--entry-state", "FEAT-0003", env=_path_env(_py3_bin(tmp_path)))
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == "closed:done", (
            "a worktree-local index adjudicated the claim instead of main's"
        )
