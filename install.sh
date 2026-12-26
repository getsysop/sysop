#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────
# Sysop installer
#
# Installs the Sysop workflow (core + selected packs) into a
# target project. Companion content (docs, scripts, git hooks,
# convention maps, security maps, checks registry, semgrep rules)
# lands under <target>/.claude/ and the <target>/sysop/ vendor dir
# (sysop/scripts/, sysop/scripts/hooks/, sysop/docs/) per WORKFLOW.md § 8.
# The teachable boundary (Phase 128): sysop/ is Sysop's; everything else
# (tasks/, CLAUDE.md, .gitignore) is the consumer's.
#
# Modes:
#   (default)        Fresh install. Refuses if the target tree has
#                    uncommitted changes (override with --force).
#   --update         Upgrade a tracked install. Reads the existing
#                    .claude/sysop.lock, snapshots dirty managed
#                    paths into a single commit, overwrites managed
#                    files with the upstream version, refreshes the
#                    lock. Does NOT auto-commit the update — review
#                    via `git diff <snapshot>..HEAD` and commit
#                    intentionally. (WORKFLOW.md § 8.2b)
#   --adopt          One-time backfill for consumers installed before
#                    Phase 7. Writes + commits a .claude/sysop.lock
#                    matching the current install state; future runs
#                    can use --update.
#   --check          Read-only: report how many upstream commits the
#                    target is behind on managed paths. Requires
#                    --source <path-to-sysop-clone>.
#
# Usage:
#   bash install.sh [TARGET] [OPTIONS]
#
# See: bash install.sh --help
# ──────────────────────────────────────────────────────────────
set -euo pipefail

# Requires bash 4+ (associative arrays). macOS ships /bin/bash 3.2 by default;
# users should `brew install bash` or invoke via `bash install.sh` from a PATH
# where a modern bash takes precedence.
if (( ${BASH_VERSINFO[0]:-0} < 4 )); then
  echo "❌ install.sh requires bash 4 or newer (you have ${BASH_VERSION:-unknown})." >&2
  echo "   On macOS: brew install bash, then invoke as 'bash install.sh ...'." >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$SCRIPT_DIR"

# Packs available in this repo (must match packs/<name>/ dirs).
ALL_PACKS=(python postgres nextjs-react llm beancount flutter kotlin mcp-server pandas streamlit swift-ios)

# Pack-name validation regex (also used to reject path-traversal).
PACK_NAME_RE='^[a-z][a-z0-9-]*$'

# Defaults
TARGET=""
PACKS_ARG=""
# Phase 75: distinguishes "--packs was given (any value, incl. '' or 'auto')"
# from "no --packs at all". Load-bearing so that an explicit --packs '' (core
# only) or a --packs auto that detects nothing does NOT silently fall through
# to the interactive picker.
PACKS_PROVIDED=0
DRY_RUN=0
FORCE=0
ASSUME_YES=0
ARM_HOOKS=1   # arm git hooks by default; --no-arm-hooks to skip
UPDATE_MODE=0
ADOPT_MODE=0
CHECK_MODE=0
CHECK_SOURCE=""
ANCHOR_OVERRIDE=""

# Phase 123: install shape. `full` (default) ships the whole workflow (planning,
# task queue, worktrees, merge gate). `loop` ships only the convention loop
# (audit/review skills + maps + checks + the review_tasks.md ledger) into a repo
# whose owner keeps their own branching/merge workflow — no tasks/ scaffold, no
# root workflow docs, a filtered skill/script/permission set. Recorded in the
# lock; --update re-resolves the recorded mode (upgrade loop→full via
# `--update --mode full`; downgrade full→loop via `--update --mode loop`, `Q-671`,
# which the obsolete-path sweep and install_permissions carry — see DOWNGRADE).
# The exclude lists below are asserted exact by tests/test_install_loop_mode.py:
# a new lifecycle skill/script must be added here or the test fails.
INSTALL_MODE="full"
MODE_PROVIDED=0
# Skills excluded from loop mode (the lifecycle set). The loop bundle is the
# complement: codebase-review, security-audit, test-audit, report-issues,
# contribute-convention (+ _shared, partial-filtered below).
LOOP_EXCLUDE_SKILLS="intake add-task claim-task auto-build auto-fix auto-judge next-task roadmap sitrep triage plan-review document-work review-close onboard daily-summary release share-wins pr-dependabot"
# _shared/ partials NOT in the five loop skills' closure (leg-1 audit). Kept:
# adversarial-review, permission-guard, promotion-write-target, test-assessment-rubric,
# fanout-evidence (Phase 138), upstream-repo (Phase 147).
LOOP_EXCLUDE_SHARED="agy-lifecycle codex-lifecycle decomposition-rubric guided-mode main-push-guard plan-review-preference ui-verify"
# Companion scripts excluded from loop mode (lifecycle-coupled). Kept: run_checks*
# (+ run_checks/ dir), _log.py, review_index.py, archive_review_tasks.py and the
# _tracker_lock.py it imports,
# install_hooks.sh, sysop-update.sh, the model-role set (_model_roles.py, _skill_walk.py,
# resolve/check/migrate_skill_model.py — mode-agnostic; operate on shipped skills),
# _git_lib.sh (Phase 368, `Q-376`: the pre-merge-commit hook, armed in both
# modes, sources it to resolve the protected branch) and default_branch.sh (the
# command that hook's fallback warning tells the operator to run), and git_check.py
# (Phase 526, `Q-804`: both review skills check the index before each of their commits).
LOOP_EXCLUDE_SCRIPTS="_lifecycle_common.py agy_hooks.py agy_lifecycle.py backfill_completed_dates.py batch_work.sh claim_task.sh clear_user_action.py cleanup_worktrees.sh close_batch.sh close_gate.py close_run.py codex_lifecycle.py ignored_refs.py clone_sync.py smoke_detect.py pending_doc_collect.py close_index.py claim_record.py trailer_probe.py follow_up_check.py feature_branch.py convention_size.py convention_map.py gate_verdict.py security_map_filter.py claim_artifacts.py workspace_locate.py resolve_append_conflict.py smoke_record.py pr_head_check.py published_merge.py reverted_heads.py _closed_tasks.py _key_value.py _doc_drift.py _ignored_link.py close_check.py close_arms.py git_ro.py review_pins.py close_state.py next_task.py parse_subagent_envelope.py pending_doc_hold.py permission_denied_hook.py pr_dependabot.py scope_overlap.py sitrep_survey.py validate_tasks.py"
# `Q-671`: set when `--update --mode loop` runs over a full install's lock. The
# sweep then removes the lifecycle paths (they leave MANAGED_PATHS), and
# install_permissions strips the full-only allow rules and Sysop's hooks, since
# its merge only ever adds.
DOWNGRADE=0
# `CLAUDE.md` sections only lifecycle skills read (WORKFLOW.md § 6.1). A downgrade
# lists the ones present and never edits the file: it is the consumer's.
# tests/test_install_loop_mode.py checks no loop skill reads one.
LOOP_UNUSED_CLAUDE_SECTIONS=(
  "Pre-merge verification" "Merge policy" "Second reader" "Unattended close class"
  "Plan review" "Guided mode" "Post-deploy verification"
  "Pending documentation routing" "Task Workflow"
)
# Phase 111: --ref pins the install/update source to a git tag/rev (a reviewed
# release) instead of the source clone's live HEAD. REF_WORKTREE holds the
# materialised-rev worktree; SYSOP_SRC_CLONE holds the original clone (needed to
# remove that worktree on exit, since a worktree can't cleanly remove itself).
REF_OVERRIDE=""
REF_WORKTREE=""
# The commit --ref pinned, resolved before the temporary worktree is made (the
# preserved-paths summary names it in its `git diff` lines).
REF_COMMIT=""
SYSOP_SRC_CLONE=""

# Phase 142: Codex-native skill registration. The installer emits two RELATIVE
# symlinks under <target>/.agents/skills/ pointing at the shipped review-skill
# dirs, so a Codex CLI session discovers and selects them natively (and gets the
# $codebase-review / $security-audit selectors) with no converted or duplicated
# files — one source of truth, zero drift surface. Both install modes: full mode
# installs the same two skill dirs at the same paths, so splitting on mode would
# buy nothing.
#
# Opt-in (Phase 511; on by default from Phase 142): --codex-links turns them on
# and the choice is PERSISTED in the lock (codex_links), so the documented
# one-line `sysop/scripts/sysop-update.sh` honors it without retyping the flag.
# A recorded boolean keeps the choice. With no recorded choice, an existing
# Sysop review link keeps the links on. CODEX_LINKS_PROVIDED
# distinguishes "a flag was given this run" from "inherit the lock".
CODEX_LINKS=0
CODEX_LINKS_PROVIDED=0
# Set by preflight_codex_links when the capability probe fails: link CREATION is
# disabled for this run, but links that already exist and are still ours stay
# recorded and managed. That asymmetry is load-bearing — a transient mid-update
# probe failure must not drop the paths from MANAGED_PATHS and feed a consumer's
# working links to the obsolete sweep.
CODEX_LINKS_CREATE_DISABLED=0
# Target-local probe dir; cleaned inline and by the EXIT trap.
CODEX_PROBE_TMP=""
# --codex-links registers the review skills. The full-mode preview adds the lifecycle skills.
CODEX_SKILLS=(codebase-review security-audit)
CODEX_LIFECYCLE_SKILLS=(next-task claim-task document-work review-close)
CODEX_LIFECYCLE=0
CODEX_LIFECYCLE_PROVIDED=0

# Google Antigravity CLI (`agy`) integration. Emits/merges:
#   - AGENTS.md (minimal `@[CLAUDE.md](CLAUDE.md)` bridge when absent; never
#     overwrites a consumer-authored AGENTS.md)
#   - .agents/skills.json (points Antigravity at `.claude/skills`, excluding
#     `_shared`, so every installed skill is discovered with zero duplicated
#     SKILL.md files and stays in sync across loop/full mode switches; added
#     only when no `.claude/skills` entry exists, and an existing one is left
#     as it is)
#
# Opt-in (Phase 511; on by default from Phase 506): --antigravity turns it on and
# the choice is PERSISTED in the lock (antigravity), mirroring CODEX_LINKS above:
# a recorded boolean keeps the choice. With no recorded choice,
# _resolve_setup_choices checks for evidence of an existing Sysop setup.
ANTIGRAVITY=0
ANTIGRAVITY_PROVIDED=0
ANTIGRAVITY_AGENTS_MD_MARKER="<!-- sysop:managed:agents-md -->"
AGY_LIFECYCLE=0
AGY_LIFECYCLE_PROVIDED=0
# Who owns .agents/skills.json and .agents/hooks.json (see the Antigravity section):
# read from the lock before the run (PRIOR), and recorded for the lock this run writes (OWN).
AGY_MANIFEST_PRIOR=""
AGY_MANIFEST_OWN=""
AGY_HOOKS_PRIOR=""
AGY_HOOKS_OWN=""
AGY_AGENTS_MD_DONE=0
AGY_SKILLS_JSON_DONE=0
AGY_HOOKS_DONE=0

# Location of the install manifest, relative to <target>.
LOCK_REL=".claude/sysop.lock"
LOCK_VERSION=1

# Phase 306 (`Q-539`): the installer copies $REPO_ROOT's WORKING TREE, while the
# lock records $REPO_ROOT's HEAD (get_sysop_commit). Those are the same tree only
# when the source clone is clean, so a consumer's `sysop_commit` can name a commit
# whose tree was never what landed. Probed once, before anything is written.
#   0 = clean (or a non-git source, which has no committed state to differ from)
#   1 = uncommitted changes under the source paths the installer actually reads
SOURCE_DIRTY=0
SOURCE_DIRTY_PROBED=0
SOURCE_DIRTY_COUNT=0
# `Q-676`: 1 once resolve_skill_models has applied the role mapping, the only state in
# which served_models.local.yml is in effect. print_model_defaults reads it, and
# MODEL_EFFORTS_APPLIED, 0 when a preserved resolver predates `efforts:` (Phase 398's round).
MODEL_ROLES_APPLIED=0
MODEL_EFFORTS_APPLIED=1
# The source paths the installer reads. Derived from install.sh's own
# `$REPO_ROOT/...` references, not from a mental model of them — the top-level
# prefixes are `core/` and `packs/`, plus install.sh itself, whose uncommitted
# state changes the installer that runs. `tests/test_install_source_dirty.py`
# re-derives this population from the file and fails if a new source root
# appears without being added here.
SOURCE_SCAN_PATHS=(core packs install.sh)

# Populated by copy_file / concat_files / install_permissions during install.
# Paths are stored relative to <target>. Drives lock-file `managed_paths` and
# the --update mode's snapshot + deletion logic.
MANAGED_PATHS=()

# Resolved pack list. Declared empty here (not just inside resolve_selected_packs)
# so it is always a set-but-empty array: the lockless-fresh old-layout guard reads
# it via _ns_vendor_basenames BEFORE resolve_selected_packs runs, and an unset
# array would trip `set -u`. resolve_selected_packs fully reassigns it later.
SELECTED_PACKS=()

# Phase 24a: pick a python3 that can `import yaml`. Tries the consumer's
# project venv first, since that is where pyyaml lives on a PEP-668 host.
# Falls back to system python3. Returns empty if neither works; caller
# decides how to react.
#
# Phase 183: this comment used to say "validate_tasks.py runs via
# .venv/bin/python3 from the pre-commit hook" — the doctrine that kept
# minting the command-word defect, and the last instance of it, missed by
# that phase's own sweep because a shell comment carries no invocation for
# the guard to see. The hook resolves an interpreter (see
# git-hooks/examples/pre-commit-tasks-validate.example) and the validator
# resolves venv PyYAML itself (Phase 182); nothing prescribes it venv-prefixed.
pick_python_with_yaml() {
  local candidate
  for candidate in "$TARGET/.venv/bin/python3" "$TARGET/venv/bin/python3" "python3"; do
    if [[ "$candidate" == */* ]] && [[ ! -x "$candidate" ]]; then continue; fi
    if "$candidate" -c "import yaml" >/dev/null 2>&1; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  return 1
}

# Phase 24a: concat-file project suffixes. Maps a concat-style managed path
# (target-relative) to its consumer-authored `*.project.<ext>` sibling. When
# the sibling exists in the target tree, concat_files appends (markdown) or
# YAML-merges (checks.yml) it AFTER the regenerated core+pack body — so
# consumer-specific sections survive every `--update` regeneration. The
# `*.project.<ext>` files are NEVER written by the installer and are NOT in
# MANAGED_PATHS; same protection property as `tasks/index.yml` (Phase 16)
# and `SYSOP_ISSUES.md` (Phase 13). See WORKFLOW.md § 8.2c.
declare -A SYSOP_PROJECT_SUFFIXES=(
  [".claude/convention_map.md"]=".claude/convention_map.project.md"
  [".claude/security_map.md"]=".claude/security_map.project.md"
  [".claude/checks.yml"]=".claude/checks.project.yml"
)

# Phase 25 (BeanRider ISSUE-0026): consumer-authored placeholder substitution.
# Pack `checks.yml.fragment` files ship `paths:` lists with placeholder tokens
# (`<api module>/`, `<scripts dir>/`, `<datajobs dir>/`, etc.) that name the
# project layout abstractly. Without substitution, consumers either hand-edit
# `.claude/checks.yml` after every `--update` (regression channel) or restate
# every check in `.claude/checks.project.yml` (verbose, loses upstream
# comments). Phase 25 lets consumers author one YAML file mapping each token
# to its concrete project path; `concat_files` applies the map to the
# regenerated body AFTER concat + BEFORE suffix-file append. Same protection
# property as Phase 24a's suffix files — never written by the installer, NOT
# in MANAGED_PATHS, byte-faithful to consumer authoring. See WORKFLOW.md
# § 8.2c (Phase 25 paragraph).
SYSOP_SUBSTITUTIONS_FILE=".claude/substitutions.project.yml"
# The consumer's layer files: never written by the installer, each read by it to
# shape a managed output. The role override re-resolves skill pins, the three
# overlays above are appended or merged onto the concat outputs, and the
# substitutions file rewrites checks.yml's `paths:` tokens. The pre-overwrite
# divergence check rebuilds the old install with these as they stood when each
# committed path was last written, so content the consumer's own layers produced
# is not reported as a local edit.
SYSOP_LAYER_FILES=(
  ".claude/served_models.local.yml"
  ".claude/convention_map.project.md"
  ".claude/security_map.project.md"
  ".claude/checks.project.yml"
  "$SYSOP_SUBSTITUTIONS_FILE"
)
SUBSTITUTION_KEYS_LOADED=0
SUBSTITUTION_KEYS_LIST=()
declare -A SUBSTITUTION_USAGE_COUNT=()

# Phase 24b: shadow target lifecycle + preservation state. The shadow worktree
# Phase 8 already builds via reconstruct_old_install() is hoisted to module
# scope so copy_file() can per-file diff against it during the install
# pipeline. Set during `--update` non-`--force`; empty otherwise (preservation
# short-circuits). PRESERVED_PATHS captures paths whose overwrite was skipped
# because the consumer modified them since the lock's sysop_commit;
# ACCEPT_UPSTREAM is a set of target-relative paths the consumer explicitly
# opted to take upstream content for (via --accept-upstream / -list). See
# WORKFLOW.md § 8.2c (Phase 24b paragraph). A maintainer-side note carrying the
# fuller rationale lived at PHASE_24_HANDOFF.md § 4.5, deleted as spent by Phase
# 194; recover from git history if the reasoning is ever needed again.
DIVERGENCE_SHADOW=""
# The divergence check's temporary worktree of the Sysop source, and the repo it
# belongs to: set while it exists, so the EXIT trap removes it on any early exit.
DIVERGENCE_WORKTREE=""
DIVERGENCE_WORKTREE_REPO=""
DIVERGENCE_STDERR_TMP=""
# The layer-aware comparison's scratch (detect_committed_divergence only; copy_file
# never reads it): one directory holding each shadow rebuilt with a set of the
# consumer's layer files, the layer sets themselves, and a python3 wrapper. Cleaned
# by _cleanup_install_temp. DIVERGENCE_LAYER_SHADOWS maps a layer-set key (one
# blob id or `-` per SYSOP_LAYER_FILES entry) to the shadow built from it, or to ""
# when that build failed. DIVERGENCE_ANCHOR_SHADOW is _divergence_anchor_shadow's
# return slot: a command substitution would build in a subshell, outside the trap.
DIVERGENCE_LAYER_TMP=""
DIVERGENCE_LAYER_SEQ=0
DIVERGENCE_LAYER_NOTED=0
DIVERGENCE_PACKS_CSV=""
DIVERGENCE_COMPARE_BASE=""
DIVERGENCE_ANCHOR_SHADOW=""
declare -A DIVERGENCE_LAYER_SHADOWS=()
# Layer files present in the working tree but absent from HEAD. No commit can say
# when they took effect, so every anchor takes them as in effect throughout, the
# assumption the shadow made before the comparison was layer-aware.
declare -A DIVERGENCE_LAYER_UNTRACKED=()
OLD_COMMIT=""
PRESERVED_PATHS=()
# The preserved paths whose upstream copy differs from the copy the consumer's edit was
# based on, each mapped to its source path relative to REPO_ROOT (for the summary's
# `git diff` line). PRESERVED_BASE maps each to "<base commit> <base blob>" when the base is
# known, and KEPT_BASE_PREV holds the previous lock's record: each `kept_behind_upstream`
# path, mapped to its `kept_base` pair or to "" when the lock records no base for it.
declare -A PRESERVED_UPSTREAM_CHANGED=()
declare -A PRESERVED_BASE=()
# Kept hook templates are read apart from scripts: a populated hook descends from the whole
# of core/companion/git-hooks/, examples/ included, which the installer never copies, so its
# lag is that directory's change from the old install to this update (HOOKS_DIR_STATE: same,
# differs or unknown, read once by _hooks_dir_state), and nothing about it is stored.
PRESERVED_HOOKS=()
HOOKS_DIR_STATE=""
# The commit a kept hook is read from: the lock as committed when an earlier --update
# advanced it on disk without a commit (set beside the snapshot's anchor), else OLD_COMMIT.
# HOOKS_DIR_BASE is that commit resolved, for the note and the printed diff.
HOOKS_BASE=""
HOOKS_DIR_BASE=""
declare -A KEPT_BASE_PREV=()
declare -A ACCEPT_UPSTREAM=()
# A sysop/scripts file --update keeps as the consumer's, unmanaged (out of managed_paths):
# OLD_MANAGED_NEW holds the old lock's managed paths in their sysop/ spelling;
# KEPT_UNLISTED holds a file there the old lock did not list that differs from this update's
# copy, and KEPT_UNSHIPPED an edited copy this update does not install.
declare -A OLD_MANAGED_NEW=()
# Set while the migration's dry-run probe runs the pipeline: the probe derives every path
# the pipeline installs, so nothing is kept there, and nothing it marks may reach the real run.
NS_PROBE=0
KEPT_UNLISTED=()
KEPT_UNSHIPPED=()
# Phase 128: sysop/ namespace migration state. MIGRATION_MODE is set when the
# --update flow detects an old-layout tree OR an old-spelled lock. NS_MOVE_OLD/NEW
# hold the FULL old→new move map (index-aligned) — every moved-prefix path in the
# new managed set, independent of on-disk state, so _ns_move_tree's per-file guards
# stay idempotent and a crash-resume shadow move can realign an already-moved tree.
# NS_MOVE_PENDING counts the moves that still have real working-tree work (old
# present, new absent); it gates the migration preflight. NS_STALE_REFS accumulates
# the T4 stale-reference findings.
MIGRATION_MODE=0
NS_MOVE_OLD=()
NS_MOVE_NEW=()
NS_MOVE_PENDING=0
NS_STALE_REFS=()
# Per-file cap on the stale-reference report (see _ns_scan_stale_refs).
NS_STALE_REF_CAP=20
NS_SWEPT_COUNT=0
# Phase 123: temp file holding the loop-mode-filtered settings.json template
# (cleaned by _cleanup_install_temp on the EXIT trap).
LOOP_SETTINGS_TMP=""
# Phase 255 (`Q-381`): temp file holding the settings.json template with the
# default-branch allow rule rewritten for THIS consumer (cleaned on the same trap).
BRANCH_SETTINGS_TMP=""

usage() {
  cat <<'EOF'
Usage: bash install.sh [TARGET] [OPTIONS]

Install Sysop into a target project.

Arguments:
  TARGET                Path to target project. Prompted for if omitted.

Options:
  --packs LIST          Comma-separated pack list (e.g. python,postgres,nextjs-react),
                        or the literal 'auto' to detect the stack from the target tree,
                        or '' for core only. If omitted, runs the interactive pack picker
                        (fresh install, which offers the detected stack as the default) or
                        reads packs from .claude/sysop.lock (--update / --adopt).
  --mode loop|full      Install shape (default full). 'full' is the whole workflow
                        (planning, task queue, worktrees, merge gate). 'loop' installs
                        only the convention loop — audit/review skills, maps, checks,
                        and the review_tasks.md ledger — into a repo whose owner keeps
                        their own branching/merge workflow (no tasks/ scaffold, no root
                        workflow docs). Recorded in the lock; --update re-applies it.
                        Upgrade loop→full: --update --mode full (additive). Downgrade:
                        reinstall fresh. Not valid with --adopt/--check.
  --dry-run             Print planned operations without writing.
  --force               Fresh install: allow uncommitted changes in the target tree.
                        --update: skip the pre-update snapshot step (overwrite directly).
  --no-arm-hooks        Don't copy hook templates into .git/hooks/. (Templates still land
                        in <target>/sysop/scripts/hooks/; run sysop/scripts/install_hooks.sh later.)
  --codex-links         Create the two .agents/skills/ symlinks that register the review
                        skills natively with the Codex CLI, in either mode (they point at
                        .claude/skills/, so there are no duplicated files). Off unless
                        asked for. The choice is RECORDED IN THE LOCK, so a later plain
                        `sysop/scripts/sysop-update.sh` honors it without the flag; an
                        install whose lock already records them keeps them. If a path
                        already exists there and isn't ours, the install stops rather
                        than clobber it.
  --no-codex-links      Turn the Codex skill links off; links still exactly Sysop's are
                        removed on that run (under --adopt, by the next --update).
                        This also skips any opted-in lifecycle links.
  --antigravity         Set up Antigravity CLI (`agy`): the AGENTS.md bridge and the
                        .agents/skills.json discovery manifest, in either mode (never
                        overwriting a consumer-authored AGENTS.md or consumer skills.json
                        fields). Off unless asked for. The choice is RECORDED IN THE LOCK,
                        so a later plain `sysop/scripts/sysop-update.sh` honors it without
                        the flag.
  --no-antigravity      Turn Antigravity setup off; removes only what Sysop added, as the
                        lock records it (under --adopt, on the next --update).
                        This also disables any opted-in Antigravity lifecycle hooks.
  --agy-lifecycle       Preview the attended Antigravity (`agy`) lifecycle in full mode.
                        Installs Sysop's Stop (envelope receipts) and SessionStart (full
                        CLAUDE.md past 24 KB) hooks in .agents/hooks.json and turns on
                        --antigravity unless --no-antigravity is given. The lock remembers
                        the choice; loop mode suspends managed hooks.
  --no-agy-lifecycle    Disable the Antigravity lifecycle hooks. Keeps AGENTS.md and
                        .agents/skills.json if --antigravity is on.
  --codex-lifecycle     Preview the attended Codex lifecycle in full mode. Register
                        next-task, claim-task, document-work and review-close. This also
                        turns on the review links unless --no-codex-links is given.
                        The lock remembers the choice; loop mode suspends the links.
  --no-codex-lifecycle  Disable the preview links. Keep the two review links if they are on.
  --update              Upgrade a tracked install. Reads .claude/sysop.lock, snapshots
                        any dirty managed paths into a commit (so the user can git-diff
                        against it later), overwrites managed files with this checkout's
                        version, refreshes the lock. Does NOT auto-commit the update.
  --adopt               One-time backfill: write + commit .claude/sysop.lock for an
                        existing install that pre-dates the update mechanism. Use --packs
                        to declare which packs were originally installed.
  --check               Report N-commits-behind on managed paths. Requires --source.
                        Writes nothing.
  --source PATH         Path to a Sysop clone (for --check). Required by --check.
  --anchor REV          For --adopt: record this commit as the install anchor in
                        sysop.lock instead of the source clone's HEAD. Useful
                        when adopting a pre-Phase-7 install that doesn't match
                        current HEAD (e.g., installer source has been updated
                        since the original install). Accepts any rev parseable
                        by the source clone (sha, short sha, tag, branch).
  --ref REV             (Fresh install or --update) Pin the install to a git
                        tag/rev — a reviewed *release* — instead of the source
                        clone's WORKING TREE. Copies from the rev and records
                        its commit in the lock; a later --check then reports how
                        far behind HEAD you are. The rev must exist in your source
                        clone (release tags: git -C <clone> fetch --tags). Omit and
                        the install copies the clone's working tree while the lock
                        records its HEAD — the two differ whenever that clone is
                        dirty, which the run warns about (Phase 306, `Q-539`).
                        Not valid with --adopt/--check.
  --accept-upstream PATH
                        (Phase 24b, --update only) Take upstream content for the
                        target-relative PATH even if it has been modified by the
                        consumer since the lock's sysop_commit. Repeatable.
                        Also takes Sysop's copy over a sysop/scripts/* file
                        your last install did not list, which --update
                        otherwise keeps as yours when it differs.
                        Out-of-scope paths (not under sysop/scripts/*)
                        ignore the flag — they always overwrite anyway.
                        Refused for a hook template (sysop/scripts/hooks/*):
                        an edited hook is yours, and --update prints the
                        git-hooks/ diff to merge into it by hand.
  --accept-upstream-list FILE
                        (Phase 24b) Same as --accept-upstream, but reads one
                        target-relative path per line from FILE. Blank lines and
                        # comments ignored.
  -y, --yes             Skip the final confirmation prompt.
  -h, --help            Show this help.

Available packs:
  python, postgres, nextjs-react, llm, beancount      (populated)
  flutter, kotlin, mcp-server, pandas,                (placeholder — manifest only, no companion content yet)
  streamlit, swift-ios

Examples:
  bash install.sh ~/Projects/myapp --packs python,postgres
  bash install.sh ~/Projects/myapp --packs auto          # detect the stack, pre-select packs
  bash install.sh ~/Projects/myapp                       # interactive picker (offers detected stack)
  bash install.sh                                        # interactive everything
  bash install.sh ~/Projects/myapp --packs python --dry-run
  # Smallest install — just the convention loop (audit/review + checks + ledger):
  bash install.sh ~/Projects/myapp --packs python --mode loop

  # Update an existing install to this checkout's version:
  bash install.sh ~/Projects/myapp --update
  # Upgrade a loop install to the full workflow (additive):
  bash install.sh ~/Projects/myapp --update --mode full
  # Pin a fresh install (or update) to a reviewed tag or commit instead of HEAD
  # (tags: gh release list --repo getsysop/sysop; any rev works, incl. a commit SHA):
  bash install.sh ~/Projects/myapp --packs python --ref <tag-or-commit>
  bash install.sh ~/Projects/myapp --update --ref <tag-or-commit>
  # Adopt update tracking for a pre-Phase-7 install:
  bash install.sh ~/Projects/myapp --adopt --packs python,postgres
  # Preview pending upstream changes (read-only):
  bash install.sh ~/Projects/myapp --check --source ~/Projects/sysop

After install:
  cd <target>
  bash sysop/scripts/install_hooks.sh        # arm git hooks (skipped if --no-arm-hooks)
  bash sysop/scripts/run_checks.sh           # smoke-test the check registry
EOF
}

# ─── arg parsing ──────────────────────────────────────────────
while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)     usage; exit 0 ;;
    --dry-run)     DRY_RUN=1; shift ;;
    --force)       FORCE=1; shift ;;
    --no-arm-hooks) ARM_HOOKS=0; shift ;;
    --update)      UPDATE_MODE=1; shift ;;
    --adopt)       ADOPT_MODE=1; shift ;;
    --check)       CHECK_MODE=1; shift ;;
    --source)      CHECK_SOURCE="${2:-}"; shift 2 ;;
    --source=*)    CHECK_SOURCE="${1#--source=}"; shift ;;
    --anchor)      ANCHOR_OVERRIDE="${2:-}"; shift 2 ;;
    --anchor=*)    ANCHOR_OVERRIDE="${1#--anchor=}"; shift ;;
    --ref)
                   # Guard a missing value AND a flag-shaped next token (the
                   # "forgot the tag, the next flag got consumed" mistake). Git
                   # refs never start with '-', so rejecting -* is safe.
                   if [[ -z "${2:-}" || "${2:-}" == -* ]]; then
                     echo "❌ --ref requires a tag/rev value (e.g. --ref <tag-or-commit>)" >&2; exit 2
                   fi
                   REF_OVERRIDE="$2"; shift 2 ;;
    --ref=*)       REF_OVERRIDE="${1#--ref=}"
                   if [[ -z "$REF_OVERRIDE" ]]; then
                     echo "❌ --ref requires a tag/rev (e.g. --ref=<tag-or-commit>)" >&2; exit 2
                   fi
                   shift ;;
    --accept-upstream)
                   if [[ -z "${2:-}" ]]; then
                     echo "❌ --accept-upstream requires a target-relative path" >&2; exit 2
                   fi
                   ACCEPT_UPSTREAM[$2]=1; shift 2 ;;
    --accept-upstream=*)
                   ACCEPT_UPSTREAM["${1#--accept-upstream=}"]=1; shift ;;
    --accept-upstream-list)
                   if [[ ! -f "${2:-}" ]]; then
                     echo "❌ --accept-upstream-list requires a readable file (got: ${2:-<empty>})" >&2; exit 2
                   fi
                   while IFS= read -r _line || [[ -n "$_line" ]]; do
                     # Skip blank lines and # comments.
                     [[ -z "${_line//[[:space:]]/}" ]] && continue
                     [[ "${_line#"${_line%%[![:space:]]*}"}" == \#* ]] && continue
                     # Trim leading/trailing whitespace.
                     _line="${_line#"${_line%%[![:space:]]*}"}"
                     _line="${_line%"${_line##*[![:space:]]}"}"
                     ACCEPT_UPSTREAM[$_line]=1
                   done < "$2"
                   unset _line
                   shift 2 ;;
    --no-codex-links) CODEX_LINKS=0; CODEX_LINKS_PROVIDED=1; shift ;;
    --codex-links)    CODEX_LINKS=1; CODEX_LINKS_PROVIDED=1; shift ;;
    --codex-lifecycle) CODEX_LIFECYCLE=1; CODEX_LIFECYCLE_PROVIDED=1; shift ;;
    --no-codex-lifecycle) CODEX_LIFECYCLE=0; CODEX_LIFECYCLE_PROVIDED=1; shift ;;
    --no-antigravity) ANTIGRAVITY=0; ANTIGRAVITY_PROVIDED=1; shift ;;
    --antigravity)    ANTIGRAVITY=1; ANTIGRAVITY_PROVIDED=1; shift ;;
    --agy-lifecycle)  AGY_LIFECYCLE=1; AGY_LIFECYCLE_PROVIDED=1; shift ;;
    --no-agy-lifecycle) AGY_LIFECYCLE=0; AGY_LIFECYCLE_PROVIDED=1; shift ;;
    -y|--yes)      ASSUME_YES=1; shift ;;
    --packs)       PACKS_ARG="${2:-}"; PACKS_PROVIDED=1; shift 2 ;;
    --packs=*)     PACKS_ARG="${1#--packs=}"; PACKS_PROVIDED=1; shift ;;
    --mode)        # Guard a missing value / flag-shaped next token.
                   if [[ -z "${2:-}" || "${2:-}" == -* ]]; then
                     echo "❌ --mode requires a value: loop or full" >&2; exit 2
                   fi
                   INSTALL_MODE="$2"; MODE_PROVIDED=1; shift 2 ;;
    --mode=*)      INSTALL_MODE="${1#--mode=}"; MODE_PROVIDED=1; shift ;;
    --)            shift; break ;;
    -*)            echo "❌ Unknown option: $1" >&2; usage >&2; exit 2 ;;
    *)
      if [[ -z "$TARGET" ]]; then
        TARGET="$1"
      else
        echo "❌ Unexpected extra positional argument: $1" >&2
        exit 2
      fi
      shift
      ;;
  esac
done

# At most one of --update / --adopt / --check.
if (( UPDATE_MODE + ADOPT_MODE + CHECK_MODE > 1 )); then
  echo "❌ --update, --adopt, and --check are mutually exclusive." >&2
  exit 2
fi

# --anchor is adopt-only — for fresh install / --update the recorded commit
# should reflect the source HEAD that was just installed.
if [[ -n "$ANCHOR_OVERRIDE" ]] && (( ADOPT_MODE == 0 )); then
  echo "❌ --anchor is only valid with --adopt." >&2
  exit 2
fi

# --ref pins the source to a git tag/rev; it applies only where files are
# actually copied FROM the source — a fresh install or --update. The read-only
# --check reads HEAD via --source; --adopt only writes a lock (record a rev
# there with --anchor). Reject early so the intent isn't silently ignored.
if [[ -n "$REF_OVERRIDE" ]] && (( ADOPT_MODE == 1 || CHECK_MODE == 1 )); then
  echo "❌ --ref is only valid for a fresh install or --update (not --adopt/--check)." >&2
  echo "   For --adopt, record a specific rev in the lock with --anchor." >&2
  exit 2
fi

# Phase 123: --mode value + applicability. loop|full only; a fresh-install /
# --update choice. --check is read-only; --adopt backfills a lock for a pre-loop
# install (always full), so --mode is rejected there.
if [[ "$INSTALL_MODE" != "loop" && "$INSTALL_MODE" != "full" ]]; then
  echo "❌ --mode must be 'loop' or 'full' (got: '$INSTALL_MODE')." >&2
  exit 2
fi
if [[ "$MODE_PROVIDED" -eq 1 ]] && (( ADOPT_MODE == 1 || CHECK_MODE == 1 )); then
  echo "❌ --mode is only valid for a fresh install or --update (not --adopt/--check)." >&2
  exit 2
fi

# ─── helpers ──────────────────────────────────────────────────
say()  { printf '%s\n' "$*"; }
note() { printf '  • %s\n' "$*"; }
err()  { printf '❌ %s\n' "$*" >&2; }
hdr()  { printf '\n── %s ──\n' "$*"; }

# Phase 123: word-in-space-separated-list membership (loop-mode filters).
_loop_excludes() {  # $1=word  $2=space-separated list → exit 0 if word ∈ list
  local w="$1" x
  for x in $2; do [[ "$w" == "$x" ]] && return 0; done
  return 1
}

# Run a command unless --dry-run is set. Echoes the action regardless.
do_or_say() {
  local action="$1"; shift
  note "$action"
  if [[ "$DRY_RUN" -eq 0 ]]; then
    "$@"
  fi
}

# The target's working-tree state as one string: the porcelain status plus a digest
# of the tracked diff (a file already ` M` that is rewritten keeps its status line).
# Empty when either read fails, which callers treat as "unknown".
_target_tree_state() {
  local st dg
  st="$(git -C "$TARGET" status --porcelain 2>/dev/null)" || return 0
  dg="$(git -C "$TARGET" diff HEAD --binary 2>/dev/null | git hash-object --stdin 2>/dev/null)" || return 0
  [[ -n "$dg" ]] || return 0
  printf '%s\n%s' "$dg" "$st"
}

# Unified EXIT-trap cleanup for the temp resources the installer may create: the
# Phase 8/24b divergence shadow and its worktree of the Sysop source (and that
# check's stderr capture), the two settings temps, the Codex probe dir, and the
# Phase 111 --ref pin worktree. Each is guarded so it fires only if set. Set once
# as the EXIT trap in main(); a single trap avoids sites clobbering each other's.
_cleanup_install_temp() {
  [[ -n "$DIVERGENCE_SHADOW" ]] && rm -rf "$DIVERGENCE_SHADOW"
  [[ -n "$DIVERGENCE_LAYER_TMP" ]] && rm -rf "$DIVERGENCE_LAYER_TMP"
  [[ -n "$DIVERGENCE_STDERR_TMP" ]] && rm -f "$DIVERGENCE_STDERR_TMP"
  [[ -n "$LOOP_SETTINGS_TMP" ]] && rm -f "$LOOP_SETTINGS_TMP"
  [[ -n "$BRANCH_SETTINGS_TMP" ]] && rm -f "$BRANCH_SETTINGS_TMP"
  # Phase 142: the Codex symlink probe writes a dir INSIDE the target (it must
  # test the consumer's filesystem, not /tmp's). A mid-probe crash would
  # otherwise strand it and trip the next install's dirty-tree check.
  [[ -n "$CODEX_PROBE_TMP" ]] && rm -rf "$CODEX_PROBE_TMP"
  # The divergence worktree is registered against the clone, so order does not matter;
  # it goes first anyway, while the --ref worktree it was added from still exists.
  if [[ -n "$DIVERGENCE_WORKTREE" ]] && [[ -n "$DIVERGENCE_WORKTREE_REPO" ]]; then
    git -C "$DIVERGENCE_WORKTREE_REPO" worktree remove --force "$DIVERGENCE_WORKTREE" >/dev/null 2>&1 || true
  fi
  if [[ -n "$REF_WORKTREE" ]] && [[ -n "$SYSOP_SRC_CLONE" ]]; then
    git -C "$SYSOP_SRC_CLONE" worktree remove --force "$REF_WORKTREE" >/dev/null 2>&1 || true
  fi
  return 0
}

# Pack dir name → plugin name (sysop- prefix).
pack_plugin_name() { printf 'sysop-%s' "$1"; }
# Plugin name → pack dir name (strip sysop- prefix). Returns empty for core.
plugin_to_pack() {
  local p="$1"
  case "$p" in
    sysop)       printf '' ;;
    sysop-*)     printf '%s' "${p#sysop-}" ;;
    *)               printf '%s' "$p" ;;
  esac
}

# True if argv[1] is in ALL_PACKS.
is_known_pack() {
  local name="$1" p
  for p in "${ALL_PACKS[@]}"; do
    [[ "$p" == "$name" ]] && return 0
  done
  return 1
}

# True if a pack has any companion content.
pack_has_companion() {
  local pack="$1"
  [[ -d "$REPO_ROOT/packs/$pack/companion" ]] \
    && [[ -n "$(ls -A "$REPO_ROOT/packs/$pack/companion" 2>/dev/null || true)" ]]
}

# Read a pack's dependencies from its plugin.json (one plugin name per line).
# Falls back to no-deps if jq absent and python3 absent.
pack_dependencies() {
  local pack="$1"
  local manifest="$REPO_ROOT/packs/$pack/.claude-plugin/plugin.json"
  [[ -f "$manifest" ]] || return 0
  if command -v python3 >/dev/null 2>&1; then
    python3 - "$manifest" <<'PY'
import json, sys
try:
    with open(sys.argv[1]) as f:
        data = json.load(f)
except (OSError, UnicodeDecodeError) as e:
    sys.exit(f"{sys.argv[1]}: could not be read ({type(e).__name__}: {e})")
for d in data.get("dependencies", []) or []:
    print(d)
PY
  fi
}

# Resolve pack deps transitively from CSV input → space-separated unique pack list,
# topologically ordered (deps before dependents).
resolve_packs() {
  local csv="$1"
  local -a queue=()
  local -a ordered=()
  local p tok

  IFS=',' read -r -a queue <<< "$csv"

  declare -A seen=()
  declare -A in_order=()

  local i=0
  while (( i < ${#queue[@]} )); do
    tok="${queue[$i]}"
    i=$((i + 1))
    tok="${tok// /}"
    [[ -z "$tok" ]] && continue
    if ! [[ "$tok" =~ $PACK_NAME_RE ]]; then
      err "Invalid pack name: '$tok' (must match $PACK_NAME_RE)"
      return 1
    fi
    if ! is_known_pack "$tok"; then
      err "Unknown pack: '$tok'. Run with --help to see available packs."
      return 1
    fi
    [[ -n "${seen[$tok]:-}" ]] && continue
    seen[$tok]=1

    # Pull deps first.
    local dep_plugin dep
    while IFS= read -r dep_plugin; do
      [[ -z "$dep_plugin" ]] && continue
      dep="$(plugin_to_pack "$dep_plugin")"
      [[ -z "$dep" ]] && continue   # Sysop core is always installed
      if [[ -z "${seen[$dep]:-}" ]]; then
        queue+=("$dep")
      fi
    done < <(pack_dependencies "$tok")
  done

  # Second pass: emit deps before dependents (recursive walk).
  emit_pack() {
    local pk="$1"
    [[ -n "${in_order[$pk]:-}" ]] && return 0
    local dep_plugin dep
    while IFS= read -r dep_plugin; do
      [[ -z "$dep_plugin" ]] && continue
      dep="$(plugin_to_pack "$dep_plugin")"
      [[ -z "$dep" ]] && continue
      emit_pack "$dep"
    done < <(pack_dependencies "$pk")
    in_order[$pk]=1
    ordered+=("$pk")
  }

  for tok in "${!seen[@]}"; do
    emit_pack "$tok"
  done

  printf '%s\n' "${ordered[@]}"
}

# ─── stack auto-detection (Phase 75) ─────────────────────────
# Scan a project tree for high-precision stack signals and echo a CSV of
# detected *populated* packs (dependency resolution is left to resolve_packs).
# Design: precision over recall — a wrong pre-selection is worse than none, so
# probes are marker-file-first and file-content globs are depth-bounded +
# vendor-pruned. Every probe is guarded and best-effort: detection failure
# yields "" (→ core only), never an install abort. Only populated packs carry
# signals; when a placeholder pack grows companion content, add its block to
# detect_packs(). Callers own all human-facing messaging — these functions put
# ONLY the result on stdout so `$(...)` capture stays clean.

# Depth-bounded, vendor-pruned file probe. Prints "<path>" on the first match
# (empty on none). Args: <dir> <maxdepth> <glob> [<glob> ...].
_detect_has_file() {
  local dir="$1" depth="$2"; shift 2
  local -a nameexpr=()
  local g
  for g in "$@"; do
    if (( ${#nameexpr[@]} )); then nameexpr+=(-o -name "$g"); else nameexpr+=(-name "$g"); fi
  done
  find "$dir" -maxdepth "$depth" \
    \( -path '*/.git/*' -o -path '*/node_modules/*' -o -path '*/.venv/*' -o -path '*/venv/*' \) -prune \
    -o -type f \( "${nameexpr[@]}" \) -print 2>/dev/null | head -n1
}

# True (prints "1") if any common dependency manifest (depth 2) matches the
# regex. Args: <dir> <extended-regex>.
_detect_manifest_mentions() {
  local dir="$1" re="$2" f
  while IFS= read -r f; do
    [[ -n "$f" ]] || continue
    if grep -qiE "$re" "$f" 2>/dev/null; then printf '1'; return 0; fi
  done < <(find "$dir" -maxdepth 2 \
    \( -path '*/.git/*' -o -path '*/node_modules/*' \
       -o -path '*/.venv/*' -o -path '*/venv/*' \) -prune \
    -o -type f \( -name 'requirements*.txt' -o -name 'pyproject.toml' \
                  -o -name 'package.json' -o -name 'Pipfile' \) -print 2>/dev/null)
  return 1
}

detect_packs() {
  local dir="$TARGET"
  [[ -d "$dir" ]] || return 0
  local -a hits=()

  # python — marker files first, then a depth-bounded *.py fallback.
  if [[ -f "$dir/pyproject.toml" || -f "$dir/setup.py" || -f "$dir/setup.cfg" || -f "$dir/Pipfile" ]] \
     || ls "$dir"/requirements*.txt >/dev/null 2>&1 \
     || [[ -n "$(_detect_has_file "$dir" 2 '*.py')" ]]; then
    hits+=("python")
  fi

  # postgres — explicit Postgres markers only (NOT "any .sql"): alembic, a
  # compose file (docker-compose.* or the Compose v2 compose.*) naming
  # postgres, or a *.sql under a migrations/ dir. `find -exec grep` (not a
  # two-glob `ls`, which exits non-zero when only one glob resolves) so both
  # compose filenames and paths with spaces are handled; vendor dirs pruned.
  if [[ -f "$dir/alembic.ini" ]] \
     || [[ -n "$(find "$dir" -maxdepth 2 -type f \( -name 'docker-compose*.y*ml' -o -name 'compose*.y*ml' \) \
                   -not -path '*/node_modules/*' -not -path '*/.git/*' -not -path '*/.venv/*' -not -path '*/venv/*' \
                   -exec grep -liE 'postgres' {} + 2>/dev/null | head -n1)" ]] \
     || [[ -n "$(find "$dir" -maxdepth 4 -type f -name '*.sql' -path '*/migrations/*' \
                   -not -path '*/node_modules/*' -not -path '*/.git/*' -not -path '*/.venv/*' -not -path '*/venv/*' \
                   -print 2>/dev/null | head -n1)" ]]; then
    hits+=("postgres")
  fi

  # nextjs-react — next.config.*, a package.json naming next/react, or *.tsx/*.jsx.
  if ls "$dir"/next.config.* >/dev/null 2>&1 \
     || { [[ -f "$dir/package.json" ]] && grep -qiE '"(next|react)"[[:space:]]*:' "$dir/package.json" 2>/dev/null; } \
     || [[ -n "$(_detect_has_file "$dir" 2 '*.tsx' '*.jsx')" ]]; then
    hits+=("nextjs-react")
  fi

  # llm — a dependency manifest naming a major LLM SDK/framework. Tokens are
  # boundary-anchored ((^|[^a-z0-9])…([^a-z0-9]|$)) so a substring like
  # "coherence"/"@coherentglobal" doesn't false-trip on "cohere".
  if [[ -n "$(_detect_manifest_mentions "$dir" '(^|[^a-z0-9])(anthropic|openai|langchain|llama[-_]index|cohere|mistralai)([^a-z0-9]|$)')" ]]; then
    hits+=("llm")
  fi

  # beancount — a ledger file, or a python manifest naming beancount.
  if [[ -n "$(_detect_has_file "$dir" 2 '*.beancount' '*.bean')" ]] \
     || [[ -n "$(_detect_manifest_mentions "$dir" 'beancount')" ]]; then
    hits+=("beancount")
  fi

  # Guard the empty case explicitly (no detections → print nothing): expanding
  # an empty array under `set -u` errors on bash < 4.4.
  if (( ${#hits[@]} )); then
    local IFS=,
    printf '%s\n' "${hits[*]}"
  fi
}

# ─── interactive prompts ──────────────────────────────────────
# Phase 34 / BeanRider ISSUE-0012: each prompt pre-checks /dev/tty
# readability so a non-interactive caller (agent tool subprocess, CI)
# gets an actionable error naming the flag that bypasses the prompt,
# instead of bash's cryptic "Device not configured" + a silent abort.
_tty_openable() {
  # `[[ -r /dev/tty ]]` is unreliable — on macOS the device file passes the
  # readability test even when no controlling terminal can actually open it.
  # Attempt an open in a subshell with stderr suppressed; non-zero exit means
  # the prompt's `read -r ... < /dev/tty` would fail with "Device not
  # configured" + a silent abort.
  ( : < /dev/tty ) 2>/dev/null
}

_require_tty_or_flag() {
  # Args: <flag-suggestion-text>
  if ! _tty_openable; then
    err "Non-interactive environment (no controlling terminal)."
    err "  $1"
    exit 1
  fi
}

prompt_target() {
  _require_tty_or_flag "Re-run with a positional <target> argument, e.g.: bash install.sh /path/to/project"
  local input
  printf 'Target project path: ' >&2
  read -r input < /dev/tty
  printf '%s' "$input"
}

prompt_packs() {
  _require_tty_or_flag "Re-run with --packs <list>, e.g.: --packs python,postgres (or --packs '' for core only, or --packs auto to auto-detect)"
  # Phase 75: pre-scan the target so the picker can offer the detected stack as
  # the blank-default. Detection is advisory — the human always confirms/edits.
  # Skipped under --adopt: that flow asks which packs were *originally*
  # installed (a different question from the current stack), so it keeps the
  # historical blank = core-only default and shows no detection line.
  local detected=""
  [[ "$ADOPT_MODE" -eq 0 ]] && detected="$(detect_packs)"
  {
    say ""
    say "Available packs:"
    say "  populated:   python, postgres, nextjs-react, llm, beancount"
    say "  placeholder: flutter, kotlin, mcp-server, pandas, streamlit, swift-ios"
    say ""
    say "  Dependencies are resolved automatically (e.g., postgres pulls in python)."
    say "  Placeholder packs have no companion content yet and will be skipped."
    say ""
    if [[ -n "$detected" ]]; then
      say "  Detected in your project: ${detected//,/, }"
      printf 'Packs (comma-separated; blank = accept detected; "none" = core only): '
    else
      printf 'Packs (comma-separated, blank = core only): '
    fi
  } >&2
  local input
  read -r input < /dev/tty
  # Resolve the reply against detection: blank accepts the detected set (or ""
  # when nothing was detected — the historical core-only default); an explicit
  # "none"/"core"/"-" forces core-only even when a stack was detected; anything
  # else is taken verbatim as the override list.
  case "$(printf '%s' "$input" | tr -d '[:space:]' | tr '[:upper:]' '[:lower:]')" in
    "")          printf '%s' "$detected" ;;
    none|core|-) printf '%s' "" ;;
    *)           printf '%s' "$input" ;;
  esac
}

# Prints " --yes" when the apply this run advises would need it: --yes was
# given (keep it), or no terminal can answer confirm's prompt. A dry run never
# reaches confirm, so its advice must carry the flag the apply will need.
_yes_flag_for_apply() {
  if [[ "$ASSUME_YES" -eq 1 ]] || ! _tty_openable; then
    printf ' --yes'
  fi
}

# The closing line of a dry run (fresh install, --update, --adopt).
_say_dry_run_complete() {
  if [[ -n "$(_yes_flag_for_apply)" ]]; then
    say "Dry-run complete. Re-run without --dry-run and with --yes to apply."
  else
    say "Dry-run complete. Re-run without --dry-run to apply."
  fi
}

confirm() {
  local prompt="$1" reply
  [[ "$ASSUME_YES" -eq 1 ]] && return 0
  _require_tty_or_flag "Re-run with --yes to confirm '$prompt' without an interactive prompt."
  printf '%s [y/N] ' "$prompt" >&2
  read -r reply < /dev/tty || reply=""
  [[ "$reply" =~ ^[Yy]$ ]]
}

# ─── target validation ───────────────────────────────────────
validate_target() {
  local t="$1"
  [[ -d "$t" ]] || { err "Target directory does not exist: $t"; return 1; }
  git -C "$t" rev-parse --show-toplevel >/dev/null 2>&1 \
    || { err "Target is not a git repository: $t"; return 1; }
  # --update and --adopt have their own pre-execute treatment for dirty paths
  # (snapshot or refuse-with-pointer); skip the blanket refusal here.
  if (( UPDATE_MODE == 0 && ADOPT_MODE == 0 && CHECK_MODE == 0 )); then
    if [[ "$FORCE" -eq 0 ]]; then
      if [[ -n "$(git -C "$t" status --porcelain 2>/dev/null)" ]]; then
        err "Target git tree has uncommitted changes."
        err "Commit or stash first, or re-run with --force."
        return 1
      fi
    fi
  fi
}

# Resolve target to an absolute path; also reject targets that *are* this repo.
canonicalize_target() {
  local t="$1"
  # Use python3 for portable realpath (macOS realpath quirks).
  python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$t"
}

# ─── copy / merge operations ─────────────────────────────────
# Track dirs we've already announced/created to avoid noise.
declare -A KNOWN_DIRS=()

ensure_dir() {
  local d="$1"
  if [[ -n "${KNOWN_DIRS[$d]:-}" ]]; then
    return 0
  fi
  KNOWN_DIRS[$d]=1
  if [[ "$DRY_RUN" -eq 1 ]]; then
    if [[ ! -d "$d" ]]; then
      note "mkdir -p $(rel "$d")"
    fi
  else
    mkdir -p "$d"
  fi
}

# Phase 24b: scope filter for the copy_file preservation block. Returns 0 iff
# the absolute target path falls under sysop/scripts/<file> (depth-1) or
# sysop/scripts/hooks/<file> (depth-2). Skills, workflow docs, semgrep rules, and
# tasks-scaffold templates are explicitly OUT of scope so that hand-edits to
# those paths still get overwritten by the standard pipeline (a silent prompt-
# fork channel for skills would accumulate divergence from upstream
# improvements indefinitely — see WORKFLOW.md § 8.2c). Concat targets are also
# out of scope because Phase 24a's suffix-file mechanism is the right shape
# for them; preserving them would freeze the file at its last consumer state
# and silently drop upstream improvements.
#
# Cases (one per line, in-scope vs out-of-scope):
#   sysop/scripts/foo.py            → in     (depth-1 file under sysop/scripts/)
#   sysop/scripts/hooks/pre-commit  → in     (depth-2 file under sysop/scripts/hooks/)
#   sysop/scripts/foo/bar.py        → out    (depth-2 not under hooks/)
#   sysop/scripts/hooks/sub/bar     → out    (depth-3 under hooks/)
#   .claude/skills/X/SKILL.md → out
#   sysop/docs/WORKFLOW.md    → out    (Phase 128 moved it under sysop/;
#                                       the bare path never existed post-128)
#   .claude/semgrep/README.md → out    (shipped by name — so are fixtures/*)
_phase_24b_in_scope() {
  local relp="${1#"$TARGET"/}"
  # sysop/scripts/<file> at depth 1 — must contain no further `/`.
  if [[ "$relp" == sysop/scripts/* ]] && [[ "$relp" != sysop/scripts/*/* ]]; then return 0; fi
  # sysop/scripts/hooks/<file> at depth 2 — must contain exactly one `/` after `sysop/scripts/hooks/`.
  if [[ "$relp" == sysop/scripts/hooks/* ]] && [[ "$relp" != sysop/scripts/hooks/*/* ]]; then return 0; fi
  return 1
}

# Is the on-disk copy of a path this update does not install the consumer's edit? The
# same scope and comparison as copy_file's keep: the file differs from the old install's
# copy in DIVERGENCE_SHADOW, read at either spelling. $1 is the on-disk spelling, $2 the
# sysop/ one. With no copy to compare (--force, or an old install that could not be
# rebuilt) it answers no, and the sweep removes the file as before.
_dropped_copy_is_edited() {
  local ondisk="$1" norm="$2" anc=""
  [[ -n "$DIVERGENCE_SHADOW" ]] || return 1
  _phase_24b_in_scope "$norm" || return 1
  [[ -f "$TARGET/$ondisk" ]] || return 1
  local c
  for c in "$ondisk" "$norm" "$(_ns_new_to_old "$norm")"; do
    [[ -f "$DIVERGENCE_SHADOW/$c" ]] && { anc="$DIVERGENCE_SHADOW/$c"; break; }
  done
  [[ -n "$anc" ]] || return 1
  ! cmp -s "$anc" "$TARGET/$ondisk" 2>/dev/null
}

# ─── Phase 128: sysop/ vendor-namespace migration ───
# Design doc: tools/SYSOP_NAMESPACE_SPEC.md — maintainer-side, never in the public
# tree, and deleted as spent by Phase 194 once every leg it specified had shipped
# (§ 10's "separable leg" was built by Phase 133). Recover from git history.
# One consumer-install layout change: the vendor footprint moves out of the
# consumer's shared namespaces (flat scripts/ + root docs) into a labelled
# sysop/ dir. These helpers map a relpath between the OLD (flat) and NEW
# (sysop/) spellings. The move is a pure prefix remap over three managed
# prefixes; everything else (.claude/, tasks/, CLAUDE.md, review_tasks*.md,
# runtime dirs) is unmoved. Both maps are total and idempotent — a path already
# in the target spelling passes through unchanged (so resume is a no-op re-run).
_ns_old_to_new() {
  case "$1" in
    scripts/*)         printf 'sysop/%s' "$1" ;;
    WORKFLOW.md)       printf 'sysop/docs/WORKFLOW.md' ;;
    WORKFLOW_GUIDE.md) printf 'sysop/docs/WORKFLOW_GUIDE.md' ;;
    SYSOP_ISSUES.md)   printf 'sysop/SYSOP_ISSUES.md' ;;
    *)                 printf '%s' "$1" ;;
  esac
}
_ns_new_to_old() {
  case "$1" in
    sysop/scripts/*)              printf '%s' "${1#sysop/}" ;;
    sysop/docs/WORKFLOW.md)       printf 'WORKFLOW.md' ;;
    sysop/docs/WORKFLOW_GUIDE.md) printf 'WORKFLOW_GUIDE.md' ;;
    sysop/SYSOP_ISSUES.md)        printf 'SYSOP_ISSUES.md' ;;
    *)                            printf '%s' "$1" ;;
  esac
}

# Basenames of the vendor scripts Sysop installs at scripts/ (OLD layout) /
# sysop/scripts/ (NEW). Core companion scripts always; installed-pack scripts too
# (they land in the same flat scripts/ dir — packs/<p>/companion/scripts/*). One
# per line, __pycache__ skipped. Single source for the migration tree-probe and the
# lockless-fresh old-layout guard, so both see the same managed surface (a pack
# script left at flat scripts/ must re-trigger too). **It used to say "all three",
# naming the T4 stale-ref scan as the third.** Phase 309 re-pointed that scan at
# `NS_MOVE_OLD` — a map of full old PATHS rather than basenames, which is what let it
# stop matching a consumer's own `scripts/hooks/pre-push` — and left this sentence
# asserting the retired arrangement. Corrected by that phase's own round.
# SELECTED_PACKS is empty when called before resolve_selected_packs (the fresh
# guard) → core-only, which is enough there since a real install always ships core.
_ns_vendor_basenames() {
  local f b pd pack
  for f in "$REPO_ROOT/core/companion/scripts"/*; do
    [[ -e "$f" ]] || continue
    b="$(basename "$f")"
    [[ "$b" == "__pycache__" ]] && continue
    printf '%s\n' "$b"
  done
  for pack in "${SELECTED_PACKS[@]}"; do
    pd="$REPO_ROOT/packs/$pack/companion/scripts"
    [[ -d "$pd" ]] || continue
    for f in "$pd"/*; do
      [[ -f "$f" ]] || continue
      b="$(basename "$f")"
      [[ "$b" == "__pycache__" ]] && continue
      printf '%s\n' "$b"
    done
  done
}

# Cheap tree-probe (T3): does an OLD-layout vendor script still sit at the flat
# scripts/ path? Enumerated from the SOURCE (core + installed packs, via
# _ns_vendor_basenames) so a partially-migrated (crashed) tree with ANY unmoved
# vendor file — a leftover pack script included — re-triggers on the next --update.
# A fully-migrated tree has no old vendor scripts → returns 1. Pairs with
# _ns_lock_is_old_spelled: this probe catches trees that still hold flat files;
# that one catches the inverse crash window (tree already moved, lock still old).
# Docs/issues are NOT probed here (they aren't Phase-24b preserve-scoped, so a
# docs-only resume gap causes no preservation loss, and a consumer's own
# WORKFLOW.md must not false-trigger); they ride the move list.
_ns_migration_pending() {
  local b
  while IFS= read -r b; do
    [[ -z "$b" ]] && continue
    [[ -e "$TARGET/scripts/$b" ]] && return 0
  done < <(_ns_vendor_basenames)
  return 1
}

# Does the lock's recorded managed set still use OLD (flat) spellings? True even
# after the working tree has moved to sysop/ — the crash-resume window where a
# migration relocated the files but died before rewriting the lock (tree NEW, lock
# OLD). Together with the tree-probe this closes that hole: the tree-probe alone
# misses it (no flat files remain) so MIGRATION_MODE would stay 0, the shadow move
# would not run, and copy_file's Phase-24b preservation would silently overwrite
# consumer edits. NOT true for the adopt-bridge case (lock already sysop/-spelled)
# — that path is caught by the tree-probe (its tree is still OLD-layout).
# Args: the lock's managed_paths.
_ns_lock_is_old_spelled() {
  local m
  for m in "$@"; do
    [[ "$(_ns_old_to_new "$m")" != "$m" ]] && return 0
  done
  return 1
}

# Corroborated old-layout evidence for the lockless-fresh guard: is $TARGET really a
# lost-lock Sysop install (refuse a plain install), or just a new consumer who owns
# ONE file at a shipped basename (proceed)? _ns_migration_pending fires on a single
# match, which a genuine new repo can trip with its own scripts/run_checks.sh. A real
# lost-lock old-layout install ships MANY vendor scripts plus other Sysop artifacts,
# so refuse only when the evidence corroborates: 2+ vendor basenames at flat scripts/
# (the strong signal), OR exactly one basename AND a second Sysop marker — old-layout
# root docs (WORKFLOW*.md) or .claude/convention_map.md, which a fresh consumer would
# not have. A tree stripped to a single vendor script with no other marker slips
# through to the plain install (a vanishing edge, accepted).
_ns_old_layout_corroborated() {
  local b n=0
  while IFS= read -r b; do
    [[ -z "$b" ]] && continue
    [[ -e "$TARGET/scripts/$b" ]] && n=$((n + 1))
    (( n >= 2 )) && return 0
  done < <(_ns_vendor_basenames)
  (( n == 0 )) && return 1
  # Exactly one vendor basename — require a corroborating Sysop artifact.
  [[ -f "$TARGET/WORKFLOW.md" ]] && return 0
  [[ -f "$TARGET/WORKFLOW_GUIDE.md" ]] && return 0
  [[ -f "$TARGET/.claude/convention_map.md" ]] && return 0
  return 1
}

# T7: is there a pre-existing $TARGET/sysop entry that this migration/install did
# not create? Case-insensitive (macOS) probe. On a fresh install any sysop/ is a
# collision; during migration a sysop/scripts/ from a prior partial run is OURS
# (resume), so callers pass whether a partial-migration state is expected.
_ns_foreign_sysop_dir() {
  local d
  for d in "$TARGET"/sysop "$TARGET"/Sysop "$TARGET"/SYSOP; do
    [[ -e "$d" ]] && { printf '%s' "$d"; return 0; }
  done
  return 1
}

copy_file() {
  local src="$1" dst="$2"
  ensure_dir "$(dirname "$dst")"

  # A sysop/scripts file the old lock did not list is not Sysop's: the consumer's own, or
  # an edited copy an earlier update kept when it did not install it (the sweep below).
  # When it differs from this update's copy it stays, out of managed_paths, unless
  # --accept-upstream names it. An empty old list reads nothing (a lock with no
  # managed_paths), and --force overwrites as it always has.
  if [[ "$UPDATE_MODE" -eq 1 ]] && [[ "$FORCE" -eq 0 ]] && [[ "$NS_PROBE" -eq 0 ]] \
     && (( ${#OLD_MANAGED_NEW[@]} > 0 )) && _phase_24b_in_scope "$dst"; then
    local _urel="${dst#"$TARGET"/}" _udst="$dst"
    # A migration's dry run has not moved the tree: read the old spelling, as the
    # Phase 24b block below does, so the plan matches the real run.
    if [[ "$MIGRATION_MODE" -eq 1 ]] && [[ "$DRY_RUN" -eq 1 ]] && [[ ! -e "$dst" && ! -L "$dst" ]]; then
      local _uold; _uold="$(_ns_new_to_old "$_urel")"
      [[ "$_uold" != "$_urel" ]] && [[ -e "$TARGET/$_uold" || -L "$TARGET/$_uold" ]] && _udst="$TARGET/$_uold"
    fi
    if [[ -z "${OLD_MANAGED_NEW[$_urel]+x}" ]] && [[ -e "$_udst" || -L "$_udst" ]] \
       && ! cmp -s "$src" "$_udst" 2>/dev/null; then
      if [[ "${ACCEPT_UPSTREAM[$_urel]:-0}" == "1" ]] && [[ -f "$_udst" && ! -L "$_udst" ]]; then
        # Copied here: the Phase 24b block below would read the old install's copy, when
        # its release ships this name, and keep the file it was just told to replace.
        ACCEPT_UPSTREAM[$_urel]="applied"
        note "↻ accept-upstream: $_urel (not managed by your last install; overwriting per --accept-upstream)"
        do_or_say "copy: $(rel "$src") → $(rel "$dst")" cp "$src" "$dst"
        record_managed_path "$dst"
        return 0
      else
        # A link or a non-file is never copied over: cp writes through a link and into a
        # directory. Like a hook, it is moved aside by hand.
        local _take="use --accept-upstream $_urel to take Sysop's"
        if [[ "$_urel" == sysop/scripts/hooks/* ]] || [[ -L "$_udst" || ! -f "$_udst" ]]; then
          _take="move it aside and re-run to take Sysop's"
          [[ "${ACCEPT_UPSTREAM[$_urel]:-0}" == "1" ]] && ACCEPT_UPSTREAM[$_urel]="applied"
        fi
        note "⚠ keep: $_urel (your last install did not manage it, and it differs from this update's copy, so it is yours and not updated; $_take)"
        KEPT_UNLISTED+=("$_urel")
        return 0
      fi
    fi
  fi

  # Phase 24b: preserve consumer-modified managed paths (scoped to sysop/scripts/*
  # and sysop/scripts/hooks/*). Out-of-scope paths take the standard overwrite.
  # Short-circuits unless: --update mode, shadow tree available, scope filter
  # says yes, the working file exists, and it differs from the ancestor.
  if [[ "$UPDATE_MODE" -eq 1 ]] && [[ -n "$DIVERGENCE_SHADOW" ]] \
     && _phase_24b_in_scope "$dst"; then
    local _relp="${dst#"$TARGET"/}"
    local _work="$dst" _anc="$DIVERGENCE_SHADOW/$_relp"
    # Phase 128: on a DRY-RUN migration NEITHER the working tree NOR the shadow has
    # been moved yet, and either may sit at the OLD or the NEW spelling depending on
    # the migration state:
    #   • normal        — tree OLD-layout,  shadow OLD-layout (pre-namespace anchor)
    #   • adopt-bridge  — tree OLD-layout,  shadow NEW-layout (post-namespace anchor)
    #   • crash-resume  — tree NEW-layout,  shadow OLD-layout (tree moved pre-crash)
    # The move is a pure rename, so the preservation DECISION is spelling-independent
    # (same bytes either side). Resolve _work and _anc INDEPENDENTLY to whichever
    # spelling actually exists on disk, so the dry-run preview matches the real run in
    # every state. The earlier code reassigned BOTH from a single `_work missing`
    # gate: it clobbered a valid NEW-spelled shadow ancestor with a nonexistent
    # old-spelled one on the adopt-bridge path (preserved → mispreviewed as overwrite),
    # and never fixed the shadow ancestor at all on crash-resume (Finding 4). Real
    # runs (DRY_RUN=0) do the actual move first, so _work/_anc already exist and
    # neither branch fires.
    if [[ "$MIGRATION_MODE" -eq 1 ]] && [[ "$DRY_RUN" -eq 1 ]] && [[ "$_relp" != "$(_ns_new_to_old "$_relp")" ]]; then
      local _old; _old="$(_ns_new_to_old "$_relp")"
      [[ ! -f "$_work" ]] && [[ -f "$TARGET/$_old" ]] && _work="$TARGET/$_old"
      [[ ! -f "$_anc" ]] && [[ -f "$DIVERGENCE_SHADOW/$_old" ]] && _anc="$DIVERGENCE_SHADOW/$_old"
    fi
    if [[ -f "$_work" ]] && [[ -f "$_anc" ]] && ! cmp -s "$_anc" "$_work"; then
      if cmp -s "$src" "$_work"; then
        # The consumer's edit is already this update's copy, byte for byte (a fix
        # applied by hand before upstream shipped it): nothing is kept back, and
        # the copy below writes the same bytes. A matching --accept-upstream
        # entry did its job, so it is not reported stale.
        if [[ "${ACCEPT_UPSTREAM[$_relp]:-0}" == "1" ]]; then
          ACCEPT_UPSTREAM[$_relp]="applied"
        fi
        note "✓ matches upstream: $_relp (consumer-modified since ${OLD_COMMIT:0:12}, and identical to this update's copy)"
      elif [[ "${ACCEPT_UPSTREAM[$_relp]:-0}" == "1" ]]; then
        # Consumer explicitly opted to take upstream — record + fall through
        # to the cp below. Mark the accept-upstream slot so post-pipeline
        # accounting can flag stale entries.
        ACCEPT_UPSTREAM[$_relp]="applied"
        note "↻ accept-upstream: $_relp (consumer-modified; overwriting per --accept-upstream)"
      else
        # Skip overwrite, record as preserved. Still recorded in
        # MANAGED_PATHS so the lock stays accurate; numstat won't see this
        # path (working tree didn't change), so report_post_overwrite_deltas
        # emits a dedicated preserved-paths block above its numstat table.
        # The three-way half compares this update's copy with the copy the
        # consumer's edit was based on: the old install's, unless the lock
        # recorded an earlier base. Comparing with the old install's alone
        # read a move back to the base, or an upstream revert, as a change.
        # Which side holds the difference is not known, so the note says both.
        if [[ "$_relp" == sysop/scripts/hooks/* ]]; then
          # A hook is never offered upstream's copy: the skeleton would replace every
          # check a populated hook holds. Its note reads the git-hooks/ directory instead.
          _hooks_dir_state
          local _hb="${HOOKS_DIR_BASE:-${HOOKS_BASE:-$OLD_COMMIT}}"
          local _hstate="whether Sysop's git-hooks/ differs from ${_hb:0:12} could not be read"
          [[ "$HOOKS_DIR_STATE" == same ]] && _hstate="Sysop's git-hooks/ unchanged from ${_hb:0:12}"
          [[ "$HOOKS_DIR_STATE" == differs ]] && _hstate="Sysop's git-hooks/ differs from ${_hb:0:12}"
          note "⚠ preserved: $_relp (consumer-modified since ${OLD_COMMIT:0:12}; $_hstate; a hook is yours to reconcile by hand)"
          PRESERVED_HOOKS+=("$_relp")
          PRESERVED_PATHS+=("$_relp")
          record_managed_path "$dst"
          return 0
        fi
        local _upstream="upstream unchanged since then" _bc="$OLD_COMMIT" _bb="" _sb="" _lag=0
        if [[ -n "${KEPT_BASE_PREV[$_relp]+x}" ]] && [[ -z "${KEPT_BASE_PREV[$_relp]}" ]]; then
          _lag=1   # recorded by an update that kept no base: carried as before
        else
          # Blob ids are hashed in the source repository, never in the directory the
          # installer was started from: git hashes in its own object format, so a
          # SHA-256 working directory gave the same bytes another id than the lock's.
          local _had_base=0
          if [[ -n "${KEPT_BASE_PREV[$_relp]:-}" ]]; then
            _had_base=1
            _bc="${KEPT_BASE_PREV[$_relp]%% *}"
            _bb="${KEPT_BASE_PREV[$_relp]##* }"
          else
            _bb="$(git -C "$REPO_ROOT" hash-object --no-filters -- "$_anc" 2>/dev/null)" || _bb=""
          fi
          _sb="$(git -C "$REPO_ROOT" hash-object --no-filters -- "$src" 2>/dev/null)" || _sb=""
          if [[ -n "$_bb" ]] && [[ -n "$_sb" ]]; then
            [[ "$_sb" != "$_bb" ]] && _lag=1
            PRESERVED_BASE[$_relp]="$_bc $_bb"
          elif (( _had_base )); then
            # A recorded base this run cannot compare with: carry the entry and its base.
            _lag=1
            PRESERVED_BASE[$_relp]="$_bc $_bb"
          elif ! cmp -s "$_anc" "$src"; then
            _lag=1
          fi
        fi
        if (( _lag )); then
          _upstream="upstream's copy differs from the one your edit was based on"
          [[ -n "${PRESERVED_BASE[$_relp]:-}" ]] && _upstream+=" (at ${_bc:0:12})"
          _upstream+=", so yours may lack a change this release has, or hold one it lacks"
          PRESERVED_UPSTREAM_CHANGED[$_relp]="${src#"$REPO_ROOT"/}"
        elif ! cmp -s "$_anc" "$src"; then
          _upstream="upstream's copy is back to the one your edit was based on (at ${_bc:0:12})"
        fi
        note "⚠ preserved: $_relp (consumer-modified since ${OLD_COMMIT:0:12}; $_upstream; use --accept-upstream $_relp to overwrite)"
        PRESERVED_PATHS+=("$_relp")
        record_managed_path "$dst"
        return 0
      fi
    fi
  fi

  do_or_say "copy: $(rel "$src") → $(rel "$dst")" cp "$src" "$dst"
  record_managed_path "$dst"
}

# Whether core/companion/git-hooks/ (examples/ included) differs between the old install (as
# committed: HOOKS_BASE) and this update's copy, which is REPO_ROOT's working tree (under
# --ref, the pinned worktree).
# Read once per run; anything git cannot answer is "unknown", never "same".
_hooks_dir_state() {
  [[ -n "$HOOKS_DIR_STATE" ]] && return 0
  HOOKS_DIR_STATE=unknown
  local _old="" _rc=0
  _old="$(git -C "$REPO_ROOT" rev-parse --verify --quiet "${HOOKS_BASE:-$OLD_COMMIT}^{commit}" 2>/dev/null)" || return 0
  [[ -n "$_old" ]] || return 0
  HOOKS_DIR_BASE="$_old"
  git -C "$REPO_ROOT" diff --quiet --no-ext-diff --no-textconv "$_old" -- core/companion/git-hooks \
    >/dev/null 2>&1 || _rc=$?
  case "$_rc" in
    0) HOOKS_DIR_STATE=same ;;
    1) HOOKS_DIR_STATE=differs ;;
  esac
  return 0
}

# Display path relative to its enclosing root (REPO_ROOT for sources, TARGET for dests).
rel() {
  local p="$1"
  if [[ "$p" == "$REPO_ROOT"/* ]]; then
    printf '%s' "${p#"$REPO_ROOT"/}"
  elif [[ "$p" == "$TARGET"/* ]]; then
    printf '<target>/%s' "${p#"$TARGET"/}"
  else
    printf '%s' "$p"
  fi
}

# ─── managed-paths + lock helpers ─────────────────────────────
# Record an absolute destination path under TARGET into MANAGED_PATHS,
# de-duplicated and stored as a target-relative path. Silently ignored
# if the path is outside TARGET (e.g., .git/hooks/ during arm).
record_managed_path() {
  local dst="$1"
  [[ -z "${TARGET:-}" ]] && return 0
  [[ "$dst" != "$TARGET"/* ]] && return 0
  local relp="${dst#"$TARGET"/}"
  local existing
  for existing in "${MANAGED_PATHS[@]}"; do
    [[ "$existing" == "$relp" ]] && return 0
  done
  MANAGED_PATHS+=("$relp")
}

iso_now() {
  python3 -c 'from datetime import datetime, timezone; print(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))'
}

# Current HEAD of the Sysop source repo, or "unknown" if not a git repo.
# If ANCHOR_OVERRIDE is set (from --anchor, adopt-only), resolves it against
# the source repo and returns the full sha instead.
get_sysop_commit() {
  if [[ -n "$ANCHOR_OVERRIDE" ]]; then
    local resolved
    if resolved="$(git -C "$REPO_ROOT" rev-parse --verify "${ANCHOR_OVERRIDE}^{commit}" 2>/dev/null)"; then
      printf '%s' "$resolved"
      return 0
    fi
    err "--anchor: cannot resolve '$ANCHOR_OVERRIDE' in $REPO_ROOT"
    exit 1
  fi
  # Phase 280 (`Q-466`, round finding): this is the THIRD instance of one class in
  # this file -- absence and failure sharing a branch -- and it is the sharpest,
  # because `sysop_commit` is the only lock field that is neither a literal nor read
  # back from the lock. It is derived by FORKING git on every install, so it is
  # load-dependent by construction; and where the serializer's fail-open moved both
  # timestamps, a changed `sysop_commit` moves ONLY `updated_at`, which is exactly
  # and only what `test_noop_update_preserves_updated_at` asserts.
  #
  # The old shape also forked TWICE -- once to test, once to read -- so a failure
  # between the two yielded the empty string rather than the `unknown` the else-arm
  # intended. One fork now, and the two outcomes are separated:
  #   not a git repo   -> `unknown`, the legitimate absence (a tarball install)
  #   a git repo, but rev-parse failed -> refuse, rather than silently substituting
  #     a different value into the lock and calling the install an update.
  local head_sha
  if head_sha="$(git -C "$REPO_ROOT" rev-parse HEAD 2>/dev/null)" && [[ -n "$head_sha" ]]; then
    printf '%s' "$head_sha"
    return 0
  fi
  if git -C "$REPO_ROOT" rev-parse --git-dir >/dev/null 2>&1; then
    err "Refusing to continue: $REPO_ROOT is a git repository but its HEAD could not
     be read. Substituting 'unknown' would change sysop_commit, which makes an
     otherwise no-op install look like a real update and moves updated_at. Re-run;
     nothing has been modified."
    exit 1
  fi
  printf 'unknown'
}

# Phase 306 (`Q-539`): decide whether the Sysop SOURCE tree is dirty, and say so
# loudly. This does NOT refuse — this project's own maintainer workflow installs
# from a mid-phase tree constantly, and a refusal there becomes a flag typed by
# reflex, which is how an escape hatch stops being one. What it fixes is that the
# condition was previously invisible at both ends: nothing printed at install time
# and nothing recorded afterward, so a consumer holding `sysop_commit: <sha>` had
# no way to learn that <sha>'s tree is not what it received.
#
# Call it once, at the point where REPO_ROOT is final for the mode being run —
# after the --ref block for an install/update (a --ref worktree is a fresh detached
# checkout, so it is clean by construction and correctly reports nothing), and at
# the top of cmd_check / cmd_adopt, which --ref is rejected for at arg-validation.
# The one-shot guard is INSURANCE, not a live guard: `cmd_check` and `cmd_adopt`
# both return from `main()` before the install-path call site, so no input
# reaches the probe twice today and removing it changes nothing observable
# (measured by this phase's round). It is kept so that a fourth caller added
# later produces one warning rather than two, and it is described that way
# rather than as something the tests cover.
# Args: [<source dir>] — defaults to $REPO_ROOT. --check reads a DIFFERENT tree
# ($CHECK_SOURCE), and its report is wrong in exactly the same way, so it passes
# its own; it writes no lock, so the record half does not apply there.
probe_source_tree_state() {
  local src="${1:-$REPO_ROOT}"
  [[ "$SOURCE_DIRTY_PROBED" -eq 1 ]] && return 0
  SOURCE_DIRTY_PROBED=1
  SOURCE_DIRTY=0
  SOURCE_DIRTY_COUNT=0

  # A non-git source (unpacked tarball/zip — the "any agent or none" install path)
  # has no committed state for a working tree to differ from. get_sysop_commit
  # already records "unknown" there, which is an honest anchor; there is nothing
  # to warn about and a warning would be noise on every such install.
  #
  # `rev-parse --git-dir` alone does NOT establish that, because it WALKS UP: a
  # tarball unpacked inside any git repo — a project dir, a dotfiles repo, a
  # version-controlled $HOME — answers with the HOST repo. The probe then reports
  # the host's dirtiness and the lock records `source_dirty: true` about a tarball
  # with no git relationship at all, which is a fresh instance of the very class
  # `Q-539` exists to close, minted by its own fix. Found by this phase's round.
  #
  # The discriminator is the toplevel: a real Sysop clone has install.sh at its
  # root, so `--show-toplevel` IS the source dir. Anything else — tarball-in-repo,
  # or Sysop vendored as a subdirectory of a larger repo — is not a tree whose
  # HEAD describes this source, so say nothing rather than say something false.
  local _src_top=""
  _src_top="$(git -C "$src" rev-parse --show-toplevel 2>/dev/null)" || return 0
  [[ -n "$_src_top" ]] || return 0
  [[ "$(cd "$_src_top" 2>/dev/null && pwd -P)" == "$(cd "$src" 2>/dev/null && pwd -P)" ]] || return 0

  # Scoped to the paths the installer reads (SOURCE_SCAN_PATHS). Unscoped would
  # fire on any stray untracked file anywhere in the clone — in this repo that is
  # the steady state, and a warning that fires always is a warning nobody reads.
  local porcelain=""
  porcelain="$(git -C "$src" status --porcelain -- "${SOURCE_SCAN_PATHS[@]}" 2>/dev/null)" || return 0

  # `status --porcelain` never reports IGNORED paths, and the copy loops read the
  # filesystem, so a gitignored file HEAD does not contain — a stray
  # `core/companion/scripts/stray.pyc` — was installed with the lock asserting a
  # clean source (Phase 306's round measured it; Phase 327 fixed it). Not
  # `--ignored=matching`: that reports every `__pycache__/`, which the installer
  # skips, and a warning that fires on every maintainer install is one nobody
  # reads. So the list is filtered by the copy loops' NAME rule: they skip a
  # directory named `__pycache__`, and their `*` globs never match a name that
  # starts with a dot, so they never enter a dot-directory either. (The files
  # read from one by name, like `.claude/settings.json`, are tracked, and a
  # tracked file is never listed as ignored.) It is not filtered by their REACH (how deep each loop
  # goes, which packs are selected), so an ignored file in a directory no loop
  # reads still warns. That errs toward the warning; nothing the loops copy is
  # left out.
  # A failed `ls-files` must not discard what `status` already found, so it
  # reads as "no ignored files" rather than returning early.
  local ignored=""
  ignored="$(git -C "$src" ls-files --others --ignored --exclude-standard \
      -- "${SOURCE_SCAN_PATHS[@]}" 2>/dev/null)" || ignored=""
  ignored="$(printf '%s\n' "$ignored" | grep -Ev '(^|/)(__pycache__/|\.)' | grep -v '^$' || true)"
  [[ -n "$porcelain" || -n "$ignored" ]] || return 0

  SOURCE_DIRTY=1
  SOURCE_DIRTY_COUNT="$(printf '%s\n%s\n' "$porcelain" "$ignored" | grep -c '.' || true)"

  local _head=""
  _head="$(git -C "$src" rev-parse HEAD 2>/dev/null || true)"
  [[ -n "$_head" ]] || _head="unknown"
  hdr "⚠  the Sysop source tree has uncommitted changes"
  say "  Sysop is read from the source WORKING TREE, while the lock records HEAD,"
  say "  so ${_head:0:12} does NOT denote the files involved here."
  note "source:    $src"
  note "dirty:     ${SOURCE_DIRTY_COUNT} path(s) under ${SOURCE_SCAN_PATHS[*]}"
  if [[ -n "$ignored" ]]; then
    note "ignored:   $(printf '%s\n' "$ignored" | grep -c '.' || true) of them gitignored, which git status does not show"
  fi
  note "recorded:  ${_head:0:12}"
  if [[ "$CHECK_MODE" -eq 1 ]]; then
    say "  --check is read-only, so nothing is recorded: this report compares your"
    say "  install against uncommitted work, not against ${_head:0:12}."
  else
    if [[ "$DRY_RUN" -eq 1 ]]; then
      # A dry run writes no lock and never reaches the Proceed? confirm (it is
      # inside `if [[ "$DRY_RUN" -eq 0 ]]`), so both of the sentences below would
      # be false for this run. Found by the round.
      say "  (dry run: nothing is written, so no lock key is recorded.)"
    else
      say "  The lock will carry \"source_dirty\": true so this stays visible afterward."
    fi
    # The prescribed command MUST carry the mode this run is in. Author-side rule 3
    # (run what the change prescribes) was applied twice here and the first pass
    # drew the wrong conclusion from it: a mode-less `--ref HEAD` was observed
    # refusing with "Target git tree has uncommitted changes", and that was written
    # up as an ordering constraint. It is not. `validate_target`'s blanket refusal
    # is explicitly skipped for --update/--adopt/--check, so the refusal fired only
    # because the printed line had dropped --update and become a FRESH install
    # against an already-installed target. Measured: `--update --ref HEAD` against a
    # two-file-dirty target succeeds. So the fix is the mode flag, and the
    # commit-or-discard caveat that rode with the wrong diagnosis is gone.
    #
    # --adopt is its own case: --ref is rejected for it at arg-validation, so
    # offering --ref there would prescribe a command that exits 2.
    # With --yes no `Proceed?` follows, so "decline below" would name a prompt
    # that never comes: the run applies the working tree as it stands.
    # --adopt copies no files and rejects --ref, so it gets neither sentence.
    if [[ "$ADOPT_MODE" -eq 1 ]]; then
      say "  To adopt from a clean source instead:"
    elif [[ "$DRY_RUN" -eq 1 ]]; then
      say "  To take the committed tree instead, re-run with --ref:"
    elif [[ "$ASSUME_YES" -eq 1 ]]; then
      say "  This run applies the working tree (--yes asks nothing). To take the committed tree instead, re-run with --ref:"
    elif ! _tty_openable; then
      say "  With no terminal this run stops at Proceed? without writing. To take the committed tree, re-run with --ref:"
    else
      say "  To take the committed tree instead, decline below and re-run:"
    fi
    if [[ "$ADOPT_MODE" -eq 1 ]]; then
      note "commit the source clone first — --ref is not valid with --adopt"
    elif [[ "$UPDATE_MODE" -eq 1 ]]; then
      note "bash $src/install.sh \"$TARGET\" --update --ref HEAD$(_yes_flag_for_apply)   # HEAD or a release tag"
    else
      # A fresh install also needs the run's packs and mode: without them the
      # apply stops at the pack picker, or installs full over a chosen loop.
      local _fresh_flags=""
      [[ "$PACKS_PROVIDED" -eq 1 ]] && _fresh_flags+=" --packs '$PACKS_ARG'"
      [[ "$MODE_PROVIDED" -eq 1 ]] && _fresh_flags+=" --mode $INSTALL_MODE"
      note "bash $src/install.sh \"$TARGET\"$_fresh_flags --ref HEAD$(_yes_flag_for_apply)   # HEAD or a release tag"
    fi
  fi
  return 0
}

# Read a top-level field from the target lock file. Echoes empty on miss.
# Usage: lock_field <key> [list member]. A membership query returns
# True/False for a readable lock, or empty for an absent or malformed lock.
# lock_field --unlisted <key> <paths...> prints only the given paths missing
# from a readable list field. Setup has already diagnosed a malformed lock.
lock_field() {
  local lock_path="$TARGET/$LOCK_REL"
  [[ -f "$lock_path" ]] || return 0
  # Phase 148: a truncated or hand-mangled lock used to abort the whole install
  # with a raw Python traceback (`json.load` raising, or `.get` on a non-object).
  # Read it the way the rest of the installer already treats a missing lock —
  # yield nothing, warn once, and let the callers' existing guards decide. That
  # keeps --update fail-closed: an empty sysop_commit still trips the ISSUE-0047
  # no-anchor check rather than silently overwriting managed paths.
  #
  # Phase 280 (`Q-466`, round finding): "the lock is malformed" and "I could not
  # read the lock right now" are NOT the same thing, and this reader is the one
  # that runs FIRST -- before a single managed path is written. Treating a
  # transient read failure as absence yields an empty `sysop_commit`, which trips
  # the no-anchor guard with a diagnosis that is FALSE (the anchor is present and
  # fine) and whose two prescribed remedies both destroy: `--adopt` rewrites the
  # lock, `--force` overwrites every managed path without preservation. So a
  # malformed lock stays tolerated exactly as Phase 148 decided, and a genuine
  # read failure refuses HERE -- which is also what stops `write_lock_file`'s
  # later refusal from leaving a half-applied install behind it.
  local rc=0
  python3 - "$lock_path" "$@" <<'LOCKPY' || rc=$?
import json, sys
args = sys.argv[2:]
quiet = False
if args[:1] == ["--quiet"]:
    quiet = True
    args = args[1:]
unlisted = args[:1] == ["--unlisted"]
try:
    with open(sys.argv[1]) as f:
        data = json.load(f)
except FileNotFoundError:
    raise SystemExit(0)
except ValueError:
    if not unlisted and not quiet:
        print(f"lock: {sys.argv[1]} is malformed - treating it as absent", file=sys.stderr)
    raise SystemExit(0)
except OSError as exc:
    print(f"lock: cannot read {sys.argv[1]}: {exc}", file=sys.stderr)
    raise SystemExit(3)
if not isinstance(data, dict):
    if not unlisted and not quiet:
        print(f"lock: {sys.argv[1]} is not a JSON object — treating it as absent",
              file=sys.stderr)
    raise SystemExit(0)
if unlisted:
    paths = data.get(args[1])
    for path in args[2:]:
        if not isinstance(paths, list) or path not in paths:
            print(path)
    raise SystemExit(0)
val = data.get(args[0])
if len(args) == 2:
    val = isinstance(val, list) and args[1] in val
elif args[0] in ("codex_lifecycle", "agy_lifecycle"):
    # These opt-ins are stored only when true. An empty result is reserved for
    # an absent or malformed lock, where the installer consults the tree.
    val = val is True
if val is None:
    pass
elif isinstance(val, list):
    for item in val:
        print(item)
else:
    print(val)
LOCKPY
  if (( rc == 3 )); then
    err "Refusing to continue: the lock exists but could not be read. Treating that as an absent lock would report a missing anchor, and both remedies for a missing anchor (--adopt, --force) rewrite state this install would rather preserve. Fix the read error and re-run; nothing has been modified."
    exit 1
  fi
  return 0
}

# `Q-765`: fill KEPT_BASE_PREV from the lock's `kept_behind_upstream` and `kept_base`, so
# copy_file compares a kept copy with the base an earlier update recorded for it. A path the
# lock lists with no well-formed base maps to "", which copy_file carries as before. An
# unreadable lock was refused by lock_field; a malformed one records nothing here.
load_kept_base_prev() {
  local lock_path="$TARGET/$LOCK_REL" _p _c _b
  [[ -f "$lock_path" ]] || return 0
  while IFS=$'\t' read -r _p _c _b; do
    [[ -n "$_p" ]] || continue
    if [[ -n "$_c" ]] && [[ -n "$_b" ]]; then
      KEPT_BASE_PREV[$_p]="$_c $_b"
    else
      KEPT_BASE_PREV[$_p]=""
    fi
  done < <(python3 - "$lock_path" <<'KEPTPY' 2>/dev/null || true
import json, re, sys
try:
    with open(sys.argv[1]) as f:
        data = json.load(f)
except (OSError, ValueError, RecursionError):
    raise SystemExit(0)
if not isinstance(data, dict) or not isinstance(data.get("kept_behind_upstream"), list):
    raise SystemExit(0)
hexid = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
bases = data.get("kept_base") if isinstance(data.get("kept_base"), dict) else {}
for p in data["kept_behind_upstream"]:
    if not (isinstance(p, str) and p.startswith("sysop/scripts/") and p.isprintable()):
        continue
    b = bases.get(p)
    c = blob = ""
    if (isinstance(b, dict) and isinstance(b.get("commit"), str) and isinstance(b.get("blob"), str)
            and hexid.fullmatch(b["commit"]) and hexid.fullmatch(b["blob"])):
        c, blob = b["commit"], b["blob"]
    print(f"{p}\t{c}\t{blob}")
KEPTPY
)
}

# Phase 306 (`Q-542`): read a top-level lock field as COMMITTED in the target's
# HEAD, rather than as it stands in the working tree. Echoes empty — never fails
# — on every state where there is no committed answer: an unborn HEAD, a target
# whose lock is not tracked yet, a non-repo target. Callers must treat empty as
# "no committed value" and fall back, which is why this is a separate reader and
# not a flag on lock_field: lock_field's empty means the anchor is corrupt and
# the install fails closed, and those two emptinesses must not share a branch.
#
# Deliberately scoped. `old_commit` stays the WORKING-TREE lock everywhere else,
# because everywhere else the question is "what content is on disk right now" —
# reconstruct_old_install (3-way divergence) rebuilds the tree the last run
# actually wrote, and that run advanced the on-disk lock along with the files.
# Only the rollback anchor asks the other question: what was the last COMMITTED
# state, the one an operator returns to.
committed_lock_field() {
  local key="$1"
  git -C "$TARGET" rev-parse --verify HEAD >/dev/null 2>&1 || return 0
  # `git show HEAD:<path>` resolves from the REPOSITORY ROOT, not from -C's
  # directory. A target that is a subdirectory of its repo is a supported shape
  # (`validate_target` accepts it via `rev-parse --show-toplevel`), and without
  # the prefix this reads the ROOT's `.claude/sysop.lock` — a different consumer's
  # lock, or a stranger's file that happens to sit there. Measured: in a repo whose
  # root lock reads `deadbeef…` and whose `sub/` lock reads `1111…`,
  # `git -C sub show HEAD:.claude/sysop.lock` returns `deadbeef…`. That is worse
  # than returning nothing, because the caller then announces a divergence that did
  # not happen and anchors a rollback to a commit from another tree. Found by this
  # phase's round; it contradicted this function's own "empty, never wrong" contract.
  local prefix
  prefix="$(git -C "$TARGET" rev-parse --show-prefix 2>/dev/null)" || return 0
  local blob
  blob="$(git -C "$TARGET" show "HEAD:${prefix}$LOCK_REL" 2>/dev/null)" || return 0
  [[ -n "$blob" ]] || return 0
  # The blob travels by env var, not by a pipe. `python3 - "$key"` already takes
  # its PROGRAM from stdin, so a heredoc and a piped payload cannot coexist here:
  # the first cut did both, the heredoc won the redirection, `json.load(sys.stdin)`
  # met EOF, and the function returned empty on every call — i.e. the divergent
  # branch below was dead and the message was unchanged. Caught by running the
  # reproduction against the fix rather than by reading it.
  SYSOP_COMMITTED_LOCK="$blob" python3 - "$key" <<'CLOCKPY' || return 0
import json, os, sys
try:
    data = json.loads(os.environ["SYSOP_COMMITTED_LOCK"])
except ValueError:
    raise SystemExit(0)
if not isinstance(data, dict):
    raise SystemExit(0)
val = data.get(sys.argv[1])
if val is not None and not isinstance(val, (list, dict)):
    print(val)
CLOCKPY
}

# Write/refresh <target>/.claude/sysop.lock. Honours DRY_RUN.
# Args: <installed_at> <updated_at>
write_lock_file() {
  local installed_at="$1" updated_at="$2"
  local lock_path="$TARGET/$LOCK_REL"
  local commit; commit="$(get_sysop_commit)"

  ensure_dir "$(dirname "$lock_path")"
  note "lock: $(rel "$lock_path") (commit ${commit:0:12}, ${#MANAGED_PATHS[@]} managed paths)"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    return 0
  fi

  # Pass managed paths + packs via env to avoid argv-length limits.
  local packs_csv="" p
  for p in "${SELECTED_PACKS[@]}"; do
    if [[ -z "$packs_csv" ]]; then packs_csv="$p"; else packs_csv="$packs_csv,$p"; fi
  done
  local paths_nl=""
  if (( ${#MANAGED_PATHS[@]} > 0 )); then
    paths_nl="$(printf '%s\n' "${MANAGED_PATHS[@]}")"
  fi
  # Phase 142: persist the Codex-links and Antigravity choices so the plain
  # one-line `sysop-update.sh` honors them with no retyped flag. Both are written
  # every run, true or false: since Phase 511 a missing field reads as off.
  local codex_links_json="true"
  [[ "$CODEX_LINKS" -eq 1 ]] || codex_links_json="false"
  local antigravity_json="true"
  [[ "$ANTIGRAVITY" -eq 1 ]] || antigravity_json="false"

  # Phase 306 (`Q-539`): written ONLY when true, never as an explicit false.
  # Phase 148's contract is that a no-op re-install leaves a clean consumer tree
  # clean; an always-present key would rewrite — and so dirty — the lock of every
  # consumer whose source was clean, on their next update, for no signal. Absence
  # therefore means "no exception recorded", which covers both a clean source and
  # a lock written before this phase. WORKFLOW.md § 8.2b says so in the schema.
  local source_dirty_json="false"
  [[ "$SOURCE_DIRTY" -eq 1 ]] && source_dirty_json="true"

  # `Q-765`: the scripts this run kept for the consumer's edits while upstream's copy
  # differs from the one the edit was based on, with each one's base where it is known,
  # and how a previous record carries forward (below).
  local kept_nl="" kept_base_nl="" kept_carry="none" _kp
  if (( ${#PRESERVED_UPSTREAM_CHANGED[@]} > 0 )); then
    for _kp in "${!PRESERVED_UPSTREAM_CHANGED[@]}"; do
      kept_nl+="$_kp"$'\n'
      if [[ -n "${PRESERVED_BASE[$_kp]:-}" ]]; then
        kept_base_nl+="$_kp ${PRESERVED_BASE[$_kp]}"$'\n'
      fi
    done
  fi
  # A file kept because the old lock did not list it differs from this release's copy, which
  # the skills expect, so `begin` names it too. It has no base, and managed_paths still
  # leaves it out (the writer below drops hook templates).
  for _kp in ${KEPT_UNLISTED[@]+"${KEPT_UNLISTED[@]}"}; do
    kept_nl+="$_kp"$'\n'
  done
  if [[ "$ADOPT_MODE" -eq 1 ]]; then
    kept_carry="adopt"
  elif [[ "$UPDATE_MODE" -eq 1 ]]; then
    kept_carry="update"
  fi

  SYSOP_KEPT_NEW="$kept_nl" \
  SYSOP_KEPT_BASE="$kept_base_nl" \
  SYSOP_KEPT_CARRY="$kept_carry" \
  SYSOP_SOURCE_DIRTY="$source_dirty_json" \
  SYSOP_CODEX_LINKS="$codex_links_json" \
  SYSOP_CODEX_LIFECYCLE="$CODEX_LIFECYCLE" \
  SYSOP_ANTIGRAVITY="$antigravity_json" \
  SYSOP_AGY_LIFECYCLE="$AGY_LIFECYCLE" \
  SYSOP_AGY_MANIFEST="$AGY_MANIFEST_OWN" \
  SYSOP_AGY_HOOKS="$AGY_HOOKS_OWN" \
  SYSOP_LOCK_PATH="$lock_path" \
  SYSOP_LOCK_VERSION="$LOCK_VERSION" \
  SYSOP_COMMIT="$commit" \
  SYSOP_PACKS="$packs_csv" \
  SYSOP_MODE="$INSTALL_MODE" \
  SYSOP_INSTALLED_AT="$installed_at" \
  SYSOP_UPDATED_AT="$updated_at" \
  SYSOP_MANAGED_PATHS="$paths_nl" \
  python3 - <<'PY'
import json, os
packs = [p for p in os.environ.get("SYSOP_PACKS", "").split(",") if p]
managed = [p for p in os.environ.get("SYSOP_MANAGED_PATHS", "").splitlines() if p]
managed.sort()
lock_path = os.environ["SYSOP_LOCK_PATH"]
data = {
    "version": int(os.environ["SYSOP_LOCK_VERSION"]),
    "sysop_commit": os.environ["SYSOP_COMMIT"],
    "packs": packs,
    "mode": os.environ.get("SYSOP_MODE", "full"),
    "codex_links": os.environ.get("SYSOP_CODEX_LINKS", "false") == "true",
    **({"codex_lifecycle": True} if os.environ.get("SYSOP_CODEX_LIFECYCLE") == "1" else {}),
    "antigravity": os.environ.get("SYSOP_ANTIGRAVITY", "false") == "true",
    **({"agy_lifecycle": True} if os.environ.get("SYSOP_AGY_LIFECYCLE") == "1" else {}),
    "installed_at": os.environ["SYSOP_INSTALLED_AT"],
    "updated_at": os.environ["SYSOP_UPDATED_AT"],
    "managed_paths": managed,
}

# Who owns .agents/skills.json and .agents/hooks.json: `created` or `entry`, written
# only when Sysop owns something there, so an install that added nothing keeps the key out.
_agy_manifest = os.environ.get("SYSOP_AGY_MANIFEST", "")
if _agy_manifest in ("created", "entry"):
    data = {
        **{k: v for k, v in data.items() if k not in ("installed_at", "updated_at", "managed_paths")},
        "antigravity_manifest": _agy_manifest,
        **{k: data[k] for k in ("installed_at", "updated_at", "managed_paths")},
    }
_agy_hooks = os.environ.get("SYSOP_AGY_HOOKS", "")
if _agy_hooks in ("created", "entry"):
    data = {
        **{k: v for k, v in data.items() if k not in ("installed_at", "updated_at", "managed_paths")},
        "agy_hooks": _agy_hooks,
        **{k: data[k] for k in ("installed_at", "updated_at", "managed_paths")},
    }

# Phase 306 (`Q-539`): exception marker, present only when the source tree was
# dirty. Inserted before `managed_paths` so the human-readable head of the lock
# carries it rather than burying it under a 100-entry list.
if os.environ.get("SYSOP_SOURCE_DIRTY") == "true":
    data = {
        **{k: v for k, v in data.items() if k != "managed_paths"},
        "source_dirty": True,
        "managed_paths": managed,
    }

# Phase 148: both timestamps are anchored to lock *content*, not to the clock,
# so a no-op re-install/update leaves a clean consumer tree clean. Before this,
# every plain re-install reset installed_at to now and every --update advanced
# updated_at, producing a lock-only working-tree diff on operations a consumer
# reasonably expects to be idempotent (found by the Codex integration eval,
# cell D5). Both rules are content-derived and need no caller cooperation:
#
#   installed_at — "first time this lock existed" (the semantics WORKFLOW.md
#     § 8.2b already documents). A re-install over an existing lock never
#     restarts it; only a lock that isn't there yet gets today's date. The
#     --update path also passes the preserved value, so this agrees with it.
#   updated_at   — advances only when some other field actually changed. An
#     install that writes an otherwise-identical lock is not an update.
#
# A missing or non-object lock falls through to the caller's values, which is
# the fresh-install path. An UNREADABLE one does not, and that distinction is
# `Q-466`'s (Phase 280).
#
# The first cut caught bare `OSError`, so "the lock is not there" and "the lock
# is there and I could not read it right now" were the same case -- and the
# fallback for both is "treat this as a fresh install", which rewrites BOTH
# timestamps to now. On a fresh install that is correct. On a re-install it
# silently destroys the two fields this whole block exists to preserve, and it
# does it without a word on stderr. Demonstrated by driving this serializer with
# a simulated EMFILE on the read: `installed_at` and `updated_at` both jump to
# the caller's values, which is exactly the symptom `Q-466` reports.
#
# EMFILE/EINTR are the load-dependent OSErrors, and a transient one is precisely
# what a heavily parallel test run or a busy consumer machine produces. So:
# FileNotFoundError is the legitimate absence; every other OSError is an error
# and is raised. An earlier cut also swallowed IsADirectoryError as "absence";
# the round showed that strictly harmful -- `prev = None` falls through to the
# WRITE below, which raises the identical error uncaught, converting a clean
# actionable message into a raw traceback. A directory at the lock path is not
# absence, and the installer refuses it upstream on `[[ -f ]]` anyway. A malformed lock stays
# TOLERATED -- Phase 148 decided a hand-mangled lock must not abort the install
# with a traceback, and `lock_field` carries the same tolerance. A byte that is not
# UTF-8 is malformed too. Tolerated is not silent: both timestamps reset, so say so
# (`Q-612`, Phase 333's "absorb, but say so").
prev = None
try:
    with open(lock_path) as f:
        prev = json.load(f)
except FileNotFoundError:
    prev = None
except ValueError as exc:
    import sys
    sys.stderr.write("sysop: the existing lock at {} could not be parsed ({}: {}); "
                     "rewriting it, with installed_at and updated_at reset\n".format(
                         lock_path, type(exc).__name__, exc))
    prev = None
except OSError as exc:
    raise SystemExit(
        "sysop: cannot read the existing lock at {}: {}\n"
        "  Refusing rather than rewriting it: treating an unreadable lock as an\n"
        "  absent one resets installed_at and updated_at, which is silent data loss.".format(
            lock_path, exc
        )
    )

# `Q-765`: `kept_behind_upstream` lists the scripts an update kept for the consumer's edits
# while upstream's copy differs from the one the edit was based on, so `/review-close`'s
# `begin` can name each; `kept_base` maps each to that base, as the commit it came from and
# its git blob id. The installer decides every entry an `--update` keeps, against the base
# this lock records or else the old install's copy, so a move back to the base or an
# upstream revert clears it. An entry with no recorded base carries forward while
# `--update` still keeps the path, as it did before bases were recorded. `--adopt`, which
# copies nothing, carries each entry and its base while the path is still managed and on
# disk. Taking upstream's copy, a copy that now matches it, or a plain install (which
# overwrites) clears it. Written only when it holds a path, so a lock with nothing kept is
# byte-for-byte what it was (Phase 148).
import re as _re
_carry = os.environ.get("SYSOP_KEPT_CARRY", "none")
_kept = set(p for p in os.environ.get("SYSOP_KEPT_NEW", "").splitlines() if p)
_base = {}
for _ln in os.environ.get("SYSOP_KEPT_BASE", "").splitlines():
    _parts = _ln.rsplit(" ", 2)
    if len(_parts) == 3:
        _base[_parts[0]] = {"commit": _parts[1], "blob": _parts[2]}
_HEX = _re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
_prev_kept = prev.get("kept_behind_upstream") if isinstance(prev, dict) else None
_prev_base = prev.get("kept_base") if isinstance(prev, dict) else None
for _k in _prev_kept if isinstance(_prev_kept, list) else []:
    if not isinstance(_k, str):
        continue
    if _carry == "adopt" and _k in managed and os.path.isfile(
            os.path.join(os.path.dirname(os.path.dirname(lock_path)), _k)):
        _kept.add(_k)
        _b = _prev_base.get(_k) if isinstance(_prev_base, dict) else None
        if (isinstance(_b, dict) and isinstance(_b.get("commit"), str)
                and isinstance(_b.get("blob"), str) and _HEX.fullmatch(_b["commit"])
                and _HEX.fullmatch(_b["blob"])):
            _base[_k] = {"commit": _b["commit"], "blob": _b["blob"]}
# Hook templates are kept too, but no skill passes them anything: git runs the armed copy.
_kept = sorted(p for p in _kept
               if p.startswith("sysop/scripts/") and not p.startswith("sysop/scripts/hooks/"))
_base = {p: _base[p] for p in _kept if p in _base
         and _HEX.fullmatch(_base[p]["commit"]) and _HEX.fullmatch(_base[p]["blob"])}
if _kept:
    data = {
        **{k: v for k, v in data.items() if k != "managed_paths"},
        "kept_behind_upstream": _kept,
        **({"kept_base": _base} if _base else {}),
        "managed_paths": managed,
    }

if isinstance(prev, dict):
    prev_installed = prev.get("installed_at")
    if isinstance(prev_installed, str) and prev_installed:
        data["installed_at"] = prev_installed
    prev_updated = prev.get("updated_at")
    if isinstance(prev_updated, str) and prev_updated:
        stamps = ("installed_at", "updated_at")
        unchanged = {k: v for k, v in prev.items() if k not in stamps} == {
            k: v for k, v in data.items() if k not in stamps
        }
        if unchanged:
            data["updated_at"] = prev_updated

with open(lock_path, "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
PY
}

# Snapshot dirty paths from a given set into a single commit. Echoes the new
# commit hash on stdout, or empty if nothing was dirty. Honours DRY_RUN.
# Args: <old_hash> <superseded_hash> <path1> [<path2> ...]
#
# Phase 306 (`Q-542`): <old_hash> is the anchor an operator reads to answer
# "where was I before this update" — so it is the last COMMITTED lock value, not
# the on-disk one. <superseded_hash> is non-empty only when those two disagree,
# i.e. an earlier --update advanced the on-disk lock and was never committed, and
# it is named in the message rather than silently dropped: the snapshot is then
# not a clean pre-update state, and a message that hides that is the same defect
# one level up. It states only what was measured — that the on-disk lock had
# already advanced — and makes no claim about WHY any given path is dirty, since
# a dirty managed path can equally be a consumer edit.
snapshot_managed_paths() {
  local old_hash="$1"; shift
  local superseded_hash="$1"; shift
  local -a candidates=("$@")
  (( ${#candidates[@]} == 0 )) && return 0

  # `git status --porcelain -- <paths>` shows only paths in the candidate set
  # that are dirty (modified, staged, deleted, untracked).
  local -a dirty=()
  local line status path
  while IFS= read -r line; do
    [[ -z "$line" ]] && continue
    status="${line:0:2}"
    path="${line:3}"
    # T3 (Phase 128): a staged rename during a resumed namespace migration renders
    # as `R  old -> new`; ${line:3} then yields the bogus pathspec "old -> new"
    # which dies under set -e. Take the destination side.
    [[ "$path" == *" -> "* ]] && path="${path##* -> }"
    dirty+=("$path")
  done < <(git -C "$TARGET" status --porcelain -- "${candidates[@]}" 2>/dev/null)

  if (( ${#dirty[@]} == 0 )); then
    return 0
  fi

  # The function's stdout is the snapshot commit hash, captured via $(...).
  # Route progress output to stderr so it doesn't pollute the captured value.
  note "snapshot: ${#dirty[@]} dirty managed path(s) → commit" >&2
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf 'DRY-RUN-SNAPSHOT-HASH'
    return 0
  fi

  # Stage explicitly; `git commit -- <paths>` then commits ONLY those paths
  # from the working tree, leaving any unrelated staged changes untouched.
  git -C "$TARGET" add -- "${dirty[@]}" >&2
  local _msg="sysop: pre-update snapshot (was at ${old_hash:0:12})"
  if [[ -n "$superseded_hash" ]]; then
    _msg="sysop: pre-update snapshot (was at ${old_hash:0:12}; lock on disk already advanced to ${superseded_hash:0:12} by an uncommitted earlier run)"
  fi
  git -C "$TARGET" commit \
    --no-verify \
    -m "$_msg" \
    -- "${dirty[@]}" >/dev/null
  git -C "$TARGET" rev-parse HEAD
}

# ─── Phase 8: committed-edit divergence safety net ───────────
# Populated by detect_committed_divergence(). Each entry is a tab-separated
# triple: <managed-path>\t<lines-added-by-consumer>\t<lines-removed-by-consumer>
# (relative to Sysop's OLD install output for that path).
DIVERGED_PATHS=()

# Reconstruct what Sysop's OLD checkout (at the lock's sysop_commit)
# would have written into the target. Spawns a temporary git worktree of
# $REPO_ROOT at $old_commit, then invokes that OLD install.sh against a shadow
# target dir. After this returns 0, $shadow holds the OLD pipeline's output.
#
# Best-effort: returns non-zero (with a note: line) if the OLD commit is not
# reachable, the worktree-add fails, or the OLD install.sh exits non-zero.
# Callers should fall through to "skip pre-overwrite detection" on failure.
#
# With a fourth argument, a directory holding layer files at their target-relative
# paths (SYSOP_LAYER_FILES), the shadow is seeded with exactly those instead of the
# consumer's current override, the OLD installer finds python3 through
# DIVERGENCE_LAYER_TMP/bin when that wrapper exists, and its notes name the layered
# build. Only the layer-aware comparison passes it; DIVERGENCE_SHADOW, the shadow
# copy_file preserves against, is always built with three.
#
# Args: <old_commit> <shadow_target> <packs_csv> [<layers_dir>]
reconstruct_old_install() {
  local old_commit="$1" shadow="$2" packs_csv="$3" layers="${4:-}"
  local tag="divergence detection" run_path="$PATH"
  if [[ -n "$layers" ]]; then
    tag="divergence detection (with your .claude layer files)"
    [[ -n "$DIVERGENCE_LAYER_TMP" && -x "$DIVERGENCE_LAYER_TMP/bin/python3" ]] \
      && run_path="$DIVERGENCE_LAYER_TMP/bin:$PATH"
  fi

  if [[ -z "$old_commit" ]] || [[ "$old_commit" == "unknown" ]]; then
    note "$tag: lock has no sysop_commit anchor — skipping" >&2
    return 1
  fi

  if ! git -C "$REPO_ROOT" rev-parse --verify "${old_commit}^{commit}" >/dev/null 2>&1; then
    note "$tag: ${SYSOP_SRC_CLONE:-$REPO_ROOT} missing commit ${old_commit:0:12} — skipping" >&2
    note "  (try: git -C ${SYSOP_SRC_CLONE:-$REPO_ROOT} fetch, then re-run --update)" >&2
    return 1
  fi

  local tmp_worktree; tmp_worktree="$(mktemp -d)"
  # `git worktree add` wants a non-existing path it can create.
  rmdir "$tmp_worktree"

  # Registered in the source repo, so a leak outlives this run: the EXIT trap takes
  # it on a signal or an unbound variable before the removal below (not errexit: this
  # function runs as an `if` condition, where `set -e` is off). Set BEFORE the add —
  # a signal that lands while `git worktree add` runs ends the script before the
  # next statement, and removing a path that was never created is harmless.
  DIVERGENCE_WORKTREE="$tmp_worktree"; DIVERGENCE_WORKTREE_REPO="${SYSOP_SRC_CLONE:-$REPO_ROOT}"
  if ! git -C "$REPO_ROOT" worktree add --detach --quiet "$tmp_worktree" "$old_commit" 2>/dev/null; then
    # Kept registered with the trap: a git that registered the worktree and still
    # failed would otherwise leak it, and removing a path never created is harmless.
    note "$tag: failed to materialise Sysop at ${old_commit:0:12} — skipping" >&2
    return 1
  fi

  # Always clean up the worktree on exit from this function.
  local rc=0

  if [[ ! -f "$tmp_worktree/install.sh" ]]; then
    note "$tag: ${old_commit:0:12} pre-dates the bash installer — skipping" >&2
    rc=1
  else
    # Shadow target needs to be a clean git repo so OLD install.sh's
    # validate_target accepts it. mktemp creates the dir; init it as a repo.
    git -C "$shadow" init --quiet 2>/dev/null || true
    git -C "$shadow" commit --allow-empty --quiet -m "init" 2>/dev/null || true

    # Phase 69: the consumer's role override (served_models.local.yml) lives in
    # THEIR tree, not REPO_ROOT, so the OLD installer running against this fresh
    # shadow would resolve skills with the DEFAULT mapping — and every
    # role-overridden skill would then be misreported as a committed local edit.
    # Seed the override into the shadow so the OLD installer's resolver (if it
    # has one) resolves identically to what the consumer committed. Harmless when
    # the OLD installer predates the resolver (the file is simply ignored). This is
    # copy_file's shadow; the warning's own comparison, which also covers an
    # override that postdates the committed skills, builds its shadows with four
    # arguments (_divergence_prepare_layers).
    if [[ -n "$layers" ]]; then
      # A layer that fails to copy would build a shadow without it, which reads as
      # that layer's absence; fail the build instead, so the caller falls back.
      local _lf
      for _lf in "${SYSOP_LAYER_FILES[@]}"; do
        [[ -f "$layers/$_lf" ]] || continue
        if ! { mkdir -p "$(dirname "$shadow/$_lf")" && cp "$layers/$_lf" "$shadow/$_lf"; } 2>/dev/null; then
          note "$tag: could not seed $_lf into the shadow — skipping" >&2
          rc=1
        fi
      done
    elif [[ -f "$TARGET/.claude/served_models.local.yml" ]]; then
      mkdir -p "$shadow/.claude"
      cp "$TARGET/.claude/served_models.local.yml" "$shadow/.claude/served_models.local.yml" 2>/dev/null || true
    fi

    # Run the OLD installer against the shadow target. Capture stderr so we
    # can detect known failure modes (e.g., pre-Phase-5 installers that don't
    # recognise --no-arm-hooks). --force allows it to run against an empty/
    # dirty repo; --no-arm-hooks skips hook installation (harmless against
    # the shadow but pointless); --yes skips prompts.
    local old_stderr; old_stderr="$(mktemp)"; DIVERGENCE_STDERR_TMP="$old_stderr"
    if [[ "$rc" -ne 0 ]]; then
      :
    elif ! PATH="$run_path" bash "$tmp_worktree/install.sh" "$shadow" \
           --packs "$packs_csv" \
           --force --no-arm-hooks --yes \
           >/dev/null 2>"$old_stderr"; then
      # Phase 5 added --no-arm-hooks (3142128). A lock anchored at a Phase 3
      # commit (9953f11, the only pre-Phase-5 commit where install.sh existed)
      # would reject the flag. Retry once without it.
      if grep -qE "Unknown option:.*--no-arm-hooks|invalid option.*--no-arm-hooks" "$old_stderr"; then
        note "$tag: OLD install.sh (${old_commit:0:12}) pre-dates --no-arm-hooks — retrying without it" >&2
        if ! PATH="$run_path" bash "$tmp_worktree/install.sh" "$shadow" \
               --packs "$packs_csv" \
               --force --yes \
               >/dev/null 2>"$old_stderr"; then
          note "$tag: OLD install.sh (${old_commit:0:12}) exited non-zero on retry — skipping" >&2
          rc=1
        fi
      else
        note "$tag: OLD install.sh (${old_commit:0:12}) exited non-zero — skipping" >&2
        rc=1
      fi
    fi
    rm -f "$old_stderr"; DIVERGENCE_STDERR_TMP=""
  fi

  # Loud, not `|| true`: a failed removal leaves a registered worktree in the Sysop
  # source's `git worktree list`, and nothing else would ever say so.
  if ! git -C "$REPO_ROOT" worktree remove --force "$tmp_worktree" >/dev/null 2>&1; then
    note "$tag: could not remove its temporary worktree $tmp_worktree" >&2
    # The clone, not $REPO_ROOT: under --ref that is a temp worktree the EXIT trap
    # deletes, so a remedy naming it could not run (Phase 370's round).
    note "  remove it by hand: git -C ${SYSOP_SRC_CLONE:-$REPO_ROOT} worktree remove --force $tmp_worktree" >&2
  fi
  DIVERGENCE_WORKTREE=""; DIVERGENCE_WORKTREE_REPO=""
  return $rc
}

# Compare consumer's HEAD content of each managed path against the
# reconstructed OLD content under $shadow. Records divergences into
# the DIVERGED_PATHS global. Skips .claude/settings.json (Phase 6 merge
# preserves user edits there) and any path missing from either side
# (additions / removals are not "consumer edits being overwritten").
#
# $shadow is the old install built with the consumer's current layer files
# (DIVERGENCE_COMPARE_BASE). A path that differs from it gets a second look: the
# old install built with the layer files as committed at the commit that last
# changed that path (_divergence_anchor_shadow). Content the old installer
# produced from the layers in effect when it was written — an override added or
# changed since, an overlay or substitutions file that was already applied — then
# matches one of the two, and a hand edit matches neither. The +A / -R counts are
# taken against the anchored shadow when one was built, since that is the one the
# committed content came from.
#
# HEAD paths are read as `HEAD:./<path>`: a bare `HEAD:<path>` resolves from the
# repository root, so a target that is a subdirectory of its repo read another
# tree's files, or none.
#
# Args: <shadow_target> <managed_path1> [<managed_path2> ...]
detect_committed_divergence() {
  local shadow="$1"; shift
  local mp consumer_content shadow_content added removed
  for mp in "$@"; do
    [[ "$mp" == ".claude/settings.json" || "$mp" == ".agents/skills.json" || "$mp" == ".agents/hooks.json" || "$mp" == "AGENTS.md" ]] && continue
    # If the managed path isn't tracked in HEAD, skip (it's a fresh add the
    # consumer hasn't committed yet — Phase 7 snapshot handles uncommitted).
    if ! git -C "$TARGET" cat-file -e "HEAD:./$mp" 2>/dev/null; then
      continue
    fi
    # If the shadow doesn't have the path, OLD Sysop didn't write it
    # (e.g., this is a newly-added managed path from a new pack version).
    [[ -f "$shadow/$mp" ]] || continue

    consumer_content="$(git -C "$TARGET" show "HEAD:./$mp" 2>/dev/null || true)"
    shadow_content="$(cat "$shadow/$mp" 2>/dev/null || true)"

    if [[ "$consumer_content" == "$shadow_content" ]]; then
      continue
    fi

    _divergence_anchor_shadow "$mp"
    if [[ -n "$DIVERGENCE_ANCHOR_SHADOW" ]] && [[ "$DIVERGENCE_ANCHOR_SHADOW" != "$shadow" ]] \
       && [[ -f "$DIVERGENCE_ANCHOR_SHADOW/$mp" ]]; then
      shadow_content="$(cat "$DIVERGENCE_ANCHOR_SHADOW/$mp" 2>/dev/null || true)"
      if [[ "$consumer_content" == "$shadow_content" ]]; then
        continue
      fi
    fi

    # Count lines unique to each side via `diff`. `$(…)` strips each side's trailing newline,
    # so a non-empty side is printed with one: without it a one-line append counted as +2 / -1,
    # and an empty side gets none, or it would count as a line.
    # `diff` exit code: 0 = no diff, 1 = differ, 2 = error. We've already
    # established they differ, so just count.
    added=$(diff <(printf '%s' "${shadow_content:+$shadow_content$'\n'}") <(printf '%s' "${consumer_content:+$consumer_content$'\n'}") \
              | grep -c '^>' 2>/dev/null || true)
    removed=$(diff <(printf '%s' "${shadow_content:+$shadow_content$'\n'}") <(printf '%s' "${consumer_content:+$consumer_content$'\n'}") \
                | grep -c '^<' 2>/dev/null || true)
    DIVERGED_PATHS+=("$mp"$'\t'"${added:-0}"$'\t'"${removed:-0}")
  done
}

# The layer-set key of the target's working tree: one blob id per SYSOP_LAYER_FILES
# entry, `-` for an absent file. Hashed with the path's filters, as `git add` would.
_layer_key_worktree() {
  local f oid key=""
  for f in "${SYSOP_LAYER_FILES[@]}"; do
    if [[ -f "$TARGET/$f" ]]; then
      oid="$(git -C "$TARGET" hash-object -- "$f" 2>/dev/null)" || oid=""
      key+="${oid:-unhashed},"
    else
      key+="-,"
    fi
  done
  printf '%s' "$key"
}

# The layer-set key at <commit>, in _layer_key_worktree's shape. A layer that is not
# a file at that commit counts as absent, as the installer's own `-f` test would;
# an untracked one (DIVERGENCE_LAYER_UNTRACKED) is its working-tree copy.
_layer_key_at() {
  local c="$1" f oid key=""
  for f in "${SYSOP_LAYER_FILES[@]}"; do
    oid=""
    if [[ -n "${DIVERGENCE_LAYER_UNTRACKED[$f]:-}" ]]; then
      oid="$(git -C "$TARGET" hash-object -- "$f" 2>/dev/null)" || oid=""
      key+="${oid:-unhashed},"
      continue
    fi
    if [[ "$(git -C "$TARGET" cat-file -t "$c:./$f" 2>/dev/null)" == "blob" ]]; then
      oid="$(git -C "$TARGET" rev-parse --verify -q "$c:./$f" 2>/dev/null)" || oid=""
    fi
    key+="${oid:--},"
  done
  printf '%s' "$key"
}

# Write the layer files as committed at <commit> under <dir>, at their paths.
_layer_materialise_at() {
  local c="$1" dir="$2" f
  mkdir -p "$dir" || return 1
  for f in "${SYSOP_LAYER_FILES[@]}"; do
    if [[ -n "${DIVERGENCE_LAYER_UNTRACKED[$f]:-}" ]]; then
      mkdir -p "$(dirname "$dir/$f")" && cp "$TARGET/$f" "$dir/$f" || return 1
      continue
    fi
    [[ "$(git -C "$TARGET" cat-file -t "$c:./$f" 2>/dev/null)" == "blob" ]] || continue
    # A committed symlink is a blob holding the link's target path, not the file
    # the installer read, so this layer set cannot be rebuilt: fail, and the
    # caller says so and compares without it (a false warning, never a hidden edit).
    [[ "$(git -C "$TARGET" ls-tree "$c" -- "$f" 2>/dev/null)" != 120000* ]] || return 1
    mkdir -p "$(dirname "$dir/$f")" || return 1
    git -C "$TARGET" cat-file blob "$c:./$f" >"$dir/$f" 2>/dev/null || return 1
  done
  return 0
}

# Said once per run: the comparison falls back to a shadow built without the
# layers the failed build needed, so a path those layers shaped may be reported.
_divergence_layer_note() {
  [[ "$DIVERGENCE_LAYER_NOTED" -eq 1 ]] && return 0
  DIVERGENCE_LAYER_NOTED=1
  note "divergence detection: could not rebuild the old install with your .claude layer files (see above);" >&2
  note "  a managed path they shaped may be listed below although you did not edit it" >&2
}

# Build the old install seeded with the layer files under <layers_dir>, and record
# it under <key>; record "" when the build fails.
_divergence_build_layer_shadow() {
  local key="$1" layers="$2" shadow
  DIVERGENCE_LAYER_SEQ=$((DIVERGENCE_LAYER_SEQ + 1))
  shadow="$DIVERGENCE_LAYER_TMP/shadow-$DIVERGENCE_LAYER_SEQ"
  if mkdir -p "$shadow" \
     && reconstruct_old_install "$OLD_COMMIT" "$shadow" "$DIVERGENCE_PACKS_CSV" "$layers"; then
    DIVERGENCE_LAYER_SHADOWS[$key]="$shadow"
    return 0
  fi
  DIVERGENCE_LAYER_SHADOWS[$key]=""
  return 1
}

# Set up the layer-aware comparison once DIVERGENCE_SHADOW is built, and set
# DIVERGENCE_COMPARE_BASE, the shadow detect_committed_divergence reads first: the
# old install built with the consumer's current layer files when any exists, else
# DIVERGENCE_SHADOW (which then has no layer seeded, so is the same build). The
# layered builds find a PyYAML-capable python3 the way the real run does, through
# the consumer's venv: the shadow has no venv of its own, and without PyYAML the
# old installer skips the role override and fails the checks.yml overlay merge and
# the substitution step (the markdown overlays are a plain append and need none).
# Nothing here can stop the update; a failure degrades to DIVERGENCE_SHADOW.
#
# Args: <packs_csv>
_divergence_prepare_layers() {
  DIVERGENCE_PACKS_CSV="$1"
  DIVERGENCE_COMPARE_BASE="$DIVERGENCE_SHADOW"
  DIVERGENCE_LAYER_SHADOWS=()
  DIVERGENCE_LAYER_UNTRACKED=()
  local f
  for f in "${SYSOP_LAYER_FILES[@]}"; do
    if [[ -f "$TARGET/$f" ]] && ! git -C "$TARGET" cat-file -e "HEAD:./$f" 2>/dev/null; then
      DIVERGENCE_LAYER_UNTRACKED[$f]=1
    fi
  done
  DIVERGENCE_LAYER_TMP="$(mktemp -d 2>/dev/null)" || DIVERGENCE_LAYER_TMP=""
  [[ -n "$DIVERGENCE_LAYER_TMP" ]] || return 0
  local py
  if py="$(pick_python_with_yaml)" && [[ "$py" == /* ]]; then
    # Guarded whole: errexit is on here, and a wrapper that cannot be written only
    # costs the layered builds their PyYAML (reconstruct_old_install tests `-x`).
    if ! { mkdir -p "$DIVERGENCE_LAYER_TMP/bin" \
           && printf '#!/usr/bin/env bash\nexec %q "$@"\n' "$py" >"$DIVERGENCE_LAYER_TMP/bin/python3" \
           && chmod +x "$DIVERGENCE_LAYER_TMP/bin/python3"; } 2>/dev/null; then
      rm -f "$DIVERGENCE_LAYER_TMP/bin/python3" 2>/dev/null || true
    fi
  fi
  local key; key="$(_layer_key_worktree)"
  local empty=""
  for f in "${SYSOP_LAYER_FILES[@]}"; do empty+="-,"; done
  if [[ "$key" == "$empty" ]]; then
    DIVERGENCE_LAYER_SHADOWS[$key]="$DIVERGENCE_SHADOW"
    return 0
  fi
  local cur="$DIVERGENCE_LAYER_TMP/layers-current"
  mkdir -p "$cur" || { DIVERGENCE_LAYER_SHADOWS[$key]="$DIVERGENCE_SHADOW"; return 0; }
  for f in "${SYSOP_LAYER_FILES[@]}"; do
    [[ -f "$TARGET/$f" ]] || continue
    mkdir -p "$(dirname "$cur/$f")" && cp "$TARGET/$f" "$cur/$f" || {
      DIVERGENCE_LAYER_SHADOWS[$key]="$DIVERGENCE_SHADOW"; _divergence_layer_note; return 0; }
  done
  if _divergence_build_layer_shadow "$key" "$cur"; then
    DIVERGENCE_COMPARE_BASE="${DIVERGENCE_LAYER_SHADOWS[$key]}"
  else
    DIVERGENCE_LAYER_SHADOWS[$key]="$DIVERGENCE_SHADOW"
    _divergence_layer_note
  fi
}

# Set DIVERGENCE_ANCHOR_SHADOW to the old install built with the layer files as
# committed at the commit that last changed <managed_path>, building it on first
# use (one build per distinct layer set). Empty when there is no such commit, the
# comparison was never set up, or the build failed.
_divergence_anchor_shadow() {
  DIVERGENCE_ANCHOR_SHADOW=""
  [[ -n "$DIVERGENCE_LAYER_TMP" ]] || return 0
  local mp="$1" c key
  c="$(git -C "$TARGET" log -1 --format=%H -- "$mp" 2>/dev/null)" || return 0
  [[ -n "$c" ]] || return 0
  key="$(_layer_key_at "$c")"
  if [[ -z "${DIVERGENCE_LAYER_SHADOWS[$key]+set}" ]]; then
    local dir="$DIVERGENCE_LAYER_TMP/layers-at-${c:0:12}"
    if _layer_materialise_at "$c" "$dir"; then
      _divergence_build_layer_shadow "$key" "$dir" || _divergence_layer_note
    else
      DIVERGENCE_LAYER_SHADOWS[$key]=""
      _divergence_layer_note
    fi
  fi
  DIVERGENCE_ANCHOR_SHADOW="${DIVERGENCE_LAYER_SHADOWS[$key]}"
}

# Print the pre-overwrite divergence warning block. No-op if DIVERGED_PATHS
# is empty. Coloured + framed so it's hard to miss in the agent's output.
report_pre_overwrite_divergence() {
  (( ${#DIVERGED_PATHS[@]} == 0 )) && return 0
  hdr "⚠  committed local edits in managed paths"
  say ""
  say "  These files contain committed content that differs from Sysop's"
  say "  prior install. The overwrite below will replace them, and consumer-added"
  say "  content will be lost unless re-applied AFTER --update completes, except in"
  say "  the sysop/scripts/ files it keeps: the preserved and kept-as-yours blocks below name those."
  say ""
  local entry mp added removed
  for entry in "${DIVERGED_PATHS[@]}"; do
    IFS=$'\t' read -r mp added removed <<< "$entry"
    note "$mp  (+$added / -$removed vs old Sysop install)"
  done
  say ""
  say "  Before committing the update, recover any lost content via:"
  say "    git -C $TARGET show HEAD:./<path>"
  say ""
}

# Print a per-managed-path delta table from `git diff HEAD --numstat`.
# Flags any file with deletions ≥ POST_OVERWRITE_FLAG_THRESHOLD lines, and
# any file already in DIVERGED_PATHS. Always runs (no preconditions).
POST_OVERWRITE_FLAG_THRESHOLD=5

report_post_overwrite_deltas() {
  (( ${#MANAGED_PATHS[@]} == 0 )) && return 0

  # Phase 24b preserved-paths block. git diff --numstat won't see these
  # (their working tree didn't change), so they need separate accounting.
  # Emitted ABOVE the standard numstat table.
  if (( ${#PRESERVED_PATHS[@]} > 0 )); then
    hdr "preserved managed paths (Phase 24b)"
    say ""
    local pp
    for pp in "${PRESERVED_PATHS[@]}"; do
      if [[ "$pp" == sysop/scripts/hooks/* ]]; then
        case "$HOOKS_DIR_STATE" in
          same)    printf '  ↻  %s   (consumer-modified hook; Sysop'"'"'s git-hooks/ unchanged)\n' "$pp" ;;
          differs) printf '  ↻  %s   (consumer-modified hook; Sysop'"'"'s git-hooks/ CHANGED; merge by hand)\n' "$pp" ;;
          *)       printf '  ↻  %s   (consumer-modified hook; git-hooks/ change unread; merge by hand)\n' "$pp" ;;
        esac
      elif [[ -n "${PRESERVED_UPSTREAM_CHANGED[$pp]:-}" ]]; then
        printf '  ↻  %s   (consumer-modified; UPSTREAM DIFFERS from its base; --accept-upstream to overwrite)\n' "$pp"
      else
        printf '  ↻  %s   (consumer-modified; upstream unchanged from its base; --accept-upstream to overwrite)\n' "$pp"
      fi
    done
    say ""
    say "  preserved: ${#PRESERVED_PATHS[@]} managed path(s) preserved due to consumer modification."
    if (( ${#PRESERVED_PATHS[@]} > ${#PRESERVED_HOOKS[@]} )); then
      say "  Re-run with --accept-upstream <relpath> (repeatable) or --accept-upstream-list <file> to override."
      (( ${#PRESERVED_HOOKS[@]} > 0 )) && say "  Not for a hook: the update refuses --accept-upstream for one."
    fi
    if (( ${#PRESERVED_UPSTREAM_CHANGED[@]} > 0 )); then
      say ""
      say "  ⚠ upstream's copy of ${#PRESERVED_UPSTREAM_CHANGED[@]} of them differs from the one your edit was based on."
      say "    Each kept copy may lack a change this release has, or hold one it lacks (after a"
      say "    move back), and the skills this update refreshed may rely on the difference. Read"
      say "    it, then take upstream's copy (--accept-upstream, re-applying your edit if it is"
      say "    still needed) or merge it by hand:"
      # Under --ref, REPO_ROOT is a temporary worktree the EXIT trap removes, so
      # name the clone and the pinned commit; otherwise the source's working tree
      # is what was installed, and a one-sided diff reads exactly that.
      local _diff_root="$REPO_ROOT" _diff_to="" _diff_from
      if [[ -n "$REF_WORKTREE" ]] && [[ -n "$SYSOP_SRC_CLONE" ]] && [[ -n "$REF_COMMIT" ]]; then
        _diff_root="$SYSOP_SRC_CLONE"
        _diff_to="${REF_COMMIT:0:12} "
      fi
      for pp in "${PRESERVED_PATHS[@]}"; do
        [[ -n "${PRESERVED_UPSTREAM_CHANGED[$pp]:-}" ]] || continue
        # From the entry's base commit, which is the old install's unless the lock
        # recorded an earlier one.
        _diff_from="${PRESERVED_BASE[$pp]:-$OLD_COMMIT}"
        _diff_from="${_diff_from%% *}"   # the commit alone: a short one would carry the blob
        printf '      git -C %q diff %s %s-- %q\n' "$_diff_root" "${_diff_from:0:12}" "$_diff_to" "${PRESERVED_UPSTREAM_CHANGED[$pp]}"
      done
      say "    The lock records each kept script (not a hook template) under kept_behind_upstream,"
      say "    and /review-close names it with a KEPT: line when a close begins, until upstream's"
      say "    copy is taken or an update returns to the copy your edit was based on."
    fi
    if (( ${#PRESERVED_HOOKS[@]} > 0 )) && [[ "$HOOKS_DIR_STATE" != same ]]; then
      say ""
      if [[ "$HOOKS_DIR_STATE" == differs ]]; then
        say "  ⚠ Sysop's git hooks differ between your last install and this update, and ${#PRESERVED_HOOKS[@]} hook(s)"
        say "    you edited are kept."
      else
        say "  ⚠ ${#PRESERVED_HOOKS[@]} hook(s) you edited are kept, and whether Sysop's git hooks differ"
        say "    between your last install and this update could not be read."
      fi
      say "    A populated hook descends from core/companion/git-hooks/, its examples/ included,"
      say "    which the installer does not copy. Read the difference and merge by hand what your"
      say "    hook should have (after --ref to an older release, it shows what that release lacks):"
      local _hdiff_root="$REPO_ROOT" _hdiff_to=""
      if [[ -n "$REF_WORKTREE" ]] && [[ -n "$SYSOP_SRC_CLONE" ]] && [[ -n "$REF_COMMIT" ]]; then
        _hdiff_root="$SYSOP_SRC_CLONE"
        _hdiff_to="${REF_COMMIT:0:12} "
      fi
      local _hdiff_from="${HOOKS_DIR_BASE:-${HOOKS_BASE:-$OLD_COMMIT}}"
      printf '      git -C %q diff %s %s-- %q\n' "$_hdiff_root" "${_hdiff_from:0:12}" "$_hdiff_to" "core/companion/git-hooks"
      say "    Once this update is committed, the next one compares with this release."
    fi
  fi

  # The sysop/scripts files this update kept as the consumer's, out of managed_paths. Neither is
  # in numstat (neither changed), and a skill that runs one runs the consumer's copy.
  if (( ${#KEPT_UNLISTED[@]} + ${#KEPT_UNSHIPPED[@]} > 0 )); then
    hdr "kept as yours, no longer managed"
    say ""
    local kp
    for kp in ${KEPT_UNSHIPPED[@]+"${KEPT_UNSHIPPED[@]}"}; do
      printf '  ⊘  %s   (edited; this update does not install it; git rm it if you do not want it)\n' "$kp"
    done
    for kp in ${KEPT_UNLISTED[@]+"${KEPT_UNLISTED[@]}"}; do
      if [[ "$kp" == sysop/scripts/hooks/* ]]; then
        printf '  ⊘  %s   (not in your last install; differs from this update'"'"'s copy; move it aside to take Sysop'"'"'s)\n' "$kp"
      else
        printf '  ⊘  %s   (not in your last install; differs from this update'"'"'s copy; --accept-upstream to take Sysop'"'"'s)\n' "$kp"
      fi
    done
    say ""
    say "  managed_paths does not list these, so no update changes them, and a skill that runs one"
    say "  runs yours. /review-close names a kept script (not a hook) at each close."
  fi

  # Phase 24b stale --accept-upstream surfacing. Each ACCEPT_UPSTREAM entry
  # whose value is "1" (set on the command line) but NOT "applied" (never
  # matched a preserved path during the pipeline) was a no-op. Flag those
  # so a stale list-file entry doesn't quietly accumulate over time.
  local _ap_key _ap_val
  local -a _stale=()
  for _ap_key in "${!ACCEPT_UPSTREAM[@]}"; do
    _ap_val="${ACCEPT_UPSTREAM[$_ap_key]}"
    [[ "$_ap_val" == "1" ]] && _stale+=("$_ap_key")
  done
  if (( ${#_stale[@]} > 0 )); then
    hdr "stale --accept-upstream entries (Phase 24b)"
    for _ap_key in "${_stale[@]}"; do
      local _ku _kept_hit=0
      for _ku in ${KEPT_UNSHIPPED[@]+"${KEPT_UNSHIPPED[@]}"}; do
        [[ "$(_ns_old_to_new "$_ku")" == "$(_ns_old_to_new "${_ap_key#./}")" ]] && { _kept_hit=1; break; }
      done
      if (( _kept_hit )); then
        note "accept-upstream: $_ap_key is not in this update, so there is no copy to take; it stays as yours (git rm it to remove it)"
      else
        note "accept-upstream: $_ap_key not in preserved set; ignored"
      fi
    done
  fi

  # Phase 128 (§5 step 7): suppress the numstat rows for MOVED paths during a
  # namespace migration. With --no-renames a mass mv renders as a wall of
  # `+N 0` adds, real content changes are indistinguishable, the ≥5-deletions
  # heuristic can never fire, and preserved files double-report.
  # _ns_migration_report replaces those rows with an honest
  # moved/preserved/swept summary. Phase 133 narrows the suppression to the
  # move set only: NON-moved managed paths (`.claude/*` concat outputs stay
  # put, so their numstat rows are still meaningful) keep their rows — in the
  # Phase-99 ancestor-unreachable fallback and the adopt-bridge path this
  # table is the LAST per-file signal for committed edits to those files, and
  # the blanket early-return removed it exactly when pre-overwrite detection
  # wasn't possible (the residual gap the Phase-128 post-open review filed).
  local -a paths=()
  local mp
  for mp in "${MANAGED_PATHS[@]}"; do
    [[ "$mp" == ".claude/settings.json" ]] && continue
    if [[ "$MIGRATION_MODE" -eq 1 ]] && [[ "$(_ns_new_to_old "$mp")" != "$mp" ]]; then
      continue   # moved path — reported by _ns_migration_report instead
    fi
    paths+=("$mp")
  done
  (( ${#paths[@]} == 0 )) && return 0

  # `git diff HEAD --numstat` against a list that may include untracked or
  # newly-renamed entries can be noisy; --no-renames keeps it path-stable.
  local numstat
  numstat="$(git -C "$TARGET" diff HEAD --numstat --no-renames -- "${paths[@]}" 2>/dev/null || true)"
  [[ -z "$numstat" ]] && return 0

  hdr "post-overwrite delta (vs HEAD)"
  say ""
  printf '  %5s  %5s  %s\n' '+lines' '-lines' 'path'
  printf '  %5s  %5s  %s\n' '------' '------' '----'

  # Build a quick lookup of paths flagged by pre-overwrite divergence.
  declare -A flagged_paths=()
  local entry diverged_mp
  for entry in "${DIVERGED_PATHS[@]}"; do
    IFS=$'\t' read -r diverged_mp _ _ <<< "$entry"
    flagged_paths[$diverged_mp]=1
  done

  local added removed path flag
  while IFS=$'\t' read -r added removed path; do
    [[ -z "$path" ]] && continue
    flag=" "
    if [[ -n "${flagged_paths[$path]:-}" ]]; then
      flag="⚠"
    elif [[ "$removed" =~ ^[0-9]+$ ]] && (( removed >= POST_OVERWRITE_FLAG_THRESHOLD )); then
      flag="⚠"
    fi
    printf '  %5s  %5s  %s %s\n' "$added" "$removed" "$flag" "$path"
  done <<< "$numstat"
  say ""
  say "  ⚠ flags files with ≥${POST_OVERWRITE_FLAG_THRESHOLD} deleted lines or pre-overwrite divergence."
  say "  Read each ⚠ file's diff before committing — Sysop's overwrite"
  say "  may have removed consumer-added content."
}

# Phase 25 (BeanRider ISSUE-0026): lazy-load substitution keys from
# `.claude/substitutions.project.yml`. Populates SUBSTITUTION_KEYS_LIST (preserves
# author order) and pre-zeroes SUBSTITUTION_USAGE_COUNT[$key] so the stale-token
# report can name typos that didn't match anywhere. Idempotent — guarded by
# SUBSTITUTION_KEYS_LOADED so repeat callers from concat_files / the end-of-run
# report do one read. Returns 1 only if the file exists but is unparseable
# (malformed YAML, missing pyyaml); absent file is a silent no-op.
_load_substitution_keys() {
  [[ "$SUBSTITUTION_KEYS_LOADED" -eq 1 ]] && return 0
  SUBSTITUTION_KEYS_LOADED=1
  local subs_path="$TARGET/$SYSOP_SUBSTITUTIONS_FILE"
  [[ ! -f "$subs_path" ]] && return 0
  local _py
  if ! _py="$(pick_python_with_yaml)"; then
    err "substitutions: cannot load $SYSOP_SUBSTITUTIONS_FILE — no python3 with pyyaml available"
    err "  tried: $TARGET/.venv/bin/python3, $TARGET/venv/bin/python3, python3"
    err "  fix:   python3 -m venv .venv && .venv/bin/pip install pyyaml"
    err "         (or 'pip install pyyaml' into whichever python3 is on PATH)"
    return 1
  fi
  local _keys
  if ! _keys="$("$_py" - "$subs_path" <<'PY'
import sys, yaml
try:
    with open(sys.argv[1]) as f:
        data = yaml.safe_load(f) or {}
except Exception as e:
    sys.exit(f"{sys.argv[1]}: could not be read ({type(e).__name__}: {e})")
subs = data.get('substitutions') if isinstance(data, dict) else None
if subs is None:
    sys.stderr.write("  ⚠ substitutions: top-level 'substitutions:' mapping missing or empty\n")
    sys.exit(0)
if not isinstance(subs, dict):
    sys.stderr.write("  ⚠ substitutions: 'substitutions' must be a mapping\n")
    sys.exit(0)
for k, v in subs.items():
    if not isinstance(k, str):
        sys.stderr.write("  ⚠ substitutions: skipping non-string key %r\n" % (k,))
        continue
    if not isinstance(v, str):
        sys.stderr.write("  ⚠ substitutions: skipping non-string value for %r: %r\n" % (k, v))
        continue
    if '\n' in v:
        sys.stderr.write("  ⚠ substitutions: skipping multi-line value for %r\n" % (k,))
        continue
    print(k)
PY
  )"; then
    err "substitutions: failed to parse $SYSOP_SUBSTITUTIONS_FILE (see python error above)"
    return 1
  fi
  local _k
  while IFS= read -r _k; do
    [[ -z "$_k" ]] && continue
    SUBSTITUTION_KEYS_LIST+=("$_k")
    SUBSTITUTION_USAGE_COUNT["$_k"]=0
  done <<< "$_keys"
}

# Phase 25 (BeanRider ISSUE-0026): apply the substitution map to a concat-style
# destination. Called from concat_files AFTER the upstream body is written and
# BEFORE the suffix file is appended/merged — so the substitution effect is
# bounded to upstream-shipped placeholder text. The consumer's suffix file
# content is taken byte-faithfully (consumers author concrete paths in their
# suffix; if they want a token substituted there, they substitute it themselves).
# Uses .count() + .replace() (literal string replacement, not regex) so
# placeholder vocabulary that includes special characters is handled correctly.
#
# Phase 55 (BeanRider ISSUE-0041): scoped to `paths:` values in checks.yml
# only. The substitution's purpose is routing nonexistent-directory checks to
# a sentinel (e.g. `__disabled_no_op__`) so run_checks skips them — a paths
# concern. Applying the same byte-substitution to the markdown maps rewrote
# section headers into junk (`## __disabled_no_op__/*.py — Auth`); upstream
# placeholder tokens in convention_map.md / security_map.md are accurate
# documentation and stay verbatim. Substitution is line-scoped (inline
# `paths: [...]` and block-form `paths:` items) rather than a YAML round-trip
# so comments in the assembled body survive (same posture as the ISSUE-0042
# merge fix below).
apply_substitutions() {
  local dst="$1"
  case "$dst" in
    */checks.yml) ;;
    *) return 0 ;;
  esac
  local subs_path="$TARGET/$SYSOP_SUBSTITUTIONS_FILE"
  [[ ! -f "$subs_path" ]] && return 0
  _load_substitution_keys || return 1
  [[ "${#SUBSTITUTION_KEYS_LIST[@]}" -eq 0 ]] && return 0
  local _py
  if ! _py="$(pick_python_with_yaml)"; then
    return 1
  fi
  local _counts
  if ! _counts="$("$_py" - "$subs_path" "$dst" <<'PY'
import os, re, sys, tempfile, yaml
subs_path, dst_path = sys.argv[1], sys.argv[2]
try:
    with open(subs_path) as f:
        data = yaml.safe_load(f) or {}
except Exception as e:
    sys.exit(f"{subs_path}: could not be read ({type(e).__name__}: {e})")
subs = data.get('substitutions') if isinstance(data, dict) else None
if not isinstance(subs, dict):
    sys.exit(0)
pairs = [(k, v) for k, v in subs.items()
         if isinstance(k, str) and isinstance(v, str) and '\n' not in v]
if not pairs:
    sys.exit(0)
try:
    with open(dst_path) as f:
        lines = f.readlines()
except (OSError, UnicodeDecodeError) as e:
    sys.exit(f"{dst_path}: could not be read ({type(e).__name__}: {e})")
PATHS_KEY = re.compile(r'^(\s*)paths:(\s*)(\S.*)?$')
counts = {}
out = []
in_paths_block = False
block_indent = 0
for line in lines:
    substitute = False
    m = PATHS_KEY.match(line)
    if m:
        if m.group(3):              # inline flow form: paths: ["..."]
            substitute = True
            in_paths_block = False
        else:                       # block form: paths:\n  - "..."
            in_paths_block = True
            block_indent = len(m.group(1))
    elif in_paths_block:
        stripped = line.strip()
        indent = len(line) - len(line.lstrip())
        if stripped.startswith('-') and indent > block_indent:
            substitute = True
        elif stripped:              # dedent or a sibling key: block over
            in_paths_block = False
    if substitute:
        for k, v in pairs:
            n = line.count(k)
            if n:
                line = line.replace(k, v)
                counts[k] = counts.get(k, 0) + n
    out.append(line)
if counts:
    d = os.path.dirname(os.path.abspath(dst_path))
    fd, tmp = tempfile.mkstemp(dir=d, prefix='.wf-subst.')
    try:
        with os.fdopen(fd, 'w') as f:
            f.writelines(out)
        os.replace(tmp, dst_path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
for k, n in counts.items():
    print("%s\t%d" % (k, n))
PY
  )"; then
    err "substitutions: failed to apply to $(rel "$dst") (see python error above)"
    return 1
  fi
  local _total=0
  local _k _n
  while IFS=$'\t' read -r _k _n; do
    [[ -z "$_k" ]] && continue
    SUBSTITUTION_USAGE_COUNT["$_k"]=$(( ${SUBSTITUTION_USAGE_COUNT["$_k"]:-0} + _n ))
    _total=$(( _total + _n ))
  done <<< "$_counts"
  if [[ "$_total" -gt 0 ]]; then
    note "substitute: $_total token replacement(s) in $(rel "$dst") (from $SYSOP_SUBSTITUTIONS_FILE)"
  fi
}

# Phase 25 (BeanRider ISSUE-0026): post-install report of substitution keys
# that didn't match any `paths:` value in the regenerated checks.yml (Phase 55
# narrowed the substitution scope — see apply_substitutions). Likely typos
# (e.g., `<api modules>` for `<api module>`) or stale entries from a layout
# change.
# Real-run only — apply_substitutions is gated behind concat_files' dry-run
# early-return, so in dry-run SUBSTITUTION_USAGE_COUNT stays at 0 for every
# key and would produce false-positive "all stale" output. Real-run output
# (visible to the agent before they commit the absorption) is the correct
# place for this signal.
report_stale_substitutions() {
  [[ "$DRY_RUN" -eq 1 ]] && return 0
  local subs_path="$TARGET/$SYSOP_SUBSTITUTIONS_FILE"
  [[ ! -f "$subs_path" ]] && return 0
  _load_substitution_keys || return 0
  [[ "${#SUBSTITUTION_KEYS_LIST[@]}" -eq 0 ]] && return 0
  local _stale=()
  local _k
  for _k in "${SUBSTITUTION_KEYS_LIST[@]}"; do
    if [[ "${SUBSTITUTION_USAGE_COUNT[$_k]:-0}" -eq 0 ]]; then
      _stale+=("$_k")
    fi
  done
  [[ "${#_stale[@]}" -eq 0 ]] && return 0
  say ""
  say "── stale substitutions (Phase 25 / BeanRider ISSUE-0026 safety check) ──"
  say ""
  say "  The following keys in $SYSOP_SUBSTITUTIONS_FILE did not match any"
  say "  paths: value in the regenerated .claude/checks.yml. Substitution is"
  say "  scoped to checks.yml paths: lines (Phase 55 / ISSUE-0041 — markdown"
  say "  maps are never substituted). Likely typos, stale entries from a"
  say "  layout change, or keys that only ever matched markdown prose:"
  say ""
  for _k in "${_stale[@]}"; do
    say "    $_k"
  done
  say ""
  say "  Fix: remove stale keys or correct typos. Compare against placeholder"
  say "  tokens actually present in upstream paths: values with:"
  say "    grep -E '^\\s*paths:' .claude/checks.yml | grep -oE '<[a-z][a-z _-]+>' | sort -u"
}

# Concatenate a list of source files into one destination, prepending an optional
# header to the dest and (for fragments after the first) stripping leading
# comment/blank lines up to and including the first non-comment YAML key.
#
# Strip a YAML file's leader — everything from the start through (and
# including) the first non-comment, non-blank top-level `<key>:` line (matches
# `checks:`) — and emit the remainder on stdout. Used for pack fragments after
# the first and for `*.project.yml` suffix appends.
strip_yaml_leader() {
  awk '
    BEGIN { stripping = 1 }
    stripping && /^[[:space:]]*$/  { next }
    stripping && /^[[:space:]]*#/  { next }
    stripping && /^[A-Za-z_][A-Za-z0-9_-]*:[[:space:]]*$/ { stripping = 0; next }
    { print }
  ' "$1"
}

# Usage: concat_files <dst> <strip_yaml_header_after_first:0|1> <src1> [src2 ...]
concat_files() {
  local dst="$1" strip_yaml_header="$2"
  shift 2
  ensure_dir "$(dirname "$dst")"

  local rels=""
  local s
  for s in "$@"; do rels+=" $(rel "$s")"; done
  note "concat: $rels → $(rel "$dst")"
  record_managed_path "$dst"

  # Phase 24a: announce would-be suffix append in dry-run too, so the plan
  # reflects every actual effect. Lookup-only — never reads the file.
  # Phase 25: also announce would-be substitution when the substitutions file
  # exists. Doesn't pre-resolve match counts (the upstream body isn't written
  # in dry-run), just signals that substitution will fire.
  if [[ "$DRY_RUN" -eq 1 ]]; then
    local _dst_rel="${dst#"$TARGET"/}"
    # Phase 55 (ISSUE-0041): substitution only fires for checks.yml paths.
    if [[ -f "$TARGET/$SYSOP_SUBSTITUTIONS_FILE" ]] && [[ "$_dst_rel" == */checks.yml ]]; then
      note "would substitute: tokens from $SYSOP_SUBSTITUTIONS_FILE in $(rel "$dst") paths: values"
    fi
    local _suffix_rel="${SYSOP_PROJECT_SUFFIXES[$_dst_rel]:-}"
    if [[ -n "$_suffix_rel" ]] && [[ -f "$TARGET/$_suffix_rel" ]]; then
      case "$_dst_rel" in
        */checks.yml) note "would merge: $_suffix_rel → $(rel "$dst") (by checks[*].id)" ;;
        *.md)         note "would append: $_suffix_rel → $(rel "$dst")" ;;
      esac
    fi
    return 0
  fi

  : > "$dst"
  local first=1
  for s in "$@"; do
    if [[ "$first" -eq 1 ]] || [[ "$strip_yaml_header" -eq 0 ]]; then
      cat "$s" >> "$dst"
    else
      strip_yaml_leader "$s" >> "$dst"
    fi
    printf '\n' >> "$dst"
    first=0
  done

  # Phase 25 (BeanRider ISSUE-0026): apply consumer-authored placeholder
  # substitutions to the upstream body. Runs AFTER concat (so all upstream +
  # pack content is in the dst) and BEFORE the suffix-file append (so the
  # consumer's suffix content stays byte-faithful). Hard-fails the concat on
  # malformed substitutions file or missing pyyaml — same posture as the
  # checks.project.yml merge below.
  apply_substitutions "$dst" || return 1

  # Phase 24a (BeanRider ISSUE-0023): append consumer-authored `*.project.<ext>`
  # suffix file when present. Lookup by target-relative dst; markdown targets
  # text-append with a blank-line separator, checks.yml merges by checks[*].id.
  # The suffix file is never written by the installer and is never tracked in
  # MANAGED_PATHS — `--update` is incapable of touching it.
  local dst_rel="${dst#"$TARGET"/}"
  local suffix_rel="${SYSOP_PROJECT_SUFFIXES[$dst_rel]:-}"
  if [[ -n "$suffix_rel" ]] && [[ -f "$TARGET/$suffix_rel" ]]; then
    case "$dst_rel" in
      */checks.yml)
        # YAML-aware merge by checks[*].id. Common case (no id-collision) is a
        # header-strip + text-append — preserves comments and formatting in
        # both files so the post-update diff stays signal-only. Collision case
        # falls back to a structural round-trip via pyyaml that substitutes
        # the colliding entries and emits per-collision warn lines (consumer
        # wins; the round-trip loses upstream comments by necessity — the
        # warn line surfaces this).
        local _py
        if ! _py="$(pick_python_with_yaml)"; then
          err "concat: cannot merge $suffix_rel — no python3 with pyyaml available"
          err "  tried: $TARGET/.venv/bin/python3, $TARGET/venv/bin/python3, python3"
          err "  fix:   python3 -m venv .venv && .venv/bin/pip install pyyaml"
          err "         (or 'pip install pyyaml' into whichever python3 is on PATH)"
          return 1
        fi
        # Pre-scan ids; collisions print one id per line to stdout.
        local _collisions
        if ! _collisions="$("$_py" - "$dst" "$TARGET/$suffix_rel" <<'PY'
import sys, yaml
base_path, proj_path = sys.argv[1], sys.argv[2]
def load(p):
    try:
        with open(p) as f: return yaml.safe_load(f) or {}
    except Exception as e:
        sys.exit(f"{p}: could not be read ({type(e).__name__}: {e})")
base, proj = load(base_path), load(proj_path)
base_ids = {c['id'] for c in (base.get('checks') or []) if isinstance(c, dict) and 'id' in c}
seen_in_proj, dupes = set(), []
for c in (proj.get('checks') or []):
    if not isinstance(c, dict) or 'id' not in c:
        sys.stderr.write("  ⚠ skip: project check missing 'id' field: %r\n" % (c,))
        continue
    cid = c['id']
    if cid in seen_in_proj:
        sys.stderr.write("  ⚠ duplicate id in project file: %s (last wins)\n" % cid)
    seen_in_proj.add(cid)
    if cid in base_ids:
        print(cid)
PY
        )"; then
          err "concat: pre-scan of $suffix_rel failed (see python error above)"
          return 1
        fi

        if [[ -z "$_collisions" ]]; then
          # No id-collision: header-strip the suffix file (drop leading
          # comments / blanks and the `checks:` line itself) and text-append.
          # Both files' comments survive.
          strip_yaml_leader "$TARGET/$suffix_rel" >> "$dst"
          note "append: $suffix_rel → $(rel "$dst") (text-append; no id-collision)"
        else
          # Collision(s): Phase 55 (BeanRider ISSUE-0042) text-level merge.
          # Remove the colliding entries from the upstream-assembled body,
          # then header-strip + text-append the whole project file — exactly
          # the no-collision path. Comments in BOTH files survive byte-
          # faithfully; the structural pyyaml round-trip this replaces dropped
          # every comment in the project file (including the `# OVERRIDE
          # (...):` annotations the overrides exist to explain) on every
          # update cycle. Trade-off: overridden entries live at their
          # project-file position (end of the merged file), not the upstream
          # position. The structural merge survives below as a fallback for
          # upstream bodies the line-based removal can't confidently parse.
          local _cid
          while IFS= read -r _cid; do
            [[ -z "$_cid" ]] && continue
            note "⚠ id-collision: $_cid (consumer overrides upstream)"
          done <<< "$_collisions"
          if _SYSOP_COLLISIONS="$_collisions" "$_py" - "$dst" <<'PY'
import os, re, sys, tempfile, yaml
dst_path = sys.argv[1]
target = {c.strip() for c in os.environ.get('_SYSOP_COLLISIONS', '').splitlines() if c.strip()}
try:
    with open(dst_path) as f:
        lines = f.readlines()
except (OSError, UnicodeDecodeError) as e:
    sys.exit(f"{dst_path}: could not be read ({type(e).__name__}: {e})")

# Locate top-level `checks:` sequence entries by their dash lines (minimum
# dash indent in the file) and the `id:` each block declares. Exit 3 — the
# "fall back to structural merge" signal — whenever the parse is anything
# short of fully confident.
ENTRY_START = re.compile(r'^(\s*)- ')
ID_LINE = re.compile(r'''^\s*(?:- )?id:\s*["']?([^"'\s#]+)''')
dash_lines = [(i, len(m.group(1))) for i, m in
              ((i, ENTRY_START.match(l)) for i, l in enumerate(lines)) if m]
if not dash_lines:
    sys.exit(3)
min_indent = min(ind for _, ind in dash_lines)
entry_starts = [i for i, ind in dash_lines if ind == min_indent]
blocks = []
for n, si in enumerate(entry_starts):
    end = entry_starts[n + 1] if n + 1 < len(entry_starts) else len(lines)
    for j in range(si + 1, end):
        # A dedented top-level key after the sequence ends the block early.
        if re.match(r'^[A-Za-z_]', lines[j]):
            end = j
            break
    # Trim trailing blank + comment lines off the block so a section-header
    # comment introducing the NEXT entry survives this entry's removal.
    while end > si + 1 and (lines[end - 1].strip() == ''
                            or lines[end - 1].lstrip().startswith('#')):
        end -= 1
    bid = None
    for j in range(si, end):
        m = ID_LINE.match(lines[j])
        if m:
            bid = m.group(1)
            break
    blocks.append((si, end, bid))

found = {bid for _, _, bid in blocks if bid in target}
if found != target:
    sys.exit(3)
remove = [(s, e) for s, e, bid in blocks if bid in target]
keep = [l for i, l in enumerate(lines) if not any(s <= i < e for s, e in remove)]
new_text = ''.join(keep)
# Validate the removal before committing it: the body must still parse and
# must no longer contain any colliding id.
try:
    parsed = yaml.safe_load(new_text) or {}
    ids = {c.get('id') for c in (parsed.get('checks') or []) if isinstance(c, dict)}
except Exception:  # not only YAMLError: `2026-09-31` raises ValueError (Q-621)
    sys.exit(3)
if target & ids:
    sys.exit(3)
d = os.path.dirname(os.path.abspath(dst_path))
fd, tmp = tempfile.mkstemp(dir=d, prefix='.wf-merge.')
try:
    with os.fdopen(fd, 'w') as f:
        f.write(new_text)
    os.replace(tmp, dst_path)
except BaseException:
    if os.path.exists(tmp):
        os.unlink(tmp)
    raise
PY
          then
            strip_yaml_leader "$TARGET/$suffix_rel" >> "$dst"
            note "merge: $suffix_rel → $(rel "$dst") (text-level by checks[*].id; comments preserved; overridden entries take the project-file position)"
          else
            # Fallback: structural round-trip merge. Comments in both files
            # are lost; the consumer was warned per colliding id above.
            note "⚠ text-level merge could not confidently parse $(rel "$dst") — falling back to structural merge (comments will be lost)"
            if ! "$_py" - "$dst" "$TARGET/$suffix_rel" <<'PY'
import sys, yaml
base_path, proj_path = sys.argv[1], sys.argv[2]
def load(p):
    try:
        with open(p) as f: return yaml.safe_load(f) or {}
    except Exception as e:
        sys.exit(f"{p}: could not be read ({type(e).__name__}: {e})")
base, proj = load(base_path), load(proj_path)
base_checks = [c for c in (base.get('checks') or []) if isinstance(c, dict)]
base_index = {c['id']: i for i, c in enumerate(base_checks) if 'id' in c}
for c in (proj.get('checks') or []):
    if not isinstance(c, dict) or 'id' not in c:
        continue
    cid = c['id']
    if cid in base_index:
        base_checks[base_index[cid]] = c
    else:
        base_index[cid] = len(base_checks)
        base_checks.append(c)
base['checks'] = base_checks
with open(base_path, 'w') as f:
    yaml.safe_dump(base, f, sort_keys=False, default_flow_style=False, allow_unicode=True, width=120)
PY
            then
              err "concat: failed to merge $suffix_rel into $(rel "$dst") (see python error above)"
              return 1
            fi
            note "merge: $suffix_rel → $(rel "$dst") (structural; comments lost on collision)"
          fi
        fi
        ;;
      *.md)
        # Plain text-append with a blank-line separator. Malformed markdown in
        # the suffix file is the consumer's responsibility — append is byte-faithful.
        { printf '\n'; cat "$TARGET/$suffix_rel"; } >> "$dst"
        note "append: $suffix_rel → $(rel "$dst")"
        ;;
    esac
  fi
}

# ─── build install plan + execute ────────────────────────────
PLAN_SUMMARY=()

record() { PLAN_SUMMARY+=("$1"); }

install_workflow_docs() {
  hdr "workflow docs"
  copy_file "$REPO_ROOT/core/companion/docs/WORKFLOW.md"       "$TARGET/sysop/docs/WORKFLOW.md"
  copy_file "$REPO_ROOT/core/companion/docs/WORKFLOW_GUIDE.md" "$TARGET/sysop/docs/WORKFLOW_GUIDE.md"
  record "workflow docs: sysop/docs/WORKFLOW.md, sysop/docs/WORKFLOW_GUIDE.md"
}

# Copy one skill directory into the target, subdirectories included (Phase 383,
# `Q-409` P0). This used to copy only a skill's top-level files, so a split skill's
# `steps/` never reached a consumer and nothing reported it. Same filters as before at
# every depth: the glob skips dotfiles, `__pycache__/` is skipped, and a symlinked
# directory is not followed. $3 is the skill name at the top level and empty below
# it, so loop mode filters `_shared/`'s own entries, file stems and directory names
# alike, against LOOP_EXCLUDE_SHARED.
_install_skill_tree() {  # $1=source dir  $2=destination dir  $3=skill name (top level only)
  local src="$1" dst="$2" top="$3" f b stem
  for f in "$src"/*; do
    b="$(basename "$f")"
    stem="${b%.md}"
    if [[ -d "$f" ]]; then
      [[ -L "$f" || "$b" == "__pycache__" ]] && continue
    elif [[ ! -f "$f" ]]; then
      continue
    fi
    if [[ "$INSTALL_MODE" == "loop" && "$top" == "_shared" ]] \
       && _loop_excludes "$stem" "$LOOP_EXCLUDE_SHARED"; then
      continue
    fi
    if [[ -d "$f" ]]; then
      _install_skill_tree "$f" "$dst/$b" ""
    else
      copy_file "$f" "$dst/$b"
    fi
  done
  return 0
}

install_skills() {
  hdr "skills"
  local src="$REPO_ROOT/core/skills"
  local dst="$TARGET/.claude/skills"
  if [[ ! -d "$src" ]]; then return 0; fi
  ensure_dir "$dst"
  local skill_count=0
  local d
  for d in "$src"/*/; do
    [[ -d "$d" ]] || continue
    local name; name="$(basename "$d")"
    # Loop mode: ship only the convention-loop skills (+ _shared, partial-filtered).
    if [[ "$INSTALL_MODE" == "loop" ]] && _loop_excludes "$name" "$LOOP_EXCLUDE_SKILLS"; then
      continue
    fi
    _install_skill_tree "${d%/}" "$dst/$name" "$name"
    skill_count=$((skill_count + 1))
  done
  local _mode_note=""; [[ "$INSTALL_MODE" == "loop" ]] && _mode_note=" (loop mode: lifecycle skills excluded)"
  record "skills: $skill_count skill dir(s) copied to .claude/skills/$_mode_note"
}

# ─── Phase 142: Codex-native skill links ───
# Design doc: tools/CODEX_INTEGRATION_SPEC.md — maintainer-side, not in the public tree.
# Identity of a link is its RAW target string, never the bytes it resolves to: a
# *different* link is consumer data even when it happens to resolve to the same
# skill. Every comparison below reads `readlink` output, never the file content.
_codex_link_want() { printf '../../.claude/skills/%s' "$1"; }
_codex_link_rel()  { printf '.agents/skills/%s' "$1"; }

_codex_lifecycle_active() {
  [[ "$CODEX_LINKS" -eq 1 && "$CODEX_LIFECYCLE" -eq 1 && "$INSTALL_MODE" == full ]]
}

_codex_link_selection() {
  printf '%s\n' "${CODEX_SKILLS[@]}"
  if _codex_lifecycle_active; then
    printf '%s\n' "${CODEX_LIFECYCLE_SKILLS[@]}"
  fi
}

# A re-adopt preserves the choice carried by the old lock, like the review links.
# --codex-lifecycle given this run also turns the review links on, since its skills
# register beside them; a --no-codex-links on the same run wins and leaves both off.
# Recovery from a lifecycle link also restores the review links if neither the
# command line nor the lock supplied a links choice.
_load_codex_lifecycle_choice() {
  local links_choice="$1"
  if [[ "$CODEX_LIFECYCLE_PROVIDED" -eq 0 ]]; then
    local choice name
    choice="$(lock_field codex_lifecycle)"
    case "$choice" in
      True) CODEX_LIFECYCLE=1 ;;
      "") for name in "${CODEX_LIFECYCLE_SKILLS[@]}"; do
            if _codex_link_is_ours "$(_codex_link_rel "$name")"; then
              CODEX_LIFECYCLE=1
              if [[ "$CODEX_LINKS" -eq 1 ]]; then
                note "a Sysop lifecycle link is present, so the lifecycle stays on"
              elif [[ "$CODEX_LINKS_PROVIDED" -eq 0 && "$links_choice" != False && "$links_choice" != false ]]; then
                CODEX_LINKS=1
                note "a Sysop lifecycle link is present; turning on the review links too"
              fi
              break
            fi
          done ;;
    esac
  fi
  if [[ "$CODEX_LIFECYCLE_PROVIDED" -eq 1 && "$CODEX_LIFECYCLE" -eq 1 && "$CODEX_LINKS_PROVIDED" -eq 0 ]]; then
    CODEX_LINKS=1
  fi
  if [[ "$CODEX_LIFECYCLE" -eq 1 && "$CODEX_LINKS" -eq 0 ]]; then
    note "the Codex lifecycle is recorded but its links are off"
  fi
}

# Check both physical parents, even when one is a valid consumer symlink.
_codex_link_parents_inside() {
  local parent physical
  for parent in .agents .agents/skills; do
    [[ -e "$TARGET/$parent" || -L "$TARGET/$parent" ]] || continue
    physical="$(cd -P -- "$TARGET/$parent" 2>/dev/null && pwd)" || return 1
    [[ "$physical" == "$TARGET"/* ]] || return 1
  done
}

# 0 = the entry at <target>/$1 is exactly Sysop's link. Non-zero for absent,
# foreign symlink, file, or directory.
_codex_link_is_ours() {
  local relp="$1" name want
  name="${relp#.agents/skills/}"
  want="$(_codex_link_want "$name")"
  _codex_link_parents_inside || return 1
  [[ -L "$TARGET/$relp" ]] || return 1
  # Keep trailing newlines in a consumer's target through command substitution.
  [[ "$(readlink -n "$TARGET/$relp" 2>/dev/null && printf .)" == "$want." ]]
}

# Sweep guard for the .agents/ namespace. Returns 0 ("leave it alone") for
# everything there EXCEPT one case: a depth-1 `.agents/skills/<name>` entry that
# is still exactly Sysop's link, which returns 1 and sweeps normally (including
# a BROKEN link carrying our raw target — its skill was retired upstream).
#
# Default-deny is load-bearing, not caution. The sweep resolves its candidate
# with `-e`, which follows symlinks, and removes with `rm -f` — so a lock entry
# naming a path THROUGH one of our links (`.agents/skills/codebase-review/
# SKILL.md`) would delete the real skill body out of `.claude/skills/`. Only a
# hand-edited or corrupted lock produces such an entry, which is exactly the
# threat model the sibling consumer-path guard in the sweep exists for.
_codex_link_not_ours() {
  local relp="$1" name
  # Outside .agents/ entirely — not our namespace, normal sweep rules apply.
  [[ "$relp" == .agents/* ]] || return 1
  # Antigravity-managed files under .agents/ — sweep only when the file holds
  # exclusively Sysop's exact default entry.
  if [[ "$relp" == ".agents/skills.json" ]]; then
    _agy_skills_json_is_ours_only && return 1
    return 0
  fi
  if [[ "$relp" == ".agents/hooks.json" ]]; then
    _agy_hooks_json_is_ours_only && return 1
    return 0
  fi
  name="${relp#.agents/skills/}"
  # Anything that is not exactly a depth-1 .agents/skills/<name> entry — a path
  # through a link, `.agents/skills` itself, `.agents/anything-else` — is not
  # ours to delete.
  [[ "$relp" == ".agents/skills/$name" ]] || return 0
  [[ -n "$name" && "$name" != */* ]] || return 0
  _codex_link_is_ours "$relp" && return 1
  return 0
}

# Create (or verify) one relative skill link. NEVER exits under DRY_RUN — it runs
# inside cmd_adopt's managed-paths computation and _ns_precompute_and_derive's
# `run_install_pipeline >/dev/null 2>&1`, where a bash `exit` kills --update with
# zero output (the `|| true` catches a non-zero return, not an exit).
ensure_relative_symlink() {
  local name="$1"
  local relp; relp="$(_codex_link_rel "$name")"
  local dst="$TARGET/$relp"
  local want; want="$(_codex_link_want "$name")"

  # 1. DRY_RUN (--dry-run, adopt's compute pass, the migration precompute):
  #    classify + record only — no creation, no verification, no error.
  if [[ "$DRY_RUN" -eq 1 ]]; then
    if _codex_link_is_ours "$relp"; then
      note "link: $relp → $want (unchanged)"
      record_managed_path "$dst"
    elif [[ -L "$dst" || -e "$dst" ]]; then
      # Consumer-owned. Deliberately NOT recorded: a path Sysop doesn't own must
      # never enter managed_paths, where a later sweep would put consumer data in
      # the deletion blast radius. This is what makes `--adopt` of a genuine
      # Codex user safe — adopt records reality and moves on, and the collision
      # surfaces as a hard error the next time emission actually runs.
      note "⚠ $relp is not Sysop's link — leaving it unmanaged"
    else
      note "link: $relp → $want (capability probed at apply time)"
      record_managed_path "$dst"
    fi
    return 0
  fi

  # 3. Already ours → unchanged, but still recorded: the lock must stay accurate
  #    on re-install, and this is what makes a --force full re-apply a genuine
  #    no-op rather than a delete/recreate (inode churn).
  if _codex_link_is_ours "$relp"; then
    note "link: $relp → $want (unchanged)"
    record_managed_path "$dst"
    return 0
  fi

  # 4. Anything else present → defense in depth only. preflight_codex_links owns
  #    this failure and has already fired in every normal flow; reaching here
  #    means a direct/scripted call that bypassed it.
  if [[ -L "$dst" || -e "$dst" ]]; then
    err "Refusing to replace $relp — it is not Sysop's link."
    err "  Move it aside, or re-run with --no-codex-links."
    exit 1
  fi

  # Probe said this filesystem can't do relative dir symlinks. Nothing to create;
  # nothing recorded (there is no path to manage).
  if [[ "$CODEX_LINKS_CREATE_DISABLED" -eq 1 ]]; then
    return 0
  fi

  # 2. Absent → create. Both writes carry a guided error rather than letting
  #    `set -e` abort the pipeline on a bare mkdir/ln failure — preflight (a0)
  #    catches the reachable causes, so this is the unreachable-cause net
  #    (a race, an exotic mount) and it must still say what to do.
  note "link: $relp → $want"
  if ! mkdir -p "$(dirname "$dst")" 2>/dev/null; then
    err "Could not create $(dirname "$relp")/ for the Codex skill links."
    err "  Re-run with --no-codex-links to install without them."
    exit 1
  fi
  if ! ln -s "$want" "$dst" 2>/dev/null; then
    err "Could not create the symlink $relp."
    err "  Re-run with --no-codex-links to install without them."
    exit 1
  fi

  # 5. Post-write verify — the one chance to catch a filesystem that passed the
  #    probe but lies about real links. Reading SKILL.md THROUGH the link is the
  #    assertion that matters: it proves traversal, not just the entry.
  if ! _codex_link_is_ours "$relp" || [[ ! -r "$dst/SKILL.md" ]]; then
    err "Codex link verification failed for $relp."
    err "  The link was created but does not resolve to a readable"
    err "  .claude/skills/$name/SKILL.md. Re-run with --no-codex-links to skip."
    exit 1
  fi
  record_managed_path "$dst"
}

install_codex_links() {
  local name relp unlisted why explicit_opt_out=0
  # With a readable lock, an exact link outside managed_paths belongs to
  # the consumer unless this run explicitly disables either set of links.
  if ! _codex_lifecycle_active; then
    if [[ ( "$CODEX_LIFECYCLE_PROVIDED" -eq 1 && "$CODEX_LIFECYCLE" -eq 0 ) ||
          ( "$CODEX_LINKS_PROVIDED" -eq 1 && "$CODEX_LINKS" -eq 0 ) ]]; then
      explicit_opt_out=1
    fi
    if [[ "$CODEX_LIFECYCLE" -eq 1 && "$CODEX_LINKS" -eq 1 ]]; then
      why="Codex lifecycle suspended in loop mode"
    else
      why="Codex lifecycle off"
    fi
    for name in "${CODEX_LIFECYCLE_SKILLS[@]}"; do
      relp="$(_codex_link_rel "$name")"
      _codex_link_is_ours "$relp" || continue
      if [[ "$explicit_opt_out" -eq 0 ]]; then
        if [[ -z "${unlisted+x}" ]]; then
          unlisted="$(lock_field --unlisted managed_paths "${CODEX_LIFECYCLE_SKILLS[@]/#/.agents/skills/}")" || exit "$?"
        fi
        [[ $'\n'"$unlisted"$'\n' != *$'\n'"$relp"$'\n'* ]] || continue
      fi
      if [[ "$ADOPT_MODE" -eq 1 ]]; then
        record_managed_path "$TARGET/$relp"
      elif [[ "$DRY_RUN" -eq 0 ]]; then
        note "remove: $relp ($why)"
        git -C "$TARGET" rm -f --quiet -- "$relp" 2>/dev/null || rm -f -- "$TARGET/$relp"
      fi
    done
  fi
  if [[ "$CODEX_LINKS" -eq 0 ]]; then
    # Opt-out on a tree that still carries the links. Under --update the
    # obsolete-path sweep owns this (it has the old lock to diff against), but a
    # plain re-install never reaches the sweep — so without this the links would
    # sit on disk forever, dropped from managed_paths yet still registering with
    # Codex: exactly the state the consumer opted out of, now unmanaged.
    # Guarded by raw target, so only ever our own link is removed.
    # --adopt removes nothing: it keeps Sysop's own links in the lock, so the next
    # --update's sweep removes them rather than leaving them unmanaged.
    if [[ "$ADOPT_MODE" -eq 1 ]]; then
      local _an
      for _an in "${CODEX_SKILLS[@]}"; do
        _codex_link_is_ours "$(_codex_link_rel "$_an")" \
          && record_managed_path "$TARGET/$(_codex_link_rel "$_an")"
      done
      return 0
    fi
    if [[ "$DRY_RUN" -eq 0 ]] && [[ "$UPDATE_MODE" -eq 0 ]]; then
      local _n _relp _removed=0
      for _n in "${CODEX_SKILLS[@]}"; do
        _relp="$(_codex_link_rel "$_n")"
        _codex_link_is_ours "$_relp" || continue
        (( _removed == 0 )) && hdr "codex skill links"
        _removed=1
        note "remove: $_relp (codex links disabled)"
        git -C "$TARGET" rm -f --quiet -- "$_relp" 2>/dev/null || rm -f -- "$TARGET/$_relp"
      done
      (( _removed == 1 )) && record "Codex: native skill links removed (--no-codex-links)"
    fi
    return 0
  fi
  hdr "codex skill links"
  if [[ "$CODEX_LIFECYCLE" -eq 1 && "$INSTALL_MODE" == loop ]]; then
    note "Codex lifecycle links are suspended in loop mode; the lock keeps your choice."
  fi
  local count=0
  while IFS= read -r name; do
    ensure_relative_symlink "$name"
    count=$((count + 1))
  done < <(_codex_link_selection)
  if [[ "$DRY_RUN" -eq 0 ]] && [[ "$CODEX_LINKS_CREATE_DISABLED" -eq 1 ]]; then
    record "Codex: skipped (no symlink support — see docs/install-and-update.md § Codex)"
  elif [[ "$DRY_RUN" -eq 1 ]]; then
    # The house dry-run annotation: the capability probe is apply-time, so this
    # is a plan, not an outcome — new links may still be skipped at apply time.
    record "Codex: $count native skill links (.agents/skills/) (planned; probed at apply time)"
  else
    record "Codex: $count native skill links (.agents/skills/)"
  fi
}

# Pinned in main() immediately after the T7 guard and strictly BEFORE the
# Phase-128 migration block — which puts it ahead of _ns_precompute_and_derive's
# hidden DRY_RUN pipeline run, the pre-update snapshot commit, the namespace tree
# moves, and the runtime-dir migration: i.e. before EVERY target mutation, in
# both fresh and update mode. Deliberately NOT --force-gated (house precedent:
# T7's genuine collision has no --force bypass; the adjacent snapshot/divergence
# steps are FORCE-gated and must not be pattern-matched here).
preflight_codex_links() {
  [[ "$CODEX_LINKS" -eq 1 ]] || return 0
  local name relp

  # (a0) Parent-component check. The leaf checks in (a) cannot see a consumer
  # FILE at .agents, or an .agents/skills we can't write into. Left to (b) and
  # the pipeline, both surface as a bare `mkdir`/`ln` failure that `set -e`
  # turns into a mid-pipeline abort — AFTER install_skills has written and,
  # under --update, after the pre-update snapshot commit: a half-applied target
  # with a stale lock. Refusing here costs nothing, and keeps the § 8.2d promise
  # ("a refused run leaves the tree byte-identical") true for parents too.
  local parent
  for parent in ".agents" ".agents/skills"; do
    [[ -e "$TARGET/$parent" || -L "$TARGET/$parent" ]] || continue
    if [[ ! -d "$TARGET/$parent" ]]; then
      err "$parent exists and is not a directory."
      err "  Sysop needs to create $parent/ to register its review skills with Codex."
      err "  Move your $parent aside, or re-run with --no-codex-links."
      exit 1
    fi
  done
  if ! _codex_link_parents_inside; then
    err ".agents or .agents/skills resolves outside the target. Move it or re-run with --no-codex-links."
    exit 1
  fi
  # Writability of the deepest existing ancestor — a read-only or 555 parent
  # is the other way `ln` dies mid-pipeline.
  local anchor="$TARGET"
  [[ -d "$TARGET/.agents" ]] && anchor="$TARGET/.agents"
  [[ -d "$TARGET/.agents/skills" ]] && anchor="$TARGET/.agents/skills"
  if [[ ! -w "$anchor" ]]; then
    err "$(rel "$anchor") is not writable, so the Codex skill links can't be created."
    err "  Fix its permissions, or re-run with --no-codex-links."
    exit 1
  fi

  # (a) Collision check — the SOLE owner of the collision hard-error, because
  # ensure_relative_symlink runs in three DRY_RUN contexts where an error would
  # be invisible or fatal. Read-only, so it runs under --dry-run too.
  #
  # Hard-fail rather than skip-with-a-warning is deliberate: a consumer-owned
  # .agents/skills/codebase-review means ordinary requests route to THEIR
  # workflow while a skipped install still claims Sysop is set up — the silent-
  # divergence shape the fan-out and pre-scan work exists to kill. The consumer
  # must acknowledge it, not discover it later.
  while IFS= read -r name; do
    relp="$(_codex_link_rel "$name")"
    _codex_link_is_ours "$relp" && continue          # already ours
    [[ -L "$TARGET/$relp" || -e "$TARGET/$relp" ]] || continue   # absent
    err "$relp already exists and isn't Sysop's link."
    err "  Sysop registers this skill for Codex by linking:"
    err "    $relp → $(_codex_link_want "$name")"
    err "  Leaving your entry in place would route ordinary Codex requests to it"
    err "  while this install reported success. Pick one:"
    err "    • move or rename your $relp, then re-run; or"
    err "    • re-run with --no-codex-links (recorded in the lock, so you only"
    err "      say it once — future sysop-update.sh runs honor it)."
    exit 1
  done < <(_codex_link_selection)

}

# (b) Capability probe. Split out of the preflight and called AFTER the plan is
# confirmed, because unlike the checks above this one WRITES (a throwaway dir
# inside the target — target-local on purpose, so it tests the consumer's own
# filesystem rather than /tmp's). A run the user declines at the Proceed? prompt
# must not have touched their repo. Apply-time only, and only when a link
# actually needs creating: if both entries already exist and are ours there is
# nothing to probe, and a probe failure must never be inferred for them.
probe_codex_link_capability() {
  [[ "$CODEX_LINKS" -eq 1 ]] || return 0
  [[ "$DRY_RUN" -eq 1 ]] && return 0
  local name need=0
  while IFS= read -r name; do
    _codex_link_is_ours "$(_codex_link_rel "$name")" || { need=1; break; }
  done < <(_codex_link_selection)
  (( need == 1 )) || return 0

  # Target-local so the probe tests the CONSUMER's filesystem (the WSL / /mnt/c /
  # exotic-mount case), not the temp dir's. Registered with the EXIT trap.
  if ! CODEX_PROBE_TMP="$(mktemp -d "$TARGET/.sysop-codex-probe.XXXXXX" 2>/dev/null)"; then
    CODEX_PROBE_TMP=""
    CODEX_LINKS_CREATE_DISABLED=1
  else
    local probe_ok=1
    mkdir -p "$CODEX_PROBE_TMP/real" 2>/dev/null || probe_ok=0
    # `touch`, not `: > path`: bash applies redirections left-to-right, so a
    # failing `>` reports to the real stderr before `2>/dev/null` takes effect.
    touch "$CODEX_PROBE_TMP/real/probe" 2>/dev/null || probe_ok=0
    # Bare `ln` on purpose (not /bin/ln): the probe must exercise whatever ln the
    # environment actually resolves, and the test suite substitutes a failing one.
    if (( probe_ok == 1 )); then
      if ! ln -s "./real" "$CODEX_PROBE_TMP/link" 2>/dev/null; then
        probe_ok=0
      elif [[ ! -L "$CODEX_PROBE_TMP/link" ]]; then
        probe_ok=0
      elif [[ "$(readlink "$CODEX_PROBE_TMP/link" 2>/dev/null || true)" != "./real" ]]; then
        probe_ok=0
      elif [[ ! -f "$CODEX_PROBE_TMP/link/probe" ]]; then
        probe_ok=0
      fi
    fi
    rm -rf "$CODEX_PROBE_TMP"
    CODEX_PROBE_TMP=""
    (( probe_ok == 1 )) || CODEX_LINKS_CREATE_DISABLED=1
  fi

  # Warn loudly and keep going. An optional garnish must not brick an install on
  # a filesystem that can't symlink — but it must never be silent either.
  if [[ "$CODEX_LINKS_CREATE_DISABLED" -eq 1 ]]; then
    hdr "⚠  Codex skill links skipped"
    note "this filesystem rejected a relative directory symlink, so the"
    note "  .agents/skills/ entries can't be created here."
    note "What is lost: native Codex discovery for the links that are missing."
    note "  The rest of the install is unaffected; Claude Code reads .claude/skills/ directly."
    if [[ "$ANTIGRAVITY" -eq 0 && ! -e "$TARGET/.agents" ]]; then
      note "Because .agents/ was NOT created, the documented install commit line's own"
      note "  'git add .agents/' fails harmlessly; keep .agents/ out of any combined 'git add'."
    fi
    note "Manual alternative: the AGENTS.md recipe in docs/install-and-update.md § Codex"
  fi
}

# ─── Google Antigravity CLI (`agy`) integration ───
# Bridges Sysop rules (`AGENTS.md`) and skill discovery (`.agents/skills.json`)
# for Antigravity without clobbering consumer-authored files or conflicting with
# Codex's `.agents/skills/*` links.
#
# Who owns the manifest is recorded, never inferred from its content: the lock's
# `antigravity_manifest` is `created` when Sysop wrote the file, `entry` when it
# added its entry to a file the consumer already had, and absent when it added
# nothing (the consumer already had a `.claude/skills` entry). A consumer's own
# `{}` or own copy of Sysop's entry is byte-identical to what Sysop writes, so
# content alone cannot tell the opt-out what it may delete or strip.

_agy_agents_md_is_ours() {
  local dst="$TARGET/AGENTS.md"
  [[ -f "$dst" && ! -L "$dst" ]] || return 1
  printf '%s\n@[CLAUDE.md](CLAUDE.md)\n' "$ANTIGRAVITY_AGENTS_MD_MARKER" | cmp -s - "$dst"
}

# 0 when `.agents` is absent (Sysop would create it here) or resolves inside the
# target; 1 when it resolves outside it through a symlink, or cannot be resolved.
_agy_agents_dir_inside() {
  [[ -e "$TARGET/.agents" || -L "$TARGET/.agents" ]] || return 0
  local phys tphys
  phys="$(cd -P -- "$TARGET/.agents" 2>/dev/null && pwd)" || return 1
  tphys="$(cd -P -- "$TARGET" && pwd)"
  [[ -n "$phys" && "$phys" == "$tphys"/* ]]
}

# 0 when the manifest is a regular file Sysop may write: not a symlink, and in an
# `.agents` that resolves inside the target.
_agy_skills_json_writable_here() {
  [[ ! -L "$TARGET/.agents/skills.json" ]] && _agy_agents_dir_inside
}

# 0 only for a file Sysop created that still holds exactly Sysop's entry.
_agy_skills_json_is_ours_only() {
  local dst="$TARGET/.agents/skills.json"
  [[ "$AGY_MANIFEST_PRIOR" == "created" ]] || return 1
  [[ -f "$dst" ]] && _agy_skills_json_writable_here || return 1
  python3 - "$dst" <<'AGYSKPY'
import json, sys
# RecursionError: nesting json.load cannot decode (about 1,000 deep on Python 3.9).
try:
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        data = json.load(f)
except (OSError, UnicodeDecodeError, ValueError, RecursionError):
    raise SystemExit(1)
expected = {"entries": [{"path": ".claude/skills", "exclude": ["_shared"]}]}
raise SystemExit(0 if data == expected else 1)
AGYSKPY
}

_agy_lifecycle_active() {
  [[ "$ANTIGRAVITY" -eq 1 && "$AGY_LIFECYCLE" -eq 1 && "$INSTALL_MODE" == full ]]
}

# 0 when `.agents/hooks.json` is a regular path Sysop may inspect/write: not a
# symlink, and in an `.agents` that resolves inside the target.
_agy_hooks_json_writable_here() {
  [[ ! -L "$TARGET/.agents/hooks.json" ]] && _agy_agents_dir_inside
}

# 0 when `.agents/hooks.json` is a JSON object defining any `sysop-lifecycle` key (exact or modified).
_agy_hooks_json_has_sysop_key() {
  local dst="$TARGET/.agents/hooks.json"
  [[ -f "$dst" ]] && _agy_hooks_json_writable_here || return 1
  python3 - "$dst" <<'AGYHKKEYPY'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        data = json.load(f)
except (OSError, UnicodeDecodeError, ValueError, RecursionError):
    raise SystemExit(1)
raise SystemExit(0 if isinstance(data, dict) and "sysop-lifecycle" in data else 1)
AGYHKKEYPY
}

# 0 when the user explicitly requested opting out of Antigravity lifecycle or Antigravity setup.
_agy_opt_out_requested() {
  [[ ( "$AGY_LIFECYCLE_PROVIDED" -eq 1 && "$AGY_LIFECYCLE" -eq 0 ) ||
     ( "$ANTIGRAVITY_PROVIDED" -eq 1 && "$ANTIGRAVITY" -eq 0 ) ]]
}

# 0 when `.agents/hooks.json` holds Sysop's exact `sysop-lifecycle` hook entry.
_agy_hooks_json_has_sysop_entry() {
  local dst="$TARGET/.agents/hooks.json"
  [[ -f "$dst" ]] && _agy_hooks_json_writable_here || return 1
  python3 - "$dst" <<'AGYHKHASPY'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        data = json.load(f)
except (OSError, UnicodeDecodeError, ValueError, RecursionError):
    raise SystemExit(1)
expected = {
    "SessionStart": [
        {
            "type": "command",
            "command": "python3 -B ../sysop/scripts/agy_hooks.py session-start",
            "timeout": 15,
        }
    ],
    "Stop": [
        {
            "type": "command",
            "command": "python3 -B ../sysop/scripts/agy_hooks.py stop",
            "timeout": 15,
        }
    ],
}
raise SystemExit(0 if isinstance(data, dict) and data.get("sysop-lifecycle") == expected else 1)
AGYHKHASPY
}

# 0 only when `.agents/hooks.json` holds exclusively Sysop's exact entry (regardless of lock state).
_agy_hooks_json_exact_only() {
  local dst="$TARGET/.agents/hooks.json"
  [[ -f "$dst" ]] && _agy_hooks_json_writable_here || return 1
  python3 - "$dst" <<'AGYHKONLYPY'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        data = json.load(f)
except (OSError, UnicodeDecodeError, ValueError, RecursionError):
    raise SystemExit(1)
expected = {
    "sysop-lifecycle": {
        "SessionStart": [
            {
                "type": "command",
                "command": "python3 -B ../sysop/scripts/agy_hooks.py session-start",
                "timeout": 15,
            }
        ],
        "Stop": [
            {
                "type": "command",
                "command": "python3 -B ../sysop/scripts/agy_hooks.py stop",
                "timeout": 15,
            }
        ],
    }
}
raise SystemExit(0 if data == expected else 1)
AGYHKONLYPY
}

# 0 only for a `.agents/hooks.json` Sysop created that still holds exclusively Sysop's exact entry.
_agy_hooks_json_is_ours_only() {
  [[ "$AGY_HOOKS_PRIOR" == "created" ]] || return 1
  _agy_hooks_json_exact_only
}

_load_agy_lifecycle_choice() {
  local agy_val="$1" choice
  if [[ "$AGY_LIFECYCLE_PROVIDED" -eq 0 ]]; then
    choice="$(lock_field --quiet agy_lifecycle)"
    case "$choice" in
      True) AGY_LIFECYCLE=1 ;;
      "") # Recover from the tree only when a lock file exists or under --adopt;
          # a fresh install with no flags and no lock must not turn Antigravity on.
          if [[ -f "$TARGET/$LOCK_REL" || "$ADOPT_MODE" -eq 1 ]] && _agy_hooks_json_has_sysop_entry; then
            AGY_LIFECYCLE=1
            note "the lock records no Antigravity-lifecycle choice; Sysop's .agents/hooks.json entry is present, so the lifecycle stays on"
            if [[ "$ANTIGRAVITY_PROVIDED" -eq 0 && "$ANTIGRAVITY" -eq 0 && "$agy_val" != False && "$agy_val" != false ]]; then
              ANTIGRAVITY=1
            fi
          fi ;;
    esac
  fi
  if [[ "$AGY_LIFECYCLE_PROVIDED" -eq 1 && "$AGY_LIFECYCLE" -eq 1 && "$ANTIGRAVITY_PROVIDED" -eq 0 ]]; then
    ANTIGRAVITY=1
  fi
  if [[ "$AGY_LIFECYCLE" -eq 1 && "$ANTIGRAVITY" -eq 0 ]]; then
    note "Antigravity lifecycle is inactive while --no-antigravity is set"
  fi
}

# Pre-mutation preflight (pinned right after preflight_codex_links in main()).
# Ensures `.agents` is not a regular file and its parent is writable, and that a
# manifest Sysop would write is a JSON object (with list `entries` if set) and
# writable when the merge would change it, so the install never aborts
# mid-pipeline after partial writes or a pre-update snapshot. A manifest Sysop
# will not write (a symlink, or under an `.agents` outside the target) is skipped.
preflight_antigravity() {
  # `shape`: --adopt writes nothing, so it checks only what the merge cannot read,
  # not what it could not write.
  local mode="${1:-}"
  [[ "$ANTIGRAVITY" -eq 1 ]] || return 0

  if [[ -e "$TARGET/.agents" || -L "$TARGET/.agents" ]] && [[ ! -d "$TARGET/.agents" ]]; then
    err ".agents exists and is not a directory."
    err "  Sysop needs .agents/ for Antigravity configuration (.agents/skills.json)."
    err "  Move your .agents aside, or re-run with --no-antigravity."
    exit 1
  fi
  _agy_agents_dir_inside || return 0

  local anchor="$TARGET"
  [[ -d "$TARGET/.agents" ]] && anchor="$TARGET/.agents"
  if [[ "$mode" != "shape" && ! -w "$anchor" ]]; then
    if [[ ! -L "$TARGET/.agents/skills.json" ]] || ( _agy_lifecycle_active && [[ ! -L "$TARGET/.agents/hooks.json" ]] ); then
      err "$(rel "$anchor") is not writable, so Antigravity configuration can't be written."
      err "  Fix its permissions, or re-run with --no-antigravity."
      exit 1
    fi
  fi

  local relf=".agents/skills.json"
  local p="$TARGET/$relf"
  if [[ ! -L "$p" && -e "$p" ]]; then
    if [[ -d "$p" ]]; then
      err "$relf exists and is a directory (expected a JSON file)."
      err "  Move it aside, or re-run with --no-antigravity."
      exit 1
    fi
    local writable=0 rc=0
    [[ -w "$p" || "$mode" == "shape" ]] && writable=1
    python3 - "$p" "$writable" <<'AGYJSONPY' || rc=$?
import copy, json, sys
try:
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        data = json.load(f)
    # Nesting the merge could not copy or write back is refused here, before any write.
    copy.deepcopy(data)
    json.dumps(data)
except (OSError, UnicodeDecodeError, ValueError, RecursionError):
    raise SystemExit(1)
if not isinstance(data, dict):
    raise SystemExit(1)
entries = data.get("entries")
if entries is not None and not isinstance(entries, list):
    raise SystemExit(1)
has_entry = any(isinstance(e, dict) and e.get("path") == ".claude/skills" for e in entries or [])
raise SystemExit(0 if has_entry or sys.argv[2] == "1" else 2)
AGYJSONPY
    if (( rc == 2 )); then
      err "$relf is not writable, so Sysop can't add its .claude/skills entry."
      err "  Fix its permissions, or re-run with --no-antigravity."
      exit 1
    elif (( rc != 0 )); then
      err "$relf exists but is not a valid skills.json object."
      err "  Fix $relf so Sysop can merge safely, or re-run with --no-antigravity."
      exit 1
    fi
  fi

  if _agy_lifecycle_active && _agy_hooks_json_writable_here; then
    local hrel=".agents/hooks.json"
    local hp="$TARGET/$hrel"
    if [[ -e "$hp" ]]; then
      if [[ -d "$hp" ]]; then
        err "$hrel exists and is a directory (expected a JSON file)."
        err "  Move it aside, or re-run with --no-agy-lifecycle."
        exit 1
      fi
      local hw=0 hrc=0
      [[ -w "$hp" || "$mode" == "shape" ]] && hw=1
      python3 - "$hp" "$hw" <<'AGYHKPREPY' || hrc=$?
import copy, json, sys
try:
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        data = json.load(f)
    copy.deepcopy(data)
    json.dumps(data)
except (OSError, UnicodeDecodeError, ValueError, RecursionError):
    raise SystemExit(1)
if not isinstance(data, dict):
    raise SystemExit(1)
expected = {
    "SessionStart": [
        {
            "type": "command",
            "command": "python3 -B ../sysop/scripts/agy_hooks.py session-start",
            "timeout": 15,
        }
    ],
    "Stop": [
        {
            "type": "command",
            "command": "python3 -B ../sysop/scripts/agy_hooks.py stop",
            "timeout": 15,
        }
    ],
}
if "sysop-lifecycle" in data and data["sysop-lifecycle"] != expected:
    raise SystemExit(3)
unchanged = data.get("sysop-lifecycle") == expected
raise SystemExit(0 if unchanged or sys.argv[2] == "1" else 2)
AGYHKPREPY
      if (( hrc == 2 )); then
        err "$hrel is not writable, so Sysop can't add its sysop-lifecycle hooks."
        err "  Fix its permissions, or re-run with --no-agy-lifecycle."
        exit 1
      elif (( hrc == 3 )); then
        err "$hrel already defines a different \"sysop-lifecycle\" hook entry."
        err "  Sysop won't overwrite your hook; remove or rename that key, or re-run with --no-agy-lifecycle."
        exit 1
      elif (( hrc != 0 )); then
        err "$hrel exists but is not a valid hooks.json object."
        err "  Fix $hrel so Sysop can merge safely, or re-run with --no-agy-lifecycle."
        exit 1
      fi
    fi
  fi
}

_install_agy_agents_md() {
  local dst="$TARGET/AGENTS.md"
  AGY_AGENTS_MD_DONE=0
  if [[ ! -e "$dst" && ! -L "$dst" ]]; then
    note "write: AGENTS.md (Antigravity bridge → CLAUDE.md)"
    if [[ "$DRY_RUN" -eq 0 ]]; then
      printf '%s\n@[CLAUDE.md](CLAUDE.md)\n' "$ANTIGRAVITY_AGENTS_MD_MARKER" > "$dst"
    fi
    record_managed_path "$dst"
    AGY_AGENTS_MD_DONE=1
    return 0
  fi

  if _agy_agents_md_is_ours; then
    note "AGENTS.md (unchanged)"
    record_managed_path "$dst"
    AGY_AGENTS_MD_DONE=1
    return 0
  fi

  # Consumer-owned AGENTS.md — never overwrite, never record in managed_paths.
  if [[ -L "$dst" ]]; then
    note "skip: AGENTS.md (a symlink — left as it is)"
  else
    note "skip: AGENTS.md (yours — left untouched; add '@[CLAUDE.md](CLAUDE.md)' to it to load CLAUDE.md in Antigravity)"
  fi
}

_install_agy_skills_json() {
  local dst="$TARGET/.agents/skills.json"
  AGY_MANIFEST_OWN=""
  AGY_SKILLS_JSON_DONE=0
  if [[ -L "$dst" ]]; then
    note "skip: .agents/skills.json (a symlink — not written; add {\"path\": \".claude/skills\"} to it yourself)"
    return 0
  fi
  if ! _agy_agents_dir_inside; then
    note "skip: .agents/skills.json (.agents resolves outside the target through a symlink — not written)"
    return 0
  fi
  local verb="write" rc=0
  [[ -f "$dst" ]] && verb="merge"
  [[ "$DRY_RUN" -eq 1 ]] || ensure_dir "$(dirname "$dst")"
  # Exit 10 = the merge changed nothing, so the file is left byte-for-byte as the
  # consumer wrote it: no reformatting of their indent, key order or escapes. A
  # dry run computes the same answer and writes nothing.
  python3 - "$dst" "$DRY_RUN" <<'AGYSKWRITEPY' || rc=$?
import copy, json, os, sys
dst, dry = sys.argv[1], sys.argv[2] == "1"
data = {}
original = None
if os.path.isfile(dst):
    try:
        with open(dst, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
        sys.exit(f"{dst}: could not be read ({type(exc).__name__}: {exc})")
    try:
        original = copy.deepcopy(data)
    except RecursionError:
        sys.exit(f"{dst}: not a valid skills.json object (nested too deeply to merge)")
    # The shapes preflight_antigravity refuses, refused here too. Every route runs that
    # preflight first today (--adopt its shape checks); this keeps the merge from ever
    # coercing a file to empty, which --adopt would record as no owner.
    if not isinstance(data, dict):
        sys.exit(f"{dst}: not a valid skills.json object (expected a JSON object)")
    if data.get("entries") is not None and not isinstance(data.get("entries"), list):
        sys.exit(f"{dst}: not a valid skills.json object ('entries' must be a list)")
entries = list(data.get("entries") or [])
sysop_entry = {"path": ".claude/skills", "exclude": ["_shared"]}
# An existing `.claude/skills` entry is left exactly as it is, Sysop's own or the
# consumer's: Sysop adds its entry only where there is none.
if not any(isinstance(e, dict) and e.get("path") == ".claude/skills" for e in entries):
    entries.append(sysop_entry)
data["entries"] = entries
if original is not None and data == original:
    sys.exit(10)
try:
    try:
        out = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    except UnicodeEncodeError:
        # A lone surrogate (`\ud800`) has no UTF-8 form: write it escaped, as the file had it.
        out = (json.dumps(data, indent=2) + "\n").encode("utf-8")
except RecursionError:
    sys.exit(f"{dst}: not a valid skills.json object (nested too deeply to merge)")
except UnicodeEncodeError as exc:
    sys.exit(f"{dst}: could not be written as UTF-8 ({exc})")
if dry:
    sys.exit(0)
# Serialized and encoded first: opening for write truncates, so a failure after it
# would leave the consumer's file empty.
with open(dst, "wb") as f:
    f.write(out)
AGYSKWRITEPY
  # The owner is what this run does, never what it would do: `created` only for a
  # file this run writes from nothing, `entry` for an entry added to a file that
  # exists (even one Sysop once created: the consumer may have replaced it), and
  # the prior value when nothing changes. `--adopt` writes nothing, so it keeps
  # the prior value (none, for a lost lock) rather than infer one, and only for a
  # file that still holds a `.claude/skills` entry (exit 10): where the merge would
  # add one, the file is gone or holds nothing of Sysop's, and an owner carried onto
  # it would let a later opt-out delete a consumer's own identical file.
  if (( rc == 10 )); then
    note ".agents/skills.json (unchanged)"
    AGY_MANIFEST_OWN="$AGY_MANIFEST_PRIOR"
  elif (( rc == 0 )); then
    note "$verb: .agents/skills.json (expose .claude/skills to Antigravity)"
    if [[ "$ADOPT_MODE" -eq 1 ]]; then
      AGY_MANIFEST_OWN=""
    elif [[ "$verb" == "write" ]]; then
      AGY_MANIFEST_OWN="created"
    else
      AGY_MANIFEST_OWN="entry"
    fi
  else
    err ".agents/skills.json: merge failed (exit $rc); fix it or re-run with --no-antigravity."
    exit 1
  fi
  # Managed, and named in the summary, only while Sysop owns something in it.
  if [[ -n "$AGY_MANIFEST_OWN" ]]; then
    record_managed_path "$dst"
    AGY_SKILLS_JSON_DONE=1
  fi
}

_warn_agy_claude_md_size() {
  local claude_md="$TARGET/CLAUDE.md"
  [[ -f "$claude_md" ]] || return 0
  # Warn only when AGENTS.md actually includes CLAUDE.md (Sysop's bridge or consumer include).
  if [[ "$AGY_AGENTS_MD_DONE" -ne 1 ]]; then
    local agents_md="$TARGET/AGENTS.md"
    [[ -f "$agents_md" && ! -L "$agents_md" ]] || return 0
    grep -Fq '@[CLAUDE.md](CLAUDE.md)' "$agents_md" 2>/dev/null || return 0
  fi
  local sz
  sz="$(python3 -c 'import os, sys; print(os.path.getsize(sys.argv[1]))' "$claude_md" 2>/dev/null || echo 0)"
  if [[ "$sz" =~ ^[0-9]+$ ]] && (( sz > 24000 )); then
    if _agy_lifecycle_active; then
      note "⚠ CLAUDE.md is ${sz} bytes (> Antigravity's 24,000-byte per-rule-file cap after @[CLAUDE.md](CLAUDE.md) expansion); Sysop's SessionStart hook (.agents/hooks.json) injects the remaining chunks automatically."
    else
      note "⚠ CLAUDE.md is ${sz} bytes (> Antigravity's 24,000-byte per-rule-file cap after @[CLAUDE.md](CLAUDE.md) expansion — Antigravity truncates beyond 24,000 bytes). Pass --agy-lifecycle in full mode to inject the remainder via SessionStart, or split rules into .agents/rules/*.md."
    fi
  fi
}

_install_agy_hooks_json() {
  local dst="$TARGET/.agents/hooks.json"
  AGY_HOOKS_OWN=""
  AGY_HOOKS_DONE=0
  if [[ -L "$dst" ]]; then
    note "skip: .agents/hooks.json (a symlink — not written)"
    return 0
  fi
  if ! _agy_agents_dir_inside; then
    note "skip: .agents/hooks.json (.agents resolves outside the target through a symlink — not written)"
    return 0
  fi
  local verb="write" rc=0
  [[ -f "$dst" ]] && verb="merge"
  [[ "$DRY_RUN" -eq 1 ]] || ensure_dir "$(dirname "$dst")"
  python3 - "$dst" "$DRY_RUN" <<'AGYHKWRITEPY' || rc=$?
import copy, json, os, sys
dst, dry = sys.argv[1], sys.argv[2] == "1"
data = {}
original = None
if os.path.isfile(dst):
    try:
        with open(dst, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
        sys.exit(f"{dst}: could not be read ({type(exc).__name__}: {exc})")
    try:
        original = copy.deepcopy(data)
    except RecursionError:
        sys.exit(f"{dst}: not a valid hooks.json object (nested too deeply to merge)")
    if not isinstance(data, dict):
        sys.exit(f"{dst}: not a valid hooks.json object (expected a JSON object)")
sysop_hook = {
    "SessionStart": [
        {
            "type": "command",
            "command": "python3 -B ../sysop/scripts/agy_hooks.py session-start",
            "timeout": 15,
        }
    ],
    "Stop": [
        {
            "type": "command",
            "command": "python3 -B ../sysop/scripts/agy_hooks.py stop",
            "timeout": 15,
        }
    ],
}
if "sysop-lifecycle" in data and data["sysop-lifecycle"] != sysop_hook:
    sys.exit(3)
data["sysop-lifecycle"] = sysop_hook
if original is not None and data == original:
    sys.exit(10)
try:
    try:
        out = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    except UnicodeEncodeError:
        out = (json.dumps(data, indent=2) + "\n").encode("utf-8")
except (RecursionError, UnicodeEncodeError) as exc:
    sys.exit(f"{dst}: could not be written ({exc})")
if dry:
    sys.exit(0)
with open(dst, "wb") as f:
    f.write(out)
AGYHKWRITEPY
  if (( rc == 10 )); then
    note ".agents/hooks.json (unchanged)"
    if [[ -n "$AGY_HOOKS_PRIOR" ]]; then
      AGY_HOOKS_OWN="$AGY_HOOKS_PRIOR"
    elif _agy_hooks_json_exact_only; then
      AGY_HOOKS_OWN="created"
    else
      AGY_HOOKS_OWN="entry"
    fi
  elif (( rc == 0 )); then
    note "$verb: .agents/hooks.json (Antigravity SessionStart + Stop lifecycle hooks)"
    if [[ "$ADOPT_MODE" -eq 1 ]]; then
      AGY_HOOKS_OWN=""
    elif [[ "$verb" == "write" ]]; then
      AGY_HOOKS_OWN="created"
    else
      AGY_HOOKS_OWN="entry"
    fi
  elif (( rc == 3 )); then
    err ".agents/hooks.json already defines a different \"sysop-lifecycle\" hook entry."
    err "  Sysop won't overwrite your hook; remove or rename that key, or re-run with --no-agy-lifecycle."
    exit 1
  else
    err ".agents/hooks.json: merge failed (exit $rc); fix it or re-run with --no-agy-lifecycle."
    exit 1
  fi
  if [[ -n "$AGY_HOOKS_OWN" ]]; then
    record_managed_path "$dst"
    AGY_HOOKS_DONE=1
  fi
}

_strip_agy_hooks_on_inactive() {
  local dry="$DRY_RUN" tag=""
  [[ "$dry" -eq 1 ]] && tag=" (planned)"
  local hk="$TARGET/.agents/hooks.json"

  if [[ "$ADOPT_MODE" -eq 1 ]]; then
    if [[ -n "$AGY_HOOKS_PRIOR" && -f "$hk" ]] && _agy_hooks_json_writable_here \
         && python3 - "$hk" <<'AGYHKADOPTPY'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        text = f.read()
    if not text.strip():
        sys.exit(1)
    data = json.loads(text)
except (OSError, UnicodeDecodeError, ValueError, RecursionError):
    sys.exit(0)
if not isinstance(data, dict):
    sys.exit(0)
sys.exit(0 if "sysop-lifecycle" in data else 1)
AGYHKADOPTPY
    then
      AGY_HOOKS_OWN="$AGY_HOOKS_PRIOR"
      record_managed_path "$hk"
    fi
    return 0
  fi

  if [[ -f "$hk" ]] && _agy_hooks_json_writable_here; then
    if _agy_hooks_json_is_ours_only; then
      if [[ "$UPDATE_MODE" -eq 0 ]]; then
        note "remove: .agents/hooks.json (Antigravity lifecycle inactive)$tag"
        if [[ "$dry" -eq 0 ]]; then
          git -C "$TARGET" rm -f --quiet -- ".agents/hooks.json" 2>/dev/null || rm -f -- "$hk"
        fi
      fi
    elif [[ -z "$AGY_HOOKS_PRIOR" ]] && _agy_opt_out_requested && _agy_hooks_json_exact_only; then
      # Standalone Sysop hooks file without a lock record (e.g. lost lock + explicit opt-out):
      # delete it cleanly rather than stranding an empty `{}`.
      note "remove: .agents/hooks.json (Antigravity lifecycle inactive)$tag"
      if [[ "$dry" -eq 0 ]]; then
        git -C "$TARGET" rm -f --quiet -- ".agents/hooks.json" 2>/dev/null || rm -f -- "$hk"
      fi
    elif [[ "$AGY_HOOKS_PRIOR" == "created" || "$AGY_HOOKS_PRIOR" == "entry" ]] || { _agy_opt_out_requested && _agy_hooks_json_has_sysop_key; }; then
      local hrc=0
      python3 - "$hk" "$dry" <<'AGYHKSTRIPPY' || hrc=$?
import json, os, sys
p, dry = sys.argv[1], sys.argv[2] == "1"
try:
    with open(p, encoding="utf-8-sig") as f:
        text = f.read()
    if not text.strip():
        raise SystemExit(1)
    data = json.loads(text)
except (OSError, UnicodeDecodeError, ValueError, RecursionError):
    raise SystemExit(3)
if not isinstance(data, dict):
    raise SystemExit(3)
expected = {
    "SessionStart": [
        {
            "type": "command",
            "command": "python3 -B ../sysop/scripts/agy_hooks.py session-start",
            "timeout": 15,
        }
    ],
    "Stop": [
        {
            "type": "command",
            "command": "python3 -B ../sysop/scripts/agy_hooks.py stop",
            "timeout": 15,
        }
    ],
}
if "sysop-lifecycle" not in data:
    raise SystemExit(1)
if data.get("sysop-lifecycle") != expected:
    raise SystemExit(2)
stripped = {k: v for k, v in data.items() if k != "sysop-lifecycle"}
try:
    try:
        out = (json.dumps(stripped, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    except UnicodeEncodeError:
        out = (json.dumps(stripped, indent=2) + "\n").encode("utf-8")
except (RecursionError, UnicodeEncodeError):
    raise SystemExit(3)
if dry:
    raise SystemExit(0 if os.access(p, os.W_OK) else 3)
try:
    with open(p, "wb") as f:
        f.write(out)
except OSError:
    raise SystemExit(3)
raise SystemExit(0)
AGYHKSTRIPPY
      if (( hrc == 0 )); then
        note "strip: Sysop's sysop-lifecycle entry removed from .agents/hooks.json (your hooks kept)$tag"
      elif (( hrc == 2 )); then
        if [[ -n "$AGY_HOOKS_PRIOR" ]]; then
          AGY_HOOKS_OWN="$AGY_HOOKS_PRIOR"
          record_managed_path "$hk"
        fi
        note "⚠ .agents/hooks.json has a modified sysop-lifecycle entry, so Sysop did not remove it (its hooks will keep running); remove the sysop-lifecycle key yourself or restore it and re-run with --no-agy-lifecycle$tag"
      elif (( hrc == 3 )) && [[ -n "$AGY_HOOKS_PRIOR" ]]; then
        AGY_HOOKS_OWN="$AGY_HOOKS_PRIOR"
        record_managed_path "$hk"
        note "⚠ .agents/hooks.json could not be read or written as a JSON object, so Sysop's sysop-lifecycle entry was not removed; fix or delete the file and re-run with --no-agy-lifecycle$tag"
      fi
    elif _agy_hooks_json_has_sysop_key; then
      if [[ "$INSTALL_MODE" == "loop" ]]; then
        if _agy_hooks_json_has_sysop_entry; then
          note "⚠ .agents/hooks.json already contains an unmanaged \"sysop-lifecycle\" entry (left untouched; loop mode does not install sysop/scripts/agy_hooks.py — switch to --mode full --agy-lifecycle to manage it or pass --no-agy-lifecycle to remove Sysop's entry)$tag"
        else
          note "⚠ .agents/hooks.json already contains a custom/modified \"sysop-lifecycle\" entry (left untouched; loop mode does not install sysop/scripts/agy_hooks.py — remove or rename that key yourself)$tag"
        fi
      elif _agy_hooks_json_has_sysop_entry; then
        note "⚠ .agents/hooks.json already contains an unmanaged \"sysop-lifecycle\" entry (left untouched because --agy-lifecycle was not passed; those hooks now point at sysop/scripts/agy_hooks.py — pass --agy-lifecycle to manage them or --no-agy-lifecycle to remove Sysop's entry)$tag"
      else
        note "⚠ .agents/hooks.json already contains a custom/modified \"sysop-lifecycle\" entry (left untouched; Sysop won't overwrite or remove a modified entry — remove or rename that key yourself)$tag"
      fi
    fi
  fi
}

_strip_agy_on_opt_out() {
  local removed=0 dry="$DRY_RUN" tag=""
  [[ "$dry" -eq 1 ]] && tag=" (planned)"

  # --adopt writes nothing, so it removes nothing either: it keeps what Sysop owns
  # on disk in the lock, and the next --update, reading the opt-out from that lock,
  # removes or strips it. Planning a removal here would drop the record of a file
  # nothing removed, and no later run could find it.
  if [[ "$ADOPT_MODE" -eq 1 ]]; then
    _agy_agents_md_is_ours && record_managed_path "$TARGET/AGENTS.md"
    # The manifest keeps its owner only while it still holds a `.claude/skills`
    # entry: a file that is gone, or holds none, has nothing for an opt-out to remove.
    local ask="$TARGET/.agents/skills.json"
    if [[ -n "$AGY_MANIFEST_PRIOR" && -f "$ask" ]] && _agy_skills_json_writable_here \
         && python3 - "$ask" <<'AGYADOPTHOLDSPY'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        text = f.read()
    # An empty file holds nothing of Sysop's, as the strip reads it.
    if not text.strip():
        sys.exit(1)
    data = json.loads(text)
except (OSError, UnicodeDecodeError, ValueError, RecursionError):
    # Unreadable, or nested past what json.loads can decode: what it holds is unknown,
    # so the record is kept, as the strip's failure arm keeps it, and the next opt-out
    # retries. An uncaught error would exit 1, which reads as "holds none".
    sys.exit(0)
# A shape the strip cannot use (not an object, or `entries` not a list) is read as
# the strip reads it: unreadable, so the record is kept.
if not isinstance(data, dict):
    sys.exit(0)
entries = data.get("entries")
if entries is not None and not isinstance(entries, list):
    sys.exit(0)
# Any `.claude/skills` entry keeps the owner, as the setup-on merge's exit 10 does
# (Wade, Phase 508): Sysop's entry edited by the consumer is still Sysop's.
sys.exit(0 if any(isinstance(e, dict) and e.get("path") == ".claude/skills" for e in entries or []) else 1)
AGYADOPTHOLDSPY
    then
      AGY_MANIFEST_OWN="$AGY_MANIFEST_PRIOR"
      record_managed_path "$ask"
    fi
    _strip_agy_hooks_on_inactive
    return 0
  fi

  # 1. AGENTS.md — in plain reinstall (UPDATE_MODE=0), remove if still ours.
  #    In --update mode, the obsolete-path sweep owns removal (with the same guard).
  if [[ "$UPDATE_MODE" -eq 0 ]] && _agy_agents_md_is_ours; then
    (( removed == 0 )) && hdr "antigravity setup"
    removed=1
    note "remove: AGENTS.md (antigravity disabled)$tag"
    if [[ "$dry" -eq 0 ]]; then
      git -C "$TARGET" rm -f --quiet -- "AGENTS.md" 2>/dev/null || rm -f -- "$TARGET/AGENTS.md"
    fi
  fi

  # 2. .agents/skills.json — by the recorded ownership, never by content alone:
  #    a file Sysop created that is still exactly its entry is deleted (on a plain
  #    reinstall here; under --update the sweep does it); otherwise Sysop's exact
  #    entry is stripped if Sysop added it, and the file is kept. A file Sysop
  #    added nothing to, a symlink, or one outside the target is not touched.
  local sk="$TARGET/.agents/skills.json"
  if [[ -f "$sk" ]] && _agy_skills_json_writable_here; then
    if _agy_skills_json_is_ours_only; then
      if [[ "$UPDATE_MODE" -eq 0 ]]; then
        (( removed == 0 )) && hdr "antigravity setup"
        removed=1
        note "remove: .agents/skills.json (antigravity disabled)$tag"
        if [[ "$dry" -eq 0 ]]; then
          git -C "$TARGET" rm -f --quiet -- ".agents/skills.json" 2>/dev/null || rm -f -- "$sk"
        fi
      fi
    elif [[ "$AGY_MANIFEST_PRIOR" == "created" || "$AGY_MANIFEST_PRIOR" == "entry" ]]; then
      # Exit 0 stripped (or would, dry), 1 nothing to strip, 3 unreadable/unwritable.
      local src=0
      python3 - "$sk" "$dry" <<'AGYSKSTRIPPY' || src=$?
import json, os, sys
p, dry = sys.argv[1], sys.argv[2] == "1"
try:
    with open(p, encoding="utf-8-sig") as f:
        text = f.read()
    # An empty file holds no entry of Sysop's, so there is nothing to strip.
    if not text.strip():
        raise SystemExit(1)
    data = json.loads(text)
except (OSError, UnicodeDecodeError, ValueError, RecursionError):
    raise SystemExit(3)
if not isinstance(data, dict):
    raise SystemExit(3)
entries = data.get("entries")
if entries is not None and not isinstance(entries, list):
    raise SystemExit(3)
entries = entries or []
sysop_entry = {"path": ".claude/skills", "exclude": ["_shared"]}
try:
    kept = [e for e in entries if e != sysop_entry]
    if len(kept) == len(entries):
        raise SystemExit(1)
    # Serialized and encoded before the dry exit and before opening for write (which
    # truncates): nesting too deep to write is the failure arm, planned the same in a dry run.
    stripped = dict(data)
    if kept:
        stripped["entries"] = kept
    else:
        stripped.pop("entries", None)
    try:
        out = (json.dumps(stripped, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    except UnicodeEncodeError:
        # A lone surrogate (`\ud800`) has no UTF-8 form: write it escaped, as the file had it.
        out = (json.dumps(stripped, indent=2) + "\n").encode("utf-8")
except (RecursionError, UnicodeEncodeError):
    raise SystemExit(3)
if dry:
    # Plan what the real run will do: it cannot strip a file it cannot write.
    raise SystemExit(0 if os.access(p, os.W_OK) else 3)
try:
    with open(p, "wb") as f:
        f.write(out)
except OSError:
    raise SystemExit(3)
raise SystemExit(0)
AGYSKSTRIPPY
      if (( src == 0 )); then
        (( removed == 0 )) && hdr "antigravity setup"
        removed=1
        note "strip: Sysop's entry removed from .agents/skills.json (the file and your entries kept)$tag"
      elif (( src == 3 )); then
        # Keep the record so the next opt-out retries, and say so: a silent failure
        # left agy discovering the skills after an opt-out reported as done. The
        # path stays managed with it: under --update a created file is removed by
        # the sweep, which reads only paths the previous lock listed.
        AGY_MANIFEST_OWN="$AGY_MANIFEST_PRIOR"
        record_managed_path "$sk"
        note "⚠ .agents/skills.json could not be read or written as a skills manifest (an object with an \`entries\` list), so Sysop's entry was not removed; fix or delete the file and re-run with --no-antigravity$tag"
      fi
    fi
  fi

  _strip_agy_hooks_on_inactive

  if [[ "$dry" -eq 0 && "$UPDATE_MODE" -eq 0 ]] && [[ -d "$TARGET/.agents" && ! -L "$TARGET/.agents" ]]; then
    rmdir "$TARGET/.agents" 2>/dev/null || true
  fi
  (( removed == 1 )) && record "Antigravity: setup removed (--no-antigravity)$tag"
  return 0
}

install_antigravity() {
  AGY_MANIFEST_OWN=""
  AGY_HOOKS_OWN=""
  AGY_HOOKS_DONE=0
  if [[ "$ANTIGRAVITY" -eq 0 ]]; then
    _strip_agy_on_opt_out
    return 0
  fi
  if _agy_lifecycle_active; then
    hdr "antigravity setup (AGENTS.md, .agents/skills.json, .agents/hooks.json)"
  else
    hdr "antigravity setup (AGENTS.md, .agents/skills.json)"
  fi
  _install_agy_agents_md
  _install_agy_skills_json
  if _agy_lifecycle_active; then
    _install_agy_hooks_json
  else
    _strip_agy_hooks_on_inactive
    if [[ "$AGY_LIFECYCLE" -eq 1 && "$INSTALL_MODE" == loop ]]; then
      note "Antigravity lifecycle hooks are suspended in loop mode (remembered in the lock for a full install)"
    fi
  fi
  _warn_agy_claude_md_size
  local -a parts=()
  local tag=""
  [[ "$DRY_RUN" -eq 1 ]] && tag=" (planned)"
  [[ "$AGY_AGENTS_MD_DONE" -eq 1 ]] && parts+=("AGENTS.md bridge")
  [[ "$AGY_SKILLS_JSON_DONE" -eq 1 ]] && parts+=(".agents/skills.json")
  [[ "$AGY_HOOKS_DONE" -eq 1 ]] && parts+=(".agents/hooks.json")
  if (( ${#parts[@]} == 0 )); then
    record "Antigravity: nothing written (AGENTS.md and .agents/skills.json are yours)$tag"
  else
    local summary="${parts[0]}" i
    for (( i = 1; i < ${#parts[@]}; i++ )); do
      summary+=" + ${parts[i]}"
    done
    record "Antigravity: ${summary}$tag"
  fi
}

install_companion_scripts() {
  hdr "companion scripts"
  local dst="$TARGET/sysop/scripts"
  ensure_dir "$dst"
  local copied=0
  local f
  for f in "$REPO_ROOT/core/companion/scripts"/*; do
    if [[ -f "$f" ]]; then
      # Loop mode: skip lifecycle-coupled scripts (run_checks/ dir ships via the
      # -d branch below; it is not in the exclude list).
      if [[ "$INSTALL_MODE" == "loop" ]] && _loop_excludes "$(basename "$f")" "$LOOP_EXCLUDE_SCRIPTS"; then
        continue
      fi
      copy_file "$f" "$dst/$(basename "$f")"
      copied=$((copied + 1))
    elif [[ -d "$f" ]]; then
      # Sub-package directory (e.g. run_checks/, introduced Phase 49 when
      # run_checks_impl.py was split). Mirror one level deep — companion
      # packages aren't expected to nest further. Add a deeper traversal
      # only when a real shape demands it.
      #
      # Skip Python's compiled-bytecode cache. The Sysop source clone
      # accumulates `__pycache__/` from local pytest runs; before the
      # Phase 49 directory-recursion, the file-only filter skipped these
      # silently. Preserve that behavior to keep .pyc files out of the
      # consumer's tree and out of the lock's `managed_paths`.
      local subdir_name
      subdir_name="$(basename "$f")"
      [[ "$subdir_name" == "__pycache__" ]] && continue
      # Loop mode: filter lifecycle sub-packages too. Today only run_checks/
      # exists (kept — not in the exclude list); this guards a future lifecycle
      # subdir from leaking, since the drift test only buckets file-level scripts.
      if [[ "$INSTALL_MODE" == "loop" ]] && _loop_excludes "$subdir_name" "$LOOP_EXCLUDE_SCRIPTS"; then
        continue
      fi
      ensure_dir "$dst/$subdir_name"
      local sub
      for sub in "$f"/*; do
        [[ -f "$sub" ]] || continue
        copy_file "$sub" "$dst/$subdir_name/$(basename "$sub")"
        copied=$((copied + 1))
      done
    fi
  done

  # Per-pack scripts (e.g., packs/python/companion/scripts/shared_cli.py).
  local pack
  for pack in "${SELECTED_PACKS[@]}"; do
    local pack_scripts="$REPO_ROOT/packs/$pack/companion/scripts"
    if [[ -d "$pack_scripts" ]]; then
      for f in "$pack_scripts"/*; do
        [[ -f "$f" ]] || continue
        copy_file "$f" "$dst/$(basename "$f")"
        copied=$((copied + 1))
      done
    fi
  done
  record "scripts: $copied file(s) copied to sysop/scripts/"
}

install_git_hooks() {
  hdr "git hooks (templates)"
  local dst="$TARGET/sysop/scripts/hooks"
  ensure_dir "$dst"
  local copied=0
  local f
  for f in "$REPO_ROOT/core/companion/git-hooks"/*; do
    [[ -f "$f" ]] || continue
    copy_file "$f" "$dst/$(basename "$f")"
    copied=$((copied + 1))
  done
  if [[ "$ARM_HOOKS" -eq 1 ]] && [[ "$UPDATE_MODE" -eq 0 ]]; then
    record "git hooks: $copied template(s) copied to sysop/scripts/hooks/ (will be armed at end of install)"
  else
    record "git hooks: $copied template(s) copied to sysop/scripts/hooks/ (use sysop/scripts/install_hooks.sh to arm)"
  fi
}

install_ci_template() {
  hdr "CI template"
  local dst="$TARGET/sysop/scripts/ci"
  ensure_dir "$dst"
  local copied=0
  local f
  # Unarmed reference file(s) — the `.example` suffix keeps GitHub from running
  # it. The consumer copies it into .github/workflows/ and marks it a required
  # check (WORKFLOW.md § Merge policy). Shipped like the git-hook templates:
  # delivered to the consumer's tree, but not activated. The consumer's live
  # copy lives in .github/workflows/ (fully unmanaged); this .example is a pure
  # upstream reference, so it refreshes on --update by design (unlike the
  # preserve-consumer-edits scope that covers sysop/scripts/ + sysop/scripts/hooks/).
  for f in "$REPO_ROOT/core/companion/ci"/*; do
    [[ -f "$f" ]] || continue
    # The close gate's files (Phase 374) run close_gate.py, which loop mode does not install.
    if [[ "$INSTALL_MODE" == "loop" ]]; then
      case "$(basename "$f")" in sysop-close-gate*|close-gate-*) continue ;; esac
    fi
    copy_file "$f" "$dst/$(basename "$f")"
    copied=$((copied + 1))
  done
  # Loop mode ships no WORKFLOW.md — point at the loop enforcement story instead.
  local _ci_ref="see WORKFLOW.md § Merge policy"
  [[ "$INSTALL_MODE" == "loop" ]] && _ci_ref="run_checks in the CI job is your merge gate"
  record "CI template: $copied file(s) copied to sysop/scripts/ci/ (unarmed — copy to .github/workflows/ to enable; $_ci_ref)"
}

# Absolute path to $TARGET's git hooks dir, worktree-safe. `git -C "$TARGET"
# rev-parse --git-path hooks` returns a path *relative to $TARGET* (git's cwd
# under -C); used from install.sh's own CWD it armed hooks into the wrong
# directory — silently, on the documented `bash sysop/install.sh <target>`
# invocation where CWD is the clone's parent, not the target. Anchor any
# relative result to $TARGET (already-absolute worktree results pass through).
resolve_hook_dst() {
  local p
  p="$(git -C "$TARGET" rev-parse --git-path hooks 2>/dev/null)" || return 1
  case "$p" in
    /*) printf '%s\n' "$p" ;;
    *)  printf '%s\n' "$TARGET/$p" ;;
  esac
}

arm_git_hooks() {
  [[ "$ARM_HOOKS" -eq 1 ]] || return 0
  # Phase 150: core.hooksPath is checked FIRST — before the --update branch —
  # so an --update run states the real reason it is not arming instead of the
  # Phase-15 reconcile story, whose remedy ("then run install_hooks.sh") is a
  # deliberate no-op under this config. Guard on the key being SET, not on a
  # non-empty value: `core.hooksPath = ""` makes git run no hooks at all while
  # resolve_hook_dst answers "$TARGET/./", so a value test would fall through
  # and copy three executables into the root of the consumer's working tree.
  local hooks_path_cfg hooks_path_scope
  if hooks_path_cfg="$(git -C "$TARGET" config --get core.hooksPath 2>/dev/null)"; then
    hooks_path_scope="$(git -C "$TARGET" config --get --show-scope core.hooksPath 2>/dev/null \
                        | awk 'NR==1 {print $1}' || true)"
    hdr "arm git hooks"
    if [[ -n "$hooks_path_cfg" ]]; then
      note "skipping: core.hooksPath='$hooks_path_cfg' — git reads hooks from there, not .git/hooks/"
    else
      note "skipping: core.hooksPath is set to the empty string — git runs no hooks at all"
    fi
    # Scope changes the advice, not the decision. A shared per-machine setting
    # must not receive this project's checks — they would apply to every repo,
    # and a second project would silently overwrite the first.
    case "$hooks_path_scope" in
      global|system)
        note "that is a $hooks_path_scope setting shared by every repo on this machine; Sysop's hook templates are per-project, so it will not write there"
        record "git hooks: auto-arm skipped ($hooks_path_scope core.hooksPath); Sysop does not write into a machine-wide hooks dir"
        ;;
      *)
        note "that directory is yours to manage; to adopt Sysop's templates, copy sysop/scripts/hooks/* into it and chmod +x"
        record "git hooks: auto-arm skipped (core.hooksPath=${hooks_path_cfg:-<empty>}); copy sysop/scripts/hooks/* there to adopt them"
        ;;
    esac
    return 0
  fi
  # Phase 15 / BeanRider ISSUE-0007: --update must NOT auto-arm. The install
  # pipeline has just refreshed sysop/scripts/hooks/* from upstream (a consumer-edited hook is kept — _phase_24b_in_scope); arming
  # now would silently swap the consumer's previously-armed (possibly custom)
  # hook body for the upstream skeleton during the reconcile window. The
  # consumer reconciles sysop/scripts/hooks/* via git first, then re-arms explicitly
  # via sysop/scripts/install_hooks.sh. The post-install armed-hook divergence check
  # below (check_armed_hooks_divergence) surfaces any residual mismatch so the
  # re-arm need is loud, not silent.
  if [[ "$UPDATE_MODE" -eq 1 ]]; then
    hdr "arm git hooks"
    note "skipped in --update mode (ISSUE-0007): reconcile sysop/scripts/hooks/ first, then run sysop/scripts/install_hooks.sh"
    record "git hooks: auto-arm skipped (--update mode); use sysop/scripts/install_hooks.sh after reconciling sysop/scripts/hooks/"
    return 0
  fi
  hdr "arm git hooks"
  # Resolve the hook destination via git so this works in worktrees too.
  local hook_dst
  if ! hook_dst="$(resolve_hook_dst)"; then
    note "skipping: could not resolve .git/hooks (is $TARGET a git repo?)"
    return 0
  fi
  if [[ "$DRY_RUN" -eq 1 ]]; then
    note "would arm hooks → $(rel "$hook_dst")"
    record "git hooks: armed (skipped in dry-run)"
    return 0
  fi
  mkdir -p "$hook_dst"
  local armed=0
  local f
  for f in "$TARGET/sysop/scripts/hooks"/*; do
    [[ -f "$f" ]] || continue
    local base; base="$(basename "$f")"
    cp "$f" "$hook_dst/$base"
    chmod +x "$hook_dst/$base"
    note "armed: $base"
    armed=$((armed + 1))
  done
  record "git hooks: $armed armed into $hook_dst/"
}

# Phase 15 / BeanRider ISSUE-0007 safety net: after the pipeline + (in --update
# mode) the consumer's reconcile window, compare every sysop/scripts/hooks/<base>
# against .git/hooks/<base>. Differences mean the armed hook body is stale —
# either because --update intentionally skipped auto-arm (so the consumer must
# re-arm after reconciling), or because someone hand-edited .git/hooks/ out of
# band. Read-only signal; never modifies hooks. Skipped silently in dry-run.
check_armed_hooks_divergence() {
  [[ "$DRY_RUN" -eq 1 ]] && return 0
  local hooks_src="$TARGET/sysop/scripts/hooks"
  [[ -d "$hooks_src" ]] || return 0
  local hook_dst
  hook_dst="$(resolve_hook_dst)" || return 0
  # Phase 150: under a configured core.hooksPath the consumer has deliberately
  # taken hooks out of Sysop's hands, so this check's premise ("the armed copy
  # drifted from the template") does not hold and its remedy (run
  # install_hooks.sh) is now a documented no-op. Report the arrangement instead
  # of nagging with an instruction that would do nothing — a gate a careful
  # reader should knowingly ignore is mis-specified, not merely noisy.
  #
  # Probed BEFORE the `-d "$hook_dst"` guard below: a core.hooksPath pointing at
  # a directory that does not exist is the state where git runs no hooks at all,
  # i.e. exactly when the consumer most needs to be told — and the -d guard
  # would otherwise return silently. Key-set, not non-empty, for the same
  # empty-string reason as arm_git_hooks.
  local hooks_path_cfg
  if hooks_path_cfg="$(git -C "$TARGET" config --get core.hooksPath 2>/dev/null)"; then
    hdr "armed-hook divergence (ISSUE-0007 safety check)"
    if [[ -n "$hooks_path_cfg" ]]; then
      note "not compared: core.hooksPath='$hooks_path_cfg' — your hooks are yours, not Sysop-managed"
      [[ -d "$hook_dst" ]] || note "⚠ that path does not exist — git is running NO hooks"
    else
      note "not compared: core.hooksPath is set to the empty string — git is running NO hooks"
    fi
    return 0
  fi
  [[ -d "$hook_dst" ]] || return 0
  local -a missing=() diverged=()
  local f base
  for f in "$hooks_src"/*; do
    [[ -f "$f" ]] || continue
    base="$(basename "$f")"
    if [[ ! -f "$hook_dst/$base" ]]; then
      missing+=("$base")
    elif ! cmp -s "$f" "$hook_dst/$base"; then
      diverged+=("$base")
    fi
  done
  (( ${#missing[@]} + ${#diverged[@]} == 0 )) && return 0

  hdr "armed-hook divergence (ISSUE-0007 safety check)"
  local b
  if (( ${#diverged[@]} > 0 )); then
    say "  ⚠ sysop/scripts/hooks/<base> differs from $(rel "$hook_dst")/<base>:"
    for b in "${diverged[@]}"; do
      say "      - $b"
    done
  fi
  if (( ${#missing[@]} > 0 )); then
    say "  ⚠ sysop/scripts/hooks/<base> present but not armed in $(rel "$hook_dst")/:"
    for b in "${missing[@]}"; do
      say "      - $b"
    done
  fi
  say ""
  say "  Why this matters: .git/hooks/ is not tracked by git, so a stale armed"
  say "  body fires (or doesn't) on the next commit with no diff to inspect."
  say ""
  say "  To re-arm after reconciling sysop/scripts/hooks/: bash $(rel "$TARGET")/sysop/scripts/install_hooks.sh"
}

install_convention_map() {
  hdr "convention_map.md"
  local -a srcs=("$REPO_ROOT/core/companion/convention_map.md")
  local pack
  for pack in "${SELECTED_PACKS[@]}"; do
    local f="$REPO_ROOT/packs/$pack/companion/convention_map.md"
    [[ -f "$f" ]] && srcs+=("$f")
  done
  concat_files "$TARGET/.claude/convention_map.md" 0 "${srcs[@]}"
  record "convention_map.md: core + ${#SELECTED_PACKS[@]} pack file(s) merged"
}

install_security_map() {
  hdr "security_map.md"
  local -a srcs=("$REPO_ROOT/core/companion/security_map.md")
  local pack
  for pack in "${SELECTED_PACKS[@]}"; do
    local f="$REPO_ROOT/packs/$pack/companion/security_map.md"
    [[ -f "$f" ]] && srcs+=("$f")
  done
  concat_files "$TARGET/.claude/security_map.md" 0 "${srcs[@]}"
  record "security_map.md: core + ${#SELECTED_PACKS[@]} pack file(s) merged"
}

install_checks_yml() {
  hdr "checks.yml"
  local -a srcs=("$REPO_ROOT/core/companion/checks.yml.fragment")
  local pack
  for pack in "${SELECTED_PACKS[@]}"; do
    local f="$REPO_ROOT/packs/$pack/companion/checks.yml.fragment"
    [[ -f "$f" ]] && srcs+=("$f")
  done
  concat_files "$TARGET/.claude/checks.yml" 1 "${srcs[@]}"
  record "checks.yml: core + ${#SELECTED_PACKS[@]} pack fragment(s) merged"
}

# Phase 123: build a loop-mode-filtered settings.json template. Sets the global
# LOOP_SETTINGS_TMP to the temp path (cleaned on EXIT). Call DIRECTLY, not in a
# command substitution, so the assignment survives in the parent shell. Filters
# permissions.allow to the loop subset (LOOP_ONLY_SPEC § "Leg 1 findings") and
# drops the hooks block (both Sysop hooks are lifecycle-only). Non-zero on failure.
# ── Phase 255 (`Q-381`): the default-branch allow rule ──────────────────────
#
# `.claude/settings.json` seeds `Bash(git reset --hard origin/main)` for
# `/review-close` Step 6 under `pr` policy. It is the only literal-branch rule
# in the template and the only `git reset` grant at all, and it is an EXACT
# match: "a rule with no `*` matches one exact command" (Claude Code
# permissions doc). So on a `master`-default consumer it binds nothing once the
# skill stops emitting the literal `main` — Step 6 is then prompted or denied.
#
# **Why substitution and not a wildcard.** The obvious widening,
# `Bash(git reset --hard origin/:*)`, DOES NOT BIND: the docs state the `:*`
# form "is only recognized at the end of a pattern", and mid-pattern the colon
# is a literal character. The spelling that does bind, `origin/*`, also matches
# `git reset --hard origin/main~50` — it widens the tree's only destructive
# grant from one ref to any revision expression, and an allow rule fully
# authorizes at the permission layer (the auto-mode classifier is a separate
# gate that overrides allow rules for a few known-destructive shapes, WORKFLOW
# § 8.2a — narrowness is what protects this one). Substituting the
# consumer's own branch keeps the grant exactly as narrow as it is today while
# making it correct off `main`.
#
# Sets BRANCH_SETTINGS_TMP to the temp path (cleaned on EXIT) and returns 0 when
# a rewrite happened; returns 1 when none was needed or possible, in which case
# the caller keeps the template as-is. A stale rule costs a prompt, never a
# break, so failing to resolve is a note rather than an abort.
# `Q-381`/`M4`: drop `git reset --hard origin/<name>` grants this installer seeded on an
# earlier run whose <name> is no longer this repo's default branch. Scoped tightly on
# purpose — a rule of any other shape, or one naming the CURRENT default, is untouched.
_prune_stale_branch_grants() {
  local dst="$1" branch=""
  branch="$(bash "$REPO_ROOT/core/companion/scripts/default_branch.sh" "$TARGET" 2>/dev/null)" || return 0
  [[ -n "$branch" ]] || return 0
  python3 - "$dst" "$branch" <<'PRUNEPY' || return 0
import json, re, sys
dst, branch = sys.argv[1], sys.argv[2]
try:
    with open(dst) as f:
        data = json.load(f)
except (OSError, UnicodeDecodeError) as e:
    sys.exit(f"{dst}: could not be read ({type(e).__name__}: {e})")
perms = data.get("permissions", {})
allow = perms.get("allow", [])
keep, dropped = [], []
pat = re.compile(r"^Bash\(git reset --hard origin/([^)\s]+)\)$")
for rule in allow:
    m = pat.match(rule)
    if m and m.group(1) != branch:
        dropped.append(rule)
        continue
    keep.append(rule)
if not dropped:
    sys.exit(1)
perms["allow"] = keep
data["permissions"] = perms
with open(dst, "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
print("\n".join(dropped))
PRUNEPY
  return 0
}

_branch_settings_template() {
  local src="$1" branch=""
  branch="$(bash "$REPO_ROOT/core/companion/scripts/default_branch.sh" "$TARGET" 2>/dev/null)" || return 1
  [[ -n "$branch" && "$branch" != "main" ]] || return 1
  # A branch name may legally contain characters that break an allow rule. `(` and `)`
  # terminate the `Bash(...)` form, so `origin/rel)ease` yields a malformed rule that binds
  # NOTHING, silently — the exact failure mode this whole function exists to prevent.
  # `satisfied()` in tests/test_permission_surface_drift.py already assumes parens cannot
  # appear (its pattern is `[^\s()]+`). Refuse rather than seed an inert grant; the
  # template's literal then stays and the caller's note explains it.
  case "$branch" in
    *[\(\)]*|*[[:space:]]*)
      note "default branch name '$branch' cannot be expressed as an allow rule — keeping the template's"
      return 1 ;;
  esac
  BRANCH_SETTINGS_TMP="$(mktemp "${TMPDIR:-/tmp}/sysop-branch-settings.XXXXXX")" || return 1
  python3 - "$src" "$BRANCH_SETTINGS_TMP" "$branch" <<'BRANCHPY' || return 1
import json, sys
src, out, branch = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    with open(src) as f:
        data = json.load(f)
except (OSError, UnicodeDecodeError) as e:
    sys.exit(f"{src}: could not be read ({type(e).__name__}: {e})")
perms = data.get("permissions", {})
allow = perms.get("allow", [])
# Rewrite by exact string, not by regex over the file: the rule is a JSON value
# and the surrounding document must survive apart from it.
old = "Bash(git reset --hard origin/main)"
new = "Bash(git reset --hard origin/%s)" % branch
if old not in allow:
    # The template no longer carries the rule this function exists to fix.
    # Fail rather than write an unchanged temp that silently claims success.
    sys.exit(1)
perms["allow"] = [new if r == old else r for r in allow]
data["permissions"] = perms
with open(out, "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
BRANCHPY
  # NO second "did it actually change?" check here, and that is deliberate. The author's
  # battery added a `cmp -s "$src" "$BRANCH_SETTINGS_TMP" && return 1` backstop and called
  # it belt-and-braces; two round lenses then showed it was untested, and tracing the
  # preconditions showed it was UNREACHABLE: the early return above guarantees
  # `branch != main`, the heredoc `sys.exit(1)`s unless the old rule is present, and the
  # new rule therefore always differs from the old — so the file always differs and `cmp`
  # was always false. A guard that cannot fire is the "shipped inert" class this repo keeps
  # filing against itself, so it is gone rather than left looking like protection. The
  # heredoc's exit IS the whole mechanism, and it is the arm the tests cover.
  return 0
}

_loop_settings_template() {
  local src="$1"
  LOOP_SETTINGS_TMP="$(mktemp "${TMPDIR:-/tmp}/sysop-loop-settings.XXXXXX")" || return 1
  python3 - "$src" "$LOOP_SETTINGS_TMP" <<'PY' || return 1
import json, sys
src, out = sys.argv[1], sys.argv[2]
# Filtering the master template by this keep-set is fail-closed: if a master rule
# string is renamed, loop mode drops it and tests/test_install_loop_mode.py catches it.
LOOP_ALLOW = {
    # Phase 152. Required by BOTH loop-mode review skills at Step 7: `git add
    # review_tasks_archive.md 2>/dev/null` is a plain add of a path no literal rule covers (its
    # sibling `review_tasks.md` has its own rule). Phase 153 extended what this rule buys: the
    # Step 2a coverage commit and the Step 9/9b promotion+demotion staging all used to sit inside
    # `for … done` loops — `for`/`done` are not documented command separators, so no rule matched
    # them whatever was seeded — and each is now one plain `git add -A -- <path>` per candidate
    # path, which this rule covers. It does NOT cover the lifecycle skills' `cd … && git add …`.
    "Bash(git add:*)",
    "Bash(git add review_tasks.md)",
    # Q-665/Q-079 (Phase 420): the space before `*` is required. Measured under `dontAsk`, the
    # old `Bash(git commit -m docs:*)` bound no spelling of a `docs:` commit, quoted or not.
    "Bash(git commit -m \"docs: *)",
    # Q-588 (Phase 333): both review skills place each isolated agent at the commit under review
    # with `git worktree add <dir> --detach <sha>` when run off the default branch, and remove it
    # with `git worktree remove <dir>` after. Bare form only: a `git -C` spelling binds neither.
    "Bash(git worktree add:*)",
    "Bash(git worktree remove:*)",
    "Bash(bash sysop/scripts/run_checks.sh)",
    "Bash(bash sysop/scripts/run_checks.sh:*)",
    "Bash(bash sysop/scripts/install_hooks.sh)",
    # Phase 368: loop mode arms the pre-merge-commit hook and ships the resolver it sources, and
    # the hook's fallback warning — like four shipped skills — tells the operator to run this.
    "Bash(bash sysop/scripts/default_branch.sh)",
    # The post-install footer tells every consumer, in both modes, to run `bash
    # sysop/scripts/self_check.sh`, and until Phase 184 no rule of any shape covered it — so the
    # first thing a fresh loop-mode install prescribed was also the first prompt it hit.
    "Bash(bash sysop/scripts/self_check.sh)",
    "Bash(bash sysop/scripts/self_check.sh:*)",
    "Bash(bash sysop/scripts/sysop-update.sh)",
    "Bash(bash sysop/scripts/sysop-update.sh:*)",
    "Bash(python sysop/scripts/archive_review_tasks.py:*)",
    "Bash(python3 sysop/scripts/archive_review_tasks.py:*)",
    # Phase 220: `--check-headers` is prescribed by WORKFLOW.md, by `close_batch.sh`'s grep-fallback
    # warning and by the archiver's near-miss refusal — all three name it as the way to list the
    # offending headers, and loop mode ships this script.
    "Bash(python3 sysop/scripts/review_index.py:*)",
    "Bash(.venv/bin/python3 sysop/scripts/archive_review_tasks.py:*)",
    "Bash(python3 sysop/scripts/ingest_security_report.py:*)",
    "Bash(.venv/bin/python3 sysop/scripts/ingest_security_report.py:*)",
    # Phase 231: Step 3-0c's residual assignment. `/security-audit` is a loop skill and the
    # script ships in both modes, so a loop consumer must not get a prompt a full one avoids.
    "Bash(python3 sysop/scripts/security_partition.py:*)",
    "Bash(.venv/bin/python3 sysop/scripts/security_partition.py:*)",
    # Phase 386: Step 5f of both loop review skills runs this script, which was a heredoc over
    # the ~10,000-character limit `dontAsk` denies (`Q-665`). It ships in both modes.
    "Bash(python3 sysop/scripts/round_receipt.py:*)",
    # Phase 526 (`Q-804`): both review skills run `git_check.py nothing-staged "tasks/index.yml"`
    # before each of their commits, which are plain `git commit`s in the shared checkout. Loop
    # mode has no claims, but a full install's skills are the same text.
    "Bash(python3 sysop/scripts/git_check.py:*)",
    "Bash(python3 -c:*)",
    "Bash(python3 -:*)",
    # The give-back skills' auth gate. `gh` is NOT in Claude Code's built-in
    # read-only set (that set is `ls`/`cat`/… plus read-only forms of `git`), so
    # every gh invocation needs a rule — including this one (Phase 152).
    "Bash(gh auth status)",
    "Bash(gh issue list:*)",
    "Bash(gh issue create:*)",
    # Read-only visibility probe for the give-back skills' target repo
    # (_shared/upstream-repo.md § B). Shipped as an explicit rule rather than
    # relying on read-only auto-approval, so the primary path works under a
    # restricted permission set instead of silently degrading to the fallback.
    "Bash(gh repo view:*)",
    # Q-663 (Phase 377): `dontAsk` denies every file write no rule covers, in-project included,
    # and only `Edit(...)` rules admit the `Write` tool. `/report-issues` and
    # `/contribute-convention` ship in loop mode and stage under giveback/; `/report-issues` also
    # records the filing in the friction log.
    "Edit(/sysop/SYSOP_ISSUES.md)",
    "Edit(/sysop/runtime/giveback/**)",
    # Q-665 (Phase 420): both loop review skills write their ledger and their Step 8 convention
    # candidates with the `Write` tool, and `/security-audit` writes its Step 1 file list the
    # same way.
    "Edit(/review_tasks.md)",
    "Edit(/sysop/runtime/audit-scope.txt)",
    "Edit(/sysop/runtime/pending-docs/**)",
}
try:
    with open(src) as f:
        tmpl = json.load(f)
except (OSError, UnicodeDecodeError) as e:
    sys.exit(f"{src}: could not be read ({type(e).__name__}: {e})")
allow = [r for r in tmpl.get("permissions", {}).get("allow", []) if r in LOOP_ALLOW]
# hooks intentionally omitted (loop mode: both Sysop hooks are lifecycle-only).
with open(out, "w") as f:
    json.dump({"permissions": {"allow": allow}}, f, indent=2)
    f.write("\n")
PY
}

# `Q-671`. Removes from the consumer's settings.json what full mode seeded and loop
# mode does not: each allow rule in the full template that the loop subset lacks,
# any reset grant of the shape _prune_stale_branch_grants owns (seeded spelled for
# the repo's branch), and every hook command with a path token ending in
# `scripts/<name>` for a script the template's hooks run. The names come from the
# template, so a new hook is covered without editing this. A rule the consumer also wrote by hand is
# indistinguishable and goes too, which is why each removal is printed.
_strip_full_settings() {
  local src="$1" dst="$2" loop_set
  if ! _loop_settings_template "$src"; then
    err "full → loop: could not build the loop rule set — .claude/settings.json keeps its full-mode rules and hooks."
    err "  Remove the PermissionDenied and SubagentStop hooks naming sysop/scripts/ by hand: their scripts are being removed."
    return 0
  fi
  loop_set="$LOOP_SETTINGS_TMP"
  LOOP_SETTINGS_TMP=""
  # A file, not `$(…)`: bash 3.2 cannot parse a heredoc inside a command
  # substitution. stderr goes there too, so a failure line carries its reason.
  local out_f out rc=0
  out_f="$(mktemp "${TMPDIR:-/tmp}/sysop-strip.XXXXXX")" || { rm -f "$loop_set"; return 0; }
  python3 - "$src" "$loop_set" "$dst" "$DRY_RUN" >"$out_f" 2>&1 <<'STRIPPY' || rc=$?
import json, os, re, sys
src, loop_set, dst, dry = sys.argv[1:5]
def load(p):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        sys.exit(f"{p}: could not be read ({type(e).__name__}: {e})")
tmpl, loop, data = load(src), load(loop_set), load(dst)
if not isinstance(data, dict):
    sys.exit(f"{dst}: not a JSON object")
full = set(tmpl.get("permissions", {}).get("allow", []))
# The reset grant is seeded spelled for this repo's branch; `reset` covers every
# spelling, so the template's literal `origin/main` needs no rewrite here.
keep_set = set(loop.get("permissions", {}).get("allow", []))
reset = re.compile(r"^Bash\(git reset --hard origin/[^)\s]+\)$")
# A value of a shape the harness does not define is the consumer's to fix; leave it.
perms = data.get("permissions", {})
allow = perms.get("allow") if isinstance(perms, dict) else None
if not isinstance(allow, list):
    allow = None
removed = [r for r in (allow or [])
           if isinstance(r, str) and r not in keep_set and (r in full or reset.match(r))]
# A hook is Sysop's when a token of its command is a path ending in
# `scripts/<name>` for a script the template's hooks run: `$CLAUDE_PROJECT_DIR/
# sysop/scripts/<name>` today, `scripts/<name>` before Phase 128. Matching the
# name as a substring took a consumer's own `my_permission_denied_hook.py`.
names = set()
for entries in (tmpl.get("hooks") or {}).values():
    for e in entries:
        for h in e.get("hooks", []) or []:
            for tok in (h.get("command") or "").split():
                if tok.endswith((".py", ".sh")):
                    names.add(os.path.basename(tok))
def is_ours(cmd):
    for tok in (cmd or "").split():
        tok = tok.strip("\"'")
        for n in names:
            if tok == "scripts/" + n or tok.endswith("/scripts/" + n):
                return True
    return False
hooks = data.get("hooks")
dropped = []
if isinstance(hooks, dict) and names:
    for event in list(hooks):
        if not isinstance(hooks[event], list):
            continue
        entries = hooks[event]
        kept_entries = []
        for e in entries:
            sub = e.get("hooks") if isinstance(e, dict) else None
            if not isinstance(sub, list):
                kept_entries.append(e)
                continue
            ours = [h for h in sub if isinstance(h, dict) and is_ours(h.get("command"))]
            if not ours:
                kept_entries.append(e)
                continue
            dropped += ["%s: %s" % (event, h.get("command")) for h in ours]
            rest = [h for h in sub if h not in ours]
            if rest:
                kept_entries.append(dict(e, hooks=rest))
        if kept_entries:
            hooks[event] = kept_entries
        else:
            del hooks[event]
for r in removed:
    print("rule " + r)
for d in dropped:
    print("hook " + d)
if dry == "1" or not (removed or dropped):
    sys.exit(0)
if removed:
    perms["allow"] = [r for r in allow if r not in removed]
if isinstance(hooks, dict) and not hooks:
    del data["hooks"]
with open(dst, "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
STRIPPY
  out="$(cat "$out_f")"
  rm -f "$loop_set" "$out_f"
  if (( rc != 0 )); then
    err "full → loop: .claude/settings.json was not changed: $out"
    err "  Remove the full-mode rules and the hooks naming sysop/scripts/ by hand: their scripts are being removed."
    return 0
  fi
  local verb="removed"; [[ "$DRY_RUN" -eq 1 ]] && verb="would remove"
  if [[ -z "$out" ]]; then
    note "full → loop: no full-mode rule or hook to remove"
    return 0
  fi
  local n_rules n_hooks line
  n_rules="$(grep -c '^rule ' <<<"$out" || true)"
  n_hooks="$(grep -c '^hook ' <<<"$out" || true)"
  note "full → loop: $verb $n_rules full-mode allow rule(s) and $n_hooks hook(s); re-add any you wrote yourself:"
  while IFS= read -r line; do
    case "$line" in "rule "*|"hook "*) note "  $verb: ${line#* }" ;; esac
  done <<<"$out"
  record "permissions: $verb $n_rules full-mode rule(s) + $n_hooks hook(s) (full → loop)"
}

install_permissions() {
  hdr "permissions (.claude/settings.json)"
  local src="$REPO_ROOT/core/companion/.claude/settings.json"
  local dst="$TARGET/.claude/settings.json"
  # Notes name the TEMPLATE, never $src: the loop filter and the Q-381
  # default-branch filter both re-point $src at a tempfile, and a note reading
  # `merge: /var/folders/…/sysop-branch-settings.Krx3Gi` tells the consumer
  # their permissions came from somewhere they cannot look at. Pre-existing on
  # the loop-mode apply path; the Q-381 filter would have made it the norm.
  local src_display="$src"
  if [[ ! -f "$src" ]]; then
    note "skipping: template not found at $(rel "$src")"
    return 0
  fi
  ensure_dir "$(dirname "$dst")"

  # Phase 131 (round-4 cold read): say the allow-list's blast radius out loud at
  # install time — both cold readers flagged discovering the `git push` grants
  # only by reading the shipped JSON. Emitted on every path (fresh, merge,
  # dry-run) so no install applies the grant silently.
  if [[ "$INSTALL_MODE" == "loop" ]]; then
    note "allow-list: a small check/read-only subset, no hooks — no push, merge, or rebase"
    note "  grants; it does include 'git add' (the review skills stage their ledger),"
    note "  'git worktree add/remove' (to place review agents), and file edits to"
    note "  sysop/SYSOP_ISSUES.md and sysop/runtime/giveback/ (the give-back skills),"
    note "  review_tasks.md, sysop/runtime/audit-scope.txt and sysop/runtime/pending-docs/ (the"
    note "  review skills). Delete any rule you don't want."
  else
    note "allow-list: pre-authorizes the agent for Sysop's lifecycle git flow WITHOUT further"
    note "  prompts — including 'git push origin' and 'git push --force-with-lease' (the"
    note "  worktree close path), 'git add' (the review skills stage runtime-built paths),"
    note "  'git branch -D' + 'git reset --hard origin/main' (the pr-policy close), and file"
    note "  edits to Sysop's own records: tasks/index.yml, tasks/open/, review_tasks.md,"
    note "  sysop/SYSOP_ISSUES.md, sysop/runtime/giveback/ (the give-back skills), named"
    note "  paths under sysop/runtime/ (never locks/), and the close's project documents"
    note "  PROJECT_STATUS.md, CHANGELOG.md and UI_Iterations.md."
    note "  Review .claude/settings.json and delete any rule you don't want;"
    note "  '--mode loop' ships a small check/read-only subset instead."
  fi

  # `Q-671`: the merge below only ever adds, so on a full→loop downgrade the
  # full-only rules and Sysop's two hooks would stay, the hooks pointing at
  # scripts the sweep deletes. Strip them first; under --dry-run, list them.
  if [[ "$DOWNGRADE" -eq 1 && -f "$dst" ]]; then
    _strip_full_settings "$src" "$dst"
  fi

  # Loop mode: feed the copy/merge paths below a filtered template (loop
  # allow-subset, no hooks) so the existing logic is reused unchanged.
  if [[ "$INSTALL_MODE" == "loop" ]]; then
    # Under --dry-run, report the plan without building the temp (the write
    # would violate the dry-run contract, and the copy note would render the
    # raw /tmp path).
    if [[ "$DRY_RUN" -eq 1 ]]; then
      note "would write $(rel "$dst") (loop allow-subset: 34 rules, no hooks)"
      record_managed_path "$dst"
      record "permissions: would write $(rel "$dst") (loop allow-subset)"
      return 0
    fi
    # Fail CLOSED: if the filter can't be built, do NOT fall back to the full
    # master — that would over-grant the 130-rule allow-list AND re-add the hooks
    # block referencing scripts loop mode never installs (broken at runtime).
    # Skip settings.json instead (the consumer sees more permission prompts, but
    # no over-grant and no dangling hooks); the loud error keeps it visible.
    if _loop_settings_template "$src"; then
      src="$LOOP_SETTINGS_TMP"
    else
      err "loop settings-filter failed — NOT writing settings.json (refusing to ship full-mode permissions + hooks pointing at absent scripts in loop mode)."
      note "re-run the install, or add a minimal .claude/settings.json by hand."
      return 0
    fi
  fi

  # `Q-381`: re-point $src at a template whose default-branch allow rule names
  # THIS consumer's branch, and drop any stale sibling we seeded on an earlier install. Placed after the loop filter so both modes inherit
  # it, and before both write paths so the copy AND the merge get it for free.
  # Under --dry-run nothing is built: the temp path would render raw in the copy
  # note below, which is the same reason the loop filter skips it there.
  if [[ "$DRY_RUN" -eq 1 ]]; then
    _dbr="$(bash "$REPO_ROOT/core/companion/scripts/default_branch.sh" "$TARGET" 2>/dev/null || true)"
    if [[ -n "$_dbr" && "$_dbr" != "main" ]]; then
      note "would seed the reset grant as 'git reset --hard origin/$_dbr' (this repo's default branch)"
    elif [[ -z "$_dbr" ]]; then
      note "could not resolve this repo's default branch — the reset grant would keep 'origin/main'"
      note "  (a stale allow rule costs a prompt at /review-close Step 6, not a failure)"
    fi
    unset _dbr
  elif _branch_settings_template "$src"; then
    src="$BRANCH_SETTINGS_TMP"
    note "allow-list: reset grant seeded for this repo's default branch, not the literal 'main'"
  elif ! bash "$REPO_ROOT/core/companion/scripts/default_branch.sh" "$TARGET" >/dev/null 2>&1; then
    # `L7`: --dry-run warned here and the apply path was silent, so a consumer who
    # previewed and then applied lost the warning at exactly the moment it took effect.
    note "could not resolve this repo's default branch — the reset grant keeps 'origin/main'"
    # The explicit form, not `set-head --auto`: `--auto` fails on a bare origin whose
    # HEAD names an unpushed branch (`_git_lib.sh` measured it). And a name refused
    # as unsafe (`Q-383`) needs a rename, which no re-declaration fixes.
    note "  Fix with 'git remote set-head origin <branch>' (push the branch first if origin"
    note "  lacks it: set-head needs origin/<branch>), or rename a default branch whose name"
    note "  the resolver refused as unsafe. Until then /review-close stops at its first step,"
    note "  which resolves the same name and refuses rather than guessing."
  fi

  # The permissions merge below is a deliberate set-union, so it preserves rules the
  # consumer added — and, without this, every stale `git reset --hard origin/<name>` this
  # installer seeded on an earlier run. Measured by an independent lens: a pre-255 install
  # then two updates across a branch rename left THREE reset grants, with the note claiming
  # a seeding while `origin/main` sat untouched at the top of the file. Pruning is scoped to
  # rules of exactly this shape naming a branch that is NOT the current default: those are
  # ours, not the consumer's. Anything else in `allow` is left alone.
  if [[ "$DRY_RUN" -eq 0 && -f "$dst" ]]; then
    _prune_stale_branch_grants "$dst" || true
  fi

  if [[ ! -f "$dst" ]]; then
    do_or_say "copy: $(rel "$src_display") → $(rel "$dst")" cp "$src" "$dst"
    record_managed_path "$dst"
    record "permissions: wrote $(rel "$dst") (Sysop allow-list)"
    return 0
  fi

  # Existing settings.json present — merge permissions.allow (set-union, preserve
  # the user's existing rules, append Sysop rules not already present) AND
  # merge hooks.<event> entries (Phase 36: presence-keyed by Sysop's hook
  # script filename, so consumer customizations of the same event are preserved).
  note "merge: $(rel "$src_display") → $(rel "$dst") (existing file)"
  record_managed_path "$dst"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    record "permissions: would merge Sysop allow-list + hooks into $(rel "$dst")"
    return 0
  fi

  python3 - "$src" "$dst" <<'PY'
import json, sys
template_path, target_path = sys.argv[1], sys.argv[2]
def load(p):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, UnicodeDecodeError) as e:
        sys.exit(f"{p}: could not be read ({type(e).__name__}: {e})")
template, existing = load(template_path), load(target_path)

merged = dict(existing)

# --- permissions.allow set-union ---
permissions = dict(existing.get("permissions", {}))
existing_allow = list(permissions.get("allow", []))
template_allow = list(template.get("permissions", {}).get("allow", []))
seen = set(existing_allow)
combined = existing_allow + [r for r in template_allow if r not in seen]
permissions["allow"] = combined
merged["permissions"] = permissions

# --- hooks.<event> merge (Phase 36) ---
# Sysop's hook scripts are identified by filename so this stays robust
# against consumers reordering or wrapping commands. If any sub-hook entry
# under the event already references the Sysop filename, we leave the
# event alone (consumer has it / has customized it). Otherwise we append
# Sysop's template entries that reference one of our filenames.
SYSOP_HOOK_FILENAMES = ("permission_denied_hook.py", "parse_subagent_envelope.py")

def references_sysop(entry):
    for h in entry.get("hooks", []) or []:
        cmd = h.get("command", "") or ""
        if any(name in cmd for name in SYSOP_HOOK_FILENAMES):
            return True
    return False

template_hooks = template.get("hooks", {}) or {}
if template_hooks:
    existing_hooks = dict(existing.get("hooks", {}) or {})
    for event_name, template_entries in template_hooks.items():
        entries = list(existing_hooks.get(event_name, []))
        already_present = any(references_sysop(e) for e in entries)
        if already_present:
            continue
        for tmpl_entry in template_entries:
            if references_sysop(tmpl_entry):
                entries.append(tmpl_entry)
        existing_hooks[event_name] = entries
    merged["hooks"] = existing_hooks

with open(target_path, "w") as f:
    json.dump(merged, f, indent=2)
    f.write("\n")
PY
  record "permissions: merged Sysop allow-list + hooks into $(rel "$dst")"
}

install_served_models() {
  hdr "model roles (.claude/served_models.yml)"
  local src="$REPO_ROOT/core/companion/.claude/served_models.yml"
  local dst="$TARGET/.claude/served_models.yml"
  if [[ ! -f "$src" ]]; then
    note "skipping: template not found at $(rel "$src")"
    return 0
  fi
  # Sysop-owned role->model config (standard overwrite — it is Sysop's source of
  # truth for the default role mapping + served set and must refresh on a sunset;
  # copy_file records it as managed so the Phase 8 divergence check warns before
  # any consumer-edited copy is overwritten). Consumer overrides belong in the
  # never-overwritten .claude/served_models.local.yml (Sysop never writes that
  # file, so a consumer's role picks survive every update). Consumed by
  # resolve_skill_models.py (apply) and check_skill_models.py (validate).
  copy_file "$src" "$dst"
  record "model-roles: wrote $(rel "$dst") (role->model config; override in served_models.local.yml)"
}

# Phase 242 (Q-330, reported by a consumer): WHICH copy of check_skill_models.py runs the
# model-role gate decides whether its answer is about the consumer's mapping at
# all. `--dry-run` copies nothing, so the target's vendor dir still holds the
# checker from the consumer's LAST install; handing it a flag this Sysop added
# (`--managed-only`, Phase 223) makes argparse exit 2, and an exit-code-only
# reading reports that as the mapping being refused. The consumer is then told
# "your override would NOT be applied" on exactly the installs furthest behind —
# the ones most worth updating — and the documented reaction to that message is
# to abort. Reproduced end to end against a pre-Phase-223 install: dry-run said
# "would REFUSE", the real apply on the same tree said "APPLIED: 0 pin(s) ...
# resolved".
#
# Two independent fixes, because the defect has two independent causes:
#
#   1. Validate with the checker the update WOULD install — the SOURCE copy,
#      already on disk when the installer runs. This closed the whole version-skew
#      class rather than the --managed-only instance: any future flag change
#      would otherwise mint the same bug again.
#      **Superseded by Phase 244 (`Q-345`); corrected rather than deleted.** It
#      used to end "Both arms now use it, so the preview and the apply run the
#      same code against the same judge" — false since Phase 242's own round put
#      the apply arm back on the VENDORED copy, and doubly false now: the preview
#      runs NO checker, because the config and skills tree it would read are the
#      ones the update replaces. Only the apply invokes the gate.
#
#   2. Never read a checker that could not parse its own invocation as a verdict
#      on the mapping — in EITHER arm. The apply arm was not hypothetically
#      exposed: a consumer-modified check_skill_models.py is PRESERVED by the
#      Phase 24b divergence guard, so install_companion_scripts leaves the stale
#      copy in place and the gate reported "REFUSED (unreadable config)" — the
#      arm written specifically to stop conflating causes, conflating them.
#
# Phase 223 added the dry-run gate to close the mirror-image FALSE NEGATIVE (a
# dry-run printing "no-op under default mapping" while the real run refused).
# **Phase 244 re-opened that direction deliberately** — `Q-345` measured the gate
# reaching the wrong verdict in BOTH directions, because it judged the tree the
# update was about to replace, so the preview now states its limit instead. The
# accepted cost is the lost early warning. This comment used to cite
# `test_dry_run_previews_the_refusal` as holding one end; that test was replaced
# by `test_the_preview_states_uncertainty_instead_of_a_verdict`, and a shipped
# file citing a guard that no longer exists is the defect this line now avoids.
_model_role_checker_supports() {
  # Ask the checker to describe itself rather than pattern-matching argparse's
  # error text, which is localized and version-dependent. $1 python, $2 checker,
  # $3 the exact flag string.
  #
  # PYTHONDONTWRITEBYTECODE: `check_skill_models.py` top-level-imports
  # `_model_roles` and `migrate_skill_model`, so those run before argparse even
  # sees `--help`. Without this, every install leaves
  # `__pycache__/*.pyc` beside whichever copy was probed — and this arm can probe
  # the SOURCE clone, so the phase that added it started writing bytecode into
  # the Sysop checkout. That is Phase 212's discipline (already observed ten
  # lines below) broken one directory over; caught by the adversarial round, and
  # new because nothing ran the source checker before.
  # Q-347: capture, then match. As a pipeline this ran under `set -o pipefail`,
  # and `grep -q` exits at its first match — so a checker that prints the flag
  # early and a large help text after takes SIGPIPE, `pipefail` returns ITS
  # status, and a checker that DOES support the flag is reported as not
  # supporting it (rc 3 -> "applying it UNVALIDATED"). Demonstrated with a 4 MB
  # help text: the pipeline said unsupported, this form said supported, and both
  # agreed on the shipped 811-byte help. Not reachable with today's checker,
  # which is why the entry was filed rather than fixed there; the idiom is
  # mandated project-wide by convention_map.md, so it recurs.
  local _help
  _help="$(PYTHONDONTWRITEBYTECODE=1 "$1" "$2" --help 2>/dev/null)" || true
  grep -q -- "$3" <<<"$_help"
}

# Runs the model-role checker and classifies the outcome, so no caller has to
# infer one from an exit code that two different failures share.
# Args: <python> <checker> <skills> <config> <localcfg>
# Echoes the checker's combined output. Returns:
#   0 valid mapping | 1 invalid mapping | 2 unreadable config | 3 checker unusable
_check_model_roles() {
  local py="$1" checker="$2" skills="$3" config="$4" localcfg="$5"
  if ! _model_role_checker_supports "$py" "$checker" "--managed-only"; then
    # A checker that cannot START (a preserved consumer-modified `_model_roles.py`
    # missing a name the newer checker imports) also prints no flag. Name that cause
    # rather than the flag (Phase 381 round, lens 1: an ImportError was reported as
    # "does not accept --managed-only").
    local _why
    _why="$(PYTHONDONTWRITEBYTECODE=1 "$py" "$checker" --help 2>&1 >/dev/null | tail -1)" || true
    if [[ -n "$_why" ]]; then
      printf 'check_skill_models.py could not start (%s), so it cannot run this gate\n' "$_why"
    else
      printf '%s\n' "check_skill_models.py does not accept --managed-only, so it cannot run this gate"
    fi
    return 3
  fi
  local out rc=0
  out="$(PYTHONDONTWRITEBYTECODE=1 "$py" "$checker" \
        --root "$skills" --config "$config" --local "$localcfg" --managed-only 2>&1)" || rc=$?
  printf '%s\n' "$out"
  return "$rc"
}

# Which copy of the checker to run. Phase 242's adversarial round caught a cut
# using the SOURCE copy on the apply path, which introduced a worse defect than
# Q-330:
#
#   The checker is the JUDGE; `resolve_skill_models.py` (+ `_model_roles.py`) is
#   the EXECUTOR, and on the apply path the executor is always the VENDORED copy.
#   Both live at `sysop/scripts/*`, inside the Phase 24b preserve scope — so a
#   consumer-modified `_model_roles.py` is kept, and judging with the source
#   stack then certifies a mapping the vendored stack will not produce. Measured:
#   a consumer whose vendored `_model_roles.py` resolves every role to `best` got
#   `model: best` written across 21 files with a green install and no refusal,
#   where the previous release refused and left every pin at `opus`. `best` is
#   precisely the value the gate below exists to keep out.
#
# So: judge with the stack that will execute. `vendored` is the copy that runs
# beside the executor; a stale one is no longer a false refusal, because
# `_check_model_roles` classifies "cannot parse its own invocation" as rc 3
# rather than as a verdict — which is what makes that probe load-bearing rather
# than defensive. The source copy stays as the FALLBACK, for a target whose
# vendor dir is partial.
#
# Phase 244 removed the `source` mode. It existed for one caller — the dry-run
# preview's own judge — and `Q-345` retired that judge: every input the gate
# reads is target-side state the update replaces, so a preview cannot reach a
# verdict it can stand behind whichever copy it runs. With that caller gone the
# mode had none, and leaving it would leave a second, unused way to point the
# gate at the source stack — the exact repointing the paragraph above measures
# as `model: best` across 21 files. One mode, one meaning.
_model_role_checker_path() {
  local source_copy="$REPO_ROOT/core/companion/scripts/check_skill_models.py"
  local vendored_copy="$TARGET/sysop/scripts/check_skill_models.py"
  local first second
  case "${1:-}" in
    vendored) first="$vendored_copy"; second="$source_copy" ;;
    # No default. A caller that forgets the argument must fail loudly rather than
    # silently inherit whichever copy happened to be listed first.
    *) return 1 ;;
  esac
  if [[ -f "$first" ]]; then
    printf '%s\n' "$first"
    return 0
  fi
  if [[ -f "$second" ]]; then
    printf '%s\n' "$second"
    return 0
  fi
  return 1
}

# `--dry-run`'s half of the model-role step (Phase 244: `Q-345` § High + `Q-344`).
#
# Every input the gate reads is target-side state THIS RUN writes: the resolver
# ships to `sysop/scripts/`, the skills tree to `.claude/skills/`, and
# `served_models.yml` is a standard-overwrite managed path. `--dry-run` writes
# none of them, so a preview that ran the gate would judge the tree the update is
# about to REPLACE and print the answer as a verdict. Measured three ways, each
# on one target minutes apart:
#
#   (a) the source adds a model and the consumer takes the documented one-key
#       override (the flow Phase 95 created for `fable`): preview said
#       "would REFUSE ... (30 FAIL lines)", apply succeeded and wrote every pin.
#   (b) the source SUNSETS a model and the consumer maps a role to it: preview
#       said "no-op under default mapping", apply REFUSED.
#   (c) a partial install (skills tree present, Sysop skills missing — the state
#       `--update` repairs): preview said "would REFUSE ... (unreadable config)"
#       over a perfectly readable config, apply passed.
#
# (a) is the one that costs a consumer something: the documented reaction to
# "your override would NOT be applied" is to abort the update.
#
# So the preview states what it can stand behind and stops there. It is NOT a
# repointing, and the reason is narrower than the filing said — and narrower
# again than the first cut of this comment claimed. `--config` and `--local`
# COULD be made to describe the post-update merge: the consumer's
# `served_models.local.yml` is never overwritten, so it is already correct, and
# the source's `served_models.yml` is right here. For `--root` the first cut said
# the tree "cannot" be previewed. That is **cost, not impossibility, and only
# under `--mode loop` is it even cost** — in `full` mode `install_skills` copies
# `core/skills` verbatim, so the post-update tree IS the source tree, which this
# phase's execution lens demonstrated by running the checker against it and
# getting the apply's verdict. Under loop mode it is filtered by
# `LOOP_EXCLUDE_SKILLS`, and previewing it means a second copy of
# `install_skills`' selection rules — the same class of
# silently-wrong-about-the-future this function is being fixed for. Whether the
# full-mode case is worth a mode-dependent preview is a design question this
# phase had no mandate to answer; it is FILED, not decided here.
#
# The cost is stated and accepted (Wade, 2026-08-29): a consumer loses early
# warning of a genuinely bad mapping and meets it at apply, where the gate
# already refuses without touching a pin.
_preview_skill_models() {
  local localcfg="$1"
  local src_script="$REPO_ROOT/core/companion/scripts/resolve_skill_models.py"
  local src_config="$REPO_ROOT/core/companion/.claude/served_models.yml"
  local src_skills="$REPO_ROOT/core/skills"
  # `Q-344`: the shared precondition tests `$TARGET/...` for the resolver, the
  # skills tree and served_models.yml — all three of which THIS RUN installs. On
  # a fresh `--dry-run` none exists, so the preview printed
  # "skipping: resolver, skills tree, or served_models.yml not present" while the
  # apply on the same target resolved normally. Measured both ways, same tree.
  # What actually decides whether the step runs is whether THIS SOURCE ships the
  # three pieces, so that is what is tested.
  # Each input is present for the apply if THIS SOURCE installs it OR the TARGET
  # already has it from an earlier install. Testing only the target was `Q-344`;
  # testing only the source reversed the direction of the same false skip — a
  # source clone missing one of the three made the preview announce a skip the
  # apply did not take, demonstrated by this phase's own execution lens against a
  # source with `served_models.yml` deleted. Neither half is the predicate; the
  # disjunction is.
  if { [[ ! -f "$src_script" ]] && [[ ! -f "$TARGET/sysop/scripts/resolve_skill_models.py" ]]; } \
     || { [[ ! -d "$src_skills" ]] && [[ ! -d "$TARGET/.claude/skills" ]]; } \
     || { [[ ! -f "$src_config" ]] && [[ ! -f "$TARGET/.claude/served_models.yml" ]]; }; then
    note "would skip model-role resolution: neither this Sysop checkout nor the target has a resolver, skills tree, or served_models.yml"
    return 0
  fi
  if ! pick_python_with_yaml >/dev/null; then
    # Phase 242, kept — and honest here for a reason the rest of this arm is not.
    # PyYAML availability is a property of the CONSUMER'S environment, which this
    # run does not change, so the preview's answer IS the apply's answer. Before
    # Phase 242 this branch fell through to the benign "no-op under default
    # mapping" line, so the preview understated where the apply arm warns.
    if [[ -f "$localcfg" ]]; then
      note "⚠ no python3 with PyYAML — your served_models.local.yml override would NOT be applied (skills would keep default models). Install PyYAML and re-run."
    else
      note "would skip model-role resolution: no python3 with PyYAML available (default mapping is a no-op anyway)"
    fi
    return 0
  fi
  note "would resolve skill model-role markers via served_models.yml (+ served_models.local.yml where present)"
  # `--adopt` reaches this function too (`cmd_adopt` runs the pipeline under
  # DRY_RUN to compute managed_paths) and never applies anything, so it must not
  # forward-reference a step it will not take.
  [[ "$ADOPT_MODE" -eq 1 ]] && return 0
  # The second line has to cover EVERY outcome the apply arm can reach, and the
  # first cut did not: it said "a bad mapping is refused and every pin keeps its
  # current value" full stop, while THREE of the apply arm's outcomes (rc 3, an
  # undefined rc, and a checker missing from both trees) print `applying it
  # UNVALIDATED` and do rewrite pins. On the rc-3 path — a consumer whose vendored
  # checker is preserved-as-modified, which is `Q-330`'s own population — that
  # turned a TRUE early warning into a FALSE reassurance: measured at `440dc78`,
  # `model: best` landed across 21 files behind a preview promising the apply
  # would refuse it. Caught by this phase's own execution lens. A preview that
  # states a limit and then overstates what happens next has not stopped making
  # claims it cannot stand behind — it has moved them one sentence along.
  note "the mapping is NOT judged here — a preview would have to read the served_models.yml and skills tree that this update replaces."
  note "an install or update checks it instead: a mapping that is invalid, or that the gate cannot evaluate, is NOT applied and every pin keeps its current value — but if the gate itself cannot RUN, the run says so and applies the mapping UNVALIDATED."
}

# Phase 69: resolve the skills tree's role markers to concrete models. Skills
# ship pinning a ROLE (the set is `roles:` in served_models.yml); this rewrites each marked
# `model:` value to whatever served_models.yml (+ the consumer's never-overwritten
# served_models.local.yml) maps that role to. Runs AFTER install_skills (tree
# present), install_companion_scripts (resolver present), and install_served_models
# (config present). Under the default mapping it is a byte-for-byte no-op, so a
# default install does not diverge from source; it does real work only when a
# consumer remaps a role. A resolver error writes nothing (skills keep their
# shipped defaults), so this can only degrade gracefully — never half-apply.
resolve_skill_models() {
  hdr "resolve model roles"
  local script="$TARGET/sysop/scripts/resolve_skill_models.py"
  local skills="$TARGET/.claude/skills"
  local config="$TARGET/.claude/served_models.yml"
  local localcfg="$TARGET/.claude/served_models.local.yml"
  # The preview runs BEFORE the target-side precondition below, on purpose: that
  # precondition tests for files THIS RUN creates, which is `Q-344`. See
  # _preview_skill_models for the source-side test it uses instead.
  if [[ "$DRY_RUN" -eq 1 ]]; then
    _preview_skill_models "$localcfg"
    return 0
  fi
  if [[ ! -f "$script" || ! -d "$skills" || ! -f "$config" ]]; then
    note "skipping: resolver, skills tree, or served_models.yml not present"
    return 0
  fi
  local _py
  if ! _py="$(pick_python_with_yaml)"; then
    if [[ -f "$localcfg" ]]; then
      note "⚠ no python3 with PyYAML — your served_models.local.yml override will NOT be applied (skills keep default models). Install PyYAML and re-run."
    else
      note "skipping: no python3 with PyYAML available to resolve model roles (default mapping is a no-op anyway)"
    fi
    return 0
  fi
  # Phase 223: validate the MAPPING before applying it. `check_skill_models.py`
  # judges what each role resolves to, not what a pin currently holds, so it is
  # meaningful before the rewrite — and before is the only place it helps. A role
  # governing an inline pin must resolve to a value the Agent tool's `model` enum
  # accepts; `best`, `inherit` and full model ids are rejected at spawn time, so
  # applying such a mapping hands the consumer skills that fail mid-run with a
  # green install behind them. Refusing here leaves every pin at its working
  # value, which is this function's stated contract ("degrade gracefully — never
  # half-apply"). The gate exists because Phase 223's round found the arm had no
  # invoker on the one path that creates the defect: `--update` after editing
  # served_models.local.yml, which is the remedy the docs themselves prescribe.
  # The VENDORED checker — the copy that runs beside the executor. Phase 244
  # removed the dry-run arm's SOURCE-checker judge (`Q-345`), so this is now the
  # only invocation of the gate in the installer, and `_model_role_checker_path`
  # has only the one mode. The source copy remains as this call's fallback, for a
  # target whose vendor dir is partial.
  #
  # The rc vocabulary is TOTAL, and that is `Q-346` leg 3: this arm used to read
  # `-eq 3` then `-ne 0`, so every exit code outside {0,1,2,3} became a refusal —
  # a verdict invented out of a code the gate does not understand. Unreachable
  # with today's checker (0/1/2 only), and the point is that a future one degrades
  # to "no verdict" instead of to "your mapping is wrong". Only rc 1 is a verdict.
  local _checker _skips_shown=0
  if _checker="$(_model_role_checker_path vendored)"; then
    local _chk _rc=0
    _chk="$(_check_model_roles "$_py" "$_checker" "$skills" "$config" "$localcfg")" || _rc=$?
    case "$_rc" in
      0)
        # The mapping resolves; fall through to the rewrite. `Q-349`: a pass over a partial
        # scan says so. The checker's green line then ends `(<what> skipped).` and its
        # `note:` lines name the files and directories; this arm used to discard both.
        local _ok="" _scope="" _l
        while IFS= read -r _l; do
          if [[ "$_l" == "OK: "* ]]; then _ok="$_l"; fi
        done <<<"$_chk"
        if [[ "$_ok" == *" skipped)." ]]; then
          _scope="${_ok##*") ("}"
          _scope="${_scope%")."}"
        fi
        if [[ -n "$_scope" && "$_scope" != "$_ok" ]]; then
          note "⚠ the model-role check passed over what it could read ($_scope):"
          while IFS= read -r _l; do
            if [[ "$_l" == "note: "* ]]; then printf '    %s\n' "$_l"; fi
          done <<<"$_chk"
          record "model-roles: check passed over what it could read ($_scope; see warning above)"
          _skips_shown=1
        fi
        ;;
      1)
        # The one real verdict: the checker read everything it needed and the
        # mapping is wrong. Refusing leaves every pin at its working value.
        # `Q-295`: this said "your override was NOT applied; skills are at Sysop's shipped
        # defaults, which are valid" — false with no override, and false for the pin that
        # failed when it is the consumer's own (`Q-700`). install_skills has already copied
        # Sysop's skills with their shipped pins, so an override an earlier update applied
        # is undone here (Phase 441's round, lens A); the checker's lines say what to fix.
        local _ovr=""
        [[ -f "$localcfg" ]] && _ovr=" — $(rel "$localcfg") was NOT applied"
        note "⚠ model-role mapping REFUSED (invalid mapping)${_ovr} — Sysop's skills are at their shipped models, and an override an earlier update applied is undone until the check passes; it names each failing pin and where to fix it:"
        printf '%s\n' "$_chk" | sed 's/^/    /'
        record "model-roles: refused (invalid mapping; see warning above)"
        return 0
        ;;
      2)
        # `Q-346` leg 2. rc 2 is FOUR states — config not found, root not a
        # directory, a malformed config, and an empty population — and none of
        # them is a verdict on the mapping. The old headline asserted both halves
        # wrongly at once ("REFUSED", "unreadable config"): `Q-345`'s reproduction
        # (c) hit it on a partial install, over a perfectly readable config. The
        # checker's own diagnostic names the real cause, so the headline stops
        # guessing at one and the payload carries it.
        #
        # The control flow is deliberately UNCHANGED: rc 2 still declines to
        # apply. Only the claim moves. A gate that could not read its inputs is
        # not a licence to rewrite pins.
        note "⚠ cannot evaluate the model-role mapping — the gate could not read what it needs, so nothing is claimed about your mapping. The mapping was NOT applied; your skills are at Sysop's shipped defaults:"
        printf '%s\n' "$_chk" | sed 's/^/    /'
        record "model-roles: not applied (gate could not read its inputs; see warning above)"
        return 0
        ;;
      3)
        # An unusable checker is not a refusal. Saying so plainly beats inventing a
        # verdict, which is the whole of Q-330.
        note "⚠ cannot validate the model-role mapping — applying it UNVALIDATED. The gate could not run, so nothing is claimed about your mapping:"
        printf '%s\n' "$_chk" | sed 's/^/    /'
        record "model-roles: applied UNVALIDATED (gate could not run; see warning above)"
        ;;
      *)
        note "⚠ the model-role gate exited $_rc, which is not one of its defined outcomes — nothing is claimed about your mapping; applying it UNVALIDATED:"
        printf '%s\n' "$_chk" | sed 's/^/    /'
        record "model-roles: applied UNVALIDATED (gate returned undefined exit $_rc; see warning above)"
        ;;
    esac
  else
    # Every other skip in this function says so. A silent fail-open here would
    # hand a consumer with a partial vendor dir the rewrite with no gate and no
    # word about it — which is the state the gate was added to end.
    # Phase 242: the condition widened to "neither the source tree nor the vendor
    # dir has it", so the message says that rather than naming only one of them.
    note "⚠ check_skill_models.py not present in the source tree or the vendor dir — applying the mapping UNVALIDATED"
    # `Q-346` leg 4: the rc-3 sibling above writes a `record` and this branch did
    # not, so the install summary read `model-roles: APPLIED: …` with no trace
    # that the gate had been skipped. The warning scrolls; the summary is what a
    # consumer reads back.
    record "model-roles: applied UNVALIDATED (checker not present; see warning above)"
  fi

  local _out
  # PYTHONDONTWRITEBYTECODE: this is the one install-time python invocation that
  # runs FROM the vendor dir, so without it CPython leaves
  # `sysop/scripts/__pycache__/{_model_roles,migrate_skill_model}.cpython-*.pyc`
  # in the consumer's tree — which a consumer with no bytecode ignore then
  # tracks, and which `--update` rewrites on every run, dirtying a clean tree.
  # That is the failure Phase 148 closed for the lock file, one directory over.
  # Phase 212.
  if _out="$(PYTHONDONTWRITEBYTECODE=1 "$_py" "$script" --root "$skills" --config "$config" --local "$localcfg" --apply --quiet 2>&1)"; then
    MODEL_ROLES_APPLIED=1
    record "model-roles: $(printf '%s' "$_out" | tail -1)"
    # `Q-349`: the summary above carries the resolver's `(<what> skipped)`, and its `note:`
    # lines name what; `tail -1` drops them. Shown here unless the check already named them.
    case "$(printf '%s' "$_out" | tail -1)" in
      *" skipped).")
        if [[ "$_skips_shown" -eq 0 ]]; then
          local _rl
          note "⚠ the model-role rewrite skipped what it could not read:"
          while IFS= read -r _rl; do
            if [[ "$_rl" == "  note: "* ]]; then printf '    %s\n' "${_rl#  }"; fi
          done <<<"$_out"
        fi
        ;;
    esac
    # Phase 381 (`Q-675`): a resolver from before per-role efforts (a preserved
    # consumer-modified copy) applies the models and leaves every effort segment as
    # shipped, at exit 0. Its summary carries no `effort(s)` count; say so.
    case "$(printf '%s' "$_out" | tail -1)" in
      *"effort(s)"*) ;;
      *)
        MODEL_EFFORTS_APPLIED=0
        note "⚠ $(rel "$script") predates per-role efforts, so the \`efforts:\` in served_models.yml / served_models.local.yml were NOT applied; the skills keep their shipped effort segments. Revert your edit to that file and re-run the update to apply them."
        record "model-roles: efforts not applied (the resolver predates them; see warning above)"
        ;;
    esac
  else
    note "model-role resolution reported an issue (skills keep their default models):"
    printf '%s\n' "$_out" | sed 's/^/    /'
    record "model-roles: resolution skipped (see warning above)"
  fi
}

# `Q-676`: the role -> model -> effort table, with each role's reason and the one-key
# override, printed last in the summary of every install and update so a consumer meets
# the defaults before the first close rather than after the bill. The update is the path
# that matters: an installed consumer sees nothing else. The table is the checker's
# `--defaults` output, read from served_models.yml, never written here.
#
# It shows the local overlay only when the resolver applied it. On a refused or skipped
# mapping the skills keep the shipped models, and a table with the override in it would
# contradict the warning printed under "resolve model roles". The checker is the vendored
# copy, the one that judged the mapping. Any non-zero exit gets the one-line pointer instead,
# and the checker's stderr never reaches the summary: a preserved copy without `--defaults` is
# argparse's 2, and its 1 (the model-role check fails on the tree, e.g. a consumer's own marked
# skill pinning a value the gate refuses) would repeat the warning above. No python with PyYAML
# gets the pointer too.
print_model_defaults() {
  local config="$TARGET/.claude/served_models.yml"
  local localcfg="$TARGET/.claude/served_models.local.yml"
  [[ -f "$config" ]] || return 0
  local _pointer="Models: .claude/served_models.yml maps each skill role to a model; to change one, add the key to .claude/served_models.local.yml and run the update."
  local _py _checker _out _rc=0
  if ! _py="$(pick_python_with_yaml)" || ! _checker="$(_model_role_checker_path vendored)"; then
    say ""
    say "$_pointer"
    return 0
  fi
  local _local_arg="$localcfg"
  [[ "$MODEL_ROLES_APPLIED" -eq 1 ]] || _local_arg="$TARGET/.claude/served_models.local.yml.not-applied"
  _out="$(PYTHONDONTWRITEBYTECODE=1 "$_py" "$_checker" --defaults --config "$config" \
            --local "$_local_arg" --root "$TARGET/.claude/skills" 2>/dev/null)" || _rc=$?
  if [[ "$_rc" -ne 0 || -z "$_out" ]]; then
    say ""
    say "$_pointer"
    return 0
  fi
  say ""
  printf '%s\n' "$_out"
  if [[ "$MODEL_ROLES_APPLIED" -ne 1 && -f "$localcfg" ]]; then
    note "your served_models.local.yml is NOT in effect: the model-role step did not apply it (see its warning above); the table shows the shipped defaults."
  elif [[ "$MODEL_EFFORTS_APPLIED" -ne 1 && -f "$localcfg" ]] && grep -q '^efforts:' "$localcfg"; then
    note "your \`efforts:\` overrides are NOT in effect: the resolver predates them (see its warning above), so the skills keep their shipped effort segments."
  fi
}

install_semgrep() {
  hdr "semgrep rules + fixtures"
  local dst="$TARGET/.claude/semgrep"
  ensure_dir "$dst"

  # Core authoring README.
  local readme="$REPO_ROOT/core/companion/semgrep/README.md"
  if [[ -f "$readme" ]]; then
    copy_file "$readme" "$dst/README.md"
  fi

  local rules=0 fixtures=0
  local pack
  for pack in "${SELECTED_PACKS[@]}"; do
    local pack_sg="$REPO_ROOT/packs/$pack/companion/semgrep"
    [[ -d "$pack_sg" ]] || continue
    local f
    for f in "$pack_sg"/*.yaml; do
      [[ -f "$f" ]] || continue
      copy_file "$f" "$dst/$(basename "$f")"
      rules=$((rules + 1))
    done
    if [[ -d "$pack_sg/fixtures" ]]; then
      ensure_dir "$dst/fixtures"
      for f in "$pack_sg/fixtures"/*; do
        [[ -f "$f" ]] || continue
        copy_file "$f" "$dst/fixtures/$(basename "$f")"
        fixtures=$((fixtures + 1))
      done
    fi
  done
  record "semgrep: $rules rule(s), $fixtures fixture(s) copied to .claude/semgrep/"
}

# ─── friction log (Phase 13) ──────────────────────────────────
# Seed <target>/sysop/SYSOP_ISSUES.md on fresh install only. The file lives
# under the sysop/ vendor dir (Phase 128; it's a log *about the tool*) and is
# intentionally NOT recorded in MANAGED_PATHS — that non-management is the
# property that protects it from --update overwriting (Phase 8's overwrite gap
# can't touch what isn't tracked). If the file already exists, skip silently —
# consumers who hand-rolled one before Phase 13 shipped (BeanRider did) keep
# their version intact even on re-install.
seed_friction_log() {
  hdr "friction log"
  local dst="$TARGET/sysop/SYSOP_ISSUES.md"
  if [[ -f "$dst" ]]; then
    note "skip: $(rel "$dst") (already exists — left untouched)"
    return 0
  fi

  # Sanitize basename for the <consumer> heading. Strip trailing slashes;
  # if the result is empty, ".", or "..", fall back to the literal placeholder.
  local consumer
  consumer="$(basename "${TARGET%/}")"
  if [[ -z "$consumer" ]] || [[ "$consumer" == "." ]] || [[ "$consumer" == ".." ]]; then
    consumer="<consumer>"
  fi

  note "seed: $(rel "$dst") (project-owned; not in managed_paths)"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    return 0
  fi

  cat > "$dst" <<EOF
# Sysop Issues — ${consumer}

> Sysop friction logged from \`${consumer}\`. This file lives in the
> \`sysop/\` vendor dir and is project-owned by design — Sysop's
> \`install.sh --update\` never touches it.
> Project-owned after this initial seed; you can restructure freely.
>
> **What belongs here:** symptoms in sysop-shipped files, skills,
> install behavior, or workflow logic. NOT project-domain bugs (your
> parsers, your UI, your data model) — those belong in your project's
> own roadmap.
>
> **Positive signal counts too.** Something Sysop got notably right — a
> guardrail that fired correctly, a clear error, a step that just worked — is
> worth capturing so a later change doesn't quietly "fix" it. Log it as a
> \`[good]\` entry (positive-signal template below). \`/share-wins\` is what
> sends these upstream, as one aggregated comment you consent to per entry —
> **not** \`/report-issues\`, which files bugs and skips wins.
>
> Append entries newest-first. Numbering is local (\`ISSUE-NNNN\`); when
> referencing across repos, prefix with the project name
> (e.g., \`${consumer}#ISSUE-0001\`).

## Template

\`\`\`markdown
## ISSUE-NNNN — short title (YYYY-MM-DD)

**Status:** Open / Prompt-ready / Filed to Sysop / Fixed in ${consumer} <date> / Fixed in Sysop vX

### What happened
Repro steps + observed behavior. Quote skill names and step numbers from
the skill spec when the failure is mid-workflow. Include exact error text
where the agent can copy it.

### Diagnosis
Why this is a Sysop problem and not a project problem. Reference the
specific skill file, installer behavior, or template at fault by path.

### Proposed fix
Concrete change to Sysop. File paths, snippets, scope. If multiple
options exist, name each and pick a recommended one with reasoning.

### Verification
How Sysop's agent can confirm the fix works — usually a repro on a
fresh test repo with the broken state restored.

### Workaround in ${consumer} (if any)
What was done locally to unblock. Document so the workaround can be
reverted once Sysop ships the fix.
\`\`\`

## Template — positive signal (\`[good]\`)

\`\`\`markdown
## GOOD-NNNN — short title (YYYY-MM-DD)  [good]

**Status:** Good — keep

### What worked
What Sysop did right and why it mattered. Name the skill / installer step /
guardrail so the maintainer knows what to protect from a future change.
\`\`\`

---

<!-- Entries below. Newest first. -->
EOF
}

# Phase 123 (loop mode): emit one of the three <project>/CLAUDE.md scope sections
# the audit skills consume. Shared by the create-fresh and append-if-absent
# paths of seed_claude_md_stub so there is one source for the section bodies.
_claude_md_section() {  # $1 = scope | exclusions | security
  case "$1" in
    scope)
      cat <<'EOF'

## Scope mapping

<!-- Seeded by Sysop — fill in globs, then delete this comment.
     Map each area of the codebase to a glob so a review agent gets the right
     convention bullets. Example:
       - API / server code → `src/api/**/*.py`
       - UI components      → `src/components/**/*.tsx`
     Until you fill this in, /codebase-review has no scope to map. -->
EOF
      ;;
    exclusions)
      cat <<'EOF'

## Map coverage exclusions

<!-- Seeded by Sysop — globs the review/audit sweep should NOT flag
     as unmapped (generated code, vendored dirs, fixtures). Give each entry a
     one-line reason: Step 2a-0 checks that every top-level entry holding
     tracked code is either covered by a map section or excluded here WITH a
     reason, and reports the ones that aren't. Example:
       - `**/migrations/**` — generated by the ORM, reviewed at the model layer
       - `**/*.generated.ts` — codegen output, edit the schema instead -->
EOF
      ;;
    security)
      cat <<'EOF'

## Security-critical always-include files

<!-- Seeded by Sysop — files /security-audit must always review even
     if unchanged (auth, secrets handling, permission checks). Example:
       - `src/auth/**`
       - `src/**/permissions.py` -->
EOF
      ;;
  esac
}

# Phase 123 (loop mode), both modes since Phase 131 (round-4 cold read: the
# full-mode quickstart's `git add ... CLAUDE.md` hard-failed on bare repos, and
# the audit skills consume the same sections in full mode — /intake + the §6.1
# bootstrap append their own sections later and compose with this):
# ensure <project>/CLAUDE.md carries the three sections the
# audit skills consume — "Scope mapping" (/codebase-review + /security-audit
# Step 1), "Map coverage exclusions" (Step 2a), "Security-critical always-include
# files" (/security-audit Step 1). Two paths: create-fresh with all three when absent; otherwise
# append ONLY the sections whose header is missing (the ensure_runtime_gitignore
# append-only contract — never rewrite consumer-authored content). Header match is
# anchored so a mention in prose doesn't count as present. Fresh-install only
# (main gates on UPDATE_MODE==0). Not a managed path (project-owned).
seed_claude_md_stub() {
  hdr "CLAUDE.md scope sections"
  local dst="$TARGET/CLAUDE.md"

  if [[ ! -f "$dst" ]]; then
    note "seed: $(rel "$dst") (scope sections for the audit skills; project-owned)"
    if [[ "$DRY_RUN" -eq 1 ]]; then
      return 0
    fi
    {
      cat <<'EOF'
# CLAUDE.md

> Seeded by Sysop. The three sections below tell the review skills
> (`/codebase-review`, `/security-audit`) what to review and what to skip.
> Fill in the globs for your repo, then delete these notes. Everything else in
> this file is yours.
EOF
      _claude_md_section scope
      _claude_md_section exclusions
      _claude_md_section security
    } > "$dst"
    return 0
  fi

  # Existing CLAUDE.md — append only the absent sections, never rewriting.
  # Known v1 edges (documented, not handled — the preconditions are rare and a
  # fence-aware markdown parser in bash is disproportionate): a `## Scope mapping`
  # line at column 0 *inside a ``` code fence* reads as present (section skipped);
  # a header with trailing text (`## Scope mapping (draft)`) reads as absent (a
  # second stub is appended). If either bites, the consumer edits CLAUDE.md by
  # hand — the sections are documented in docs/install-and-update.md § Install modes.
  local added=0 key hdr
  for key in scope exclusions security; do
    case "$key" in
      scope)      hdr="## Scope mapping" ;;
      exclusions) hdr="## Map coverage exclusions" ;;
      security)   hdr="## Security-critical always-include files" ;;
    esac
    if grep -qE "^${hdr}[[:space:]]*$" "$dst"; then
      continue
    fi
    [[ "$DRY_RUN" -eq 0 ]] && _claude_md_section "$key" >> "$dst"
    added=$((added + 1))
  done
  if (( added > 0 )); then
    note "append: $added absent scope section(s) → $(rel "$dst") (audit-skill sections; existing content untouched)"
  else
    note "skip: $(rel "$dst") already carries the three scope sections"
  fi
}

# Scaffold tasks/ hybrid task system (Phase 16). Two separate write modes:
#   1. tasks/schema.md, tasks/README.md — managed paths (Sysop owns the
#      shape). Copy on every install/update; `--update` reconcile path
#      handles consumer edits via Phase 8's divergence check.
#   2. tasks/index.yml — consumer-owned, seed-once. Same skip-if-exists
#      contract as seed_friction_log: NOT in managed_paths, never
#      overwritten on `--update`. Consumers fill in phases + tasks; the
#      `--update` overwrite gap can't touch what isn't tracked.
#   3. tasks/{open,deferred,archive}/ — directory shells with .gitkeep so
#      the layout exists from day one. The .gitkeep files are managed
#      paths but contain no semantic content; they're safe to overwrite.
# Ensure the consumer .gitignore ignores Sysop's runtime-artifact home
# (Phase 99, tester round; consolidated Phase 133). Runtime dirs hold transient
# orchestration state that a stray `git add -A` would otherwise commit into
# project history. As of Phase 133 they all live under ONE vendor-namespaced
# home, so a single ignore entry covers them. The list has grown past the
# original four: Phase 143 added pending-rounds/, 149 round-receipts/, and
# 159b split parked/ out of auto-build/.
#   sysop/runtime/subagent-envelopes/  in-flight SubagentStop envelope JSON (Phase 37)
#   sysop/runtime/auto-build/          /auto-build per-worktree park-verdict scratch (review.md)
#   sysop/runtime/parked/              parked-task plan + adversarial-verdict archive (Phase 65a, renamed Phase 159b)
#   sysop/runtime/pending-docs/        deferred documentation drafts (/document-work Step 3)
#   sysop/runtime/locks/               in-progress task locks (claim_task.sh; Phase 32)
#   sysop/runtime/pending-rounds/      open review-round markers (Phase 143)
#   sysop/runtime/round-receipts/      closed rounds' Tier-0 coverage ledgers (Phase 149)
#   sysop/runtime/close/               /review-close --prepare run directories (Phase 363)
#   sysop/runtime/giveback/            give-back skills' staged body files (Phase 377)
# The guarantee must hold: /review-close Step 2a derives its `dirty` verdict
# from `git status --porcelain`, so an un-ignored lock or pending-doc makes a
# clean branch read dirty → auto-SKIP → the close silently refuses (Phase 99.1
# / the tester repo's own internal tracker #10). A drift-guard test
# (tests/test_install_runtime_gitignore.py) greps the skills for every dir they
# assert is gitignored and fails if this entry doesn't cover it.
# Loop mode uses the same entry: the audit skills' Step 8 promotion-deferral
# writes sysop/runtime/pending-docs/ (leg-5 dogfood finding), and the single
# sysop/runtime/ line adds no dead per-dir entries to the enumerated footprint.
# Idempotent + update-safe: append-only, one full-line entry each, skip any
# already present. .gitignore is CONSUMER-OWNED, so we NEVER rewrite existing
# entries — only append missing ones (a pre-133 install's four old dot-dir
# entries are left in place: dead but harmless, and removing consumer-file
# lines would break the append-only contract). Runs on fresh install AND
# --update, so a .gitignore that pre-dates the install (or was hand-edited
# later) still gets the guarantee.
ensure_runtime_gitignore() {
  hdr "runtime-artifact gitignore"
  local gi="$TARGET/.gitignore"
  # `sysop/**/__pycache__/` and not `sysop/scripts/__pycache__/`: the pre-scan
  # imports `run_checks/*`, so the larger of the two caches is one level deeper
  # (`sysop/scripts/run_checks/__pycache__/`, 11 files; 12 counting `_log` in the
  # shallow one). Naming only the shallow
  # path leaves that one untracked-and-unignored, which is the shape the filing
  # proposed. The glob covers both plus any vendor subdir added later. Phase 212.
  # `.claude/review_index.json.*.tmp` is a separate entry, not covered by the
  # line above: the literal path does not match `review_index.json.<pid>.tmp`.
  # Phase 258 PID-qualified that tempfile and a round measured the consequence —
  # a killed writer leaks a file that is untracked AND unignored, one per pid,
  # accumulating in the consumer's `git status`. The writer now cleans up in a
  # `finally`, so this covers only the crash it cannot reach (SIGKILL mid-write).
  local -a want=("sysop/runtime/" ".claude/review_index.json" ".claude/review_index.json.*.tmp" "sysop/**/__pycache__/")
  local -a missing=()
  local entry
  for entry in "${want[@]}"; do
    if [[ -f "$gi" ]] && grep -qxF "$entry" "$gi" 2>/dev/null; then
      continue
    fi
    missing+=("$entry")
  done
  if (( ${#missing[@]} == 0 )); then
    note "already ignored: ${want[*]}"
    return 0
  fi
  note "gitignore: appending ${#missing[@]} Sysop runtime artifact(s) → $(rel "$gi")"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    return 0
  fi
  {
    # If the file exists and its last byte is not a newline, start fresh so we
    # never glue our first entry onto the consumer's last line.
    if [[ -f "$gi" && -s "$gi" && -n "$(tail -c1 "$gi")" ]]; then
      printf '\n'
    fi
    # Add the section header only the first time (no prior Sysop block).
    if [[ ! -f "$gi" ]] || ! grep -qF "# Sysop runtime artifacts" "$gi" 2>/dev/null; then
      printf '# Sysop runtime artifacts (transient orchestration state)\n'
    fi
    for entry in "${missing[@]}"; do
      printf '%s\n' "$entry"
    done
  } >> "$gi"
}

# ─── Phase 212: untrack vendored bytecode a previous install left behind ───
# A gitignore rule does nothing for a file that is ALREADY tracked, so for every
# consumer who ran a pre-212 install the entry above arrives and changes
# nothing: `--update` still rewrites the .pyc and still dirties a clean tree.
# The population that needs this is exactly the population the rule cannot help.
#
# `git rm -r --cached` unstages without touching the working tree, so nothing is
# deleted from disk — the files simply stop being tracked, and the new ignore
# rule then keeps them out. Scoped to the vendor dir Sysop owns (Phase 128); a
# consumer's own bytecode elsewhere is none of our business.
untrack_vendor_bytecode() {
  # Not a git repo (or git absent) → nothing is tracked, nothing to do.
  git -C "$TARGET" rev-parse --git-dir >/dev/null 2>&1 || return 0

  # `:(glob)` is REQUIRED and is not decoration. git's default pathspec syntax
  # gives `**` no special meaning, so a bare `sysop/**/__pycache__/*` matches
  # from depth 1 only and silently misses `sysop/__pycache__/`. The gitignore
  # rule above uses gitignore syntax, where `**` DOES span zero directories —
  # so the two halves of this fix disagreed about their own population until
  # the review round measured it. Verified: bare matches 2 of 3 fixtures,
  # `:(glob)` matches 3 of 3.
  local -a tracked=()
  while IFS= read -r -d '' f; do
    [[ -n "$f" ]] && tracked+=("$f")
  done < <(git -C "$TARGET" ls-files -z -- ':(glob)sysop/**/__pycache__/*' 2>/dev/null)

  (( ${#tracked[@]} == 0 )) && return 0

  hdr "vendored bytecode untrack (Phase 212)"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    note "would untrack ${#tracked[@]} tracked bytecode file(s) under sysop/ (kept on disk)"
    return 0
  fi
  # `-f` because a `.pyc` that is staged AND then re-modified (ordinary: a
  # `git add -A` followed by any run that imports the module) makes git refuse
  # the whole all-or-nothing removal with "staged content different from both
  # the file and the HEAD". `--cached` means the index only — the working-tree
  # file is never touched, with or without `-f`, which is what makes forcing
  # safe here rather than merely convenient.
  local _rm_err
  if _rm_err="$(git -C "$TARGET" rm -r --cached -f --quiet \
                    -- ':(glob)sysop/**/__pycache__/*' 2>&1)"; then
    note "untracked ${#tracked[@]} bytecode file(s) under sysop/ — files kept on disk"
    note "  commit this alongside the .gitignore entry; until you do, they show"
    note "  as staged deletions in \`git status\`."
    record "bytecode: untracked ${#tracked[@]} vendored .pyc"
  else
    # Surface git's own words. The first cut printed a remedy byte-identical to
    # the command that had just failed AND swallowed stderr, so the consumer saw
    # neither why it failed nor git's own "(use -f to force removal)" hint.
    note "⚠ could not untrack vendored bytecode. git said:"
    printf '%s\n' "$_rm_err" | sed 's/^/      /'
    note "  Nothing was changed. Remove it by hand with:"
    note "    git rm -r --cached -f -- ':(glob)sysop/**/__pycache__/*'"
  fi
}

install_tasks_scaffold() {
  hdr "tasks/ scaffold (Phase 16)"
  local tasks_dst="$TARGET/tasks"
  ensure_dir "$tasks_dst"
  ensure_dir "$tasks_dst/open"
  ensure_dir "$tasks_dst/deferred"
  ensure_dir "$tasks_dst/archive"

  # Schema docs (managed).
  copy_file "$REPO_ROOT/core/companion/tasks/schema.md" "$tasks_dst/schema.md"
  copy_file "$REPO_ROOT/core/companion/tasks/README.md" "$tasks_dst/README.md"

  # .gitkeep for each subdir (managed; tracks the directory shape).
  local sub
  for sub in open deferred archive; do
    if [[ "$DRY_RUN" -eq 0 ]] && [[ ! -f "$tasks_dst/$sub/.gitkeep" ]]; then
      : > "$tasks_dst/$sub/.gitkeep"
    fi
    record_managed_path "$tasks_dst/$sub/.gitkeep"
  done

  # index.yml — consumer-owned; skip if it already exists.
  local idx="$tasks_dst/index.yml"
  if [[ -f "$idx" ]]; then
    note "skip: $(rel "$idx") (already exists — left untouched)"
    record "tasks/: schema.md + README.md (managed); index.yml left as-is"
    return 0
  fi

  note "seed: $(rel "$idx") (project-owned; not in managed_paths)"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    record "tasks/: schema.md + README.md (managed); index.yml seeded (skipped in dry-run)"
    return 0
  fi

  # The seed carries NO comments, on purpose (Phase 201). Every writer of this
  # file — /claim-task Step 4a, /auto-build Step 5.1, claim_task.sh --release,
  # claim_task.sh --commit-claim, /review-close Step 4c,
  # backfill_completed_dates.py, clear_user_action.py — rewrites it whole via
  # yaml.safe_dump, which strips every comment. A seeded reference block is
  # therefore destroyed by the first whole-file write, on every install: that is
  # /intake's `Write` on a fresh project (the documented on-ramp) and the first
  # /claim-task otherwise. Either way the guidance that used to live here survived
  # exactly until it was first used.
  # It lives in tasks/README.md § "Authoring an entry by hand" instead, which is
  # a managed path — refreshed by --update rather than reserialized away.
  cat > "$idx" <<'EOF'
schema_version: 1

phases:
  - number: 1
    title: "Initial phase"
    status: in_progress
    current_focus: true
    sprint_note: |
      Replace this with your first sprint's narrative.
      Multi-line block scalar; supports markdown.

tasks: []
EOF
  record "tasks/: schema.md + README.md (managed); index.yml seeded; open/, deferred/, archive/ created"
}

# `Q-671`: fills the caller's `_live` with every claim a downgrade would strand.
# A lock file in either place one is written: claim_task.sh and batch_work.sh put
# it under the MAIN checkout (git-common-dir), so a run from a linked worktree
# must look there too. And a task at `in_progress`, because `claim_task.sh`
# writes no lock unless `--lock` is passed (its documented default).
_downgrade_live_claims() {
  local -a dirs=("$TARGET/sysop/runtime/locks")
  local gcd main_root d lk
  gcd="$(git -C "$TARGET" rev-parse --git-common-dir 2>/dev/null)" || gcd=""
  if [[ -n "$gcd" ]]; then
    [[ "$gcd" == /* ]] || gcd="$TARGET/$gcd"
    main_root="$(cd -P -- "$gcd/.." 2>/dev/null && pwd)" || main_root=""
    if [[ -n "$main_root" && "$main_root" != "$(cd -P -- "$TARGET" && pwd)" ]]; then
      dirs+=("$main_root/sysop/runtime/locks")
    fi
  fi
  for d in "${dirs[@]}"; do
    for lk in "$d"/*.lock; do
      [[ -e "$lk" ]] && _live+=("$lk")
    done
  done
  [[ -f "$TARGET/tasks/index.yml" ]] || return 0
  # A file, not `$(…)`: bash 3.2 cannot parse a heredoc inside a command
  # substitution, and this file must parse there to print its version error.
  local ids_f
  ids_f="$(mktemp "${TMPDIR:-/tmp}/sysop-live-claims.XXXXXX")" || return 0
  python3 - "$TARGET/tasks/index.yml" >"$ids_f" 2>&1 <<'LIVEPY' || true
import sys
try:
    import yaml
    with open(sys.argv[1], encoding="utf-8") as f:
        data = yaml.safe_load(f)
except Exception as e:  # noqa: BLE001 - any failure is reported, never read as "none"
    print("UNREADABLE %s: %s" % (type(e).__name__, e))
    sys.exit(0)
tasks = data.get("tasks") if isinstance(data, dict) else None
for t in tasks if isinstance(tasks, list) else []:
    if isinstance(t, dict) and t.get("status") == "in_progress":
        print("%s (in_progress)" % t.get("id"))
LIVEPY
  local line
  while IFS= read -r line; do
    [[ -n "$line" ]] && _live+=("tasks/index.yml: $line")
  done <"$ids_f"
  rm -f "$ids_f"
  return 0
}

# `Q-671`: what a full→loop downgrade leaves for the consumer, because each is
# theirs to remove: CLAUDE.md sections only lifecycle skills read, an armed copy
# of the close-gate workflow (unmanaged, in .github/workflows/), and lifecycle
# state under the gitignored sysop/runtime/. Reports only; writes nothing.
report_downgrade_leftovers() {
  hdr "left for you (full → loop)"
  local any=0 sec f d
  if [[ -f "$TARGET/CLAUDE.md" ]]; then
    for sec in "${LOOP_UNUSED_CLAUDE_SECTIONS[@]}"; do
      if grep -qE "^##[[:space:]]+${sec}([[:space:]]|\(|:|$)" "$TARGET/CLAUDE.md"; then
        note "CLAUDE.md § $sec — read only by lifecycle skills; delete it if you no longer want it"
        any=1
      fi
    done
  fi
  # By content, not name: the consumer names the armed copy. Both shipped examples
  # carry one of these (the gate runs close_gate.py; the relay names itself).
  for f in "$TARGET"/.github/workflows/*.yml "$TARGET"/.github/workflows/*.yaml; do
    [[ -f "$f" ]] || continue
    grep -qE 'close_gate\.py|^name: sysop close gate' "$f" 2>/dev/null || continue
    note "$(rel "$f") — runs close_gate.py, which loop mode does not ship; remove it and its required check"
    any=1
  done
  # The lifecycle-only subdirectories, by which shipped skill or script writes each.
  # parked/ holds plans and verdicts, so "nothing reads it" is not "worthless".
  for d in auto-build auto-build-halt parked subagent-envelopes claim close close-arms \
           locks tracker gate-verdicts review-close-pr-body; do
    if [[ -d "$TARGET/sysop/runtime/$d" ]]; then
      note "sysop/runtime/$d/ — lifecycle state (gitignored); nothing in loop mode reads it"
      any=1
    fi
  done
  # /review-close preserves the only copy of a gitignored file here (`Q-633`).
  if [[ -d "$TARGET/sysop/runtime/preserved" ]]; then
    note "sysop/runtime/preserved/ — files a close kept as their only copy; move what you need before deleting it"
    any=1
  fi
  (( any == 1 )) || note "nothing: no lifecycle-only CLAUDE.md section, close-gate workflow or runtime state found"
  return 0
}

# Run the install_* sequence. Populates MANAGED_PATHS as a side effect.
run_install_pipeline() {
  # Loop mode drops the two lifecycle-only steps: root workflow docs and the
  # tasks/ queue scaffold (LOOP_ONLY_SPEC § The bundle). Everything else ships.
  [[ "$INSTALL_MODE" == "loop" ]] || install_workflow_docs
  install_skills
  # Phase 142: strictly after install_skills — the link targets must exist before
  # the read-SKILL.md-through-the-link verification can pass. Both modes.
  install_codex_links
  install_antigravity
  install_companion_scripts
  install_git_hooks
  install_ci_template
  install_convention_map
  install_security_map
  install_checks_yml
  install_semgrep
  [[ "$INSTALL_MODE" == "loop" ]] || install_tasks_scaffold
  # ensure_runtime_gitignore ignores the consolidated runtime home
  # (sysop/runtime/ — subagent-envelopes, auto-build, pending-docs, locks;
  # Phase 133). One entry serves both modes: loop mode's audit skills write
  # sysop/runtime/pending-docs/ via the promotion-deferral (leg-5 dogfood
  # finding), and the single line adds no dead per-dir entries.
  ensure_runtime_gitignore
  # Reads naturally after ensure_runtime_gitignore, and that is ALL it is — the
  # first cut of this comment said "strictly after", claiming that untracking
  # before the rule existed would leave the files untracked-and-unignored. That
  # is false within a single run: both steps complete before the installer
  # returns, so the end state is identical either way. Measured by swapping them
  # and re-running the suite — 14 passed, byte-identical `git status`. Recorded
  # rather than quietly deleted, because "prose asserting an order is not a test
  # of it" was the finding, and the honest resolution turned out to be that
  # there was no order to test.
  untrack_vendor_bytecode
  install_permissions
  install_served_models
  resolve_skill_models
  arm_git_hooks
}

# ─── --check mode ─────────────────────────────────────────────
cmd_check() {
  hdr "Sysop --check"
  if [[ -z "$CHECK_SOURCE" ]]; then
    err "--check requires --source <path-to-sysop-clone>."
    exit 2
  fi
  CHECK_SOURCE="$(canonicalize_target "$CHECK_SOURCE")"
  # Phase 306 (`Q-539`): --check's verdict is derived from CHECK_SOURCE's working
  # tree, so a dirty source makes its `Up to date` / `N commit(s) behind` answer an
  # answer about uncommitted work. Read-only, so this warns and records nothing.
  probe_source_tree_state "$CHECK_SOURCE"
  if ! git -C "$CHECK_SOURCE" rev-parse HEAD >/dev/null 2>&1; then
    err "--source is not a git repository: $CHECK_SOURCE"
    exit 2
  fi

  local lock_path="$TARGET/$LOCK_REL"
  if [[ ! -f "$lock_path" ]]; then
    err "No lock file at $(rel "$lock_path"). Run with --adopt first."
    exit 1
  fi

  # Phase 306, round finding: `source_dirty` shipped with no reader, and the one
  # command whose whole job is "am I current?" was the sharpest place for that to
  # matter — it answered `Up to date` over an install whose own lock records that
  # its `sysop_commit` does not denote what landed. Report it before the verdict,
  # so the verdict is read with it rather than after it.
  if [[ "$(lock_field source_dirty)" == "True" ]] || [[ "$(lock_field source_dirty)" == "true" ]]; then
    say ""
    say "⚠ this install was taken from a DIRTY Sysop source tree (lock: \"source_dirty\": true)."
    say "  Its recorded commit does not denote the files it received, so the comparison"
    say "  below is against a commit that was never installed. Re-install or update from"
    say "  a committed tree (--ref HEAD, or a release tag) to clear it."
  fi

  local installed_commit upstream_head
  installed_commit="$(lock_field sysop_commit)"
  upstream_head="$(git -C "$CHECK_SOURCE" rev-parse HEAD)"
  if [[ -z "$installed_commit" ]] || [[ "$installed_commit" == "unknown" ]]; then
    err "Lock has no sysop_commit anchor (was the lock written from a non-git source?)."
    err "Re-run --adopt from a Sysop git clone."
    exit 1
  fi

  say "  target:           $TARGET"
  say "  installed commit: ${installed_commit:0:12}"
  say "  upstream HEAD:    ${upstream_head:0:12}  ($(rel "$CHECK_SOURCE"))"

  if [[ "$installed_commit" == "$upstream_head" ]]; then
    say ""
    say "Up to date — installed commit matches upstream HEAD."
    return 0
  fi

  # Ensure the installed commit is reachable in --source.
  if ! git -C "$CHECK_SOURCE" cat-file -e "${installed_commit}^{commit}" 2>/dev/null; then
    err "Installed commit ${installed_commit:0:12} not found in $(rel "$CHECK_SOURCE")."
    err "Either --source is stale (try git fetch) or the install was anchored to a different repo."
    exit 1
  fi

  # Scope the diff to upstream paths that produce installable content.
  # Consumer-side managed_paths (e.g., `.claude/skills/X`) don't exist in the
  # Sysop source tree; the install pipeline reads from `core/` and
  # `packs/<pack>/`, so we scope the log to those upstream roots instead.
  local -a upstream_scope=("core/")
  local pack_line
  while IFS= read -r pack_line; do
    [[ -z "$pack_line" ]] && continue
    upstream_scope+=("packs/$pack_line/")
  done < <(lock_field packs)

  hdr "commits affecting managed paths"
  local total relevant
  total="$(git -C "$CHECK_SOURCE" rev-list --count "${installed_commit}..${upstream_head}" 2>/dev/null || echo "?")"
  relevant="$(git -C "$CHECK_SOURCE" rev-list --count "${installed_commit}..${upstream_head}" -- "${upstream_scope[@]}" 2>/dev/null || echo "?")"
  say "  $total upstream commit(s) total; $relevant touch installable content"

  say ""
  git -C "$CHECK_SOURCE" log --oneline "${installed_commit}..${upstream_head}" -- "${upstream_scope[@]}" \
    | sed 's/^/  /' || true

  say ""
  say "To apply: bash install.sh $TARGET --update"
}

# ─── --adopt mode ─────────────────────────────────────────────
# Resolve the Codex-links and Antigravity choices from what a lock recorded for them
# (`lock_field` output: True/False, or anything else), unless a flag was given this run.
# A recorded true turns a setup on and a recorded false leaves it off. Any other value —
# no field (a lock from before it), a lock that cannot be read, a hand-edited non-boolean
# — records no choice, and the tree answers: Sysop's own link, or its own AGENTS.md
# bridge, means the setup was on, as does a manifest owner the lock still records (the
# third argument, `antigravity_manifest`: `created` or `entry`). Both are off by default since Phase 511, so without
# this a lost or unreadable lock would turn them off and the run (or, under --adopt, the
# next --update) would remove links and a bridge the consumer was using.
_resolve_setup_choices() {
  local codex_val="$1" agy_val="$2" agy_owner="${3:-}" _an
  if [[ "$CODEX_LINKS_PROVIDED" -eq 0 ]]; then
    case "$codex_val" in
      True|true) CODEX_LINKS=1 ;;
      False|false) CODEX_LINKS=0 ;;
      *) CODEX_LINKS=0
         for _an in "${CODEX_SKILLS[@]}"; do
           if _codex_link_is_ours "$(_codex_link_rel "$_an")"; then CODEX_LINKS=1; fi
         done
         if [[ "$CODEX_LINKS" -eq 1 ]]; then
           note "the lock records no Codex-links choice; a Sysop link is present, so the links stay on"
         fi ;;
    esac
  fi
  if [[ "$ANTIGRAVITY_PROVIDED" -eq 0 ]]; then
    case "$agy_val" in
      True|true) ANTIGRAVITY=1 ;;
      False|false) ANTIGRAVITY=0 ;;
      *) ANTIGRAVITY=0
         if _agy_agents_md_is_ours; then
           ANTIGRAVITY=1
           note "the lock records no Antigravity choice; Sysop's AGENTS.md bridge is present, so setup stays on"
         elif [[ "$agy_owner" == created || "$agy_owner" == entry ]]; then
           ANTIGRAVITY=1
           note "the lock records no Antigravity choice but records Sysop's part in .agents/skills.json, so setup stays on"
         fi ;;
    esac
  fi
  _load_codex_lifecycle_choice "$codex_val"
  _load_agy_lifecycle_choice "$agy_val"
}

cmd_adopt() {
  hdr "Sysop --adopt"
  # Phase 306 (`Q-539`): --adopt runs the pipeline and writes a lock, so it ships
  # the same working tree and records the same HEAD an install does. --ref is
  # rejected for this mode at arg-validation, so REPO_ROOT is already final.
  probe_source_tree_state
  # Early-validate --anchor so the error fires before the dry-run pipeline.
  if [[ -n "$ANCHOR_OVERRIDE" ]]; then
    local resolved_anchor; resolved_anchor="$(get_sysop_commit)"
    note "anchoring lock at ${resolved_anchor:0:12} (override via --anchor=$ANCHOR_OVERRIDE)"
  fi
  local lock_path="$TARGET/$LOCK_REL"
  local _readopt=0 _adopt_codex_choice="" _adopt_agy_choice="" _adopt_agy_owner=""
  if [[ -f "$lock_path" ]]; then
    # ISSUE-0047 recovery: a lock whose sysop_commit anchor is missing
    # (empty/"unknown") is malformed — --update fails closed on it (git source),
    # and its only sanctioned rebuild is here. Adopt's job is to (re)establish
    # tracking; a lock with no valid anchor has none, so re-adopt in place rather
    # than dead-ending the user in a --update↔--adopt loop. A lock with a VALID
    # anchor still routes to --update (unchanged).
    local _existing_anchor; _existing_anchor="$(lock_field sysop_commit)"
    if [[ -n "$_existing_anchor" ]] && [[ "$_existing_anchor" != "unknown" ]]; then
      err "Lock already exists at $(rel "$lock_path"). Use --update for upgrades."
      exit 1
    fi
    _readopt=1
    note "re-adopting: existing lock has no valid sysop_commit anchor — rebuilding it in place"
    # The lock's Codex-links and Antigravity choices are carried forward, as its
    # packs are below: main()'s re-read of them runs after this dispatch, so
    # without this a re-adopt would record the defaults (both off since Phase 511)
    # and drop links and files the lock had on. Resolved below the lock block.
    _adopt_codex_choice="$(lock_field codex_links)"
    _adopt_agy_choice="$(lock_field antigravity)"
    _adopt_agy_owner="$(lock_field antigravity_manifest)"
  fi
  _resolve_setup_choices "$_adopt_codex_choice" "$_adopt_agy_choice" "$_adopt_agy_owner"

  # --adopt only backfills a lock for an install that predates the lock
  # mechanism; such a target already has a populated .claude/ from that install.
  # Adopting a target with no .claude/ has nothing to adopt — proceeding would
  # mint a lock referencing managed paths that were never actually written (the
  # managed_paths below come from a DRY_RUN pipeline). Fail with a pointer
  # instead of the raw FileNotFoundError the lock write would otherwise raise.
  if [[ ! -d "$TARGET/.claude" ]]; then
    err "No existing Sysop install found at $TARGET (.claude/ is absent)."
    say "  --adopt backfills the lock for an install that predates the lock"
    say "  mechanism. For a new target, run a normal install first:"
    say "    bash install.sh $TARGET --packs <packs>"
    exit 1
  fi

  # Packs (from --packs or interactive). PACKS_PROVIDED gates the picker so an
  # explicit `--packs ''`/`--packs auto` records core-only without prompting.
  local packs_input="$PACKS_ARG"
  if [[ -z "$packs_input" ]] && [[ "$PACKS_PROVIDED" -eq 0 ]]; then
    if [[ "$_readopt" -eq 1 ]]; then
      # Re-adopt: recover the pack selection from the existing lock so the
      # consumer isn't re-prompted for what they already chose.
      local _pack_line
      while IFS= read -r _pack_line; do
        [[ -z "$_pack_line" ]] && continue
        if [[ -z "$packs_input" ]]; then packs_input="$_pack_line"
        else packs_input="$packs_input,$_pack_line"; fi
      done < <(lock_field packs)
      note "packs recovered from existing lock: ${packs_input:-(core only)}"
    else
      say ""
      say "Which packs were originally installed? (will be recorded in the lock for"
      say "future --update runs to know what fragments to re-merge)"
      packs_input="$(prompt_packs)"
    fi
  fi
  resolve_selected_packs "$packs_input"

  # The manifest's shape checks, which main() runs after this dispatch: without
  # them the merge would read a directory or a non-directory `.agents` as no file,
  # and record no owner for it.
  preflight_antigravity shape

  # Compute managed_paths by running the pipeline under DRY_RUN (writes nothing,
  # but copy_file/concat_files still call record_managed_path).
  hdr "computing managed_paths"
  local saved_dry="$DRY_RUN"
  DRY_RUN=1
  MANAGED_PATHS=()
  run_install_pipeline
  DRY_RUN="$saved_dry"

  hdr "plan"
  say "  target:  $TARGET"
  if (( ${#SELECTED_PACKS[@]} > 0 )); then
    say "  packs:   ${SELECTED_PACKS[*]}"
  else
    say "  packs:   (core only)"
  fi
  say "  paths:   ${#MANAGED_PATHS[@]} managed path(s) recorded"
  say "  action:  write $(rel "$lock_path") + commit"

  if [[ "$DRY_RUN" -eq 0 ]]; then
    if ! confirm "Proceed?"; then
      say "Aborted."
      exit 0
    fi
  fi

  local now; now="$(iso_now)"
  write_lock_file "$now" "$now"

  if [[ "$DRY_RUN" -eq 1 ]]; then
    say ""
    _say_dry_run_complete
    return 0
  fi

  # Commit the lock so future --update runs have a clean anchor.
  #
  # Q-360: gate on a staged diff. `iso_now()` is second-granular and Phase 148
  # made both lock timestamps content-anchored, so a lock deleted and
  # regenerated inside the same wall-clock second as the committed one is
  # byte-identical. `git commit` then exits 1 and prints "nothing to commit" to
  # STDOUT, which the redirect below discards -- under `set -e` the run dies
  # after the `lock:` line with ZERO bytes of stderr and no diagnostic anywhere
  # (reproduced by execution). The gate is the in-repo idiom -- the empty-commit
  # precedents are claim-task Step 4a, auto-fix, auto-judge and batch_work.sh's
  # two -- and this one site never got it. (A `git grep -c` returns 10 hits over
  # six files, but half are not this gate: prose ABOUT a gate, and review-close's
  # post-hoc landing assertions. Counted, not grepped.) `--allow-empty` was
  # rejected: an empty commit on a consumer's history is its own small rudeness.
  #
  # `Q-360` cited /document-work Step 4a/4d as the precedent. That is FALSE and
  # was checked rather than repeated: that file has no such step, no such gate,
  # and `git log -S` shows the gate never existed in it. The real precedent is
  # claim-task Step 4a, whose own note explains the idempotence this buys. The
  # filing's "third recorded instance" ordinal rested on that miscitation, so it
  # is dropped rather than restated with a corrected count.
  #
  # Verified on an unborn HEAD (no commits yet): `diff --cached --quiet` exits 1
  # there, so a first-ever lock still commits rather than being skipped.
  local commit; commit="$(get_sysop_commit)"
  git -C "$TARGET" add -- "$LOCK_REL"
  say ""
  if git -C "$TARGET" diff --cached --quiet -- "$LOCK_REL"; then
    say "Done. Lock already matches the committed one — nothing to commit: $(rel "$lock_path")"
  else
    git -C "$TARGET" commit \
      --no-verify \
      -m "sysop: adopt update tracking (lock anchored at ${commit:0:12})" \
      -- "$LOCK_REL" >/dev/null
    say "Done. Lock committed: $(rel "$lock_path")"
  fi
  say "Future upgrades: bash install.sh $TARGET --update"
}

# Resolve PACKS_ARG-style csv into SELECTED_PACKS, filtering placeholder packs.
resolve_selected_packs() {
  local packs_input="$1"
  if [[ -z "$packs_input" ]]; then
    SELECTED_PACKS=()
    say "  → No packs selected; core only."
    return 0
  fi
  local resolved
  if ! resolved="$(resolve_packs "$packs_input")"; then
    exit 1
  fi
  SELECTED_PACKS=()
  local line
  while IFS= read -r line; do
    [[ -n "$line" ]] && SELECTED_PACKS+=("$line")
  done <<< "$resolved"

  local -a effective=()
  local p
  for p in "${SELECTED_PACKS[@]}"; do
    if pack_has_companion "$p"; then
      effective+=("$p")
    else
      say "  → Skipping pack '$p': no companion content yet (placeholder)."
    fi
  done
  SELECTED_PACKS=("${effective[@]}")
}

# ─── Phase 128: sysop/ namespace migration (§5 algorithm) ─────
# The migration is a delta on the existing --update flow: divergence detection
# still runs on OLD paths, then BOTH the working tree and the reconstructed
# shadow move to the new layout, then the standard pipeline runs layout-blind.
# All functions are idempotent so a crashed run resumes cleanly on re-invocation.

# §5 step 3: run the pipeline under DRY_RUN to get the authoritative NEW managed
# set (captures version-bump additions/removals), then derive the FULL old→new
# move map (every new-set path whose spelling changed) plus NS_MOVE_PENDING (the
# subset with real working-tree work left). Also clears the global state the
# DRY_RUN run dirtied
# (KNOWN_DIRS memoises dir creation even in dry-run; leaving it set would make
# the REAL pipeline skip every mkdir). DIVERGENCE_SHADOW is blanked for the
# probe so copy_file's preservation branch can't fire here.
_ns_precompute_and_derive() {
  local _saved_dry="$DRY_RUN" _saved_shadow="$DIVERGENCE_SHADOW"
  local -a _saved_managed=("${MANAGED_PATHS[@]}")
  # PLAN_SUMMARY is appended by record() throughout the pipeline; without saving
  # it the dry-run probe's entries survive and the REAL pipeline appends a second
  # copy, so the whole summary block prints twice (adversarial review Finding).
  local -a _saved_plan=("${PLAN_SUMMARY[@]}")
  DRY_RUN=1; DIVERGENCE_SHADOW=""; MANAGED_PATHS=(); KNOWN_DIRS=(); NS_PROBE=1
  run_install_pipeline >/dev/null 2>&1 || true
  NS_PROBE=0
  local -a _new=("${MANAGED_PATHS[@]}")
  # Restore everything the probe touched.
  DRY_RUN="$_saved_dry"; DIVERGENCE_SHADOW="$_saved_shadow"
  MANAGED_PATHS=("${_saved_managed[@]}"); KNOWN_DIRS=()
  PLAN_SUMMARY=("${_saved_plan[@]}")

  # Build the FULL old→new map (every moved-prefix path in the new managed set),
  # NOT filtered by on-disk state. _ns_move_tree's per-file guards make the working
  # -tree move idempotent, and the SHADOW move needs the full map to realign an
  # old-layout ancestor on a crash-resume (working tree already at sysop/). Track
  # NS_MOVE_PENDING separately = the moves with real working-tree work left (old
  # present, new absent); it gates the preflight so a pure resume can't demand a
  # quiet queue (Finding 3), and an empty pending set is legal (Finding 1).
  NS_MOVE_OLD=(); NS_MOVE_NEW=(); NS_MOVE_PENDING=0
  local np old
  for np in "${_new[@]}"; do
    old="$(_ns_new_to_old "$np")"
    [[ "$old" == "$np" ]] && continue                 # unmoved prefix
    NS_MOVE_OLD+=("$old"); NS_MOVE_NEW+=("$np")
    if [[ -e "$TARGET/$old" ]] && [[ ! -e "$TARGET/$np" ]]; then
      NS_MOVE_PENDING=$((NS_MOVE_PENDING + 1))
    fi
  done
  (( ${#NS_MOVE_OLD[@]} > 0 ))
}

# §5 step 4/5: move the derived list under one tree root. Idempotent. $2="git"
# stages renames in the tracked working tree (plain-mv fallback for untracked);
# "plain" is for the ephemeral shadow.
_ns_move_tree() {
  local root="$1" how="$2" i old new
  for (( i=0; i<${#NS_MOVE_OLD[@]}; i++ )); do
    old="${NS_MOVE_OLD[$i]}"; new="${NS_MOVE_NEW[$i]}"
    [[ -e "$root/$old" ]] || continue        # already moved (resume) / absent in shadow
    [[ -e "$root/$new" ]] && continue         # dst present — skip
    mkdir -p "$(dirname "$root/$new")"
    if [[ "$how" == "git" ]]; then
      git -C "$root" mv -- "$old" "$new" 2>/dev/null || mv -- "$root/$old" "$root/$new"
    else
      mv -- "$root/$old" "$root/$new"
    fi
  done
}

# §5 step 4: move the unmanaged SYSOP_ISSUES.md (working tree only — it carries
# consumer content, is never in the managed set, so it rides outside the derived
# list). Loop installs keep it lazy, so absence is a normal no-op.
_ns_move_issues_log() {
  local old="SYSOP_ISSUES.md" new="sysop/SYSOP_ISSUES.md"
  [[ -e "$TARGET/$old" ]] || return 0
  [[ -e "$TARGET/$new" ]] && return 0
  mkdir -p "$TARGET/sysop"
  git -C "$TARGET" mv -- "$old" "$new" 2>/dev/null || mv -- "$TARGET/$old" "$TARGET/$new"
}

# §5 step 5 tail: remap DIVERGED_PATHS from old→new spelling so the post-overwrite
# delta report (which runs after the move) joins against new-layout paths, and
# copy_file's preservation (keyed on the moved shadow ancestor) lines up. Called
# AFTER report_pre_overwrite_divergence (which needs old spellings for its
# `git show HEAD:./<path>` recovery hints).
_ns_remap_diverged_paths() {
  (( ${#DIVERGED_PATHS[@]} == 0 )) && return 0
  local i entry mp added removed
  for (( i=0; i<${#DIVERGED_PATHS[@]}; i++ )); do
    IFS=$'\t' read -r mp added removed <<< "${DIVERGED_PATHS[$i]}"
    DIVERGED_PATHS[$i]="$(_ns_old_to_new "$mp")"$'\t'"$added"$'\t'"$removed"
  done
}

# --accept-upstream never takes a hook template. An edited hook is the consumer's own: a
# populated hook descends from core/companion/git-hooks/examples/, and the skeleton this
# flag would copy over it holds none of its checks. Stops the run before any write.
refuse_accept_upstream_hooks() {
  (( ${#ACCEPT_UPSTREAM[@]} == 0 )) && return 0
  local k nk
  local -a hits=()
  for k in "${!ACCEPT_UPSTREAM[@]}"; do
    nk="${k#./}"
    [[ "$MIGRATION_MODE" -eq 1 ]] && nk="$(_ns_old_to_new "$nk")"
    [[ "$nk" == sysop/scripts/hooks/* ]] && hits+=("$k")
  done
  (( ${#hits[@]} == 0 )) && return 0
  for k in "${hits[@]}"; do
    err "--accept-upstream does not take a hook template: $k"
  done
  err "  An edited hook is your own: a populated hook descends from Sysop's"
  err "  core/companion/git-hooks/examples/, and the skeleton this would copy over it holds"
  err "  none of your checks. Take upstream's changes by hand: run --update without this"
  err "  path. It keeps your hook and, in the update that brings a change to Sysop's hooks,"
  err "  prints the git-hooks/ diff to merge into it; to read it again later, run"
  err "    git -C ${SYSOP_SRC_CLONE:-$REPO_ROOT} diff <an earlier sysop_commit> -- core/companion/git-hooks"
  err "  Nothing was changed."
  exit 2
}

# Finding 2: normalize --accept-upstream keys from the OLD (flat scripts/) spelling
# to the NEW (sysop/) spelling. A pre-migration consumer names the path that exists
# in their tree NOW (scripts/run_checks.sh) — the spelling any pre-migration message
# used — but copy_file keys its preservation lookup on the post-move dst-relative
# path (sysop/scripts/run_checks.sh), so an old-spelled key never matches: the
# requested overwrite silently no-ops (file preserved instead) and the run ends with
# a spurious stale-accept warning. Mirrors _ns_remap_diverged_paths / the managed-path
# normalization. Idempotent (a NEW-spelled key passes through _ns_old_to_new
# unchanged); a non-vendor key (.claude/foo) also passes through. Each entry's value
# is carried over so the post-pipeline stale-accept accounting stays accurate.
_ns_remap_accept_upstream() {
  (( ${#ACCEPT_UPSTREAM[@]} == 0 )) && return 0
  local k nk
  local -A _remapped=()
  for k in "${!ACCEPT_UPSTREAM[@]}"; do
    nk="$(_ns_old_to_new "$k")"
    _remapped[$nk]="${ACCEPT_UPSTREAM[$k]}"
  done
  ACCEPT_UPSTREAM=()
  for k in "${!_remapped[@]}"; do
    ACCEPT_UPSTREAM[$k]="${_remapped[$k]}"
  done
}

# T2: migrate a consumer settings file — drop the OLD shipped allow-rules (so the
# now-dead flat-scripts/ rules don't linger and silently auto-approve a future
# consumer file at that path) and re-path the two hook command strings. The
# normal install_permissions merge then appends the new sysop/ rules. Applies to
# BOTH .claude/settings.json and .claude/settings.local.json (the harness writes
# the latter most often, and it carries shipped-script rules live in GDP).
# Old-rule source priority: shadow (exact) → git-show OLD → tertiary inverse-map
# of the current template (loses only upstream-deleted rules; degraded path).
_ns_migrate_settings() {
  [[ "$DRY_RUN" -eq 1 ]] && return 0
  local template="$REPO_ROOT/core/companion/.claude/settings.json"
  [[ -f "$template" ]] || return 0
  local old_src="" _gs=""
  if [[ -n "$DIVERGENCE_SHADOW" && -f "$DIVERGENCE_SHADOW/.claude/settings.json" ]]; then
    old_src="$DIVERGENCE_SHADOW/.claude/settings.json"
  elif [[ -n "$OLD_COMMIT" && "$OLD_COMMIT" != "unknown" ]]; then
    _gs="$(mktemp)"
    if git -C "$REPO_ROOT" show "${OLD_COMMIT}:core/companion/.claude/settings.json" >"$_gs" 2>/dev/null; then
      old_src="$_gs"
    else
      rm -f "$_gs"
    fi
  fi
  local sf
  for sf in "$TARGET/.claude/settings.json" "$TARGET/.claude/settings.local.json"; do
    [[ -f "$sf" ]] || continue
    python3 - "$sf" "$template" "$old_src" <<'PY' || note "settings migration: skipped $(rel "$sf") (unparseable)"
import json, re, sys
target_path, template_path, old_src = sys.argv[1], sys.argv[2], sys.argv[3]
HOOK_FILES = ("permission_denied_hook.py", "parse_subagent_envelope.py")

def load(p):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, UnicodeDecodeError) as e:
        sys.exit(f"{p}: could not be read ({type(e).__name__}: {e})")

try:
    tgt = load(target_path)
except Exception:
    sys.exit(1)  # unparseable target → leave it, note printed by caller

tmpl = load(template_path)
# The removal set is the OLD (flat scripts/-spelled) shipped VENDOR-PATH rules —
# the dead spellings this migration retires — and NOTHING else. It is applied to
# BOTH .claude/settings.json AND the consumer/harness-owned .claude/settings.local.json,
# so it must never contain a still-valid rule (adversarial review Finding 1). The
# earlier `r.replace("sysop/scripts/", "scripts/")` over ALL template rules was a
# no-op for the ~20 non-path rules (Bash(gh pr merge:*), Bash(git checkout:*),
# Bash(python3 -c:*), …), so those CURRENT-VALID rules entered the removal set
# verbatim and got stripped from settings.local.json (where install_permissions
# never re-adds them) and from loop-mode settings.json (only the LOOP_ALLOW
# subset is re-added) — auto-approved commands silently started prompting again.
# A rule is a movable vendor-path rule iff its flat and sysop/-namespaced spellings
# differ; only such a rule's flat spelling is dead. Non-path and consumer-authored
# rules map to themselves and are never included, so they survive.
#
# The current template gives the live shipped vendor rules; the shadow / git-show
# OLD settings is unioned in only to also catch vendor rules deleted upstream since
# the old install (the same predicate filters its non-vendor rules out). An
# adopt-bridge shadow is itself sysop/-spelled — taking the flat spelling of each of
# its vendor rules still yields the dead flat spelling to strip.
def _flat(r):
    return r.replace("sysop/scripts/", "scripts/")

def _is_vendor_rule(r):
    # References a vendor scripts/ path the namespace migration moves (either
    # spelling). The lookbehind leaves an already-namespaced path untouched, mirroring
    # the hook-command re-path below.
    return _flat(r) != re.sub(r"(?<!sysop/)scripts/", "sysop/scripts/", r)

old_allow = {_flat(r) for r in tmpl.get("permissions", {}).get("allow", [])
             if _is_vendor_rule(r)}
if old_src:
    old_allow |= {_flat(r) for r in load(old_src).get("permissions", {}).get("allow", [])
                  if _is_vendor_rule(r)}

perms = tgt.get("permissions")
if isinstance(perms, dict) and isinstance(perms.get("allow"), list):
    perms["allow"] = [r for r in perms["allow"] if r not in old_allow]

# Re-path hook command strings that reference a Sysop hook filename.
hooks = tgt.get("hooks")
if isinstance(hooks, dict):
    for event, entries in hooks.items():
        for entry in entries or []:
            for h in entry.get("hooks", []) or []:
                cmd = h.get("command")
                if isinstance(cmd, str):
                    # Re-path ONLY the specific `scripts/<hook filename>` token —
                    # not every `/scripts/` in the command (a consumer wrapper like
                    # `cd /opt/scripts/ && … scripts/hook.py` must keep its unrelated
                    # cd path). The negative lookbehind leaves an already-migrated
                    # `sysop/scripts/<fn>` untouched (idempotent). Adversarial review.
                    for fn in HOOK_FILES:
                        cmd = re.sub(r"(?<!sysop/)scripts/" + re.escape(fn),
                                     "sysop/scripts/" + fn, cmd)
                    h["command"] = cmd

with open(target_path, "w") as f:
    json.dump(tgt, f, indent=2)
    f.write("\n")
PY
  done
  # The old template's temp copy was never removed once read (Phase 370's round).
  if [[ -n "$_gs" ]]; then rm -f "$_gs"; fi
}

# Append-only archival records. A flat scripts/ reference inside one of these is a
# historical fact — the review round that ran, the task that closed, the changelog
# entry — so "fixing" it means editing the record. They can never reach zero, and a
# report that can never reach zero invites exactly that edit (`Q-540` (b)).
#
# The changelog is spelled three ways because a byte-exact `changelog.md` missed the
# one that matters: `core/skills/release/SKILL.md` writes **`CHANGELOG.md`** (nine uses
# against one lowercase, which it reaches for only "if the project already tracks its
# changelog under a different case"). So the DEFAULT Sysop consumer's changelog was the
# case this function did not exclude. Subdirectory spellings are matched too, as
# `review-close/SKILL.md` already anchors `review_tasks_archive.md` with `(^|/)`.
#
# This is NOT the --update sweep's `never sweep consumer-owned files` case, and is
# deliberately not shared with it. That list answers a different question — which
# LIVE consumer files must never be deleted — and it is wrong here in both
# directions. It OMITS `changelog.md`, which is append-only. And it covers
# `review_tasks.md`, which on the one real consumer is the single live file this
# report surfaces: its header names `scripts/archive_review_tasks.py`, so reusing
# that set would empty the report of the one entry a maintainer can act on.
# The friction log is absent on purpose: after the move it is `sysop/SYSOP_ISSUES.md`,
# already excluded by the `sysop/*` skip, so an entry for it would be dead.
_ns_is_archival_record() {
  case "$1" in
    tasks/archive/*|review_tasks_archive.md|changelog.md|CHANGELOG.md|Changelog.md) return 0 ;;
    */review_tasks_archive.md|*/changelog.md|*/CHANGELOG.md|*/Changelog.md) return 0 ;;
  esac
  return 1
}

# The old flat vendor paths this migration moves, as ERE alternatives with the
# leading `scripts/` stripped, longest first. NS_MOVE_OLD is the authoritative map
# — built from the FULL new managed set, not from on-disk state — so this is the
# same surface the move itself walks, not a second enumeration that can drift from
# it. It replaces a `scripts/(<basenames>|hooks/|ci/|run_checks)` alternation whose
# bare `hooks/` arm matched a consumer's OWN `scripts/hooks/pre-push`, a file that
# never moved. Dots are escaped — unescaped, `scripts/_log.py` also matches
# `scripts/_logXpy`.
#
# Alternation ORDER is deliberately not managed. A first draft sorted longest-first
# against leftmost-longest differences between GNU and BSD grep, and that is a real
# difference about which alternative wins — but every caller here consumes only
# `grep -n`'s line number, and whether the regex matches at all does not depend on
# which alternative matches it. The sort was decorative, so it is gone rather than
# carried with a claim no caller can cash.
# Quote every ERE metacharacter, not just `.`. Escaping the dot alone was enough for
# today's shipped names and wrong in two ways for any future one: a `+` inverts the
# match (`scripts/build+deploy.sh` stops matching while `scripts/builddeploy.sh`
# starts), and an unbalanced `[` makes grep refuse the WHOLE pattern — so the scan
# returns nothing and the report prints "no consumer files reference the old scripts/
# paths". A false all-clear from a migration-verification instrument is the one
# outcome this function must never produce. Latent today (no shipped or pack basename
# carries a metacharacter) and cheap, so it is closed rather than filed.
_ns_ere_quote() {
  printf '%s' "$1" | sed 's/[][\\.^$*+?(){}|]/\\&/g'
}

_ns_old_path_alt() {
  (( ${#NS_MOVE_OLD[@]} > 0 )) || return 0
  local p rel d
  {
    for p in "${NS_MOVE_OLD[@]}"; do
      [[ "$p" == scripts/* ]] || continue
      rel="${p#scripts/}"
      printf '%s\n' "$(_ns_ere_quote "$rel")"
    done
    # The DIRECTORY forms. NS_MOVE_OLD lists files, so scoping to it alone lost every
    # bare-directory reference the pre-Phase-309 scanner caught — and those are how a
    # coverage omit list, a `.gitignore`, a semgrep `paths:` block or a Makefile names
    # the moved package: `scripts/run_checks/*`, `scripts/ci/`. Each is required to be
    # followed by a non-path character or end of line, which is what keeps a consumer's
    # own `scripts/hooks/pre-push` out: a CONCRETE file under a moved directory is
    # reported only if it is itself a moved file.
    for p in "${NS_MOVE_OLD[@]}"; do
      [[ "$p" == scripts/*/* ]] || continue
      rel="${p#scripts/}"
      while [[ "$rel" == */* ]]; do
        d="${rel%/*}"
        printf '%s/([^A-Za-z0-9_.-]|$)\n' "$(_ns_ere_quote "$d")"
        rel="$d"
      done
    done | sort -u
  } | paste -sd'|' -
}

# T4: deterministic post-update stale-reference report — files Sysop does NOT own
# that still name old flat scripts/ paths. Never auto-edited. Scans git-tracked
# files (excluding sysop/**) plus, regardless of tracking, settings*.json,
# .git/hooks/*, and .github/workflows/* (armed hooks gate on staged-path trigger
# regexes like `^scripts/` that carry no shipped basename — after migration they
# silently stop matching, a quietly-bypassed gate). *.bak* excluded (installer
# backup noise). Populates NS_STALE_REFS for the reporting step.
_ns_scan_stale_refs() {
  NS_STALE_REFS=()
  local f
  local old_alt; old_alt="$(_ns_old_path_alt)"
  # Nothing moved out of scripts/ — there is no old flat path to reference.
  [[ -n "$old_alt" ]] || return 0

  # Neutralise the already-migrated spellings BEFORE matching, so the match
  # pattern no longer has to exclude them by refusing every `/`-preceded form.
  # That refusal was `Q-540` (a): `bash "\${REPO_ROOT}/scripts/run_checks.sh"` —
  # the line that actually runs, in a CONSUMER's tree. Escaped for the same reason
  # the `say "… path (shell \${REPO_ROOT}/scripts …"` advisory below escapes it:
  # `test_install_source_dirty.py` derives this installer's own source roots from
  # unescaped `$REPO_ROOT/<root>` references, and an unescaped mention in prose
  # makes that guard report this file. (Cited by its text, not its line number —
  # the round caught this comment quoting a line that had already moved, in the
  # phase whose headline was stale line-number pointers.)
  # It is slash-preceded, and was therefore never reported,
  # while a prose mention of ` scripts/` was. `sed` is line-for-line, so a `grep -n`
  # downstream still reports the file's own line numbers.
  local strip='s#(sysop|companion)/scripts/#\1/@sysop-migrated@/#g'

  # Boundaries that BOTH `git grep -E` and `grep -E` honor — neither implements
  # `\b` (git grep -E silently matches nothing with it; adversarial review
  # Finding). HB admits `/`, which is only safe because `strip` has already
  # removed the migrated forms. BND refuses `/` and survives for the always-scan
  # set alone, where it is how a bare `^scripts/` trigger regex is matched
  # without also matching `sysop/scripts/`.
  local HB='(^|[^[:alnum:]_])'
  local BND='(^|[^/[:alnum:]_])'
  local hit_pat="${HB}scripts/(${old_alt})"
  # File SELECTION only, and deliberately a superset of hit_pat (no left
  # boundary): a file it over-selects contributes nothing unless the capture
  # pattern also matches a line in it.
  local sel_pat="scripts/(${old_alt})"
  # The always-scan set matches EITHER a bare path-prefix reference (a trigger
  # regex carries no basename) OR a vendor path anywhere, including
  # directory-prefixed. A union, so it is strictly wider than before.
  local extra_pat="${BND}scripts/|${hit_pat}"

  # Finding 3 (dry-run fidelity): in a DRY-RUN migration the tree hasn't moved and the
  # settings/lock haven't been rewritten yet, so a naive scan floods with Sysop's OWN
  # files (the flat vendor scripts, old skill bodies, ~20 pre-migration allow-rules,
  # even the lock) — none of which the REAL run reports, because it moved them under
  # sysop/ (excluded by :!sysop/) and rewrote the settings + lock. Simulate that
  # post-move reality by excluding every path Sysop owns or refreshes — its charter is
  # exactly "files Sysop does NOT own". The full move map (both spellings), every
  # managed path the pipeline rewrites (both spellings — e.g. old .claude/skills bodies
  # are overwritten with sysop/-spelled refs), the lock, and the two settings files the
  # migration rewrites. Real runs (DRY_RUN=0) leave this set empty and scan the
  # already-moved tree directly, so a genuine consumer flat-settings ref is still
  # surfaced there. NS_MOVE_OLD/NEW + MANAGED_PATHS are populated by the time the
  # report runs (the dry-run pipeline ran above).
  local -A _own=()
  if [[ "$DRY_RUN" -eq 1 && "$MIGRATION_MODE" -eq 1 ]]; then
    local _p
    for _p in "${NS_MOVE_OLD[@]}"; do _own[$_p]=1; done
    for _p in "${NS_MOVE_NEW[@]}"; do _own[$_p]=1; done
    for _p in "${MANAGED_PATHS[@]}"; do
      _own[$_p]=1
      _own["$(_ns_new_to_old "$_p")"]=1
    done
    _own[".claude/sysop.lock"]=1
    _own[".claude/settings.json"]=1
    _own[".claude/settings.local.json"]=1
  fi

  local -a scan=()
  local -A wide=()
  # git-tracked files (excluding sysop/**) naming one of the moved paths.
  while IFS= read -r f; do
    [[ -z "$f" ]] && continue
    [[ "$f" == sysop/* ]] && continue
    [[ "$f" == *.bak* ]] && continue
    [[ -n "${_own[$f]:-}" ]] && continue
    _ns_is_archival_record "$f" && continue
    scan+=("$f")
  done < <(git -C "$TARGET" -c core.quotePath=false grep -lIE "$sel_pat" -- ':!sysop/' 2>/dev/null || true)

  # Always-scan set (may be untracked): settings files, armed hooks, CI workflows.
  # The producer must NOT abort under `set -e` — an absent settings.local.json is
  # the common case, and a leading `ls` of it would exit non-zero and kill the
  # subshell before the two `find`s ran, silently dropping .git/hooks + CI from the
  # scan (adversarial review Finding). Hence the if-guarded emission, never `ls`.
  local extra _er _ep
  while IFS= read -r extra; do
    [[ -z "$extra" ]] && continue
    [[ "$extra" == *.bak* ]] && continue
    _er="${extra#"$TARGET"/}"
    [[ -n "${_own[$_er]:-}" ]] && continue
    # The wide arm exists for ONE thing: a staged-path trigger regex (`^scripts/`)
    # carries no basename, so nothing can scope it. Those live in hooks and CI
    # workflows. A settings file's entries are commands and allow-rules, which
    # always name a basename — so the wide arm buys it nothing and costs it a
    # false positive, measured: a consumer's own `Bash(bash scripts/my_deploy.sh)`
    # rule was reported as a stale VENDOR path with the advice "update it
    # yourself", which is wrong about a file that never moved.
    case "$_er" in
      .claude/settings.json|.claude/settings.local.json) _ep="$hit_pat" ;;
      *)                                                _ep="$extra_pat" ;;
    esac
    # `grep >/dev/null`, not `grep -q`: `-q` exits at the first match, `sed` then
    # takes SIGPIPE on its next write, and `pipefail` makes that the `if`'s status.
    # A match on line 1 of a ~60 KB hook was missed on every run that way.
    if sed -E "$strip" "$extra" 2>/dev/null | grep -IE "$_ep" >/dev/null; then
      # Marked wide FIRST: a file that is both tracked and in this set must be
      # captured with the wider pattern, or a tracked workflow carrying only a
      # `^scripts/` trigger regex would be silently dropped by the narrow one.
      [[ "$_ep" == "$extra_pat" ]] && wide[$_er]=1
      scan+=("$_er")
    fi
  done < <(
    for _sf in "$TARGET"/.claude/settings.json "$TARGET"/.claude/settings.local.json; do
      if [[ -f "$_sf" ]]; then printf '%s\n' "$_sf"; fi
    done
    # Round finding (execution lens, F7): this was the literal `$TARGET/.git/hooks`,
    # so a consumer with `core.hooksPath` set — or a linked-worktree target, whose
    # hooks live in the common dir — had their armed hooks scanned by nothing at all,
    # and the report said "no consumer files reference the old scripts/ paths" over a
    # dead gate. `resolve_hook_dst` is this installer's own answer to "where does git
    # ACTUALLY look", already used to arm them; `install_hooks.sh`'s comment claims
    # this file and `self_check.sh` "both anchor the same way", and the half that
    # certifies the migration was the half that did not.
    # `Q-573` sibling: an EMPTY core.hooksPath runs no hooks, and --git-path answers
    # `./` for it, so resolve_hook_dst named the working-tree ROOT and every top-level
    # file was read with the wide hook arm — a consumer's own `scripts/my_deploy.sh`
    # in a README was reported as a stale vendor path. A NON-empty value is still
    # followed: this report runs only during the Phase-128 migration, when
    # `scripts/hooks/` IS the old vendor directory being moved.
    if ! _hp="$(git -C "$TARGET" config --get core.hooksPath 2>/dev/null)" || [[ -n "$_hp" ]]; then
      find "$(resolve_hook_dst 2>/dev/null || printf '%s' "$TARGET/.git/hooks")" \
        -maxdepth 1 -type f 2>/dev/null
    fi
    find "$TARGET/.github/workflows" -maxdepth 1 -type f 2>/dev/null
  )

  # Dedup + capture file:line for each hit, with the SAME pattern that selected it.
  local -A seen=()
  local rel line pat
  for rel in "${scan[@]}"; do
    [[ -n "${seen[$rel]:-}" ]] && continue
    seen[$rel]=1
    pat="$hit_pat"
    [[ -n "${wide[$rel]:-}" ]] && pat="$extra_pat"
    local -a hits=()
    while IFS= read -r line; do
      [[ -z "$line" ]] && continue
      hits+=("$line")
    done < <(sed -E "$strip" "$TARGET/$rel" 2>/dev/null | grep -nE "$pat" 2>/dev/null | cut -d: -f1)
    # The per-file cap stops one file flooding the report. It used to be a bare
    # `head -20` in the pipeline, which truncated in silence: a consumer read 20
    # lines and had no way to know there were more, so a list they worked to the
    # bottom of was still not empty. Count first, then say what was withheld.
    local n=${#hits[@]} i=0
    for line in ${hits[@]+"${hits[@]}"}; do
      (( i < NS_STALE_REF_CAP )) || break
      NS_STALE_REFS+=("$rel:$line")
      i=$((i + 1))
    done
    if (( n > NS_STALE_REF_CAP )); then
      NS_STALE_REFS+=("$rel — and $((n - NS_STALE_REF_CAP)) more match(es), not listed")
    fi
  done
}

# §5 step 7 (a)+(b): honest migration summary + the T4 stale-reference report.
# Replaces the numstat delta table (suppressed in migration mode). Runs after the
# preserved-paths block report_post_overwrite_deltas already printed.
_ns_migration_report() {
  hdr "namespace migration summary (Phase 128)"
  say ""
  note "moved:     ${#NS_MOVE_NEW[@]} vendor path(s) into sysop/"
  note "preserved: ${#PRESERVED_PATHS[@]} consumer-modified path(s) (kept at their new sysop/ location)"
  note "swept:     ${NS_SWEPT_COUNT} upstream-dropped path(s)"
  if (( ${#PRESERVED_PATHS[@]} > 0 )); then
    say ""
    say "  ⚠ Each preserved script still carries the OLD self-location idiom at its new"
    say "    path (shell \${REPO_ROOT}/scripts or Python parent.parent). Reconcile those"
    say "    against upstream (--accept-upstream <path>; a hook by hand) or hand-patch the anchor."
  fi

  _ns_scan_stale_refs
  say ""
  if (( ${#NS_STALE_REFS[@]} == 0 )); then
    note "stale-reference scan: no consumer files reference the old scripts/ paths."
  else
    hdr "stale references to old scripts/ paths (Phase 128 — fix by hand)"
    say ""
    say "  These consumer-owned files still name flat scripts/ paths. Sysop never edits"
    say "  them; update them yourself (armed .git/hooks and CI trigger-regexes silently"
    say "  stop matching after the move):"
    local ref
    for ref in "${NS_STALE_REFS[@]}"; do
      note "$ref"
    done
  fi
}

# T7: refuse a migration that can't complete cleanly. Extra worktrees run armed
# hooks that reference sysop/scripts/ post-re-arm and would break inside a
# pre-migration worktree; in_progress claims mean live batch work; a foreign
# (non-partial-migration) sysop/ dir is the exact collision this phase removes.
# Refuse-with-guidance (no --force bypass): all three are cheap for the consumer
# to clear, and half-migrating around them is a foot-gun.
_ns_migration_preflight() {
  # Extra worktrees (beyond the main checkout).
  local wt_count
  wt_count="$(git -C "$TARGET" worktree list --porcelain 2>/dev/null | grep -c '^worktree ' || true)"
  if [[ "${wt_count:-1}" -gt 1 ]]; then
    err "Namespace migration needs a single worktree, but extra git worktrees exist."
    err "  Armed hooks in those worktrees reference sysop/scripts/ after re-arm and would"
    err "  break there. Remove them first: bash sysop/scripts/cleanup_worktrees.sh --clean"
    err "  (or 'git worktree remove'), then re-run the update."
    exit 1
  fi
  # Live task claims. The operational truth of an in-flight claim is a lock file
  # (Phase 32: locks live under the main checkout's .locks/, and /claim-task
  # always passes --lock) — grepping tasks/index.yml for `status: in_progress`
  # false-matches the always-in_progress current-focus PHASE and the commented
  # example task, so key on the lock instead.
  local locks_dir="$TARGET/.locks"
  if [[ -d "$locks_dir" ]] && compgen -G "$locks_dir/*.lock" >/dev/null 2>&1; then
    err "Namespace migration needs a quiet queue, but active task lock(s) exist in .locks/."
    err "  Finish or release the claim(s) (bash sysop/scripts/claim_task.sh --release <ID>), then re-run."
    exit 1
  fi
  # A foreign sysop/ dir with no sign of being a prior partial migration of ours.
  local existing
  if existing="$(_ns_foreign_sysop_dir)" && [[ ! -d "$TARGET/sysop/scripts" ]] \
     && [[ ! -f "$TARGET/sysop/docs/WORKFLOW.md" ]] && [[ ! -f "$TARGET/sysop/SYSOP_ISSUES.md" ]]; then
    err "A '$existing' path already exists and isn't a Sysop layout."
    err "  Phase 128 installs Sysop's vendor files under sysop/. Rename or remove your"
    err "  existing sysop/ first, then re-run."
    exit 1
  fi
}

# ─── Phase 133: runtime-dir consolidation (sysop/runtime/) ────────────────
# The four gitignored runtime dirs move under one vendor-namespaced home
# (SYSOP_NAMESPACE_SPEC § 10 — the leg Phase 128 cut and THIS code builds; the spec
# itself was deleted as spent by Phase 194):
#   .subagent-envelopes/ → sysop/runtime/subagent-envelopes/
#   .auto-build/         → sysop/runtime/auto-build/
#   .pending-docs/       → sysop/runtime/pending-docs/
#   .locks/              → sysop/runtime/locks/
# The dirs are gitignored (untracked), so the move is plain mv — no git mv,
# no lock managed_paths involvement. Phase 32 semantics are preserved: locks
# still resolve via `git rev-parse --git-common-dir` relative to the MAIN
# checkout; only the leaf path under that root changes.
RT_OLD_DIRS=(".subagent-envelopes" ".auto-build" ".pending-docs" ".locks")
RT_NEW_BASE="sysop/runtime"
RT_MOVE_PENDING=0
RT_PENDING_DIRS=()

_rt_new_name() {  # ".auto-build" → "auto-build"
  printf '%s\n' "${1#.}"
}

_rt_compute_pending() {
  RT_PENDING_DIRS=()
  local d
  for d in "${RT_OLD_DIRS[@]}"; do
    [[ -d "$TARGET/$d" ]] && RT_PENDING_DIRS+=("$d")
  done
  RT_MOVE_PENDING=${#RT_PENDING_DIRS[@]}
}

# Mixed-version split-brain guard (spec § 10 v2 — the leg must not ship
# without it): while any pre-migration worktree exists, its checked-out script
# copies write <main>/.locks/ while the migrated main checkout writes
# <main>/sysop/runtime/locks/ — two lock registries, and every "is anyone
# working on this?" answer becomes wrong. Same refuse-with-guidance posture as
# _ns_migration_preflight (no --force bypass; both states are cheap to clear).
_rt_migration_preflight() {
  local wt_count
  wt_count="$(git -C "$TARGET" worktree list --porcelain 2>/dev/null | grep -c '^worktree ' || true)"
  if [[ "${wt_count:-1}" -gt 1 ]]; then
    err "Runtime-dir consolidation needs a single worktree, but extra git worktrees exist."
    err "  Script copies checked out in those worktrees still write .locks/ at the main"
    err "  checkout while the migrated main writes sysop/runtime/locks/ — a split-brain"
    err "  lock registry. Merge or remove the worktrees first"
    err "  (bash sysop/scripts/cleanup_worktrees.sh --clean, or 'git worktree remove'),"
    err "  then re-run the update."
    exit 1
  fi
  # Live task claims — same "quiet queue" rule as the namespace preflight:
  # a lock moved mid-claim strands the claim's tooling on the old path.
  if [[ -d "$TARGET/.locks" ]] && compgen -G "$TARGET/.locks/*.lock" >/dev/null 2>&1; then
    err "Runtime-dir consolidation needs a quiet queue, but active task lock(s) exist in .locks/."
    err "  Finish or release the claim(s) (bash sysop/scripts/claim_task.sh --release <ID>), then re-run."
    exit 1
  fi
}

# Merge src dir into dst dir: move-if-absent per entry, recurse on dir/dir
# collisions (so .auto-build/parked/ archive content survives a crash-resume
# where both sides already have a parked/ — Phase 65a durability requirement),
# and never clobber an existing destination entry.
_rt_merge_dir() {
  local src="$1" dst="$2"
  local child base
  for child in "$src"/* "$src"/.[!.]* "$src"/..?*; do
    [[ -e "$child" || -L "$child" ]] || continue
    base="$(basename "$child")"
    if [[ ! -e "$dst/$base" && ! -L "$dst/$base" ]]; then
      mv "$child" "$dst/$base"
    elif [[ -d "$child" && -d "$dst/$base" && ! -L "$child" && ! -L "$dst/$base" ]]; then
      _rt_merge_dir "$child" "$dst/$base"
      rmdir "$child" 2>/dev/null || true
    fi
    # else: same-named non-dir entry on both sides — leave the old copy in
    # place; the caller reports the leftover for hand reconciliation.
  done
}

# Move-if-exists, resumable from any partial state: whole-dir mv when the
# destination is absent, recursive no-clobber merge when both sides exist
# (crash-resume), silent no-op when nothing is pending. A completed
# consolidation re-probes as "no old dirs present" → normal update.
migrate_runtime_dirs() {
  (( RT_MOVE_PENDING == 0 )) && return 0
  hdr "runtime-dir consolidation (Phase 133)"
  local d name new
  if [[ "$DRY_RUN" -eq 1 ]]; then
    for d in "${RT_PENDING_DIRS[@]}"; do
      note "would move: $d/ → $RT_NEW_BASE/$(_rt_new_name "$d")/"
    done
    return 0
  fi
  ensure_dir "$TARGET/$RT_NEW_BASE"
  for d in "${RT_PENDING_DIRS[@]}"; do
    name="$(_rt_new_name "$d")"
    new="$TARGET/$RT_NEW_BASE/$name"
    if [[ ! -e "$new" ]]; then
      mv "$TARGET/$d" "$new"
      note "moved: $d/ → $RT_NEW_BASE/$name/"
    else
      _rt_merge_dir "$TARGET/$d" "$new"
      rmdir "$TARGET/$d" 2>/dev/null || true
      if [[ -d "$TARGET/$d" ]]; then
        note "merged: $d/ → $RT_NEW_BASE/$name/ — ⚠ $d/ NOT removed: same-named"
        note "  entries exist on both sides; reconcile the leftovers by hand."
      else
        note "merged: $d/ → $RT_NEW_BASE/$name/ (crash-resume: destination already existed)"
      fi
    fi
  done
  # .gitignore hygiene: the old dot-dir entries a pre-133 install appended
  # (all four in full mode; just .pending-docs/ in loop mode) are now dead.
  # They are consumer-file lines, so we never rewrite them (append-only
  # contract) — just say so once.
  if [[ -f "$TARGET/.gitignore" ]] \
     && grep -qxE '\.(locks|pending-docs|auto-build|subagent-envelopes)/' "$TARGET/.gitignore" 2>/dev/null; then
    note "note: the old .gitignore entries (.subagent-envelopes/ .auto-build/"
    note "      .pending-docs/ .locks/) are now unused — safe to delete by hand."
  fi
  # Worktree ignore lag: a worktree only honors the COMMITTED .gitignore of
  # its checked-out branch, so until the consumer commits the sysop/runtime/
  # append, runtime writes inside a fresh worktree show up in `git status
  # --porcelain` and /review-close's dirty classifier auto-SKIPs the branch.
  note "commit the updated .gitignore before claiming new tasks — worktrees"
  note "  only see committed ignore rules (a pre-existing branch's worktree"
  note "  needs the entry rebased/merged in before its close runs clean)."
}

# ─── Phase 159b: park-namespace rename (sysop/runtime/parked/) ────────────
# The park archive stops living under an /auto-build-shaped name:
#   sysop/runtime/auto-build/parked/ → sysop/runtime/parked/
# /claim-task parks tasks too once it becomes an orchestrator, so the
# owning-skill name in the path is a lie about who writes there. The dir is
# gitignored (untracked), so this is a plain mv — same class as Phase 133.
#
# NOTE the sibling that does NOT move: sysop/runtime/auto-build/ survives as
# /auto-build's per-worktree review.md scratch home. Only parked/
# comes out.
PARK_OLD_REL="sysop/runtime/auto-build/parked"
PARK_NEW_REL="sysop/runtime/parked"
PARK_MOVE_PENDING=0

# Probes the PRE-133 path too, and only that is why --dry-run is honest for a
# pre-133 consumer: their archive is still at .auto-build/parked/ while the
# preview runs, because migrate_runtime_dirs returned early without moving
# anything, so a post-133-only probe would report nothing pending and then
# really move something on apply.
#
# Both probes can be live at once — a wave-1 merge that hits a same-named
# collision leaves .auto-build/ in place — so "only the first can hit in a real
# run" would be wrong.
#
# Gated the same way _rt_compute_pending is (UPDATE_MODE, or a Sysop lock file
# present), and for the same reason: on a target that is not a Sysop consumer,
# `.auto-build/` belongs to some OTHER tool and is not ours to read, let alone
# announce a move for. Ungated, this printed a "would move" for a stranger's
# directory that the apply run then correctly declined to touch.
_park_compute_pending() {
  PARK_MOVE_PENDING=0
  [[ "$UPDATE_MODE" -eq 1 ]] || [[ -f "$TARGET/$LOCK_REL" ]] || return 0
  if [[ -d "$TARGET/$PARK_OLD_REL" ]] || [[ -d "$TARGET/.auto-build/parked" ]]; then
    PARK_MOVE_PENDING=1
  fi
  return 0
}

# Deliberately NOT guarded by _rt_migration_preflight. Recorded here because
# the omission looks like one and is not:
#
#   1. That preflight's stated rationale (see its header) is a split-brain
#      *lock registry* — two registries make every "is anyone working on
#      this?" answer wrong. parked/ is not a registry; it is an archive that
#      only /review-close Step 4c touches, at close (it unlinks a closed
#      task's markers there).
#   2. The cost/benefit is lopsided. A refusal here is clean and
#      side-effect-free — the preflight runs before `hdr "plan"` and long
#      before run_install_pipeline, so nothing is repointed and nothing is
#      half-migrated — but it turns a routine `--update` into a hard stop for
#      any consumer with a second worktree open, which is the normal state of
#      this workflow. Paying that toll to protect an archive rename, when the
#      failure it prevents is marker accumulation rather than a wrong claim
#      answer, is the wrong trade.
#   3. Its lock arm is unreachable from here, though NOT for the reason it
#      looks like. It globs $TARGET/.locks/ — the PRE-133 path — which a
#      stale pre-133 worktree CAN recreate on an otherwise-migrated main (see
#      _rt_migration_preflight's own header). What makes it unreachable is
#      ordering: if .locks/ exists at all, _rt_compute_pending counts it, the
#      preflight fires, and the run exits before migrate_parked_dir is ever
#      called.
#
# Residual risk, accepted, and it has two sides:
#   - WRITE: a worktree on an older branch carries an older auto-build/SKILL.md
#     that still writes the old path, so a park raised from it lands in a dead
#     dir and is never cleaned.
#   - READ: a /review-close run from such a worktree globs the dead path, so a
#     closed task's markers are left behind at the NEW path.
# Both degrade to marker accumulation, not to a wrong claim answer. Note this
# is the INVERSE of the symptom review-close/SKILL.md describes (that one is
# over-reporting a done task as parked, which Phase 134 fixed); here a human
# hunting resumable work under-reports, because the marker is in a dir nothing
# lists. The merge below is no-clobber for the same reason Phase 133's is: a
# crash-resume must not lose a verdict.
migrate_parked_dir() {
  (( PARK_MOVE_PENDING == 0 )) && return 0
  if [[ "$DRY_RUN" -eq 1 ]]; then
    hdr "park-namespace rename (Phase 159b)"
    note "would move: $PARK_OLD_REL/ → $PARK_NEW_REL/"
    return 0
  fi
  local old="$TARGET/$PARK_OLD_REL" new="$TARGET/$PARK_NEW_REL"
  # PARK_MOVE_PENDING can be set by the pre-133 probe alone, so re-confirm the
  # real source BEFORE announcing anything — printing the header first left a
  # bare section with nothing under it whenever this returned here.
  [[ -d "$old" ]] || return 0
  hdr "park-namespace rename (Phase 159b)"
  ensure_dir "$TARGET/$RT_NEW_BASE"
  if [[ ! -e "$new" ]]; then
    mv "$old" "$new"
    note "moved: $PARK_OLD_REL/ → $PARK_NEW_REL/"
  else
    _rt_merge_dir "$old" "$new"
    rmdir "$old" 2>/dev/null || true
    if [[ -d "$old" ]]; then
      note "merged: $PARK_OLD_REL/ → $PARK_NEW_REL/ — ⚠ NOT removed: same-named"
      note "  entries exist on both sides; reconcile the leftovers by hand."
    else
      note "merged: $PARK_OLD_REL/ → $PARK_NEW_REL/ (crash-resume: destination existed)"
    fi
  fi
  # Leave sysop/runtime/auto-build/ itself in place even if now empty — it is
  # still /auto-build's scratch home, not a leftover.
}

# `Q-260`: an `--update` from a $SYSOP_SRC that still names an OLDER clone (a
# re-clone left the variable at the old path) installs that clone's tree, exit 0,
# with `was:`/`now:` as the only tell. `Q-034` covers the clone that has not moved;
# this covers the one that moves the install backwards. Direction is knowable only
# when the installed commit is in the clone read and one commit descends from the
# other; otherwise a conditional sentence, because every forward update from a
# re-rooted clone lands there too. Only a forward move is silent: a sibling branch or
# a shallow clone's cut history reads as neither (Phase 441's round, lens A).
report_update_direction() {
  local old="$1" new="$2" src="${SYSOP_SRC_CLONE:-$REPO_ROOT}"
  # Equal commits are ancestors of each other; `Q-034`'s branch reports them, not this.
  [[ "$old" == "$new" ]] && return 0
  if ! git -C "$REPO_ROOT" rev-parse --git-dir >/dev/null 2>&1; then
    note "the source read ($src) is not a git clone, so this update cannot tell forward from back"
    return 0
  fi
  if git -C "$REPO_ROOT" rev-parse --verify -q "${old}^{commit}" >/dev/null 2>&1; then
    git -C "$REPO_ROOT" merge-base --is-ancestor "$old" "$new" 2>/dev/null && return 0
    if ! git -C "$REPO_ROOT" merge-base --is-ancestor "$new" "$old" 2>/dev/null; then
      note "neither ${old:0:12} (installed) nor ${new:0:12} descends from the other in the source read ($src):"
      note "another branch, or a shallow clone's cut history, so this update cannot tell forward from back."
      note "If the installed commit's changes are not in ${new:0:12}, they are gone from this install: check out"
      note "the line you want there (or pass --ref ${old:0:12}) and re-run the update"
      return 0
    fi
    if [[ -n "$REF_OVERRIDE" ]]; then
      note "--ref $REF_OVERRIDE is older than the installed ${old:0:12}: this update moved Sysop back to it"
      return 0
    fi
    note "⚠ this update moved Sysop BACKWARDS: ${new:0:12} is an ancestor of the installed ${old:0:12}"
    note "source read: $src — it holds the installed commit, but its checkout is older"
    note "check out a newer commit there (or pass --ref ${old:0:12}) and re-run the update"
  else
    note "the installed ${old:0:12} is not in the source read ($src), so this update cannot tell forward from back"
    note "if that clone is OLDER than the one you last installed from (\$SYSOP_SRC still at the path before a"
    note "re-clone), this update moved Sysop backwards: point \$SYSOP_SRC at the newer clone and re-run the update"
  fi
}

# ─── main ────────────────────────────────────────────────────
main() {
  hdr "Sysop installer"
  [[ "$DRY_RUN" -eq 1 ]] && say "(dry-run mode — nothing will be written)"

  # Clean any temp resources (Phase 8/24b divergence shadow, Phase 111 --ref
  # worktree) on every exit path. Both are empty until created, so this is inert
  # for the common fresh-install case.
  trap '_cleanup_install_temp' EXIT

  # Target.
  if [[ -z "$TARGET" ]]; then
    TARGET="$(prompt_target)"
  fi
  if [[ -z "$TARGET" ]]; then
    err "No target specified."
    exit 2
  fi
  TARGET="$(canonicalize_target "$TARGET")"

  if [[ "$TARGET" == "$REPO_ROOT" ]]; then
    err "Refusing to install Sysop into its own source tree."
    exit 2
  fi

  validate_target "$TARGET" || exit 1

  # Phase 75: `--packs auto` → run stack detection now that TARGET is known and
  # validated, then continue as if the detected CSV had been passed to --packs.
  # Translated centrally (before mode dispatch) so fresh/adopt paths share it;
  # PACKS_PROVIDED stays 1, so an empty detection means core-only, never a
  # surprise interactive prompt. 'auto' is standalone — reject combining it with
  # explicit packs here rather than letting resolve_packs die on "unknown pack
  # 'auto'". Skipped under --check (read-only; it reads packs from the lock).
  if [[ ",$PACKS_ARG," == *",auto,"* ]] && [[ "$PACKS_ARG" != "auto" ]]; then
    err "--packs auto must be used on its own, not combined with other packs (got: '$PACKS_ARG')."
    exit 2
  fi
  if [[ "$PACKS_ARG" == "auto" ]] && [[ "$CHECK_MODE" -eq 0 ]]; then
    PACKS_ARG="$(detect_packs)"
    if [[ -n "$PACKS_ARG" ]]; then
      say "  → auto-detected packs: ${PACKS_ARG//,/, }"
    else
      say "  → auto-detect found no populated-pack signals; installing core only."
    fi
  fi

  # Dispatch read-only and adopt modes.
  # Who owns .agents/skills.json, as the lock recorded it before this run. Read
  # before the --adopt dispatch: a re-adopt rebuilds the lock from a dry pipeline,
  # and an unread value would drop the key from a lock that was otherwise unchanged.
  if [[ -f "$TARGET/$LOCK_REL" ]]; then
    AGY_MANIFEST_PRIOR="$(lock_field antigravity_manifest)"
    [[ "$AGY_MANIFEST_PRIOR" == "created" || "$AGY_MANIFEST_PRIOR" == "entry" ]] || AGY_MANIFEST_PRIOR=""
    AGY_HOOKS_PRIOR="$(lock_field --quiet agy_hooks)"
    [[ "$AGY_HOOKS_PRIOR" == "created" || "$AGY_HOOKS_PRIOR" == "entry" ]] || AGY_HOOKS_PRIOR=""
  fi
  if [[ "$CHECK_MODE" -eq 1 ]]; then
    cmd_check
    return 0
  fi
  if [[ "$ADOPT_MODE" -eq 1 ]]; then
    cmd_adopt
    return 0
  fi

  # T7 (Phase 128): a fresh install writes the sysop/ vendor dir; refuse if a
  # sysop/ already exists that Sysop did NOT create (no lock present) — a
  # consumer's own directory we'd clobber with no preserve semantics. A sysop/
  # from a prior Sysop install (lock present) is a normal re-install and passes
  # through. No --force bypass for the genuine collision: clobbering is
  # unrecoverable.
  if [[ "$UPDATE_MODE" -eq 0 ]] && [[ ! -f "$TARGET/$LOCK_REL" ]]; then
    local _existing_sysop
    if _existing_sysop="$(_ns_foreign_sysop_dir)"; then
      err "A '$_existing_sysop' path already exists and isn't a Sysop install (no lock)."
      err "  Sysop installs its vendor files under sysop/. Rename or remove your existing"
      err "  sysop/ directory before installing Sysop."
      exit 1
    fi
    # Phase 128 (Finding 4): a lockless fresh install over a committed OLD-layout
    # Sysop tree (flat scripts/*, root WORKFLOW*.md) — e.g. an install whose
    # .claude/sysop.lock was lost. A plain install would write sysop/ ALONGSIDE the
    # flat tree, stranding it as an unmanaged duplicate (no migration/sweep/
    # preservation — all UPDATE_MODE-gated) and re-arming hooks over any local
    # edits. Refuse with guidance: --adopt rebuilds the lost lock, then --update
    # migrates. Requires CORROBORATED evidence (2+ vendor basenames, or one plus a
    # Sysop artifact) so a genuinely-new consumer who owns a single colliding
    # basename isn't false-refused. (SELECTED_PACKS isn't resolved yet, so this is a
    # core-only probe — enough, since every real install ships core scripts.)
    if _ns_old_layout_corroborated; then
      err "Old-layout Sysop files exist at flat scripts/ but there's no lock file."
      err "  This looks like a Sysop install whose lock was lost. A fresh install would"
      err "  write sysop/ and strand the old flat scripts/ tree as an unmanaged duplicate"
      err "  (and re-arm hooks over any local edits). Recover tracking instead:"
      err "    bash ${SYSOP_SRC_CLONE:-$REPO_ROOT}/install.sh $TARGET --adopt"
      err "  then run the migration update:"
      err "    bash ${SYSOP_SRC_CLONE:-$REPO_ROOT}/install.sh $TARGET --update"
      err "  (Or, if these flat scripts/ are NOT from Sysop, move them aside and re-run.)"
      exit 1
    fi
  fi

  # Phase 111: --ref pins the source to a reviewed release tag/rev instead of the
  # clone's live HEAD, so a cautious consumer can install/update from a
  # known-good release rather than tracking whatever HEAD happens to be. There is
  # no ref-establishment step in the copy path — every install_* reads $REPO_ROOT
  # directly — so we materialise the rev into a temp worktree (the
  # reconstruct_old_install pattern) and re-point $REPO_ROOT at it for the whole
  # pipeline. get_sysop_commit then records the rev's commit in the lock, and a
  # later --check correctly reports the consumer as N commits behind HEAD.
  # Rejected for --adopt/--check at arg-validation. Cleaned by the EXIT trap.
  if [[ -n "$REF_OVERRIDE" ]]; then
    if ! git -C "$REPO_ROOT" rev-parse --git-dir >/dev/null 2>&1; then
      err "--ref requires the Sysop source to be a git clone (source: $REPO_ROOT)."
      exit 2
    fi
    local _ref_commit
    if ! _ref_commit="$(git -C "$REPO_ROOT" rev-parse --verify "${REF_OVERRIDE}^{commit}" 2>/dev/null)"; then
      err "--ref: cannot resolve '$REF_OVERRIDE' in the Sysop source ($REPO_ROOT)."
      err "  If it's a release tag your clone hasn't fetched yet:"
      err "    git -C $REPO_ROOT fetch --tags"
      exit 1
    fi
    SYSOP_SRC_CLONE="$REPO_ROOT"
    REF_COMMIT="$_ref_commit"
    REF_WORKTREE="$(mktemp -d)"
    rmdir "$REF_WORKTREE"   # git worktree add wants a non-existing path
    if ! git -C "$SYSOP_SRC_CLONE" worktree add --detach --quiet "$REF_WORKTREE" "$REF_OVERRIDE" 2>/dev/null; then
      err "--ref: failed to materialise the Sysop source at '$REF_OVERRIDE'."
      REF_WORKTREE=""   # nothing to clean
      exit 1
    fi
    REPO_ROOT="$REF_WORKTREE"
    # Phase 128 (Finding 5): --ref re-points SOURCE content only; destination wiring
    # stays new-layout (dst=$TARGET/sysop/scripts, …). A ref cut BEFORE the sysop/
    # namespace ships OLD script bodies (flat SCRIPT_DIR / parent.parent self-
    # location) into new-layout paths — a silently broken install that still exits 0.
    # The clone-HEAD T6 shim can't catch this (it greps the live installer, not the
    # ref). Detect the era from the materialised installer (the same 'sysop/scripts'
    # marker T6 uses) and hard-refuse a pre-namespace ref.
    if ! grep -q 'sysop/scripts' "$REF_WORKTREE/install.sh" 2>/dev/null; then
      err "--ref '$REF_OVERRIDE' predates the sysop/ vendor namespace (Phase 128)."
      err "  Its scripts self-locate at flat scripts/, but this installer wires them into"
      err "  sysop/scripts/ — the result would be silently broken. Options:"
      err "    • pin a rev that post-dates the sysop/ namespace — a newer release tag if one"
      err "      exists, or a commit SHA; omitting --ref copies the clone's working tree, or"
      err "    • check out that tag and run ITS OWN installer instead of this one:"
      err "        git -C ${SYSOP_SRC_CLONE:-$REPO_ROOT} checkout $REF_OVERRIDE && bash install.sh $TARGET"
      exit 1
    fi
    say "  → pinned to $REF_OVERRIDE (${_ref_commit:0:12})"
  fi

  # Phase 306 (`Q-539`): REPO_ROOT is final here — --ref has re-pointed it if it
  # was going to. Probe before anything is read out of the source or written to
  # the target, so the warning precedes the install rather than trailing it.
  probe_source_tree_state

  local lock_path="$TARGET/$LOCK_REL"
  local -a old_managed=()
  local old_commit="" installed_at=""

  if [[ "$UPDATE_MODE" -eq 1 ]]; then
    if [[ ! -f "$lock_path" ]]; then
      err "No lock file at $(rel "$lock_path"). This install pre-dates Phase 7."
      err "Run with --adopt first to backfill tracking, then --update."
      exit 1
    fi
    # Load lock fields.
    old_commit="$(lock_field sysop_commit)"
    # ISSUE-0047: a lock with no sysop_commit anchor cannot anchor Phase 24b's
    # 3-way divergence detection — reconstruct_old_install() returns 1, and the
    # clean-tree fallback then overwrites in-scope consumer scripts undetected
    # (same effect as --force, but silent, exit 0). The read-only --check path
    # already hard-errors on exactly this; make the *destructive* --update at
    # least as strict — but ONLY when a real anchor was actually possible:
    #   • git source → get_sysop_commit yields a real sha, so an empty/"unknown"
    #     lock anchor is corruption (the jig→sysop migration lost it) → fail
    #     closed, and --adopt can rebuild it.
    #   • non-git source (unpacked tarball/zip — an "any agent or none" path) →
    #     the source itself can only ever yield "unknown", so a "unknown" lock
    #     anchor is NORMAL, not corruption. Failing closed there would break the
    #     documented update flow AND advertise a --adopt recovery that provably
    #     can't help (adopt would just re-write "unknown"). Leave that population
    #     on the existing Phase-99 fallback (proceed-if-clean, abort-if-dirty).
    # --force opts out of preservation deliberately, so it is exempt either way.
    # (ANCHOR_OVERRIDE is empty in --update mode — validated at arg parse — so
    # get_sysop_commit here only ever takes its HEAD-or-"unknown" branch.)
    local _src_anchor; _src_anchor="$(get_sysop_commit)"
    if [[ "$FORCE" -eq 0 ]] && [[ "$_src_anchor" != "unknown" ]] \
         && { [[ -z "$old_commit" ]] || [[ "$old_commit" == "unknown" ]]; }; then
      err "Lock at $(rel "$lock_path") has no sysop_commit anchor, so committed-edit"
      err "preservation (Phase 24b) cannot run — proceeding would overwrite in-scope"
      err "consumer scripts (sysop/scripts/*, sysop/scripts/hooks/*) undetected (BeanRider ISSUE-0047)."
      err ""
      err "  Options:"
      err "    1. Re-adopt to rebuild the anchor, then re-run the update:"
      err "         bash ${SYSOP_SRC_CLONE:-$REPO_ROOT}/install.sh $TARGET --adopt"
      err "       (--adopt rewrites a lock whose anchor is missing — no need to delete"
      err "        it first; preservation then works on the next --update. Add"
      err "        --anchor <REV> to pin a specific known rev.)"
      err "    2. Overwrite ALL managed paths without preservation (only if you have no"
      err "       local script edits to keep):"
      err "         bash sysop/scripts/sysop-update.sh --force"
      exit 1
    fi
    installed_at="$(lock_field installed_at)"
    local line
    while IFS= read -r line; do
      [[ -n "$line" ]] && old_managed+=("$line")
    done < <(lock_field managed_paths)
    for line in ${old_managed[@]+"${old_managed[@]}"}; do
      OLD_MANAGED_NEW["$(_ns_old_to_new "$line")"]=1
    done
    # If --packs not given, take packs from the lock so the re-install matches
    # the consumer's prior pack selection.
    if [[ -z "$PACKS_ARG" ]]; then
      local pack_line
      while IFS= read -r pack_line; do
        [[ -z "$pack_line" ]] && continue
        if [[ -z "$PACKS_ARG" ]]; then
          PACKS_ARG="$pack_line"
        else
          PACKS_ARG="$PACKS_ARG,$pack_line"
        fi
      done < <(lock_field packs)
    fi

    # Phase 123: resolve the install mode. Pre-123 locks have no `mode` field →
    # empty → full (what every pre-loop install was). --update without --mode
    # re-applies the recorded mode; --update --mode full on a loop install is the
    # additive loop→full upgrade; --update --mode loop on a full install is the
    # downgrade (`Q-671`).
    local lock_mode; lock_mode="$(lock_field mode)"
    # Pre-123 locks have no `mode` (empty → full); an unknown/corrupt value (a
    # hand-edit, or a mode written by a newer installer) also normalizes to full
    # rather than flowing through as a silent non-loop with the garbage
    # re-persisted verbatim by write_lock_file.
    [[ "$lock_mode" =~ ^(loop|full)$ ]] || lock_mode="full"
    if [[ "$MODE_PROVIDED" -eq 1 ]]; then
      if [[ "$INSTALL_MODE" == "$lock_mode" ]]; then
        :
      elif [[ "$lock_mode" == "loop" && "$INSTALL_MODE" == "full" ]]; then
        say "  → upgrading loop → full (additive: adds lifecycle skills, scripts, and the tasks/ scaffold)"
      else
        # `Q-671`. The lifecycle paths leave MANAGED_PATHS, so the obsolete-path
        # sweep below removes them; install_permissions strips the full-only rules
        # and hooks. A live claim would be stranded: the downgrade removes the
        # scripts that release one (_downgrade_live_claims says what counts).
        DOWNGRADE=1
        say "  → downgrading full → loop (removes the lifecycle skills, scripts, workflow docs and tasks/ scaffold; keeps tasks/index.yml, your task bodies and everything you own)"
        local -a _live=()
        _downgrade_live_claims
        if (( ${#_live[@]} > 0 )); then
          if [[ "$DRY_RUN" -eq 1 ]]; then
            note "⚠ the apply will refuse: ${#_live[@]} claim(s) are live (${_live[*]})"
          else
            err "Downgrade refused: ${#_live[@]} claim(s) are live: ${_live[*]}"
            err "  The downgrade removes the scripts that release a claim (claim_task.sh, batch_work.sh,"
            err "  close_batch.sh). Close or release each first (bash sysop/scripts/claim_task.sh --release <ID>;"
            err "  a batch: bash sysop/scripts/batch_work.sh --release <N>), then re-run."
            exit 2
          fi
        fi
      fi
    else
      INSTALL_MODE="$lock_mode"
    fi

  fi

  # Phase 142: re-read the Codex-links and Antigravity choices from the lock. Precedence
  # is CLI flag > lock > default off (Phase 511), with NO --update scoping — a plain
  # re-install over an existing install is a supported path (see the runtime-migration
  # comment below), and ignoring the fields there would silently drop setups the lock has
  # on, or resurrect ones the consumer turned off. A recorded true turns a setup on and a
  # recorded false leaves it off; every lock written from Phase 142 to 510 records
  # codex_links true unless the consumer opted out, so those installs keep their links.
  # Anything else is read from the tree (`_resolve_setup_choices`).
  _resolve_setup_choices "$(lock_field codex_links)" "$(lock_field antigravity)" \
    "$(lock_field antigravity_manifest)"

  # Packs (from --packs, lock-derived above, or interactive). PACKS_PROVIDED
  # gates the picker so an explicit `--packs ''` (or a `--packs auto` that
  # detected nothing) installs core only instead of silently prompting.
  local packs_input="$PACKS_ARG"
  if [[ -z "$packs_input" ]] && [[ "$PACKS_PROVIDED" -eq 0 ]] && [[ "$UPDATE_MODE" -eq 0 ]]; then
    packs_input="$(prompt_packs)"
  fi
  resolve_selected_packs "$packs_input"

  # Phase 142: Codex-link preflight, PINNED HERE. It must run after the lock load
  # above (which resolves CODEX_LINKS from a prior opt-out) and strictly before
  # the Phase-128 migration block below — that ordering is what puts it ahead of
  # _ns_precompute_and_derive's hidden DRY_RUN pipeline, the pre-update snapshot
  # commit, the namespace moves, and the runtime migration, i.e. before every
  # target mutation on both the fresh and update paths. Moving it later would
  # leave a consumer with a half-mutated tree behind a collision error.
  preflight_codex_links
  preflight_antigravity

  # Phase 128 (§5 steps 2–3): detect + prepare a sysop/ namespace migration. Only
  # relevant in --update (a fresh install already writes the new layout). Fire on
  # EITHER signal: an old-layout vendor file still at flat scripts/ (tree-probe),
  # OR an old-spelled lock even though the tree has already moved (the crash-resume
  # window — a migration that relocated the files but died before rewriting the
  # lock; Finding 1). Missing that second signal left MIGRATION_MODE=0 on resume, so
  # the shadow never moved and copy_file silently overwrote consumer edits.
  if [[ "$UPDATE_MODE" -eq 1 ]] \
     && { _ns_migration_pending || _ns_lock_is_old_spelled "${old_managed[@]}"; }; then
    # Derive the full move map + NS_MOVE_PENDING (read-only precompute). Empty
    # pending is legal: a crash-resume can leave the tree already at sysop/ with the
    # lock still old-spelled, and this re-entry must still run the shadow move,
    # settings migration, sweep normalization, and per-file preservation to finish.
    _ns_precompute_and_derive || true
    # The T7 preflight hard-refuses on extra worktrees / active locks / a foreign
    # sysop dir — all normal workflow states. Only demand a quiet queue when real
    # working-tree moves remain (Finding 3); a pure resume (nothing left to move)
    # must not block a routine --update, and it now runs AFTER the derive.
    if (( NS_MOVE_PENDING > 0 )); then
      _ns_migration_preflight
    fi
    # Enter migration mode only when there is real migration WORK: pending
    # working-tree moves, OR an old-spelled lock still to heal (crash-resume /
    # adopt-bridge). The tree-probe fires on a SINGLE flat file, so a fully-migrated
    # consumer who keeps their OWN file at a shipped basename (scripts/run_checks.sh
    # — scripts/ was the consumer's dir pre-128) trips it on every --update; without
    # this gate MIGRATION_MODE would latch permanently (pending=0, lock new-spelled),
    # suppressing the post-overwrite delta report and printing migration noise
    # forever. pending=0 + new-spelled lock ⇒ plain update. Preservation of the
    # already-migrated sysop/scripts/* is unaffected — copy_file's Phase-24b path
    # keys on UPDATE_MODE + the shadow, not MIGRATION_MODE.
    if (( NS_MOVE_PENDING > 0 )) || _ns_lock_is_old_spelled "${old_managed[@]}"; then
      MIGRATION_MODE=1
    fi
  fi

  # Needs MIGRATION_MODE (an old flat scripts/hooks/ key names a hook only in a migration)
  # and runs before the first write: the namespace move, the snapshot and the copy follow.
  refuse_accept_upstream_hooks

  # Phase 133: detect the runtime-dir consolidation. Fires on --update AND on
  # a plain re-install over an existing install (lock present — the T7 guard
  # deliberately lets that path through, and it installs post-133 writers, so
  # skipping the move there would strand live locks/parked archives at the old
  # paths while every new resolver reads sysop/runtime/ — the exact split-brain
  # the preflight exists to refuse; adversarial-review finding, 2026-07-19).
  # Never on a genuinely fresh target: a lock-less repo's .locks/ or
  # .pending-docs/ would be some OTHER tool's directory — not ours to move.
  # The preflight hard-refuses on extra worktrees / active locks BEFORE the
  # confirm, mirroring the namespace T7 ordering, and only when real moves
  # are pending.
  if [[ "$UPDATE_MODE" -eq 1 ]] || [[ -f "$TARGET/$LOCK_REL" ]]; then
    _rt_compute_pending
    if (( RT_MOVE_PENDING > 0 )); then
      _rt_migration_preflight
    fi
  fi

  # Plan summary.
  hdr "plan"
  say "  target:  $TARGET"
  if (( ${#SELECTED_PACKS[@]} > 0 )); then
    say "  packs:   ${SELECTED_PACKS[*]}"
  else
    say "  packs:   (core only)"
  fi
  if [[ "$INSTALL_MODE" == "loop" ]]; then
    say "  install: loop  (convention loop only — no task queue / merge gate)"
  else
    say "  install: full"
  fi
  if [[ "$UPDATE_MODE" -eq 1 ]]; then
    say "  mode:    update (was at ${old_commit:0:12})"
  else
    say "  mode:    $([[ "$DRY_RUN" -eq 1 ]] && echo "dry-run" || echo "apply")"
  fi
  if [[ "$MIGRATION_MODE" -eq 1 ]]; then
    say "  layout:  MIGRATING to the sysop/ vendor dir (Phase 128) — ${#NS_MOVE_OLD[@]} path(s) move;"
    say "           scripts/ → sysop/scripts/, WORKFLOW*.md → sysop/docs/, SYSOP_ISSUES.md → sysop/"
  fi
  if (( RT_MOVE_PENDING > 0 )); then
    say "  runtime: consolidating ${RT_MOVE_PENDING} runtime dir(s) → sysop/runtime/ (Phase 133)"
  fi

  if [[ "$DRY_RUN" -eq 0 ]]; then
    if ! confirm "Proceed?"; then
      say "Aborted."
      exit 0
    fi
  fi

  # Phase 142: the Codex symlink capability probe. Deliberately AFTER the
  # confirm — it is the one part of the Codex preflight that WRITES (a throwaway
  # dir inside the target), and a run the user declines must leave their repo
  # untouched. Still ahead of the snapshot commit and the pipeline, so its
  # verdict is settled by the time install_codex_links runs.
  probe_codex_link_capability

  # Update mode: snapshot dirty managed paths into a commit before overwriting.
  # settings.json is intentionally excluded — install_permissions merges
  # set-union rather than overwriting, so the user's edits are preserved
  # without needing a snapshot. --force skips the snapshot step entirely.
  local snapshot_hash=""
  if [[ "$UPDATE_MODE" -eq 1 ]] && [[ "$FORCE" -eq 0 ]]; then
    hdr "pre-update snapshot"
    local -a snap_candidates=()
    local mp
    for mp in "${old_managed[@]}"; do
      [[ "$mp" == ".claude/settings.json" || "$mp" == ".agents/skills.json" || "$mp" == ".agents/hooks.json" || "$mp" == "AGENTS.md" ]] && continue
      snap_candidates+=("$mp")
    done
    # Phase 128 (adversarial review Finding 1 — HIGH data-loss guard): a migration
    # can carry a dirty vendor-script edit on EITHER spelling and the lock's
    # managed_paths above may not name the on-disk one:
    #   • adopt-bridge — lock NEW-spelled, tree still OLD-layout → the edit lives at
    #     the OLD spelling (scripts/*), unmatched by the new-spelled entries above.
    #   • crash-resume — lock OLD-spelled, tree already moved → the edit lives at the
    #     NEW spelling (sysop/scripts/*), unmatched by the old-spelled entries above.
    # Add BOTH spellings of every moving path (git status ignores the non-existent
    # side) so a dirty edit is caught → snapshot commit, or fail-closed — never the
    # silent Phase-99 clean-tree overwrite. NS_MOVE_OLD/NEW were populated by the
    # migration precompute above.
    if [[ "$MIGRATION_MODE" -eq 1 ]]; then
      (( ${#NS_MOVE_OLD[@]} > 0 )) && snap_candidates+=("${NS_MOVE_OLD[@]}")
      (( ${#NS_MOVE_NEW[@]} > 0 )) && snap_candidates+=("${NS_MOVE_NEW[@]}")
    fi
    # Phase 306 (`Q-542`): choose the ROLLBACK anchor, which is not the same
    # question the rest of this function asks. `old_commit` is the lock as it
    # stands on disk; the snapshot's job is to name the last state an operator
    # can return to, which is the lock as COMMITTED. Those differ whenever an
    # earlier --update advanced the on-disk lock and was not committed — and the
    # documented flow leaves every update uncommitted for review ("The update is
    # uncommitted — review and commit intentionally"), so this is the ordinary
    # run-update-twice case, not a crash. Measured in BeanRider: snapshot
    # `6b972f5` reads "was at 6de1581c" while the lock inside that commit and
    # inside its parent both read 9f03becf.
    local snapshot_anchor="$old_commit" superseded=""
    local _committed_anchor
    _committed_anchor="$(committed_lock_field sysop_commit)"
    # `unknown` is get_sysop_commit's sentinel for a non-git source, and the file
    # already guards it at seven other sites. Without it here, a tarball install
    # that was committed and then updated from a git clone anchors its snapshot to
    # the literal string `unknown` — a permanent commit message naming nothing,
    # with the one real SHA demoted to the parenthetical. That is strictly worse
    # than the pre-phase behaviour for that population, which named a real commit.
    # Treat the sentinel as "no committed answer" and fall back. Found by the round.
    if [[ -n "$_committed_anchor" ]] && [[ "$_committed_anchor" != "unknown" ]] \
       && [[ "$_committed_anchor" != "$old_commit" ]]; then
      snapshot_anchor="$_committed_anchor"
      superseded="$old_commit"
      say "  ⚠ an earlier --update advanced the lock on disk and was never committed."
      note "committed lock: ${_committed_anchor:0:12}   on-disk lock: ${old_commit:0:12}"
      note "anchoring the snapshot to ${_committed_anchor:0:12} — the last committed state."
      note "the snapshot therefore holds a MIX: already-overwritten files with the older lock."
    fi
    # A kept hook is read from the same last committed state (`_hooks_dir_state`).
    HOOKS_BASE="$snapshot_anchor"
    if (( ${#snap_candidates[@]} > 0 )); then
      snapshot_hash="$(snapshot_managed_paths "$snapshot_anchor" "$superseded" "${snap_candidates[@]}")"
    fi
    if [[ -z "$snapshot_hash" ]]; then
      note "no dirty managed paths — skipping snapshot commit"
    else
      note "snapshot commit: ${snapshot_hash:0:12}"
    fi
  fi
  # The target's state before this update writes anything, for the closing line:
  # an update tolerates unrelated dirt, so a dirty tree afterwards does not mean the
  # update changed it.
  local pre_update_state=""
  [[ "$UPDATE_MODE" -eq 1 ]] && pre_update_state="$(_target_tree_state)"

  # Update mode (Phase 8 + Phase 24b): pre-overwrite divergence detection.
  # Reconstruct what Sysop's OLD checkout would have produced, then diff
  # against consumer's HEAD to find committed local edits the overwrite would
  # lose (Phase 8 — warn-and-proceed for ALL managed paths). The same shadow
  # tree is then kept alive through run_install_pipeline so copy_file() can
  # per-file-diff against it for Phase 24b's in-scope paths (warn-AND-skip
  # for sysop/scripts/* and sysop/scripts/hooks/*). --force skips both steps (same
  # semantics as the pre-update snapshot).
  #
  # Decision 11: divergence runs in dry-run too, so the plan output reflects
  # would-be preservation decisions before commitment.
  DIVERGED_PATHS=()
  OLD_COMMIT="$old_commit"   # exposed to copy_file's preservation warn line
  [[ "$UPDATE_MODE" -eq 1 ]] && load_kept_base_prev
  if [[ "$UPDATE_MODE" -eq 1 ]] && [[ "$FORCE" -eq 0 ]]; then
    hdr "pre-overwrite divergence check"
    DIVERGENCE_SHADOW="$(mktemp -d)"
    # Cleaned by _cleanup_install_temp (the unified EXIT trap set in main),
    # which also removes the Phase 111 --ref worktree. DIVERGENCE_SHADOW is set
    # once and never reassigned, so no prior dir leaks.
    local divergence_packs_csv=""
    local p
    for p in "${SELECTED_PACKS[@]}"; do
      if [[ -z "$divergence_packs_csv" ]]; then
        divergence_packs_csv="$p"
      else
        divergence_packs_csv="$divergence_packs_csv,$p"
      fi
    done
    # The old lock's packs too: the old install had them, so a script of a pack this update
    # drops has its old copy here, and the sweep can tell an edited one from an untouched one.
    while IFS= read -r p; do
      [[ -n "$p" ]] || continue
      [[ ",$divergence_packs_csv," == *",$p,"* ]] && continue
      divergence_packs_csv="${divergence_packs_csv:+$divergence_packs_csv,}$p"
    done < <(lock_field packs)
    if reconstruct_old_install "$old_commit" "$DIVERGENCE_SHADOW" "$divergence_packs_csv"; then
      # Phase 128 (adversarial review Finding 3): in migration mode the lock's
      # managed_paths may be NEW-spelled (adopt-bridge) while the consumer's HEAD
      # is still OLD-layout, so `HEAD:sysop/scripts/X` misses. Normalize each
      # entry to its on-disk (old) spelling so committed edits are actually
      # detected + reported (a pre-namespace-anchor shadow is old-layout, so both
      # sides align; an adopt-reachable shadow is new-layout and simply skips —
      # copy_file's preservation still covers that case).
      local -a _dc_managed=()
      if [[ "$MIGRATION_MODE" -eq 1 ]]; then
        local _omp _alt
        for _omp in "${old_managed[@]}"; do
          if [[ -e "$TARGET/$_omp" ]]; then
            _dc_managed+=("$_omp")
          else
            _alt="$(_ns_new_to_old "$_omp")"
            if [[ "$_alt" != "$_omp" && -e "$TARGET/$_alt" ]]; then
              _dc_managed+=("$_alt")
            else
              _dc_managed+=("$_omp")
            fi
          fi
        done
      else
        _dc_managed=("${old_managed[@]}")
      fi
      # The warning compares against shadows rebuilt with the consumer's layer
      # files (_divergence_prepare_layers); DIVERGENCE_SHADOW itself stays as built
      # above, because copy_file's sysop/scripts preservation reads it.
      _divergence_prepare_layers "$divergence_packs_csv"
      detect_committed_divergence "$DIVERGENCE_COMPARE_BASE" "${_dc_managed[@]}"
      if (( ${#DIVERGED_PATHS[@]} == 0 )); then
        note "no committed local edits detected"
      else
        note "${#DIVERGED_PATHS[@]} managed path(s) carry committed local edits"
      fi
    elif [[ -z "$snapshot_hash" ]]; then
      # Phase 99 clean-tree fallback (tester round): the OLD ancestor is
      # unreachable — the lock's sysop_commit isn't in $REPO_ROOT and can't be
      # fetched (e.g. it was force-pushed away, as in the tester snapshot-mirror
      # update flow, so a plain `git fetch` can't restore it). Without it we
      # can't 3-way-diff to detect COMMITTED local edits to in-scope scripts.
      # But the pre-update snapshot found NO dirty managed paths — the working
      # tree is clean w.r.t. every managed path — so there are no UNCOMMITTED
      # edits to preserve either, and the abort here made the documented update
      # flow unusable for a consumer who never touched a script. Proceed:
      # DIVERGED_PATHS stays empty and copy_file finds no ancestor file in the
      # (empty) shadow, so it overwrites normally — same effect as --force, but
      # snapshot-backed on the uncommitted axis. Warn about the one residual
      # case we cannot verify: a consumer who *committed* an edit to a managed
      # script would have it overwritten undetected.
      hdr "⚠  ancestor unreachable — committed-edit detection skipped"
      note "the lock's sysop_commit ${old_commit:0:12} can't be reached, so COMMITTED edits"
      note "to managed scripts can't be detected. The working tree is CLEAN for every managed"
      note "path (nothing uncommitted to preserve), so this update proceeds and overwrites"
      note "in-scope scripts from upstream."
      # A non-git source cannot fetch, and is no clone (Phase 441's round, lens A).
      if git -C "$REPO_ROOT" rev-parse --git-dir >/dev/null 2>&1; then
        note "If you COMMITTED edits to sysop/scripts/*, they are overwritten here — recover them from"
        note "git history, or re-run after fetching the ancestor by SHA (host/GC permitting):"
        note "  git -C ${SYSOP_SRC_CLONE:-$REPO_ROOT} fetch origin $old_commit && bash sysop/scripts/sysop-update.sh"
        note "A clone OLDER than the one you last installed from lacks that commit too (\$SYSOP_SRC still at the"
        note "path before a re-clone): then point \$SYSOP_SRC at the newer clone instead — this update installs the older tree."
      else
        note "If you COMMITTED edits to sysop/scripts/*, they are overwritten here — recover them from git history."
      fi
    else
      # Phase 24b fail-closed: in --update without --force, abort if we can't
      # compute per-file ancestors for the in-scope preservation set AND the
      # working tree carries dirty managed paths (snapshot_hash set). Phase 8's
      # "warn and proceed" was the failure mode that motivated ISSUE-0024/0025 —
      # silent loss of customizations the consumer thought were safe. The snapshot
      # above has already committed the dirty paths (outside --dry-run), so this stop
      # holds for one run: a re-run finds a clean tree and takes the fallback above,
      # and the edits stay in the snapshot commit. Option 3 says so. The other hatches:
      # --force, or fetching the missing commit (by SHA) and retrying.
      # --accept-upstream changes nothing here, so it is not offered.
      err "Phase 24b requires a recoverable ancestor for sysop/scripts/* and sysop/scripts/hooks/* preservation."
      err "  reconstruct_old_install failed — see note: line above for the specific cause,"
      err "  and there were uncommitted edits to managed paths to preserve."
      err ""
      err "  Options:"
      err "    1. git -C ${SYSOP_SRC_CLONE:-$REPO_ROOT} fetch origin $old_commit && bash sysop/scripts/sysop-update.sh"
      err "       (fetch the lock's sysop_commit BY SHA — a plain 'git fetch' cannot restore"
      err "        a force-pushed commit; the by-SHA fetch is best-effort, working only while"
      err "        the host still serves the orphaned object. If it can't be fetched, use 2 or 3.)"
      err "    2. bash sysop/scripts/sysop-update.sh --force"
      err "       (skip preservation; overwrite all managed paths)"
      if [[ "$snapshot_hash" == DRY-RUN-SNAPSHOT-HASH ]]; then
        err "    3. commit your edits to the managed paths, then bash sysop/scripts/sysop-update.sh"
        err "       (with nothing uncommitted the update proceeds and overwrites in-scope files;"
        err "        your edits stay in git history)"
      else
        err "    3. bash sysop/scripts/sysop-update.sh again: this run committed your edits as the"
        err "       pre-update snapshot ${snapshot_hash:0:12}, so the tree is now clean and a re-run"
        err "       proceeds and overwrites in-scope files; restore your edits from that commit"
      fi
      err "    (--accept-upstream changes nothing at this check.)"
      err ""
      err "  See WORKFLOW.md § 8.2c for the full preservation contract."
      exit 1
    fi

    report_pre_overwrite_divergence
  fi

  # Phase 128 (§5 steps 4–6): with divergence detected + reported on OLD paths,
  # move BOTH the working tree and the reconstructed shadow to the new layout,
  # then remap DIVERGED_PATHS and migrate the settings files. After this the
  # standard pipeline below runs layout-blind: copy_file's Phase-24b preservation
  # (keyed on the moved shadow ancestor) and the obsolete sweep both operate on
  # new-layout paths with zero special-casing. Ordering is load-bearing — the
  # remap runs AFTER report_pre_overwrite_divergence (which needs old spellings
  # for its `git show HEAD:./<path>` hints) and BEFORE report_post_overwrite_deltas.
  if [[ "$MIGRATION_MODE" -eq 1 ]] && [[ "$DRY_RUN" -eq 0 ]]; then
    hdr "namespace migration (Phase 128)"
    note "moving ${#NS_MOVE_OLD[@]} vendor path(s) into sysop/"
    _ns_move_tree "$TARGET" git
    _ns_move_issues_log
    # Prune the now-empty old vendor dirs git mv leaves behind (scripts/,
    # scripts/hooks/, scripts/ci/, scripts/run_checks/). -empty protects any
    # consumer-owned files that were living alongside in scripts/.
    [[ -d "$TARGET/scripts" ]] && find "$TARGET/scripts" -depth -type d -empty -delete 2>/dev/null
    [[ -n "$DIVERGENCE_SHADOW" && -d "$DIVERGENCE_SHADOW" ]] && _ns_move_tree "$DIVERGENCE_SHADOW" plain
    _ns_remap_diverged_paths
    _ns_migrate_settings
  fi

  # Finding 2: normalize any --accept-upstream keys old→new so copy_file's new-spelled
  # preservation lookup matches a pre-migration consumer's flat-scripts/ path. Runs in
  # BOTH dry-run and apply (copy_file's preservation preview consults ACCEPT_UPSTREAM in
  # dry-run too), and independent of the tree-move above so it fires on every migration.
  [[ "$MIGRATION_MODE" -eq 1 ]] && _ns_remap_accept_upstream

  # Phase 133: consolidate the runtime dirs. Runs after the namespace move (a
  # pre-128 consumer gets both waves in one --update) and before the pipeline
  # (whose ensure_runtime_gitignore appends the new sysop/runtime/ entry).
  # Handles its own dry-run plan; no-op when nothing is pending.
  migrate_runtime_dirs

  # Phase 159b: park-namespace rename. MUST run after migrate_runtime_dirs —
  # a pre-133 consumer's parked archive arrives as .auto-build/parked/ and is
  # only at sysop/runtime/auto-build/parked/ once that wave has run, so
  # computing pending before it would miss the two-wave case entirely.
  _park_compute_pending
  migrate_parked_dir

  # Execute install pipeline (populates MANAGED_PATHS; copy_file consumes
  # DIVERGENCE_SHADOW for Phase 24b per-file preservation).
  MANAGED_PATHS=()
  run_install_pipeline

  # Phase 13: seed SYSOP_ISSUES.md under sysop/ (Phase 128) on fresh install
  # only. Skip on --update / --adopt / --check (those modes don't reach here:
  # --check + --adopt return early above, and --update treats the friction log
  # as project-owned). Helper itself skips silently if the file exists.
  # Phase 123: in loop mode, SYSOP_ISSUES.md stays lazy (created by the first
  # friction capture, not at install — zero-root-footprint).
  # Phase 131 (round-4 cold read): seed_claude_md_stub now runs in BOTH modes —
  # the full-mode quickstart's `git add ... CLAUDE.md` hard-failed on bare repos
  # (exit 128, nothing staged), and the audit skills consume the same three
  # sections in full mode. The stub is section-level append-if-absent, so the
  # §6.1 bootstrap / /intake compose with it (their sections just append later).
  if [[ "$UPDATE_MODE" -eq 0 ]]; then
    seed_claude_md_stub
    [[ "$INSTALL_MODE" == "loop" ]] || seed_friction_log
  fi

  # Update mode: paths that Sysop used to manage but no longer does should
  # be removed from the consumer's working tree so the working set matches the
  # new lock. Skip settings.json (it's merge-preserved, never dropped).
  #
  # Phase 128 (§5 step 6): in migration mode the lock's spelling may be old OR new
  # (cmd_adopt writes current-pipeline locks), so "still managed" is decided by
  # normalizing each old-managed entry to its NEW spelling and testing membership
  # — a MOVED path normalizes into MANAGED_PATHS and is never deleted; only a
  # genuinely upstream-dropped file survives as a deletion. The on-disk spelling
  # is then resolved via the INVERSE map (never the forward one — that would
  # relocate onto a live moved file). The header is gated on a real on-disk hit,
  # not a non-empty candidate list (avoids announcing "obsolete files" when every
  # candidate was already moved/absent).
  if [[ "$UPDATE_MODE" -eq 1 ]]; then
    local omp still np norm ondisk alt d _p _phys _tphys
    local -a to_remove=()
    _tphys="$(cd -P -- "$TARGET" && pwd)"
    for omp in "${old_managed[@]}"; do
      [[ "$omp" == ".claude/settings.json" ]] && continue
      # Defensive (adversarial review): never sweep consumer-owned files even if a
      # corrupted/hand-edited lock lists them — the backlog under tasks/, the
      # friction log, the review tracker, and the CLAUDE.md/.gitignore appends are
      # the consumer's, not Sysop's. Real locks never record these; this is a guard
      # against the blast radius, not a normal path. The five exact paths first are
      # the tasks/ scaffold's managed files (install_tasks_scaffold), which a full
      # install's lock does record; a full→loop downgrade (`Q-671`) removes them.
      # Only then: a loop install never manages them, so a lock listing one there
      # is the corruption this guard exists for. index.yml and task bodies stay.
      case "$omp" in
        tasks/schema.md|tasks/README.md|tasks/open/.gitkeep|tasks/deferred/.gitkeep|tasks/archive/.gitkeep)
          [[ "$DOWNGRADE" -eq 1 ]] || continue ;;
        tasks/*|CLAUDE.md|.gitignore|review_tasks.md|review_tasks_archive.md|SYSOP_ISSUES.md|sysop/SYSOP_ISSUES.md) continue ;;
      esac
      # Same guard, for a path that leaves the target (Phase 383 round): an absolute
      # entry or a `..` segment reached `rm -f` outside the tree, and the empty-parent
      # walk below then climbed from there.
      case "/$omp/" in
        //*|*/../*) continue ;;
      esac
      norm="$omp"
      [[ "$MIGRATION_MODE" -eq 1 ]] && norm="$(_ns_old_to_new "$omp")"
      still=0
      for np in "${MANAGED_PATHS[@]}"; do
        if [[ "$np" == "$norm" ]]; then still=1; break; fi
      done
      (( still == 1 )) && continue
      # Genuinely dropped — resolve the surviving on-disk spelling.
      # Phase 142: `-e` alone is false for a BROKEN symlink, which would strand a
      # managed Codex link whose target went away. `-e || -L` covers both. (The
      # migration-spelling probe below stays `-e`: it resolves an old/new rename,
      # never a link.)
      ondisk=""
      if [[ -e "$TARGET/$omp" || -L "$TARGET/$omp" ]]; then
        ondisk="$omp"
      elif [[ "$MIGRATION_MODE" -eq 1 ]]; then
        alt="$(_ns_new_to_old "$omp")"
        [[ "$alt" != "$omp" && -e "$TARGET/$alt" ]] && ondisk="$alt"
      fi
      if [[ -n "$ondisk" ]]; then
        # Phase 142: a lock-listed Codex link is swept only while it is still
        # OURS (raw target match — a broken link with our target still counts).
        # A consumer who repointed or replaced it owns that entry now: warn and
        # leave it rather than deleting their data on an opt-out or a drop.
        # A path whose directory resolves outside the target (a symlinked skill
        # directory, or a whole `.claude/skills` linked to a shared copy): `git rm`
        # refuses it, and the `rm -f` fallback below would follow the link and
        # delete another tree's file. That tree is not ours to sweep.
        _phys="$(cd -P -- "$(dirname -- "$TARGET/$ondisk")" 2>/dev/null && pwd)" || _phys=""
        if [[ -z "$_phys" || ( "$_phys" != "$_tphys" && "$_phys" != "$_tphys"/* ) ]]; then
          note "⚠ keep: $ondisk (its directory resolves outside the target through a symlink — yours to remove)"
        elif [[ "$ondisk" == "AGENTS.md" ]] && ! _agy_agents_md_is_ours; then
          note "⚠ keep: $ondisk (edited after Sysop wrote it, so it is yours; no longer managed)"
        elif _codex_link_not_ours "$ondisk"; then
          if [[ "$ondisk" == ".agents/skills.json" ]] && [[ -L "$TARGET/$ondisk" || ! -f "$TARGET/$ondisk" ]]; then
            note "⚠ keep: $ondisk (a symlink or not a regular file — Sysop does not remove it)"
          elif [[ "$ondisk" == ".agents/skills.json" && "$AGY_MANIFEST_PRIOR" == "created" ]]; then
            note "⚠ keep: $ondisk (Sysop created it, but it no longer holds only Sysop's entry, so it is yours — kept)"
          elif [[ "$ondisk" == ".agents/skills.json" ]]; then
            note "⚠ keep: $ondisk (not recorded as a file Sysop created — kept)"
          elif [[ "$ondisk" == ".agents/hooks.json" ]] && [[ -L "$TARGET/$ondisk" || ! -f "$TARGET/$ondisk" ]]; then
            note "⚠ keep: $ondisk (a symlink or not a regular file — Sysop does not remove it)"
          elif [[ "$ondisk" == ".agents/hooks.json" && "$AGY_HOOKS_PRIOR" == "created" ]]; then
            note "⚠ keep: $ondisk (Sysop created it, but it no longer holds only Sysop's entry, so it is yours — kept)"
          elif [[ "$ondisk" == ".agents/hooks.json" ]]; then
            note "⚠ keep: $ondisk (not recorded as a file Sysop created — kept)"
          else
            note "⚠ keep: $ondisk (no longer Sysop's link — yours to remove)"
          fi
        elif ! { [[ "$DOWNGRADE" -eq 1 ]] && _loop_excludes "$(basename "$norm")" "$LOOP_EXCLUDE_SCRIPTS"; } \
             && _dropped_copy_is_edited "$ondisk" "$norm"; then
          # An edited copy this update does not install stays as the consumer's, out of
          # the lock. A full → loop downgrade removes a lifecycle script with the rest (its
          # note says an edited one goes too); any other script is kept as on any update.
          KEPT_UNSHIPPED+=("$ondisk")
        else
          to_remove+=("$ondisk")
        fi
      fi
    done
    NS_SWEPT_COUNT=${#to_remove[@]}
    if (( ${#to_remove[@]} + ${#KEPT_UNSHIPPED[@]} > 0 )); then
      hdr "obsolete files"
      for d in ${KEPT_UNSHIPPED[@]+"${KEPT_UNSHIPPED[@]}"}; do
        note "⚠ keep: $d (consumer-modified since ${OLD_COMMIT:0:12}, and this update does not install it, so it is yours and no longer managed; git rm it if you do not want it)"
      done
    fi
    if (( ${#to_remove[@]} > 0 )); then
      if [[ "$DOWNGRADE" -eq 1 ]]; then
        note "full → loop: these are the lifecycle paths. One you edited goes too; the"
        note "  committed copy stays in git history (git show HEAD:./<path>)."
      fi
      for d in "${to_remove[@]}"; do
        note "remove: $d"
        if [[ "$DRY_RUN" -eq 0 ]]; then
          # --literal-pathspecs: a lock path is a file name, never a pattern; a
          # shipped `steps/*.md` would otherwise also remove a consumer's own
          # tracked `steps/a/mine.md` (Phase 383 round).
          if ! git --literal-pathspecs -C "$TARGET" rm -f --quiet -- "$d" 2>/dev/null; then
            rm -f -- "$TARGET/$d"
            # Phase 383: `git rm` prunes the directories it empties and `rm -f`
            # does not, so an untracked path (a gitignored `.claude/skills/`)
            # left an empty `steps/` behind. `rmdir` refuses a non-empty
            # directory, so this removes only what the sweep emptied.
            _p="$(dirname "$TARGET/$d")"
            while [[ "$_p" == "$TARGET"/* ]] && rmdir -- "$_p" 2>/dev/null; do
              _p="$(dirname "$_p")"
            done
          fi
        fi
      done
    fi
  fi

  [[ "$DOWNGRADE" -eq 1 ]] && report_downgrade_leftovers

  # Lock-file write.
  hdr "lock file"
  local now; now="$(iso_now)"
  if [[ "$UPDATE_MODE" -eq 1 ]]; then
    [[ -z "$installed_at" ]] && installed_at="$now"
    write_lock_file "$installed_at" "$now"
  else
    write_lock_file "$now" "$now"
  fi

  # Footer.
  hdr "summary"
  local item
  for item in "${PLAN_SUMMARY[@]}"; do
    note "$item"
  done

  # Update mode (Phase 8 + Phase 24b): per-file delta table after overwrite.
  # Always runs in --update (no preconditions); independent of pre-overwrite
  # detection so the agent still gets a signal when OLD-commit reconstruction
  # wasn't possible. Decision 11: also runs in --dry-run so the plan shows
  # would-be-preserved paths (numstat is empty in dry-run, so the standard
  # delta table self-suppresses; the preserved-paths block does fire).
  if [[ "$UPDATE_MODE" -eq 1 ]]; then
    report_post_overwrite_deltas
    [[ "$MIGRATION_MODE" -eq 1 ]] && _ns_migration_report
  fi

  # Phase 25 (BeanRider ISSUE-0026): post-run stale-substitution report.
  # Fires whenever .claude/substitutions.project.yml exists and any of its
  # keys didn't match any text in the regenerated concat files. Real-run
  # only — apply_substitutions doesn't fire in dry-run, so the tally would
  # be a false-positive "all stale" report (function self-guards on DRY_RUN).
  report_stale_substitutions

  if [[ "$DRY_RUN" -eq 1 ]]; then
    say ""
    _say_dry_run_complete
    return 0
  fi

  # Phase 15 / ISSUE-0007: armed-hook divergence check. Runs in all modes
  # (fresh install too — catches hand-edits of .git/hooks/). In --update mode,
  # arm_git_hooks deliberately skipped, so any consumer-customized sysop/scripts/hooks/
  # body that differs from the upstream-overwritten file will show up here.
  check_armed_hooks_divergence

  say ""
  if [[ "$UPDATE_MODE" -eq 1 ]]; then
    local new_commit; new_commit="$(get_sysop_commit)"
    say "Updated Sysop files in: $TARGET"
    # ISSUE-0047: only reachable under --force now (a no-anchor --update without
    # --force fails closed at lock load); label it instead of printing a blank
    # `was:` that reads as "nothing to report".
    if [[ -z "$old_commit" ]] || [[ "$old_commit" == "unknown" ]]; then
      say "  was:  (unknown — lock had no anchor)"
      say "  now:  ${new_commit:0:12}"
    elif [[ "$old_commit" == "$new_commit" ]]; then
      # `Q-034`: two identical SHAs were the only tell that this update was a
      # no-op, and nothing asks the reader to compare them. The likeliest cause
      # is a re-clone with $SYSOP_SRC still at the old one, so the line names the
      # clone actually read: ${SYSOP_SRC_CLONE:-…}, because under --ref $REPO_ROOT
      # is a temp worktree the EXIT trap deletes. Not "nothing copied": every
      # managed file was still re-copied, and a dirty source still lands (above).
      say "  already at ${new_commit:0:12} — the Sysop source has not moved since the last install/update"
      # The commit has not moved; its working tree may have. Say so here too, or this
      # line contradicts the dirty-source warning above (Phase 370's round, lens 1).
      [[ "$SOURCE_DIRTY" -eq 1 ]] && note "its uncommitted changes WERE copied — see the dirty-source warning above"
      note "source read: ${SYSOP_SRC_CLONE:-$REPO_ROOT}"
      if [[ -n "$REF_OVERRIDE" ]]; then
        note "--ref $REF_OVERRIDE names the commit already installed"
      else
        note "to take newer Sysop, update that clone or point \$SYSOP_SRC at a newer one"
      fi
    else
      say "  was:  ${old_commit:0:12}"
      say "  now:  ${new_commit:0:12}"
      report_update_direction "$old_commit" "$new_commit"
    fi
    if [[ "$MIGRATION_MODE" -eq 1 ]]; then
      say ""
      say "▶ Namespace migration — commit this as ONE change, in this order:"
      note "1. stage everything (both sides of every move + the appends):"
      note "     git -C $TARGET add -A"
      note "2. re-arm hooks BEFORE committing — your old-path armed hook would otherwise"
      note "   fire on the migration commit and run checks over now-moved files:"
      note "     bash $TARGET/sysop/scripts/install_hooks.sh"
      note "3. commit (or bypass the still-stale hook once with --no-verify):"
      note "     git -C $TARGET commit -m 'chore(sysop): migrate to sysop/ vendor namespace'"
      note "Consumer files still naming old scripts/ paths were listed above — fix them by hand."
    fi
    say ""
    # A no-op update leaves the target as it found it (Phase 148), and "uncommitted"
    # then reads as "something happened". Compare against the state captured before
    # the update wrote anything; when either read fails, keep the "uncommitted" line.
    local post_update_state; post_update_state="$(_target_tree_state)"
    if [[ -n "$pre_update_state" ]] && [[ "$post_update_state" == "$pre_update_state" ]]; then
      if [[ -z "$(git -C "$TARGET" status --porcelain 2>/dev/null)" ]]; then
        say "The update changed nothing in $TARGET — there is nothing to commit."
      else
        say "The update changed nothing in $TARGET — its uncommitted changes were there before it ran."
      fi
    else
      say "The update is uncommitted — review and commit intentionally."
    fi
    if (( ${#DIVERGED_PATHS[@]} > 0 )); then
      note "⚠  ${#DIVERGED_PATHS[@]} managed path(s) had committed local edits — see warning block above"
    fi
    if [[ -n "$snapshot_hash" ]]; then
      note "diff vs pre-update snapshot: git -C $TARGET diff ${snapshot_hash:0:12}..HEAD"
    fi
    note "see what changed: git -C $TARGET diff"
    note "self-check:       bash $TARGET/sysop/scripts/self_check.sh"
    note "smoke test:       bash $TARGET/sysop/scripts/run_checks.sh"
    note "re-arm git hooks after reconciling sysop/scripts/hooks/: bash $TARGET/sysop/scripts/install_hooks.sh"
  else
    say "Done. Wrote Sysop into: $TARGET"
    say ""
    say "Next steps:"
    note "cd $TARGET"
    if [[ "$ARM_HOOKS" -eq 0 ]]; then
      note "bash sysop/scripts/install_hooks.sh         # arm git hooks (--no-arm-hooks was set)"
    fi
    note "bash sysop/scripts/self_check.sh            # verify prereqs: bash, PyYAML, hooks (Phase 133)"
    note "bash sysop/scripts/run_checks.sh            # smoke-test the check registry"
    note "git status                            # review what landed"
    say ""
    # Phase 71/73/123: friction is densest at install / first round. Nudge
    # capture now, mode-aware — loop mode ships no WORKFLOW.md and keeps
    # SYSOP_ISSUES.md lazy, so it routes to the audit skills + a create-on-first
    # friction log instead.
    if [[ "$INSTALL_MODE" == "loop" ]]; then
      say "You're in loop mode — the convention loop only. Run a first round:"
      note "fill in the three scope sections seeded in CLAUDE.md (what to review / skip)"
      note "/codebase-review    # scan, promote surviving conventions, bootstrap review_tasks.md"
      note "/security-audit     # same rhythm, or before releases"
      say ""
      say "Hit Sysop friction? Log it in sysop/SYSOP_ISSUES.md (create it under sysop/),"
      note "one '## ISSUE-0001 — <title> (<date>)' heading per entry, with a '**Status:** Open' line;"
      note "/report-issues files the keepers upstream to Sysop"
    else
      say "See sysop/docs/WORKFLOW.md § 8.7 (Port checklist) for the bootstrap walkthrough."
      say ""
      say "Hit Sysop friction (install, permissions, first /intake)? Capture it while it's fresh:"
      note "log it in sysop/SYSOP_ISSUES.md; /report-issues files the keepers upstream to Sysop"
    fi
    say ""
    # Phase 34 / BeanRider ISSUE-0011: print the SYSOP_SRC export line at
    # install time so a fresh agent or contributor doesn't hit the shim's
    # precondition error without knowing where to set the env var.
    say "Future updates (one-line, from the consumer project root):"
    note "bash sysop/scripts/sysop-update.sh      # the recommended update entry point"
    say ""
    say "The shim requires \$SYSOP_SRC to point at this Sysop source clone."
    say "Add this line to your shell rc (~/.zshrc or ~/.bashrc) and re-source it:"
    # Under --ref, $REPO_ROOT is the ephemeral pin worktree (deleted on exit);
    # the consumer must point SYSOP_SRC at the real clone (SYSOP_SRC_CLONE).
    note "export SYSOP_SRC=\"${SYSOP_SRC_CLONE:-$REPO_ROOT}\""
    say ""
    say "Lower-level form (advanced escape hatch):"
    note "bash ${SYSOP_SRC_CLONE:-$REPO_ROOT}/install.sh $TARGET --update    # what the shim wraps"
  fi
  print_model_defaults
}

main "$@"
