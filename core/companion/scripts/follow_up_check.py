#!/usr/bin/env python3
"""follow_up_check.py — `/document-work` Step 3b: every task ID the pending doc names is filed.

    python3 sysop/scripts/follow_up_check.py

Run from the root of the checkout whose pending doc was just written. It takes no arguments:
the doc is the one `pending_doc_hold.py guard` names for the current branch, the file Step 3
wrote. Exit 0: every ID resolves, or there is nothing to check (no `tasks/index.yml`, or no
task in it). Exit 1: `/document-work: blocked.`, then each unfiled ID with its line in the
doc's body. Exit 2: something could not be read, and nothing was checked. A traceback is exit 1
without the `blocked.` line, and checked nothing either. It writes nothing.

How it decides:

1. The prefixes are discovered from the index: the leading `[A-Z][A-Z0-9]*` of each
   `tasks[].id`. A project's own prefixes therefore work, and an ID whose prefix no filed task
   uses yet is not seen: it cannot be told from a typo or an unrelated token.
2. The doc's body, past the frontmatter, is scanned for `<prefix>-<NAME>` tokens, where the name
   is two or more capitals, digits or hyphens: `FEAT-9` and `FEAT-LOST_X` are not seen.
3. An ID is resolved when it is some task's `id`, compared case-sensitively.
4. These are not checked: the doc's own `roadmap_ids:` (the work it documents), its
   `whitelist:`, and the `whitelist:` of each of those tasks in the index (`tasks/schema.md`).
5. Any other ID fails the check.

The skill text is the contract: `/document-work` Step 3b says what each exit means and what the
step does with it. This file was that step's heredoc until Phase 567, moved verbatim but for
the refusal of arguments.
"""
import os, re, sys, subprocess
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
    try:
        import yaml
    except ImportError:
        print("ERROR: Step 3b requires PyYAML. Install it in the project venv "
              "(e.g. `.venv/bin/pip install pyyaml` from the main checkout) — a "
              "PEP-668 system Python refuses a bare `pip install`.", file=sys.stderr)
        sys.exit(2)

if len(sys.argv) > 1:
    print("ERROR: follow_up_check.py takes no arguments; it reads the pending doc "
          "`pending_doc_hold.py guard` names for the current branch. Nothing was checked",
          file=sys.stderr)
    sys.exit(2)
try:
    branch = subprocess.check_output(["git", "branch", "--show-current"], text=True).strip()
except UnicodeDecodeError as e:
    print(f"ERROR: the current branch name is not UTF-8 ({e})", file=sys.stderr)
    sys.exit(2)
# The doc Step 3 step 2b chose: `guard` names it again, since the doc it wrote is the
# unstamped candidate (a held one is never chosen). Without the script nothing can have
# written a sibling, so the base name is the doc.
pending_path = f"sysop/runtime/pending-docs/{branch.replace('/', '-')}.md"
_g, _hold = None, os.path.join("sysop", "scripts", "pending_doc_hold.py")
if os.path.exists(_hold):
    _g = subprocess.run([sys.executable, _hold, "guard", pending_path],
                        capture_output=True, text=True, errors="replace")
    pending_path = next((ln[len("WRITE: "):] for ln in _g.stdout.splitlines()
                         if ln.startswith("WRITE: ")), "")
if _g is not None and (_g.returncode != 0 or not pending_path):
    print(f"ERROR: pending_doc_hold.py guard failed ({_g.returncode}): {_g.stderr.strip()}",
          file=sys.stderr)
    sys.exit(2)
try:
    with open(pending_path, encoding="utf-8") as f:
        raw = f.read()
except (OSError, UnicodeDecodeError) as e:
    print(f"ERROR: {pending_path} could not be read ({type(e).__name__}: {e})", file=sys.stderr)
    sys.exit(2)

# Split YAML frontmatter from body
fm = {}
body = raw
m = re.match(r"\ufeff?---\n(.*?)\n---(?:\n|$)", raw, re.DOTALL)   # /review-close Step 3b's reader
if m:
    try:
        fm = yaml.safe_load(m.group(1)) or {}
        if not isinstance(fm, dict):
            raise ValueError(f"frontmatter is a {type(fm).__name__}, not a mapping")
    except Exception as e:
        print(f"ERROR: {pending_path} could not be parsed ({type(e).__name__}: {e})", file=sys.stderr)
        sys.exit(2)
    body = raw[m.end():]

# Skip if no tasks/ system
if not os.path.exists("tasks/index.yml"):
    print("Follow-up check: skipped (no tasks/index.yml)")
    sys.exit(0)

try:
    with open("tasks/index.yml", encoding="utf-8") as f:
        idx = yaml.safe_load(f) or {}
    if not isinstance(idx, dict) or not isinstance(idx.get("tasks") or [], list):
        raise ValueError("the index is not a mapping whose tasks: is a list")
except Exception as e:
    print(f"ERROR: tasks/index.yml could not be read ({type(e).__name__}: {e})", file=sys.stderr)
    sys.exit(2)
tasks_by_id = dict((t["id"], t) for t in (idx.get("tasks") or []) if isinstance(t, dict) and t.get("id"))
known_ids = set(tasks_by_id)

# 1. Dynamic prefix discovery
prefix_re = re.compile(r"^[A-Z][A-Z0-9]*")
prefixes = set()
for tid in known_ids:
    m = prefix_re.match(tid)
    if m:
        prefixes.add(m.group(0))

if not prefixes:
    print("Follow-up check: 0 task IDs named (no prefixes in tasks/index.yml)")
    sys.exit(0)

# 2. Token scan with line numbers
token_re = re.compile(
    r"\b(?:" + "|".join(sorted(prefixes)) + r")-[A-Z0-9][A-Z0-9-]+\b"
)
found = {}  # id -> first line number (1-based, in body)
for i, line in enumerate(body.splitlines(), start=1):
    for m in token_re.finditer(line):
        found.setdefault(m.group(0), i)

# 3+4. Bypass set: parent roadmap_ids, frontmatter whitelist, per-parent whitelist
bypass = set()
parents = fm.get("roadmap_ids") or []
bypass.update(parents)
bypass.update(fm.get("whitelist") or [])
for parent in parents:
    task = tasks_by_id.get(parent)
    if task:
        bypass.update(task.get("whitelist") or [])

# 5. Missing = found - bypass - known
missing = [(tok, ln) for tok, ln in found.items() if tok not in bypass and tok not in known_ids]
if missing:
    print(
        "/document-work: blocked. Pending docs name follow-up task IDs "
        "that aren't filed in tasks/index.yml:"
    )
    for tok, ln in missing:
        print(f"  - {tok} (line {ln} of pending-docs body)")
    print(
        "\nFile a stub for each in tasks/index.yml + tasks/open/<TASK-ID>.md "
        "(per tasks/schema.md),\nthen re-run /document-work."
        "\n\nQuote the title: title: \"<the title>\". Unquoted, YAML reads ' #' "
        "(space then hash) as\nthe start of a comment, so `title: Fix the widget "
        "#define` lands as `Fix the widget`.\nA follow-up stub is filed FROM a "
        "review finding, so a number in the title is the normal\ncase here. Entry "
        "shape: tasks/README.md section 'Authoring an entry by hand'."
    )
    sys.exit(1)

print(f"Follow-up check: {len(found)} task IDs named, all resolved")
