#!/usr/bin/env bash
# self_check.sh — one-command post-install health check (Phase 133).
#
# Usage:  bash sysop/scripts/self_check.sh
#
# Verifies the environment a fresh Sysop install depends on and reports one
# line per probe (round-4 cold-read request: bash version + PyYAML + hooks in
# a single command instead of discovery-by-failure):
#   1. git repo + install lock (.claude/sysop.lock) + install mode, and every
#      path the lock lists present in the main checkout (1b, Phase 383)
#   2. bash version (3.2+ supported; 4+ reported)
#   3. a python3 that can `import yaml` (the validator / checks dependency),
#      probed in run_checks.sh's order, not the installer's: the MAIN checkout's
#      .venv then venv, then this checkout's, then PATH (a worktree carries no
#      venv, so anchoring on the current root would answer about the wrong tree)
#   4. git hooks armed (pre-commit / pre-merge-commit present + executable, and
#      byte-equal to the MAIN checkout's template; a difference is advisory),
#      and every ARMED hook read for a pre-Phase-128 `scripts/<vendor>` path
#   5. optional scanners (semgrep, pip-audit, pyright) — advisory only
#   6. review-round evidence (Phase 143): stale pending markers + asymmetric
#      round history — the outer half of the refusal/abandonment check, which
#      must live outside the round to see a round that never started
#
# Exit 0 when every hard prereq passes (1–3; scanners are reported but never
# fail the check, and neither does an UNARMED hook — loop-mode consumers may run
# checks via CI only). An armed hook that still names a pre-migration
# `scripts/<vendor>` path DOES fail it: the consumer opted into that hook and it
# is dead, which is not a preference about enforcement (`Q-541` leg 2).
# Probe 6 splits: a STALE MARKER fails the check (a round demonstrably started
# and never finished — unambiguous), while an ASYMMETRIC round history is
# advisory only (indistinguishable from "hasn't been run here yet").
set -uo pipefail

PASS=0
FAIL=0

ok()   { printf '  ✓ %s\n' "$1"; PASS=$((PASS + 1)); }
bad()  { printf '  ✗ %s\n' "$1"; FAIL=$((FAIL + 1)); }
info() { printf '  · %s\n' "$1"; }

printf 'Sysop self-check\n\n'

# ── 1. repo + lock ──────────────────────────────────────────────────────────
if REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)"; then
  ok "git repository: $REPO_ROOT"
else
  bad "not inside a git repository — run from your project root"
  printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
  exit 1
fi

LOCK="$REPO_ROOT/.claude/sysop.lock"
if [[ -f "$LOCK" ]]; then
  MODE="$(sed -n 's/.*"mode"[[:space:]]*:[[:space:]]*"\([a-z]*\)".*/\1/p' "$LOCK" | head -1)"
  ok "install lock present (mode: ${MODE:-unknown})"
else
  bad "no .claude/sysop.lock — is Sysop installed here? (bash install.sh <target>)"
fi

# ── 2. bash ─────────────────────────────────────────────────────────────────
if [[ "${BASH_VERSINFO[0]:-0}" -ge 4 ]]; then
  ok "bash ${BASH_VERSION}"
elif [[ "${BASH_VERSINFO[0]:-0}" -eq 3 && "${BASH_VERSINFO[1]:-0}" -ge 2 ]]; then
  ok "bash ${BASH_VERSION} (companion scripts run on 3.2; install/update runs need bash 4+ — brew install bash)"
else
  bad "bash ${BASH_VERSION:-unknown} — Sysop scripts need bash 3.2+"
fi

# ── The main checkout ───────────────────────────────────────────────────────
# Resolved once, here, because two probes below need it. A worktree carries the
# scripts but never a `.venv`, and run_checks.sh anchors on the main root via
# git-common-dir, so anything asking "what will run_checks use" must anchor the
# same way. Hoisted from probe 6 by Phase 182 — the round found probe 3 still
# reading `$REPO_ROOT`, which is the *same* defect Phase 143 fixed for probe 6
# and left here. Already physical: the operand is built on `$REPO_ROOT`, which
# git prints physically, and `cd <dir>/.git/..` drops the `.git/..` textually
# before any link is followed, so a `.git` that is itself a symlink still
# resolves to the checkout, as run_checks.sh's answer from the same top does.
# Do not swap this for `git rev-parse --path-format=absolute`, which follows it.
MAIN_ROOT="$REPO_ROOT"
_cd="$(git -C "$REPO_ROOT" rev-parse --git-common-dir 2>/dev/null)"
if [[ -n "$_cd" ]]; then
  case "$_cd" in /*) : ;; *) _cd="$REPO_ROOT/$_cd" ;; esac
  MAIN_ROOT="$(cd "$_cd/.." 2>/dev/null && pwd)" || MAIN_ROOT="$REPO_ROOT"
fi

# ── 1b. every installed path is on disk ─────────────────────────────────────
# Phase 383 (`Q-409` P0): the installer used to drop a skill's subdirectories
# silently, so a consumer could be told to read a step file that was never
# written and nothing reported it. This compares the lock's `managed_paths` with
# the disk. It reads the MAIN checkout's lock and tree: a gitignored managed path
# exists only there, never in a worktree. A missing path is a partial install,
# which `--update` repairs, so it fails the check like a missing lock does.
MAIN_LOCK="$MAIN_ROOT/.claude/sysop.lock"
if [[ -f "$MAIN_LOCK" ]] && command -v python3 >/dev/null 2>&1; then
  MP_OUT="$(python3 - "$MAIN_LOCK" "$MAIN_ROOT" <<'PY'
import json, os, sys
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
except (OSError, ValueError):
    data = None
paths = data.get("managed_paths") if isinstance(data, dict) else None
if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
    print("?")
    raise SystemExit(0)
print(len(paths))
for p in paths:
    if not os.path.lexists(os.path.join(sys.argv[2], p)):
        print(p)
PY
)"
  MP_TOTAL="$(printf '%s\n' "$MP_OUT" | head -1)"
  if [[ "$MP_TOTAL" == "?" || -z "$MP_TOTAL" ]]; then
    info "could not read managed_paths from $MAIN_LOCK — installed files not checked"
  else
    MP_MISSING="$(printf '%s\n' "$MP_OUT" | sed '1d' | grep -c . || true)"
    if [[ "$MP_MISSING" -eq 0 ]]; then
      ok "all $MP_TOTAL installed paths present"
    else
      bad "$MP_MISSING of $MP_TOTAL installed paths missing (the lock lists them; the disk does not have them)"
      # A path the last commit holds is restored from git, not by an --update:
      # the update's pre-update snapshot would commit the deletion first and
      # leave the file back on disk untracked, so history would lack it.
      MP_TRACKED=0
      MP_UNTRACKED=0
      while IFS= read -r _mp; do
        [[ -n "$_mp" ]] || continue
        if git -C "$MAIN_ROOT" --literal-pathspecs cat-file -e "HEAD:$_mp" 2>/dev/null; then
          MP_TRACKED=$((MP_TRACKED + 1))
          (( MP_TRACKED + MP_UNTRACKED <= 10 )) && info "  missing: $_mp  (in your last commit)"
        else
          MP_UNTRACKED=$((MP_UNTRACKED + 1))
          (( MP_TRACKED + MP_UNTRACKED <= 10 )) && info "  missing: $_mp"
        fi
      done <<< "$(printf '%s\n' "$MP_OUT" | sed '1d')"
      (( MP_MISSING > 10 )) && info "  … and $((MP_MISSING - 10)) more"
      if (( MP_TRACKED > 0 )); then
        info "fix: git -C \"$MAIN_ROOT\" restore --source=HEAD --staged --worktree -- <each path marked 'in your last commit'>"
      fi
      if (( MP_UNTRACKED > 0 )); then
        info "fix: bash sysop/scripts/sysop-update.sh   (an --update re-writes every shipped path; add --yes in a non-interactive shell)"
      fi
    fi
  fi
elif [[ -f "$MAIN_LOCK" ]]; then
  info "installed paths not checked: no python3 on PATH to read the lock"
fi

# ── 3. python3 + PyYAML ─────────────────────────────────────────────────────
# Probe the interpreter run_checks.sh will ACTUALLY use (its selection order:
# the MAIN checkout's .venv/bin/python3 unconditionally when executable, then
# its venv/bin/python3, then this checkout's two, then PATH python3 — each an
# explicit probe since Phase 408, not a lookup through its PATH prefix),
# then verify PyYAML on THAT interpreter — a yaml-capable system python is no
# comfort if run_checks picks a venv python without it (adversarial-review
# finding, 2026-07-19). **From a worktree this used to answer about the
# worktree**, which has no venv, so it reported a failure run_checks.sh would
# not have had; the comment above it claimed otherwise (Phase 182).
if [[ -x "$MAIN_ROOT/.venv/bin/python3" ]]; then
  RC_PY="$MAIN_ROOT/.venv/bin/python3"
elif [[ -x "$MAIN_ROOT/venv/bin/python3" ]]; then
  RC_PY="$MAIN_ROOT/venv/bin/python3"
elif [[ -x "$REPO_ROOT/.venv/bin/python3" ]]; then
  RC_PY="$REPO_ROOT/.venv/bin/python3"
elif [[ -x "$REPO_ROOT/venv/bin/python3" ]]; then
  RC_PY="$REPO_ROOT/venv/bin/python3"
else
  RC_PY="python3"
fi
PYYAML_PY=""
if command -v "$RC_PY" >/dev/null 2>&1 && "$RC_PY" -c 'import yaml' >/dev/null 2>&1; then
  PYYAML_PY="$RC_PY"
  ok "python3 with PyYAML: $RC_PY (what run_checks.sh will use)"
else
  bad "run_checks.sh will use '$RC_PY', which lacks PyYAML (or is broken)"
  info "fix: python3 -m venv .venv && .venv/bin/pip install pyyaml   (PEP-668-safe;"
  info "     install into THAT interpreter — a yaml-capable system python won't help)"
fi

# ── 4. git hooks armed ──────────────────────────────────────────────────────
# -C anchors the (possibly relative) --git-path result to the repo root, so
# running self-check from a subdirectory doesn't misreport armed hooks.
HOOKS_DIR="$(git -C "$REPO_ROOT" rev-parse --git-path hooks 2>/dev/null)"
case "$HOOKS_DIR" in
  /*) : ;;
  *) HOOKS_DIR="$REPO_ROOT/$HOOKS_DIR" ;;
esac
# Phase 150: this check is the designated backstop now that no lifecycle script
# arms hooks, so its remedy has to be one that actually works. Under a
# configured core.hooksPath, `install_hooks.sh` deliberately skips — pointing at
# it would leave the reader unarmed with no next step. Key-set, not non-empty:
# an empty core.hooksPath means git runs no hooks at all.
HOOKS_PATH_CFG=""
HOOKS_PATH_SET=0
if HOOKS_PATH_CFG="$(git -C "$REPO_ROOT" config --get core.hooksPath 2>/dev/null)"; then
  HOOKS_PATH_SET=1
fi
if [[ "$HOOKS_PATH_SET" -eq 1 && -z "$HOOKS_PATH_CFG" ]]; then
  info "core.hooksPath is set to the empty string — git runs NO hooks at all"
fi
ARMED=0
for tmpl in "$REPO_ROOT/sysop/scripts/hooks/"*; do
  [[ -f "$tmpl" ]] || continue
  name="$(basename "$tmpl")"
  if [[ -x "$HOOKS_DIR/$name" ]]; then
    if [[ "$HOOKS_PATH_SET" -eq 1 ]]; then
      # Present, but Sysop neither wrote nor compares it — don't claim credit.
      ok "hook present: $name  (your core.hooksPath dir — yours, not Sysop-managed)"
    elif cmp -s "${MAIN_ROOT}/sysop/scripts/hooks/$name" "$HOOKS_DIR/$name" 2>/dev/null \
         || [[ ! -f "${MAIN_ROOT}/sysop/scripts/hooks/$name" ]]; then
      ok "hook armed: $name"
    else
      # Git runs the armed copy, so a letter promoted, retired or demoted in the
      # template does nothing until re-armed. Compared against the MAIN checkout's
      # template: that is what a re-arm writes, and a worktree's branch copy is not
      # (arming from a worktree pushes a branch's hooks into the shared directory).
      # Info, not a failure: a consumer may keep a deliberately different armed body.
      info "hook armed: $name — but it differs from its template (the template changed since arming, or the armed copy was edited by hand); if the template is what should run, re-arm from the main checkout: (cd \"$MAIN_ROOT\" && bash sysop/scripts/install_hooks.sh)"
    fi
    ARMED=$((ARMED + 1))
  elif [[ "$HOOKS_PATH_SET" -eq 1 ]]; then
    info "hook not present: $name  (core.hooksPath='${HOOKS_PATH_CFG}' — copy sysop/scripts/hooks/$name there yourself; install_hooks.sh skips by design)"
  else
    info "hook not armed: $name  (arm: bash sysop/scripts/install_hooks.sh)"
  fi
done
if [[ "$ARMED" -eq 0 ]] && [[ -d "$REPO_ROOT/sysop/scripts/hooks" ]]; then
  info "no hooks armed — enforcement runs only where you wire it (CI, or arm the hooks)"
fi

# ── 4a. armed hooks still naming a pre-migration path ───────────────────────
# `Q-541` leg 2. The loop above asks only whether an executable of a TEMPLATE's
# name exists. It never reads one, and it never sees a hook Sysop does not ship —
# so `pre-push` was not in the loop at all, and an armed hook whose body still
# pointed at a pre-Phase-128 `scripts/<vendor>` path passed every check while
# being dead. That is the one class of breakage a vendor-path migration produces,
# and this is the gate that is supposed to certify the migration succeeded.
#
# Iterates the ARMED directory, not the template directory, which is the whole
# point: a consumer-owned hook is exactly the one nothing else looks at.
#
# Scoped to the vendor paths actually installed under sysop/scripts/, so a consumer's
# own `$REPO_ROOT/scripts/lint_ledger.py` is not flagged. Migrated spellings are
# neutralised BEFORE matching, because the pattern has to admit the `/` in
# `$REPO_ROOT/scripts/…` — the form that actually executes — and would otherwise
# match `sysop/scripts/…` through it.
#
# This shares its VENDOR-PATH predicate with install.sh's stale-reference scanner,
# and `tests/test_self_check_stale_hooks.py` pins that half by running both over one
# corpus. It is NOT the same answer overall, and an earlier version of this comment
# claimed it was: install.sh scans hooks and CI workflows with a deliberately WIDER
# arm that matches a bare `scripts/` with no basename, because a staged-path trigger
# regex (`^scripts/…`) carries none. This check does not, on purpose — for a health
# check that has to stay quiet on a clean install, that arm is noise. The test
# asserts both halves: agreement on the vendor predicate, and the divergence,
# enumerated.
# Built from the FILES under sysop/scripts/, recursively, as paths relative to it —
# the same shape install.sh derives from NS_MOVE_OLD, which is what makes the two
# answers comparable. A first version took `basename` of the top level, which put
# the bare words `run_checks`, `ci` and `hooks` — three DIRECTORIES — into the
# alternation, so `scripts/circleci-deploy.sh`, `scripts/hooks_helper.sh` and
# `scripts/run_checks_of_ours.sh` all failed this check. That is the same
# false-positive class install.sh's own comment describes deleting, re-introduced
# here and upgraded from a report line to a non-zero exit.
# The second half below adds the directory forms, each required to be followed by
# a non-path character or end of line. `scripts/run_checks/*` in a coverage omit
# list or a semgrep `paths:` block names a directory that moved and carries no
# filename to scope to; without this it is invisible, which is a recall regression
# against the pre-Phase-309 scanner. The trailing boundary is what keeps a
# consumer's own `scripts/hooks/pre-push` out: a CONCRETE file under a moved
# directory matches only if it is itself a moved file.
# This comment sits OUTSIDE the `<( … )` on purpose (Phase 383): bash 3.2 reads an
# apostrophe in a comment inside a process substitution as an open quote, and the
# whole probe died with "bad substitution: no closing `)'". `bash -n` cannot see it.
VENDOR_ALT=""
while IFS= read -r vendor_rel; do
  [[ -n "$vendor_rel" ]] || continue
  VENDOR_ALT="${VENDOR_ALT:+$VENDOR_ALT|}${vendor_rel//./\\.}"
done < <(
  if [[ -d "$REPO_ROOT/sysop/scripts" ]]; then
    find "$REPO_ROOT/sysop/scripts" -type f 2>/dev/null \
      | sed -e "s#^$REPO_ROOT/sysop/scripts/##" \
      | grep -v '^__pycache__/\|/__pycache__/'
  fi
  if [[ -d "$REPO_ROOT/sysop/scripts" ]]; then
    find "$REPO_ROOT/sysop/scripts" -mindepth 1 -type d 2>/dev/null \
      | sed -e "s#^$REPO_ROOT/sysop/scripts/##" \
      | grep -v '^__pycache__$\|/__pycache__$' \
      | sed -e 's#$#/([^A-Za-z0-9_.-]|$)#'
  fi
)
# Scan only the directory Sysop arms. HOOKS_DIR follows core.hooksPath,
# so under the documented `core.hooksPath=scripts/hooks` idiom it named the
# consumer's OWN hooks directory — probe 4 already calls that "yours, not
# Sysop-managed", install_hooks.sh skips it, and git never runs .git/hooks while
# the key is set. There the vendor alternation's `hooks/pre-commit` and directory
# arm matched a live delegate line (`real="$top/scripts/hooks/$name"`) and printed
# a remedy that would break it. An EMPTY value runs no hooks, and --git-path
# answers `./` for it, which made this loop read the working-tree root.
# The comparison is physical (`pwd -P`) on both sides: a relative value resolves
# against the working-tree root (HOOKS_DIR is already anchored there above), a
# symlinked spelling of .git/hooks is still .git/hooks, and from a linked worktree
# the default hooks live under the COMMON dir, not the worktree's private one.
# A consumer that points core.hooksPath at the git-dir hooks directory itself is
# still scanned. The skip is printed, because a skipped probe must not read as a
# clean one. Recall this gives up: a stale vendor path inside the consumer's own
# hooks dir. Nothing re-checks that after install: install.sh's report greps the
# tracked files once, at the Phase-128 migration, and never again.
_phys_dir() { (cd "$1" 2>/dev/null && pwd -P) || printf '%s\n' "$1"; }
SCAN_4A=1
if [[ "$HOOKS_PATH_SET" -eq 1 ]]; then
  if [[ -z "$HOOKS_PATH_CFG" ]]; then
    SCAN_4A=0
    info "armed-hook path scan (4a) skipped: core.hooksPath is empty, so git runs no hooks and there is nothing to scan"
  else
    _default_hooks="$(git -C "$REPO_ROOT" rev-parse --git-common-dir 2>/dev/null)/hooks"
    case "$_default_hooks" in /*) : ;; *) _default_hooks="$REPO_ROOT/$_default_hooks" ;; esac
    if [[ "$(_phys_dir "$HOOKS_DIR")" != "$(_phys_dir "$_default_hooks")" ]]; then
      SCAN_4A=0
      info "armed-hook path scan (4a) skipped: core.hooksPath='${HOOKS_PATH_CFG}' is not this repository's git hooks directory, so Sysop does not arm it"
      info "    if a hook there calls a Sysop script, it must name sysop/scripts/<name> (Phase 128)"
    fi
  fi
fi
if [[ "$SCAN_4A" -eq 1 && -n "$VENDOR_ALT" && -d "$HOOKS_DIR" ]]; then
  # No `-x` filter. A hook that sources a non-executable helper beside it is a
  # common idiom, and the helper is where the dead path usually sits — filtering
  # on the executable bit reported green over exactly that. install.sh's scanner
  # has never filtered on it either, so this is also what makes the two agree.
  for armed_hook in "$HOOKS_DIR"/*; do
    [[ -f "$armed_hook" ]] || continue
    armed_name="$(basename "$armed_hook")"
    # git's own shipped templates are executable and are not the consumer's.
    case "$armed_name" in *.sample|*.bak*) continue ;; esac
    # `grep >/dev/null`, not `grep -q`: `-q` exits at the first match, `sed` then
    # takes SIGPIPE on its next write, and `pipefail` makes that the `if`'s status,
    # so a large hook naming the old path on line 1 read as clean.
    if sed -E 's#(sysop|companion)/scripts/#\1/@sysop-migrated@/#g' "$armed_hook" 2>/dev/null \
       | grep -E "(^|[^[:alnum:]_])scripts/($VENDOR_ALT)" >/dev/null 2>&1; then
      bad "armed hook '$armed_name' still names a pre-migration scripts/ path"
      info "    Sysop's vendor dir moved to sysop/scripts/ (Phase 128); that line no longer resolves"
      info "    fix: $HOOKS_DIR/$armed_name — repoint it at sysop/scripts/<name>"
    fi
  done
fi

# ── 4b. agent-isolation residue ─────────────────────────────────────────────
# Phase 240: the post-spawn assertion that catches this lives in /review-close
# Step 2b, so it only ever runs during a close. An ad-hoc adversarial round --
# which this project's own convention requires every phase -- spawns the same
# isolated agents and asserts nothing afterwards, so its residue accumulates
# unseen. Detection only: never delete here. A leaked worktree can hold work,
# and a wholesale wipe as a rollback is the data-loss shape Phase 165 removed.
# Count the DIRECTORY, matching /review-close Step 2b's own assertion --
# `EnterWorktree`'s `name` parameter puts a worktree at .claude/worktrees/<name>,
# so `agent-` is the default shape, not the only one, and scoping to it here
# would report clean over a named agent worktree the close would flag.
AGENT_WT="$(git -C "$REPO_ROOT" worktree list --porcelain 2>/dev/null \
             | grep -c '/\.claude/worktrees/' || true)"
AGENT_BR="$(git -C "$REPO_ROOT" for-each-ref --format='%(refname:lstrip=2)' refs/heads/ 2>/dev/null \
             | grep -c '^worktree-agent-' || true)"
if [[ "${AGENT_WT:-0}" -gt 0 || "${AGENT_BR:-0}" -gt 0 ]]; then
  info "agent-isolation residue: ${AGENT_WT:-0} worktree(s), ${AGENT_BR:-0} branch(es)"
  info "  list them: git worktree list | grep /.claude/worktrees/"
  info "  each one is a checkout an isolated agent was given and nothing reclaimed."
  info "  CHECK BEFORE REMOVING: git -C <path> status --porcelain must be empty, and"
  info "  after a squash-merge an ancestry test reports non-zero for correctly merged"
  info "  work too -- so non-zero is not evidence the branch is unmerged."
else
  ok "no agent-isolation residue (nothing under .claude/worktrees/, no worktree-agent-* branches)"
fi

# core.hooksPath is rewritten relative -> absolute by isolated-agent spawns and
# never restored. We cannot know what the owner originally set, so this reports
# the property and its consequence rather than asserting a defect.
# Read --local explicitly. HOOKS_PATH_CFG above is the MERGED value (probe 4
# wants that -- it asks which hooks actually run). The rewrite, and the restore
# command below, are --local facts: a user whose absolute value comes from
# --global was never rewritten by a spawn, and running the restore would write a
# --local key that shadows their deliberate setting.
HOOKS_PATH_LOCAL=""
if HOOKS_PATH_LOCAL="$(git -C "$REPO_ROOT" config --local --get core.hooksPath 2>/dev/null)" \
   && [[ -n "$HOOKS_PATH_LOCAL" ]]; then
  case "$HOOKS_PATH_LOCAL" in
    # `~` is not relative: git expands it, so every worktree is pinned to one
    # directory -- the exact property this arm exists to warn about.
    /*|"~"|"~/"*)
      info "core.hooksPath (--local) resolves ABSOLUTE ('${HOOKS_PATH_LOCAL}') — every"
      info "  worktree runs THAT directory's hooks, not its own branch's. If you set it"
      info "  relative, an isolated agent spawn rewrote it and did not restore it:"
      info "  restore with  git config --local core.hooksPath <your relative value>"
      ;;
    *)
      ok "core.hooksPath (--local) is relative ('${HOOKS_PATH_LOCAL}') — each worktree resolves its own"
      ;;
  esac
fi

# ── 5. optional scanners (advisory) ─────────────────────────────────────────
if command -v semgrep >/dev/null 2>&1; then
  ok "semgrep on PATH (AST checks will run)"
else
  info "semgrep not on PATH — AST checks skip (brew install semgrep / pip install semgrep)"
fi
if command -v pip-audit >/dev/null 2>&1 \
   || { [[ -n "$PYYAML_PY" ]] && "$PYYAML_PY" -c 'import pip_audit' >/dev/null 2>&1; }; then
  ok "pip-audit available (dependency audit will run)"
else
  info "pip-audit not found — dependency audit skips (pip install pip-audit)"
fi
# The pip-audit stage audits a root uv.lock through `uv export` and skips
# rather than audit the environment when uv is missing.
if [[ -f "$REPO_ROOT/uv.lock" ]] && ! command -v uv >/dev/null 2>&1; then
  info "uv.lock present but uv not on PATH — dependency audit skips (install uv)"
fi
# pyright is found through the PATH run_checks.sh builds, so probe that PATH:
# a frontend's node_modules/.bin, then a worktree's own venv, then the MAIN
# checkout's venv (`.venv/bin`, else `venv/bin`), then the caller's PATH. This
# read `$REPO_ROOT`'s venv only, so a worktree with no venv of its own printed
# `pyright not found` while run_checks.sh found the main checkout's.
RC_DIRS=""
_rc_dir() { [[ -d "$1" ]] && RC_DIRS="${RC_DIRS}${1}:"; return 0; }
_rc_fb="$REPO_ROOT/frontend/node_modules/.bin"
[[ -d "$_rc_fb" ]] || _rc_fb="$MAIN_ROOT/frontend/node_modules/.bin"
_rc_dir "$_rc_fb"
if [[ "$REPO_ROOT" != "$MAIN_ROOT" ]]; then
  _rc_lv="$REPO_ROOT/.venv/bin"; [[ -d "$_rc_lv" ]] || _rc_lv="$REPO_ROOT/venv/bin"
  _rc_dir "$_rc_lv"
fi
_rc_mv="$MAIN_ROOT/.venv/bin"; [[ -d "$_rc_mv" ]] || _rc_mv="$MAIN_ROOT/venv/bin"
_rc_dir "$_rc_mv"
if PYRIGHT_AT="$(PATH="${RC_DIRS}${PATH}" command -v pyright 2>/dev/null)" && [[ -n "$PYRIGHT_AT" ]]; then
  ok "pyright available: $PYRIGHT_AT (Python typecheck will run)"
else
  info "pyright not found — Python typecheck skips (pip install pyright)"
fi

# ── 6. review-round evidence (Phase 143) ────────────────────────────────────
# Two independent signals that a review round was abandoned rather than clean:
#   a) a PENDING MARKER that outlived its round — the round started and died
#      (refusal after starting, crash, quota exhaustion, context death). The
#      skills write these; only a completed round clears its own.
#   b) ASYMMETRIC round history — one review skill has completed rounds while
#      the other has none. That is the signature of a model which refuses one
#      task class outright (measured: one frontier non-Claude model refuses
#      /security-audit 2/2). Symmetric absence is a not-yet-started loop, not
#      a refusal, and reports neutral.
# Neither can catch a refusal that precedes the skill's first step — nothing
# running inside the refused round can. That is why this check lives out here.
printf '\n'
# Markers, and the canonical round history, live at the MAIN checkout — the
# skills write there via --git-common-dir (Phase 32 lock precedent), and the
# other two readers (run_checks pre-scan, /sitrep) resolve the same way. Anchor
# probe 6 to the main root too, or a self-check run from inside a worktree reads
# the empty worktree copy and reports a false all-clear on an abandoned round —
# the exact silent under-report this phase exists to close (adversarial review,
# 2026-07-23, reproduced from both the mechanics and evidence lenses).
# MAIN_ROOT is resolved once, above probe 3 (Phase 182 hoisted it there so the
# PyYAML probe anchors the same way this one does).
PENDING_DIR="$MAIN_ROOT/sysop/runtime/pending-rounds"
STALE_MIN=120  # first-guess live/stale split; tune on real use. Minute
               # granularity (find -mmin) is deliberately coarse — the ~60s
               # boundary skew vs the second-based python surfaces is well
               # inside "tune on real use".
PENDING_N=0
STALE_N=0
if [[ -d "$PENDING_DIR" ]]; then
  PENDING_N=$(find "$PENDING_DIR" -maxdepth 1 -type f -name '*.pending' 2>/dev/null | wc -l | tr -d ' ')
  STALE_N=$(find "$PENDING_DIR" -maxdepth 1 -type f -name '*.pending' -mmin "+$STALE_MIN" 2>/dev/null | wc -l | tr -d ' ')
fi
if [[ "$PENDING_N" -eq 0 ]]; then
  ok "no review round left pending"
elif [[ "$STALE_N" -eq 0 ]]; then
  info "$PENDING_N review round(s) in flight (started <${STALE_MIN}m ago) — likely a live session"
else
  bad "$STALE_N review round(s) started and never completed — their results are absent or partial"
  while IFS= read -r m; do
    [[ -n "$m" ]] || continue
    started="$(sed -n 's/^started: //p' "$m" 2>/dev/null | head -1)"
    info "    $(basename "$m") — started ${started:-unknown}"
  done < <(find "$PENDING_DIR" -maxdepth 1 -type f -name '*.pending' -mmin "+$STALE_MIN" 2>/dev/null)
  info "    an abandoned round writes no review_tasks.md entries and raises no error"
  info "    re-run the skill; delete the marker only once you have confirmed the round is dead"
fi

# Arm receipts (Phase 388, `Q-409` P2). `/review-close` opens one at Step 1 and checks it
# at Step 8. A receipt no check read, holding an arm that became due and was never loaded,
# is a close that skipped a step file or stopped before its report, and neither leaves any
# other trace. Lifecycle only: loop mode installs neither the skill nor the script, so a
# missing script is silence, not a pass.
ARMS_PY="$MAIN_ROOT/sysop/scripts/close_arms.py"
if [[ -f "$ARMS_PY" && -d "$MAIN_ROOT/sysop/runtime/close-arms" ]] && command -v python3 >/dev/null 2>&1; then
  if ARMS_OUT="$(cd "$MAIN_ROOT" && python3 "$ARMS_PY" unchecked 2>&1)"; then
    if [[ -z "$ARMS_OUT" ]]; then
      ok "no /review-close left an arm due and unloaded"
    else
      if grep -q '^UNCHECKED: ' <<< "$ARMS_OUT"; then
        bad "a /review-close left an arm due and never loaded, and no Step 8 checked it"
      fi
      if grep -q '^UNREADABLE: ' <<< "$ARMS_OUT"; then
        bad "a /review-close arm receipt cannot be read, so whether an arm was skipped is unknown"
      fi
      while IFS= read -r ln; do info "    $ln"; done <<< "$ARMS_OUT"
      info "    the close skipped a step file or stopped before Step 8, or its receipt is"
      info "    damaged: read its report, then delete sysop/runtime/close-arms/<close-id>.tsv"
    fi
  else
    bad "close_arms.py unchecked failed: $ARMS_OUT"
  fi
fi

# Last completed round per skill. Read the active file AND the archive (the
# archiver relocates whole rounds at its size threshold, so a diligent
# consumer's active file legitimately shows no security rounds), and match by
# SUBSTRING — Step 5b merges same-day rounds into a combined
# "— Code Quality Review + OWASP Security Audit" header, which a suffix-keyed
# parse would report as a round that never ran. Fail soft to "unknown".
ROUND_SRC=()
[[ -f "$MAIN_ROOT/review_tasks.md" ]] && ROUND_SRC+=("$MAIN_ROOT/review_tasks.md")
[[ -f "$MAIN_ROOT/review_tasks_archive.md" ]] && ROUND_SRC+=("$MAIN_ROOT/review_tasks_archive.md")
if [[ "${#ROUND_SRC[@]}" -eq 0 ]]; then
  info "no review_tasks.md yet — the convention loop has not run here"
else
  HEADERS="$(grep -h '^## Round ' "${ROUND_SRC[@]}" 2>/dev/null)"
  QUAL_LAST="$(printf '%s\n' "$HEADERS" | grep 'Code Quality Review'   | sed -n 's/.*(\([0-9][0-9-]*\)).*/\1/p' | sort | tail -1)"
  SEC_LAST="$( printf '%s\n' "$HEADERS" | grep 'OWASP Security Audit'  | sed -n 's/.*(\([0-9][0-9-]*\)).*/\1/p' | sort | tail -1)"
  if [[ -n "$QUAL_LAST" && -n "$SEC_LAST" ]]; then
    ok "last code-quality round: $QUAL_LAST · last security audit: $SEC_LAST"
  elif [[ -z "$QUAL_LAST" && -z "$SEC_LAST" ]]; then
    info "no completed review rounds recorded yet — nothing has run, which is not a fault"
  else
    # Advisory, NOT a failure. Round history cannot tell "the model refused this
    # task class" apart from "the human hasn't run it yet" — both leave exactly
    # this trace. Failing here would redden every adopter still working through
    # the loop, and a check that cries wolf on the healthy case is worth less
    # than no check. Name both readings and let the human decide.
    if [[ -z "$SEC_LAST" ]]; then
      info "asymmetric round history: code-quality rounds exist (last $QUAL_LAST), no security audit has completed"
      info "    either /security-audit has not been run here yet, or it is being"
      info "    refused/abandoned — see docs/loop-mode.md § What loop mode does not promise"
    else
      info "asymmetric round history: security audits exist (last $SEC_LAST), no code-quality round has completed"
      info "    either /codebase-review has not been run here yet, or it is failing silently"
    fi
  fi
fi

# Tier-0 round coverage (_shared/fanout-evidence.md). The probes above ask
# whether a round ran; this asks how much of the codebase it actually opened.
# Loop mode ships no /sitrep, so this is the only surface where a loop-mode
# consumer sees a round that finished having covered ~1% of its own declared
# scope. The line itself is always printed (it is the number a consumer came
# here for); the FAILURE is raised only on a self-contradiction — a round that
# labelled itself thin is correct and must not be reddened for it.
RECEIPT_DIR="$MAIN_ROOT/sysop/runtime/round-receipts"
if [[ -d "$RECEIPT_DIR" ]]; then
  # Newest by MTIME, not by name. Receipts are `<skill>.<epoch>-<pid>.json`, so a
  # lexical sort ranks by skill name first and would report the older skill's
  # round as "last" whenever both have run — reporting a stale round as current
  # is worse than reporting none. `ls -t` is the portable mtime sort (BSD + GNU).
  LATEST="$(cd "$RECEIPT_DIR" 2>/dev/null && ls -t -- *.json 2>/dev/null | head -1)"
  if [[ -n "$LATEST" ]]; then
    R="$RECEIPT_DIR/$LATEST"
    _rfield() { sed -n "s/.*\"$1\"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p" "$R" 2>/dev/null | head -1; }
    _rstr()   { sed -n "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"\(.*\)\".*/\1/p"     "$R" 2>/dev/null | head -1; }
    LINE="$(_rstr line)"; KIND="$(_rstr kind)"; DONE_AT="$(_rstr completed)"
    R_MAN="$(_rfield manifest)"; R_OPEN="$(_rfield opened)"; R_GREP="$(_rfield grepped)"
    R_TRACK="$(_rfield tracked)"
    if [[ -n "$LINE" ]]; then
      info "last round coverage: $LINE${DONE_AT:+  (closed $DONE_AT)}"
    else
      info "last round closed with no coverage line recorded — see $LATEST"
    fi
    # A fan-out round whose header had no `Fan-out coverage` line: the receipt
    # records the string `unreported` (a dict when present, null when solo, so
    # `_rstr` matches only this one form). Info, like every unreported number
    # here: the failure is reserved for a round contradicting its own label.
    if [[ "$(_rstr fanout)" == unreported ]]; then
      info "    fan-out round recorded no per-worker coverage (no \`Fan-out coverage\` line in its round header)"
    fi
    # The anchor: `manifest` is the round's own claim, `tracked` was counted at
    # close. Shown, never judged — a scoped round legitimately speaks for a
    # fraction of the repo, and so does a full round with real exclusions. It is
    # here so the reader can see which.
    if [[ -n "$R_TRACK" ]]; then
      info "    repository had $R_TRACK tracked files at close (counted, not self-reported)"
    fi
    if [[ -z "$R_OPEN" || -z "$R_MAN" ]]; then
      info "    coverage is unreported for that round — an absent number reads as a clean pass"
    elif [[ "$KIND" == Full* ]]; then
      # The self-contradiction check, matched to /sitrep's: a round that
      # declared a FULL pass but reached under a third of its own declared
      # scope. Loop mode ships no /sitrep, so without this the only loop-mode
      # surface would print the collapsed round's own self-flattering line and
      # say nothing. A Scoped/Sampled round declared its narrowness and is
      # exempt — a check that fires on the honest case gets ignored.
      if [[ "$(( ( R_OPEN + ${R_GREP:-0} ) * 3 ))" -lt "$R_MAN" ]]; then
        bad "last review round declared Full over $R_MAN files but reached $(( R_OPEN + ${R_GREP:-0} ))"
        info "    opened $R_OPEN — re-run with sub-agent dispatch, or relabel the round"
        info "    Sampled and name the basis; a Full label over 1/3 coverage overstates it"
      fi
    fi
  fi
fi

printf '\n%d passed, %d failed\n' "$PASS" "$FAIL"
[[ "$FAIL" -eq 0 ]] || exit 1
exit 0
