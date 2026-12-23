#!/usr/bin/env python3
"""close_check.py — `/review-close` Step 4c item 5: check the writes before the pending docs are deleted.

    python3 sysop/scripts/close_check.py "<routed doc>.md" "<routed doc>.md"

Run once every write in item 4 is done. It compares `PROJECT_STATUS.md` and the tracked
changelog on disk with `HEAD` and resolves the repository root itself. Prints its findings
and `RESULT: ok` (exit 0), `RESULT: STOP` (exit 1), or `RESULT: UNCHECKED — <why>` (exit 2).

The arguments are the pending docs this close routed, by file name: the names item 6 then
deletes. They say how many entries the writes owed, so a write that never happened is a
`STOP` and not an unchanged file that agrees with itself. An argument that is not a doc
waiting in `sysop/runtime/pending-docs/`, and a run with none, print no `RESULT:` line and
exit 2: nothing was checked.

The skill text is the contract: `/review-close` Step 4c item 5 says what it checks and what
each result means. This file was that step's heredoc until Phase 387 (`Q-409` P3), moved
verbatim.
"""
import os, re, subprocess, sys
from collections import Counter
sys.stdout.reconfigure(errors="backslashreplace")
KEEP, TRIGGER = 6, 8
WIDE = 4  # more docs than this and the close writes one §6 entry (the Consolidation clause)
PENDING = "sysop/runtime/pending-docs"
ENTRY = re.compile(r"\s{0,3}(?:[-*+]\s+)?\d{4}-\d{2}-\d{2}:")
S6 = re.compile(r"\s{0,3}(?:(#{1,6})\s+)?(?:6\.\s+)?Recent Major Updates\s*#*\s*$", re.I)
FENCE = re.compile(r"[ ]{0,3}(`{3,}|~{3,})(.*)$")
ENV = dict((k, v) for k, v in os.environ.items()
       if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"))
problems, warns = [], []

def unchecked(why):
    # A problem already found is not lost to a later read that fails: exit 2 continues.
    for p in problems:
        print("PROBLEM: " + p)
    print("RESULT: " + (f"STOP — and the rest went unchecked: {why}" if problems else f"UNCHECKED — {why}"))
    sys.exit(1 if problems else 2)

def git(*args):
    return subprocess.run(["git", *args], capture_output=True, env=ENV)

top = git("rev-parse", "--show-toplevel")
if top.returncode:
    unchecked("not inside a git work tree")
os.chdir(os.fsdecode(top.stdout.strip()))

docs = list(dict.fromkeys(sys.argv[1:]))
def held(doc):  # as `pending_doc_collect.py consume` reads it, which refuses these too
    try:
        with open(os.path.join(PENDING, doc), encoding="utf-8", errors="replace") as f:
            m = re.match(r"\ufeff?---\n(.*?)\n---", f.read(), re.S)
    except OSError:
        return True  # unreadable: whether it is held is unknown
    return bool(m and re.search(r"^hold:", m.group(1), re.M))

bad = [d for d in docs if os.path.basename(d) != d or not d.casefold().endswith(".md")
       or d.casefold() == "convention-candidates.md"
       or not os.path.isfile(os.path.join(PENDING, d)) or held(d)]
if bad or not docs:
    print("ERROR: " + (f"not a doc waiting to be routed in {PENDING}/ (absent, held, unreadable, or not a pending doc): {', '.join(map(repr, bad))}" if bad else
                       "name each pending doc this close routed, one argument each")
          + ". Nothing was checked", file=sys.stderr)
    sys.exit(2)

def read(path, at_head):
    try:
        if at_head:
            listed = git("ls-tree", "--name-only", "HEAD", "--", path)
            if listed.returncode:
                unchecked("git could not list HEAD")
            if not listed.stdout.strip():
                return None
            shown = git("show", "HEAD:" + path)
            if shown.returncode:
                unchecked(f"git could not read HEAD:{path}")
            return shown.stdout.decode("utf-8").splitlines()
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as f:
            return f.read().splitlines()
    except (OSError, UnicodeDecodeError) as e:
        unchecked(f"{path} could not be read ({type(e).__name__}: {e})")

def ends_section(line, level):
    m = re.match(r"\s{0,3}(#{1,6})\s", line)
    if m:
        return len(m.group(1)) <= (level or 2)
    m = re.match(r"\s{0,3}(\d+)\.\s+\S", line)
    return bool(m) and int(m.group(1)) > 6

def split6(lines, where):
    heads = [(i, m) for i, l in enumerate(lines) for m in [S6.match(l)] if m]
    if len(heads) != 1:
        unchecked(f"PROJECT_STATUS.md has {len(heads)} 'Recent Major Updates' headings, not 1")
    h, level = heads[0][0], len(heads[0][1].group(1) or "")
    stop = next((j for j in range(h + 1, len(lines)) if ends_section(lines[j], level)), len(lines))
    start = next((j for j in range(h + 1, stop) if ENTRY.match(lines[j])), stop)
    end, entries = start, []
    while end < stop:
        line = lines[end]
        if ENTRY.match(line):
            entries.append(line.strip())
        elif line.strip():
            if line[:1] in (" ", "\t") and ENTRY.match(lines[end - 1]):
                unchecked(f"PROJECT_STATUS.md {where}, line {end + 1}, is indented directly under a §6 entry:"
                          " a wrapped entry and indented furniture look the same there")
            break
        end += 1
    furniture = [l.rstrip() for l in lines[:start] + lines[end:] if l.strip()]
    section = [l.strip() for l in lines[h + 1:stop] if l.strip() and not ENTRY.match(l)]
    return entries, furniture, section

def parts(entry):
    """An entry's task ids and the text after its `Complete:`, `Complete (<type>):` or `Complete —`."""
    said = ENTRY.sub("", entry, count=1).strip()
    head = re.match(r"(.*?) Complete(?: \([^)]*\))? ?(?::|[—–-](?= |$))\s*", said)
    ids = re.findall(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b", head.group(1)) if head else []
    return ids, said[head.end():] if head else said

def doc_bullets(new_lines, rotated):
    """The new changelog bullets, less the one each rotated entry accounts for.

    A rotated entry's bullet is `- <ID(s)>: <summary> (<its date>)`, but the writer rewords, and
    a doc's own bullet can hold a rotated entry's text or name its task. So an entry takes one
    bullet at most: one holding its text, else one with its date and a task id of its own. A
    bullet written twice counts once.
    """
    left = list(dict.fromkeys(n for n in new_lines if re.match(r"[-*+] .*\S", n)))
    marks = []
    for line in rotated:
        date = "(" + re.search(r"\d{4}-\d{2}-\d{2}", line).group() + ")"
        ids, text = parts(line)
        named = re.compile("|".join(rf"(?<![\w-]){re.escape(i)}(?![\w-])" for i in ids) or r"(?!)")
        marks.append((date, text[:80], named))
    taken = set()
    for match in (lambda n, date, text, named: len(text) >= 10 and text in n,
                  lambda n, date, text, named: date in n and named.search(n)):
        for k, mark in enumerate(marks):
            hit = next((n for n in left if match(n, *mark)), None) if k not in taken else None
            if hit is not None:
                taken.add(k)
                left.remove(hit)
    return left

before, after = read("PROJECT_STATUS.md", True), read("PROJECT_STATUS.md", False)
section, rotated = [], []
owed = 1 if len(docs) > WIDE else len(docs)
if after is None:
    problems.append(f"PROJECT_STATUS.md is absent, and {len(docs)} routed doc(s) owe it {owed} entry line(s)")
    if before is not None:
        problems.append("PROJECT_STATUS.md was deleted")
else:
    eb, fb, section = split6(before, "at HEAD") if before is not None else ([], None, [])
    ea, fa, _ = split6(after, "on disk")
    added = list((Counter(ea) - Counter(eb)).elements())
    total = len(eb) + len(added)
    expect = KEEP if total > TRIGGER else total
    rotated = list((Counter(eb) - Counter(ea)).elements())
    print(f"S6_ENTRIES: before {len(eb)} · added {len(added)} · after {len(ea)} · expected {expect}")
    print(f"ROTATED: {len(rotated)}")
    print(f"OWED: {owed} from {len(docs)} routed doc(s)")
    if len(added) != owed:
        problems.append(f"§6 gained {len(added)} entries; the {len(docs)} routed doc(s) owe {owed}")
    for line in [l for l, n in Counter(added).items() if n > 1]:
        problems.append(f"§6 gained the same entry twice: {line[:80]!r}")
    for line in [l for l in added if not parts(l)[1]]:
        problems.append(f"§6 gained an entry with no text: {line!r}")
    if fb is not None and fb != fa:
        lost = [f"removed {l.strip()[:80]!r}" for l in (Counter(fb) - Counter(fa)).elements()]
        got = [f"added {l.strip()[:80]!r}" for l in (Counter(fa) - Counter(fb)).elements()]
        problems.append("PROJECT_STATUS.md changed outside §6's entries: "
                        + ("; ".join(lost + got) or "lines reordered"))
    if len(ea) != expect:
        problems.append(f"§6 holds {len(ea)} entries; the Rotation check leaves {expect}")
    elif (Counter(ea[:len(added)]) != Counter(added)
          or ea[len(added):] != eb[:len(ea) - len(added)]):
        problems.append("§6's entries are not the new ones above the newest old ones, in order")

tracked = [os.fsdecode(p) for p in git("ls-files", "-z", "--", ":(icase)CHANGELOG.md").stdout.split(b"\0") if p]
if len(tracked) > 1:
    unchecked("more than one tracked changelog: " + ", ".join(tracked))
path = (tracked or ["CHANGELOG.md"])[0]
cl_after, cl_before = read(path, False), read(path, True)

def classes(lines):
    live, opener = [], None
    for l in lines:
        m = FENCE.match(l)
        if opener is None and m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            opener = m.group(1)
        elif opener and m and m.group(1)[0] == opener[0] and len(m.group(1)) >= len(opener) and not m.group(2).strip():
            opener = None
        elif opener is None:
            live.append(True)
            continue
        live.append(False)
    u = [i for i, l in enumerate(lines) if live[i] and re.match(r"##\s+\[Unreleased\]", l, re.I)]
    if not u:
        return 0, {}
    end = next((j for j in range(u[0] + 1, len(lines)) if live[j] and re.match(r"##\s", lines[j])), len(lines))
    at = {}
    for j in range(u[0] + 1, end):
        m = re.match(r"###\s+(\S.*?)\s*$", lines[j]) if live[j] else None
        if m:
            at.setdefault(m.group(1).lower(), []).append(j + 1)
    return len(u), at

if cl_after is None:
    print("CHANGELOG: absent" + ("" if len(docs) > WIDE else " — nothing to check"))
    if cl_before is not None:
        problems.append(f"{path} was deleted")
    if len(docs) > WIDE:
        problems.append(f"{path} is absent, and a close of {len(docs)} docs writes each one's detail there")
else:
    print("CHANGELOG: " + path)
    cl_before = cl_before or []
    ub, at_b = classes(cl_before)
    ua, at_a = classes(cl_after)
    if ua > 1:
        (problems if ua > ub else warns).append(f"{path} has {ua} '## [Unreleased]' sections")
    for name, where in sorted(at_a.items()):
        if len(where) > 1:
            msg = (f"'### {name.title()}' appears {len(where)} times under [Unreleased]"
                   f" (lines {', '.join(map(str, where))})")
            (problems if len(where) > len(at_b.get(name, [])) else warns).append(msg)
    gone = list((Counter(l.rstrip() for l in cl_before if l.strip())
                 - Counter(l.rstrip() for l in cl_after if l.strip())).elements())
    if gone:
        problems.append(f"{path} lost {len(gone)} line(s) it had at HEAD, the first {gone[0].strip()[:80]!r}")
    # Trailing spaces aside, as for `gone`: a trimmed old bullet is not a new one.
    new_lines = list((Counter(l.rstrip() for l in cl_after) - Counter(l.rstrip() for l in cl_before)).elements())
    if len(docs) > WIDE:
        # §6 holds one line for the whole close, so these bullets are the docs' only other copy.
        fresh = doc_bullets(new_lines, rotated)
        if len(fresh) < len(docs):
            problems.append(f"{path} gained {len(fresh)} new bullet(s) besides the rotated entries'; a close of"
                            f" {len(docs)} docs writes one for each")
    for line in section:
        if len(line) >= 10 and any(line in n for n in new_lines):
            problems.append(f"{path} gained a line of §6's furniture: {line[:80]!r}")

for w in warns:
    print("WARN: " + w + " — the file already had this; report it, do not fix it here")
for p in problems:
    print("PROBLEM: " + p)
print("RESULT: " + ("STOP" if problems else "ok"))
sys.exit(1 if problems else 0)
