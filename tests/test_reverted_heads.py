"""`Q-641`, Phase 537: a recorded PR head whose squash was reverted on the default branch.

`refs/sysop/merged-pr-heads/<PR>` tells every reader that the head's commits are in the default
branch. After a revert they are not, and Step 4a's replay, Step 2a's landed check and Step 4c's
task close all still read them as landed. `reverted_heads.py` checks the heads a local branch
shares commits with, at `/review-close` Step 1-pre and in `/sitrep`, and stops the close on one
whose change is undone.

The scratch cases are the nine Phase 537 measured the check on (a git revert, a hand-made revert
past moved neighbours, a partial revert, a revert edited later, a squash that holds a revert with
other work; and, in effect, a re-land, a neighbour edit, a later edit of the PR's own line, a
deletion-only squash), plus the scope, blind, record-exclusion and fetch rules.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "core/companion/scripts"
SCRIPT = SCRIPTS / "reverted_heads.py"

_ENV = {k: v for k, v in os.environ.items()
        if not k.startswith("GIT_") or k in ("GIT_EXEC_PATH",)}
_ENV.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
             "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_NOSYSTEM": "1", "HOME": "/nonexistent"})

F = "".join(f"line {i}\n" for i in range(1, 41))
G = "keep\nold-a\nold-b\nkeep2\n"
HEAD_REF = "refs/sysop/merged-pr-heads/1"


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, env=_ENV, capture_output=True, text=True)
    assert r.returncode == 0, f"git {' '.join(args)} failed: {r.stderr}"
    return r.stdout


def edit(repo, path, old, new):
    p = repo / path
    text = p.read_text()
    assert text.count(old) == 1, (path, old)
    p.write_text(text.replace(old, new))


def run(repo, *args):
    r = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=repo, env=_ENV,
                       capture_output=True, text=True)
    return r.returncode, r.stdout


def squashed(tmp_path, change=None, keep_branch=True, base_f=F):
    """main with f.txt and g.txt; branch `pr` changes them, its head is recorded as PR #1,
    and main gets an unrelated commit and then the PR's squash."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    if isinstance(base_f, bytes):
        (repo / "f.txt").write_bytes(base_f)
    else:
        (repo / "f.txt").write_text(base_f)
    (repo / "g.txt").write_text(G)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    git(repo, "checkout", "-qb", "pr")
    if change:
        change(repo)
    else:
        edit(repo, "f.txt", "line 10\n", "PR change A\n")
        edit(repo, "f.txt", "line 30\n", "PR change B\n")
        with open(repo / "g.txt", "a") as fh:
            fh.write("new-pr-line\n")
    git(repo, "commit", "-qam", "pr work")
    git(repo, "update-ref", HEAD_REF, "HEAD")
    git(repo, "checkout", "-q", "main")
    (repo / "o.txt").write_text("other\n")
    git(repo, "add", "o.txt")
    git(repo, "commit", "-qm", "other")
    git(repo, "merge", "-q", "--squash", "pr")
    git(repo, "commit", "-qm", "pr work (#1)")
    if not keep_branch:
        git(repo, "branch", "-D", "pr")
    return repo


def verdict(repo, *args):
    code, out = run(repo, "main", *args)
    lines = [ln for ln in out.splitlines()
             if ln.startswith(("REVERTED:", "IN EFFECT:", "BLIND:"))]
    return code, lines, out


def test_a_git_revert_stops(tmp_path):
    repo = squashed(tmp_path)
    git(repo, "revert", "--no-edit", "HEAD")
    code, lines, out = verdict(repo)
    assert code == 4, out
    assert lines[0].startswith("REVERTED: #1 — its change to f.txt"), out
    assert f"  fix: git update-ref -d {HEAD_REF}" in out
    assert f'  restore: git fetch origin "refs/pull/1/head:{HEAD_REF}"' in out
    assert "REVERTED HEADS: 1 of 1 in scope" in out


def test_a_hand_made_revert_past_moved_neighbours_stops(tmp_path):
    repo = squashed(tmp_path)
    edit(repo, "f.txt", "line 12\n", "line 12 moved\n")
    (repo / "f.txt").write_text("inserted top\n" + (repo / "f.txt").read_text())
    git(repo, "commit", "-qam", "neighbour")
    edit(repo, "f.txt", "PR change A\n", "line 10\n")
    edit(repo, "f.txt", "PR change B\n", "line 30\n")
    edit(repo, "g.txt", "new-pr-line\n", "")
    git(repo, "commit", "-qam", "undo by hand")
    assert verdict(repo)[0] == 4


def test_a_partial_revert_stops(tmp_path):
    repo = squashed(tmp_path)
    edit(repo, "f.txt", "PR change B\n", "line 30\n")
    git(repo, "commit", "-qam", "partial undo")
    assert verdict(repo)[0] == 4


def test_a_revert_edited_later_still_stops(tmp_path):
    repo = squashed(tmp_path)
    git(repo, "revert", "--no-edit", "HEAD")
    edit(repo, "f.txt", "line 10\n", "line 10 edited later\n")
    git(repo, "commit", "-qam", "later edit")
    assert verdict(repo)[0] == 4


def test_a_revert_squashed_with_other_work_stops(tmp_path):
    repo = squashed(tmp_path)
    git(repo, "revert", "--no-commit", "HEAD")
    with open(repo / "o.txt", "a") as fh:
        fh.write("extra\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "revert plus fix (#2)")
    assert verdict(repo)[0] == 4


@pytest.mark.parametrize("case", ["re-land", "neighbour", "own line improved", "untouched"])
def test_work_still_in_effect_does_not_stop(tmp_path, case):
    repo = squashed(tmp_path)
    if case == "re-land":
        git(repo, "revert", "--no-edit", "HEAD")
        edit(repo, "f.txt", "line 10\n", "PR change A\n")
        edit(repo, "f.txt", "line 30\n", "PR change B\n")
        with open(repo / "g.txt", "a") as fh:
            fh.write("new-pr-line\n")
        git(repo, "commit", "-qam", "re-land")
    elif case == "neighbour":
        edit(repo, "f.txt", "line 11\n", "line 11 neighbour\n")
        git(repo, "commit", "-qam", "neighbour")
    elif case == "own line improved":
        edit(repo, "f.txt", "PR change A\n", "PR change A, improved\n")
        git(repo, "commit", "-qam", "improve")
    code, lines, out = verdict(repo)
    assert code == 0, out
    assert lines == ["IN EFFECT: #1 — held by pr"], out


def test_a_deletion_only_squash_reads_in_effect_and_its_revert_stops(tmp_path):
    def delete(repo):
        edit(repo, "f.txt", "".join(f"line {i}\n" for i in range(10, 15)), "")
    repo = squashed(tmp_path, change=delete)
    assert verdict(repo)[0] == 0
    git(repo, "revert", "--no-edit", "HEAD")
    assert verdict(repo)[0] == 4


def test_a_created_file_deleted_again_stops(tmp_path):
    def create(repo):
        (repo / "new.txt").write_text("fresh\n")
        git(repo, "add", "new.txt")
    repo = squashed(tmp_path, change=create)
    assert verdict(repo)[0] == 0
    git(repo, "rm", "-q", "new.txt")
    git(repo, "commit", "-qm", "drop it")
    assert verdict(repo)[0] == 4


def test_an_addition_only_head_reads_blind_and_does_not_stop(tmp_path):
    def append(repo):
        with open(repo / "g.txt", "a") as fh:
            fh.write("appended\n")
    repo = squashed(tmp_path, change=append)
    git(repo, "revert", "--no-edit", "HEAD")
    code, lines, out = verdict(repo)
    assert code == 0, out
    assert lines[0].startswith("BLIND: #1 — no hunk of its change outside tasks/ and sysop/ removes a non-blank line or creates a file"), out
    assert f"git update-ref -d {HEAD_REF}" in lines[0]


def test_record_paths_are_not_judged(tmp_path):
    def records(repo):
        (repo / "tasks").mkdir()
        (repo / "tasks/index.yml").write_text("a: open\n")
        (repo / "sysop").mkdir()
        (repo / "sysop/x.md").write_text("x\n")
        git(repo, "add", "-A")
    repo = squashed(tmp_path, change=records)
    (repo / "tasks/index.yml").unlink()
    git(repo, "commit", "-qam", "records move on")
    code, lines, out = verdict(repo)
    assert code == 0, out
    assert lines[0].startswith("BLIND: #1"), out


def test_a_head_no_local_branch_shares_is_out_of_scope(tmp_path):
    repo = squashed(tmp_path, keep_branch=False)
    git(repo, "revert", "--no-edit", "HEAD")
    # a branch past the target that shares nothing with the head
    git(repo, "checkout", "-qb", "other")
    (repo / "other.txt").write_text("x\n")
    git(repo, "add", "other.txt")
    git(repo, "commit", "-qm", "other work")
    git(repo, "checkout", "-q", "main")
    code, lines, out = verdict(repo)
    assert (code, lines) == (0, []), out
    assert "REVERTED HEADS: 0 of 0 in scope" in out


def test_a_branch_inside_the_head_puts_it_in_scope(tmp_path):
    """The readers' direction: the head contains the branch's tip (Step 2a step 0b)."""
    repo = squashed(tmp_path)
    git(repo, "branch", "-f", "inner", "pr~0")
    git(repo, "branch", "-D", "pr")
    git(repo, "revert", "--no-edit", "HEAD")
    code, lines, out = verdict(repo)
    assert code == 4 and "held by inner" in lines[0], out


def test_a_branch_built_on_the_head_puts_it_in_scope(tmp_path):
    """The other direction: the branch holds the head and goes past it (Step 4a's replay)."""
    repo = squashed(tmp_path)
    git(repo, "checkout", "-qb", "next", HEAD_REF)
    (repo / "n.txt").write_text("next\n")
    git(repo, "add", "n.txt")
    git(repo, "commit", "-qm", "next work")
    git(repo, "checkout", "-q", "main")
    git(repo, "branch", "-D", "pr")
    git(repo, "revert", "--no-edit", "HEAD")
    code, lines, out = verdict(repo)
    assert code == 4 and "held by next" in lines[0], out


def test_the_users_diff_config_does_not_change_the_patch(tmp_path):
    repo = squashed(tmp_path)
    for k, v in (("color.ui", "always"), ("color.diff", "always"), ("diff.noprefix", "true"),
                 ("diff.mnemonicPrefix", "true"), ("diff.context", "0"),
                 ("diff.external", "false")):
        git(repo, "config", k, v)
    assert verdict(repo)[0] == 0
    git(repo, "revert", "--no-edit", "HEAD")
    assert verdict(repo)[0] == 4


def test_non_utf8_lines_are_judged(tmp_path):
    """The removed line holds the byte: a forward apply has to match it."""
    base = F.replace("line 10\n", "caf\xe9 10\n").encode("latin-1")
    def ascii_(repo):
        (repo / "f.txt").write_bytes(base.replace(b"caf\xe9 10\n", b"cafe 10\n"))
    repo = squashed(tmp_path, change=ascii_, base_f=base)
    assert verdict(repo)[0] == 0
    git(repo, "revert", "--no-edit", "HEAD")
    assert verdict(repo)[0] == 4


def test_the_check_writes_nothing_to_the_index_or_worktree(tmp_path):
    repo = squashed(tmp_path)
    git(repo, "revert", "--no-edit", "HEAD")
    (repo / "f.txt").write_text("dirty\n")
    before = git(repo, "status", "--porcelain"), (repo / ".git/index").read_bytes()
    assert verdict(repo)[0] == 4
    assert (git(repo, "status", "--porcelain"), (repo / ".git/index").read_bytes()) == before


def test_fetch_reads_a_revert_only_the_remote_has(tmp_path):
    origin = tmp_path / "origin.git"
    repo = squashed(tmp_path)
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", "-b", "main", str(origin), str(other))
    git(other, "revert", "--no-edit", "HEAD")
    git(other, "push", "-q", "origin", "main")
    code, lines, out = verdict(repo)
    assert code == 0 and "fetched now" not in out, out
    code, lines, out = verdict(repo, "--fetch")
    assert code == 4 and "fetched now" in out, out


def test_fetch_is_skipped_with_no_head_in_scope(tmp_path):
    repo = squashed(tmp_path, keep_branch=False)
    git(repo, "remote", "add", "origin", str(tmp_path / "absent.git"))
    code, out = run(repo, "main", "--fetch")
    assert code == 0 and "FETCH FAILED" not in out, out


def test_a_failed_fetch_is_reported_and_the_last_copy_checked(tmp_path):
    repo = squashed(tmp_path)
    git(repo, "remote", "add", "origin", str(tmp_path / "absent.git"))
    git(repo, "revert", "--no-edit", "HEAD")
    git(repo, "update-ref", "refs/remotes/origin/main", "main")
    code, out = run(repo, "main", "--fetch")
    assert code == 4, out
    assert out.startswith("FETCH FAILED: "), out
    assert "TARGET: refs/remotes/origin/main" in out


@pytest.mark.parametrize("args", [[], ["<default branch>"], ["-x"], ["a", "b"], [""]])
def test_an_unusable_operand_stops(tmp_path, args):
    repo = squashed(tmp_path)
    code, out = run(repo, *args)
    assert code == 3 and "STOP" in out, out
    if args == ["<default branch>"]:
        assert "write the default branch out" in out, out


def test_sitrep_reads_the_same_check(tmp_path):
    sys.path.insert(0, str(SCRIPTS))
    try:
        import reverted_heads
    finally:
        sys.path.remove(str(SCRIPTS))
    repo = squashed(tmp_path)
    git(repo, "revert", "--no-edit", "HEAD")
    res = reverted_heads.check(str(repo), "main")
    assert [(h["pr"], h["verdict"], h["branches"]) for h in res["heads"]] == \
        [("1", "reverted", ["pr"])]
    assert res["fetched"] is None


def _sitrep(repo):
    import json
    r = subprocess.run([sys.executable, str(SCRIPTS / "sitrep_survey.py"), "--json"], cwd=repo,
                       env=_ENV, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return [d for d in json.loads(r.stdout)["discrepancies"] if "recorded PR head" in d["kind"]]


def test_sitrep_warns_on_a_reverted_head_without_fetching(tmp_path):
    repo = squashed(tmp_path)
    git(repo, "remote", "add", "origin", str(tmp_path / "absent.git"))
    assert _sitrep(repo) == []
    git(repo, "revert", "--no-edit", "HEAD")
    (d,) = _sitrep(repo)
    assert d["kind"] == "recorded PR head reverted"
    assert "PR #1's change to f.txt is undone on refs/heads/main (refs/heads/main at " in d["detail"]
    assert d["suggestion"].startswith(f"if the squash was reverted: git update-ref -d {HEAD_REF}")


def test_sitrep_names_a_blind_head(tmp_path):
    def append(repo):
        with open(repo / "g.txt", "a") as fh:
            fh.write("appended\n")
    repo = squashed(tmp_path, change=append)
    (d,) = _sitrep(repo)
    assert d["kind"] == "recorded PR head unchecked"
    assert "PR #1: no hunk of its change outside tasks/ and sysop/ removes a non-blank line" in d["detail"]


def test_step_1_pre_runs_the_command_as_written(tmp_path):
    """The fenced command in Step 1-pre, placeholder substituted as the step says, run from a
    consumer's top level: it stops on a reverted head."""
    import re
    sys.path.insert(0, str(REPO / "tests"))
    from skill_runner_text import text_of
    text = text_of(REPO / "core/skills/review-close/SKILL.md")
    (cmd,) = re.findall(r"```bash\n(python3 sysop/scripts/reverted_heads\.py [^\n]*)\n```", text)
    assert cmd == 'python3 sysop/scripts/reverted_heads.py "<default branch>" --fetch'
    repo = squashed(tmp_path)
    (repo / "sysop/scripts").mkdir(parents=True)
    (repo / "sysop/scripts/reverted_heads.py").write_bytes(SCRIPT.read_bytes())
    git(repo, "revert", "--no-edit", "HEAD")
    r = subprocess.run(["/bin/bash", "-c", cmd.replace("<default branch>", "main")], cwd=repo,
                       env=_ENV, capture_output=True, text=True)
    assert r.returncode == 4 and "REVERTED: #1" in r.stdout, r.stdout + r.stderr


def test_a_line_that_recurs_elsewhere_is_not_read_as_back(tmp_path):
    """The PR changed one of two identical blocks. Its hunk still applies forward at the other
    block, and also in reverse: the change is in effect, so the reverse check decides."""
    block = "".join(f"a{i}\n" for i in range(1, 8))
    # Off the file's edges: a hunk with no leading context is anchored to the start.
    two = "top\n" * 5 + block + "mid\n" * 5 + block + "end\n" * 5
    def change(repo):
        (repo / "f.txt").write_text(two.replace("a4\n", "X\n", 1))
    repo = squashed(tmp_path, change=change, base_f=two)
    # main edits the file elsewhere, so it differs from the head and is judged at all
    (repo / "f.txt").write_text((repo / "f.txt").read_text()[:-4] + "fin\n")
    git(repo, "commit", "-qam", "later edit")
    code, lines, out = verdict(repo)
    assert (code, lines) == (0, ["IN EFFECT: #1 — held by pr"]), out


def test_a_pure_rename_is_judged_as_a_delete_and_a_create(tmp_path):
    def rename(repo):
        git(repo, "mv", "g.txt", "h.txt")
    repo = squashed(tmp_path, change=rename)
    code, lines, out = verdict(repo)
    assert (code, lines) == (0, ["IN EFFECT: #1 — held by pr"]), out
    git(repo, "revert", "--no-edit", "HEAD")
    assert verdict(repo)[0] == 4


def test_sitrep_names_a_check_that_failed(tmp_path, monkeypatch):
    sys.path.insert(0, str(SCRIPTS))
    try:
        import reverted_heads
        import sitrep_survey
    finally:
        sys.path.remove(str(SCRIPTS))
    def boom(root, default, fetch=False):
        raise reverted_heads.GitFailed("git rev-list failed: bad object")
    monkeypatch.setattr(sitrep_survey.reverted_heads, "check", boom)
    (d,) = sitrep_survey._reverted_head_lines(tmp_path, "main")
    assert d.kind == "recorded PR heads unchecked"
    assert "git rev-list failed: bad object" in d.detail
    assert d.suggestion.startswith("run python3 sysop/scripts/reverted_heads.py main")


def test_a_revert_on_local_main_ahead_of_origin_stops(tmp_path):
    """Under `pr` a revert reaches `main` as an unpushed local commit, and every reader reads
    local `<default>`: the check judges it too when it is ahead of `origin`."""
    origin = tmp_path / "origin.git"
    repo = squashed(tmp_path)
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    git(repo, "revert", "--no-edit", "HEAD")
    code, lines, out = verdict(repo, "--fetch")
    assert code == 4, out
    assert "LOCAL: refs/heads/main at " in out and "judged too for #1" in out, out
    assert lines[0].endswith("is undone on refs/heads/main; held by pr"), out
    git(repo, "push", "-q", "origin", "main")
    code, lines, out = verdict(repo, "--fetch")
    assert code == 4 and "LOCAL:" not in out, out


def test_a_tag_named_like_a_branch_changes_nothing(tmp_path):
    repo = squashed(tmp_path)
    git(repo, "tag", "pr")
    git(repo, "tag", "main", "HEAD~1")
    code, lines, out = verdict(repo)
    assert (code, lines) == (0, ["IN EFFECT: #1 — held by pr"]), out
    git(repo, "revert", "--no-edit", "HEAD")
    assert verdict(repo)[0] == 4


def test_a_created_file_renamed_on_main_is_not_read_as_reverted(tmp_path):
    def create(repo):
        (repo / "new.txt").write_text("fresh content\nmore\n")
        git(repo, "add", "new.txt")
    repo = squashed(tmp_path, change=create)
    git(repo, "mv", "new.txt", "moved.txt")
    git(repo, "commit", "-qm", "rename it")
    code, lines, out = verdict(repo)
    assert (code, lines) == (0, ["IN EFFECT: #1 — held by pr"]), out


@pytest.mark.parametrize("key,value,new", [("apply.whitespace", "error", "line 10   \n"),
                                           ("apply.ignoreWhitespace", "change", "line  10\n")])
def test_the_users_apply_config_does_not_change_the_verdict(tmp_path, key, value, new):
    """A whitespace-only change, one key at a time: a second hunk would decide alone."""
    def ws(repo):
        edit(repo, "f.txt", "line 10\n", new)
    repo = squashed(tmp_path, change=ws)
    git(repo, "config", key, value)
    assert verdict(repo)[0] == 0
    git(repo, "revert", "--no-edit", "HEAD")
    assert verdict(repo)[0] == 4


def test_a_reverted_gitlink_stops_whatever_diff_submodule_says(tmp_path):
    b = "2" * 40
    def gitlink(repo):
        (repo / "sub").mkdir(exist_ok=True)  # an unpopulated submodule, so `commit -a` keeps it
        git(repo, "update-index", "--add", "--cacheinfo", f"160000,{b},sub")
    repo = squashed(tmp_path, change=gitlink)
    git(repo, "rm", "-q", "--cached", "sub")
    git(repo, "commit", "-qm", "the submodule PR reverted")
    git(repo, "config", "diff.submodule", "log")
    code, lines, out = verdict(repo)
    assert code == 4 and "its change to sub " in lines[0], out


def test_run_from_a_subdirectory_reads_the_whole_repository(tmp_path):
    repo = squashed(tmp_path)
    git(repo, "revert", "--no-edit", "HEAD")
    (repo / "sub").mkdir()
    code, out = run(repo / "sub", "main")
    assert code == 4 and "REVERTED: #1" in out, out


def test_a_head_with_no_history_in_common_reads_blind(tmp_path):
    repo = squashed(tmp_path)
    git(repo, "checkout", "-q", "--orphan", "fresh")
    git(repo, "commit", "-qm", "new root")
    git(repo, "branch", "-f", "main", "fresh")
    git(repo, "checkout", "-q", "main")
    git(repo, "branch", "-D", "fresh")
    code, lines, out = verdict(repo)
    assert code == 0 and lines[0].startswith("BLIND: #1 — it shares no history with the target"), out


def test_a_fetch_that_hangs_falls_back_to_the_last_copy(tmp_path, monkeypatch):
    sys.path.insert(0, str(SCRIPTS))
    try:
        import reverted_heads
    finally:
        sys.path.remove(str(SCRIPTS))
    origin = tmp_path / "origin.git"
    repo = squashed(tmp_path)
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    git(repo, "config", "remote.origin.uploadpack", "sleep 30; git-upload-pack")
    monkeypatch.setattr(reverted_heads, "FETCH_TIMEOUT", 1)
    started = time.monotonic()
    res = reverted_heads.check(str(repo), "main", fetch=True)
    assert time.monotonic() - started < 10, "the fetch's bound was not kept"
    assert "timed out after 1 s" in res["fetched"], res
    assert [h["verdict"] for h in res["heads"]] == ["in effect"]


def test_a_carriage_return_inside_a_line_does_not_split_a_hunk(tmp_path):
    base = F.replace("line 9\n", "prog 1\r@@ 2\rdone\n").encode()
    def change(repo):
        (repo / "f.txt").write_bytes(base.replace(b"line 10\n", b"changed 10\n"))
    repo = squashed(tmp_path, change=change, base_f=base)
    assert verdict(repo)[0] == 0
    git(repo, "revert", "--no-edit", "HEAD")
    assert verdict(repo)[0] == 4


def test_the_line_names_each_file_however_git_quotes_it(tmp_path):
    def names(repo):
        (repo / "x b").mkdir()
        for n in ("sp ace.txt", "x b/y.txt", "caf\u00e9.txt"):
            (repo / n).write_text("one\ntwo\n")
        git(repo, "add", "-A")
    repo = squashed(tmp_path, change=names)
    git(repo, "revert", "--no-edit", "HEAD")
    code, lines, out = verdict(repo)
    assert code == 4, out
    for n in ("sp ace.txt", "x b/y.txt", "caf\u00e9.txt"):
        assert n in lines[0], out
    assert "?" not in lines[0] and "y.txt b/" not in lines[0], out


def test_a_reverted_file_with_the_same_content_as_an_existing_one_stops(tmp_path):
    def copy(repo):
        (repo / "copy.txt").write_text(G)  # byte-identical to g.txt, there from the start
        git(repo, "add", "copy.txt")
    repo = squashed(tmp_path, change=copy)
    assert verdict(repo)[0] == 0
    git(repo, "revert", "--no-edit", "HEAD")
    code, lines, out = verdict(repo)
    assert code == 4 and "its change to copy.txt " in lines[0], out


def test_a_name_that_is_not_utf8_is_printed_not_a_crash(tmp_path):
    """Plumbing only: APFS refuses such a name on disk, and the index and trees do not."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "core.quotePath", "false")
    (repo / "f.txt").write_text(F)
    git(repo, "add", "f.txt")
    git(repo, "commit", "-qm", "base")
    base_tree = git(repo, "rev-parse", "HEAD^{tree}").strip()
    blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=repo, env=_ENV,
                          input=b"one\ntwo\n", capture_output=True).stdout.decode().strip()
    idx = dict(_ENV, GIT_INDEX_FILE=str(tmp_path / "idx"))
    for args in (["read-tree", base_tree],
                 ["update-index", "--add", "--cacheinfo", "100644", blob, b"caf\xff.txt"]):
        assert subprocess.run(["git", *args], cwd=repo, env=idx, capture_output=True).returncode == 0
    pr_tree = subprocess.run(["git", "write-tree"], cwd=repo, env=idx, capture_output=True,
                             text=True).stdout.strip()
    base = git(repo, "rev-parse", "HEAD").strip()
    head = git(repo, "commit-tree", pr_tree, "-p", base, "-m", "pr work").strip()
    git(repo, "update-ref", "refs/heads/pr", head)
    git(repo, "update-ref", HEAD_REF, head)
    squash = git(repo, "commit-tree", pr_tree, "-p", base, "-m", "pr work (#1)").strip()
    revert = git(repo, "commit-tree", base_tree, "-p", squash, "-m", "Revert").strip()
    git(repo, "update-ref", "refs/heads/main", revert)
    r = subprocess.run([sys.executable, str(SCRIPT), "main"], cwd=repo, env=_ENV,
                       capture_output=True)
    out = r.stdout.decode("utf-8", "replace")
    assert r.returncode == 4 and "REVERTED: #1" in out, (out, r.stderr)
    assert "Traceback" not in r.stderr.decode("utf-8", "replace")


def test_a_pr_that_creates_only_an_empty_file_reads_blind_saying_why(tmp_path):
    def files(repo):
        (repo / "empty.txt").write_text("")
        git(repo, "add", "-A")
    repo = squashed(tmp_path, change=files)
    git(repo, "revert", "--no-edit", "HEAD")
    code, lines, out = verdict(repo)
    assert code == 0 and "(an empty file or a mode change has no hunk)" in lines[0], out


@pytest.mark.parametrize("how", ["binary file", "info/attributes -diff", "diff driver binary"])
def test_a_reverted_binary_or_undiffable_file_stops(tmp_path, how):
    def files(repo):
        if how == "binary file":
            (repo / "logo.png").write_bytes(b"\x00\x01\x02\n")
            git(repo, "add", "-A")
        else:
            edit(repo, "f.txt", "line 10\n", "PR change A\n")
    repo = squashed(tmp_path, change=files)
    if how == "info/attributes -diff":
        (repo / ".git" / "info").mkdir(exist_ok=True)
        (repo / ".git" / "info" / "attributes").write_text("*.txt -diff\n")
    elif how == "diff driver binary":
        (repo / ".git" / "info").mkdir(exist_ok=True)
        (repo / ".git" / "info" / "attributes").write_text("*.txt diff=x\n")
        git(repo, "config", "diff.x.binary", "true")
    assert verdict(repo)[0] == 0
    git(repo, "revert", "--no-edit", "HEAD")
    assert verdict(repo)[0] == 4


def test_sitrep_names_local_main_when_it_judged_it(tmp_path):
    sys.path.insert(0, str(SCRIPTS))
    try:
        import sitrep_survey as ss
    finally:
        sys.path.remove(str(SCRIPTS))
    origin = tmp_path / "origin.git"
    repo = squashed(tmp_path)
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    git(repo, "revert", "--no-edit", "HEAD")
    local = git(repo, "rev-parse", "--short=12", "main").strip()
    [d] = ss._reverted_head_lines(repo, "main")
    assert d.kind == "recorded PR head reverted"
    assert f"refs/heads/main at {local}, 1 commit(s) past it" in d.detail, d.detail


def test_local_main_the_squash_never_reached_is_not_judged(tmp_path):
    """A stuck PR merged on the remote leaves local main un-reset: the squash is not there to
    revert, so local main says nothing about it."""
    origin = tmp_path / "origin.git"
    repo = squashed(tmp_path)
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    git(repo, "reset", "-q", "--hard", "HEAD~1")  # local main without the squash
    (repo / "claim.txt").write_text("flip\n")
    git(repo, "add", "claim.txt")
    git(repo, "commit", "-qm", "claim flip")
    code, lines, out = verdict(repo)
    assert code == 0 and "holds no squash of a head in scope, so it is not judged" in out, out
    assert lines == ["IN EFFECT: #1 — held by pr"], out


def test_a_target_added_by_the_fetch_is_the_one_judged(tmp_path):
    origin = tmp_path / "origin.git"
    repo = squashed(tmp_path)
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(repo, "push", "-q", str(origin), "main")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    git(clone, "revert", "--no-edit", "HEAD")
    git(clone, "push", "-q", "origin", "main")
    git(repo, "remote", "add", "origin", str(origin))  # never fetched before the check
    code, lines, out = verdict(repo, "--fetch")
    assert code == 4 and "TARGET: refs/remotes/origin/main" in out, out


def test_a_modified_file_main_copied_then_reverted_stops(tmp_path):
    repo = squashed(tmp_path)
    (repo / "f_copy.txt").write_text((repo / "f.txt").read_text())
    git(repo, "add", "f_copy.txt")
    git(repo, "commit", "-qm", "copy")
    git(repo, "revert", "--no-edit", "HEAD~1")
    assert verdict(repo)[0] == 4


def test_a_mode_change_back_is_a_revert(tmp_path):
    """A regular file whose PR made it a symlink with the same bytes: the blob is unchanged,
    so only the mode says the revert happened."""
    repo = squashed(tmp_path)
    (repo / "x").write_text("g.txt")
    git(repo, "add", "x")
    git(repo, "commit", "-qm", "x")
    git(repo, "checkout", "-qb", "pr3")
    (repo / "x").unlink()
    os.symlink("g.txt", repo / "x")
    git(repo, "add", "x")
    git(repo, "commit", "-qm", "x becomes a link")
    git(repo, "update-ref", "refs/sysop/merged-pr-heads/3", "HEAD")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--squash", "pr3")
    git(repo, "commit", "-qm", "link (#3)")
    git(repo, "revert", "--no-edit", "HEAD")
    code, lines, out = verdict(repo)
    assert code == 4 and "REVERTED: #3 — its change to x " in out, out


def test_literal_pathspecs_do_not_unexclude_records(tmp_path):
    def records(repo):
        (repo / "tasks").mkdir()
        (repo / "tasks" / "index.yml").write_text("a\nb\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", "records")
        edit(repo, "tasks/index.yml", "a\n", "c\n")
    repo = squashed(tmp_path, change=records)
    git(repo, "revert", "--no-edit", "HEAD")
    r = subprocess.run([sys.executable, str(SCRIPT), "main"], cwd=repo,
                       env=dict(_ENV, GIT_LITERAL_PATHSPECS="1"), capture_output=True, text=True)
    assert r.returncode == 0 and "BLIND: #1" in r.stdout, r.stdout


def test_the_fix_line_is_one_shell_word(tmp_path):
    repo = squashed(tmp_path)
    odd = "refs/sysop/merged-pr-heads/$(touch${IFS}pwned)"
    git(repo, "update-ref", odd, HEAD_REF)
    git(repo, "revert", "--no-edit", "HEAD")
    code, out = run(repo, "main")
    assert code == 4 and "fix: git update-ref -d 'refs/sysop/merged-pr-heads/$(touch${IFS}pwned)'" in out, out


def test_a_hunk_removing_only_blank_lines_is_not_judged(tmp_path):
    """A formatter puts a removed blank line back; the PR's work is elsewhere."""
    repo = squashed(tmp_path)
    (repo / "p.py").write_text("a = 1\n\nb = 2\n")
    git(repo, "add", "p.py")
    git(repo, "commit", "-qm", "p")
    git(repo, "checkout", "-qb", "pr2")
    (repo / "p.py").write_text("a = 1\nb = 2\n")
    git(repo, "commit", "-qam", "blank line out")
    git(repo, "update-ref", "refs/sysop/merged-pr-heads/2", "HEAD")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--squash", "pr2")
    git(repo, "commit", "-qm", "blank (#2)")
    (repo / "p.py").write_text("a = 1\n\nb = 2\n")
    git(repo, "commit", "-qam", "formatter")
    code, lines, out = verdict(repo)
    assert code == 0 and "BLIND: #2" in out, out


def test_a_revert_then_an_edit_inside_the_context_reads_in_effect_a_documented_limit(tmp_path):
    """Neither direction applies, which is also how an unreverted head reads once main moves
    on: the check cannot stop on it. REFERENCE.md documents this limit."""
    def one(repo):
        edit(repo, "f.txt", "line 10\n", "PR change A\n")
    repo = squashed(tmp_path, change=one)
    git(repo, "revert", "--no-edit", "HEAD")
    edit(repo, "f.txt", "line 12\n", "line 12 edited\n")
    git(repo, "commit", "-qam", "later")
    code, lines, out = verdict(repo)
    assert (code, lines) == (0, ["IN EFFECT: #1 — held by pr"]), out


def test_a_file_already_named_costs_no_more_applies(tmp_path, monkeypatch):
    """f.txt has two judged hunks; once the first reads back, the second is not applied."""
    sys.path.insert(0, str(SCRIPTS))
    try:
        import reverted_heads
    finally:
        sys.path.remove(str(SCRIPTS))
    repo = squashed(tmp_path)
    git(repo, "revert", "--no-edit", "HEAD")
    calls = []
    real = reverted_heads._git
    def counting(root, *args, **kw):
        if "apply" in args:
            calls.append(args)
        return real(root, *args, **kw)
    monkeypatch.setattr(reverted_heads, "_git", counting)
    res = reverted_heads.check(str(repo), "main")
    assert [h["verdict"] for h in res["heads"]] == ["reverted"]
    assert len(calls) == 2, calls  # forward and reverse, for the first hunk only


def test_a_newline_in_a_name_stays_on_the_reverted_line(tmp_path):
    def named(repo):
        (repo / "n\nl.txt").write_text("one\n")
        git(repo, "add", "-A")
    repo = squashed(tmp_path, change=named)
    git(repo, "revert", "--no-edit", "HEAD")
    code, lines, out = verdict(repo)
    assert code == 4 and "its change to n\\nl.txt is undone" in lines[0], out


def test_a_remote_target_fetched_before_the_merge_says_fetch_first(tmp_path):
    """The remote merged the PR after the last fetch: read as last fetched, the squash is
    absent and the PR reads undone. The line says to fetch before using fix:, and --fetch
    clears it."""
    origin = tmp_path / "origin.git"
    repo = squashed(tmp_path)
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "update-ref", "refs/remotes/origin/main", "main~1")  # fetched before the squash
    git(repo, "reset", "-q", "--hard", "main~1")
    code, lines, out = verdict(repo)
    assert code == 4 and "  first: refs/remotes/origin/main was not fetched in this run" in out, out
    sys.path.insert(0, str(SCRIPTS))
    try:
        import sitrep_survey as ss
    finally:
        sys.path.remove(str(SCRIPTS))
    [d] = ss._reverted_head_lines(repo, "main")
    assert d.suggestion.startswith("fetch refs/remotes/origin/main first and re-run"), d.suggestion
    code, lines, out = verdict(repo, "--fetch")
    assert code == 0 and "first:" not in out, out


def test_sitrep_quotes_the_ref_and_escapes_a_name(tmp_path):
    sys.path.insert(0, str(SCRIPTS))
    try:
        import sitrep_survey as ss
    finally:
        sys.path.remove(str(SCRIPTS))
    def named(repo):
        (repo / "n\nl.txt").write_text("one\n")
        git(repo, "add", "-A")
    repo = squashed(tmp_path, change=named)
    odd = "refs/sysop/merged-pr-heads/$(x)"
    git(repo, "update-ref", odd, HEAD_REF)
    git(repo, "update-ref", "-d", HEAD_REF)
    git(repo, "revert", "--no-edit", "HEAD")
    [d] = ss._reverted_head_lines(repo, "main")
    assert "git update-ref -d 'refs/sysop/merged-pr-heads/$(x)'" in d.suggestion, d.suggestion
    assert "n\\nl.txt" in d.detail and "\n" not in d.detail, d.detail


def test_local_main_with_no_history_in_common_is_not_judged(tmp_path):
    origin = tmp_path / "origin.git"
    repo = squashed(tmp_path)
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    git(repo, "checkout", "-q", "--orphan", "fresh")
    git(repo, "commit", "-qm", "unrelated root")
    git(repo, "branch", "-f", "main", "fresh")
    git(repo, "checkout", "-q", "main")
    git(repo, "branch", "-D", "fresh")
    code, lines, out = verdict(repo)
    assert code == 0 and lines == ["IN EFFECT: #1 — held by pr"], out
    assert "LOCAL:" not in out, out


def test_local_main_on_the_target_reuses_its_verdict(tmp_path, monkeypatch):
    sys.path.insert(0, str(SCRIPTS))
    try:
        import reverted_heads
    finally:
        sys.path.remove(str(SCRIPTS))
    origin = tmp_path / "origin.git"
    repo = squashed(tmp_path)
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    (repo / "claim.txt").write_text("flip\n")
    git(repo, "add", "claim.txt")
    git(repo, "commit", "-qm", "claim flip")
    calls = []
    real = reverted_heads.judge
    monkeypatch.setattr(reverted_heads, "judge",
                        lambda *a: calls.append(a[2]) or real(*a))
    res = reverted_heads.check(str(repo), "main")
    assert res["local"]["judged"] == ["1"], res
    assert len(calls) == 2, calls  # the target, then local main; not the target twice


def test_no_branch_past_the_target_reads_no_head(tmp_path, monkeypatch):
    sys.path.insert(0, str(SCRIPTS))
    try:
        import reverted_heads
    finally:
        sys.path.remove(str(SCRIPTS))
    repo = squashed(tmp_path, keep_branch=False)
    calls = []
    real = reverted_heads._revs
    monkeypatch.setattr(reverted_heads, "_revs", lambda *a: calls.append(a[1]) or real(*a))
    assert reverted_heads.in_scope(str(repo), "main", "refs/heads/main") == []
    assert HEAD_REF not in calls, calls
