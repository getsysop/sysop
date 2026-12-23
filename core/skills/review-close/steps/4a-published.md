   - **First, record that this arm loaded**, from the main checkout's top level, with the close id `begin` printed and the skill directory the stub named written out:

      ```bash
      python3 sysop/scripts/close_arms.py loaded "<close-id>" 4a-published 84b872594383a313 "<skill directory>"
      ```

      It prints `LOADED: 4a-published`. **Exit 2**: stop and show its stderr.

   - **Published** — **do not rebase it at all.** Check out the merge target and take the branch with a merge commit. When item 1 printed `RECORDED HEAD: none` or `RECORDED HEAD: not usable`:
     `git checkout "<merge target>" && git merge --no-ff -m "merge <branch> (published — not rebased)" refs/heads/<branch>`

     **When item 1 printed `RECORDED HEAD: <ref>`, merge that head first, with `-s ours`, then the branch**, the ref written out:
     `git checkout "<merge target>" && git merge --no-ff -m "record <ref> as landed" -s ours "<ref>" && git merge --no-ff -m "merge <branch> (published — not rebased)" refs/heads/<branch>`
     The `-s ours` merge changes no file; it gives the branch merge a base past every commit the head holds. A `status:` conflict that still appears is two actors: STOP, per item 4. Once the branch merge has committed (after item 4's `merge --continue`, if it stopped), flatten it, from the main checkout's top level with the three values written out:

     ```bash
     python3 sysop/scripts/published_merge.py flatten "<merge target>" "<branch>" "<ref>"
     ```

     It prints `FLATTENED:` and replaces the two merges with one merge of the target and the branch, holding the same tree and message, so other branches inside the head are not read as merged. **Exit 2**: nothing changed; stop and show its line. **Exit 3**: write the operands out and re-run.

     **Whenever the `-s ours` merge committed and the branch merge did not**, the record commit is still on the target. On a 4a-SKIP, or when the branch merge failed without starting a merge (no `MERGE_HEAD`), remove it before the next branch or the stop, after `git merge --abort` where a merge is in progress, with the same values:

     ```bash
     python3 sysop/scripts/published_merge.py drop "<merge target>" "<ref>"
     ```

     It prints `DROPPED:`. **Exit 2**: nothing changed; stop and show its line. **Exit 3**: write the operands out and re-run.

     **On a STOP that leaves the merge in progress for a person** (item 4's two actors, a parked body conflict), leave it, and put both follow-ups in the stop, written out: after `git -c core.editor=true merge --continue`, `python3 sysop/scripts/published_merge.py flatten "<merge target>" "<branch>" "<ref>"`; after `git merge --abort`, `python3 sysop/scripts/published_merge.py drop "<merge target>" "<ref>"`. Either one, skipped, leaves the head an ancestor of the target.

     **Trailers the project's commit convention requires** (read the consumer `CLAUDE.md`'s commit section — a `Co-Authored-By:` or ticket trailer a hook checks) go on each `git merge` of the command, the `-s ours` merge included, in ONE final `-m`, one trailer per line — `git merge --no-ff -m "merge <branch> (published — not rebased)" -m "<Trailer>: <value>" refs/heads/<branch>`, with several trailers newline-separated inside that one argument, because git reads only the last paragraph as the trailer block — so no amend is needed afterwards.

     Rebasing a published branch rewrites history the remote already has: measured, a branch sitting at `0 0` against `origin/<branch>` comes out **1 behind, 2 ahead** with a new tip, after which `origin/<branch>` is an ancestor of nothing this close merges and every PR tracking it points at abandoned commits. `--no-ff` leaves `<branch>` exactly where it was while putting its **actual commits** on the merge target.
     **`-m` is not optional.** `git merge` decides whether to open an editor from whether stdin is a terminal, so the same command is silent in one context and blocks in another; `-m` removes the question. This is the same editor hazard the non-interactive `git -c core.editor=true merge --continue` form exists for, in a second verb.
     **Do not "simplify" this arm back to a rebase, in place or through a throwaway ref.** **The cost, stated:** the merge target gains a merge commit instead of a linear replay. Under `pr` that costs nothing on `main` — the integration branch is squash-merged, so its internal shape is discarded. Under `direct` the merge commit lands on `main`, which is a real departure from this step's ff-only history and is the price of not rewriting a published branch.
     **Why not rebase through a throwaway ref.** That was tried and **withdrawn by this phase's own review round**, which measured what it broke: the branch's own commits never become ancestors of the merge target, so Step 4c's merged-branch filter reads `rev-list --count <branch> ^HEAD` = **2** and classifies a successfully merged branch `NOT-MERGED` — holding back its pending-doc, never flipping its task to `done`, never dropping its lock — and Step 6's `git branch -d` then **refuses** on a branch the same step forbids `-D` for. `--no-ff` scores `0` on that filter and deletes cleanly.
3. **Under the `pr` policy, a published branch's own PR does not survive this close, and nothing in it says so out loud.** The branch's commits reach the merge target, but `main` is written by a **squash** of the merge target, so GitHub never marks that PR merged. Step 6 then deletes the branch — `git push origin --delete refs/heads/<branch>`, which it runs for every branch this step merged — and deleting a PR's head branch **closes that PR as unmerged**. Nothing to run here: this close's integration PR does not exist until Step 4d opens it. Step 6's `pr` cleanup (its item 0) comments on that PR before it deletes the branch, and writes Step 8's `Superseded PRs:` row. (Under the Step 4-pre reuse shape none of this arises: that shape merges the branch's own PR.) **Under `direct` none of it applies:** the `--no-ff` merge commit reaches `main` itself, so GitHub marks the PR **MERGED** once Step 4d's push lands, and there is nothing to comment. Step 6 checks the PR's state before it deletes the branch (item 0 there); Step 8's row lists any it found still OPEN.
