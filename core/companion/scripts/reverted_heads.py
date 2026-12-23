#!/usr/bin/env python3
"""reverted_heads.py — is a recorded PR head's squash still in effect on the default branch?

    python3 sysop/scripts/reverted_heads.py "<default branch>" [--fetch]

`/review-close` Step 1-pre runs it with `--fetch` (without it under `--dry-run`); `/sitrep`
imports `check()` and never fetches. It reads the repository from its top level, wherever it is
run from.

`refs/sysop/merged-pr-heads/<PR>` tells every reader "these commits are in the default
branch". That holds only until the PR's squash is reverted there. This checks the heads that
can change a reader's answer today: a recorded head that shares a commit past the target with
a local branch other than the default one, in either direction (the head holds the branch's
tip, or the branch holds the head).

The target is `refs/remotes/origin/<default>`, or `refs/heads/<default>` when there is no
remote-tracking ref. `--fetch` fetches it first, and only when some head is in scope; a fetch
that fails or times out is reported and the last-fetched target is checked. Local
`<default>` is judged as well whenever it has commits the target lacks and the head is in
effect at their merge base: a revert made locally reaches the remote only with the next close,
and the readers read the local branch. (A local branch the squash never reached has nothing to
revert.)

A head reads REVERTED when some hunk of
`git diff --no-renames <merge-base(head, target)> <head>` outside `tasks/` and `sysop/`, that
removes a non-blank line or creates a file, applies forward to the target's tree and no longer applies in
reverse: the lines the PR replaced are back. Hunks that only add lines are not judged (an
appending hunk's context recurs, so it applies forward to a file that was never reverted), nor
are hunks that remove only blank lines (a formatter puts them back). A hunk that applies in
neither direction reads as in effect: that is how most unreverted hunks read once the default
branch moves on, so a revert later edited within the hunk's context is not seen. A
created file whose exact content the target holds at a path that did not hold it at the merge
base was moved, not reverted.
A file the same at the head and the target (mode included) is in effect without a check. A head with no judged
hunk (a PR that only adds lines to existing files, removes only blank lines, creates only empty
files, changes only modes, or touches only records), or no history in common with the target, reads BLIND: only the operator rule covers it.
The checks run on a temporary index built from the target's tree, so the worktree and the real
index are untouched.

`took_files()` and `kept_since()` (imported, no CLI) find where the default branch took a
branch's files, and whether it still holds them, when no recorded head contains it:
`feature_branch.py landed`'s `UNRECORDED SQUASH:` arm and `/sitrep` read them.

Prints `TARGET:` (and `LOCAL:` when local `<default>` is judged too), then a line per head in
scope (`REVERTED:` with its `fix:` and `restore:` lines, `BLIND:`, `IN EFFECT:`), then
`REVERTED HEADS: <n> of <m> in scope`.
Exit 0: none reverted. Exit 4: some head reads REVERTED. Exit 3: an unusable operand or a
git failure.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

HEADS = "refs/sysop/merged-pr-heads/"
# Paths whose hunks say nothing about whether the PR's work is in effect: claim flips and
# Sysop's own files change on every close (every measured false fire before this exclusion
# was a record-only hunk).
EXCLUDE = (":(exclude)tasks/", ":(exclude)sysop/")
NAME = re.compile(r"[A-Za-z0-9._/-]+")
SAFE = re.compile(r"[A-Za-z0-9._/:@+-]+")  # printable in a command without quoting
# A pathspec variable that would make EXCLUDE's magic a literal path, so records are judged.
ENV = {k: v for k, v in os.environ.items() if k != "GIT_LITERAL_PATHSPECS"}
GIT_TIMEOUT = 120
FETCH_TIMEOUT = 60
NO_JUDGED_HUNK = ("no hunk of its change outside tasks/ and sysop/ removes a non-blank line or "
                  "creates a file (an empty file or a mode change has no hunk)")


class GitFailed(Exception):
    pass


def _git(root, *args, env=None, input_=None, ok=(0,), timeout=GIT_TIMEOUT):
    try:
        r = subprocess.run(["git", "-C", root, *args], capture_output=True, env=env or ENV,
                           input=input_, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise GitFailed(f"git {' '.join(args[:3])} timed out after {timeout} s")
    if r.returncode not in ok:
        raise GitFailed(f"git {' '.join(args[:3])} failed: {os.fsdecode(r.stderr).strip()}")
    return r


def _out(root, *args, **kw):
    return _git(root, *args, **kw).stdout


def _sha(root, ref):
    r = _git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}", ok=(0, 1, 128))
    return os.fsdecode(r.stdout).strip() if r.returncode == 0 else ""


def _revs(root, tip, target):
    return set(_out(root, "rev-list", tip, "^" + target).split())


def _lines(data: bytes) -> list:
    """Lines ending at `\\n` only: `bytes.splitlines` also breaks at a lone `\\r`."""
    parts = data.split(b"\n")
    out = [p + b"\n" for p in parts[:-1]]
    if parts[-1]:
        out.append(parts[-1])
    return out


def hunks(patch: bytes) -> list:
    """Split a `git diff` patch into one patch per hunk: (file header, hunk). Sections with no
    hunk (binary, mode-only, an empty file created) are dropped."""
    out: list = []
    header: list = []
    cur = None
    for line in _lines(patch):
        if line.startswith(b"diff --git "):
            if cur is not None:
                out.append((b"".join(header), b"".join(cur)))
            header, cur = [line], None
        elif not header:
            continue
        elif line.startswith(b"@@"):
            if cur is not None:
                out.append((b"".join(header), b"".join(cur)))
            cur = [line]
        elif cur is None:
            header.append(line)
        else:
            cur.append(line)
    if cur is not None:
        out.append((b"".join(header), b"".join(cur)))
    return out


def creates(header: bytes) -> bool:
    return re.search(rb"^new file mode ", header, re.M) is not None


def judged(header: bytes, hunk: bytes) -> bool:
    """A hunk that creates a file or removes a non-blank line: its forward apply means the
    PR's pre-image is back. A hunk that only adds lines to an existing file, or removes only
    blank ones (a formatter puts those back), is not judged."""
    return creates(header) or any(line.startswith(b"-") and line[1:].strip()
                                  for line in _lines(hunk)[1:])


_ESC = {b"a": b"\a", b"b": b"\b", b"t": b"\t", b"n": b"\n", b"v": b"\v", b"f": b"\f",
        b"r": b"\r", b'"': b'"', b"\\": b"\\"}


def _unquote(name: bytes) -> bytes:
    """A path as `core.quotePath` writes it: C-quoted with octal bytes, or bare."""
    if not (len(name) >= 2 and name[:1] == b'"' and name[-1:] == b'"'):
        return name
    body, out, i = name[1:-1], bytearray(), 0
    while i < len(body):
        c = body[i:i + 1]
        if c != b"\\":
            out += c
            i += 1
        elif re.match(rb"[0-7]{3}", body[i + 1:i + 4]):
            out.append(int(body[i + 1:i + 4], 8))
            i += 4
        else:
            out += _ESC.get(body[i + 1:i + 2], body[i + 1:i + 2])
            i += 2
    return bytes(out)


def hunk_path(header: bytes) -> bytes:
    """The file a hunk changes, from its `+++` line (`---` for a deleted file). `diff --git`'s
    own line is ambiguous when a name holds ` b/`; these two are not. git ends an unquoted name
    holding a space with a tab."""
    names = {}
    for line in _lines(header):
        if line[:4] in (b"--- ", b"+++ "):
            raw = line[4:].rstrip(b"\n")
            raw = raw[:-1] if raw.endswith(b"\t") else raw
            names[line[:3]] = _unquote(raw)
    new, old = names.get(b"+++", b""), names.get(b"---", b"")
    name = new if new and new != b"/dev/null" else old
    return name[2:] if name[:2] in (b"a/", b"b/") else name


def _tree(root, commit) -> dict:
    data = _out(root, "ls-tree", "-r", "-z", "--full-tree", commit)
    tree = {}
    for entry in data.split(b"\0"):
        if entry:
            meta, path = entry.split(b"\t", 1)
            mode, _, blob = meta.split()
            tree[path] = (mode, blob)  # a mode change with the same bytes is a change
    return tree


def judge(root, head, target, scratch) -> tuple:
    """(verdict, paths, reason): ('reverted', [paths], '') / ('blind', [], why) /
    ('in effect', [], '')."""
    mb = _git(root, "merge-base", head, target, ok=(0, 1))
    base = os.fsdecode(mb.stdout).strip()
    if not base:
        return "blind", [], "it shares no history with the target"
    # The flags fix what the user's colour, prefix, context, external-diff, submodule and
    # `-diff`/`binary` attribute config would change, so the patch is one `git apply` reads back. `core.quotePath` only
    # chooses between a quoted and a raw name, and `hunk_path` reads both.
    patch = _out(root, "diff", "--text", "--no-color", "--no-ext-diff",
                 "--no-textconv", "--no-renames", "--submodule=short", "--src-prefix=a/",
                 "--dst-prefix=b/", "-U3", base, head, "--", ".", *EXCLUDE)
    cases = [(h, k, hunk_path(h)) for h, k in hunks(patch) if judged(h, k)]
    if not cases:
        return "blind", [], NO_JUDGED_HUNK
    at_head, at_target = _tree(root, head), _tree(root, target)
    cases = [c for c in cases if at_head.get(c[2]) != at_target.get(c[2])]
    if not cases:
        return "in effect", [], ""
    # Content the target holds at a path that did not hold it at the base: where a created
    # file can have been moved to. A file that already held the same bytes is no move.
    at_base = _tree(root, base)
    moved_in = {blob for path, blob in at_target.items() if at_base.get(path) != blob}
    env = dict(os.environ, GIT_INDEX_FILE=os.path.join(scratch, "index"))
    _git(root, "read-tree", target, env=env)

    def applies(p, *flags):
        return _git(root, "-c", "apply.ignoreWhitespace=no", "apply", "--cached", "--check",
                    "--whitespace=nowarn", *flags, "-", env=env, input_=p,
                    ok=(0, 1, 128)).returncode == 0

    back = []
    for h, k, path in cases:
        name = os.fsdecode(path)
        if name in back:
            continue  # named already: its other hunks cannot change the verdict
        p = h + k
        if applies(p) and not applies(p, "--reverse"):
            if creates(h) and at_head.get(path) in moved_in:
                continue  # its exact content is at another path: moved, not reverted
            back.append(name)
    return ("reverted", back, "") if back else ("in effect", [], "")


def in_scope(root, default, target) -> list:
    """[(pr, head ref, [branch names])] for each recorded head that shares a commit past
    `target` with a local branch other than `default`, lowest PR first. Branches are read by
    full refname: a tag of the same name must not change which ref is read."""
    heads = os.fsdecode(_out(root, "for-each-ref", "--format=%(refname)", HEADS)).split()
    if not heads:
        return []
    refs = os.fsdecode(_out(root, "for-each-ref", "--format=%(refname)", "refs/heads/")).split()
    branches = [r[len("refs/heads/"):] for r in refs if r != f"refs/heads/{default}"]
    past = {b: _revs(root, "refs/heads/" + b, target) for b in branches}
    past = {b: s for b, s in past.items() if s}
    if not past:
        return []
    found = []
    for ref in heads:
        mine = _revs(root, ref, target)
        holders = sorted(b for b, s in past.items() if s & mine)
        if holders:
            found.append((ref[len(HEADS):], ref, holders))
    return sorted(found, key=lambda t: (len(t[0]), t[0]))


SQUASH_PR = re.compile(r"\(#(\d+)\)\s*\Z")
#: How many commits touching the branch's files `took_files` checks before it gives up, so a
#: `/sitrep` run over a branch past its squash stays bounded (~10 ms a candidate).
TOOK_CANDIDATES = 400
_LOG_HEADER = re.compile(rb"\n?\x01([0-9a-f]{40}|[0-9a-f]{64})")


def took_files(root, tip, target):
    """Where `target` took `tip`'s files, for a branch no recorded head contains (`Q-727`).

    The first commit on `target`'s first-parent line past its merge base with `tip` whose tree
    holds `tip`'s version (content and mode) of every path `tip` changed since that merge base,
    outside tasks/ and sysop/. A squash from before PR heads were recorded leaves no ancestry
    and no ref, and a squash of several commits matches none of their patch-ids, so `git cherry`
    cannot find it; the files can. Returns (sha, pr), `pr` the number in the `(#N)` its subject
    ends in or "", or None: no merge base, no path outside tasks/ and sysop/, or no such commit.
    It is a lead for a person to record, not a landed verdict: the recorded head must still
    contain the branch, and `kept_since` says whether `target` still holds the change. A commit
    that took the branch's files together with a later version of one of them (two branches in
    one squash, both editing a file) is not found. Raises GitFailed, also past TOOK_CANDIDATES."""
    mb = _git(root, "merge-base", tip, target, ok=(0, 1))
    base = os.fsdecode(mb.stdout).strip()
    if mb.returncode or not base:
        return None
    paths = {p for p in _out(root, "diff", "--no-renames", "--name-only", "-z", base, tip,
                             "--", ".", *EXCLUDE).split(b"\0") if p}
    if not paths:
        return None
    # One read of the first-parent line, oldest first: a candidate must touch one of the paths,
    # because their content on that line changes only at such a commit.
    candidates, sha, after_header = [], None, False
    for field in _out(root, "log", "--no-show-signature", "--first-parent", "-m", "--reverse",
                      "--no-renames", "--name-only", "-z", "--format=%x01%H",
                      f"{base}..{target}").split(b"\0"):
        m = _LOG_HEADER.fullmatch(field)
        if m:
            sha, after_header = os.fsdecode(m.group(1)), True
            continue
        if after_header and field.startswith(b"\n"):
            field = field[1:]
        after_header = False
        if sha and field in paths and (not candidates or candidates[-1] != sha):
            candidates.append(sha)
    for c in candidates[:TOOK_CANDIDATES]:
        differ = _out(root, "diff-tree", "-r", "--no-renames", "--name-only", "-z", c, tip)
        if not paths.intersection(p for p in differ.split(b"\0") if p):
            subject = os.fsdecode(_out(root, "log", "--no-show-signature", "-1", "--format=%s",
                                       c)).strip()
            m = SQUASH_PR.search(subject)
            return c, (m.group(1) if m else "")
    if len(candidates) > TOOK_CANDIDATES:
        raise GitFailed(f"none of the first {TOOK_CANDIDATES} of the {len(candidates)} commits on "
                        f"{target}'s first-parent line that touch its files holds them")
    return None


def kept_since(root, tip, target):
    """Whether `target` still holds `tip`'s change outside tasks/ and sysop/: "kept" when merging
    `tip` into it changes nothing there, "lost" when that merge is clean and changes something
    (`target` lost part of the change since it took it: a revert), "changed" when it conflicts
    there (`target` has changed the same lines since). A conflict in tasks/ or sysop/ alone, the
    claim flips against the close's, does not count.

    `changed` is not a verdict: a revert of one hunk beside a conflict in another reads
    `changed` too, so a caller shows the person `since_report` before a head is recorded. `lost`
    can also mean a clean merge that duplicates a line the target moved: both route to review.

    The merge runs in a throwaway, empty `GIT_DIR` whose objects go to a temporary store with
    the repository's as its alternate, with no global or system config, so nothing is written
    into the repository and no merge driver or attribute the repository configures runs. Needs
    git 2.38 (`merge-tree --write-tree`). Raises GitFailed."""
    objects = os.fsdecode(_out(root, "rev-parse", "--path-format=absolute", "--git-path",
                               "objects")).strip()
    fmt = os.fsdecode(_out(root, "rev-parse", "--show-object-format")).strip() or "sha1"
    ours = os.fsdecode(_out(root, "rev-parse", "--verify", "--end-of-options",
                            f"{target}^{{commit}}")).strip()
    theirs = os.fsdecode(_out(root, "rev-parse", "--verify", "--end-of-options",
                              f"{tip}^{{commit}}")).strip()
    with tempfile.TemporaryDirectory(prefix="sysop-kept-") as tmp:
        bare = os.path.join(tmp, "repo.git")
        env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "TMPDIR", "LANG", "LC_ALL")
               if k in os.environ}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, HOME=tmp)
        _git(tmp, "init", "-q", "--bare", f"--object-format={fmt}", "--template=", bare, env=env)
        # Quoted: the variable is a colon-separated list, and a path may hold a colon.
        quoted = '"' + objects.replace("\\", "\\\\").replace('"', '\\"') + '"'
        env.update(GIT_DIR=bare, GIT_OBJECT_DIRECTORY=os.path.join(bare, "objects"),
                   GIT_ALTERNATE_OBJECT_DIRECTORIES=quoted)
        merged = _git(tmp, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z",
                      ours, theirs, env=env, ok=(0, 1))
        tree, *conflicted = os.fsdecode(merged.stdout).split("\0")
        if any(p and not p.startswith(("tasks/", "sysop/")) for p in conflicted):
            return "changed"
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", tree):
            raise GitFailed(f"merge-tree printed no tree: {tree!r}")
        diff = _git(tmp, "diff", "--quiet", "--no-renames", "--no-ext-diff", "--no-textconv",
                    tree, ours, "--", ".", *EXCLUDE, env=env, ok=(0, 1))
    return "kept" if diff.returncode == 0 else "lost"


GONE_SHOWN = 40  # how many missing lines `since_report` prints


def since_report(root, tip, target, since):
    """What a person reads before recording a head on `kept_since`'s `changed`: the stat of what
    `target` changed after `since` in the files `tip` changed outside tasks/ and sysop/, then the
    lines `tip` added there (blank lines aside) that `target`'s tip no longer holds, counted per
    file and the first GONE_SHOWN of them shown. A revert shows every added line gone; a later
    edit, a few. A full patch since the squash ran to thousands of lines on a consumer's branch,
    which nobody reads before answering. "" when the files are untouched and nothing is gone.
    Raises GitFailed."""
    mb = _git(root, "merge-base", tip, target, ok=(0, 1))
    base = os.fsdecode(mb.stdout).strip()
    if mb.returncode or not base:
        return ""
    paths = sorted(p for p in _out(root, "diff", "--no-renames", "--name-only", "-z", base, tip,
                                   "--", ".", *EXCLUDE).split(b"\0") if p)
    if not paths:
        return ""
    literal = [b":(literal)" + p for p in paths]
    shown_target = target
    since = os.fsdecode(_out(root, "rev-parse", "--verify", "--end-of-options",
                             f"{since}^{{commit}}")).strip()
    target = os.fsdecode(_out(root, "rev-parse", "--verify", "--end-of-options",
                              f"{target}^{{commit}}")).strip()
    stat = os.fsdecode(_out(root, "diff", "--stat", "--no-renames", "--no-ext-diff",
                            "--no-textconv", "--no-color", since, target, "--", *literal))
    added = gone = 0
    per_file, shown = [], []
    for p, spec in zip(paths, literal):
        patch = _out(root, "diff", "-U0", "--no-renames", "--no-ext-diff", "--no-textconv",
                     "--no-color", base, tip, "--", spec)
        body = patch.split(b"\n@@", 1)
        adds = [ln[1:] for ln in (body[1].split(b"\n") if len(body) == 2 else [])
                if ln.startswith(b"+") and ln[1:].strip()]
        held = _git(root, "cat-file", "blob", f"{target}:{os.fsdecode(p)}", ok=(0, 128))
        have = {}
        for ln in (held.stdout.split(b"\n") if held.returncode == 0 else []):
            have[ln] = have.get(ln, 0) + 1
        missing = []
        for ln in adds:
            if have.get(ln, 0):
                have[ln] -= 1
            else:
                missing.append(ln)
        added += len(adds)
        gone += len(missing)
        if missing:
            name = p.decode("utf-8", "backslashreplace")
            per_file.append(f"{name}: {len(missing)} of {len(adds)}")
            shown += [f"  - {name}: {ln.decode('utf-8', 'backslashreplace')}" for ln in missing]
    if not stat.strip() and not gone:
        return ""
    out = [f"SINCE: what {shown_target} changed in the branch's files after {since[:12]}",
           stat.rstrip("\n") or " (nothing)",
           f"GONE: {gone} of the {added} lines the branch added are not in {shown_target}'s tip"]
    out += per_file + shown[:GONE_SHOWN]
    if len(shown) > GONE_SHOWN:
        out.append(f"  … and {len(shown) - GONE_SHOWN} more")
    return "\n".join(out) + "\n"


def target_ref(root, default) -> str:
    remote = f"refs/remotes/origin/{default}"
    return remote if _sha(root, remote) else f"refs/heads/{default}"


def _top(root) -> str:
    return os.fsdecode(_out(root, "rev-parse", "--show-toplevel")).strip() or root


def check(root, default, fetch=False) -> dict:
    """The survey `/sitrep` reads and the CLI prints. Raises GitFailed."""
    root = _top(root)
    if not _out(root, "for-each-ref", "--count=1", "--format=%(refname)", HEADS).strip():
        return {"target": None, "sha": "", "committed": "", "fetched": None, "local": None,
                "stale": False, "heads": []}
    target = target_ref(root, default)
    if not _sha(root, target):
        raise GitFailed(f"neither origin/{default} nor {default} names a commit")
    scope = in_scope(root, default, target)
    fetched = None
    if fetch and scope:
        has_origin = _git(root, "remote", "get-url", "origin", ok=(0, 2)).returncode == 0
        if has_origin:
            try:
                _git(root, "fetch", "--no-tags", "--no-recurse-submodules", "--quiet",
                     "origin", f"+refs/heads/{default}:refs/remotes/origin/{default}",
                     timeout=FETCH_TIMEOUT)
                fetched = ""
            except GitFailed as e:
                fetched = str(e)
            target = target_ref(root, default)
            scope = in_scope(root, default, target)
    sha = _sha(root, target)
    targets = [(target, sha)]
    local = None
    local_ref = f"refs/heads/{default}"
    if target != local_ref and scope:
        lsha = _sha(root, local_ref)
        ahead = len(_revs(root, local_ref, sha)) if lsha else 0
        base = (os.fsdecode(_git(root, "merge-base", lsha, sha, ok=(0, 1)).stdout).strip()
                if ahead else "")
        if base:  # with no common history, the squash cannot have reached local <default>
            local = {"ref": local_ref, "sha": lsha, "ahead": ahead, "judged": [], "base": base}
            targets.append((local_ref, lsha))
    when = os.fsdecode(_out(root, "log", "-1", "--format=%cI", sha)).strip()
    results = []
    scratch = tempfile.mkdtemp(prefix="sysop-reverted-heads-")
    try:
        for pr, ref, holders in scope:
            verdict, paths, reason, where = "in effect", [], "", []
            first = None
            for i, (name, tsha) in enumerate(targets):
                sub = os.path.join(scratch, str(i))
                os.makedirs(sub, exist_ok=True)
                if i:
                    # Local <default> ahead of the target usually stands on it: reuse its verdict.
                    at_base = first if local["base"] == sha else judge(root, ref, local["base"], sub)
                    if at_base[0] != "in effect":
                        continue  # the squash never reached local <default>: nothing to revert
                    local["judged"].append(pr)
                v, p, why = judge(root, ref, tsha, sub)
                if not i:
                    first = (v, p, why)
                if v == "reverted":
                    verdict, where = "reverted", where + [name]
                    paths += [x for x in p if x not in paths]
                elif v == "blind" and verdict == "in effect" and i == 0:
                    verdict, reason = "blind", why
            results.append({"pr": pr, "ref": ref, "branches": holders, "verdict": verdict,
                            "paths": paths, "reason": reason, "where": where})
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    # A recorded head is written after its PR merged on the remote, so a target fetched in this
    # run holds the squash; one read as last fetched may predate it and read the PR as undone.
    stale = target.startswith("refs/remotes/") and fetched != ""
    return {"target": target, "sha": sha, "committed": when, "fetched": fetched,
            "local": local, "stale": stale, "heads": results}


def _sh(word, quote=False):
    """`word` as a shell word: a ref with no shell character as it is (in double quotes when
    `quote`, as the docs print it), any other shell-quoted, so a pasted line runs nothing else."""
    if SAFE.fullmatch(word):
        return f'"{word}"' if quote else word
    return shlex.quote(word)


def main(argv) -> int:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure:
        reconfigure(errors="backslashreplace")  # an undecodable name must not end the run
    args = [a for a in argv if a != "--fetch"]
    fetch = len(args) != len(argv)
    if len(args) != 1 or not args[0] or "<" in args[0]:
        print('usage: reverted_heads.py "<default branch>" [--fetch] — write the default '
              "branch out. STOP.")
        return 3
    default = args[0]
    if not NAME.fullmatch(default) or default.startswith("-"):
        print(f"not a branch name: {default!r} — STOP.")
        return 3
    try:
        res = check(".", default, fetch=fetch)
    except GitFailed as e:
        print(f"{e} — STOP.")
        return 3
    if res["fetched"]:
        print(f"FETCH FAILED: {res['fetched']} — checking the last-fetched copy")
    if res["target"] is None:
        print("TARGET: none — no recorded PR head")
    else:
        print(f"TARGET: {res['target']} at {res['sha'][:12]}, committed {res['committed']}"
              + (", fetched now" if res["fetched"] == "" else ""))
    if res["local"]:
        lo = res["local"]
        which = (f"judged too for {', '.join('#' + p for p in lo['judged'])}" if lo["judged"]
                 else "it holds no squash of a head in scope, so it is not judged")
        print(f"LOCAL: {lo['ref']} at {lo['sha'][:12]}, {lo['ahead']} commit(s) the target "
              f"lacks — {which}")
    reverted = 0
    for h in res["heads"]:
        held = ", ".join(h["branches"])
        if h["verdict"] == "reverted":
            reverted += 1
            paths = ", ".join(p.replace("\n", "\\n").replace("\t", "\\t") for p in h["paths"])
            print(f"REVERTED: #{h['pr']} — its change to {paths} is undone on "
                  f"{' and '.join(h['where'])}; held by {held}")
            spec = f"refs/pull/{h['pr']}/head:{h['ref']}"
            if res["stale"] and res["target"] in h["where"]:
                print(f"  first: {res['target']} was not fetched in this run and may predate the "
                      "PR's merge; run with --fetch, and use fix: only if it still reads REVERTED")
            print(f"  fix: git update-ref -d {_sh(h['ref'])}")
            print(f"  restore: git fetch origin {_sh(spec, quote=True)}")
        elif h["verdict"] == "blind":
            print(f"BLIND: #{h['pr']} — {h['reason']}, so this check cannot tell; held by "
                  f"{held}. If its squash was reverted: git update-ref -d {_sh(h['ref'])}")
        else:
            print(f"IN EFFECT: #{h['pr']} — held by {held}")
    print(f"REVERTED HEADS: {reverted} of {len(res['heads'])} in scope")
    return 4 if reverted else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
