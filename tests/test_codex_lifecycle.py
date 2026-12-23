"""Codex preview coverage at the installed CLI boundaries."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

import pytest

from test_install_codex_links import (
    INSTALL_SH, _agents_in_lock, _commit_all, _consumer, _git, _install, _install_ok, _lock,
)

SOURCE = Path(__file__).resolve().parents[1] / "core/companion/scripts"
LIFECYCLE = {"next-task", "claim-task", "document-work", "review-close"}
REVIEW = {"codebase-review", "security-audit"}


def _linked_skills(target):
    return {Path(name).name for name in _agents_in_lock(target)}


@pytest.mark.parametrize("recovery", ["--adopt", "--force"])
@pytest.mark.parametrize("disable", ["--no-codex-lifecycle", "--no-codex-links"])
def test_recover_lifecycle_choice_then_opt_out(tmp_path, recovery, disable):
    target = _consumer(tmp_path)
    _install_ok(target, "--codex-lifecycle")
    _commit_all(target)
    lock = target / ".claude/sysop.lock"
    if recovery == "--adopt":
        lock.unlink()
    else:
        lock.write_text("{not json")
    _commit_all(target)
    # The review-link suite's helper opts in when the lock is missing. Here
    # the installer must make both decisions without a flag.
    recovered = subprocess.run(["bash", str(INSTALL_SH), str(target), "--packs", "", "--yes", recovery],
                               text=True, capture_output=True)
    assert recovered.returncode == 0, recovered.stdout + recovered.stderr
    assert _lock(target)["codex_lifecycle"] is True
    assert _linked_skills(target) == REVIEW | LIFECYCLE
    assert "a Sysop lifecycle link is present" in recovered.stdout
    _commit_all(target)
    _install_ok(target, "--update")
    assert _linked_skills(target) == REVIEW | LIFECYCLE

    # A replacement may even resolve to the same skill. Its raw target is
    # the consumer's and the old lock still lists it when the opt-out runs.
    entry = target / ".agents/skills/next-task"
    entry.unlink()
    if recovery == "--force":
        entry.mkdir()
        (entry / "mine").write_text("consumer skill")
    else:
        entry.symlink_to("../../.claude/skills/./next-task")
    _commit_all(target)
    _install_ok(target, "--update", disable)
    assert _linked_skills(target) == (REVIEW if disable == "--no-codex-lifecycle" else set())
    for name in LIFECYCLE - {"next-task"}:
        assert not os.path.lexists(entry.parent / name)
    if recovery == "--force":
        assert (entry / "mine").read_text() == "consumer skill"
    else:
        assert os.readlink(entry) == "../../.claude/skills/./next-task"


def test_recovery_preserves_consumer_skill_beside_one_sysop_link(tmp_path):
    target = _consumer(tmp_path)
    _install_ok(target, "--codex-lifecycle")
    skills = target / ".agents/skills"
    entry = skills / "next-task"
    entry.unlink()
    entry.mkdir()
    (entry / "mine").write_text("my skill")
    (skills / "claim-task").unlink()
    (skills / "document-work").unlink()
    lock = target / ".claude/sysop.lock"
    lock.write_text("{not json")
    _commit_all(target)

    # A re-install detects the one surviving lifecycle link and preflights
    # every selected link before overwriting anything, even with --force.
    collision = _install(target, "--force")
    assert collision.returncode == 1 and "next-task already exists" in collision.stderr
    assert lock.read_text() == "{not json"
    lock.unlink()
    _commit_all(target)
    _install_ok(target, "--adopt")
    assert _lock(target)["codex_lifecycle"] is True
    assert "next-task" not in _linked_skills(target)
    _install_ok(target, "--update", "--no-codex-lifecycle")
    assert (entry / "mine").read_text() == "my skill"
    assert not os.path.lexists(skills / "review-close")


def _assert_links_on_disk(target, names):
    for name in LIFECYCLE | REVIEW:
        path = target / ".agents/skills" / name
        if name in names:
            assert os.readlink(path) == f"../../.claude/skills/{name}"
        else:
            assert not os.path.lexists(path)


def _plain_install(target, *args):
    result = subprocess.run(["bash", str(INSTALL_SH), str(target), "--packs", "", "--yes", *args],
                            text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    return result


@pytest.mark.parametrize("lock_state", ["malformed", "absent"])
def test_loop_removes_lifecycle_links_without_readable_lock(tmp_path, lock_state):
    target = _consumer(tmp_path)
    if lock_state == "malformed":
        _plain_install(target, "--mode", "full", "--codex-lifecycle")
        _commit_all(target)
        (target / ".claude/sysop.lock").write_text("{nope")
    else:
        (target / "README.md").unlink()
        skills = target / ".agents/skills"
        skills.mkdir(parents=True)
        for name in LIFECYCLE:
            (skills / name).symlink_to(f"../../.claude/skills/{name}")
    _commit_all(target)

    loop = _plain_install(target, "--mode", "loop")
    assert "a Sysop lifecycle link is present" in loop.stdout
    _assert_links_on_disk(target, REVIEW)
    deleted = _git(target, "diff", "--cached", "--diff-filter=D", "--name-only", "--", ".agents/skills")
    assert set(deleted.stdout.splitlines()) == {f".agents/skills/{name}" for name in LIFECYCLE}
    assert _lock(target)["codex_lifecycle"] is True
    assert _linked_skills(target) == REVIEW

    _commit_all(target)
    _plain_install(target, "--mode", "full")
    _assert_links_on_disk(target, REVIEW | LIFECYCLE)
    assert _linked_skills(target) == REVIEW | LIFECYCLE


@pytest.mark.parametrize("args", [(), ("--mode", "loop")], ids=["plain", "loop"])
def test_malformed_lock_warning_count_with_lifecycle_links(tmp_path, args):
    target = _consumer(tmp_path)
    _plain_install(target, "--codex-lifecycle")
    lock = target / ".claude/sysop.lock"
    lock.write_text("{nope")
    _commit_all(target)

    result = _plain_install(target, *args)
    warning = f"lock: {lock} is malformed - treating it as absent"
    # Both plain reinstall and loop mode emitted five warnings at b949f4b8.
    assert 1 <= result.stderr.splitlines().count(warning) <= 5


@pytest.mark.parametrize("field", ["codex_links", "--unlisted"])
def test_lock_read_failure_refuses_without_changing_links(tmp_path, field):
    target = _consumer(tmp_path / "consumer")
    _install_ok(target, "--codex-links")
    for name in LIFECYCLE:
        (target / ".agents/skills" / name).symlink_to(f"../../.claude/skills/{name}")
    _commit_all(target)

    lock = target / ".claude/sysop.lock"
    mode = lock.stat().st_mode
    bindir = tmp_path / "bin"
    bindir.mkdir()
    shim = bindir / "python3"
    shim.write_text(
        "#!/bin/sh\n"
        f'if [ "$2" = {shlex.quote(str(lock))} ] && [ "$3" = "{field}" ]; then\n'
        '  chmod 000 "$2" || exit 1\n'
        "fi\n"
        f'exec {shlex.quote(sys.executable)} "$@"\n'
    )
    shim.chmod(0o755)
    try:
        result = _install(target, path_prefix=bindir)
    finally:
        lock.chmod(mode)

    assert "the lock exists but could not be read" in result.stderr
    assert not any(line.startswith("Done") for line in result.stdout.splitlines())
    assert _git(target, "status", "--porcelain").stdout == ""
    _assert_links_on_disk(target, REVIEW | LIFECYCLE)
    assert result.returncode == 1


@pytest.mark.parametrize("setup,links_off", [
    ("fresh", False), ("fresh", True), ("adopt", False), ("adopt", True), ("malformed", False),
])
def test_recover_from_only_lifecycle_links(tmp_path, setup, links_off):
    target = _consumer(tmp_path)
    skills = target / ".agents/skills"
    if setup == "adopt":
        _install_ok(target, "--codex-lifecycle")
        (target / ".claude/sysop.lock").unlink()
        for name in REVIEW:
            (skills / name).unlink()
    else:
        skills.mkdir(parents=True)
        for name in LIFECYCLE:
            (skills / name).symlink_to(f"../../.claude/skills/{name}")
        if setup == "malformed":
            (target / ".claude").mkdir()
            (target / ".claude/sysop.lock").write_text('{"codex_links":')
    _commit_all(target)

    # Bypass _install_ok's review-link opt-in for lockless targets.
    args = ["--adopt"] if setup == "adopt" else []
    if links_off:
        args.append("--no-codex-links")
    result = subprocess.run(["bash", str(INSTALL_SH), str(target), "--packs", "", "--yes", *args],
                            text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _lock(target)["codex_lifecycle"] is True
    assert _lock(target)["codex_links"] is (not links_off)
    enabled = set() if links_off else REVIEW | LIFECYCLE
    if setup == "adopt":
        # Adoption writes the lock. The first applying update changes the links.
        _assert_links_on_disk(target, LIFECYCLE)
        assert _linked_skills(target) == (LIFECYCLE if links_off else enabled)
        _install_ok(target, "--update")
    _assert_links_on_disk(target, enabled)
    assert _linked_skills(target) == enabled
    if links_off:
        assert "lifecycle is recorded but its links are off" in result.stdout
        assert "lifecycle stays on" not in result.stdout
    else:
        assert "turning on the review links" in result.stdout


def test_lost_lock_adopt_opt_out_keeps_consumer_raw_target(tmp_path):
    target = _consumer(tmp_path)
    _install_ok(target, "--codex-links")
    skills = target / ".agents/skills"
    for name in LIFECYCLE:
        raw = f"../../.claude/skills/{name}"
        (skills / name).symlink_to(raw + ("\n" if name == "next-task" else ""))
    (target / ".claude/sysop.lock").unlink()
    _commit_all(target)
    _install_ok(target, "--adopt", "--no-codex-links")
    assert _linked_skills(target) == REVIEW | (LIFECYCLE - {"next-task"})
    assert (skills / "claim-task").is_symlink()
    _install_ok(target, "--update")
    for name in LIFECYCLE - {"next-task"}:
        assert not os.path.lexists(skills / name)
    assert os.readlink(skills / "next-task") == "../../.claude/skills/next-task\n"


@pytest.mark.parametrize("operation", ["reinstall", "update", "loop", "adopt"])
def test_lifecycle_cleanup_respects_readable_lock(tmp_path, operation):
    target = _consumer(tmp_path)
    _install_ok(target, "--codex-links")
    for name in LIFECYCLE:
        (target / ".agents/skills" / name).symlink_to(f"../../.claude/skills/{name}")
    if operation == "adopt":
        # Re-adopt requires a missing anchor. Preserve both choices and managed_paths.
        lock = _lock(target)
        del lock["sysop_commit"]
        (target / ".claude/sysop.lock").write_text(json.dumps(lock))
    _commit_all(target)
    if operation == "adopt":
        _install_ok(target, "--adopt")
        _assert_links_on_disk(target, REVIEW | LIFECYCLE)
        assert _linked_skills(target) == REVIEW
    args = {
        "reinstall": [], "update": ["--update"], "adopt": ["--update"],
        "loop": ["--update", "--mode", "loop"],
    }
    _install_ok(target, *args[operation])
    _assert_links_on_disk(target, REVIEW | LIFECYCLE)
    assert _linked_skills(target) == REVIEW
    assert "codex_lifecycle" not in _lock(target)
    if operation == "update":
        # Repeat the update on the same links, this time explicitly opting out.
        _install_ok(target, "--update", "--no-codex-lifecycle")
        _assert_links_on_disk(target, REVIEW)
        assert _linked_skills(target) == REVIEW


def test_preview_install_update_downgrade_and_opt_out(tmp_path):
    target = _consumer(tmp_path / "preview")
    _install_ok(target, "--codex-lifecycle", "--mode", "full")
    assert _lock(target)["codex_lifecycle"] is True
    assert _linked_skills(target) == REVIEW | LIFECYCLE
    for name in LIFECYCLE:
        link = target / ".agents/skills" / name
        assert os.readlink(link) == f"../../.claude/skills/{name}"
        assert (link / "SKILL.md").is_file()
    assert (target / "sysop/scripts/codex_lifecycle.py").is_file()
    _commit_all(target)

    _install_ok(target, "--update", "--mode", "loop")
    assert _linked_skills(target) == REVIEW
    for name in LIFECYCLE:
        assert not (target / ".agents/skills" / name).is_symlink()
    assert _lock(target)["codex_lifecycle"] is True
    _commit_all(target)

    _install_ok(target, "--update", "--mode", "full")
    assert _linked_skills(target) == REVIEW | LIFECYCLE
    _commit_all(target)

    _install_ok(target, "--no-codex-lifecycle")
    assert _linked_skills(target) == REVIEW
    for name in LIFECYCLE:
        assert not (target / ".agents/skills" / name).is_symlink()
    assert "codex_lifecycle" not in _lock(target)


def test_installer_does_not_follow_skill_parent_symlink(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    target = _consumer(tmp_path / "consumer")
    (target / ".agents").symlink_to(outside, target_is_directory=True)
    result = _install(target, "--codex-lifecycle", "--no-antigravity", "--force")
    assert result.returncode == 1
    assert "resolves outside the target" in result.stderr + result.stdout
    assert not list(outside.iterdir())
    assert not (target / ".claude").exists()


def test_existing_inside_agents_symlink_can_install_update_and_opt_out(tmp_path):
    target = _consumer(tmp_path, {"local-agents/README.md": "consumer data\n"})
    (target / ".agents").symlink_to("local-agents", target_is_directory=True)
    _commit_all(target)
    _install_ok(target, "--codex-links")
    _commit_all(target)
    _install_ok(target, "--update")
    assert _linked_skills(target) == REVIEW
    _commit_all(target)
    _install_ok(target, "--no-codex-links", "--update")
    assert _linked_skills(target) == set()
    assert not any((target / "local-agents/skills" / name).is_symlink() for name in REVIEW)
    assert (target / "local-agents/README.md").read_text() == "consumer data\n"


@pytest.mark.parametrize("name", ["claim-task", "document-work"])
def test_preview_preflights_lifecycle_collisions(tmp_path, name):
    entry = f".agents/skills/{name}"
    target = _consumer(tmp_path, {f"{entry}/SKILL.md": "my skill\n"})
    result = _install(target, "--codex-lifecycle", "--mode", "full")
    assert result.returncode == 1
    assert f"{entry} already exists" in result.stdout + result.stderr
    assert not (target / ".claude").exists()
    assert (target / entry / "SKILL.md").read_text() == "my skill\n"


@pytest.mark.parametrize("flags,expected", [
    ([], REVIEW | LIFECYCLE),
    (["--no-codex-links"], set()),
    (["--mode", "loop"], REVIEW),
], ids=["install", "opt-out", "loop"])
def test_document_work_alone_recovers_lifecycle_choice(tmp_path, flags, expected):
    # Only the exact document-work link survives a lost lock. Even an opt-out
    # or a loop install must remember the lifecycle choice for a full install.
    target = _consumer(tmp_path)
    link = target / ".agents/skills/document-work"
    link.parent.mkdir(parents=True)
    link.symlink_to("../../.claude/skills/document-work")
    _commit_all(target)
    _plain_install(target, *flags)
    _assert_links_on_disk(target, expected)
    assert _linked_skills(target) == expected
    assert _lock(target)["codex_lifecycle"] is True


def adapter(repo, *args, text, env=None):
    return subprocess.run(
        [sys.executable, str(SOURCE / "codex_lifecycle.py"), *map(str, args)],
        cwd=repo, input=text, text=True, env=env, capture_output=True,
    )


RUN_ID = "20261130T123456Z-01234567"
REVIEW_REPORT = "```yaml\nREVIEW_REPORT:\n  findings: []\n  verdict: CLEAN\n```\n"


@pytest.fixture
def claimed(tmp_path):
    root = _consumer(tmp_path / "primary", {
        "tasks/open/DEMO-123.md": "# Demo task\n", ".gitignore": "sysop/runtime/\n",
    })
    tree = tmp_path / "task worktree"
    _git(root, "worktree", "add", "-b", "feature/demo", str(tree))
    run = root / "sysop/runtime/claim/DEMO-123" / RUN_ID
    run.mkdir(parents=True)
    return root, tree, run


def start_claim(claimed, phase="review"):
    root, tree, run = claimed
    args = ("DEMO-123", run.name, phase, tree, "feature/demo")
    dispatch = adapter(root, "claim-start", *args, text="")
    assert dispatch.returncode == 0, dispatch.stderr
    envelope = (
        f"```yaml\nTASK: DEMO-123\nPHASE: {phase}\nSTATUS: EXECUTED\n"
        f"WORKTREE: {tree}\nBRANCH: feature/demo\nERROR: none\n{dispatch.stdout}```\n"
    )
    return args, envelope


def test_claim_result_validates_fresh_returns(claimed):
    root, tree, run = claimed
    args, envelope = start_claim(claimed)
    (run / "review.md").write_text("Full review.\n")
    result = adapter(root, "claim-result", *args, text=REVIEW_REPORT + envelope)
    assert result.returncode == 0, result.stderr
    assert result.stdout == REVIEW_REPORT + envelope
    for bad in (envelope, REVIEW_REPORT + envelope.replace("DEMO-123", "DEMO-999"),
                REVIEW_REPORT.replace("CLEAN", "UNKNOWN") + envelope,
                REVIEW_REPORT + envelope.replace("feature/demo", "another"),
                REVIEW_REPORT + envelope.replace("PHASE: review", "PHASE: plan"),
                REVIEW_REPORT + envelope.replace(str(tree), str(root)),
                REVIEW_REPORT + envelope.replace(RUN_ID, "20261130T123457Z-11234567")):
        refused = adapter(root, "claim-result", *args, text=bad)
        assert refused.returncode == 2
        assert not refused.stdout
    start_claim(claimed)
    replay = adapter(root, "claim-result", *args, text=REVIEW_REPORT + envelope)
    assert replay.returncode == 2
    assert "wrong DISPATCH" in replay.stderr


def test_claim_with_nested_repo_rejects_primary_edits_and_requires_task_commit(claimed):
    root, tree, _ = claimed
    _consumer(root / "nested checkout")
    args, envelope = start_claim(claimed, "exec")
    no_commit = adapter(root, "claim-result", *args, text=envelope)
    assert "did not advance the claimed branch" in no_commit.stderr
    (tree / "new.txt").write_text("task edit\n")
    _commit_all(tree)
    primary_body = root / "tasks/open/DEMO-123.md"
    primary_body.write_text("wrong checkout\n")
    wrong_tree = adapter(root, "claim-result", *args, text=envelope)
    assert "primary checkout changed" in wrong_tree.stderr
    primary_body.write_text("# Demo task\n")
    success = adapter(root, "claim-result", *args, text=envelope)
    assert success.returncode == 0, success.stderr


def test_plan_only_uses_the_current_codex_return(claimed):
    root, _, run = claimed
    args, envelope = start_claim(claimed)
    (run / "plan.md").write_text("Implement the demo.\n")
    (run / "review.md").write_text("Full review.\n")
    body = root / "tasks/open/DEMO-123.md"
    command = [sys.executable, str(SOURCE / "claim_record.py"), "DEMO-123", run.name,
               "open/DEMO-123.md", "test example proves it"]
    missing = subprocess.run([*command, "--codex-return"], cwd=root, text=True, capture_output=True)
    assert missing.returncode == 4
    typo = subprocess.run([*command, "--codex_return"], cwd=root, text=True, capture_output=True)
    assert typo.returncode == 2
    report_path = run / "codex-review-return.json"
    report_path.write_text(json.dumps({"message": REVIEW_REPORT}))
    unvalidated = subprocess.run([*command, "--codex-return"], cwd=root, text=True, capture_output=True)
    assert unvalidated.returncode == 4
    assert body.read_text() == "# Demo task\n"

    result = adapter(root, "claim-result", *args, text=REVIEW_REPORT + envelope)
    assert result.returncode == 0, result.stderr
    valid = report_path.read_text()
    report_path.write_text(valid.replace("CLEAN", "FINDINGS"))
    tampered = subprocess.run([*command, "--codex-return"], cwd=root, text=True, capture_output=True)
    assert tampered.returncode == 4
    report_path.write_text(valid)
    written = subprocess.run([*command, "--codex-return"], cwd=root, text=True, capture_output=True)
    assert written.returncode == 0, written.stderr
    assert "codex_review_report: present" in written.stdout
    assert REVIEW_REPORT in body.read_text()


@pytest.fixture
def pinned_review(tmp_path):
    repo = _consumer(tmp_path / "consumer", {".gitignore": "sysop/runtime/\n"})
    _git(repo, "branch", "-M", "main")
    _git(repo, "switch", "-c", "feature/review")
    (repo / "fixture.txt").write_text("the trusted diff includes this line\n" * 7000)
    wrapper = repo / "sysop/scripts/git_ro.py"
    wrapper.parent.mkdir(parents=True)
    wrapper.write_text("raise SystemExit('the reviewed wrapper should never run')\n")
    _commit_all(repo)
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    expected_diff = tmp_path / "expected.diff"
    expected_diff.write_bytes(subprocess.check_output(["git", "diff", "main", sha, "--"], cwd=repo))
    assert expected_diff.stat().st_size > 200 * 1024
    _git(repo, "switch", "main")
    placed = subprocess.run([sys.executable, str(SOURCE / "review_pins.py"), "add", sha],
                            cwd=repo, text=True, capture_output=True, check=True)
    pin = Path(placed.stdout.split(" PINNED=")[1].split(" SCRATCH=")[0])
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "codex"
    fake.write_text(
        "#!/bin/sh\n"
        '[ "$1" = "--ask-for-approval" ] && [ "$2" = never ] && [ "$3" = exec ] || exit 7\n'
        'cwd=""\n'
        'while [ "$#" -gt 0 ]; do\n'
        '  case "$1" in\n'
        '    --cd) shift; cwd=$1 ;;\n'
        '    --sandbox) shift; [ "$1" = read-only ] || exit 7 ;;\n'
        '    --output-last-message) shift; output=$1 ;;\n'
        '  esac\n'
        '  shift\n'
        'done\n'
        '[ -d "$cwd" ] && [ "$cwd" != "$SYSOP_TEST_PIN" ] || exit 7\n'
        'git -C "$cwd" rev-parse --is-inside-work-tree >/dev/null 2>&1 && exit 7\n'
        'prompt=$(cat)\n'
        'case "$prompt" in *"python3 sysop/scripts/git_ro.py"*) exit 7 ;; esac\n'
        'case "$prompt" in *"+the trusted diff includes this line"*) exit 7 ;; esac\n'
        'case "$prompt" in *"complete fixture prompt"*) ;; *) exit 7 ;; esac\n'
        'patch_file="$(dirname "$output")/review.patch"\n'
        'case "$prompt" in *"$patch_file"*) ;; *) exit 7 ;; esac\n'
        'cmp "$patch_file" "$SYSOP_EXPECTED_DIFF" || exit 7\n'
        'if [ -n "$SYSOP_TEST_PRUNE_RECEIPT" ]; then rm -- "$SYSOP_TEST_PRUNE_RECEIPT"; fi\n'
        'printf "%s" "$SYSOP_TEST_RESULT" > "$output"\n',
        encoding="utf-8",
    )
    fake.chmod(0o755)
    env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"], SYSOP_TEST_PIN=str(pin),
               SYSOP_EXPECTED_DIFF=str(expected_diff))
    return repo, pin, sha, env


def begin_review(repo):
    from close_arms import ARMS, SCRIPTS_DIGEST

    result = subprocess.run([sys.executable, str(SOURCE / "close_arms.py"), "begin", "", f"scripts={SCRIPTS_DIGEST}", *sorted(ARMS)],
                            cwd=repo, env=dict(os.environ, SYSOP_CODEX_LIFECYCLE="1"),
                            capture_output=True, text=True, check=True)
    return result.stdout.split()[1]


def run_review(repo, pin, sha, env, close_id, target="feature/review"):
    return adapter(repo, "review", pin, sha, "--target", target, "--default-branch", "main",
                   "--close-id", close_id,
                   text="complete fixture prompt: python3 sysop/scripts/git_ro.py <pin> diff <base> <sha>",
                   env=env)


def test_review_returns_only_the_validated_message(pinned_review):
    from close_arms import receipt, records

    repo, pin, sha, env = pinned_review
    cid = begin_review(repo)
    log = receipt(cid, root=repo)
    final = f"{sha}\nROUTING:\nVERDICT: APPROVED\nNOTES: none\n"
    reviewed = run_review(repo, pin, sha, dict(env, SYSOP_TEST_RESULT=final), cid)
    assert reviewed.returncode == 0, reviewed.stderr
    assert reviewed.stdout == final
    for invalid in ("", final.replace(sha, "0" * 40), final + "VERDICT: BLOCKED\n"):
        result = run_review(repo, pin, sha, dict(env, SYSOP_TEST_RESULT=invalid), cid)
        assert result.returncode == 2
        assert not result.stdout
    assert [r for r in records(log) if r[0] == "codex-review"] == [["codex-review", "feature/review", sha]]


@pytest.mark.parametrize("pruned", ["before", "during"])
def test_review_requires_existing_close_receipt(pinned_review, pruned):
    from close_arms import receipt

    repo, pin, sha, env = pinned_review
    cid = begin_review(repo)
    log = receipt(cid, root=repo)
    if pruned == "before":
        log.unlink()
    else:
        env = dict(env, SYSOP_TEST_PRUNE_RECEIPT=str(log))
    final = f"{sha}\nROUTING:\nVERDICT: APPROVED\nNOTES: none\n"
    result = run_review(repo, pin, sha, dict(env, SYSOP_TEST_RESULT=final), cid)
    assert result.returncode == 2 and "no receipt" in result.stderr
    assert not result.stdout and not log.exists()


@pytest.mark.parametrize("selector", [{"SYSOP_CODEX_LIFECYCLE": "0"}, {"SYSOP_AGY_LIFECYCLE": "1"}])
def test_review_refuses_a_close_another_harness_began(pinned_review, selector):
    """A Codex review on a Claude Code or Antigravity close's receipt is refused before Codex
    runs, and the receipt gains no `codex-review` row."""
    from close_arms import ARMS, SCRIPTS_DIGEST, receipt, records

    repo, pin, sha, env = pinned_review
    plain = {k: v for k, v in os.environ.items()
             if k not in ("SYSOP_CODEX_LIFECYCLE", "SYSOP_AGY_LIFECYCLE", "CODEX_THREAD_ID", "CLAUDECODE")}
    begun = subprocess.run([sys.executable, str(SOURCE / "close_arms.py"), "begin", "", f"scripts={SCRIPTS_DIGEST}",
                            *sorted(ARMS)], cwd=repo, env=dict(plain, **selector), capture_output=True, text=True)
    assert begun.returncode == 0, begun.stderr
    cid = begun.stdout.split()[1]
    held = "Antigravity" if "SYSOP_AGY_LIFECYCLE" in selector else "Claude Code"
    final = f"{sha}\nROUTING:\nVERDICT: APPROVED\nNOTES: none\n"
    marker = repo.parent / "codex-never-ran"  # the fake deletes SYSOP_TEST_PRUNE_RECEIPT's path when it runs
    marker.write_text("x")
    result = run_review(repo, pin, sha, dict(env, SYSOP_TEST_RESULT=final, SYSOP_TEST_PRUNE_RECEIPT=str(marker)), cid)
    assert result.returncode == 2
    assert f"close {cid} was begun under {held}, not Codex" in result.stderr
    assert not result.stdout and marker.exists()
    assert [r for r in records(receipt(cid, root=repo)) if r[0] == "codex-review"] == []
    # The check comes before the pin's: a pin that does not exist still gets the harness refusal.
    early = run_review(repo, repo.parent / "no-pin", sha, dict(env, SYSOP_TEST_RESULT=final), cid)
    assert early.returncode == 2 and f"close {cid} was begun under {held}, not Codex" in early.stderr


def test_fix_recheck_writes_no_review_row(pinned_review):
    from close_arms import receipt

    repo, pin, sha, env = pinned_review
    cid = begin_review(repo)
    log = receipt(cid, root=repo)
    before = log.read_bytes()
    final = f"{sha}\nROUTING:\nVERDICT: APPROVED\n"
    result = adapter(repo, "review", pin, sha, "--fix-recheck", "--close-id", cid,
                     text="complete fixture prompt", env=dict(env, SYSOP_TEST_RESULT=final))
    assert result.returncode == 0, result.stderr
    assert log.read_bytes() == before


@pytest.mark.parametrize("first_pass", ["mixed", "missing"])
def test_unpushed_review_group_requires_one_sha_since_reset(pinned_review, first_pass):
    from close_arms import receipt, records

    repo, pin, x, env = pinned_review
    cid = begin_review(repo)
    log = receipt(cid, root=repo)
    _git(repo, "update-ref", "refs/remotes/origin/main", "main")

    def review_at(checkout, sha, target="unpushed-main"):
        final = f"{sha}\nROUTING:\nVERDICT: APPROVED\nNOTES: none\n"
        result = run_review(repo, checkout, sha, dict(env, SYSOP_TEST_RESULT=final), cid, target)
        assert result.returncode == 0, result.stderr

    # A feature review, even at the current tip, cannot stand in for this group.
    review_at(pin, x, "feature/review")
    _git(repo, "merge", "--ff-only", "feature/review")
    y = x
    if first_pass == "mixed":
        review_at(pin, x)
        (repo / "fixture.txt").write_text("second review reads this commit\n")
        _git(repo, "commit", "-qam", "advance main between reviewers")
        y = _git(repo, "rev-parse", "HEAD").stdout.strip()
        placed = subprocess.check_output([sys.executable, str(SOURCE / "review_pins.py"), "add", y],
                                         cwd=repo, text=True)
        pin = Path(placed.split(" PINNED=")[1].split(" SCRATCH=")[0])
        patch = subprocess.check_output(["git", "diff", "origin/main", y], cwd=repo)
        Path(env["SYSOP_EXPECTED_DIFF"]).write_bytes(patch)
        review_at(pin, y)

    cmd = [sys.executable, str(SOURCE / "close_arms.py"), "reviewed", cid, "main", "--expect", y]
    refused = subprocess.run(cmd, cwd=repo, text=True, capture_output=True)
    assert refused.returncode == 2 and "review it again" in refused.stderr
    assert records(log)[-1] == ["codex-review-reset", "unpushed-main"]
    assert all(r[0] != "reviewed" for r in records(log))
    review_at(pin, y)
    if first_pass == "mixed":
        review_at(pin, y)
    recorded = subprocess.run(cmd, cwd=repo, text=True, capture_output=True)
    assert recorded.returncode == 0, recorded.stderr
    assert records(log)[-1][:3] == ["reviewed", "main", y]


@pytest.mark.parametrize("case", ["at-tip", "moved", "no-unpushed-group"])
def test_feature_expect_preserves_unpushed_reviews(pinned_review, case):
    from close_arms import receipt, records

    repo, pin, sha, env = pinned_review
    cid = begin_review(repo)
    log = receipt(cid, root=repo)
    cmd = [sys.executable, str(SOURCE / "close_arms.py"), "reviewed", cid]
    base = _git(repo, "rev-parse", "main").stdout.strip()
    _git(repo, "branch", "feat2", base)
    if case != "no-unpushed-group":
        _git(repo, "update-ref", "refs/remotes/origin/main", base)
        _git(repo, "merge", "--ff-only", "feature/review")
        final = f"{sha}\nROUTING:\nVERDICT: APPROVED\nNOTES: none\n"
        result = run_review(repo, pin, sha, dict(env, SYSOP_TEST_RESULT=final), cid, "unpushed-main")
        assert result.returncode == 0, result.stderr
        subprocess.run([*cmd, "main", "--expect", sha], cwd=repo, check=True)
    if case == "moved":
        _git(repo, "branch", "-f", "feat2", sha)
    before = records(log)
    result = subprocess.run([*cmd, "feat2", "--expect", base], cwd=repo, text=True, capture_output=True)
    after = records(log)
    if case == "moved":
        assert result.returncode == 2 and f"not the reviewed {base}" in result.stderr
        assert after == before
    else:
        assert result.returncode == 0, result.stderr
        assert after[:-1] == before
        assert after[-1][:3] == ["reviewed", "feat2", base]


def test_review_refuses_ordinary_and_moved_worktrees(pinned_review):
    repo, pin, sha, env = pinned_review
    cid = begin_review(repo)
    env = dict(env, SYSOP_TEST_RESULT=f"{sha}\nROUTING:\nVERDICT: APPROVED\nNOTES: none\n")
    ordinary = run_review(repo, repo, sha, env, cid)
    assert ordinary.returncode == 2
    extra = pin / "untracked.txt"
    extra.write_text("content outside the pinned commit\n")
    dirty = run_review(repo, pin, sha, env, cid)
    assert dirty.returncode == 2
    assert "checkout is dirty" in dirty.stderr
    extra.unlink()
    _git(pin, "switch", "-c", "moved-pin")
    moved = run_review(repo, pin, sha, env, cid)
    assert moved.returncode == 2
    assert not moved.stdout


def test_codex_cannot_read_or_write_claude_verdict_cache(tmp_path):
    env = dict(os.environ, CODEX_THREAD_ID="fixture-codex-thread")
    script = [sys.executable, str(SOURCE / "gate_verdict.py")]
    lookup = subprocess.run([*script, "lookup", "convention", "feature/demo", "main", "."],
                            cwd=tmp_path, env=env, text=True, capture_output=True)
    assert lookup.returncode == 3
    assert "KEY:" not in lookup.stdout
    record = subprocess.run([*script, "record", "convention", "feature/demo", "main", "."],
                            cwd=tmp_path, env=env, text=True, capture_output=True)
    assert record.returncode == 2
    assert "Codex cannot write" in record.stderr


def test_codex_merge_approval_is_required_per_close(tmp_path):
    from close_arms import ARMS, SCRIPTS_DIGEST, append, receipt

    repo = _consumer(tmp_path, {"CLAUDE.md": "# Project\n\n## Merge policy\n\ndirect\n"})
    env = dict(os.environ, SYSOP_CODEX_LIFECYCLE="1")
    script = [sys.executable, str(SOURCE / "close_arms.py")]

    def arms(*args):
        return subprocess.run([*script, *args], cwd=repo, env=env, text=True, capture_output=True)

    def begin(flags):
        result = arms("begin", flags, f"scripts={SCRIPTS_DIGEST}", *sorted(ARMS))
        assert result.returncode == 0, result.stderr
        return result.stdout.splitlines()[0].removeprefix("CLOSE: ")

    first = begin("")
    second = begin("")
    dry = begin("--dry-run")
    assert arms("require-codex", first).returncode == 2
    assert arms("policy", first).returncode == 2
    assert arms("approve-codex", dry).returncode == 2
    empty = arms("approve-codex", first)
    assert empty.returncode == 2
    assert "at least one reviewed branch" in empty.stderr

    # Step 2a has no feature branch to record in an unpushed-main-only close.
    _git(repo, "branch", "-M", "main")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / "README.md").write_text("unpushed main change\n")
    _git(repo, "commit", "-qam", "unpushed main change")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    # The checked-out branch is the unpushed group, pinned at HEAD: no record without the pin.
    bare = arms("reviewed", first, "main")
    assert bare.returncode == 2 and "only with --expect" in bare.stderr
    assert arms("reviewed", first, "main", "--expect", sha[:12]).returncode == 2
    append(receipt(first, root=repo), "codex-review", "unpushed-main", sha)
    reviewed = arms("reviewed", first, "main", "--expect", sha)
    assert reviewed.returncode == 0 and reviewed.stdout.strip() == f"REVIEWED: main {sha}"
    assert arms("policy", first).returncode == 2
    approved = arms("approve-codex", first)
    assert approved.returncode == 0 and f"REVIEWED: main {sha}" in approved.stdout.splitlines()
    assert arms("require-codex", first).returncode == 0
    assert arms("policy", first).returncode == 0
    assert arms("policy", second).returncode == 2
    _git(repo, "branch", "feature/demo")
    assert arms("reviewed", first, "feature/demo").returncode == 0
    assert arms("policy", first).returncode == 2
    renewed = arms("approve-codex", first)
    assert renewed.returncode == 0
    assert f"REVIEWED: feature/demo {sha}" in renewed.stdout.splitlines()
    assert f"REVIEWED: main {sha}" in renewed.stdout.splitlines()
    assert arms("policy", first).returncode == 0


def test_codex_approval_binds_the_latest_reviewed_commits(tmp_path):
    """Phase 512's round (lens A): six gate mutants survived the suite. The approval must bind
    each branch's latest reviewed SHA, the latest approval alone counts, and only an open
    merge close can be approved."""
    from close_arms import ARMS, SCRIPTS_DIGEST, append, receipt, utc

    repo = _consumer(tmp_path, {"CLAUDE.md": "# Project\n\n## Merge policy\n\ndirect\n"})
    env = dict(os.environ, SYSOP_CODEX_LIFECYCLE="1")
    script = [sys.executable, str(SOURCE / "close_arms.py")]

    def arms(*args):
        return subprocess.run([*script, *args], cwd=repo, env=env, text=True, capture_output=True)

    def begin(flags):
        result = arms("begin", flags, f"scripts={SCRIPTS_DIGEST}", *sorted(ARMS))
        assert result.returncode == 0, result.stderr
        return result.stdout.splitlines()[0].removeprefix("CLOSE: ")

    _git(repo, "branch", "feat/a")
    first = _git(repo, "rev-parse", "feat/a").stdout.strip()
    tree = _git(repo, "rev-parse", "feat/a^{tree}").stdout.strip()
    second = _git(repo, "commit-tree", tree, "-p", first, "-m", "b").stdout.strip()

    cid = begin("")
    assert arms("reviewed", cid, "feat/a").returncode == 0
    approved = arms("approve-codex", cid)
    assert approved.returncode == 0 and f"REVIEWED: feat/a {first}" in approved.stdout.splitlines()
    assert arms("policy", cid).returncode == 0

    # The branch moves after approval: the approval named the old SHA (an approval key that
    # dropped the SHA survived this).
    _git(repo, "update-ref", "refs/heads/feat/a", second)
    assert arms("reviewed", cid, "feat/a").returncode == 0
    moved = arms("policy", cid)
    assert moved.returncode == 2 and "changed after the human approved" in moved.stderr
    assert "approve-codex" in moved.stderr

    # Re-approval shows the latest reviewed SHA, never the first one recorded.
    renewed = arms("approve-codex", cid)
    assert renewed.returncode == 0
    assert f"REVIEWED: feat/a {second}" in renewed.stdout.splitlines()
    assert f"REVIEWED: feat/a {first}" not in renewed.stdout.splitlines()
    assert arms("policy", cid).returncode == 0

    # Back to the first SHA: an earlier approval of that set does not count, only the latest.
    _git(repo, "update-ref", "refs/heads/feat/a", first)
    assert arms("reviewed", cid, "feat/a").returncode == 0
    assert arms("policy", cid).returncode == 2

    # A dry run with a reviewed branch cannot be approved, nor a close already checked.
    dry = begin("--dry-run")
    assert arms("reviewed", dry, "feat/a").returncode == 0
    refused = arms("approve-codex", dry)
    assert refused.returncode == 2 and "active Codex close that can merge" in refused.stderr
    done = begin("")
    assert arms("reviewed", done, "feat/a").returncode == 0
    append(receipt(done, root=repo), "checked", utc(), "ok")
    refused = arms("approve-codex", done)
    assert refused.returncode == 2 and "active Codex close that can merge" in refused.stderr


def test_unpushed_main_record_refuses_a_branch_that_moved_after_its_pin(tmp_path):
    """Finding 1 of the 9a29cbd review: the reviewers read X, main advanced to Y, and the
    record took Y. The record now names the pinned commit and refuses a moved branch."""
    from close_arms import ARMS, SCRIPTS_DIGEST, append, receipt, records

    repo = _consumer(tmp_path, {"CLAUDE.md": "# Project\n\n## Merge policy\n\ndirect\n"})
    env = dict(os.environ, SYSOP_CODEX_LIFECYCLE="1")
    script = [sys.executable, str(SOURCE / "close_arms.py")]

    def arms(*args, **kw):
        return subprocess.run([*script, *args], cwd=repo, env=kw.get("env", env),
                              text=True, capture_output=True)

    _git(repo, "branch", "-M", "main")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / "README.md").write_text("reviewed change\n")
    _git(repo, "commit", "-qam", "reviewed change")
    pinned = _git(repo, "rev-parse", "HEAD").stdout.strip()
    opened = arms("begin", "", f"scripts={SCRIPTS_DIGEST}", *sorted(ARMS))
    assert opened.returncode == 0, opened.stderr
    cid = opened.stdout.splitlines()[0].removeprefix("CLOSE: ")
    log = receipt(cid, root=repo)
    append(log, "codex-review", "unpushed-main", pinned)
    (repo / "README.md").write_text("a commit no reviewer read\n")
    _git(repo, "commit", "-qam", "unreviewed change")

    moved = arms("reviewed", cid, "main", "--expect", pinned)
    assert moved.returncode == 2
    assert f"not the reviewed {pinned}" in moved.stderr
    assert records(log)[-1] == ["codex-review-reset", "unpushed-main"]
    assert arms("approve-codex", cid).returncode == 2, "nothing was recorded to approve"
    assert arms("policy", cid).returncode == 2

    # A Claude Code close never records the checked-out branch this way, and is unchanged.
    plain = {k: v for k, v in env.items() if k not in ("SYSOP_CODEX_LIFECYCLE", "CODEX_THREAD_ID")}
    other = arms("begin", "", f"scripts={SCRIPTS_DIGEST}", *sorted(ARMS), env=plain)
    assert other.returncode == 0, other.stderr
    other_id = other.stdout.splitlines()[0].removeprefix("CLOSE: ")
    assert arms("reviewed", other_id, "main", env=plain).returncode == 0


def test_codex_lifecycle_turns_the_review_links_on_unless_they_are_refused(tmp_path):
    target = _consumer(tmp_path / "implied")
    _install_ok(target, "--no-codex-links")
    _commit_all(target, "install without links")
    assert _agents_in_lock(target) == []
    _install_ok(target, "--update", "--codex-lifecycle")
    assert _lock(target)["codex_links"] is True
    assert set(_linked_skills(target)) == REVIEW | LIFECYCLE

    refused = _consumer(tmp_path / "refused")
    _install_ok(refused, "--codex-lifecycle", "--no-codex-links")
    assert _lock(refused)["codex_links"] is False
    assert not (refused / ".agents" / "skills").exists()
    _commit_all(refused, "install")
    # A recorded links opt-out survives a plain update.
    updated = _install_ok(refused, "--update")
    assert "lifecycle is recorded but its links are off" in updated.stdout
    assert _lock(refused)["codex_lifecycle"] is True
    assert _lock(refused)["codex_links"] is False
    assert not (refused / ".agents" / "skills").exists()


def test_lifecycle_overrides_recorded_links_off_on_update_and_readopt(tmp_path):
    target = _consumer(tmp_path / "consumer")
    _install_ok(target, "--no-codex-links")
    links_off = _lock(target)
    assert links_off["codex_links"] is False
    _commit_all(target, "install without links")

    def assert_preview_links():
        lock = _lock(target)
        assert lock["codex_links"] is True
        assert lock["codex_lifecycle"] is True
        assert _linked_skills(target) == REVIEW | LIFECYCLE
        for name in REVIEW | LIFECYCLE:
            link = target / ".agents/skills" / name
            assert os.readlink(link) == f"../../.claude/skills/{name}"
            assert (link / "SKILL.md").is_file()

    _install_ok(target, "--update", "--codex-lifecycle")
    assert_preview_links()

    # Re-adopt rebuilds a lock with a missing anchor. Restore the original
    # opt-out over the installed links so the same precedence is tested twice.
    links_off["sysop_commit"] = "unknown"
    (target / ".claude/sysop.lock").write_text(json.dumps(links_off) + "\n")
    _commit_all(target, "restore links-off lock with unknown anchor")
    _install_ok(target, "--adopt", "--codex-lifecycle")
    assert_preview_links()
