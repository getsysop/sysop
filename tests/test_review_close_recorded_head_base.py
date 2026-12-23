"""Phase 539 (`Q-729`'s Step 2b leg, #918) — a branch a recorded PR head holds part of is reviewed
from where that head and the branch meet, and Step 4a refuses a merge that would bring in more.

#918: an integration branch carried local-only `main` commits, its PR squashed, and the batch
branches cut from those commits were then reviewed from the fork point, so the squashed changes
read as each branch's own work. Step 4a already merged only what is past a usable head (Phase
536). `gate_verdict.branch_base` now picks that head by `pr_head_check.py`'s rule
(`gate_verdict.recorded_head`) and starts at the meeting point. `pr_head_check.py` takes Step 2's
`<base>` and prints `UNREVIEWED:` when its own choice would merge commits from before it
(Wade's 2026-12-14 ruling: 4a-SKIP the branch).
"""
from __future__ import annotations

import os
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "core" / "companion" / "scripts"
CLOSE_DIR = REPO / "core" / "skills" / "review-close"
sys.path.insert(0, str(SCRIPTS))
import gate_verdict  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from skill_runner_text import text_of  # noqa: E402

GIT_ENV = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}
HEAD1 = "refs/sysop/merged-pr-heads/1"


def git(cwd, *args) -> str:
    p = subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t",
                        "-c", "commit.gpgsign=false", *args],
                       capture_output=True, text=True, env=GIT_ENV)
    assert p.returncode == 0, (args, p.stderr)
    return p.stdout.strip()


def commit(cwd, name, text="x\n", msg=None):
    (cwd / name).parent.mkdir(parents=True, exist_ok=True)
    (cwd / name).write_text(text, encoding="utf-8")
    git(cwd, "add", "-A")
    git(cwd, "commit", "-q", "-m", msg or name)


def script(cwd, name, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / name), *args], cwd=cwd,
                          capture_output=True, text=True, env=GIT_ENV)


def base_of(cwd, branch="feat") -> str:
    p = script(cwd, "feature_branch.py", "base", branch, "main")
    assert p.returncode == 0, p.stderr
    m = re.fullmatch(r"BASE: ([0-9a-f]{40,64})\n", p.stdout)
    assert m, p.stdout
    return m.group(1)


def fork_point(cwd, branch="feat") -> str:
    """The base before this phase: `branch_base`'s fork-point arm, recomputed by hand."""
    return git(cwd, "merge-base", f"refs/heads/{branch}", "refs/heads/main",
               "refs/remotes/origin/main")


def changed(cwd, base, branch="feat") -> list[str]:
    return sorted(git(cwd, "diff", "--name-only", base, f"refs/heads/{branch}").splitlines())


def check(cwd, target, base, branch="feat", default="main"):
    return script(cwd, "pr_head_check.py", branch, target, default, base)


@pytest.fixture
def squashed(tmp_path):
    """#918's shape. `L1` and `L2` are local-only `main` commits; `feat` is cut from `L2`; the
    integration branch (`main` at `L2`) is recorded as PR #1's head and squashed on `origin`,
    which then rewrites a line `L1` added; local `main` is reset to `origin/main`."""
    up = tmp_path / "up.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(up)], check=True, env=GIT_ENV)
    w = tmp_path / "w"
    subprocess.run(["git", "clone", "-q", str(up), str(w)], check=True, env=GIT_ENV,
                   capture_output=True)
    git(w, "checkout", "-q", "-B", "main")
    commit(w, "docs/shared.md", "a\n", "A")
    commit(w, "src/app.py", "x\n", "A2")
    git(w, "push", "-q", "origin", "main")
    commit(w, "docs/shared.md", "a\nL1 line\n", "L1")
    commit(w, "docs/conv.md", "rule\n", "L2")
    git(w, "checkout", "-q", "-b", "feat")
    commit(w, "src/app.py", "x\nfeature\n", "F1")
    commit(w, "docs/feat.md", "feat\n", "F2")
    git(w, "update-ref", HEAD1, "refs/heads/main")
    # The squash, made on a second clone and pushed, then `main` moves past it.
    o = tmp_path / "o"
    subprocess.run(["git", "clone", "-q", str(up), str(o)], check=True, env=GIT_ENV,
                   capture_output=True)
    git(o, "fetch", "-q", str(w), "refs/heads/main:refs/remotes/w/main")
    git(o, "merge", "-q", "--squash", "refs/remotes/w/main")
    git(o, "commit", "-q", "-m", "squash #1")
    commit(o, "docs/shared.md", "a\nL1 line, rewritten on main\n", "M")
    git(o, "push", "-q", "origin", "HEAD:main")
    git(w, "fetch", "-q", "origin")
    git(w, "checkout", "-q", "--detach")
    git(w, "branch", "-f", "main", "refs/remotes/origin/main")
    git(w, "checkout", "-q", "main")
    return w


@pytest.fixture
def integration(squashed):
    """Step 4-pre's integration branch: local `main` with `origin/main` merged."""
    git(squashed, "checkout", "-q", "-b", "merge/review-close-2", "main")
    git(squashed, "merge", "-q", "--no-edit", "refs/remotes/origin/main")
    git(squashed, "checkout", "-q", "main")
    return squashed


def test_premise_the_fork_point_hands_over_the_squashed_work(squashed):
    """Not coverage: the old base, shown wrong on the fixture."""
    assert changed(squashed, fork_point(squashed)) == [
        "docs/conv.md", "docs/feat.md", "docs/shared.md", "src/app.py"]


def test_the_base_starts_where_the_head_and_the_branch_meet(squashed):
    base = base_of(squashed)
    assert base == git(squashed, "rev-parse", HEAD1)
    assert changed(squashed, base) == ["docs/feat.md", "src/app.py"]


def test_ends_and_the_printed_base_are_one_computation(squashed, monkeypatch):
    """`ends` is what the verdict key, both map cuts and the Codex patch call; the printed base
    is the runner's. Their callers are covered by their own modules."""
    monkeypatch.chdir(squashed)
    tip, base = gate_verdict.ends("feat", "main")
    assert (tip, base) == (git(squashed, "rev-parse", "refs/heads/feat"), base_of(squashed))


def test_without_the_record_the_base_is_the_fork_point(squashed):
    git(squashed, "update-ref", "-d", HEAD1)
    assert base_of(squashed) == fork_point(squashed)


def test_a_landed_branch_keeps_the_fork_point(squashed):
    """Nothing past the head: the meeting point would be the tip, and an empty diff. Step 2a's
    landed arm and Step 3c read this branch's diff from the fork point, as before."""
    git(squashed, "branch", "-f", "landed", HEAD1 + "~1")
    assert base_of(squashed, "landed") == fork_point(squashed, "landed")


def test_an_unusable_head_keeps_the_fork_point(squashed):
    """A branch that merged `origin/main` after the squash: `--onto <head>` would replay the squash
    commit the head lacks, so Step 4a does not use the head, and Step 2 must not either."""
    git(squashed, "checkout", "-q", "feat")
    git(squashed, "merge", "-q", "--no-edit", "-X", "ours", "refs/remotes/origin/main")
    git(squashed, "checkout", "-q", "main")
    assert base_of(squashed) == fork_point(squashed)


def test_of_two_heads_the_one_holding_more_of_the_branch_wins(squashed):
    """A second record holding only `L1` loses to PR #1's, which holds `L1` and `L2`, whichever
    is listed first."""
    git(squashed, "update-ref", "refs/sysop/merged-pr-heads/0", HEAD1 + "~1")
    assert base_of(squashed) == git(squashed, "rev-parse", HEAD1)


def test_two_meeting_points_keep_the_fork_point(tmp_path):
    """A criss-cross: the head merged `P` and `Q` one way, the branch the other way. Two meeting
    points; neither diff alone is the replayed range, so the wider one is reviewed."""
    w = tmp_path / "w"
    subprocess.run(["git", "init", "-q", "-b", "main", str(w)], check=True, env=GIT_ENV)
    commit(w, "a.txt", "a\n", "A")
    git(w, "checkout", "-q", "-b", "p")
    commit(w, "p.txt", "p\n", "P")
    git(w, "checkout", "-q", "-b", "q", "main")
    commit(w, "q.txt", "q\n", "Q")
    git(w, "checkout", "-q", "-b", "head", "p")
    git(w, "merge", "-q", "--no-edit", "q")
    git(w, "update-ref", HEAD1, "refs/heads/head")
    git(w, "checkout", "-q", "-b", "feat", "q")
    git(w, "merge", "-q", "--no-edit", "p")
    commit(w, "f.txt", "f\n", "F")
    git(w, "checkout", "-q", "main")
    assert len(git(w, "merge-base", "--all", HEAD1, "refs/heads/feat").split()) == 2
    p = script(w, "feature_branch.py", "base", "feat", "main")
    assert p.stdout == f"BASE: {git(w, 'rev-parse', 'refs/heads/main')}\n", p


@pytest.fixture
def stale_local(tmp_path):
    """Local `main` is behind `origin/main`. `U` is upstream work after PR #1's squash; `feat`
    was cut from the local-only `L1` that PR #1's head holds and later merged `origin/main`."""
    up = tmp_path / "up.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(up)], check=True, env=GIT_ENV)
    w = tmp_path / "w"
    subprocess.run(["git", "clone", "-q", str(up), str(w)], check=True, env=GIT_ENV,
                   capture_output=True)
    git(w, "checkout", "-q", "-B", "main")
    commit(w, "a.txt", "a\n", "A")
    git(w, "push", "-q", "origin", "main")
    git(w, "checkout", "-q", "-b", "feat")
    commit(w, "docs/l1.md", "l1\n", "L1")
    git(w, "update-ref", HEAD1, "refs/heads/feat")
    commit(w, "src/f.py", "f\n", "F")
    o = tmp_path / "o"
    subprocess.run(["git", "clone", "-q", str(up), str(o)], check=True, env=GIT_ENV,
                   capture_output=True)
    git(o, "fetch", "-q", str(w), f"{HEAD1}:refs/remotes/w/head")
    git(o, "merge", "-q", "--squash", "refs/remotes/w/head")
    git(o, "commit", "-q", "-m", "squash #1")
    commit(o, "scripts/upstream.sh", "u\n", "U")
    git(o, "push", "-q", "origin", "HEAD:main")
    git(w, "fetch", "-q", "origin")
    git(w, "merge", "-q", "--no-edit", "refs/remotes/origin/main")
    git(w, "checkout", "-q", "main")
    return w


def test_a_branch_that_merged_a_newer_origin_keeps_the_origin_basis(stale_local):
    """Over a stale local `main`, the squash and `U` are not the branch's own: they make the head
    not usable, so `U` never reads as branch work. Counting own commits against local `main`
    alone would have used the head and shown `scripts/upstream.sh`."""
    base = base_of(stale_local)
    assert base == git(stale_local, "rev-parse", "refs/remotes/origin/main")
    assert changed(stale_local, base) == ["src/f.py"]


def test_a_fork_point_base_over_a_stale_main_is_never_unreviewed(stale_local):
    """The base is in `origin/main`, which local `main` lacks: the line reads both."""
    base = base_of(stale_local)
    out = check(stale_local, "main", base)
    assert out.returncode == 0 and "UNREVIEWED" not in out.stdout, out.stdout


def test_a_short_id_of_the_real_base_exits_3(squashed):
    out = check(squashed, "main", base_of(squashed)[:12])
    assert out.returncode == 3 and "full commit id" in out.stdout, out


@pytest.mark.parametrize("target", ["main", "merge/review-close-2"])
def test_step_4a_chooses_the_same_head_and_finds_nothing_unreviewed(integration, target):
    out = check(integration, target, base_of(integration))
    assert out.returncode == 0, out
    lines = out.stdout.splitlines()
    assert lines[0] == f"RECORDED HEAD: {HEAD1}", out.stdout
    assert "REPLAY 2 commit(s)" in lines
    assert not any(l.startswith("UNREVIEWED:") for l in lines), out.stdout


@pytest.mark.parametrize("target", ["main", "merge/review-close-2"])
def test_a_head_step_4a_no_longer_chooses_lists_what_the_review_did_not_show(integration, target):
    """The positive control: Step 2 read past PR #1's head, and the head is gone by Step 4a, so
    its merge would start at the fork point and bring in `L1` and `L2`."""
    base = base_of(integration)
    git(integration, "update-ref", "-d", HEAD1)
    out = check(integration, target, base)
    assert out.returncode == 0, out
    lines = out.stdout.splitlines()
    assert lines[0] == "RECORDED HEAD: none", out.stdout
    i = lines.index(f"UNREVIEWED: 2 commit(s) this merge brings in that Step 2's diff, from "
                    f"{base[:12]}, did not show:")
    assert [l.split(" ", 3)[-1] for l in lines[i + 1:i + 3]] == ["L2", "L1"], lines


def test_a_fork_point_base_is_never_unreviewed(integration):
    """A branch Step 2 read from the fork point: the fork point is in `main` or `origin/main`, so
    the line cannot fire, whatever Step 4a chooses."""
    base = fork_point(integration)
    for _ in range(2):
        out = check(integration, "main", base)
        assert out.returncode == 0 and "UNREVIEWED" not in out.stdout, out.stdout
        git(integration, "update-ref", "-d", HEAD1)


def test_a_stacked_branch_whose_sibling_merged_first_finds_nothing_unreviewed(integration):
    """`feat2` is cut from `feat`. Step 2 reads both past PR #1's head. Step 4a merges `feat`
    first, as the published arm does (the head `-s ours`, then the branch; not flattened here,
    which lens A found changes nothing, since `feat` holds the head), so for `feat2` the
    target holds the head's commits and no head is chosen; the merge starts at `feat`'s tip,
    which is past `feat2`'s base, and the line stays quiet."""
    w = integration
    git(w, "checkout", "-q", "-b", "feat2", "feat")
    commit(w, "src/more.py", "more\n", "G1")
    base2 = base_of(w, "feat2")
    assert base2 == git(w, "rev-parse", HEAD1)
    git(w, "checkout", "-q", "merge/review-close-2")
    git(w, "merge", "-q", "--no-ff", "-s", "ours", "-m", "head", HEAD1)
    git(w, "merge", "-q", "--no-ff", "-m", "feat", "refs/heads/feat")
    git(w, "checkout", "-q", "main")
    out = check(w, "merge/review-close-2", base2, "feat2")
    assert out.returncode == 0, out
    assert out.stdout.splitlines()[0] == "RECORDED HEAD: none", out.stdout
    assert "UNREVIEWED" not in out.stdout, out.stdout


def _sibling(tmp_path):
    """Lens A's shape (Phase 539's round): `B` is cut from PR #1's head (`L1`, `L2`), merges an
    in-flight sibling `A` cut from `main`, and adds `B1`. Step 2 reads `B` past the head."""
    up = tmp_path / "up.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(up)], check=True, env=GIT_ENV)
    w = tmp_path / "w"
    subprocess.run(["git", "clone", "-q", str(up), str(w)], check=True, env=GIT_ENV,
                   capture_output=True)
    git(w, "checkout", "-q", "-B", "main")
    commit(w, "a.txt", "a\n", "A0")
    git(w, "push", "-q", "origin", "main")
    commit(w, "l1.txt", "l1\n", "L1")
    commit(w, "l2.txt", "l2\n", "L2")
    git(w, "update-ref", HEAD1, "HEAD")
    git(w, "branch", "lline")
    git(w, "reset", "-q", "--hard", "refs/remotes/origin/main")
    (w / "l1.txt").write_text("l1\n", encoding="utf-8")
    (w / "l2.txt").write_text("l2\n", encoding="utf-8")
    git(w, "add", "-A")
    git(w, "commit", "-q", "-m", "squash #1")
    git(w, "push", "-q", "origin", "main")
    git(w, "checkout", "-q", "-b", "A", "main~1")
    commit(w, "a1.txt", "a1\n", "A1")
    git(w, "checkout", "-q", "-b", "B", "lline")
    git(w, "merge", "-q", "--no-edit", "A")
    commit(w, "b1.txt", "b1\n", "B1")
    git(w, "checkout", "-q", "main")
    return w


def test_a_sibling_merged_first_makes_the_head_unusable_and_is_named(tmp_path):
    """The not-usable call: once `A` is in the target, the head lacks a commit the target has,
    so Step 4a merges from the target and would bring in `L1` and `L2`."""
    w = _sibling(tmp_path)
    base = base_of(w, "B")
    assert base == git(w, "rev-parse", HEAD1)
    git(w, "merge", "-q", "--no-ff", "-m", "merge A", "refs/heads/A")
    out = check(w, "main", base, "B")
    assert out.stdout.startswith("RECORDED HEAD: not usable"), out.stdout
    assert "UNREVIEWED: 2 commit(s)" in out.stdout, out.stdout


def test_another_usable_head_at_step_4a_is_named(squashed):
    """The other usable-head call: Step 2 read past PR #1's head; by Step 4a only an older head
    holding `L1` is left, so the merge would bring in `L2`."""
    git(squashed, "update-ref", "refs/sysop/merged-pr-heads/0", HEAD1 + "~1")
    base = base_of(squashed)
    git(squashed, "update-ref", "-d", HEAD1)
    out = check(squashed, "main", base)
    lines = out.stdout.splitlines()
    assert lines[0] == "RECORDED HEAD: refs/sysop/merged-pr-heads/0", out.stdout
    i = next(n for n, l in enumerate(lines) if l.startswith("UNREVIEWED: 1 commit(s)"))
    assert lines[i + 1].split(" ", 3)[-1] == "L2", lines


def _prepare(w, *branches):
    run = script(w, "close_run.py", "begin", "main", *branches)
    assert run.returncode == 0, run.stderr
    run_id = re.search(r"^RUN: (\S+)$", run.stdout, re.M).group(1)
    return run_id, w / "sysop/runtime/close" / run_id / "manifest.json"


def _land_a_on_origin(w, tmp_path):
    """Another clone merges `A` into `origin/main` with a merge commit, and `w` fetches."""
    o = tmp_path / "o"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "up.git"), str(o)], check=True,
                   env=GIT_ENV, capture_output=True)
    git(o, "fetch", "-q", str(w), "refs/heads/A:refs/remotes/w/A")
    git(o, "merge", "-q", "--no-ff", "-m", "merge A", "refs/remotes/w/A")
    git(o, "push", "-q", "origin", "HEAD:main")
    git(w, "fetch", "-q", "origin")


def test_begin_records_the_base_step_2_reads(tmp_path):
    w = _sibling(tmp_path)
    _, path = _prepare(w, "A", "B")
    branches = json.loads(path.read_text(encoding="utf-8"))["branches"]
    assert branches["B"]["base"] == base_of(w, "B") == git(w, "rev-parse", HEAD1)
    assert branches["A"]["base"] == base_of(w, "A")


def test_a_resume_hands_step_4a_the_prepare_s_base(tmp_path):
    """Round 2's shape: `A` lands on `origin/main` after the resume's last `check`, before Step
    4-pre's fetch. A base computed again at Step 4a widens to `A1` and the guard is silent while
    the merge brings in `L1` and `L2`. The base `reviewed` hands over is the prepare's, and the
    guard names them."""
    w = _sibling(tmp_path)
    _, path = _prepare(w, "A", "B")
    carried = json.loads(path.read_text(encoding="utf-8"))["branches"]["B"]["base"]
    _land_a_on_origin(w, tmp_path)
    git(w, "checkout", "-q", "-b", "merge/rc", "main")
    git(w, "merge", "-q", "--no-edit", "refs/remotes/origin/main")
    git(w, "checkout", "-q", "main")
    widened = base_of(w, "B")
    assert widened != git(w, "rev-parse", HEAD1)
    assert "UNREVIEWED:" not in check(w, "merge/rc", widened, "B").stdout
    out = check(w, "merge/rc", carried, "B")
    assert "UNREVIEWED: 2 commit(s)" in out.stdout, out.stdout


def test_reviewed_prints_each_recorded_base(tmp_path, monkeypatch):
    w = _sibling(tmp_path)
    run_id, path = _prepare(w, "A", "B")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["finished"] = "x"
    manifest["reviewed"] = {}
    manifest["branches"]["A"]["base"] = ""  # a base `begin` could not read prints nothing
    manifest["branches"]["C"] = dict(manifest["branches"]["B"], base="a" * 41)  # nor a damaged one
    path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.chdir(w)
    monkeypatch.setattr(sys, "path", [str(SCRIPTS), *sys.path])
    import close_arms  # noqa: E402
    import close_run  # noqa: E402
    monkeypatch.setattr(close_arms, "receipt", lambda *a, **k: w / "receipt")
    monkeypatch.setattr(close_arms, "record_reviewed", lambda *a, **k: None)
    buf = __import__("io").StringIO()
    monkeypatch.setattr(sys, "stdout", buf)
    assert close_run.cmd_reviewed(w, run_id, "x") == 0
    lines = buf.getvalue().splitlines()
    assert f"BASE: B {git(w, 'rev-parse', HEAD1)}" in lines, lines
    assert not [l for l in lines if l.startswith(("BASE: A", "BASE: C"))], lines


def test_begin_warns_when_it_records_no_base(tmp_path):
    """An orphan branch shares no commit with `main`, so `base` exits 2: `begin` records `""`,
    says so, and the resume's Step 4a computes the base as for an older prepare."""
    w = _sibling(tmp_path)
    git(w, "checkout", "-q", "--orphan", "lone")
    git(w, "rm", "-rq", "--cached", ".")
    commit(w, "z.txt", "z\n", "Z1")
    git(w, "checkout", "-q", "-f", "main")
    run = script(w, "close_run.py", "begin", "main", "lone")
    assert run.returncode == 0, run.stderr
    assert "WARN: no Step 2 base recorded for lone" in run.stderr, run.stderr
    run_id = re.search(r"^RUN: (\S+)$", run.stdout, re.M).group(1)
    manifest = json.loads((w / "sysop/runtime/close" / run_id / "manifest.json")
                          .read_text(encoding="utf-8"))
    assert manifest["branches"]["lone"]["base"] == ""


@pytest.mark.parametrize("default", ["mian", " "])
def test_a_default_branch_that_does_not_resolve_is_refused(squashed, default):
    out = check(squashed, "main", base_of(squashed), default=default)
    assert out.returncode == 3 and "STOP" in out.stdout, out


def test_the_recorded_base_honours_replace_refs_as_the_runner_does(tmp_path):
    """`close_run.py` runs with `GIT_NO_REPLACE_OBJECTS`; the runner's `base` does not. An orphan
    branch grafted onto `main` has a base only through the graft, and `begin` records it."""
    w = _sibling(tmp_path)
    git(w, "checkout", "-q", "--orphan", "graft")
    git(w, "rm", "-rq", "--cached", ".")
    commit(w, "g.txt", "g\n", "G1")
    git(w, "checkout", "-q", "-f", "main")
    root = git(w, "rev-list", "--max-parents=0", "refs/heads/graft")
    git(w, "replace", "--graft", root, git(w, "rev-parse", "main"))
    _, path = _prepare(w, "graft")
    recorded = json.loads(path.read_text(encoding="utf-8"))["branches"]["graft"]["base"]
    assert recorded and recorded == base_of(w, "graft")


def test_a_moved_base_is_not_a_rerun(tmp_path):
    """Round 2 found `RERUN <branch>: base moved` firing on an ordinary night; the base is carried
    instead, and `check` compares what it compared before."""
    w = _sibling(tmp_path)
    _, path = _prepare(w, "A", "B")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    _land_a_on_origin(w, tmp_path)
    sys.path.insert(0, str(SCRIPTS))
    import close_run  # noqa: E402
    assert not [l for l in close_run.compare(w, manifest) if l.startswith("RERUN B")]


@pytest.mark.parametrize("base", ["<base>", "", "abc123", "g" * 40])
def test_a_base_that_is_not_a_full_commit_id_exits_3(integration, base):
    out = check(integration, "main", base)
    assert out.returncode == 3 and "STOP" in out.stdout, out


def test_a_full_id_naming_no_commit_exits_3(integration):
    out = check(integration, "main", "0" * 40)
    assert out.returncode == 3 and "STOP" in out.stdout, out


@pytest.mark.parametrize("args", [("feat", "main"), ("feat", "main", "main")])
def test_the_old_operand_count_exits_3(integration, args):
    out = script(integration, "pr_head_check.py", *args)
    assert out.returncode == 3 and "usage:" in out.stdout, out


def test_the_runner_hands_step_4a_the_default_branch_and_the_base():
    text = text_of(CLOSE_DIR / "SKILL.md")
    assert 'pr_head_check.py "<branch>" "<merge target>" "<default branch>" "<base>"' in text
    assert "in every Step 2 command for this branch, and in Step 4a item 1's." in text
    assert ("a resume writes `close_run.py reviewed`'s `BASE:`; a branch with neither (step 0b "
            "found it landed, or the prepare recorded none) runs Step 2a step 1's `base` command "
            "for it before the first branch's item 1:") in text
    resume = text_of(CLOSE_DIR / "steps" / "prepare-resume.md")
    assert ("Each `BASE: <branch> <sha>` line is the base the prepare's Step 2 read: write that sha "
            "as the branch's `<base>` for Step 4a item 1") in resume
    bullet = next(l for l in text.splitlines() if l.lstrip().startswith("- **`UNREVIEWED:`**"))
    assert "4a-SKIP it" in bullet and "Step 8" in bullet
