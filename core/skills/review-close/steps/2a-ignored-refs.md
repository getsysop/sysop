   - **First, record that this arm loaded**, from the main checkout's top level, with the close id `begin` printed and the skill directory the stub named written out:

      ```bash
      python3 sysop/scripts/close_arms.py loaded "<close-id>" 2a-ignored-refs 25ce41af84180f73 "<skill directory>"
      ```

      It prints `LOADED: 2a-ignored-refs`. **Exit 2**: stop and show its stderr.

   **Exit 1**: ask about each `IGNORED-REF:` line with `AskUserQuestion`, at most four to a call, showing the line. Options:
   - `Commit it to the branch`: only when the workspace is a linked worktree. A branch's `Commit` answers go in one commit: once every line of the branch has been asked, run the block below once with `commit`, the first such path as `<path>`, and each further one added after `commit`, each in double quotes as `<path>` is.
   - `Keep it ignored: copy it to the main checkout`: run the block below with `copy`. The branch merges without the file.
   - `Not needed: merge without it`.
   - `Reject the branch`: the verdict is **reject**, with the line as the reason. For a `--clone` workspace, add: commit it in the clone with `git add -f` (and, when its pending doc carries `branch_tip:`, re-run `/document-work` there), then re-run the close; Step 1-pre brings the commit across. For a `--branch` workspace: check out `<branch>` in the main checkout, `git add -f` and commit it, check out the default branch again, then re-run the close.

   Mark `Commit it to the branch` (Recommended) when it is offered and a component of the path contains `fixture`, `testdata` or `test_data`, or is `__snapshots__`, in any case; for such a path where `Commit` is not offered, mark `Reject the branch` (Recommended); otherwise mark `Keep it ignored` (Recommended).

   **A line left unanswered makes the verdict SKIP — ignored file unanswered**, whatever the workspace's shape: not merged, and its worktree, lock and branch left as step 0's SKIP leaves them. A line is unanswered when the result says the human may be away, or when the block below exits non-zero (for a `commit` run, every line it named); on `REFUSED` (exit 5), ask each such line again with only `Not needed` and `Reject`.

   **Under `--dry-run`, do not run the block below or the re-stamp after it:** report each answer and the commit or copy it would make.

   ```bash
   python3 sysop/scripts/feature_branch.py keep-ignored "<workspace>" "<path>" "<commit or copy>"
   ```

   After each `commit` that exited 0, record the branch's new commit, with the close id `begin` printed. **Exit 0** or **exit 1** (`NOT RECORDED:`, which Step 4a's tip check then shows): go on. **Exit 2**: stop and show its stderr.

   ```bash
   python3 sysop/scripts/close_arms.py reviewed "<close-id>" "<branch>" --own-commit
   ```

   Then, for a branch still headed to merge (not one this step rejects or SKIPs), re-stamp its pending doc. Write as `<reviewed commit>` the sha on the branch's latest `REVIEWED:` line printed before this commit (Step 2a step 1's or its re-run's, or on a resume `close_run.py reviewed`'s), not the one `--own-commit` just printed. With no such line (`NOT REVIEWED:`), do not run it: leave the doc stale.

   ```bash
   python3 sysop/scripts/pending_doc_hold.py restamp "<workspace>" "<branch>" "<reviewed commit>"
   ```

   It writes nothing. `NO DOC:`, `NO TIP:`, `UNKNOWN TIP:`, `UNREADABLE:` and `CURRENT:` lines need no answer. After an `ASK:` line, ask with `AskUserQuestion`, showing its `DOC:` and `SUMMARY:` lines and the paths committed: `Re-stamp it: the summary still describes the branch` (Recommended), or `Leave it stale: re-run /document-work first`. On `Re-stamp it`, run the same command with `--write` added; it prints a `RESTAMPED:` line per doc. Under `--headless`, ask nothing and leave it stale. **A doc left stale** (that answer, a result that says the person may be away, or **exit 5**, `REFUSED:`, from either run): Step 3b's collect exits 6 and SKIPs the branch this run, and Step 8 says to re-run `/document-work` on it and then the close. **Any other non-zero exit**: stop and show its output.

   Looping over the paths? Name the loop variable `entry`, never `path`: in zsh `path` is tied to `$PATH`.

   **Exit 3, or any other exit**, from the check: it did not run. Ask once, showing its error: `Hold the branch` (Recommended) or `Merge without the check`. `Hold`, or an away result, makes the verdict SKIP as above. Print the error under Step 8's `Ignored references:`.
