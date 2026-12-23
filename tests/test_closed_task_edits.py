"""`Q-547`, Phase 445: a branch edit to a task body the merge target has since closed.

`/review-close` Step 4c closes a task by `git mv`-ing its body to `tasks/archive/`. A branch that
edited the open copy then replays with no conflict: git's rename detection carries the edit into
the closed copy, and every gate stays green. `pr_head_check.py`, which Step 4a item 1 runs before
it merges, prints a `CLOSED TASK EDITED:` line for each such body, and the step stops on it.

The first test is the premise, run against git itself: if git ever starts conflicting here, the
check is redundant, and this test says so before anyone reads the step.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from skill_runner_text import text_of

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "core/companion/scripts/pr_head_check.py"

_ENV = {k: v for k, v in os.environ.items()
        if not k.startswith("GIT_") or k in ("GIT_EXEC_PATH",)}
_ENV.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
             "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_NOSYSTEM": "1", "HOME": "/nonexistent"})

BODY = "# {t}\n\nline a\nline b\nline c\nline d\n"
PLAN = "\n## Plan\nthe branch's plan\n"


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, env=_ENV, capture_output=True, text=True)
    assert r.returncode == 0, f"git {' '.join(args)} failed: {r.stderr}"
    return r.stdout


def fork(repo, branch="feat", target="main"):
    """Step 2's base for `pr_head_check.py`'s fourth operand (Phase 539): the fork point, from
    which its `UNREVIEWED:` line cannot fire."""
    return git(repo, "merge-base", f"refs/heads/{branch}", f"refs/heads/{target}").strip()


def check(repo, branch="feat", target="main"):
    r = subprocess.run(["python3", str(SCRIPT), branch, target, "main", fork(repo, branch, target)],
                       cwd=repo, env=_ENV, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def edited(out):
    return [ln for ln in out.splitlines() if ln.startswith("CLOSED TASK EDITED:")]


def seed(tmp_path, *names):
    repo = tmp_path / "repo"
    (repo / "tasks/open").mkdir(parents=True)
    (repo / "tasks/archive").mkdir()
    (repo / "tasks/index.yml").write_text("tasks: []\n")
    (repo / "tasks/notes.md").write_text("- a note\n")
    for t in names:
        (repo / f"tasks/open/{t}.md").write_text(BODY.format(t=t))
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    return repo


def append(repo, path, text):
    with open(repo / path, "a") as fh:
        fh.write(text)


def test_git_carries_the_edit_into_the_closed_copy_silently(tmp_path):
    repo = seed(tmp_path, "T-1")
    git(repo, "checkout", "-qb", "feat")
    append(repo, "tasks/open/T-1.md", PLAN)
    git(repo, "commit", "-qam", "plan")
    git(repo, "checkout", "-q", "main")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    git(repo, "commit", "-qm", "close T-1")
    git(repo, "checkout", "-q", "feat")
    git(repo, "rebase", "main")  # exit 0: no conflict for any gate to see
    assert "the branch's plan" in (repo / "tasks/archive/T-1.md").read_text()
    assert not (repo / "tasks/open/T-1.md").exists()


def test_a_closed_or_removed_body_the_branch_edited_is_named(tmp_path):
    repo = seed(tmp_path, "T-1", "T-2", "T-3", "T 4")
    git(repo, "checkout", "-qb", "feat")
    for t in ("T-1", "T-2", "T-3", "T 4"):
        append(repo, f"tasks/open/{t}.md", PLAN)
    append(repo, "tasks/notes.md", "- another\n")
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "branch edits")
    git(repo, "checkout", "-q", "main")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    git(repo, "rm", "-q", "tasks/open/T-2.md")
    append(repo, "tasks/open/T-3.md", "target's own edit\n")
    git(repo, "mv", "tasks/open/T 4.md", "tasks/archive/T 4.md")
    git(repo, "rm", "-q", "tasks/notes.md")
    git(repo, "commit", "-qm", "target closes T-1 and T 4, removes T-2, edits T-3")
    out = check(repo)
    assert out.splitlines()[0] == "RECORDED HEAD: none"
    assert edited(out) == [
        "CLOSED TASK EDITED: tasks/open/T 4.md — the branch edited it, and main moved it to "
        "tasks/archive/T 4.md",
        "CLOSED TASK EDITED: tasks/open/T-1.md — the branch edited it, and main moved it to "
        "tasks/archive/T-1.md",
        "CLOSED TASK EDITED: tasks/open/T-2.md — the branch edited it, and main deleted it",
    ], out
    base = git(repo, "merge-base", "main", "feat").strip()[:12]
    assert f"  show: git diff {base} refs/heads/feat -- tasks/open/T-1.md" in out.splitlines()


def test_nothing_is_named_when_the_target_kept_every_body(tmp_path):
    repo = seed(tmp_path, "T-1")
    git(repo, "checkout", "-qb", "feat")
    append(repo, "tasks/open/T-1.md", PLAN)
    git(repo, "commit", "-qam", "plan")
    git(repo, "checkout", "-q", "main")
    append(repo, "tasks/open/T-1.md", "target's own edit\n")
    git(repo, "commit", "-qam", "edit")
    assert edited(check(repo)) == []


def test_a_usable_recorded_head_reads_only_what_the_branch_replays(tmp_path):
    """With a usable head, `--onto` replays only the commits past it, so an edit the head's
    squash already landed is not the branch editing a closed task. The control runs the same
    repository without the ref, where that landed edit is named."""
    repo = seed(tmp_path, "T-1", "T-2")
    git(repo, "checkout", "-qb", "feat")
    append(repo, "tasks/open/T-1.md", PLAN)
    git(repo, "commit", "-qam", "landed plan")
    head = git(repo, "rev-parse", "HEAD").strip()
    append(repo, "tasks/open/T-2.md", PLAN)
    git(repo, "commit", "-qam", "after the head")
    git(repo, "checkout", "-q", "main")
    append(repo, "tasks/open/T-1.md", PLAN)
    git(repo, "commit", "-qam", "squash of PR #7")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    git(repo, "commit", "-qm", "close T-1")

    assert [ln.split(" — ")[0] for ln in edited(check(repo))] == [
        "CLOSED TASK EDITED: tasks/open/T-1.md"]

    git(repo, "update-ref", "refs/sysop/merged-pr-heads/7", head)
    out = check(repo)
    assert "RECORDED HEAD: refs/sysop/merged-pr-heads/7" in out.splitlines(), out
    assert edited(out) == [], out

    git(repo, "mv", "tasks/open/T-2.md", "tasks/archive/T-2.md")
    git(repo, "commit", "-qm", "close T-2")
    out = check(repo)
    assert edited(out) == [
        "CLOSED TASK EDITED: tasks/open/T-2.md — the branch edited it, and main moved it to "
        "tasks/archive/T-2.md"], out
    assert f"  show: git diff {head[:12]} refs/heads/feat -- tasks/open/T-2.md" in out.splitlines()


def test_a_head_that_is_not_usable_reads_from_the_merge_base(tmp_path):
    """The branch merged the target after its PR head, so the head lacks commits the target
    has and item 2 takes its arm as written: the edits are read from the target's merge base."""
    repo = seed(tmp_path, "T-1", "T-2")
    git(repo, "checkout", "-qb", "feat")
    append(repo, "tasks/open/T-2.md", PLAN)
    git(repo, "commit", "-qam", "landed plan")
    git(repo, "update-ref", "refs/sysop/merged-pr-heads/7", "HEAD")
    git(repo, "checkout", "-q", "main")
    append(repo, "tasks/open/T-2.md", PLAN)
    git(repo, "commit", "-qam", "squash of PR #7")
    git(repo, "checkout", "-q", "feat")
    git(repo, "merge", "-q", "--no-edit", "-X", "theirs", "main")
    append(repo, "tasks/open/T-1.md", PLAN)
    git(repo, "commit", "-qam", "after the merge")
    git(repo, "checkout", "-q", "main")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    git(repo, "commit", "-qm", "close T-1")
    out = check(repo)
    assert out.splitlines()[0].startswith("RECORDED HEAD: not usable"), out
    assert edited(out) == [
        "CLOSED TASK EDITED: tasks/open/T-1.md — the branch edited it, and main moved it to "
        "tasks/archive/T-1.md"], out


def test_only_an_archive_move_or_a_delete_is_named(tmp_path):
    """Defer and reopen move a body between live directories, where the branch's edit is wanted.
    The check runs from the branch's own checkout, a nested or non-`.md` path is not a body, and
    a space-named body the target kept stays quiet."""
    repo = seed(tmp_path, "T-1", "T-2", "T 6")
    (repo / "tasks/deferred").mkdir()
    (repo / "tasks/deferred/T-3.md").write_text(BODY.format(t="T-3"))
    (repo / "tasks/deferred/T-4.md").write_text(BODY.format(t="T-4"))
    (repo / "tasks/open/sub").mkdir()
    (repo / "tasks/open/sub/T-5.md").write_text(BODY.format(t="T-5"))
    (repo / "tasks/open/T-5.txt").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "more")
    git(repo, "checkout", "-qb", "feat")
    for p in ("open/T-1.md", "open/T-2.md", "open/T 6.md", "deferred/T-3.md", "deferred/T-4.md",
              "open/sub/T-5.md", "open/T-5.txt"):
        append(repo, f"tasks/{p}", PLAN)
    git(repo, "commit", "-qam", "branch edits")
    git(repo, "checkout", "-q", "main")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/deferred/T-1.md")
    git(repo, "mv", "tasks/deferred/T-3.md", "tasks/open/T-3.md")
    git(repo, "mv", "tasks/deferred/T-4.md", "tasks/archive/T-4.md")
    append(repo, "tasks/open/T 6.md", "target's own edit\n")
    git(repo, "rm", "-q", "tasks/open/sub/T-5.md", "tasks/open/T-5.txt", "tasks/open/T-2.md")
    git(repo, "commit", "-qam", "defer T-1, reopen T-3, close T-4, remove T-2")
    git(repo, "checkout", "-q", "feat")
    assert edited(check(repo)) == [
        "CLOSED TASK EDITED: tasks/deferred/T-4.md — the branch edited it, and main moved it to "
        "tasks/archive/T-4.md",
        "CLOSED TASK EDITED: tasks/open/T-2.md — the branch edited it, and main deleted it",
    ]


def test_the_show_line_quotes_its_path(tmp_path):
    repo = seed(tmp_path, "T 4")
    git(repo, "checkout", "-qb", "feat")
    append(repo, "tasks/open/T 4.md", PLAN)
    git(repo, "commit", "-qam", "plan")
    git(repo, "checkout", "-q", "main")
    git(repo, "mv", "tasks/open/T 4.md", "tasks/archive/T 4.md")
    git(repo, "commit", "-qm", "close")
    show = [ln for ln in check(repo).splitlines() if ln.startswith("  show: ")]
    assert len(show) == 1 and show[0].endswith("-- 'tasks/open/T 4.md'"), show
    r = subprocess.run(["/bin/bash", "-c", show[0][len("  show: "):]], cwd=repo, env=_ENV,
                       capture_output=True, text=True)
    assert "the branch's plan" in r.stdout, r.stdout + r.stderr


def test_a_tag_named_like_the_target_does_not_hide_the_line(tmp_path):
    repo = seed(tmp_path, "T-1")
    git(repo, "tag", "main")
    git(repo, "checkout", "-qb", "feat")
    append(repo, "tasks/open/T-1.md", PLAN)
    git(repo, "commit", "-qam", "plan")
    git(repo, "checkout", "-q", "main")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    git(repo, "commit", "-qm", "close")
    assert len(edited(check(repo))) == 1


def test_no_merge_base_stops_with_its_reason(tmp_path):
    repo = seed(tmp_path, "T-1")
    git(repo, "checkout", "-q", "--orphan", "feat")
    git(repo, "commit", "-qm", "unrelated")
    main = git(repo, "rev-parse", "refs/heads/main").strip()
    r = subprocess.run(["python3", str(SCRIPT), "feat", "main", "main", main], cwd=repo, env=_ENV,
                       capture_output=True, text=True)
    assert r.returncode == 3, r.stdout
    assert "found no merge base" in r.stdout and "Unshallow" in r.stdout, r.stdout


GIT_CHECK = REPO / "core/companion/scripts/git_check.py"


def closed_tasks(repo, *ops):
    return subprocess.run(["python3", str(GIT_CHECK), "closed-tasks", *ops], cwd=repo, env=_ENV,
                          capture_output=True, text=True)


def test_rule_b_checks_an_advance_that_closed_a_task_this_close_edited(tmp_path):
    """Under `direct`, Rule B step 3 merges a newer `origin/<default branch>` after Step 4a. Another
    clone's close archived T-1 there; this close merged a branch's edit to it. The merge itself
    is clean and carries the edit into the archive, which is why the check runs first."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    repo = seed(tmp_path, "T-1", "T-2")
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", "-b", "main", str(origin), str(other))
    (other / "tasks/archive").mkdir(exist_ok=True)
    git(other, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    git(other, "commit", "-qm", "another clone's close archives T-1")
    git(other, "push", "-q", "origin", "main")
    append(repo, "tasks/open/T-2.md", PLAN)
    git(repo, "commit", "-qam", "this close: T-2 only")
    git(repo, "fetch", "-q", "origin")
    ok = closed_tasks(repo, "refs/heads/main", "refs/remotes/origin/main")
    assert ok.returncode == 0 and ok.stdout.startswith("OK: "), ok.stdout + ok.stderr

    append(repo, "tasks/open/T-1.md", PLAN)
    git(repo, "commit", "-qam", "this close: a branch's plan for T-1")
    r = closed_tasks(repo, "refs/heads/main", "refs/remotes/origin/main")
    assert r.returncode == 1, r.stdout + r.stderr
    assert [ln for ln in r.stdout.splitlines() if ln.startswith("CLOSED TASK EDITED:")] == [
        "CLOSED TASK EDITED: tasks/open/T-1.md — this close edited it, and "
        "refs/remotes/origin/main moved it to tasks/archive/T-1.md"], r.stdout
    assert r.stdout.splitlines()[-1].startswith("STOP: "), r.stdout

    git(repo, "merge", "-q", "--no-edit", "origin/main")  # the premise: clean, and it lands
    assert "the branch's plan" in (repo / "tasks/archive/T-1.md").read_text()


def readded(out):
    return [ln for ln in out.splitlines() if ln.startswith("CLOSED TASK RE-ADDED:")]


def test_a_close_that_also_edits_the_body_beside_a_near_copy_is_still_named(tmp_path):
    """Phase 446's round: the target archives T-1, adds an outcome to it, and files a near-copy of
    its old body as T-9. Rename pairing (`-M`) then pairs `open/T-1.md` with `open/T-9.md`, and the
    check read no close. The close is read by file name first (Phase 452)."""
    repo = seed(tmp_path, "T-1")
    git(repo, "checkout", "-qb", "feat")
    append(repo, "tasks/open/T-1.md", PLAN)
    git(repo, "commit", "-qam", "plan")
    git(repo, "checkout", "-q", "main")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    append(repo, "tasks/archive/T-1.md", "\n## Outcome\nshipped in #12, with notes\nmore\nmore\n")
    (repo / "tasks/open/T-9.md").write_text(BODY.format(t="T-1") + "x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "close T-1, file T-9")
    pairs = git(repo, "diff", "--name-status", "-M", "main~1", "main", "--", "tasks/")
    assert "tasks/open/T-1.md\ttasks/open/T-9.md" in pairs, pairs  # the premise: git mispairs
    assert edited(check(repo)) == [
        "CLOSED TASK EDITED: tasks/open/T-1.md — the branch edited it, and main moved it to "
        "tasks/archive/T-1.md"]


def test_a_body_the_branch_adds_that_the_target_closed_is_named(tmp_path):
    """A branch that added T-5's body, replayed after a squash of it landed and a close archived
    it, puts the stale open copy back beside the closed one with no conflict (the premise, run
    against git). The check names it (`Q-547`, Phase 452)."""
    repo = seed(tmp_path)
    git(repo, "checkout", "-qb", "feat")
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add T-5")
    append(repo, "tasks/notes.md", "- T-5 note\n")
    git(repo, "commit", "-qam", "note")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--squash", "feat")
    git(repo, "commit", "-qm", "squash of PR #8")
    git(repo, "mv", "tasks/open/T-5.md", "tasks/archive/T-5.md")
    git(repo, "commit", "-qm", "close T-5")
    out = check(repo)
    assert readded(out) == [
        "CLOSED TASK RE-ADDED: tasks/open/T-5.md — the branch adds it, and main closed it at "
        "tasks/archive/T-5.md"], out
    assert "  show: git diff" in out and edited(out) == [], out

    git(repo, "checkout", "-q", "feat")
    git(repo, "rebase", "main")  # exit 0
    assert (repo / "tasks/open/T-5.md").exists() and (repo / "tasks/archive/T-5.md").exists()


def test_a_body_the_recorded_head_already_added_is_not_named(tmp_path):
    """With a usable head that contains the add, `--onto` replays nothing that adds it."""
    repo = seed(tmp_path)
    git(repo, "checkout", "-qb", "feat")
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add T-5")
    head = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--squash", "feat")
    git(repo, "commit", "-qm", "squash of PR #8")
    git(repo, "mv", "tasks/open/T-5.md", "tasks/archive/T-5.md")
    git(repo, "commit", "-qm", "close T-5")
    git(repo, "update-ref", "refs/sysop/merged-pr-heads/8", head)
    out = check(repo)
    assert "RECORDED HEAD: refs/sysop/merged-pr-heads/8" in out.splitlines(), out
    assert readded(out) == [] and edited(out) == [], out


def test_a_body_the_target_still_holds_open_is_not_named_as_re_added(tmp_path):
    """Both sides added T-5 and neither closed it: nothing is closed, so nothing is named."""
    repo = seed(tmp_path)
    git(repo, "checkout", "-qb", "feat")
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add T-5")
    git(repo, "checkout", "-q", "main")
    (repo / "tasks/open").mkdir(exist_ok=True)
    (repo / "tasks/archive").mkdir(exist_ok=True)
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    (repo / "tasks/archive/T-6.md").write_text(BODY.format(t="T-6"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add T-5 and an archived T-6")
    assert readded(check(repo)) == []


def test_a_live_move_beside_an_archived_near_copy_is_not_named(tmp_path):
    """The other direction of reading by name: the target defers T-1 and rewrites it, and files an
    archived near-copy of its old body as T-9. Rename pairing reads `open/T-1.md` as moved to
    `archive/T-9.md`; by name it is the live `deferred/T-1.md`, where the edit is wanted."""
    repo = seed(tmp_path, "T-1")
    git(repo, "checkout", "-qb", "feat")
    append(repo, "tasks/open/T-1.md", PLAN)
    git(repo, "commit", "-qam", "plan")
    git(repo, "checkout", "-q", "main")
    (repo / "tasks/deferred").mkdir(exist_ok=True)
    (repo / "tasks/archive").mkdir(exist_ok=True)
    git(repo, "mv", "tasks/open/T-1.md", "tasks/deferred/T-1.md")
    (repo / "tasks/deferred/T-1.md").write_text("# T-1\n\nrewritten while deferred\nnew\nnew\nnew\n")
    (repo / "tasks/archive/T-9.md").write_text(BODY.format(t="T-1") + "x\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "defer T-1, archive T-9")
    pairs = git(repo, "diff", "--name-status", "-M", "main~1", "main", "--", "tasks/")
    assert "tasks/open/T-1.md\ttasks/archive/T-9.md" in pairs, pairs  # the premise: git mispairs
    assert edited(check(repo)) == []


def test_an_edit_to_an_archived_body_the_target_kept_is_not_named(tmp_path):
    repo = seed(tmp_path, "T-1")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    git(repo, "commit", "-qm", "close T-1")
    git(repo, "checkout", "-qb", "feat")
    append(repo, "tasks/archive/T-1.md", "\n## Outcome\nnoted later\n")
    git(repo, "commit", "-qam", "outcome")
    git(repo, "checkout", "-q", "main")
    append(repo, "tasks/notes.md", "- moved on\n")
    git(repo, "commit", "-qam", "unrelated")
    out = check(repo)
    assert edited(out) == [] and readded(out) == [], out


def test_a_body_the_target_holds_open_and_closed_is_not_named_as_re_added(tmp_path):
    """The target carries both copies: the merge puts back nothing that is not already there."""
    repo = seed(tmp_path)
    git(repo, "checkout", "-qb", "feat")
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add T-5")
    git(repo, "checkout", "-q", "main")
    (repo / "tasks/open").mkdir(exist_ok=True)
    (repo / "tasks/archive").mkdir(exist_ok=True)
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    (repo / "tasks/archive/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "both copies")
    assert readded(check(repo)) == []


def _replay_then_move(tmp_path, added, moved):
    """The branch adds `tasks/<added>/T-5.md` over two commits, a squash of it lands, and the
    target `git mv`s the body to `tasks/<moved>/`."""
    repo = seed(tmp_path)
    (repo / "tasks/deferred").mkdir(exist_ok=True)
    git(repo, "checkout", "-qb", "feat")
    (repo / f"tasks/{added}/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add T-5")
    append(repo, "tasks/notes.md", "- T-5 note\n")
    git(repo, "commit", "-qam", "note")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--squash", "feat")
    git(repo, "commit", "-qm", "squash of PR #8")
    git(repo, "mv", f"tasks/{added}/T-5.md", f"tasks/{moved}/T-5.md")
    git(repo, "commit", "-qm", f"move T-5 to {moved}")
    return repo


def test_a_body_the_branch_adds_that_the_target_deferred_is_named(tmp_path):
    """`Q-730` shape (1): the replay leaves `open/T-5.md` beside `deferred/T-5.md`, two live bodies
    for one id, with no conflict (the premise, run against git). It takes the same `RE-ADDED:`
    line, naming the deferred copy (Wade, 2026-10-31), so it routes as a re-add: STOP headless,
    4a-SKIP attended, Rule B STOP. The tail carries neither word an `EDITED:` line routes on."""
    repo = _replay_then_move(tmp_path, "open", "deferred")
    out = check(repo)
    assert readded(out) == [
        "CLOSED TASK RE-ADDED: tasks/open/T-5.md — the branch adds it, and main deferred it at "
        "tasks/deferred/T-5.md"], out
    assert edited(out) == [] and "  show: git diff" in out, out
    assert not any(w in ln for ln in readded(out) for w in ("moved it to", "deleted it")), out

    git(repo, "checkout", "-q", "feat")
    git(repo, "rebase", "main")  # exit 0
    assert (repo / "tasks/open/T-5.md").exists() and (repo / "tasks/deferred/T-5.md").exists()


def test_a_body_the_branch_adds_deferred_that_the_target_undeferred_is_named(tmp_path):
    """The mirror of shape (1), by the same mechanism: an added `deferred/` body the target has
    since moved to `open/` replays beside it."""
    repo = _replay_then_move(tmp_path, "deferred", "open")
    out = check(repo)
    assert readded(out) == [
        "CLOSED TASK RE-ADDED: tasks/deferred/T-5.md — the branch adds it, and main undeferred it "
        "at tasks/open/T-5.md"], out
    assert not any(w in ln for ln in readded(out) for w in ("moved it to", "deleted it")), out

    git(repo, "checkout", "-q", "feat")
    git(repo, "rebase", "main")  # exit 0
    assert (repo / "tasks/open/T-5.md").exists() and (repo / "tasks/deferred/T-5.md").exists()


def test_a_body_the_recorded_head_already_added_is_not_named_when_deferred(tmp_path):
    """With a usable head that contains the add, `--onto` replays nothing that adds it."""
    repo = _replay_then_move(tmp_path, "open", "deferred")
    git(repo, "update-ref", "refs/sysop/merged-pr-heads/8", "refs/heads/feat")
    out = check(repo)
    assert "REPLAY 0 commit(s)" in out.splitlines(), out
    assert readded(out) == [] and edited(out) == [], out


def test_a_defer_or_undefer_on_the_branch_is_not_named(tmp_path):
    """Boundary (passes on the base too): the branch's own move between the live directories adds
    a body under the other name, and the base already held the copy it moved from, so the target
    holding that copy is not a second body."""
    for start, end in (("deferred", "open"), ("open", "deferred")):
        repo = seed(tmp_path / start)
        (repo / "tasks/deferred").mkdir(exist_ok=True)
        (repo / f"tasks/{start}/T-5.md").write_text(BODY.format(t="T-5"))
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", f"file T-5 under {start}")
        git(repo, "checkout", "-qb", "feat")
        git(repo, "mv", f"tasks/{start}/T-5.md", f"tasks/{end}/T-5.md")
        git(repo, "commit", "-qm", f"move T-5 to {end}")
        git(repo, "checkout", "-q", "main")
        append(repo, "tasks/notes.md", "- moved on\n")
        git(repo, "commit", "-qam", "unrelated")
        out = check(repo)
        assert readded(out) == [] and edited(out) == [], (start, out)
        assert closed_tasks(repo, "refs/heads/feat", "refs/heads/main").returncode == 0, start


def test_a_live_copy_the_base_already_held_is_not_named(tmp_path):
    """Boundary (passes on the base too): the base and the target hold `tasks/deferred/T-5.md`,
    and the branch adds `tasks/open/T-5.md` beside it without touching the deferred copy. The
    target moved nothing since the fork, so the branch's own second copy is not a replay."""
    repo = seed(tmp_path)
    (repo / "tasks/deferred").mkdir(exist_ok=True)
    (repo / "tasks/deferred/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "file T-5 deferred")
    git(repo, "checkout", "-qb", "feat")
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "a second T-5 under open")
    git(repo, "checkout", "-q", "main")
    append(repo, "tasks/notes.md", "- moved on\n")
    git(repo, "commit", "-qam", "unrelated")
    out = check(repo)
    assert readded(out) == [] and edited(out) == [], out


def test_the_branch_s_own_defer_after_a_squash_of_its_add_is_not_named(tmp_path):
    """The round's false positive: the branch adds `tasks/open/T-5.md`, a squash of it lands with
    no recorded head, and the branch then defers its own body. The target's `open/` copy is the
    squash of the branch's add, so the replay drops it and leaves one body; neither check names
    it."""
    repo = seed(tmp_path)
    (repo / "tasks/deferred").mkdir(exist_ok=True)
    git(repo, "checkout", "-qb", "feat")
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add T-5")
    append(repo, "tasks/notes.md", "- T-5 note\n")
    git(repo, "commit", "-qam", "note")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--squash", "feat")
    git(repo, "commit", "-qm", "squash of PR #8")
    git(repo, "checkout", "-q", "feat")
    git(repo, "mv", "tasks/open/T-5.md", "tasks/deferred/T-5.md")
    git(repo, "commit", "-qm", "the branch defers T-5")
    git(repo, "checkout", "-q", "main")
    (repo / "other.txt").write_text("x\n")
    git(repo, "add", "other.txt")
    git(repo, "commit", "-qm", "unrelated")
    out = check(repo)
    assert "RECORDED HEAD: none" in out.splitlines(), out
    assert readded(out) == [] and edited(out) == [], out
    r = closed_tasks(repo, "refs/heads/feat", "refs/heads/main")
    assert r.returncode == 0 and "CLOSED TASK" not in r.stdout, r.stdout + r.stderr

    git(repo, "checkout", "-q", "feat")
    git(repo, "rebase", "main")  # exit 0
    assert not (repo / "tasks/open/T-5.md").exists() and (repo / "tasks/deferred/T-5.md").exists()


def test_a_body_the_target_holds_closed_and_deferred_is_named_as_closed(tmp_path):
    """Boundary (passes on the base too): the archive copy is read first."""
    repo = seed(tmp_path)
    git(repo, "checkout", "-qb", "feat")
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add T-5")
    git(repo, "checkout", "-q", "main")
    (repo / "tasks/deferred").mkdir(exist_ok=True)
    (repo / "tasks/archive/T-5.md").write_text(BODY.format(t="T-5"))
    (repo / "tasks/deferred/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "both copies")
    assert readded(check(repo)) == [
        "CLOSED TASK RE-ADDED: tasks/open/T-5.md — the branch adds it, and main closed it at "
        "tasks/archive/T-5.md"]


def test_a_reopen_of_a_body_closed_before_the_fork_is_not_named(tmp_path):
    """A branch that moves an archived body back to `open/` reopens a task the target closed
    before the fork; that is not a replay (its round, lens B). On Rule B's side the merge would
    drop the archive copy, so a STOP there would be false."""
    repo = seed(tmp_path, "T-1")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    git(repo, "commit", "-qm", "close T-1")
    git(repo, "checkout", "-qb", "feat")
    git(repo, "mv", "tasks/archive/T-1.md", "tasks/open/T-1.md")
    git(repo, "commit", "-qm", "reopen T-1")
    git(repo, "checkout", "-q", "main")
    append(repo, "tasks/notes.md", "- moved on\n")
    git(repo, "commit", "-qam", "unrelated")
    out = check(repo)
    assert readded(out) == [] and edited(out) == [], out


def test_the_round_s_unpinned_arms(tmp_path):
    """Three arms lens A's mutants reached and no test did. A nested path is not a body; a branch
    that moves T-1 to `deferred/` while the target archives it is stopped (git's own rename/rename
    conflict follows); a target that renumbers T-2 to a live T-100 kept the edit's task live."""
    repo = seed(tmp_path, "T-1", "T-2")
    git(repo, "checkout", "-qb", "feat")
    (repo / "tasks/open/sub").mkdir()
    (repo / "tasks/open/sub/T-5.md").write_text(BODY.format(t="T-5"))
    (repo / "tasks/deferred").mkdir()
    git(repo, "add", "-A")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/deferred/T-1.md")
    append(repo, "tasks/open/T-2.md", PLAN)
    git(repo, "commit", "-qam", "nested T-5, defer T-1, plan T-2")
    git(repo, "checkout", "-q", "main")
    (repo / "tasks/archive").mkdir(exist_ok=True)
    (repo / "tasks/archive/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    git(repo, "mv", "tasks/open/T-2.md", "tasks/open/T-100.md")
    git(repo, "commit", "-qm", "archive T-5 and T-1, renumber T-2")
    out = check(repo)
    assert [ln.split(" — ")[0] for ln in out.splitlines() if ln.startswith("CLOSED TASK")] == [
        "CLOSED TASK RE-ADDED: tasks/deferred/T-1.md"], out


def test_rule_b_stops_on_an_advance_that_closed_a_body_this_close_adds(tmp_path):
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    repo = seed(tmp_path, "T-1")
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", "-b", "main", str(origin), str(other))
    (other / "tasks/archive").mkdir(exist_ok=True)
    (other / "tasks/archive/T-5.md").write_text(BODY.format(t="T-5"))
    git(other, "add", "-A")
    git(other, "commit", "-qm", "another clone filed and closed T-5")
    git(other, "push", "-q", "origin", "main")
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "this close: a branch's T-5")
    git(repo, "fetch", "-q", "origin")
    r = closed_tasks(repo, "refs/heads/main", "refs/remotes/origin/main")
    assert r.returncode == 1, r.stdout + r.stderr
    assert readded(r.stdout) == [
        "CLOSED TASK RE-ADDED: tasks/open/T-5.md — this close adds it, and "
        "refs/remotes/origin/main closed it at tasks/archive/T-5.md"], r.stdout
    assert r.stdout.splitlines()[-1].startswith("STOP: "), r.stdout


def test_rule_b_stops_on_an_advance_that_deferred_a_body_this_close_adds(tmp_path):
    """Rule B step 3's call, as written: this close adds `open/T-5.md`, and the advance holds T-5
    under `deferred/`, filed since the fork. The merge would leave two live bodies."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    repo = seed(tmp_path, "T-1")
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "main")
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", "-b", "main", str(origin), str(other))
    (other / "tasks/deferred").mkdir(exist_ok=True)
    (other / "tasks/deferred/T-5.md").write_text(BODY.format(t="T-5"))
    git(other, "add", "-A")
    git(other, "commit", "-qm", "another clone filed and deferred T-5")
    git(other, "push", "-q", "origin", "main")
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "this close: a branch's T-5")
    git(repo, "fetch", "-q", "origin")
    r = closed_tasks(repo, "refs/heads/main", "refs/remotes/origin/main")
    assert r.returncode == 1, r.stdout + r.stderr
    assert readded(r.stdout) == [
        "CLOSED TASK RE-ADDED: tasks/open/T-5.md — this close adds it, and "
        "refs/remotes/origin/main deferred it at tasks/deferred/T-5.md"], r.stdout
    assert r.stdout.splitlines()[-1].startswith("STOP: "), r.stdout


def test_closed_tasks_refuses_short_names_and_a_missing_merge_base(tmp_path):
    repo = seed(tmp_path, "T-1")
    r = closed_tasks(repo, "main", "refs/heads/main")
    assert r.returncode == 3 and "short name" in r.stdout, r.stdout
    git(repo, "checkout", "-q", "--orphan", "other")
    git(repo, "commit", "-qm", "unrelated")
    r = closed_tasks(repo, "refs/heads/main", "refs/heads/other")
    assert r.returncode == 2 and "no merge base" in r.stdout, r.stdout


def test_criss_cross_history_reports_only_what_every_merge_base_reports(tmp_path):
    """Phase 446's round (lens C): published branch F edits T-3 from O0; the target advances to O1,
    which edits T-1. Ours merges O1 then F; theirs merges F, then archives T-1 and T-3. There are
    two merge bases (O1, F). From O1 ours "edited" T-3, from F it "edited" T-1, and theirs archived
    both, yet the merge is clean and writes nothing of ours into either archive."""
    repo = seed(tmp_path, "T-1", "T-3")
    o0 = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "checkout", "-qb", "F")
    append(repo, "tasks/open/T-3.md", PLAN)
    git(repo, "commit", "-qam", "F edits T-3")
    git(repo, "checkout", "-q", "main")
    append(repo, "tasks/open/T-1.md", PLAN)
    git(repo, "commit", "-qam", "O1 edits T-1")
    git(repo, "checkout", "-qb", "theirs", o0)
    git(repo, "merge", "-q", "--no-edit", "main")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "F")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    git(repo, "mv", "tasks/open/T-3.md", "tasks/archive/T-3.md")
    git(repo, "commit", "-qm", "theirs archives both")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "F")
    bases = git(repo, "merge-base", "--all", "main", "theirs").split()
    assert len(bases) == 2, bases  # the shape under test
    r = closed_tasks(repo, "refs/heads/main", "refs/heads/theirs")
    assert r.returncode == 0, r.stdout
    git(repo, "merge", "-q", "--no-edit", "theirs")
    assert git(repo, "diff", "theirs", "HEAD", "--", "tasks/") == ""  # nothing of ours landed


def test_the_check_reads_from_the_top_level_wherever_it_runs(tmp_path):
    repo = seed(tmp_path, "T-1")
    git(repo, "checkout", "-qb", "feat")
    append(repo, "tasks/open/T-1.md", PLAN)
    git(repo, "commit", "-qam", "plan")
    git(repo, "checkout", "-q", "main")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    git(repo, "commit", "-qm", "close")
    assert closed_tasks(repo / "tasks", "refs/heads/feat", "refs/heads/main").returncode == 1


def test_the_name_reads_hold_from_a_subdirectory(tmp_path):
    """`git ls-tree` prints paths relative to the working directory, so from `tasks/open` the
    target's tree read `../archive/T-1.md` and neither the by-name close nor the re-add matched
    (Phase 452's round, lens A). The near-copy shape and a re-add, read from three directories."""
    repo = seed(tmp_path, "T-1")
    git(repo, "checkout", "-qb", "feat")
    append(repo, "tasks/open/T-1.md", PLAN)
    (repo / "tasks/open/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "plan, and add T-5")
    git(repo, "checkout", "-q", "main")
    git(repo, "mv", "tasks/open/T-1.md", "tasks/archive/T-1.md")
    append(repo, "tasks/archive/T-1.md", "\n## Outcome\nshipped in #12, with notes\nmore\nmore\n")
    (repo / "tasks/open/T-9.md").write_text(BODY.format(t="T-1") + "x\n")
    (repo / "tasks/archive/T-5.md").write_text(BODY.format(t="T-5"))
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "close T-1 beside a near-copy, and T-5 closed")
    want = ["CLOSED TASK EDITED: tasks/open/T-1.md", "CLOSED TASK RE-ADDED: tasks/open/T-5.md"]
    for cwd in (repo, repo / "tasks", repo / "tasks/open"):
        r = subprocess.run(["python3", str(SCRIPT), "feat", "main", "main", fork(repo)], cwd=cwd,
                           env=_ENV, capture_output=True, text=True)
        got = [ln.split(" — ")[0] for ln in r.stdout.splitlines() if ln.startswith("CLOSED TASK")]
        assert got == want, (cwd, r.stdout + r.stderr)


def test_rule_b_runs_the_check_before_its_merge():
    text = (REPO / "core/skills/_shared/main-push-guard.md").read_text(encoding="utf-8")
    step3 = text.split("3. Integrate it FIRST", 1)[1].split("\n4. ", 1)[0]
    check = step3.index('git_check.py closed-tasks "refs/heads/<default branch>" '
                        '"refs/remotes/origin/<default branch>"')
    assert check < step3.index("git merge --no-edit")
    routing = step3[check:step3.index("git merge --no-edit")]
    assert "**under `--headless`, STOP**, with nothing pushed" in routing
    assert "`Closed-task edits:`" in routing and "**Exit 2 or 3**: stop." in routing
    assert "On a `deleted it` or `CLOSED TASK RE-ADDED:` line, STOP." in routing
    assert "until a person merges anyway or reverts the edit" in routing
    assert step3.count("refs/remotes/origin/<default branch>") == 2, "the check and the merge read one ref"


def test_the_step_routes_the_line_before_the_merge():
    """The line is only worth printing if Step 4a item 1 says what to do with it, under both
    policies, and stops on it headless."""
    text = text_of(REPO / "core/skills/review-close/SKILL.md")
    item1 = text.split("1. **Is this branch published?**", 1)[1].split("\n2. **Merge", 1)[0]
    assert "under either policy" in item1
    bullet = item1.split("**Any `CLOSED TASK EDITED:` or `RE-ADDED:` line**", 1)[1].split("\n   ", 1)[0]
    assert "**Under `--headless`, STOP.**" in bullet
    assert "4a-SKIP" in bullet and "Step 8" in bullet
    # A re-added body has no merge-anyway arm (Wade, 2026-10-31): merging puts the stale copy back.
    assert "On a `deleted it` or `RE-ADDED:` line, 4a-SKIP it." in bullet
    row = text.split("\nClosed-task edits: ", 1)[1].split("\nSquash provenance:", 1)[0]
    assert "Step 4a item 1" in row and "`Rule B: <path>` at Step 4d's push" in row, row
