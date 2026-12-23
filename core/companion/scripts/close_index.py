#!/usr/bin/env python3
"""close_index.py — `/review-close` Step 4c item 4: close the merged tasks in `tasks/index.yml`.

    python3 sysop/scripts/close_index.py [--keep-locks] [--merge-target <branch>] [<roadmap id> ...]
    python3 sysop/scripts/close_index.py --merge-target <branch> --file notes|smoke [<id> ...] [--with <path> ...]

Run from the main checkout's top level. Sets `status: done` and `completed_date` on each
id given (step 1c's ROUTE: docs' `roadmap_ids`), moves each body under `archive/`, stages the index
(or, with `--merge-target`, commits it: below),
then removes the closed claims' locks, park markers and claim artifacts
(`--keep-locks`, under `--request-review`, leaves the locks). Prints one report row per
outcome (`CLOSED_IDS:`, `HELD_USER_ACTION:`, ...). Given any id, it holds the tracker write
mutex (`_tracker_lock.py`, the one `claim_task.sh` takes) from the index read until the
rewrite is staged or committed, and exits 1 having changed nothing when another Sysop process holds it
past `SYSOP_TRACKER_LOCK_WAIT` (120 s by default).

With `--merge-target <branch>` (what Step 4c item 4 passes) it also COMMITS, inside the
mutex, on that branch: `HEAD`'s own `tasks/index.yml` with this run's flips applied, and the
body moves, built in a temporary git index so nothing else staged or on disk rides along. It
runs `validate_tasks.py` first and commits nothing if that fails, and prints
`INDEX_COMMIT: <sha>` (or `(none: ...)` when `HEAD` already holds every flip). Without the
flag it stages and does not commit, as before. See the comment above the commit.

With `--file notes|smoke` (4a-fix item 6, and Step 3c's unrunnable smoke) it closes nothing:
it commits the entries this close filed with `/add-task` on top of `HEAD`'s index, with their
bodies and the `--with` files under `tasks/`, the same way and under the same mutex, and prints
`FILE_COMMIT:`, `FILED_IDS:` and `ALREADY_FILED:`. See the comment above `if FILE_KIND`.

The skill text is the contract: `/review-close` Step 4c item 4 says what each row and a
non-zero exit mean. This file was that step's heredoc until Phase 386 (`Q-409` P3),
moved verbatim except one change: the runner used to edit a literal id list in the
program, and the ids are now arguments.
"""
import datetime, os, re, shutil, subprocess, sys, tempfile
from typing import NoReturn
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
from pathlib import Path
# The tracker write mutex, shared with `archive_review_tasks.py` and the other Python writers
# of tasks/index.yml. Inserted as `pr_head_check.py` does, so a run through `runpy` finds it.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _tracker_lock  # noqa: E402
today = datetime.date.today().isoformat()
# The roadmap_ids of step 1c's ROUTE: docs only, never a HELD: one (with the Phase 23a
# compat shim applied at parse time — see step 3 above), one argument each, after an
# optional `--keep-locks`. review_task_ids are NOT processed here — they're documentary
# only. Until Phase 386 the runner edited a literal list in this program; a shipped
# script takes them as arguments, and refuses one that is not an id before any write.
_args = sys.argv[1:]
MERGE_TARGET = None
# `--merge-target <branch>` first or after `--keep-locks`; it is taken out before the ids are.
for _i in (0, 1):
    if _args[_i:_i + 1] == ['--merge-target'] and (_i == 0 or _args[0] == '--keep-locks'):
        _mt = _args[_i + 1] if len(_args) > _i + 1 else ''
        if not _mt.strip() or _mt.startswith('-') or '<' in _mt or '>' in _mt:
            sys.exit(f"ERROR: --merge-target needs a branch name, not {_mt!r}; nothing was changed")
        MERGE_TARGET = _mt
        del _args[_i:_i + 2]
        break
# `--file notes|smoke <id> ... [--with <path> ...]`, after `--merge-target`: the filing commit
# (below the helpers). The ids are the entries this close filed; `--with` names the other files.
FILE_KIND, FILE_WITH = None, []
if _args[:1] == ['--file']:
    FILE_KIND = _args[1] if len(_args) > 1 else ''
    if FILE_KIND not in ('notes', 'smoke'):
        sys.exit(f"ERROR: --file takes notes or smoke, not {FILE_KIND!r}; nothing was committed")
    if not MERGE_TARGET:
        sys.exit("ERROR: --file needs --merge-target <branch> before it; nothing was committed")
    _args = _args[2:]
    if '--with' in _args:
        FILE_WITH = _args[_args.index('--with') + 1:]
        _args = _args[:_args.index('--with')]
        if not FILE_WITH:
            sys.exit("ERROR: --with needs at least one path; nothing was committed")
    if not _args and not FILE_WITH:
        sys.exit("ERROR: --file needs the ids this close filed, or --with paths; nothing was committed")
KEEP_LOCKS = not FILE_KIND and _args[:1] == ['--keep-locks']
ids = _args[1:] if KEEP_LOCKS else _args
_bad = [i for i in ids if not i.strip() or i.startswith('-') or '<' in i or '>' in i]
if _bad:
    if FILE_KIND:
        sys.exit(f"ERROR: not a task id: {_bad!r}. Pass the ids this close filed, one argument "
                 "each, then --with and the other files; nothing was committed")
    sys.exit(f"ERROR: not a task id: {_bad!r}. Pass step 1c's ROUTE: docs' roadmap_ids, "
             "one argument each, after the optional --keep-locks and --merge-target; "
             "nothing was changed")


def _git(*a, env=None, inp=None):
    """One git call from the top level: (exit code, stdout stripped of its last newline)."""
    r = subprocess.run(['git', *a], capture_output=True, text=True, env=env, input=inp)
    return r.returncode, r.stdout[:-1] if r.stdout.endswith('\n') else r.stdout


def _on_target():
    """'' when HEAD is the branch --merge-target names, else what HEAD is instead."""
    rc, cur = _git('branch', '--show-current')
    return '' if rc == 0 and cur == MERGE_TARGET else (cur or '<detached HEAD>')


def _commit_tree(head_sha, entries, removes, msg, fail, holds, what):
    """Commit, on MERGE_TARGET, HEAD's tree less `removes` plus `entries` ((mode, blob, path)),
    built in a temporary git index so nothing else staged or on disk rides along. Validates that
    tree first; `fail` (which exits) on anything before the commit lands. After it, checks that
    the branch is at a commit on `head_sha` whose index `holds(index)` accepts, sets the real
    index to the commit for exactly these paths, and returns the commit."""
    _rc, _gd = _git('rev-parse', '--absolute-git-dir')
    _fd, _tmpidx = tempfile.mkstemp(dir=_gd if _rc == 0 else None, prefix='sysop-close-index.')
    os.close(_fd)
    _env = dict(os.environ, GIT_INDEX_FILE=_tmpidx)
    try:
        ok = _git('read-tree', head_sha, env=_env)[0] == 0
        for src in removes:
            if ok:
                ok = _git('update-index', '--force-remove', '--', src, env=_env)[0] == 0
        for mode, blob, path in entries:
            if ok:
                ok = _git('update-index', '--add', '--cacheinfo',
                          f'{mode},{blob},{path}', env=_env)[0] == 0
        if not ok:
            fail("git could not build the commit's index.")
        # Validate the tree this commit will hold, not the disk: the disk can carry another
        # writer's uncommitted edit (a claim's flip before its lock exists), which is not
        # this close's to answer for. Exported from the temporary index with the real locks
        # beside it, as the shipped tasks pre-commit hook validates a staged tree.
        _x = tempfile.mkdtemp(prefix='sysop-close-tree.')
        try:
            _ls = _git('ls-files', '-z', '--', 'tasks/', env=_env)[1]
            subprocess.run(['git', 'checkout-index', f'--prefix={_x}/', '-z', '--stdin'],
                           input=_ls, text=True, env=_env, capture_output=True)
            if os.path.isdir('sysop/runtime/locks'):
                # A link, not a copy: the validator only asks whether each lock exists.
                os.makedirs(os.path.join(_x, 'sysop', 'runtime'))
                os.symlink(os.path.abspath('sysop/runtime/locks'),
                           os.path.join(_x, 'sysop', 'runtime', 'locks'))
            _v = subprocess.run([sys.executable, os.path.join(os.path.dirname(
                os.path.abspath(__file__)), 'validate_tasks.py'), '--path',
                os.path.join(_x, 'tasks')], capture_output=True, text=True)
        finally:
            shutil.rmtree(_x, ignore_errors=True)
        if _v.returncode != 0:
            sys.stderr.write(_v.stdout + _v.stderr)
            fail(f"validate_tasks.py exited {_v.returncode} on the tree this close would "
                 "commit (above).")
        # Rule A again, and HEAD unmoved: the commit's tree is HEAD's plus these paths, so
        # a commit another writer landed since the read would be reverted by this one.
        _where = _on_target()
        if _where:
            fail(f"the checkout moved to {_where} before the commit.")
        if _git('rev-parse', '--verify', '-q', 'HEAD^{commit}')[1] != head_sha:
            fail(f"HEAD moved since this run read it at {str(head_sha)[:12]}.")
        _c = subprocess.run(['git', 'commit', '-q', '-m', msg], env=_env,
                            stdout=sys.stderr)
        if _c.returncode != 0:
            fail(f"git commit exited {_c.returncode} (its hooks' output is above).")
    finally:
        for _f in (_tmpidx, _tmpidx + '.lock'):
            if os.path.exists(_f):
                os.unlink(_f)
    # Checked, not assumed: the branch moved to a commit whose parent is the HEAD this run
    # read, and whose index `holds` what this run committed.
    _rc, new = _git('rev-parse', '--verify', '-q', f'refs/heads/{MERGE_TARGET}')
    parent = _git('rev-parse', '--verify', '-q', f'{new}^')[1] if _rc == 0 else ''
    try:
        _held_ok = bool(holds(yaml.safe_load(
            _git('cat-file', '--filters', f'{new}:tasks/index.yml')[1])))
    except Exception:
        _held_ok = False
    if _rc != 0 or parent != head_sha or not _held_ok:
        print(f"ERROR: {MERGE_TARGET} is not at a commit on {str(head_sha)[:12]} {what} "
              f"(it is at {new[:12] or 'nothing'}). Read `git log -2` and "
              "`git status`, and reconcile before going on.", file=sys.stderr)
        sys.exit(1)
    # The real index follows the commit for exactly these paths: a staged edit to one of them
    # is unstaged (the disk keeps it), and other paths' staged changes stay.
    _sync = [src for src in removes if _git('update-index', '--force-remove', '--', src)[0] != 0]
    _sync += [path for mode, blob, path in entries
              if _git('update-index', '--add', '--cacheinfo', f'{mode},{blob},{path}')[0] != 0]
    if _sync:
        print(f"WARN: the commit landed, but git's index could not be set to it for "
              f"{' '.join(_sync)}; `git status` will show them staged until "
              f"`git reset -q -- <path>`.", file=sys.stderr)
    return new


def _refuse_mid_operation(what):
    """Exit when a merge, cherry-pick or revert is in progress: `git commit` would record it."""
    for _ref in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD'):
        if _git('rev-parse', '-q', '--verify', _ref)[0] == 0:
            sys.exit(f"ERROR: {_ref} exists, so a commit now would finish that operation; "
                     f"finish or abort it first. {what}")


# THE FILING COMMIT (`--file`, `Q-804`). `/review-close` files a task at two places: 4a-fix
# item 6's close notes, at the start of Step 4d, and Step 3c's unrunnable smoke defects. Both
# ran `/add-task`'s edit and then `git add -- tasks/index.yml`, which staged the whole disk
# copy, and the disk copy can hold another writer's uncommitted edit: a claim's Step 4a flip,
# made before its lock and committed by its own `--commit-claim`. That flip then landed under
# the close's subject, and the disk validator the step ran first failed on it, telling the
# runner to fix data that was not the close's. So this commits HEAD's index plus only the
# entries named here, read from the disk copy, with their bodies and the `--with` files, as
# the close's flips are committed above. When the disk copy reads as exactly that, wherever in
# the list the entries were put, it is committed as written, so a filing alone commits what the
# old `git add` did. A re-dump there would drop the index's comments and leave the disk copy
# differing from the commit by order alone, which reads as another writer's edit.
if FILE_KIND:
    _where = _on_target()
    if _where:
        sys.exit(f"ERROR: the checkout is on {_where}, not {MERGE_TARGET}; this filing commits "
                 f"on {MERGE_TARGET}. Nothing was committed")
    _refuse_mid_operation("Nothing was committed")
    paths = []
    for _w in FILE_WITH:
        _n = os.path.normpath(_w)
        # Under tasks/: all `/add-task` writes there is a new body, an extended one, or a ledger line.
        if os.path.isabs(_w) or not _n.startswith('tasks/') or '..' in _n.split('/'):
            sys.exit(f"ERROR: --with takes a path under tasks/, relative to the top level, not "
                     f"{_w!r}; nothing was committed")
        if _n == 'tasks/index.yml':
            sys.exit("ERROR: do not pass tasks/index.yml to --with: it is committed from HEAD's "
                     "copy plus the ids given; nothing was committed")
        if _n not in paths:
            paths.append(_n)
    _held = _tracker_lock.hold(os.getcwd(), "/review-close's filing commit of tasks/index.yml",
                               "nothing was committed", holder=os.path.basename(__file__))
    if _held is None:
        sys.exit(1)

    def _ffail(msg) -> NoReturn:
        print(f"ERROR: {msg} Nothing was committed; what the filing wrote is on disk as it was. "
              "Fix the cause, then re-run this command with the same arguments.", file=sys.stderr)
        sys.exit(1)
    p = Path('tasks/index.yml')
    try:
        # `newline=''`: the text as it is on disk, so a CRLF index is committed as written.
        with open(p, encoding='utf-8', newline='') as _fh:
            disk_text = _fh.read()
        d = yaml.safe_load(disk_text)
    except Exception as e:
        _ffail(f"tasks/index.yml could not be read ({type(e).__name__}: {e}).")
    if not isinstance(d, dict) or not isinstance(d.get('tasks'), list):
        _ffail("the working tree's tasks/index.yml does not read as a task index.")
    _rc, head_sha = _git('rev-parse', '--verify', '-q', 'HEAD^{commit}')
    if _rc != 0:
        _ffail("HEAD names no commit, so there is nothing to commit on top of.")
    _rc, _ls = _git('ls-tree', head_sha, '--', 'tasks/index.yml')
    if _rc != 0 or not _ls:
        _ffail("HEAD does not track tasks/index.yml, so there is no committed index to file "
               "into: put the filings on Step 8's line for the human to file.")
    head_mode = _ls.split()[0]
    if head_mode not in ('100644', '100755'):
        _ffail(f"HEAD's tasks/index.yml has mode {head_mode}; this filing commits the index "
               "itself and cannot commit through a link.")
    _r = subprocess.run(['git', 'cat-file', '--filters', f'{head_sha}:tasks/index.yml'],
                        capture_output=True)
    try:
        head_index = yaml.safe_load(_r.stdout.decode('utf-8')) if _r.returncode == 0 else None
    except Exception:
        head_index = None
    if not isinstance(head_index, dict) or not isinstance(head_index.get('tasks'), list):
        _ffail("HEAD's tasks/index.yml does not read as a task index.")

    def _by_id(tasks):
        out = {}
        for t in tasks:
            if isinstance(t, dict):
                out.setdefault(t.get('id'), []).append(t)
        return out
    disk_by, head_by = _by_id(d['tasks']), _by_id(head_index['tasks'])
    new, already = [], []
    for i in ids:
        got = disk_by.get(i, [])
        if len(got) != 1:
            _ffail(f"{i} is {'not' if not got else 'more than once'} in the working tree's "
                   "tasks/index.yml.")
        if i in head_by:
            if head_by[i] == got:
                already.append(i)
                continue
            _ffail(f"{i} is already in HEAD's tasks/index.yml with other fields: a filing adds "
                   "entries and never edits one.")
        if got[0] not in new:
            new.append(got[0])
    # In the disk copy's order, not the arguments', for the re-dump below.
    _pos = {id(t): k for k, t in enumerate(d['tasks'])}
    new.sort(key=lambda t: _pos[id(t)])
    entries = []
    if new:
        expected = dict(head_index)
        expected['tasks'] = list(head_index['tasks']) + new
        # The disk copy less the filed entries: equal to HEAD's index, it holds no other writer's
        # change to a field or an entry. A comment-only edit is not seen, and is committed.
        _rest = dict(d)
        _rest['tasks'] = [t for t in d['tasks'] if not any(t is n for n in new)]
        committed_text = disk_text if _rest == head_index else yaml.safe_dump(
            expected, sort_keys=False, default_flow_style=False, allow_unicode=True, width=120)
        # `--path`: the blob as `git add` would store this text, through the same filters.
        _rc, _blob = _git('hash-object', '-w', '--path', 'tasks/index.yml', '--stdin',
                          inp=committed_text)
        if _rc != 0:
            _ffail("git could not store the index blob.")
        entries.append((head_mode, _blob, 'tasks/index.yml'))
    # The bodies of the entries already in HEAD too: a whole-index commit can land a filed entry
    # without its body (a `--commit-claim` before Phase 526 committed the whole disk index; an
    # install can run an older `claim_task.sh` than this script, and a person can do the same).
    _new_bodies = []
    for t in new + [disk_by[i][0] for i in already]:
        _b = t.get('body')
        if isinstance(_b, str) and _b:
            _new_bodies.append(os.path.normpath(_b if _b.startswith('tasks/') else f'tasks/{_b}'))
    # A new entry's body that is not on disk is left to the validator, which names it.
    _bodies = [b for b in _new_bodies if os.path.isfile(b) and b not in paths]
    for path in _bodies + paths:
        if os.path.islink(path) or not os.path.isfile(path):
            _ffail(f"{path} is not a regular file on disk.")
        _rc, _b = _git('hash-object', '-w', '--', path)
        if _rc != 0:
            _ffail(f"git could not store {path}.")
        _m = _git('ls-tree', head_sha, '--', path)[1].split()
        if len(_m) >= 3 and _m[2] == _b:
            continue  # HEAD already holds it as it is on disk
        entries.append((_m[0] if _m and _m[0] in ('100644', '100755') else '100644', _b, path))
    filed = [t.get('id') for t in new]
    if not entries:
        _held.release()
        print(f"FILE_COMMIT: (none: {MERGE_TARGET} already holds every filing)")
    else:
        # The tasks filed: the new entries, and each existing body the filing extended.
        _paths = {e[2] for e in entries}
        _n = len(filed) + len([i for i in already if disk_by[i][0].get('body') and os.path.normpath(
            disk_by[i][0]['body'] if disk_by[i][0]['body'].startswith('tasks/')
            else f"tasks/{disk_by[i][0]['body']}") in _paths]) \
            + len([w for w in paths if w.split('/')[1:2] in (['open'], ['deferred'])
                   and w.endswith('.md') and w not in _new_bodies])
        _subject = {'notes': 'file close notes', 'smoke': 'file unrunnable smoke'}[FILE_KIND]

        def _has_filed(got):
            return set(filed) <= {t.get('id') for t in got['tasks'] if isinstance(t, dict)}
        _sha = _commit_tree(head_sha, entries, [], f"docs: review-close {_subject} — {_n} task(s)",
                            _ffail, _has_filed, f"filing {' '.join(filed) or 'the --with files'}")
        _held.release()
        print(f"FILE_COMMIT: {_sha}")
    print('FILED_IDS: ' + (' '.join(filed) or '(none)'))
    print('ALREADY_FILED: ' + (' '.join(already) or '(none)'))
    sys.exit(0)


# The commit's preconditions, read before the mutex so a wrong checkout costs nobody a wait.
# `branch --show-current` names the branch (it prints nothing on a detached HEAD, which this
# refuses); a merge, cherry-pick or revert in progress would make `git commit` record one.
if MERGE_TARGET and ids:
    _where = _on_target()
    if _where:
        sys.exit(f"ERROR: the checkout is on {_where}, not {MERGE_TARGET}; this close commits "
                 f"on {MERGE_TARGET}. Nothing was changed")
    _refuse_mid_operation("Nothing was changed")
# The tracker write mutex (`Q-404`): the one `claim_task.sh --commit-claim` and `--release`
# take, held from the read below until the rewrite is staged, or with `--merge-target` until
# it is committed. A claim whose flip and commit land between this read and the replace would
# otherwise be put back to `open` on disk by the replace, and a commit of that disk copy would
# revert the claim on the default branch, every command having exited 0. Taken before the read, not around the write alone: the rewrite
# is computed from the read, so a lock around the replace would serialize the lost update
# rather than prevent it. Not taken with no ids, which can write nothing: a stale lock must
# not stop a close that has no index work. A refusal (waited SYSOP_TRACKER_LOCK_WAIT, 120 s
# by default) exits 1 before anything is read or written, which item 4 reads as stop. The
# `git mv`s, the `git add` and the commit run inside it because they record what this run is
# writing; the
# lock, marker and artifact cleanup below runs after the release, since it touches nothing
# another writer of the index reads. A `with` block would re-indent the program, so the
# release is explicit, and `_tracker_lock` also registers it to run at exit.
_held = None
if ids:
    _held = _tracker_lock.hold(os.getcwd(), "/review-close Step 4c's tasks/index.yml write",
                               "nothing was changed", holder=os.path.basename(__file__))
    if _held is None:
        sys.exit(1)
p = Path('tasks/index.yml')
try:
    d = yaml.safe_load(p.read_text(encoding='utf-8'))
except Exception as e:
    sys.exit(f"ERROR: tasks/index.yml could not be read ({type(e).__name__}: {e}); nothing was changed")
# What the commit starts from (`--merge-target` only): `HEAD`'s own index, read here under
# the mutex, and `HEAD` itself, which the commit must still be on. None when `HEAD` does not
# track the file. A blob that will not parse is refused now, before anything is written.
head_sha = head_index = head_mode = None
if MERGE_TARGET and ids:
    _rc, head_sha = _git('rev-parse', '--verify', '-q', 'HEAD^{commit}')
    if _rc != 0:
        sys.exit("ERROR: HEAD names no commit, so there is nothing to commit on top of; "
                 "nothing was changed")
    _rc, _ls = _git('ls-tree', head_sha, '--', 'tasks/index.yml')
    if _rc == 0 and _ls:
        head_mode = _ls.split()[0]
        # `--filters`: the index as a checkout writes it, so a clean/smudge filter or an `eol`
        # attribute on it reads as the disk copy does (`claim_task.sh` reads it the same way).
        _r = subprocess.run(['git', 'cat-file', '--filters', f'{head_sha}:tasks/index.yml'],
                            capture_output=True)
        try:
            head_index = yaml.safe_load(_r.stdout.decode('utf-8')) if _r.returncode == 0 else None
        except Exception:
            head_index = None
        if head_mode == '120000':
            sys.exit("ERROR: HEAD's tasks/index.yml is a symbolic link; this close commits the "
                     "index itself and cannot commit through a link. Nothing was changed")
        if head_mode not in ('100644', '100755') or not isinstance(head_index, dict) \
                or not isinstance(head_index.get('tasks'), list):
            sys.exit(f"ERROR: HEAD's tasks/index.yml (mode {head_mode}) does not read as a task "
                     "index, so this close cannot build its commit from it; nothing was changed")
        _absent = sorted(set(i for i in ids if any(isinstance(t, dict) and t.get('id') == i
                                                     for t in d.get('tasks', [])))
                         - set(t.get('id') for t in head_index['tasks'] if isinstance(t, dict)))
        if _absent:
            sys.exit(f"ERROR: {' '.join(_absent)} in the working tree's tasks/index.yml but not "
                     "in HEAD's: an entry nobody committed. Commit it, or take it out of the "
                     "working tree, then re-run. Nothing was changed")
def _archived(body):
    """(src, dst, new body field) for a body under open/ or deferred/; None for no body, or one
    with neither segment.

    Locate the path segment matching the task's pre-transition status directory.
    Generalizes over open/ and deferred/ — a task may complete from either. Skips bodies
    that live at the root of tasks/ (no swap target). The segment-based match is
    prefix-agnostic: it works whether body is stored as "open/X.md" or "tasks/open/X.md".
    The disk write and the commit (`--merge-target`) both take their moves from here."""
    if not body:
        return None
    parts = body.split('/')
    swap_idx = next((i for i, seg in enumerate(parts) if seg in ('open', 'deferred')), None)
    if swap_idx is None:
        return None
    new_parts = list(parts)
    new_parts[swap_idx] = 'archive'
    new_body = '/'.join(new_parts)
    src = body if body.startswith('tasks/') else f'tasks/{body}'
    dst = new_body if new_body.startswith('tasks/') else f'tasks/{new_body}'
    return src, dst, new_body


def _close_entry(t):
    """Mark an entry done. A re-run of a close that already marked it keeps its date: a resume
    on a later day would otherwise move `completed_date`, and the commit would carry the move."""
    if not (t.get('status') == 'done' and t.get('completed_date')):
        t['completed_date'] = today
    t['status'] = 'done'


closed = []
held = []
# DEFENCE IN DEPTH for a doc's own `hold:` (`Q-625`), as the `user_action` arm below is
# for that flag: an id named by a pending doc that still carries `hold:` is not closed,
# whatever the argument list says. Truthy, as step 1c reads it.
held_doc, doc_held = [], set()
for _pd in sorted(Path('sysop/runtime/pending-docs').glob('*.md')):
    if _pd.name == 'convention-candidates.md':
        continue
    try:
        _m = re.match(r'\ufeff?---\n(.*?)\n---',
                      _pd.read_text(encoding='utf-8', errors='replace').replace('\r\n', '\n'),
                      re.DOTALL)
        _fm = yaml.safe_load(_m.group(1)) if _m else None
    except Exception:
        continue
    if isinstance(_fm, dict) and _fm.get('hold'):
        _v = _fm.get('roadmap_ids') or _fm.get('task_ids') or []
        doc_held.update([_v] if isinstance(_v, str) else
                        [str(x) for x in _v] if isinstance(_v, (list, tuple)) else [str(_v)])
for t in d.get('tasks', []):
    if t['id'] not in ids:
        continue
    if t['id'] in doc_held:
        held_doc.append(t['id'])
        continue
    # HOLD a task whose human step is still outstanding (`Q-327`). `user_action` is
    # Sysop's OWN schema field — validate_tasks.py requires it as a bool on every
    # open/in_progress task — and until Phase 241 this round-trip never read it, so a
    # merged diff alone flipped the task to `done`. Nothing upstream is a backstop:
    # Step 3c's smoke gate deliberately excludes `## User ops` from its phrase set,
    # and its waive outcome does not halt, so a waived smoke and a passed smoke are
    # indistinguishable here. `tasks/schema.md` § User ops already conceded this in
    # prose ("Nothing verifies the steps were performed"); this is the one step that
    # writes the durable state, so it is where the concession gets closed.
    # THIS IS DEFENCE IN DEPTH, not the primary gate. Step 1c above holds the
    # whole pending-doc back before any routing happens, so on the ordinary path
    # a held task's ids never reach this loop at all. This arm exists because
    # `ids` are arguments the runner writes out by HAND: 1c can be skipped or
    # mis-read, and the list can be pasted from a previous run.
    # If a held id does arrive here, the flip must still not happen.
    # What is withheld: the status flip, the body archive move, and the
    # lock/parked-marker/claim-artifact cleanup below — all keyed on `closed`,
    # so keeping a held id OUT of that list is what withholds them.
    # NOTE the ordering consequence, because it is not obvious: reaching this arm
    # means the doc WAS routed, so its PROJECT_STATUS/CHANGELOG entries have
    # landed for a task that did not close, and the doc is about to be deleted by
    # step 6 — the stranding Step 1c exists to prevent. Report it loudly at
    # Step 8 and fix the id list; a hold HERE is an anomaly, not the normal case.
    # NOT a contradiction of clear_user_action.py (Phase 237): that clears the flag
    # EARLY so a task rejoins the frontier, and its docstring explicitly declines the
    # close path. Clearing is the human saying "done"; this is the close path
    # declining to say it on their behalf.
    # Truthiness, deliberately, NOT `is True`. `validate_tasks.py` requires a
    # bool, but that validator runs at the END of this step, so a malformed
    # index reaches here first. Measured across eight values: a bare `true`
    # holds; `false`, a missing key and an explicit `null` all close (which is
    # what a task predating the field needs); and a non-bool truthy value such
    # as the STRING `"false"` also holds. That last one is wrong-looking and is
    # the SAFE direction — holding a task that should have closed costs one
    # `clear_user_action.py`; closing one that should have held is the defect
    # this hold exists to remove. Do not tighten this to `is True`: a string
    # `"true"` would then CLOSE a task whose human step is outstanding, which
    # inverts the bias on exactly the malformed input the strictness was for.
    if t.get('user_action'):
        held.append(t['id'])
        continue
    _close_entry(t)
    closed.append(t['id'])
    _move = _archived(t.get('body', ''))
    if _move is None:
        continue  # no body to move (archive_summary case, or not under open/ or deferred/)
    src, dst, new_body = _move
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['git', 'mv', src, dst], check=True)
    # Re-stage the moved body. `git mv` stages the rename of the COMMITTED content;
    # a modification made to the body earlier in this close is left unstaged, so the
    # commit would archive the pre-edit text. Staging `dst` (never `src` — the stale
    # pre-rename pathspec aborts the whole invocation) is the only thing that picks it
    # up. Step 7's post-commit gate catches the miss, so the cost of omitting this is
    # an amend rather than a loss — but the state should not be created.
    subprocess.run(['git', 'add', dst], check=True)
    t['body'] = new_body
# Only write when something actually closed. With `closed` empty, `d` is unchanged, and
# writing it anyway would reserialize the whole index (stripping comments and formatting)
# and stage that diff under the consolidation subject — on a run whose pending-docs
# carried no roadmap_ids, where Step 7 correctly expects tasks/index.yml to be ABSENT
# from the commit.
if closed:
    # Atomic rewrite (Phase 201). `p.write_text` truncates in place, so an interrupted
    # write leaves a half-written index — the one file carrying every task's status.
    # `backfill_completed_dates.py` has used tempfile + os.replace since Phase 108 and is
    # the shape copied here. Phase 261 converted claim-task Step 4a and
    # claim_task.sh --release (and gave --commit-claim the same shape when it added
    # it); Phase 263 converted auto-build Step 5.1, which was the last one, so NO
    # writer of tasks/index.yml truncates in place via open(..., "w") any more.
    # What `Q-404` then had open was the MUTEX, not atomicity: this site,
    # backfill_completed_dates.py and clear_user_action.py wrote without it until Phase 461,
    # and all three now take it through `_tracker_lock.py` (see above the read). This site
    # was made atomic first because it is the one that has already `git mv`d the bodies, so
    # a torn write there strands staged renames against an index that never recorded them.
    # Same directory, so the replace is atomic and no reader sees a partial file.
    # Scope, stated because the sibling is copied only in part: this takes the
    # tempfile + os.replace half, NOT its fsync pair — process-level interruption is
    # covered, machine-level (power loss) is not. The failure arm IS copied: a
    # surviving .tmp would sit untracked beside a tracked path for the rest of the
    # close, which is the residue hazard Step 2b names. Two properties `write_text`
    # had for free and `os.replace` does not are restored explicitly: it writes
    # THROUGH a symlink rather than replacing it, and it keeps the old file's mode.
    #
    # `mkstemp` rather than a fixed `<path>.tmp` (`Q-414`, Phase 269, finishing
    # `Q-382`'s job). It is the last of the four SKILL/claim-path writers to convert:
    # /claim-task Step 4a, /auto-build Step 5.1, and claim_task.sh's --release and
    # --commit-claim all use mkstemp precisely so two concurrent writers cannot
    # collide on the temp NAME — a collision that survives os.replace's atomicity,
    # because the losing writer's replace still runs.
    #
    # NOT the last writer of this file to convert, and an earlier draft of this comment
    # said it was — corrected by a review lens in the same phase.
    # `backfill_completed_dates.py` still derived `<path>.tmp` from the target then; it
    # converted in Phase 271 (`Q-442`) and was the last. This comment kept saying
    # "still derives" for 130 phases after that (`Q-512`), the same shape Phase 263
    # fixed here when the roster called Step 5.1 last.
    # Exposure here is lower than the claim paths' (once per close, not once per
    # claim, so it needs two closes overlapping), which is why this one was last,
    # not why it was exempt.
    #
    # `dir=os.path.dirname(real)` is what keeps the replace SAME-FILESYSTEM. That
    # was the stated reason the old fixed-name form was pinned in place — a tmp in
    # the system temp dir makes os.replace raise EXDEV — and `dir=` answers it
    # directly, so the property is preserved rather than traded away.
    real = os.path.realpath(p)
    mode = os.stat(real).st_mode & 0o7777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(real),
                               prefix=os.path.basename(real) + '.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            yaml.safe_dump(d, f, sort_keys=False, default_flow_style=False, allow_unicode=True, width=120)
        os.chmod(tmp, mode)
        os.replace(tmp, real)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    # Stage the rewrite here, in the same code that performed it. `git mv` above staged
    # each body rename (and the loop re-adds the moved path, because `git mv` stages only
    # the COMMITTED content — see there), but `Path.write_text` does not stage
    # anything — so without this line the index is left HALF staged, and Step 7's
    # `git commit` would record the renames while silently dropping the `status: done`
    # + `completed_date` flip under a subject claiming the consolidation happened
    # (internal tracker #203). Staging beside the write is the only form that cannot drift out
    # of sync with what was written.
    # Under `--merge-target` the commit below stages the file itself, from HEAD's copy: the
    # disk copy can hold another writer's uncommitted edit, which this add would take.
    if not MERGE_TARGET:
        subprocess.run(['git', 'add', str(p)], check=True)
# THE COMMIT (`--merge-target`). Until this flag, the flips and renames sat staged from here
# until Step 4c item 7's commit, outside the mutex, so a claim's `--commit-claim` in between
# committed the close's flips without its renames (an index naming `archive/` bodies its tree
# still held under `open/`), and item 7 then found its index check failing. So the commit is
# made here, before the release, and a claim waits for it.
#
# It is built from HEAD's index, not the disk's: a claim's own Step 4a flip sits uncommitted
# on disk until that claim's commit, and the disk copy this run rewrote carries it. Committing
# the disk copy would land that flip under this close's subject, and if the claim then stops
# (`--release` never commits) the default branch reads the task `in_progress` with no lock.
# So: HEAD's index with this run's flips applied, and the body moves HEAD's entries name, in a
# temporary git index started from HEAD, which leaves other paths' staged changes where they are.
# The disk keeps the other writer's edit for its own commit. A plain `git commit`, so the
# repository's hooks see exactly what is committed (they inherit GIT_INDEX_FILE).
index_commit = None
if MERGE_TARGET and closed:
    def _fail(msg) -> NoReturn:
        print(f"ERROR: {msg} tasks/index.yml is rewritten and the body moves are staged; nothing "
              "was committed. Fix the cause, then re-run this command with the same arguments: it "
              "commits what HEAD does not yet hold.", file=sys.stderr)
        sys.exit(1)
    moves = []
    if head_index is not None:
        _head_tree = set(_git('ls-tree', '-r', '--name-only', head_sha, '--', 'tasks/')[1].split('\n'))
        # The date the disk copy holds: a re-run on a later day after a failed commit keeps the
        # first run's date there, and the commit must carry the same one.
        _dates = {t.get('id'): t.get('completed_date') for t in d.get('tasks', [])
                  if isinstance(t, dict) and t.get('id') in closed}
        for t in head_index['tasks']:
            if isinstance(t, dict) and t.get('id') in closed:
                _close_entry(t)
                if _dates.get(t.get('id')):
                    t['completed_date'] = _dates[t.get('id')]
                _move = _archived(t.get('body', ''))
                if _move is not None:
                    moves.append(_move[:2])
                    t['body'] = _move[2]
                    continue
                # HEAD's entry already names an archive body its tree does not hold: a commit
                # of the index alone landed the flip without the move (a `--commit-claim` before
                # Phase 526, or a person's commit, after this script failed and released the
                # mutex). Commit
                # the move it left out, from whichever live copy HEAD's tree still holds.
                _body = t.get('body') or ''
                _parts = _body.split('/')
                if 'archive' not in _parts:
                    continue
                _dst = _body if _body.startswith('tasks/') else f'tasks/{_body}'
                if _dst in _head_tree or not os.path.isfile(_dst):
                    continue
                _i = _parts.index('archive')
                for _live in ('open', 'deferred'):
                    _src = '/'.join(_parts[:_i] + [_live] + _parts[_i + 1:])
                    _src = _src if _src.startswith('tasks/') else f'tasks/{_src}'
                    if _src in _head_tree:
                        moves.append((_src, _dst))
                        break
        committed_text = yaml.safe_dump(head_index, sort_keys=False, default_flow_style=False,
                                        allow_unicode=True, width=120)
        _rc, _old = _git('cat-file', '--filters', f'{head_sha}:tasks/index.yml')
        try:
            unchanged = not moves and yaml.safe_load(_old) == head_index
        except Exception:  # it parsed at the read above; a parse failure here means commit
            unchanged = False
    else:
        # HEAD does not track the index: the commit adds the file as this run wrote it.
        try:
            committed_text = p.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError) as e:
            _fail(f"tasks/index.yml could not be read back ({type(e).__name__}: {e}).")
        head_mode, unchanged = '100644', False
        for t in d.get('tasks', []):
            if isinstance(t, dict) and t.get('id') in closed and t.get('body'):
                _b = t['body'] if t['body'].startswith('tasks/') else f"tasks/{t['body']}"
                if os.path.exists(_b):
                    moves.append((None, _b))
    if unchanged:
        index_commit = f'(none: {MERGE_TARGET} already holds every flip)'
    else:
        # `--path`: the blob as `git add` would store this text, through the same filters.
        _rc, _blob = _git('hash-object', '-w', '--path', 'tasks/index.yml', '--stdin',
                          inp=committed_text)
        if _rc != 0:
            _fail("git could not store the index blob.")
        entries = [(head_mode, _blob, 'tasks/index.yml')]
        for src, dst in moves:
            if not os.path.isfile(dst):
                _fail(f"{dst}, where HEAD's entry moves a body, is not on disk.")
            _rc, _b = _git('hash-object', '-w', '--', dst)
            if _rc != 0:
                _fail(f"git could not store {dst}.")
            # The mode HEAD gave the body, as `git mv` keeps it: the disk's executable bit is
            # not what git records under `core.fileMode=false`.
            _m = _git('ls-tree', head_sha, '--', src)[1].split() if src else []
            entries.append((_m[0] if _m and _m[0] in ('100644', '100755') else '100644', _b, dst))
        def _all_done(got):
            return set(closed) <= {t.get('id') for t in got['tasks']
                                   if isinstance(t, dict) and t.get('status') == 'done'}
        index_commit = _commit_tree(head_sha, entries, [src for src, _dst in moves if src],
                                    f"docs: close {', '.join(closed)}", _fail, _all_done,
                                    f"closing {' '.join(closed)}")
# The index is written (and staged, or committed): release the mutex taken above the read.
if _held is not None:
    _held.release()
# Working-tree cleanup, deferred until every git mv landed and the index wrote:
# an abort mid-loop must not have already destroyed an earlier task's records
# (the parked marker below is unrecreatable — plan + verdict, never committed).
# Keyed on the task id, not the body shape, so archive_summary and flat-layout
# closes — which `continue` past the move above — are still cleaned up.
locks_removed, locks_absent, markers_removed = [], [], []
locks_kept = []
artifacts_removed, artifacts_failed = [], []
for tid in closed:
    # Drop the per-task lock file (BeanRider ISSUE-0035). The lock's lifecycle
    # is open → in_progress (claim_task --lock creates it) → done (here). Leaving
    # it behind clutters sysop/runtime/locks/ and confuses the "is anyone working on this?"
    # signal. `sysop/runtime/locks/` is .gitignored, so this is a working-tree-only operation
    # — no stage, no commit. `missing_ok=True` tolerates pre-Phase-32 tasks
    # whose locks already got cleaned up by hand.
    lock = Path(f'sysop/runtime/locks/{tid}.lock')
    # Record existence BEFORE the unlink. `missing_ok=True` is deliberate (see the
    # pre-Phase-32 note above) but it DISCARDS the one fact Step 8's `Locks cleaned:`
    # row asks for, so a list assembled afterwards would name tasks whose lock was
    # already gone. Removed and already-absent are reported as separate sets.
    # `exists()` alone follows symlinks, so a DANGLING lock symlink reports
    # 'already absent' while the unlink below really does remove it — a row
    # that claims to report what this code did, reporting the opposite.
    if KEEP_LOCKS:
        (locks_kept if (lock.exists() or lock.is_symlink()) else locks_absent).append(tid)
    else:
        (locks_removed if (lock.exists() or lock.is_symlink()) else locks_absent).append(tid)
        lock.unlink(missing_ok=True)
    # Also drop any parked marker(s) for the task. /auto-build Phase 6d mirrors a
    # parked task's plan + verdict to the durable project-root archive
    # sysop/runtime/parked/<TASK_ID>__<TS>.md; the close path historically
    # never removed them, so markers for done tasks accumulated — the parked/ dir a
    # human lists when hunting resumable work over-reports a done task as still
    # parked. Same timing + working-tree-only semantics as the lock above (see the
    # `pr`-policy invariant note in Step 6 for why pre-merge death is accepted).
    # A task that never parked has no markers, and Path.glob on a missing parked/
    # dir yields nothing — both no-op cleanly.
    for marker in Path('sysop/runtime/parked').glob(f'{tid}__*.md'):
        markers_removed.append(marker.name)
        marker.unlink(missing_ok=True)
    # And the orchestrated-claim artifact set. Since Phase 171 /claim-task writes
    # sysop/runtime/claim/<CLAIM_ID>/<RUN_ID>/ (plan.md, review.md, classification.md,
    # ...) into the MAIN checkout so it outlives `git worktree remove` — and until
    # Phase 236 NOTHING removed it, for either claim kind, so it grew one directory
    # per run of every claim ever made. This is the roadmap half; the batch half is
    # `close_batch.sh`'s remove_claim_artifacts(), because `closed` is built from
    # `roadmap_ids` only and no batch id can reach this loop.
    #
    # `tid` comes from the id list this step parsed, so it is not free text — but
    # this is the one `rm -rf`-shaped operation in the close path, so it is guarded
    # rather than trusted: a `tid` that ever contained a separator or `..` would walk
    # the delete out of sysop/runtime/claim/ entirely. Resolve and re-check
    # containment before removing anything.
    claim_root = Path('sysop/runtime/claim')
    claim_dir = claim_root / tid
    try:
        inside = claim_dir.resolve().parent == claim_root.resolve()
    except OSError:
        inside = False
    if not inside:
        pass
    elif claim_dir.is_symlink():
        # Remove the LINK, never what it points at — the target may be anything.
        try:
            claim_dir.unlink(missing_ok=True)
            artifacts_removed.append(tid)
        except OSError as e:
            artifacts_failed.append(f'{tid} ({e.__class__.__name__})')
    elif claim_dir.is_dir():
        # NEVER let this raise. This loop's own contract, stated at its head, is that
        # an abort mid-loop must not have already destroyed an earlier task's records —
        # and every other operation here is non-raising by construction
        # (`unlink(missing_ok=True)`, `glob`). `shutil.rmtree` over a user tree is the
        # first that realistically raises. Record the failure and keep going; a
        # leftover directory under a gitignored path is a tidy-up, a half-done close
        # is not.
        # See REFERENCE.md, section Step 4c — provenance.
        try:
            shutil.rmtree(claim_dir)
            artifacts_removed.append(tid)
        except OSError as e:
            artifacts_failed.append(f'{tid} ({e.__class__.__name__})')
    elif claim_dir.exists():
        # A regular file where a directory belongs. Neither arm above owns it, and
        # silently printing "never ran the pipeline" would state a specific, false
        # cause. Say what was actually found.
        artifacts_failed.append(f'{tid} (not a directory)')
# Report what this code DID. Two of these values are not derivable after the fact at
# all: `missing_ok=True` erases the lock distinction, and the markers are gone once
# unlinked.
#
# `NOT_IN_INDEX` exists because `closed` is a strict SUBSET of `ids`: the loop above
# skips any id with no matching `tasks/index.yml` entry, silently. Reporting `ids`
# would over-claim; reporting `closed` alone would hide the drop. Both, or neither.
# See REFERENCE.md, section Step 4c — provenance.
print('CLOSED_IDS: ' + (' '.join(closed) or '(none)'))
if MERGE_TARGET:
    print('INDEX_COMMIT: ' + (index_commit or '(none: nothing closed)'))
# `held` is subtracted here as well as `closed`. A held task IS in the index — that is
# how its `user_action` was read — so scoring it `NOT_IN_INDEX` would report a task
# that exists as one that does not, and send the operator looking for a missing entry
# instead of an outstanding human step. `closed`, `held` and NOT_IN_INDEX partition
# `ids`; no id may appear in two rows or in none.
print('HELD_USER_ACTION: ' + (' '.join(held) or '(none)'))
print('HELD_BY_HOLD: ' + (' '.join(held_doc) or '(none)'))
print('NOT_IN_INDEX: ' + (' '.join(t for t in ids if t not in closed and t not in held
                                    and t not in held_doc) or '(none)'))
print('LOCKS_REMOVED: ' + (' '.join(locks_removed) or '(none)'))
if KEEP_LOCKS:
    print('LOCKS_KEPT: ' + (' '.join(locks_kept) or '(none)'))
print('LOCKS_ALREADY_ABSENT: ' + (' '.join(locks_absent) or '(none)'))
print('PARKED_MARKERS_REMOVED: ' + (' '.join(sorted(markers_removed)) or '(none)'))
print('CLAIM_ARTIFACTS_REMOVED: ' + (' '.join(sorted(artifacts_removed)) or '(none)'))
print('CLAIM_ARTIFACTS_FAILED: ' + (' '.join(sorted(artifacts_failed)) or '(none)'))
