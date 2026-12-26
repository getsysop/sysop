"""Step 2b's verdict reuse — Phase 394, `Q-667`.

A relaunched `/review-close` used to re-run both Step 2b gates on a branch whose head had not
moved. `core/companion/scripts/gate_verdict.py` records a gate's `APPROVED` (with
`NOTES: none`) against everything the review depended on, and `lookup` reports it again only
when every one of those inputs is unchanged. Wade's answers (2026-10-20): the key carries the
effort and the step's text beside the commit, the copy and the model; both gates; only
`APPROVED` is reused. Phase 379's round added the merge-base.

This module pins, by running the script in scratch repositories:

* a recorded verdict is reused, and each input of the key, moved alone, stops the reuse;
* text outside Step 2b, the one input not in the key, does not;
* `record` refuses an echo that is not the target's commit, so a misplaced lens records nothing;
* a verdict another model took over partway is void and never recorded, one whose transcript
  cannot be read is never recorded, and an advisor is named in the record (Phase 562, `Q-825`);
* a damaged or non-`APPROVED` record is a miss, never a reuse;
* the shipped `SKILL.md` gives both roles one spawn line the script can read, and its commands
  name the script's gates and argument order.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from skill_runner_text import text_of  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "core" / "companion" / "scripts" / "gate_verdict.py"
CLOSE_DIR = REPO / "core" / "skills" / "review-close"

sys.path.insert(0, str(SCRIPT.parent))
import gate_verdict  # noqa: E402

GIT_ENV = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}
SECTIONS = ("Prevention Conventions", "Testing Patterns")

SKILL = """# review-close

### 2a. Merit

Text before the step.

### 2b. Prevention Convention Check

   - `model: "sonnet"`, `effort: "high"` (always) <!-- sysop:role=convention-gate -->

   Spawn one Agent with `model: "opus"`, `effort: "high"` <!-- sysop:role=security-gate --> here.

### 2c. Unpushed Main Commits

Text after the step.
"""

CLAUDE = """# Project

## Prevention Conventions

- Rule one.

## Testing Patterns

- Use fixtures.

### Mocks

- Mock the network.

## Commands

- make test
"""


def git(cwd, *args) -> str:
    p = subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                       capture_output=True, text=True, env=GIT_ENV)
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


def commit(cwd, name="f", text="x", msg="c") -> str:
    (cwd / name).write_text(text, encoding="utf-8")
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", msg)
    return git(cwd, "rev-parse", "HEAD")


def run(cwd, *args, env=GIT_ENV):
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True,
                          text=True, env=env)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True, env=GIT_ENV)
    (r / "CLAUDE.md").write_text(CLAUDE, encoding="utf-8")
    (r / ".claude").mkdir()
    (r / ".claude" / "security_map.md").write_text("## `a/*.py` — A\n\n- rule\n", encoding="utf-8")
    commit(r, "CLAUDE.md", CLAUDE, "init")
    git(r, "switch", "-q", "-c", "feat")
    commit(r, "work.py", "print(1)\n", "work")
    git(r, "switch", "-q", "main")
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text(SKILL, encoding="utf-8")
    return r, skill


def lookup(r, skill, gate="convention", target="feat", sections=SECTIONS, env=GIT_ENV):
    return run(r, "lookup", gate, target, "main", str(skill), *(sections if gate == "convention" else ()), env=env)


def key_now(r, skill, gate="convention", target="feat", sections=SECTIONS) -> str:
    """The `KEY:` a lookup prints on a miss: what the runner carries to `record`."""
    p = lookup(r, skill, gate=gate, target=target, sections=sections)
    keys = re.findall(r"^KEY: ([0-9a-f]{64})$", p.stdout, re.M)
    assert p.returncode in (0, 3) and (keys or p.returncode == 0), (p.stdout, p.stderr)
    return keys[0] if keys else ""


AGENT = "a0123456789abcdef"
SONNET, OPUS, OLDER, ADVISOR = "claude-sonnet-5-6", "claude-opus-5-6", "claude-sonnet-5", "claude-fable-5-2"


def told(model) -> dict:
    """The row Claude Code writes when it tells an agent which model it is."""
    return {"type": "attachment", "isSidechain": True,
            "attachment": {"type": "model", "identity": {"modelId": model, "marketingName": "M"}}}


def wrote(model, text="ok", stop="end_turn", iterations=None) -> dict:
    """A message row. `iterations` are the usage entries; an advisor's answer is one of them."""
    return {"type": "assistant", "isSidechain": True, "agentId": AGENT,
            "message": {"role": "assistant", "model": model, "stop_reason": stop,
                        "content": [{"type": "text", "text": text}],
                        "usage": {"output_tokens": 9, "iterations": iterations}}}


def advice(model=ADVISOR) -> list:
    return [{"type": "message", "model": SONNET}, {"type": "advisor_message", "model": model}]


def config_dir(r) -> Path:
    return r.parent / "claude-config"


def transcript(r, rows, agent=AGENT, session="s1") -> Path:
    """Write an agent's transcript where Claude Code does. `rows` are dicts, or raw bytes."""
    d = config_dir(r) / "projects" / "-some-project" / session / "subagents"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"agent-{agent}.jsonl"
    f.write_bytes(rows if isinstance(rows, bytes) else b"".join(json.dumps(x).encode() + b"\n" for x in rows))
    return f


def answered(r, *agents, env=GIT_ENV):
    return run(r, "answered", *agents, env={**env, "CLAUDE_CONFIG_DIR": str(config_dir(r))})


def record(r, skill, echo=None, gate="convention", target="feat", sections=SECTIONS, key=None, env=GIT_ENV,
           rows=None, agent=AGENT):
    """`rows` is the agent's transcript; by default one model echoed the commit and finished."""
    if echo is None:
        echo = git(r, "rev-parse", target if target != "unpushed-main" else "HEAD")
    if key is None:
        key = key_now(r, skill, gate=gate, target=target, sections=sections)
    if rows is None:
        rows = [told(SONNET), wrote(SONNET, echo), wrote(SONNET, "VERDICT: APPROVED")]
    transcript(r, rows)
    return run(r, "record", gate, target, "main", str(skill), echo, key, agent,
               *(sections if gate == "convention" else ()),
               env={**env, "CLAUDE_CONFIG_DIR": str(config_dir(r))})


def recorded(r, skill, **kw):
    p = record(r, skill, **kw)
    assert p.returncode == 0 and p.stdout.startswith("RECORDED "), (p.stdout, p.stderr)
    return p


# ── reuse, and each leg of the key ─────────────────────────────────────────────────────

def test_harness_lookup_of_a_recorded_verdict(repo, harness_case):
    selectors, expected = harness_case
    recorded(*repo)
    result = lookup(*repo, env=dict(GIT_ENV, **selectors))
    if expected == "error":
        assert result.returncode == 2 and "SYSOP_CODEX_LIFECYCLE must be 0 (Claude Code) or 1 (Codex)" in result.stderr
    elif expected == "claude":
        assert result.returncode == 0 and result.stdout.startswith("REUSE feat")
    else:
        assert result.returncode == 3 and result.stdout.startswith("MISS") and "KEY:" not in result.stdout
        assert f"{expected} selected Codex" in result.stdout


def test_harness_record_with_a_valid_claude_key(repo, harness_case):
    selectors, expected = harness_case
    result = record(*repo, env=dict(GIT_ENV, **selectors))
    cached = list((repo[0] / "sysop/runtime/gate-verdicts").glob("*.json"))
    if expected == "claude":
        assert result.returncode == 0 and result.stdout.startswith("RECORDED feat") and len(cached) == 1
    else:
        assert result.returncode == 2 and not cached
        if expected == "error":
            assert "SYSOP_CODEX_LIFECYCLE must be 0 (Claude Code) or 1 (Codex)" in result.stderr
        else:
            assert "Codex cannot write" in result.stderr and f"{expected} selected Codex" in result.stderr


def test_a_missing_record_is_a_miss_and_a_recorded_approval_is_reused(repo):
    r, skill = repo
    p = lookup(r, skill)
    assert p.returncode == 3 and p.stdout.startswith("MISS feat (") and "no recorded verdict" in p.stdout
    assert re.search(r"^KEY: [0-9a-f]{64}$", p.stdout, re.M), p.stdout
    recorded(r, skill)
    p = lookup(r, skill)
    assert p.returncode == 0, p.stdout
    assert re.fullmatch(r"REUSE feat — verdict reused from \d{8}T\d{6}Z \([0-9a-f]{12}\), answered by "
                        r"claude-sonnet-5-6\n", p.stdout)


def test_the_record_lives_in_the_main_checkout_even_from_a_linked_worktree(repo, tmp_path):
    r, skill = repo
    wt = tmp_path / "linked"
    git(r, "worktree", "add", "-q", "--detach", str(wt), "main")
    recorded(wt, skill)
    assert list((r / "sysop" / "runtime" / "gate-verdicts").glob("convention-*.json"))
    assert not (wt / "sysop").exists()


def test_a_moved_tip_is_a_miss(repo):
    r, skill = repo
    recorded(r, skill)
    git(r, "switch", "-q", "feat")
    commit(r, "work.py", "print(2)\n", "more")
    git(r, "switch", "-q", "main")
    p = lookup(r, skill)
    assert p.returncode == 3 and "tip" in p.stdout.split(":", 1)[1]


def test_an_unrelated_commit_on_main_keeps_the_verdict(repo):
    """The base is the merge-base, not the default branch's tip: `main` moving under an unmoved
    branch leaves the three-dot diff as it was, and must not switch reuse off."""
    r, skill = repo
    recorded(r, skill)
    commit(r, "elsewhere.txt", "e\n", "unrelated")
    assert lookup(r, skill).returncode == 0


def test_two_targets_keep_two_records(repo):
    """A relaunch after one branch blocked is the field report's case: every sibling's
    approval has to survive, not only the last one written."""
    r, skill = repo
    git(r, "branch", "feat2", "feat")
    recorded(r, skill)
    recorded(r, skill, target="feat2")
    assert lookup(r, skill).returncode == 0 and lookup(r, skill, target="feat2").returncode == 0


def test_a_crlf_claude_md_edit_is_a_miss(repo):
    r, skill = repo
    (r / "CLAUDE.md").write_bytes(CLAUDE.replace("\n", "\r\n").encode())
    recorded(r, skill)
    (r / "CLAUDE.md").write_bytes(CLAUDE.replace("Rule one.", "Rule 1ne.").replace("\n", "\r\n").encode())
    p = lookup(r, skill)
    assert p.returncode == 3 and "sources" in p.stdout


def test_a_moved_merge_base_under_an_unmoved_tip_is_a_miss(repo):
    """Main fast-forwards onto a commit the branch already holds: the tip is the same commit
    and the three-dot diff is not the same diff."""
    r, skill = repo
    git(r, "switch", "-q", "feat")
    mid = commit(r, "mid.py", "m\n", "mid")
    commit(r, "top.py", "t\n", "top")
    git(r, "switch", "-q", "main")
    recorded(r, skill)
    git(r, "merge", "-q", "--ff-only", mid)
    p = lookup(r, skill)
    assert p.returncode == 3
    assert p.stdout.split(": ", 1)[1].startswith("base changed"), p.stdout


@pytest.mark.parametrize("old,new", [
    ("Use fixtures.", "Use fakes."),
    # A section outside the named set: step 0 may have added it to what the agent is handed,
    # and a runner that copies the block's two names would leave it out of a section-cut key.
    ("make test", "make check"),
    # The three shapes a heading cut misses, each of which reused a verdict in Phase 394's
    # round: a fenced `## ` line ends the cut early, trailing space hides a heading, and the
    # second of two same-named sections is never read.
    ("- Rule one.\n", "- Rule one.\n\n```markdown\n## Example heading\n```\n\n- Rule two.\n"),
    ("## Testing Patterns\n", "## Testing Patterns \n"),
    ("- make test\n", "- make test\n\n## Prevention Conventions\n\n- Rule again.\n"),
])
def test_any_edit_to_claude_md_is_a_miss(repo, old, new):
    r, skill = repo
    (r / "CLAUDE.md").write_text(CLAUDE.replace(old, new), encoding="utf-8")
    recorded(r, skill)
    edited = (r / "CLAUDE.md").read_text(encoding="utf-8").replace("Rule two.", "Rule two, changed.") \
        .replace("Use fakes.", "Use stubs.").replace("make check", "make lint") \
        .replace("Rule again.", "Rule again, changed.").replace("Use fixtures.", "Use spies.")
    (r / "CLAUDE.md").write_text(edited, encoding="utf-8")
    p = lookup(r, skill)
    assert p.returncode == 3 and "sources" in p.stdout, p.stdout


def test_an_edit_inside_a_subsection_is_a_miss(repo):
    r, skill = repo
    recorded(r, skill)
    (r / "CLAUDE.md").write_text(CLAUDE.replace("Mock the network.", "Never mock."), encoding="utf-8")
    p = lookup(r, skill)
    assert p.returncode == 3 and "sources" in p.stdout


def test_a_widened_section_set_is_a_miss(repo):
    r, skill = repo
    recorded(r, skill)
    p = lookup(r, skill, sections=SECTIONS + ("Commands",))
    assert p.returncode == 3 and "sources" in p.stdout


@pytest.mark.parametrize("name", ["convention_map.md", "convention_map.project.md"])
def test_with_every_section_absent_the_convention_map_is_the_source(repo, name):
    """Step 2b's `TOTAL` 0 arm hands the agent the map and its overlay, so both are hashed."""
    r, skill = repo
    (r / "CLAUDE.md").write_text("# Project\n", encoding="utf-8")
    recorded(r, skill)
    (r / ".claude" / name).write_text("## `x/*` — X\n- r\n", encoding="utf-8")
    p = lookup(r, skill)
    assert p.returncode == 3 and "sources" in p.stdout


@pytest.mark.parametrize("name", ["security_map.md", "security_map.project.md"])
def test_the_security_gate_keys_on_the_map_and_its_overlay(repo, name):
    r, skill = repo
    recorded(r, skill, gate="security")
    assert lookup(r, skill, gate="security").returncode == 0
    with open(r / ".claude" / name, "a", encoding="utf-8") as f:
        f.write("- one more rule\n")
    p = lookup(r, skill, gate="security")
    assert p.returncode == 3 and "sources" in p.stdout


def test_the_two_gates_keep_separate_records(repo):
    r, skill = repo
    recorded(r, skill, gate="security")
    assert lookup(r, skill).returncode == 3
    assert lookup(r, skill, gate="security").returncode == 0


def test_a_changed_step_2b_is_a_miss_and_text_outside_it_is_not(repo):
    r, skill = repo
    recorded(r, skill)
    (skill / "SKILL.md").write_text(SKILL.replace("Text after the step.", "Changed."), encoding="utf-8")
    assert lookup(r, skill).returncode == 0
    (skill / "SKILL.md").write_text(SKILL.replace("Spawn one Agent", "Spawn an Agent"), encoding="utf-8")
    p = lookup(r, skill)
    assert p.returncode == 3 and "template" in p.stdout


@pytest.mark.parametrize("old,new,leg", [('`model: "sonnet"`', '`model: "opus"`', "model"),
                                         ('`effort: "high"` (always)', '`effort: "medium"` (always)', "effort")])
def test_the_role_s_model_and_effort_are_their_own_legs(repo, old, new, leg):
    r, skill = repo
    recorded(r, skill)
    (skill / "SKILL.md").write_text(SKILL.replace(old, new), encoding="utf-8")
    p = lookup(r, skill)
    assert p.returncode == 3
    assert leg in p.stdout.split(": ", 1)[1].split(" changed")[0].split(", ")


def test_the_unpushed_main_group_keys_on_head_and_origin(repo, tmp_path):
    r, skill = repo
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True, env=GIT_ENV)
    git(r, "remote", "add", "origin", str(origin))
    git(r, "push", "-q", "origin", "main")
    commit(r, "local.py", "l\n", "local")
    recorded(r, skill, target="unpushed-main")
    assert lookup(r, skill, target="unpushed-main").returncode == 0
    commit(r, "local.py", "l2\n", "local 2")
    assert lookup(r, skill, target="unpushed-main").returncode == 3


def test_the_unpushed_main_group_s_base_is_origin_not_the_local_branch(repo, tmp_path):
    """Pushing part of the local commits moves `origin/main` onto an ancestor of `HEAD`: the
    commit is the same, and the diff basis `origin/main...HEAD` is not."""
    r, skill = repo
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True, env=GIT_ENV)
    git(r, "remote", "add", "origin", str(origin))
    git(r, "push", "-q", "origin", "main")
    first = commit(r, "a.py", "a\n", "first")
    commit(r, "b.py", "b\n", "second")
    recorded(r, skill, target="unpushed-main")
    git(r, "push", "-q", "origin", f"{first}:refs/heads/main")
    git(r, "fetch", "-q", "origin")
    p = lookup(r, skill, target="unpushed-main")
    assert p.returncode == 3 and p.stdout.split(": ", 1)[1].startswith("base changed"), p.stdout


# ── what is never reused, and what is never recorded ──────────────────────────────────

@pytest.mark.parametrize("move", ["overlay", "claude", "skill"])
def test_an_input_that_moves_while_the_agent_runs_records_nothing(repo, move):
    """The key is the lookup's, from before the spawn. Recomputing it at record time recorded
    a verdict against a rule the agent never had (Phase 394's round, lens A)."""
    r, skill = repo
    gate = "security" if move == "overlay" else "convention"
    key = key_now(r, skill, gate=gate)
    if move == "overlay":
        (r / ".claude" / "security_map.project.md").write_text("## `**/*.py` — A03\n- no eval\n",
                                                                encoding="utf-8")
    elif move == "claude":
        (r / "CLAUDE.md").write_text(CLAUDE + "\n- One more rule.\n", encoding="utf-8")
    else:
        (skill / "SKILL.md").write_text(SKILL.replace("Spawn one Agent", "Spawn an Agent"), encoding="utf-8")
    p = record(r, skill, gate=gate, key=key)
    assert p.returncode == 2 and "an input moved while the agent ran" in p.stderr, (p.stdout, p.stderr)
    assert lookup(r, skill, gate=gate).returncode == 3


def test_a_run_from_a_subdirectory_reads_the_top_level_s_files(repo):
    """Relative to the current directory, every source hashed as absent from a subdirectory,
    and an edit to `CLAUDE.md` reused the verdict (round 2, lens A)."""
    r, skill = repo
    (r / "src").mkdir()
    recorded(r / "src", skill)
    (r / "CLAUDE.md").write_text(CLAUDE + "\n- Never use eval.\n", encoding="utf-8")
    p = lookup(r / "src", skill)
    assert p.returncode == 3 and "sources" in p.stdout


@pytest.mark.parametrize("key", ["KEY: {k}", "{k12}", "", "<key>"])
def test_a_key_that_is_not_one_is_refused_as_such(repo, key):
    r, skill = repo
    k = key_now(r, skill)
    p = record(r, skill, key=key.format(k=k, k12=k[:12]))
    assert p.returncode == 2 and "is not a key" in p.stderr, p.stderr
    assert "an input moved" not in p.stderr


def test_a_branch_named_like_the_group_is_refused(repo):
    r, skill = repo
    git(r, "branch", "unpushed-main", "feat")
    p = lookup(r, skill, target="unpushed-main")
    assert p.returncode == 2 and "a branch is named unpushed-main" in p.stderr


def test_a_spawn_line_with_no_effort_is_never_reused(repo):
    """`served_models.yml`: a role mapped to a model with no effort entry passes none, and the
    spawn then runs at the session's effort, which no key can see."""
    r, skill = repo
    (skill / "SKILL.md").write_text(SKILL.replace('`model: "opus"`, `effort: "high"`', '`model: "sonnet"`'),
                                    encoding="utf-8")
    p = lookup(r, skill, gate="security")
    assert p.returncode == 3 and "names no effort" in p.stdout
    assert "KEY:" not in p.stdout  # the skill records only a target whose lookup printed one
    q = record(r, skill, gate="security", key="0" * 64)
    assert q.returncode == 2 and "names no effort" in q.stderr
    assert lookup(r, skill).returncode == 3  # the convention gate's line still has one

@pytest.mark.parametrize("target", ["feat", "unpushed-main"])
@pytest.mark.parametrize("echo", ["0" * 40, "", "HEAD", "abc1234", "{prefix}"])
def test_record_refuses_an_echo_that_is_not_the_target_s_commit(repo, tmp_path, echo, target):
    """`{prefix}` is the tip's own first 12 characters: an abbreviated echo is not the receipt
    Step 2b asks for, which is the pinned checkout's whole `rev-parse HEAD`."""
    r, skill = repo
    if target == "unpushed-main":
        origin = tmp_path / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True, env=GIT_ENV)
        git(r, "remote", "add", "origin", str(origin))
        git(r, "push", "-q", "origin", "main")
        commit(r, "local.py", "l\n", "local")
    echo = echo.format(prefix=git(r, "rev-parse", "feat" if target == "feat" else "HEAD")[:12])
    p = record(r, skill, echo=echo, target=target)
    assert p.returncode == 2 and "not recorded" in p.stderr
    assert not (r / "sysop" / "runtime" / "gate-verdicts").exists() or not list(
        (r / "sysop" / "runtime" / "gate-verdicts").glob("*.json"))


def test_an_echo_of_the_old_tip_after_the_branch_moved_records_nothing(repo):
    r, skill = repo
    old = git(r, "rev-parse", "feat")
    git(r, "switch", "-q", "feat")
    commit(r, "work.py", "print(3)\n", "moved")
    git(r, "switch", "-q", "main")
    assert record(r, skill, echo=old).returncode == 2
    assert lookup(r, skill).returncode == 3


@pytest.mark.parametrize("damage", ["not json", '{"key": 1}', "VERDICT"])
def test_a_damaged_or_unapproved_record_is_a_miss(repo, damage):
    r, skill = repo
    recorded(r, skill)
    (p,) = (r / "sysop" / "runtime" / "gate-verdicts").glob("convention-*.json")
    if damage == "VERDICT":
        rec = json.loads(p.read_text(encoding="utf-8"))
        rec["verdict"] = "BLOCKED"
        p.write_text(json.dumps(rec), encoding="utf-8")
    else:
        p.write_text(damage, encoding="utf-8")
    q = lookup(r, skill)
    assert q.returncode == 3 and q.stdout.startswith("MISS feat")
    recorded(r, skill)  # the miss printed its key, so the next approval records again


def test_a_target_whose_inputs_moved_records_again(repo):
    """The commonest miss is a relaunch after an input moved. Its `KEY:` line is what lets the
    next approval be recorded; without it the target never reuses again (round 2, lens B)."""
    r, skill = repo
    recorded(r, skill)
    (r / "CLAUDE.md").write_text(CLAUDE + "\n- One more.\n", encoding="utf-8")
    p = lookup(r, skill)
    assert p.returncode == 3 and "changed since" in p.stdout and "\nKEY: " in p.stdout
    recorded(r, skill)
    assert lookup(r, skill).returncode == 0


def test_a_different_whole_key_is_refused(repo):
    r, skill = repo
    p = record(r, skill, key="f" * 64)
    assert p.returncode == 2 and "an input moved" in p.stderr
    assert lookup(r, skill).returncode == 3


def test_workflow_md_row_matches_the_script_s_usage():
    """The § 8.4 row is the documented signature; round 2 found it a key short of `record`'s."""
    row = next(ln for ln in (REPO / "core" / "companion" / "docs" / "WORKFLOW.md")
               .read_text(encoding="utf-8").splitlines() if ln.startswith("| `gate_verdict.py lookup"))
    doc = gate_verdict.__doc__
    for sub in gate_verdict.COMMANDS:
        usage = re.search(rf"^    {sub} (.+)$", doc, re.M).group(1)
        words = [w.strip("<>[].").upper().replace("-", "_") for w in usage.split()]
        documented = re.search(rf"`(?:gate_verdict\.py )?{sub} ([^`]+)`", row).group(1)
        got = [w.strip("<>[].") for w in documented.split()]
        assert [w for w in got if w] == [w for w in words if w], (sub, documented, words)
    assert "exits 4 when another model took a review over" in row
    assert re.search(r"Exit 4 when any line is `FALLBACK:`", doc)


@pytest.mark.parametrize("argv", [
    ["lookup", "security", "feat", "main", "{skill}", "Prevention Conventions"],
    ["lookup", "convention", "feat", "main", "{skill}", "## Prevention Conventions"],
    ["lookup", "convention", "<target>", "main", "{skill}", "Prevention Conventions"],
    ["lookup", "convention", "feat", "<default branch>", "{skill}", "Prevention Conventions"],
    ["lookup", "conventions", "feat", "main", "{skill}", "Prevention Conventions"],
    ["lookup", "convention", "no-such-branch", "main", "{skill}", "Prevention Conventions"],
    ["lookup", "convention", "feat", "main", "{nowhere}", "Prevention Conventions"],
    ["record", "convention", "feat", "main", "{skill}"],
    ["record", "convention", "feat", "main", "{skill}", "{tip}", "Prevention Conventions"],
    ["record", "convention", "feat", "main", "{skill}", "{tip}", "0" * 64],
    ["answered"],
    ["answered", ""],
    ["answered", "<agent id>"],
    ["answered", "a0123456789abcdef", "<agent id>"],
    ["reuse", "convention", "feat", "main", "{skill}"],
    [],
])
def test_a_key_that_cannot_be_computed_exits_2(repo, tmp_path, argv):
    r, skill = repo
    tip = git(r, "rev-parse", "feat")
    argv = [a.format(skill=skill, nowhere=tmp_path / "nowhere", tip=tip) for a in argv]
    p = run(r, *argv)
    assert p.returncode == 2, (p.stdout, p.stderr)
    assert not p.stdout.startswith("REUSE")
    if any(a in ("<target>", "<default branch>") for a in argv):
        assert "substitute the target" in p.stderr, p.stderr


def test_a_lookup_with_no_sections_keys_on_the_set_convention_size_derives(repo):
    """`Q-473`: Step 2b passes no section names, so the key must name the set the agent is
    handed. Over the fixture's `CLAUDE.md` that set is the two names (`## Commands` is
    descriptive), so the keys match; a section of the consumer's own joins the derived set
    and moves the key away from the two-name one."""
    r, skill = repo

    def key(*sections):
        p = run(r, "lookup", "convention", "feat", "main", str(skill), *sections)
        assert p.returncode == 3, (p.stdout, p.stderr)
        return re.search(r"^KEY: ([0-9a-f]{64})$", p.stdout, re.M).group(1)

    assert key() == key(*SECTIONS)
    (r / "CLAUDE.md").write_text(CLAUDE + "\n## Evidence rules\n\n- Cite a command.\n", encoding="utf-8")
    assert key() == key(*SECTIONS, "Evidence rules") != key(*SECTIONS)


ARMED = SKILL.replace("Text before the step.", "Text before the step.\n\n<!-- sysop:arm=4a-y -->") \
    .replace("   Spawn one Agent", "<!-- sysop:arm=2b-x -->\n\n   Spawn one Agent")


def _armed(skill, x="   Handed to the agent.\n", y="Another step's arm.\n"):
    (skill / "SKILL.md").write_text(ARMED, encoding="utf-8")
    (skill / "steps").mkdir(exist_ok=True)
    (skill / "steps" / "2b-x.md").write_text(x, encoding="utf-8")
    (skill / "steps" / "4a-y.md").write_text(y, encoding="utf-8")


def test_a_changed_arm_inside_step_2b_is_a_miss_and_an_arm_outside_it_is_not(repo):
    """Phase 406 moved Step 2b text the agents are handed into step files; a key over the core
    alone reused a verdict after that text changed."""
    r, skill = repo
    _armed(skill)
    recorded(r, skill)
    _armed(skill, y="Another step's arm, changed.\n")
    assert lookup(r, skill).returncode == 0
    _armed(skill, x="   Handed to the agent, changed.\n")
    p = lookup(r, skill)
    assert p.returncode == 3 and "template" in p.stdout, p.stdout


def test_a_role_line_in_a_step_2b_arm_is_the_one_read(repo):
    """The twin's spawn line moved into an arm (Phase 406): read there, or every security
    lookup refuses with no line for the role."""
    r, skill = repo
    line = '   Spawn one Agent with `model: "opus"`, `effort: "high"` <!-- sysop:role=security-gate --> here.\n'
    (skill / "SKILL.md").write_text(SKILL.replace(line, "<!-- sysop:arm=2b-x -->\n"), encoding="utf-8")
    (skill / "steps").mkdir()
    (skill / "steps" / "2b-x.md").write_text(line, encoding="utf-8")
    recorded(r, skill, gate="security")
    (skill / "steps" / "2b-x.md").write_text(line.replace('"opus"', '"sonnet"'), encoding="utf-8")
    p = lookup(r, skill, gate="security")
    assert p.returncode == 3 and "model" in p.stdout, p.stdout


@pytest.mark.parametrize("arm", ["2b-no-conventions", "2b-twin-spawn", "2b-leak"])
def test_each_shipped_step_2b_arm_is_in_the_shipped_cut(tmp_path, arm):
    """One edit per shipped arm moves the cut (Phase 406's round, lens B: only the equality
    with the test splice covered the shipped arms)."""
    skill = tmp_path / "review-close"
    shutil.copytree(CLOSE_DIR, skill)
    before = gate_verdict.step_2b(str(skill))
    step = skill / "steps" / f"{arm}.md"
    step.write_text(step.read_text(encoding="utf-8") + "x\n", encoding="utf-8")
    assert gate_verdict.step_2b(str(skill)) != before


def test_the_key_docstring_says_the_cut_reads_the_arms():
    """Phase 406's round (lens B, G03): reverting the row to "the core alone" survived."""
    doc = " ".join(gate_verdict.__doc__.split())
    assert ("with each arm marker in it replaced by its step file (Phase 406: the twin's spawn "
            "and two of the convention gate's hand-overs live there)") in doc


def test_a_fenced_marker_is_an_example_and_a_nested_arm_is_read(repo):
    """The cut follows the splice's rules (Phase 406's round, lens A): a fenced marker is not an
    arm, and an arm may sit in a subdirectory of `steps/`."""
    r, skill = repo
    _armed(skill)
    (skill / "SKILL.md").write_text(ARMED.replace("<!-- sysop:arm=2b-x -->",
        "```\n<!-- sysop:arm=example -->\n```\n\n<!-- sysop:arm=sub/x -->"), encoding="utf-8")
    (skill / "steps" / "sub").mkdir()
    (skill / "steps" / "sub" / "x.md").write_text("   Nested.\n", encoding="utf-8")
    recorded(r, skill)
    (skill / "steps" / "sub" / "x.md").write_text("   Nested, changed.\n", encoding="utf-8")
    p = lookup(r, skill)
    assert p.returncode == 3 and "template" in p.stdout, (p.stdout, p.stderr)


@pytest.mark.parametrize("name,want", [("2b-gone", "does not exist"), ("../escape", "not a step file's name"),
                                       ("sub/../x", "not a step file's name")])
def test_an_arm_the_cut_cannot_read_is_refused(repo, name, want):
    r, skill = repo
    (skill / "SKILL.md").write_text(ARMED.replace("sysop:arm=2b-x", f"sysop:arm={name}"), encoding="utf-8")
    p = lookup(r, skill)
    assert p.returncode == 2 and want in p.stderr, p.stderr


def test_a_skill_with_two_step_2b_headings_is_refused(repo):
    r, skill = repo
    (skill / "SKILL.md").write_text(SKILL + "\n### 2b. Again\n\nMore.\n", encoding="utf-8")
    p = lookup(r, skill)
    assert p.returncode == 2 and "2 `### 2b.` headings" in p.stderr


def test_a_skill_with_two_lines_for_one_role_is_refused(repo):
    r, skill = repo
    (skill / "SKILL.md").write_text(SKILL.replace("here.", "here.\n   `model: \"haiku\"`, `effort: \"low\"` "
                                                  "<!-- sysop:role=convention-gate -->"), encoding="utf-8")
    p = lookup(r, skill)
    assert p.returncode == 2 and "2 lines marked" in p.stderr


# ── the shipped skill ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("role", ["convention-gate", "security-gate"])
def test_the_shipped_step_2b_names_one_readable_spawn_line_per_role(role):
    """Reuse turns itself off quietly (exit 2, then a spawn) if the spawn line stops parsing,
    so the shipped text is held to it here."""
    section = gate_verdict.step_2b(str(CLOSE_DIR))
    got = gate_verdict.spawn_line(section, role)
    assert all(got), got


def test_the_shipped_cut_ends_at_step_2c():
    """The cut stops at the next `### ` line, fenced or not, so a fenced column-0 `### ` in
    Step 2b would end it early and leave the rest of the step out of the key. Since Phase 406
    the cut splices Step 2b's arms, so it is found in the spliced text."""
    section = gate_verdict.step_2b(str(CLOSE_DIR))
    text = text_of(CLOSE_DIR / "SKILL.md")
    after = text[text.index(section) + len(section):]
    assert after.startswith("### 2c. "), after[:80]


def test_the_skill_s_commands_name_the_script_s_gates_and_argument_order():
    text = text_of(CLOSE_DIR / "SKILL.md")
    cmds = re.findall(r"^\s*python3 sysop/scripts/gate_verdict\.py (.+)$", text, re.M)
    answers = [c for c in cmds if c.startswith("answered ")]
    assert answers == ['answered "<agent id>" "<agent id>"'], answers
    cmds = [c for c in cmds if c not in answers]
    assert len(cmds) == 4, cmds
    for c in cmds:
        sub, gate, target, default, skill, *rest = re.findall(r'"[^"]*"|\S+', c)
        assert sub in gate_verdict.COMMANDS and gate in gate_verdict.GATES, c
        assert (target, default, skill) == ('"<target>"', '"<default branch>"', '"${CLAUDE_SKILL_DIR}"'), c
        if sub == "record":
            assert rest[:3] == ['"<echoed SHA>"', '"<key>"', '"<agent id>"'], c
            rest = rest[3:]
        # No section names for either gate: the convention set is derived by the script (`Q-473`).
        assert rest == [], c


def test_both_lookups_come_before_anything_is_read_for_the_target():
    """Round 2, lens A: a lookup after step 1's reads left a move between them covered by no
    key, so the agent could review an older diff or rule set than the one recorded."""
    text = text_of(CLOSE_DIR / "SKILL.md")
    loop = text.index("**For each remaining target:**")
    conv = text.index("python3 sysop/scripts/gate_verdict.py lookup convention")
    assert loop < conv < text.index("1. **The set is every section the measurement below prints**", loop)
    sec = text.index("python3 sysop/scripts/gate_verdict.py lookup security")
    assert sec < text.index('python3 sysop/scripts/security_map_filter.py "<target>"')
    assert "A target whose lookup printed no `KEY:` is not recorded." in text


def test_the_shipped_skill_records_only_a_notes_free_approval():
    text = text_of(CLOSE_DIR / "SKILL.md")
    assert "**Record each `VERDICT: APPROVED` whose `NOTES:` is `none`**" in text
    assert "create no checkout and spawn no agent for this target" in text
    assert re.search(r"^Conventions: +<N checked, N reused, N skipped \(doc-only\)>", text, re.M)
    assert ("Tally `<N checked, N reused, N skipped (doc-only)>` for the `Conventions:` line, and "
            "`<N checked, N reused, N skipped (no map match)>` for the `Security map:` line") in text
    # Item 4's stop on a BLOCKED must not come before the record: a relaunch after one branch
    # blocked is the case this exists for (Phase 394's round, lens B).
    # Phase 482 (`Q-735`): the receipt check sits between this sentence and the record paragraph.
    assert "first check the answering models and receipts and record the approvals as the four paragraphs below say, then list every violation" in text
    assert "A `REUSE` verdict is not that case" in text


# ── which model answered (Phase 562, `Q-825`) ──────────────────────────────────────────

ARN = "arn:aws:bedrock:us-east-1:123456789012:inference-profile/us.anthropic.claude-sonnet-5-6-v1:0"


def block(to, model=SONNET, iterations=()) -> dict:
    """A response whose only sign of the second model is the content block the API puts at the handover."""
    row = wrote(model, iterations=list(iterations))
    row["message"]["content"].insert(0, {"type": "fallback", "from": {"model": SONNET}, "to": to})
    return row


USER = {"type": "user", "isSidechain": True, "message": {"role": "user", "content": "go on"}}


def fell(to, asked=SONNET) -> list:
    """The usage entries of a response the API finished on another model (its server-side fallback)."""
    return [{"type": "message", "model": asked}, {"type": "fallback_message", "model": to}]


# The one takeover on record: the refused message names the first model, then the second is told
# who it is and writes the rest.
TAKEN_OVER = [told(SONNET), wrote(SONNET, "{sha}"), wrote(SONNET, "", stop="refusal"), told(OLDER),
              wrote(OLDER, "VERDICT: APPROVED")]


@pytest.mark.parametrize("rows,line", [
    ([told(SONNET), wrote(SONNET)], f"ANSWERED: {AGENT} by {SONNET}"),
    ([told(SONNET), wrote(SONNET, iterations=advice())], f"ANSWERED: {AGENT} by {SONNET}, advised by {ADVISOR}"),
    # Two answers from one advisor name it once; a call with no answer leaves no such entry.
    ([wrote(OPUS, iterations=advice()), wrote(OPUS, iterations=advice())],
     f"ANSWERED: {AGENT} by {OPUS}, advised by {ADVISOR}"),
    ([wrote(OPUS, iterations=[{"type": "message", "model": OPUS}])], f"ANSWERED: {AGENT} by {OPUS}"),
    # A gateway can spell the told identity and the answering id differently: not a takeover.
    ([told("us.anthropic.claude-sonnet-5-6-v1:0"), wrote(SONNET)], f"ANSWERED: {AGENT} by {SONNET}"),
    # Claude Code's own message carries no model's name.
    ([wrote(SONNET), wrote("<synthetic>")], f"ANSWERED: {AGENT} by {SONNET}"),
    # The id forms of Vertex, a Bedrock profile and a long-context model.
    ([wrote("claude-sonnet-5-6@20261201")], f"ANSWERED: {AGENT} by claude-sonnet-5-6@20261201"),
    ([wrote(ARN)], f"ANSWERED: {AGENT} by {ARN}"),
    ([wrote("claude-opus-5-6[1m]")], f"ANSWERED: {AGENT} by claude-opus-5-6[1m]"),
    ([{"type": "assistant", "message": {"model": SONNET}}], f"ANSWERED: {AGENT} by {SONNET}"),  # no usage
    ([told(SONNET), USER, wrote(SONNET), USER], f"ANSWERED: {AGENT} by {SONNET}"),
    (b"\n" + json.dumps(wrote(SONNET)).encode(), f"ANSWERED: {AGENT} by {SONNET}"),
])
def test_one_model_s_review_is_named_with_its_advisors(repo, rows, line):
    r, _ = repo
    transcript(r, rows)
    p = answered(r, AGENT)
    assert (p.returncode, p.stdout, p.stderr) == (0, line + "\n", "")


@pytest.mark.parametrize("rows,by", [
    (TAKEN_OVER, (SONNET, OLDER)),
    ([wrote(SONNET), wrote(OLDER)], (SONNET, OLDER)),
    # The first model never wrote a message: only the two identities show it.
    ([told(SONNET), told(OLDER), wrote(OLDER)], (SONNET, OLDER)),
    # The first model coming back does not undo the takeover.
    ([wrote(SONNET), wrote(OLDER), wrote(SONNET)], (SONNET, OLDER)),
    ([wrote(SONNET), wrote(OLDER), wrote(OPUS)], (SONNET, f"{OLDER}, {OPUS}")),
    # The handover's block alone, with the usage entries empty.
    ([told(SONNET), USER, block({"model": OLDER})], (SONNET, OLDER)),
    # A mark that names no model is still a takeover, and an odd advisor entry before one hides nothing.
    ([wrote(SONNET, iterations=[{"type": "fallback_message"}])], (SONNET, "a model its transcript does not name")),
    ([block(None)], (SONNET, "a model its transcript does not name")),
    ([wrote(SONNET, iterations=advice(None) + fell(OLDER))], (SONNET, OLDER)),
    # Nor does a usage field of another type, on the row that shows it.
    ([{**block({"model": OLDER}), "message": {**block({"model": OLDER})["message"], "usage": 7}}], (SONNET, OLDER)),
    ([wrote(SONNET), wrote(OLDER, iterations=7)], (SONNET, OLDER)),
    ([wrote(SONNET, iterations=advice() + fell(OLDER) + advice())], (SONNET, OLDER)),
    # Only the usage entry names the first model, and a third one that wrote is named too.
    ([wrote(OLDER, iterations=fell(OLDER))], (SONNET, OLDER)),
    ([wrote(SONNET), wrote(OLDER, iterations=fell(OLDER)), wrote(OPUS)], (SONNET, f"{OLDER}, {OPUS}")),
    # Claude Code's own message between the two ends nothing.
    ([wrote(SONNET), wrote("<synthetic>"), wrote(OLDER)], (SONNET, OLDER)),
    # One response finished by another model: a stream's message still names the first.
    ([told(SONNET), wrote(SONNET, iterations=fell(OLDER))], (SONNET, OLDER)),
    # Every message names the second model, and only the usage entry says it was a fallback.
    ([told(SONNET), wrote(OLDER, iterations=fell(OLDER)), wrote(OLDER, iterations=fell(OLDER)[1:])], (SONNET, OLDER)),
    # A row that cannot be read does not hide a takeover the others show, before it or after.
    ([wrote(SONNET), wrote(OLDER), wrote("a b")], (SONNET, OLDER)),
    ([wrote(SONNET), {"type": "assistant"}, wrote(OLDER)], (SONNET, OLDER)),
])
def test_a_review_another_model_took_over_exits_4_and_is_not_recorded(repo, rows, by):
    r, skill = repo
    sha = git(r, "rev-parse", "feat")
    rows = json.loads(json.dumps(rows).replace("{sha}", sha))
    p = record(r, skill, rows=[*rows, {"type": "user", "echo": sha}])
    want = f"{AGENT} started on {by[0]} and was taken over by {by[1]}"
    assert p.returncode == 2 and want in p.stderr, p.stderr
    assert lookup(r, skill).returncode == 3
    p = answered(r, AGENT)
    assert p.returncode == 4 and p.stdout == f"FALLBACK: {want}\n"


def test_a_fallback_whose_first_model_nothing_names_is_still_one(repo):
    r, _ = repo
    transcript(r, [wrote(OLDER, iterations=fell(OLDER)[1:])])
    p = answered(r, AGENT)
    assert (p.returncode, p.stdout) == (4, f"FALLBACK: {AGENT} was taken over by {OLDER}\n")


def test_an_advised_takeover_is_refused_by_record(repo):
    """The one takeover on record was advised too."""
    r, skill = repo
    sha = git(r, "rev-parse", "feat")
    p = record(r, skill, rows=[wrote(SONNET, sha, iterations=advice()), wrote(OLDER)])
    assert p.returncode == 2 and "was taken over by" in p.stderr, p.stderr


def test_an_error_with_bytes_no_locale_reads_is_not_a_traceback(repo):
    r, skill = repo
    p = subprocess.run([sys.executable, str(SCRIPT), "lookup", "convention", b"\xff", "main", str(skill)], cwd=r,
                       capture_output=True, env=GIT_ENV)
    assert p.returncode == 2 and b"Traceback" not in p.stderr, p.stderr


def test_a_cut_off_last_line_does_not_hide_a_takeover(repo):
    r, _ = repo
    transcript(r, b"".join(json.dumps(x).encode() + b"\n" for x in (wrote(SONNET), wrote(OLDER))) + b'{"type":"assis')
    assert answered(r, AGENT).returncode == 4


@pytest.mark.parametrize("shape", ["directory", "unreadable"])
def test_a_transcript_that_is_not_a_readable_file_is_unreadable(repo, shape):
    r, _ = repo
    f = transcript(r, [wrote(SONNET)])
    if shape == "directory":
        f.unlink()
        f.mkdir()
    else:
        f.chmod(0)
        if os.access(f, os.R_OK):
            pytest.skip("this user reads a file with no permissions")
    p = answered(r, AGENT)
    assert p.returncode == 0 and p.stdout.startswith("UNREADABLE: ") and p.stderr == "", (p.stdout, p.stderr)


def test_a_linked_project_directory_is_not_a_second_transcript(repo):
    r, _ = repo
    transcript(r, [wrote(SONNET)])
    (config_dir(r) / "projects" / "-linked").symlink_to(config_dir(r) / "projects" / "-some-project")
    assert answered(r, AGENT).stdout == f"ANSWERED: {AGENT} by {SONNET}\n"


@pytest.mark.parametrize("locale", [{"PYTHONIOENCODING": "ascii"}, {"LC_ALL": "en_US.ISO8859-1"}])
def test_a_locale_with_no_em_dash_still_reads_every_agent(repo, locale):
    """The crash exited 1 at the first `UNREADABLE:` line, and a later takeover was never printed."""
    r, _ = repo
    transcript(r, [wrote(SONNET), wrote(OLDER)])
    p = subprocess.run([sys.executable, str(SCRIPT), "answered", "gone", AGENT], cwd=r, capture_output=True,
                       env={**GIT_ENV, **locale, "CLAUDE_CONFIG_DIR": str(config_dir(r))})
    assert p.returncode == 4 and p.stderr == b"", p.stderr
    assert [ln.split()[0] for ln in p.stdout.decode("utf-8").splitlines()] == ["UNREADABLE:", "FALLBACK:"]


def test_an_empty_config_variable_or_a_newline_in_it_prints_one_line(repo):
    r, _ = repo
    home = r.parent / "home"
    home.mkdir()
    p = run(r, "answered", AGENT, env={**GIT_ENV, "CLAUDE_CONFIG_DIR": "", "HOME": str(home)})
    assert p.returncode == 0 and str(home / ".claude" / "projects") in p.stdout
    p = run(r, "answered", AGENT, env={**GIT_ENV, "CLAUDE_CONFIG_DIR": f"{home}/a\nFALLBACK: b"})
    assert p.returncode == 0 and p.stdout.count("\n") == 1


DEEP = b'{"type":"assistant","message":' + b"[" * 200000 + b"]" * 200000 + b"}"


@pytest.mark.parametrize("rows", [
    b"", b"not json\n", b"[1]\n", b"\xff\xfe\n", DEEP,
    [told(SONNET)],                                    # told, and never wrote
    [wrote("<synthetic>")],
    [wrote(None)], [wrote(7)], [wrote("a b")], [wrote("x\nRECORDED feat")], [wrote("")],
    [{"type": "assistant"}], [{"type": "assistant", "message": "text"}],
    [wrote(SONNET), {"type": "attachment", "attachment": {"type": "model"}}],
    [wrote(SONNET, iterations=[{"type": "advisor_message"}])],
    [wrote(SONNET, iterations=["advisor_message"])],
    [wrote(SONNET, iterations=7)],
    [{"type": "assistant", "message": {"model": SONNET, "usage": "x"}}],
    json.dumps(wrote(SONNET)).encode() + b'\n{"type": "assistant", "mess',  # cut short
])
def test_a_transcript_it_cannot_read_keeps_the_verdict_and_records_nothing(repo, rows):
    """Wade, 2026-12-23: the verdict counts for this close (exit 0) and is never reused."""
    r, skill = repo
    p = record(r, skill, rows=rows)
    assert p.returncode == 2 and "could not be read" in p.stderr and "Traceback" not in p.stderr, p.stderr
    assert lookup(r, skill).returncode == 3
    p = answered(r, AGENT)
    assert p.returncode == 0 and p.stderr == "", p.stderr
    assert p.stdout.startswith(f"UNREADABLE: {AGENT} — ") and p.stdout.count("\n") == 1, p.stdout


@pytest.mark.parametrize("agent", ["a*", "../s1/subagents/agent-x", "a[0]", "x\ny", "é"])
def test_an_id_that_names_no_file_is_unreadable_and_matches_nothing(repo, agent):
    r, _ = repo
    transcript(r, [wrote(SONNET)])
    p = answered(r, agent)
    assert p.returncode == 0 and p.stdout.startswith("UNREADABLE: ") and p.stdout.count("\n") == 1, p.stdout


def test_no_transcript_or_two_for_one_id_is_unreadable(repo):
    r, _ = repo
    p = answered(r, AGENT)
    assert p.returncode == 0 and "0 transcripts are named for it" in p.stdout
    transcript(r, [wrote(SONNET)])
    assert answered(r, AGENT).stdout.startswith("ANSWERED: ")
    transcript(r, [wrote(OLDER)], session="s2")
    p = answered(r, AGENT)
    assert p.returncode == 0 and "2 transcripts are named for it" in p.stdout


def test_a_nested_transcript_is_found(repo):
    r, _ = repo
    f = transcript(r, [wrote(SONNET)])
    (f.parent / "deeper").mkdir()
    f.rename(f.parent / "deeper" / f.name)
    assert answered(r, AGENT).stdout == f"ANSWERED: {AGENT} by {SONNET}\n"


def test_the_default_config_directory_is_the_home_one(repo):
    r, _ = repo
    transcript(r, [wrote(SONNET)])
    home = r.parent / "home"
    home.mkdir()
    config_dir(r).rename(home / ".claude")
    env = {k: v for k, v in GIT_ENV.items() if k != "CLAUDE_CONFIG_DIR"}
    p = run(r, "answered", AGENT, env={**env, "HOME": str(home)})
    assert p.stdout == f"ANSWERED: {AGENT} by {SONNET}\n"


@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (1, 0, 2)])
def test_one_takeover_among_several_agents_exits_4_wherever_it_is(repo, order):
    r, _ = repo
    ids = ["a1", "a2", "a3"]
    transcript(r, [wrote(SONNET)], agent="a1")
    transcript(r, [wrote(SONNET), wrote(OLDER)], agent="a2")
    p = answered(r, *(ids[i] for i in order))
    words = {"a1": "ANSWERED:", "a2": "FALLBACK:", "a3": "UNREADABLE:"}
    assert p.returncode == 4
    assert [ln.split()[:2] for ln in p.stdout.splitlines()] == [[words[ids[i]], ids[i]] for i in order]


def test_record_refuses_the_id_of_an_agent_that_never_named_the_commit(repo):
    r, skill = repo
    p = record(r, skill, rows=[wrote(SONNET, "0" * 40)])
    assert p.returncode == 2 and "never names" in p.stderr
    assert lookup(r, skill).returncode == 3


def test_a_reused_advised_verdict_still_names_its_advisor(repo):
    r, skill = repo
    tip = git(r, "rev-parse", "feat")
    recorded(r, skill, rows=[wrote(SONNET, tip, iterations=advice()), wrote(SONNET, iterations=advice(OPUS))])
    p = lookup(r, skill)
    assert p.returncode == 0
    assert p.stdout.endswith(f", answered by {SONNET}, advised by {ADVISOR}, {OPUS}\n"), p.stdout


@pytest.mark.parametrize("field,value", [
    ("answered_by", None), ("answered_by", "x\nREUSE"), ("answered_by", "DROP"),
    ("advised_by", "DROP"), ("advised_by", "claude"), ("advised_by", [None]), ("advised_by", ["a b"]),
])
def test_a_record_that_does_not_name_its_model_is_a_miss(repo, field, value):
    """`DROP` is a record from before Phase 562: its answering model is unknown, so it is not reused."""
    r, skill = repo
    recorded(r, skill)
    (f,) = (r / "sysop" / "runtime" / "gate-verdicts").glob("convention-*.json")
    rec = json.loads(f.read_text(encoding="utf-8"))
    if value == "DROP":
        del rec[field]
    else:
        rec[field] = value
    f.write_text(json.dumps(rec), encoding="utf-8")
    p = lookup(r, skill)
    assert p.returncode == 3 and "could not be read" in p.stdout and "\nKEY: " in p.stdout


@pytest.mark.parametrize("env,name", [({"SYSOP_CODEX_LIFECYCLE": "1"}, "Codex"),
                                      ({"SYSOP_AGY_LIFECYCLE": "1"}, "Antigravity")])
@pytest.mark.parametrize("agents", [(), (AGENT,)])
def test_another_harness_is_not_checked(repo, env, name, agents):
    r, _ = repo
    transcript(r, [wrote(SONNET), wrote(OLDER)])
    p = answered(r, *agents, env={**GIT_ENV, **env})
    assert p.returncode == 0 and p.stdout.startswith(f"NOT CHECKED: {name} ")


def test_the_step_checks_the_model_before_anything_acts_on_a_verdict():
    text = text_of(CLOSE_DIR / "SKILL.md")
    item = text[text.index("4. Collect all verdicts"):text.index("5. **Record outcomes for Step 8.**")]
    check = item.index("gate_verdict.py answered")
    assert check < item.index("review_pins.py receipt") < item.index("gate_verdict.py record")
    assert "spawn that reviewer once more now" in item and "A second `FALLBACK:` is not re-run" in item
    # The re-run needs checkouts, which the HARD RULE's `clean` removes.
    assert text.index("gate_verdict.py answered") < text.index("python3 sysop/scripts/review_pins.py clean")


def test_the_fix_re_check_is_checked_too():
    step = (CLOSE_DIR / "steps" / "4a-fix.md").read_text(encoding="utf-8")
    # Before `clean`: a re-run spawned after it would leave a checkout nothing removes.
    assert "and record its worktree, check which model answered, and check its receipts as above; its verdict replaces the first" in step
    assert (step.index("spawn an Agent with") < step.index("gate_verdict.py answered")
            < step.index("review_pins.py clean") < step.index("5. **Act on the verdict.**"))
    drops = next(ln for ln in step.splitlines() if ln.startswith("5. **Act on the verdict.**"))
    assert "a second `FALLBACK:`" in drops


def test_the_report_names_what_the_check_found():
    """Wade, 2026-12-23: the record and the report both name the advisor."""
    text = text_of(CLOSE_DIR / "SKILL.md")
    item = text[text.index("5. **Record outcomes for Step 8.**"):]
    item = item[:item.index("\n")]
    for part in ("; N advised by <model>", "; N answering model unreadable", "; N re-run`", "; N naming no commit"):
        assert part in item, part
    assert re.search(r"^Conventions: .*<each addition step 5 makes to the tally>", text, re.M)
    assert re.search(r"^Security map: .*<the same additions>", text, re.M)
    assert "what `answered` and any `REUSE` line said" in item
    assert re.search(r"^2b BLOCKED: .*any advisor of its re-check", text, re.M)


def test_a_prepare_writes_the_answers_its_resume_reports():
    step = (CLOSE_DIR / "steps" / "prepare-resume.md").read_text(encoding="utf-8")
    assert step.count("`NOTES:` and `answered` lines") == 2, "a branch's STATE file, and close.md for the group"
    assert "keeps its recorded verdict, `NOTES:`, `answered` lines, tally and report" in step


def test_a_reviewer_with_no_verdict_is_re_run_before_a_prepare_or_a_resume_stops():
    """Wade, 2026-12-23: unattended, a second no verdict stops the run, where a second takeover
    holds the branch."""
    for name, does in (("prepare-resume", "halts the prepare (item 4)"), ("request-review-land", "parks the close early")):
        step = (CLOSE_DIR / "steps" / f"{name}.md").read_text(encoding="utf-8")
        assert f"reviewer whose re-run is no verdict (step 4), and is not void, {does}, with its last output as the reason." in step, name


def _no_verdict() -> str:
    text = text_of(CLOSE_DIR / "SKILL.md")
    item = text[text.index("4. Collect all verdicts"):text.index("5. **Record outcomes for Step 8.**")]
    paras = [p for p in item.split("\n\n") if p.strip().startswith("**Then read each reply not discarded or void above")]
    assert len(paras) == 1
    # After the model check, whose discard it reads, and before the receipt and the record.
    assert (item.index("gate_verdict.py answered") < item.index(paras[0])
            < item.index("review_pins.py receipt") < item.index("gate_verdict.py record"))
    return paras[0]


def test_what_is_no_verdict():
    para = _no_verdict()
    assert "a `BLOCKED` one too" in para, "`record` never sees a BLOCKED, so its echo check cannot stand in"
    assert "It is **no verdict** when it has no `VERDICT: APPROVED` or `VERDICT: BLOCKED` line, or when the commit it gives for its pinned checkout is not the `PIN=`" in para
    # 3 of 81 real replies put the commit lower down or left it out, and 3 cite another commit.
    assert "That commit can stand anywhere in the reply, or be shortened; a commit alone on the first line is it, and other commits it cites do not count." in para
    assert "A verdict that names no commit for its checkout counts, and is not recorded." in para


def test_a_reviewer_is_re_run_once_whichever_the_reason():
    para = _no_verdict()
    assert "Discard it and spawn that reviewer once more, as for a `FALLBACK:`." in para
    assert "**A reviewer is re-run once, whichever the reason**: a `FALLBACK:` on its re-run is a second one." in para
    assert "A re-run that is no verdict stops the run under `--prepare` or `--unattended`, as the flag's step file says, once the other approvals are recorded and the HARD RULE's checks below have run; otherwise it is a void verdict" in para
    assert "`no VERDICT: line` or `read <sha>, not <PIN>`" in para, "the void path reports a printed line, and no script prints one here"


def test_a_verdict_that_names_no_commit_is_kept_out_of_the_record_step_too():
    """`record` cannot refuse it when the runner fills in the `PIN=`: the prompt, and so the
    agent's transcript, already holds that commit."""
    text = text_of(CLOSE_DIR / "SKILL.md")
    assert "unless it was reused, void, no verdict or named no commit, with the commit its agent gave for its checkout, in full," in text


def test_the_fix_arms_re_check_reads_the_reply_too():
    """Its list of what the re-check runs once left the reply check out, so an approval read at
    the wrong commit went on."""
    step = (CLOSE_DIR / "steps" / "2b-fix.md").read_text(encoding="utf-8")
    assert "step 4's model check, reply check and receipts" in step
    assert "Anything else (a `VERDICT: BLOCKED` or a void verdict) brings the target back to this arm" in step


@pytest.mark.parametrize("name", ["codex", "agy"])
def test_a_harness_whose_command_refuses_the_reply_says_it_halts(name):
    text = (CLOSE_DIR.parent / "_shared" / f"{name}-lifecycle.md").read_text(encoding="utf-8")
    assert "A missing reviewer verdict halts Step 2b, in place of step 4's re-run" in " ".join(text.split())


def test_a_reply_that_is_no_verdict_gets_no_receipt_check():
    """A receipt `MISMATCH:` on it would make it void, which holds one branch where a second no
    verdict stops an unattended run."""
    text = text_of(CLOSE_DIR / "SKILL.md")
    assert "For every agent whose reply was not discarded, void or no verdict above, that returned a `VERDICT:` line and was handed a copy by path" in text


def test_the_tally_can_count_a_re_run_and_an_unnamed_commit():
    """Item 5 counts what stands beside the `answered` lines, which a prepare's STATE keeps."""
    assert "Write `RE-RUN: <reason>` or `NO COMMIT NAMED` beside that agent's `answered` line." in _no_verdict()
    text = text_of(CLOSE_DIR / "SKILL.md")
    item = text[text.index("5. **Record outcomes for Step 8.**"):]
    assert "said of its verdicts, leaving out a zero: `; N advised by" in item[:item.index("\n")]
    assert "`; N advised by <model>` (only where a line says `advised by`), " in item[:item.index("\n")]


def test_every_step_that_spawns_a_gate_role_is_known_to_this_check():
    """A new spawn site needs the check too. The first two collect in Step 2b item 4."""
    sites = {p.relative_to(CLOSE_DIR).as_posix(): n for p in CLOSE_DIR.rglob("*.md")
             if (n := len(re.findall(r"<!-- sysop:role=(?:convention|security)-gate -->", p.read_text(encoding="utf-8"))))}
    assert sites == {"SKILL.md": 1, "steps/2b-twin-spawn.md": 1, "steps/4a-fix.md": 1}
