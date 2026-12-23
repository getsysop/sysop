"""Integration tests for Google Antigravity CLI (`agy`) support in install.sh.

Covers:
  * Fresh installs in both `--mode loop` and `--mode full`
  * `--update` idempotency, `loop -> full` upgrade, and `full -> loop` downgrade
  * `--no-antigravity` / `--antigravity` opt-out persistence in `.claude/sysop.lock`
  * Preservation of pre-existing user-authored `AGENTS.md`, consumer `.agents/skills.json`
    entries, an existing `.claude/skills` entry left exactly as written (such as a custom
    `exclude` / `include_only`), and non-sweep of empty `{}` / `{"entries": []}` manifests
  * Pre-mutation preflight refusals and `--dry-run` no-write contract
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from _install_commit import commit_all  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL_SH = REPO_ROOT / "install.sh"

MANAGED_AGENTS_MD = "<!-- sysop:managed:agents-md -->\n@[CLAUDE.md](CLAUDE.md)\n"


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=check, capture_output=True, text=True
    )


def _consumer(root: Path, files: dict[str, str] | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@test")
    _git(root, "config", "user.name", "test")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "README.md").write_text("# scratch\n", encoding="utf-8")
    for rel, content in (files or {}).items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "seed")
    return root



# The setup this module tests is opt-in (Phase 511). A run over a target with no lock
# yet asks for it, as a consumer who wants it would; a run over an existing lock
# passes no flag, so it reads the choice the lock recorded, which is the behaviour
# under test. A test that names either flag itself gets exactly what it names, and
# the default-off behaviour has its own tests, which call the installer directly.
def _opted_in(target, extra):
    if "--antigravity" in extra or "--no-antigravity" in extra:
        return list(extra)
    if (Path(target) / ".claude" / "sysop.lock").exists():
        return list(extra)
    return [*extra, "--antigravity"]


def _install(target: Path, *extra: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env["PATH"]
    return subprocess.run(
        ["bash", str(INSTALL_SH), str(target), "--packs", "", "--yes", *_opted_in(target, extra)],
        capture_output=True,
        text=True,
        env=env,
    )


def _install_ok(target: Path, *extra: str) -> subprocess.CompletedProcess:
    r = _install(target, *extra)
    assert r.returncode == 0, r.stdout + r.stderr
    return r


def _commit_all(target: Path, msg: str = "apply") -> None:
    """Commit what the install wrote, or nothing when nothing is staged (`tests/_install_commit.py`)."""
    commit_all(target, msg)


def _lock(target: Path) -> dict:
    return json.loads((target / ".claude" / "sysop.lock").read_text(encoding="utf-8"))


def _tree_digest(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if ".git" in p.parts:
            continue
        rel = p.relative_to(root).as_posix()
        if p.is_symlink():
            h.update(f"L:{rel}:{os.readlink(p)}\n".encode())
        elif p.is_file():
            h.update(f"F:{rel}:".encode() + hashlib.sha256(p.read_bytes()).digest())
        else:
            h.update(f"D:{rel}\n".encode())
    return h.hexdigest()


class TestFreshInstall:
    @pytest.mark.parametrize("mode", ["loop", "full"])
    def test_fresh_install_creates_agents_bridge_and_skills_manifest(self, tmp_path, mode):
        target = _consumer(tmp_path / f"fresh-{mode}")
        _install_ok(target, "--mode", mode)

        # AGENTS.md bridge
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == MANAGED_AGENTS_MD

        # .agents/skills.json
        skills_manifest = json.loads(
            (target / ".agents" / "skills.json").read_text(encoding="utf-8")
        )
        assert skills_manifest == {
            "entries": [{"path": ".claude/skills", "exclude": ["_shared"]}]
        }

        # No .agents/hooks.json emitted
        assert not (target / ".agents" / "hooks.json").exists()

        # Lock records antigravity + managed paths
        lk = _lock(target)
        assert lk["antigravity"] is True
        managed = set(lk["managed_paths"])
        assert {"AGENTS.md", ".agents/skills.json"} <= managed
        assert ".agents/hooks.json" not in managed


class TestUpdateAndModeTransitions:
    @pytest.mark.parametrize("mode", ["loop", "full"])
    def test_update_is_idempotent(self, tmp_path, mode):
        target = _consumer(tmp_path / f"idem-{mode}")
        _install_ok(target, "--mode", mode)
        _commit_all(target, "install")
        lock_before = (target / ".claude" / "sysop.lock").read_text(encoding="utf-8")

        _install_ok(target, "--update")

        assert _git(target, "status", "--porcelain").stdout.strip() == ""
        assert (target / ".claude" / "sysop.lock").read_text(encoding="utf-8") == lock_before

    def test_loop_to_full_and_downgrade_keep_antigravity_discovery_intact(self, tmp_path):
        target = _consumer(tmp_path / "transitions")
        _install_ok(target, "--mode", "loop")
        _commit_all(target, "loop")

        assert (target / "AGENTS.md").read_text(encoding="utf-8") == MANAGED_AGENTS_MD
        assert not (target / ".claude" / "skills" / "claim-task").exists()

        # Upgrade loop -> full
        _install_ok(target, "--update", "--mode", "full")
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == MANAGED_AGENTS_MD
        assert json.loads((target / ".agents" / "skills.json").read_text(encoding="utf-8")) == {
            "entries": [{"path": ".claude/skills", "exclude": ["_shared"]}]
        }
        assert (target / ".claude" / "skills" / "claim-task" / "SKILL.md").is_file()
        assert not (target / ".agents" / "hooks.json").exists()
        _commit_all(target, "full")

        # Downgrade full -> loop
        _install_ok(target, "--update", "--mode", "loop")
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == MANAGED_AGENTS_MD
        assert json.loads((target / ".agents" / "skills.json").read_text(encoding="utf-8")) == {
            "entries": [{"path": ".claude/skills", "exclude": ["_shared"]}]
        }
        assert not (target / ".claude" / "skills" / "claim-task").exists()
        assert (target / ".claude" / "skills" / "codebase-review" / "SKILL.md").is_file()
        assert not (target / ".agents" / "hooks.json").exists()


class TestOptOutPersistence:
    def test_no_antigravity_persists_across_update_and_reinstall(self, tmp_path):
        target = _consumer(tmp_path / "optout")
        _install_ok(target, "--no-antigravity")

        assert not (target / "AGENTS.md").exists()
        assert not (target / ".agents" / "skills.json").exists()
        lk = _lock(target)
        assert lk["antigravity"] is False
        assert "AGENTS.md" not in lk["managed_paths"]
        assert ".agents/skills.json" not in lk["managed_paths"]
        _commit_all(target, "optout install")

        # Plain --update must honor the lock
        _install_ok(target, "--update")
        assert _lock(target)["antigravity"] is False
        assert not (target / "AGENTS.md").exists()
        assert not (target / ".agents" / "skills.json").exists()

        # Plain re-install must also honor the lock
        _install_ok(target)
        assert _lock(target)["antigravity"] is False
        assert not (target / "AGENTS.md").exists()
        assert not (target / ".agents" / "skills.json").exists()

        # Explicit --antigravity re-enables everything
        _install_ok(target, "--update", "--antigravity")
        assert _lock(target)["antigravity"] is True
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == MANAGED_AGENTS_MD
        assert (target / ".agents" / "skills.json").is_file()

    def test_a_lock_without_the_key_reads_off(self, tmp_path):
        """An install made before the flag existed has no `antigravity` key. Setup is opt-in
        (Phase 511), so its next plain update sets nothing up and records `false`."""
        target = _consumer(tmp_path / "pre-key")
        _install_ok(target, "--no-antigravity")
        lock_path = target / ".claude" / "sysop.lock"
        data = json.loads(lock_path.read_text(encoding="utf-8"))
        del data["antigravity"]
        lock_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        _commit_all(target, "a lock from before the key")

        r = _install_ok(target, "--update")
        assert _lock(target)["antigravity"] is False
        assert not (target / "AGENTS.md").exists()
        assert not (target / ".agents" / "skills.json").exists()
        assert "antigravity" not in r.stdout.replace(str(INSTALL_SH.parent), "<source>").lower(), r.stdout

    def test_a_lock_recording_true_keeps_setup_on_a_plain_update(self, tmp_path):
        """A lock written while setup was on by default records `true`; that is honoured as a
        choice, so a plain update keeps the files and does not sweep them."""
        target = _consumer(tmp_path / "kept")
        _install_ok(target)  # opted in by the helper, as the old default did
        _commit_all(target, "install")
        r = _install_ok(target, "--update")
        assert _lock(target)["antigravity"] is True
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == MANAGED_AGENTS_MD
        assert (target / ".agents" / "skills.json").is_file()
        assert "remove: AGENTS.md" not in r.stdout
        assert "remove: .agents/skills.json" not in r.stdout


class TestOffByDefault:
    """Phase 511: Antigravity setup happens only when asked for. These call the installer
    without the module helper's opt-in."""

    def _bare(self, target, *extra):
        env = dict(os.environ)
        env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env["PATH"]
        r = subprocess.run(
            ["bash", str(INSTALL_SH), str(target), "--packs", "", "--yes", *extra],
            capture_output=True, text=True, env=env,
        )
        assert r.returncode == 0, r.stdout + r.stderr
        return r

    @pytest.mark.parametrize("mode", ["full", "loop"])
    def test_a_fresh_install_writes_neither_file_and_records_false(self, tmp_path, mode):
        target = _consumer(tmp_path / f"fresh-{mode}")
        self._bare(target, "--mode", mode)
        assert not (target / "AGENTS.md").exists()
        assert not (target / ".agents" / "skills.json").exists()
        lock = _lock(target)
        assert lock["antigravity"] is False
        assert "antigravity_manifest" not in lock
        assert "AGENTS.md" not in lock["managed_paths"]
        assert ".agents/skills.json" not in lock["managed_paths"]

    def test_a_consumers_own_agents_md_and_manifest_are_untouched_and_unmanaged(self, tmp_path):
        files = {"AGENTS.md": "# mine\n", ".agents/skills.json": '{"entries": []}\n'}
        target = _consumer(tmp_path / "own", files)
        self._bare(target)
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == "# mine\n"
        assert (target / ".agents" / "skills.json").read_text(encoding="utf-8") == '{"entries": []}\n'
        lock = _lock(target)
        assert "AGENTS.md" not in lock["managed_paths"]
        assert ".agents/skills.json" not in lock["managed_paths"]

    def test_the_flag_given_later_turns_it_on_and_the_lock_keeps_it(self, tmp_path):
        target = _consumer(tmp_path / "later")
        self._bare(target)
        _commit_all(target, "install")
        self._bare(target, "--update", "--antigravity")
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == MANAGED_AGENTS_MD
        assert _lock(target)["antigravity"] is True
        _commit_all(target, "turned on")
        self._bare(target, "--update")
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == MANAGED_AGENTS_MD
        assert _lock(target)["antigravity"] is True

    def test_adopting_a_lost_lock_keeps_setup_on_when_sysops_bridge_is_there(self, tmp_path):
        target = _consumer(tmp_path / "adopt-lost")
        self._bare(target, "--antigravity")
        _commit_all(target, "install")
        _git(target, "rm", "-q", ".claude/sysop.lock")
        _commit_all(target, "lock lost")
        self._bare(target, "--adopt")
        lock = _lock(target)
        assert lock["antigravity"] is True
        assert "AGENTS.md" in lock["managed_paths"]
        _commit_all(target, "adopted")
        r = self._bare(target, "--update")
        assert "remove: AGENTS.md" not in r.stdout
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == MANAGED_AGENTS_MD

    def test_adopting_a_lost_lock_with_a_consumers_agents_md_stays_off(self, tmp_path):
        target = _consumer(tmp_path / "adopt-own", {"AGENTS.md": "# mine\n"})
        self._bare(target)
        _commit_all(target, "install")
        _git(target, "rm", "-q", ".claude/sysop.lock")
        _commit_all(target, "lock lost")
        self._bare(target, "--adopt")
        assert _lock(target)["antigravity"] is False
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == "# mine\n"

    def test_a_lock_with_no_choice_but_a_recorded_owner_keeps_the_manifest(self, tmp_path):
        """GDP's shape (its own AGENTS.md, so no bridge to read) with the `antigravity` key gone
        but `antigravity_manifest` kept: the owner is evidence, so nothing is removed."""
        target = _consumer(tmp_path / "owner-only", {"AGENTS.md": "# mine\n"})
        self._bare(target, "--antigravity")
        assert _lock(target)["antigravity_manifest"] == "created"
        _commit_all(target, "install")
        lock_path = target / ".claude" / "sysop.lock"
        data = json.loads(lock_path.read_text(encoding="utf-8"))
        del data["antigravity"]
        lock_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        _commit_all(target, "key gone")
        r = self._bare(target)
        assert "remove: .agents/skills.json" not in r.stdout, r.stdout
        assert "--no-antigravity" not in r.stdout
        assert (target / ".agents" / "skills.json").is_file()
        assert _lock(target)["antigravity"] is True

    def test_a_readopt_over_a_lock_recording_true_keeps_setup_on(self, tmp_path):
        target = _consumer(tmp_path / "readopt-true")
        self._bare(target, "--antigravity")
        _commit_all(target, "install")
        _anchorless(target)
        self._bare(target, "--adopt")
        lock = _lock(target)
        assert lock["antigravity"] is True
        assert "AGENTS.md" in lock["managed_paths"]
        assert ".agents/skills.json" in lock["managed_paths"]

    def test_opt_out_update_sweeps_sysop_only_files_cleanly(self, tmp_path):
        target = _consumer(tmp_path / "sweep")
        _install_ok(target)
        _commit_all(target, "install")

        r = _install_ok(target, "--update", "--no-antigravity")
        assert "remove: AGENTS.md" in r.stdout
        assert "remove: .agents/skills.json" in r.stdout
        assert not (target / "AGENTS.md").exists()
        assert not (target / ".agents" / "skills.json").exists()
        assert _lock(target)["antigravity"] is False

    def test_opt_out_plain_reinstall_removes_sysop_only_files(self, tmp_path):
        target = _consumer(tmp_path / "reinstall-optout")
        _install_ok(target)
        _commit_all(target, "install")

        _install_ok(target, "--no-antigravity")
        assert not (target / "AGENTS.md").exists()
        assert not (target / ".agents" / "skills.json").exists()
        assert _lock(target)["antigravity"] is False


class TestConsumerPreservation:
    def test_preexisting_user_agents_md_is_never_overwritten_or_managed(self, tmp_path):
        user_md = "# My Custom Agent Rules\n\nNever touch this file.\n"
        target = _consumer(tmp_path / "user-agents", {"AGENTS.md": user_md})

        r = _install_ok(target)
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == user_md
        assert "AGENTS.md" not in _lock(target)["managed_paths"]
        assert "skip: AGENTS.md (yours" in r.stdout

        # Opting out must also leave user's AGENTS.md untouched
        _commit_all(target, "install")
        _install_ok(target, "--update", "--no-antigravity")
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == user_md

    def test_consumer_edited_agents_md_is_spared_on_opt_out_sweep(self, tmp_path):
        target = _consumer(tmp_path / "edited-agents")
        _install_ok(target)
        _commit_all(target, "install")

        edited = MANAGED_AGENTS_MD + "\n## Team local rule\nAlways run make lint.\n"
        (target / "AGENTS.md").write_text(edited, encoding="utf-8")
        _commit_all(target, "team edit")

        r = _install_ok(target, "--update", "--no-antigravity")
        assert (target / "AGENTS.md").read_text(encoding="utf-8") == edited
        assert "keep: AGENTS.md" in r.stdout

    def test_consumer_skills_manifest_survives_merge_and_opt_out(self, tmp_path):
        consumer_skills = {
            "inherits": [{"path": "/shared/team-skills.json"}],
            "entries": [{"path": "tools/custom-skills"}],
        }
        target = _consumer(
            tmp_path / "merge-consumer",
            {
                ".agents/skills.json": json.dumps(consumer_skills, indent=2) + "\n",
            },
        )

        _install_ok(target)
        merged_skills = json.loads((target / ".agents" / "skills.json").read_text(encoding="utf-8"))
        assert merged_skills["inherits"] == consumer_skills["inherits"]
        assert {"path": "tools/custom-skills"} in merged_skills["entries"]
        assert {"path": ".claude/skills", "exclude": ["_shared"]} in merged_skills["entries"]
        _commit_all(target, "installed")

        # Opt-out strips ONLY Sysop's exact default entry and preserves consumer entries
        _install_ok(target, "--update", "--no-antigravity")
        after_skills = json.loads((target / ".agents" / "skills.json").read_text(encoding="utf-8"))
        assert after_skills == consumer_skills

    def test_an_existing_skills_entry_is_left_as_written_and_never_swept(self, tmp_path):
        target = _consumer(tmp_path / "per-key-merge")
        _install_ok(target)
        _commit_all(target, "install")

        customized = {
            "entries": [
                {
                    "path": ".claude/skills",
                    "exclude": ["_shared", "report-issues"],
                    "include_only": ["codebase-review", "security-audit"],
                    "x_owner": "team-platform",
                }
            ]
        }
        (target / ".agents" / "skills.json").write_text(
            json.dumps(customized, indent=2) + "\n", encoding="utf-8"
        )
        _commit_all(target, "customize skills entry")

        # --update must preserve consumer's exclude, include_only, and custom fields
        _install_ok(target, "--update")
        after_update = json.loads((target / ".agents" / "skills.json").read_text(encoding="utf-8"))
        assert after_update == customized

        # --update --no-antigravity must NOT sweep or strip a consumer-customized entry
        r = _install_ok(target, "--update", "--no-antigravity")
        assert "keep: .agents/skills.json" in r.stdout
        after_optout = json.loads((target / ".agents" / "skills.json").read_text(encoding="utf-8"))
        assert after_optout == customized

    def test_unchanged_skills_json_keeps_the_consumers_bytes(self, tmp_path):
        """A merge that changes nothing leaves the consumer's own formatting alone: their indent,
        key order and non-ASCII text, not a re-serialized copy (a no-op install must not dirty
        a committed file the consumer wrote)."""
        own = (
            '{\n'
            '    "inherits": [],\n'
            '    "entries": [\n'
            '        {"exclude": ["_shared"], "path": ".claude/skills", "note": "équipe"},\n'
            '        {"path": "tools/skills"}\n'
            '    ]\n'
            '}\n'
        )
        target = _consumer(tmp_path / "own-format", {".agents/skills.json": own})
        r = _install_ok(target)
        assert (target / ".agents" / "skills.json").read_text(encoding="utf-8") == own
        assert ".agents/skills.json (unchanged)" in r.stdout
        _commit_all(target, "install")

        _install_ok(target, "--update")
        assert (target / ".agents" / "skills.json").read_text(encoding="utf-8") == own
        assert _git(target, "status", "--porcelain").stdout == ""

    def test_a_real_merge_keeps_non_ascii_text_unescaped(self, tmp_path):
        own = '{"entries": [{"path": "outils/compétences"}]}\n'
        target = _consumer(tmp_path / "own-non-ascii", {".agents/skills.json": own})
        r = _install_ok(target)
        text = (target / ".agents" / "skills.json").read_text(encoding="utf-8")
        assert "outils/compétences" in text and "\\u00e9" not in text
        assert json.loads(text)["entries"] == [
            {"path": "outils/compétences"},
            {"path": ".claude/skills", "exclude": ["_shared"]},
        ]
        assert "merge: .agents/skills.json" in r.stdout
        _commit_all(target, "install")

        # The opt-out strip rewrites the file too, and keeps the text as written.
        _install_ok(target, "--update", "--no-antigravity")
        text = (target / ".agents" / "skills.json").read_text(encoding="utf-8")
        assert "outils/compétences" in text and "\\u00e9" not in text
        assert json.loads(text) == json.loads(own)

    def test_a_consumer_entry_for_claude_skills_is_never_completed_or_swept(self, tmp_path):
        """A consumer who already pointed agy at `.claude/skills` keeps that entry as written.
        Filling in Sysop's `exclude` would make it equal Sysop's own entry, and the opt-out
        would then delete the consumer's file."""
        own = '{"entries": [{"path": ".claude/skills"}]}\n'
        target = _consumer(tmp_path / "own-claude-skills", {".agents/skills.json": own})
        _install_ok(target)
        assert (target / ".agents" / "skills.json").read_text(encoding="utf-8") == own
        _commit_all(target, "install")

        r = _install_ok(target, "--update", "--no-antigravity")
        assert "remove: .agents/skills.json" not in r.stdout
        assert (target / ".agents" / "skills.json").read_text(encoding="utf-8") == own

    @pytest.mark.parametrize("payload", ["{}\n", '{"entries": []}\n'])
    def test_empty_skills_json_is_not_counted_as_ours_or_swept_on_opt_out(self, tmp_path, payload):
        target = _consumer(tmp_path / "empty-skills")
        _install_ok(target)
        _commit_all(target, "install")

        # Consumer replaces .agents/skills.json with empty object or empty entries list
        (target / ".agents" / "skills.json").write_text(payload, encoding="utf-8")
        _commit_all(target, "empty manifest")

        r = _install_ok(target, "--update", "--no-antigravity")
        assert (target / ".agents" / "skills.json").is_file()
        assert (target / ".agents" / "skills.json").read_text(encoding="utf-8") == payload
        assert "keep: .agents/skills.json" in r.stdout
        assert "remove: .agents/skills.json" not in r.stdout


class TestPreflightAndDryRun:
    def test_dry_run_writes_nothing(self, tmp_path):
        target = _consumer(tmp_path / "dry")
        before = _tree_digest(target)

        r = _install_ok(target, "--dry-run")
        assert "antigravity setup" in r.stdout
        assert _tree_digest(target) == before

    @pytest.mark.parametrize("bad_content", ["{ not json\n", '{"entries": "not-a-list"}\n'])
    def test_malformed_skills_json_refuses_before_any_mutation(self, tmp_path, bad_content):
        target = _consumer(tmp_path / "bad-skills", {".agents/skills.json": bad_content})
        before = _tree_digest(target)

        r = _install(target)
        assert r.returncode != 0
        assert ".agents/skills.json" in r.stderr
        assert "--no-antigravity" in r.stderr
        assert _tree_digest(target) == before

    @pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root writes a 0444 file")
    def test_read_only_skills_json_refuses_before_any_mutation(self, tmp_path):
        target = _consumer(tmp_path / "ro-skills", {".agents/skills.json": '{"entries": []}\n'})
        manifest = target / ".agents" / "skills.json"
        manifest.chmod(0o444)
        try:
            before = _tree_digest(target)
            r = _install(target)
            assert r.returncode != 0
            assert "skills.json is not writable" in r.stdout + r.stderr
            assert _tree_digest(target) == before, "nothing may be written before the refusal"
        finally:
            manifest.chmod(0o644)

    def test_dry_run_reports_an_unchanged_manifest_as_the_real_run_does(self, tmp_path):
        target = _consumer(tmp_path / "dry-unchanged")
        _install_ok(target)
        _commit_all(target, "install")
        before = _tree_digest(target)
        dry = _install_ok(target, "--update", "--dry-run")
        assert ".agents/skills.json (unchanged)" in dry.stdout
        assert "merge: .agents/skills.json" not in dry.stdout
        assert _tree_digest(target) == before
        real = _install_ok(target, "--update")
        assert ".agents/skills.json (unchanged)" in real.stdout

    def test_reconstruct_old_install_never_forwards_antigravity_flags(self):
        body = INSTALL_SH.read_text(encoding="utf-8")
        start = body.index("reconstruct_old_install() {")
        end = body.index("\ndetect_committed_divergence()", start)
        assert "--no-antigravity" not in body[start:end]
        assert "--antigravity" not in body[start:end]


class TestRecordedOwnership:
    """Opt-out acts on what the lock records Sysop did to `.agents/skills.json`
    (`antigravity_manifest`), never on the file's content alone: a consumer's own
    `{}` or own copy of Sysop's entry is byte-identical to what Sysop writes."""

    def test_the_lock_records_what_sysop_did_to_the_manifest(self, tmp_path):
        fresh = _consumer(tmp_path / "fresh")
        _install_ok(fresh)
        assert _lock(fresh)["antigravity_manifest"] == "created"

        theirs = _consumer(tmp_path / "theirs", {".agents/skills.json": '{"entries": [{"path": "mine"}]}\n'})
        _install_ok(theirs)
        assert _lock(theirs)["antigravity_manifest"] == "entry"

        had_entry = _consumer(
            tmp_path / "had-entry", {".agents/skills.json": '{"entries": [{"path": ".claude/skills"}]}\n'}
        )
        _install_ok(had_entry)
        assert "antigravity_manifest" not in _lock(had_entry)

        off = _consumer(tmp_path / "off")
        _install_ok(off, "--no-antigravity")
        assert "antigravity_manifest" not in _lock(off)

    def test_an_adopted_lost_lock_records_no_owner_so_opt_out_keeps_the_file(self, tmp_path):
        """A lost lock leaves no record of who wrote the manifest, so `--adopt` records none,
        and a later opt-out leaves the file exactly as it is rather than guess.
        (A byte-identical re-adopt keeps the key: `test_install_no_anchor.py`.)"""
        target = _consumer(tmp_path / "lost-lock")
        _install_ok(target)
        _commit_all(target, "install")
        _git(target, "rm", "-q", ".claude/sysop.lock")
        _commit_all(target, "lose the lock")
        _install_ok(target, "--adopt")
        assert "antigravity_manifest" not in _lock(target)
        _commit_all(target, "adopted")

        before = (target / ".agents" / "skills.json").read_bytes()
        _install_ok(target, "--update", "--no-antigravity")
        assert (target / ".agents" / "skills.json").read_bytes() == before
        assert ".agents/skills.json" not in _lock(target)["managed_paths"]

    @pytest.mark.parametrize("payload", ["{}\n", '{"entries": []}\n', '{"entries": null}\n'])
    @pytest.mark.parametrize("route", [("--update", "--no-antigravity"), ("--no-antigravity",)])
    def test_a_consumers_own_empty_manifest_survives_opt_out(self, tmp_path, payload, route):
        target = _consumer(tmp_path / "own-empty", {".agents/skills.json": payload})
        _install_ok(target)
        assert _lock(target)["antigravity_manifest"] == "entry"
        _commit_all(target, "install")

        r = _install_ok(target, *route)
        assert "remove: .agents/skills.json" not in r.stdout
        manifest = target / ".agents" / "skills.json"
        assert manifest.is_file(), "the consumer's own manifest was deleted"
        assert json.loads(manifest.read_text(encoding="utf-8")).get("entries") in (None, [])

    def test_a_consumers_own_copy_of_sysops_entry_is_not_stripped(self, tmp_path):
        own = '{"entries": [{"exclude": ["_shared"], "path": ".claude/skills"}, {"path": "mine"}]}\n'
        target = _consumer(tmp_path / "own-copy", {".agents/skills.json": own})
        r = _install_ok(target)
        assert ".agents/skills.json (unchanged)" in r.stdout
        _commit_all(target, "install")

        for route in (("--no-antigravity",), ("--update", "--no-antigravity")):
            _install_ok(target, *route)
            assert (target / ".agents" / "skills.json").read_text(encoding="utf-8") == own

    def test_a_sysop_created_file_with_consumer_entries_is_stripped_not_deleted(self, tmp_path):
        target = _consumer(tmp_path / "created-then-added")
        _install_ok(target)
        manifest = target / ".agents" / "skills.json"
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["entries"].append({"path": "mine"})
        manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        _commit_all(target, "install + mine")

        r = _install_ok(target, "--update", "--no-antigravity")
        assert "strip: Sysop's entry removed from .agents/skills.json" in r.stdout
        assert json.loads(manifest.read_text(encoding="utf-8")) == {"entries": [{"path": "mine"}]}
        # The sweep's keep note agrees with the lock and the strip line above it.
        assert "not recorded as a file Sysop created" not in r.stdout
        assert "⚠ keep: .agents/skills.json (Sysop created it, but it no longer holds only Sysop's entry" in r.stdout


class TestPathsSysopDoesNotWrite:
    def test_a_symlinked_manifest_is_never_written_through(self, tmp_path):
        outside = tmp_path / "outside"
        outside.mkdir()
        team = outside / "team.json"
        team.write_text('{"entries": [{"path": "team"}]}\n', encoding="utf-8")
        target = _consumer(tmp_path / "linked-manifest")
        (target / ".agents").mkdir()
        (target / ".agents" / "skills.json").symlink_to(team)
        _commit_all(target, "link")

        r = _install_ok(target, "--no-codex-links")
        assert "skip: .agents/skills.json (a symlink" in r.stdout
        assert team.read_text(encoding="utf-8") == '{"entries": [{"path": "team"}]}\n'
        assert ".agents/skills.json" not in _lock(target)["managed_paths"]
        _commit_all(target, "install")
        _install_ok(target, "--no-codex-links", "--no-antigravity")
        assert team.read_text(encoding="utf-8") == '{"entries": [{"path": "team"}]}\n'

    def test_an_agents_dir_outside_the_target_is_never_written(self, tmp_path):
        outside = tmp_path / "outside-agents"
        outside.mkdir()
        (outside / "skills.json").write_text('{"entries": [{"path": "team"}]}\n', encoding="utf-8")
        target = _consumer(tmp_path / "linked-dir")
        (target / ".agents").symlink_to(outside)
        _commit_all(target, "link")

        r = _install_ok(target, "--no-codex-links")
        assert "skip: .agents/skills.json (.agents resolves outside the target" in r.stdout
        assert (outside / "skills.json").read_text(encoding="utf-8") == '{"entries": [{"path": "team"}]}\n'
        _commit_all(target, "install")
        _install_ok(target, "--no-codex-links", "--no-antigravity")
        assert sorted(p.name for p in outside.iterdir()) == ["skills.json"]
        assert (outside / "skills.json").read_text(encoding="utf-8") == '{"entries": [{"path": "team"}]}\n'

    def test_a_dangling_agents_md_symlink_is_not_written_through(self, tmp_path):
        target = _consumer(tmp_path / "dangling-agents-md")
        (target / "AGENTS.md").symlink_to(tmp_path / "nowhere.md")
        _commit_all(target, "dangling")
        r = _install_ok(target)
        assert "skip: AGENTS.md (a symlink" in r.stdout
        assert not (tmp_path / "nowhere.md").exists()
        assert "AGENTS.md" not in _lock(target)["managed_paths"]


class TestManifestEdges:
    def test_a_manifest_with_a_byte_order_mark_is_read(self, tmp_path):
        target = _consumer(tmp_path / "bom")
        (target / ".agents").mkdir()
        (target / ".agents" / "skills.json").write_bytes(b'\xef\xbb\xbf{"entries": [{"path": "mine"}]}\n')
        _commit_all(target, "bom")
        _install_ok(target)
        data = json.loads((target / ".agents" / "skills.json").read_text(encoding="utf-8-sig"))
        assert data["entries"] == [{"path": "mine"}, {"path": ".claude/skills", "exclude": ["_shared"]}]

    @pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root writes a 0444 file")
    def test_a_read_only_manifest_that_needs_no_change_does_not_block(self, tmp_path):
        own = '{"entries": [{"path": ".claude/skills"}]}\n'
        target = _consumer(tmp_path / "ro-has-entry", {".agents/skills.json": own})
        manifest = target / ".agents" / "skills.json"
        manifest.chmod(0o444)
        try:
            r = _install_ok(target)
            assert ".agents/skills.json (unchanged)" in r.stdout
            assert manifest.read_text(encoding="utf-8") == own
        finally:
            manifest.chmod(0o644)

    def test_a_dry_run_opt_out_names_what_it_would_remove(self, tmp_path):
        target = _consumer(tmp_path / "dry-optout")
        _install_ok(target)
        _commit_all(target, "install")
        before = _tree_digest(target)
        r = _install_ok(target, "--no-antigravity", "--dry-run")
        assert "remove: AGENTS.md (antigravity disabled) (planned)" in r.stdout
        assert "remove: .agents/skills.json (antigravity disabled) (planned)" in r.stdout
        assert _tree_digest(target) == before

    def test_the_summary_names_only_what_was_written(self, tmp_path):
        target = _consumer(tmp_path / "summary", {"AGENTS.md": "# mine\n"})
        r = _install_ok(target)
        assert "Antigravity: .agents/skills.json" in r.stdout
        assert "AGENTS.md bridge" not in r.stdout


class TestUpdateLeavesTheManifestToTheConsumer:
    def test_a_dirty_manifest_is_not_snapshotted_or_overwritten(self, tmp_path):
        target = _consumer(tmp_path / "dirty-manifest")
        _install_ok(target)
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        dirty = '{"entries": [{"path": ".claude/skills", "exclude": ["_shared", "x"]}]}\n'
        manifest.write_text(dirty, encoding="utf-8")
        (target / "AGENTS.md").write_text(MANAGED_AGENTS_MD + "local line\n", encoding="utf-8")
        _install_ok(target, "--update")
        assert manifest.read_text(encoding="utf-8") == dirty
        shas = _git(target, "log", "--format=%H", "--grep=^sysop: pre-update snapshot").stdout.split()
        for sha in shas:
            files = _git(target, "show", "--name-only", "--format=", sha).stdout.split()
            assert ".agents/skills.json" not in files and "AGENTS.md" not in files, files
        assert _git(target, "status", "--porcelain", "--", ".agents/skills.json", "AGENTS.md").stdout.strip()

    def test_a_committed_manifest_edit_is_not_reported_as_divergence(self, tmp_path):
        target = _consumer(tmp_path / "committed-manifest")
        _install_ok(target)
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        manifest.write_text('{"entries": [{"path": ".claude/skills", "exclude": ["_shared", "x"]}]}\n', encoding="utf-8")
        _commit_all(target, "customize")
        r = _install_ok(target, "--update")
        assert ".agents/skills.json  (+" not in r.stdout


class TestOwnerIsWhatTheRunDid:
    """Round 2's shapes: the owner is what a run wrote, never what it would write, and a file
    that exists is never recorded as created by Sysop."""

    def test_adopting_a_lost_lock_with_no_manifest_records_no_owner(self, tmp_path):
        target = _consumer(tmp_path / "adopt-no-file")
        _install_ok(target, "--no-antigravity", "--no-codex-links")
        _commit_all(target, "install")
        _git(target, "rm", "-q", ".claude/sysop.lock")
        _commit_all(target, "lose the lock")
        _install_ok(target, "--adopt")
        assert "antigravity_manifest" not in _lock(target)
        _commit_all(target, "adopted")

        (target / ".agents").mkdir()
        (target / ".agents" / "skills.json").write_text("{}\n", encoding="utf-8")
        _commit_all(target, "consumer: own empty manifest")
        _install_ok(target, "--update")
        assert _lock(target)["antigravity_manifest"] == "entry"
        _commit_all(target, "update")
        _install_ok(target, "--update", "--no-antigravity")
        assert (target / ".agents" / "skills.json").is_file(), "the consumer's own {} was deleted"

    def test_a_consumer_file_replacing_sysops_is_recorded_as_entry(self, tmp_path):
        target = _consumer(tmp_path / "replaced")
        _install_ok(target)
        assert _lock(target)["antigravity_manifest"] == "created"
        _commit_all(target, "install")
        (target / ".agents" / "skills.json").write_text("{}\n", encoding="utf-8")
        _commit_all(target, "consumer: replace with own {}")
        _install_ok(target, "--update")
        assert _lock(target)["antigravity_manifest"] == "entry"
        _commit_all(target, "update")
        _install_ok(target, "--update", "--no-antigravity")
        assert (target / ".agents" / "skills.json").is_file()

    def test_a_consumer_entry_sysop_did_not_add_is_not_managed_or_named(self, tmp_path):
        own = '{"entries": [{"path": ".claude/skills", "exclude": ["_shared"]}]}\n'
        target = _consumer(tmp_path / "own-exact", {".agents/skills.json": own})
        r = _install_ok(target)
        assert ".agents/skills.json" not in _lock(target)["managed_paths"]
        assert "Antigravity: AGENTS.md bridge" in r.stdout
        assert "Antigravity: AGENTS.md bridge + .agents/skills.json" not in r.stdout

    def test_a_strip_that_cannot_read_the_file_warns_and_keeps_the_record(self, tmp_path):
        target = _consumer(tmp_path / "strip-fails", {".agents/skills.json": '{"entries": [{"path": "mine"}]}\n'})
        _install_ok(target)
        assert _lock(target)["antigravity_manifest"] == "entry"
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        good = manifest.read_text(encoding="utf-8")
        manifest.write_text(good.replace('"mine"\n    }', '"mine"\n    },'), encoding="utf-8")
        assert manifest.read_text(encoding="utf-8") != good, "the fixture failed to break the JSON"
        _commit_all(target, "a broken manifest")
        r = _install_ok(target, "--no-antigravity")
        assert "could not be read or written" in r.stdout
        assert _lock(target)["antigravity_manifest"] == "entry"

        manifest.write_text(good, encoding="utf-8")
        _commit_all(target, "the manifest fixed")
        r = _install_ok(target, "--no-antigravity")
        assert "strip: Sysop's entry removed" in r.stdout
        assert json.loads(manifest.read_text(encoding="utf-8")) == {"entries": [{"path": "mine"}]}
        assert "antigravity_manifest" not in _lock(target)

    @pytest.mark.parametrize("route", [("--update",), ()], ids=["update", "reinstall"])
    def test_a_failed_opt_out_on_a_created_file_keeps_it_managed_and_the_retry_removes_it(
        self, tmp_path, route
    ):
        target = _consumer(tmp_path / "created-strip-fails")
        _install_ok(target)
        assert _lock(target)["antigravity_manifest"] == "created"
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        good = manifest.read_text(encoding="utf-8")
        manifest.write_text(good.rstrip() + ",\n", encoding="utf-8")
        _commit_all(target, "a broken manifest")
        r = _install_ok(target, *route, "--no-antigravity")
        assert "could not be read or written" in r.stdout
        assert "so Sysop's entry was not removed" in r.stdout
        assert "not recorded as a file Sysop created" not in r.stdout
        lock = _lock(target)
        assert lock["antigravity_manifest"] == "created"
        assert ".agents/skills.json" in lock["managed_paths"], "the retry would have no path to sweep"

        manifest.write_text(good, encoding="utf-8")
        _commit_all(target, "the manifest fixed")
        _install_ok(target, *route, "--no-antigravity")
        assert not manifest.exists(), "Sysop's created file was stranded after the retry"
        lock = _lock(target)
        assert "antigravity_manifest" not in lock
        assert ".agents/skills.json" not in lock["managed_paths"]

    def test_a_dry_run_opt_out_does_not_strip(self, tmp_path):
        target = _consumer(tmp_path / "dry-strip", {".agents/skills.json": '{"entries": [{"path": "mine"}]}\n'})
        _install_ok(target)
        _commit_all(target, "install")
        before = (target / ".agents" / "skills.json").read_bytes()
        r = _install_ok(target, "--no-antigravity", "--dry-run")
        assert "strip: Sysop's entry removed from .agents/skills.json (the file and your entries kept) (planned)" in r.stdout
        assert (target / ".agents" / "skills.json").read_bytes() == before

    def test_the_strip_reads_a_byte_order_mark(self, tmp_path):
        target = _consumer(tmp_path / "bom-strip")
        (target / ".agents").mkdir()
        (target / ".agents" / "skills.json").write_bytes(b'\xef\xbb\xbf{"entries": [{"path": "mine"}]}\n')
        _commit_all(target, "bom")
        _install_ok(target)
        assert _lock(target)["antigravity_manifest"] == "entry"
        raw = (target / ".agents" / "skills.json").read_bytes()
        (target / ".agents" / "skills.json").write_bytes(b"\xef\xbb\xbf" + raw)
        _commit_all(target, "install, bom kept")
        _install_ok(target, "--no-antigravity")
        data = json.loads((target / ".agents" / "skills.json").read_text(encoding="utf-8-sig"))
        assert data == {"entries": [{"path": "mine"}]}


def _anchorless(target: Path) -> None:
    """Make the lock's anchor `unknown`, the one state `--adopt` rebuilds in place."""
    lock_path = target / ".claude" / "sysop.lock"
    data = json.loads(lock_path.read_text(encoding="utf-8"))
    data["sysop_commit"] = "unknown"
    lock_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    _commit_all(target, "anchorless lock")


CODEX_LINKS = (".agents/skills/codebase-review", ".agents/skills/security-audit")


class TestReadoptKeepsWhatTheLockRecorded:
    """Phase 507's round: a re-adopt (a readable lock with no anchor) carries the lock's opt-outs
    forward, as it does its packs, and an opt-out under `--adopt` keeps what the prior lock
    recorded instead of planning a removal it never makes."""

    def test_a_plain_readopt_keeps_both_opt_outs(self, tmp_path):
        target = _consumer(tmp_path / "readopt-optouts")
        _install_ok(target, "--no-antigravity", "--no-codex-links")
        _commit_all(target, "install")
        _anchorless(target)
        r = _install_ok(target, "--adopt")
        lock = _lock(target)
        assert lock["antigravity"] is False and lock["codex_links"] is False, r.stdout
        assert "AGENTS.md" not in lock["managed_paths"]
        _commit_all(target, "adopted")
        _install_ok(target, "--update")
        assert not (target / "AGENTS.md").exists()
        assert not (target / ".agents").exists()

    @pytest.mark.parametrize("owner", ["created", "entry"])
    def test_a_readopt_that_opts_out_keeps_the_record_and_the_update_removes_it(self, tmp_path, owner):
        files = {".agents/skills.json": '{"entries": [{"path": "mine"}]}\n'} if owner == "entry" else None
        target = _consumer(tmp_path / f"readopt-{owner}", files)
        _install_ok(target, "--codex-links")
        assert _lock(target)["antigravity_manifest"] == owner
        _commit_all(target, "install")
        _anchorless(target)
        _install_ok(target, "--adopt", "--no-antigravity", "--no-codex-links")
        lock = _lock(target)
        assert lock["antigravity"] is False
        assert lock.get("antigravity_manifest") == owner, "adopt dropped the owner it never acted on"
        for p in ("AGENTS.md", ".agents/skills.json", *CODEX_LINKS):
            assert p in lock["managed_paths"], f"adopt dropped {p}, so no later run removes it"
        _commit_all(target, "adopted")

        _install_ok(target, "--update")
        assert not (target / "AGENTS.md").exists()
        for p in CODEX_LINKS:
            assert not (target / p).is_symlink(), f"{p} was stranded"
        manifest = target / ".agents" / "skills.json"
        if owner == "created":
            assert not manifest.exists()
        else:
            assert json.loads(manifest.read_text(encoding="utf-8")) == {"entries": [{"path": "mine"}]}
        lock = _lock(target)
        assert "antigravity_manifest" not in lock
        assert ".agents/skills.json" not in lock["managed_paths"]

    def test_a_failed_opt_out_survives_a_readopt_and_the_retry_removes_it(self, tmp_path):
        target = _consumer(tmp_path / "readopt-after-failed-strip")
        _install_ok(target)
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        good = manifest.read_text(encoding="utf-8")
        manifest.write_text(good.rstrip() + ",\n", encoding="utf-8")
        _commit_all(target, "a broken manifest")
        _install_ok(target, "--update", "--no-antigravity")
        manifest.write_text(good, encoding="utf-8")
        _commit_all(target, "the manifest fixed")
        _anchorless(target)
        _install_ok(target, "--adopt")
        lock = _lock(target)
        assert lock["antigravity"] is False
        assert lock.get("antigravity_manifest") == "created"
        assert ".agents/skills.json" in lock["managed_paths"]
        _commit_all(target, "adopted")
        _install_ok(target, "--update")
        assert not manifest.exists(), "Sysop's created file was stranded by the re-adopt"
        assert "antigravity_manifest" not in _lock(target)


class TestStripEdges:
    """Phase 507's round: the opt-out's messages and arms agree with what the file is."""

    def test_a_dry_run_and_a_real_run_agree_on_an_unwritable_manifest(self, tmp_path):
        target = _consumer(tmp_path / "ro-strip", {".agents/skills.json": '{"entries": [{"path": "mine"}]}\n'})
        _install_ok(target)
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        manifest.chmod(0o444)
        try:
            dry = _install_ok(target, "--update", "--no-antigravity", "--dry-run")
            assert "could not be read or written" in dry.stdout
            assert "strip: Sysop's entry removed" not in dry.stdout
            real = _install_ok(target, "--update", "--no-antigravity")
            assert "could not be read or written" in real.stdout
        finally:
            manifest.chmod(0o644)

    @pytest.mark.parametrize("route", [("--update",), ()], ids=["update", "reinstall"])
    def test_an_empty_manifest_has_nothing_to_strip(self, tmp_path, route):
        target = _consumer(tmp_path / "empty-strip")
        _install_ok(target)
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        manifest.write_text("", encoding="utf-8")
        _commit_all(target, "emptied to zero bytes")
        r = _install_ok(target, *route, "--no-antigravity")
        assert "could not be read or written" not in r.stdout
        assert manifest.exists() and manifest.read_text(encoding="utf-8") == ""
        lock = _lock(target)
        assert "antigravity_manifest" not in lock
        assert ".agents/skills.json" not in lock["managed_paths"]

    def test_a_symlinked_manifest_gets_a_true_keep_note(self, tmp_path):
        target = _consumer(tmp_path / "symlink-note")
        _install_ok(target)
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        body = manifest.read_text(encoding="utf-8")
        manifest.unlink()
        (target / "real.json").write_text(body, encoding="utf-8")
        manifest.symlink_to("../real.json")
        _commit_all(target, "a symlinked manifest")
        r = _install_ok(target, "--update", "--no-antigravity")
        assert "⚠ keep: .agents/skills.json (a symlink or not a regular file" in r.stdout
        assert "no longer holds only Sysop's entry" not in r.stdout
        assert manifest.is_symlink()

    def test_a_manifest_deleted_after_a_failed_opt_out_clears_the_record(self, tmp_path):
        target = _consumer(tmp_path / "delete-after-fail")
        _install_ok(target)
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        manifest.write_text("{,\n", encoding="utf-8")
        _commit_all(target, "a broken manifest")
        r = _install_ok(target, "--update", "--no-antigravity")
        assert "fix or delete the file" in r.stdout
        _git(target, "rm", "-q", ".agents/skills.json")
        _commit_all(target, "deleted")
        _install_ok(target, "--update", "--no-antigravity")
        lock = _lock(target)
        assert "antigravity_manifest" not in lock
        assert ".agents/skills.json" not in lock["managed_paths"]


SYSOP_ENTRY_ONLY = '{"entries": [{"path": ".claude/skills", "exclude": ["_shared"]}]}\n'


class TestAdoptRecordsOnlyWhatIsThere:
    """Phase 508 (the `agy` session's report on 507): `--adopt` writes nothing, so it can keep a
    prior owner only for a manifest that still holds Sysop's entry. Copied onto a file that is gone
    or holds nothing of Sysop's, the owner later deleted a consumer's own identical file."""

    @pytest.mark.parametrize(
        "before,adopt_flags",
        [
            ("deleted", ()),
            ("emptied", ()),
            ("deleted", ("--no-antigravity",)),
            ("emptied", ("--no-antigravity",)),
            # With setup on, `--adopt` over a zero-byte manifest stops at "merge failed".
            ("zero-byte", ("--no-antigravity",)),
        ],
        ids=["deleted-on", "emptied-on", "deleted-opt-out", "emptied-opt-out", "zero-byte-opt-out"],
    )
    def test_a_readopt_keeps_no_owner_for_a_manifest_without_sysops_entry(
        self, tmp_path, before, adopt_flags
    ):
        target = _consumer(tmp_path / f"adopt-{before}")
        _install_ok(target)
        assert _lock(target)["antigravity_manifest"] == "created"
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        if before == "deleted":
            _git(target, "rm", "-q", ".agents/skills.json")
        else:
            manifest.write_text("{}\n" if before == "emptied" else "", encoding="utf-8")
        _commit_all(target, f"consumer: manifest {before}")
        _anchorless(target)
        _install_ok(target, "--adopt", *adopt_flags)
        lock = _lock(target)
        assert "antigravity_manifest" not in lock, "adopt kept an owner for a file Sysop has nothing in"
        assert ".agents/skills.json" not in lock["managed_paths"]
        _commit_all(target, "adopted")

        manifest.parent.mkdir(exist_ok=True)
        manifest.write_text(SYSOP_ENTRY_ONLY, encoding="utf-8")
        _commit_all(target, "consumer: own manifest, identical to Sysop's")
        _install_ok(target, "--update", "--no-antigravity")
        assert manifest.read_text(encoding="utf-8") == SYSOP_ENTRY_ONLY, "the consumer's own file was removed"

    @pytest.mark.parametrize("shape", ["invalid-json", "top-level-list", "entries-not-a-list"])
    def test_a_readopt_over_a_still_broken_manifest_keeps_the_record(self, tmp_path, shape):
        target = _consumer(tmp_path / f"adopt-broken-{shape}")
        _install_ok(target)
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        good = manifest.read_text(encoding="utf-8")
        entry = {"path": ".claude/skills", "exclude": ["_shared"]}
        broken = {
            "invalid-json": good.rstrip() + ",\n",
            "top-level-list": json.dumps([entry]) + "\n",
            "entries-not-a-list": json.dumps({"entries": entry}) + "\n",
        }[shape]
        manifest.write_text(broken, encoding="utf-8")
        _commit_all(target, "a broken manifest")
        _install_ok(target, "--update", "--no-antigravity")
        _anchorless(target)
        _install_ok(target, "--adopt")
        lock = _lock(target)
        assert lock.get("antigravity_manifest") == "created"
        assert ".agents/skills.json" in lock["managed_paths"]
        _commit_all(target, "adopted")
        manifest.write_text(good, encoding="utf-8")
        _commit_all(target, "the manifest fixed")
        _install_ok(target, "--update")
        assert not manifest.exists(), "Sysop's created file was stranded by the re-adopt"

    @pytest.mark.parametrize("adopt_flags", [(), ("--no-antigravity",)], ids=["on", "opt-out"])
    def test_both_adopt_arms_keep_the_owner_for_an_edited_sysop_entry(self, tmp_path, adopt_flags):
        """Wade's ruling (Phase 508): an edited `.claude/skills` entry is still Sysop's, in every
        path, so both `--adopt` arms keep the owner as a plain `--update` does."""
        target = _consumer(tmp_path / "adopt-edited")
        _install_ok(target)
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        manifest.write_text('{"entries": [{"path": ".claude/skills"}]}\n', encoding="utf-8")
        _commit_all(target, "consumer: Sysop's entry edited")
        _anchorless(target)
        _install_ok(target, "--adopt", *adopt_flags)
        lock = _lock(target)
        assert lock.get("antigravity_manifest") == "created"
        assert ".agents/skills.json" in lock["managed_paths"]


class TestAdoptMergeRefusesWhatPreflightRefuses:
    """Phase 509 (the `agy` session's report on 508): `--adopt` runs before `preflight_antigravity`,
    so the merge was its only shape check. It coerced a non-object, or a non-list `entries`, to a
    manifest with no entry and exited 0, which 508 reads as "no entry, no owner", dropping the record."""

    @pytest.mark.parametrize(
        "payload",
        ["[]\n", "null\n", '{"entries": "oops"}\n', '{"entries": {"a": 1}}\n'],
        ids=["list", "null", "entries-string", "entries-object"],
    )
    def test_a_setup_on_readopt_over_a_wrong_shape_refuses_and_keeps_the_lock(self, tmp_path, payload):
        target = _consumer(tmp_path / "adopt-shape")
        _install_ok(target)
        _commit_all(target, "install")
        (target / ".agents" / "skills.json").write_text(payload, encoding="utf-8")
        _commit_all(target, "a wrong-shaped manifest")
        _anchorless(target)
        before = (target / ".claude" / "sysop.lock").read_bytes()
        r = _install(target, "--adopt")
        assert r.returncode != 0, r.stdout + r.stderr
        assert "not a valid skills.json object" in r.stdout + r.stderr
        assert "Traceback" not in r.stdout + r.stderr
        assert (target / ".claude" / "sysop.lock").read_bytes() == before, "the refused adopt wrote the lock"

    def test_a_plain_update_still_refuses_the_same_shapes_at_preflight(self, tmp_path):
        target = _consumer(tmp_path / "update-shape")
        _install_ok(target)
        _commit_all(target, "install")
        (target / ".agents" / "skills.json").write_text("[]\n", encoding="utf-8")
        _commit_all(target, "a wrong-shaped manifest")
        r = _install(target, "--update")
        assert r.returncode != 0
        # The preflight's own wording: the merge now says "not a valid skills.json object" too.
        assert "exists but is not a valid skills.json object" in r.stdout + r.stderr

    @pytest.mark.parametrize("shape", ["manifest-is-a-directory", "agents-is-a-file"])
    def test_a_setup_on_readopt_refuses_what_the_preflight_refuses_on_disk(self, tmp_path, shape):
        target = _consumer(tmp_path / f"adopt-{shape}")
        _install_ok(target, "--no-codex-links")
        _commit_all(target, "install")
        _git(target, "rm", "-rq", ".agents")
        if shape == "manifest-is-a-directory":
            (target / ".agents" / "skills.json").mkdir(parents=True)
            (target / ".agents" / "skills.json" / "keep").write_text("x\n", encoding="utf-8")
        else:
            (target / ".agents").write_text("not a directory\n", encoding="utf-8")
        _commit_all(target, f"consumer: {shape}")
        _anchorless(target)
        before = (target / ".claude" / "sysop.lock").read_bytes()
        r = _install(target, "--adopt", "--no-codex-links")
        assert r.returncode != 0, r.stdout + r.stderr
        assert (target / ".claude" / "sysop.lock").read_bytes() == before


def _deep_manifest(depth: int) -> str:
    deep: object = 0
    for _ in range(depth):
        deep = {"x": deep}
    entry = {"path": ".claude/skills", "exclude": ["_shared"]}
    return json.dumps({"entries": [entry], "x": deep}) + "\n"


class TestDeeplyNestedManifest:
    """Phase 509's round: nesting the merge cannot copy, or the strip cannot write back, is refused
    before any write, and never truncates the consumer's file."""

    def test_a_fresh_install_refuses_before_writing_anything(self, tmp_path):
        target = _consumer(tmp_path / "deep-fresh", {".agents/skills.json": _deep_manifest(5000)})
        before = _tree_digest(target)
        r = _install(target)
        assert r.returncode != 0
        assert "not a valid skills.json object" in r.stdout + r.stderr
        assert "Traceback" not in r.stdout + r.stderr
        assert _tree_digest(target) == before, "the install wrote files before refusing"

    @pytest.mark.parametrize("tag", ["AGYSKSTRIPPY", "AGYSKWRITEPY"])
    def test_a_write_that_cannot_serialize_leaves_the_file_untouched(self, tmp_path, tag):
        """Opening for write truncates, so the scripts serialize first. Driven by forcing the
        serializer to fail: the depth at which it really fails depends on the Python version."""
        script = _heredoc(tag)
        manifest = tmp_path / "skills.json"
        body = '{"entries": [{"path": ".claude/skills", "exclude": ["_shared"]}, {"path": "mine"}]}\n'
        if tag == "AGYSKWRITEPY":
            body = '{"entries": [{"path": "mine"}]}\n'
        manifest.write_text(body, encoding="utf-8")
        harness = (
            "import json, sys\n"
            "def boom(*a, **k):\n    raise RecursionError('forced')\n"
            "json.dump = boom\njson.dumps = boom\n"
            "sys.argv = ['-', sys.argv[1], '0']\n"
            "exec(compile(open(sys.argv_script).read(), '<heredoc>', 'exec'), {'__name__': '__main__'})\n"
        ).replace("sys.argv_script", repr(str(tmp_path / "script.py")))
        (tmp_path / "script.py").write_text(script, encoding="utf-8")
        r = subprocess.run([sys.executable, "-c", harness, str(manifest)], capture_output=True, text=True)
        assert r.returncode != 0, "a forced serializer failure was reported as success"
        assert manifest.read_text(encoding="utf-8") == body, "the script truncated the file"

    @pytest.mark.parametrize("payload", ["[]\n", "null\n", '{"entries": "oops"}\n'], ids=["list", "null", "entries-string"])
    def test_the_merge_itself_refuses_a_wrong_shape(self, tmp_path, payload):
        """Behind the preflight on every route today; kept so the merge never coerces a file."""
        manifest = tmp_path / "skills.json"
        manifest.write_text(payload, encoding="utf-8")
        r = subprocess.run(
            [sys.executable, "-", str(manifest), "1"], input=_heredoc("AGYSKWRITEPY"),
            capture_output=True, text=True,
        )
        assert r.returncode == 1
        assert "not a valid skills.json object" in r.stderr
        assert "Traceback" not in r.stderr


# A manifest key the shim below decodes as too deep: how deep a real file must be before
# json.loads fails depends on the Python version (996 on 3.9.6; past 10,000 on 3.14.4).
FORCE_DEEP = "__sysop_test_nested_too_deep__"
_DEEP_SHIM = f"""import json
_loads = json.loads
def loads(s, *a, **k):
    if {FORCE_DEEP!r} in (s.decode("utf-8", "replace") if isinstance(s, (bytes, bytearray)) else s):
        raise RecursionError("maximum recursion depth exceeded while decoding a JSON array")
    return _loads(s, *a, **k)
json.loads = loads
"""


class TestNestingJsonCannotDecode:
    """Phase 510 (the `agy` session's report on 509, measured on Python 3.9.6): json.load raises
    RecursionError on nesting it cannot decode, and three readers did not catch it. Under `--adopt`
    the uncaught error exited 1, read as "holds no Sysop entry", and the manifest's record was
    dropped. Driven through a `sitecustomize` that makes json.loads fail on a marker key."""

    @pytest.mark.parametrize(
        "route", [("--adopt", "--no-antigravity"), ("--update", "--no-antigravity")], ids=["adopt", "update"]
    )
    def test_an_opt_out_keeps_the_record_and_prints_no_traceback(self, tmp_path, monkeypatch, route):
        target = _consumer(tmp_path / f"deep-{route[0][2:]}")
        _install_ok(target)
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        body = {"entries": [{"path": ".claude/skills", "exclude": ["_shared"]}, {"path": "mine"}]}
        manifest.write_text(json.dumps({**body, FORCE_DEEP: 1}) + "\n", encoding="utf-8")
        _commit_all(target, "consumer: a manifest json cannot decode")
        if route[0] == "--adopt":
            _anchorless(target)
        before = manifest.read_bytes()
        shim = tmp_path / "deep-shim"
        shim.mkdir()
        (shim / "sitecustomize.py").write_text(_DEEP_SHIM, encoding="utf-8")
        monkeypatch.setenv("PYTHONPATH", str(shim))
        r = _install_ok(target, *route)
        monkeypatch.delenv("PYTHONPATH")
        assert "Traceback" not in r.stdout + r.stderr
        assert manifest.read_bytes() == before
        lock = _lock(target)
        assert lock.get("antigravity_manifest") == "created", "the record of Sysop's file was dropped"
        assert ".agents/skills.json" in lock["managed_paths"]
        _commit_all(target, "opt-out kept the record")

        manifest.write_text(json.dumps(body) + "\n", encoding="utf-8")
        _commit_all(target, "consumer: the manifest fixed")
        _install_ok(target, "--update", "--no-antigravity")
        assert json.loads(manifest.read_text(encoding="utf-8")) == {"entries": [{"path": "mine"}]}

    @pytest.mark.parametrize(
        "tag,argv,rc", [("AGYSKPY", [], 1), ("AGYADOPTHOLDSPY", [], 0), ("AGYSKWRITEPY", ["1"], 1)]
    )
    def test_each_reader_catches_it(self, tmp_path, tag, argv, rc):
        """`AGYSKWRITEPY`'s read sits behind the preflight on every route today."""
        shim = tmp_path / "deep-shim"
        shim.mkdir()
        (shim / "sitecustomize.py").write_text(_DEEP_SHIM, encoding="utf-8")
        manifest = tmp_path / "skills.json"
        body = json.dumps({"entries": [{"path": ".claude/skills", "exclude": ["_shared"]}], FORCE_DEEP: 1}) + "\n"
        manifest.write_text(body, encoding="utf-8")
        r = subprocess.run(
            [sys.executable, "-", str(manifest), *argv], input=_heredoc(tag),
            capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(shim)},
        )
        assert r.returncode == rc, r.stderr
        assert "Traceback" not in r.stderr
        assert manifest.read_text(encoding="utf-8") == body



class TestALoneSurrogateIsWrittenBack:
    """Phase 510's round (lens A, from 509): a `\\ud800` escape parses to a str with no UTF-8 form.
    The strip and the merge serialized before opening for write but encoded on write, so the
    encode failed after the truncate: the consumer's file was left empty, and the strip's
    uncaught error read as "nothing to strip". They now encode first, and write such a value
    escaped, as the file had it."""

    SURROGATE = '"note": "\\ud800"'
    LONE = chr(0xD800)  # a literal would not compile under pytest's assertion rewrite

    def test_an_opt_out_strips_and_keeps_the_rest(self, tmp_path):
        target = _consumer(tmp_path / "sur-strip")
        _install_ok(target)
        _commit_all(target, "install")
        manifest = target / ".agents" / "skills.json"
        manifest.write_text(
            '{"entries": [{"path": ".claude/skills", "exclude": ["_shared"]}, {"path": "mine", '
            + self.SURROGATE + "}]}\n", encoding="utf-8",
        )
        _commit_all(target, "consumer: a lone surrogate")
        r = _install_ok(target, "--update", "--no-antigravity")
        assert "Traceback" not in r.stdout + r.stderr
        assert json.loads(manifest.read_text(encoding="utf-8")) == {"entries": [{"path": "mine", "note": self.LONE}]}

    def test_an_install_adds_the_entry_and_keeps_the_rest(self, tmp_path):
        body = '{"entries": [{"path": "mine", ' + self.SURROGATE + ', "é": "ü"}]}\n'
        target = _consumer(tmp_path / "sur-merge", {".agents/skills.json": body})
        r = _install_ok(target)
        assert "Traceback" not in r.stdout + r.stderr
        assert json.loads((target / ".agents" / "skills.json").read_text(encoding="utf-8")) == {
            "entries": [
                {"path": "mine", "note": self.LONE, "é": "ü"},
                {"path": ".claude/skills", "exclude": ["_shared"]},
            ]
        }

    @pytest.mark.parametrize("tag", ["AGYSKSTRIPPY", "AGYSKWRITEPY"])
    def test_an_encode_failure_leaves_the_file_untouched(self, tmp_path, tag):
        """Forces the encode to fail as a lone surrogate did, past the escaped fallback too."""
        manifest = tmp_path / "skills.json"
        body = '{"entries": [{"path": ".claude/skills", "exclude": ["_shared"]}, {"path": "mine"}]}\n'
        if tag == "AGYSKWRITEPY":
            body = '{"entries": [{"path": "mine"}]}\n'
        manifest.write_text(body, encoding="utf-8")
        (tmp_path / "script.py").write_text(_heredoc(tag), encoding="utf-8")
        harness = (
            "import builtins, json, sys\n"
            "_dumps = json.dumps\n"
            "class S(str):\n"
            "    def encode(self, *a, **k):\n"
            "        raise UnicodeEncodeError('utf-8', 'x', 0, 1, 'forced')\n"
            "    def __add__(self, o):\n        return S(str.__add__(self, o))\n"
            "json.dumps = lambda *a, **k: S(_dumps(*a, **k))\n"
            "sys.argv = ['-', sys.argv[1], '0']\n"
            f"exec(compile(open({str(tmp_path / 'script.py')!r}).read(), '<heredoc>', 'exec'), {{'__name__': '__main__'}})\n"
        )
        r = subprocess.run([sys.executable, "-c", harness, str(manifest)], capture_output=True, text=True)
        # The strip's 3 keeps the record; an uncaught error's 1 would read as "nothing to strip".
        assert r.returncode == (3 if tag == "AGYSKSTRIPPY" else 1), r.stderr
        assert "Traceback" not in r.stderr
        assert manifest.read_text(encoding="utf-8") == body, "the script truncated the file"


def _heredoc(tag: str) -> str:
    """The Python body of one of install.sh's quoted heredocs, by its delimiter."""
    lines = INSTALL_SH.read_text(encoding="utf-8").splitlines()
    start = next(i for i, l in enumerate(lines) if f"<<'{tag}'" in l)
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == tag)
    return "\n".join(lines[start + 1 : end]) + "\n"
