# Changelog

What each published snapshot of Sysop changed, newest first. The public repository advances in
squash snapshots rather than granular commits (README § Provenance), so this file is the readable
record of a snapshot: user-facing changes only — behaviour a consumer sees, a page a reader uses,
a check that now runs. Each entry is dated by the snapshot's publication and names the span of
private development phases it carries. The per-phase journal those phases were recorded in is the
maintainer's working record and is not in the public tree.

## 2026-12-26 — v0.2.13, private phases 561–570

- **`v0.2.13`.** This snapshot is tagged `v0.2.13`, with a GitHub Release carrying this entry.
  The next two bullets are what to do; the rest are what changed. `--ref` pins to it as it does to
  the earlier tags, once the tag is fetched into your clone.
- **Read this first: run `install.sh --update` together with the plugin update.** With only one of
  the two updated, `/review-close` stops at its first command, before anything changes, and names
  the fix. An update from `v0.2.12` exits 0, leaves every script equal to this release's, and adds
  no Antigravity file and no Codex link you did not ask for (measured on a scratch install).
- **Then check these. Each has its own entry below.**
  - **`/review-close` under `pr` merge policy needs `gh` 2.50 or later.** Ubuntu 24.04 packages an
    older one.
  - **Expect more review at your next close.** Every project's next close re-runs its Step 2b
    reviews once.
  - **Expect your pre-commit hook to run more than once per task.** The executors now commit before
    their checks and amend that commit afterwards.
  - **If you keep your own copy of `/review-close`, make it again from this release's skill.** An
    older copy stops at its first command against these scripts.
- **The new executor steps were run before this release.** Three headless runs of `/claim-task`'s
  executor prompt on Sonnet 5.6, each on a small scratch project, followed them: one with nothing wrong, one with a
  check that ran out of time, and one with a test that already failed. `/auto-build`'s executor, a review
  batch, a resumed run and a `BLOCKED` one were not tried.
- **`/claim-task` and `/auto-build` say when a check was killed, and when nobody said.** A check that
  ran out of time measured nothing, but that was reported only in the executor's prose, so a
  forgotten line read as a clean run. The executor's result now has an `UNMEASURED:` line, and the
  report prints what it names, or `not reported` when neither the line nor the message says. The automatic step to
  `/document-work` still goes ahead, because `/review-close` runs your checks again on the merged tree
  and stops on a kill it cannot settle by running the check again or in parts. A script changed, so run `install.sh --update`; until then the line is read
  from the executor's message.
- **A check that already failed before the branch is fixed or filed, not blamed on the branch.** The
  executor must first show the same failure where the branch began. It then fixes it, or files a task
  holding the evidence and finishes. A filed one is still red at `/review-close`. Under the `pr` merge policy
  that can ask you about failing tests the command names; anything else, such as a lint finding, stops the close until
  it is fixed, and so do `direct` and a run with nobody to answer.
- **`/claim-task` says when an executor may stop on a question, and what a review batch records.** A
  batch has no task file, so its test decision and extra fixes go in the commit message, and the
  check that reads them from a task file is skipped for it.
- **`/document-work`'s follow-up check is a script, so an agent no longer retypes it.** Step 3b stops when the
  pending doc names a task that was never filed. It was a 137-line program in the skill's text, and in one project's
  transcripts 13 sessions had run a shorter one they wrote themselves: six stopped first on a
  missing PyYAML, and eight had no exit that could block. The step now runs `follow_up_check.py`, and Step 2's trailer probe
  is `trailer_probe.py`. What they check has not changed; the step now also says to correct a misspelt ID. Two scripts and two permission rules are new, so run
  `install.sh --update` with the plugin update; without it `/document-work` stops and says so.
- **A manual check or step still owed before the merge is asked about at the close.** When a task
  requires one and `/claim-task` or `/auto-build` leaves it undone, or its last run failed, the executor now
  writes it under `## Manual smoke required` in the task body, where `/review-close` finds it and asks
  you. Before, one could be left in a paragraph that no step reads, and the task was archived with it
  never raised. `/document-work` follows the same rule in its own doc. An unattended close parks on such a branch.
- **"I'll drive the smoke" runs the branch's own code.** The branch is not merged when `/review-close`
  asks, so a drive in the main checkout would test the default branch. The step now drives it in the
  branch's workspace, or in the main checkout once that holds the merge, and asks you again without the
  option when it cannot start there.
- **Each semgrep scan uses two threads, so gates that run at once stop starving one another.** semgrep starts a
  thread for most of the machine's cores, so side-by-side scans held one another up until rules ran out of
  time and their findings went missing. `run_checks.sh` said `degraded`, which does not block. A rule may
  now take 30 seconds on a file, not 5, as a backstop for slower machines. On a 14-core Mac, ten scans at once of
  one project went from 27–35 seconds with findings missing from every scan to 5 seconds with none missing.
  A scan running alone on a large repository is slower: 34 seconds in place of 25 on one of about 4,500 files.
  A script changed, so run `install.sh --update`.
- **`/review-close` merges its PR only after it has read the checks.** Under `pr` merge policy the
  close now reads how many checks passed, and which did not, in a call of its own before the merge.
  If checks are still running when a ten-minute wait is cut off, it waits once more, then stops with
  the PR open. If a check GitHub does not require has failed, it names the check and asks you
  whether to merge, unless GitHub would refuse the merge anyway; before, nothing told it to ask. With
  `--headless` it stops instead. This needs `gh` 2.50 or later: Ubuntu 24.04 packages an older one.
- **`/review-close` says what happens when a gate reviewer gives no usable verdict.** A reply that is
  neither approved nor blocked, or that reports the wrong commit, is now discarded and that reviewer runs
  once more. If the second is no better, the close asks you whether to hold the branch, waive the review
  or stop; a `--prepare`, `--unattended` or `--headless` run stops. Before, the step did not say what an
  attended close does. A verdict that names no commit counts for that close, is not reused, and is
  counted in the report.
- **`/review-close` checks which model wrote each gate review.** Claude Code can finish a review on
  another model when a safety classifier stops the first one, and the close used to take that
  verdict, and record a clean approval, as the gate's own. Step 2b now reads each reviewer's
  transcript. A review another model took over is void and runs once more; if that one is taken over
  too, the close asks you, or leaves the branch out of a `--prepare` run. If your `advisorModel`
  setting let a second model advise a review, the verdict still counts, and the report and the saved
  verdict name the advisor. When a transcript cannot be read, the verdict counts for that close and
  is not reused. Every project's next close re-runs its Step 2b reviews once. A script changed, so
  run `install.sh --update` with the plugin update.
- **Checks that read a branch's changed files now see an executor's work.** The executors in
  `/claim-task` and `/auto-build` ran the convention check and your `### Ratchet` commands before they
  had committed, and `git diff <base>...HEAD` reads commits only, so on a first run those checks passed
  over an empty list. They now commit first, with a `Checks-Pending:` line in the message, and amend that
  commit when the checks are done. A pre-commit hook therefore runs more than once. While a branch's last
  commit has the line, `/review-close` skips the branch and `/document-work` stops before it changes
  anything. Both say what clears it. Scripts changed, so run `install.sh --update` with the plugin update.
- **The security gate stays on the reasoning model, on a second measurement.** Eight closes the
  security twin had blocked were re-run on Sonnet 5.6, Opus 5.6 and Opus 5.5. Each raised 5 of the 8
  findings as a violation, and Sonnet needed 6 to take the seat. No role, model or effort changes.
  `docs/configuration.md` § Models has the measurement, and `check_skill_models.py --defaults` prints
  the new re-evaluation dates.

## 2026-12-23 — v0.2.12, private phases 517–560

- **`v0.2.12`.** This snapshot is tagged `v0.2.12`, with a GitHub Release carrying this entry.
  The next two bullets are what to do; the rest are what changed. `--ref` pins to it as it does to
  the earlier tags, once the tag is fetched into your clone.
- **Read this first: run `install.sh --update` together with the plugin update.** With only one of
  the two updated, `/review-close` stops at its first command, before anything changes, and names
  the fix. An update from `v0.2.11` exits 0, leaves every script equal to this release's, and adds
  no Antigravity file and no Codex link you did not ask for (measured on a scratch install).
- **Then check these. Each has its own entry below.**
  - **Breaking: `## Merge policy` in `CLAUDE.md` must be one word on its line.**
    `pr — main is protected` or `pr (squash)` now stops the close. Move the note to a later line.
  - **`/pr-dependabot` closes pip PRs only with `--close-pip`.** Pass it if another tool owns your
    Python pins.
  - **Expect more review at your next close.** Every project's next close re-runs its Step 2b
    reviews once. A project with a convention map and no `map:` program also gets a larger
    convention review from now on, because its map now reaches the reviewer.
  - **If you keep your own copy of `/review-close`, make it again from this release's skill.** The
    new `begin` line alone is not enough this time: a step file was added and several scripts take
    different arguments, so an older copy would pass `begin` and stop later in the close.
  - **If you run closes unattended on Opus 5.6, take this update.** A headless
    `/review-close --prepare` halted in 2 of 3 runs there; with this release, 3 of 3 finished.
- **The model table names the models that were tested.** The executor's line in
  `check_skill_models.py --defaults` said it "matched opus"; it now names the versions, and
  `docs/configuration.md` adds the one test run on Sonnet 5.6. No default changed.
- **`claim_task.sh` runs the Python you name in `SYSOP_PYTHON`, and no other.** The script looks
  for PyYAML in the checkout's own `.venv` first, so a trusted copy of it, run outside a sandbox
  over a checkout the sandboxed agent can write, still ran a file that agent could replace. Set
  `SYSOP_PYTHON` to an absolute path and only that interpreter runs, isolated (`-I`), so a module
  lying in the working directory is not imported either. Name a real interpreter outside the
  checkout, not a version manager's shim. A value it cannot use refuses every mode
  before anything is written. It does not cover the hooks and
  other programs git's configuration names, the Python `/claim-task` runs itself,
  or the checkout's `validate_tasks.py` that `--release` runs last. Unset, nothing changes. A
  script changed, so run `install.sh --update` with the plugin update.
- **`/review-close` stops before it deletes a pending doc whose entry was never written.** Step 4c
  checks its writes to `PROJECT_STATUS.md` and the changelog before it deletes the pending docs,
  and that check worked out how many entries to expect from the entries it found. A write that
  died first left the file unchanged, the check printed `RESULT: ok`, and the next step would have
  deleted the untracked doc, the only copy of the text. `close_check.py` now takes the routed docs by name and
  stops when `PROJECT_STATUS.md` did not gain the entries they owe, when it does not exist, or,
  on a close of more than 4 docs, when the changelog did not gain a bullet for each. The same
  entry written twice, or one with no text, stops it too. The
  permission rule is now `Bash(python3 sysop/scripts/close_check.py:*)`; `install.sh --update`
  adds it. A script and skill text changed together, so run it with the plugin update.
- **A task a close files keeps its place, and the index keeps its comments.** When the close
  filed a task and its entry was not the last one in `tasks/index.yml`, the commit rewrote the
  whole index with the entry at the end: the file's comments were lost, and the copy on disk
  then differed from the commit, which the close reads as another session's edit. The index is
  now committed as it was written, wherever the entry was put, unless another edit to it is
  waiting uncommitted; then the commit is still rebuilt, to leave that edit out.
- **An executor's check of its `## Test decision` shows the record.** `/claim-task` and
  `/auto-build` printed one line under the heading, which is a blank line in most task bodies,
  so an unfilled template looked the same as a record. They print two.
- **A headless `/review-close --prepare` no longer halts on a read the runner adds itself.** On
  Opus 5.6 the runner twice went looking for a branch's pending docs with a `find` into
  the branch worktree. The worktree is outside the project, `dontAsk` denied the call, and a
  headless prepare halts on any denial before Step 3b: 2 of 3 prepares halted on Opus 5.6 and 0
  of 3 on Opus 5.5. `close_run.py begin` now prints an `ON DISK <branch>:` line naming the
  pending docs and locks it found for each branch, the prepare records that line, looks in no
  branch's workspace for either, and names no workspace in a command or a file read of its
  own. A branch that is claimed and has no pending doc is reported at the end of the prepare, a
  night before Step 3b would skip it. With the change, 3 of 3 prepares finished on each model. Until you update,
  a night started with `--model opus` under `ANTHROPIC_DEFAULT_OPUS_MODEL=claude-opus-5-5` runs
  on Opus 5.5. A script changed, so
  run `install.sh --update` with the plugin update.
- **`/sitrep` routes on the tasks that are ready, not on every open one.** With no active work it
  counted every `status: open` task, so a queue of one to four tasks that all needed you, were on
  hold, or sat in another phase was sent to `/auto-build`, which then stopped with "No claimable tasks", and a
  project with hundreds of open tasks was sent to `/roadmap` while two were ready to build. It
  now counts what an unnamed `/auto-build` run could batch: 1 to 4 ready tasks go to
  `/auto-build`, more to `/roadmap`. With none ready it names the task that waits only on your
  step, with the `clear_user_action.py` command to run once it is done, and otherwise sends you
  to `/roadmap` with a count of what keeps the open tasks out; the report no longer ends by
  suggesting `/next-task` when nothing is ready. `--json`'s `open_roadmap_ids` still
  lists every open task. A script changed, so run `install.sh --update` with the plugin update.
- **`/pr-dependabot` closes pip PRs only with the new `--close-pip`, and reads a PR's ecosystem
  from its branch.** If another workflow owns your Python pins (pip-compile, say), pass
  `--close-pip` from now on: every pip PR then closes, as `deps` and `pip` ones did unasked. Without it, a pip patch or
  minor is left for you and a major is held. The skill used to assume pip-compile, and nothing in
  a repository's files shows that reliably. It also read any `chore(deps)` title as pip, though
  Dependabot's `include: scope` writes `deps` or `deps-dev` for every ecosystem, so an npm or
  GitHub Actions PR was planned as a pip close. Such a PR now gets its own ecosystem's rule: an
  npm patch or minor can merge on green CI. When the title's scope and the branch name different
  ecosystems (`chore(npm)` on a `bun` branch), it is left for you. And a held major no longer
  closes an open patch or minor of the same package as superseded, nor does a PR into another
  base branch or of an unrecognised ecosystem. Run `install.sh --update` before the next
  `--execute`: with the plugin update alone, the older script still closes pip PRs unasked.
- **`/auto-build`'s executor finds the task body it reads back.** Its check that the
  `## Test decision` was written joined the index's `open/<ID>.md` onto the worktree without
  `tasks/`, so it stopped with `no such file` on every body with the usual path.
- **Two hooks no longer follow an inherited `GIT_DIR` into another repository.** With `GIT_DIR`
  exported, as it is inside a git hook, the sub-agent envelope hook wrote its files, and deleted
  week-old diagnostics, in the repository that variable named; the permission-denied hook read
  its branch and `.venv` from there. Both now use the session's own directory. Scripts changed,
  so run `install.sh --update` with the plugin update.
- **`--update` keeps an edited script it does not install, and a script the last install did
  not list.** An update back to an older release (`--ref`), or a release that dropped a
  `sysop/scripts/` file, used to delete your edited copy with one `remove:` line. It now keeps
  it, out of the lock, with a `⚠ keep:` line that says it is yours and to `git rm` it if you do
  not want it; an unedited copy is still removed. And a `sysop/scripts/` file your last install
  did not list (such a kept copy, or your own file at a name Sysop later ships) is no longer
  overwritten when it differs from the update's copy: it is kept the same way, `/review-close`
  names it with a `KEPT:` line when a close begins, and `--accept-upstream <path>` takes Sysop's
  copy. Both are listed in a new *kept as yours, no
  longer managed* block. `--force` removes and overwrites as before, and a full → loop downgrade still
  removes an edited lifecycle script.
- **`--update` refuses `--accept-upstream` for a hook template, and shows a kept hook the
  whole `git-hooks/` change.** Naming `sysop/scripts/hooks/<file>` (either flag, or the old
  `scripts/hooks/<file>` during the namespace migration) now stops the run with exit 2 before
  anything is written: the copy it took was the skeleton, which replaced a populated hook and
  every check in it. A populated hook descends from `core/companion/git-hooks/examples/`, which
  the installer does not copy, so a kept hook is now read against the whole directory, examples
  included. When that directory changed since the old install, the hook's row says so and the
  summary prints one `git diff` to merge by hand. Before, only the skeleton was compared, and an
  examples-only fix was never shown. Each change is shown once, by the update that brings it,
  and nothing about a hook is stored in the lock. The fail-closed abort (no reachable ancestor,
  uncommitted edits) no longer offers `--accept-upstream`, which changes nothing there, and says
  what lets a re-run through: the stop's own pre-update snapshot has already committed the edits,
  so a re-run proceeds and overwrites, and the error names that commit to restore them from. A
  second `--update` before you commit shows a kept hook's change again. Run `install.sh --update` to get it; the plugin update brings
  only the reworded hook row in the shared promotion-write-target table.
- **A copy `/review-close` hands a reviewer by path ends on a short `END OF COPY` line.**
  The reviewer's `READ:` receipt quotes the copy's last line exactly, and a copy whose last
  convention ran to well over a thousand characters had reviewers shorten it with `...`, which
  voided correct verdicts at Step 2b and dropped an approved fix commit at the fix re-check. The
  conventions copy, the convention-map copy (the built-in cut, and a declared map program's copy,
  whose contract is unchanged) and a security copy handed by path now end on a blank line and
  `END OF COPY` with twelve hex digits of a digest of the copy's name and text, which differs per
  copy even when two copies hold the same text. The sizes the
  scripts print still count the sections alone, and the receipt is still an exact match. Scripts
  changed, so run `install.sh --update` with the plugin update, and every project's next close
  re-runs its Step 2b reviews once.
- **`/claim-task` and `/auto-build` executors run a flat `## Pre-merge verification` list.**
  WORKFLOW.md § 6.1 allows the section as a plain bullet list, and `/review-close` already read
  one as the `### Always` list, but both executors skipped the step when neither `### Always` nor
  `### Ratchet` was present, so a project with a flat list had nothing check the branch in its own
  worktree. They now run every bullet as the `### Always` list and skip only when the section is
  missing.
- **The unattended-close gate reads two include shapes it missed.** Claude Code imports an
  `@path` written straight after an include, as in `@[x](a.md)@docs/notes.md`, and the gate
  read that run as one token, so it never checked `docs/notes.md`. And Antigravity ends an
  include's line only at a newline, where the gate also broke lines at characters such as
  `\x1c` and U+2028 and refused the include as unparseable. Both are read now; a token with
  more than 64 glued `@`s is refused as over-limit.
- **An Antigravity or Codex close review refuses a close another harness began.**
  `agy_lifecycle.py review` and `codex_lifecycle.py review` now stop before the reviewer runs when
  the close's receipt was begun under another harness, and write no review row to it. The
  Antigravity review snapshot also stops refusing a tree that holds two Unicode spellings of one
  file name, such as its NFC and NFD forms (macOS opens both as one file): the second takes a `-2`
  suffix and is listed in `NEUTRALIZED_PATHS.txt`. The Antigravity preview notes now say that
  `search_web` ran for a reviewer and a claim agent, and that no permission agy documents covers it.
- **Clearing a hold asks whether the pending doc's summary is still true.** Work done off the
  branch while a doc is held, such as a production load, can make its `summary:` false, and the
  close copies that summary into the status file. `pending_doc_hold.py clear <ID>` now prints
  the hold and the summary and changes nothing; answer with `--summary-current` to keep the
  summary, or with `--summary -` and the new text on stdin to replace it. A task that still has
  `user_action` set is cleared with `clear_user_action.py` first.
- **The next `/review-close` finishes a `direct` close that stopped after merging.** When a close
  merged a branch into `main` and then stopped (a failed merged-tree check, a halt while closing
  its batch or consolidating its doc, a push that did not go through), the next close rejected the
  branch for having nothing left to merge. Its review batch had to be closed by hand, the branch
  stayed until you deleted it, and a stop after the docs were consolidated lost the task's
  `## After merge` steps. Step 4a now records each merge into the default branch
  (`refs/sysop/merged-by-close/<branch>`, written by `feature_branch.py merged`), and Step 6
  removes the record (`feature_branch.py forget`). The next close lands a recorded branch without
  reviewing it again, closes its batch, prints its `## After merge` steps and deletes it, and
  `/sitrep` reads such a branch as merged and routes it to the close. A close that stops while pushing, after its
  docs are consolidated, now prints those steps in its own stop report, since no later close can
  find them. A branch merged by older scripts has no record
  and still gets the reject and its recovery commands. Scripts changed, so run
  `install.sh --update` with the plugin update.
- **`/review-close` says what to do with a branch that has nothing left to merge.** A `direct`
  close that merged a branch and then stopped before closing its review batch left the batch
  `In Progress`, and the next close met a branch with no commits and had no rule for it: if it
  rejected the branch the batch stayed open, and if it approved it, a claim that had written its
  doc but made no commit could have its batch marked `Merged`. Step 2a now rejects a branch with
  no commits past its base. Under `direct`, when the default branch already contains it, its doc
  is in the main checkout and no worktree holds it, the reason names the batch commands and
  carries the task's `## After merge` steps. The recovery for a failed merged-tree check under
  `direct` now names those commands, `review_index.py --list --merged` to find the batch and
  `close_batch.sh` to close it, and says to delete the branch with `git branch -d` once a close
  has routed its doc, since no close will. `/sitrep`'s message for such a kept branch says the
  same. Scripts changed, so run `install.sh --update` with the plugin update.
- **The claim and batch scripts print the main checkout by its real path.** `claim_task.sh`,
  `batch_work.sh` and `close_batch.sh` printed the main checkout as you had spelled it, through a
  symlinked parent folder or in another letter case, where git prints the real path. It was the
  same folder, so nothing moved, but the paths in messages and run reports disagreed. They now
  use git's spelling of that folder. `run_checks.sh`, run from a subfolder reached through a
  symlink or in another letter case, no longer takes the main checkout for a worktree. Scripts
  changed, so run `install.sh --update` with the plugin update.
- **`/review-close` and `/sitrep` no longer treat a shipped branch as unshipped in two shapes.**
  A branch a close merged and held, whose PR squashed before PR heads were recorded, read
  `NOT LANDED`: the close reviewed it and could merge it again. `feature_branch.py landed` now
  prints `UNRECORDED SQUASH:` with the commit where the default branch took the branch's files and its
  PR number (not when the default branch has since lost part of them, as a revert leaves it),
  and the close asks you to record that PR's head (or review the branch), after showing what
  the default branch has changed in those files since, or skips the branch when it runs
  unattended, under `--prepare` or as a dry run. `/sitrep` names the same record step. A PR merged outside a
  close left its doc in the branch's workspace, where neither reader looked: the close skipped
  the branch and never closed its task, and `/sitrep` called it planning or stale. Both now read
  the workspace's doc. Scripts changed, so run `install.sh --update` with the plugin update.

- **A re-stamped pending doc no longer keeps a summary its branch has outgrown.**
  `/document-work` said to re-stamp `branch_tip:` after a later commit and said nothing about
  `summary:`. The close's staleness check reads only `branch_tip:`, so an old summary could
  reach `PROJECT_STATUS.md` §6. A re-stamp now rewrites the doc whole, with a `summary:` written
  for the new tip, keeping the doc's `hold:`, `manual_smoke:`, `whitelist:` and body. The
  routes that send a stale doc back to `/document-work` (`/sitrep`, the close's exit 6 and its
  Step 8 report) now describe that rewrite. Script messages changed, so the scripts stamp moved: run
  `install.sh --update` with the plugin update, or `/review-close` stops at `begin`.

- **`/review-close` no longer reviews work a squash already landed as a branch's own.** Under
  `pr`, a branch cut from commits that an earlier close's PR then squash-merged carried them as
  its own. Step 2's diffs started where the branch left `main`, so the reviewers and the map cuts
  read the squashed changes as branch work. Step 4a already merged only what was past that PR's
  recorded head. Step 2's base (`feature_branch.py base`) now starts where the head and the
  branch meet, when the branch has commits past a usable head, so the review reads what Step 4a
  merges. Step 4a's `pr_head_check.py` now takes the default branch and that base, and prints
  `UNREVIEWED:` when its own choice of head would merge commits the review did not show. The
  branch is then skipped for this close. A `--resume` checks the merge against the base the prepare
  reviewed, which `close_run.py reviewed` now prints as `BASE: <branch> <sha>`. Scripts changed, so run `install.sh --update` with the
  plugin update.

- **Committing a gitignored file to a branch during `/review-close` no longer forces a
  `/document-work` re-run.** At Step 2a, `Commit it to the branch` makes a commit on the branch,
  which left the branch's pending doc naming the tip before it. Step 3b then skipped the branch
  as stale, and the only route on was a full `/document-work` run. The commit now re-stamps the
  doc with `pending_doc_hold.py restamp`, as Step 2b's fix already does. The close shows you the
  doc's `summary:` and asks whether it still describes the branch, and a no keeps the old route.
  A branch's `Commit` answers now go in one commit (`feature_branch.py keep-ignored … commit`
  takes several paths), because the re-stamp moves past exactly one commit. A commit that fails
  no longer leaves those files staged in the worktree, a path holding `[` or `*` names only that
  file, and a standalone clone or another repository's worktree is refused, as the step always
  said. Scripts changed, so run
  `install.sh --update` with the plugin update.

- **`/review-close` now stops when a PR it recorded as merged was reverted.** Under `pr`, each
  close records its merged PR's head as `refs/sysop/merged-pr-heads/<PR>`, and later closes read
  that head's commits as landed. After the PR's squash was reverted on `main`, they still did:
  Step 4a dropped those commits from a branch that held them, Step 2a approved a held branch as
  landed, and Step 4c closed its task `done` with the work gone, all at exit 0, unless you had
  deleted the ref by hand. Step 1-pre now runs `reverted_heads.py` over each recorded head a local
  branch shares commits with, after fetching `main` when there is one, against `origin/main` and,
  when your local `main` has commits it lacks and holds the squash (an unpushed revert), against that too. It stops the close on a
  head whose change is undone and prints the `git update-ref -d` command that clears it, and
  `/sitrep` shows the same warning without fetching. A head counts as undone when a part of its
  change that removed a non-blank line or created a file, outside `tasks/` and `sysop/`, is back to how it
  was before; a later edit next to the PR's lines, or a file the PR created and `main` later
  moved, does not count. A PR that only added lines to existing files,
  removed only blank lines, created only empty files, changed only modes, or changed only `tasks/` and `sysop/`, cannot be judged: it is reported as `BLIND`. A revert followed by an edit within three lines of the PR's change, or by a rename of its file, reads as in effect. For both, deleting the ref by hand is still the rule.
  Scripts changed, so run `install.sh --update` with the plugin update.

- **A branch you had already pushed no longer brings back a task status an earlier close
  settled.** `/review-close` Step 4a merges a pushed branch instead of rebasing it. Under `pr`, a
  branch cut before an earlier close's squash still carries that close's claim commits, and the
  merge worked from the branch's fork point. Where the target had since moved a task back (a
  release), the merge took the branch's stale claim at exit 0, with no conflict and no line saying
  so. The same merge re-applied lines the earlier squash landed and the target later removed, put
  back a task body a later close had archived, and could conflict on shared docs the squash carried.
  The arm now first merges that close's recorded PR head with `git merge -s ours`, which changes no
  file, and then the branch, so only the branch's commits past that head count, as on the
  local-only arm. A status conflict that remains means two actors moved it, and the close stops.
  The new `published_merge.py flatten` then folds the two merges into one ordinary merge of the
  branch with the same files, so that merge does not stay in your history and another branch inside
  the earlier PR head is still held back (`REPLAY 0`) rather than read as merged. One cost: if that earlier
  squash was reverted on `main`, the branch's commits it held are dropped, as the local-only arm
  already drops them; the check in the bullet above now stops the close on such a head, unless it
  reads `BLIND`, where you delete the ref (`git update-ref -d refs/sysop/merged-pr-heads/<PR>`).
  `resolve_append_conflict.py index` no longer takes `--since`. Scripts changed, so run
  `install.sh --update` with the plugin update.

- **When `/review-close` Step 2b blocks a target, the close now asks what to do and can fix it
  on the branch.** Step 2b used to list the violations and stop "until fixed or waived", with no
  next step. Fixing on the branch then tripped three later gates: Step 2b's own leak check read
  the fix as another session's work, Step 4a found the branch moved since review, and Step 3b
  refused the branch's now-stale pending doc. An attended close now asks, per blocked target:
  **fix it on the branch now**, **hold it out of this close**, **waive it**, or **stop**. A fix is
  one commit (`feature_branch.py fix-commit`, which refuses `tasks/` paths and stray changes),
  recorded as the reviewed commit. The pending doc's `branch_tip:` is re-stamped with
  `pending_doc_hold.py restamp` once you confirm its `summary:` still fits, and the old tip is kept
  in `branch_tip_was:`. Then Step 2b re-reviews the whole target once, and the reviewer is asked
  whether each test the fix adds would fail without it. If that re-check blocks too, the question
  comes back without the fix option. A void verdict, or a security gate that could not run, is
  never offered the fix. A rejected branch is not asked about, and a `--headless` close stops as
  before. `--prepare` and `--unattended` closes keep holding the branch as before. Step 8 gains a `2b BLOCKED:` row. Scripts changed, so run `install.sh --update` with the plugin
  update, and every project's next close re-runs its Step 2b reviews once.

- **The skills now say to brace a variable before a colon in a `git show <rev>:<path>` read.**
  In zsh, the default shell on macOS, a letter after `$name:` is a modifier even inside double
  quotes: `"$branch:tasks/…"` applies `:t`, and git is handed `<branch tail>asks/…` and fails.
  `/review-close` Step 2d told the runner only to quote that operand. It and the reviewer prompts
  in `/review-close`, `/codebase-review` and `/security-audit` now say to write
  `"refs/heads/${branch}:tasks/${entry}"` or `"${sha}:${entry}"`. Skill text only; no script
  changed. Every project's next close re-runs its Step 2b reviews once, because the
  Step 2b text their recorded verdicts are keyed on changed.

- **A project with a convention map and no `map:` program now has the map in its review.**
  `/review-close` Step 2b gave a project's path-routed rules (`.claude/convention_map.project.md`
  and `.claude/convention_map.md`) to the convention reviewer only when `## Convention sections`
  named a program to cut them. Without one, the map reached no reviewer, and the step's "hand the
  agent the map" named no file. Step 2b now cuts each target's copy itself, keeping every map
  section the target's diff may reach by the security map's rule. It hands the copy to the reviewer
  with a `READ:` receipt, as it hands a program's. Expect a larger convention review (one measured
  project's copies ran about 23,000 to 27,000 characters) and verdicts on rules it did not check before.
  A section whose heading path is still a pack placeholder (`<api module>`) stays in the copy, and
  the reviewer is told it binds nothing. A project that declares a program still gets its program's
  copy. Every project's next close reviews each target afresh once, because the Step 2b text the
  verdicts are keyed on changed.

- **`/review-close` stops at its first command when the skill and `sysop/scripts/` come from
  different releases.** The plugin delivers the skills and updates by commit; `sysop/scripts/`
  updates only when you run `install.sh --update`. New skill text could therefore run against an
  older script, and where it passed an argument the old script did not read, the script exited
  0 and dropped it (a hold's reason was recorded as `-`). The skill's `close_arms.py begin` line
  now carries a `scripts=` stamp, a digest of the scripts it shipped with, and `begin` refuses
  any other stamp, naming `sysop-update.sh` as the fix. An older install refuses the stamped
  line the same way, so **every `/review-close` from the plugin stops at `begin` until you run
  `install.sh --update`**. The skills the installer copies are not affected, but a copy of
  `/review-close` you made yourself (such as `.claude/skills/my-review-close/`) now stops after
  any update that changes a script: copy the installed skill's `begin` line into it.
  When an update keeps a script you edited while upstream's copy differs from the one your edit
  was based on, the lock now records it as
  `kept_behind_upstream`, with the copy your edit was based on as `kept_base`, and `begin` prints
  a `KEPT:` line for each such script and goes on. An update back to that copy with `--ref`, or
  an upstream revert to it, clears the entry; after an update back to an older release, a kept
  copy can instead hold a change that release lacks, and the update says so.
  Taking upstream's copy with `--accept-upstream <path>` clears it; a copy you merged with
  upstream's change by hand still differs from upstream, so it stays listed until you take
  upstream's copy and re-apply your edit. If you keep your own edits to
  `close_arms.py` itself, its stamp stays old and `begin` refuses: take upstream's copy, then
  re-apply your edit. The other skills that call `sysop/scripts/` have no such check yet.

- **A renamed file is no longer missed by the checks that decide what changed.** Git pairs a
  move it finds similar enough (unedited or lightly edited) and lists it under its new name only.
  So `/review-close` Step 3 read a code file renamed to a documentation-shaped name
  (`hooks/pre-commit` to `pre-commit.sample`, `foo.py` to `foo.py.bak`) as a doc-only diff and
  skipped verification, a file moved out of `frontend/` left `frontend/` out of the list that
  decides whether the frontend build runs, and `4a-post`, the fix-at-close check and Step 3's
  run-level "is there code anywhere in this close" check read the same kind of list. All of them
  now run `git diff --name-only --no-renames`, which lists the old path as a deletion beside the
  new one. The shipped `pre-merge-commit` hook and its python example do the same, so a merge that
  renames a `.py` file still counts as changing Python. The `pre-commit` hook skeleton and the
  python example filtered their staged files with `--diff-filter=ACM`, which drops a paired
  rename, so a moved file skipped every check; they now use `ACMR`, and the python example diffs
  a moved file against its old path, so only the lines a move adds are checked and moving a file
  that already held a violation is not blocked. `install.sh --update` refreshes
  `sysop/scripts/hooks/` only where you have not edited a hook, and it does not re-arm hooks: run
  `sysop/scripts/install_hooks.sh` after the update, and in a hook you edited, change
  `--diff-filter=ACM` to `ACMR` (and, if your checks read added lines per file, diff a renamed
  file together with its old path, as the python example's `staged_diff` does). `/claim-task`'s
  overlap advisory now reports a task naming a file another branch moved to a different folder,
  and `/security-audit` findings on a file moved since the scan are marked stale. Both are
  scripts (`scope_overlap.py`, `ingest_security_report.py`), so this needs `install.sh --update`
  beside the plugin update.

- **The `pre-commit-tasks-validate` example hook no longer blocks every `tasks/` commit when
  `tasks/index.yml` is a symlink.** It exported the staged `tasks/` folder by itself, so in a
  repository whose `tasks/index.yml` is a relative link to a file elsewhere in the repository (a
  layout `claim_task.sh` supports) the exported link pointed at nothing, and every commit that
  touched `tasks/` was blocked. The hook now runs `validate_tasks.py --quiet --staged`, which
  exports the link's staged target beside it and reads the main checkout's locks from any
  worktree; a passing run prints nothing. The hook still runs only when a staged path is under
  `tasks/` or `sysop/runtime/locks/`, so a commit that changes the index only through its link
  target is not validated, as before. If you copied this block into your own hook, copy it again
  after `install.sh --update`: it needs this release's `validate_tasks.py`. A worktree on a branch
  cut before the update uses the main checkout's copy; with no copy that has `--staged`, the hook
  blocks with a line telling you to run the update.

- **`/claim-task`'s claim and release commits hold only their own task's status change, and the
  other shared-checkout commits leave another session's task-index edit alone.** `claim_task.sh
  --commit-claim` committed the whole working copy of `tasks/index.yml`, so another claim's
  uncommitted flip, or a task `/review-close` had filed, landed under this claim's subject; the
  release commits of `/claim-task` Steps 7d and 7f were a `git add` and a plain `git commit`, which
  took the same edits plus anything else staged. Both now commit the last commit's task index with
  only this task's change, built without touching git's index until the commit lands, so nothing is
  left staged when one fails; the release runs as the new `claim_task.sh --commit-release <id>`,
  which `--release` now prints as its next step. Each stops, naming the commit, if another
  session's commit lands inside its own `git commit`, since its tree would undo that commit, and
  a merge in progress in the main checkout is reported as another session's to finish, not this
  claim's to abort. `close_batch.sh` stops when anything but `review_tasks.md` is staged, before
  its first rewrite or, if a change is staged while it runs, before its commit, naming the re-run
  that resumes it; its lock-release-only run at Step 6 is not stopped. Step 1b's save and rotation
  commits name their files. In Step 4a's conflict recipe,
  `resolve_append_conflict.py index` stages the text it wrote and the gate is the new
  `validate_tasks.py --staged`, which validates what the merge will commit (a symlinked
  `tasks/index.yml` included), so a claim's flip made during the resolution no longer rides the
  merge commit or fails the gate. A fix made at close
  time no longer edits `tasks/index.yml`. `/triage`'s commits and `/claim-task`'s plan commit name
  their one path, and `/codebase-review` and `/security-audit` check for a staged task index before
  each commit, so a loop-mode install now ships `git_check.py` and one more allow rule (34). The
  installer's allow list drops `Bash(git add tasks/index.yml)` and the `chore: release` commit rule,
  which nothing runs now. This skill text needs the updated scripts: an older `claim_task.sh`
  refuses `--commit-release` as an unknown flag, an older `validate_tasks.py` refuses `--staged`,
  and a loop install without `git_check.py` stops at each review commit with `review_tasks.md`
  written and staged but uncommitted, so run `install.sh --update` with the plugin update.
- **`/review-close` files tasks and commits without taking another session's edit to the task
  index, and `/claim-task` and `/auto-build` refuse to claim off the default branch.** The two
  places a close files a task, the close notes at the start of Step 4d and Step 3c's unrunnable
  smoke defects, ran `git add -- tasks/index.yml` after `/add-task`'s edit, so a claim's
  uncommitted flip in the main checkout was committed under the close's subject; and the validator
  they ran first on the working tree failed on that flip and told the runner to fix it. Both now
  commit with `close_index.py --merge-target <branch> --file notes|smoke <ids> [--with <paths>]`,
  which commits `HEAD`'s task index plus only the filed entries, their bodies and the named files
  under `tasks/`, under the tracker lock and after validating that tree; the other writer's edit
  stays on disk. Step 4c's consolidation commit and 4a-fix's fix commit now stop on a staged
  `tasks/index.yml`, such as a person's `git add`, instead of
  committing it, and so do Step 1b's save and rotation commits; the check also reads a symlinked
  index's target. `/claim-task` Step 4a and `/auto-build` Step 5.0 check that the main checkout is on
  the default branch before writing anything: under the `pr` merge policy a claim made while a
  close held its integration branch left the flip, lock and worktree behind and then stopped the
  close at Step 6. This skill text needs the updated script: an older `close_index.py` refuses
  `--file` as "not a task id" before writing anything, so run `install.sh --update` with the plugin
  update.
- **`/review-close` commits the closed tasks' index flips and body moves at Step 4c item 4, and only
  its own.** Before, they sat staged until item 7's commit. A `/claim-task` that committed its claim
  in between (under the `direct` merge policy) took the close's `done` flips without the body moves, so `main` named archive bodies
  that were still under `open/`, and the close then stopped at item 7. And the close's own commit
  took a claim's uncommitted flip from the working tree, so a claim that then stopped left `main`
  reading the task `in_progress` with no lock. `close_index.py --merge-target <branch>` now
  commits, as `docs: close <ids>` and before it releases the tracker lock, `HEAD`'s task index with
  this close's flips applied plus the moves, after validating that tree. Another writer's edit to
  `tasks/index.yml` stays on disk, unstaged, and anything else staged stays staged; under `pr` a
  claim's flip made during the close now stops Step 6's return to the default branch as a dirty
  tree, where before it rode into the PR. A re-run keeps
  a closed task's `completed_date`. This skill text needs the updated script: an older
  `close_index.py` refuses `--merge-target` as "not a task id" before writing anything, so run
  `install.sh --update` with the plugin update.
- **`## Merge policy` takes one word on its line, and a section the reader cannot read stops the
  close instead of pushing `main`.** A note on the same line as the word, such as
  `pr — main is protected` or `pr (squash)`, now stops `/review-close` at its first step and
  `close_batch.sh` without `--merge-target`. Before, the first word was taken, so
  `Direct pushes are rejected here, so: pr` read `direct`. Move the note to a later line. Also
  read as `direct` before, and now stopped: the heading written as a setext heading
  (`Merge policy` above `---`), as `## Merge-policy`, numbered (`## 6. Merge policy`), inside a
  quote or a list item, with a non-breaking space or emphasis marks, or behind a zero-width or
  other invisible character; a sub-heading such as `### Value` between the heading and the
  word; and the word written as a heading (`## pr`). A line in a code block that starts with `#` and the words in any spelling, such as a
  YAML `# merge_policy: pr` or a shell `# MERGE_POLICY=pr`, now stops the close too, as
  `# Merge policy` already did: reword it. A byte-order mark at the start of the file no longer
  hides a first-line `## Merge policy`. A section that is truly empty still reads the default
  `direct`.
- **Two `/review-close` runs started in the same second no longer share an arm receipt.**
  `close_arms.py begin` names a close's receipt `sysop/runtime/close-arms/<id>.tsv` after the UTC
  second and four random hex digits. When two closes in one repository drew the same id, the
  second wrote into the first's receipt and took on its recorded arms, merge policy and harness.
  `begin` now creates the receipt only if no file has that name, and draws a new id when one does.
  A receipts directory `begin` cannot create or write in now stops the close with a
  `close_arms: cannot create …` message (exit 2) instead of a Python traceback.
- **A tag named like the default branch no longer stands in for it in the scripts.** In a
  repository holding a tag `main` beside the branch `main`, git reads a bare `main` as the tag.
  `cleanup_worktrees.sh --clean` could then remove a clean worktree whose branch only the tag
  held (the branch itself was kept), and `close_batch.sh` could close a batch only the tag held,
  under either merge policy. `claim_task.sh
  --commit-claim` refused every claim ("the primary checkout is on 'heads/main'"), `close_batch.sh`
  kept its batch locks, a batch claim's pre-claim pull fetched origin's tag (fast-forwarding onto
  its commit, or reporting "Already up to date" over a stale branch), and `/sitrep`'s merged check, the scope-overlap diff and
  `/claim-task`'s gitignored-file check read the tag's commit. Each now names `refs/heads/<branch>`
  and reads the current branch with `git branch --show-current`.
- **The same tag no longer stands in for the default branch in the skills' own commands.** Each
  git command a skill prescribes that names the default branch as a revision or refspec now
  writes `refs/heads/<default branch>`. Before, `/review-close`'s push sequence fetched origin's
  tag at exit 0 and left `origin/main` stale, and its `direct` push and its `pr` integration
  branch refused (`matches more than one`, `ambiguous object name`). Under `direct`, Step 4a
  rebased an approved local-only branch onto the tag when the tag stood ahead of `main`, so its
  fast-forward put the tag's unreviewed commit on `main` at exit 0; with the tag behind, the
  fast-forward refused. A denied protected-branch push now gets its escape guidance in the
  `refs/heads/` and `<SHA>:` forms too. The lock a claim writes
  no longer suggests a `git diff` against a literal `main`, which was wrong on a `master`
  repository too. A `## Convention sections` `map:` program receives branch names as before;
  `WORKFLOW.md` § 6.1 now says to read them as `refs/heads/<name>`.
- **A batch claim interrupted while it writes its lock no longer leaves an empty lock.** A Ctrl-C,
  hangup or `kill` that landed in the instant `batch_work.sh` wrote `BATCH-<n>.lock` left the file
  empty, and every lock reader saw a lock with no fields until `batch_work.sh --release` removed
  it; a re-run of a new claim refused over it, and a re-run of an existing claim kept it without a
  word. The lock is now written whole to a temporary file next to it and renamed into place, so
  it is either absent or complete, and an empty lock left by an earlier version is replaced when
  the claim is resumed.
- **The tracker lock no longer refuses a claim or close as a disk fault when another finishes at
  the same moment.** A batch claim, a close or one of the Python writers of `review_tasks.md` and
  `tasks/index.yml` could refuse with "Could not write the tracker lock … no rival holder; the write
  itself failed" (a claim leaving its batch `Pending`) when the other released the lock between the
  first one's failed attempt and its check, or with "exists but is NOT a regular file" and an
  `rm -rf` remedy aimed at the next holder's lock. Both cases now take the lock.
- **A full disk no longer leaves the tracker lock wedged.** When the lock file could be created but
  not written, the bash writers waited the whole wait, reported another process as the holder, and
  left an empty lock that blocked every later claim and close until removed by hand. They now
  remove the file they created and say the write failed, at once, as the Python writers already did.
  A Ctrl-C, hangup or `kill` that lands while a bash writer is taking the lock no longer leaves an
  empty lock behind, and now rarely leaves a stale one.
- **A task claim on a full disk no longer blames a rival and leaves an empty lock.** When
  `claim_task.sh --lock` could create the task's lock file but not write it, it said the task "was
  claimed by another agent while this claim was setting up" and left an empty lock that every
  reader took for a claim with no fields. It now removes the file it created, says the write
  failed, and prints the same cleanup steps for the branch and worktree it made (and, for
  `--clone`, the `git push origin --delete` for a branch it pushed). A Ctrl-C, hangup or `kill` in
  the few milliseconds of that write is ignored, so it cannot leave an empty lock either. On
  macOS's bash 3.2 a file-size limit no longer stops the claim before that point with no cleanup
  steps.
- **A batch claim started in the background by a script no longer dies on a later Ctrl-C.** A
  job a script starts with `&` has SIGINT ignored, and on bash 5 `batch_work.sh` turned it back on
  once the claim's critical section ended, so a SIGINT that arrived after that killed the claim; a
  re-attach started that way could die before it built its worktree. Each signal is now left as
  the claim found it.
- **`claim_task.sh` and `batch_work.sh` refuse to run beside an older `_git_lib.sh`.** `--update`
  keeps a `_git_lib.sh` you changed, and these scripts now need a helper added to it in this
  release; without it a claim failed with `command not found` after making its branch and lock.
  They now stop before writing anything and say to update the scripts together.

## 2026-12-07 — v0.2.11, private phases 514–516

- **`v0.2.11`.** This snapshot is tagged `v0.2.11`, with a GitHub Release carrying this entry.
  The next bullet is an instruction; the rest are what changed. `--ref` pins to it as it does to
  the earlier tags, once the tag is fetched into your clone.
- **Update the plugin and the scripts together: a close on one without the other stops at its
  first command.** `/review-close` gained an arm (the convention-map copy, below), and
  `close_arms.py begin` refuses a skill whose arms differ from its own, naming
  `sysop/scripts/sysop-update.sh`; the stop comes before anything changes. An `--update` from
  `v0.2.10` adds no Antigravity file and no Codex link unless you pass a flag that asks for one
  (measured: a `v0.2.10` install updated to this snapshot exits 0 with no `AGENTS.md` and no
  `.agents/`, and every changed script is byte-equal to the new tree). **If you use the unattended
  land, read the next two bullets before you update:** both can fail its gate until you act.
- **Breaking for an unattended land: your `CODEOWNERS` needs six more lines.** The unattended
  close gate now treats Antigravity's instruction files as it treats `CLAUDE.md` and `.claude/`:
  `GEMINI.md` and the `.agent/`, `_agents/`, `_agent/`, `.gemini-plugin/` and
  `.antigravity-plugin/` directories are never admitted by a close class, and the gate checks that
  `CODEOWNERS` gives each to your code owner. So a `CODEOWNERS` that passed `v0.2.10`'s gate fails
  it (exit 4) on every unattended land, whichever agent you run, until you add these lines with
  your other governing rules at the bottom of the file:

  ```text
  GEMINI.md @<your-login>
  .agent/ @<your-login>
  _agents/ @<your-login>
  _agent/ @<your-login>
  .gemini-plugin/ @<your-login>
  .antigravity-plugin/ @<your-login>
  ```

- **The unattended gate follows Antigravity's `@[label](path)` includes.** An instruction file that
  includes a path your close class admits now fails the gate through agy's include form, as it
  already did through Claude Code's `@path`, wherever the include sits: agy expands it inside code
  spans and fences too. Also breaking: an instruction file, any file under an agent directory
  (`.claude/`, `.agents/` and the like), or any file one of those imports, that holds an at-sign
  directly before an opening square bracket the gate cannot parse as an include (in prose, a code
  span or a regex), or an `@` token the scanner cannot cut within its limits, fails it too (exit 4)
  until reworded.
- **`/review-close` can hand each reviewer your own cut of the convention map, and you can leave
  sections out of the convention set.** A `## Convention sections` block in `CLAUDE.md` takes
  `exclude: <section name>` lines, each a section Step 2b's convention gate then leaves out (printed
  as `EXCLUDED`; one that names no section is reported, never silently dropped), and one `map:
  <program> [<words>]` line. Step 2b runs your default branch's committed copy of that program once
  per review target, from your main checkout, as `python3 -I <program> <words> <target> <default
  branch>`, where `<target>` is a branch or the literal `unpushed-main`, and hands each reviewer the
  copy it writes beside the `CLAUDE.md` sections, whatever their size, with its own `READ:` receipt
  line (a reviewer gives one per file it was handed, and each copy's check takes the line that
  matches it). The program writes `sysop/runtime/2b-conventions-map-<the first 12 hex of
  sha256(target)>.md` and prints `COPY: <path> (<n> characters)`. Any failure stops the close rather
  than reviewing without the map, as do a program that differs from the default branch's copy, a
  path not spelled as git tracks it, a `##` heading one slip from `## Convention sections`, and a
  program your `## Unattended close class` admits: name it on one of the class's `exclude:` lines. A
  convention verdict is not reused across a change to the program. Without the block nothing
  changes. `WORKFLOW.md` § 6.1 has the template.
- **Full installs can opt into an attended Antigravity (`agy`) lifecycle preview.** Pass
  `--agy-lifecycle` to run `/next-task`, `/claim-task`, `/document-work` and `/review-close` in
  Antigravity; it also turns on `--antigravity` unless you pass `--no-antigravity`. Export
  `SYSOP_AGY_LIFECYCLE=1` in every shell that runs them: Antigravity is never chosen from other
  variables, so with it unset or `0` the harness is chosen as in `v0.2.10`; any other value, empty
  included, stops every close, Claude Code's too, with a message naming the variable. A claim's
  planner, plan reviewer and executor run as agy subagents, which cannot take every model a role
  names, so those roles run on the session's model. Each close reviewer runs as a fresh, read-only
  `agy -p` session outside the repository, on a copy of the reviewed tree read from git's objects,
  so none of the branch's hooks, filters or agent settings reach it, and on the model `agy_roles:`
  in `.claude/served_models.yml` names (override it in `served_models.local.yml`; reading an
  override needs PyYAML). The close shows the reviewed branches and commits and merges only on your
  explicit approval. A `CLAUDE.md` over agy's 24,000-byte rule cap reaches the session in parts,
  through a hook in `.agents/hooks.json`. `--no-agy-lifecycle` removes that hook and keeps the
  `--antigravity` setup. With `--antigravity` alone, the installer now warns when `CLAUDE.md` is
  over that cap and your `AGENTS.md` includes it. It is a preview: it has not yet run end to end on
  the released code, and its one complete run used an earlier build whose close reviewer has since
  been rebuilt.

## 2026-12-03 — v0.2.10, private phases 496–513

- **`v0.2.10`.** This snapshot is tagged `v0.2.10`, with a GitHub Release carrying this entry.
  The next bullet is an instruction; the rest are what changed. `--ref` pins to it as it does to
  the earlier tags, once the tag is fetched into your clone.
- **Update the plugin and the scripts together: a close on one without the other stops at its
  first command.** `/review-close`'s arm set changed (one arm retired, below), and
  `close_arms.py begin` refuses a skill whose arms differ from its own, naming
  `sysop/scripts/sysop-update.sh`. That holds in both directions, so run `install.sh --update` (or
  `sysop-update.sh`) when the plugin updates. The stop comes before anything changes. An `--update`
  from `v0.2.9` keeps your Codex review links, which your lock records as on unless you opted out,
  and adds no Antigravity file and no Codex lifecycle link unless you pass `--antigravity` or
  `--codex-lifecycle` (measured: a `v0.2.9` install updated to this snapshot exits 0 with the same
  two links and no `AGENTS.md`).
- **Full installs can opt into an attended Codex lifecycle preview.** Pass `--codex-lifecycle`
  to register `next-task`, `claim-task`, `document-work` and `review-close` with Codex. This also
  enables the two review links unless you pass `--no-codex-links`, which turns the lifecycle links
  off too. Loop mode suspends the lifecycle links until you return to full mode.
  `--no-codex-lifecycle` removes them. It is a preview: it has run end to end, attended, only on a
  throwaway project with a documentation-only task. A Claude Code
  close behaves as before, including in a session that inherited Codex's `CODEX_THREAD_ID`; set
  `SYSOP_CODEX_LIFECYCLE=1` (Codex) or `0` (Claude Code) to choose explicitly, and any other value
  stops the close with a message naming the variable.
- **Re-adopting a lock keeps your Codex-links and Antigravity choices.** `install.sh --adopt` over
  a lock with no anchor, the rebuild `--update` tells you to run, recorded both turned back on, so
  the next `--update` re-created the links and files you had opted out of. It now carries both
  choices forward from the lock, as it does your packs; a flag still overrides. An opt-out given to
  `--adopt` keeps Sysop's own links and files in the lock, so the next `--update` removes them
  instead of leaving them on disk unmanaged.
- **The Codex skill links are now opt-in.** A new install no longer creates the two
  `.agents/skills/` links that register the review skills with the Codex CLI; pass
  `--codex-links` to get them. An existing install keeps its links: its lock records
  `"codex_links": true` unless you opted out, and `--update` honors that; a lock that was lost
  or cannot be read keeps Sysop's links it finds on disk. `--no-codex-links` still removes them.
- **The installer can set up Google Antigravity (`agy`), so your rules and skills load there
  too.** Pass `--antigravity`; it is off unless you ask. It writes a two-line `AGENTS.md` that
  includes `CLAUDE.md`, only when you have no `AGENTS.md`, and adds a `.claude/skills` entry to
  `.agents/skills.json` unless it already has one, which it leaves as written, as it does your
  other entries. The files are added untracked, and the lock records `"antigravity": true`, so
  later updates keep it; commit them with the rest (the install commands add `AGENTS.md` on its
  own line, which fails harmlessly when there is none). `--no-antigravity` removes only what
  Sysop added, which the lock records. A `skills.json` that is a symlink, or under an
  `.agents` outside your repository, is never written; one the installer cannot write when it
  needs to add its entry stops it before anything changes. An `AGENTS.md` you wrote, or one you edited
  after Sysop wrote it, is never changed or removed. Agy cuts a rule file at 24,000 bytes after
  including `CLAUDE.md`, so a `CLAUDE.md` longer than about 23,900 bytes is truncated there.
  Agy gets no Sysop hooks, and the full-mode skills still spawn agents the Claude Code way.
- **A manual smoke an executor ran is recorded in the task body, and `/review-close` shows it.**
  An executor that ran a task's smoke procedure could leave its evidence only in the claim's run
  directory, which `/review-close` Step 4c deletes before any PR exists. `/claim-task` and
  `/auto-build` executors now write it under `## Smoke result` in the body: `PASS` or
  `FAIL — <the failing step>` on the first line, then the date, what ran, and its output
  (`tasks/schema.md` § *Smoke result*). Step 3c's question quotes it with an
  `EXECUTOR RESULT:` line. You are still asked, and "Already ran it manually" covers accepting
  a quoted PASS. An older `smoke_detect.py` prints no such line, and the question is asked as before.
- **`/review-close`'s convention gate reads every rule section of `CLAUDE.md`, not two.** Step 2b
  handed the gate `## Prevention Conventions` and `## Testing Patterns` only, so a section of your
  own (a `## Conventions` holding evidence rules, say) was never reviewed against.
  `convention_size.py` with no argument now derives the set: every `##` section except the ones
  `WORKFLOW.md` § 6.1 names as describing the project or configuring a skill, each printed as
  `EXCLUDED`. A section opens at a `##` heading at the start of its line; a line another reader may take as a heading (a `##` indented one to three spaces, a `---` or `===` under a line of text, a `##` inside a fence or comment) is read as text and named in a `NOTE:` the close reports, since its rules are counted with the section above. A byte-order mark no longer hides the first heading. Expect a larger set if you keep rules or notes outside those two sections. Above
  10,000 characters the shared copy is now cut by `convention_size.py --write`, never retyped.
  A recorded convention verdict is not reused across this update. An older `convention_size.py`
  refuses the new call, and the step stops there: run `install.sh --update` with the plugin.
- **`/review-close` commits the friction entry it writes under `direct`.** Step 7 left its
  `SYSOP_ISSUES.md` append uncommitted, so the next close's Step 1b read it as a person's edit and
  asked. Under `direct`, Step 7 now checks that `HEAD` is the default branch and no tracked file is
  edited, appends, and commits the log alone, unpushed; the next close pushes it, and `/release`
  waits for that push. Under `pr` it still commits nothing: an unattended land never carries a
  change under `sysop/`, so the entry waits for the next attended close, and an unattended one
  stops at Step 1b first, as before. With no entries marker, an entry goes above the newest entry
  heading, never after a bare `---`, and Step 4a skips a branch whose friction log conflicts.
  `/report-issues`, `/share-wins` and `/contribute-convention` still leave their edits for you to
  commit, and their report lines now say a headless or unattended close stops on them.
- **`/review-close` gives its verification commands ten minutes, and has a way past a suite that
  needs longer.** Steps 3 and 4a-post, and the pre-scan, now pass the Bash tool `timeout: 600000`,
  as `/auto-fix` and `/auto-judge` already did; with no timeout named, a runner could leave them at
  the tool's 120 s default, which a full suite outlasts. `/claim-task` and `/auto-build` pass it to
  their own verification run too. A command killed before it answered is still neither a pass nor
  a failure: `TIMEOUT` for the timeout, and a new `KILLED: <command> — <cause>` for any other kill,
  such as low memory. Step 3 records a kill and continues, since 4a-post runs the command again.
  At 4a-post, a killed pytest command may be re-run as one marker expression and its negation
  (`-m "X"` and `-m "not (X)"`, joined with any `-m` the command, `PYTEST_ADDOPTS` or `addopts`
  already sets), and only when the legs' `--collect-only` sets together equal the command's. When
  every leg exits 0 the close continues and Step 8 reports `PARTITIONED:`. No other split counts,
  and a test that alone outlasts the timeout still stops the close. A killed pre-scan is reported
  as not run, and the close continues. Step 3 also asks what to run, before the merges, when no
  detected surface would arm a command for the run's code files: a pytest-only repo closing a
  `.go` change stopped at 4a-post instead, after merging.
- **A verification command fails by its own exit status.** `/review-close` Steps 3 and 4a-post say
  to run each command bare, never piped into `tail`, `head` or `grep`, whose exit status would
  replace the command's, and as written, never with a command of the runner's own appended.
- **`/review-close` hands every reviewer its diff by retrieval, never by paste.** Step 2b pasted a
  target's diff into each reviewer's prompt at or under 1,000 lines. The paste went through the
  closing session's context once per reviewer fleet, and a prose-heavy diff passed the tool-output
  byte cap below 1,000 lines, so consumers' closes were already taking the retrieval form by
  hand. Every reviewer already reads a checkout pinned at its target, so each now gets the `--stat`
  summary and one retrieval command, must read the hunks before its verdict, and pages a long
  diff one path at a time. The fix re-check at Step 4a and the security twin follow the same rule.
- **Step 2d shows the claim's run artifacts when it asks about an owed, missing test record.** When
  the claim lock says a test-decision record was owed and the branch has none, the question now
  carries Step 2e's report for that branch — whether the claim's run left its plan and review files
  — so waive-or-hold is decided with it in view. It adds no answer: an owed record is still never
  "not owed".
- **A file with no dot in its name counts as code at `/review-close`'s doc-only skips.** Git hooks
  (`pre-commit`) and `bin/` scripts carry no extension, so a diff touching only them was called
  doc-only, and Step 2b could skip its convention reviewer, Step 2d its check of a `no test`
  record and Step 3 its pre-merge run. Now those three skips count such a file as code, and
  Step 8's `Unverified surfaces:` line lists one. That also catches a `LICENSE`, `Makefile` or
  `Dockerfile` edit, which now gets the same gates; a dotfile such as `.gitignore` does not count.
  The stops that ask what to run still count a code file by extension, so a `LICENSE` edit never
  halts a close.
- **Step 3 auto-detects pytest from `[tool.pytest.ini_options]` or `[tool.pytest]`.** With no declared
  `## Pre-merge verification` list, `/review-close` ran `python -m pytest tests/` only when
  `pyproject.toml` declared pytest in `[project.optional-dependencies]`, so a project configuring
  pytest the common modern way got none. Any of those forms now turns it on, and only where a
  `tests/` directory exists, since the command fails without one.
- **The plan reviewer no longer reads "config-only" as a sound reason to skip a test on its own.**
  The adversarial review's missing-test check, and the task schema's list of rationales, now say
  that a semgrep rule, `checks.yml` entry, CI workflow, lockfile pin or lint config is behaviour
  a project checks, so a `no test because` for one has to say why that behaviour needs none.
- **The evidence pages now read the review history through November 2026, and the claim changed
  with it.** `docs/analysis/gdp_review_metrics.json` covers 80 review rounds, 5,164 findings and 88
  conventions to 2026-11-17, and the landing page's § II (its chart, data table and figures), the
  monograph's § IV and Fig. 7, README and `docs/analysis/REPORT.md` now say so. The new months
  changed what the evidence says. August's critical share was 13.1%, after the project's first full
  review round under a newer reviewing model with a repository-wide scope found a backlog in tests,
  data scripts, migrations and CI that earlier rounds had not covered. After that the share moved
  with the reviewer: a stricter, refute-by-default severity check in September, and from October a
  newer model generation filing about 2% critical where the same vendor's previous model had filed
  11–13% as late as September. So the pages no longer say severity "held low" after May. They claim
  the early fall (21% critical in February to 5% in April) and report the later months without
  claiming them. The pages also say that from August some rounds were run by a second vendor's
  reviewer. The covered-class study is still the July 2026 study, and says so. Three July-era
  figures move under the dataset's counting rule (March 1,549 → 1,546, April 1,089 → 1,090, Round
  74 37 → 36 findings). The script that builds the dataset follows the source project's move of its
  conventions into a rule catalog, counts every filed finding whatever its status, credits each to
  the round heading it sits under, and stops with a message instead of returning a wrong count
  when the source is not in a shape it can read. A test now checks the pages' counts, tables, chart
  marks and labels, and the main figures in their prose against the dataset; figures that come from
  the source project's private archive cannot be checked there.
- **Five pack semgrep rules reach shapes they passed, so an update can raise new findings.** A
  consumer reported four with probes, and the fifth was found while fixing them; each fix was
  re-measured against fixtures and a consumer tree (two for the Python rules).
  - `llm-cost-abuse` (llm) checks `GenerateContentConfig(...)` through any module alias
    (`gt.GenerateContentConfig`), and an inline `config={...}` dict at `generate_content` and
    `generate_content_stream`, `"max_output_tokens": None` included; the SDK's camelCase
    `maxOutputTokens` counts as the bound, and its `None` does not.
  - `sql-fstring` (postgres) adds `.exec_driver_sql(...)`, `%`- and `.format()`-built strings handed
    to `.execute()`, `.exec_driver_sql()` or `text()`, and `text(...)` built on its own and executed
    later; another library's `.text()` (`st.text(f"...")`) is not matched. `sql-fstring-multiline`
    adds a CTE's `WITH name AS (`, but not prose such as "With the following context…".
  - `missing-fetch-redirect` (nextjs-react) flags options passed by name (`fetch(url, opts)`),
    which its comment had called a false positive while the rule passed it, and checks
    `window.fetch`, `globalThis.fetch` and `self.fetch`.
  - `missing-encode-uri` (nextjs-react) matched only a one-argument `fetch`: it now checks a
    template URL passed with options, and the same three receivers. It also stops flagging a value
    that opens the template when its name reads as a base URL (`` `${BACKEND_URL}/api/...` ``,
    any name containing url, base, origin, host, endpoint or server), which encoding would break;
    a base URL under another name is still flagged.
  - `window-open-noopener` (nextjs-react), the semgrep rule and its blocking grep twin, reads
    `noopener`'s own value as the HTML spec does: `noopener=0`, `noopener=no` and `x.noopener` no
    longer pass, and `'NOOPENER'` no longer fires. The semgrep rule also checks
    `window?.open`, `globalThis.open`, `self.open`, `const w = window; w.open(...)`, a features
    argument split across lines, and the bare `open(url, target)` unless `open` was brought in
    by `import { open }`, `import open`, a `const` destructure or assignment, or a `function
    open` declared before the call. After `=`, `noopener` is another feature's value, so
    `'x=noopener'` is flagged by both.

  If you carry a local sibling rule for one of these, it now reports what the shipped rule does
  too; retire it after you update.

## 2026-11-18 — v0.2.9, private phases 491–495

- **`v0.2.9`.** This snapshot is tagged `v0.2.9`, with a GitHub Release carrying this entry.
  The next bullet is an instruction; the rest are what changed, each a fix to shipped behaviour.
  `--ref` pins to it as it does to the earlier tags, once the tag is fetched into your clone.
- **Update the plugin and run `install.sh --update`: the plugin alone carries two of the four
  fixes.** The plugin update brings the first and the last in full: Step 2d's test record is skill
  text, and Step 6's lock release runs on `v0.2.8`'s `close_batch.sh`, whose change here is only the
  advice it prints. Nothing stops a close on the older scripts (measured: `v0.2.8`'s
  `close_arms.py` accepts the four changed `/review-close` step files' `loaded` lines). The two
  manual-smoke fixes are in `sysop/scripts/smoke_detect.py`, and `/sitrep`'s route for a kept batch
  lock is in `sysop/scripts/sitrep_survey.py`; until `install.sh --update` (or
  `sysop/scripts/sysop-update.sh`) refreshes them, a close asks its smoke questions as before.
- **`/review-close` stops halting a pure refactor whose test record names the suite it left
  unchanged.** Step 2d checked a `test <X> proves <Y>` record only against the diff, so a branch
  whose proof was an existing suite, deliberately run unchanged, read as "a test that wasn't
  delivered" and halted the close. The task schema has always allowed the named test to be existing
  or new. The record is now met when the diff adds or modifies the test, or when every test file X
  names is present at the branch tip (and any test or function it names is in that file); the close
  prints a line for each record met the second way, and its report's `Test decisions:` names them. Whether X passes is still the pre-merge
  verification's question, not this one's.
- **`/review-close` honours a smoke answer given for a branch an earlier close already landed.**
  Step 3c read a branch Step 2a approved as landed as merging, so an answer recorded to one of its
  manual-smoke sections at an earlier close was never used, and every consolidating close asked
  again with nothing saying the work had already merged. A matching recorded answer is now reported
  (`PREVIOUSLY ANSWERED:`); a signal with none is still asked, with an `ALREADY MERGED: PR #N` (or
  `in <branch>`) line in its block. A task that a branch still merging also links is asked there,
  unmarked. When the landed check cannot run, a `LANDED CHECK:` line says why and the signal is
  asked unmarked. The behaviour is in `sysop/scripts/smoke_detect.py`, so it reaches a close once
  `install.sh --update` refreshes the script; until then the close asks as before.
- **`/review-close` reads a task's manual-smoke procedure on every branch merging it.** When two
  approved branches both linked a task, Step 3c read the task body at the first one's tip only, so
  a procedure heading, or the whole body, that only the second branch carried was never seen and
  the close printed `NO_SMOKE_REQUIRED`. Each merging branch's tip is now read, and a section is
  asked once, naming the branch it came from. A task no approved branch links is now carried by a
  pending doc whose work merges with this close when one links it, so an answer recorded in a held
  or other not-merging doc no longer covers it. Both are in `sysop/scripts/smoke_detect.py`, so
  they reach a close once `install.sh --update` refreshes the script.
- **`/review-close` releases a review batch's lock once its `pr` close has merged.** Under `pr`
  policy Step 4b keeps each batch's `BATCH-<N>.lock`, park marker and claim directory until the
  merge lands, and nothing released them afterwards: they stayed until someone removed them by
  hand, and the batch went on reading as in flight. Step 6 now re-runs `close_batch.sh` from the
  default branch once the PR has merged, for the batches the tracker there reads finished whose
  branch has no live worktree (a batch claimed again while the PR waited keeps its lock), and
  checks that it made no commit; a split close's `report.md` carries the set as `Batches:`, and a
  hand-off written before that line names the command instead. The step reaches a close with the
  plugin. `install.sh --update` brings the matching `close_batch.sh` message and `/sitrep`'s route
  for such a lock: `close_batch.sh <N>` from the default branch, which also removes the park marker
  and claim directory, where its old advice was to `rm` the lock. A lock or claim directory an
  earlier close left is not released by this step; run `bash sysop/scripts/close_batch.sh <N>`
  from the default branch while the batch is still in `review_tasks.md` (an archived batch is not
  found there, so remove its files by hand).

## 2026-11-13 — v0.2.8, private phases 487–490

- **`v0.2.8`.** This snapshot is tagged `v0.2.8`, with a GitHub Release carrying this entry.
  The next bullet is an instruction; the rest are what changed, each a fix to shipped behaviour.
  `--ref` pins to it as it does to the earlier tags, once the tag is fetched into your clone.
- **The plugin update carries every fix here; `install.sh --update` refreshes only a doc.** No
  script under `sysop/scripts/` and nothing in the installer changed since `v0.2.7`, so a close on
  the older scripts runs the new skill text in full (measured: `v0.2.7`'s `close_arms.py` accepts
  the three changed `/review-close` step files' `loaded` lines). `install.sh --update` (or
  `sysop/scripts/sysop-update.sh`) brings `sysop/docs/WORKFLOW.md`'s restatements of the first two
  fixes in line with the skill.
- **`/review-close` stops reading staging as verified when the merge never deployed.** Step 5
  waited for the deploy build and checked a healthcheck URL, but nothing tied the two together: when
  the merge's deploy build failed, the platform kept serving the previous revision, the healthcheck
  answered 200, and a close could report staging verified for code that never shipped. Every item
  is now keyed to the merge commit's full SHA (the SHA a `direct` close pushed, or the `pr` close's
  squash). Step 5 lists the deploy builds for that SHA twice, the second time after the platform's
  usual start delay, and waits for every one: a failed build, or none at all, makes staging
  `broken` whatever the healthcheck says, and the smoke command and the healthcheck count only once
  every build succeeded. Where the platform shows which revision each deployed service is serving,
  a shown commit must be the merge commit or a later one containing it; without a commit, the image
  digest must come from a build of one of those, or else the revision must be created after the
  merge build started, which is marked `(by time)`. Step 8's `Staging:` row names the merge SHA and each service's revision (or `not
  shown`), and a `skipped` or `broken` row gives its reason. The step is skipped when no build
  appears and no deploy trigger covers the files the close brought in, which replaces the old
  "docs/config only" rule: a config file under a trigger's path filter now gets verified. The skill
  text arrives with the plugin update; `WORKFLOW.md`'s restatement of it arrives with
  `install.sh --update`.
- **`/review-close` no longer closes a published branch's own PR without a word.** Under the
  `pr` policy, a branch that was already pushed with its own PR open reaches `main` through the
  close's integration PR, and Step 6's remote branch delete then closes the branch's own PR as
  unmerged. Step 4a told the runner to comment on that PR first, but gave no command for it, and the
  integration PR the comment should point at did not exist until Step 4d. Step 6 now does it before
  each remote delete. It lists the open PRs in this repository whose head is the branch (drafts
  included), posts `Superseded by #<PR>: …` on each one that lacks it (the PR that carried the
  branch's commits), and reads the PR again. If any of that fails or is denied, or the comment is
  not there, the branch is kept and listed under Step 8's `Remaining:`. Step 8's `Superseded PRs:`
  row lists each PR that carries the comment. The post uses the `gh api` rule and the body file's
  `Edit` rule that every release tag seeds, so there is no new permission.
  This is skill text and arrives with the plugin update.
- **`/review-close` stops writing `[` and `]` into your changelog.** Step 4c's templates for the
  `PROJECT_STATUS.md` §6 line, the rotation into `CHANGELOG.md` and the bugfix bullet marked the
  task ids as optional with square brackets inside a literal template, and closes copied the
  brackets: `- [TASK-ID: ]summary`. Each template now spells out both shapes, with ids
  (`- <ID(s)>: <summary> (<original date>)`) and without (`- <summary> (<original date>)`).
  Lines already written that way are left as they are. This is skill text and arrives with the
  plugin update.

## 2026-11-12 — v0.2.7, private phases 482–486

- **`v0.2.7`.** This snapshot is tagged `v0.2.7`, with a GitHub Release carrying this entry.
  The next bullet is an instruction; the rest are what changed, each a fix to shipped behaviour.
  `--ref` pins to it as it does to the earlier tags, once the tag is fetched into your clone.
- **Run `install.sh --update` when the plugin updates to this snapshot, and do not wait for a
  close to tell you.** Most of the fixes below are in scripts under `sysop/scripts/`; the plugin
  delivers the skills, and only the bash installer's `--update` (or
  `sysop/scripts/sysop-update.sh`) delivers the rest. Unlike the last two snapshots, nothing stops
  `/review-close` at `begin`: `v0.2.6`'s `close_arms.py` accepts this snapshot's `begin` line
  (measured, exit 0), so a close runs on the older scripts without saying so. Until you update,
  its merge-policy reader is the old one, and a declared `pr` that a code-fence line hides still
  reads `direct`, which pushes the default branch (measured: with a ```` ```a`b``` ```` line above
  the section, `v0.2.6`'s `close_arms.py read-policy` printed `direct` and this snapshot's `pr`).
  The one stop is Step 2b's receipt check, which an older `review_pins.py` cannot run: a close
  whose conventions copy is above 10,000 characters stops there with `STOP: usage:` after both
  reviewer fleets have run, naming the update; a smaller copy is pasted and takes no receipt.
  `/sitrep`, `/claim-task` and `/auto-build` keep running on the older scripts, without the script
  half of their fixes. The update delivers the new `_ignored_link.py` beside the four scripts that
  import it (measured: an `install.sh --update` from `v0.2.6` to this snapshot). If you patched a
  script under `sysop/scripts/` yourself, `v0.2.6`'s last bullet says what the update does with
  your copy.
- **`/review-close` checks that a convention reviewer read the whole conventions copy.** Above
  10,000 characters, Step 2b writes the conventions once to `sysop/runtime/2b-conventions.md` and
  hands each reviewer the path (the security reviewer gets its map copy the same way). A copy can
  outgrow one file read, and a reviewer that read 30 lines of it, or only a read that failed for
  size, could still return `APPROVED`. The reviewer is now told to read the copy in pages and to
  give `READ: <N> lines, last: <the copy's last non-blank line>` with its verdict; the new
  `review_pins.py receipt` compares that line with the copy before anything is recorded. A missing
  or wrong receipt makes the verdict void: nothing is recorded for reuse, the close reports
  `VOID: <target> — …` with any violations the reviewer listed, and stops as a `BLOCKED` verdict
  does (under `--prepare`, it stops just that branch). A pasted copy, at or below 10,000 characters, needs no
  receipt. The fix-at-close re-check takes the same receipt, and a void one drops the fix commit.
  **The check lives in a script, so run `install.sh --update` with the plugin update:** with an
  older `review_pins.py`, the call prints `STOP: usage: …` and exits 2 (measured with `v0.2.6`'s
  script), and Step 2b stops there after both reviewer fleets have run, naming the update.
- **`/review-close --land` names a blocking finding even while a Codex review is running.** With
  `format: codex`, the reader acted on the summary comment before it read the reviews of the
  recorded head. A `P1` on that head beside a `Running` row read `VERDICT: WAIT`, then parked as
  `timed out: a Codex review is running`, and the finding was never listed. A blocking badge, a
  `CHANGES_REQUESTED` review or a finding with no badge on the head now parks at once and is
  listed, followed by a line saying a review is also running; under a summary the reader cannot
  parse, the same lines follow that park's own. A `CHANGES_REQUESTED` review is named in the
  lines. The gate app's `sysop/close-gate` check fails on such a head where it stayed pending,
  so an unattended land parks without waiting out the timeout. Every other head still waits on a
  `Running` row, and any `Running` row still holds the head; a head review with no inline
  finding is listed with that wait.
- **After a timeout, an attended `--land` prints the way on.** `land-check` prints a
  `RE-REQUEST:` line naming `python3 sysop/scripts/close_run.py re-request <run-id> <default
  branch>`, which posts the request again for the same head and restarts the timeout (none when
  the hand-off already holds a park record); the land's instructions and
  `WORKFLOW.md` say so. `re-request` itself is unchanged. Both bullets are in `close_run.py`, so
  they arrive with `install.sh --update`; with an older script the new instructions find no
  `RE-REQUEST:` line and change nothing. A hand-off record whose `blocking` list is not a string
  is refused.
- **A line like ```` ```a`b``` ```` no longer opens a fence for `/claim-task`'s `## Test
  decision` check.** CommonMark does not treat a backtick run followed by another backtick on the
  same line as a fence, but Step 8's reader, `/auto-build`'s copy of it, Step 8b's `questions.md`
  parser and `claim_record.py` did. The real section after such a line was hidden, so a compliant
  body read `MISSING` (the task `FAILED` under `/auto-build`), and replacing the section in place,
  as Step 8 says to, could not clear it. A tilde fence may still carry a backtick. The readers are
  skill text and arrive with the plugin update; the writer is `claim_record.py`, so run
  `install.sh --update` too: with the older script, a repair appends a second section below the
  hidden one, and the new reader grades that first, stale section.
- **`/review-close` no longer reads a declared `pr` merge policy as `direct` because of a code
  fence.** Its `CLAUDE.md` reader flipped a fence on and off at any line starting with ```` ``` ````
  or `~~~`, so a ```` ``` ```` inside a `~~~` block, a shorter run inside a longer fence, or an
  inline-code line such as ```` ```a`b``` ```` above the section hid a declared `pr` and read
  `direct`, which pushes the default branch. It now answers only when the file is unambiguous: it
  reads every `## Merge policy` line once with code fences taken into account and once ignoring
  them, and answers when the readings agree (or when a fence that never closes leaves the first one
  undecided). When they disagree, `/review-close` stops at `begin` (exit 2) and `close_batch.sh`
  asks for `--merge-target`, naming each line: a fenced `## Merge policy` is an example, not the
  setting, so keep one section outside any code block. **This can stop a close that ran before:**
  a quoted `pr` template with no real section, or one beside a real `direct` section, now refuses;
  so does a fenced `direct` example above or below a real `pr` section, and so does a comment in a
  code block that starts with `# Merge policy` (reword it). A file whose only line starting with
  `#` and the words `Merge policy` is one section outside every code block reads as it did. The same opener rule reaches `close_run.py`'s
  reader of the `## Second reader` and `## Unattended close class` sections, which refused a
  present section as missing. Both are scripts: with an older `close_arms.py` the old reader runs,
  so run `install.sh --update`.
- **The same inline-code line no longer opens a fence in six more readers.** The four identical
  copies of `review_tasks.md`'s batch parser (`/review-close`'s batch close, `/sitrep`,
  `/next-task` and the archive step) read the headings after such a line as fenced; the sub-agent envelope parser saw a phantom
  block and could lose a real envelope after it; `/security-audit`'s partition hid the map's
  sections after it, and its fence check, a plain toggle, now also requires the closer's
  character, length and indent. These are scripts: they arrive with `install.sh --update`.
- **`/document-work` finds a branch's `Doc-Work:` trailer on any of its commits, not the tip
  alone.** With nothing left to commit, Step 2 read the newest commit only. A commit made after the
  close-out commit, such as the one `/review-close` Step 2a makes for an ignored file the branch
  reads, then hid the trailer, and a re-run after Step 3b's stale-doc stop amended that commit or
  added a second, empty trailer commit. Step 2 now runs a short `python3` probe over the commits
  the branch adds to the default branch (the set `/sitrep` reads) and prints `CARRIED:`,
  `NOT CARRIED:` or `NO COMMITS:`. On `NO COMMITS:` it stops, and under `--non-interactive` the
  run fails, where it used to amend the default branch's tip. The probe is skill text, so the
  plugin update alone delivers it.
- **`/document-work` says where a condition that must hold before the merge goes.** Authors put
  one in the pending doc's `hold:`, which nothing reads until the merge is done. Step 3 now says
  to write it under a `## Before merge` heading or set `manual_smoke: true`, either of which makes
  `/review-close` Step 3c ask before merging.
- **The author-side pass no longer quotes a stale survivor range.** Its evidence that an author's
  all-killed battery means little said an independent battery then found "33 to 99 survivors";
  that was five early phases' counts. It now states the claim without a count: every time an
  independent battery ran after an author's all-killed one, it found survivors.
- **`/review-close` and `/sitrep` read a worktree's link to its own file as work.** An untracked
  symlink whose target is gitignored is tooling (a `.venv` link), not a pending change, and the
  main checkout answered that question for every worktree. It ignores `.claude/worktrees/` whole,
  so in a worktree there a link to the worktree's own tracked or new file read as tooling: Step 1a
  could classify the worktree merged, `/sitrep` read it clean, and Step 3b's link removal kept the
  link as work. A target inside the worktree, or inside a `--clone` claim's clone, is now asked of
  that workspace, and any other target of the main checkout; the five readers share one rule. A
  link to anything the workspace itself ignores (its own `.venv/` or `build/`) now reads as
  tooling, where a worktree outside the main checkout or a clone read it as a pending change, and
  Step 3b removes the link, never its target, before the unforced `git worktree remove`. A target
  is judged where it resolves, so in any workspace, the main checkout included, a link chained
  through another link into an ignored directory now reads as tooling too, where it read as a
  pending change. These are scripts, with a new
  `_ignored_link.py` beside them: they arrive with `install.sh --update`.

## 2026-11-09 — v0.2.6, private phases 476–481

- **`v0.2.6`.** This snapshot is tagged `v0.2.6`, with a GitHub Release carrying this entry.
  The next bullet is an instruction; the rest are what changed, each a fix to shipped behaviour.
  `--ref` pins to it as it does to the earlier tags, once the tag is fetched into your clone.
- **Run `install.sh --update` when the plugin updates to this snapshot.** Most of the fixes below
  are in scripts under `sysop/scripts/`, and several change a skill's text together with the
  script it calls. The plugin delivers the skills; only the bash installer's `--update` (or
  `sysop/scripts/sysop-update.sh`) delivers the rest. Until you run it, every `/review-close`, in
  every mode, stops before Step 1: `close_arms.py begin` exits 2 and says the skill and
  `sysop/scripts/` are from different versions, with the update command (measured with
  `v0.2.5`'s `close_arms.py` under this snapshot's `begin` line). `/security-audit` writes its
  residual sweep as `not assessed` and names the update command, as its bullet below says.
  `/sitrep`, `/claim-task`, `/auto-build`, `/codebase-review` and `/daily-summary` keep running
  on the older scripts, without the script half of their fixes. If you patched a script under
  `sysop/scripts/` yourself, read the last bullet before you update.
- **A worktree holding only tooling links no longer reads as live work when a link's name needs
  quoting.** `git status --porcelain` quotes a name with a space, a double quote, a backslash, a
  control character or a non-ASCII byte (`?? "café"`), and five readers took the quoted string as
  the path: `/sitrep`'s dirty and live-work checks, `/review-close`'s Step 1a worktree classes and
  its clone sync, and Step 2a's landed check. A symlink to an ignored target (a linked `.venv`, say)
  with such a name read as uncommitted work, so the worktree read dirty and a landed branch read
  not landed. They now read `git status --porcelain -z`, which quotes nothing. The same readers also stopped
  missing real work: a `status.showUntrackedFiles=no` in the worktree's config hid an untracked
  file from four of them, and `/sitrep` read a worktree whose `.git` link is gone as clean. The
  fixes are in `sysop/scripts/`, so they reach an install with `install.sh --update`.
- **`/security-audit` and `/codebase-review` match a map glob exactly.** Their coverage checks
  matched files to map sections by directory prefix and extension, so `src/*.py` also covered
  `src/a/b.py`, and the stale-section sweep handed `api/routes/**/*.py` to `git ls-files` as a
  plain pathspec, which has no `**` and flagged a section whose files sit directly in
  `api/routes/` as stale. Both now resolve each glob with git's `:(glob)` magic, in one
  `git ls-files` command that prints the unmatched files, the same resolution `/security-audit`'s
  residual partition uses. A brace list (`*.{ts,tsx}`) is expanded first, and a literal `[id]`
  directory in a map glob must be written `\[id\]`. Skill text only.
- **`/claim-task`, `/auto-build` and `/daily-summary` lose three shell blocks Claude Code's
  `dontAsk` mode refused.** Each guarded a placeholder with `case … esac` and `exit`, which
  `dontAsk` denies whatever rule is seeded (measured on Claude Code 2.1.319). Each is now one
  admitted call. `/claim-task`'s test-decision read-back is the
  line `/auto-build` already ships: an unsubstituted path now stops with
  `STOP: operand … is empty or not substituted` and exit 3, and a missing file with
  `STOP: no such file`. Both read-backs now say to read the output, not the exit status: a
  `grep` that finds no heading can come back as a success with only the `OK:` line. `/auto-build`'s artifact directory and `/daily-summary`'s dates are
  computed in a `python3 -` call, so `/daily-summary` now needs the `Bash(python3 -:*)` rule the
  template seeds. Skill text only. The read-back still cannot run headless when the claim's
  worktree sits outside the project, as the default `../` placement does: `dontAsk` denies a
  `grep` there. `/auto-build` as a whole stays unsupported under `dontAsk`: its executor edits
  the project's code, and its orchestrator still runs other shapes `dontAsk` denies.
- **`/review-close` merges a branch only at the commit it reviewed, or on your answer.** Step 4
  merged whatever the branch pointed at when it got there, so a commit made to an approved branch
  after Step 2 read it (by a session that still owned the branch, say) landed with no review.
  Step 2a now records each branch's commit, a resume records the one its prepare reviewed, and
  Step 4a compares before the merge. When the branch has moved, an attended close shows you the
  new commits and asks whether to merge them, and lists them on Step 8's new
  `Merged after review:` row if you do. Under `--headless` or `--unattended` it skips the branch
  (4a-SKIP), which waits for the next close's review; when it was the only approved branch, the
  close then stops at its merged-tree check, before anything is pushed, as after any skipped
  branch. The PR-reuse shape checks the same thing
  before it reuses a branch's PR. A `--resume` of a prepare made before the update has no record of
  what that prepare reviewed, so it asks about (or, unattended, skips) every branch. The skill text needs this snapshot's `sysop/scripts/`: until
  `install.sh --update` delivers them, every `/review-close` stops at `close_arms.py begin`, which says the skill and `sysop/scripts/` are from different versions
  and names the update command.
- **`/sitrep` reads a `Review Ready` batch's pending doc, and routes a batch a stopped close
  merged.** A batch whose header reads `Review Ready` was sent to `/review-close` without its
  pending doc being read, so a doc older than the branch's last commits met the close's
  stale-doc refusal. `/sitrep` now measures that doc as it measures an in-progress batch's and
  sends a stale one to `/document-work` first; `--json` gains a top-level `review_ready_stale`
  list, and `review_batches` is unchanged. A batch whose branch a `direct` close merged before
  stopping short of marking the batch `Merged` read as "continue work; 0 of N tasks…"; it now
  reads `merged, close pending` and routes to `close_batch.sh <N>`, then `/review-close`, whether its
  header reads `In Progress` or `Review Ready` (`--json` lists the latter in `review_ready_merged`);
  without its lock, the remedy is that route rather than a re-claim or `--release`. After a
  close that kept a batch branch for a pending doc, `/sitrep` advised `git branch -D` on that
  branch and reported nothing to do; it now names the doc, and the `hold:` step when there is one.
  The fixes are in `sysop/scripts/`, so they reach an install with `install.sh --update`.
- **`/claim-task` keeps chaining to `/document-work` after a clean UI-verify skip.** Step 8 held
  the chain back on "a UI-verify note flagging pending manual checking", which read a
  dev-server-not-running skip the same as a skip that leaves a page for a person to check. It now
  names the two catalogue rows that leave the check to a person (every changed path auth-gated
  or deferred; Playwright unavailable), and says the other two do not stop the chain. The
  executor now reports any UI-verify note verbatim, Step 8 prints it and says when it held the
  chain back, and `/auto-build` copies it into the task's notes. Skill text only.
- **`/security-audit`'s residual sweep covers Step 1's manifest, not the whole repository.**
  `security_partition.py` built its own file list from `git ls-files`, so the residual agents
  were sized and spent on files Step 1 excludes: in one consumer's measurement, 62 of the 100
  files the default sample handed out were markdown. Step 1 now writes its manifest to
  `sysop/runtime/audit-scope.txt`, Step 3-0c passes it as the required `--manifest-file`, and
  Step 3c reuses it as written. The script refuses a path listed twice or one git does not
  track, rather than counting it; a name git prints C-quoted (`"caf\303\251.py"`) counts as the
  file it names. A map glob with a brace list (`*.{ts,tsx}`, or `{<api module>,lib}/*.py`, whose
  real alternative bound nothing) or a leading `/` now binds its files, where before they fell
  to the residual. Until `install.sh --update` delivers the new script, Step 3-0c's call fails on
  the unknown flag, and the skill writes the residual as `not assessed` and names the update
  command.
- **`/review-close` no longer removes another session's worktree or branch.** Step 2b's leak
  check, run after the review agents return, listed everything under `.claude/worktrees/` and
  every change to the main checkout's branches and config as this close's leak, and its remedy
  removed the worktree and deleted the branch. A worktree another session made on its own branch
  during that window, with one unpushed commit, lost that commit: the worktree and branch both went
  without complaint. A commit in a sibling claim worktree failed the check too, read as this
  close's agents moving a branch, which the arm said to revert. The check
  now sorts what it finds by whose it is. Ours is a `worktree-agent-*` branch or a worktree whose
  path the runner recorded from an agent's completion notice, and only ours is removed, by a new
  `review_pins.py reap`. It discards uncommitted files only in a recorded worktree, and lists
  them first; it deletes only an agent's own `worktree-agent-*` branch made during the review,
  never another branch an agent's worktree holds (a claim's, the default branch, or one another
  session made). Anything else new is `FOREIGN:` and never removed: an attended close asks whether
  to continue, and `--prepare`, `--headless` or `--unattended` reports it on Step 8's new
  `Left by 2b:` row and continues. A worktree or agent branch there before the review is
  `PREDATES:` and no longer reads as a leak, and a worktree a running agent's process has locked
  is `LOCKED:` and left. The remedy had also prescribed `git worktree remove` on the usual leak,
  an agent that wrote a scratch file, which git refuses without `--force`. Step 2a no longer
  skips, without a word, a branch under `.claude/worktrees/` that has commits of its own: an
  attended close asks whether to review it, and any other skips it and says so. It still skips
  `worktree-agent-*` branches and empty ones. The fix is in the skill and `sysop/scripts/`
  together, so it reaches an install with `install.sh --update`; until then
  `close_arms.py begin` refuses, as the reviewed-commit entry above says.
- **`install.sh --update` says when upstream changed a script it keeps for you.** An update keeps
  a `sysop/scripts/` file you modified (unless `--accept-upstream` names it), and it printed the
  same `⚠ preserved:` line whether upstream had left that file alone or rewritten it since your
  last install. So a locally patched script could be kept through a release that changed it, and
  the update exited 0 with a copy the refreshed skills no longer matched. Each kept file now
  reads `upstream unchanged since then` or `upstream ALSO changed it since then, and your copy
  lacks that change`; the summary marks each row, counts the changed ones, and prints a
  `git diff` line per file that shows upstream's change (under `--ref`, against your source clone
  and the pinned commit). A modified copy already identical to the new one reads
  `✓ matches upstream:` and is no longer listed as kept (it is rewritten with the same bytes).
  Otherwise the same files are kept, and the exit status is the same. The installer runs from your Sysop source clone, so
  this applies on the update that delivers this release: if you patched `review_pins.py`
  locally, that update marks it changed (`/review-close` rewrote it, above). A kept older copy
  has neither `own` nor `reap`: Step 2b's `own` fails on every close that spawns a reviewer
  (reported, and the close goes on, with nothing recorded as this close's), and a close whose
  leak check fails stops in Step 2b's leak arm, which the older `check` fails for any worktree
  under `.claude/worktrees/`, another session's included.
  Take upstream's copy with `--accept-upstream sysop/scripts/review_pins.py`.

## 2026-11-07 — v0.2.5, private phases 469–475

- **`v0.2.5`.** This snapshot is tagged `v0.2.5`, with a GitHub Release carrying this entry.
  The next bullet is an instruction; the rest are what changed, each a fix to shipped behaviour.
  `--ref` pins to it as it does to the earlier tags, once the tag is fetched into your clone.
- **Run `install.sh --update` when the plugin updates to this snapshot.** Most of the fixes below
  are in scripts under `sysop/scripts/` or in the packs' check fragments, and several change a
  skill's text together with the script it calls. The plugin delivers the skills; only the bash
  installer's `--update` (or `sysop/scripts/sysop-update.sh`) delivers the rest. Until you run it,
  every `/review-close`, in every mode, stops before Step 1: `close_arms.py begin` exits 2 and
  says the skill and `sysop/scripts/` are from different versions, with the update command
  (measured with `v0.2.4`'s `close_arms.py` under this snapshot's `begin` line). The later stops
  two of the bullets below describe, at Step 2a and Step 3b, sit behind that one. `/sitrep`,
  `/next-task`, `/auto-build`, `/auto-fix`, `/auto-judge` and `/pr-dependabot` keep running on
  the older scripts, without the script half of their fixes.
- **`/sitrep` sees the work in a `--clone` claim.** A claim made with `claim_task.sh --clone`
  read `planning` for its whole life, before and after a push: the survey counted the branch in
  the main checkout, where it stays at the point it was cut. It now counts in the claim's own
  clone when the lock's workspace is one, and falls back to the main checkout's remote-tracking
  copy of the branch when the local branch is gone. A clone whose own default branch is missing is
  counted in the main checkout, as before. The count is in `sitrep_survey.py`, so an install
  that has not run `install.sh --update` still reads `planning`.
- **`/sitrep` and `/next-task` put their report in the reply.** `/sitrep` told the agent the human
  was already reading the same screen, which is false (a command's output is shown to the agent,
  not reliably to the human), and an agent that believed it could reply with nothing. Both skills
  now say to put the script's output, verbatim and complete, first in the reply, in one fenced
  code block, with any line of the agent's own after it. Skill text only: the plugin update
  carries it, and a bash-installed copy takes it with `install.sh --update`.
- **`/auto-build` re-reads the test-decision record of a task it recovered.** A task whose
  executor returned no readable envelope can still count as executed when its commit and pending
  doc landed (`EXECUTED (envelope-recovered)`); its `## Test decision` record was then never
  read back, though that executor is the one least likely to have checked it. The recovery now
  runs the same read-back as an executed task, and fails the task if the record is missing,
  still the template, absent from the branch, or unreadable. Skill text only.
- **`/pr-dependabot --execute` no longer closes unrelated PRs as superseded.** A PR whose title
  the classifier cannot read for a version (Dependabot's default `Bump X from A to B`, with no
  `chore(...)` prefix, is one) was grouped with every other such PR, so `--execute` closed all
  but one of them as "superseded". A PR with no target version, or a grouped title (`bump a
  and b …`, with or without versions), is never part of a duplicate set now. An install that has not run `install.sh --update` still has the old script and still
  closes them.
- **`/pr-dependabot` checks whether GitHub can already merge for you.** It reads the repo's
  native auto-merge setting and prints `native auto-merge: allowed`, `not allowed` or
  `unknown (<reason>)` with every plan. When it is allowed, the skill asks an explicit question
  before `--execute` merges anything, since the sweep would be a second merge actor, and it no
  longer suggests retiring an auto-merge workflow. A setting it cannot read is `unknown`, and
  the sweep runs as before. With no `--repo`, it reads the repository (and host) the listed PRs
  belong to, and `--repo` also takes a URL. `--json` is now an object (`native_auto_merge`, `plans`) rather than
  a list. With the plugin updated and the scripts not, the old script prints no reading line and
  the skill treats that as `unknown`; run `install.sh --update` with the plugin update.
- **The python and postgres packs' grep checks skip test files by name, not by substring.** Five
  checks (`sql-fstring` and `missing-writer-engine-guard` among them, both critical) excluded
  `*test*`, which skipped production files such as `stress_test.py` and `latest_rates.py`. On
  macOS it was worse: the system grep matches that glob against the whole path, so a checkout
  under any directory containing "test" (`latest/`, a user named `tester`) ran these checks
  over nothing and reported 0 findings. They now exclude `test_*.py` and `conftest.py` and the
  `tests/` and `test/` directories. A `.py` file named `*_test.py` outside those directories is
  now scanned, and production code inside a directory named `test/` or `tests/` no longer is. The nextjs-react `createobjecturl-leak` check's `*__tests__*` glob, which skipped
  nothing on Linux, is now a directory exclude. `.claude/checks.yml` is rebuilt from the packs
  by `install.sh --update`, so a plugin update alone does not change it; an entry overridden in
  `.claude/checks.project.yml` keeps the glob you wrote there.
- **`run_checks` with a relative `--repo-root` finds grep matches again.** It resolved each
  `paths:` entry from the current directory and then ran grep from the root, so every grep check
  read `executed` with 0 findings. `run_checks.sh` passes an absolute root and was not affected.
- **Shell scripts no longer miss a match early in a large input.** Under `set -o pipefail`, a
  `| grep -q` that stops reading at its first match can make the writer fail, and the pipeline
  then reads as no match. `install.sh`'s report of armed hooks and settings that still name the
  old `scripts/` paths, and `self_check.sh`'s armed-hook check, missed a match on the first line
  of a file from about 24 KB on macOS (missed 20 of 40 times at 24 KB, every time from 48 KB); a batch claim read its batch as not found in a tracker of 1,500
  batches (it held at 700); and `pre-merge-commit-python.example` could skip pytest on a large
  merge. Each now reads its input to the end. The `pre-commit-python.example` hook's multi-line
  `logger.*(…, exc_info=True)` check, which had never fired, now warns when a call left open on
  one added line has `exc_info=True` on the next added line of the same hunk. The examples are not installed: a copy you armed keeps its old text.
- **`/review-close` reviews a branch from where it left either copy of the default branch.**
  Step 2's diffs ran three dots from local `main`, so a local `main` behind `origin` handed the
  reviewers the upstream commits a branch was cut over as the branch's own: extra findings, a
  docs-only skip lost to someone else's code, and more agents spawned. Worse, a branch that
  removed a line one of those upstream commits added showed no change to that file, so every
  Step 2 gate could pass it unseen. Each branch's diffs, its commit list, its ignored-file check
  and its verdict key now start at its newest common ancestor with `main` or `origin/main`
  (`feature_branch.py base`), at its merge-base with `origin/main` when there are two such
  ancestors, and at its merge-base with `main` when there is no `origin/main`. A branch cut from
  a local-only `main` commit still leaves that commit to the unpushed-main review. The first
  close after you update re-runs every Step 2b gate once, because the verdict key covers Step
  2b's text, which this changes. Run `install.sh --update` with the plugin update. Behind the
  stop at `close_arms.py begin` (second bullet), the older `feature_branch.py` would stop the
  close at the first `feature_branch.py base` it runs (Step 2a's first command, or a resume's
  re-run of Step 2b): it prints a usage line that does not list `base`, and exits 2. The skill's instruction to run `sysop-update.sh` when a script is missing
  now names `--yes` for a non-interactive shell.
- **A dry run's closing line names `--yes` when the apply would need it.** An apply with no
  terminal (an agent's tool call, CI) stops at `Proceed?` and exits 1 without `--yes`, and the dry
  run said only "Re-run without --dry-run to apply." It now adds "and with --yes" when no terminal
  can be opened or `--yes` was given, at the fresh, `--update` and `--adopt` closing lines and in
  the dirty-source remedy's printed `--ref HEAD` command. The install docs say `--yes` is required
  in a non-interactive shell; it is not remembered between runs.
- **`run_checks` no longer calls a baseline entry dead when semgrep or grep skipped its file.**
  semgrep's directory scan skips `vendor/`, `build/`, `dist/`, `node_modules/` and the rest of its
  built-in ignore list (when you have no `.semgrepignore`) and any file over 1,000,000 bytes, and
  grep does not quote a match in a file it reads as binary (a NUL byte, for one). The stage still
  read `executed`, the stale-entry warning named those entries, and `--update-baseline` deleted
  them. semgrep and grep now each name the files once per run, the warning lists their entries
  apart as not judged, and
  `--update-baseline` and `--migrate-baseline` keep them. A semgrep rule that times out on a file
  now makes the stage `degraded` and names the file, where it read `executed`. GNU grep's binary
  notice, printed on stderr, is now read too. A consumer with large non-code files sees one more
  warning line per run.
- **`/auto-fix` and `/auto-judge` recompute batch overlap every run.** They trusted a present
  `Overlap:` tag, so a wrong `none` sent conflicting batches into the parallel lane. A batch now
  runs in parallel only when its tag is `none` and the recompute, over every open batch, agrees;
  otherwise it runs sequentially and the plan table shows both values. A batch with no tag now
  always runs sequentially. Run `install.sh --update` with the plugin update: the skills' new
  step reads only the tracker, so it runs on older scripts, and the `run_checks` change arrives
  only with the update.
- **`/review-close` checks the main checkout for edited tracked files before it moves anything.**
  An uncommitted edit there, such as the `SYSOP_ISSUES.md` entry a close's friction capture leaves,
  made Step 4a's rebase, a dropped close-time fix and Step 6's re-sync refuse partway through,
  after Step 3b had already removed the approved worktrees. Step 1b now lists any such file
  (`git_check.py tracked-clean`), with any untracked files the commit would leave out, and asks:
  commit them as their own `docs:` commit, which Step 2 then reviews with the other unpushed main
  commits, or stop. It offers only the stop when the checkout is not on the default branch, or
  when an edited `tasks/index.yml` sits beside an untracked task body. An unattended run stops
  and reports them, and never commits. A `--resume` whose Step 1 makes that commit now re-runs
  Step 2c on it as well as Step 2b. Step 3b checks again before the first worktree is
  removed, and stops on an edit made while the reviews ran. Run `install.sh --update` with the
  plugin update: until you do, the close stops before Step 1, at `close_arms.py begin`, with
  "the skill and sysop/scripts/ are from different versions".
- **`/review-close` stops refusing a held doc whose branch a close rebased.** A close rebases each
  branch it merges, so a doc it held recorded a `branch_tip:` that is no longer an ancestor of the
  branch. The next close counted the merge target's commits and the rebased copies as drift
  (`PENDING-DOC STALE`, exit 6). Step 3b now finds the doc's commits on the branch by patch, as one
  run in their order, and counts only what came after that run, so real work after the rebase
  still refuses. What sits under the run must be the merge target's (the default branch, its copy
  on `origin`, or a `pr` close's recorded head), so work slipped in under the doc's commits
  refuses too. When any of
  that cannot be proven, after an amended commit for example, it refuses as before. A commit
  reworded after `/document-work`, its change untouched, no longer refuses.
- **An older held doc beside a newer one is no longer stale.** When a close holds a doc,
  `/document-work` writes a `<name>--<n>.md` beside it for later work. Step 3b now reads the pair
  as one set: the older doc prints `PENDING-DOC COVERED:` and goes on when the newer one is
  current, including after a later close has rebased both. Before, re-running `/document-work`, the only remedy the refusal named, wrote another
  sibling and could not clear it.
- **`/sitrep` agrees with the close on both.** Its "pending doc stale" state uses the same
  measurement and reads the branch's docs as one set, so it no longer sends you to
  `/document-work` over a doc the close collects, or calls a branch ready that the close refuses.
- **A branch with no workspace runs the same test.** Step 3b applied the staleness test by hand
  when no workspace was found. It now runs `pending_doc_collect.py staleness "<branch>"`, which
  carries both fixes above. Run `install.sh --update` to get the script and the new
  `_doc_drift.py` it imports. Behind the stop at `close_arms.py begin` (second bullet), the
  step's new call would exit 2 (usage) on the previous script, which the step reads as "stop".
- **Calls that can wait on the tracker lock pass a Bash timeout.** The lock's 120 s wait equals
  Claude Code's default Bash timeout, so a call that waited it out was killed before it could
  print who held the lock. `/claim-task`, `/auto-build`, `/auto-fix`, `/auto-judge` and
  `/review-close` now tell the agent to pass `timeout: 300000` on each such call they make. If you
  raise `SYSOP_TRACKER_LOCK_WAIT` past about four minutes, those calls can again time out first.

## 2026-11-05 — v0.2.4, private phases 464–468

- **`v0.2.4`.** This snapshot is tagged `v0.2.4`, with a GitHub Release carrying this entry.
  The next bullet is an instruction; the rest are what changed, each a fix to shipped behaviour or
  to a page that said something the code does not do. `--ref` pins to it as it does to the earlier
  tags, once the tag is fetched into your clone.
- **Run `install.sh --update` when the plugin updates to this snapshot.** Most of the fixes below
  are in `install.sh`, the `pre-merge-commit` skeleton and its example, and scripts under
  `sysop/scripts/`. The plugin delivers the skills; only the bash installer's `--update` (or
  `sysop/scripts/sysop-update.sh`) delivers the rest, so until you run it those fixes do not reach
  you. One fix changes a skill's text with its script: Step 2b's new text runs with the previous
  `convention_size.py`, which measures as it did before, fenced headings included.
- **Three pages stop contradicting the code.** The README said no release tag existed, so a
  `--ref` pin meant a commit SHA; `v0.2.0` through `v0.2.3` are tagged, and `SECURITY.md` lists
  them. The README's deterministic-enforcement bullet now says who demotes a stale rule:
  `/codebase-review` brings it to you from the review rounds' false-positive ledger, and no script
  does it. `docs/history.md` called the source project's 78 promoted conventions "shipping as
  packs", but 78 is what that project promoted, and the packs were mined from it. The repo layout
  in `docs/install-and-update.md` counted the postgres pack's Semgrep rules as 2; it ships 3, two
  of them in one file.
- **`validate_tasks.py` runs in CI.** Its in-progress lock check reads `sysop/runtime/locks/`,
  which is runtime state and never committed, so in CI every in-progress task failed and there
  was no way to turn the check off. `--skip-lock-checks` turns off that check, Invariant 9, and
  nothing else. Every run that passes it prints a line saying lock state was not read, `--quiet`
  included, and the exit code is unchanged. Don't pass it locally or in the pre-commit hook,
  where the locks exist. The validator also now warns about a `completed_date` on an open,
  in-progress or deferred task, which nothing reads, and names an unquoted date on a done task
  instead of calling it missing. `tasks/schema.md` now says what the validator does: a done task
  without a date gets a warning, not an error.
- **A model-role check that skipped something says so in the update's output.** The check and
  the rewrite under `--update` both skip a file they cannot read, such as a non-UTF-8 note of
  your own under `.claude/skills/`. Both reported the skip when run by hand, and the installer
  then dropped the report, so a passing update said nothing about it. They also missed a folder
  they could not open: its files were dropped without a word. And on Python 3.13 and older, a
  folder that could be listed but not entered crashed the check, which the installer reported as
  an invalid mapping. Now an unreadable file or folder is counted, a folder as a folder, and
  the update prints a warning naming it and writes the count into its summary.
- **`run_checks` warns about a `severity` it does not know.** A value outside `low`, `medium`,
  `high` and `critical` used to appear in the report as typed, with nothing to say it was a
  typo. Each such check now draws one `warn:` line on stderr per run, naming it and the value. The run
  is otherwise unchanged, so a private severity word in your own overlay keeps working. Case is
  ignored, and a check with no `severity` is still `medium`.
- **`/review-close` measures your `CLAUDE.md` convention sections correctly.** Step 2b measures
  the sections to choose between pasting them into every reviewer prompt and writing them once.
  The measurement read a `## ` line inside a fenced example as a heading, so a fenced heading
  inside a real section cut it short, which could put a large section on the paste arm, and a
  heading quoted only in an example counted as the section. It also measured only the first of two
  same-named sections, scored a heading with a trailing space as 0, and did not end a section at
  a following `# ` heading. All five are fixed, with the fence and HTML-comment reader the
  security cut beside it already uses, and the heading forms CommonMark allows (two spaces after
  `##`, a closing `##`) now count. A fence that never closes is reported, and so is a section name
  found only inside a fence, which is how a forgotten closer above a real section looks. A file
  without these shapes measures as before.
- **`--update` no longer calls your own layer files' output a local edit.** Its pre-overwrite
  check warned "committed local edits in managed paths … consumer-added content will be lost" in
  three cases where nothing was lost: on the first update after you added a role override to
  `.claude/served_models.local.yml`, which listed the skills the override moves; on every update
  after a `.project.*` overlay had been applied, which listed the base map; and on every update
  with a `.claude/substitutions.project.yml`, which listed `checks.yml`. The check now rebuilds
  the previous install with your layer files, both as they stand and as they were committed when
  each path was last written. Content they produced matches, and a hand edit is still reported.
  Two cases still warn once: the first update with a layer file you have not committed (commit
  it before you run the update), and the first update after a promotion was written into a base
  map and its overlay. The check also now finds your edits when the install target is a
  subdirectory of its repository. Before, it read the repository root's files instead of the
  target's.
- **The `pre-merge-commit` skeleton's pytest block, and its worked example, run the main
  checkout's venv.** Both looked for `.venv` at `git rev-parse --show-toplevel`. In a linked
  worktree that holds the protected branch, that is the worktree, which has no `.venv`, so pytest
  ran on whatever `python3` was first on `PATH`, and a failing suite could pass. From a linked
  worktree, both now find the main checkout through `git rev-parse --git-common-dir`, then this
  checkout's own `.venv`, then `python3`. The example also no longer exits on macOS's bash 3.2
  when there is no `.env`: under `set -e`, a `source` of a missing file ended the hook even with
  `|| true`.

## 2026-11-02 — v0.2.3, private phases 458–463

- **`v0.2.3`.** This snapshot is tagged `v0.2.3`, with a GitHub Release carrying this entry.
  The next bullet is an instruction; every change after it fixes a defect in shipped behaviour.
  `--ref` pins to it as it does to the earlier tags, once the tag is fetched into your clone.
- **Run `install.sh --update` when the plugin updates to this snapshot.** The fixes below are in
  scripts under `sysop/scripts/`, and some change a skill's text with them. The plugin delivers
  the skills; only the bash installer's `--update` (or `sysop/scripts/sysop-update.sh`) delivers
  the scripts, so until you run it the fixes do not reach you. A newer skill over an older script
  can also fail without saying so: the unattended hold and stop below, run against the previous
  `close_run.py`, exit 0 and record the reason as `-`.
- **An unattended `/review-close` records a hold or a stop whose reason quotes code.** Its
  prepare held a branch the convention gate blocked, and its night recorded a durable park, by
  passing the reason inside double quotes to `close_run.py hold` and `stop`. The gate's text
  usually carries backticked identifiers: under `--permission-mode dontAsk` the hold was
  measured denied, and the stop's same shape falls to the same rule, so the hold or the
  `STOPPED` marker was never written, and any other mode ran the backticks as
  a command. Both now pass the reason on stdin through a quoted heredoc (`close_run.py hold
  <run-id> <branch> - <<'SYSOP_REASON_EOF'`), measured admitted under `dontAsk`, and the text is
  recorded intact, on one line. Step 8 now names `close_run.py unhold <branch>` and leaves its note to you.
- **`/review-close` no longer removes a worktree that has moved to another branch.** Step 3b
  took a lock's recorded workspace whenever the directory existed. A worktree since switched to
  another branch was then treated as this branch's, and Step 3b preserved, collected from and
  removed it; a leftover plain directory stopped the close at the collect. A lock's workspace now
  counts only when it is still the branch's checkout: a worktree standing on the branch, or a
  clone that still holds the branch (a finished clone back on the default branch still counts).
  The main checkout of a `--branch` claim is still recognised; otherwise the sibling search runs
  as if the lock named none.
- **`close_run.py re-request` waits for GitHub to see your push.** Run straight after the push,
  it refused because GitHub still reported the old PR head. It now re-reads the PR, 6 times
  5 seconds apart by default (`SYSOP_PR_HEAD_WAIT_TRIES`, `SYSOP_PR_HEAD_WAIT_SECONDS`), while
  GitHub's head is an older commit of your branch; anything else still refuses at once.
  `hand-off` waits the same way when it reuses an existing PR.
- **`close_run.py re-request` no longer asks the second reader twice after a failed hand-off
  request.** When the hand-off's request failed in a way that may have posted the comment anyway
  (a timeout, a reply with no id), a retry posted it again. It now takes an identical comment
  posted since the hand-off opened as that request, as long as the branch has not moved since.
- **The ignored-file check stops flagging tool caches and comments.** `ignored_refs.py` (Step 2a
  step 3a, `/claim-task`, `/auto-build`) no longer reports a file under a cache or build-output
  directory (`.pytest_cache/`, `__pycache__/`, `node_modules/`, `dist/`, `build/` and the rest of
  the list the copy already skips), nor a reference on a line that is only a comment. An ignored
  file your code reads from under, say, `build/` is no longer reported: keep such data elsewhere.
- **A close, `clear_user_action.py` and `backfill_completed_dates.py` no longer lose a concurrent
  claim.** Each rewrote `tasks/index.yml` without the tracker write mutex the claim path takes,
  so a claim committed between one's read and its write was undone, with every command reporting
  success. All three now take the mutex: `/review-close` Step 4c from its read until the rewrite
  is staged, `clear_user_action.py` from its read to its write, and `backfill_completed_dates.py`
  after its history scan, refusing, having written nothing, if the index changed while it
  scanned. A writer that waits past `SYSOP_TRACKER_LOCK_WAIT` (120 seconds by default) refuses
  and changes nothing.
- **The closed-task check names a re-added body the target has since deferred.** A branch that
  adds `tasks/open/T-5.md` and replays after the target moved that task to `tasks/deferred/`
  rebased cleanly and left two live bodies for one task. `/review-close` Step 4a and the push
  guard's closed-task check now print a `CLOSED TASK RE-ADDED:` line for it (`deferred it at`, or
  `undeferred it at` for the reverse move) and route it as they route a re-added closed body.
- **`/review-close` Step 2e stops reporting `/claim-task`'s files absent on every `/auto-build`
  close.** The claim-artifact report judged each run against `/claim-task`'s five files, so an
  `/auto-build` cycle always listed `planner-integrity.md`, `review.md` and `outcome.md` absent.
  A cycle is now judged against the three files `/auto-build` writes (`plan.md`,
  `classification.md`, `revised-plan.md`); a `/claim-task` run reads as before.
- **`close_batch.sh` no longer closes a batch you did not type.** A batch number too long for the
  shell's arithmetic wrapped silently: `18446744073709551623` closed and committed Batch 7. A
  number of more than 18 digits, after leading zeros, is now refused before anything is written,
  and `batch_work.sh` refuses the same lengths, so it never claims a batch `close_batch.sh` cannot
  close.
- **A batch claim interrupted during its commit is no longer resumed as if it had landed.** A
  Ctrl-C or hang-up while `batch_work.sh`'s claim commit ran left the batch `In Progress` on disk
  and uncommitted; a re-run "resumed" at exit 0 and never committed it. The re-run now refuses
  and prints the two ways out, which work from any directory: commit the flip to keep the claim,
  or restore the file and `--release`.
- **`batch_work.sh --release` no longer removes a worktree it did not create.** It removed
  whatever worktree held the batch branch. It now removes one only at the batch's advertised path
  or the lock's recorded workspace; anywhere else needs `--force`. A registration whose directory
  is gone is still cleared without it.
- **`batch_work.sh` and `close_batch.sh` refuse a symlinked `review_tasks.md`** instead of
  replacing the link with a regular file and committing it while the real file kept its old
  status. A `close_batch.sh --dry-run` still reads through the link.
- **`batch_work.sh 007` claims batch 7**, as `close_batch.sh 007` already closed it; it read
  "not found" before. `claim_task.sh`'s pointer from a batch id to `batch_work.sh` no longer
  turns a long number into a different batch.
- **`claim_task.sh --clone` refuses a dangling symlink or a file at the clone path before it
  pushes.** It published the branch to `origin` and then failed in `git clone`. Its refusals now
  say to remove the path or set `WORKTREE_ROOT` / `WORKTREE_PREFIX`; another branch name lands on
  the same path.

## 2026-11-01 — v0.2.2, private phases 451–457

- **`v0.2.2`.** This snapshot is tagged `v0.2.2`, with a GitHub Release carrying this entry.
  Every other change in this entry fixes a defect in shipped behaviour. `--ref` pins to it as it
  does to the earlier tags, once the tag is fetched into your clone.
- **`/review-close` no longer deletes an ignored directory only a worktree holds.** Before
  removing a worktree, Step 3b copies the ignored files only it holds, but a directory ignored as a
  whole (`evals/runs/`) was never read: the copy reported `0 preserved` and the removal deleted
  the only copy. Such a directory now holds the close: `ignored_refs.py --preserve` prints
  `HELD: <dir> (<n> files, <b> bytes)` and exits 4, and the branch is skipped with its worktree
  intact until you move or delete the directory. Caches and build output (`__pycache__`,
  `node_modules`, `.venv`, `venv`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.hypothesis`,
  `.tox`, `.nox`, `.next`, `.nuxt`, `.turbo`, `.cache`, `.gradle`, `.dart_tool`, `dist`, `build`,
  `out`, `target`, `coverage`, `htmlcov`, `*.egg-info`) are never held, so keep data you need out
  of directories with those names; nor is a directory whose files the main checkout already has.
  A directory the copy cannot read stops the close instead.
- **`/auto-fix` and `/auto-judge` no longer run a review title as a command.** Their commits
  put the batch title, and `/auto-fix`'s verify step its own note, inside `git commit -m "…"`,
  where a backtick or `$(…)` is command substitution: a title quoting an identifier in backticks
  lost it from the commit subject, and a title naming a command ran it. Each message is now
  passed through a quoted heredoc (`git commit -F - <<'SYSOP_COMMIT_MSG_EOF'`), which keeps
  the text as written.
  A consumer that allows `Bash(git commit:*)` needs no new rule.
- **`/review-close` Step 3c no longer passes the manual-smoke gate when a branch's recorded
  workspace cannot read it.** A lock kept after its worktree was removed sent the gate's reads of
  the branch tip into a missing directory. Those reads failed, and so did both warnings meant to
  report them, so a `manual_smoke: true` or a smoke procedure set only on the branch read
  `NO_SMOKE_REQUIRED` with nothing printed. A leftover directory that is not a checkout, an
  unrelated repository and a clone whose branch was deleted did the same. Such a workspace is now
  skipped, as is a sibling clone left on an older commit of the branch, and the branch is read
  from the main repository instead.
- **A close stops before a replayed branch puts a closed task's body back.** A branch that added
  a task's body, replayed after a squash of it landed and a later close archived it, re-added a
  stale `tasks/open/<ID>.md` beside the archived copy with no conflict. `pr_head_check.py` now
  prints `CLOSED TASK RE-ADDED:` for it, and `/review-close` Step 4a stops on it under
  `--headless` and skips the branch when attended. `git_check.py closed-tasks` reports it at the
  `direct` push too. Not yet on one route: a published branch merged past a recorded PR head
  still merges from its fork point, which the check does not read. The closed-task check also reads a body's close by its file name before
  git's rename pairing, which missed a close that edited the body beside a near-copy filed as a
  new task.
- **`git_ro.py` runs no program your git config names.** The read-only wrapper that
  `/review-close`'s reviewers and Step 1a read worktrees through refused `--ext-diff` and
  `--textconv` as arguments, but git ran a program named in config without either:
  `core.fsmonitor`, a filter's `clean` or `process`, `diff.external`, a diff driver's `command`
  or `textconv` (whose `cachetextconv` writes a notes ref), and the signature program when
  `log.showSignature` is set. A submodule's own config and a partial clone's on-demand fetch
  could run programs too. These are now turned off for every read; `status -v`, `--submodule` and
  `--ignore-submodules` are refused, and a read of an object a partial clone lacks fails rather
  than fetching it. A worktree file under a clean filter such as LFS is compared unfiltered, so
  one whose stat is stale can read as modified, and a submodule's uncommitted changes are not
  reported. Separately, `git_ro.py diff` no longer misses an edit made in the
  same second its index was written and the same size as the original.

## 2026-10-31 — v0.2.1, private phases 444–450

- **`v0.2.1`.** This snapshot is tagged `v0.2.1`, with a GitHub Release carrying this entry.
  Every other change in this entry fixes a defect in shipped behaviour. `--ref` pins to it as it
  does to `v0.2.0`, once the tag is fetched into your clone.
- **A pending doc whose hold was cleared can be consumed.** `pending_doc_hold.py clear` removes a
  doc's `hold:` and keeps the `held_since:` stamp, and `/review-close` Step 4c item 6 refused any
  stamped doc, so the close after a hold was cleared consolidated the doc and then stopped before
  committing, at every retry. `pending_doc_collect.py consume` now deletes a stamped doc only when
  `pending_doc_hold.py check` routes it, and still refuses one held for its own `hold:`, for an
  outstanding `user_action`, or for sharing a task with a held doc.
- **Two pack semgrep rules now flag the unsafe value, not only a missing keyword.** The python
  pack's `http-client-redirect` passed any `httpx.Client(follow_redirects=...)`, so
  `follow_redirects=True` went unflagged; it now requires `follow_redirects=False`, and flags a
  value held in a name too. The llm pack's `llm-cost-abuse` passed
  `GenerateContentConfig(max_output_tokens=None)`; it now flags `None` as well as a missing
  bound. If you edited your installed copies of either rule, an update replaces them with these.
- **A close stops before it writes a branch's edit into a closed task.** When the merge target
  closed a task (its body moved to `tasks/archive/`) while a branch was editing that body, git
  carried the branch's edit into the closed copy with no conflict. `/review-close` Step 4a now
  names each such body, and each one the target deleted, before it merges: a headless close stops,
  and an attended one shows the diff and asks whether to merge it or skip the branch. Under
  `direct`, the same check runs before the push merges a newer `origin/<default branch>`, where an
  archive move from another clone's close can arrive (`git_check.py closed-tasks`).
- **`validate_tasks.py` refuses a conflict marker in a task body** (Invariant 13). A body resolved
  by hand during a close's rebase could be committed with its markers, because `--continue` runs
  no `pre-commit`; Step 4a now runs the validator first, and it fails on any line starting with
  seven or more `<` or `>` followed by a space or the line's end. Indent a marker a body quotes on purpose.

## 2026-10-30 — v0.2.0, private phases 435–443

- **`v0.2.0`, the first release tag.** This snapshot is tagged `v0.2.0`, with a GitHub Release
  carrying this entry. On the bash path, `--ref` pins to it once the tag is fetched into your
  clone; `SECURITY.md` § *How updates reach you — and how to pin* has the details. Rolling
  `main` stays the default track.
- **A batch claim's worktree reaches the claim commit every time.** The claim read the claim
  commit through a pipe that could close early, and when it did the worktree was left at the
  commit before the claim, with a warning that git could not read it. It now reads the commit
  whole.
- **The close's runner split stops here.** `/review-close`'s runner core is 286,503 bytes, with
  twenty-four step files a close loads only when one is due. Nothing further moves out, and the
  byte budget stays as a guard against the core growing back.
- **A reviewer's scripts start in its own scratch directory.** A spawned reviewer's shell starts in
  the spawner's checkout, under the spawner's credentials, so a fixture path that came out
  wrong once aimed a reviewer's pushes at the real remote; they stopped only at authentication. The adversarial-review procedure now
  has the spawner put four rules in every reviewer's prompt, for its scripts and its git commands:
  begin by changing into the reviewer's private scratch directory, by its literal path, and make no
  git write in its placed checkout, which shares the repository's refs and remotes; check arguments non-empty under `set -u` before any `git -C`, since an empty `-C`
  is the current directory; set `GIT_TERMINAL_PROMPT=0`; and on finding the spawner's checkout
  touched, stop and report, restoring nothing.
- **An update says when it moved Sysop backwards, and a model-role refusal names the right file.**
  When the clone `$SYSOP_SRC` names is checked out older than the installed commit, `--update`
  now says it moved Sysop backwards and how to undo it. When it cannot tell (the clone lacks the
  installed commit, as one from before a re-clone does; the two commits sit on different branches
  or a shallow clone's cut history; or the source is not a git clone), it says so and what to
  check. A refused model-role mapping's `Fix:` line now sends you to
  `.claude/served_models.local.yml`, the file your edit survives in, instead of
  `served_models.yml`, which every update replaces, and prints only the remedies that apply to
  the pins that failed. Its headline no longer claims an override was skipped when you have none
  or that the failing pins are valid; it says Sysop's skills are back at their shipped models
  until the check passes.
- **The pip-audit stage audits the project, not pip-audit.** A bare `pip-audit` audits the
  interpreter it is installed into, so a pip-audit installed as a uv tool, with pipx or by Homebrew
  reported its own packages as the project's and missed the project's real advisories. The stage
  now audits a root `uv.lock` (through `uv export --locked`, with extras and every Python-version
  and platform branch); otherwise each root `requirements*.txt` in its own run together with the
  environment of the interpreter running the checks when it has pip; and it prints which. Where it
  audits less than it set out to (conflicting extras or groups exported without them; a git, URL
  or editable requirement, or a pin pip-audit skips such as a `+cpu` local version; or, with no
  pip in the checks' interpreter, dependencies declared only in `pyproject.toml`) it names what it
  left out and reports the stage `degraded`, not as a clean run. A uv project with no `uv` on `PATH` skips the audit,
  and a stale `uv.lock` fails it; neither falls back to the environment. Reported by an external tester.
- **The pages lead with the problem.** The README and the landing page now open by naming what
  Sysop exists for — one builder producing more code than they can read line by line, with no
  reviewers to add — before the convention loop that makes the approach distinctive; the README
  points at the monograph's preface and the history page from the top, the landing page at the
  preface. The monograph's overview gains a
  short section, *What each part is trusted with*: judgment to a reasoning model, critique to an
  independent agent, mechanical conditions to deterministic tools, risk to the human — where an
  outcome can be checked, the workflow checks it rather than taking an agent's report of it.
  README § Provenance dates the public history's restart and says why. Prompted by an outside
  read of the public pages.

## 2026-10-29 — private phases 433–434, a new repository

- **This repository was deleted and recreated.** The 2026-10-28 reset left `main` at one commit,
  but GitHub keeps every pull request's head ref, and an owner cannot delete those: the 49 merged
  snapshot pull requests still served the old per-phase journal and the retired contact address.
  Deleting the repository is the only owner-side way to retire them, so the history here starts
  again at one commit. Pull request, issue and discussion numbering starts over; the old
  discussions were the maintainer's roadmap posts and were not carried over, and the one open
  issue moved to the maintainer's queue. Install commands, the marketplace slug and
  `getsysop.com` are unchanged; a clone or marketplace copy made before today needs a fresh clone.
- **The skill files no longer cite the maintainer's private record.** Every phase number,
  queue-entry id and name-attributed ruling left the shipped `core/skills/` text (764 of them);
  a reader who followed one found nothing, and a runner never needed it. A test keeps the count at
  zero. `/auto-build`'s own `Phase 6a`–`Phase 7` stage names are unchanged.
- **The `v0.1.0` release and tag are gone.** It dated from 2026-07-15, predated the `sysop/`
  vendor-directory migration, and `install.sh --ref` already refused it; after the history reset it
  was the one tag still pointing at an old snapshot. Pin to a commit SHA, as `SECURITY.md`
  says; a usable release tag comes when there is a checkpoint worth one.

## 2026-10-28 — private phase 432, the reset snapshot

- **The per-phase development journal leaves the public tree.** It had shipped with every
  snapshot since the 2026-07-13 public cut; this file replaces it as the public development
  history, and [`docs/history.md`](./docs/history.md) carries the narrative. The journal named
  the maintainer's rulings, consumer projects and their spend, private tracker numbers and
  operational details that a reader of the repository has no use for.
- **One public contact.** The maintainer address in the plugin manifests, `SECURITY.md`,
  `CODE_OF_CONDUCT.md` and the author of every snapshot commit is `wade@cedarmountainsystems.com`.
  The address it replaces carried a token the leak gate blocks, so the gate's one allowlist
  stage went with it: Pass 1a is a single grep again.
- **README leads with the loop.** The opening now states the distinction the project is built on
  — advice a model is asked to remember versus checks the computer runs — before the lifecycle
  around it; the caveats on the headline figures moved to § Status beside the figures.

## 2026-10-28 — private phases 400–431

- **`/review-close` is about half the size it was in September.** The runner's always-loaded
  core went from 367,128 bytes at the previous snapshot to 287,120: the arms a close rarely takes
  moved into 24 step files under `review-close/steps/`, each loaded only when its trigger fires,
  and the installer and updater deliver them with their digests verified. The split began in the
  previous snapshot (below) and closes here.
- **`/review-close` runs headless.** Under Claude Code's `dontAsk` permission mode the prepare,
  resume and land arms run with no permission denial: every git write is chained after an
  explicit check, read-only git goes through one wrapper, and the rules the install seeds admit
  exactly those calls. The install page's claim that the close's documents were denied headless
  is corrected.
- **`sysop-update.sh --update --mode loop` downgrades a full install** to the loop-only slice
  instead of refusing or re-adding the full set.
- **Claiming and batching, several fixes.** A `--clone` claim checks out its branch, not a
  same-named tag; `batch_work.sh` builds the branch and worktree before it flips a task's status,
  and refuses a claim whose branch is checked out elsewhere; a claimed worktree reads as `ACTIVE`
  rather than `MERGED` so a cleanup pass leaves it alone; `--lock` refuses a review batch.
- **Honest status lines.** A semgrep, pyright or tsc stage that is disabled now reports
  `skipped`, not a pass; a model-role table printed by `--defaults` marks a role whose pins have
  not been applied; two success lines that said less than had happened say what happened.
- **A worktree's own virtualenv goes on `PATH`,** and ESLint discovery skips nested checkouts but
  still reaches `frontend/` and listed submodules.
- **`/sitrep` stops advising removal of a live batch's worktree** when the batch holds no lock.
- **Step 4a's fast-forward refuses a same-named tag,** and a qualified checkout no longer
  detaches.

## 2026-10-21 — private phases 374–399

- **Review sizing by the kind of change.** The adversarial-review governor sets reviewer count by
  what changed — none for a docs-only phase, one execution lens for a one-site fix with tests, two
  for behaviour across sites — and a model role can carry an effort level. The security twin runs
  on the `reasoning` role, with three roles at `high` effort.
- **The role → model → effort table at the front door.** Every install and update that can render
  it ends with the table of which model and effort each role runs at, and which rows are your
  overrides.
- **The `/review-close` split begins.** The installer delivers skill subdirectories; the runner's
  largest always-run heredocs become shipped scripts; Step 4a's conflict recipe, the flag
  sections and Step 4d's arms become step files loaded on demand; a step's arm records a receipt
  of what ran. The always-loaded core went from 579,071 bytes to 367,128 over this span.
- **Step 2b reuses a gate's `APPROVED` verdict** when none of its inputs have moved, and the
  security twin works from a per-target copy of the security map.
- **`--commit-claim` fast-forwards the claim's own worktree** to the claim commit, so a claim's
  worktree no longer reads its task as still open.
- **The nextjs-react pack's `error-display-jsx` grep check is retired;** its Semgrep twin stays.
- **The unattended land is on,** gated by a signed close the GitHub side enforces.

## 2026-10-11 — private phases 347–373

- **The `reasoning` role splits into `planner`, `plan-review` and `executor`,** and every skill
  pins the role it runs under.
- **`/review-close --prepare` and `--resume`,** then `--request-review` and `--land`: the close
  can stop at a review request and be resumed or landed later, by the same session or another.
- **A `--clone` claim brings its commits across;** gitignored files the work reads are checked
  by the resolver's own configuration; a YAML parse that fails in a way other than `YAMLError`
  is still a failure.
- **Squash provenance:** a squash-merged branch's head is recorded as a local ref so the close
  can verify what landed.
- **The Step 3c smoke gate** runs the merged tree, not the branch, and a fenced `#` no longer ends
  a section.
- **`/auto-build --unattended` and `--agent`,** and a JSON contract for `/sitrep` that an unattended
  run reads.

## Earlier

Snapshots from the public cut of 2026-07-13 through 2026-09-30 predate this file.
[`docs/history.md`](./docs/history.md) carries the story from the first review round to the
public cut and on, and [`docs/one-rule.md`](./docs/one-rule.md) traces one convention from a
recurring finding to the check you can run yourself.
