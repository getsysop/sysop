"""`close_index.py --file` commits a close's own filings from `HEAD`'s index (`Q-804`).

`/review-close` files a task at two places: 4a-fix item 6's close notes, at the start of Step 4d,
and Step 3c's unrunnable smoke defects. Both ran `/add-task`'s edit and then
`git add -- tasks/index.yml`, which staged the whole disk copy, so another writer's uncommitted
edit there (a claim's Step 4a flip, before its own `--commit-claim`) landed under the close's
subject. These tests hold the fix: the filing is committed from `HEAD`'s index plus only the ids
named, with their bodies and the `--with` files, in a temporary git index, after validating the
tree. They also hold route 2's and route 3's text: a staged index edit stops the close's plain
commits, and a claim refuses before writing anything off the default branch.
"""
from __future__ import annotations

import re
import subprocess
import sys

import pytest
import yaml

from test_close_index_commit import (  # noqa: F401  (`repo` is a fixture)
    REPO_ROOT, _close, _disk_status, _flip_on_disk, _git, _row, _status_at, _tree, repo)

REVIEW_CLOSE = REPO_ROOT / "core" / "skills" / "review-close"

ENTRY = """\
- id: FIX-0010
  title: "FIX-0010"
  status: open
  kind: tech
  effort: Low
  priority: medium
  phase: 1
  user_action: false
  body: open/FIX-0010.md
"""


def _file_entry(root, entry=ENTRY, tid="FIX-0010", body=True):
    """`/add-task` Steps 5.1 and 5.2: the entry appended with the editor, and its body."""
    p = root / "tasks" / "index.yml"
    p.write_text(p.read_text(encoding="utf-8") + entry)
    if body:
        (root / "tasks" / "open" / f"{tid}.md").write_text(f"# {tid}\n\nfiled at close\n")


def _head(root):
    return _git(root, "rev-parse", "HEAD").stdout.strip()


def _ids_at(root, rev):
    data = yaml.safe_load(_git(root, "show", f"{rev}:tasks/index.yml").stdout)
    return [t["id"] for t in data["tasks"]]


def test_a_filing_commits_the_entry_and_its_body_as_written(repo):
    """With no other writer's edit on disk, the commit is the disk text byte for byte: what the
    old `git add` committed."""
    p = repo / "tasks" / "index.yml"
    p.write_text("# a comment the editor kept\n" + p.read_text(encoding="utf-8"))
    _git(repo, "commit", "-qam", "comment")
    _file_entry(repo)
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 0, r.stderr
    sha = _row(r.stdout, "FILE_COMMIT")
    assert sha and re.fullmatch(r"[0-9a-f]{40}", sha) and sha == _head(repo), r.stdout
    assert _row(r.stdout, "FILED_IDS") == "FIX-0010"
    assert _git(repo, "log", "-1", "--format=%s").stdout.strip() == \
        "docs: review-close file close notes — 1 task(s)"
    assert _git(repo, "show", "HEAD:tasks/index.yml").stdout == p.read_text(encoding="utf-8")
    assert "tasks/open/FIX-0010.md" in _tree(repo)
    assert _git(repo, "status", "--porcelain").stdout == ""


def test_the_smoke_kind_takes_its_own_subject(repo):
    _file_entry(repo)
    r = _close(repo, "--merge-target", "main", "--file", "smoke", "FIX-0010")
    assert r.returncode == 0, r.stderr
    assert _git(repo, "log", "-1", "--format=%s").stdout.strip() == \
        "docs: review-close file unrunnable smoke — 1 task(s)"


def test_a_claims_uncommitted_flip_stays_on_disk_and_out_of_the_filing(repo):
    """The defect: a claim's Step 4a flip, made before its lock, sat on disk. The disk validator
    fails on it, and `git add -- tasks/index.yml` would have committed it."""
    _flip_on_disk(repo, "TECH-0002", "in_progress")
    _file_entry(repo)
    v = subprocess.run([sys.executable, "sysop/scripts/validate_tasks.py"], cwd=repo,
                       capture_output=True, text=True)
    assert v.returncode != 0, "the fixture should be the state the disk validator failed on"
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 0, r.stderr
    assert _ids_at(repo, "HEAD")[-1] == "FIX-0010"
    assert _status_at(repo, "HEAD", "TECH-0002") == "open"
    assert _disk_status(repo, "TECH-0002") == "in_progress"
    on_disk = yaml.safe_load((repo / "tasks" / "index.yml").read_text(encoding="utf-8"))
    assert [t["id"] for t in on_disk["tasks"]][-1] == "FIX-0010"


def test_a_claims_staged_flip_stays_out_of_the_filing(repo):
    """A failed `--commit-claim` leaves its flip staged; the filing is built beside it."""
    _flip_on_disk(repo, "TECH-0002", "in_progress")
    _git(repo, "add", "tasks/index.yml")
    _file_entry(repo)
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 0, r.stderr
    assert _status_at(repo, "HEAD", "TECH-0002") == "open"
    assert _disk_status(repo, "TECH-0002") == "in_progress"


def test_an_extended_body_is_committed_with_no_id(repo):
    body = repo / "tasks" / "open" / "TECH-0002.md"
    body.write_text(body.read_text(encoding="utf-8") + "\nextended at close\n")
    r = _close(repo, "--merge-target", "main", "--file", "notes",
               "--with", "tasks/open/TECH-0002.md")
    assert r.returncode == 0, r.stderr
    assert _row(r.stdout, "FILED_IDS") == "(none)"
    assert "extended at close" in _git(repo, "show", "HEAD:tasks/open/TECH-0002.md").stdout
    assert _git(repo, "log", "-1", "--format=%s").stdout.strip() == \
        "docs: review-close file close notes — 1 task(s)"


def test_a_rerun_after_the_commit_commits_nothing(repo):
    _file_entry(repo)
    assert _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010").returncode == 0
    before = _head(repo)
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 0, r.stderr
    assert (_row(r.stdout, "FILE_COMMIT") or "").startswith("(none:")
    assert _row(r.stdout, "ALREADY_FILED") == "FIX-0010"
    assert _head(repo) == before


def test_the_commit_is_made_while_the_tracker_mutex_is_held(repo):
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\n[ -e sysop/runtime/tracker.write.lock ] || "
                    "{ echo NO-LOCK-DURING-COMMIT >&2; exit 1; }\n")
    hook.chmod(0o755)
    _file_entry(repo)
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 0, r.stderr
    assert not (repo / "sysop" / "runtime" / "tracker.write.lock").exists()


def test_a_tree_the_validator_rejects_is_not_committed(repo):
    _file_entry(repo, ENTRY.replace("status: open", "status: nonsense"))
    before = _head(repo)
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 1
    assert "validate_tasks.py exited" in r.stderr and "Nothing was committed" in r.stderr
    assert _head(repo) == before


def test_a_checkout_not_on_the_merge_target_commits_nothing(repo):
    _git(repo, "checkout", "-qb", "elsewhere")
    _file_entry(repo)
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode != 0 and "not main" in r.stderr
    assert _git(repo, "rev-parse", "main").stdout == _git(repo, "rev-parse", "elsewhere").stdout


@pytest.mark.parametrize("args, needle", [
    (["--file", "notes", "NOPE-0001"], "not in the working tree"),
    (["--file", "notes", "TECH-0002"], "already in HEAD's tasks/index.yml with other fields"),
    (["--file", "notes", "FIX-0010", "--with", "README.md"], "--with takes a path under tasks/"),
    (["--file", "notes", "FIX-0010", "--with", "tasks/../README.md"], "--with takes a path"),
    (["--file", "notes", "FIX-0010", "--with", "/etc/hosts"], "--with takes a path"),
    (["--file", "notes", "FIX-0010", "--with", "tasks/index.yml"], "do not pass tasks/index.yml"),
    (["--file", "notes", "FIX-0010", "--with", "tasks/open/GONE.md"], "not a regular file"),
    (["--file", "notes", "FIX-0010", "--with"], "--with needs at least one path"),
    (["--file", "other", "FIX-0010"], "--file takes notes or smoke"),
    (["--file", "notes"], "--file needs the ids"),
    (["--file", "notes", "--keep-locks", "FIX-0010"], "not a task id"),
])
def test_a_refused_filing_commits_nothing(repo, args, needle):
    _file_entry(repo)
    title = repo / "tasks" / "index.yml"
    title.write_text(title.read_text(encoding="utf-8").replace("title: TECH-0002", "title: edited"))
    before = _head(repo)
    r = _close(repo, "--merge-target", "main", *args)
    assert r.returncode != 0
    assert needle in r.stderr, r.stderr
    assert _head(repo) == before


def test_file_without_a_merge_target_is_refused(repo):
    _file_entry(repo)
    r = _close(repo, "--file", "notes", "FIX-0010")
    assert r.returncode != 0 and "--file needs --merge-target" in r.stderr


# ── The skill text ────────────────────────────────────────────────────────────────────────


def _read(rel):
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def test_both_filings_commit_through_the_script_and_never_add_the_whole_index():
    skill = _read("core/skills/review-close/SKILL.md")
    smoke = _read("core/skills/review-close/steps/3c-signals.md")
    assert ('python3 sysop/scripts/close_index.py --merge-target "<merge target>" --file notes '
            '"<filed id>" --with "<other file>"') in skill
    assert ('python3 sysop/scripts/close_index.py --merge-target "<default branch>" --file smoke '
            '"<filed id>" --with "<other file>"') in smoke
    for text in (skill, smoke):
        assert "git add -- tasks/index.yml" not in text
        # Step 5.3 is `/add-task`'s disk validator, which fails on another writer's flip.
        assert "5.1–5.3" not in text
    assert "`/add-task` Steps 2, 3, 5.1 and 5.2" in skill
    assert "`/add-task` Steps 2, 3, 5.1 and 5.2" in smoke


@pytest.mark.parametrize("rel, commit", [
    ("core/skills/review-close/SKILL.md",
     'git commit -m "docs: consolidate documentation for <N> merged branches"'),
    ("core/skills/review-close/steps/4a-fix.md",
     'git commit -m "docs: review-close fix at close — <N> note(s)"'),
])
def test_the_closes_plain_commits_stop_on_a_staged_index(rel, commit):
    lines = [ln for ln in _read(rel).splitlines() if commit in ln]
    assert len(lines) == 1, lines
    assert 'git_check.py nothing-staged "tasks/index.yml" && ' in lines[0]
    assert lines[0].index("nothing-staged") < lines[0].index("git commit")


@pytest.mark.parametrize("rel, step, flip", [
    ("core/skills/claim-task/SKILL.md", "### 4a. Flip", "python3 - <<'PY' \"<TASK_ID>\""),
    ("core/skills/auto-build/SKILL.md", "## Step 5: Sequential Pre-Claim", "# 5.1 — flip index.yml"),
])
def test_a_claim_checks_the_default_branch_before_its_flip(rel, step, flip):
    text = _read(rel)
    start = text.index(step)
    gate = text.find('python3 sysop/scripts/git_check.py head-is "<default branch>"\n```', start)
    assert start < gate < text.index(flip, start)


# ── Phase 525's round (lens A) ────────────────────────────────────────────────────────────

ENTRY_11 = ENTRY.replace("FIX-0010", "FIX-0011")


def test_an_entry_a_claim_committed_still_gets_its_body(repo):
    """A claim's `--commit-claim` commits the whole disk index, so the close's filed entry can
    reach HEAD without its body; the filing must still commit the body, not report done."""
    _file_entry(repo)
    _git(repo, "commit", "-qm", "a claim's commit of the whole index", "--", "tasks/index.yml")
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 0, r.stderr
    assert _row(r.stdout, "ALREADY_FILED") == "FIX-0010"
    assert re.fullmatch(r"[0-9a-f]{40}", _row(r.stdout, "FILE_COMMIT") or ""), r.stdout
    assert "tasks/open/FIX-0010.md" in _tree(repo)
    # The subject counts the task whose body this commit carries, not zero.
    assert _git(repo, "log", "-1", "--format=%s").stdout.strip() == \
        "docs: review-close file close notes — 1 task(s)"


def test_ids_given_out_of_append_order_still_commit_the_disk_text(repo):
    _file_entry(repo)
    _file_entry(repo, ENTRY_11, "FIX-0011")
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0011", "FIX-0010")
    assert r.returncode == 0, r.stderr
    assert _git(repo, "status", "--porcelain").stdout == ""
    assert _ids_at(repo, "HEAD")[-2:] == ["FIX-0010", "FIX-0011"]


def _insert_first(root, entry=ENTRY):
    """An entry put above the others, as a runner that groups by phase or status may."""
    p = root / "tasks" / "index.yml"
    text = p.read_text(encoding="utf-8")
    at = text.index("- id:")
    indent = text[text.rfind("\n", 0, at) + 1:at]
    p.write_text(text[:at - len(indent)] + "".join(indent + l for l in entry.splitlines(True))
                 + text[at - len(indent):])


def test_an_entry_filed_above_others_is_committed_as_written(repo):
    """#1105: only an append matched "the disk copy is HEAD plus the filings", so an entry put
    mid-file made the commit a re-dump. It dropped the index's comments and left the disk copy
    differing from it by order alone, which the step calls another writer's edit."""
    p = repo / "tasks" / "index.yml"
    p.write_text("# a comment the editor kept\n" + p.read_text(encoding="utf-8"))
    _git(repo, "commit", "-qam", "comment")
    _insert_first(repo)
    (repo / "tasks" / "open" / "FIX-0010.md").write_text("# FIX-0010\n\nfiled\n")
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 0, r.stderr
    assert _ids_at(repo, "HEAD")[0] == "FIX-0010"
    assert _git(repo, "show", "HEAD:tasks/index.yml").stdout == p.read_text(encoding="utf-8")
    assert _git(repo, "status", "--porcelain").stdout == ""


def test_another_writers_reorder_beside_a_filing_stays_out(repo):
    """Only the filed entries' position is ignored: entries `HEAD` holds, moved on disk, are
    another writer's edit, so the commit is HEAD's order plus the filing."""
    p = repo / "tasks" / "index.yml"
    before = _ids_at(repo, "HEAD")
    assert len(before) > 1
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    data["tasks"].reverse()
    p.write_text(yaml.safe_dump(data, sort_keys=False))
    _insert_first(repo)
    (repo / "tasks" / "open" / "FIX-0010.md").write_text("# FIX-0010\n\nfiled\n")
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 0, r.stderr
    assert _ids_at(repo, "HEAD") == before + ["FIX-0010"]


def test_another_sessions_unnamed_filing_stays_out_of_a_mid_file_one(repo):
    """Only the ids this close names are its own: another new entry on disk is a difference."""
    _insert_first(repo)
    (repo / "tasks" / "open" / "FIX-0010.md").write_text("# FIX-0010\n")
    index = repo / "tasks" / "index.yml"
    index.write_text(index.read_text() + ENTRY.replace("FIX-0010", "FIX-0011"))
    (repo / "tasks" / "open" / "FIX-0011.md").write_text("# FIX-0011\n")
    before = index.read_text()
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "FIX-0010" in _ids_at(repo, "HEAD") and "FIX-0011" not in _ids_at(repo, "HEAD")
    assert index.read_text() == before


def test_a_crlf_index_is_committed_as_written(repo):
    p = repo / "tasks" / "index.yml"
    p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))
    _git(repo, "commit", "-qam", "crlf")
    p.write_bytes(p.read_bytes() + ENTRY.replace("\n", "\r\n").encode())
    (repo / "tasks" / "open" / "FIX-0010.md").write_text("# FIX-0010\n\nfiled\n")
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 0, r.stderr
    assert _git(repo, "status", "--porcelain").stdout == ""
    blob = subprocess.run(["git", "-C", str(repo), "show", "HEAD:tasks/index.yml"],
                          capture_output=True).stdout
    assert blob == p.read_bytes()


def test_a_merge_in_progress_commits_nothing(repo):
    _file_entry(repo)
    (repo / ".git" / "MERGE_HEAD").write_text(_head(repo) + "\n")
    before = _head(repo)
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode != 0 and "MERGE_HEAD exists" in r.stderr
    assert _head(repo) == before


def test_another_writers_edit_outside_tasks_list_stays_out(repo):
    """Only HEAD's index plus the filed entries: a disk edit to `phases:` is not committed."""
    p = repo / "tasks" / "index.yml"
    p.write_text(p.read_text(encoding="utf-8").replace("title: p\n", "title: edited\n"))
    _file_entry(repo)
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 0, r.stderr
    head = yaml.safe_load(_git(repo, "show", "HEAD:tasks/index.yml").stdout)
    assert head["phases"][0]["title"] == "p"
    assert _ids_at(repo, "HEAD")[-1] == "FIX-0010"


def test_a_doubled_id_on_disk_is_refused_and_a_repeated_argument_files_once(repo):
    _file_entry(repo)
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010", "FIX-0010")
    assert r.returncode == 0, r.stderr
    assert _ids_at(repo, "HEAD").count("FIX-0010") == 1
    _file_entry(repo, ENTRY_11, "FIX-0011")
    _file_entry(repo, ENTRY_11, "FIX-0011")
    before = _head(repo)
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0011")
    assert r.returncode != 0 and "more than once" in r.stderr
    assert _head(repo) == before


def test_a_symlinked_with_path_and_a_linked_head_index_are_refused(repo, tmp_path):
    _file_entry(repo)
    outside = tmp_path / "outside.md"
    outside.write_text("x\n")
    (repo / "tasks" / "open" / "LINK.md").symlink_to(outside)
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010",
               "--with", "tasks/open/LINK.md")
    assert r.returncode != 0 and "not a regular file" in r.stderr
    (repo / "tasks" / "open" / "LINK.md").unlink()
    real = repo / "tasks" / "real.yml"
    (repo / "tasks" / "index.yml").rename(real)
    (repo / "tasks" / "index.yml").symlink_to("real.yml")
    _git(repo, "add", "-A", "tasks")
    _git(repo, "commit", "-qm", "linked index")
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode != 0 and "cannot commit through a link" in r.stderr


def test_a_tasks_prefixed_body_is_committed(repo):
    _file_entry(repo, ENTRY.replace("body: open/FIX-0010.md", "body: tasks/open/FIX-0010.md"))
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 0, r.stderr
    assert "tasks/open/FIX-0010.md" in _tree(repo)


def test_a_commit_that_lands_without_the_entry_is_reported(repo):
    """The post-commit check: a hook that rewrites the commit to its parent's tree."""
    hook = repo / ".git" / "hooks" / "post-commit"
    hook.write_text("#!/bin/sh\n[ -e .git/rewrote ] && exit 0\n: > .git/rewrote\n"
                    "git read-tree HEAD~1 && git commit -q --amend --allow-empty -m rewritten\n")
    hook.chmod(0o755)
    _file_entry(repo)
    r = _close(repo, "--merge-target", "main", "--file", "notes", "FIX-0010")
    assert r.returncode == 1 and "is not at a commit" in r.stderr, (r.stdout, r.stderr)


def test_nothing_staged_sees_a_flip_staged_through_a_symlinked_index(tmp_path):
    root = tmp_path / "r"
    (root / "planning").mkdir(parents=True)
    (root / "tasks").mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True, capture_output=True)
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(root, "config", k, v)
    (root / "planning" / "index.yml").write_text("tasks: []\n")
    (root / "tasks" / "index.yml").symlink_to("../planning/index.yml")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "i")
    check = [sys.executable, str(REPO_ROOT / "core/companion/scripts/git_check.py"),
             "nothing-staged", "tasks/index.yml"]
    assert subprocess.run(check, cwd=root, capture_output=True).returncode == 0
    (root / "planning" / "index.yml").write_text("tasks: [x]\n")
    _git(root, "add", "planning/index.yml")
    r = subprocess.run(check, cwd=root, capture_output=True, text=True)
    assert r.returncode == 1 and "has staged changes" in r.stdout


# Phase 525's round (lens B, F7): the sentences the rulings rest on, pinned by a named test
# rather than only by a span hash the next editor re-derives.
def test_a_claims_stop_before_the_flip_skips_the_rollback_and_stops_the_batch():
    claim = " ".join(_read("core/skills/claim-task/SKILL.md").split())
    assert ("On a `STOP:` line, stop and report it. Nothing was written, so skip the rollback "
            "below.") in claim
    build = " ".join(_read("core/skills/auto-build/SKILL.md").split())
    assert "On a `STOP:` line from either check, stop before 5.1: nothing was written." in build


def test_a_staged_index_edit_is_never_the_closes_to_commit_or_unstage():
    skill = " ".join(_read("core/skills/review-close/SKILL.md").split())
    assert ("It is not this close's to commit or to unstage; once that writer has committed it, "
            "or a person has unstaged it, re-run the command.") in skill
    assert "git restore --staged" not in skill
    fix = " ".join(_read("core/skills/review-close/steps/4a-fix.md").split())
    assert "stop the close and report it, as Step 4c item 7 does." in fix
    assert ('`python3 sysop/scripts/git_check.py nothing-staged "tasks/index.yml" && git add '
            'review_tasks.md && git commit -m "docs: save pending review tasks" -- review_tasks.md`') in skill
    assert ("commit with `docs: archive <round-or-batch-list> to <archive-file>`, naming both files "
            "after `--`, in one call after "
            '`python3 sysop/scripts/git_check.py nothing-staged "tasks/index.yml" &&`.') in skill


def test_step_3c_filing_fence_holds_only_the_filing_command():
    text = _read("core/skills/review-close/steps/3c-signals.md")
    fences = [m.group(1) for m in re.finditer(r"```bash\n(.*?)```", text, re.S)
              if "close_index.py" in m.group(1)]
    assert len(fences) == 1
    assert [ln.strip() for ln in fences[0].strip().splitlines()] == [
        'python3 sysop/scripts/close_index.py --merge-target "<default branch>" --file smoke '
        '"<filed id>" --with "<other file>"']
