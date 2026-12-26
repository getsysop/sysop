"""Unit tests for the semgrep ingest stage (run_checks/semgrep.py), Phase 105.

The parser body had no coverage — the only prior reference stubs
`_run_semgrep` to return `[]` (test_run_checks_coverage.py), so the actual JSON
parse was never exercised even though it feeds `--fail-on-blocking`. These cover
the results parser (last-dotted-segment rule id, the deliberately-1-indexed line
— no +1, unlike pyright — and severity mapping), the `included_ids` filter, and
every graceful-skip path (empty ids / dir absent / binary missing / timeout /
non-JSON / empty).

Subprocess is mocked (`patch("run_checks.semgrep.subprocess.run")`); the
`.claude/semgrep/` dir is created first so the parse path is reached rather than
the dir-absent guard. Tool-absent is `FileNotFoundError`, not a return code.
"""
import json
import os
import shutil
import subprocess
import sys
import types
import pytest
from unittest.mock import patch

import run_checks.semgrep as semgrep
import run_checks.semgrep as semgrep_mod
from run_checks.accounting import (
    DEGRADED, EXECUTED, FAILED, SKIPPED, RunReport,
)


def _completed(stdout="", returncode=0):
    return subprocess.CompletedProcess(args=[], returncode=returncode,
                                       stdout=stdout, stderr="")


def _semgrep_run_stub(semgrep_result, tracked=("src/a.py",)):
    """Side effect for ``run_checks.semgrep.subprocess.run``.

    The stage shells out **three times** since Phase 196 (#361): ``git ls-files -z``
    and ``git ls-files -z --others --exclude-standard`` to find the files semgrep's
    default ignore list drops, then semgrep itself. (A root ``.semgrepignore``
    switches the recovery off; the same two calls still run, to find files over
    semgrep's size limit.) A single ``return_value`` answers all of them, which
    is not merely untidy — it silently feeds semgrep's own JSON payload back
    as the target list, so these tests were passing while scanning a nonsense
    operand, and the two that did fail failed for an unrelated-looking reason.
    """
    def _side_effect(argv, *a, **kw):
        if list(argv[:2]) == ["git", "ls-files"]:
            return _completed("\0".join(tracked) + "\0", returncode=0)
        return semgrep_result
    return _side_effect


def _semgrep_dir(tmp_path):
    (tmp_path / ".claude" / "semgrep").mkdir(parents=True)
    return tmp_path


def _semgrep_json(tmp_path, *, check_id="rules.python.audit.dangerous-eval",
                  line=10, message="Detected eval", severity="ERROR"):
    return json.dumps({
        "results": [{
            "check_id": check_id,
            "path": str(tmp_path / "app" / "x.py"),
            "start": {"line": line},
            "extra": {"message": message, "severity": severity},
        }]
    })


class TestScanLimits:
    """Gates run side by side, so one scan may not take the whole machine."""

    def _scan_call(self, tmp_path, tracked, ids, report):
        _semgrep_dir(tmp_path)
        for name in tracked:
            (tmp_path / name).parent.mkdir(exist_ok=True)
            (tmp_path / name).write_text("x = 1\n")
        with patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(
                       _completed('{"results": [], "errors": []}'),
                       tracked=tracked)) as run:
            semgrep._run_semgrep(str(tmp_path), ids, report)
        calls = [c for c in run.call_args_list if c.args[0][0] == "semgrep"]
        assert len(calls) == 1, f"{len(calls)} scans, expected 1"
        return calls[0]

    @pytest.mark.parametrize("tracked", [("src/a.py",), ("tests/t_a.py",)],
                             ids=["no-recovered-tests", "recovered-tests"])
    @pytest.mark.parametrize("ids", [["semgrep-x"], ["semgrep-x", "semgrep-y", "semgrep-z"]],
                             ids=["one-check", "three-checks"])
    @pytest.mark.parametrize("reported", [True, False])
    def test_every_scan_runs_exactly_this_command(self, tmp_path, tracked, ids, reported):
        """The whole command, so a limit applied in one mode only, a flag that
        undoes one, or a repeated flag (semgrep exits 2 on it) all show."""
        report = RunReport([{"id": i} for i in ids]) if reported else None
        call = self._scan_call(tmp_path, tracked, {i: {"id": i} for i in ids}, report)
        argv = call.args[0]
        root = str(tmp_path)
        assert argv[:argv.index(root)] == [
            "semgrep", "scan",
            "--config", os.path.join(root, ".claude", "semgrep"),
            "--exclude", os.path.join(".claude", "semgrep", "fixtures"),
            "--jobs", "2", "--timeout", "30",
            "--json", "--metrics=off", "--quiet"]
        recovered = [os.path.join(root, n) for n in tracked if n.startswith("tests/")]
        assert argv[argv.index(root):] == [root] + recovered

    def test_one_hopeless_file_cannot_use_up_the_whole_scan(self, tmp_path):
        """semgrep gives a file up after three rules time out on it. Three of
        those must fit well inside the whole-scan limit, whose expiry records
        `failed` for every rule where a slow file records `degraded`."""
        call = self._scan_call(tmp_path, ("src/a.py",), {"semgrep-x"}, None)
        argv = call.args[0]
        per_file = 3 * int(argv[argv.index("--timeout") + 1])
        assert call.kwargs["timeout"] == 300
        assert 0 < per_file <= call.kwargs["timeout"] / 2


class TestParser:
    def test_emits_finding_per_result(self, tmp_path):
        _semgrep_dir(tmp_path)
        with patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed(_semgrep_json(tmp_path)))):
            out = semgrep._run_semgrep(str(tmp_path), {"semgrep-dangerous-eval"})
        assert len(out) == 1
        check_id, file_line, msg, _ident = out[0]
        assert check_id == "semgrep-dangerous-eval"
        # semgrep line numbers are already 1-indexed — no offset applied.
        assert file_line == "app/x.py:10"
        assert "HIGH" in msg
        assert "Detected eval" in msg

    def test_takes_last_dotted_segment_of_rule_id(self, tmp_path):
        _semgrep_dir(tmp_path)
        with patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed(
                       _semgrep_json(tmp_path, check_id="a.b.c.my-rule")))):
            out = semgrep._run_semgrep(str(tmp_path), {"semgrep-my-rule"})
        assert len(out) == 1
        assert out[0][0] == "semgrep-my-rule"

    def test_result_not_in_included_ids_dropped(self, tmp_path):
        _semgrep_dir(tmp_path)
        with patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed(_semgrep_json(tmp_path)))):
            out = semgrep._run_semgrep(str(tmp_path), {"semgrep-other"})
        assert out == []

    def test_severity_mapping_error_and_info(self, tmp_path):
        _semgrep_dir(tmp_path)
        payload = json.dumps({"results": [
            {"check_id": "x.hi", "path": str(tmp_path / "a.py"),
             "start": {"line": 1}, "extra": {"message": "e", "severity": "ERROR"}},
            {"check_id": "x.lo", "path": str(tmp_path / "b.py"),
             "start": {"line": 2}, "extra": {"message": "i", "severity": "INFO"}},
        ]})
        with patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed(payload))):
            out = semgrep._run_semgrep(str(tmp_path), {"semgrep-hi", "semgrep-lo"})
        by_id = {f[0]: f[2] for f in out}
        assert "HIGH" in by_id["semgrep-hi"]
        assert "LOW" in by_id["semgrep-lo"]


class TestGracefulSkips:
    def test_empty_included_ids_returns_early(self, tmp_path):
        _semgrep_dir(tmp_path)
        with patch("run_checks.semgrep.subprocess.run") as mock_run:
            out = semgrep._run_semgrep(str(tmp_path), set())
        assert out == []
        assert mock_run.call_count == 0

    def test_skips_when_semgrep_dir_absent(self, tmp_path):
        # No .claude/semgrep/ created → feature not installed.
        with patch("run_checks.semgrep.subprocess.run") as mock_run:
            out = semgrep._run_semgrep(str(tmp_path), {"semgrep-dangerous-eval"})
        assert out == []
        assert mock_run.call_count == 0

    def test_binary_missing_skips_with_warning(self, tmp_path, capsys):
        _semgrep_dir(tmp_path)
        with patch("run_checks.semgrep.subprocess.run", side_effect=FileNotFoundError):
            out = semgrep._run_semgrep(str(tmp_path), {"semgrep-dangerous-eval"})
        assert out == []
        assert "semgrep not on PATH" in capsys.readouterr().err

    def test_timeout_skips_with_warning(self, tmp_path, capsys):
        _semgrep_dir(tmp_path)
        with patch("run_checks.semgrep.subprocess.run",
                   side_effect=subprocess.TimeoutExpired("semgrep", 300)):
            out = semgrep._run_semgrep(str(tmp_path), {"semgrep-dangerous-eval"})
        assert out == []
        assert "timeout" in capsys.readouterr().err

    def test_non_json_output_skips_with_warning(self, tmp_path, capsys):
        _semgrep_dir(tmp_path)
        with patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed("oops not json"))):
            out = semgrep._run_semgrep(str(tmp_path), {"semgrep-dangerous-eval"})
        assert out == []
        assert "non-JSON" in capsys.readouterr().err

    def test_empty_stdout_returns_empty(self, tmp_path):
        _semgrep_dir(tmp_path)
        with patch("run_checks.semgrep.subprocess.run", side_effect=_semgrep_run_stub(_completed(""))):
            out = semgrep._run_semgrep(str(tmp_path), {"semgrep-dangerous-eval"})
        assert out == []


# ── Phase 133: per-check paths: scoping (post-filter) ───────────────────────

class TestPathsScoping:
    """`_classify_checks` hands this stage id → check dict; when the check
    declares real `paths:`, findings outside them are dropped. Unlocalized
    `<placeholder>` entries contribute no scoping (the pre-133 whole-tree
    behavior — a fresh, never-substituted install must not go silently
    findings-free), and the `__disabled_no_op__` sentinel scopes the check to
    nothing (the overlay disable shape, now working for semgrep)."""

    def _run(self, tmp_path, included):
        _semgrep_dir(tmp_path)
        with patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed(_semgrep_json(tmp_path)))):
            return semgrep._run_semgrep(str(tmp_path), included)

    def test_in_scope_finding_kept(self, tmp_path):
        out = self._run(tmp_path, {
            "semgrep-dangerous-eval": {"id": "semgrep-dangerous-eval",
                                       "paths": ["app/"]}})
        assert len(out) == 1

    def test_out_of_scope_finding_dropped(self, tmp_path):
        out = self._run(tmp_path, {
            "semgrep-dangerous-eval": {"id": "semgrep-dangerous-eval",
                                       "paths": ["other/"]}})
        assert out == []

    def test_placeholder_paths_do_not_scope(self, tmp_path):
        out = self._run(tmp_path, {
            "semgrep-dangerous-eval": {"id": "semgrep-dangerous-eval",
                                       "paths": ["<api module>/"]}})
        assert len(out) == 1, "unlocalized placeholder must not disable the rule"

    def test_sentinel_disables_rule(self, tmp_path):
        out = self._run(tmp_path, {
            "semgrep-dangerous-eval": {"id": "semgrep-dangerous-eval",
                                       "paths": ["__disabled_no_op__"]}})
        assert out == []

    def test_legacy_id_set_still_accepted_unscoped(self, tmp_path):
        out = self._run(tmp_path, {"semgrep-dangerous-eval"})
        assert len(out) == 1

    def test_exclude_dir_drops_finding_under_matching_component(self, tmp_path):
        """Adversarial-review fix (2026-07-19): the docs recommend exclude_dir
        as a general narrowing mechanism, so the tool-shelling post-filter must
        honor it too — not just grep."""
        out = self._run(tmp_path, {
            "semgrep-dangerous-eval": {"id": "semgrep-dangerous-eval",
                                       "paths": [], "exclude_dir": ["app"]}})
        assert out == []

    def test_repo_root_dot_path_means_whole_tree(self, tmp_path):
        """Adversarial-review fix (2026-07-19): '.' / './' are valid whole-tree
        roots to the grep stage — the post-filter must not treat them as
        match-nothing (a natural substitution value for small repos)."""
        out = self._run(tmp_path, {
            "semgrep-dangerous-eval": {"id": "semgrep-dangerous-eval",
                                       "paths": ["."]}})
        assert len(out) == 1

    def test_dot_slash_prefixed_path_scopes_normally(self, tmp_path):
        out = self._run(tmp_path, {
            "semgrep-dangerous-eval": {"id": "semgrep-dangerous-eval",
                                       "paths": ["./app/"]}})
        assert len(out) == 1


class TestSentinelDisabledIsReported:
    """Q-289: a sentinel-disabled semgrep check read `executed with 0 findings`
    whenever semgrep ran. It reads `skipped` as disabled, and a selection of only
    disabled checks does not start semgrep."""

    _OFF = "disabled: every paths: entry carries the __disabled_no_op__ sentinel"

    def test_all_disabled_records_skipped_and_starts_nothing(self, tmp_path):
        _semgrep_dir(tmp_path)
        r = RunReport([{"id": "semgrep-dangerous-eval"}])
        with patch("run_checks.semgrep.subprocess.run") as run:
            out = semgrep._run_semgrep(str(tmp_path), {
                "semgrep-dangerous-eval": {"id": "semgrep-dangerous-eval",
                                           "paths": ["__disabled_no_op__"]}}, r)
        assert out == [] and not run.called
        rec = r._records["semgrep-dangerous-eval"]
        assert (rec.status, rec.stage, rec.reason, rec.detail) == (
            SKIPPED, "semgrep", "paths-unresolved", self._OFF)
        assert "executed with 0 findings" not in r.render([], mode="quality")

    def test_disabled_reads_disabled_when_rules_are_not_installed(self, tmp_path):
        r = RunReport([{"id": "semgrep-dangerous-eval"}])
        semgrep._run_semgrep(str(tmp_path), {
            "semgrep-dangerous-eval": {"id": "semgrep-dangerous-eval",
                                       "paths": ["__disabled_no_op__"]}}, r)
        assert r._records["semgrep-dangerous-eval"].detail == self._OFF

    def test_a_mixed_selection_keeps_each_checks_own_state(self, tmp_path):
        _semgrep_dir(tmp_path)
        included = {
            "semgrep-off": {"id": "semgrep-off", "paths": ["__disabled_no_op__/"]},
            "semgrep-dangerous-eval": {"id": "semgrep-dangerous-eval", "paths": ["app/"]},
        }
        for result, want in ((_completed(_semgrep_json(tmp_path)), EXECUTED),
                             (_completed("", returncode=2), FAILED)):
            r = RunReport([{"id": i} for i in included])
            with patch("run_checks.semgrep.subprocess.run",
                       side_effect=_semgrep_run_stub(result)):
                semgrep._run_semgrep(str(tmp_path), included, r)
            assert r.status_of("semgrep-off") == SKIPPED
            assert r.status_of("semgrep-dangerous-eval") == want


# ── Phase 135 follow-up: SSL_CERT_FILE trust-anchor resolution ──────────────
#
# Deliverable 03 (codex-sysop-integration) proved semgrep's OCaml core crashes
# at startup ("ca-certs: empty trust anchors") where no trust store is
# discoverable, that every telemetry-disable flag (OTEL_SDK_DISABLED included)
# fails to prevent it, and that pointing SSL_CERT_FILE at an existing bundle
# fixes it without weakening TLS. These lock the resolution order and the three
# env behaviors the follow-up added; each fails if its branch is removed.


class TestResolveCaBundle:
    """Resolution order — the failure class the adversarial pass targets: a
    wrong bundle path silently changing TLS behavior for the subprocess."""

    def test_prefers_first_existing_system_bundle(self, tmp_path, monkeypatch):
        missing = tmp_path / "nope.pem"
        present = tmp_path / "real-bundle.pem"
        present.write_text("-----BEGIN CERTIFICATE-----\n")
        # First entry does not exist → the resolver must skip it and take the
        # first path that is actually a file, never a nonexistent earlier one.
        monkeypatch.setattr(semgrep, "_SYSTEM_CA_BUNDLES",
                            (str(missing), str(present)))
        assert semgrep._resolve_ca_bundle() == str(present)

    def test_falls_back_to_certifi_when_no_system_bundle(self, tmp_path, monkeypatch):
        monkeypatch.setattr(semgrep, "_SYSTEM_CA_BUNDLES", ())
        bundle = tmp_path / "certifi-cacert.pem"
        bundle.write_text("x")
        fake = types.ModuleType("certifi")
        setattr(fake, "where", lambda: str(bundle))
        monkeypatch.setitem(sys.modules, "certifi", fake)
        assert semgrep._resolve_ca_bundle() == str(bundle)

    def test_certifi_path_that_does_not_exist_is_rejected(self, tmp_path, monkeypatch):
        """certifi.where() pointing at a missing file must not be handed on as a
        trust anchor — a nonexistent SSL_CERT_FILE would itself crash the core."""
        monkeypatch.setattr(semgrep, "_SYSTEM_CA_BUNDLES", ())
        fake = types.ModuleType("certifi")
        setattr(fake, "where", lambda: str(tmp_path / "gone.pem"))
        monkeypatch.setitem(sys.modules, "certifi", fake)
        assert semgrep._resolve_ca_bundle() is None

    def test_returns_none_when_no_bundle_anywhere(self, monkeypatch):
        monkeypatch.setattr(semgrep, "_SYSTEM_CA_BUNDLES", ())
        # sys.modules[name] = None makes `import name` raise ImportError.
        monkeypatch.setitem(sys.modules, "certifi", None)
        assert semgrep._resolve_ca_bundle() is None

    def test_broken_certifi_where_raises_returns_none(self, monkeypatch):
        """Adversarial-review fix (2026-07-20): a certifi that imports but whose
        `.where()` raises (broken/partial install, or a shadowing module) must
        degrade to None, never propagate — this fallback is load-bearing in the
        trust-store-less sandbox the feature exists to protect."""
        monkeypatch.setattr(semgrep, "_SYSTEM_CA_BUNDLES", ())
        fake = types.ModuleType("certifi")

        def _boom():
            raise RuntimeError("broken certifi")

        setattr(fake, "where", _boom)
        monkeypatch.setitem(sys.modules, "certifi", fake)
        assert semgrep._resolve_ca_bundle() is None


class TestTrustAnchorEnv:
    """The three mutation-verified env behaviors (house norm: each fails when its
    branch is removed): set-when-absent-and-found, never-overridden-when-present,
    hint-on-no-bundle."""

    def _capture_env(self, tmp_path, resolve_return):
        _semgrep_dir(tmp_path)
        with patch.object(semgrep, "_resolve_ca_bundle", return_value=resolve_return), \
             patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed(
                       json.dumps({"results": [], "errors": []})))) as m:
            semgrep._run_semgrep(str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}})
        return m.call_args.kwargs["env"]

    def test_ssl_cert_file_set_when_absent_and_bundle_found(self, tmp_path, monkeypatch):
        monkeypatch.delenv("SSL_CERT_FILE", raising=False)
        env = self._capture_env(tmp_path, "/found/ca-bundle.pem")
        assert env["SSL_CERT_FILE"] == "/found/ca-bundle.pem"

    def test_ssl_cert_file_never_overridden_when_present(self, tmp_path, monkeypatch):
        monkeypatch.setenv("SSL_CERT_FILE", "/operator/chosen.pem")
        # The resolver returns a *different* path; the unset-guard must keep the
        # operator's value, so removing the guard flips this assertion.
        env = self._capture_env(tmp_path, "/resolver/other.pem")
        assert env["SSL_CERT_FILE"] == "/operator/chosen.pem"

    def test_no_otel_sdk_disabled_env_var(self, tmp_path, monkeypatch):
        """Deliverable 03 disproved OTEL_SDK_DISABLED — the removed speculative
        var must not creep back into the subprocess env."""
        monkeypatch.delenv("SSL_CERT_FILE", raising=False)
        monkeypatch.delenv("OTEL_SDK_DISABLED", raising=False)
        env = self._capture_env(tmp_path, "/found/ca-bundle.pem")
        assert "OTEL_SDK_DISABLED" not in env

    def test_hint_on_failed_line_when_no_bundle(self, tmp_path, monkeypatch, capsys):
        monkeypatch.delenv("SSL_CERT_FILE", raising=False)
        _semgrep_dir(tmp_path)
        r = RunReport([{"id": "semgrep-x"}])
        with patch.object(semgrep, "_resolve_ca_bundle", return_value=None), \
             patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed("", returncode=2))):
            semgrep._run_semgrep(
                str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}}, r)
        assert r.status_of("semgrep-x") == FAILED
        hint = "set SSL_CERT_FILE to a trusted CA bundle"
        assert hint in r._records["semgrep-x"].detail
        assert hint in capsys.readouterr().err

    def test_no_hint_when_bundle_resolves(self, tmp_path, monkeypatch):
        """Mutation companion: the hint is conditional. A resolved bundle means
        an unrelated later crash carries no misleading remediation nag."""
        monkeypatch.delenv("SSL_CERT_FILE", raising=False)
        _semgrep_dir(tmp_path)
        r = RunReport([{"id": "semgrep-x"}])
        with patch.object(semgrep, "_resolve_ca_bundle", return_value="/found/ca.pem"), \
             patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed("", returncode=2))):
            semgrep._run_semgrep(
                str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}}, r)
        assert "set SSL_CERT_FILE" not in r._records["semgrep-x"].detail


# --------------------------------------------------------------------------------------
# Phase 189 — target enumeration (#361) and the degraded state (#362)
# --------------------------------------------------------------------------------------








class TestDegraded:
    def test_partial_parsing_records_degraded_and_names_the_paths(self, tmp_path, capsys):
        """#362 — an unattributed count made a partly-scanned file read as clean."""
        payload = json.dumps({
            "results": [],
            "errors": [{"type": ["PartialParsing", []], "path": "web/App.tsx"}],
            "paths": {"scanned": ["web/App.tsx"], "skipped": []},
        })
        (tmp_path / ".claude" / "semgrep").mkdir(parents=True)
        r = RunReport([{"id": "semgrep-x"}])
        with patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed(payload),
                                                 tracked=("web/App.tsx",))):
            semgrep_mod._run_semgrep(str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}}, r)
        assert r.status_of("semgrep-x") == DEGRADED
        assert r._records["semgrep-x"].reason == "partial-parse"
        assert "web/App.tsx" in r._records["semgrep-x"].detail
        assert "web/App.tsx" in capsys.readouterr().err

    def test_the_bare_string_error_type_is_also_read(self, tmp_path):
        """`errors[].type` is a string in some versions and a [name, [...]] pair in
        others. Reading only one shape would empty this set on an upgrade and restore
        the exact silence the state exists to break."""
        assert semgrep_mod._partial_parse_paths(
            [{"type": "PartialParsing", "path": "a.ts"}]) == {"a.ts"}
        assert semgrep_mod._partial_parse_paths(
            [{"type": ["PartialParsing", []], "path": "b.ts"}]) == {"b.ts"}
        assert semgrep_mod._partial_parse_paths(
            [{"type": "LexicalError", "path": "c.ts"}]) == set()


    def test_a_full_scan_still_records_executed(self, tmp_path):
        """The control. Without it, a fix that recorded DEGRADED unconditionally
        would pass every test above."""
        payload = json.dumps({"results": [], "errors": [],
                              "paths": {"scanned": ["a.py", "b.py"], "skipped": []}})
        (tmp_path / ".claude" / "semgrep").mkdir(parents=True)
        r = RunReport([{"id": "semgrep-x"}])
        with patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed(payload),
                                                 tracked=("a.py", "b.py"))):
            semgrep_mod._run_semgrep(str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}}, r)
        assert r.status_of("semgrep-x") == EXECUTED


@pytest.mark.skipif(shutil.which("semgrep") is None, reason="semgrep not on PATH")
def test_real_semgrep_scans_the_test_tree_that_the_directory_operand_dropped(tmp_path):
    """The recovery, against the real binary. #361 was invisible to every mock.

    Builds a git repo whose ONLY violating file lives under `tests/`, then runs semgrep
    both ways. The directory operand is the pre-fix behaviour and must miss it; the
    enumerated operands are the fix and must find it. If the control ever stops missing
    it, semgrep changed its default ignore list and this whole phase needs re-deriving.
    """
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "r.yaml").write_text(
        "rules:\n"
        "  - id: no-eval\n"
        "    languages: [python]\n"
        "    message: eval\n"
        "    severity: WARNING\n"
        "    pattern: eval(...)\n"
    )
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "t_bad.py").write_text("eval('1')\n")
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-qm", "s"], cwd=repo, check=True, capture_output=True)

    def _scan(*operands):
        r = subprocess.run(
            ["semgrep", "scan", "--config", str(rules), "--json",
             "--metrics=off", "--quiet", *operands],
            cwd=str(repo), capture_output=True, text=True, timeout=300,
        )
        return json.loads(r.stdout)

    by_dir = _scan(str(repo))
    assert by_dir["results"] == [], (
        "CONTROL FAILED: the directory operand found the file under tests/, so "
        "semgrep's default ignore list no longer drops it and #361's premise has "
        "changed — re-derive before trusting anything else here"
    )
    assert by_dir["paths"].get("skipped") in ([], None), (
        "the dropped file appeared in paths.skipped — the omission is no longer "
        "traceless, which was the whole reason this needed a state of its own"
    )

    targets, dropped, _failed = semgrep_mod._default_ignored_targets(str(repo), "nope")
    assert dropped == 0
    assert [os.path.relpath(t, str(repo)) for t in targets] == ["tests/t_bad.py"]

    # The SHIPPED shape is the directory operand PLUS the recovered files, not the
    # recovered files alone — Phase 189's withdrawn fix dropped the directory and
    # that is what made it worse than the defect.
    recovered = _scan(str(repo), *targets)
    assert [os.path.relpath(r["path"], str(repo))
            for r in recovered["results"]] == ["tests/t_bad.py"], recovered


def test_a_scan_that_executed_then_partially_parsed_ends_up_degraded(tmp_path):
    """The `executed -> degraded` half of the ladder, end to end through the stage.

    Found by this phase's own battery: flattening `_RANK` so DEGRADED no longer
    outranks EXECUTED survived every other test, because nothing exercised a stage
    that records both.
    """
    payload = json.dumps({
        "results": [{"check_id": "r.no-eval", "path": "a.py",
                     "start": {"line": 1}, "extra": {"message": "m"}}],
        "errors": [{"type": ["PartialParsing", []], "path": "b.py"}],
        "paths": {"scanned": ["a.py", "b.py"], "skipped": []},
    })
    (tmp_path / ".claude" / "semgrep").mkdir(parents=True)
    r = RunReport([{"id": "semgrep-x"}])
    r.record(["semgrep-x"], EXECUTED, "semgrep")          # an earlier clean record
    with patch("run_checks.semgrep.subprocess.run",
               side_effect=_semgrep_run_stub(_completed(payload),
                                             tracked=("a.py", "b.py"))):
        semgrep_mod._run_semgrep(str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}}, r)
    assert r.status_of("semgrep-x") == DEGRADED, (
        "a stage that scanned and then found part of its input unparsed stayed "
        "'executed' — findings over that file would read as a real zero"
    )




class TestPartialParseAttribution:
    """Phase 189's round: `_partial_parse_paths` had the right shape and unguarded
    internals — truncating the list, dropping the `spans` fallback, or inverting the
    detail's meaning all survived the author's battery."""

    def test_the_spans_fallback_is_read(self):
        """Some semgrep errors carry the file only under `spans[].file`; dropping that
        branch silently under-reports and no fixture supplied one."""
        assert semgrep_mod._partial_parse_paths(
            [{"type": ["PartialParsing", []], "spans": [{"file": "web/App.tsx"}]}]
        ) == {"web/App.tsx"}

    def test_every_affected_path_is_reported_not_just_the_first(self, tmp_path):
        """Right count, wrong count: truncating to one turned '5 files partially
        parsed' into '1' with the shape intact."""
        errs = [{"type": ["PartialParsing", []], "path": f"f{i}.tsx"} for i in range(5)]
        payload = json.dumps({"results": [], "errors": errs,
                              "paths": {"scanned": ["f0.tsx"], "skipped": []}})
        (tmp_path / ".claude" / "semgrep").mkdir(parents=True)
        r = RunReport([{"id": "semgrep-x"}])
        with patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed(payload))):
            semgrep_mod._run_semgrep(str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}}, r)
        detail = r._records["semgrep-x"].detail
        assert detail.startswith("5 file(s)"), detail
        assert "f0.tsx" in detail and "f4.tsx" in detail, detail

    def test_the_detail_says_the_regions_were_NOT_scanned(self, tmp_path):
        """Dropping one word inverts the meaning while every path assertion holds."""
        payload = json.dumps({
            "results": [], "errors": [{"type": ["PartialParsing", []], "path": "a.tsx"}],
            "paths": {"scanned": ["a.tsx"], "skipped": []}})
        (tmp_path / ".claude" / "semgrep").mkdir(parents=True)
        r = RunReport([{"id": "semgrep-x"}])
        with patch("run_checks.semgrep.subprocess.run",
                   side_effect=_semgrep_run_stub(_completed(payload))):
            semgrep_mod._run_semgrep(str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}}, r)
        assert "not\n scanned" in r._records["semgrep-x"].detail.replace("not scanned", "not\n scanned")


def test_the_ignored_test_path_predicate_is_directory_only_for_dir_spellings():
    """semgrep's default-list entries are `test/` — DIRECTORY-only, trailing slash.

    A file merely *named* `tests` is not ignored by semgrep, so treating it as a
    match names an operand that needed no naming. Closed from Phase 196's own
    battery: mutating `parts[:-1]` to `parts` survived every other test, because
    over-breadth here costs an operand rather than a finding and nothing looked.
    `*_test.go` is the one entry that IS a basename rule, so it stays one.
    """
    p = semgrep_mod._is_ignored_test_path
    # directory spellings, at any depth
    assert p("tests/b.py")
    assert p("test/d.py")
    assert p("deep/nested/testsuite/c.py")
    assert p("src/tests/e.py")
    # the same words as a FILE basename are not directories
    assert not p("tests")
    assert not p("src/tests")
    assert not p("src/test")
    assert not p("testsuite")
    # the suffix rule works at any depth, and on a DIRECTORY of that name too
    # (`*_test.go` has no trailing slash, so gitignore matches both)
    assert p("src/handler_test.go")
    assert p("handler_test.go")
    assert p("helpers_test.go/util.py")
    assert not p("src/handler.go")

    # Over-match is the direction that hides: each of these adds operands, which
    # bypass --exclude and a consumer's .semgrepignore and eat operand budget.
    # All three were live mutations that survived the first battery.
    assert not p("src/handlertest.go")     # `_test.go` -> `test.go` widens this
    assert not p("src/a_test.go.bak")      # endswith -> substring widens this
    assert not p("src/x_test.gogo")        # ...and this
    assert not p("Tests/b.py")             # semgrep's matcher is case-SENSITIVE
    assert not p("TEST/b.py")
    assert not p("src/mytests/e.py")       # a segment CONTAINING "tests"
    assert not p("src/tests_helper/e.py")


def test_semgrep_is_present_wherever_the_suite_is_the_merge_gate():
    """A skip must not be able to hide a dead gate.

    The whole #361 recovery is covered by tests carrying
    `skipif(shutil.which("semgrep") is None)`, because the defect lives in
    semgrep's target discovery and no mock reproduces it. Phase 196's review round
    measured what that costs when semgrep is absent: with the ENTIRE recovery
    disabled (`_default_ignored_targets` returning `[], 0, False` immediately), the suite
    was **bit-identical to the baseline** — 45/3341/20 in both cells — so the
    required `pytest` check passed over a switched-off feature.

    `semgrep` is now a hard dep in `requirements-dev.txt`. This asserts the
    install actually worked, so a resolver failure reddens the gate instead of
    silently converting eleven tests into skips. Local runs without it stay
    skipped, which is the intended developer ergonomics.
    """
    if not os.environ.get("CI"):
        pytest.skip("not a gating run — semgrep is optional for local work")
    assert shutil.which("semgrep"), (
        "semgrep is not on PATH in a CI run. It is a HARD dependency in "
        "requirements-dev.txt: without it, every test of the #361 recovery "
        "skips and the merge gate goes green over a feature that has been "
        "switched off. Fix the install rather than removing this assertion."
    )


def test_a_partly_parsed_and_over_budget_run_reports_both(tmp_path):
    """The accounting ladder's MERGE case, which no test constructed.

    Three of Phase 196's review-round mutations lived here and all survived:
    deleting the budget clause from the combined detail, inverting precedence so
    the partially-parsed FILE NAMES are dropped (the whole product of #362), and
    misrouting the machine-readable `reason`. Mocked deliberately — the merge is
    pure accounting, and a real `PartialParsing` is not reliably constructible.
    """
    _semgrep_dir(tmp_path)
    payload = json.dumps({
        "results": [],
        "errors": [{"type": "PartialParsing", "path": "src/broken.py"}],
        "paths": {"scanned": ["src/broken.py"], "skipped": []},
    })
    r = RunReport([{"id": "semgrep-x"}])
    with patch("run_checks.semgrep.subprocess.run",
               side_effect=_semgrep_run_stub(_completed(payload))), \
         patch("run_checks.semgrep._default_ignored_targets",
               return_value=([], 7, False)):
        semgrep_mod._run_semgrep(str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}}, r)
    rec = r._records["semgrep-x"]
    assert rec.status == DEGRADED, rec.status
    detail = rec.detail or ""
    assert "partially parsed" in detail, detail
    assert "src/broken.py" in detail, (
        f"the partially-parsed file NAMES were dropped in the merge: {detail}")
    assert "7 test file(s) omitted" in detail, (
        f"the budget shortfall vanished from the combined record: {detail}")
    assert rec.reason == "partial-parse", rec.reason


# === Phase 198 (`Q-184`): the two ways git can fail to answer ==============
#
# `_default_ignored_targets` returned `[], 0` whenever `_git_lines` came back
# None — a bare directory, git absent, a timeout, a corrupted index, any nonzero
# exit — with NO warning. `over_budget == 0` then skipped both the warn and the
# DEGRADED branch, and the stage recorded `executed` over a population it could
# not enumerate. `git grep _git_lines -- tests/` returned nothing before this,
# so the whole path shipped unguarded.
#
# What the fix does NOT claim: `repo_root` is passed as a semgrep operand
# unconditionally, so a failed recovery produces byte-identical argv to the
# pre-recovery whole-tree scan and changes no scanned file. The lost population
# is the supplementary test files the default ignore list hides — nothing more.


# Same value `_run_semgrep` passes; defined locally so this module stays
# independent of test_run_checks_semgrep_targets.py, which skips wholesale
# when semgrep is absent — these tests need neither semgrep nor its skip.
Q184_FIXTURES_EXCLUDE = os.path.join(".claude", "semgrep", "fixtures")


def _corrupt_the_index(repo):
    (repo / ".git" / "index").write_bytes(b"not a git index at all")


def test_a_non_git_directory_is_silent_and_not_degraded(tmp_path, capsys):
    """The benign half. There is nothing to enumerate outside a repo, the bare
    directory operand is exactly right, and a warning here would fire forever
    for every consumer who is not using git."""
    targets, dropped, failed = semgrep_mod._default_ignored_targets(
        str(tmp_path), Q184_FIXTURES_EXCLUDE)
    assert (targets, dropped, failed) == ([], 0, False)
    # NOT a stderr assertion on this function — it contains no `print`, so the
    # original form here was vacuous by construction (the round caught it). The
    # warning is emitted by `_run_semgrep`, and the two tests below drive that.
    assert capsys.readouterr().err == ""


def test_a_corrupted_index_reports_recovery_failure(tmp_path):
    """The true half. git ANSWERS here — this is a real work tree — and the
    enumeration fails anyway."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-c", "init.defaultBranch=main", "init", "-q", str(repo)],
                   check=True, capture_output=True)
    _corrupt_the_index(repo)

    targets, dropped, failed = semgrep_mod._default_ignored_targets(
        str(repo), Q184_FIXTURES_EXCLUDE)
    assert targets == []
    assert dropped == 0
    assert failed is True, "a git failure inside a real repo must be distinguishable"


def test_a_root_semgrepignore_is_a_deliberate_disable_not_a_failure(tmp_path):
    """The third early return shares the shape and must NOT report failure — a
    consumer who configured `.semgrepignore` did so on purpose."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-c", "init.defaultBranch=main", "init", "-q", str(repo)],
                   check=True, capture_output=True)
    (repo / ".semgrepignore").write_text("tests/\n")

    assert semgrep_mod._default_ignored_targets(str(repo), Q184_FIXTURES_EXCLUDE) == \
        ([], 0, False)


def test_inside_git_repo_discriminates_the_two_states(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-c", "init.defaultBranch=main", "init", "-q", str(repo)],
                   check=True, capture_output=True)
    assert semgrep_mod._inside_git_repo(str(repo)) is True
    plain = tmp_path / "plain"
    plain.mkdir()
    assert semgrep_mod._inside_git_repo(str(plain)) is False


def test_a_failed_recovery_records_degraded_not_executed(tmp_path):
    """The status is the point. `executed` over a population the stage could not
    enumerate is a status that does not mean what it says."""
    _semgrep_dir(tmp_path)
    payload = json.dumps({"results": [], "paths": {"scanned": ["a.py"], "skipped": []}})
    r = RunReport([{"id": "semgrep-x"}])
    with patch("run_checks.semgrep.subprocess.run",
               side_effect=_semgrep_run_stub(_completed(payload))), \
         patch("run_checks.semgrep._default_ignored_targets",
               return_value=([], 0, True)):
        semgrep_mod._run_semgrep(str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}}, r)
    rec = r._records["semgrep-x"]
    assert rec.status == DEGRADED, rec.status
    assert rec.reason == "targets-unenumerable", rec.reason
    detail = rec.detail or ""
    assert "whole-tree scan itself ran normally" in detail, detail


def test_a_clean_recovery_still_records_executed(tmp_path):
    """The negative control. If `degraded` fires on a healthy run the status has
    stopped carrying information."""
    _semgrep_dir(tmp_path)
    payload = json.dumps({"results": [], "paths": {"scanned": ["a.py"], "skipped": []}})
    r = RunReport([{"id": "semgrep-x"}])
    with patch("run_checks.semgrep.subprocess.run",
               side_effect=_semgrep_run_stub(_completed(payload))), \
         patch("run_checks.semgrep._default_ignored_targets",
               return_value=([], 0, False)):
        semgrep_mod._run_semgrep(str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}}, r)
    assert r._records["semgrep-x"].status == EXECUTED


def test_the_operator_sees_a_warning_when_the_recovery_fails(tmp_path, capsys):
    """`if recovery_failed:` could be deleted with the suite green: only the
    DEGRADED *record* was pinned, never the human-facing line. A status field an
    operator never reads is not the loudness this was built for."""
    _semgrep_dir(tmp_path)
    payload = json.dumps({"results": [], "paths": {"scanned": ["a.py"], "skipped": []}})
    r = RunReport([{"id": "semgrep-x"}])
    with patch("run_checks.semgrep.subprocess.run",
               side_effect=_semgrep_run_stub(_completed(payload))), \
         patch("run_checks.semgrep._default_ignored_targets",
               return_value=([], 0, True)):
        semgrep_mod._run_semgrep(str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}}, r)
    err = capsys.readouterr().err
    assert "git could not enumerate this repository" in err, err
    # And it must not overclaim: the directory operand is unconditional, so the
    # scan itself is unaffected and the text has to say so.
    assert "whole-tree scan itself is unaffected" in err, err


def test_no_warning_when_the_recovery_succeeds(tmp_path, capsys):
    """The negative control — a warning that fires on every run gets ignored."""
    _semgrep_dir(tmp_path)
    payload = json.dumps({"results": [], "paths": {"scanned": ["a.py"], "skipped": []}})
    r = RunReport([{"id": "semgrep-x"}])
    with patch("run_checks.semgrep.subprocess.run",
               side_effect=_semgrep_run_stub(_completed(payload))), \
         patch("run_checks.semgrep._default_ignored_targets",
               return_value=([], 0, False)):
        semgrep_mod._run_semgrep(str(tmp_path), {"semgrep-x": {"id": "semgrep-x"}}, r)
    assert "git could not enumerate" not in capsys.readouterr().err


def test_inside_git_repo_rejects_a_non_true_answer(tmp_path):
    """The negative half of the discriminator was untested: the existing test's
    negative case is a plain directory, where git prints NOTHING, so `bool(lines)`
    alone passes and the `== "true"` comparison was never exercised. A bare repo
    answers `false` — a real reachable divergence."""
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)],
                   check=True, capture_output=True)
    assert semgrep_mod._inside_git_repo(str(bare)) is False
