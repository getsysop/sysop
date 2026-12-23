#!/usr/bin/env python3
"""convention_size.py — `/review-close` Step 2b: the convention sections to hand the gate, and their size.

    python3 sysop/scripts/convention_size.py
    python3 sysop/scripts/convention_size.py --write sysop/runtime/2b-conventions.md
    python3 sysop/scripts/convention_size.py "<section>" ["<section>" ...]

Run from the repo root. With no argument the set is derived: every `## ` section of `CLAUDE.md`
except the ones `WORKFLOW.md` § 6.1 names as describing the project or configuring a skill
(`DESCRIPTIVE` below). Each excluded heading is printed as `EXCLUDED  ## <name>   (<why>)`, then
each section's size in characters, then a `TOTAL` line; the total picks the paste or write-once
arm. A heading is excluded when its name, without a trailing `(...)` and ignoring case, is one of
those names, so `## Task Workflow (pointer)` and `## Task Workflow` both are. A section § 6.1
does not name is kept: a section that is not a rule costs the reviewer reading time, and a
dropped rule section is a review the gate never ran.

`--write <path>` also writes the derived set to `<path>`: every measured span, verbatim, in the
file's order, each section under its own heading: exactly `TOTAL` characters. After them come a
blank line and the copy's `END OF COPY <12 hex>` line, the short last line a reviewer's receipt
quotes. `WROTE` reports the sections' length, the `TOTAL`.

Section names as arguments measure only those (an older `/review-close` passes two). An empty
one, one still holding a `<placeholder>`, or one that kept its `## ` exits 1 before anything is
read. A heading's own `#`, `<` or `>` (`#hashtags`, `Frontend -> Backend`) is a name.

A section runs from a `## <name>` heading at the start of its line (blanks after `##`, trailing
blanks and a closing `#` run allowed; an empty `##` still opens one) to the next `# ` or `## `
heading at the start of its line. A line another reader may take as a heading, an `#` or `##`
indented one to three spaces or a `---` or `===` under a line of text, is read as text and named on
stderr, since what follows it is counted with the section above. Every occurrence of a name is
measured. With no argument, a column-0 `## ` heading inside a fence or comment whose name no
section outside one carries is named on stderr, and so is a heading inside what may be an HTML
block (no blank line since a line opening with `<`), which is still read as a heading. The file is read with a byte-order mark dropped and line endings as `\n`, which is what
the copy holds. Fenced lines and HTML comments are skipped: a heading quoted in an example
neither starts nor ends a section. A name given that is found only inside one is named on stderr. A fence or
comment that never closes is reported on stderr, and the rest of the file is measured as text.

The skill text is the contract: `/review-close` Step 2b says what the total decides.
`gate_verdict.py` imports `derive` so the verdict key names the same set this prints.
"""
import re
import sys
from pathlib import Path

# Fenced lines and HTML comments are not headings: a `## ` quoted in an example neither opens a
# section nor ends one. `security_map_filter.blocked` is the reader Step 2b's security cut
# already uses: a fence opens on ``` or ~~~ indented at most three spaces (a backtick run with
# another backtick after it is an inline span), and closes on the same character, at least as
# long, with no info string; a comment opens where `<!--` starts its line.
sys.path.insert(0, str(Path(__file__).resolve().parent))
# `end_copy` is newer than `blocked`: an older `security_map_filter.py` an update kept beside this
# file fails this import, and the close stops loudly at Step 2b's first measurement.
from security_map_filter import blocked, end_copy  # noqa: E402
from _key_value import section_pairs_in  # noqa: E402  (stdlib only: no PyYAML for Step 2b)

# The sections `WORKFLOW.md` § 6.1 names that are not rules a diff can break. Its two
# rule-bearing names, `Prevention Conventions` and `Testing Patterns`, are kept like any other
# section; `tests/test_convention_section_set.py` holds this list to § 6.1's tables.
_REFERENCE = "describes the project (WORKFLOW.md § 6.1)"
_CONFIG = "configures a skill (WORKFLOW.md § 6.1)"
_AUDIT = "configures the audit skills (WORKFLOW.md § 6.1)"
DESCRIPTIVE = {
    "Project Overview": _REFERENCE,
    "Commands": _REFERENCE,
    "Architecture": _REFERENCE,
    "Key Files": _REFERENCE,
    "Environment Variables": _REFERENCE,
    "Task Workflow (pointer)": "points at WORKFLOW.md (WORKFLOW.md § 6.1)",
    "Pre-merge verification": _CONFIG,
    "Merge policy": _CONFIG,
    "Second reader": _CONFIG,
    "Convention sections": _CONFIG,
    "Unattended close class": _CONFIG,
    "Plan review": _CONFIG,
    "Sysop upstream repo": _CONFIG,
    "Guided mode": _CONFIG,
    "Post-deploy verification": _CONFIG,
    "Pending documentation routing": _CONFIG,
    "Scope mapping": _AUDIT,
    "Map coverage exclusions": _AUDIT,
    "Security-critical always-include files": _AUDIT,
    "High-value files for review": _AUDIT,
}


def norm(name: str) -> str:
    """A heading name as the exclusion list compares it: no trailing `(...)`, no case."""
    return " ".join(re.sub(r"\s*\([^()]*\)\s*$", "", name).split()).casefold()


_EXCLUDED = {norm(k): v for k, v in DESCRIPTIVE.items()}
# A section opens at a column-0 `##` heading (an empty one included) and ends at the next
# column-0 `#` or `##` one. Lines that may be headings to another reader are named, not read: a
# reader that follows CommonMark's containers further than this one cut sections on false
# setext underlines and list-nested headings, and one that reads less dropped rules silently.
H2 = re.compile(r"##(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*")
END = re.compile(r"#{1,2}(?:[ \t]|$)")
DOUBT_ATX = re.compile(r" {1,3}#{1,2}(?:[ \t]|$)")
DOUBT_SETEXT = re.compile(r" {0,3}(?:=+|-+)[ \t]*")
# A line that may open an HTML block, which runs to the next blank line and holds no heading.
HTML_OPEN = re.compile(r" {0,3}<[A-Za-z/!?]")


def _name(m) -> str:
    """The heading's name; `## #` is an empty heading whose closing run has no name before it."""
    name = (m.group(1) or "").strip()
    return "" if re.fullmatch(r"#+", name) else name


class Unreadable(Exception):
    """The file could not be read or is not UTF-8; `__cause__` says which."""


def load(path) -> str:
    """The file's text as every reader here takes it: a byte-order mark dropped, line endings
    read as `\n`. Raises `Unreadable`."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise Unreadable(f"{path} could not be read ({type(e).__name__}: {e})") from e


class Malformed(Unreadable):
    """`## Convention sections` is present but cannot be read as its `key: value` lines."""


# `## Convention sections`: the consumer's own adjustments to the set. `exclude:` (repeatable)
# names one section to leave out, as `DESCRIPTIVE` would; `map:` names the program that cuts each
# target's convention-map copy (`convention_map.py`; with none, that script cuts the map itself).
CONFIG_TITLE = "Convention sections"
CONFIG_KEYS = ("exclude", "map")
_DECLARED = f"declared in ## {CONFIG_TITLE}"
# A heading-shaped line and its text: `#` to `######` after up to three spaces (a tab-indented
# line is code, not a heading), the closing `#` run left off.
HEADING_LINE = re.compile(r" {0,3}(#{1,6})(.*?)[ \t]*#*[ \t]*")
# The block's name with everything but letters gone, as a slip writes it: the singular, a colon,
# bold, a hyphen, `Conventions sections`. A longer name (`… for review`) is another section.
_NEAR_KEYS = {"conventionsection", "conventionsections", "conventionssection", "conventionssections"}


def _near_key(text: str) -> str:
    return re.sub(r"[^a-z]", "", re.sub(r"\([^()]*\)\s*$", "", text.strip()).casefold())


def config(text: str, doc=None, notes=None) -> dict:
    """`## Convention sections` in <text>: {"exclude": [names], "map": "<program words>" or ""}.
    The section is found by this file's own reader (a column-0 `##`), then its lines are read by
    the shared `key: value` reader. Raises `Malformed` for two such sections, an unknown key, a
    second `map:`, or an empty value."""
    doc = doc or Doc(text, [])
    for i, ln in enumerate(doc.lines):
        # A `##` heading one slip from the block's (`## Convention sections:`, the singular,
        # `##Convention sections`, indented, bold) would otherwise read as no block at all: a map
        # that silently never runs, so it stops. Another level (`### Convention sections` as a
        # subsection of a rule section, `#`) or a setext heading may be the consumer's own
        # heading, so it is named, not refused.
        if doc.fenced[i]:
            continue
        h = HEADING_LINE.fullmatch(ln)
        setext = (not h and i + 1 < len(doc.lines) and re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", doc.lines[i + 1])
                  and _near_key(ln) in _NEAR_KEYS)
        if not (h and _near_key(h.group(2).replace("*", "")) in _NEAR_KEYS) and not setext:
            continue
        m = H2.fullmatch(ln)
        if m and norm(_name(m)) == norm(CONFIG_TITLE):
            continue
        if h and h.group(1) == "##":
            raise Malformed(f"CLAUDE.md line {i + 1} ({ln.strip()[:60]!r}) looks like "
                            f"`## {CONFIG_TITLE}` but is not read as it; write `## {CONFIG_TITLE}`, "
                            "or rename the heading if it is not that block")
        if notes is not None:
            notes.append(f"NOTE: CLAUDE.md line {i + 1} ({ln.strip()[:60]!r}) is not read as "
                         f"`## {CONFIG_TITLE}`; only a `##` heading is.")
    spans = [(name, a, b) for name, a, b in doc.sections if norm(name) == norm(CONFIG_TITLE)]
    out: dict = {"exclude": [], "map": ""}
    if not spans:
        return out
    if len(spans) > 1:
        raise Malformed(f"CLAUDE.md has {len(spans)} `## {CONFIG_TITLE}` sections; keep one")
    name, a, b = spans[0]
    # The heading as written: `norm` found it, and the reader matches its title exactly.
    pairs = section_pairs_in(text[a:b], name, CONFIG_KEYS, repeatable=("exclude",), error=Malformed)
    for key, value in pairs or []:
        if not value:
            raise Malformed(f"`## {CONFIG_TITLE}`: {key} has no value")
        if key == "exclude":
            out["exclude"].append(value)
        else:
            out["map"] = value
    return out


class Doc:
    """`CLAUDE.md` split into lines, with each line's offset and whether a block holds it."""

    def __init__(self, text: str, notes: list):
        self.text = text
        self.lines = text.split("\n")
        self.starts = [0]
        for ln in self.lines:
            self.starts.append(self.starts[-1] + len(ln) + 1)
        self.starts[-1] = len(text)  # the last line has no newline after it
        self.fenced, left_open = blocked(self.lines)
        if left_open:
            # An unclosed block would hide every heading after it. Measure its run as text, and
            # say so: a wrong arm is cheaper than a silent zero. Blocks that closed before it
            # stay skipped.
            k = len(self.lines)
            while k > 0 and self.fenced[k - 1]:
                k -= 1
            notes.append(f"NOTE: CLAUDE.md line {k + 1} opens a fence or comment that never "
                         "closes; measured the rest of the file without skipping it.")
            self.fenced[k:] = [False] * (len(self.lines) - k)
        self.sections, self.quoted, html = [], [], False
        for i, ln in enumerate(self.lines):
            if self.fenced[i]:
                m = H2.fullmatch(ln)
                if m:
                    self.quoted.append((i, _name(m)))
                continue
            if not ln.strip():
                html = False
            elif HTML_OPEN.match(ln):
                html = True  # most HTML blocks may interrupt a paragraph, so no blank is needed
            m = H2.fullmatch(ln)
            if (m or END.match(ln)) and html:
                notes.append(f"NOTE: CLAUDE.md line {i + 1} is a heading inside what may be an "
                             f"HTML block ({ln.strip()[:40]!r}, no blank line since a line opening "
                             "with `<`); it is read as a heading.")
            if m:
                j = i + 1
                while j < len(self.lines) and (self.fenced[j] or not END.match(self.lines[j])):
                    j += 1
                self.sections.append((_name(m), self.starts[i], self.starts[j]))
            elif DOUBT_ATX.match(ln) or (DOUBT_SETEXT.fullmatch(ln) and i and self.lines[i - 1].strip()
                                         and not self.fenced[i - 1] and not END.match(self.lines[i - 1])):
                # Named on stderr: the runner reports it, and a reader of the file decides.
                notes.append(f"NOTE: CLAUDE.md line {i + 1} may be a heading to another reader "
                             f"({ln.strip()[:40]!r}); this measurement reads it as text, so what "
                             "follows it is counted with the section above it.")

    def spans(self, name: str, notes: list) -> list:
        """Every `## <name>` section outside a block, as (start, end) character offsets."""
        out = [(a, b) for text, a, b in self.sections if text == name]
        quoted = [i + 1 for i, ln in enumerate(self.lines) if self.fenced[i]
                  and re.fullmatch(rf"##[ \t]+{re.escape(name)}(?:[ \t]+#+)?[ \t]*", ln)]
        if len(out) > 1:
            # Every occurrence is measured, so each one belongs in the paste or the written copy.
            notes.append(f"NOTE: ## {name} appears {len(out)} times in CLAUDE.md; all are measured.")
        if not out and quoted:
            # Usually a quoted example. It is also what a forgotten fence closer above a real
            # section looks like, and only a reader of the file can tell the two apart.
            notes.append(f"NOTE: ## {name} appears only inside a fenced block or comment (line "
                         f"{quoted[0]}); measured as absent.")
        return out


def derive(text: str, notes=None, doc=None) -> tuple:
    """(kept, excluded): every `## ` section name outside a block, in file order and once each,
    split by `DESCRIPTIVE`. `excluded` pairs each name with why it is left out."""
    notes = [] if notes is None else notes
    doc = doc or Doc(text, notes)  # a caller's Doc has already put its notes in `notes`
    declared = {norm(n): n for n in config(text, doc, notes)["exclude"]}
    kept, excluded, seen = [], [], set()
    for name, _, _ in doc.sections:
        if name in seen:
            continue
        seen.add(name)
        why = _EXCLUDED.get(norm(name)) or (_DECLARED if norm(name) in declared else "")
        if why:
            excluded.append((name, why))
        else:
            kept.append(name)
    present = {norm(n) for n, _, _ in doc.sections}
    for key, name in declared.items():
        if key not in present:
            # A misspelt exclusion leaves its section in the set; say so rather than guess.
            notes.append(f"NOTE: `## {CONFIG_TITLE}` excludes {name!r}, which names no section "
                         "of CLAUDE.md; nothing was left out for it.")
    return kept, excluded


def main(argv: list) -> int:
    write = None
    if argv[:1] == ["--write"]:
        if len(argv) != 2 or not argv[1].strip():
            sys.exit("ERROR: --write takes one path and no section names: "
                     "convention_size.py --write sysop/runtime/2b-conventions.md")
        write, argv = argv[1], []
    bad = [s for s in argv if not s.strip() or re.match(r"#+\s", s) or re.search(r"<[^<>]*>", s)
           or s.startswith("--")]
    if bad:
        sys.exit(f"ERROR: pass each section's name as one argument, without its `## `, or none "
                 f"to derive the set: {bad!r}")
    try:
        text = load("CLAUDE.md")
    except Unreadable as e:
        sys.exit(f"ERROR: {e}")

    notes = []
    doc = Doc(text, notes)
    if argv:
        sections = argv
    else:
        try:
            sections, excluded = derive(text, notes, doc)
        except Malformed as e:
            sys.exit(f"ERROR: {e}")
        for name, why in excluded:
            print(f"EXCLUDED  ## {name}   ({why})")
        # A heading a block holds is read as text. One whose name no section outside a block
        # carries may be a section a mispaired fence or a stray `<!--` swallowed: name it.
        known = set(sections) | {n for n, _ in excluded}
        for i, name in doc.quoted:
            if name not in known:
                notes.append(f"NOTE: CLAUDE.md line {i + 1} is a `## {name}` heading inside a "
                             "fenced block or comment, read as text; if a fence or comment there "
                             "is mispaired, its rules are counted with the section above.")
    total, cut = 0, []
    for name in sections:
        spans = doc.spans(name, notes)
        n = sum(b - a for a, b in spans)
        cut += spans
        label = name or "(a heading with no name)"
        print(f"{n:>8}  ## {label}" + ("" if spans else "   (absent)"))
        total += n
    print(f"{total:>8}  TOTAL")
    for note in notes:
        print(note, file=sys.stderr)
    if write is not None:
        body = "".join(text[a:b] for a, b in sorted(cut))
        try:
            p = Path(write)
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write(end_copy(body, p.name))
        except OSError as e:
            sys.exit(f"ERROR: {write} could not be written ({type(e).__name__}: {e})")
        print(f"WROTE {write} ({len(body)} characters)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
