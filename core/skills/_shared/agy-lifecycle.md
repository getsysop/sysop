# Running the Sysop lifecycle in Antigravity (`agy`)

Use this adapter in an attended Antigravity session with a full Sysop install
(`install.sh --agy-lifecycle`). The skills still select work, run Sysop's
commands and check the results. Apply these instructions to loaded close arms
and recovery messages too. Keep the `/next-task`, `/claim-task`,
`/document-work` and `/review-close` command names when instructing the human.

## Start in the repository root

Read the project's `CLAUDE.md` for policy and project commands (when `CLAUDE.md`
exceeds Antigravity's 24,000-byte rule cap, Sysop's `SessionStart` hook injects
the remaining chunks automatically; read any referenced sections with `read_file`
if needed). Use the text after the skill name as its arguments. For
`${CLAUDE_SKILL_DIR}` use the absolute installed skill directory under
`.claude/skills/`.

**Mandatory selector:** export `SYSOP_AGY_LIFECYCLE=1` in every shell that runs
Sysop commands during claim, document-work or close, including subagents and
fresh resume sessions. If each command gets a fresh shell, prefix each Sysop
command with `SYSOP_AGY_LIFECYCLE=1`. Antigravity is **never** auto-selected
from ambient environment variables (without `SYSOP_AGY_LIFECYCLE=1`, Sysop keeps
Claude Code / Codex selection identical to installs without Antigravity). This
applies to `close_arms.py begin`, the `gate_verdict.py` commands (lookup,
answered and record), and the `close_run.py` resume commands (`resumable`, `load`, `check`,
`reviewed` and `consume`).

Use Antigravity's tool approvals in place of the Claude Code permission-list
guard. When asking a multiple-choice decision gate, use `ask_question` with the
recommended answer first (or ask plainly in chat for yes/no questions). A
denied command is a stop: report the command, the step and the state already
written by Sysop, obtain approval through Antigravity, and follow the skill's
recovery procedure before continuing.

## Claim and plan

- Spawn the planner, plan reviewer, executor and answers executor as distinct
  fresh-context subagents using `invoke_subagent` (`TypeName: "self"`,
  `Workspace: "inherit"`). Give each the filled-in role prompt and wait for its
  final message. If the client lacks subagents, stop before the claim.
- All roles in `agy_roles:` (`reasoning`, `planner`, `plan-review`,
  `security-gate`, `executor`, `convention-gate`, `mechanical`, `quick`) are
  resolved at runtime by `agy_lifecycle.py` without modifying `.claude/skills/`.
  Because `.claude/served_models.local.yml` is shared with Claude Code, empty
  files, empty/null `agy_roles:`, and unknown top-level keys (notes, YAML
  anchor holders, Claude-only `roles:`/`served:`) resolve to defaults just as
  Claude's loader does; near-misses of `agy_roles:` (such as `agy-roles:`,
  `agyroles:`, or `agy_models:`) print a stderr warning rather than refusing;
  and refusals apply to malformed YAML, non-mapping YAML (`[]`, `42`, `- a`),
  non-mapping `agy_roles:`, and unknown/invalid entries inside `agy_roles:`. To
  look up any role's configured model directly:

  ```bash
  python3 sysop/scripts/agy_lifecycle.py resolve-role "<role>"
  ```

  When using `invoke_subagent`, pass the `SUBAGENT_MODEL:` printed by
  `claim-start` (Antigravity's `invoke_subagent` `Model` enum only accepts
  `inherit`, `flash_lite`, `flash`, or `pro`: `flash_lite` runs
  `gemini-3.5-flash-lite`, `flash` runs `gemini-4-hydrogen-tiered-high`, and
  `pro` runs `gemini-4-hydrogen-tiered-xhigh`). Bare `flash_lite`/`flash-lite`
  and exactly `gemini-<ver>-flash-lite` map to `flash_lite`; Hydrogen models map
  to `pro` when the **final** segment is `xhigh`, and to `flash` otherwise —
  which means `mechanical` (`gemini-4-hydrogen-medium`) and `quick`
  (`gemini-4-hydrogen-low`) run as `gemini-4-hydrogen-tiered-high` under
  `flash`. The shipped `agy_roles:` defaults follow Claude's three-tier ladder
  except `mechanical`, which deliberately runs Hydrogen instead of Neon because
  Hydrogen is the only tier `invoke_subagent` can actually select (`flash`), so
  mechanical work gets a real model instead of falling back to `inherit`. Every
  other model ID — Carbon, Neon, `gemini-3.x-flash` IDs other than exactly
  `gemini-<ver>-flash-lite` (such as `gemini-3.5-flash`, `gemini-3.8-flash-*`,
  and `gemini-3.1-flash-lite-preview`, because `flash` runs Hydrogen, not 3.x
  Flash), and the Claude and GPT-OSS IDs listed by `agy models` — falls back to
  `inherit` (the parent session's model). Exact cross-tier models (Carbon or
  Neon) are not available for claim phases, because `invoke_subagent` maps them
  to `inherit` (and `claim-start` / `resolve-role` print a one-line stderr
  notice whenever that fallback occurs). Under the shipped defaults, every claim
  phase (`planner`, `plan-review`, `executor`) maps to `inherit`, so the NOTE
  prints on each default `claim-start`, and the per-role tier choice takes
  effect only in `review`, which passes the exact ID to `agy -p --model`.

- Start every child against the task worktree created by Sysop: give the child
  both absolute checkout paths (primary checkout and task worktree) and require
  it to verify `pwd -P` and the claimed branch before any edits. Use the task
  worktree as the working directory for every command and relative path.
  Main-checkout inputs and ignored run artifacts are still read or written at
  their explicit paths. Approve sibling worktree and Git metadata access
  through Antigravity. If it is denied, stop in place. Commit any previously
  untracked task body in the primary checkout before dispatching an executor.
- Before **each** `invoke_subagent` dispatch, including a retry, take the
  dispatch receipt from the primary checkout. The phase is `plan`, `review`,
  `exec` or `answers` (mapped by default to `planner`, `plan-review`, or
  `executor`; pass `--role "<role>"` to override):

  ```bash
  python3 sysop/scripts/agy_lifecycle.py claim-start "<claim id>" "<run id>" "<phase>" "<worktree>" "<branch>"
  ```

  Add the printed `RUN:` and `DISPATCH:` lines to the final envelope format
  in that child's prompt. Stop on a failed setup. When the child finishes,
  Sysop's `Stop` hook (`agy_hooks.py stop`) reads only the child's final
  `PLANNER_RESPONSE` from `transcript_full.jsonl`, verifies `RUN:`, `PHASE:`, and
  `DISPATCH:` against the active dispatch receipt, and seals
  `sysop/runtime/subagent-envelopes/<TASK_ID>.<phase>.json`. Always also
  validate the child's final message on stdin using a runtime file or a quoted
  heredoc whose delimiter does not occur in the message:

  ```bash
  python3 sysop/scripts/agy_lifecycle.py claim-result "<claim id>" "<run id>" "<phase>" "<worktree>" "<branch>"
  ```

  Exit 2 means the return is unusable. Apply the skill's specific failure
  handling. A detected change to the primary checkout stops the claim even
  when another session made it or the step would normally retry. Inspect the
  change before continuing. The fingerprint omits ignored files and changes to
  refs other than HEAD. It records an untracked nested repository by directory
  name alone. An executor's successful return requires an actual commit
  advancing its task branch.
- In Step 7b use the validated return and fresh `review.md` as the two required
  inputs. Retry a missing review once, then park. The validator writes
  `agy-review-return.json` in the current run. Step 7b's transport block prints
  `NO_ENVELOPE` when no sealed hook envelope reached the mailbox; follow that
  disposition. When the validator succeeded with `EXECUTED`, append
  `- agy_return: OK (validated Antigravity return)` to that run's
  `review-transport.md`. On resume before classification, return to 7b if the
  current run lacks a validated review. Use the report from that same run in
  Step 8. For Step 7f, **always** append `--agy-return` to the
  `claim_record.py` command and report its `agy_review_report:` line so Step 7f
  always validates the nonce-bound return.

## Document work

Run `/document-work` in the claimed worktree (or from the workspace root with
all commands targeting the claimed worktree). Use Antigravity approvals in
place of the pre-flight permission guard. Ask the Step 3 findings menu with the
recommended answer first. At Step 4 show the full pending doc and wait for the
human's confirmation before the guarded push.

For Step 1c use the session's Chrome DevTools MCP or Playwright equivalents for
navigation, settling, snapshot, console and network checks. Apply
`_shared/ui-verify.md`'s verdicts and report its manual-verification fallback
if the required browser tools are unavailable. At Step 6, direct the human to
start a fresh Antigravity session in the primary checkout and run
`/review-close`.

## Review and close

- Run in the primary checkout. The preview supports plain attended close,
  `--dry-run`, `--prepare` and attended `--resume <run-id>`. Follow the
  regular prepare and resume arm for saved runs.
- Step 2a records feature branch tips. When the close includes unpushed
  default-branch commits, also run the following command after reviewing that
  group, including when it is the only target. `<pinned SHA>` is the full SHA
  the group's reviewers were pinned at.

  ```bash
  python3 sysop/scripts/close_arms.py reviewed "<close-id>" "<default branch>" --expect "<pinned SHA>"
  ```

  On exit 2, review the whole group again. Its reviews must all name the
  current tip. A prepare's `finish` carries this record, and the resume's
  `close_run.py reviewed` records it again only while the branch is still
  there. On its `NOT REVIEWED: <default branch> moved …` line, review the
  group again.
- Before Step 3b in a close that will merge, show the human the reviewed
  branches and SHAs, identify the changes to be merged or pushed, and wait
  for explicit approval. Then run both commands using the ID from this
  invocation. Dry runs and prepares skip this approval.

  ```bash
  python3 sysop/scripts/close_arms.py approve-agy "<close-id>"
  python3 sysop/scripts/close_arms.py require-agy "<close-id>"
  ```

  Both must exit zero. Check the printed pairs against those shown to the
  human. The receipt checks the reviewed branches and SHAs, not the
  reviewers' verdicts; Step 2b's verdict handling still decides what may merge.
  Only the human's reply establishes consent. The Step 4 policy command also
  checks the receipt. Preserve the remaining verification, smoke, PR, merge
  and cleanup gates.
- Create a separate pin with `review_pins.py add` for each convention
  reviewer, applicable security twin and fix re-check. Omit the Claude
  Code-specific `git_check.py fork-has` probe. Build the shared review prompt
  with its routing, policy and reporting requirements. The adapter supplies the
  diff, so omit its Git command examples if composing it by hand.

  ```bash
  python3 sysop/scripts/agy_lifecycle.py review "<PINNED>" "<PIN>" --close-id "<close-id>" --target "<target>" --default-branch "<default branch>" --role "<role>" < "<prompt file>"
  ```

  Use the feature branch name or `unpushed-main` as the target. Pass
  `--role convention-gate` for the convention reviewer and
  `--role security-gate` for the security twin (resolved from `agy_roles:` in
  `.claude/served_models.yml` + `.claude/served_models.local.yml`, never
  rewriting `.claude/skills/`). For a fix re-check use `--fix-recheck` in
  place of `--close-id`, `--target` and `--default-branch`. Keep the prompt
  file in the reviewer's Sysop scratch directory. The adapter exports the
  pinned SHA directly from Git objects (`git ls-tree -r -z` +
  `git cat-file --batch`, bypassing `.gitattributes` and smudge filters) into a
  fresh temporary directory **outside any repository**, neutralizes every
  Antigravity customization directory and file (`.agents/`, `.agent/`,
  `_agents/`, `_agent/`, `.gemini-plugin/`, `.antigravity-plugin/`,
  `.claude-plugin/`, `AGENTS.md`, `GEMINI.md`, `hooks.json`, `skills.json`,
  `plugins.json`, `rules.json`, `agents.json`, `workflows.json`, `sidecar.json`,
  `sidecars.json`, `mcp_config.json`, `plugin.json`, `SKILL.md`, and
  symlinks/gitlinks, matched with Unicode `casefold()`) into read-only plain
  data under `tree/` (one level below the reviewer's cwd, indexed by
  JSON-escaped entries in `NEUTRALIZED_PATHS.txt`), and launches a fresh
  read-only `agy --sandbox --disable-slash-commands --settings <read-only profile> -p`
  session with **no `--add-dir` to the pin or primary checkout** so nothing in
  the reviewed tree or primary checkout can execute in or instruct its own
  reviewer. The `--settings` profile clears the user's global
  `permissions.allow` list, disables non-workspace access, sets
  `toolPermission: "request-review"`, and places `write_file(*)` (covering
  `edit_file`), `command(*)`, `read_url(*)`, `execute_url(*)`, and `mcp(*)` in
  `permissions.ask` so headless mode denies every write, command, URL, or MCP
  call and records it in `denied_actions`. **Stated residual vs. Codex
  `--ignore-user-config`:** `agy --settings` has no flag or setting to disable
  loading the user's global plugins, user skills, global plugin rules under
  `~/.gemini/config/` (or `~/.agents/skills/`), or MCP server startup — only
  `permissions.allow` is cleared and MCP tool calls are blocked via `mcp(*)`.
  Approve sandbox bypass for `agy_lifecycle.py review` when prompted.
  It refuses empty or non-UTF-8 diffs, a moved pin, a changed diff, denied
  actions, or an invalid verdict.
- Use stdout as the reviewer's final message. Skip the Claude Code
  `review_pins.py own` call. Preserve the parent's READ receipt, `clean`,
  `check` and pre-merge head checks. A missing reviewer verdict halts Step 2b,
  in place of step 4's re-run: the command itself refuses such a reply.
  A void receipt follows Step 2b's `BLOCKED` disposition, including the
  branch-specific disposition in `--prepare`. On a fix re-check follow item
  5's unapproved-fix handling. If its rollback is denied, stop and report the
  unreviewed fix SHA so the human can recover it.
- Follow the cache-miss path without a key for both fleets. Antigravity skips
  lookup, prints `NOT CHECKED:` for `answered` (it needs no id), and refuses
  recording in the Claude Code verdict cache.
