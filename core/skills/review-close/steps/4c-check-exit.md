   - **First, record that this arm loaded**, from the main checkout's top level, with the close id `begin` printed and the skill directory the stub named written out:

      ```bash
      python3 sysop/scripts/close_arms.py loaded "<close-id>" 4c-check-exit 6ccef4dfa15d0ef0 "<skill directory>"
      ```

      It prints `LOADED: 4c-check-exit`. **Exit 2**: stop and show its stderr.

   - **Exit 1 stops the close here, before the pending-docs are deleted and before the shared docs are staged.** Fix each `PROBLEM:` line, then re-run the check until it exits 0:
     - `removed` or `lost`: put the line back where `git show HEAD:<file>` has it, and take it out of any bullet it was joined onto.
     - `lines reordered`: put the lines back in the order `git show HEAD:PROJECT_STATUS.md` has them.
     - `added`: this close wrote the line in the wrong place. Move it into §6's entries, directly above the first one; do not delete it, because the pending-doc it came from is its only other copy.
     - `gained a line of §6's furniture`: take that text out of the changelog bullet it was joined onto; the line stays in §6.
     - `the same entry twice`: a copy that stands where another doc's entry belongs becomes that entry; a spare copy goes. If two docs owe the same words, add each one's branch name.
     - `an entry with no text`: write the line its doc owes in its place.
     - `new bullet(s)`: find each named doc's bullet in the changelog's diff. Write any that is missing, as the next row says. If every one is there, a rotated entry's words matched one of them: say so in Step 8 and, with no other `PROBLEM:` line, continue as on exit 0.
     - `§6 gained` too few, or a file that `is absent`: a write this close owes did not happen. If the same file `was deleted`, take that row first. Write it now from its pending-doc, as item 4 says, and re-run the check with the same names. Never leave a name out to make the count fit: item 6 deletes the doc, and it is the entry's only other copy.
     - `§6 gained` too many: this close wrote an entry twice, or one per doc where the Consolidation clause wants one line. Keep what item 4 says to write, and remove only lines this close wrote; if none is spare, stop and show the output.
     - `§6 holds` a different count, or the entry order: rotate exactly as the Rotation check says.
     - a heading or `## [Unreleased]` that appears twice: move this close's bullets under the copy `HEAD` already had, and delete the copy `HEAD` did not have.
     - a deleted file: restore it with `git checkout HEAD -- <file>` and redo this close's writes to it.
     Looping over the files these lines name? Name the loop variable `entry`, never `path`: in zsh `path` is tied to `$PATH`.
   - **Exit 2:** the check could not do its job, and its `RESULT: UNCHECKED` line says why: no repository, §6 missing or there twice, an indented line directly under a §6 entry, a file or git read that failed, or more than one tracked changelog. Read `git diff -- PROJECT_STATUS.md` and the changelog's diff by hand for the five things item 5 names, then continue. Count `ROTATED:` by hand for Step 8.
   - **No `RESULT:` line, whatever the exit code**, or `can't open file`, is not one of those arms: the script is not installed, or its `ERROR:` line says no doc was named, or one that is absent from `sysop/runtime/pending-docs/`, held, unreadable, or not a pending doc. Name every doc this close routed and no other, and re-run. Otherwise stop, as the pre-flight says.
