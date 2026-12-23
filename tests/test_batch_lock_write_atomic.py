"""`batch_work.sh`'s `write_batch_lock`: the lock path holds nothing or the whole lock (`Q-802`).

The lock was written with `cat > "$lock_file" <<EOF`, so the redirect created the
file empty before its first byte, and a signal in between left an EMPTY
`BATCH-<n>.lock`: every lock reader parsed it as a lock with no fields, and a
re-run refused over it. The write now goes to a temporary file beside the locks
and is renamed into place.

The test does not pick the one point the filing found. It signals the claim at
EACH command `write_batch_lock` runs, one point per run, through exported-function
shims gated on `FUNCNAME[1]` (Phase 518's lesson: a shim exported into a script runs
in every process it starts, so it must fire at one known point, and it signals `$$`,
the script's own shell). After every run the lock is absent or complete, and the
tracker mutex is not held. Against the pre-fix script the `cat` point leaves a
0-byte lock, so the test fails there.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "core/companion/scripts"
SCRIPT = SCRIPTS / "batch_work.sh"

TRACKER = (
    "# Review Tasks\n\n"
    "### Batch 1 — One `Pending`\n\n> **Branch:** `feat/one`\n\n- [ ] a\n"
)
FIELDS = ("task_id", "status", "agent", "branch", "mode", "workspace", "started",
          "expires", "files_impacted", "plan_summary", "notes")
SHIMMED = ("cat", "printf", "mv", "rm", "date", "mkdir")


def _git(cwd, *args):
    return subprocess.run(["git", *args], cwd=str(cwd), check=True,
                          capture_output=True, text=True)


def _repo(root):
    root.mkdir(parents=True)
    subprocess.run(["git", "-c", "init.defaultBranch=main", "init", "-q", str(root)],
                   check=True, capture_output=True)
    for k, v in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(root, "config", k, v)
    (root / "review_tasks.md").write_text(TRACKER)
    sd = root / "sysop" / "scripts"
    sd.mkdir(parents=True)
    for name in ("review_index.py", "_log.py"):
        shutil.copy(SCRIPTS / name, sd / name)
    (root / ".gitignore").write_text("sysop/runtime/\n.claude/\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "seed")
    return root


def _shim(name):
    # Builtins only on the counting path (`read`, `echo`, `>|`, `>>`): the shim for
    # `printf` must not call itself, and `>|` because the lock write runs under
    # `set -C`. `command` reaches the real command. At the chosen point, by
    # SHIM_MODE: signal the script's own shell (the default), fail without running,
    # or run and then plant a symlink at the command's last operand.
    return (
        "() { if [ \"${FUNCNAME[1]}\" = write_batch_lock ]; then "
        "local _n=0; read -r _n < \"$SHIM_COUNT\" 2>/dev/null || _n=0; _n=$((_n + 1)); "
        f"echo \"$_n\" >| \"$SHIM_COUNT\"; echo {name} >> \"$SHIM_LOG\"; "
        "if [ \"$_n\" = \"$SHIM_AT\" ]; then "
        f"echo {name} >| \"$SHIM_FIRED\"; "
        "case \"$SHIM_MODE\" in "
        "fail) return 1 ;; "
        f"plant) command {name} \"$@\"; local _a; for _a; do :; done; "
        "ln -s \"$SHIM_VICTIM\" \"$_a\"; return 0 ;; "
        "*) kill -\"$SHIM_SIG\" $$; command sleep 1 ;; "
        "esac; fi; "
        f"fi; command {name} \"$@\"; }}"
    )


def _claim(repo, at, sig, scratch, mode="signal", victim=None):
    env = dict(os.environ)
    env.pop("WORKTREE_ROOT", None)
    env["WORKTREE_PREFIX"] = "bw"
    env.update(SHIM_AT=str(at), SHIM_SIG=sig, SHIM_MODE=mode,
               SHIM_VICTIM=str(victim or scratch / "victim"),
               SHIM_COUNT=str(scratch / "count"), SHIM_FIRED=str(scratch / "fired"),
               SHIM_LOG=str(scratch / "log"))
    for name in SHIMMED:
        env[f"BASH_FUNC_{name}%%"] = _shim(name)
    return subprocess.run(["bash", str(SCRIPT), "1"], cwd=str(repo), capture_output=True,
                          text=True, env=env, start_new_session=True, timeout=120)


def _points(tmp_path):
    """The gated calls of one unsignalled claim, in order (1-based positions)."""
    scratch = tmp_path / "s0"
    scratch.mkdir()
    r = _claim(_repo(tmp_path / "r0" / "proj"), 0, "TERM", scratch)
    assert r.returncode == 0, r.stdout + r.stderr
    return (scratch / "log").read_text().split()


def _locks(repo):
    return repo / "sysop" / "runtime" / "locks"


def _assert_whole_or_absent(repo, where):
    lock = _locks(repo) / "BATCH-1.lock"
    if lock.exists():
        text = lock.read_text()
        keys = {line.split(":", 1)[0] for line in text.splitlines() if ":" in line}
        missing = [f for f in FIELDS if f not in keys]
        assert not missing, f"{where}: a partial lock ({len(text)} bytes), missing {missing}"
    assert not (repo / "sysop" / "runtime" / "tracker.write.lock").exists(), (
        f"{where}: the tracker mutex is still held")


def test_the_shims_count_every_point_without_firing(tmp_path):
    """The control: with no point chosen the claim completes, and the count is real."""
    repo, scratch = _repo(tmp_path / "proj"), tmp_path / "s"
    scratch.mkdir()
    r = _claim(repo, 0, "TERM", scratch)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (scratch / "fired").exists()
    assert int((scratch / "count").read_text()) >= 4, "the shims saw too few calls to mean anything"
    _assert_whole_or_absent(repo, "control")
    assert (_locks(repo) / "BATCH-1.lock").is_file()
    assert [p.name for p in _locks(repo).iterdir() if p.name != "BATCH-1.lock"] == [], (
        "a completed write left its temporary file behind")


@pytest.mark.parametrize("sig", ["TERM", "HUP"])
def test_a_signal_at_any_point_leaves_no_partial_lock(tmp_path, sig):
    points = len(_points(tmp_path))

    fired = []
    for at in range(1, points + 1):
        # Each repo in its own parent: the worktree is a sibling, `../bw-batch-1`.
        repo, scratch = _repo(tmp_path / f"r{at}" / "proj"), tmp_path / f"s{at}"
        scratch.mkdir()
        r = _claim(repo, at, sig, scratch)
        assert (scratch / "fired").exists(), f"point {at} of {points} never fired"
        fired.append((scratch / "fired").read_text().strip())
        assert r.returncode != 0, f"point {at}: the claim survived {sig}\n{r.stdout}{r.stderr}"
        _assert_whole_or_absent(repo, f"{sig} at point {at} ({fired[-1]})")
        # Whatever the signal stranded is invisible to every lock reader's pattern.
        assert not [p for p in _locks(repo).glob("*.lock") if p.name != "BATCH-1.lock"]
        if fired[-1] == "mv":
            # Stopped just before the rename: the temporary file is in the locks
            # directory itself, so the rename never crosses a filesystem (a `mv`
            # across one copies, and a signal mid-copy would leave a partial lock).
            strays = [p.name for p in _locks(repo).iterdir()
                      if re.fullmatch(r"\.BATCH-1\.lock\.\d+\.tmp", p.name)]
            assert len(strays) == 1, sorted(p.name for p in _locks(repo).iterdir())
        if _locks(repo).is_dir():
            assert [p.name for p in _locks(repo).iterdir()
                    if re.match(r"^BATCH-\d+\.lock$", p.name) and p.name != "BATCH-1.lock"] == []
    assert "mv" in fired, f"the rename was never a signal point: {fired}"


def test_a_directory_at_the_lock_path_is_refused_not_filled(tmp_path):
    """`mv file dir` moves the file INTO the directory at exit 0; the write must refuse."""
    repo, scratch = _repo(tmp_path / "proj"), tmp_path / "s"
    scratch.mkdir()
    assert _claim(repo, 0, "TERM", scratch).returncode == 0
    lock = _locks(repo) / "BATCH-1.lock"
    lock.unlink()
    lock.mkdir()

    r = _claim(repo, 0, "TERM", scratch)  # `In Progress`: the re-attach path writes the lock

    assert r.returncode != 0, r.stdout + r.stderr
    assert "Could not write" in r.stderr and "batch lock not written" in r.stderr
    assert "Batch lock created" not in r.stdout
    assert list(lock.iterdir()) == [], "the lock body landed inside the directory"
    assert [p.name for p in _locks(repo).iterdir() if p.name.endswith(".tmp")] == []


def test_a_failed_write_removes_its_temporary_file(tmp_path):
    """The write's own failure arm: the redirect created the temporary file before
    the write failed, and the arm removes it and names the failure."""
    names = _points(tmp_path)
    at = len(names) - names[::-1].index("printf")  # the last `printf` is the write
    repo, scratch = _repo(tmp_path / "r1" / "proj"), tmp_path / "s1"
    scratch.mkdir()

    r = _claim(repo, at, "TERM", scratch, mode="fail")

    assert (scratch / "fired").read_text().strip() == "printf"
    assert r.returncode != 0, r.stdout + r.stderr
    assert "Could not write" in r.stderr and "batch lock not written" in r.stderr
    assert not (_locks(repo) / "BATCH-1.lock").exists()
    assert list(_locks(repo).iterdir()) == [], "the failure arm left its temporary file"


def test_a_file_planted_at_the_temporary_path_is_not_written_through(tmp_path):
    """`set -C`: a link to a regular file landing at the temporary path after the
    `rm` and before the write is refused, not followed, and never renamed into
    place as the lock."""
    names = _points(tmp_path)
    at = names.index("rm") + 1
    repo, scratch = _repo(tmp_path / "r1" / "proj"), tmp_path / "s1"
    scratch.mkdir()
    victim = scratch / "victim"
    victim.write_text("untouched\n")

    r = _claim(repo, at, "TERM", scratch, mode="plant", victim=victim)

    assert (scratch / "fired").read_text().strip() == "rm"
    assert victim.read_text() == "untouched\n", "the write followed the planted link"
    assert r.returncode != 0, r.stdout + r.stderr
    assert "Could not write" in r.stderr
    lock = _locks(repo) / "BATCH-1.lock"
    assert not lock.exists() and not lock.is_symlink()


def test_a_failed_write_on_the_reattach_path_stops_the_run(tmp_path):
    """A Pending claim re-checks the lock file itself after the write; the re-attach
    path (`In Progress`, lock gone) has only the function's own status, so a
    failure reported as success would carry on with no lock."""
    names = _points(tmp_path)
    at = len(names) - names[::-1].index("printf")
    repo, scratch = _repo(tmp_path / "r1" / "proj"), tmp_path / "s1"
    scratch.mkdir()
    assert _claim(repo, 0, "TERM", scratch).returncode == 0
    (_locks(repo) / "BATCH-1.lock").unlink()
    for f in ("count", "log"):
        (scratch / f).unlink()

    r = _claim(repo, at, "TERM", scratch, mode="fail")

    assert (scratch / "fired").read_text().strip() == "printf"
    assert r.returncode != 0, "a failed lock write let the re-attach finish\n" + r.stdout + r.stderr
    assert "Could not write" in r.stderr and "Batch lock created" not in r.stdout
    assert list(_locks(repo).iterdir()) == []


def _reattach(tmp_path):
    """A claimed batch whose lock is then removed: the next run is a re-attach."""
    names = _points(tmp_path)
    repo, scratch = _repo(tmp_path / "r1" / "proj"), tmp_path / "s1"
    scratch.mkdir()
    assert _claim(repo, 0, "TERM", scratch).returncode == 0
    (_locks(repo) / "BATCH-1.lock").unlink()
    for f in ("count", "log"):
        (scratch / f).unlink()
    return names, repo, scratch


def test_a_link_to_a_device_planted_at_the_temporary_path_is_not_renamed_into_place(tmp_path):
    """`set -C` writes through a link to a non-regular file (`/dev/null` here): the
    write succeeds and writes nothing. The check before the `mv` refuses it, so the
    lock path never becomes that link (lens A of the round: exit 0 and an empty lock
    on the re-attach path)."""
    names, repo, scratch = _reattach(tmp_path)

    r = _claim(repo, names.index("rm") + 1, "TERM", scratch, mode="plant", victim="/dev/null")

    assert (scratch / "fired").read_text().strip() == "rm"
    assert r.returncode != 0, r.stdout + r.stderr
    assert "Could not write" in r.stderr and "Batch lock created" not in r.stdout
    lock = _locks(repo) / "BATCH-1.lock"
    assert not lock.exists() and not lock.is_symlink()
    assert list(_locks(repo).iterdir()) == []


def test_an_empty_lock_is_replaced_on_reattach_not_adopted(tmp_path):
    """An empty lock an older version left behind is never a claim: a re-attach
    writes the whole lock over it instead of announcing it as present."""
    repo, scratch = _repo(tmp_path / "proj"), tmp_path / "s"
    scratch.mkdir()
    assert _claim(repo, 0, "TERM", scratch).returncode == 0
    lock = _locks(repo) / "BATCH-1.lock"
    lock.write_text("")

    r = _claim(repo, 0, "TERM", scratch)

    assert r.returncode == 0, r.stdout + r.stderr
    assert "left as-is" not in r.stdout and "Replacing an empty batch lock" in r.stdout
    _assert_whole_or_absent(repo, "re-attach over an empty lock")
    assert lock.stat().st_size > 0


def test_the_lock_body_is_exactly_the_template(tmp_path):
    """Byte for byte what the heredoc wrote: field order, the hint line, one final
    newline. Every lock reader parses this text."""
    repo, scratch = _repo(tmp_path / "proj"), tmp_path / "s"
    scratch.mkdir()
    assert _claim(repo, 0, "TERM", scratch).returncode == 0
    text = (_locks(repo) / "BATCH-1.lock").read_text()
    text = re.sub(r"(?m)^(workspace|started|expires): .*$", r"\1: X", text)
    assert text == (
        "task_id: BATCH-1\n"
        "status: in_progress\n"
        "agent: batch_work.sh\n"
        "branch: feat/one\n"
        "mode: worktree\n"
        "workspace: X\n"
        "started: X\n"
        "expires: X\n"
        "files_impacted:\n"
        "  - (update manually or via git diff --name-only refs/heads/main...HEAD)\n"
        '# plan_summary and notes are free text: quote a value that contains ": " '
        '(plan_summary: "a: b"), or every YAML reader of this lock (/sitrep, the '
        "collision checks) sees it as unreadable.\n"
        "plan_summary: (update with a one-line description of the work)\n"
        "notes:\n"
    )
