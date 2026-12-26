**First, record that this arm loaded**, from the main checkout's top level, with the close id `begin` printed and the skill directory the stub named written out:

```bash
python3 sysop/scripts/close_arms.py loaded "<close-id>" 4a-fix 65be0ec491524867 "<skill directory>"
```

It prints `LOADED: 4a-fix`. **Exit 2**: stop and show its stderr.

1. **Set aside the notes on a target that did not merge** — rejected, SKIP or 4a-SKIP. Report each as `not acted on — <target> did not merge`.

2. **Give every other note one of three outcomes**, the rule `/document-work` Step 3 states:
   - **Fix it here** only when all five hold:
     - every file the fix edits is in this close's merged diff — the command `4a-post` item 2 runs — apart from the test that pins a behaviour fix:

       ```bash
       git rev-parse --verify origin/<default branch> >/dev/null 2>&1 \
         && git diff --name-only --no-renames origin/<default branch>...HEAD \
         || echo "NO_ORIGIN_MAIN"
       ```

       `NO_ORIGIN_MAIN` means no note qualifies: file them all;
     - it does not edit `tasks/index.yml`: a note that needs an index change is filed;
     - it is not a migration, a production write, or auth or payment logic;
     - no file it edits matches a glob in `.claude/security_map.md` or `.claude/security_map.project.md`;
     - a fix that changes behaviour adds the test that pins it, in the same commit.

     Read the code before you change what it does.
   - **File a task** when it cannot be fixed here: it fails a condition above, it came from the security twin, it needs a design decision or a human action, or it is too large for one re-check to review.
   - **Drop it** when nothing is wrong: a preference, a hypothetical, or already handled.

   When the human's answer would make a note fixable, ask with `AskUserQuestion` as a menu, your recommendation first, and act on the answer. A never-list note is filed whatever the answer, and with no answer the note is filed with the question written into it.

3. **Make every fix in ONE commit, and print its SHA.** Skip items 3–5 when nothing qualified.

   ```bash
   python3 sysop/scripts/git_check.py head-is "<merge target>" && python3 sysop/scripts/git_check.py nothing-staged "tasks/index.yml" && git add -- <each file the fixes edited> && git commit -m "docs: review-close fix at close — <N> note(s)"
   git rev-parse HEAD
   ```

   Write the printed SHA out as `<fix-sha>` below. It is a literal, because no variable survives to the next block. Use the message exactly as shown: the `docs: ` prefix is what the seeded `Bash(git commit -m "docs: *)` rule matches, and note text never goes into a shell string, where a backtick or `$` in it would run. Step 8 carries the notes.

   A `STOP:` line from either check means nothing was committed. `STOP: tasks/index.yml has staged changes` is another writer's staged edit, such as a person's `git add` or a flip an older `--commit-claim` left staged: stop the close and report it, as Step 4c item 7 does.

4. **Re-check the fix commit with one agent.** First re-run Step 2b step 2's baseline, `python3 sysop/scripts/review_pins.py baseline`: the tree has moved since, and the baseline must precede the spawn. Then place its checkout, as Step 2b step 3 does:

   ```bash
   python3 sysop/scripts/review_pins.py add "<fix-sha>"
   ```

   It prints `PIN=<sha> PINNED=<path> SCRATCH=<path>`: write all three into the prompt. **Exit 2: stop and show its output.**

   Then spawn an Agent with:
   - `subagent_type: "general-purpose"`
   - `model: "sonnet"`, `effort: "high"` (the **convention-gate** role, as Step 2b step 3) <!-- sysop:role=convention-gate -->
   - `isolation: "worktree"`
   - `description: "Fix re-check: <fix-sha>"`
   - `prompt`: Step 2b step 3's prompt, with these substitutions and nothing else changed:
     - the opening line: *"You are re-checking fixes the close made to approved work, just before it merges to production. Review this target's diff for violations of the project's conventions, and BLOCK any hunk that does more than the note it cites asked for."*
     - `<PIN>` is `<fix-sha>`, and `## Target` is `fix commit <fix-sha>`.
     - `## Diff` carries `git diff <fix-sha>^ <fix-sha> --stat`, then the retrieval command `python3 sysop/scripts/git_ro.py "<absolute path to the pinned checkout>" diff <fix-sha>^ <fix-sha>`, as Step 2b step 1 says.
     - a `## Notes being fixed` block after `## Diff`, listing verbatim each note the commit claims to fix.
     - the `NOTES:` block and its paragraph are removed. The re-check raises no notes, so fixing at close is one pass.

   `## Project conventions` is what Step 2b sent: the same paste, or the same `sysop/runtime/2b-conventions.md`, whose `READ:` line you check with `review_pins.py receipt` as Step 2b step 4 does; item 5 says what its exit decides here. **Map copies, when Step 2b cut any (a program the project declares, or the built-in cut):** for each target whose notes this commit fixes, run `python3 sysop/scripts/convention_map.py path "<target>"` from the main checkout's top level. Exit 0 prints `COPY: <path>`: append to the block the fenced prompt text `steps/2b-map.md` gives, for that file (that text only: run none of that file's commands), and check the agent's `READ:` lines against it with `review_pins.py receipt`, as that arm says; item 5 decides its exit too. Exit 3 (`ABSENT:`): Step 2b cut none for that target. Any other exit: stop and show its output. Spawn no security twin. Record the worktree its result names, as Step 2b step 4 does (`python3 sysop/scripts/review_pins.py own "<path>"`). Then check which model answered: `python3 sysop/scripts/gate_verdict.py answered "<agent id>"`, as Step 2b step 4 does. On exit 4 (`FALLBACK:`), discard the reply and spawn the re-check once more, from a new `review_pins.py add` checkout, and record its worktree, check which model answered, and check its receipts as above; its verdict replaces the first, and a second `FALLBACK:` is a void verdict. Any other non-zero exit: show its output and treat the verdict as void. After the verdict, apply Step 2b's HARD RULE: `python3 sysop/scripts/review_pins.py clean`, then `python3 sysop/scripts/review_pins.py check`.

5. **Act on the verdict.** `APPROVED` keeps the commit. `BLOCKED`, a mismatched echo, a second `FALLBACK:` or a model check that could not run, a void or unchecked receipt (its exit 1 or 2), or no verdict at all drops the whole commit, and every note it carried goes to item 6. Check first, in its own call:

   ```bash
   git rev-parse HEAD
   ```

   Only when that printed `<fix-sha>`, drop it:

   ```bash
   git rebase --onto <fix-sha>~1 <fix-sha>
   ```

   The commit is unpushed and is `HEAD`, so the drop leaves the merge target exactly as the merges left it, and the close continues. If the check printed anything else, or the drop fails, stop: report that the fix commit is still on the merge target, with the re-check's verdict. Do not amend the fix and re-check again.

