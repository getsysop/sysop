# Installing and updating Sysop

The [README Quickstart](../README.md#quickstart) is the short version. This page is the full
reference: both install paths, how updates reach an installed project, pinning to a release,
required permissions, the repo layout, and how to back out. Consumer-side configuration — the
overlay files, placeholder substitution, model roles — lives in
[docs/configuration.md](./configuration.md); the authoritative process spec behind everything
here is [WORKFLOW.md § 8](../core/companion/docs/WORKFLOW.md).

## Two install paths

Two install paths; they layer rather than conflict.

- **Bash installer** — `bash install.sh <target> --packs python,postgres,nextjs-react`. Delivers project-side files (workflow docs, skills, scripts, git-hook templates, semgrep rules + fixtures, concatenated `convention_map.md` / `security_map.md` / `checks.yml`, **`.claude/settings.json` permission allow-list**, **`.claude/sysop.lock` install manifest**, **`sysop/SYSOP_ISSUES.md` friction log** — seeded fresh-install only, project-owned thereafter; see WORKFLOW.md § 8.2b for the seed-once-never-overwrite contract, and, only if you ask for them, two **`.agents/skills/` symlinks** that register the review skills natively with the Codex CLI (`--codex-links` — see [§ Codex](#codex)) and an **`AGENTS.md` bridge** plus **`.agents/skills.json`** for Antigravity (`--antigravity` — see [§ Antigravity](#antigravity))) into the target project per WORKFLOW.md § 8.2. Everything Sysop delivers lands under one visible vendor dir, `sysop/` (Phase 128): `sysop/scripts/`, `sysop/docs/`, `sysop/SYSOP_ISSUES.md`. The only things outside it are `.claude/` (the harness contract), `tasks/` (your backlog), and the `CLAUDE.md` / `.gitignore` appends. Applies by default with dirty-tree refusal (`--force` to override); use `--dry-run` to preview. In a non-interactive shell (an agent's tool call, CI) add `--yes`: the apply asks `Proceed?` and exits 1 without it. Run without `--packs` for an interactive pack picker (it auto-detects your stack and offers the matching packs as the default); pass `--packs auto` to accept the detected set non-interactively, or `--packs ''` for core only. Requires bash 4+ **to run the installer** (it uses associative arrays); the companion scripts it installs run on bash 3.2, so stock macOS `/bin/bash` is fine for day-to-day runs. (Windows: run under WSL — Git Bash may work but its worktree/symlink support is flakier.) Git hooks are armed automatically as the final install step; pass `--no-arm-hooks` to opt out (templates still land in `sysop/scripts/hooks/`, run `sysop/scripts/install_hooks.sh` later). After install, commit the whole Sysop payload: `git add .claude/ sysop/ tasks/ CLAUDE.md .gitignore; git add .agents/ 2>/dev/null; git add AGENTS.md 2>/dev/null; git commit -m "chore: install Sysop"` (`.agents/` and `AGENTS.md` each get their own `git add` because they are conditional — they exist only with `--codex-links` / `--antigravity` (or a lock that records them), and a failed symlink capability probe can leave the links out, and `git add` aborts its *whole* invocation on one unmatched pathspec, staging nothing) — a `git worktree` (what `/claim-task` creates) only sees *committed* files, so `sysop/` (the scripts and the workflow docs) must be in the tree or later hook/check steps break. Three of those paths are Sysop's **contract files**, worth knowing by name: `.claude/settings.json` is the workflow's contract with the agent harness, `.claude/sysop.lock` is the contract with future `--update` runs, and `sysop/SYSOP_ISSUES.md` is your project's queryable record of Sysop signal — pain points and wins alike (`/review-close` Step 7 appends both during cycle close-out; `/report-issues` files the friction worth sending upstream, and `/share-wins` shares the `[good]` wins as a comment on the Sysop repo's Wins discussion — both per-entry, with your review). Then, on whichever machine has the Sysop clone, add `export SYSOP_SRC=/absolute/path/to/sysop` to your shell rc (`~/.zshrc` / `~/.bashrc`) and re-source it — required by `sysop/scripts/sysop-update.sh` (the one-line update entry point; see "Updating an existing install" below).
- **Claude Code plugin** — `/plugin marketplace add getsysop/sysop` then `/plugin install sysop@sysop` plus desired packs (e.g., `/plugin install sysop-python@sysop`). Delivers the slash commands with proper namespacing (`/sysop:claim-task`) — **and only the slash commands**: the scripts, checks, maps, and hooks those commands operate on arrive via the bash installer above, so a Claude Code consumer runs both paths (details in [§ Plugin path](#plugin-path-how-updates-work)).

## Install modes: full and loop

`--mode` chooses how much of Sysop lands. **`--mode loop`** — the recommended first install for an existing codebase — installs only the *convention loop*: the review/audit skills (`/codebase-review`, `/security-audit`, `/test-audit`) plus the give-back channel (`/report-issues`, `/contribute-convention`), the convention + security maps, and the compiled checks (`run_checks`, semgrep, the git-hook + CI templates) — into a repo whose owner keeps their own planning, branching, and merge workflow. The installer's **default** (no `--mode` flag) is **full** — the whole workflow (planning, task queue, worktrees, merge gate) — which is also the graduation target for a loop install (see "Switching modes" below). The `review_tasks.md` findings ledger the loop skills maintain is created on your first `/codebase-review` run, not written at install. This section is the reference for the flag; the day-one walkthrough — first review run, how promotion lands, growing into the full workflow — is [docs/loop-mode.md](./loop-mode.md).

```bash
bash install.sh <target> --packs python --mode loop
```

Loop mode drops the lifecycle: no `tasks/` queue, no per-task worktrees, no `/claim-task` or `/review-close` merge gate, no root `WORKFLOW.md`. It also leaves `sysop/SYSOP_ISSUES.md` lazy — created on your first friction capture, not at install — so a loop install's root footprint is just `.claude/`, the `sysop/` vendor dir, a `CLAUDE.md`, and a one-line `.gitignore` append (`sysop/runtime/` — the gitignored home of the audit skills' deferral scratch, `sysop/runtime/pending-docs/`). Enforcement is the checks the computer runs, not a Sysop merge gate: promoted mechanical rules compile into `checks.yml` / semgrep (run by the shipped CI template) or into the pre-commit hook's own check slots (armed automatically at install; re-arm with `sysop/scripts/install_hooks.sh` after edits), and you merge however you already merge.

The audit skills read several sections of your project's `CLAUDE.md`, and three of them must exist — `## Scope mapping`, `## Map coverage exclusions`, `## Security-critical always-include files` — so the installer ensures those three are present: it creates `CLAUDE.md` with commented stubs if the file is absent, or appends only the sections you don't already have (never rewriting your content).

**Verify the install in one command** — `bash sysop/scripts/self_check.sh` (either mode) reports the lock + install mode, whether every path the lock lists is still on disk, bash version, whether a python3 with PyYAML is reachable (the check runner's one dependency), which git hooks are armed, and which optional scanners (semgrep, pip-audit, pyright) will actually run. Exit 0 means the hard prereqs are all present.

It also **fails** on an armed hook still pointing into the pre-`sysop/` vendor layout (Phase 309). A hook armed before the Phase-128 move keeps a `scripts/<name>` path that no longer exists. What that does depends on how the hook was written, and the quiet shape is the one worth catching: a hook that guards on the file's presence and skips, or tails its call with `|| true`, now passes every commit while checking nothing — indistinguishable from a repo with no hook armed. (Sysop's own shipped `pre-commit` examples take the loud branch instead and block the commit, so this is a class with two ends, not one.) **The remedy is the one the check prints: repoint that hook at `sysop/scripts/<name>`.** It is deliberately not "re-arm": the probe reads *every* armed hook, including hooks that are entirely yours, and `install_hooks.sh` touches only three names (`pre-commit`, `pre-merge-commit`, `pre-push`), of which it ships templates for **two** — so re-arming fixes nothing for any other hook, and for the two it does write it would replace your customized hook with Sysop's blocking-nothing skeleton (backed up to `<name>.bak.<timestamp>`, but still not what you asked for). The third, `pre-push`, is the case Phase 309 changed: armed but template-less, it is now **named** rather than skipped in silence.

**Switching modes.** The mode is recorded in `.claude/sysop.lock`, and `--update` re-applies it. To grow a loop install into the full workflow, run `bash install.sh <target> --update --mode full` — purely additive (it adds the lifecycle skills, scripts, and the `tasks/` scaffold). The other direction (full → loop) is `bash sysop/scripts/sysop-update.sh --mode loop` (preview with `--dry-run`). It removes the lifecycle paths and the full-mode allow rules and hooks in `.claude/settings.json`, naming each one. Like any `--update`, it keeps an edit to a managed file loop mode still ships. It keeps `tasks/index.yml`, your task bodies, the `.project.*` overlays and `substitutions.project.yml`. It never edits `CLAUDE.md`; it lists the sections there that only lifecycle skills read. It refuses while a claim is live (a lock file, or a task at `in_progress`). A fresh `--mode loop` reinstall is not the route: a fresh install overwrites every managed path it ships, including one you edited. [loop-mode.md](./loop-mode.md) has the details and says which shape each mode fits.

## What the git hooks do

The installer arms two hooks. Both ship as **skeletons that block nothing on day one** — every check in the shipped files is a commented-out example a project fills in as its own conventions are promoted; until then, commits and merges pass untouched.

- **`pre-commit`** — a two-tier convention-check frame: blocking checks reject the commit on match, advisory checks warn and allow it. The shipped file defines the frame only (staged-file collection, per-language filters, the B*/A* slots); worked examples live in the Sysop repo under [`core/companion/git-hooks/examples/`](https://github.com/getsysop/sysop/tree/main/core/companion/git-hooks/examples). Escape hatch: `PRE_COMMIT_ADVISORY_ONLY=1 git commit …` downgrades blocking checks to warnings for that commit.
- **`pre-merge-commit`** — runs your project's test/build commands before a merge lands on the protected branch (the repository's default branch, resolved as the lifecycle scripts resolve it; set `PROTECTED_BRANCH` in the hook or export `SYSOP_PROTECTED_BRANCH` to gate another — if it cannot resolve, it gates `main` and says so on every merge) and fires nowhere else; merges to other branches are untouched. Also a skeleton until you fill in the commands. It deliberately does **not** source `.env` — secrets reach tests through fixtures, not hook-time exports. Bypass: `git merge --no-verify`.

Armed copies live in `.git/hooks/` (untracked — git's design, the one surface a revert can't reach); the tracked templates live in `sysop/scripts/hooks/`. `--no-arm-hooks` skips arming at install time, `bash sysop/scripts/install_hooks.sh` arms later, and removal is two `rm` commands covered in [Backing out](#backing-out). Worktrees need no install of their own — they share the one hooks directory — and nothing in the lifecycle arms hooks behind your back.

If your repo sets `core.hooksPath`, git reads hooks from there and ignores `.git/hooks/` entirely. Sysop leaves that directory alone: arming skips with a note in both `install.sh` and `install_hooks.sh`, and the armed-hook divergence check reports the arrangement rather than prescribing a re-arm that would do nothing. Copy `sysop/scripts/hooks/*` in yourself if you want the templates there.

## Updating an existing install

Once installed, a project absorbs upstream Sysop changes by running one command from its own repo root (full design and rationale in WORKFLOW.md § 8.2b):

```bash
bash sysop/scripts/sysop-update.sh           # apply
bash sysop/scripts/sysop-update.sh --dry-run # preview (writes nothing)
bash sysop/scripts/sysop-update.sh --force   # skip the pre-update snapshot
bash sysop/scripts/sysop-update.sh --yes     # apply with no terminal to confirm
```

**`--yes` is required in a non-interactive shell.** The apply asks `Proceed?` before it writes, as a fresh install does. An agent's tool call or a CI job has no terminal to answer it, so there the run stops with exit 1 and writes nothing unless you pass `--yes`. The lock does not record `--yes`, so pass it on every such run. A `--dry-run` never asks; its closing line names `--yes` when the apply will need it.

The shim resolves the consumer root via `git rev-parse --show-toplevel` and the Sysop source via `$SYSOP_SRC` (set once in your shell rc — see the post-install bullet above), then hands off to `bash $SYSOP_SRC/install.sh <consumer-root> --update`. All flags forward verbatim. It is itself a managed path, so improvements to the wrapper flow through the same channel as everything else.

The underlying `--update` mode snapshots any dirty managed paths into a `Sysop: pre-update snapshot` commit, overwrites managed files with this checkout's version, refreshes the lock, and leaves the update uncommitted so you review and commit intentionally; `git diff <snapshot-hash>..HEAD` shows exactly what Sysop changed. If Sysop's reference repo has the previously-installed commit, a pre-overwrite divergence check warns about committed local edits in managed paths; a post-overwrite delta table flags files with significant deletions for follow-up review (see WORKFLOW.md § 8.2b for the warn-then-diff design). `--update` deliberately does **not** auto-arm git hooks (Phase 15 / ISSUE-0007) — `sysop/scripts/hooks/*` is refreshed from upstream unless you have edited a hook (an edited hook is kept — see *Hook templates* below), and `.git/hooks/*` is left untouched so you re-arm deliberately; an armed-hook divergence check at the end of the run flags any `sysop/scripts/hooks/<base>` that differs from `.git/hooks/<base>`. Re-arm with `bash sysop/scripts/install_hooks.sh` after reconciling.

**Land the update on `origin`'s default branch before your next `/review-close`.** That close's reviewers each work in a checkout the harness forks from `origin/<default branch>`, not from your tree, and they run the Sysop scripts they find there; Step 2b checks first and stops with this remedy rather than spawning reviewers that cannot run. Push the update commit, or, under a `pr` merge policy, merge its PR yourself.

Without `--ref`, an update copies your Sysop clone's **working tree** while the lock records its HEAD — identical only when that clone is clean, and the run warns when it is not (Phase 306). To install a committed tree, pass `--ref <tag-or-commit>` (works on fresh installs and `--update` alike): `bash sysop/scripts/sysop-update.sh --ref <tag-or-commit>` installs from that rev's tree and records its commit in the lock. `--ref` accepts any rev your Sysop clone can resolve — a release tag (`v0.2.0` was the first; `CHANGELOG.md` names the latest) or a commit SHA, which is the pin between tags. See [SECURITY.md](../SECURITY.md) § "How updates reach you — and how to pin".

**If you re-clone Sysop to a new path, repoint `$SYSOP_SRC`.** An update reads whichever clone the variable names, and its closing lines say how the install moved. If the clone has not moved since your last install, they say `already at <sha>` and name the clone read. If its checkout is older than what you have installed, they say the update moved Sysop backwards; check out a newer commit there, or pass `--ref <installed sha>`, and re-run. If the two commits are on different lines of history there (another branch, or a shallow clone), or the clone does not contain your installed commit at all (an older clone, or the public repository's re-rooted history), they say the update cannot tell forward from back, and what to check. In each case the exit code is 0, so read those lines; re-running the update from the clone you meant puts the install back.

Two additional modes (also invoked via `bash <path-to-sysop-clone>/install.sh`, since neither runs from a routine update cadence):

- `bash install.sh <target> --adopt --packs <list>` — one-time backfill for installs that pre-date the lock mechanism. Writes + commits `.claude/sysop.lock` so future `--update` runs work. Run over a lock that has no anchor (the rebuild `--update` asks for), it keeps that lock's packs and its Codex-links and Antigravity choices unless you pass a flag. When the lock was lost, cannot be read, or records no choice, one of Sysop's own links on disk keeps the links on and Sysop's own `AGENTS.md` bridge keeps Antigravity setup on; a `.agents/skills.json` entry alone does not, since a copy of your own would be identical.
- `bash install.sh <target> --check --source <path-to-sysop-clone>` — read-only: reports how many upstream commits affect installable content, without writing anything.

The lower-level invocation `bash <sysop-src>/install.sh <consumer-root> --update [flags]` is what the shim wraps; reach for it directly when you need a Sysop source other than `$SYSOP_SRC` (e.g., a different branch or worktree) or are running outside a consumer git working tree.

### Preserving consumer-modified scripts and hooks (Phase 24b)

For managed scripts and hook templates — where "append" isn't the right shape (you can't add `errors="replace"` to a Python `open()` from a sibling file) — Phase 24b preserves consumer-modified files automatically. Scope is intentionally narrow: `sysop/scripts/*` (depth-1) and `sysop/scripts/hooks/*` (depth-2). Skills, workflow docs, semgrep rules, and tasks-scaffold templates are explicitly out of scope (silent prompt-forks accumulate divergence with no upstream pressure to reconcile; for those, use CLAUDE.md prose or pack-level extensions).

When you've hand-edited a managed script and committed, the next `bash sysop/scripts/sysop-update.sh` reports:

```
── preserved managed paths (Phase 24b) ──

  ↻  sysop/scripts/archive_review_tasks.py   (consumer-modified; UPSTREAM DIFFERS from its base; --accept-upstream to overwrite)
  ↻  sysop/scripts/hooks/pre-commit   (consumer-modified hook; Sysop's git-hooks/ CHANGED; merge by hand)

  preserved: 2 managed path(s) preserved due to consumer modification.
  Re-run with --accept-upstream <relpath> (repeatable) or --accept-upstream-list <file> to override.
  Not for a hook: the update refuses --accept-upstream for one.

  ⚠ upstream's copy of 1 of them differs from the one your edit was based on.
    Each kept copy may lack a change this release has, or hold one it lacks (after a
    move back), and the skills this update refreshed may rely on the difference. Read
    it, then take upstream's copy (--accept-upstream, re-applying your edit if it is
    still needed) or merge it by hand:
      git -C /path/to/sysop diff 1652a44512f7 -- core/companion/scripts/archive_review_tasks.py
    The lock records each kept script (not a hook template) under kept_behind_upstream,
    and /review-close names it with a KEPT: line when a close begins, until upstream's
    copy is taken or an update returns to the copy your edit was based on.

  ⚠ Sysop's git hooks differ between your last install and this update, and 1 hook(s)
    you edited are kept.
    A populated hook descends from core/companion/git-hooks/, its examples/ included,
    which the installer does not copy. Read the difference and merge by hand what your
    hook should have (after --ref to an older release, it shows what that release lacks):
      git -C /path/to/sysop diff 1652a44512f7 -- core/companion/git-hooks
    Once this update is committed, the next one compares with this release.
```

The preserved files are NOT touched by the overwrite; the rest of the pipeline runs as normal. A file marked `upstream unchanged from its base` needs no decision: keeping it loses nothing. A file marked `UPSTREAM DIFFERS from its base` is one where upstream's copy is not the one your edit was based on. Usually your copy lacks upstream's change, and the skills the same update refreshed may call what it lacks; after an update back to an older release (`--ref`), it may instead hold a change that release lacks. For a script, the base is the old install's copy at the update that first records it, kept in the lock, so an update back to it or an upstream revert to it clears the mark. A hook is read differently: see *Hook templates* below. A modified copy that is already byte-identical to the new one is not kept: it reads `✓ matches upstream:` and is not listed. Two-pass workflow when you want some of them updated:

```bash
# 1. First run: see what's preserved.
bash sysop/scripts/sysop-update.sh

# 2. For each file marked UPSTREAM DIFFERS, run the `git -C … diff` line the
#    summary printed (under --ref it names your clone and the pinned commit),
#    and read your side with:
#    git log --oneline -p -- sysop/scripts/<file>

# 3. Take upstream for the subset you want (repeatable, or pass a list file):
bash sysop/scripts/sysop-update.sh --accept-upstream sysop/scripts/archive_review_tasks.py
# or
echo "sysop/scripts/archive_review_tasks.py" > /tmp/accept.txt
echo "sysop/scripts/review_pins.py" >> /tmp/accept.txt
bash sysop/scripts/sysop-update.sh --accept-upstream-list /tmp/accept.txt
```

The list-file form ignores `#`-comments and blank lines; stale entries (paths the update did not keep for your edits) surface as a `note: accept-upstream: <relpath> not in preserved set; ignored` line (one naming a script the update kept because it does not install it says there is no copy to take) after the pipeline so they don't accumulate silently.

**A script the update does not install stays yours.** When an update does not install a `sysop/scripts/` file the last one did (an update back to an older release with `--ref`, or a release that dropped the script) and you edited it, it is not removed. The update prints `⚠ keep: <path> (consumer-modified since <commit>, and this update does not install it, so it is yours and no longer managed; git rm it if you do not want it)`, lists it under *kept as yours, no longer managed*, and leaves it out of the lock. An unedited copy is removed as before. In the same way, a `sysop/scripts/` file your last install did not list (a copy kept like that, or your own file at a name Sysop later ships) is not overwritten when it differs from the update's copy: it is kept with a `⚠ keep:` line, the lock lists a kept script (not a hook) under `kept_behind_upstream` so `/review-close` names it with a `KEPT:` line when a close begins, and `--accept-upstream <path>` takes Sysop's copy instead (for a hook, a symlink or anything not a regular file, move yours aside and re-run). `--force` removes and overwrites as it always has, and a full → loop downgrade removes the lifecycle scripts, edited or not.

**Fail-closed posture.** If the shadow worktree can't be reconstructed (Sysop source missing the OLD commit, pre-bash-installer anchor, etc.), `--update` in non-`--force` mode stops before it overwrites anything when a managed path has uncommitted changes. Its pre-update snapshot has already committed those changes, so the stop holds for one run. The error names the three escape hatches: fetching the lock's commit by SHA (`git fetch origin <sha>`; most common — the commit may simply be missing locally, and a plain `git fetch` cannot restore a force-pushed one), `--force` (skip preservation entirely), or re-running as is: the tree is now clean, so the clean-tree path below applies, and your edits stay in the snapshot commit the error names. `--accept-upstream` changes nothing at this check. With a clean tree it proceeds instead, prints `⚠  ancestor unreachable — committed-edit detection skipped`, and overwrites any *committed* edit to an in-scope script or hook — recover those from git history. See WORKFLOW.md § 8.2c for the full contract.

**Hook templates.** `sysop/scripts/hooks/pre-commit` and `sysop/scripts/hooks/pre-merge-commit` are in scope, so consumer-customized hook *bodies* survive `--update` automatically — closing the gap Phase 15 left open (Phase 15 protected `.git/hooks/<base>` armed copies but the upstream pipeline still overwrote the `sysop/scripts/hooks/<base>` templates). Re-arming after reconciling remains a Phase 15 contract: `bash sysop/scripts/install_hooks.sh` after the update.

An edited hook is yours, and `--update` never offers Sysop's copy of it: `--accept-upstream` naming a hook (either spelling, or in a list file) stops the run before it changes anything, because the copy it would take is the skeleton, and a populated hook descends from `core/companion/git-hooks/examples/`, which the installer does not copy. Instead, a kept hook is read against the whole of `core/companion/git-hooks/`, examples included: when that directory differs between your last committed install and this update, the hook's row reads `Sysop's git-hooks/ CHANGED; merge by hand` and the summary prints the `git diff` to read, under `--ref` naming your clone and the pinned commit (after a move back to an older release, the diff shows what that release lacks). Running `--update` again before you commit shows the same diff. Nothing about a hook is stored in the lock, so once an update is committed the next one compares with that release: merge the change then, or find it again with the same `git diff` from the older commit.

### Plugin path: how updates work

The plugin path delivers slash commands only — and only from the **core** plugin. Inspecting the manifests: `core/.claude-plugin/plugin.json` exposes `./skills/` (the lifecycle slash commands like `/sysop:claim-task`, plus the `pr-*` GitHub family — currently `/sysop:pr-dependabot`. Note it is not the only skill that shells out to `gh`: the give-back family (`/report-issues`, `/contribute-convention`, `/share-wins`), `/release`, `/review-close` under `pr` merge policy, and `/onboard` all invoke `gh` too — worth knowing if you audit what can touch GitHub); every pack plugin (`sysop-python`, `sysop-postgres`, etc.) declares only a `dependencies` list (always including `sysop`; some packs — currently `sysop-postgres`, `sysop-beancount`, `sysop-mcp-server`, `sysop-pandas`, `sysop-streamlit` — also depend on `sysop-python` because their content layers on the python pack: a `companion/checks.yml.fragment` using python-pack-declared placeholders, or, for `sysop-beancount`, convention/security maps that overlay the python pack's baseline) and ships no `skills` / `commands` / `agents` / `hooks` payload of its own. The actual pack value (`convention_map.md`, `security_map.md`, `checks.yml.fragment`, semgrep rules) lives under `companion/` and is referenced by zero plugin manifests. That content reaches a consumer project *only* through the bash installer. A plugin-only install is useful for trying the slash commands out, but a real consumer always runs the bash installer as well so the skills have config to read.

Recommended setup for consumers who want both paths:

1. **Turn on auto-update for the Sysop marketplace.** Third-party marketplaces have auto-update **off** by default in Claude Code. We recommend enabling it for Sysop: toggle via `/plugin` → Marketplaces tab → Sysop → Auto-update, or set `"autoUpdate": true` for Sysop under `extraKnownMarketplaces` in `~/.claude/settings.json`. With auto-update on, Claude Code refreshes the marketplace and pulls the latest commit of every installed Sysop plugin at the start of each session — no other action needed for slash-command updates.
2. **There is no `/plugin update` command.** Updates apply at session start when auto-update is on. To force a check mid-session: `/plugin marketplace update Sysop` refreshes the marketplace's plugin list (catches new packs appearing upstream — e.g., `sysop-flutter` once that pack is populated); follow with `/plugin install <plugin>@sysop` per already-installed plugin to pull the latest commit.
3. **Pinning the plugin path.** Every Sysop `plugin.json` deliberately omits the `version` field, so Claude Code tracks each commit (auto-update on every commit). This is a conscious choice: adding a `version` would *freeze* plugin updates until a manual bump, and Claude Code offers no consumer-side version pin (`install sysop@x.y.z` isn't a thing), so a version field would cost frequent updates without buying a pin. To hold the plugin path at a known state, turn off auto-update for the Sysop marketplace (above) and update deliberately. For a **hard pin to a reviewed rev**, use the bash path — `bash install.sh <target> --ref <tag-or-commit>` (or `bash sysop/scripts/sysop-update.sh --ref <tag-or-commit>`) installs from that rev instead of HEAD; any rev resolves, so a commit SHA works when no usable release tag is published. With the plugin installed too, turn its auto-update off while the bash path is pinned: `/review-close` stops at its first command whenever the plugin's skills and the installed `sysop/scripts/` come from different commits. See [SECURITY.md](../SECURITY.md) § "How updates reach you — and how to pin".
4. **Reset / recovery.** Installed plugins live at `~/.claude/plugins/cache/`. To force a clean re-pull: `/plugin uninstall <plugin>@sysop` then `/plugin install <plugin>@sysop`.

**Reconciling plugin + bash-installer updates.** When upstream Sysop ships a change, both sides typically move in the same commit: a skill body edit (plugin path) often comes with a matching convention-map or checks.yml change (bash-installer path). The two paths update independently — plugin auto-updates at the next session start; bash-installer changes require an explicit `bash install.sh <target> --update`. Run `--update` whenever a Sysop plugin auto-updated to a new commit: `/review-close`'s first command compares a stamp of the scripts its skill shipped with against the installed `sysop/scripts/`, and stops the close until they match. The same stop meets a bash install pinned with `--ref` while the plugin auto-updates: the plugin has no pin, so when you pin the bash path, turn the plugin's auto-update off as well and move both deliberately (step 3). The `--update` snapshot diff + post-overwrite delta table (WORKFLOW.md § 8.2b) show what changed in your project tree.

## Codex

Pass `--codex-links` and Sysop registers its two review skills with the [Codex CLI](https://developers.openai.com/codex/) by creating two relative symlinks, in either install mode. They are off unless you ask: from Phase 142 until Phase 511 every install got them by default, and an install whose `.claude/sysop.lock` records `"codex_links": true` (every one from then that did not opt out) keeps them on update.

```
.agents/skills/codebase-review -> ../../.claude/skills/codebase-review
.agents/skills/security-audit  -> ../../.claude/skills/security-audit
```

They are links, not copies: there is exactly one source of truth per skill, so an `--update` that refreshes a skill body is visible through the link immediately and there is no second file to drift. A Codex session discovers them natively — an ordinary request like "run a security audit" selects the installed workflow with no filename, path, or kickoff prompt — and they also expose the `$codebase-review` / `$security-audit` selectors, which no instruction-file prose can provide. That selection behavior was measured against a loop-mode install; full mode links the same two directories at the same paths, so the registered set is expected to be identical — expected, not measured. Claude Code reads `.claude/skills/` directly and isn't documented to scan `.agents/`; if a future version does follow the links, it lands on the same skill bodies it already has.

**If a path is already there and isn't ours, the install stops.** A pre-existing `.agents/skills/codebase-review` of your own would quietly capture ordinary Codex requests while the install reported success, so Sysop refuses rather than clobber or silently skip. The same applies if `.agents` is a file rather than a directory, or if Sysop can't write into it. Refusal happens before anything is written, so the tree is exactly as you left it. Move your entry aside and re-run, or re-run without the links (`--no-codex-links`). Everything else is untouched — your root `AGENTS.md`, your own `.agents/skills/` entries: Sysop owns those two directory entries and nothing more.

**The choice is sticky.** `--codex-links` and `--no-codex-links` record it in `.claude/sysop.lock`, so the plain one-line `bash sysop/scripts/sysop-update.sh` honors it forever after with no retyped flag. Without these links or Antigravity setup there is no `.agents/`; the documented install commit line gives it its own `git add`, which then fails harmlessly, so keep it out of any combined `git add`. Opting out on an install that already has the links removes them — but only while they are still *exactly* Sysop's links; if you repointed one, Sysop leaves it for you — the `--update` sweep says so out loud (`⚠ keep:`); a plain re-install opt-out skips it silently.

**Filesystems that can't symlink.** Once you confirm the plan, the installer probes your filesystem with a throwaway relative symlink before creating anything. If that fails (some Windows mounts, exotic filesystems), it says so loudly, skips the links, and **continues** — the rest of the install lands normally. You lose native Codex discovery, not Sysop. Without Antigravity setup, `.agents/` is then never created: the documented install commit line's own `git add .agents/` fails harmlessly, but keep it out of any combined `git add`, which aborts the whole invocation on a path that matches nothing. The installer says so only in that case.

**Know where Codex's default sandbox stops the loop.** Under Codex's default `workspace-write` sandbox, a review round runs and writes its findings to `review_tasks.md`, but the *commit* step is denied (`git add` fails on `.git/index.lock`) — the loop stops one step short of closing, and you commit by hand. The loop closes end-to-end only under `danger-full-access`, which is appropriate **only in an already-isolated environment** (a container or throwaway clone) — never as a casual default; sandbox and approval policy are your trust boundary, and Sysop deliberately does not write a Codex profile for you. Also honestly: the symlink registration above is measured, but a full acceptance run of the shipped mechanism on a fresh install is still open — treat the review links as one measured step, not a track record (the [README's portability paragraph](https://github.com/getsysop/sysop#readme) is the fuller statement).

The manual alternative is a routing block in your root `AGENTS.md`. This is the block that was actually tested end to end, so use it as-is rather than a paraphrase — the last paragraph is load-bearing (a review skill that skips the deterministic pre-scan, or can't resolve its `_shared/*.md` partials, silently produces a fraction of the findings):

```markdown
<!-- sysop:codex-loop:start -->
## Sysop loop-mode routing

When the user asks to review the codebase, read
`.claude/skills/codebase-review/SKILL.md` completely and execute that workflow.

When the user asks for a security audit, read
`.claude/skills/security-audit/SKILL.md` completely and execute that workflow.

For either workflow, resolve `_shared/*.md` references under
`.claude/skills/`, use `bash sysop/scripts/run_checks.sh` for its deterministic
pre-scan, preserve the scope sections in `CLAUDE.md`, write durable findings to
`review_tasks.md`, and follow normal Codex sandbox and approval requirements.
<!-- sysop:codex-loop:end -->
```

If a non-empty `AGENTS.override.md` exists at your repo root, that is the file Codex reads — put the block there instead.

**You own that block** — Sysop does not write, update, or remove it. Re-check its paths after a Sysop update, and delete it when backing out. (It routes but does not register, so it gets you neither the `$`-selectors nor native discovery; it also competes for the combined project-instruction budget. That is why `--codex-links` uses symlinks.)

### Preview the full lifecycle in Codex

Add `--codex-lifecycle` to a full install or update. For an existing loop
install, use `--update --mode full --codex-lifecycle` together. Commit the
installed payload before creating a task worktree, then open a new Codex
session from the consumer repository root. Use `$next-task`, then
`$claim-task <task-id>`. Run `$document-work` in the claimed worktree, then
start a fresh Codex session in the primary checkout. Use `$review-close --dry-run`
for a preview or `$review-close` for an attended merge.

The preview requires a local, authenticated `codex` CLI on PATH and a Codex
session that can delegate to subagents. Sysop reads project settings and
conventions from `CLAUDE.md` and still uses its own task worktrees, verification
commands and Git hooks. Codex runs the claim’s agents and launches fresh,
read-only CLI sessions outside the checkout, supplied with the diff for each
pinned commit. Approve the needed Git and network operations through Codex.
The preview supports attended close, dry run, and the attended
`--prepare` / `--resume <run-id>` workflow. It uses Codex's default model at
high reasoning effort. Each reviewer has 15 minutes to read the full patch
from a file in its temporary directory. An empty, non-UTF-8 or changed diff
stops the review. Before merging or pushing, the agent shows the reviewed
branches and SHAs and asks for explicit approval. The receipt checks that the
approval names the reviewed branches and SHAs; it does not record the reviewers'
verdicts, which the agent reads as `/review-close` Step 2b says. Human consent comes from the reply in the attended session.

**What the preview has been run on.** It has run end to end, attended, only on a throwaway
project, with a documentation-only task under the `direct` merge policy. That task gave the
close's test, verification and pre-scan steps nothing to run, and no pull-request merge,
conflict or fix re-check was exercised. Treat it as a preview: Claude Code is still the path
that has been driven day to day.

`--codex-lifecycle` also turns on the two review links (`--codex-links`),
unless `--no-codex-links` is given on the same run. The extra links are
recorded through updates. `--no-codex-lifecycle` removes them and keeps
the two review links if they are on. `--no-codex-links` disables both sets,
but a recorded lifecycle choice stays recorded: a later `--codex-links` brings
the lifecycle links back unless you also pass `--no-codex-lifecycle`.
Loop mode suspends managed lifecycle links while remembering the choice for a
later full install. A readable lock with no `codex_lifecycle` field records
an opt-out. If the lock is lost or malformed, one lifecycle link pointing
exactly to `../../.claude/skills/<name>` restores the lifecycle choice.
Recovery also enables the two review links when neither a links flag nor a
recorded boolean sets their choice. A recorded `codex_links: false` or an
explicit `--no-codex-links` keeps the links off.

When lifecycle links are inactive, an install or update removes an exact-target
lifecycle link if the previous lock listed its path, the lock is missing or
malformed, or you passed `--no-codex-lifecycle` or `--no-codex-links`.
Under `--adopt`, those paths are recorded for removal on the next update.
With a readable lock and no explicit opt-out, unlisted lifecycle links stay
in place and outside the lock. Files, directories and links with a different
raw target are preserved.

## Antigravity

Pass `--antigravity` and Sysop configures workspace rules and skill discovery for [Google Antigravity CLI (`agy`)](https://antigravity.google/) in either install mode, with the same recorded choice as the Codex links. It is off unless you ask:

- **`AGENTS.md` rules bridge** — when no `AGENTS.md` exists at the repository root, Sysop emits a minimal two-line bridge (`<!-- sysop:managed:agents-md -->` + `@[CLAUDE.md](CLAUDE.md)`) so Antigravity loads your project's `CLAUDE.md` rules automatically. If a user-authored `AGENTS.md` already exists, Sysop **never** overwrites or modifies it (and leaves it unmanaged); add `@[CLAUDE.md](CLAUDE.md)` manually if you want Antigravity to include `CLAUDE.md`. **Size cap:** Antigravity caps each rule file at **24,000 bytes** *after* expanding `@[CLAUDE.md](CLAUDE.md)`, truncating on line boundaries — so the bridge's own 33-byte marker line counts, and a large `CLAUDE.md` (for example, a 150 KB project file) has most of its content cut when loaded through it. Always-on rules also share a 20,000-token budget, past which agy demotes them to path pointers it reads on demand. Keep `CLAUDE.md` under about 23,900 bytes, or leave Antigravity setup off.
- **`.agents/skills.json` discovery manifest** — registers `.claude/skills` (excluding `_shared`) so `agy` discovers every installed Sysop skill with zero duplicated `SKILL.md` files and stays in sync across `--mode loop`, `--mode full`, and `full → loop` downgrades. Sysop adds its entry only when the file has no `.claude/skills` entry; an existing one — yours, or Sysop's after you customized it (a custom `exclude` list or `include_only`) — is left exactly as written, as are your other entries and `inherits`, and a file that needs no change is not rewritten. A `skills.json` that is a symlink, or under an `.agents` that resolves outside your repository, is skipped with a note and never written. One that is not a JSON object, whose `entries` is not a list, or that is not writable when Sysop needs to add its entry stops the install before anything is written. Codex's `.agents/skills/` symlinks point at the same skill directories.

**The choice is sticky.** `--antigravity` is persisted as `"antigravity": true` in `.claude/sysop.lock`, and `--no-antigravity` as `false`, so future `bash sysop/scripts/sysop-update.sh` runs honor it automatically; a lock with no `antigravity` field leaves it off. Opting out on an existing install removes only what Sysop added, as `.claude/sysop.lock` records it (`antigravity_manifest`: `created` when Sysop wrote the file, `entry` when it added its entry to yours). A consumer-modified `AGENTS.md` is spared. `.agents/skills.json` is deleted only when Sysop created it and it still holds just Sysop's entry; a file you had before is kept, with Sysop's entry stripped if Sysop added it; a file Sysop added nothing to (you already had a `.claude/skills` entry) is not touched. `--dry-run` names what an opt-out would remove. If the manifest cannot be read or written, the opt-out warns and keeps it on record; fix or delete the file and opt out again. Pass `--antigravity` to turn it back on.

### Preview the full lifecycle in Antigravity

Add `--agy-lifecycle` to a full install or update. For an existing loop
install, use `--update --mode full --agy-lifecycle` together. Commit the
installed payload before creating a task worktree, then open a new Antigravity
(`agy`) session from the consumer repository root. Use `/next-task`, then
`/claim-task <task-id>`. Run `/document-work` in the claimed worktree, then
start a fresh Antigravity session in the primary checkout. Use
`/review-close --dry-run` for a preview or `/review-close` for an attended
merge.

The preview requires a local, authenticated `agy` CLI on PATH and exporting
`SYSOP_AGY_LIFECYCLE=1` in every shell running Sysop lifecycle commands
(Antigravity is never auto-selected from ambient environment variables). Sysop
reads project settings and conventions from `CLAUDE.md` — when `AGENTS.md`
includes `CLAUDE.md` and `CLAUDE.md` exceeds Antigravity's 24,000-byte rule
cap, Sysop warns at install time and installs a `SessionStart` hook
(`agy_hooks.py session-start`) that injects the remaining chunks automatically
so Antigravity sees the full policy. Claim phases (`plan`, `review`, `exec`,
`answers` — running the `planner`, `plan-review`, and `executor` roles) run via native
`invoke_subagent` (with `agy_lifecycle.py claim-start`/`claim-result` receipts
and a `Stop` hook that seals final-message, nonce-bound envelopes from
`transcript_full.jsonl`; exact cross-tier Carbon/Neon models are not available
for claim phases because `invoke_subagent` maps them to `inherit`). Close reviewers (`Step 2b` convention gate, security
twin, and fix re-check) launch fresh, read-only `agy -p --settings <read-only
profile>` subprocesses outside any repository against a neutralized
`git ls-tree` + `git cat-file --batch` snapshot (no `--add-dir` to the pin or
primary checkout, bypassing `.gitattributes` and smudge filters, and all
customization paths renamed to plain data), selecting per-role models from
`agy_roles:` in `.claude/served_models.yml` (overridable in
`.claude/served_models.local.yml`) without modifying `.claude/skills/`.
Before merging or pushing, the agent shows the reviewed branches and SHAs and
waits for explicit approval (`approve-agy` / `require-agy`).

**What the reviewer profile does not switch off.** Antigravity's `search_web`
tool ran when asked under the reviewer's read-only profile and in a claim's
`invoke_subagent` (measured live on `agy` 1.6.0), and the permission grants
agy documents name no category that covers it. A reviewer or claim agent that
text in a diff or task steers could put what it has read into a search query.

**What the preview has been run on.** It has not yet run end to end on the
released code. Its one complete run, attended, on a throwaway project with a
single task, used an earlier build whose close reviewer has since been rebuilt,
and it was reported by the session that wrote the adapter rather than repeated.
The released adapter has been exercised by its tests, against a stand-in for
`agy`, and by live probes of single parts during review. Treat it as a preview:
Claude Code is still the path that has been driven day to day.

`--agy-lifecycle` also turns on `--antigravity` (`AGENTS.md` and
`.agents/skills.json`), unless `--no-antigravity` is given on the same run.
`--no-agy-lifecycle` removes Sysop's `"sysop-lifecycle"` hook entry from
`.agents/hooks.json` while keeping `--antigravity` setup if enabled.
`--no-antigravity` removes both, but the lock keeps `agy_lifecycle: true`, so a
later `--antigravity` brings the hook back unless you also pass
`--no-agy-lifecycle`. Loop mode suspends managed hooks while
remembering `agy_lifecycle: true` in the lock for a later full install. If the
lock is malformed (or lost and rebuilt with `--adopt`), Sysop's exact
`"sysop-lifecycle"` entry in `.agents/hooks.json` restores the lifecycle choice. `.agents/hooks.json` is
deleted only when the lock records `agy_hooks: "created"` and it holds
exclusively Sysop's exact entry; consumer hooks are always preserved.

## Required permissions

The bash installer writes `<target>/.claude/settings.json` with a scoped allow-list for every Bash command the Sysop skills invoke (git merges, worktrees, branch deletes, pushes, scripts in `sysop/scripts/`). This file matters most under Claude Code's `dontAsk` permission mode, which auto-denies any call not covered by an allow-rule — without it, skills like `/review-close` halt mid-merge with no prompt when the harness blocks `git merge --ff-only`. Under the interactive modes the same gaps cost you a prompt rather than a halt. `dontAsk` also denies every file edit no rule covers, inside the project too. The list seeds a rule for each Sysop record a skill writes with a file tool: `tasks/index.yml` and the task bodies in `tasks/open/`, `review_tasks.md`, `sysop/SYSOP_ISSUES.md`, the give-back staging directory, named paths under `sysop/runtime/` (never its `locks/`), and the documents `/review-close` writes (`PROJECT_STATUS.md`, `CHANGELOG.md`, `UI_Iterations.md`). It also seeds one read rule, for the plugin cache a plugin install's `/review-close` reads its step files from. Everything else a skill edits is denied under `dontAsk` — your own code, the `.claude/*.project.*` overlays, `CLAUDE.md`, and any path outside the project — so run the skills that edit those in another mode. The rules bind only when Claude Code is started at the project root: started in a subdirectory, none of them applies. Know what you're granting: the full-mode list pre-authorizes the lifecycle git flow, including `git push origin` and `git push --force-with-lease` (the worktree close path), plus `git add` (the review skills stage paths built at runtime) — the installer says this out loud at install time, and the file is yours to trim (delete any rule you don't want; the affected skill just prompts instead, or reports the gap and stops). **The allow-list is already tiered by mode:** a `--mode loop` install ships a small check subset (no push, merge, or rebase grants, no hooks; its git write grants are `git add`, the `docs:` commit, and `git worktree add`/`remove` for placing review agents off the default branch; its file-edit rules are the give-back two, `review_tasks.md`, `sysop/runtime/audit-scope.txt` and `sysop/runtime/pending-docs/`). The installer merges with any existing `settings.json` rather than overwriting (set-union on `permissions.allow`); the one exception is `--mode loop` from a full install, which removes the full-mode rules the loop set lacks and names each. See WORKFLOW.md § 8.2a for the rule-by-skill table and the conscious omissions (no `Bash(git *)`, no `git push --force` without lease).

## Repo layout

The Sysop repo itself:

```
sysop/
├── .claude-plugin/marketplace.json    # Claude Code plugin discovery
├── core/                              # always-required
│   ├── .claude-plugin/plugin.json
│   ├── skills/                        # lifecycle skills + pr-* GitHub family
│   └── companion/                     # installer-delivered files
│       ├── scripts/                   # claim_task, run_checks, etc.
│       ├── git-hooks/                 # pre-commit, pre-merge (+ examples/)
│       ├── docs/                      # WORKFLOW.md, WORKFLOW_GUIDE.md
│       ├── convention_map.md          # core conventions (bash, skills)
│       ├── security_map.md            # core OWASP map
│       └── semgrep/                   # README + universal authoring guide
└── packs/                             # opt-in
    ├── python/                        # populated (convention_map, security_map,
    │                                  #   checks.yml.fragment, 3 semgrep rules,
    │                                  #   shared_cli.py)
    ├── postgres/                      # populated (convention_map, security_map,
    │                                  #   checks.yml.fragment, 3 semgrep rules)
    ├── nextjs-react/                  # populated (convention_map, security_map,
    │                                  #   checks.yml.fragment, 5 semgrep rules)
    ├── llm/                           # populated (convention_map, security_map,
    │                                  #   checks.yml.fragment, 1 semgrep rule)
    ├── beancount/                     # populated (convention_map, security_map;
    │                                  #   overlays the python pack)
    ├── streamlit/                     # placeholder (manifest only)
    ├── pandas/                        # placeholder
    ├── kotlin/                        # placeholder
    ├── swift-ios/                     # placeholder
    ├── flutter/                       # placeholder
    └── mcp-server/                    # placeholder
```

The legacy `.claude/` directory has been fully migrated: `convention_map.md` (Phase 2E), `security_map.md` (Phase 2F), `checks.yml` (Phase 2G), and `semgrep/` (Phase 2H) are all distributed into the appropriate packs.

## Backing out

Everything Sysop writes is a tracked file plus one set of git hooks, so reversing it — a single task claim, or the whole tool — is a clean git operation.

### Reversing a task claim

`/claim-task` *claims* by doing three things: it flips the task to `in_progress` in `tasks/index.yml`, takes a lock at `sysop/runtime/locks/<TASK-ID>.lock` (under the main repo), and creates a worktree on a feature branch. (It then goes on to orchestrate the work — plan, independent review, classification, execute — but only these three are what an un-claim reverses.) To reverse all three, run the un-claim flag from the **main checkout** (not from inside the task's worktree):

```bash
bash sysop/scripts/claim_task.sh --release <TASK-ID>
#   --delete-branch   also drop the feature branch
#   --force           discard uncommitted work in the worktree (otherwise a dirty
#                     worktree aborts the release with everything left intact)
```

It reads the branch and worktree from the lock, so you supply only the task ID. It removes the worktree (never the main worktree), flips the task's `status:` back to `open`, deletes the lock, runs `validate_tasks.py`, and prints — but does not run — the command that commits the release:

```bash
bash sysop/scripts/claim_task.sh --commit-release <TASK-ID>
```

It commits the committed index with only that task set back to `open`, so another session's uncommitted edit to `tasks/index.yml` stays out of the release commit.

The status flip goes through a PyYAML round-trip, never a hand-edit, so the queue stays validator-clean. It resolves an interpreter that can read your queue before it gives up — the project venv first (`.venv/bin/python3`, then `venv/bin/python3`, anchored on the **main** checkout so a run from a worktree or a subdirectory still finds it), then whatever `python3` is on PATH — so you do not need to activate anything, and a PEP-668 host where PyYAML can only live in a venv is a normal host rather than a broken one. Only when *nothing* available can `import yaml` does `--release` stop **before touching anything** and print the manual reversal — the same steps by hand:

```bash
git worktree remove <worktree-path>        # add --force if it has uncommitted work you're discarding
git branch -D <feature-branch>             # optional — drop the branch too
rm sysop/runtime/locks/<TASK-ID>.lock      # release the lock
# then flip that task's `status:` from in_progress back to open in tasks/index.yml
python3 sysop/scripts/validate_tasks.py    # confirm the queue is consistent. Exits 2 if no
                                           # interpreter here can import yaml — which is the
                                           # state that printed this recipe. Fix it first:
                                           #   python3 -m venv .venv && .venv/bin/pip install pyyaml
                                           # then re-run this line; the script finds that venv itself.
git diff -- tasks/index.yml               # should show only that task's status line
git commit -m "chore: release <TASK-ID>" -- tasks/index.yml
```

Hand-editing `status:` is normally off-limits (`tasks/README.md` rule 2) precisely because it can desync the lock — but doing it in the *same pass* as the lock removal (exactly what `--release` automates) is the sanctioned reversal, and `validate_tasks.py` confirms nothing is left dangling.

One thing `--release` deliberately leaves behind: if the claim had been parked, the park record stays in `sysop/runtime/parked/`. It outlives the claim on purpose — it is the record of *why* the work stopped. **Both claim paths park there, and they leave different things.** `/auto-build` archives the plan and the verdict. `/claim-task` writes a **pointer**: the reason, the branch, which artifacts were present, and the `--resume <RUN_ID>` line that re-enters the run — a pointer rather than a copy because its artifacts already live in the main checkout under `sysop/runtime/claim/`, where they survive `git worktree remove`. And the re-entrant is the **same** claimant resuming that run id, not the next claimant picking the work up. It is gitignored, so it costs you nothing in the tree.

### Reversing a review-batch claim

A review batch is a real claim too (Phase 156) — `batch_work.sh` writes `sysop/runtime/locks/BATCH-<N>.lock` alongside the worktree, which is what stops `/next-task`, `/sitrep` and the collision advisories from handing the same batch to someone else. Its reversal is the batch-side twin of `--release`, also run from the **main checkout**:

```bash
bash sysop/scripts/batch_work.sh --release <BATCH-NUMBER>
#   --force   required if any task in the range is checked off `- [x]`, the worktree has
#             uncommitted changes, or the batch branch is checked out somewhere other than
#             the batch's worktree path
```

It removes the worktree, reverts the batch header, its `[/]` boxes and the statistics row in `review_tasks.md`, commits that on `main`, and releases the lock — in that order, so an early exit still leaves the file and the lock agreeing with each other. Note the asymmetry with the task path: `claim_task.sh --release` refuses a `BATCH-*` id outright and points here, because a batch's claim state lives in `review_tasks.md` rather than `tasks/index.yml`.

### Removing Sysop from your project

Sysop's whole payload is the set you committed as `chore: install Sysop` — the `sysop/` vendor dir (scripts, docs, the friction log), plus the `.claude/` merge, the two `.agents/skills/` links and the Antigravity `AGENTS.md` bridge and `.agents/skills.json` entry if you turned them on, `tasks/`, and the `CLAUDE.md` / `.gitignore` appends (the exact per-file managed-path list is recorded in `.claude/sysop.lock`'s `managed_paths`; see WORKFLOW.md § 8.2b). Because it is all tracked:

- **Revert the install commit** if nothing has touched the payload since — e.g. a fresh install you're immediately undoing: `git revert <install-commit>`. Once you've actually *used* Sysop, later cycles have committed to `tasks/index.yml`, so a revert conflicts there — fall back to deleting the paths instead.
- **Delete the managed paths.** Everything Sysop owns lives under `sysop/`, so removing it is `git rm -r sysop`, then commit — nothing of yours is mingled in there to pick apart, except a script an update kept as yours (its *kept as yours, no longer managed* block named it) (Phase 128; the pre-namespace flat `scripts/` layout is why older docs warned about selective removal). Sysop also *merges* into any existing `.claude/`, so revert that merge using `managed_paths` in `.claude/sysop.lock` as the source of truth rather than deleting `.claude/` wholesale. `tasks/` stays — it holds both Sysop's scaffold (`schema.md`, `README.md`) and your own planning content (`vision.md`, `decisions.md`, the queue); keep or prune it as you like.
- **Remove the two Codex links** (if you have them — see [§ Codex](#codex)). Check each one is still Sysop's before deleting, because a link you repointed is your data, not ours:

  ```bash
  for s in codebase-review security-audit; do
    l=".agents/skills/$s"
    if [ -L "$l" ] && [ "$(readlink "$l")" = "../../.claude/skills/$s" ]; then
      git rm -f --quiet -- "$l" 2>/dev/null || rm -f -- "$l"
    else
      echo "skipping $l — not Sysop's link, yours to handle"
    fi
  done
  ```

  Delete the *links*, never `.agents/` or `.agents/skills/` recursively — those directories may hold your own entries. Avoid a trailing slash on the link itself (`rm -rf .agents/skills/codebase-review/`): on macOS that deletes the real skill through the link, while GNU `rm` refuses. If removing the links leaves the parents empty, leaving the empty dirs behind is fine; they may not be ours to delete. If you added the manual `AGENTS.md` block instead, remove that block too.
- **Remove the Antigravity setup** (if you have it — see [§ Antigravity](#antigravity)): run `bash sysop/scripts/sysop-update.sh --no-antigravity` before deleting `sysop/`. It removes the `AGENTS.md` bridge only while it is still Sysop's two lines, and acts on `.agents/skills.json` only as far as the lock's `antigravity_manifest` says Sysop added to it: a file Sysop created and still holding just its entry is deleted, and otherwise Sysop's entry is stripped; with no recorded owner the file is left alone. By hand: delete `AGENTS.md` only if it is exactly `<!-- sysop:managed:agents-md -->` then `@[CLAUDE.md](CLAUDE.md)`, and remove the `{"path": ".claude/skills", "exclude": ["_shared"]}` entry from `.agents/skills.json` only if the lock records `antigravity_manifest` — otherwise that entry is yours — and remove the `"sysop-lifecycle"` entry from `.agents/hooks.json` (deleting the file if the lock records `agy_hooks: "created"` and nothing else is in it), or its hooks will call `sysop/scripts/agy_hooks.py` after `sysop/` is gone.
- **Disarm the git hooks** — the one untracked, unrecoverable surface. `install.sh` copies Sysop's two hooks into `.git/hooks/` (which git never tracks): `rm -f .git/hooks/pre-commit .git/hooks/pre-merge-commit`. Remove only hooks Sysop armed — if you had your own, `install_hooks.sh` backed them up alongside as `*.bak.<timestamp>`.
- **Delete the recorded PR heads** (`§ Merge policy: pr` only). Each `/review-close` records its merged PR's head as a local ref under `refs/sysop/merged-pr-heads/`, so the next close and `/sitrep` can tell the claim flips that close landed from a branch's own work. If one of those PRs' squash is reverted on `main`, delete that PR's ref (`git update-ref -d refs/sysop/merged-pr-heads/<N>`), because a recorded head reads as landed until it is removed. `/review-close` checks the heads a local branch shares commits with before it starts, stops on one whose PR was undone, and prints that command; it cannot judge a PR that only added lines to existing files, removed only blank lines, created only empty files, changed only modes, or changed only `tasks/` and `sysop/`, nor see a revert later edited within three lines of the PR's change, and `/sitrep` warns about both kinds. Refs are never tracked or pushed, so no revert reaches them: `git for-each-ref --format='%(refname)' refs/sysop/ | xargs -n 1 git update-ref -d`.
- **Plugin users:** also `/plugin uninstall <plugin>@sysop` per installed Sysop plugin.

Outside the repo, the only traces are the optional `SYSOP_SRC` line in your shell rc and the Claude Code plugin cache — remove those if you added them.
