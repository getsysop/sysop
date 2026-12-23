"""`Q-703`, the scripts half: a tag named like the default branch is not the default branch.

git resolves a bare name tag-first (`refs/tags/<n>` before `refs/heads/<n>`), and
`git rev-parse --abbrev-ref HEAD` / `git symbolic-ref --short HEAD` print `heads/<n>` when a
tag shares the branch's name. `tests/test_branch_operand_qualified.py` holds the feature-branch
half (`Q-686`, Phase 409) and the skill-text census; this module holds the default branch's
script sites, each driven against the collision. Two placements matter:

* **the tag behind the branch** (the entry's reproduction): a check reads the tag's
  older commit, or reads HEAD as `heads/main`, and refuses or withholds — loud, or quiet;
* **the tag holding work the branch does not**: an ancestry check on the bare name reads an
  unmerged branch as merged — the fail-open direction (`cleanup_worktrees.sh --clean`
  removing a live worktree, `close_batch.sh` flipping a batch `Merged`).

The collision-free behaviour is the neighbouring modules' (`test_cleanup_worktrees_sh.py`,
`test_close_batch_sh.py` and the others run the same scripts with no tag); a test here carries a
control where the direction it pins could pass vacuously. Two sites are pinned by the spelling
census alone: `sitrep_survey.py`'s in-main check and `smoke_detect.py`'s label.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "core" / "companion" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import ignored_refs as ir  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skill_runner_text import text_of  # noqa: E402
import permission_denied_hook as hook  # noqa: E402
import scope_overlap as so  # noqa: E402
import sitrep_survey as ss  # noqa: E402

_ENV = {k: v for k, v in os.environ.items()
        if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}


def _g(root: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, env=_ENV)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()


def _init(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _g(root, "-c", "init.defaultBranch=main", "init", "-q")
    _g(root, "config", "user.email", "t@example.invalid")
    _g(root, "config", "user.name", "t")
    _g(root, "config", "commit.gpgsign", "false")
    return root


def _commit(root: Path, name: str, text: str | None = None) -> str:
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text if text is not None else f"{name}\n", encoding="utf-8")
    _g(root, "add", name)
    _g(root, "commit", "-qm", name)
    return _g(root, "rev-parse", "HEAD")


def _run(cwd: Path, *argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(list(argv), cwd=cwd, capture_output=True, text=True, env=_ENV)


def _bare_main_is_the_tag(root: Path) -> None:
    """The premise, asserted: bare `main` is the tag here, not the branch."""
    assert _g(root, "rev-parse", "main") == _g(root, "rev-parse", "refs/tags/main")
    assert _g(root, "rev-parse", "main") != _g(root, "rev-parse", "refs/heads/main")


# ── the HEAD reads ──

@pytest.fixture
def behind(tmp_path: Path) -> Path:
    """On `main`, with a tag `main` one commit behind it."""
    root = _init(tmp_path / "repo")
    _commit(root, "seed")
    _g(root, "tag", "main")
    _commit(root, "next")
    _bare_main_is_the_tag(root)
    return root


def test_the_hook_reads_the_default_branch_by_its_name(behind):
    assert hook._current_branch(str(behind)) == "main"
    assert hook._match_protected_commit("git commit -m x", str(behind)) is not None


def test_the_hook_reads_a_detached_head_as_no_branch(behind):
    _g(behind, "checkout", "-q", "--detach")
    assert hook._current_branch(str(behind)) == ""
    assert hook._match_protected_commit("git commit -m x", str(behind)) is None


def test_the_resolvers_name_an_unborn_default_branch(tmp_path):
    """No commits, so the resolvers' last arm reads the unborn HEAD's name — with a tag
    `trunk` fetched in, which `symbolic-ref --short HEAD` reads as `heads/trunk` (round 1,
    lens B: an unborn repository can hold a tag)."""
    src = _init(tmp_path / "src")
    _commit(src, "seed")
    _g(src, "tag", "trunk")
    root = tmp_path / "unborn"
    root.mkdir()
    _g(root, "-c", "init.defaultBranch=trunk", "init", "-q")
    _g(root, "fetch", "-q", str(src), "refs/tags/trunk:refs/tags/trunk")
    assert _g(root, "symbolic-ref", "--short", "HEAD") == "heads/trunk"    # the premise
    assert ss.resolve_default_branch(root) == "trunk"
    r = _run(root, "bash", str(SCRIPTS / "default_branch.sh"))
    assert r.returncode == 0 and r.stdout.strip() == "trunk", (r.stdout, r.stderr)


_TASKS = """\
# Review Tasks

### Batch 1 — First `Pending`

- [ ] **TASK-1**: a task
  `src/a.py:1` `[verified]` — description
"""


def test_close_batch_sweeps_the_batch_locks_on_the_default_branch(behind):
    """`close_landed_on_main` gates the sweep; it read HEAD as `heads/main` and withheld it."""
    (behind / "review_tasks.md").write_text(_TASKS)
    _g(behind, "add", "-A")
    _g(behind, "commit", "-qm", "tasks")
    lock = behind / "sysop" / "runtime" / "locks" / "BATCH-1.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text("batch: 1\n")
    r = _run(behind, "bash", str(SCRIPTS / "close_batch.sh"), "1")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert not lock.exists(), r.stdout


def _a_pyyaml_interpreter_is_reachable() -> bool:
    """`claim_task.sh --commit-claim`'s own order: the venv candidates, then `python3`."""
    for cand in (REPO / ".venv/bin/python3", REPO / "venv/bin/python3"):
        if cand.exists() and subprocess.run(
                [str(cand), "-c", "import yaml"], capture_output=True).returncode == 0:
            return True
    found = shutil.which("python3")
    return bool(found) and subprocess.run(
        [found, "-c", "import yaml"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _a_pyyaml_interpreter_is_reachable(),
                    reason="claim_task.sh --commit-claim needs an interpreter with PyYAML")
def test_a_claim_commits_on_the_default_branch_past_a_same_named_tag(tmp_path):
    """Both Rule A reads (before the flip and at the commit) compared `heads/main` with
    `main` and refused every claim with 'The primary checkout is on heads/main'."""
    main = _init(tmp_path / "main")
    (main / "tasks" / "open").mkdir(parents=True)
    (main / "sysop" / "scripts").mkdir(parents=True)
    (main / ".gitignore").write_text("sysop/runtime/\n.venv/\n")
    (main / "tasks" / "index.yml").write_text(
        "schema_version: 1\ntasks:\n  - id: TECH-0001\n    title: task\n    status: open\n"
        "    kind: tech\n    effort: 1\n    priority: medium\n")
    (main / "tasks" / "open" / "TECH-0001.md").write_text("# TECH-0001\n")
    for name in ("claim_task.sh", "_git_lib.sh", "validate_tasks.py", "default_branch.sh",
                 "_log.py"):
        if (SCRIPTS / name).exists():
            (main / "sysop" / "scripts" / name).write_bytes((SCRIPTS / name).read_bytes())
    if (REPO / ".venv" / "bin" / "python3").exists():
        (main / ".venv").symlink_to(REPO / ".venv")
    _g(main, "add", "-A")
    _g(main, "commit", "-qm", "init")
    _g(main, "tag", "main")
    _commit(main, "next")
    _bare_main_is_the_tag(main)
    r = _run(main, "bash", "sysop/scripts/claim_task.sh", "--commit-claim", "TECH-0001")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "heads/main" not in r.stderr
    assert "status: in_progress" in _g(main, "show", "refs/heads/main:tasks/index.yml")


# ── the default branch as an operand ──

@pytest.fixture
def ahead(tmp_path: Path) -> Path:
    """`main` at `seed`; branch `feat/side` one commit past it, merged nowhere; a tag `main`
    at `feat/side`'s tip — so the bare name holds work the branch does not."""
    root = _init(tmp_path / "repo")
    _commit(root, "seed")
    _g(root, "checkout", "-q", "-b", "feat/side")
    _commit(root, "side.py", "import x\n")
    _g(root, "tag", "main")
    _g(root, "checkout", "-q", "main")
    _bare_main_is_the_tag(root)
    return root


def test_cleanup_does_not_read_a_branch_the_tag_holds_as_merged(ahead, tmp_path):
    wt = tmp_path / "wt-side"
    _g(ahead, "worktree", "add", "-q", str(wt), "feat/side")
    r = _run(ahead, "bash", str(SCRIPTS / "cleanup_worktrees.sh"), "list")
    assert r.returncode == 0, r.stderr
    line = next(ln for ln in r.stdout.splitlines() if wt.name in ln)
    assert "MERGED" not in line, r.stdout


_BATCH = """\
# Review Tasks

### Batch 1 — First batch `Pending`

> **Branch:** `feat/side`

- [ ] task one
"""


def _direct_batch(root: Path) -> None:
    (root / "review_tasks.md").write_text(_BATCH)
    (root / "CLAUDE.md").write_text("# Fixture\n\n## Merge policy\n\ndirect\n")
    _g(root, "add", "-A")
    _g(root, "commit", "-qm", "tasks")


def test_close_batch_does_not_verify_a_batch_the_tag_holds(ahead):
    """Under `direct` the target was bare `main`: `_ref_id` read no branch, so the target arm
    never ran, and the default-branch arm asked the tag."""
    _direct_batch(ahead)
    r = _run(ahead, "bash", str(SCRIPTS / "close_batch.sh"), "1")
    assert "verified merged" not in r.stdout, r.stdout
    assert "is NOT merged into" in r.stdout, (r.stdout, r.stderr)
    assert "`Pending`" in (ahead / "review_tasks.md").read_text()


def test_close_batch_verifies_a_batch_merged_into_the_branch_past_the_tag(behind):
    """The other placement: the batch is in branch `main` and not in the older tag."""
    _g(behind, "checkout", "-q", "-b", "feat/side")
    _commit(behind, "side.py")
    _g(behind, "checkout", "-q", "main")
    _g(behind, "merge", "-q", "--ff-only", "feat/side")
    _direct_batch(behind)
    r = _run(behind, "bash", str(SCRIPTS / "close_batch.sh"), "1")
    assert "verified merged" in r.stdout, (r.stdout, r.stderr)


def test_scope_overlap_reads_the_worktrees_committed_paths(ahead):
    _g(ahead, "checkout", "-q", "feat/side")
    ok, paths = so._run_git_name_only(str(ahead), "main")
    assert ok and paths == ["side.py"], paths


def test_the_ignored_file_check_reads_the_lines_the_branch_adds(ahead):
    """`/claim-task` passes the default branch's name as BASE; a sha still passes through."""
    _g(ahead, "checkout", "-q", "feat/side")
    assert ("side.py", 1, "import x") in ir.added_lines(ahead, "main")
    seed = _g(ahead, "rev-parse", "refs/heads/main")
    assert ("side.py", 1, "import x") in ir.added_lines(ahead, seed)
    assert ir._base_ref(ahead, seed) == seed


def test_sitrep_does_not_read_a_branch_the_tag_holds_as_merged(ahead):
    d = ahead / "sysop" / "runtime" / "pending-docs"
    d.mkdir(parents=True)
    (d / "feat-side.md").write_text(
        "---\nheld_since: '2026-12-08'\nbranch: \"feat/side\"\nroadmap_ids: [T1]\n---\n\nheld\n")
    assert ss._default_branch_refs(ahead) == ["refs/heads/main"]
    assert ss._merged_into_default(ahead, "feat/side", None, None, False) == ""
    assert len(ss._commits_ahead_of_main("feat/side", ahead)) == 1   # round 1, lens A
    # The control, and the display name: merged into the branch, it reads `main`.
    _g(ahead, "merge", "-q", "--ff-only", "refs/heads/feat/side")
    assert ss._merged_into_default(ahead, "feat/side", None, None, False) == "main"


def test_close_batch_qualifies_a_merge_target_naming_the_default_branch(behind):
    """Step 6 passes `--merge-target "<default branch>"`. With no resolvable default (both
    `main` and `master`, no `origin/HEAD`) only the target arm decides, and a bare `main`
    made `_ref_id` print no branch, so a merged batch was refused (round 1, lens B)."""
    _g(behind, "branch", "master", "refs/heads/main")
    _g(behind, "checkout", "-q", "-b", "feat/side")
    _commit(behind, "side.py")
    _g(behind, "checkout", "-q", "main")
    _g(behind, "merge", "-q", "--ff-only", "feat/side")
    (behind / "review_tasks.md").write_text(_BATCH)
    (behind / "CLAUDE.md").write_text("# Fixture\n\n## Merge policy\n\npr\n")
    _g(behind, "add", "-A")
    _g(behind, "commit", "-qm", "tasks")
    r = _run(behind, "bash", str(SCRIPTS / "close_batch.sh"), "--merge-target", "main", "1")
    assert "verified merged" in r.stdout, (r.stdout, r.stderr)


def test_a_resume_does_not_read_a_branch_the_tag_holds_as_gone(tmp_path):
    """`close_run.py`'s `merged_at_begin` and `compare` asked bare `main`: a tag `main` moved
    onto an unmerged branch between `begin` and `check` read it `GONE … merged in main`, and
    the resume dropped it (round 1, lens B)."""
    import close_run as cr
    root = _init(tmp_path / "repo")
    _commit(root, "seed")
    _g(root, "checkout", "-q", "-b", "feat/side")
    _commit(root, "side.py")
    _g(root, "checkout", "-q", "main")
    r = _run(root, sys.executable, str(SCRIPTS / "close_run.py"), "begin", "main", "feat/side")
    assert r.returncode == 0, (r.stdout, r.stderr)
    (run,) = list((root / "sysop" / "runtime" / "close").iterdir())
    manifest = __import__("json").loads((run / "manifest.json").read_text())
    _g(root, "tag", "main", "feat/side")
    _bare_main_is_the_tag(root)
    assert not [ln for ln in cr.compare(root, manifest) if ln.startswith("GONE feat/side")]
    # The control, and the display name: merged into the branch, it is gone into `main`.
    _g(root, "merge", "-q", "--ff-only", "refs/heads/feat/side")
    assert "GONE feat/side: merged in main" in cr.compare(root, manifest)


# ── the pre-claim pull ──

_CLAIM_TASKS = """\
# Review Tasks

### Batch 7 — Seven `Pending`

> **Branch:** `review/batch-7`

- [ ] TASK-1 one

## Statistics

| Batch | Status |
|---|---|
| (Batch 7) | Pending |

Grand Total — 0 done, 1 open
"""


def test_the_pre_claim_pull_takes_origins_branch_not_its_tag(tmp_path):
    """A bare `pull --ff-only origin main` fetched origin's TAG `main` and read 'Already up
    to date' at exit 0, so the batch was claimed on a stale default branch."""
    origin = tmp_path / "origin.git"
    _g(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    (tmp_path / "w").mkdir()       # the claim's worktree is the sibling `../bw-batch-7`
    work = _init(tmp_path / "w" / "work")
    (work / "review_tasks.md").write_text(_CLAIM_TASKS)
    sd = work / "sysop" / "scripts"
    sd.mkdir(parents=True)
    for n in ("review_index.py", "_log.py"):
        if (SCRIPTS / n).exists():
            shutil.copy(SCRIPTS / n, sd / n)
    (work / ".gitignore").write_text(".claude/review_index.json\n")
    _g(work, "add", "-A")
    _g(work, "commit", "-qm", "seed")
    _g(work, "remote", "add", "origin", str(origin))
    _g(work, "push", "-q", "origin", "main")
    _g(work, "tag", "main")
    _g(work, "push", "-q", "origin", "refs/tags/main")
    other = tmp_path / "other"
    _g(tmp_path, "clone", "-q", "-b", "main", str(origin), str(other))
    _g(other, "config", "user.email", "t@example.invalid")
    _g(other, "config", "user.name", "t")
    _g(other, "config", "commit.gpgsign", "false")
    upstream = _commit(other, "upstream.txt")
    _g(other, "push", "-q", "origin", "refs/heads/main:refs/heads/main")
    r = _run(work, "bash", str(SCRIPTS / "batch_work.sh"), "7")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert _g(work, "merge-base", "--is-ancestor", upstream, "refs/heads/main") == ""


# ── no script reads HEAD's name short ──

# A flag or quote between the words is allowed, and `@` is HEAD; comment lines are not read,
# so a comment naming the anti-pattern cannot hide a code read (round 1, lens B).
_GAP = r"""(?:["',\s\\]+(?:-[-\w=]+["',\s\\]+)*)"""
_SHORT_HEAD = re.compile(
    r"rev-parse" + _GAP + r"--abbrev-ref(?:=\w+)?" + _GAP + r"(?:HEAD\b|@(?![\w{]))"
    r"|symbolic-ref" + _GAP + r"--short" + _GAP + r"HEAD\b"
    r"|symbolic-ref" + _GAP + r"HEAD" + _GAP + r"--short\b"
    r"|describe" + _GAP + r"--all")


def _code_text(p: Path) -> str:
    return "\n".join(ln for ln in p.read_text(encoding="utf-8", errors="replace").splitlines()
                     if not ln.lstrip().startswith("#"))


def _script_files():
    for d in (SCRIPTS, REPO / "core" / "companion" / "git-hooks"):
        for p in sorted(d.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                yield p


def test_no_script_reads_head_s_name_short():
    got = {}
    for p in _script_files():
        n = len(_SHORT_HEAD.findall(_code_text(p)))
        if n:
            got[p.relative_to(REPO).as_posix()] = n
    assert got == {}, got


@pytest.mark.parametrize("line", [
    'git -C "$X" rev-parse --abbrev-ref HEAD',
    'git symbolic-ref --short HEAD',
    'git symbolic-ref -q --short HEAD',
    'git symbolic-ref --quiet --short HEAD',
    'git symbolic-ref --short -q HEAD',
    '["git", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"]',
    'git("rev-parse", "--abbrev-ref", "HEAD")',
    '_git(["symbolic-ref", "--quiet", "--short", "HEAD"])',
    '["symbolic-ref", "--short", "-q", "HEAD"]',
    'git rev-parse --abbrev-ref=strict HEAD',
    'git rev-parse --abbrev-ref @',
    'git rev-parse --symbolic --abbrev-ref HEAD',
    'git symbolic-ref HEAD --short',
    'git describe --all',
    'git rev-parse \\\n    --abbrev-ref HEAD',
])
def test_the_census_sees_each_spelling(line):
    assert _SHORT_HEAD.search(line), line


@pytest.mark.parametrize("line", [
    'git rev-parse --abbrev-ref "@{u}"',
    'git symbolic-ref --quiet --short refs/remotes/origin/HEAD',
    'git("rev-parse", "--short=12", "HEAD")',
    'git branch --show-current',
    'git symbolic-ref -q HEAD',
])
def test_the_census_passes_the_other_reads(line):
    assert not _SHORT_HEAD.search(line), line


def test_the_census_skips_a_comment_and_reads_the_code_after_it(tmp_path):
    p = tmp_path / "x.sh"
    p.write_text("# not `rev-parse --abbrev-ref HEAD`\nb=$(git branch --show-current)\n")
    assert not _SHORT_HEAD.findall(_code_text(p))
    p.write_text("# a comment\nb=$(git rev-parse --abbrev-ref HEAD)\n")
    assert _SHORT_HEAD.findall(_code_text(p))


# ── the skill text's fetch and push (`Q-703`, Phase 523) ──

_GUARD = REPO / "core" / "skills" / "_shared" / "main-push-guard.md"


def _rule_b_line(fragment: str) -> str:
    """The one fenced command line of Rule B that carries `fragment`, as the skill ships it."""
    lines = [ln.strip() for ln in _GUARD.read_text(encoding="utf-8").splitlines()
             if fragment in ln and "sysop/scripts/git_check.py" in ln]
    assert len(lines) == 1, (fragment, lines)
    return lines[0]


def _rule_b(cwd: Path, fragment: str, sha: str = "") -> subprocess.CompletedProcess:
    line = _rule_b_line(fragment).replace("<default branch>", "main").replace("<SHA>", sha)
    assert "<" not in line, line
    return _run(cwd, "bash", "-c", line)


@pytest.fixture
def pushing(tmp_path: Path) -> tuple[Path, Path, Path]:
    """A clone `work` of a bare `origin` with `main`, and a second clone `other` to advance it."""
    origin = tmp_path / "origin.git"
    _g(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    work = _init(tmp_path / "work")
    sd = work / "sysop" / "scripts"
    sd.mkdir(parents=True)
    shutil.copy(SCRIPTS / "git_check.py", sd / "git_check.py")
    _commit(work, ".gitignore", "sysop/\n")
    _g(work, "remote", "add", "origin", str(origin))
    _g(work, "push", "-q", "origin", "refs/heads/main:refs/heads/main")
    _g(work, "fetch", "-q", "origin")
    other = tmp_path / "other"
    _g(tmp_path, "clone", "-q", "-b", "main", str(origin), str(other))
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _g(other, "config", k, v)
    return origin, work, other


def test_rule_b_fetches_origins_branch_past_its_same_named_tag(pushing):
    """Step 1's fetch: a bare `git fetch origin main` took origin's TAG into FETCH_HEAD at exit 0
    and left `origin/main` behind the branch, so step 2 read 'not advanced' and the push was
    rejected, or a stale base went unmerged."""
    _, work, other = pushing
    _g(other, "tag", "main")
    _g(other, "push", "-q", "origin", "refs/tags/main")
    upstream = _commit(other, "upstream.txt")
    _g(other, "push", "-q", "origin", "refs/heads/main:refs/heads/main")
    bare = _run(work, "git", "fetch", "origin", "main")          # the control: the old text
    assert bare.returncode == 0 and "tag" in bare.stderr, bare.stderr
    assert _g(work, "rev-parse", "refs/remotes/origin/main") != upstream
    r = _rule_b(work, "&& git fetch origin")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert _g(work, "rev-parse", "refs/remotes/origin/main") == upstream


@pytest.mark.parametrize("side", ["local", "remote"])
def test_rule_b_pushes_and_confirms_past_a_same_named_tag(pushing, side):
    """Steps 5 and 6: the push lands on origin's branch and the confirming fetch sees it, with
    the tag in origin (where the old `git push origin "<SHA>:main"` refused, `dst refspec main
    matches more than one`) or in this repository (where the old line pushed, but the plain
    `git push origin main` the `direct` bullet and Step 4d name refused, `src refspec`). Step 6 confirms containment because another
    actor can land between the push and the fetch, so one does here: the fetch must bring
    origin's branch, not its tag (a successful push already moved `origin/main` to the SHA,
    so without the later landing a bare fetch passed this test too)."""
    origin, work, other = pushing
    holder = work if side == "local" else other
    _g(holder, "tag", "main")
    if side == "remote":
        _g(other, "push", "-q", "origin", "refs/tags/main")
    sha = _commit(work, "mine.txt")
    old = (["git", "push", "origin", "main"] if side == "local"            # the controls
           else ["git", "push", "origin", f"{sha}:main"])
    bare = _run(work, *old)
    assert bare.returncode != 0 and "matches more than one" in bare.stderr, bare.stderr
    r = _rule_b(work, 'git push origin "<SHA>:', sha)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert _g(origin, "rev-parse", "refs/heads/main") == sha
    _g(other, "pull", "-q", "--no-rebase", "origin", "refs/heads/main")
    later = _commit(other, "later.txt")
    _g(other, "push", "-q", "origin", "refs/heads/main:refs/heads/main")
    if side == "local":
        _g(other, "tag", "main", sha)
        _g(other, "push", "-q", "origin", "refs/tags/main")
    r = _rule_b(work, "git_check.py ancestor \"<SHA>\"", sha)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert _g(work, "rev-parse", "refs/remotes/origin/main") == later


# ── no script names the default branch bare in a git revision ──

# A git command that takes a revision, in shell (`git … <command>`) or Python (`git(…,
# "<command>", …)`, `["git", …, "<command>", …]`), read one line at a time; printed advice counts,
# since a runner copies it. The default branch bare: `$DEFAULT_BRANCH`/`$CC_DEFAULT_BRANCH` in
# shell, and `default`/`default_branch` as a whole argument or a `{…}` field in Python, not
# behind `/` or `:` (so `refs/heads/${DEFAULT_BRANCH}`, `"refs/heads/" + default` and
# `f"refs/heads/{default}"` pass). `branch` is read for its start-point, so a name-position
# `git branch -D "$DEFAULT_BRANCH"` would read bare too: a loud false red, never a silent pass. Name positions (`checkout`, `switch`, `branch`) are not
# revisions and are not read. The limit, by design: a call split over lines, or an operand held
# in another variable, is not seen; the skill-text census and this module's behaviour tests are
# the rest of the net.
_REV_CMD = (r"(?:rev-list|rev-parse|log|diff|show|cherry|merge-base|merge|fetch|pull|push|cat-file"
            r"|ls-tree|reset|range-diff|format-patch|cherry-pick|revert|restore|for-each-ref|rebase"
            r"|worktree\s+add|branch)")
_SH_GIT = re.compile(r"\bgit\b[^\n]*?\s" + _REV_CMD + r"\b")
_SH_BARE = re.compile(r"""(?<![\w/:])\$\{?(?:CC_)?(?:DEFAULT_BRANCH|default_branch)\}?(?![\w}])""")
_PY_GIT = re.compile(r"""(?:\b_*git\w*\(|["']git["'])[^\n]*?["']""" + _REV_CMD + r"""["']""")
_PY_BARE = re.compile(r"""["']\^["']\s*\+\s*(?:\w+\.)?default(?:_branch)?\b|[,\[]\s*(?:\w+\.)?default(?:_branch)?\s*(?=[,)\]+])|(?<![\w/:])\{(?:\w+\.)?default(?:_branch)?[}!:]""")
_QUALIFIED = re.compile(r"""refs/(?:heads|remotes/origin)/["' +{$]*\{?(?:CC_)?(?:DEFAULT_BRANCH|default)""")


def _default_operands(p: Path):
    """(line number, line, bare?) for each git revision line naming the default branch."""
    py = p.suffix == ".py"
    git, bare = (_PY_GIT, _PY_BARE) if py else (_SH_GIT, _SH_BARE)
    for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if line.lstrip().startswith("#") or not git.search(line):
            continue
        if bare.search(line):
            yield n, line, True
        elif _QUALIFIED.search(line):
            yield n, line, False


def test_no_script_names_the_default_branch_bare_in_a_revision():
    found = [f"{p.relative_to(REPO)}:{n}: {line.strip()}" for p in _script_files()
             for n, line, bare in _default_operands(p) if bare]
    assert not found, "\n".join(found)


def test_the_script_census_finds_its_subject():
    """Vacuity control: the census reads the qualified sites Phase 520 wrote, so a reshaped git
    call it stopped matching shows here as a drop, not as a silent pass."""
    seen = {p.relative_to(REPO).as_posix() for p in _script_files()
            for _, _, bare in _default_operands(p) if not bare}
    for must in ("core/companion/scripts/batch_work.sh", "core/companion/scripts/claim_task.sh",
                 "core/companion/scripts/close_batch.sh", "core/companion/scripts/close_run.py",
                 "core/companion/scripts/feature_branch.py", "core/companion/scripts/close_state.py"):
        assert must in seen, (must, sorted(seen))


@pytest.mark.parametrize("name,line", [
    ("x.sh", 'git -C "$MAIN_ROOT" pull --ff-only origin "${DEFAULT_BRANCH}"'),
    ("x.sh", 'echo "❌ git pull --ff-only origin ${DEFAULT_BRANCH} failed"'),
    ("x.sh", '"  - (update manually or via git diff --name-only ${DEFAULT_BRANCH}...HEAD)" \\'),
    ("x.sh", 'git merge-base --is-ancestor "$tip" $CC_DEFAULT_BRANCH'),
    ("x.py", 'rc, _ = git("merge-base", "--is-ancestor", own, default)'),
    ("x.py", 'subprocess.run(["git", "rev-list", f"{base}..{default}"])'),
    ("x.py", '_git(root, "diff", "--name-only", default_branch, "HEAD")'),
    # The round's additions (lens B): a rebase, the other start-points, a concatenated range, an
    # attribute, and a format spec.
    ("x.sh", 'git -C "$R" rebase "$DEFAULT_BRANCH"'),
    ("x.sh", 'git worktree add -b x p "$DEFAULT_BRANCH"'),
    ("x.sh", 'git branch x "$DEFAULT_BRANCH"'),
    ("x.py", 'git("diff", default + "...HEAD")'),
    ("x.py", '["git", "rev-list", self.default]'),
    ("x.py", 'git("log", f"{default!s}..HEAD")'),
    ("x.py", 'git("rev-list", "HEAD", "^" + default)'),
    ("x.sh", 'git log "$default_branch"..HEAD'),
])
def test_the_script_census_sees_a_bare_default_operand(tmp_path, name, line):
    p = tmp_path / name
    p.write_text(line + "\n", encoding="utf-8")
    assert [b for _, _, b in _default_operands(p)] == [True], line


@pytest.mark.parametrize("name,line", [
    ("x.sh", 'git -C "$MAIN_ROOT" pull --ff-only origin "refs/heads/${DEFAULT_BRANCH}"'),
    ("x.sh", 'git -C "$MAIN_ROOT" checkout "$DEFAULT_BRANCH"'),
    ("x.sh", '# git diff ${DEFAULT_BRANCH}...HEAD'),
    ("x.py", 'git(root, "merge-base", "refs/heads/" + default, head, ok=(0, 1))'),
    ("x.py", 'git("merge-base", "--is-ancestor", own, f"refs/heads/{default}")'),
    ("x.py", 'elif branch == default or git("rev-parse", "--verify", qualified(default))'),
    ("x.py", 'git(root, "rev-list", f"{a}..{b}", "^refs/remotes/origin/" + default)'),
])
def test_the_script_census_passes_a_qualified_or_name_position(tmp_path, name, line):
    p = tmp_path / name
    p.write_text(line + "\n", encoding="utf-8")
    assert not [b for _, _, b in _default_operands(p) if b], line


def test_the_script_census_is_linear_on_long_lines(tmp_path):
    """Each repeated class timed at 100,000 characters (Phase 522's lesson)."""
    import time
    for name, body in (("x.sh", "git log " + "$" * 100_000), ("x.sh", "git diff " + "{" * 100_000),
                       ("x.py", 'git("log", ' + "," * 100_000), ("x.py", "git(" + "'" * 100_000)):
        p = tmp_path / name
        p.write_text(body + "\n", encoding="utf-8")
        start = time.perf_counter()
        list(_default_operands(p))
        assert time.perf_counter() - start < 1.0, name


# ── Step 4a's rebase and Step 4b's batch check under `direct` (Phase 523's round) ──

_CLOSE = REPO / "core" / "skills" / "review-close"


def _shipped(path: Path, fragment: str) -> str:
    """The one backticked or fenced command in `path` that carries `fragment`, as shipped."""
    text = text_of(path)
    hits = [m.group(1) for m in re.finditer(r"`([^`\n]*" + re.escape(fragment) + r"[^`\n]*)`", text)]
    hits += [ln.strip() for ln in text.splitlines() if fragment in ln and "`" not in ln]
    assert len(hits) == 1, (fragment, hits)
    return hits[0]


@pytest.fixture
def unreviewed(tmp_path: Path) -> Path:
    """`direct`: an approved local-only branch `feat`, and a tag `main` on a commit nobody
    reviewed, one ahead of the branch `main` (another actor's push, or a stray tag)."""
    root = _init(tmp_path / "repo")
    _commit(root, "seed")
    _g(root, "switch", "-q", "-c", "feat")
    _commit(root, "feat.txt")
    _g(root, "switch", "-q", "main")
    _g(root, "tag", "main", _commit(root, "unreviewed.txt"))
    _g(root, "reset", "-q", "--hard", "HEAD~1")
    return root


def test_step_4a_rebase_lands_only_the_reviewed_branch_past_a_tag_ahead(unreviewed):
    """The bare `git rebase "<merge target>"` rebased onto the tag, and the fast-forward then put
    the unreviewed commit on `main` at exit 0."""
    skill = _CLOSE / "SKILL.md"
    rebase = _shipped(skill, 'git checkout <branch> && git rebase "')
    ff = 'git checkout "<merge target>" && git merge --ff-only refs/heads/<branch>'   # twice, verbatim
    assert text_of(skill).count(f"`{ff}`") == 2
    sub = {"<branch>": "feat", "<merge target>": "main"}
    for line in (rebase, ff):
        for k, v in sub.items():
            line = line.replace(k, v)
        r = _run(unreviewed, "bash", "-c", line)
        assert r.returncode == 0, (line, r.stderr)
    landed = _g(unreviewed, "log", "--format=%s", "refs/heads/main").split()
    assert landed == ["feat.txt", "seed"], landed


def test_step_4b_batch_check_does_not_read_a_tag_held_batch_as_merged(unreviewed):
    """Step 4b's prose states the gate `close_batch.sh` runs, which Phase 520 qualified; the runner
    never executes the line. Written bare, the stated gate read a batch only the tag held as
    merged into `main`, so the description no longer matched the script."""
    _g(unreviewed, "branch", "batch", "refs/tags/main")
    line = _shipped(_CLOSE / "steps" / "4b-batches.md", "git merge-base --is-ancestor refs/heads/<batch branch>")
    line = line.replace("<batch branch>", "batch").replace("<merge target>", "main")
    bare = _run(unreviewed, "git", "merge-base", "--is-ancestor", "refs/heads/batch", "main")
    assert bare.returncode == 0                                         # the control: the old text
    assert _run(unreviewed, "bash", "-c", line).returncode == 1
