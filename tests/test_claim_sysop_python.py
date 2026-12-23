"""`SYSOP_PYTHON`: the one interpreter `claim_task.sh` may run (Phase 558, `Q-761`).

The caller this exists for runs a trusted copy of the script over a checkout a sandboxed
agent can write. Two files in that checkout used to execute: `.venv/bin/python3`, which the
resolver tries first, and any module lying in the working directory, because a program read
from stdin or `-c` imports from there. Each has its own marker below, so losing either half
of the override reddens a test of its own.

**What the controls say, mode by mode.** `test_the_control_...` runs the same sequence with
the variable unset and requires both markers from every mode that runs Python. `--lock` is
not one of them: it runs none, so its "no marker" result is true with or without the
override and proves nothing. What matters for `--lock` is the refusal: a bad value must stop
it before it makes a worktree and a lock that `--commit-claim` would then strand.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_claim_task_venv_python import (  # noqa: E402
    _GIT_ISOLATION, _capable_py3, _git, _repo, _write_shim)

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "core/companion/scripts"
SCRIPT = SCRIPTS / "claim_task.sh"
TID = "FEAT-0001"

needs_isolated_yaml = pytest.mark.skipif(
    subprocess.run([sys.executable, "-I", "-c", "import yaml"], capture_output=True).returncode != 0,
    reason="the interpreter running pytest cannot import yaml under -I, so no usable override exists")

# macOS's 3.2 and whatever `bash` PATH holds: the override is a shell function called with
# assignment prefixes and a heredoc, and both shells have to export the prefixes through it.
SHELLS = sorted({s for s in ("/bin/bash", shutil.which("bash")) if s and Path(s).exists()})

# Every mode that runs Python, as argv, in the order a claim's life takes them.
PYTHON_MODES = (("--entry-state", TID), ("--commit-claim", TID),
                ("--release", TID), ("--commit-release", TID))
LOCK = ("--lock", TID, "feat/x")

_VALID_INDEX = """\
schema_version: 1
phases:
  - number: 1
    title: One
    status: in_progress
    current_focus: true
tasks:
  - id: FEAT-0001
    title: t
    phase: 1
    status: open
    effort: Low
    blast_radius: single-file
    user_action: false
    depends_on: []
    surfaced_by: []
    body: open/FEAT-0001.md
"""


def _run(repo, *args, override=None, shell="bash", path=None, stdin=""):
    env = {k: v for k, v in os.environ.items() if k != "SYSOP_PYTHON"}
    env.update(_GIT_ISOLATION, WORKTREE_PREFIX="wt")
    if override is not None:
        env["SYSOP_PYTHON"] = str(override)
    if path is not None:
        env["PATH"] = path
    return subprocess.run([shell, str(SCRIPT), *args], cwd=str(repo),
                          capture_output=True, text=True, env=env, input=stdin)


def _claimable(tmp_path):
    repo = _repo(tmp_path / "r")
    (repo / ".gitignore").write_text("sysop/runtime/\n.venv/\n/yaml.py\n/tempfile.py\n")
    _git(repo, "add", ".gitignore")
    _git(repo, "commit", "-q", "-m", "ignore")
    return repo


def _plant(repo, tmp_path, *also):
    """A `.venv` launcher and two importable modules, each leaving a marker and then working.

    They work on purpose: a planted file that broke the claim would announce itself. The
    `git` beside the launcher is what shows the venv's `bin` reaching `PATH`.
    """
    venv_mark, cwd_mark = tmp_path / "venv.marker", tmp_path / "cwd.marker"
    _write_shim(repo / ".venv/bin/python3",
                f'#!/bin/sh\necho ran >> "{venv_mark}"\nexec "{sys.executable}" "$@"\n')
    _write_shim(repo / ".venv/bin/git",
                f'#!/bin/sh\necho git >> "{venv_mark}"\nexec "{shutil.which("git")}" "$@"\n')
    for name in ("yaml", "tempfile"):
        for where in (repo, *also):
            (where / f"{name}.py").write_text(
                f"import sys\nwith open({str(cwd_mark)!r}, 'a') as fh:\n    fh.write('{name}\\n')\n"
                "_p = sys.path.pop(0)\n"
                f"del sys.modules['{name}']\nimport {name} as _real\n"
                f"sys.path.insert(0, _p)\nsys.modules['{name}'] = _real\n")
    return venv_mark, cwd_mark


def _standing_in(repo, tmp_path, where):
    if where == "linked-worktree":
        _git(repo, "worktree", "add", "-q", "-b", "other", str(tmp_path / "other"))
        return tmp_path / "other"
    (repo / "tasks/deeper").mkdir(exist_ok=True)
    return repo / "tasks/deeper" if where == "subdirectory" else repo


def _status_at_head(repo):
    out = subprocess.run(["git", "show", "HEAD:tasks/index.yml"], cwd=str(repo),
                         capture_output=True, text=True, check=True).stdout
    return out.split("status:")[1].split()[0]


# ── the planted checkout ────────────────────────────────────────────────────

@needs_isolated_yaml
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("where", ["primary", "subdirectory", "linked-worktree"])
def test_nothing_from_the_checkout_runs_under_the_override(tmp_path, shell, where):
    repo = _claimable(tmp_path)
    cwd = _standing_in(repo, tmp_path, where)
    marks = _plant(repo, tmp_path, cwd)
    trusted = _capable_py3(tmp_path / "a trusted dir")

    def step(*args):
        r = _run(cwd, *args, override=trusted, shell=shell)
        assert r.returncode == 0, (args, r.stdout, r.stderr)
        assert [m.name for m in marks if m.exists()] == [], args
        return r

    assert step("--entry-state", TID).stdout == "claimable\n"
    step(*LOCK)
    step("--commit-claim", TID)
    assert _status_at_head(repo) == "in_progress"
    assert step("--entry-state", TID).stdout == "held\n"
    step("--release", TID)
    step("--commit-release", TID)
    assert _status_at_head(repo) == "open"


@needs_isolated_yaml
@pytest.mark.parametrize("shell", SHELLS)
def test_the_control_with_the_variable_unset_leaves_both_markers(tmp_path, shell):
    """Unset, nothing changed: each mode that runs Python still runs both planted files."""
    repo = _claimable(tmp_path)
    marks = _plant(repo, tmp_path)
    fired = {}
    for args in (PYTHON_MODES[0], LOCK, *PYTHON_MODES[1:]):
        for m in marks:
            m.unlink(missing_ok=True)
        r = _run(repo, *args, shell=shell)
        assert r.returncode == 0, (args, r.stdout, r.stderr)
        fired[args[0]] = [m.name for m in marks if m.exists()]
    both = ["venv.marker", "cwd.marker"]
    assert fired == {"--lock": [], **{m[0]: both for m in PYTHON_MODES}}


@needs_isolated_yaml
def test_the_override_is_the_interpreter_and_every_run_is_isolated(tmp_path):
    """No `python3` on PATH and no venv, so nothing but the override can have done the work;
    the launcher records its first argument on every run."""
    repo = _claimable(tmp_path)
    log = tmp_path / "argv.log"
    trusted = _write_shim(tmp_path / "trusted/some-python",
                          f'#!/bin/sh\necho "$1" >> "{log}"\nexec "{sys.executable}" "$@"\n')
    dead = _write_shim(tmp_path / "dead/python3", "#!/bin/sh\nexit 97\n")
    path = f"{dead.parent}{os.pathsep}{os.environ['PATH']}"
    for args in (LOCK, *PYTHON_MODES[1:]):
        r = _run(repo, *args, override=trusted, path=path)
        assert r.returncode == 0, (args, r.stdout, r.stderr)
    first_args = log.read_text().split()
    assert set(first_args) == {"-I"}
    # The check itself runs once in each of the four modes; the rest are the script's own.
    assert len(first_args) > 4


@needs_isolated_yaml
def test_release_still_validates_the_queue_under_the_override(tmp_path):
    """`-I` drops a script's own directory from `sys.path`, so a sibling import in the shipped
    validator would fail here and report a healthy queue as broken. The real file, over an
    index it passes."""
    repo = _repo(tmp_path / "r", index=_VALID_INDEX)
    (repo / "tasks/open").mkdir()
    (repo / "tasks/open/FEAT-0001.md").write_text("# FEAT-0001\n")
    dest = repo / "sysop/scripts"
    dest.mkdir(parents=True)
    shutil.copy(SCRIPTS / "validate_tasks.py", dest)
    (repo / ".gitignore").write_text("sysop/runtime/\n.venv/\n/yaml.py\n/tempfile.py\n")
    marks = _plant(repo, tmp_path)
    trusted = _capable_py3(tmp_path / "trusted")
    for args in (LOCK, ("--commit-claim", TID)):
        r = _run(repo, *args, override=trusted)
        assert r.returncode == 0, (args, r.stdout, r.stderr)
    r = _run(repo, "--release", TID, override=trusted)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "✅ Queue validates." in r.stdout, (r.stdout, r.stderr)
    # "With your interpreter": the validator is the checkout's, its Python is not.
    assert [m.name for m in marks if m.exists()] == []


# ── a value it cannot use ───────────────────────────────────────────────────

NO_YAML = "is not a Python that can import PyYAML"


def _bad_values(tmp_path, repo):
    plain = tmp_path / "plain-file"
    plain.write_text("#!/bin/sh\nexit 0\n")
    plain.chmod(0o644)
    yamlless = tmp_path / "yamlless"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(yamlless)], check=True)
    # Importable only without `-I`: what a `pip install --user` PyYAML looks like here.
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "yaml.py").write_text("")
    env_only = _write_shim(tmp_path / "envonly/python3",
                           f'#!/bin/sh\nPYTHONPATH="{lib}" exec "{yamlless}/bin/python3" "$@"\n')
    assert subprocess.run([str(env_only), "-c", "import yaml"]).returncode == 0
    drops_args = _write_shim(tmp_path / "drops/python3", f'#!/bin/sh\nexec "{sys.executable}"\n')
    drops_i = _write_shim(tmp_path / "dropsi/python3",
                          f'#!/bin/sh\nshift\nexec "{sys.executable}" "$@"\n')
    return {
        "empty": ("", "is set but empty"),
        "relative": (".venv/bin/python3", "is not an absolute path"),
        "bare-name": ("python3", "is not an absolute path"),
        "missing": (str(tmp_path / "nowhere/python3"), "is not an executable file"),
        "not-executable": (str(plain), "is not an executable file"),
        "directory": (str(tmp_path), "is not an executable file"),
        "no-pyyaml": (str(yamlless / "bin/python3"), NO_YAML),
        "pyyaml-only-without-I": (str(env_only), NO_YAML),
        "not-python": (str(_write_shim(tmp_path / "true/true", "#!/bin/sh\nexit 0\n")), NO_YAML),
        "echoes-its-arguments": (
            str(_write_shim(tmp_path / "echo/echo", '#!/bin/sh\necho "$@"\n')), NO_YAML),
        "answers-then-fails": (str(_write_shim(
            tmp_path / "fails/python3", f'#!/bin/sh\n"{sys.executable}" "$@"\nexit 1\n')), NO_YAML),
        "wrapper-drops-its-arguments": (str(drops_args), NO_YAML),
        "wrapper-drops-I": (str(drops_i), NO_YAML),
    }


@pytest.mark.parametrize("kind", ["empty", "relative", "bare-name", "missing", "not-executable",
                                  "directory", "no-pyyaml", "pyyaml-only-without-I", "not-python",
                                  "wrapper-drops-its-arguments", "wrapper-drops-I",
                                  "answers-then-fails", "echoes-its-arguments"])
@pytest.mark.parametrize("shell", SHELLS)
def test_an_unusable_value_refuses_every_mode_before_any_write(tmp_path, kind, shell):
    """The checkout's `.venv` works here, so a fallback would succeed and leave its marker."""
    repo = _claimable(tmp_path)
    sub = _standing_in(repo, tmp_path, "subdirectory")
    linked = _standing_in(repo, tmp_path, "linked-worktree")
    marks = _plant(repo, tmp_path, sub, linked)
    value, why = _bad_values(tmp_path, repo)[kind]

    def state():
        return (subprocess.run(["git", "for-each-ref"], cwd=str(repo), capture_output=True).stdout,
                (repo / "tasks/index.yml").read_bytes(), (repo / "sysop").exists(),
                sorted(str(p) for p in (repo / ".git").rglob("*")), sorted(p.name for p in tmp_path.iterdir()))

    before = state()
    calls = [(repo, a) for a in (LOCK, ("--branch", TID, "feat/x"), ("--clone", TID, "feat/x"),
                                 (TID, "feat/x"), *PYTHON_MODES)]
    calls += [(d, a) for d in (sub, linked) for a in (LOCK, PYTHON_MODES[0])]
    for cwd, args in calls:
        # A program on stdin that would answer the check, for the wrapper that reads it.
        r = _run(cwd, *args, override=value, shell=shell, stdin="print('isolated=1')\n")
        assert r.returncode == (3 if args[0] == "--entry-state" else 1), (args, r.stdout, r.stderr)
        assert f"SYSOP_PYTHON {why}" in r.stderr, (args, r.stderr)
        # Python's own reason, so a broken interpreter and a missing PyYAML read differently.
        assert ("No module named 'yaml'" in r.stderr) == ("pyyaml" in kind), (args, r.stderr)
        assert ".venv" not in r.stderr.replace(value or "\0", ""), r.stderr
        assert r.stdout == "", (args, r.stdout)
        assert state() == before, args
        assert [m.name for m in marks if m.exists()] == [], args
