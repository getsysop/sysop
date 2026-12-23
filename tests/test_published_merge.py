"""`published_merge.py` (`Q-640`, Phase 536's round): Step 4a's published arm flattens its
`-s ours` merge of a recorded head, and drops it after a 4a-SKIP.

`tests/test_squash_provenance.py` runs the arm end to end from the skill text. This module holds
the script's own contract: what it preserves, and each refusal leaves the target where it was.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "core/companion/scripts/published_merge.py"
REF = "refs/sysop/merged-pr-heads/7"

_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k == "GIT_EXEC_PATH"}
_ENV.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
             "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_NOSYSTEM": "1", "HOME": "/nonexistent"})


def git(cwd: Path, *args: str, check: bool = True, env: dict | None = None) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, env=env or _ENV, capture_output=True, text=True)
    if check and r.returncode:
        raise AssertionError(f"git {' '.join(args)}: {r.stderr}")
    return r.stdout.strip()


def run(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, env=_ENV,
                          capture_output=True, text=True)


def _commit(w: Path, name: str, msg: str) -> None:
    (w / name).write_text(name + "\n")
    git(w, "add", name)
    git(w, "commit", "-qm", msg)


@pytest.fixture
def merged(tmp_path: Path) -> Path:
    """`main` with a recorded head H (one commit the target lacks), the `-s ours` merge of H, and
    the branch P merged on top of it, with a trailer: the arm's state before `flatten`."""
    w = tmp_path / "w"
    w.mkdir()
    git(w, "init", "-q", "-b", "main")
    _commit(w, "base.txt", "base")
    git(w, "checkout", "-q", "-b", "h")
    _commit(w, "h.txt", "landed by PR 7")
    git(w, "update-ref", REF, "HEAD")
    git(w, "checkout", "-q", "-b", "P", "main")
    _commit(w, "p.txt", "P work")
    git(w, "checkout", "-q", "main")
    git(w, "merge", "-q", "--no-ff", "-m", f"record {REF} as landed", "-s", "ours", REF)
    author = {**_ENV, "GIT_AUTHOR_NAME": "Ann", "GIT_AUTHOR_EMAIL": "ann@x",
              "GIT_AUTHOR_DATE": "1700000000 +0000"}
    git(w, "merge", "-q", "--no-ff", "-m", "merge P (published — not rebased)", "-m",
        "Ticket: X-1", "refs/heads/P", env=author)
    return w


def test_flatten_keeps_the_tree_message_and_author_and_drops_the_record(merged: Path) -> None:
    head, tree = git(merged, "rev-parse", "HEAD"), git(merged, "rev-parse", "HEAD^{tree}")
    base = git(merged, "rev-parse", "HEAD^1^1")
    r = run(merged, "flatten", "main", "P", REF)
    assert r.returncode == 0 and r.stdout.startswith("FLATTENED: main at "), r.stdout
    assert r.stdout.rstrip().endswith(f"the -s ours merge of {REF} is gone"), r.stdout
    assert git(merged, "rev-parse", "HEAD^{tree}") == tree
    assert git(merged, "rev-parse", "HEAD^1") == base
    assert git(merged, "rev-parse", "HEAD^2") == git(merged, "rev-parse", "refs/heads/P")
    assert subprocess.run(["git", "merge-base", "--is-ancestor", REF, "HEAD"], cwd=merged,
                          env=_ENV).returncode == 1, "the recorded head is still an ancestor"
    assert git(merged, "log", "-1", "--format=%B") == git(merged, "log", "-1", "--format=%B", head)
    assert git(merged, "log", "-1", "--format=%an <%ae> %ad", "--date=raw") == "Ann <ann@x> 1700000000 +0000"
    assert git(merged, "status", "--porcelain") == ""
    assert "published_merge: flatten" in git(merged, "reflog", "-1", "main")


def test_flatten_refuses_a_second_run_and_changes_nothing(merged: Path) -> None:
    assert run(merged, "flatten", "main", "P", REF).returncode == 0
    head = git(merged, "rev-parse", "HEAD")
    r = run(merged, "flatten", "main", "P", REF)
    assert r.returncode == 2 and "is not a merge of " + REF in r.stdout, r.stdout
    assert git(merged, "rev-parse", "HEAD") == head


@pytest.mark.parametrize("args, code, words", [
    (("main", "Q", REF), 2, "refs/heads/Q"),                      # no such branch
    (("main", "base", REF), 2, None),                             # not the merge of that branch
    (("main", "P", "refs/heads/P"), 2, "is not a merge of refs/heads/P"),  # the record merged another commit
    (("main", "P", "<ref>"), 3, "write the operand out"),
    (("main", "", REF), 3, "write the operand out"),
    (("main", "P"), 2, "usage"),
])
def test_flatten_refusals_leave_the_target(merged: Path, args, code, words) -> None:
    git(merged, "branch", "base", "HEAD^1^1")
    head = git(merged, "rev-parse", "HEAD")
    r = run(merged, "flatten", *args)
    assert r.returncode == code, r.stdout
    assert r.stdout.startswith("STOP:") and (words is None or words in r.stdout), r.stdout
    assert git(merged, "rev-parse", "HEAD") == head


def test_flatten_refuses_another_checked_out_branch(merged: Path) -> None:
    head = git(merged, "rev-parse", "refs/heads/main")
    git(merged, "checkout", "-q", "P")
    r = run(merged, "flatten", "main", "P", REF)
    assert r.returncode == 2 and "not refs/heads/main" in r.stdout, r.stdout
    assert git(merged, "rev-parse", "refs/heads/main") == head


def test_flatten_refuses_a_merge_in_progress(merged: Path) -> None:
    git(merged, "reset", "-q", "--hard", "HEAD^1")
    git(merged, "checkout", "-q", "P")
    (merged / "base.txt").write_text("P side\n")
    git(merged, "commit", "-qam", "P edits base")
    git(merged, "checkout", "-q", "main")
    (merged / "base.txt").write_text("main side\n")
    git(merged, "commit", "-qam", "main edits base")
    assert subprocess.run(["git", "merge", "--no-ff", "-m", "m", "refs/heads/P"], cwd=merged,
                          env=_ENV, capture_output=True).returncode != 0
    head = git(merged, "rev-parse", "HEAD")
    r = run(merged, "flatten", "main", "P", REF)
    assert r.returncode == 2 and "still in progress" in r.stdout, r.stdout
    assert git(merged, "rev-parse", "HEAD") == head


def test_a_record_that_changes_files_is_refused(tmp_path: Path) -> None:
    """A real merge of the head, not `-s ours`: flattening it would keep the head's content
    with no parent naming it, so it is refused."""
    w = tmp_path / "w"
    w.mkdir()
    git(w, "init", "-q", "-b", "main")
    _commit(w, "base.txt", "base")
    git(w, "checkout", "-q", "-b", "h")
    _commit(w, "h.txt", "landed")
    git(w, "update-ref", REF, "HEAD")
    git(w, "checkout", "-q", "-b", "P", "main")
    _commit(w, "p.txt", "P")
    git(w, "checkout", "-q", "main")
    git(w, "merge", "-q", "--no-ff", "-m", "real merge", REF)
    git(w, "merge", "-q", "--no-ff", "-m", "merge P", "refs/heads/P")
    head = git(w, "rev-parse", "HEAD")
    r = run(w, "flatten", "main", "P", REF)
    assert r.returncode == 2 and "changes files" in r.stdout, r.stdout
    assert git(w, "rev-parse", "HEAD") == head


def test_drop_takes_the_target_back_and_keeps_a_dirty_file(merged: Path) -> None:
    git(merged, "reset", "-q", "--hard", "HEAD^1")       # as after `git merge --abort`
    base = git(merged, "rev-parse", "HEAD^1")
    (merged / "base.txt").write_text("another session's edit\n")
    r = run(merged, "drop", "main", REF)
    assert r.returncode == 0 and r.stdout.startswith("DROPPED:"), r.stdout
    assert git(merged, "rev-parse", "HEAD") == base
    assert (merged / "base.txt").read_text() == "another session's edit\n"
    r = run(merged, "drop", "main", REF)
    assert r.returncode == 2 and git(merged, "rev-parse", "HEAD") == base


def test_flatten_refuses_a_target_that_moved_under_it(merged: Path, monkeypatch, capsys) -> None:
    """`update-ref` is given the old value: a target another writer moved between the read and
    the write is left where that writer put it, and the run stops."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("published_merge", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.chdir(merged)
    monkeypatch.setattr(mod, "GIT_ENV", _ENV)
    real = mod.git
    moved = git(merged, "rev-parse", "HEAD^1")

    def racing(*args, **kw):
        if args[:1] == ("update-ref",):
            subprocess.run(["git", "update-ref", "refs/heads/main", moved], cwd=merged, env=_ENV, check=True)
        return real(*args, **kw)

    monkeypatch.setattr(mod, "git", racing)
    with pytest.raises(SystemExit) as e:
        mod.main(["flatten", "main", "P", REF])
    assert e.value.code == 2 and "update-ref" in capsys.readouterr().out
    assert git(merged, "rev-parse", "refs/heads/main") == moved


def test_flatten_says_when_the_branch_itself_holds_the_head(tmp_path: Path) -> None:
    """A branch cut after the head (it holds the head's commits): the head stays an ancestor
    through the branch, and `FLATTENED:` says so rather than claiming it is gone."""
    w = tmp_path / "w"
    w.mkdir()
    git(w, "init", "-q", "-b", "main")
    _commit(w, "base.txt", "base")
    git(w, "checkout", "-q", "-b", "h")
    _commit(w, "h.txt", "landed by PR 7")
    git(w, "update-ref", REF, "HEAD")
    git(w, "checkout", "-q", "-b", "P")
    _commit(w, "p.txt", "P work, on the head")
    git(w, "checkout", "-q", "main")
    git(w, "merge", "-q", "--no-ff", "-m", "record", "-s", "ours", REF)
    git(w, "merge", "-q", "--no-ff", "-m", "merge P", "refs/heads/P")
    r = run(w, "flatten", "main", "P", REF)
    assert r.returncode == 0, r.stdout
    assert r.stdout.rstrip().endswith(f"is gone (P itself holds {REF})"), r.stdout


@pytest.mark.parametrize("args, code", [(("main", "<ref>"), 3), (("main",), 2), (("", REF), 3)])
def test_drop_refusals_leave_the_target(merged: Path, args, code) -> None:
    git(merged, "reset", "-q", "--hard", "HEAD^1")
    head = git(merged, "rev-parse", "HEAD")
    r = run(merged, "drop", *args)
    assert r.returncode == code and r.stdout.startswith("STOP:"), r.stdout
    assert git(merged, "rev-parse", "HEAD") == head


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="needs ssh-keygen for an SSH signing key")
def test_flatten_keeps_a_signed_merge_signed_and_clean(merged: Path) -> None:
    """With `log.showSignature`, `git log` writes its signature check into `%an` and `%B`: the
    author and message are read from the commit object, and a signed merge stays signed."""
    key = merged.parent / "key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    (merged.parent / "allowed").write_text("t@t " + (merged.parent / "key.pub").read_text())
    for k, v in (("gpg.format", "ssh"), ("user.signingkey", str(key)), ("commit.gpgSign", "true"),
                 ("gpg.ssh.allowedSignersFile", str(merged.parent / "allowed")),
                 ("log.showSignature", "true")):
        git(merged, "config", k, v)
    git(merged, "reset", "-q", "--hard", "HEAD^1^1")
    git(merged, "merge", "-q", "--no-ff", "-m", f"record {REF} as landed", "-s", "ours", REF)
    git(merged, "merge", "-q", "--no-ff", "-m", "merge P (published — not rebased)", "refs/heads/P")
    raw = lambda: git(merged, "cat-file", "commit", "HEAD")  # noqa: E731
    before = raw()
    assert "\ngpgsig " in before, "fixture: the merge was not signed"
    assert run(merged, "flatten", "main", "P", REF).returncode == 0
    after = raw()
    assert "\ngpgsig " in after
    assert after.split("\n\n", 1)[1] == before.split("\n\n", 1)[1], "the message changed"
    author = lambda c: next(ln for ln in c.splitlines() if ln.startswith("author "))  # noqa: E731
    assert author(after) == author(before)


def test_flatten_reads_the_branch_not_a_same_named_tag(merged: Path) -> None:
    git(merged, "tag", "P", "HEAD^1^1")
    git(merged, "tag", "main", "HEAD^1^1")
    r = run(merged, "flatten", "main", "P", REF)
    assert r.returncode == 0, r.stdout
    assert git(merged, "rev-parse", "HEAD^2") == git(merged, "rev-parse", "refs/heads/P")


def test_drop_refuses_a_merge_in_progress(merged: Path) -> None:
    """A STOP leaves the branch merge in progress over the record commit: `drop` refuses there,
    so the stop names it as the follow-up after `git merge --abort`."""
    git(merged, "reset", "-q", "--hard", "HEAD^1")
    (merged / "base.txt").write_text("main side\n")
    git(merged, "commit", "-qam", "main edits base")
    git(merged, "checkout", "-q", "P")
    (merged / "base.txt").write_text("P side\n")
    git(merged, "commit", "-qam", "P edits base")
    git(merged, "checkout", "-q", "main")
    assert subprocess.run(["git", "merge", "--no-ff", "-m", "m", "refs/heads/P"], cwd=merged,
                          env=_ENV, capture_output=True).returncode != 0
    head = git(merged, "rev-parse", "HEAD")
    r = run(merged, "drop", "main", REF)
    assert r.returncode == 2 and "still in progress" in r.stdout, r.stdout
    assert git(merged, "rev-parse", "HEAD") == head
