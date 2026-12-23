#!/usr/bin/env python3
"""pr_head_check.py — `/review-close` Step 4a: does a recorded PR head contain the branch's commits?

    python3 sysop/scripts/pr_head_check.py "<branch>" "<merge target>" "<default branch>" "<base>"

Run from the repo root, under either merge policy. `<base>` is the `BASE:` Step 2a step 1
printed for the branch, the commit its review's diffs started from. Prints `RECORDED HEAD: none`,
`RECORDED HEAD: not usable — …`, or the head followed by the `SKIP` and `REPLAY` commit lists.
The head is chosen by `gate_verdict.recorded_head`, the rule `feature_branch.py base` uses.
A git failure, an unsubstituted operand or a `<base>` that is not a full commit id exits 3.

Then, when the commit Step 4a's merge starts from is not at or past `<base>`, an `UNREVIEWED:`
line and the commits it would bring in that are neither the review's nor already in the merge
target, `<default branch>` or `origin/<default branch>`. `<base>` is past the fork point when
Step 2 read a recorded head: the line means Step 4a did not choose that head again.

Then a `CLOSED TASK EDITED: <path> — …` line, and a `show:` line under it, for each task body
the branch edited that the merge target has since moved to `tasks/archive/` or deleted
(`_closed_tasks.py` holds the check), and a `CLOSED TASK RE-ADDED: <path> — …` line for each body
the branch adds that the merge target has since closed under `tasks/archive/`, or moved to the
other live directory (`open/` ↔ `deferred/`). The branch's edits are read from
`merge-base <recorded head> <branch>` when the head is usable, the range `--onto` replays, and
from `merge-base <merge target> <branch>` otherwise. With a usable head the published arm merges
that head into the target with `-s ours` before the branch, so its `--no-ff` merge reads the same
range.

The skill text is the contract: `/review-close` Step 4a says what each line means. This file
was that step's heredoc until Phase 387 (`Q-409` P3), moved verbatim.
"""
import os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _closed_tasks  # noqa: E402
from gate_verdict import recorded_head  # noqa: E402
if len(sys.argv) != 5:
    print("usage: pr_head_check.py <branch> <merge target> <default branch> <base> — STOP.")
    sys.exit(3)
branch, target, default, base = sys.argv[1:]
if not branch or not target or not default or "<" in branch + target + default + base:
    print("UNSUBSTITUTED or empty operand — write the branch, the merge target, the default branch "
          "and Step 2's base out. STOP.")
    sys.exit(3)
if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", base):
    print(f"{base!r} is not the full commit id Step 2a step 1's BASE: line printed — STOP.")
    sys.exit(3)
# The branch as a branch: bare, a tag of its name resolves first (`Q-686`). A name with no
# local branch fails the first `rev-list`, which exits 3. The merge target is a local branch too.
ref = f"refs/heads/{branch}"
tgt = f"refs/heads/{target}"
def git(*args):
    r = subprocess.run(["git", *args], capture_output=True)
    if r.returncode != 0:
        print(f"git {' '.join(args)} failed: {os.fsdecode(r.stderr).strip()} — STOP.")
        sys.exit(3)
    return os.fsdecode(r.stdout).split()
git("rev-parse", "--verify", "--quiet", base + "^{commit}")
# A default branch that does not resolve would drop both of its refs from `unreviewed`'s
# exclusions and name commits the review counted as the default branch's.
git("rev-parse", "--verify", "--quiet", f"refs/heads/{default}^{{commit}}")
best, skip, replay, extra = recorded_head(git, ref, [tgt])
def unreviewed(start):
    """The commits a merge starting from `start` brings in that the review's diff, from `base`,
    did not show and that nothing the review counted as `<default branch>`'s already holds."""
    sides = [tgt, f"refs/heads/{default}", f"refs/remotes/origin/{default}"]
    have = [s for s in sides if subprocess.run(["git", "show-ref", "--verify", "--quiet", s],
                                               capture_output=True).returncode == 0]
    found = git("rev-list", base, "^" + start, *["^" + s for s in have])
    if found:
        print(f"UNREVIEWED: {len(found)} commit(s) this merge brings in that Step 2's diff, from "
              f"{base[:12]}, did not show:")
        for sha in found:
            out = subprocess.run(["git", "log", "-1", "--format=%h %s", sha], capture_output=True)
            print("  " + os.fsdecode(out.stdout).strip())
def closed_task_edits(since):
    try:
        base, found = _closed_tasks.closed_task_edits(ref, tgt, since)
    except _closed_tasks.NoMergeBase as e:
        print(f"{e}, so the closed-task check cannot run. Unshallow and re-run — STOP.")
        sys.exit(3)
    except _closed_tasks.GitFailed as e:
        print(f"{e} — STOP.")
        sys.exit(3)
    for line in _closed_tasks.lines(found, base, ref, "the branch", target):
        print(line)
if not best:
    print("RECORDED HEAD: none")
    unreviewed(tgt)
    closed_task_edits(tgt)
    sys.exit(0)
if extra:
    print(f"RECORDED HEAD: not usable — {best} lacks {len(extra)} commit(s) the merge "
          "target already has, and --onto would replay them")
    unreviewed(tgt)
    closed_task_edits(tgt)
    sys.exit(0)
print(f"RECORDED HEAD: {best}")
print(f"SKIP {len(skip)} commit(s) PR #{best.rsplit('/', 1)[1]}'s head contains:")
for sha in reversed(skip):
    out = subprocess.run(["git", "log", "-1", "--format=%h %s", sha], capture_output=True)
    print("  " + os.fsdecode(out.stdout).strip())
print(f"REPLAY {len(replay)} commit(s)")
unreviewed(best)
closed_task_edits(best)
