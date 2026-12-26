# Running the Sysop lifecycle in Codex

Use this adapter in an attended Codex session with a full Sysop install. The
skills still select work, run Sysop's commands and check the results. Apply
these instructions to loaded close arms and recovery messages too. When
giving the human a lifecycle command, use `$next-task`, `$claim-task`,
`$document-work` or `$review-close` with the same arguments. If a step
requires verbatim output, put the Codex command after it.

## Start in the repository root

Read the project's `CLAUDE.md` for policy and project commands. Read the
sections each step names. Use the text after the skill name as its arguments.
For `${CLAUDE_SKILL_DIR}` use the absolute installed skill directory under
`.claude/skills/`.

Export `SYSOP_CODEX_LIFECYCLE=1` in every shell that runs Sysop commands
during claim, document-work or close, including subagents and fresh resume
sessions. If each command gets a fresh shell, prefix each Sysop command
with `SYSOP_CODEX_LIFECYCLE=1`. This selects Codex even when it inherited
`CLAUDECODE=1`. It applies to `close_arms.py begin`, the `gate_verdict.py`
commands (lookup, answered and record), and the `close_run.py` resume commands
(`resumable`, `load`, `check`, `reviewed` and `consume`).

Use Codex approvals in place of the Claude Code permission-list guard. When
the client has no structured question tool, ask the same question in chat and
wait. A denied command is a stop. Report the command, the step and the state
already written by Sysop. Obtain the needed permissions through Codex and
use the skill's recovery procedure before continuing.

## Claim and plan

- Spawn the planner, plan reviewer, executor and answers executor as distinct
  Codex subagents with fresh context. Give each the filled-in role prompt and
  wait for its final message. Use the client's reasoning settings or inherit
  the parent settings. If the client lacks subagents, stop before the claim.
- Start every child in the task worktree created by Sysop. If the client
  lacks a launch-directory option, give the child both absolute checkout paths
  and require it to verify `pwd -P` and the branch before any edits. Use the
  worktree as the working directory for every command and relative path.
  Main-checkout inputs and ignored run artifacts are still read or written at
  their explicit paths. Approve sibling worktree and Git metadata access
  through Codex. If it is denied, stop in place. Commit any previously
  untracked task body in the primary checkout before dispatching an executor.
- Before **each** dispatch, including a retry, take the dispatch receipt from
  the primary checkout. The phase is `plan`, `review`, `exec` or `answers`.

  ```bash
  python3 sysop/scripts/codex_lifecycle.py claim-start "<claim id>" "<run id>" "<phase>" "<worktree>" "<branch>"
  ```

  Add the printed `RUN:` and `DISPATCH:` lines to the final envelope format
  in that child's prompt. Stop on a failed setup. After the child returns,
  pass its actual final message on stdin using a runtime file or a quoted
  heredoc whose delimiter does not occur in the message.

  ```bash
  python3 sysop/scripts/codex_lifecycle.py claim-result "<claim id>" "<run id>" "<phase>" "<worktree>" "<branch>"
  ```

  Exit 2 means the return is unusable. Apply the skill's specific failure
  handling. A detected change to the primary checkout stops the claim even
  when another session made it or the step would normally retry. Inspect
  the change before continuing. The fingerprint omits ignored files and
  changes to refs other than HEAD. It records an untracked nested repository
  by directory name alone. An executor's successful return
  requires an actual commit advancing its task branch.
- In Step 7b use the validated return and fresh `review.md` as the two
  required inputs. Retry a missing review once, then park. The validator
  writes `codex-review-return.json` in the current run. Step 7b's transport
  block then prints `NO_ENVELOPE`; follow that disposition. When the validator
  succeeded with `EXECUTED`, append `- codex_return: OK (validated Codex return)`
  to that run's `review-transport.md`. On resume before classification, return to 7b if the current
  run lacks a validated review. Use the report from that same run in Step 8.
  For Step 7f, append `--codex-return` to the `claim_record.py` command and
  report its `codex_review_report:` line. This receipt records the validated
  return text. The Claude Code hook mailbox and sealed report are separate.

## Document work

Run `$document-work` in the claimed worktree. Use Codex approvals for the
pre-flight permission guard. Ask the Step 3 findings menu in chat with the
recommended answer first. At Step 4 show the full pending doc and wait for
the human's confirmation before the guarded push.

For Step 1c use the session's Playwright or Chrome DevTools equivalents for
navigation, settling, snapshot, console and network checks. Apply
`_shared/ui-verify.md`'s verdicts and report its manual-verification
fallback if the required browser tools are unavailable. At Step 6, direct
the human to start a fresh Codex chat in the primary checkout and run
`$review-close`.

## Review and close

- Run in the primary checkout. The preview supports plain attended close,
  `--dry-run`, `--prepare` and attended `--resume <run-id>`. Follow the
  regular prepare and resume arm for saved runs.
- Step 2a records feature branch tips. When the close includes unpushed
  default-branch commits, also run the following command after reviewing
  that group, including when it is the only target. `<pinned SHA>` is the
  full SHA the group's reviewers were pinned at.

  ```bash
  python3 sysop/scripts/close_arms.py reviewed "<close-id>" "<default branch>" --expect "<pinned SHA>"
  ```

  On exit 2, review the whole group again. Its reviews must all name the current tip. A
  prepare's `finish` carries this record, and the resume's
  `close_run.py reviewed` records it again only while the branch is still
  there. On its `NOT REVIEWED: <default branch> moved …` line, review the
  group again.
- Before Step 3b in a close that will merge, show the human the reviewed
  branches and SHAs, identify the changes to be merged or pushed, and wait
  for explicit approval. Then run both commands using the
  ID from this invocation. Dry runs and prepares skip this approval.

  ```bash
  python3 sysop/scripts/close_arms.py approve-codex "<close-id>"
  python3 sysop/scripts/close_arms.py require-codex "<close-id>"
  ```

  Both must exit zero. Check the printed pairs against those shown to the
  human. The receipt checks the reviewed branches and SHAs, not the
  reviewers' verdicts; Step 2b's verdict handling still decides what may merge.
  Only the human's reply establishes consent. The Step 4 policy command also checks the receipt.
  Preserve the remaining verification, smoke, PR, merge and cleanup gates.
- Create a separate pin with `review_pins.py add` for each convention
  reviewer, applicable security twin and fix re-check. Omit the Claude
  Code-specific `git_check.py fork-has` probe. Build the shared review prompt
  with its routing, policy and reporting requirements. The adapter supplies
  the diff, so omit its Git command examples if composing it by hand.

  ```bash
  python3 sysop/scripts/codex_lifecycle.py review "<PINNED>" "<PIN>" --close-id "<close-id>" --target "<target>" --default-branch "<default branch>" < "<prompt file>"
  ```

  Use the feature branch name or `unpushed-main` as the target. For a fix
  re-check use `--fix-recheck` in place of all three options. Keep the prompt file
  in the reviewer's Sysop scratch directory. The adapter supplies a full
  Git diff as a file in the temporary directory of a fresh read-only Codex CLI
  session outside the pin. The reviewer must read the whole file within the
  15-minute limit. It uses Codex's default model at high reasoning effort.
  It refuses empty or non-UTF-8 diffs, a moved pin, a changed diff, or an invalid verdict.
- Use stdout as the reviewer's final message. Skip the Claude Code
  `review_pins.py own` call. Preserve the parent's READ receipt, `clean`,
  `check` and pre-merge head checks. A missing reviewer verdict halts Step 2b,
  in place of step 4's re-run: the command itself refuses such a reply.
  A void receipt follows Step 2b's `BLOCKED` disposition, including the
  branch-specific disposition in `--prepare`. On a fix re-check follow item
  5's unapproved-fix handling. If its rollback is denied, stop and report
  the unreviewed fix SHA so the human can recover it.
- Follow the cache-miss path without a key for both fleets. Codex skips
  lookup, prints `NOT CHECKED:` for `answered` (it needs no id), and refuses
  recording in the Claude Code verdict cache.
