#!/usr/bin/env python3
"""trailer_probe.py — `/document-work` Step 2: does the branch already carry the task's trailer?

    python3 sysop/scripts/trailer_probe.py "<TASK_ID>" "<default branch>"

Looks for `Doc-Work: <TASK_ID>` on every commit HEAD adds to the default branch, local and as
last fetched, and not on the tip alone: a commit can land after the close-out commit. On the
default branch itself it reads the tip. Prints one line: `CARRIED: <commit> <subject>` or
`NOT CARRIED: …` (both exit 0), or `NO COMMITS: …` (exit 1, HEAD adds nothing). Exit 2: a ref
did not resolve or git failed. Exit 3: an operand was not substituted. `CHECKS PENDING: …`
(exit 4) comes before any of them: the branch's last commit, merges aside, has the
`Checks-Pending:` line an executor writes before its checks, so they never finished. A second line
says what clears it. It writes nothing.

The skill text is the contract: `/document-work` Steps 0 and 2 say what each line means and what the
step does with it. This file was that step's heredoc until Phase 567, moved verbatim; the
`CHECKS PENDING:` answer is later.
"""
import os, re, subprocess, sys
task, base = (sys.argv[1], sys.argv[2]) if len(sys.argv) == 3 else ("", "")
if not task.strip() or not base.strip() or "<" in task + base:
    print("ERROR: substitute <TASK_ID> and <default branch> (Step 0), quoted", file=sys.stderr)
    sys.exit(3)

def git(*args):
    r = subprocess.run(["git"] + list(args), capture_output=True)
    return r.returncode, os.fsdecode(r.stdout), os.fsdecode(r.stderr).strip()

def resolves(ref):
    return git("rev-parse", "--verify", "--quiet", ref + "^{commit}")[0] == 0

# The remote /sitrep reads: `origin` when it exists, else the only remote.
remotes = [r for r in git("remote")[1].splitlines() if r.strip()]
remote = ("origin" if git("symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")[0] == 0
          or "origin" in remotes or len(remotes) != 1 else remotes[0])
# The default branch, local and as last fetched: a workspace may hold either one.
bases = [r for r in ("refs/heads/" + base, "refs/remotes/" + remote + "/" + base) if resolves(r)]
if not bases:
    print("ERROR: neither refs/heads/" + base + " nor refs/remotes/" + remote + "/" + base
          + " resolves; re-run Step 0", file=sys.stderr)
    sys.exit(2)
if git("branch", "--show-current")[1].strip() == base:
    # On the default branch, the tip alone.
    walk, read = ["-1", "HEAD"], "the tip of " + base
else:
    # The branch's own commits, the set /sitrep reads the trailer from.
    walk = ["HEAD", "--not"] + bases + ["--glob=refs/sysop/merged-pr-heads/*"]
    read = "the commits HEAD adds to " + base
    # The commit and the line `feature_branch.py base` stops `/review-close` on, read the same way.
    rc, last, err = git("log", "-1", "--first-parent", "--no-merges", "--format=%h %s%n%B", *walk)
    if rc != 0:
        print("ERROR: git log failed: " + err, file=sys.stderr)
        sys.exit(2)
    named, _, message = last.partition("\n")
    if re.search(r"(?mi)^[ \t]*Checks-Pending:", message):
        print("CHECKS PENDING: " + named)
        print("  To clear it: run the project's pre-merge checks in the branch's workspace and fix what they find, then commit on top of it (`--allow-empty` when nothing changed) and run /document-work.")
        sys.exit(4)
rc, out, err = git("log", "--format=%H%x1f%s%x1f%(trailers:key=Doc-Work,valueonly,separator=%x1f)%x1e", *walk)
if rc != 0:
    print("ERROR: git log failed: " + err, file=sys.stderr)
    sys.exit(2)
if not out.strip():
    print("NO COMMITS: HEAD adds no commit to " + base + ", so nothing can carry the trailer")
    sys.exit(1)
for rec in out.split("\x1e"):
    f = rec.strip("\n").split("\x1f")
    if len(f) > 2 and task in [v.strip() for v in f[2:]]:
        print("CARRIED: " + f[0][:12] + " " + f[1])
        sys.exit(0)
print("NOT CARRIED: no commit in " + read + " carries Doc-Work: " + task)
