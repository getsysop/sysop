**First, record that this arm loaded**, from the main checkout's top level, with the close id `begin` printed and the skill directory the stub named written out:

```bash
python3 sysop/scripts/close_arms.py loaded "<close-id>" 2b-fix c01cf5c08b7ebeee "<skill directory>"
```

It prints `LOADED: 2b-fix`. **Exit 2**: stop and show its stderr.

Step 2b step 4 found a `VERDICT: BLOCKED` or a void verdict, and the HARD RULE's checks after it are clean, so the first fleet's checkouts are gone. Settle each such target here, before Step 2c, and carry each outcome to Step 8's `2b BLOCKED:` row.

1. **Ask about each target** with `AskUserQuestion`, at most four to a call, showing its violations with their `file:line` citations (for a void verdict, its `VOID:` line first). Two targets are not asked about:
   - A branch Step 2a rejected stays rejected, with its violations on Step 8's row beside its reason.
   - Under `--headless`, ask nothing: each target is `Stop the close`.

   Options:
   - `Fix it on the branch now`: offered only when all of these hold:
     - every `VERDICT: BLOCKED` or void verdict the target got is a `VERDICT: BLOCKED` a reviewer returned: none is void (a verdict step 4's re-run replaced does not count), and none is the security gate's own `VERDICT: BLOCKED` for a gate that could not be computed (Step 2b step 3b, its exit 2 or any other but 0 and 3);
     - the target is the unpushed-main group, or a branch whose workspace is a linked worktree of this repository (the path Step 1a printed for it);
     - the flags you gave `close_arms.py begin` do not hold `--dry-run`;
     - this arm has not already made a fix commit for this target in this close.
   - `Hold it out of this close`: for a branch only. Its verdict becomes **SKIP — BLOCKED at Step 2b**: not merged, with its worktree, lock and branch left as Step 2a step 0's SKIP leaves them. The rest of the close goes on.
   - `Waive it`: the person accepts the violations. The target goes on as approved, and its violations go on Step 8's row.
   - `Stop the close`: stop here; nothing is merged.

   Mark `Fix it on the branch now` (Recommended) when it is offered; otherwise mark `Hold it out of this close` for a branch and `Stop the close` for the group. A result that says the person may be away is `Stop the close`.

2. **For `Fix it on the branch now`, make one commit** that fixes every violation the verdict listed, and nothing else. Edit the files in the target's workspace: the branch's worktree, or the main checkout for the unpushed-main group. Read the code before you change what it does, and give a fix that changes behaviour the test that pins it, in the same commit. A fix that needs a file under `tasks/`, a migration, a production write, or auth or payment logic is not made here: ask item 1's question again without `Fix`.

   Commit it from the main checkout's top level, with these written out: the workspace; the branch (for the group, the default branch); the commit Step 2 reviewed (for a branch, the sha on its latest `REVIEWED:` line; for the group, the `PIN=` value Step 2b step 3's `add` printed for it); and each file the fix edited.

   ```bash
   python3 sysop/scripts/feature_branch.py fix-commit "<workspace>" "<branch>" "<reviewed commit>" <each file the fix edited>
   ```

   It prints `COMMITTED: <branch> <sha>`. **Exit 5** (`REFUSED:`) committed nothing: put back each file you edited for the fix, then ask item 1's question again without `Fix`. **Any other non-zero exit**: stop and show its output; it leaves nothing staged.

3. **For a branch, take the commit in.** For the group, go to item 4: it has no pending doc, and a Codex or Antigravity close records it after item 4's re-check, at the commit the re-check pinned, as `_shared/codex-lifecycle.md` says for any review of the group.
   1. Record it as the commit this close reviews, with the close id `begin` printed:

      ```bash
      python3 sysop/scripts/close_arms.py reviewed "<close-id>" "<branch>" --own-commit
      ```

      It prints `REVIEWED: <branch> <sha>`. **Exit 1** (`NOT RECORDED:`): hold the branch out, as item 1's option does. **Exit 2**: stop and show its stderr.
   2. Re-stamp its pending doc, with the reviewed commit from item 2 written out:

      ```bash
      python3 sysop/scripts/pending_doc_hold.py restamp "<workspace>" "<branch>" "<reviewed commit>"
      ```

      It writes nothing. `NO DOC:`, `NO TIP:`, `UNKNOWN TIP:`, `UNREADABLE:` and `CURRENT:` lines need no answer. After an `ASK:` line, ask with `AskUserQuestion`, showing its `DOC:` and `SUMMARY:` lines and the fix commit's files: `Re-stamp it: the summary still describes the branch`, or `Hold it out: re-run /document-work first`. Mark `Re-stamp it` (Recommended) when the fix changed no behaviour the summary describes. On `Re-stamp it`, run the same command with `--write` added; it prints a `RESTAMPED:` line per doc. **Exit 5** (`REFUSED:`) from either run: hold the branch out, and carry the line to Step 8's row: re-running `/document-work` on the branch refreshes the doc. **Any other non-zero exit**: stop and show its output.
   3. Run Step 2a step 3a's `ignored_refs.py` command for the branch again, with its workspace and `<base>` written out, and not that step's `exited` command. **Any exit but 0**: hold the branch out, with its lines on Step 8's row.

4. **Re-check the target.** Run Step 2b again for this one target, at its new commit, from step 0 through step 4, then the HARD RULE's checks: step 1's diff, step 2's baseline, step 3's pin and prompt, step 3b's security gate, step 4's model check, reply check and receipts, and the five checks. Change two things only:
   - Each prompt gains a `## Violations being fixed` block after `## Diff`. List in it, verbatim, each violation the earlier verdict gave, then this line: *"For each violation above, say whether this diff closes it. For each test the fix commit adds, say whether it would fail with the fix reverted, and BLOCK a test that would not."*
   - Run no `gate_verdict.py record` for this target.

   `VERDICT: APPROVED` from every reviewer the re-run spawned: the target goes on as approved, and its `NOTES:` join Step 2b's for `4a-fix`. Anything else (a `VERDICT: BLOCKED` or a void verdict) brings the target back to this arm: item 1 asks again, and `Fix` is not offered. The fix commit stays on the branch.

See `REFERENCE.md` § *Step 2b — a BLOCKED target*.
