#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────
# claim_task.sh — Create an isolated workspace for an agent task.
#
# Usage:
#   bash sysop/scripts/claim_task.sh <TASK_ID> <BRANCH_NAME> [AGENT_NAME]
#   bash sysop/scripts/claim_task.sh --branch <TASK_ID> <BRANCH_NAME> [AGENT_NAME]
#   bash sysop/scripts/claim_task.sh --clone <TASK_ID> <BRANCH_NAME> [AGENT_NAME]
#   bash sysop/scripts/claim_task.sh --lock <TASK_ID> <BRANCH_NAME> [AGENT_NAME]
#   bash sysop/scripts/claim_task.sh --release [--delete-branch] [--force] <TASK_ID>
#   bash sysop/scripts/claim_task.sh --commit-claim <TASK_ID>
#   bash sysop/scripts/claim_task.sh --commit-release <TASK_ID>
#
# Modes:
#   (default)    Create a git worktree at ../<project basename>-<TASK_ID>
#                on the branch. Override the leaf name by exporting
#                WORKTREE_PREFIX (e.g. WORKTREE_PREFIX=foo → ../foo-<TASK_ID>),
#                and the parent directory by exporting WORKTREE_ROOT
#                (e.g. WORKTREE_ROOT=/w → /w/<basename>-<TASK_ID>). Unset,
#                WORKTREE_ROOT keeps the historical `..`. It must name an
#                existing directory outside the repository; both are checked.
#                This is the safe default for parallel sessions.
#   --branch     Create branch in current workspace (no isolation — use only
#                when you are the sole session working in this directory).
#   --clone      Clone the repo to ../<project basename>-<TASK_ID> and
#                checkout the branch.
#   --release    Reverse a claim (un-claim): remove the worktree recorded in
#                the lock, flip the task's `status: in_progress` → `open` in
#                tasks/index.yml (via a PyYAML round-trip — never a hand-edit),
#                and delete the lock. The sanctioned inverse of a claim, so a
#                human who changes their mind has an owner for both halves —
#                the status flip and the lock release. Reads the branch and
#                workspace from the lock, so only <TASK_ID> is required. Runs
#                validate_tasks.py and prints the command that commits it
#                (`--commit-release`); never commits.
#   --commit-claim  Commit the forward claim: ensure <TASK_ID> is in_progress in
#                tasks/index.yml and commit that one path on the default branch,
#                all under the tracker write mutex. This is `/claim-task` Step 4d,
#                and it is the ONE mode here that commits. It re-flips if the
#                status came back `open`, so a rival that clobbered Step 4a's
#                uncommitted edit cannot leave the claim silently un-made
#                (`Q-397`, Phase 261). It exits 0 only when the default branch's
#                ref holds the claim, committed now or already (`Q-404`, Phase
#                400). After the commit it fast-forwards the claim's own worktree
#                to the default branch, so the worktree reads its own task as
#                in_progress (`Q-532`, Phase 392). It commits HEAD's index plus this
#                task's flip, never the disk copy, so another writer's uncommitted
#                edit there stays on disk (`Q-804`).
#   --commit-release  Commit a release: after `--release`, commit HEAD's index with
#                <TASK_ID> set back to open on the default branch, under the tracker
#                write mutex (`/claim-task` Steps 7d and 7f step 4). Refuses while the
#                task's lock exists, and exits 0 only when the default branch no longer reads it in_progress.
#
# Options:
#   --lock           Also create a sysop/runtime/locks/<TASK_ID>.lock file for multi-agent
#                    coordination. Off by default for solo workflows. Refuses a
#                    review batch (BATCH-<N>): batch_work.sh <N> writes that lock.
#   --delete-branch  (--release only) Also delete the feature branch. Off by
#                    default — a claim leaves the branch, so un-claim does too.
#   --force          (--release only) Pass --force to `git worktree remove` so
#                    a worktree with uncommitted changes is discarded. Without
#                    it, a dirty worktree aborts the release untouched.
#
# Environment:
#   SYSOP_PYTHON     The absolute path of the one interpreter this script may run. Unset,
#                    it looks for PyYAML in the checkout's .venv/ and venv/, then in
#                    `python3` on PATH. Set, it runs only that interpreter, isolated
#                    (`-I`), so neither the checkout's venv nor a module lying in the
#                    working directory is executed. Name a real interpreter outside the
#                    checkout, not a version manager's shim, which lets the working
#                    directory choose the version. When the value is empty, not an
#                    absolute path, not an executable file, or cannot import PyYAML
#                    under `-I`, every mode refuses before it writes anything. Two things
#                    it does not cover: `--release` ends by running the checkout's own
#                    validate_tasks.py (with this interpreter), and git runs whatever
#                    hooks and other programs its configuration names.
#
# Lock location (Phase 32, 2026-05-22):
#   Lock files always live under the main repo's sysop/runtime/locks/ — resolved via
#   `git rev-parse --git-common-dir`, so the path is canonical whether the
#   script is invoked from the main checkout or from any worktree. The
#   validator (sysop/scripts/validate_tasks.py) uses the same resolution, so
#   callers from any cwd see the same lock state.
#
# Examples:
#   bash sysop/scripts/claim_task.sh FEAT-STRIPE feat/stripe "Agent-7"
#   bash sysop/scripts/claim_task.sh --lock FEAT-STRIPE feat/stripe "Agent-7"
#   bash sysop/scripts/claim_task.sh --branch FEAT-STRIPE feat/stripe "Agent-7"
# ──────────────────────────────────────────────────────────────
set -euo pipefail

# ── Parse flags ──────────────────────────────────────────────
MODE="worktree"
PUSHED_BRANCH=false
USE_LOCK=false
RELEASE=false
DELETE_BRANCH=false
FORCE=false
ENTRY_STATE=false
COMMIT_CLAIM=false
COMMIT_RELEASE=false
while [[ "${1:-}" == --* ]]; do
  case "$1" in
    --worktree)      MODE="worktree"; shift ;;
    --branch)        MODE="branch"; shift ;;
    --clone)         MODE="clone"; shift ;;
    --lock)          USE_LOCK=true; shift ;;
    --release)       RELEASE=true; shift ;;
    --commit-claim)  COMMIT_CLAIM=true; shift ;;
    --commit-release) COMMIT_RELEASE=true; shift ;;
    --entry-state)   ENTRY_STATE=true; shift ;;
    --delete-branch) DELETE_BRANCH=true; shift ;;
    --force)         FORCE=true; shift ;;
    *) echo "❌ Unknown flag: $1" >&2; exit 1 ;;
  esac
done

# ── The tracker write mutex (Phase 261, `Q-397`) ──────────────
# Sourced for `tracker_lock_acquire`/`tracker_lock_release`, which serialize the
# two paths in this script that read-modify-write `tasks/index.yml` — the claim
# commit (`--commit-claim`) and the un-claim (`--release`). Before Phase 261 this
# script took no tracker mutex at all, and neither did `/claim-task` Steps 4a+4d;
# measured by a maintainer-side concurrency harness that never ships, two concurrent
# claims left one task open at HEAD while its own claim process exited 0 in 6 to 25 of 100
# trials — two claims starting together with nothing between Steps 4a and 4d. With 4b and
# 4c in between the same harness measured 0 of 100, so quote the WINDOW with the rate.
# Post-fix: 0 of 100 in both windows, serial control clean, same harness driving both.
#
# The mutex path is derived from the LOCKS DIR, not from a repo root, and that is
# load-bearing: `_git_lib.sh` § tracker_lock_acquire records that anchoring per
# script would ship two mutexes at two paths under `--separate-git-dir` and inside
# submodules. The `git-common-dir` derivation below is the one this file uses,
# through `resolve_primary_root`, for `sysop/runtime/locks/`, and the same one `batch_work.sh`
# and `close_batch.sh` reach through their own `resolve_main_root`.
_SYSOP_GIT_LIB="$(dirname "${BASH_SOURCE[0]}")/_git_lib.sh"
# `-f`/`-r` before `source` (Phase 368): under `set -e`, bash 3.2 (macOS's
# /bin/bash) exits on a failed `source` of a missing or unreadable file before the
# `||` arm runs, so the remedy below printed only on bash 4+.
{ [[ -f "$_SYSOP_GIT_LIB" && -r "$_SYSOP_GIT_LIB" ]] && source "$_SYSOP_GIT_LIB"; } || {
  echo "❌ _git_lib.sh is missing or unreadable beside claim_task.sh — it ships with every install." >&2
  echo "   Restore the scripts directory: bash sysop/scripts/sysop-update.sh (with --yes in a non-interactive shell)" >&2
  exit 1
}
# A preserved older `_git_lib.sh` (`--update` keeps a consumer-modified one) can lack a
# helper this script calls after it has started writing; refuse before anything is written.
declare -F _tracker_lock_restore_traps >/dev/null || {
  echo "❌ _git_lib.sh beside claim_task.sh is older than claim_task.sh: it has no _tracker_lock_restore_traps." >&2
  echo "   Update the two together: bash sysop/scripts/sysop-update.sh (with --yes in a non-interactive shell)" >&2
  exit 1
}

# Resolve the primary checkout via git-common-dir — NOT `--show-toplevel`, which
# answers which worktree the caller stands in (`Q-234`). Both the mutex and the
# index this script writes are main-side records. Every main-root resolution in
# this script goes through it. An absolute answer is already physical; a
# relative one is resolved with logical `pwd`, which keeps a `.git` that is
# itself a symlink in the checkout (this root also locates `tasks/index.yml`),
# and printed in `--show-toplevel`'s physical spelling when that is the same
# directory.
# batch_work.sh's `resolve_main_root` is the same resolution and carries the
# measurements.
resolve_primary_root() {
  local common_dir root top
  common_dir="$(git rev-parse --git-common-dir 2>/dev/null)" || return 1
  [[ -n "$common_dir" ]] || return 1
  if [[ "$common_dir" = /* ]]; then
    dirname "$common_dir"
    return 0
  fi
  # `CDPATH= cd`, not bare `cd`: git answers with the RELATIVE `.git` from a
  # primary checkout, and `cd .git` consults `CDPATH` because the operand starts
  # with neither `/`, `./` nor `../`. An exported `CDPATH` therefore resolved this
  # to a decoy elsewhere AND made `cd` echo the directory it reached, doubling the
  # value. Found by execution in Phase 264's round, in the guard path that made
  # this helper newly load-bearing.
  root="$(dirname "$(CDPATH= cd "$common_dir" && pwd)")"
  # Plain `pwd`, not `pwd -P`: where `.git` is itself a symlink, `pwd -P` follows
  # it out of the checkout. Then git's spelling of the same directory, when it
  # has one: `-ef`, because with `core.worktree` or `GIT_WORK_TREE` set the work
  # tree is another directory, and the root here stays where it always was.
  if top="$(git rev-parse --show-toplevel 2>/dev/null)" && [[ -n "$top" && "$top" -ef "$root" ]]; then
    printf '%s\n' "$top"
  else
    printf '%s\n' "$root"
  fi
}

# ── The caller's own interpreter: SYSOP_PYTHON ───────────────
# For a caller that runs a trusted copy of this script over a checkout it does not trust:
# the resolver below runs the checkout's `.venv/bin/python3` first, and a program read from
# stdin or `-c` imports from the working directory, so both execute files that a sandboxed
# agent can write. `-I` closes the second; `PYTHONSAFEPATH` would not before Python 3.11.
#
# Checked once here, for every mode, and not in the resolver: `--lock` runs no Python, so a
# bad value would otherwise leave a worktree and a lock behind and be refused only at
# `--commit-claim`. Set-but-empty is set: a wrapper that failed to read its own setting must
# not fall back to the checkout's venv. A relative path or a bare name is refused because
# the working directory, or PATH, would then choose the interpreter.
#
# A function named `python3`, so a call site below that keeps the bare command word, as all
# do, goes through it. A path-qualified call, or `command`/`env python3`, would not.
if [[ -n "${SYSOP_PYTHON+set}" ]]; then
  _sp_why="" _sp_err=""
  case "$SYSOP_PYTHON" in
    "") _sp_why="is set but empty" ;;
    /*)
      if [[ ! -f "$SYSOP_PYTHON" || ! -x "$SYSOP_PYTHON" ]]; then
        _sp_why="is not an executable file"
      else
        # An answer, not only an exit status: `/usr/bin/true` exits 0 here, and so does a wrapper
        # that drops its arguments, which would then run without `-I` (`</dev/null` because
        # that one reads its program from this script's stdin). `-I` is asked about before
        # `yaml` is imported, or the check would itself run a planted `yaml.py`.
        _sp_rc=0
        _sp_err="$("$SYSOP_PYTHON" -I -c \
          'import sys; sys.flags.isolated or sys.exit("-I did not reach it"); import yaml; print("isolated=%d" % sys.flags.isolated)' \
          2>&1 </dev/null)" || _sp_rc=$?
        [[ "$_sp_rc" -eq 0 && "$_sp_err" == *isolated=1* ]] \
          || _sp_why="is not a Python that can import PyYAML when run isolated (-I)"
      fi ;;
    *) _sp_why="is not an absolute path" ;;
  esac
  if [[ -n "$_sp_why" ]]; then
    echo "❌ SYSOP_PYTHON ${_sp_why}: $(printf '%q' "$SYSOP_PYTHON")" >&2
    [[ -z "$_sp_err" ]] || printf '   %s\n' "${_sp_err##*$'\n'}" >&2
    echo "   Nothing was written, and no other interpreter was tried." >&2
    echo "   fix: set it to the absolute path of a Python that passes  -I -c 'import yaml'" >&2
    echo "   (a PyYAML from \`pip install --user\` does not count), or unset it." >&2
    if $ENTRY_STATE; then exit 3; fi
    exit 1
  fi
  python3() { "$SYSOP_PYTHON" -I "$@"; }
fi

# ── PyYAML interpreter resolution (Phase 182) ────────────────
# Four sites below read tasks/index.yml through PyYAML. On a PEP-668 host —
# every modern distro, and Homebrew macOS — `pip install` into the system
# interpreter is an *error*, so PyYAML lives only in the project venv. A bare
# `python3` therefore failed on hosts that are perfectly well provisioned:
# `--entry-state` (Step 2's FIRST command) exited 3 and named no remedy, and
# `--release` exited 1 with a manual recipe. Internal tracker #321.
#
# Three properties are deliberate:
#
#   * It PROBES rather than assuming. A blind `PATH=.venv/bin:$PATH` prepend
#     would shadow a capable system interpreter with an incapable venv one —
#     trading the reported failure for its mirror image. self_check.sh:150-155
#     documents the same hazard, named from the probe side. (Phase 182 wrote
#     this citation against :61-66 and then, in the same commit, hoisted
#     MAIN_ROOT above probe 3 — moving the text it points at. It also said
#     "the other direction", which that phase's own round refuted. Both
#     corrected in Phase 184; the range is pinned by
#     tests/test_intra_repo_citations.py so the next hoist reddens.)
#   * It PREPENDS the winner's bin dir instead of binding a `$PY` variable, so
#     every call site keeps a literal `python3` command word. (Script-internal
#     commands are permission-exempt — the matcher only sees `bash …
#     claim_task.sh` — so this buys consistency with the shipped Phase-126
#     idiom rather than an allow-rule match. Stated plainly because the filing
#     recorded the allow-rule as the binding reason, and here it is not.)
#   * It anchors on the MAIN checkout before the current one. `--entry-state`
#     is routinely run from a worktree and `--release` may be run from any
#     subdirectory, so a CWD-relative probe answers the wrong question — and
#     worktrees do not carry their own .venv.
#
# Returns 0 when some interpreter on the resulting PATH can `import yaml`, 1
# when none can. Callers MUST invoke it in a conditional: fail-closed is still
# the right answer when nothing has PyYAML, and only the venv-only host stops
# being that case.
resolve_yaml_python() {
  local root candidate seen=""
  # Already checked above, and the only interpreter allowed: probe nothing.
  [[ -z "${SYSOP_PYTHON+set}" ]] || return 0
  for root in "${MAIN_REPO_ROOT:-}" "${REPO_ROOT:-}"; do
    [[ -n "$root" ]] || continue
    # Every non-worktree invocation has REPO_ROOT == MAIN_REPO_ROOT, so without
    # this the refusal path launches four interpreters instead of two.
    [[ "$root" == "$seen" ]] && continue
    seen="$root"
    for candidate in "${root}/.venv/bin" "${root}/venv/bin"; do
      [[ -x "${candidate}/python3" ]] || continue
      "${candidate}/python3" -c "import yaml" >/dev/null 2>&1 || continue
      export PATH="${candidate}:${PATH}"
      return 0
    done
  done
  command -v python3 >/dev/null 2>&1 && python3 -c "import yaml" >/dev/null 2>&1
}

# ── Path containment (case-safe) ─────────────────────────────
# True when the current directory IS $1 or sits underneath it.
#
# The obvious form — `[[ "$CWD" == "$DIR" || "$CWD" == "$DIR"/* ]]` — is a
# STRING test, and `pwd -P` resolves symlinks but not case. Two spellings that
# differ only in case reach the same directory on any case-insensitive
# filesystem (every default macOS install: `~/projects/repo` vs the on-disk
# `~/Projects/repo`), so the test says "not inside" while you are standing in
# it. That is the direction that fails open: the caller then removes the
# worktree the operator is currently in.
#
# `-ef` compares device+inode, which is what "the same directory" actually
# means, but it cannot express a prefix — so walk up from the cwd and ask the
# question at each level. Bounded by the walk to `/`, and `dirname` of `/` is
# `/`, so the loop terminates on the root as well.
cwd_is_inside() {
  local target="$1" d prev
  [[ -n "$target" && -d "$target" ]] || return 1
  d="$(pwd -P)"
  while :; do
    [[ "$d" -ef "$target" ]] && return 0
    prev="$d"
    d="$(dirname "$d")"
    [[ "$d" == "$prev" ]] && return 1
  done
}

# ── Entry state (read-only claim triage) ─────────────────────
# Answers ONE question — "what happens if I claim <TASK_ID> right now?" — and
# mutates nothing. It exists so the decision lives in testable, allow-ruled
# code instead of in /claim-task Step 2's prose. Two of the four roadmap-side
# re-entry guards lived in that prose (the metadata heredoc's status check and
# Step 2's lock check); the other two are Step 4a's flip refusal and this
# script's own lock refusal. Only the two STATUS guards blocked re-entry for a
# task with no lock — the two lock guards cannot fire in that state at all.
#
# Prints exactly one token on stdout:
#   claimable      status: open, no lock            → an ordinary fresh claim
#   resumable      status: in_progress, NO lock     → AMBIGUOUS, see below
#   held           status open/in_progress + lock   → something holds it
#   closed:<s>     status: done / deferred / …      → not claimable at all
#   absent         no such id in tasks/index.yml
#
# `resumable` is NOT an identity claim, and it is NOT "safe to resume".
# AGENT_NAME defaults to "anonymous" (see the positional parse below), so the
# lock records no usable owner and nothing here can tell "my abandoned claim"
# from "a colleague's". Worse, the same signature is produced by a task that is
# FINISHED: under `pr` merge policy /review-close Step 4c unlinks the lock on
# the integration branch before the PR merges, while the `done` flip rides that
# PR — so on main the task reads in_progress with no lock for the PR's whole
# life (review-close/SKILL.md § Lock-as-real-time-signal invariant). The caller
# must treat `resumable` as a question, not an answer; /claim-task Step 2 stops
# and asks. Note also that validate_tasks.py Invariant 9 treats this state as a
# blocking error and sitrep_survey.py reports it as index drift.
#
# Exit 0 on every RESOLVED state (read the token). Non-zero only when the
# question could not be answered at all.
if $ENTRY_STATE; then
  TASK_ID="${1:?Usage: claim_task.sh --entry-state <TASK_ID>}"

  # Review batches: refused on purpose, mirroring --release. A batch's claim
  # state is two-part — `review_tasks.md`'s status plus the lock — and that file
  # is not tasks/index.yml, so answering from here would report `absent` for
  # every batch that exists. batch_work.sh owns both halves.
  # Both spellings: the normalised `BATCH-<N>` form AND the bare integer a
  # human types (`/claim-task 116`). Step 1 normalises the latter, but this
  # script is also called directly, and a bare integer is precisely the
  # claim-kind confusion the <CLAIM_ID> vocabulary exists to remove — returning
  # `absent` for it would be the same "reads as not claimed" answer for every
  # batch that Phase 156 fixed elsewhere.
  if [[ "$TASK_ID" =~ ^[Bb][Aa][Tt][Cc][Hh]-([0-9]+)$ ]] || [[ "$TASK_ID" =~ ^([0-9]+)$ ]]; then
    echo "❌ ${TASK_ID} is a review batch; its claim state lives in review_tasks.md, not tasks/index.yml." >&2
    _batch_n="${BASH_REMATCH[1]#"${BASH_REMATCH[1]%%[!0]*}"}"   # the lock name strips leading zeros
    echo "   Read the batch's status there (and sysop/runtime/locks/BATCH-${_batch_n:-0}.lock) instead;" >&2
    echo "   /claim-task Step 2's review-batch branch already does exactly that." >&2
    exit 1
  fi

  REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || {
    echo "❌ Not inside a git repository." >&2
    exit 1
  }
  if ! MAIN_REPO_ROOT="$(resolve_primary_root)"; then
    echo "❌ git rev-parse --git-common-dir failed; cannot resolve canonical sysop/runtime/locks/ location." >&2
    exit 1
  fi

  HAS_LOCK=false
  [[ -f "${MAIN_REPO_ROOT}/sysop/runtime/locks/${TASK_ID}.lock" ]] && HAS_LOCK=true

  # The index is canonical for CLOSED states even when a lock is present: a
  # done/deferred task with a leftover lock is stale-lock cleanup, not a live
  # claim, and reporting `held` there sends the operator to takeover instead.
  # For every other state the lock wins — including a task absent from the
  # index, where a lock is the only evidence there is.
  #
  # Resolved against the MAIN checkout, not $REPO_ROOT: claims are committed on
  # main (Step 4d) and locks resolve via git-common-dir, so a worktree asking
  # "can I claim this?" must get main's answer or two branches' index copies
  # adjudicate one claim.
  INDEX="${MAIN_REPO_ROOT}/tasks/index.yml"
  if [[ ! -f "$INDEX" ]]; then
    echo "❌ ${INDEX} not found — consumer not bootstrapped, or wrong repo." >&2
    exit 2
  fi
  # Resolves the project venv first, so PyYAML need not be installed into a
  # PEP-668 system interpreter. Only a host where NOTHING can import yaml
  # reaches the refusal — and that refusal now names a remedy, which the
  # original did not, leaving the reporter's workaround undiscoverable.
  if ! resolve_yaml_python; then
    echo "❌ python3 + PyYAML is required to read tasks/index.yml." >&2
    echo "   Tried .venv/bin/python3 and venv/bin/python3 under ${MAIN_REPO_ROOT} then ${REPO_ROOT}, then python3 on PATH." >&2
    echo "   fix: python3 -m venv .venv && .venv/bin/pip install pyyaml   (PEP-668-safe)" >&2
    exit 3
  fi

  # stderr goes to its OWN file, never merged into the captured stdout. The
  # contract is "exactly one token on stdout", and a consumer sitecustomize.py,
  # a printing .pth, a conda/mise shim or a future PyYAML DeprecationWarning
  # would otherwise be prepended to the token and break every caller.
  ES_ERR="$(mktemp -t claim_es_err.XXXXXX)" || {
    echo "❌ Could not create a temp file for entry-state diagnostics." >&2
    exit 4
  }
  ES_OUT=$(HAS_LOCK="$HAS_LOCK" TASK_ID="$TASK_ID" INDEX_PATH="$INDEX" python3 - 2>"$ES_ERR" <<'PY'
import os, sys, yaml
try:
    with open(os.environ["INDEX_PATH"], encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    tid = os.environ["TASK_ID"]
    has_lock = os.environ.get("HAS_LOCK") == "true"
    for t in (data.get("tasks") or []):
        if t.get("id") == tid:
            status = str(t.get("status", "")).strip()
            if status in ("open", "in_progress"):
                # A live status plus a lock means something holds it.
                if has_lock:
                    print("held")
                else:
                    print("claimable" if status == "open" else "resumable")
            else:
                # Closed wins over a leftover lock — that is stale-lock
                # cleanup, not a live claim.
                print(f"closed:{status or 'unknown'}")
            break
    else:
        # Not in the index at all. A lock is then the only evidence there is.
        print("held" if has_lock else "absent")
except Exception as exc:  # noqa: BLE001 — any parse failure is unresolvable
    print(f"ERROR: {exc}", file=sys.stderr)
    sys.exit(1)
PY
  ) || {
    echo "❌ Could not read ${INDEX}:" >&2
    cat "$ES_ERR" >&2
    rm -f "$ES_ERR"
    exit 4
  }
  # Succeeded, but do not swallow whatever the interpreter said on the way —
  # a printing sitecustomize.py or a deprecation warning is exactly the kind of
  # thing that should stay visible (Phase 135: a silent abort and a clean run
  # must not look identical). It goes to stderr, so the stdout contract holds.
  [[ -s "$ES_ERR" ]] && cat "$ES_ERR" >&2
  rm -f "$ES_ERR"
  echo "$ES_OUT"
  exit 0
fi

# ── One task's status change, committed from HEAD (`Q-804`) ──
# `--commit-claim` and `--commit-release` commit through this. Each used to commit the disk
# copy of the index (`git add` it, then commit that path), and the disk copy can hold another
# writer's uncommitted edit: a second claim's Step 4a flip, or an entry a close filed with
# `/add-task`. Both then landed under this claim's subject. So this commits HEAD's own index
# with only TASK_ID's status set to $1, built in a temporary git index (as `close_index.py`
# commits a close's flips), and leaves every other difference on disk as it was. When the
# disk copy reads as exactly that, it is committed as written, so with no other writer about
# the commit is byte for byte what the old `git add` made. Two shapes take the disk copy's
# entry instead: an entry HEAD does not hold yet (filed and claimed before any commit) is
# appended as the disk reads it, and an index HEAD does not track at all is committed whole,
# as before. Nothing is staged before the commit, so a failure leaves git's index as it was,
# and a merge, cherry-pick or revert in progress is refused rather than concluded.
#
# $1 = in_progress | open, $2 = the subject. Reads MAIN_REPO_ROOT, CC_INDEX, TASK_ID and
# CC_DEFAULT_BRANCH; the caller holds the tracker mutex and has checked the branch. Sets
# IC_SENTINEL to the program's last line: COMMITTED:<sha>, NOTHING:<why> (HEAD already holds
# it), MOVED:<why> (the checkout or HEAD moved; nothing committed), REFUSED:<why>, or
# OVER:<sha>:<parent>:<head> (the commit landed on <parent>, another writer's commit made after
# this run read <head>, so its tree undoes that commit's changes).
index_status_commit() {
  local ic_out
  set +e
  ic_out=$(WANT="$1" SUBJECT="$2" TASK_ID="$TASK_ID" INDEX_PATH="$CC_INDEX" \
    MAIN_ROOT="$MAIN_REPO_ROOT" BRANCH="$CC_DEFAULT_BRANCH" python3 - <<'PY' 2>&1
import copy, os, subprocess, sys, tempfile
import yaml

root = os.path.realpath(os.environ["MAIN_ROOT"])
os.chdir(root)
task_id, want, subject, branch = (os.environ[k] for k in ("TASK_ID", "WANT", "SUBJECT", "BRANCH"))
rel = os.path.relpath(os.path.realpath(os.environ["INDEX_PATH"]), root)


def git(*a, env=None, inp=None):
    r = subprocess.run(["git", *a], capture_output=True, env=env, input=inp)
    o = r.stdout.decode("utf-8", "replace")
    return r.returncode, o[:-1] if o.endswith("\n") else o


def done(line):
    # On a line of its own: a hook's output on stderr shares this pipe, and one that ends
    # without a newline glued itself to the sentinel, so a landed commit read as no outcome.
    print("\n" + line)
    sys.exit(0)


def mid_operation():
    for ref in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"):
        if git("rev-parse", "-q", "--verify", ref)[0] == 0:
            return ref
    return ""


_op = mid_operation()
if _op:
    done(f"REFUSED:{_op} exists: an operation is in progress in this checkout (in a shared "
         "one, usually another session's close), and a commit now would conclude it. It is not "
         "this run's to finish or abort: wait until its owner concludes it")
rc, head = git("rev-parse", "--verify", "-q", "HEAD^{commit}")
if rc != 0:
    done("REFUSED:HEAD names no commit")
try:
    # `newline=''`: the text as it is on disk, so a CRLF index is committed as written.
    with open(rel, encoding="utf-8", newline="") as fh:
        disk_text = fh.read()
    disk = yaml.safe_load(disk_text)
except Exception as e:
    done(f"REFUSED:{rel} could not be read ({type(e).__name__}: {e})")
if not isinstance(disk, dict) or not isinstance(disk.get("tasks"), list):
    done(f"REFUSED:the working tree's {rel} does not read as a task index")
mine = [t for t in disk["tasks"] if isinstance(t, dict) and t.get("id") == task_id]
if len(mine) != 1:
    done(f"REFUSED:{task_id} is {'not' if not mine else 'more than once'} in the working "
         f"tree's {rel}")
if mine[0].get("status") != want:
    done(f"REFUSED:the working tree's {rel} reads {task_id} as {mine[0].get('status')!r}, "
         f"not {want!r}")
rc, ls = git("ls-tree", head, "--", rel)
if rc != 0:
    done(f"REFUSED:git ls-tree failed on {rel}")
if not ls:
    if want == "open":
        done(f"NOTHING:HEAD does not track {rel}, so it holds no claim to release")
    # The first commit of the index: there is no committed copy to build on.
    mode, text = ("100755" if os.access(rel, os.X_OK) else "100644"), disk_text
else:
    mode = ls.split()[0]
    if mode not in ("100644", "100755"):
        done(f"REFUSED:HEAD's {rel} has mode {mode}, not a regular file")
    # `--filters`: as a checkout writes it, so a clean/smudge filter reads as the disk does.
    r = subprocess.run(["git", "cat-file", "--filters", f"{head}:{rel}"], capture_output=True)
    try:
        hidx = yaml.safe_load(r.stdout.decode("utf-8")) if r.returncode == 0 else None
    except Exception:
        hidx = None
    if not isinstance(hidx, dict) or not isinstance(hidx.get("tasks"), list):
        done(f"REFUSED:HEAD's {rel} does not read as a task index")
    exp = copy.deepcopy(hidx)
    hits = [t for t in exp["tasks"] if isinstance(t, dict) and t.get("id") == task_id]
    if len(hits) > 1:
        done(f"REFUSED:{task_id} is more than once in HEAD's {rel}")
    if hits:
        cur = hits[0].get("status")
        if cur == want:
            done(f"NOTHING:HEAD already reads {task_id} as {want}")
        if cur != {"in_progress": "open", "open": "in_progress"}[want]:
            done(f"REFUSED:HEAD reads {task_id} as {cur!r}, which this commit does not change")
        hits[0]["status"] = want
    elif want == "open":
        done(f"NOTHING:HEAD's {rel} has no entry for {task_id}, so it holds no claim to release")
    else:
        exp["tasks"].append(copy.deepcopy(mine[0]))
    text = disk_text if disk == exp else yaml.safe_dump(
        exp, sort_keys=False, default_flow_style=False, allow_unicode=True, width=120)
# `--path`: the blob as `git add` would store this text, through the same filters.
rc, blob = git("hash-object", "-w", "--path", rel, "--stdin", inp=text.encode("utf-8"))
if rc != 0 or not blob:
    done("REFUSED:git could not store the index blob")
rc, gd = git("rev-parse", "--absolute-git-dir")
fd, tmp = tempfile.mkstemp(dir=gd if rc == 0 else None, prefix="sysop-claim-index.")
os.close(fd)
env = dict(os.environ, GIT_INDEX_FILE=tmp)
try:
    if git("read-tree", head, env=env)[0] != 0 or git(
            "update-index", "--add", "--cacheinfo", f"{mode},{blob},{rel}", env=env)[0] != 0:
        done("REFUSED:git could not build the commit's index")
    # Rule A and an unmoved HEAD again, just before the commit: the tree is HEAD's plus this
    # path, so a commit another writer landed since the read would be reverted by this one.
    # git reads HEAD again inside `git commit`, after this; a commit landing in between becomes
    # the parent, so the parent is checked after the commit too (below).
    where = git("branch", "--show-current")[1]
    if where != branch:
        done(f"MOVED:the primary checkout moved to {where or '<detached HEAD>'!r}")
    if git("rev-parse", "--verify", "-q", "HEAD^{commit}")[1] != head:
        done(f"MOVED:HEAD moved since this run read it at {head[:12]}")
    _op = mid_operation()
    if _op:
        done(f"MOVED:{_op} appeared, so a commit now would conclude that operation")
    # The hooks' output goes to stderr, so the sentinel stays the last line on stdout. They
    # inherit GIT_INDEX_FILE, as under any `git commit -- <path>`: a hook that stages or
    # commits works on this temporary index, so a file it adds is absent from the real one.
    c = subprocess.run(["git", "commit", "-q", "-m", subject], env=env, stdout=sys.stderr)
    if c.returncode != 0:
        done(f"REFUSED:git commit exited {c.returncode} (its hooks' output is above); nothing "
             "was committed")
finally:
    for f in (tmp, tmp + ".lock"):
        if os.path.exists(f):
            os.unlink(f)
# git's own index follows the commit for this path, or `git status` shows the old copy staged
# over it. A staged edit there is replaced; the disk copy keeps every difference.
if git("update-index", "--add", "--cacheinfo", f"{mode},{blob},{rel}")[0] != 0:
    print(f"WARN: the commit landed, but git's index could not be set to it for {rel}; "
          f"`git status` shows it staged until `git reset -q -- {rel}`.", file=sys.stderr)
new = git("rev-parse", "--verify", "-q", "HEAD^{commit}")[1]
# This run's commit on a parent it did not read: another writer's commit landed inside
# `git commit`, and this one's tree undoes it. Any other HEAD (a rewind, a checkout) is the
# caller's branch checks' to name.
if new and new != head and git("log", "-1", "--format=%s", new)[1] == subject:
    parent = git("rev-parse", "--verify", "-q", new + "^")[1]
    if parent and parent != head:
        done(f"OVER:{new}:{parent}:{head}")
done("COMMITTED:" + new)
PY
)
  set -e
  IC_SENTINEL=$(printf '%s\n' "$ic_out" | tail -n 1)
  local ic_chatter
  ic_chatter=$(printf '%s\n' "$ic_out" | sed '$d')
  [[ -n "$ic_chatter" ]] && printf '%s\n' "$ic_chatter" >&2
  return 0
}

# An OVER: sentinel: the commit landed, but on another writer's commit made after this run
# read HEAD, so its tree undoes that commit. Nothing here can undo it safely. $1 = what.
report_over() {
  local rest="${IC_SENTINEL#OVER:}" new parent head
  new="${rest%%:*}"; rest="${rest#*:}"; parent="${rest%%:*}"; head="${rest#*:}"
  echo "❌ The ${1} commit ${new:0:12} landed on ${parent:0:12}, a commit another writer made after" >&2
  echo "   this run read HEAD at ${head:0:12}. Its tree is ${head:0:12}'s with only this change, so it" >&2
  echo "   undoes ${parent:0:12}'s changes. STOP and report it: 'git show ${parent:0:12}' shows what to" >&2
  echo "   re-apply on top of ${new:0:12}." >&2
}

# Does commit $1 read TASK_ID's status as $2 in CC_REL? Checked rather than assumed before
# every success line. `cat-file --filters`, not `show`: `show` prints the stored blob, which a
# clean/smudge filter on the index makes unreadable here, so a committed claim failed this
# check and its re-run looped (Phase 400, round 2, lens C). `python3` is the PyYAML
# interpreter resolve_yaml_python put on PATH before the mutex.
index_status_at() {  # $1=commit $2=status
  git -C "$MAIN_REPO_ROOT" cat-file --filters "$1:$CC_REL" 2>/dev/null | TASK_ID="$TASK_ID" WANT="$2" python3 -c '
import os, sys, yaml
try:
    data = yaml.safe_load(sys.stdin.buffer.read().decode("utf-8")) or {}
except Exception:
    sys.exit(2)
for t in (data.get("tasks") or []) if isinstance(data, dict) else []:
    if isinstance(t, dict) and t.get("id") == os.environ["TASK_ID"]:
        sys.exit(0 if t.get("status") == os.environ["WANT"] else 1)
sys.exit(1)'
}

# ── Commit the claim (`/claim-task` Step 4d) ─────────────────
# Phase 261, `Q-397`. Replaces the bash block Step 4d used to print, which did an
# unlocked `git add` + `git commit` over an index Step 4a had rewritten in place.
#
# TWO properties, and the second is why this is not just "4d with a lock":
#
#  1. SERIALIZED. The whole read-modify-write-commit runs under the tracker write
#     mutex, so two concurrent claims cannot interleave.
#  2. SELF-HEALING, which is what makes the fix work without reordering the steps.
#     Step 4a's flip is uncommitted and lives on disk between 4a and 4d, where a
#     rival's whole-file `safe_dump` can still clobber it — the mutex here cannot
#     retroactively protect a write that already happened outside it. So this mode
#     RE-READS the index and re-flips if this task came back `open`. Whatever
#     happened in the gap, the task is `in_progress` and committed when this
#     returns, or the mode fails loudly. Measured: that is the difference between
#     6-25 of 100 claims exiting 0 with the task still open, and 0 of 100.
#
# The commit holds HEAD's index plus this claim's flip and nothing else
# (`index_status_commit`, above). Step 4d's bare `git commit` swept in whatever else
# happened to be staged in the shared primary checkout, and the pathspec commit that
# replaced it still took every other edit on disk in the index (`Q-804`).
if $COMMIT_CLAIM; then
  TASK_ID="${1:?Usage: claim_task.sh --commit-claim <TASK_ID>}"
  shift || true
  if [[ "${1:-}" == --* ]]; then
    echo "❌ Flags must come before <TASK_ID> (e.g. claim_task.sh --commit-claim ${TASK_ID})." >&2
    echo "   Saw trailing flag: $1" >&2
    exit 1
  fi

  # A review batch's claim is a different record with a different owner, and
  # committing an index.yml flip for it would strand the batch (Phase 156).
  if [[ "$TASK_ID" =~ ^[Bb][Aa][Tt][Cc][Hh]-([0-9]+)$ ]]; then
    echo "❌ ${TASK_ID} is a review batch; its claim lives in review_tasks.md, not tasks/index.yml." >&2
    echo "   Use the script that owns both halves:" >&2
    echo "     bash sysop/scripts/batch_work.sh ${BASH_REMATCH[1]}" >&2
    exit 1
  fi

  if ! MAIN_REPO_ROOT="$(resolve_primary_root)"; then
    echo "❌ git rev-parse --git-common-dir failed; cannot resolve the primary checkout." >&2
    exit 1
  fi
  CC_INDEX="${MAIN_REPO_ROOT}/tasks/index.yml"
  if [[ ! -f "$CC_INDEX" ]]; then
    echo "❌ ${CC_INDEX} not found — there is no task index to commit a claim into." >&2
    exit 1
  fi

  # Fail-closed before taking the mutex: a held lock that then discovers it has no
  # interpreter would refuse every other writer for the duration of a doomed run.
  if ! resolve_yaml_python; then
    echo "❌ python3 + PyYAML is required to flip tasks/index.yml (a hand-edit risks a" >&2
    echo "   lock/status desync). Nothing was written." >&2
    echo "   fix: python3 -m venv .venv && .venv/bin/pip install pyyaml   (PEP-668-safe)" >&2
    exit 1
  fi

  CC_LOCKS_DIR="${MAIN_REPO_ROOT}/sysop/runtime/locks"
  tracker_lock_acquire "$CC_LOCKS_DIR" "the claim commit for ${TASK_ID}" \
    "nothing was written: no status flip, no commit" || exit 1
  # EXIT covers HUP/TERM/INT together; the INT/TERM arm exists only to set 130.
  # `tracker_lock_release` is idempotent, so the EXIT trap is left armed.
  trap 'tracker_lock_release' EXIT
  trap 'tracker_lock_release; exit 130' INT TERM

  # `main-push-guard.md` Rule A, before anything is written. The mutex does not
  # stop a `git checkout`, so HEAD can still move after this check: the commit arm
  # checks again, and both arms then check the default branch's ref (`Q-404`).
  # The branch is resolved, never asserted as the literal `main` (`Q-377`).
  # NO `2>/dev/null`. `resolve_default_branch` refuses with six lines naming the
  # exact `git remote set-head` command that fixes an ambiguous main/master repo,
  # and swallowing them left the operator a dead end — worse here than elsewhere,
  # because this step no longer prints `default_branch.sh` for them to run bare.
  if ! CC_DEFAULT_BRANCH="$(resolve_default_branch "$MAIN_REPO_ROOT")"; then
    echo "❌ Refusing to commit the claim until the default branch is unambiguous." >&2
    echo "   Nothing was written." >&2
    exit 1
  fi
  # `branch --show-current`, not `rev-parse --abbrev-ref HEAD`: that prints
  # `heads/<name>` when a tag shares the name, which refused every claim on a
  # repository holding a tag named like its default branch (`Q-703`). It prints
  # nothing on a detached HEAD, which this compare refuses as before.
  CC_HEAD="$(git -C "$MAIN_REPO_ROOT" branch --show-current 2>/dev/null || echo "")"
  if [[ "$CC_HEAD" != "$CC_DEFAULT_BRANCH" ]]; then
    echo "❌ The primary checkout is on '${CC_HEAD:-<detached HEAD>}', not '${CC_DEFAULT_BRANCH}' — STOP." >&2
    echo "   A concurrent actor moved HEAD. Reconcile via git reflog rather than" >&2
    echo "   committing this claim onto the wrong branch. Nothing was written." >&2
    exit 1
  fi

  set +e
  CC_OUT=$(TASK_ID="$TASK_ID" INDEX_PATH="$CC_INDEX" MAIN_ROOT="$MAIN_REPO_ROOT" python3 - <<'PY' 2>&1
import os, sys, tempfile

try:
    import yaml
except ImportError:
    print("PYYAML_MISSING", file=sys.stderr)
    sys.exit(1)

task_id = os.environ["TASK_ID"]
# realpath BOTH sides. On macOS `/tmp` is a symlink to `/private/tmp`, so
# resolving only the index yields a relpath that escapes the repo and `git add`
# refuses with "is outside repository" — which is how the first cut of this fix
# broke all three index shapes at once, loudly.
main_root = os.path.realpath(os.environ["MAIN_ROOT"])
# Resolve ONCE, here, and hand the answer back to the shell. The writer and the
# committer used to disagree about which file "tasks/index.yml" names: this side
# followed the symlink, while `git diff HEAD -- tasks/index.yml` and
# `git commit -- tasks/index.yml` saw only the tracked path. On a symlinked index
# the two never met, so the mode reported "nothing to commit (resume path)" and
# exited 0 over an uncommitted flip — the exact Q-397 signature it exists to
# prevent, found by Phase 261's own review round.
index_path = os.path.realpath(os.environ["INDEX_PATH"])
rel = os.path.relpath(index_path, main_root)

try:
    with open(index_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
except Exception as e:
    print(f"ERROR: {rel} could not be read ({type(e).__name__}: {e})")
    sys.exit(1)

# `or {}` here reported a mid-truncate read as NOT_FOUND — "TECH-0001 not found in
# tasks/index.yml" for a task plainly present — which is the misdiagnosis this whole
# phase exists to remove, in the code written to remove it. Step 4a refuses the same
# condition in words; so does this. (Phase 261's own review round.)
if data is None:
    print("EMPTY_READ")
    sys.exit(0)

found = changed = False
for t in data.get("tasks", []):
    if t.get("id") == task_id:
        found = True
        cur = t.get("status")
        if cur == "in_progress":
            pass
        elif cur == "open":
            t["status"] = "in_progress"
            changed = True
        else:
            print(f"UNEXPECTED:{cur}")
            sys.exit(0)
        break

if not found:
    print("NOT_FOUND")
    sys.exit(0)

if changed:
    # tempfile + os.replace (Phase 201's shape), NOT a truncate in place. This used
    # to cite `/review-close` Step 7's roster of writers "still truncating"; the roster
    # is in Step 4c, not Step 7, and Phase 263 converted the last of them, so no writer
    # of tasks/index.yml truncates in place any more (`Q-404`; since Phase 461 the
    # Python writers take the mutex too). mkstemp rather than a fixed `<path>.tmp` so the name cannot
    # collide the way `Q-382` describes. Same directory, so the replace is atomic.
    # `realpath` above means a symlinked index is written THROUGH, not replaced,
    # and the mode is carried across.
    mode = os.stat(index_path).st_mode & 0o7777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(index_path),
                               prefix=os.path.basename(index_path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            yaml.safe_dump(data, f, sort_keys=False, default_flow_style=False,
                           allow_unicode=True, width=120)
        os.chmod(tmp, mode)
        os.replace(tmp, index_path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    print("FLIPPED:" + rel)
else:
    print("ALREADY_IN_PROGRESS:" + rel)
PY
)
  CC_RC=$?
  set -e
  # Read the SENTINEL off the last line, not the whole capture. `2>&1` folds any
  # interpreter chatter — a sitecustomize.py print, a DeprecationWarning, a locale
  # warning, a .pth import — into $CC_OUT, and an exact match against the whole
  # thing then reported "Could not update" over a flip that had in fact succeeded.
  # Anything the interpreter said is still surfaced below rather than swallowed
  # (Phase 135: a silent abort and a clean run must not look identical).
  CC_SENTINEL=$(printf '%s\n' "$CC_OUT" | tail -n 1)
  CC_CHATTER=$(printf '%s\n' "$CC_OUT" | sed '$d')
  [[ -n "$CC_CHATTER" ]] && printf '%s\n' "$CC_CHATTER" >&2
  CC_REL="${CC_SENTINEL#*:}"
  case "$CC_SENTINEL" in
    FLIPPED:*)
      # The re-flip arm. Reaching it means Step 4a's flip was lost between 4a and
      # here — say so, because a silent repair looks identical to a clean run.
      echo "✅ ${TASK_ID} → in_progress in ${CC_REL} (re-flipped: the Step 4a edit was not on disk)." ;;
    ALREADY_IN_PROGRESS:*)
      echo "ℹ️  ${TASK_ID} is already in_progress in ${CC_REL}." ;;
    EMPTY_READ)
      echo "❌ tasks/index.yml read as empty — a concurrent writer was mid-write." >&2
      echo "   Nothing was written; re-run this step." >&2; exit 1 ;;
    NOT_FOUND)
      echo "❌ ${TASK_ID} not found in tasks/index.yml. Nothing was written." >&2; exit 1 ;;
    UNEXPECTED:*)
      echo "❌ ${TASK_ID} status is '${CC_SENTINEL#UNEXPECTED:}', not open or in_progress — refusing to claim." >&2
      echo "   Nothing was written." >&2; exit 1 ;;
    *)
      echo "❌ Could not update tasks/index.yml (rc=${CC_RC}): ${CC_OUT}" >&2
      echo "   Nothing was committed." >&2; exit 1 ;;
  esac

  # The commit itself: HEAD's index plus this flip, never the disk copy (`index_status_commit`,
  # above). It re-checks Rule A and an unmoved HEAD just before committing, because the mutex
  # serializes tracker writers, not `git checkout`, so a checkout in between put the commit
  # on that branch under a success line naming the default (Phase 392, round 3, lens D);
  # the ref check after it closes what is left of that gap. Nothing is staged first, so no
  # failure arm leaves this flip staged for another commit to take.
  CC_COMMITTED=false
  CC_PRE=$(git -C "$MAIN_REPO_ROOT" rev-parse --verify --quiet "refs/heads/${CC_DEFAULT_BRANCH}" || true)
  index_status_commit in_progress "claim: mark ${TASK_ID} as in-progress"
  case "$IC_SENTINEL" in
    COMMITTED:*)
      CC_COMMITTED=true ;;
    NOTHING:*)
      echo "ℹ️  ${IC_SENTINEL#NOTHING:} — nothing to commit (resume path)." ;;
    MOVED:*)
      echo "❌ ${IC_SENTINEL#MOVED:} before the claim commit — STOP." >&2
      echo "   Nothing was committed or staged by this run." >&2
      echo "   Return the primary checkout to ${CC_DEFAULT_BRANCH}, then re-run (it re-flips the task if the flip is gone):" >&2
      echo "   bash sysop/scripts/claim_task.sh --commit-claim ${TASK_ID}" >&2
      exit 1 ;;
    REFUSED:*)
      echo "❌ ${IC_SENTINEL#REFUSED:}." >&2
      echo "   Nothing was committed; the flip is on disk in ${CC_REL}. Fix the cause, then re-run:" >&2
      echo "   bash sysop/scripts/claim_task.sh --commit-claim ${TASK_ID}" >&2
      exit 1 ;;
    OVER:*)
      report_over claim
      exit 1 ;;
    *)
      echo "❌ The claim commit for ${TASK_ID} did not report an outcome: ${IC_SENTINEL:-<no output>}." >&2
      echo "   Read git log -1 and git status before re-running --commit-claim ${TASK_ID}." >&2
      exit 1 ;;
  esac
  # Both arms: exit 0 only when the default branch's ref holds the claim. The resume
  # arm compared against HEAD, so a HEAD moved to a branch that already carried a
  # flip read as "nothing to commit" over a default branch reading `open` (round 1).
  CC_POST=$(git -C "$MAIN_REPO_ROOT" rev-parse --verify --quiet "refs/heads/${CC_DEFAULT_BRANCH}" || true)
  CC_MISS=""
  if [[ -z "$CC_POST" ]]; then
    CC_MISS="its ref could not be read"
  elif $CC_COMMITTED && [[ "$CC_POST" == "$CC_PRE" ]]; then
    CC_MISS="it did not move with the claim commit (still ${CC_POST:0:12})"
  elif ! index_status_at "$CC_POST" in_progress; then
    CC_MISS="its tip ${CC_POST:0:12} does not read ${TASK_ID} as in_progress"
  fi
  if [[ -n "$CC_MISS" ]]; then
    CC_NOW="$(git -C "$MAIN_REPO_ROOT" branch --show-current 2>/dev/null || echo "")"
    CC_NOW="${CC_NOW:-<detached HEAD>}"
    echo "❌ ${CC_DEFAULT_BRANCH} does not hold the claim for ${TASK_ID}: ${CC_MISS}." >&2
    echo "   The primary checkout is on '${CC_NOW}'. Either a concurrent checkout or rewind moved it" >&2
    echo "   or the branch (git reflog shows which; a claim commit made here is on the branch HEAD" >&2
    echo "   named at the time, or on none if HEAD was detached), or the commit did not hold the flip: check" >&2
    echo "   that git tracks ${CC_REL} under that exact name ('git ls-files -- ${CC_REL}')." >&2
    echo "   STOP and reconcile; then, on ${CC_DEFAULT_BRANCH}, re-run:" >&2
    echo "   bash sysop/scripts/claim_task.sh --commit-claim ${TASK_ID}" >&2
    exit 1
  fi
  if $CC_COMMITTED; then
    echo "✅ Committed the claim for ${TASK_ID} on ${CC_DEFAULT_BRANCH}."
  fi
  # The fast-forward's target: the default branch's REF, never `HEAD`. Rule A held HEAD
  # on the default branch when it ran, but nothing holds it after: a concurrent
  # `git checkout` in the primary checkout is exactly what Rule A exists to catch, and
  # reading `HEAD` here merged that other branch's unmerged commits into the claim
  # worktree under a success line (round 2, lens C). Read before the release, so in the
  # common case it is the claim commit; the mutex serializes tracker writers only, so a
  # commit another kind of writer lands can still be in it. Every commit on the default
  # branch from here on holds the claim, which is all the fast-forward needs.
  CC_TIP=$(git -C "$MAIN_REPO_ROOT" rev-parse --verify --quiet "refs/heads/${CC_DEFAULT_BRANCH}" || true)
  # Checked here, before every arm below: the check above passed, so a tip that no longer
  # holds the claim means the branch moved since, and the no-lock and skip arms exit 0 over
  # it if the check waits for the fast-forward (Phase 400, round 2, lens D).
  if [[ -z "$CC_TIP" ]] || ! index_status_at "$CC_TIP" in_progress; then
    echo "❌ ${CC_DEFAULT_BRANCH}${CC_TIP:+ at ${CC_TIP:0:12}} no longer reads ${TASK_ID} as in_progress: it held the claim" >&2
    echo "   a moment ago and has moved since (a concurrent rewind?). The claim worktree was left as it is." >&2
    echo "   STOP: reconcile via git reflog, then re-run: bash sysop/scripts/claim_task.sh --commit-claim ${TASK_ID}" >&2
    exit 1
  fi
  tracker_lock_release

  # ── Bring the claim's own worktree up to the claim commit (`Q-532`) ──
  # Both callers run `--lock` BEFORE this mode (`/claim-task` 4b then 4d,
  # `/auto-build` 5.2 then 5.4), and `--lock` branches from the default branch as
  # it stood then, one commit short of the claim. Left there, the worktree's own
  # tasks/index.yml reads `open` for the task it was made for, which is where every
  # planner, reviewer and executor runs: a reviewer read it as "the claim never
  # landed" and filed a false HIGH. Fast-forwarding the fresh branch fixes that.
  # The reporter's fix, flip -> validate -> commit -> `--lock`, was not taken: its own
  # validate step fails, because validate_tasks.py's invariant 9 errors on an
  # in_progress task with no lock, and dropping that step would commit the state the
  # validator rejects. claim-task/REFERENCE.md § *Step 4d — the claim worktree is
  # fast-forwarded to the claim* has the rest.
  # After the mutex: the worktree is this claim's own, and nothing here writes the
  # index. Every skip exits 0, because the claim itself is committed; a skip is
  # stated, never silent, since a silent skip is the state this block exists to end.

  CC_LOCK="${CC_LOCKS_DIR}/${TASK_ID}.lock"
  if [[ ! -f "$CC_LOCK" ]]; then
    echo "ℹ️  No lock for ${TASK_ID}, so no claim worktree to bring up to the claim commit."
    exit 0
  fi
  CC_WS=$(awk '/^workspace:/{sub(/^workspace: */, ""); print; exit}' "$CC_LOCK")
  CC_BR=$(awk '/^branch:/{sub(/^branch: */, ""); print; exit}' "$CC_LOCK")
  CC_MODE=$(awk '/^mode:/{sub(/^mode: */, ""); print; exit}' "$CC_LOCK")
  if [[ "$CC_MODE" != "worktree" ]]; then
    echo "ℹ️  ${TASK_ID} is claimed in mode '${CC_MODE:-<none recorded>}', which this step does not move: that workspace may still read 'open' for ${TASK_ID}, which is the tree from before the claim, not a lost claim."
    exit 0
  fi
  # `--is-ancestor` exits 1 for "no" and 128 when it cannot compare; only 1 means
  # the branch has commits of its own, so the two are kept apart.
  CC_ANC="unknown"
  if [[ -n "$CC_BR" && -n "$CC_TIP" ]]; then
    if git -C "$MAIN_REPO_ROOT" merge-base --is-ancestor "refs/heads/${CC_BR}" "$CC_TIP" 2>/dev/null; then
      CC_ANC="yes"
    elif [[ $? -eq 1 ]]; then
      CC_ANC="no"
    fi
  fi
  CC_WHY=""
  if [[ -z "$CC_WS" || ! -d "$CC_WS" ]]; then
    CC_WHY="its workspace '${CC_WS:-<none recorded>}' does not exist"
  elif [[ -z "$CC_BR" ]]; then
    CC_WHY="the lock records no branch"
  elif [[ "$(git -C "$CC_WS" branch --show-current 2>/dev/null || true)" != "$CC_BR" ]]; then
    CC_WHY="the workspace is not on '${CC_BR}'"
  elif [[ "$(git -C "$CC_WS" rev-parse HEAD 2>/dev/null || true)" == "$CC_TIP" ]]; then
    echo "✅ ${CC_WS} is already at ${CC_DEFAULT_BRANCH} (${CC_TIP:0:12}), which holds the claim."
    exit 0
  elif [[ "$CC_ANC" == "no" ]]; then
    CC_WHY="'${CC_BR}' has commits of its own, so it cannot be fast-forwarded"
  elif [[ "$CC_ANC" != "yes" ]]; then
    CC_WHY="git could not compare '${CC_BR}' with ${CC_TIP:0:12}"
  elif [[ -n "$(git -C "$CC_WS" status --porcelain --untracked-files=no 2>/dev/null || echo dirty)" ]]; then
    CC_WHY="the worktree has uncommitted changes to tracked files"
  # `--no-overwrite-ignore` (verified on git 2.50.1): `git merge` refuses over an untracked
  # file by default but overwrites an IGNORED one without a word, so a gitignored local
  # file at a path the default branch has since started tracking was the only copy, and
  # was lost under a success line (round 1, lens A). Round 1 answered with its own
  # exact-path check, which round 2 showed missing three routes git's own check covers:
  # a file that becomes a directory, a case-folded name on a case-insensitive
  # filesystem, and a symlink that becomes a directory.
  elif ! git -C "$CC_WS" merge --ff-only --no-overwrite-ignore --quiet "$CC_TIP"; then
    CC_WHY="git refused the fast-forward (see git's message on stderr: usually an untracked or ignored file in the worktree that it would overwrite)"
  elif [[ "$(git -C "$CC_WS" rev-parse HEAD 2>/dev/null || true)" != "$CC_TIP" ]]; then
    CC_WHY="the fast-forward did not land on ${CC_TIP:0:12}"
  else
    echo "✅ Fast-forwarded ${CC_WS} to ${CC_DEFAULT_BRANCH} (${CC_TIP:0:12}), which holds the claim: its tasks/index.yml now reads in_progress for ${TASK_ID}."
    exit 0
  fi
  echo "⚠️  ${CC_WS:-the claim worktree} was NOT brought up to the claim: ${CC_WHY}."
  echo "   Its tasks/index.yml may still read 'open' for ${TASK_ID}. That is the tree from"
  echo "   before the claim, not a lost claim: the claim is committed on ${CC_DEFAULT_BRANCH}."
  exit 0
fi

# ── Commit the release (`/claim-task` Steps 7d and 7f step 4) ──
# `Q-804`. `--release` flips the task back to `open` on disk and never commits, and the
# skill used to commit it with `git add tasks/index.yml && git commit`: the whole disk copy,
# with another claim's uncommitted flip or a close's filed entry in it, and anything else
# staged in the primary checkout. This commits HEAD's index with only this task set back to
# `open` (`index_status_commit`), under the tracker mutex and Rule A, and exits 0 only when
# the default branch's ref reads it `open`, committed now or already.
if $COMMIT_RELEASE; then
  TASK_ID="${1:?Usage: claim_task.sh --commit-release <TASK_ID>}"
  shift || true
  if [[ "${1:-}" == --* ]]; then
    echo "❌ Flags must come before <TASK_ID> (e.g. claim_task.sh --commit-release ${TASK_ID})." >&2
    echo "   Saw trailing flag: $1" >&2
    exit 1
  fi
  if [[ "$TASK_ID" =~ ^[Bb][Aa][Tt][Cc][Hh]-([0-9]+)$ ]]; then
    echo "❌ ${TASK_ID} is a review batch; batch_work.sh --release ${BASH_REMATCH[1]} commits its own release." >&2
    exit 1
  fi
  if ! MAIN_REPO_ROOT="$(resolve_primary_root)"; then
    echo "❌ git rev-parse --git-common-dir failed; cannot resolve the primary checkout." >&2
    exit 1
  fi
  CC_INDEX="${MAIN_REPO_ROOT}/tasks/index.yml"
  if [[ ! -f "$CC_INDEX" ]]; then
    echo "❌ ${CC_INDEX} not found — there is no task index to commit a release into." >&2
    exit 1
  fi
  CC_LOCKS_DIR="${MAIN_REPO_ROOT}/sysop/runtime/locks"
  # The release removes the lock after it flips the status, so a lock still here means it
  # has not run, or stopped before the end: committing `open` then would leave a lock on an
  # open task.
  if [[ -e "${CC_LOCKS_DIR}/${TASK_ID}.lock" ]]; then
    echo "❌ ${TASK_ID} still has a lock (${CC_LOCKS_DIR}/${TASK_ID}.lock): the release has not run," >&2
    echo "   or did not finish. Run it first: bash sysop/scripts/claim_task.sh --release ${TASK_ID}" >&2
    echo "   Nothing was committed." >&2
    exit 1
  fi
  if ! resolve_yaml_python; then
    echo "❌ python3 + PyYAML is required to read tasks/index.yml. Nothing was committed." >&2
    echo "   fix: python3 -m venv .venv && .venv/bin/pip install pyyaml   (PEP-668-safe)" >&2
    exit 1
  fi
  CC_REL=$(python3 -c 'import os, sys; print(os.path.relpath(os.path.realpath(sys.argv[1]), os.path.realpath(sys.argv[2])))' "$CC_INDEX" "$MAIN_REPO_ROOT")
  tracker_lock_acquire "$CC_LOCKS_DIR" "the release commit for ${TASK_ID}" \
    "nothing was committed" || exit 1
  trap 'tracker_lock_release' EXIT
  trap 'tracker_lock_release; exit 130' INT TERM
  if ! CC_DEFAULT_BRANCH="$(resolve_default_branch "$MAIN_REPO_ROOT")"; then
    echo "❌ Refusing to commit the release until the default branch is unambiguous." >&2
    echo "   Nothing was committed." >&2
    exit 1
  fi
  CC_HEAD="$(git -C "$MAIN_REPO_ROOT" branch --show-current 2>/dev/null || echo "")"
  if [[ "$CC_HEAD" != "$CC_DEFAULT_BRANCH" ]]; then
    echo "❌ The primary checkout is on '${CC_HEAD:-<detached HEAD>}', not '${CC_DEFAULT_BRANCH}' — STOP." >&2
    echo "   A concurrent actor moved HEAD. Nothing was committed; the release is on disk." >&2
    exit 1
  fi
  CC_PRE=$(git -C "$MAIN_REPO_ROOT" rev-parse --verify --quiet "refs/heads/${CC_DEFAULT_BRANCH}" || true)
  index_status_commit open "chore: release ${TASK_ID}"
  case "$IC_SENTINEL" in
    COMMITTED:*)
      CC_POST=$(git -C "$MAIN_REPO_ROOT" rev-parse --verify --quiet "refs/heads/${CC_DEFAULT_BRANCH}" || true)
      if [[ -z "$CC_POST" || "$CC_POST" == "$CC_PRE" ]] || ! index_status_at "$CC_POST" open; then
        echo "❌ ${CC_DEFAULT_BRANCH} does not read ${TASK_ID} as open after the release commit" >&2
        echo "   (it is at ${CC_POST:-<unreadable>}). STOP: read git log -2 and git reflog, and reconcile." >&2
        exit 1
      fi
      echo "✅ Committed the release of ${TASK_ID} on ${CC_DEFAULT_BRANCH}." ;;
    NOTHING:*)
      # HEAD needs no release; exit 0 only when the default branch does not hold the claim
      # either (a HEAD moved off it reads whatever that branch reads).
      CC_RC=0
      CC_POST=$(git -C "$MAIN_REPO_ROOT" rev-parse --verify --quiet "refs/heads/${CC_DEFAULT_BRANCH}" || true)
      [[ -n "$CC_POST" ]] && { index_status_at "$CC_POST" in_progress || CC_RC=$?; }
      if [[ -z "$CC_POST" || $CC_RC -ne 1 ]]; then
        echo "❌ ${IC_SENTINEL#NOTHING:}, but ${CC_DEFAULT_BRANCH} (${CC_POST:-<unreadable>}) does not read as released:" >&2
        echo "   it still reads ${TASK_ID} as in_progress, or could not be read. STOP: the primary checkout" >&2
        echo "   moved off ${CC_DEFAULT_BRANCH}; return it there, then re-run:" >&2
        echo "   bash sysop/scripts/claim_task.sh --commit-release ${TASK_ID}" >&2
        exit 1
      fi
      echo "ℹ️  ${IC_SENTINEL#NOTHING:} — nothing to commit." ;;
    MOVED:*)
      echo "❌ ${IC_SENTINEL#MOVED:} before the release commit — STOP." >&2
      echo "   Nothing was committed or staged by this run. Return the primary checkout to ${CC_DEFAULT_BRANCH}," >&2
      echo "   then re-run: bash sysop/scripts/claim_task.sh --commit-release ${TASK_ID}" >&2
      exit 1 ;;
    REFUSED:*)
      echo "❌ ${IC_SENTINEL#REFUSED:}." >&2
      echo "   Nothing was committed. Fix the cause, then re-run: bash sysop/scripts/claim_task.sh --commit-release ${TASK_ID}" >&2
      exit 1 ;;
    OVER:*)
      report_over release
      exit 1 ;;
    *)
      echo "❌ The release commit for ${TASK_ID} did not report an outcome: ${IC_SENTINEL:-<no output>}." >&2
      echo "   Read git log -1 and git status before re-running it." >&2
      exit 1 ;;
  esac
  tracker_lock_release
  exit 0
fi

# ── Release (un-claim) ───────────────────────────────────────
# The sanctioned inverse of a claim. Mutations are ordered so any early exit
# leaves a validator-consistent state: pre-flight the index.yml flip (bail
# before touching anything if we can't do it safely) → remove the worktree
# (abort untouched if it's dirty and --force wasn't passed) → flip index.yml →
# remove the lock. A dirty-worktree abort leaves the full claim intact; a
# freak failure after the worktree is gone leaves an orphaned-but-consistent
# claim that re-running --release recovers.
if $RELEASE; then
  TASK_ID="${1:?Usage: claim_task.sh --release [--delete-branch] [--force] <TASK_ID>}"
  shift || true
  # Flags are only consumed *before* the positional, so a trailing flag
  # (e.g. `--release FEAT-X --force`) would silently no-op — reject it loudly
  # rather than abort a dirty-worktree release and tell the user to add the very
  # flag they already passed.
  if [[ "${1:-}" == --* ]]; then
    echo "❌ Flags must come before <TASK_ID> (e.g. claim_task.sh --release --force ${TASK_ID})." >&2
    echo "   Saw trailing flag: $1" >&2
    exit 1
  fi

  # A batch claim has a second half this script does not own. `batch_work.sh`
  # committed `Pending` → `In Progress` in review_tasks.md, and releasing the
  # lock without reverting that would leave the batch reading as claimed with
  # nothing holding it — the half-revert that strands a batch. Refuse and point
  # at the script that owns both halves. (Phase 156.)
  if [[ "$TASK_ID" =~ ^[Bb][Aa][Tt][Cc][Hh]-([0-9]+)$ ]]; then
    echo "❌ ${TASK_ID} is a review batch, and its claim lives in review_tasks.md, not tasks/index.yml." >&2
    echo "   Releasing only the lock here would leave the batch marked 'In Progress' forever." >&2
    echo "   Use the script that owns both halves:" >&2
    echo "     bash sysop/scripts/batch_work.sh --release ${BASH_REMATCH[1]}" >&2
    exit 1
  fi

  REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || {
    echo "❌ Not inside a git repository." >&2
    exit 1
  }

  # Resolve the canonical sysop/runtime/locks/ under the main repo (same as the claim path).
  if ! MAIN_REPO_ROOT="$(resolve_primary_root)"; then
    echo "❌ git rev-parse --git-common-dir failed; cannot resolve canonical sysop/runtime/locks/ location." >&2
    exit 1
  fi
  LOCKS_DIR="${MAIN_REPO_ROOT}/sysop/runtime/locks"
  LOCK_FILE="${LOCKS_DIR}/${TASK_ID}.lock"

  if [[ ! -f "$LOCK_FILE" ]]; then
    echo "❌ Task ${TASK_ID} is not locked — nothing to release." >&2
    echo "   (No lock at ${LOCK_FILE}.)" >&2
    echo "   If tasks/index.yml still shows it in_progress, that's a stale-claim" >&2
    echo "   desync — reconcile it by hand or via /sitrep, not with --release." >&2
    exit 1
  fi

  # Recorded at claim time — so the operator supplies only <TASK_ID>.
  LOCK_BRANCH=$(awk '/^branch:/{sub(/^branch: */, ""); print; exit}' "$LOCK_FILE")
  LOCK_WORKSPACE=$(awk '/^workspace:/{sub(/^workspace: */, ""); print; exit}' "$LOCK_FILE")
  # `mode:` has been written by every claim since it existed and read back by
  # NOTHING until Phase 220. That was harmless while `--clone` could not
  # complete a claim (it aborted before the lock block), so no clone lock
  # existed to release. Phase 220 fixed the claim, which made the release
  # reachable — and `git worktree remove` fatals on a clone, so `--release`
  # owned neither half of the reversal for exactly the mode this phase enabled.
  # Found by the round, which is the "run the consumers, not just the change"
  # rule doing its job one step downstream.
  LOCK_MODE=$(awk '/^mode:/{sub(/^mode: */, ""); print; exit}' "$LOCK_FILE")

  echo "🔓 Releasing ${TASK_ID}"
  echo "   branch:    ${LOCK_BRANCH:-<none recorded>}"
  echo "   workspace: ${LOCK_WORKSPACE:-<none recorded>}"
  echo ""

  INDEX="${MAIN_REPO_ROOT}/tasks/index.yml"

  # Pre-flight the status flip. If there's an index.yml to update but we can't
  # do a safe PyYAML round-trip here, mutate NOTHING — removing the lock while
  # leaving index.yml in_progress would create exactly the desync the validator
  # flags. Hand off the whole reversal to the operator's venv python.
  if [[ -f "$INDEX" ]]; then
    # Same resolution as --entry-state: prefer the project venv (anchored on
    # the MAIN checkout, since --release may be run from any subdirectory),
    # fall back to PATH, and only refuse when nothing can import yaml.
    if ! resolve_yaml_python; then
      echo "❌ tasks/index.yml exists but python3 + PyYAML isn't available here, so I" >&2
      echo "   can't safely flip its status (a hand-edit risks a lock/status desync)." >&2
      echo "   Tried .venv/bin/python3 and venv/bin/python3 under ${MAIN_REPO_ROOT} then ${REPO_ROOT}, then python3 on PATH." >&2
      echo "   fix: python3 -m venv .venv && .venv/bin/pip install pyyaml   (PEP-668-safe)" >&2
      echo "   Or run the manual reversal with an interpreter that has PyYAML:" >&2
      if [[ "$LOCK_MODE" == "clone" ]]; then
        # `git worktree remove` fatals on a clone, so printing it here would
        # hand the operator a command that cannot work — the same defect the
        # release path itself carried until this phase's round.
        echo "     rm -rf ${LOCK_WORKSPACE:-<clone dir>}   # a full clone, not a linked worktree" >&2
      else
        echo "     git worktree remove ${LOCK_WORKSPACE:-<worktree>}   # add --force to discard uncommitted work" >&2
      fi
      echo "     rm ${LOCK_FILE}" >&2
      echo "     # then flip ${TASK_ID}'s status: in_progress → open in tasks/index.yml" >&2
      # Bare python3, NOT .venv/bin/python3: validate_tasks.py self-resolves venv
      # PyYAML itself (Phase 182), so this line works once the fix above lands a
      # venv — under any layout — whereas a .venv/bin/python3 command word is
      # `command not found` on the venv/, poetry and conda consumers, and this
      # branch is reached only where no interpreter on the host has PyYAML yet.
      echo "     python3 sysop/scripts/validate_tasks.py   # after the fix above" >&2
      exit 1
    fi
    # A PyYAML that imports is not an index that reads. A byte that is not UTF-8,
    # a permission error or a YAML error would otherwise surface at the flip below,
    # after the worktree is already gone (`Q-612`), so read the index here, while
    # a refusal still writes nothing.
    if ! INDEX_PROBE=$(INDEX_PATH="$INDEX" python3 - 2>&1 <<'PY'
import os, sys, yaml
try:
    with open(os.environ["INDEX_PATH"], encoding="utf-8") as fh:
        yaml.safe_load(fh)
except Exception as e:  # not only YAMLError: `2026-09-31` raises ValueError (Q-621)
    print(f"{type(e).__name__}: {e}")
    sys.exit(1)
PY
    ); then
      echo "❌ tasks/index.yml could not be read, so its status cannot be flipped:" >&2
      printf '   %s\n' "$INDEX_PROBE" >&2
      echo "   Nothing was released — the claim is intact. Repair the file, then re-run --release." >&2
      exit 1
    fi
  fi

  # ── Take the tracker write mutex before the first mutation (Phase 261) ──
  # Everything above this line is a refusal that writes nothing, so the mutex is
  # taken as late as possible and never held across a doomed run. Everything below
  # it mutates: the worktree, then `tasks/index.yml`, then the lock. `--release`
  # read-modify-writes the same index the claim path does, so without this it
  # raced a concurrent claim exactly as two claims raced each other (`Q-397`).
  # The EXIT trap covers every `exit 1` in the mutation region below.
  tracker_lock_acquire "$LOCKS_DIR" "the release of ${TASK_ID}" \
    "nothing was released — the claim is intact" || exit 1
  trap 'tracker_lock_release' EXIT
  trap 'tracker_lock_release; exit 130' INT TERM

  # ── Remove the worktree (never the main worktree) ──
  if [[ "$LOCK_MODE" == "clone" ]]; then
    # A clone is not a linked worktree: `git worktree remove` fatals on it
    # ("is not a working tree"), with or without --force, and the claim is
    # then left un-released with its lock intact — the state Phase 91 built
    # --release to prevent. Release the lock and hand the directory back to
    # the operator rather than deleting a full checkout that may hold work
    # this script never saw.
    if [[ -n "$LOCK_WORKSPACE" && -d "$LOCK_WORKSPACE" ]]; then
      echo "ℹ️  Clone workspace ${LOCK_WORKSPACE} is a full clone, not a linked worktree."
      echo "   The lock and the task status are being released; the directory is left in"
      echo "   place because it can hold commits this repository has never seen."
      echo "   Delete it yourself when you are sure: rm -rf ${LOCK_WORKSPACE}"
    else
      echo "ℹ️  No clone directory recorded, or already gone."
    fi
  elif [[ -n "$LOCK_WORKSPACE" && -d "$LOCK_WORKSPACE" ]]; then
    WS_REAL="$(cd "$LOCK_WORKSPACE" && pwd -P 2>/dev/null || echo "$LOCK_WORKSPACE")"
    MAIN_REAL="$(cd "$MAIN_REPO_ROOT" && pwd -P 2>/dev/null || echo "$MAIN_REPO_ROOT")"
    # `-ef` and `cwd_is_inside`, not string compares. `pwd -P` resolves symlinks
    # but NOT case, and these three paths reach the shell from three different
    # places — the lock file, `git rev-parse`, and the user's own `cd` — so on a
    # case-insensitive filesystem two of them can name the same directory and
    # compare unequal. Both guards below fail OPEN in that state: the first
    # stops protecting the main worktree, and the second stops noticing that you
    # are standing in the directory about to be removed.
    if [[ "$WS_REAL" -ef "$MAIN_REAL" ]]; then
      echo "⚠️  Recorded workspace is the main worktree — refusing to remove it."
    elif cwd_is_inside "$WS_REAL"; then
      echo "❌ You're inside the worktree being released (${WS_REAL})." >&2
      echo "   cd to the main checkout (${MAIN_REAL}) and re-run." >&2
      exit 1
    elif $FORCE; then
      if git worktree remove --force "$WS_REAL"; then
        echo "✅ Removed worktree ${WS_REAL} (--force)."
      else
        echo "⚠️  Could not remove worktree ${WS_REAL} even with --force (see git message above)." >&2
        echo "    Nothing was released — the claim is intact." >&2
        exit 1
      fi
    elif git worktree remove "$WS_REAL"; then
      echo "✅ Removed worktree ${WS_REAL}."
    else
      echo "⚠️  Could not remove worktree ${WS_REAL} (uncommitted changes? see git message above)." >&2
      echo "    Re-run with --force to discard, or commit/stash the work first." >&2
      echo "    Nothing was released — the claim is intact." >&2
      exit 1
    fi
  else
    echo "ℹ️  No linked worktree to remove (branch/lock-only claim, or already gone)."
  fi

  # ── Flip index.yml status in_progress → open (PyYAML round-trip, mirrors
  #    /claim-task Step 4a in reverse) ──
  if [[ -f "$INDEX" ]]; then
    # A single-quoted heredoc inside $() can't carry a trailing `|| …` on the
    # opener line, so fence set -e instead: python exits 0 on every handled
    # outcome (sentinel on stdout), and only a genuine crash exits non-zero —
    # its traceback lands in FLIP_OUT and falls through to the `*)` guard.
    set +e
    FLIP_OUT=$(TASK_ID="$TASK_ID" INDEX_PATH="$INDEX" python3 - <<'PY' 2>&1
import os, sys, tempfile, yaml

task_id = os.environ["TASK_ID"]
index_path = os.environ["INDEX_PATH"]

try:
    with open(index_path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
except Exception as e:
    print(f"ERROR: tasks/index.yml could not be read ({type(e).__name__}: {e})")
    sys.exit(1)

found = False
for t in data.get("tasks", []):
    if t.get("id") == task_id:
        found = True
        cur = t.get("status")
        if cur == "open":
            print("ALREADY_OPEN"); sys.exit(0)
        if cur != "in_progress":
            print(f"UNEXPECTED:{cur}"); sys.exit(0)
        t["status"] = "open"
        break

if not found:
    print("NOT_FOUND"); sys.exit(0)

# tempfile + os.replace, NOT a truncate in place — the same conversion Phase 261
# made to Step 4a and `--commit-claim`, for the same reason: a truncate makes every
# concurrent READER see a zero-length file. `mkstemp` rather than a fixed
# `<path>.tmp` so two writers cannot collide on the temp name (`Q-382`'s class).
# `realpath` so a symlinked index is written THROUGH, and the mode is carried over.
_real = os.path.realpath(index_path)
_mode = os.stat(_real).st_mode & 0o7777
_fd, _tmp = tempfile.mkstemp(dir=os.path.dirname(_real),
                             prefix=os.path.basename(_real) + ".", suffix=".tmp")
try:
    with os.fdopen(_fd, "w", encoding="utf-8") as f:
        yaml.safe_dump(
            data, f,
            sort_keys=False, default_flow_style=False, allow_unicode=True, width=120,
        )
    os.chmod(_tmp, _mode)
    os.replace(_tmp, _real)
except BaseException:
    if os.path.exists(_tmp):
        os.unlink(_tmp)
    raise
print("FLIPPED")
PY
)
    set -e
    case "$FLIP_OUT" in
      FLIPPED)      echo "✅ Flipped ${TASK_ID} → open in tasks/index.yml." ;;
      ALREADY_OPEN) echo "ℹ️  ${TASK_ID} was already open in tasks/index.yml." ;;
      NOT_FOUND)    echo "⚠️  ${TASK_ID} not found in tasks/index.yml (releasing the lock anyway)." ;;
      UNEXPECTED:*) echo "⚠️  ${TASK_ID} status is '${FLIP_OUT#UNEXPECTED:}', not in_progress — not flipping (releasing the lock anyway)." ;;
      *)
        echo "❌ Could not update tasks/index.yml (${FLIP_OUT})." >&2
        echo "   The worktree is gone but the lock is kept so state stays consistent." >&2
        echo "   Flip ${TASK_ID}'s status by hand, then re-run --release to clear the lock." >&2
        exit 1
        ;;
    esac
  fi

  # ── Remove the lock ──
  rm -f "$LOCK_FILE"
  echo "✅ Removed lock ${LOCK_FILE}."

  # ── Optionally delete the branch ──
  if $DELETE_BRANCH && [[ -n "$LOCK_BRANCH" ]]; then
    CUR_BRANCH="$(git branch --show-current 2>/dev/null || echo "")"
    if [[ "$LOCK_BRANCH" == "$CUR_BRANCH" ]]; then
      echo "⚠️  ${LOCK_BRANCH} is the current branch — not deleting it. Check out another branch first, then: git branch -D ${LOCK_BRANCH}"
    elif git show-ref --verify --quiet "refs/heads/${LOCK_BRANCH}"; then
      git branch -D "$LOCK_BRANCH"
      echo "✅ Deleted branch ${LOCK_BRANCH}."
    else
      echo "ℹ️  Branch ${LOCK_BRANCH} already gone."
    fi
  fi

  # ── Validate + commit hint (never commit) ──
  echo ""
  if [[ -f "${MAIN_REPO_ROOT}/sysop/scripts/validate_tasks.py" && -f "$INDEX" ]]; then
    if (cd "$MAIN_REPO_ROOT" && python3 sysop/scripts/validate_tasks.py); then
      echo "✅ Queue validates."
    else
      echo "⚠️  validate_tasks.py reported issues (see above) — resolve before committing."
    fi
  fi

  echo ""
  echo "📝 Next step — commit the release (--release never commits for you):"
  echo "   cd ${MAIN_REPO_ROOT}"
  echo "   bash sysop/scripts/claim_task.sh --commit-release ${TASK_ID}"
  # Explicit release on the success path; the EXIT trap stays armed and is a
  # no-op once this has run (`tracker_lock_release` is idempotent).
  tracker_lock_release
  exit 0
fi

TASK_ID="${1:?Usage: claim_task.sh [--branch|--clone|--lock] <TASK_ID> <BRANCH_NAME> [AGENT_NAME]}"
BRANCH_NAME="${2:?Usage: claim_task.sh [--branch|--clone|--lock] <TASK_ID> <BRANCH_NAME> [AGENT_NAME]}"
AGENT_NAME="${3:-anonymous}"
# The name is written into the lock as `agent: <name>`, so a consumer can tell its
# own claims from a human's (`/auto-build --agent`, Phase 361; `sitrep_survey.py
# --json` carries it as `tasks[].agent`). A newline would add fields to the lock,
# `: ` or `#` would change the key's value for a YAML reader, and a space can be
# trimmed by one reader and kept by another. One token, refused before any write.
# A YAML reader still retypes some legal tokens (`null`, `No`, `007`); the shipped
# readers line-read the field once the lock parses, and a consumer should
# compare `tasks[].agent`.
_AGENT_NAME_RE='^[A-Za-z0-9][A-Za-z0-9._@+-]{0,63}$'
if [[ ! "$AGENT_NAME" =~ $_AGENT_NAME_RE ]]; then
  echo "❌ AGENT_NAME must be one token of letters, digits and . _ @ + - (at most 64, starting with a letter or digit); got: $(printf '%q' "$AGENT_NAME")" >&2
  exit 1
fi

# A review batch is claimed by `batch_work.sh`, which writes `BATCH-<N>.lock`
# itself and flips the batch in review_tasks.md. A lock written here carries no
# such flip, and `--release` refuses batches, so this script would create a
# claim it will not reverse (`Q-120`(b)). Refused before any write, in both
# spellings `--entry-state` refuses.
if $USE_LOCK && { [[ "$TASK_ID" =~ ^[Bb][Aa][Tt][Cc][Hh]-([0-9]+)$ ]] || [[ "$TASK_ID" =~ ^([0-9]+)$ ]]; }; then
  echo "❌ ${TASK_ID} is a review batch; claim it with the script that owns its lock and its status:" >&2
  _batch_n="${BASH_REMATCH[1]#"${BASH_REMATCH[1]%%[!0]*}"}"   # no $((10#…)): a long number wraps
  echo "     bash sysop/scripts/batch_work.sh ${_batch_n:-0}" >&2
  echo "   Nothing was written." >&2
  exit 1
fi

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "❌ Not inside a git repository." >&2
  exit 1
}

TASK_LOWER=$(echo "$TASK_ID" | tr '[:upper:]' '[:lower:]')
# Where the workspace goes. `WORKTREE_ROOT` (Phase 262) names the PARENT
# DIRECTORY; `WORKTREE_PREFIX` names the leaf. Unset, the root is the repo's own
# parent, which is the behaviour every prior release had, byte for byte.
#
# The reason it exists is a sandboxed harness: Codex is given a writable-path
# allow-list, and the default construction forces that list to include the repo's
# whole parent directory — every sibling checkout with it. `WORKTREE_ROOT` lets a
# consumer declare one directory instead.
#
# Downstream readers need no change and get none, but the reason splits in two
# and only one half is unconditional. VERIFIED by execution, both halves:
#
#   * git itself. `cleanup_worktrees.sh` and `/sitrep` arm (i) call
#     `git worktree list --porcelain`, which reports the absolute path of every
#     linked worktree wherever it sits. Location-agnostic ALWAYS.
#   * the lock's `workspace:`. `/sitrep` arm (ii), `scope_overlap.py` and
#     `--release` here read it, and it records the absolute path this variable
#     produced. But the lock is written ONLY under `--lock` (see the write below),
#     so this half is location-agnostic only when a lock exists. That is not a
#     regression `WORKTREE_ROOT` introduces: without `--lock` there is no lock for
#     those three to read today either, whatever the path.
#
# THREE sites RECONSTRUCT `../<prefix>-<task>` as a fallback, all of them for a
# lock with a blank or damaged `workspace:`: `sitrep_survey.py`'s arm (iii), and
# /review-close's Step 3b arm (iii) and Step 3c pre-gate globs. (An earlier
# version of this comment said "one site" and the phase's own record said "two" —
# the count was asserted, not grepped.) All three already cannot see
# `WORKTREE_PREFIX`, and `WORKTREE_ROOT` joins that same stated limit for the
# same reason: neither is recorded as such, so with the `workspace:` gone there
# is nothing to reconstruct the override from.
WORKTREE_PARENT="${WORKTREE_ROOT:-${REPO_ROOT}/..}"
# Scoped to the modes that BUILD a workspace. `--branch` never reads WORKTREE_DIR,
# and `--entry-state` / `--release` / `--commit-claim` / `--commit-release` exit before this point, so
# validating the variable for them would refuse work it does not govern — the
# variable is meant to live in a sandbox's persistent environment, where a stale
# value would then block a mode that never touches it.
#
# The four guards (newline / exists / writable / not inside a working tree) moved
# to `worktree_root_parent` in `_git_lib.sh` at Phase 264, so `batch_work.sh`
# could honour the same variable (`Q-407`) without re-deriving them. Three of the
# four were defects found by EXECUTION in Phase 262's round, not by design, which
# is why the instruction on `Q-407` was to reuse rather than re-derive.
#
# `resolve_primary_root`, not `$REPO_ROOT`: the containment arm has to compare
# against the PRIMARY checkout, because `--show-toplevel` answers "which worktree
# am I standing in" and claiming from a worktree is a prescribed invocation.
if [[ -n "${WORKTREE_ROOT:-}" && ( "$MODE" = "worktree" || "$MODE" = "clone" ) ]]; then
  _primary_root="$(resolve_primary_root)" || _primary_root="$REPO_ROOT"
  WORKTREE_PARENT="$(worktree_root_parent "$_primary_root")" || exit 1
fi
WORKTREE_DIR="${WORKTREE_PARENT}/${WORKTREE_PREFIX:-$(basename "$REPO_ROOT")}-${TASK_LOWER}"

# ── Lock: guard against already-locked task ──────────────────
# Locks live under the main repo's sysop/runtime/locks/, resolved via git-common-dir so
# the canonical location is the same whether this script runs from the main
# checkout or from a worktree. The validator uses the same resolution.
if $USE_LOCK; then
  if ! MAIN_REPO_ROOT="$(resolve_primary_root)"; then
    echo "❌ git rev-parse --git-common-dir failed; cannot resolve canonical sysop/runtime/locks/ location." >&2
    exit 1
  fi
  LOCKS_DIR="${MAIN_REPO_ROOT}/sysop/runtime/locks"
  LOCK_FILE="${LOCKS_DIR}/${TASK_ID}.lock"

  if [[ -f "$LOCK_FILE" ]]; then
    echo "❌ Task ${TASK_ID} is already locked:"
    cat "$LOCK_FILE"
    exit 1
  fi

  # Show any existing locks (NUL-delimited; safe for paths with spaces).
  if [[ -d "$LOCKS_DIR" ]]; then
    HAS_LOCKS=false
    while IFS= read -r -d '' f; do
      if ! $HAS_LOCKS; then
        echo "ℹ️  Currently active locks:"
        HAS_LOCKS=true
      fi
      # Anchor on the first `status:` line and emit only the value token
      # so a malformed lock (e.g. `# status: ...` comment, or a later line
      # like `notes: status: foo`) doesn't bleed into the displayed status.
      # `awk` with `exit` after the first match avoids the `grep | sed`
      # pipefail trap (pipefail + empty grep match = command failure under
      # `set -euo pipefail`).
      LOCK_STATUS=$(awk '/^status:/{sub(/^status: */, ""); print; exit}' "$f")
      LOCK_STATUS="${LOCK_STATUS:-unknown}"
      LOCK_BRANCH=$(awk '/^branch:/{sub(/^branch: */, ""); print; exit}' "$f")
      echo "   • $(basename "$f" .lock) [${LOCK_STATUS}] — ${LOCK_BRANCH}"
      while IFS= read -r line; do
        echo "     ${line}"
      done < <(grep '^  - ' "$f" 2>/dev/null || true)
    done < <(find "$LOCKS_DIR" -name "*.lock" -not -name '.gitkeep' -print0 2>/dev/null)
    if $HAS_LOCKS; then echo ""; fi
  fi
fi

# ── Worktree identity preflight (`Q-405`) ────────────────────
#
# Runs HERE — after the lock refusal, before the branch is created — so an
# invocation that is going to be refused leaves NOTHING behind. The first cut of
# this fix put the check in the mode block below, where the branch already
# exists: the refusal then stranded an orphan local ref every time. `--clone`
# states the same principle for its own refusals ("an invocation that is going to
# be refused does not first publish a branch"); this one applies it to the local
# ref as well.
#
# After the lock block, not before it: when a task is BOTH already locked and
# pointed at a foreign directory, "already locked" is the more actionable
# message, and it is the one that was reachable first before this existed.
# `-e || -L`, not `-d`: `-e` FOLLOWS the link, so a DANGLING symlink at this path
# is invisible to it — and a regular file is not a directory either. Both slipped
# past the first cut of this preflight and reached `git worktree add`, which
# lstats, refuses with a bare `fatal: ... already exists` at rc=128, and leaves the
# branch this block exists to protect. `batch_work.sh`'s own preflight had already
# learned this ("`-L` is what sees the link itself"); the asymmetry was the defect,
# found by execution in this phase's round rather than by reading the neighbour.
if [[ "$MODE" == "worktree" ]] \
   && { [[ -e "$WORKTREE_DIR" ]] || [[ -L "$WORKTREE_DIR" ]]; } \
   && ! path_is_worktree_of "$WORKTREE_DIR" "$REPO_ROOT"; then
  echo "❌ '${WORKTREE_DIR}' already exists and is not a worktree of this repository." >&2
  echo "   Adopting it would record another checkout's tree as this claim's" >&2
  echo "   workspace, and this repository cannot release what it never created:" >&2
  echo "   'git worktree remove' answers 'is not a working tree' even with --force," >&2
  echo "   so the lock and the in_progress status would strand permanently." >&2
  echo "   Remove that directory, or set WORKTREE_ROOT / WORKTREE_PREFIX to a path" >&2
  echo "   this checkout does not share with another one, then re-run." >&2
  echo "   Nothing was created." >&2
  exit 1
fi

# ── The workspace must not BE the primary checkout (round, § High) ──
#
# `path_is_worktree_of` answers *is this a working tree of this repository*, and
# the PRIMARY checkout is one — its whole job is repository identity, and the
# primary passes that test by construction. Before this phase that only produced
# a wrong record: the claim adopted the primary at exit 0 and wrote a lock naming
# it. The branch correction below turned the same input into a MUTATION — it
# checked the operator's own main checkout out onto the claim branch and reported
# success, and nothing puts it back.
#
# Reachable without a symlink and without privileges: `WORKTREE_PREFIX=proj` in a
# checkout named `proj-t-0001` computes this path onto itself. Reproduced both
# ways in the round.
#
# `-ef`, and against `resolve_primary_root` rather than `$REPO_ROOT`, for the two
# reasons this file already gives elsewhere: `--show-toplevel` answers *which
# worktree am I standing in* and claiming FROM a worktree is a prescribed
# invocation, and a case-divergent or symlinked spelling must not make an
# identity test MISS. `--release` has treated this exact state as one that must
# be checked since Phase 91 ("Recorded workspace is the main worktree — refusing
# to remove it"); the check belongs here too, where it can still refuse for free.
#
# Refuse rather than skip the correction: skipping would restore the wrong-lock
# behaviour this phase exists to remove, and there is no legitimate invocation
# that lands here — `git worktree add` refuses to build a worktree over the
# primary checkout anyway.
if [[ "$MODE" == "worktree" || "$MODE" == "clone" ]] && [[ -d "$WORKTREE_DIR" ]]; then
  _primary_for_ws="$(resolve_primary_root)" || _primary_for_ws="$REPO_ROOT"
  if [[ "$WORKTREE_DIR" -ef "$_primary_for_ws" ]]; then
    echo "❌ '${WORKTREE_DIR}' resolves to this repository's PRIMARY checkout." >&2
    echo "   Adopting it would record your main checkout as this claim's" >&2
    echo "   workspace — and this claim would then check it out onto" >&2
    echo "   '${BRANCH_NAME}', which nothing puts back. /review-close Step 3b" >&2
    echo "   would also collect from it." >&2
    echo "   Set WORKTREE_ROOT or WORKTREE_PREFIX to a path that is not this" >&2
    echo "   checkout, then re-run." >&2
    echo "   Nothing was created." >&2
    exit 1
  fi
fi

# ── Create branch (if needed) ────────────────────────────────
if git show-ref --verify --quiet "refs/heads/${BRANCH_NAME}" 2>/dev/null; then
  echo "ℹ️  Branch '${BRANCH_NAME}' already exists."
else
  git branch "$BRANCH_NAME"
  echo "✅ Created branch '${BRANCH_NAME}'."
fi

# ── Mode-specific setup ──────────────────────────────────────
WORKSPACE_PATH="$REPO_ROOT"

if [[ "$MODE" == "worktree" ]]; then
  if [[ -d "$WORKTREE_DIR" ]]; then
    # Reaching here means the preflight above verified this directory is a
    # worktree of THIS repository (`Q-405`) — it is a resume, not an adoption of
    # a stranger's tree. The verification lives up there, not here, so that a
    # refusal happens before the branch is created.
    echo "ℹ️  Worktree directory '${WORKTREE_DIR}' already exists (this repository's — resuming)."

    # ── `Q-416`: ours is not the same question as the right one ──
    #
    # The preflight answers WHOSE tree this is and stops. It never answers which
    # BRANCH the tree is on, so a resume recorded whatever branch the invocation
    # named over a worktree sitting on another one. Reproduced by execution:
    # claim `T-0001` on `feat/a`, remove the lock, re-claim `T-0001` on `feat/b`
    # — exit 0, "resuming", and a lock reading `branch: feat/b` over a worktree
    # on `feat/a`. `/review-close` Step 3b then collects from that workspace on
    # the strength of the lock's pair, so the wrong branch's work is what gets
    # closed. Removing the lock by hand is how the reproduction reaches it, but
    # lock-absent-worktree-present is a DOCUMENTED state, not a contrived one:
    # `--entry-state` calls it `resumable`, and `WORKFLOW.md` records
    # `/review-close` unlinking the lock on the integration branch while the
    # `done` flip rides the PR.
    #
    # The remedy is `--clone`'s, not a new one. `Q-276` settled that mode's
    # version of this question — a not-a-repo directory refuses, a wrong-branch
    # one is fetched and checked out, and a checkout that cannot succeed refuses
    # — and the block ~100 lines below has shipped it since Phase 220. This is
    # the same three arms with the fetch dropped: a worktree SHARES this
    # repository's object store, so there is nothing to fetch; the branch was
    # either created or found immediately above.
    #
    # No dirty-tree probe. `git checkout` already refuses a checkout that would
    # lose uncommitted work, and it refuses a branch that is checked out in
    # ANOTHER worktree of this repository ("already checked out at ..."), which
    # is a second legitimate refusal a `status --porcelain` probe would miss
    # entirely. One catch-all arm covers both, and it reports git's own reason
    # rather than a paraphrase of it — the shape `--release`'s worktree removal
    # already uses ("see git message above").
    EXISTING_BRANCH=$(git -C "$WORKTREE_DIR" branch --show-current 2>/dev/null || echo "")
    if [[ "$EXISTING_BRANCH" == "$BRANCH_NAME" ]]; then
      echo "✅ Existing worktree is already on '${BRANCH_NAME}'."
    elif git -C "$WORKTREE_DIR" checkout "$BRANCH_NAME"; then
      echo "✅ Existing worktree moved from '${EXISTING_BRANCH:-<detached>}' to '${BRANCH_NAME}'."
    else
      echo "❌ '${WORKTREE_DIR}' exists but is on '${EXISTING_BRANCH:-<detached>}'," >&2
      echo "   and '${BRANCH_NAME}' could not be checked out there (see git's" >&2
      echo "   message above — uncommitted work, or the branch is checked out" >&2
      echo "   in another worktree)." >&2
      echo "   Refusing to record it as this claim's workspace: a lock naming a" >&2
      echo "   workspace on the wrong branch sends /review-close Step 3b to" >&2
      echo "   collect from it." >&2
      echo "   No lock was written and no status was flipped. Branch" >&2
      echo "   '${BRANCH_NAME}' is left as it was — resolve the directory and" >&2
      echo "   re-run; this script is safe to re-run." >&2
      exit 1
    fi
  else
    git worktree add "$WORKTREE_DIR" "$BRANCH_NAME"
    echo "✅ Created worktree at '${WORKTREE_DIR}' on branch '${BRANCH_NAME}'."
  fi
  WORKSPACE_PATH="$WORKTREE_DIR"

  # Deliberately NO hook install here (Phase 150 / internal tracker #202).
  #
  # Worktrees share the main repo's hooks directory ($GIT_COMMON_DIR/hooks), so
  # a worktree never needs its own arm — it already runs whatever the main
  # checkout has armed. Arming from here was worse than redundant:
  # install_hooks.sh resolves its SOURCE from the worktree's toplevel, so this
  # pushed the claimed branch's sysop/scripts/hooks/* into the MAIN checkout's
  # hooks — silently replacing a consumer's armed checks with the shipped
  # skeletons, outside the worktree the claim was supposed to be isolated to.
  #
  # Every case where this call could still change something is a case where it
  # must not: after a fresh install the hooks are already armed; --no-arm-hooks
  # means the consumer opted out on purpose; and during an --update reconcile
  # window Phase 15 / ISSUE-0007 skips arming on purpose. Arm explicitly from
  # the main checkout with `bash sysop/scripts/install_hooks.sh` — the unarmed
  # state is reported by `bash sysop/scripts/self_check.sh`.

elif [[ "$MODE" == "clone" ]]; then
  # ── Q-276: the documented invocation used to abort here ──────
  #
  # Reproduced by execution, both directions, before this fix. The branch is
  # created LOCALLY above and never pushed; a clone of `origin` therefore has no
  # such ref, `git checkout "$BRANCH_NAME"` failed with `pathspec ... did not
  # match`, and `set -euo pipefail` exited 1 — AFTER creating the branch and the
  # clone directory and BEFORE the lock block, so nothing recorded `mode:` or
  # `workspace:`. The only `--clone` workspace that ever worked came from a
  # branch someone had pushed out of band.
  #
  # A SECOND shape was found in the same pass and is the worse of the two,
  # because it exits 0: with the clone directory already present the block
  # short-circuited on "already exists" and never checked anything out, so the
  # script printed `✅ Created branch` and `✅ Lock created`, wrote a lock naming
  # `branch: <BRANCH_NAME>` and `workspace: <dir>`, and told the operator to
  # start working — in a clone still sitting on `main`. `/review-close` Step 0
  # arm (ii) resolved exactly that lock (it now takes a clone only while the clone
  # holds the branch's ref), and Step 3b then collected from it. A
  # push-before-clone fix alone is INERT for this path, which is why both legs
  # are here.
  REMOTE_URL=$(git remote get-url origin 2>/dev/null) || {
    echo "❌ No 'origin' remote found. Cannot clone." >&2
    exit 1
  }

  # Publish the branch so the clone can see it. `--clone` is the one mode whose
  # workspace reads from `origin` rather than from this repository's object
  # store, so publishing is inherent to the mode, not an extra policy: a branch
  # that exists only locally cannot be cloned by definition.
  #
  # Consequence worth stating rather than discovering: the branch is now a
  # PUBLISHED branch, so `/review-close` Step 4a takes its published arm (the
  # `--no-ff` merge, Phase 219 `Q-265`) instead of the local-only arm. That is
  # the correct routing for a branch that really is on the remote.
  # The directory refusals run BEFORE the push, so an invocation that is going
  # to be refused does not first publish a branch. The first cut pushed at the
  # top of the block, so `--clone` against an existing non-git directory left a
  # new branch on origin and then exited 1 — a remote-side side effect of a
  # command that did nothing locally. Pre-220 a claim never touched origin at
  # all, so this is a new surface and worth ordering deliberately.
  #
  # `-e || -L`, not `-d`, for the reason the worktree preflight above gives: a
  # DANGLING symlink is invisible to `-e` and `-d`, and a regular file is not a
  # directory. Under `-d` both skipped every refusal here, published the branch,
  # and then died on `git clone` at rc=128. Now they enter this arm and
  # `path_is_worktree_root` (which tests `-d` itself) refuses them before the
  # push. A symlink to a real directory is followed and judged by what it
  # points at, as the worktree mode judges one. It also keeps the `-d` choice
  # after the push sound: only a directory or nothing reaches it.
  if [[ -e "$WORKTREE_DIR" ]] || [[ -L "$WORKTREE_DIR" ]]; then
    echo "ℹ️  Clone directory '${WORKTREE_DIR}' already exists."
    # Reporting success over a workspace on the wrong branch is the defect
    # above. Verify, correct if we can, refuse if we cannot — never assume.
    # `path_is_worktree_root`, not `rev-parse --git-dir`. The round measured the
    # difference: `--git-dir` answers yes from ANYWHERE inside a working tree,
    # so a plain empty subdirectory of some unrelated checkout passed this gate,
    # and the identity check below then answered about the ENCLOSING repository.
    # A `--clone` workspace is always the root of its own tree.
    if ! path_is_worktree_root "$WORKTREE_DIR"; then
      echo "❌ '${WORKTREE_DIR}' exists but is not the root of a git repository." >&2
      echo "   Remove it, or set WORKTREE_ROOT / WORKTREE_PREFIX to another path," >&2
      echo "   then re-run. The path comes from the task id, so another branch" >&2
      echo "   name would land on it again." >&2
      exit 1
    fi

    # A worktree of THIS repository is not a clone, and origin identity cannot
    # tell them apart — a linked worktree shares the primary's config, so it
    # passes the origin test below. Reachable by the documented route: claim
    # `--worktree`, lose the lock (`--entry-state`'s `resumable`), re-claim
    # `--clone`. The lock then says `mode: clone` over a registered worktree,
    # and `--release` tells the operator to `rm -rf` it — which destroys the
    # tree and strands the registration git still holds.
    if path_is_worktree_of "$WORKTREE_DIR" "$REPO_ROOT"; then
      echo "❌ '${WORKTREE_DIR}' is a WORKTREE of this repository, not a clone." >&2
      echo "   Recording it as \`mode: clone\` makes --release advise 'rm -rf'," >&2
      echo "   which destroys a tree git still has registered." >&2
      echo "   Claim it with --worktree instead, or remove the worktree first" >&2
      echo "   (git worktree remove '${WORKTREE_DIR}')." >&2
      exit 1
    fi

    # ── `Q-417`: a repository, but not necessarily OURS ──────────
    #
    # `rev-parse --git-dir` answers *is this a repository* and never *whose* —
    # `Q-405` verbatim, in the other mode. Reproduced by execution: a stranger
    # `git init` at the computed clone path, already on the claim's branch name,
    # then `claim_task.sh --lock --clone T-0001 feat/a` → exit 0, "Start
    # working!", and a lock whose `workspace:` named a tree whose only tracked
    # file was `stranger.txt`. `/review-close` Step 3b collects from it.
    #
    # The predicate CANNOT be `path_is_worktree_of` — the fix for the worktree
    # half. A `--clone` workspace is a separate repository by construction, so
    # that test would refuse every legitimate clone. The right question is
    # identity of ORIGIN, and `$REMOTE_URL` is the honest right-hand side: it is
    # the exact URL the fresh-clone arm below hands to `git clone`, so this asks
    # "is this the directory a clone here would have produced" rather than
    # something adjacent to it.
    #
    # Comparing the two configured strings is not enough, and this machine is
    # the counterexample — see `_git_lib.sh` § remote_identity, which owns the
    # normalisation and the decision behind each step.
    #
    # A clone with NO origin refuses rather than passes. It is unidentifiable,
    # not innocent, and `--clone` cannot have produced it: `git clone` always
    # writes one.
    #
    # Placement: with the other directory refusal, BEFORE the push — the reason
    # this block already gives for its own ordering ("an invocation that is going
    # to be refused does not first publish a branch"). The local branch created
    # above does survive this refusal, exactly as it survives the not-a-repo
    # refusal it sits under and the wrong-branch refusal further down; the
    # message says so, and the residue is filed rather than fixed here because
    # hoisting three refusals past branch creation is a third design.
    THEIR_ORIGIN=$(origin_identity "$WORKTREE_DIR") || {
      echo "❌ '${WORKTREE_DIR}' is a git repository with no 'origin' remote." >&2
      echo "   --clone builds its workspace by cloning origin, so a clone this" >&2
      echo "   script made always has one. This directory is something else," >&2
      echo "   and adopting it would record a stranger's tree as this claim's" >&2
      echo "   workspace for /review-close Step 3b to collect from." >&2
      echo "   Remove it, or set WORKTREE_ROOT / WORKTREE_PREFIX to another path," >&2
      echo "   then re-run. The path comes from the task id, so another branch" >&2
      echo "   name would land on it again." >&2
      echo "   No lock was written and no status was flipped." >&2
      exit 1
    }
    OUR_ORIGIN=$(remote_identity "$REMOTE_URL" "$REPO_ROOT") || OUR_ORIGIN=""
    if [[ -z "$OUR_ORIGIN" || "$THEIR_ORIGIN" != "$OUR_ORIGIN" ]]; then
      echo "❌ '${WORKTREE_DIR}' exists but is a DIFFERENT repository." >&2
      echo "   its origin:  $(git -C "$WORKTREE_DIR" remote get-url origin 2>/dev/null)" >&2
      echo "   this repo's: ${REMOTE_URL}" >&2
      echo "   Adopting it would record another project's tree as this claim's" >&2
      echo "   workspace, and /review-close Step 3b would collect from it." >&2
      echo "   ssh and https spellings of one remote compare EQUAL here, so a" >&2
      echo "   difference in transport alone is not what you are seeing. The" >&2
      echo "   host is compared case-insensitively and the PATH is not, so two" >&2
      echo "   spellings differing only in the case of the owner or repository" >&2
      echo "   name will also land here." >&2
      echo "   Remove it, or set WORKTREE_ROOT / WORKTREE_PREFIX to another path," >&2
      echo "   then re-run. The path comes from the task id, so another branch" >&2
      echo "   name would land on it again." >&2
      echo "   No lock was written and no status was flipped." >&2
      exit 1
    fi
  fi

  # **Identity, not name.** The first cut probed only whether a branch of this
  # NAME existed on origin and skipped the push if so — which is a different
  # question from whether it is THIS branch. Reproduced by the round: claim with
  # `--clone`, `--release --delete-branch` (which runs `git branch -D`, deleting
  # the LOCAL ref only and leaving origin's), then re-claim. The local branch is
  # recreated at `main`; origin still carries the abandoned one; the name probe
  # passes, the push is skipped, and the clone checks out the ABANDONED commits.
  # The operator is told "Start working!" on resurrected work, and
  # /review-close Step 0 arm (ii) resolves that lock.
  #
  # This block was already written to verify-or-refuse the DIRECTORY ("never
  # assume"); it assumed for the ref. Same rule, applied to both.
  #
  # The pattern is the full refname (`Q-704`, Phase 410). `ls-remote` matches a
  # pattern against the TAIL of each ref, so the bare name `feat/demo` also
  # matched origin's `refs/heads/x/feat/demo`, and `awk` took the first line.
  # Reproduced by execution: with `x/feat/demo` on origin at the claim's commit,
  # the push was skipped as "already on origin" and the clone then had no
  # `feat/demo` to check out. A full refname is still a pattern (git matches it
  # as `*/refs/heads/<b>`, so `refs/heads/a/refs/heads/<b>` answers too; round
  # 1, lens A), so `awk` takes only the line whose ref IS the branch.
  REMOTE_SHA=$(git ls-remote --exit-code origin "refs/heads/${BRANCH_NAME}" 2>/dev/null \
    | awk -v ref="refs/heads/${BRANCH_NAME}" '$2 == ref {print $1; exit}') || REMOTE_SHA=""
  LOCAL_SHA=$(git rev-parse --verify --quiet "refs/heads/${BRANCH_NAME}") || LOCAL_SHA=""
  if [[ -n "$REMOTE_SHA" && "$REMOTE_SHA" == "$LOCAL_SHA" ]]; then
    echo "ℹ️  Branch '${BRANCH_NAME}' is already on origin at the same commit."
  elif [[ -n "$REMOTE_SHA" ]]; then
    echo "❌ origin already has a DIFFERENT '${BRANCH_NAME}'." >&2
    echo "   local:  ${LOCAL_SHA:-<none>}" >&2
    echo "   origin: ${REMOTE_SHA}" >&2
    echo "   Cloning it would hand you someone else's work — or your own" >&2
    echo "   abandoned work, if this name was released with --delete-branch" >&2
    echo "   (which deletes the local ref and leaves origin's)." >&2
    echo "   Pick another branch name, or reconcile the two refs first." >&2
    exit 1
  else
    # A full refspec on both sides (`Q-704`): with a tag of the same name in
    # this repository, the bare name made the push refuse with `src refspec
    # ... matches more than one`.
    git push -u origin "refs/heads/${BRANCH_NAME}:refs/heads/${BRANCH_NAME}" || {
      echo "❌ Could not push '${BRANCH_NAME}' to origin." >&2
      echo "   --clone builds its workspace by cloning origin, so the branch has" >&2
      echo "   to exist there. Push it yourself, or use --worktree instead," >&2
      echo "   which needs no remote." >&2
      exit 1
    }
    echo "✅ Pushed '${BRANCH_NAME}' to origin."
    PUSHED_BRANCH=true
  fi

  # ── `Q-704`: the branch, never whatever the name resolves to ──
  #
  # A fresh clone has no local `<branch>`, so a bare `git checkout <branch>`
  # took git's guess-from-remote path, and a tag of the same name won it: HEAD
  # detached at the tag's commit. Reproduced by execution through this script,
  # on both arms, with the tag only on origin: exit 0, the ✅ lines, and a
  # written lock. The work then never reaches the close: `clone_sync.py` reads
  # the clone's `refs/heads/<branch>`, finds none, and takes origin's tip.
  #
  # So every operand below is a full refname, and the ✅ lines wait for an
  # assert that the clone is ON the branch and holds origin's tip. The filed fix
  # was `checkout -B <branch> origin/<branch>`; on Wade's answer it is
  # create-only instead, because `-B` resets a local branch the clone already
  # has, and a clone can hold unpushed commits on it from an earlier claim.
  # That branch is kept when it is at or ahead of origin, fast-forwarded when
  # behind, and refused when it has diverged.
  ORIGIN_REF="refs/remotes/origin/${BRANCH_NAME}"
  if [[ -d "$WORKTREE_DIR" ]]; then
    EXISTING_BRANCH=$(git -C "$WORKTREE_DIR" branch --show-current 2>/dev/null || echo "")
    if ! git -C "$WORKTREE_DIR" fetch --no-tags origin "+refs/heads/${BRANCH_NAME}:${ORIGIN_REF}" >/dev/null 2>&1; then
      echo "❌ Could not fetch '${BRANCH_NAME}' from origin into '${WORKTREE_DIR}'." >&2
      echo "   No lock was written and no status was flipped. Check the clone's" >&2
      echo "   origin, then re-run." >&2
      exit 1
    fi
    THEIR_TIP=$(git -C "$WORKTREE_DIR" rev-parse --verify --quiet "${ORIGIN_REF}^{commit}") || THEIR_TIP=""
    CLONE_SHA=$(git -C "$WORKTREE_DIR" rev-parse --verify --quiet "refs/heads/${BRANCH_NAME}^{commit}") || CLONE_SHA=""
    BEHIND=false
    if [[ -n "$CLONE_SHA" && "$CLONE_SHA" != "$THEIR_TIP" ]]; then
      if git -C "$WORKTREE_DIR" merge-base --is-ancestor "$CLONE_SHA" "$THEIR_TIP" 2>/dev/null; then
        BEHIND=true
      elif ! git -C "$WORKTREE_DIR" merge-base --is-ancestor "$THEIR_TIP" "$CLONE_SHA" 2>/dev/null; then
        echo "❌ '${WORKTREE_DIR}' has its own '${BRANCH_NAME}', and it has DIVERGED from origin's." >&2
        echo "   clone:  ${CLONE_SHA}" >&2
        echo "   origin: ${THEIR_TIP}" >&2
        echo "   Resetting it would drop the clone's commits, so nothing was moved." >&2
        echo "   No lock was written and no status was flipped. Reconcile the two," >&2
        echo "   then re-run." >&2
        exit 1
      fi
    fi
    if [[ "$EXISTING_BRANCH" == "$BRANCH_NAME" ]]; then
      CLONE_MSG="✅ Existing clone is already on '${BRANCH_NAME}'."
    else
      # A local branch wins over a tag of the same name in `checkout`; with
      # none, the branch is created from origin's tip and never guessed. Both
      # refuse to overwrite a file the clone ignores, as the fast-forward below
      # does (round 1, lens A: an excluded `secret.env` was replaced).
      if [[ -n "$CLONE_SHA" ]]; then
        MOVED=$(git -C "$WORKTREE_DIR" checkout --no-overwrite-ignore "$BRANCH_NAME" 2>&1) && MOVED=ok
      else
        MOVED=$(git -C "$WORKTREE_DIR" checkout --no-overwrite-ignore -b "$BRANCH_NAME" --track "$ORIGIN_REF" 2>&1) && MOVED=ok
      fi
      if [[ "$MOVED" != ok ]]; then
        echo "❌ '${WORKTREE_DIR}' exists but is on '${EXISTING_BRANCH:-<detached>}'," >&2
        echo "   and '${BRANCH_NAME}' could not be checked out there." >&2
        echo "   Refusing to record it as this claim's workspace: a lock naming a" >&2
        echo "   workspace on the wrong branch sends /review-close Step 3b to" >&2
        echo "   collect from it. Resolve the directory, then re-run." >&2
        exit 1
      fi
      CLONE_MSG="✅ Existing clone moved from '${EXISTING_BRANCH:-<detached>}' to '${BRANCH_NAME}'."
    fi
    if $BEHIND && ! git -C "$WORKTREE_DIR" merge --ff-only --no-overwrite-ignore "$ORIGIN_REF" >/dev/null 2>&1; then
      echo "❌ '${WORKTREE_DIR}' is on '${BRANCH_NAME}' but behind origin's, and the" >&2
      echo "   fast-forward to ${THEIR_TIP} did not run (uncommitted or ignored" >&2
      echo "   files it would overwrite). No lock was written and no status was" >&2
      echo "   flipped. Resolve the directory, then re-run." >&2
      exit 1
    fi
  else
    # `--origin origin`: every read below names `origin`, and a user's
    # `clone.defaultRemoteName` would otherwise name it something else (round 1).
    git clone --origin origin "$REMOTE_URL" "$WORKTREE_DIR"
    THEIR_TIP=$(git -C "$WORKTREE_DIR" rev-parse --verify --quiet "${ORIGIN_REF}^{commit}") || THEIR_TIP=""
    # The clone already made a local branch for origin's HEAD; claiming that
    # branch checks it out rather than failing to create it (round 1, lens A).
    if git -C "$WORKTREE_DIR" rev-parse --verify --quiet "refs/heads/${BRANCH_NAME}" >/dev/null; then
      git -C "$WORKTREE_DIR" checkout "$BRANCH_NAME"
    else
      git -C "$WORKTREE_DIR" checkout -b "$BRANCH_NAME" --track "$ORIGIN_REF"
    fi
    CLONE_MSG="✅ Cloned to '${WORKTREE_DIR}' and checked out '${BRANCH_NAME}'."
  fi
  # Asserted, not assumed: on the branch, and holding origin's tip.
  ON_BRANCH=$(git -C "$WORKTREE_DIR" branch --show-current 2>/dev/null) || ON_BRANCH=""
  if [[ "$ON_BRANCH" != "$BRANCH_NAME" || -z "$THEIR_TIP" ]] \
     || ! git -C "$WORKTREE_DIR" merge-base --is-ancestor "$THEIR_TIP" HEAD 2>/dev/null; then
    echo "❌ '${WORKTREE_DIR}' is on '${ON_BRANCH:-<detached HEAD>}', not '${BRANCH_NAME}' at or past origin's tip." >&2
    echo "   No lock was written and no status was flipped. Resolve the directory," >&2
    echo "   then re-run." >&2
    exit 1
  fi
  echo "$CLONE_MSG"
  WORKSPACE_PATH="$WORKTREE_DIR"
fi

# ── Write lock file (only if --lock) ────────────────────────
if $USE_LOCK; then
  mkdir -p "$LOCKS_DIR"
  TIMESTAMP=$(date -u +"%Y-%m-%dT%H:%M:%SZ")

  # Expiry = 4 hours from now (macOS-compatible). Fall back to POSIX
  # shell-arithmetic (`date +%s` + 14400 seconds → reformat) so a `date`
  # variant that supports neither BSD `-v` nor GNU `-d` still produces a valid
  # timestamp rather than a blank `expires:` field. Abort with a clear error if
  # all three paths fail.
  #
  # **Why, stated correctly.** This comment used to claim, **incorrectly**, that a
  # blank `expires:` is what "downstream lock-validator tooling treats as
  # malformed". **Nothing treats a blank `expires:` as malformed.** The field
  # has ONE runtime reader, and it is advisory: `validate_tasks.py` warns when a
  # lock is past `expires:` AND says nothing about why (the seeded `plan_summary`
  # placeholder, empty `notes:`, no park record since `started:`), and a blank or
  # unparseable `expires:` leaves that check
  # silent — it never fails validation. `sitrep_survey.py` parses the field into
  # a `Lock` dataclass field that nothing reads, and lock staleness there is
  # decided from `started:` alone (`_classify_task`'s stale check). An earlier
  # draft of this comment added "and mtime", which is false for locks — the only `st_mtime` reads in that
  # file are pending-round markers and round receipts. Correcting a falsehood
  # is exactly when a new one gets written in; its own round caught this.
  # A reader who believed the old sentence would go looking for a validator to
  # satisfy, or would decide the field is load-bearing and preserve it for the
  # wrong reason.
  #
  # The fallback chain stays, on the two reasons that are real. (1) The lock is
  # a **human-readable record**: `/claim-task`, `/sitrep`'s stale-claim report
  # and `--entry-state` all print or surface it, and a field that is blank on
  # exactly the consumers with the least common `date` is a record that degrades
  # silently where it is hardest to debug. (2) The field is **pinned by tests**
  # (`tests/test_claim_task_sh.py`, `tests/test_batch_claim_kinds.py`), so it is
  # part of the lock's shipped shape whether or not runtime reads it — removing
  # or blanking it is a contract change, not a cleanup.
  if date -v+4H +"%Y-%m-%dT%H:%M:%SZ" &>/dev/null; then
    EXPIRES_TIMESTAMP=$(date -u -v+4H +"%Y-%m-%dT%H:%M:%SZ")
  elif EXPIRES_TIMESTAMP=$(date -u -d "+4 hours" +"%Y-%m-%dT%H:%M:%SZ" 2>/dev/null); then
    : # GNU date succeeded
  else
    EXPIRY_EPOCH=$(( $(date +%s) + 14400 ))
    EXPIRES_TIMESTAMP=$(date -u -r "$EXPIRY_EPOCH" +"%Y-%m-%dT%H:%M:%SZ" 2>/dev/null \
      || date -u "+%Y-%m-%dT%H:%M:%SZ" -d "@$EXPIRY_EPOCH" 2>/dev/null \
      || echo "")
    if [[ -z "$EXPIRES_TIMESTAMP" ]]; then
      echo "❌ Unable to compute lock expiry timestamp — no compatible \`date\` variant found." >&2
      exit 1
    fi
  fi

  # ── Atomic create — closes the claim-time TOCTOU ──────────
  # The existence guard (`if [[ -f "$LOCK_FILE" ]]` near the top of the claim
  # path) runs ~200 lines BEFORE this write, and the window between them is not
  # a few instructions: branch creation and `git worktree add` both sit inside
  # it, so it is wide in wall-clock terms, not just in theory. Two agents that
  # each passed the guard both arrived here, and a plain `cat >` truncates —
  # the second claimant silently OVERWROTE the first's lock. The result is two
  # worktrees on one task with a single lock naming only the second agent, which
  # is precisely the double-claim every reader of this file exists to prevent
  # (`next_task.py` skips a locked task; `/sitrep` reports one owner).
  #
  # `set -C` (noclobber) makes `>` open the file O_EXCL, so the create either
  # wins outright or fails — there is no truncate-an-existing-file outcome. The
  # subshell scopes the option so the rest of this script is unaffected, and
  # stderr is dropped because the shell's own noclobber message ("cannot
  # overwrite existing file") describes a redirection, not a lost claim.
  #
  # Building the content first and writing it in one `printf` also removes a
  # second failure the heredoc form had: a death mid-heredoc left a PARTIAL lock
  # on disk, which parses as a lock with missing fields rather than as no lock.
  #
  # Create, then write, as `tracker_lock_acquire` (`_git_lib.sh`) does. In one
  # redirect a create that succeeded and a write that failed (a full disk, a quota,
  # a file-size limit) left an EMPTY lock, and the `-e` test below then reported
  # "claimed by another agent" with no rival anywhere; every lock reader parsed the
  # empty file as a lock with no fields until someone removed it by hand. The file
  # is this run's once the create succeeds, so a failed write removes it and takes
  # the write-failure arm. INT, TERM and HUP are ignored from before the create to
  # the end of the write, so a signal cannot strand the empty file between the two,
  # and each is put back one at a time (`_tracker_lock_restore_traps` says why
  # `trap -` first is wrong on bash 5). The write's own stdout is /dev/null: bash
  # 3.2 flushes a failed `printf`'s buffer onto the restored stdout.
  # `printf`, not a heredoc: bash 3.2 writes a heredoc to a temp file, so a file-size
  # limit or a full temp volume failed the claim here, before the write-failure arm,
  # with no cleanup text for the branch and worktree already made.
  LOCK_CONTENT=$(printf '%s\n' \
    "task_id: ${TASK_ID}" \
    "status: in_progress" \
    "agent: ${AGENT_NAME}" \
    "branch: ${BRANCH_NAME}" \
    "mode: ${MODE}" \
    "workspace: ${WORKSPACE_PATH}" \
    "started: ${TIMESTAMP}" \
    "expires: ${EXPIRES_TIMESTAMP}" \
    "files_impacted:" \
    "  - (update manually or via git diff --name-only refs/heads/<default branch>...HEAD)" \
    '# plan_summary and notes are free text: quote a value that contains ": " (plan_summary: "a: b"), or every YAML reader of this lock (/sitrep, the collision checks) sees it as unreadable.' \
    "plan_summary: (update with a one-line description of the work)" \
    "notes:")
  LOCK_SAVED_INT="$(trap -p INT)"; LOCK_SAVED_TERM="$(trap -p TERM)"
  LOCK_SAVED_HUP="$(trap -p HUP)"
  trap '' INT TERM HUP
  LOCK_WRITE=taken
  if ( set -C; : > "$LOCK_FILE" ) 2>/dev/null; then
    if ! ( printf '%s\n' "$LOCK_CONTENT" >| "$LOCK_FILE" ) >/dev/null 2>&1; then
      rm -f "$LOCK_FILE" 2>/dev/null || true
      LOCK_WRITE=write-failed
    fi
  else
    LOCK_WRITE=create-failed
  fi
  _tracker_lock_restore_traps "$LOCK_SAVED_INT" "$LOCK_SAVED_TERM" "$LOCK_SAVED_HUP"
  if [[ "$LOCK_WRITE" != taken ]]; then
    echo "" >&2
    # Two very different failures reach a failed create and `2>/dev/null` has just
    # discarded the shell's own message, so DISCRIMINATE before naming a cause.
    # noclobber refuses because the file exists; everything else (EACCES on the
    # locks dir, a read-only filesystem, ENOSPC) refuses because the write could not
    # happen at all. Reporting "claimed by another agent" for a read-only locks/
    # sends the operator hunting for a rival that does not exist — this phase's
    # round produced exactly that, with no second claimant anywhere. A failed WRITE
    # after a successful create is never a rival: the file was this run's.
    if [[ "$LOCK_WRITE" == create-failed && -e "$LOCK_FILE" ]]; then
      echo "❌ Task ${TASK_ID} was claimed by another agent while this claim was setting up." >&2
      echo "   Their lock (${LOCK_FILE}):" >&2
      sed 's/^/     /' "$LOCK_FILE" >&2 2>/dev/null || echo "     (unreadable)" >&2
    else
      echo "❌ Could not write the lock file ${LOCK_FILE} — no rival claim; the write itself failed." >&2
      echo "   Check that ${LOCKS_DIR} exists and is writable, and that the filesystem is not full or read-only." >&2
    fi
    echo "" >&2
    # The recovery is NOT `--release`: that path refuses when the caller does
    # not hold the lock ("not locked — nothing to release" only fires on an
    # ABSENT lock, and here the lock exists and belongs to the winner), so
    # pointing at it would hand the loser a command that either refuses or —
    # worse — releases the winner's claim. Name the objects this run actually
    # created instead — and branch on MODE, because `git worktree remove` fatals
    # on a clone AND on the main checkout. In `--branch` mode no worktree was
    # created at all and WORKSPACE_PATH is the MAIN CHECKOUT, so the unbranched
    # form printed the main working tree at the operator: `fatal: is a main
    # working tree`, verified. This file already branches on mode at the
    # PyYAML-missing reversal above; the first cut of this block did not, which
    # re-minted the very defect that guard exists to prevent.
    case "$MODE" in
      worktree)
        echo "   This run already created a branch and a worktree. Remove them by hand:" >&2
        echo "     git worktree remove \"${WORKSPACE_PATH}\"   # add --force to discard uncommitted work" >&2
        echo "     git branch -D \"${BRANCH_NAME}\"" >&2
        ;;
      clone)
        echo "   This run already created a branch and a clone. Remove them by hand:" >&2
        echo "     rm -rf \"${WORKSPACE_PATH}\"   # a full clone, not a linked worktree" >&2
        echo "     git branch -D \"${BRANCH_NAME}\"" >&2
        if $PUSHED_BRANCH; then
          echo "     git push origin --delete \"${BRANCH_NAME}\"   # this run pushed it there" >&2
        fi
        ;;
      *)
        echo "   This run already created a branch (no worktree — --branch mode). Remove it by hand:" >&2
        echo "     git branch -D \"${BRANCH_NAME}\"" >&2
        ;;
    esac
    exit 1
  fi

  echo ""
  echo "✅ Lock created: ${LOCK_FILE}"
  echo ""
  cat "$LOCK_FILE"
fi

# ── Print summary ────────────────────────────────────────────
echo ""
echo "📝 Next steps:"
if [[ "$MODE" == "branch" ]]; then
  echo "   1. Check out the branch: git checkout ${BRANCH_NAME}"
  echo "   ⚠️  Branch mode has no filesystem isolation. Other sessions sharing"
  echo "      this directory will see your checkout. Use worktree mode (the default)"
  echo "      if multiple sessions may run concurrently."
  echo "   2. Start working!"
else
  echo "   1. Work in: ${WORKSPACE_PATH}"
  echo "   2. Start working!"
fi
