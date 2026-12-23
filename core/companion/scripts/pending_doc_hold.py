#!/usr/bin/env python3
"""pending_doc_hold.py — the hold on a pending doc: test it, stamp it, clear it; and re-stamp its tip.

`/review-close` Step 4c 1c refuses to route a pending doc whose deliverable is
not finished, so the task it names is not flipped to `done`. Two things hold a
doc, and either is enough:

* **`hold: "<reason>"` in the doc's own frontmatter** (`Q-625`, Phase 353).
  `/document-work` writes it when the merge does not finish the task: a step
  outside the branch must still happen before the task may close. `clear` below
  is the command that removes it; no step of the close path does.
* **A truthy `user_action` on a task the doc names** (`Q-327`, Phase 241).

`user_action` alone was the hold until Phase 353, and it carries a second
meaning: `/roadmap`, `/next-task` and `/auto-build` read it as *a human must act
before an agent can take this task*. A flag cleared for that reason silently
disarmed the close-path hold on an unfinished deliverable, three times in one
consumer. `hold:` is the field that means only *do not close this yet*.

Subcommands:

    check [--stamp]
        One line per pending doc in the main checkout's
        `sysop/runtime/pending-docs/`: `HELD:` with its reasons, `ROUTE:`, or
        `UNREADABLE:`. A hold is per task: a doc naming an id a held doc names
        is held too. With `--stamp`, each held doc whose branch is merged into
        `HEAD` (or into a recorded PR head) and that carries no `held_since:`
        gets `held_since: '<today>'` as its first frontmatter line; `guard`
        reads it to keep the doc from being replaced. Exits 1, stamping nothing, when
        `tasks/index.yml` exists and cannot be read, because then no doc's hold
        can be decided.

    guard <PATH>
        `/document-work`'s step before it writes the pending doc PATH names.
        Prints `WRITE: <path>`, the file to write. That is PATH unless a close is
        holding it (it carries `held_since:`); then it is the existing unstamped
        `<stem>--<n>.md` beside it, or a new one, so the held doc, the only
        carrier of its tasks into a later close, is never replaced. An unstamped
        doc is rewritten: that is the ordinary re-stamp of a doc no close has
        held yet. Also prints one
        `CARRY HOLD: <reason>` line when the main checkout's same-named copy of
        this doc carries `hold:` and PATH is in another linked checkout: Step 3b's
        collect would replace that copy, so the new doc must carry the hold. A
        `--clone` workspace is its own repository and gets no such line; the
        collect's refusal names the hold instead. Exits 1 when a candidate file
        exists and cannot be read. Its protection rests on the stamp: a held doc
        that `--stamp` could not stamp is not protected.

    clear <TARGET> [--dry-run] [--summary-current | --summary -]
        Remove `hold:` from every pending doc TARGET names: a task id in its
        `roadmap_ids` (or legacy `task_ids`), its `branch:`, or its file name.
        Never touches `tasks/index.yml`, and never commits: pending docs are
        untracked. Bare, it removes nothing: it prints each held doc's `DOC:`,
        `HOLD:` and `SUMMARY:` lines and an `ASK:` and exits 4, because work done
        off the branch during the hold can make `summary:` false, and Step 4c copies
        it into the status file. `--summary-current` then removes the hold and keeps
        the summary; `--summary -` replaces it with the text on stdin (one held doc
        only). Exit 5 (`REFUSED:`), writing nothing: a held doc's task still has
        `user_action` set (clear that first), `tasks/index.yml` cannot be read, the
        text is empty, holds control characters or the heredoc's delimiter, the text
        form names several held docs, or a doc the target names cannot be rewritten.
        Exit 1: a doc's rewrite is refused (`REFUSING:`); remove its `hold:` by hand.

    restamp <WORKSPACE> <BRANCH> <REVIEWED> [--write]
        `/review-close` Step 2a step 3a's ignored-file commit, or Step 2b's fix arm's
        fix commit: the close's one commit on BRANCH. The
        docs claiming BRANCH, in WORKSPACE's pending-docs and the main checkout's,
        whose `branch_tip:` is REVIEWED (the full commit Step 2 reviewed) move to
        the branch's tip, which must be one commit past REVIEWED; `branch_tip_was:`
        keeps the earlier tips. Without `--write` it prints each `summary:` (`DOC:`,
        `SUMMARY:`, `ASK:`) and writes nothing. A doc that cannot be read, or whose
        tip is not a commit name, is left as it is (`UNREADABLE:`, `UNKNOWN TIP:`),
        as Step 3b's collect passes it. Exit 5 (`REFUSED:`), writing nothing: the
        branch is not one commit past REVIEWED, a doc names another tip (it was
        stale before the fix), or a doc's rewrite would be refused; only a write
        that fails partway can leave an earlier doc written. Exit 3: an
        unsubstituted or short operand.

The edit rewrites only the keys it names and re-parses the result to prove every
other key is unchanged, the way `/review-close` Step 3c's answer recorder does.
It refuses rather than guess.
"""

from __future__ import annotations

import argparse
import datetime
import glob
import os
import re
import subprocess
import sys
import shlex
import tempfile
import unicodedata
from pathlib import Path

try:
    import yaml
except ImportError:
    # PyYAML lives only in the project venv on PEP-668 hosts (BeanRider
    # ISSUE-0049; internal tracker #321). Same probe as clear_user_action.py:
    # script-anchored roots, then the main checkout via git-common-dir, then
    # the CWD; commit a candidate only once `import yaml` succeeds from it.
    # tests/test_venv_pyyaml_bootstrap.py pins the copies identical.
    _roots = []
    # `list(...)` before the slice: slicing `PurePath.parents` is 3.10+.
    for _cand in list(Path(__file__).resolve().parents)[:3]:
        if _cand not in _roots:
            _roots.append(_cand)
    try:
        _r = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(Path(__file__).resolve().parent),
            capture_output=True,
            text=True,
            timeout=5,
            env={_k: _v for _k, _v in os.environ.items()
                 if _k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR",
                               "GIT_INDEX_FILE")},
        )
        if _r.returncode == 0 and _r.stdout.strip():
            _main = (Path(__file__).resolve().parent / _r.stdout.strip()).resolve().parent
            if _main not in _roots:
                _roots.append(_main)
    except (OSError, subprocess.SubprocessError):
        pass
    if Path.cwd() not in _roots:
        _roots.append(Path.cwd())
    _hit = False
    for _root in _roots:
        for _layout in (".venv", "venv"):
            for _site in glob.glob(str(_root / _layout / "lib/python*/site-packages")):
                sys.path.insert(0, _site)
                try:
                    import yaml
                except ImportError:
                    sys.path.remove(_site)
                    continue
                _hit = True
                break
            if _hit:
                break
        if _hit:
            break
    try:
        import yaml
    except ImportError:
        print(
            "ERROR: pending_doc_hold.py requires PyYAML. fix: python3 -m venv .venv && "
            ".venv/bin/pip install pyyaml   (PEP-668-safe), or activate the venv.",
            file=sys.stderr,
        )
        sys.exit(2)


FM_RE = re.compile(r"^\ufeff?---\n(.*?)\n---", re.DOTALL)
PENDING = Path("sysop") / "runtime" / "pending-docs"
#: A fixed-name file the review skills own; not a branch pending doc.
NOT_A_BRANCH_DOC = {"convention-candidates.md"}


def main_repo_root() -> Path:
    """The MAIN checkout, resolved through git-common-dir.

    Pending docs that a close holds live in the main checkout, and a human may
    run `clear` from a linked worktree.
    """
    out = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"],
        capture_output=True,
        text=True,
    )
    if out.returncode != 0 or not out.stdout.strip():
        print("ERROR: not inside a git repository.", file=sys.stderr)
        sys.exit(1)
    p = Path(out.stdout.strip())
    if not p.is_absolute():
        p = (Path.cwd() / p).resolve()
    return p.parent


def doc_hold(fm: dict) -> str:
    """The doc's own `hold:` reason, or "".

    Truthy, the way 1c reads `user_action`: a malformed value such as the
    string "false" HOLDS, because holding a doc that should have closed costs
    one `clear`, and closing one that should have held writes a false `done`.
    """
    v = fm.get("hold")
    if not v:
        return ""
    return str(v).strip() or "(no reason given)"


def doc_ids(fm: dict) -> list[str]:
    """`roadmap_ids`, falling back to `task_ids` (the Phase 23a compat shim).

    A scalar is one id: iterating `roadmap_ids: T-1` would walk its characters.
    """
    v = fm.get("roadmap_ids") or fm.get("task_ids")
    if v is None or v == "":
        return []
    if isinstance(v, str):
        return [v.strip()] if v.strip() else []
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v if x is not None and str(x).strip()]
    return [str(v)]


class Doc:
    def __init__(self, path: Path):
        self.path = path
        self.error = ""
        self.raw = ""
        self.fm: dict = {}
        self.has_fm = False
        self.utf8 = True
        try:
            data = path.read_bytes()
        except OSError as exc:
            self.error = f"{exc.__class__.__name__}: {exc}"
            return
        # Decoded as Step 3c and Step 4c decode it (`errors="replace"`): they parse a doc
        # with a stray byte and route it, so a hold test that refused it would let its
        # `hold:` be routed past. Only a REWRITE refuses non-UTF-8 bytes (`_rewrite`).
        try:
            self.raw = data.decode("utf-8")
        except UnicodeDecodeError:
            self.raw = data.decode("utf-8", errors="replace")
            self.utf8 = False
        # Universal newlines, as `read_text` gives Step 3c: a CR-only doc parses there.
        m = FM_RE.match(self.raw.replace("\r\n", "\n").replace("\r", "\n"))
        if not m:
            return  # legacy body-only doc: no ids, no hold
        try:
            fm = yaml.safe_load(m.group(1))
        except Exception as exc:  # noqa: BLE001 — PyYAML raises more than YAMLError (`Q-621`)
            self.error = f"frontmatter does not parse ({exc.__class__.__name__}: {exc})"
            return
        if not isinstance(fm, dict):
            self.error = f"frontmatter is a {type(fm).__name__}, not a mapping"
            return
        self.fm = fm
        self.has_fm = True


def pending_docs(root: Path) -> list[Path]:
    pd = root / PENDING
    if not pd.is_dir():
        return []
    return [p for p in sorted(pd.glob("*.md")) if p.name not in NOT_A_BRANCH_DOC]


def load_tasks(root: Path) -> dict[str, dict] | None:
    """Task entries by id; {} when there is no index; None when it cannot be read."""
    path = root / "tasks" / "index.yml"
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_bytes().decode("utf-8")) or {}
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: could not load {path}: {exc.__class__.__name__}: {exc}. "
              "No doc's hold can be decided; nothing was stamped.", file=sys.stderr)
        return None
    tasks = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(data, dict) or not isinstance(tasks or [], list):
        print(f"ERROR: {path} is not a task index (a mapping with a `tasks:` list). "
              "No doc's hold can be decided; nothing was stamped.", file=sys.stderr)
        return None
    return {str(t["id"]): t for t in (tasks or []) if isinstance(t, dict) and t.get("id")}


def reasons(doc: Doc, tasks: dict[str, dict]) -> list[str]:
    """Why 1c holds this doc: its outstanding `user_action` ids, then its `hold:`."""
    out = []
    ua = [t for t in doc_ids(doc.fm) if tasks.get(t, {}).get("user_action")]
    if ua:
        out.append(f"user_action outstanding: {', '.join(ua)}")
    h = doc_hold(doc.fm)
    if h:
        out.append(f"hold: {h}")
    return out


def _rewrite(doc: Doc, drop=None, add=None, dry: bool = False) -> str:
    """Remove top-level key `drop`, then add `add`, in the doc's frontmatter.

    `drop` is a key or a tuple of keys; `add` is one `(key, value)` pair or a list of
    them, each value a string or a list of strings. Returns "" on success, or why the
    edit was refused. `dry` checks the edit and writes nothing. Every other line stays byte-for-byte, and the result must
    re-parse to the old mapping with exactly those keys changed.
    """
    drops = (drop,) if isinstance(drop, str) else tuple(drop or ())
    adds = [add] if isinstance(add, tuple) else list(add or [])
    if not doc.utf8:
        return "it is not valid UTF-8"
    raw = doc.raw
    nl = "\r\n" if "\r\n" in raw else "\n"
    if raw.count("\r") != raw.count("\r\n") or (
            nl == "\r\n" and raw.count("\n") != raw.count("\r\n")):
        return "it mixes line endings"
    text = raw.replace("\r\n", "\n")
    m = FM_RE.match(text)
    if not m or not doc.has_fm:
        return "it has no frontmatter mapping"
    lines = m.group(1).split("\n")
    expect = dict(doc.fm)
    for drop in drops:
        kept, skipping = [], False
        for i, line in enumerate(lines):
            if re.match(rf"{re.escape(drop)}\s*:", line):
                skipping = True
                continue
            if skipping and line[:1] in (" ", "\t", "-"):
                continue
            if skipping and not line.strip():
                # A blank line belongs to the dropped value only when the value goes on
                # after it; otherwise it is the author's, and stays.
                rest = next((x for x in lines[i + 1:] if x.strip()), "")
                if rest[:1] in (" ", "\t", "-"):
                    continue
            skipping = False
            kept.append(line)
        lines = kept
        expect.pop(drop, None)
    for key, value in reversed(adds):
        # FIRST, as Step 3c's answer recorder writes `smoke_answers`: appended after a
        # trailing block scalar, the line would become part of that scalar's value.
        if isinstance(value, list):
            lines.insert(0, f"{key}: [{', '.join(repr(str(v)) for v in value)}]")
        else:
            # A single-quoted scalar escapes `'` by doubling it; every other character is
            # literal on one line. `clear --summary` writes prose through here.
            lines.insert(0, f"{key}: '{str(value).replace(chr(39), chr(39) * 2)}'")
        expect[key] = value
    new_fm = "\n".join(lines)
    try:
        check = yaml.safe_load(new_fm) if new_fm.strip() else {}
    except Exception:  # noqa: BLE001
        check = None
    if not isinstance(check, dict) or check != expect:
        return "rewriting it would change another frontmatter key"
    if dry:
        return ""
    out = text[:m.start(1)] + new_fm + text[m.end(1):]
    fd, tmp = tempfile.mkstemp(dir=str(doc.path.parent), prefix=".hold-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline=nl) as f:
            f.write(out)
        os.chmod(tmp, doc.path.stat().st_mode & 0o7777)  # mkstemp creates 0600
        os.replace(tmp, doc.path)
    except OSError as exc:
        return f"the write failed ({exc.__class__.__name__}: {exc})"
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return ""


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}
    return subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True,
                          errors="replace", env=env)


def branch_merged(root: Path, branch: str) -> bool:
    """Whether `branch` is in `HEAD`, or in a PR head a `pr` close recorded (`Q-623`).

    1c stamps only a doc whose work merged: a held doc whose branch 4a SKIPped, or
    one in main's pending-docs for a branch not in this close, did not land.
    """
    # `refs/heads/`, never the bare name: a tag of the same name on an ancestor resolves
    # first and reads as merged (`Q-686`).
    if not has_local_branch(root, branch):
        return False
    ref = f"refs/heads/{branch}"
    r = _git(root, "rev-list", "--count", "--end-of-options", ref, "^HEAD")
    if r.returncode == 0 and r.stdout.strip() == "0":
        return True
    r = _git(root, "for-each-ref", "--contains", ref, "--format=%(refname)",
             "refs/sysop/merged-pr-heads/")
    return r.returncode == 0 and bool(r.stdout.strip())


def has_local_branch(root: Path, branch: str) -> bool:
    return bool(branch) and _git(root, "rev-parse", "--verify", "--quiet", "--end-of-options",
                                 f"refs/heads/{branch}^{{commit}}").returncode == 0


def check(root: Path, stamp: bool = False, today: str | None = None) -> int:
    tasks = load_tasks(root)
    if tasks is None:
        return 1
    today = today or datetime.date.today().isoformat()
    held = routed = 0
    docs = [Doc(p) for p in pending_docs(root)]
    why = {d.path: reasons(d, tasks) for d in docs if not d.error}
    # A hold is per TASK, as `user_action` and the round-trip's arm already are: a doc naming
    # an id that a held doc names waits with it, or it would write that task's `Complete`
    # while the task is held (Phase 353's round 2). Closed transitively.
    changed = True
    while changed:
        changed = False
        held_ids = {i for d in docs if why.get(d.path) for i in doc_ids(d.fm)}
        for d in docs:
            if d.error or why[d.path]:
                continue
            shared = sorted(set(doc_ids(d.fm)) & held_ids)
            if shared:
                why[d.path] = [f"shares {', '.join(shared)} with a held doc"]
                changed = True
    for doc in docs:
        path, name = doc.path, doc.path.name
        if doc.error:
            # Step 4c item 3 quarantines a doc whose frontmatter will not parse.
            print(f"UNREADABLE: {name} — {doc.error}")
            continue
        if not why[path]:
            routed += 1
            print(f"ROUTE: {name}")
            continue
        held += 1
        since = doc.fm.get("held_since")
        note = ""
        branch = str(doc.fm.get("branch") or "").strip()
        if not since and stamp and not has_local_branch(root, branch):
            note = f"; NOT STAMPED: no local branch {branch or '(none)'}"
        elif not since and stamp and not branch_merged(root, branch):
            note = f"; NOT STAMPED: branch {branch} is not merged into HEAD"
        elif not since and stamp:
            # An empty `held_since:` key is replaced, not duplicated: PyYAML keeps
            # the last of two equal keys, so a second line would pass the re-parse.
            refused = _rewrite(doc, drop="held_since" if "held_since" in doc.fm else None,
                               add=("held_since", today))
            if refused:
                note = f"; NOT STAMPED: {refused}"
            else:
                since, note = today, " (stamped now)"
        tail = f"; held since {since}" if since else ""
        print(f"HELD: {name} — branch {doc.fm.get('branch') or '(none)'}; "
              f"{'; '.join(why[path])}{tail}{note}")
    print(f"HOLD CHECK: {held} held, {routed} to route")
    return 0


def _siblings(d: Path, stem: str) -> list[tuple[int, Path]]:
    """`<stem>--<n>.md` beside the base doc, by n."""
    out = []
    for c in d.glob(f"{glob.escape(stem)}--*.md"):
        n = c.name[len(stem) + 2:-3]
        if n.isdigit():
            out.append((int(n), c))
    return sorted(out)


def guard(path: Path) -> int:
    d, name = path.parent, path.name
    stem = name[:-3] if name.endswith(".md") else name
    sibs = _siblings(d, stem)
    cands = ([path] if path.exists() else []) + [c for _, c in sibs]
    docs = []
    for c in cands:
        doc = Doc(c)
        if doc.error:
            print(f"ERROR: {c} exists and cannot be read ({doc.error}); not choosing a "
                  "path past it.", file=sys.stderr)
            return 1
        docs.append(doc)
    # A `<stem>--<n>.md` is a sibling only when it is the base's branch: `feat/x` and a branch
    # actually named `feat-x--2` sanitise to colliding names.
    if docs and docs[0].path == path:
        base_branch = docs[0].fm.get("branch")
        docs = [docs[0]] + [x for x in docs[1:] if x.fm.get("branch") == base_branch]
    unstamped = [doc for doc in docs if not doc.fm.get("held_since")]
    if unstamped:
        target = unstamped[-1].path
    elif not path.exists():
        target = path
    else:
        target = d / f"{stem}--{max([1] + [n for n, _ in sibs]) + 1}.md"
    for doc in docs:
        if doc.fm.get("held_since") and doc.path != target:
            print(f"NOTE: {doc.path.name} is held by a close (held since "
                  f"{doc.fm['held_since']}); it is left alone and this doc goes beside it.")
    print(f"WRITE: {target}")
    main = main_repo_root() / PENDING
    try:
        same = main.resolve() == d.resolve()
    except OSError:
        same = False
    # Only the same-named copy: it is the one Step 3b's collect would replace. A sibling is
    # never replaced, so its hold stands on its own.
    if not same and (main / name).exists():
        h = doc_hold(Doc(main / name).fm)
        if h:
            print(f"CARRY HOLD: {h} (from the main checkout's {name})")
    return 0


def _names(doc: Doc, target: str) -> bool:
    stem = doc.path.name[:-3] if doc.path.name.endswith(".md") else doc.path.name
    branch = str(doc.fm.get("branch") or "")
    return (target in doc_ids(doc.fm) or target == branch
            or target in (doc.path.name, stem))


#: `clear --summary -` reads its text from stdin, through a quoted heredoc ending here.
SUMMARY_EOF = "SYSOP_SUMMARY_EOF"
#: `clear --summary-current`: the doc's own `summary:` still describes its tasks.
CURRENT = object()
ASKED, REFUSED = 4, 5


def summary_from_stdin() -> str:
    """The text `clear --summary -` was given, joined onto one line as `close_run.py`'s
    `reason_arg` joins a reason (Step 4c writes `summary` into a one-line entry). A
    trailing `SYSOP_SUMMARY_EOF` line is dropped: a heredoc copied with its list indent
    keeps its delimiter indented, so bash hands it over as text."""
    try:  # a closed stdin is `None`
        data = sys.stdin.buffer.read() if sys.stdin is not None else b""
    except (OSError, ValueError):
        data = b""
    lines = data.decode("utf-8", "replace").splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[-1].strip() == SUMMARY_EOF:
        lines.pop()
    return " ".join(" ".join(lines).split())


def _summary_refusal(text: str) -> str:
    if not text:
        return "no summary text arrived on stdin"
    if SUMMARY_EOF in text:
        # An unterminated heredoc hands over its delimiter and whatever followed it.
        return (f"the text holds {SUMMARY_EOF}, so the heredoc did not end where it should; "
                f"put {SUMMARY_EOF} alone on the line after the text")
    if "\ufffd" in text:
        return "the summary text is not valid UTF-8, or holds U+FFFD"
    # Bidi embeddings, overrides and isolates, and a BOM, display text out of order or
    # invisibly in the status file Step 4c writes the summary into.
    bad = sorted({f"U+{ord(c):04X}" for c in text
                  if unicodedata.category(c) in ("Cc", "Cs", "Cn")
                  or 0x202A <= ord(c) <= 0x202E or 0x2066 <= ord(c) <= 0x2069
                  or c == "\ufeff"})
    if bad:
        return (f"the summary text holds control or unassigned characters "
                f"({', '.join(bad[:8])})")
    return ""


def _print_summary(doc: Doc) -> None:
    summary = str(doc.fm.get("summary") or "(no summary:)").rstrip()
    for line in summary.splitlines() or [""]:
        print(f"SUMMARY: {line}")


def clear(root: Path, target: str, dry_run: bool = False, summary=None) -> int:
    """Remove `hold:` from the docs TARGET names, once the person has answered whether each
    doc's `summary:` still describes its tasks. `summary` is None (ask: print each held
    doc's hold and summary, write nothing, exit 4), `CURRENT` (keep it), or the new text
    (replace it; one held doc only). Work done off the branch during a hold, such as a
    production write, changes what the summary should say and no commit shows it, so the
    hold's release is where it is asked. A doc still held on `user_action` is refused: the
    question belongs to the last hold to come off."""
    docs = [Doc(p) for p in pending_docs(root)]
    hits = [d for d in docs if not d.error and d.has_fm and _names(d, target)]
    if not hits:
        print(f"ERROR: no pending doc in {root / PENDING} names {target} "
              "(by a task id, its branch, or its file name).", file=sys.stderr)
        for d in docs:
            if d.error:
                print(f"   {d.path.name} could not be read ({d.error}), so it was not "
                      "searched.", file=sys.stderr)
        return 2
    tasks = load_tasks(root)
    rc = 0
    held, stuck, text_only = [], [], set()
    for doc in hits:
        if "hold" not in doc.fm:
            print(f"ℹ️  {doc.path.name} carries no `hold:` — nothing to clear.")
            continue
        # Refused only when neither answer could be written: `--summary -` rewrites
        # `summary:` too, which some docs need (a block-scalar summary last in the mapping).
        drop_err = _rewrite(doc, drop="hold", dry=True)
        if drop_err and _rewrite(doc, ("hold", "summary"), ("summary", "x"), dry=True):
            print(f"REFUSING: {doc.path.name} — {drop_err}; "
                  "remove `hold:` by hand, and check that its `summary:` still describes "
                  "its tasks.", file=sys.stderr)
            stuck.append(doc)
            rc = 1
            continue
        if drop_err:
            text_only.add(doc.path)  # only `--summary -` can rewrite it
        held.append(doc)
    if not held:
        return rc
    waiting = {d.path: [t for t in doc_ids(d.fm) if (tasks or {}).get(t, {}).get("user_action")]
               for d in held}
    q = shlex.quote(target)
    if summary is None:
        for doc in held:
            print(f"DOC: {doc.path.name}")
            hold = str(doc.fm.get("hold")).rstrip()
            for line in hold.splitlines() or [""]:
                print(f"HOLD: {line}")
            _print_summary(doc)
            for t in waiting[doc.path]:
                print(f"   Still held: {t} has user_action set. Once its step is done: "
                      f"python3 sysop/scripts/clear_user_action.py {t}, then run this again.")
        if tasks is None:
            print("ASK: not yet. tasks/index.yml cannot be read, so whether a task above "
                  "still has user_action set is unknown; fix it, then run this again. "
                  "Nothing was written.")
        elif stuck:
            print(f"ASK: not yet. {', '.join(d.path.name for d in stuck)} cannot be rewritten "
                  "(above): remove its `hold:` by hand, or run this again with each other "
                  "doc's file name as the target. Nothing was written.")
        elif any(waiting.values()):
            print("ASK: not yet. Finish each user_action step above and clear its flag "
                  "first; this asks about the summary once the hold is the last one. "
                  "Nothing was written.")
        else:
            yes = (f"Yes: python3 sysop/scripts/pending_doc_hold.py clear {q} "
                   f"--summary-current. "
                   if all(str(d.fm.get("summary") or "").strip() and d.path not in text_only
                          for d in held) else "")
            no_target = q if len(held) == 1 else "<each doc's file name>"
            print(f"ASK: the hold is done; does each summary above still describe its "
                  f"tasks, counting work done off the branch during the hold? Nothing was "
                  f"written. {yes}No: write the new summary on stdin: "
                  f"python3 sysop/scripts/pending_doc_hold.py clear {no_target} "
                  f"--summary - <<'{SUMMARY_EOF}' (the text, then {SUMMARY_EOF} on its "
                  f"own line).")
        return rc or ASKED
    # An answer: decide every doc before writing any.
    refusals = []
    if tasks is None:
        refusals.append("tasks/index.yml cannot be read, so whether a task still has "
                        "user_action set is unknown")
    refusals += [f"{d.path.name} cannot be rewritten (above): clear it by hand, or give "
                 "each other doc's file name as the target" for d in stuck]
    for doc in held:
        for t in waiting[doc.path]:
            refusals.append(f"{doc.path.name}: {t} has user_action set; run "
                            f"python3 sysop/scripts/clear_user_action.py {t} first, once its "
                            "step is done, then answer here")
    if summary is CURRENT:
        refusals += [f"{d.path.name} has no `summary:`; give one with --summary -"
                     for d in held if not str(d.fm.get("summary") or "").strip()]
        edits = {d.path: ("hold", None) for d in held}
    else:
        why = _summary_refusal(summary)
        if why:
            refusals.append(why)
        if len(held) + len(stuck) > 1:
            names = sorted(d.path.name for d in held + stuck)
            refusals.append(f"{target} names {len(names)} held docs "
                            f"({', '.join(names)}); one text cannot "
                            "describe each: give each doc's file name as the target")
        edits = {d.path: (("hold", "summary"), ("summary", summary)) for d in held}
    if not refusals:
        for doc in held:
            why = _rewrite(doc, *edits[doc.path], dry=True)
            if why:
                refusals.append(f"{doc.path.name}: {why}" + (
                    "; answer it with --summary - instead" if summary is CURRENT else ""))
    if refusals:
        for r in refusals:
            print(f"REFUSED: {r}. Nothing was written.", file=sys.stderr)
        return REFUSED
    for doc in held:
        name = doc.path.name
        was = repr(doc.fm.get("hold"))
        if dry_run:
            print(f"DRY RUN: would remove `hold: {was}` from {name}"
                  + (" and keep its summary." if summary is CURRENT
                     else " and replace its summary.") + " Nothing written.")
            continue
        refused = _rewrite(doc, *edits[doc.path])
        if refused:  # only a failed write gets here: every edit was checked above
            print(f"REFUSING: {name} — {refused}; remove `hold:` by hand, and check that "
                  "its `summary:` still describes its tasks.", file=sys.stderr)
            rc = 1
            continue
        print(f"✅ {name}: `hold:` removed (was: {was}).")
        if summary is CURRENT:
            print(f"   summary: kept: {str(doc.fm.get('summary')).strip()}")
        else:
            print(f"   summary: replaced: {summary}")
        print("   The next /review-close consolidates this doc and closes its tasks.")
    return rc


HEX40 = re.compile(r"[0-9a-f]{40}")
SHA_RE = re.compile(r"[0-9a-fA-F]{7,64}")  # pending_doc_collect.py's: what it measures as a tip


def _commit(root: Path, rev: str) -> str:
    r = _git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{commit}}")
    return r.stdout.strip() if r.returncode == 0 else ""


def restamp(root: Path, workspace: str, branch: str, old: str, write: bool = False) -> int:
    """`/review-close` Steps 2a and 2b: move `branch_tip:` past the close's one commit on the branch.

    The docs are the ones Step 3b's collect compares: every pending doc claiming `branch`
    in the workspace's `sysop/runtime/pending-docs/` and in the main checkout's. The branch
    must be exactly one commit past `old`, the commit Step 2 reviewed, and each doc's
    `branch_tip:` must be `old`: a doc already behind it was stale before the fix, and a
    re-stamp would hide that. Without `--write` it prints each doc's `summary:` and writes
    nothing; the runner asks whether the summary still describes the branch. With it, each
    doc gets `branch_tip:` the new tip and `branch_tip_was:` its earlier tips, oldest first.
    """
    if any(re.fullmatch(r"<[a-z][a-z -]*>", a) for a in (workspace, branch, old)) or not (
            workspace.strip() and branch.strip() and old.strip()):
        print("ERROR: placeholder not substituted — write the workspace, the branch and "
              "the reviewed commit out.", file=sys.stderr)
        return 3
    if not HEX40.fullmatch(old):
        print(f"ERROR: {old!r} is not a full 40-character commit; give the reviewed commit "
              "Step 2a's `reviewed` line printed.", file=sys.stderr)
        return 3
    new = _commit(root, f"refs/heads/{branch}")
    if not new:
        print(f"REFUSED: no local branch {branch}.")
        return 5
    parents = _git(root, "rev-list", "--parents", "-n", "1", new).stdout.split()[1:]
    if parents != [old]:
        print(f"REFUSED: {branch} is at {new[:12]}, which is not one commit past the "
              f"reviewed {old[:12]}; nothing re-stamped. Re-run /document-work on the "
              "branch instead.")
        return 5
    dirs = []
    for d in (Path(workspace) / PENDING, root / PENDING):
        try:
            if d.is_dir() and all(d.resolve() != x.resolve() for x in dirs):
                dirs.append(d)
        except OSError:
            continue
    docs = []
    for d in dirs:
        for p in sorted(d.glob("*.md")):
            if p.name in NOT_A_BRANCH_DOC:
                continue
            doc = Doc(p)
            if doc.error:
                # Whose doc it is cannot be read either; Step 3b's collect passes it the same way.
                print(f"UNREADABLE: {p} ({doc.error}); left as it is.")
                continue
            if doc.has_fm and str(doc.fm.get("branch") or "").strip() == branch:
                docs.append(doc)
    if not docs:
        print(f"NO DOC: no pending doc claims {branch}; nothing to re-stamp.")
        return 0
    todo = []
    for doc in docs:
        tip = doc.fm.get("branch_tip")
        if tip is None:
            print(f"NO TIP: {doc.path} carries no `branch_tip:`; left as it is.")
            continue
        if not isinstance(tip, str) or not SHA_RE.fullmatch(tip.strip()):
            # Step 3b's collect reports this tip as STALENESS UNKNOWN and does not stop on it.
            print(f"UNKNOWN TIP: {doc.path} has `branch_tip: {tip!r}`, not a commit name; "
                  "left as it is.")
            continue
        if _commit(root, tip.strip()) not in (old, new):
            print(f"REFUSED: {doc.path} has `branch_tip: {tip!r}`, not the reviewed "
                  f"{old[:12]}: it was behind the branch before the fix. Nothing "
                  "re-stamped; re-run /document-work on the branch.")
            return 5
        if _commit(root, tip.strip()) == new:
            print(f"CURRENT: {doc.path} already names {new[:12]}.")
            continue
        todo.append(doc)
    # All or nothing: a doc the rewrite would refuse is found before anything is asked or written.
    was_of = {}
    for doc in todo:
        was = doc.fm.get("branch_tip_was")
        was_of[doc.path] = [str(x) for x in was] if isinstance(was, list) else (
            [str(was)] if was else [])
        refused = _rewrite(doc, drop=("branch_tip", "branch_tip_was"),
                           add=[("branch_tip", new), ("branch_tip_was", was_of[doc.path] + [old])],
                           dry=True)
        if refused:
            print(f"REFUSED: {doc.path} — {refused}; nothing re-stamped. Re-run /document-work "
                  "on the branch.")
            return 5
    if not write:
        for doc in todo:
            print(f"DOC: {doc.path}")
            summary = str(doc.fm.get("summary") or "(no summary:)").rstrip()
            for line in summary.splitlines() or [""]:
                print(f"SUMMARY: {line}")
        if todo:
            print(f"ASK: does each summary above still describe {branch} at {new[:12]}? "
                  "Yes: run this again with --write. No: re-run /document-work on the branch.")
        return 0
    rc = 0
    for doc in todo:
        refused = _rewrite(doc, drop=("branch_tip", "branch_tip_was"),
                           add=[("branch_tip", new), ("branch_tip_was", was_of[doc.path] + [old])])
        if refused:  # only a failed write gets here: every edit was checked above
            print(f"REFUSED: {doc.path} — {refused}; re-run /document-work on the branch.")
            rc = 5
            continue
        print(f"RESTAMPED: {doc.path} — branch_tip {old[:12]} -> {new[:12]}; "
              f"branch_tip_was keeps {old[:12]}")
    return rc


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pending_doc_hold.py",
        description="Test, stamp and clear the hold on /review-close pending docs.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="print HELD / ROUTE for every pending doc")
    c.add_argument("--stamp", action="store_true",
                   help="write held_since: '<today>' into each held doc lacking it")
    g = sub.add_parser("guard", help="print the pending doc to write, and any hold to carry")
    g.add_argument("path", help="the pending doc /document-work would write")
    k = sub.add_parser("clear", help="remove `hold:` from the docs a target names")
    k.add_argument("target", help="a task id, a branch name, or a pending-doc file name")
    k.add_argument("--dry-run", action="store_true",
                   help="report what would change and write nothing")
    a = k.add_mutually_exclusive_group()
    a.add_argument("--summary-current", action="store_true",
                   help="each held doc's summary: still describes its tasks; keep it")
    a.add_argument("--summary", metavar="-",
                   help="replace the held doc's summary: with the text on stdin (give `-`)")
    r = sub.add_parser("restamp", help="move branch_tip: past the close's one commit on the branch")
    r.add_argument("workspace", help="the branch's workspace")
    r.add_argument("branch", help="the branch the docs claim")
    r.add_argument("old", help="the full commit Step 2 reviewed")
    r.add_argument("--write", action="store_true",
                   help="write the re-stamp; without it, print each summary: and write nothing")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "guard":
        return guard(Path(args.path))
    root = main_repo_root()
    if args.cmd == "restamp":
        return restamp(root, args.workspace, args.branch, args.old, write=args.write)
    if args.cmd == "check":
        return check(root, stamp=args.stamp)
    if args.summary is not None and args.summary != "-":
        print(f"REFUSED: --summary takes `-` and reads the text from stdin, through a quoted "
              f"heredoc: --summary - <<'{SUMMARY_EOF}'. Nothing was written.", file=sys.stderr)
        return REFUSED
    answer = (CURRENT if args.summary_current
              else summary_from_stdin() if args.summary == "-" else None)
    return clear(root, args.target, dry_run=args.dry_run, summary=answer)


if __name__ == "__main__":
    sys.exit(main())
