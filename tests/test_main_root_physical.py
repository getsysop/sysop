"""The shell lock-dir resolvers print the main checkout's physical path.

`batch_work.sh` and `close_batch.sh` (`resolve_main_root`) and `claim_task.sh`
(`resolve_primary_root`) find the main checkout from `git rev-parse
--git-common-dir`. From the main checkout git answers with the relative `.git`,
and the resolvers used to turn that into a path with `cd` + bare `pwd`, which
prints the caller's LOGICAL spelling: `<link>/repo` through a symlinked parent,
the caller's case through a miscased path. Git (`--show-toplevel`, a linked
worktree's absolute answer) and the Python resolvers, which resolve what
`getcwd` gives them, print the physical one: one directory, two strings.

For a relative answer the resolvers still `cd` + logical `pwd`, and now print
`--show-toplevel`'s spelling when it names the same directory (`-ef`). Not
`pwd -P` (bash's builtin keeps the caller's case, and it follows a `.git` that is
itself a symlink), and not `--path-format=absolute` (which also follows it):
this root also locates `tasks/index.yml` and the main-checkout guards, and Phase
543's first build, which used `--path-format`, broke `claim_task.sh
--entry-state` and `batch_work.sh --release` from the main checkout in that
layout. Its second used `--show-toplevel` alone, which names the work tree:
with `core.worktree` or `GIT_WORK_TREE` set elsewhere, that moved the root off
the repository (round 2).

`run_checks.sh` asks from `$REPO_ROOT` instead, and `self_check.sh` is
unchanged: both resolve the main checkout's toolchain, where a symlinked `.git`
must not move the answer, and `self_check.sh`'s `$REPO_ROOT/.git/..` operand is
already physical (bash drops `.git/..` textually before following a link).

Every shell is entered INSIDE `bash -c` (`cd "<link path>" && ...`), because
`subprocess.run(cwd=<link path>)` sets no `PWD`: bash then takes its directory
from `getcwd`, which is already physical, and the base tree would pass.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "core" / "companion" / "scripts"

# (script, function) for each shell lock-dir resolver.
RESOLVERS = [
    ("batch_work.sh", "resolve_main_root"),
    ("close_batch.sh", "resolve_main_root"),
    ("claim_task.sh", "resolve_primary_root"),
]

GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
}


def _env(extra=None):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GIT_") and k not in ("CDPATH", "PWD", "OLDPWD")}
    env.update(GIT_ENV)
    if extra:
        env.update(extra)
    return env


def _git(cwd, *args):
    subprocess.run(["git", "-c", "init.defaultBranch=main", *args], cwd=str(cwd),
                   check=True, capture_output=True, env=_env())


def _function(script: str, name: str) -> str:
    text = (SCRIPTS / script).read_text(encoding="utf-8")
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def _bash(where: str, body: str, extra_env=None) -> str:
    """Run `body` in a bash that `cd`s to `where` itself, so `PWD` is logical."""
    r = subprocess.run(["bash", "-c", f'cd "$1" && {body}', "probe", where],
                       capture_output=True, text=True, env=_env(extra_env))
    assert r.returncode == 0, f"exit {r.returncode}\n{r.stdout}\n{r.stderr}"
    return r.stdout.strip()


def _resolve(script: str, name: str, where: str, extra_env=None) -> str:
    return _bash(where, _function(script, name) + f"\n{name}", extra_env)


def _python_locks_parent(where: str) -> str:
    code = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
            "import validate_tasks as v; "
            "print(v._resolve_canonical_locks_dir(Path.cwd()).parent.parent.parent)")
    r = subprocess.run([sys.executable, "-c", code, str(SCRIPTS)], cwd=where,
                       capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def linked_repo(tmp_path):
    """`<real>/repo`, a plain checkout, reached as `<tmp>/link/repo`."""
    real = tmp_path.resolve() / "real"
    real.mkdir()
    repo = real / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "seed")
    link = tmp_path.resolve() / "link"
    link.symlink_to(real, target_is_directory=True)
    return repo, link / "repo"


@pytest.mark.parametrize("script,name", RESOLVERS)
def test_a_symlinked_parent_resolves_to_the_physical_root(linked_repo, script, name):
    repo, via_link = linked_repo
    got = _resolve(script, name, str(via_link))
    assert got == str(repo), f"{script} {name} printed {got!r}, not {str(repo)!r}"
    top = _bash(str(via_link), "git rev-parse --show-toplevel")
    assert got == top, "the resolver and --show-toplevel disagree on one checkout"


@pytest.mark.parametrize("script,name", RESOLVERS)
def test_the_shell_and_python_resolvers_print_one_string(linked_repo, script, name):
    _, via_link = linked_repo
    assert _resolve(script, name, str(via_link)) == _python_locks_parent(str(via_link))


def _case_insensitive(path: Path) -> bool:
    flipped = path.parent / path.name.swapcase()
    return flipped != path and flipped.exists()


@pytest.mark.parametrize("script,name", RESOLVERS)
def test_a_miscased_path_resolves_to_the_on_disk_case(tmp_path, script, name):
    """Case-insensitive volumes only (macOS's default). bash's builtin `pwd -P`
    keeps the caller's case, which is why the resolvers ask git instead."""
    repo = tmp_path.resolve() / "CaseRepo"
    repo.mkdir()
    if not _case_insensitive(repo):
        pytest.skip("case-sensitive filesystem: a miscased path does not exist")
    _git(repo, "init", "-q")
    miscased = repo.parent / repo.name.swapcase()
    assert _resolve(script, name, str(miscased)) == str(repo)


@pytest.fixture
def symlinked_git_dir(tmp_path):
    """`<tmp>/repo/.git` is a symlink to `<tmp>/store/x.git`, with a linked
    worktree at `<tmp>/wt`."""
    base = tmp_path.resolve()
    store = base / "store"
    store.mkdir()
    holder = store / "x"
    holder.mkdir()
    _git(holder, "init", "-q")
    (holder / ".git").rename(store / "x.git")
    holder.rmdir()
    repo = base / "repo"
    repo.mkdir()
    (repo / ".git").symlink_to(store / "x.git", target_is_directory=True)
    _git(repo, "commit", "-q", "--allow-empty", "-m", "seed")
    _git(repo, "worktree", "add", "-q", str(base / "wt"), "-b", "w")
    return base


@pytest.mark.parametrize("script,name", RESOLVERS)
def test_a_symlinked_git_dir_keeps_the_main_checkout(symlinked_git_dir, script, name):
    """From the main checkout the root is the checkout, as it was before the
    change, not the link's target. A linked worktree's answer is git's absolute
    common dir's parent, `store`, unchanged too: that split is `Q-312`'s."""
    base = symlinked_git_dir
    assert _resolve(script, name, str(base / "repo")) == str(base / "repo")
    assert _resolve(script, name, str(base / "wt")) == str(base / "store")


def test_main_checkout_operations_run_under_a_symlinked_git_dir(tmp_path):
    """End to end, the operations the first build broke: from the main checkout,
    `claim_task.sh --entry-state` reads `tasks/index.yml` and `batch_work.sh
    --release` passes its main-checkout guard."""
    base = tmp_path.resolve()
    store = base / "store"
    store.mkdir()
    holder = store / "x"
    holder.mkdir()
    _git(holder, "init", "-q")
    (holder / ".git").rename(store / "x.git")
    holder.rmdir()
    repo = base / "repo"
    repo.mkdir()
    (repo / ".git").symlink_to(store / "x.git", target_is_directory=True)
    (repo / "tasks").mkdir()
    (repo / "tasks" / "index.yml").write_text(
        "tasks:\n  - id: TASK-0001\n    status: open\n", encoding="utf-8")
    (repo / "sysop" / "scripts").mkdir(parents=True)
    for helper in ("review_index.py", "_log.py"):
        (repo / "sysop" / "scripts" / helper).write_bytes((SCRIPTS / helper).read_bytes())
    (repo / "review_tasks.md").write_text(
        "# Review Tasks\n\n### Batch 1 — First batch `In Progress`\n\n"
        "> **Branch:** `feat/one`\n\n- [ ] a\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "seed")
    path = f"{Path(sys.executable).parent}:{os.environ['PATH']}"
    out = _bash(str(repo), f'bash "{SCRIPTS}/claim_task.sh" --entry-state TASK-0001',
                {"PATH": path})
    assert out == "claimable", out
    r = subprocess.run(["bash", "-c", f'cd "$1" && bash "{SCRIPTS}/batch_work.sh" --release 1',
                        "probe", str(repo)], capture_output=True, text=True,
                       env=_env({"PATH": path}))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "must run from the main checkout" not in r.stderr, r.stderr


@pytest.mark.parametrize("how", ["core.worktree", "GIT_WORK_TREE"])
@pytest.mark.parametrize("script,name", RESOLVERS)
def test_a_work_tree_elsewhere_keeps_the_repository_root(tmp_path, script, name, how):
    """`--show-toplevel` names the work tree, which `core.worktree` or
    `GIT_WORK_TREE` can put outside the repository while `--git-common-dir`
    still answers `.git`. The root stays the repository's, as at base, and
    agrees with the Python resolver; only a same-directory answer is taken."""
    repo, elsewhere = tmp_path.resolve() / "repo", tmp_path.resolve() / "elsewhere"
    repo.mkdir(); elsewhere.mkdir()
    _git(repo, "init", "-q")
    extra = None
    if how == "core.worktree":
        _git(repo, "config", "core.worktree", str(elsewhere))
    else:
        extra = {"GIT_WORK_TREE": str(elsewhere)}
    top = _bash(str(repo), "git rev-parse --show-toplevel", extra)
    assert Path(top).resolve() == elsewhere.resolve(), top
    out = _resolve(script, name, str(repo), extra)
    assert Path(out).resolve() == repo.resolve(), out
    if how == "core.worktree":
        assert out == _python_locks_parent(str(repo))


@pytest.mark.parametrize("script,name", RESOLVERS)
def test_an_exported_cdpath_does_not_move_the_root(tmp_path, script, name):
    """The relative answer is still resolved with `cd`, and `cd .git` consults
    `CDPATH` (Phase 264): a decoy holding its own `.git` would win, and `cd`
    would echo the directory it reached into the value."""
    repo, decoy = tmp_path.resolve() / "repo", tmp_path.resolve() / "decoy"
    repo.mkdir(); (decoy / ".git").mkdir(parents=True)
    _git(repo, "init", "-q")
    out = _resolve(script, name, str(repo), {"CDPATH": str(decoy)})
    assert out == str(repo.resolve()), out


def _block(script: str, first: str, last: str) -> str:
    text = (SCRIPTS / script).read_text(encoding="utf-8")
    start = text.index(first)
    return text[start:text.index(last, start) + len(last)]


def _run_checks_main_root(where: str, extra_env=None) -> tuple:
    block = _block("run_checks.sh", 'GIT_COMMON_DIR="$(git', "\nfi\n")
    body = ('set -euo pipefail; REPO_ROOT="$(git rev-parse --show-toplevel)"\n'
            + block + '\nprintf "%s\\n%s\\n" "$REPO_ROOT" "$MAIN_REPO_ROOT"')
    return tuple(_bash(where, body, extra_env).splitlines())


def test_run_checks_from_a_subdirectory_through_a_symlink(linked_repo):
    """From a subdirectory git answers `../.git`; the main checkout must still
    compare equal to `$REPO_ROOT`, or run_checks.sh treats it as a worktree."""
    repo, via_link = linked_repo
    (repo / "sub").mkdir()
    top, main = _run_checks_main_root(str(via_link / "sub"))
    assert top == main == str(repo), (top, main)


def test_run_checks_from_a_linked_worktree_through_a_symlink(linked_repo, tmp_path):
    """A linked worktree answers with an absolute common dir, and run_checks.sh
    takes the main checkout from its parent. Both `cd` operands are absolute, so
    an exported `CDPATH` is never consulted there; the decoy pins that."""
    repo, via_link = linked_repo
    _git(repo, "worktree", "add", "-q", "--detach", str(repo.parent / "wt"))
    decoy = tmp_path.resolve() / "decoy"
    (decoy / "wt").mkdir(parents=True)
    top, main = _run_checks_main_root(str(via_link.parent / "wt"), {"CDPATH": str(decoy)})
    assert (top, main) == (str(repo.parent / "wt"), str(repo)), (top, main)


def test_venv_lookups_keep_the_checkout_under_a_symlinked_git_dir(symlinked_git_dir):
    """run_checks.sh and self_check.sh look up the main checkout's `.venv`. A
    physical resolution would follow `.git` to `store/` and miss it."""
    base = symlinked_git_dir
    repo = str(base / "repo")
    (base / "repo" / "sub").mkdir()
    for where in (repo, str(base / "repo" / "sub")):
        top, main = _run_checks_main_root(where)
        assert top == main == repo, ("run_checks.sh", where, top, main)
    block = _block("self_check.sh", 'MAIN_ROOT="$REPO_ROOT"\n', "\nfi\n")
    body = ('REPO_ROOT="$(git rev-parse --show-toplevel)"\n' + block
            + '\nprintf "%s\\n" "$MAIN_ROOT"')
    assert _bash(repo, body) == repo, "self_check.sh"


def test_every_claim_task_main_root_goes_through_the_resolver():
    """`claim_task.sh` resolved the main root inline four times; three copies now
    call `resolve_primary_root`. No behavioural test can tell an inline copy
    from the call (the old inline answer names the same directory, only spelled
    as the caller typed it, and those blocks print no root), so pin the shape:
    every assignment is the call, and no inline `cd` + `pwd` of the common dir
    remains in any of the three lock-dir scripts."""
    text = (SCRIPTS / "claim_task.sh").read_text(encoding="utf-8")
    assigns = [ln.strip() for ln in text.splitlines()
               if "MAIN_REPO_ROOT=" in ln and not ln.lstrip().startswith("#")]
    assert assigns, "claim_task.sh assigns MAIN_REPO_ROOT nowhere"
    assert all('MAIN_REPO_ROOT="$(resolve_primary_root)"' in a for a in assigns), assigns
    assert len(assigns) == 5, assigns
    for script in ("claim_task.sh", "batch_work.sh", "close_batch.sh"):
        body = (SCRIPTS / script).read_text(encoding="utf-8")
        assert 'cd "$GIT_COMMON_DIR"' not in body, script
        assert body.count('cd "$common_dir" && pwd') == 1, script
