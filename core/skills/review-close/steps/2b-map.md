   - **First, record that this arm loaded**, from the main checkout's top level, with the close id `begin` printed and the skill directory the stub named written out:

      ```bash
      python3 sysop/scripts/close_arms.py loaded "<close-id>" 2b-map 2c510e298c7db091 "<skill directory>"
      ```

      It prints `LOADED: 2b-map`. **Exit 2**: stop and show its stderr.

   - **The project declares a convention-map program** (`check` printed `MAP: <the declaration>`). The copy it cuts for a target is part of that target's authority, beside the `CLAUDE.md` sections step 1 measured, whatever their `TOTAL`; on a `TOTAL` of `0` it is the map `steps/2b-no-conventions.md` hands the agent.

   - **For each target an agent will review** (not one step 0 skipped, nor one whose convention lookup printed `REUSE`), before its spawn, from the main checkout's top level:

      ```bash
      python3 sysop/scripts/convention_map.py run "<target>" "<default branch>"
      ```

      **Exit 2: stop and show its output.** Exit 0: keep the path on its last line, `COPY: <path> (<n> characters)`, for this target alone.

   - **In that target's prompt, append this to the `## Project conventions` block**, after the sections or the conventions file, with the path written out:

      ```text
      Also read the file at <the COPY: path> IN FULL before reviewing. It holds the
      project's convention-map sections for the paths this target changed, cut by the
      project's own program, and it binds as the sections above do: route each changed
      file against it too, and name its sections in ROUTING. If it is missing or empty,
      STOP and report exactly that instead of reviewing. Read it in pages — offset and
      limit, at most 100 lines a page, fewer if a page is refused — until a page ends at
      its last line. Then put a line for it directly above `ROUTING:`, one line per file
      you were handed (the conventions file's included):
          READ: <N> lines, last: <the file's last non-blank line, copied exactly>
      where N is the number your file tool shows on that line. A verdict without the
      line, or with one that does not match the file, is void.
      ```

   - **At step 4, check this receipt as well**, for every agent handed a map copy, with the copy's path and every `READ:` line the agent gave written out (an empty body when it gave none); the check finds the one that matches this copy:

      ```bash
      python3 sysop/scripts/review_pins.py receipt "<the map copy's absolute path>" <<'SYSOP_RECEIPT_EOF'
      <the agent's READ: lines, verbatim>
      SYSOP_RECEIPT_EOF
      ```

      Its outcomes are step 4's: `RECEIPT OK` keeps the verdict, exit 1 (`MISMATCH:`) voids it, exit 2 stops.
