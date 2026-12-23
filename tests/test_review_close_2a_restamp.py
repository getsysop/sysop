"""Phase 538 (`Q-674`, Step 1a/2a leg): Step 2a step 3a's `Commit it to the branch` re-stamps.

The answer commits a gitignored file the branch reads, which left the branch's pending doc
naming the tip before it: Step 3b's collect then exits 6 and SKIPs the branch, and the only
route on was a full `/document-work` run. Phase 534 built `pending_doc_hold.py restamp` for
Step 2b's fix commit; the `2a-ignored-refs` arm now runs it too. The re-stamp moves past exactly
one commit, so a branch's `Commit` answers go in one `keep-ignored` run (Wade's menu answer,
2026-12-13: one commit per branch).

The behaviour tests drive the shipped scripts as subprocesses against scratch repositories.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "core" / "companion" / "scripts"
CLOSE_DIR = REPO / "core" / "skills" / "review-close"
ARM = CLOSE_DIR / "steps" / "2a-ignored-refs.md"
RESUME = CLOSE_DIR / "steps" / "prepare-resume.md"

sys.path.insert(0, str(SCRIPTS))
import close_arms  # noqa: E402

ENV = {k: v for k, v in os.environ.items()
       if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}
ENV.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

PATHS = ("app/fixtures/a.json", "app/fixtures/b.json")


def git(cwd: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=ENV)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()


def script(cwd: Path, name: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPTS / name), *args], cwd=cwd,
                          capture_output=True, text=True, env=ENV)


@pytest.fixture
def consumer(tmp_path: Path):
    """A main checkout, a linked worktree on `feat` one commit past `main` that reads two
    gitignored fixtures, and the branch's pending doc stamped at that commit."""
    main = tmp_path / "r"
    main.mkdir()
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"],
                 ["config", "user.name", "t"]):
        git(main, *args)
    (main / ".gitignore").write_text("sysop/runtime/\napp/fixtures/\n", encoding="utf-8")
    git(main, "add", "-A")
    git(main, "commit", "-qm", "base")
    wt = tmp_path / "wt-feat"
    git(main, "worktree", "add", "-q", "-b", "feat", str(wt))
    (wt / "app" / "fixtures").mkdir(parents=True)
    for i, rel in enumerate(PATHS):
        (wt / rel).write_text(f'{{"n": {i}}}\n', encoding="utf-8")
    (wt / "app" / "t.py").write_text(
        "".join(f'open("{p}")\n' for p in PATHS), encoding="utf-8")
    git(wt, "add", "app/t.py")
    git(wt, "commit", "-qm", "feat")
    reviewed = git(wt, "rev-parse", "HEAD")
    pd = wt / "sysop" / "runtime" / "pending-docs"
    pd.mkdir(parents=True)
    (pd / "feat.md").write_text(
        f"---\nbranch: feat\nbranch_tip: {reviewed}\nsummary: adds t.py\n"
        "roadmap_ids: [T-1]\n---\nbody\n", encoding="utf-8")
    return main, wt, reviewed


def begin(main: Path) -> str:
    p = script(main, "close_arms.py", "begin", "", f"scripts={close_arms.SCRIPTS_DIGEST}",
               *sorted(close_arms.ARMS))
    assert p.returncode == 0, p.stderr
    return re.search(r"^CLOSE: (\S+)$", p.stdout, re.M).group(1)


def keep(main: Path, wt: Path, action: str, *paths: str) -> subprocess.CompletedProcess:
    return script(main, "feature_branch.py", "keep-ignored", str(wt), paths[0], action, *paths[1:])


def doc(wt: Path) -> str:
    return (wt / "sysop/runtime/pending-docs/feat.md").read_text(encoding="utf-8")


def fm(wt: Path) -> dict:
    import yaml
    return yaml.safe_load(doc(wt).split("---\n")[1])


# --- the arm's sequence, end to end --------------------------------------------------------


def test_one_commit_for_the_branch_then_restamp_clears_the_collect(consumer):
    main, wt, reviewed = consumer
    cid = begin(main)
    r = script(main, "close_arms.py", "reviewed", cid, "feat")
    assert r.returncode == 0 and f"REVIEWED: feat {reviewed}" in r.stdout, r.stdout

    k = keep(main, wt, "commit", *PATHS)
    assert k.returncode == 0, k.stdout + k.stderr
    new = git(wt, "rev-parse", "HEAD")
    assert git(wt, "rev-parse", "HEAD^") == reviewed, "two answers made more than one commit"
    assert [ln.split(" at ")[0] for ln in k.stdout.splitlines()] == \
        [f"COMMITTED: {p}" for p in PATHS], k.stdout
    assert git(wt, "ls-tree", "-r", "--name-only", "HEAD", "app/fixtures").split() == list(PATHS)

    own = script(main, "close_arms.py", "reviewed", cid, "feat", "--own-commit")
    assert own.returncode == 0 and f"REVIEWED: feat {new}" in own.stdout, own.stdout

    # The arm hands restamp the sha recorded BEFORE the commit.
    ask = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed)
    assert ask.returncode == 0 and "SUMMARY: adds t.py" in ask.stdout and "ASK:" in ask.stdout, \
        ask.stdout + ask.stderr
    assert fm(wt)["branch_tip"] == reviewed, "restamp without --write wrote"
    w = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed, "--write")
    assert w.returncode == 0 and "RESTAMPED:" in w.stdout, w.stdout + w.stderr
    assert fm(wt)["branch_tip"] == new and fm(wt)["branch_tip_was"] == [reviewed]

    tip = script(main, "close_arms.py", "tip", cid, "feat")
    assert tip.returncode == 0 and f"TIP: feat {new}" in tip.stdout, tip.stdout
    col = script(main, "pending_doc_collect.py", "collect", str(wt), "feat")
    assert col.returncode == 0 and "PENDING-DOC STALE" not in col.stdout, col.stdout + col.stderr


def test_the_newer_record_is_refused_as_the_reviewed_commit(consumer):
    """The natural mistake: the sha `--own-commit` just printed is the branch's tip, not the
    commit before it, so restamp refuses and nothing is written."""
    main, wt, reviewed = consumer
    assert keep(main, wt, "commit", *PATHS).returncode == 0
    new = git(wt, "rev-parse", "HEAD")
    p = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", new, "--write")
    assert p.returncode == 5 and p.stdout.startswith("REFUSED:"), p.stdout
    assert fm(wt)["branch_tip"] == reviewed


def test_a_later_2b_fix_restamps_from_the_newer_record(consumer):
    """Step 2b reviews the branch at the 2a commit, so its fix arm's restamp starts there."""
    main, wt, reviewed = consumer
    cid = begin(main)
    assert script(main, "close_arms.py", "reviewed", cid, "feat").returncode == 0
    assert keep(main, wt, "commit", *PATHS).returncode == 0
    first = git(wt, "rev-parse", "HEAD")
    assert script(main, "close_arms.py", "reviewed", cid, "feat", "--own-commit").returncode == 0
    assert script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed,
                  "--write").returncode == 0

    (wt / "app" / "t.py").write_text('open("app/fixtures/a.json")\n', encoding="utf-8")
    f = script(main, "feature_branch.py", "fix-commit", str(wt), "feat", first, "app/t.py")
    assert f.returncode == 0, f.stdout + f.stderr
    second = git(wt, "rev-parse", "HEAD")
    assert script(main, "close_arms.py", "reviewed", cid, "feat", "--own-commit").returncode == 0
    w = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", first, "--write")
    assert w.returncode == 0 and "RESTAMPED:" in w.stdout, w.stdout + w.stderr
    assert fm(wt)["branch_tip"] == second
    assert fm(wt)["branch_tip_was"] == [reviewed, first], "branch_tip_was lost the order"
    col = script(main, "pending_doc_collect.py", "collect", str(wt), "feat")
    assert col.returncode == 0, col.stdout + col.stderr


def test_the_control_one_commit_per_path_cannot_be_restamped(consumer):
    """Why the answers are grouped: two commits are past the reviewed one, restamp refuses,
    and the collect still SKIPs the branch as stale (the route this phase replaces)."""
    main, wt, reviewed = consumer
    for rel in PATHS:
        assert keep(main, wt, "commit", rel).returncode == 0
    p = script(main, "pending_doc_hold.py", "restamp", str(wt), "feat", reviewed, "--write")
    assert p.returncode == 5 and "not one commit past" in p.stdout, p.stdout
    col = script(main, "pending_doc_collect.py", "collect", str(wt), "feat")
    assert col.returncode == 6, col.stdout + col.stderr


def test_without_the_restamp_the_collect_still_refuses(consumer):
    main, wt, _ = consumer
    assert keep(main, wt, "commit", *PATHS).returncode == 0
    col = script(main, "pending_doc_collect.py", "collect", str(wt), "feat")
    assert col.returncode == 6, col.stdout + col.stderr


# --- keep-ignored's commit of several paths ------------------------------------------------


def test_one_path_keeps_its_old_subject_and_line(consumer):
    main, wt, _ = consumer
    k = keep(main, wt, "commit", PATHS[0])
    assert k.returncode == 0 and k.stdout.startswith(f"COMMITTED: {PATHS[0]} at "), k.stdout
    assert git(wt, "log", "-1", "--format=%s") == f"fix: commit {PATHS[0]}, which the branch reads"


def test_several_paths_name_each_in_the_body(consumer):
    main, wt, _ = consumer
    assert keep(main, wt, "commit", *PATHS).returncode == 0
    assert git(wt, "log", "-1", "--format=%s") == "fix: commit 2 files the branch reads"
    assert git(wt, "log", "-1", "--format=%b").split() == list(PATHS)


def test_a_repeated_path_is_committed_once(consumer):
    main, wt, _ = consumer
    k = keep(main, wt, "commit", PATHS[0], PATHS[1], PATHS[0])
    assert k.returncode == 0 and len(k.stdout.splitlines()) == 2, k.stdout
    assert git(wt, "log", "-1", "--format=%s") == "fix: commit 2 files the branch reads"


def test_copy_takes_one_path(consumer):
    main, wt, _ = consumer
    k = keep(main, wt, "copy", *PATHS)
    assert k.returncode == 3 and "copy takes one path" in k.stdout, k.stdout
    assert not (main / PATHS[0]).exists()


def test_an_unsubstituted_further_path_commits_nothing(consumer):
    main, wt, _ = consumer
    head = git(wt, "rev-parse", "HEAD")
    k = keep(main, wt, "commit", PATHS[0], "<each further path>")
    assert k.returncode == 3 and "placeholder" in k.stdout, k.stdout
    assert git(wt, "rev-parse", "HEAD") == head
    assert git(wt, "diff", "--cached", "--name-only") == ""


def test_too_few_arguments_print_usage(consumer):
    main, wt, _ = consumer
    p = script(main, "feature_branch.py", "keep-ignored", str(wt), PATHS[0])
    assert p.returncode == 2 and "usage:" in p.stderr, p.stdout + p.stderr


def test_a_symlink_among_the_paths_stages_nothing(consumer):
    main, wt, _ = consumer
    os.symlink("a.json", wt / "app" / "fixtures" / "link.json")
    head = git(wt, "rev-parse", "HEAD")
    k = keep(main, wt, "commit", PATHS[0], "app/fixtures/link.json")
    assert k.returncode == 4 and "symlink" in k.stdout, k.stdout
    assert git(wt, "rev-parse", "HEAD") == head
    assert git(wt, "diff", "--cached", "--name-only") == ""


def test_a_failed_commit_unstages_its_paths_and_keeps_other_staged_work(consumer, tmp_path):
    """A hook that rejects the commit: before, the ignored files stayed staged, so the next
    close's Step 1a read the worktree as dirty. Another file the worktree had staged stays."""
    main, wt, _ = consumer
    (wt / "notes.txt").write_text("mine\n", encoding="utf-8")
    git(wt, "add", "notes.txt")
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "pre-commit").write_text("#!/bin/sh\necho lint failed >&2\nexit 1\n")
    (hooks / "pre-commit").chmod(0o755)
    git(wt, "config", "core.hooksPath", str(hooks))
    head = git(wt, "rev-parse", "HEAD")
    k = keep(main, wt, "commit", *PATHS)
    assert k.returncode == 4 and "lint failed" in k.stdout, k.stdout
    assert git(wt, "rev-parse", "HEAD") == head
    assert git(wt, "diff", "--cached", "--name-only") == "notes.txt"
    git(wt, "config", "--unset", "core.hooksPath")
    again = keep(main, wt, "commit", *PATHS)
    assert again.returncode == 0, again.stdout
    assert "notes.txt" not in git(wt, "ls-tree", "-r", "--name-only", "HEAD")


# --- the arm's text ------------------------------------------------------------------------


from _prose_guard_helpers import flat_stripped as _flat  # noqa: E402


def test_the_commit_answer_groups_the_branchs_paths():
    t = _flat(ARM.read_text(encoding="utf-8"))
    assert "A branch's `Commit` answers go in one commit: once every line of the branch has been " \
           "asked, run the block below once with `commit`" in t


def test_the_arm_restamps_after_the_own_commit_record_with_the_earlier_sha():
    t = ARM.read_text(encoding="utf-8")
    own = t.index('close_arms.py reviewed "<close-id>" "<branch>" --own-commit')
    stamp = t.index('pending_doc_hold.py restamp "<workspace>" "<branch>" "<reviewed commit>"')
    assert own < stamp
    flat = _flat(t[own:])
    assert "the sha on the branch's latest `REVIEWED:` line printed before this commit (Step 2a " \
           "step 1's or its re-run's" in flat
    assert "With no such line (`NOT REVIEWED:`), do not run it: leave the doc stale." in flat
    assert "not the one `--own-commit` just printed" in flat
    for word in ("`Re-stamp it: the summary still describes the branch` (Recommended)",
                 "`Leave it stale: re-run /document-work first`", "Under `--headless`, ask nothing",
                 "Step 3b's collect exits 6 and SKIPs the branch this run",
                 "(that answer, a result that says the person may be away, or **exit 5**"):
        assert word in flat, word


def test_the_dry_run_runs_neither_command():
    assert "do not run the block below or the re-stamp after it" in _flat(
        ARM.read_text(encoding="utf-8"))


def test_the_resume_applies_a_branchs_commit_answers_together():
    assert "Step 2a step 3a's commit or copy (a branch's `Commit` answers in one commit, then " \
           "its re-stamp, as that arm says)" in _flat(RESUME.read_text(encoding="utf-8"))


# --- Phase 538's round (lens B) --------------------------------------------------------------


def test_a_failed_commit_run_leaves_every_line_it_named_unanswered():
    assert "or when the block below exits non-zero (for a `commit` run, every line it named); on " \
           "`REFUSED` (exit 5), ask each such line again" in _flat(ARM.read_text(encoding="utf-8"))


def test_a_rejected_or_skipped_branch_is_not_restamped():
    assert "for a branch still headed to merge (not one this step rejects or SKIPs), re-stamp" in \
        _flat(ARM.read_text(encoding="utf-8"))


def test_the_2b_fix_arm_takes_the_latest_reviewed_line():
    """Step 2a can now record two `REVIEWED:` lines for a branch; `fix-commit` needs the tip."""
    text = _flat((CLOSE_DIR / "steps" / "2b-fix.md").read_text(encoding="utf-8"))
    assert "for a branch, the sha on its latest `REVIEWED:` line" in text


def test_the_reference_no_longer_says_the_commit_always_costs_a_rerun():
    ref = _flat((CLOSE_DIR / "REFERENCE.md").read_text(encoding="utf-8"))
    assert "costs a re-run when the doc carries `branch_tip:`, and the step says so" not in ref
    assert "**The commit answer re-stamps the doc, or costs a re-run.**" in ref


# --- Phase 538's round (lens A) --------------------------------------------------------------


def test_a_path_with_glob_characters_names_only_that_file(consumer, tmp_path):
    """`git add`/`commit`/`reset` read a pathspec as a pattern: `[id]` also matched `d`, so a
    failed commit unstaged, and a successful one committed, another file staged in the worktree."""
    main, wt, _ = consumer
    lit = "app/fixtures/[id]/x.json"
    (wt / "app" / "fixtures" / "[id]").mkdir()
    (wt / lit).write_text("{}\n", encoding="utf-8")
    (wt / "app" / "fixtures" / "d").mkdir()
    (wt / "app" / "fixtures" / "d" / "x.json").write_text("{}\n", encoding="utf-8")
    git(wt, "add", "-f", "--", "app/fixtures/d/x.json")
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "pre-commit").write_text("#!/bin/sh\nexit 1\n")
    (hooks / "pre-commit").chmod(0o755)
    git(wt, "config", "core.hooksPath", str(hooks))
    assert keep(main, wt, "commit", lit).returncode == 4
    assert git(wt, "diff", "--cached", "--name-only") == "app/fixtures/d/x.json"
    git(wt, "config", "--unset", "core.hooksPath")
    assert keep(main, wt, "commit", lit).returncode == 0
    assert git(wt, "show", "--name-only", "--format=", "HEAD") == lit
    assert git(wt, "diff", "--cached", "--name-only") == "app/fixtures/d/x.json"


def test_commit_refuses_a_standalone_clone(consumer, tmp_path):
    """The clone's `--git-common-dir` is `.git`, relative: read against the caller's directory,
    a clone passed as a linked worktree and the commit landed where no merge reads it."""
    main, _, _ = consumer
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", str(main), str(clone))
    (clone / "app" / "fixtures").mkdir(parents=True)
    (clone / PATHS[0]).write_text("{}\n", encoding="utf-8")
    head = git(clone, "rev-parse", "HEAD")
    k = keep(main, clone, "commit", PATHS[0])
    assert k.returncode == 5 and "not a linked worktree" in k.stdout, k.stdout
    assert git(clone, "rev-parse", "HEAD") == head


# --- agy's review of #1070 -------------------------------------------------------------------


def test_commit_refuses_a_linked_worktree_of_another_repository(consumer, tmp_path):
    """A worktree of a clone is linked, but its commit lands where no merge here reads it."""
    main, _, _ = consumer
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", str(main), str(clone))
    other = tmp_path / "other-wt"
    git(clone, "worktree", "add", "-q", "-b", "elsewhere", str(other))
    (other / "app" / "fixtures").mkdir(parents=True)
    (other / PATHS[0]).write_text("{}\n", encoding="utf-8")
    head = git(other, "rev-parse", "HEAD")
    k = keep(main, other, "commit", PATHS[0])
    assert k.returncode == 5 and "another repository" in k.stdout, k.stdout
    assert git(other, "rev-parse", "HEAD") == head


def test_non_utf8_hook_output_still_unstages(consumer, tmp_path):
    main, wt, _ = consumer
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "pre-commit").write_bytes(b"#!/bin/sh\nprintf '\\377\\376 bad\\n' >&2\nexit 1\n")
    (hooks / "pre-commit").chmod(0o755)
    git(wt, "config", "core.hooksPath", str(hooks))
    k = keep(main, wt, "commit", *PATHS)
    assert k.returncode == 4 and k.stdout.startswith("FAILED: git commit"), k.stdout + k.stderr
    assert git(wt, "diff", "--cached", "--name-only") == ""


def test_the_further_paths_are_quoted():
    assert "each further one added after `commit`, each in double quotes as `<path>` is." in \
        _flat(ARM.read_text(encoding="utf-8"))
