#!/usr/bin/env python3
"""feature_branch.py — `/review-close` Step 2a: the landed check, or keep a gitignored file the branch reads.

    python3 sysop/scripts/feature_branch.py landed       "<branch>" "<default branch>"
    python3 sysop/scripts/feature_branch.py keep-ignored "<workspace>" "<path>" "<commit or copy>" [<path>...]
    python3 sysop/scripts/feature_branch.py base         "<branch>" "<default branch>"
    python3 sysop/scripts/feature_branch.py since        "<branch>" "<default branch>" "<commit>"
    python3 sysop/scripts/feature_branch.py fix-commit   "<workspace>" "<branch>" "<reviewed commit>" <path>...
    python3 sysop/scripts/feature_branch.py merged       "<branch>" "<merge target>" "<default branch>"
    python3 sysop/scripts/feature_branch.py forget       "<branch>" [<branch>...]

Run from the repo root. `landed` (step 0b) prints `LANDED: …`, `UNRECORDED SQUASH: …` (a held branch
no recorded head contains, whose files `<default branch>` took in the commit it names) or
`NOT LANDED — <reason>`. It reads the pending docs in this checkout and in the branch's workspaces,
and the branch's merge record.
`merged` (Step 4a, after each merge) writes that record, `refs/sysop/merged-by-close/<branch>` at
the branch's tip, when the merge target is `<default branch>` and contains the tip: `RECORDED:`,
or `NOT RECORDED:` (exit 0) for another merge target; exit 1 when the default branch does not
contain the tip, 3 on a placeholder. `landed` takes a record equal to the branch's tip, inside
`<default branch>`, as a close's merge whose Step 6 never ran (`Q-648`). `forget` (Step 6) deletes
the named branches' records and any record whose branch is gone, printing `FORGOTTEN:` for each.
`since` (step 0b, before a head is recorded on an `UNRECORDED SQUASH:` line that says the default
branch has changed the branch's files since) prints what `<default branch>` did to those files
after `<commit>`, outside tasks/ and sysop/, as a stat, then `GONE: <n> of the <m> lines the
branch added are not in <default>'s tip` with the missing lines by file, or `SINCE: nothing`.
`base` (step 1) prints `BASE: <sha>`, the commit every Step 2 diff of the branch starts from:
its newest common ancestor with `<default branch>` or `origin/<default branch>`, or where a
usable recorded PR head and the branch meet when the branch has commits past that head, computed
by `gate_verdict.py`'s `ends`, so the verdict key and the reviewed diff share one base. It exits 3
on a placeholder and 2 when git cannot compute it. When the branch's last commit, merges
aside, has a `Checks-Pending:` line, which an executor writes before its checks and removes after
them, it prints `CHECKS PENDING: <commit> <subject>`, then a line saying what clears it, and no
base, and exits 4.
`keep-ignored` (step 3a) carries out the answers about gitignored files the branch reads:
`commit` adds every path it is given to the branch in one commit (refused, exit 5, outside a
linked worktree; a symlink among them, or a failed add or commit, exits 4 and leaves none of
them staged), `copy` puts one path in the main checkout. `fix-commit` (Step 2b's fix arm) commits the named paths in the workspace
as one commit on `<branch>`, which must be checked out there at the full `<reviewed commit>`,
and prints `COMMITTED: <branch> <sha>`; it refuses (exit 5, committing nothing) a clone, another
checked-out branch or commit, a path under `tasks/` or outside the workspace, a symlink, staged
changes, changes to paths it was not given, or no change at all. A missing or unknown
subcommand exits 2.

The skill text is the contract: `/review-close` Step 2a, steps 0b and 3a, says what each
line and each exit code means. Both subcommands were that step's two heredocs until
Phase 387 (`Q-409` P3), moved verbatim.
"""
import sys

_SUBCOMMANDS = ('landed', 'keep-ignored', 'base', 'fix-commit', 'since', 'merged', 'forget')
MERGE_RECORDS = 'refs/sysop/merged-by-close/'
if len(sys.argv) < 2 or sys.argv[1] not in _SUBCOMMANDS:
    sys.stderr.write('usage: ' + sys.argv[0] + ' {' + '|'.join(_SUBCOMMANDS) + '} <args>\n')
    sys.exit(2)
_SUBCOMMAND = sys.argv.pop(1)

if _SUBCOMMAND == 'landed':
    import os, subprocess, sys
    from pathlib import Path
    try:
        import yaml
    except ImportError:  # PyYAML lives only in the project venv (BeanRider ISSUE-0049)
        import glob, os, subprocess
        _sites = []
        try:
            _r = subprocess.run(
                ["git", "rev-parse", "--git-common-dir"],
                capture_output=True, text=True, timeout=5,
                env=dict((_k, _v) for _k, _v in os.environ.items()
                     if _k not in ("GIT_DIR", "GIT_WORK_TREE",
                                   "GIT_COMMON_DIR", "GIT_INDEX_FILE")),
            )
            _g = _r.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            _g = ""
        for _root in ([os.path.dirname(os.path.abspath(_g))] if _g else []) + ["."]:
            for _layout in (".venv", "venv"):
                _sites += glob.glob(os.path.join(_root, _layout, "lib/python*/site-packages"))
        sys.path[:0] = _sites
        import yaml
    branch, default = sys.argv[1], sys.argv[2]
    if not branch.strip() or not default.strip() or "<" in branch + default:
        print("UNSUBSTITUTED or empty operand — write the branch and the default branch out. STOP.")
        sys.exit(3)
    def git(*args, cwd=None):
        r = subprocess.run(["git", *args], capture_output=True, cwd=cwd)
        return r.returncode, os.fsdecode(r.stdout).strip()
    import re
    fm_re = re.compile(r"^\ufeff?---\n(.*?)\n---", re.DOTALL)

    def docs_naming(where):
        """(name, frontmatter) of each pending doc in `where` whose `branch:` is the branch."""
        found = []
        for doc in sorted(Path(where, "sysop/runtime/pending-docs").glob("*.md")):
            try:
                m = fm_re.match(doc.read_text(encoding="utf-8"))
                fm = yaml.safe_load(m.group(1)) if m else None
            except Exception:
                continue
            if isinstance(fm, dict) and str(fm.get("branch") or "") == branch:
                found.append((doc.name, fm))
        return found

    # The branch's workspaces other than this checkout: the `workspace:` of each lock naming it,
    # then each linked worktree git lists it checked out in.
    spaces = []
    for lk in sorted(Path("sysop/runtime/locks").glob("*.lock")):
        if not lk.is_file():
            continue
        fields = {}
        for line in lk.read_text(encoding="utf-8", errors="replace").splitlines():
            k, sep, v = line.partition(":")
            if sep and k not in fields:
                fields[k] = v.strip()
        if fields.get("branch") == branch:
            spaces.append(fields.get("workspace") or "")
    rc, listing = git("worktree", "list", "--porcelain")
    listed = None
    for line in (listing.splitlines() if rc == 0 else []):
        if line.startswith("worktree "):
            listed = line[len("worktree "):]
        elif line == f"branch refs/heads/{branch}" and listed:
            spaces.append(listed)
    workspaces, seen = [], {Path.cwd().resolve()}
    for ws in spaces:
        if ws and Path(ws).is_dir() and Path(ws).resolve() not in seen:
            seen.add(Path(ws).resolve())
            workspaces.append(ws)

    # A close held the docs in this checkout's pending-docs, and only a held doc carries
    # `held_since:`. A doc still in a workspace is one no close collected: its PR merged outside
    # a close (`Q-727`).
    held = docs_naming(".")
    stamped = any(fm.get("held_since") for _, fm in held)
    named = [f"held doc {', '.join(name for name, _ in held)}"] if held else []
    # A close's merge record (`Q-648`): Step 4a wrote it at the tip it merged into the default
    # branch, and Step 6 deletes it, so one that still equals the tip, inside the default branch,
    # is a close that stopped after merging. A doc is not needed: Step 4c may have routed it.
    rc, own = git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}")
    recorded = (rc == 0 and branch != default
                and git("rev-parse", "--verify", "--quiet",
                        f"{MERGE_RECORDS}{branch}^{{commit}}") == (0, own)
                and git("merge-base", "--is-ancestor", own, f"refs/heads/{default}")[0] == 0)
    if recorded:
        named.insert(0, f"merge record {own[:12]}")
    for ws in workspaces:
        # Only from a workspace on the branch: a detached or mid-rebase one may hold work the
        # branch does not, which the dirty check below reads only on the branch.
        if git("branch", "--show-current", cwd=ws)[1] == branch:
            named += [f"doc {name} in workspace {ws}" for name, _ in docs_naming(ws)]
    if not named:
        print("NOT LANDED — no pending doc names it, in sysop/runtime/pending-docs/ or in a "
              "workspace of the branch")
        sys.exit(0)
    rc, own = git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}")
    if rc != 0:
        print(f"NOT LANDED — no local branch {branch}")
        sys.exit(0)
    rc, out = git("for-each-ref", "--contains", own, "--format=%(refname)",
                  "refs/sysop/merged-pr-heads/")
    heads = sorted(out.split(), key=lambda r: (len(r), r)) if rc == 0 else []
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    took, kept = None, ""
    if heads:
        containers = heads
        via, past = f"PR #{heads[0].rsplit('/', 1)[1]}", "past every recorded head"
    elif branch == default:
        print(f"NOT LANDED — no recorded PR head contains it, and {default} does not")
        sys.exit(0)
    elif git("merge-base", "--is-ancestor", own, f"refs/heads/{default}")[0]:
        # A close merged it (`held_since:`), yet no recorded head contains it and `<default>`
        # does not: a squash from before PR heads were recorded may have shipped it. Find where
        # `<default>` took its files, so a person can record that PR's head (`Q-727`).
        why, kept = "", ""
        if stamped:
            import reverted_heads
            try:
                took = reverted_heads.took_files(".", own, f"refs/heads/{default}")
            except reverted_heads.GitFailed as e:
                why = f" (where {default} took its files was not read: {e})"
            if took:
                try:
                    kept = reverted_heads.kept_since(".", own, f"refs/heads/{default}")
                except reverted_heads.GitFailed as e:
                    took, why = None, (f" ({default} took its files in {took[0][:12]}, but whether "
                                       f"it still holds them was not read: {e})")
        if took and kept == "lost":
            # A revert since: recording the head would land work the default branch dropped.
            print(f"NOT LANDED — no recorded PR head contains it, and {default} does not; "
                  f"{default} took its files in {took[0][:12]}, and has lost part of them since")
            sys.exit(0)
        if took and took[1] and git("rev-parse", "--verify", "--quiet",
                                    f"refs/sysop/merged-pr-heads/{took[1]}")[0] == 0:
            print(f"NOT LANDED — no recorded PR head contains it, and {default} does not; "
                  f"{default} took its files in {took[0][:12]}, but PR #{took[1]}'s recorded head "
                  "does not contain it")
            sys.exit(0)
        if not took:
            print(f"NOT LANDED — no recorded PR head contains it, and {default} does not{why}")
            sys.exit(0)
        containers, past = [own], f"past the local branch, whose files {default} took"
    elif not stamped and not recorded:
        print(f"NOT LANDED — {default} contains it, but no doc naming it carries held_since:")
        sys.exit(0)
    else:
        containers = [f"refs/heads/{default}"]
        via, past = f"in {default}", f"past {default}"
    import _ignored_link

    def noise(where, entry):
        """An untracked symlink whose target is ignored, as Step 1a and 1-pre read it
        (`_ignored_link.py`): inside the workspace by its own rules, else by this repository's."""
        return _ignored_link.ignored_link(where, entry, ".")
    tips = []
    for ws in workspaces:
        rc, tip = git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=ws)
        if rc == 0:
            tips.append((f"workspace {ws}", tip))
        # `-z`, read unstripped: plain `--porcelain` C-quotes a name holding a space, a `"`, a
        # backslash, a control character or a non-ASCII byte (`?? "sp ace"`), which names no
        # file, so `noise` read a tooling link as work. A rename's or copy's second field is its
        # old path, consumed here, not an entry.
        fields, st = iter(os.fsdecode(subprocess.run(
            ["git", "status", "--porcelain", "-z", "--untracked-files=normal"], capture_output=True, cwd=ws).stdout).split("\0")), []
        for f in fields:
            if not f:
                continue
            if "R" in f[:2] or "C" in f[:2]:
                next(fields, None)
            st.append(f)
        if (git("branch", "--show-current", cwd=ws)[1] == branch
                and [ln for ln in st if not (ln.startswith("?? ") and noise(ws, ln[3:]))]):
            print(f"NOT LANDED — workspace {ws} has uncommitted work on it")
            sys.exit(0)
    rc, out = git("ls-remote", "origin", f"refs/heads/{branch}")
    if rc != 0:
        print("NOT LANDED — could not read origin's copy of it (git ls-remote failed)")
        sys.exit(0)
    if out:
        tips.append((f"origin/{branch}", out.split()[0]))
    for label, tip in tips:
        if not any(git("merge-base", "--is-ancestor", tip, c)[0] == 0 for c in containers):
            print(f"NOT LANDED — {label} is at {tip[:12]}, {past}")
            sys.exit(0)
    if took:
        sha, pr = took
        print(f"UNRECORDED SQUASH: " + (f"PR #{pr} — {default} took its files in {sha[:12]}" if pr else
              f"{default} took its files in {sha[:12]}, whose subject names no PR") +
              f", and no recorded head contains it" +
              (f"; {default} has changed its files since" if kept == "changed" else "") +
              f"; {'; '.join(named)}")
    else:
        print(f"LANDED: {via} — {'; '.join(named)}")

elif _SUBCOMMAND == 'since':
    import os, re
    if len(sys.argv) != 4 or any(not a.strip() or re.search(r"<[^<>]*>", a) for a in sys.argv[1:]):
        print("UNSUBSTITUTED or empty operand — write the branch, the default branch and the "
              "commit out. STOP.")
        sys.exit(3)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import reverted_heads
    try:
        _report = reverted_heads.since_report(".", f"refs/heads/{sys.argv[1]}",
                                              f"refs/heads/{sys.argv[2]}", sys.argv[3])
    except reverted_heads.GitFailed as e:
        print(f"feature_branch.py since: {e}", file=sys.stderr)
        sys.exit(2)
    print(_report.rstrip("\n") if _report else "SINCE: nothing")

elif _SUBCOMMAND == 'base':
    import re
    if len(sys.argv) != 3 or any(not a.strip() or re.search(r"<[^<>]*>", a) for a in sys.argv[1:]):
        print("UNSUBSTITUTED or empty operand — write the branch and the default branch out. STOP.")
        sys.exit(3)
    from gate_verdict import GIT_ENV, Refuse, ends
    try:
        _tip, _base = ends(sys.argv[1], sys.argv[2])
    except Refuse as e:
        print(f"feature_branch.py base: {e}", file=sys.stderr)
        sys.exit(2)
    # The branch's last commit of its own: a commit made on top is somebody's later decision about
    # the branch, and a merge that only brings the default branch in is not. `_base` is excluded so
    # a line that reached the default branch in a squash message marks no branch cut there.
    # A whole line anywhere in the message, in any case and indented or not, not a parsed trailer:
    # git reads trailers from the last paragraph only, and a miss here lets the branch through.
    import os, subprocess
    _r = subprocess.run(["git", "log", "-1", "--first-parent", "--no-merges",
                         "--format=%h %s%n%B", _tip, "^" + _base, "--"],
                        capture_output=True, env=GIT_ENV)
    if _r.returncode:
        print("feature_branch.py base: cannot read the last commit's message: "
              + os.fsdecode(_r.stderr).strip(), file=sys.stderr)
        sys.exit(2)
    _named, _, _message = os.fsdecode(_r.stdout).partition("\n")
    if re.search(r"(?mi)^[ \t]*Checks-Pending:", _message):
        print("CHECKS PENDING: " + _named)
        print("  To clear it: run the project's pre-merge checks in the branch's workspace and fix what they find, then commit on top of it (`--allow-empty` when nothing changed) and run /document-work.")
        sys.exit(4)
    print(f"BASE: {_base}")

elif _SUBCOMMAND == 'keep-ignored':
    import filecmp, os, re, shutil, subprocess, sys
    from pathlib import Path
    if len(sys.argv) < 4:
        sys.stderr.write('usage: feature_branch.py keep-ignored "<workspace>" "<path>" '
                         '"<commit or copy>" [<path>...]\n')
        sys.exit(2)
    ws, rel, action, more = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    if (any(re.fullmatch(r"<[a-z][a-z -]*>", a) for a in [ws, rel, action] + more)
            or action not in ("commit", "copy")):
        print("ERROR: placeholder not substituted"); sys.exit(3)
    if more and action == "copy":
        print("ERROR: copy takes one path; run it once per path"); sys.exit(3)
    # A branch's `commit` answers go in one commit, so `pending_doc_hold.py restamp` can move
    # its doc's `branch_tip:` past it: the re-stamp takes exactly one commit.
    rels = list(dict.fromkeys([rel] + more))
    env = dict((k, v) for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"))
    def git(*a, where=ws):
        r = subprocess.run(["git", "-C", where, *a], capture_output=True, text=True,
                           errors="replace", env=env)
        if r.returncode:
            print("FAILED: git {}: {}".format(" ".join(a), r.stderr.strip())); sys.exit(4)
        return r.stdout.strip()
    src = Path(ws) / rel
    try:
        if action == "commit":
            # Step 3a offers `commit` only for a linked worktree: anywhere else the commit
            # would land on whatever the main checkout has checked out.
            # A relative common dir (a clone prints `.git`) is the workspace's, not this
            # process's working directory's. The worktree must also be this repository's, as
            # `fix-commit` checks: a worktree of a clone would take a commit no merge reads.
            common = os.path.realpath(os.path.join(ws, git("rev-parse", "--git-common-dir")))
            here = os.getcwd()
            mine = os.path.realpath(os.path.join(here, git("rev-parse", "--git-common-dir",
                                                           where=here)))
            if os.path.realpath(git("rev-parse", "--absolute-git-dir")) == common:
                print("REFUSED: {} is not a linked worktree; commit is offered only there".format(ws))
                sys.exit(5)
            if common != mine:
                print("REFUSED: {} is a linked worktree of another repository; commit is "
                      "offered only for this one's".format(ws))
                sys.exit(5)
            # Every path is checked before the first is staged, so a refusal stages nothing.
            for r in rels:
                if (Path(ws) / r).is_symlink():
                    print("FAILED: {} is a symlink; nothing is committed".format(r)); sys.exit(4)
            msg = ("fix: commit {}, which the branch reads".format(rels[0]) if len(rels) == 1
                   else "fix: commit {} files the branch reads\n\n{}".format(
                       len(rels), "\n".join(rels)))
            for step in (("add", "-f", "--", *rels), ("commit", "-m", msg, "--", *rels)):
                # Literal pathspecs: a path holding `[` or `*` names that file and nothing else.
                r = subprocess.run(["git", "--literal-pathspecs", "-C", ws, *step],
                                   capture_output=True, text=True, errors="replace", env=env)
                if r.returncode:
                    # Only these paths: anything else the worktree had staged stays staged.
                    subprocess.run(["git", "--literal-pathspecs", "-C", ws, "reset", "-q", "--", *rels],
                                   capture_output=True, env=env)
                    print("FAILED: git {}: {}; nothing committed".format(
                        step[0], (r.stderr or r.stdout).strip()))
                    sys.exit(4)
            short = git("rev-parse", "--short", "HEAD")
            for r in rels:
                print("COMMITTED: {} at {}".format(r, short))
        else:
            here = os.getcwd()
            if (os.path.realpath(git("rev-parse", "--absolute-git-dir", where=here))
                    != os.path.realpath(git("rev-parse", "--git-common-dir", where=here))):
                print("FAILED: run this from the main checkout"); sys.exit(4)
            dst = Path(git("rev-parse", "--show-toplevel", where=here)) / rel
            real, base = os.path.realpath(dst), os.path.realpath(ws)
            inside = real == base or real.startswith(base + os.sep)
            if dst.exists() and not inside and filecmp.cmp(src, dst, shallow=False):
                print("ALREADY: {} is in the main checkout".format(rel)); sys.exit(0)
            if os.path.lexists(dst):
                print("REFUSED: {} exists in the main checkout and is not the same file".format(dst))
                sys.exit(5)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            print("COPIED: {} -> {}".format(rel, dst))
    except OSError as exc:
        print("FAILED: {}".format(exc)); sys.exit(4)

elif _SUBCOMMAND == 'merged':
    # Step 4a item 5's merge record (`Q-648`). See `landed`, and `forget` for its removal.
    import os, re, subprocess
    args = sys.argv[1:]
    if len(args) != 3 or any(not a.strip() or re.search(r"<[^<>]*>", a) for a in args):
        print("UNSUBSTITUTED or empty operand — write the branch, the merge target and the "
              "default branch out. STOP.")
        sys.exit(3)

    def git(*a):
        r = subprocess.run(["git", *a], capture_output=True)
        return r.returncode, os.fsdecode(r.stdout).strip(), os.fsdecode(r.stderr).strip()

    branch, target, default = args
    if target != default:
        # Under `pr` the merge target is the integration branch or the reused PR branch,
        # which a squash replaces: a recorded PR head answers for those.
        print(f"NOT RECORDED: the merge target {target} is not {default}")
        sys.exit(0)
    rc, tip, err = git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}")
    if rc != 0 or branch == default:
        print(f"feature_branch.py merged: no local branch {branch} to record", file=sys.stderr)
        sys.exit(2)
    if git("merge-base", "--is-ancestor", tip, f"refs/heads/{default}")[0] != 0:
        print(f"NOT RECORDED: {default} does not contain {branch} at {tip[:12]}")
        sys.exit(1)
    # A record whose branch is gone is dropped first: refs are paths, so one left for a deleted
    # `<branch>/x` would refuse this one (and one for `<branch>`'s parent path the same way).
    for ref in git("for-each-ref", "--format=%(refname)", MERGE_RECORDS)[1].splitlines():
        if git("rev-parse", "--verify", "--quiet",
               f"refs/heads/{ref[len(MERGE_RECORDS):]}^{{commit}}")[0] != 0:
            git("update-ref", "-d", ref)
    rc, _, err = git("update-ref", f"{MERGE_RECORDS}{branch}", tip)
    if rc != 0:
        print(f"feature_branch.py merged: {err}", file=sys.stderr)
        sys.exit(2)
    print(f"RECORDED: {branch} at {tip[:12]}")

elif _SUBCOMMAND == 'forget':
    # Step 6's removal of the merge records `merged` wrote (`Q-648`).
    import os, re, subprocess
    args = sys.argv[1:]
    if not args or any(not a.strip() or re.search(r"<[^<>]*>", a) for a in args):
        print("UNSUBSTITUTED or empty operand — write the branches out. STOP.")
        sys.exit(3)

    def git(*a):
        r = subprocess.run(["git", *a], capture_output=True)
        return r.returncode, os.fsdecode(r.stdout).strip(), os.fsdecode(r.stderr).strip()

    rc, out, err = git("for-each-ref", "--format=%(refname)", MERGE_RECORDS)
    if rc != 0:
        print(f"feature_branch.py forget: {err}", file=sys.stderr)
        sys.exit(2)
    gone = []
    for ref in out.splitlines():
        name = ref[len(MERGE_RECORDS):]
        # A record whose branch is gone names nothing a close can land, and a new branch of
        # that name would inherit it: removed with the named ones.
        if name in args or git("rev-parse", "--verify", "--quiet",
                               f"refs/heads/{name}^{{commit}}")[0] != 0:
            rc, _, err = git("update-ref", "-d", ref)
            if rc != 0:
                print(f"feature_branch.py forget: {err}", file=sys.stderr)
                sys.exit(2)
            gone.append(name)
    for name in gone:
        print(f"FORGOTTEN: {name}")
    print(f"FORGET: {len(gone)} record(s) removed")

elif _SUBCOMMAND == 'fix-commit':
    # Step 2b's fix arm: the close's one commit fixing a BLOCKED target's violations, made in
    # the target's workspace on the commit Step 2 reviewed, so `close_arms.py reviewed
    # --own-commit` and `pending_doc_hold.py restamp` can take it in and nothing else.
    import os, re, subprocess, sys
    from pathlib import PurePosixPath
    if len(sys.argv) < 5:
        sys.stderr.write('usage: feature_branch.py fix-commit "<workspace>" "<branch>" '
                         '"<reviewed commit>" <path>...\n')
        sys.exit(2)
    ws, branch, reviewed, paths = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    if (any(re.fullmatch(r"<[a-z][a-z -]*>", a) for a in [ws, branch, reviewed] + paths)
            or not all(a.strip() for a in [ws, branch, reviewed] + paths)):
        print("ERROR: placeholder not substituted"); sys.exit(3)
    if not re.fullmatch(r"[0-9a-f]{40}", reviewed):
        print("ERROR: {!r} is not a full 40-character commit".format(reviewed)); sys.exit(3)
    env = dict((k, v) for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"))
    def run(*a, where=ws):
        return subprocess.run(["git", "-C", where, *a], capture_output=True, text=True,
                              errors="replace", env=env)
    def git(*a, where=ws):
        r = run(*a, where=where)
        if r.returncode:
            print("FAILED: git {}: {}".format(" ".join(a), r.stderr.strip())); sys.exit(4)
        return r.stdout.strip()
    def refuse(why):
        print("REFUSED: {}; nothing committed".format(why)); sys.exit(5)
    try:
        here = os.path.realpath(git("rev-parse", "--git-common-dir", where=os.getcwd()))
        if os.path.realpath(os.path.join(ws, git("rev-parse", "--git-common-dir"))) != here:
            refuse("{} is not a checkout of this repository (a clone)".format(ws))
        head = run("symbolic-ref", "-q", "HEAD").stdout.strip()
        if head != "refs/heads/" + branch:
            refuse("{} has {} checked out, not {}".format(ws, head or "a detached HEAD", branch))
        if git("rev-parse", "HEAD") != reviewed:
            refuse("{} is not at the reviewed commit {}".format(branch, reviewed[:12]))
        top = git("rev-parse", "--show-toplevel")
        rels = []
        for p in paths:
            pp = PurePosixPath(p)
            if pp.is_absolute() or ".." in pp.parts or not pp.parts:
                refuse("{} is not a path inside the workspace".format(p))
            if pp.parts[0] == "tasks":
                refuse("{} is under tasks/: a fix that needs a task file is not made here".format(p))
            if os.path.islink(os.path.join(top, p)):
                refuse("{} is a symlink".format(p))
            rels.append(str(pp))
        if run("diff", "--cached", "--quiet").returncode != 0:
            refuse("{} has staged changes".format(ws))
        # Read unstripped: a porcelain line starts with its status column, often a space.
        st = run("status", "--porcelain", "-uall", "-z")
        if st.returncode:
            print("FAILED: git status: {}".format(st.stderr.strip())); sys.exit(4)
        # `-z` entries are `XY <path>`; a rename or copy carries its source as the next field.
        fields, changed, untracked = st.stdout.split("\0"), set(), set()
        i = 0
        while i < len(fields):
            entry = fields[i]
            i += 1
            if len(entry) < 4:
                continue
            (untracked if entry[:2] == "??" else changed).add(entry[3:])
            if "R" in entry[:2] or "C" in entry[:2]:
                if i < len(fields) and fields[i]:
                    changed.add(fields[i])
                i += 1
        # An untracked file nobody named is not committed and Step 3b allows it; a tracked
        # change nobody named would be left behind, unreviewed, or swept into the next commit.
        stray = sorted(c for c in changed if c not in rels)
        if stray:
            refuse("{} has other changes: {}".format(ws, ", ".join(stray[:5])))
        unchanged = [r for r in rels if r not in changed | untracked]
        if unchanged:
            refuse("none of the named paths changed" if len(unchanged) == len(rels) else
                   "{} did not change, or is ignored".format(", ".join(unchanged[:5])))
        for step in (("add", "--", *rels),
                     ("commit", "-q", "-m",
                      "fix: the close's fix for Step 2b's review of {}".format(branch))):
            r = run(*step)
            if r.returncode:
                # Nothing was staged before this call, so emptying the index restores it.
                run("reset", "-q")
                print("FAILED: git {}: {}; nothing committed, nothing left staged".format(
                    step[0], (r.stderr or r.stdout).strip()))
                sys.exit(4)
        sha = git("rev-parse", "HEAD")
        if git("rev-parse", "HEAD^") != reviewed:
            print("FAILED: the new commit's parent is not {}".format(reviewed[:12])); sys.exit(4)
        print("COMMITTED: {} {}".format(branch, sha))
    except OSError as exc:
        print("FAILED: {}".format(exc)); sys.exit(4)
