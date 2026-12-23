"""`close_batch.sh` stops on another writer's staged change (`Q-804` (a), Phase 526).

The close-batch commit is a plain `git commit`, so it took everything staged in the shared
primary checkout under `docs: close Batch <N>`: most often a claim's `tasks/index.yml` flip,
left staged by a failed `claim_task.sh --commit-claim`. On Wade's answer of 2026-12-09
("Anything but review_tasks.md"), the script refuses when anything but `review_tasks.md` is
staged: before it writes anything, and again just before the commit, where it leaves its own
flip staged so the documented re-run resumes the commit once the other change is gone.
"""
import os
import shutil
import subprocess

from test_close_batch_sh import _git, _head, _repo, _run


def _staged(repo):
    return subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=str(repo),
                          capture_output=True, text=True).stdout.split()


def _subject(repo):
    return subprocess.run(["git", "log", "-1", "--pretty=%s"], cwd=str(repo),
                          capture_output=True, text=True).stdout.strip()


def _stage_index_flip(repo):
    (repo / "tasks").mkdir(exist_ok=True)
    (repo / "tasks" / "index.yml").write_text("tasks: []\n")
    _git(repo, "add", "tasks/index.yml")


def test_a_change_staged_before_the_run_stops_it_with_nothing_written(tmp_path):
    repo = _repo(tmp_path / "repo")
    before_text = (repo / "review_tasks.md").read_text()
    before = _head(repo)
    _stage_index_flip(repo)
    r = _run(repo, "1")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "Staged changes besides review_tasks.md" in r.stderr
    assert "tasks/index.yml" in r.stderr
    assert "Nothing was written" in r.stderr
    assert (repo / "review_tasks.md").read_text() == before_text
    assert _head(repo) == before
    assert _staged(repo) == ["tasks/index.yml"], "the other writer's change was touched"


def test_a_staged_review_tasks_alone_is_not_refused(tmp_path):
    """Only what the commit is not for stops it: the tracker itself may be staged."""
    repo = _repo(tmp_path / "repo")
    with open(repo / "review_tasks.md", "a") as fh:
        fh.write("\n")
    _git(repo, "add", "review_tasks.md")
    r = _run(repo, "1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _subject(repo) == "docs: close Batch 1"


def test_a_change_staged_mid_run_stops_the_commit_and_the_rerun_resumes(tmp_path):
    """A `git` shim stages a foreign file right after the close stages its own flip: the
    commit-time check stops, leaves the flip staged, and the re-run it names resumes."""
    repo = _repo(tmp_path / "repo")
    before = _head(repo)
    real = shutil.which("git")
    shim = tmp_path / "shim"
    shim.mkdir()
    once = shim / "once"
    (repo / "foreign.txt").write_text("another writer\n")
    (shim / "git").write_text(
        "#!/bin/bash\n"
        f'"{real}" "$@"; rc=$?\n'
        f'case " $* " in *"add -- review_tasks.md"*) if [[ ! -e "{once}" ]]; then : > "{once}"; '
        f'"{real}" -C "{repo}" add foreign.txt; fi ;; esac\n'
        "exit $rc\n")
    (shim / "git").chmod(0o755)
    env = dict(os.environ, PATH=f"{shim}:{os.environ['PATH']}")
    r = subprocess.run(["bash", str(_run.__globals__["SCRIPT"]), "1"], cwd=str(repo),
                       capture_output=True, text=True, env=env)
    assert once.exists(), "the shim never fired, so this test exercised nothing"
    assert r.returncode == 1, r.stdout + r.stderr
    assert "foreign.txt" in r.stderr
    assert "Nothing was committed" in r.stderr
    assert "close_batch.sh 1" in r.stderr, "the refusal must name the re-run that resumes"
    assert _head(repo) == before
    assert sorted(_staged(repo)) == ["foreign.txt", "review_tasks.md"]

    _git(repo, "reset", "-q", "--", "foreign.txt")  # its owner takes it back
    r = _run(repo, "1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Commit resumed for: 1" in r.stdout
    assert _subject(repo) == "docs: close Batch 1"
    files = subprocess.run(["git", "show", "--name-only", "--format=", "HEAD"], cwd=str(repo),
                           capture_output=True, text=True).stdout.split()
    assert files == ["review_tasks.md"]


def test_a_dry_run_is_not_refused(tmp_path):
    repo = _repo(tmp_path / "repo")
    _stage_index_flip(repo)
    r = _run(repo, "--dry-run", "1")
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_run_that_writes_nothing_is_not_stopped(tmp_path):
    """Round lens A, M3: Step 6's re-run over an already-merged batch only releases its lock
    and commits nothing, so another writer's staged change is not its business. The check
    runs before the run's first rewrite of review_tasks.md, not before every run."""
    repo = _repo(tmp_path / "repo")
    locks = repo / "sysop" / "runtime" / "locks"
    locks.mkdir(parents=True)
    lock = locks / "BATCH-2.lock"
    lock.write_text("batch: 2\n")
    (repo / "mywork.py").write_text("x = 1\n")
    _git(repo, "add", "mywork.py")
    before = _head(repo)
    r = _run(repo, "2")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Staged changes besides review_tasks.md" not in r.stderr
    assert not lock.exists(), r.stdout
    assert _head(repo) == before
    assert _staged(repo) == ["mywork.py"]
