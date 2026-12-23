#!/usr/bin/env python3
"""published_merge.py — `/review-close` Step 4a item 2's published arm, after its `-s ours` merge.

    python3 sysop/scripts/published_merge.py flatten "<merge target>" "<branch>" "<ref>"
    python3 sysop/scripts/published_merge.py drop    "<merge target>" "<ref>"

Run from the main checkout's top level, on the merge target. When Step 4a item 1 printed
`RECORDED HEAD: <ref>`, the arm merges `<ref>` into the merge target with `-s ours` (a commit
that changes no file) and then the branch, so the branch merge's base lies past every commit the
recorded head holds. That record commit must not stay in the merge target's history: there it
makes the head an ancestor of the target, and every other branch the head contains then reads as
merged to Step 4a item 1 (no `REPLAY 0`) and to Step 4c's ancestry count.

`flatten` checks that `HEAD` is the branch merge on top of the record commit (`HEAD^2` is
`refs/heads/<branch>`, `HEAD^1` merges `<ref>` and keeps its first parent's tree) and replaces it
with one merge commit of the record commit's first parent and the branch, holding `HEAD`'s tree
and message, read from the commit object; it is signed (`commit-tree -S`) when the merge it
replaces was. `drop` is for a branch item 4 4a-SKIPs or stops on, after `git merge --abort`: it checks that
`HEAD` is the record commit and moves the merge target back to its first parent. Each moves
`refs/heads/<merge target>` with the old value checked, and changes no file: the tree is the same.
The head is still an ancestor afterwards when the branch itself holds it, and `FLATTENED:` says so;
then every branch inside the head is inside the branch too, and is merged.

Exit 0 `FLATTENED: …` / `DROPPED: …`. Exit 2 `STOP: …`: `HEAD` is not that shape, a merge is
still in progress, the merge target is not checked out, or git failed; nothing was changed.
Exit 3 `STOP: …`: an operand is empty or still a `<placeholder>`.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

PLACEHOLDER = re.compile(r"<[^<>]*>")
GIT_ENV = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}


def say(code: int, line: str) -> None:
    print(line)
    sys.exit(code)


def git(*args: str) -> str:
    p = subprocess.run(["git", *args], capture_output=True, text=True, env=GIT_ENV)
    if p.returncode != 0:
        say(2, f"STOP: git {' '.join(args)} failed: {p.stderr.strip()}; nothing was changed")
    return p.stdout.strip()


def commit(rev: str) -> str:
    return git("rev-parse", "--verify", "--end-of-options", rev + "^{commit}")


def parents(sha: str) -> list[str]:
    return git("rev-list", "--parents", "-n", "1", "--end-of-options", sha).split()[1:]


def tree(sha: str) -> str:
    return git("rev-parse", "--verify", "--end-of-options", sha + "^{tree}")


AUTHOR = re.compile(r"author (.*) <(.*)> (\d+ [+-]\d{4})$")


def raw_commit(sha: str) -> "tuple[list[str], bytes]":
    """The commit object's header lines and its message, as stored: `git log` would add a
    signature check to both under `log.showSignature`."""
    p = subprocess.run(["git", "cat-file", "commit", sha], capture_output=True, env=GIT_ENV)
    if p.returncode != 0:
        say(2, f"STOP: git cat-file commit {sha[:12]} failed; nothing was changed")
    head, _, body = p.stdout.partition(b"\n\n")
    try:
        return head.decode("utf-8").split("\n"), body
    except UnicodeDecodeError:
        say(2, f"STOP: {sha[:12]}'s headers are not UTF-8; nothing was changed")


def operands(args: list[str], names: tuple[str, ...]) -> list[str]:
    if len(args) != len(names):
        say(2, f"STOP: usage: {' '.join(names)}; nothing was changed")
    for op in args:
        if not op.strip() or PLACEHOLDER.search(op):
            say(3, f"STOP: write the operand out, not {op!r}; nothing was changed")
    return args


def on_target(target: str) -> str:
    """`HEAD`'s commit, once the merge target is checked out and no merge is in progress."""
    ref = subprocess.run(["git", "symbolic-ref", "-q", "HEAD"], capture_output=True, text=True,
                         env=GIT_ENV).stdout.strip()
    if ref != f"refs/heads/{target}":
        say(2, f"STOP: HEAD is {ref or 'detached'}, not refs/heads/{target}; nothing was changed")
    git_dir = git("rev-parse", "--git-dir")
    if os.path.exists(os.path.join(git_dir, "MERGE_HEAD")):
        say(2, "STOP: a merge is still in progress; conclude it (`git -c core.editor=true merge "
               "--continue`) or abort it first; nothing was changed")
    return commit("HEAD")


def record_parent(record: str, ref_sha: str, ref: str) -> str:
    """The first parent of `record`, once `record` is the `-s ours` merge of `ref`."""
    ps = parents(record)
    if len(ps) != 2 or ps[1] != ref_sha:
        say(2, f"STOP: {record[:12]} is not a merge of {ref}; nothing was changed")
    if tree(record) != tree(ps[0]):
        say(2, f"STOP: {record[:12]} changes files, so it is not the `-s ours` merge of {ref}; "
               "nothing was changed")
    return ps[0]


def move(target: str, new: str, old: str, why: str) -> None:
    git("update-ref", "-m", f"published_merge: {why}", f"refs/heads/{target}", new, old)


def cmd_flatten(args: list[str]) -> None:
    target, branch, ref = operands(args, ("<merge target>", "<branch>", "<ref>"))
    head = on_target(target)
    branch_sha = commit(f"refs/heads/{branch}")
    ref_sha = commit(ref)
    ps = parents(head)
    if len(ps) != 2 or ps[1] != branch_sha:
        say(2, f"STOP: HEAD {head[:12]} is not the merge of refs/heads/{branch}; nothing was changed")
    base = record_parent(ps[0], ref_sha, ref)
    headers, msg = raw_commit(head)
    who = AUTHOR.match(next((h for h in headers if h.startswith("author ")), ""))
    if not who:
        say(2, f"STOP: cannot read the author of {head[:12]}; nothing was changed")
    env = {**GIT_ENV, "GIT_AUTHOR_NAME": who[1], "GIT_AUTHOR_EMAIL": who[2], "GIT_AUTHOR_DATE": who[3]}
    sign = ["-S"] if any(h.startswith(("gpgsig ", "gpgsig-sha256 ")) for h in headers) else []
    made = subprocess.run(["git", "commit-tree", *sign, tree(head), "-p", base, "-p", branch_sha,
                           "-F", "-"], input=msg, capture_output=True, env=env)
    try:
        if made.returncode != 0:
            say(2, f"STOP: git commit-tree failed: {made.stderr.decode().strip()}; nothing was changed")
        new = made.stdout.decode().strip()
    except UnicodeDecodeError:
        say(2, "STOP: git commit-tree printed bytes that are not UTF-8; nothing was changed")
    move(target, new, head, f"flatten the merge of {branch}")
    held = subprocess.run(["git", "merge-base", "--is-ancestor", ref_sha, branch_sha],
                          env=GIT_ENV).returncode == 0
    say(0, f"FLATTENED: {target} at {new[:12]}, the merge of {branch} on {base[:12]}; the -s ours "
           f"merge of {ref} is gone" + (f" ({branch} itself holds {ref})" if held else ""))


def cmd_drop(args: list[str]) -> None:
    target, ref = operands(args, ("<merge target>", "<ref>"))
    head = on_target(target)
    base = record_parent(head, commit(ref), ref)
    move(target, base, head, f"drop the -s ours merge of {ref}")
    say(0, f"DROPPED: {target} back at {base[:12]}; the -s ours merge of {ref} is gone")


SUBCOMMANDS = {"flatten": cmd_flatten, "drop": cmd_drop}


def main(argv: list[str]) -> None:
    if not argv or argv[0] not in SUBCOMMANDS:
        say(2, "STOP: usage: published_merge.py {flatten|drop} <operands>; nothing was changed")
    SUBCOMMANDS[argv[0]](argv[1:])


if __name__ == "__main__":
    main(sys.argv[1:])
