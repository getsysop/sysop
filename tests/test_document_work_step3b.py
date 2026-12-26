"""`/document-work` Step 3b and the script it runs, `follow_up_check.py` (Phase 567, `Q-828`).

The step was a 137-line heredoc under a six-item algorithm. In BeanRider's transcripts 13
sessions piped in a check of their own (`tools/phase567_census.py`), most without the hold guard
or the whitelists. So two things are held here: what the script
decides, by running it, and that the step gives a runner one line to run, what each exit means,
and no algorithm to rewrite it from. The unreadable-input exits are in
`test_strict_decode_heredocs.py` and `test_yaml_parse_failures.py`; the doc a close is holding is
in `test_pending_doc_hold.py`; the invocation line is in `test_former_heredoc_scripts.py`.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _reversal import slice_between  # noqa: E402
from skill_runner_text import text_of  # noqa: E402
from test_fix_in_branch_tier import _anchor_count, _pin_hash, _pin_norm, _pin_span  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "core/companion/scripts/follow_up_check.py"
SKILL = REPO / "core/skills/document-work/SKILL.md"

INDEX = """schema_version: 2
tasks:
  - id: FEAT-MAIN
    status: in_progress
    whitelist: [FEAT-VENDOR]
  - id: FEAT-OTHER
    status: open
    whitelist: [FEAT-ELSEWHERE]
"""


def _check(tmp_path: Path, body: str, frontmatter: str = "roadmap_ids: [FEAT-MAIN]\n",
           index: "str | None" = INDEX, args: tuple = ()) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    subprocess.run(["git", "init", "-q", "-b", "feat/x"], cwd=tmp_path, check=True, env=env)
    if index is not None:
        (tmp_path / "tasks").mkdir()
        (tmp_path / "tasks/index.yml").write_text(index, encoding="utf-8")
    pd = tmp_path / "sysop/runtime/pending-docs"
    pd.mkdir(parents=True)
    (pd / "feat-x.md").write_text(f'---\nbranch: "feat/x"\n{frontmatter}---\n{body}', encoding="utf-8")
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=tmp_path, capture_output=True,
                          text=True, env=env)


def test_an_unfiled_id_blocks_and_is_named_with_its_body_line(tmp_path):
    r = _check(tmp_path, "Intro.\n\nFiled as FEAT-LOST, and FEAT-OTHER.\nFEAT-LOST again; FEAT-GONE.\n")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert r.stdout.startswith("/document-work: blocked."), r.stdout
    assert re.findall(r"^  - (\S+) \(line (\d+) of", r.stdout, re.M) == [("FEAT-LOST", "3"), ("FEAT-GONE", "4")]


@pytest.mark.parametrize("body,frontmatter,named", [
    ("See FEAT-OTHER.\n", "roadmap_ids: [FEAT-MAIN]\n", 1),                         # filed
    ("See FEAT-NEW.\n", "roadmap_ids: [FEAT-NEW]\n", 1),                            # the doc's own
    ("See FEAT-NEW.\n", "roadmap_ids: []\nwhitelist: [FEAT-NEW]\n", 1),             # the doc's list
    ("See FEAT-VENDOR.\n", "roadmap_ids: [FEAT-MAIN]\n", 1),                        # the parent's list
    ("See BUG-FIRST.\n", "roadmap_ids: [FEAT-MAIN]\n", 0),                          # no such prefix filed
    ("See FEAT-9, FEAT-LOST_X and feat-lost.\n", "roadmap_ids: [FEAT-MAIN]\n", 0),  # shapes the step says are unseen
    ("See FEAT-OTHER.\n", "roadmap_ids:\nwhitelist:\n", 1),                         # blank lists
])
def test_what_passes(tmp_path, body, frontmatter, named):
    r = _check(tmp_path, body, frontmatter)
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert r.stdout == f"Follow-up check: {named} task IDs named, all resolved\n"


def test_every_filed_prefix_is_scanned_and_the_message_says_what_to_file(tmp_path):
    r = _check(tmp_path, "FEAT-LOST, TECH-LOST.\n", index=INDEX + "  - id: TECH-OTHER\n    status: open\n")
    assert r.returncode == 1 and "  - FEAT-LOST (" in r.stdout and "  - TECH-LOST (" in r.stdout, r.stdout
    assert "tasks/index.yml + tasks/open/<TASK-ID>.md" in r.stdout, r.stdout


def test_no_pyyaml_is_exit_2_not_an_unfiled_id(tmp_path):
    """Six of the 13 field runs met this first; at exit 1 a runner would go looking for stubs."""
    blocker = tmp_path / "blocker"
    blocker.mkdir()
    (blocker / "yaml.py").write_text("raise ImportError('blocked')\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["PYTHONPATH"] = str(blocker)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True, env=env)
    r = subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp_path, capture_output=True, text=True, env=env)
    assert r.returncode == 2 and r.stdout == "" and "PyYAML" in r.stderr, (r.returncode, r.stdout, r.stderr)


def test_another_tasks_whitelist_does_not_count(tmp_path):
    r = _check(tmp_path, "See FEAT-ELSEWHERE.\n")
    assert r.returncode == 1 and "  - FEAT-ELSEWHERE (line 1 of" in r.stdout, (r.stdout, r.stderr)


def test_an_id_in_the_summary_alone_is_not_scanned(tmp_path):
    """Only the body is, as the step says. A widened scan would be a decision, not a drift."""
    r = _check(tmp_path, "Nothing.\n", 'roadmap_ids: [FEAT-MAIN]\nsummary: "filed FEAT-LOST"\n')
    assert r.returncode == 0 and "0 task IDs named" in r.stdout, (r.stdout, r.stderr)


@pytest.mark.parametrize("index,says", [
    (None, "Follow-up check: skipped (no tasks/index.yml)\n"),
    ("tasks: []\n", "Follow-up check: 0 task IDs named (no prefixes in tasks/index.yml)\n"),
])
def test_nothing_to_check_is_exit_0_and_says_so(tmp_path, index, says):
    r = _check(tmp_path, "Filed as FEAT-LOST.\n", index=index)
    assert (r.returncode, r.stdout) == (0, says), r.stderr


def test_an_argument_is_refused_not_ignored(tmp_path):
    """A runner that passes the doc it means would otherwise read a verdict on another one."""
    r = _check(tmp_path, "Nothing.\n", args=("sysop/runtime/pending-docs/other.md",))
    assert r.returncode == 2 and r.stdout == "" and "takes no arguments" in r.stderr, (r.stdout, r.stderr)


# ── The step's text ──────────────────────────────────────────────────────────────────────────

SPAN = ("From the root of the checkout whose pending doc you just wrote", "**Quote every `title:` you write**")
PIN = "54502c055107aefe"  # Phase 567 (`Q-828`): one line to run, each exit, and never a check of one's own


def _step() -> str:
    text = text_of(SKILL)
    return text[text.index("## Step 3b: Follow-up Task Stub Check (HARD FAIL)"):text.index("## Step 4: ")]


def test_the_step_carries_one_command_and_no_program_to_copy():
    step = _step()
    fences = re.findall(r"^```\w*\n(.*?)^```", step, re.M | re.S)
    assert fences == ["python3 sysop/scripts/follow_up_check.py\n"], fences
    for gone in ("Algorithm", "Reference implementation", "safe_load", "python3 -", r"\b(?:"):
        assert gone not in step, f"Step 3b gives a runner something to rewrite the check from: {gone!r}"


def test_a_block_ends_a_non_interactive_run_as_the_caller_expects():
    """`/auto-build` reads a block as a failed run and does not retry, so the step may not file
    the stub itself there. The round found the first build telling it to."""
    text = text_of(SKILL)
    assert "**Under `--non-interactive`, end the run as failed with those lines as the error**" in _step()
    assert "runs in both modes. Under this flag a block ends the run as failed." in text
    caller = text_of(REPO / "core/skills/auto-build/SKILL.md")
    assert "(e.g., Step 3b hard-fail on an unfiled follow-up ID), treat it as the existing Step 7 failure path: do not retry" in caller


def test_the_skill_asks_for_no_stdin_python_rule():
    assert "Bash(python3 -:*)" not in text_of(SKILL), "/document-work has no heredoc left to need it"
    assert "This step stops when one of them was never filed" in _step()


def test_the_decided_text_is_pinned():
    text = text_of(SKILL)
    assert _anchor_count(text, SPAN[0]) == 1
    span = slice_between(text, *SPAN, "step 3b")
    span = _pin_span(SKILL, text, text.index(span), span)
    assert len(_pin_norm(span)) > 1000, "the pinned span is nearly empty"
    assert _pin_hash(span) == PIN, (
        f"Step 3b's exits changed (hash {_pin_hash(span)}, pinned {PIN}). If the edit is "
        "deliberate, move the pin in the same commit.")
