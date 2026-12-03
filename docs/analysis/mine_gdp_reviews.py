#!/usr/bin/env python3
"""Mine gdp-query-system's review history for the workflow-gets-quieter analysis.

Read-only against the gdp repo (file reads + read-only git commands). Produces
``gdp_review_metrics.json`` next to this script. Filed as colleague-review
item 4 in the maintainer-side review queue (REVIEW_CHECKLIST.md, not in the
public tree): test the monograph's "quieter over time" thesis before claiming
it publicly.

Three deterministic metrics:
  1. Findings per review round over time, split by round type
     (quality / security / mixed / other).
  2. Severity mix per round (share of critical 🔴 findings).
  3. Convention accretion over time — first git-history appearance of each
     current convention. The source is CLAUDE.md § Prevention Conventions
     while that heading exists; once a project moves its rules into the
     convention map overlay's § Rule catalog, the count keeps the old meaning
     (see ``convention_names``) and the whole catalog is reported beside it.

Caveat carried into the output: conventions reworded since promotion get a
later-than-true first-appearance date (substring match on the current name).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

GDP = Path.home() / "Projects" / "gdp-query-system"
OUT = Path(__file__).parent / "gdp_review_metrics.json"

ROUND_RE = re.compile(r"^## Round (\d+)[^(]*\((\d{4}-\d{2}-\d{2})\)(?:\s*—\s*(.*))?")
CONTINUED_RE = re.compile(r"^## Round (\d+)\b(.*)")
# Every filed task row counts, whatever its status: `[ ]` open, `[/]` in progress, `[x]` done,
# `[~]` dropped. A done row can itself record a drop, so status is not a filter on findings.
FINDING_RE = re.compile(r"^- \[[ x/~]\] \*\*([A-Za-z0-9_-]+)\*\*:?\s*(.*)")
SEVERITY = {"🔴": "critical", "🟡": "medium", "🟢": "low"}
BULLET_RE = re.compile(r"^- \*\*(.+?)\*\*")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
PREVENTION_HEADING = "## Prevention Conventions"
CATALOG_HEADING = "## Rule catalog"
CATALOG_FILE = ".claude/convention_map.project.md"


def classify(title: str | None) -> str:
    t = (title or "").lower()
    quality = "code quality" in t
    security = "security" in t
    if quality and security:
        return "mixed"
    if security:
        return "security"
    if quality:
        return "quality"
    return "other"


def parse_rounds() -> list[dict]:
    """One record per round section.

    A row belongs to the round whose heading is the nearest level-2 heading above it.
    An undated `## Round N …` heading (a continuation written after a later round) continues
    round N; any other level-2 heading, and the top of each file, belongs to no round, so a
    Deferred block re-listing earlier rounds' findings is not credited to the round before it.
    """
    sections: list[dict] = []
    dates: dict[int, str] = {}
    for path in (GDP / "review_tasks_archive.md", GDP / "review_tasks.md"):
        current: dict | None = None
        for line in path.read_text().splitlines():
            number: int | None = None
            date, title = "", None
            if m := ROUND_RE.match(line):
                number, date, title = int(m.group(1)), m.group(2), m.group(3)
            elif (cont := CONTINUED_RE.match(line)) and int(cont.group(1)) in dates:
                number = int(cont.group(1))
                date, title = dates[number], cont.group(2)
            if number is not None:
                dates.setdefault(number, date)
                current = {
                    "round": number,
                    "date": date,
                    "type": classify(title),
                    "findings": 0,
                    "critical": 0,
                    "medium": 0,
                    "low": 0,
                }
                sections.append(current)
                continue
            if line.startswith("## "):
                current = None
                continue
            if current is None or not FINDING_RE.match(line):
                continue
            current["findings"] += 1
            for emoji, key in SEVERITY.items():
                if emoji in line:
                    current[key] += 1
                    break
    return sections


def merge_rounds(sections: list[dict]) -> list[dict]:
    """Aggregate duplicate `## Round N` sections into one record per round."""
    by_round: dict[int, dict] = {}
    for s in sections:
        r = by_round.setdefault(
            s["round"],
            {"round": s["round"], "date": s["date"], "types": set(),
             "findings": 0, "critical": 0, "medium": 0, "low": 0},
        )
        r["date"] = min(r["date"], s["date"])
        r["types"].add(s["type"])
        for k in ("findings", "critical", "medium", "low"):
            r[k] += s[k]
    out = []
    for r in sorted(by_round.values(), key=lambda x: x["round"]):
        types = r.pop("types") - {"other"} or {"other"}
        r["type"] = "mixed" if len(types) > 1 else next(iter(types))
        out.append(r)
    return out


def git(*args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(GDP), *args],
        capture_output=True, text=True, check=True,
    ).stdout


def section(text: str, heading: str) -> str | None:
    """Body of the level-2 section whose heading is exactly ``heading``, or None.

    The heading must be a whole line: a prose mention of it (for example a
    sentence saying the section moved) is not the section. Lines inside a
    fenced code block are neither the heading nor the end of the section, and
    the section ends at the next level-1 or level-2 heading.
    """
    lines = text.split("\n")
    fence, start = "", None
    for i, line in enumerate(lines):
        if m := FENCE_RE.match(line):
            run = m.group(1)
            if not fence:
                fence = run
            elif run[0] == fence[0] and len(run) >= len(fence) and not line.strip()[len(run):]:
                fence = ""
            continue
        if fence:
            continue
        if start is None:
            if re.fullmatch(rf"{re.escape(heading)}[ \t]*", line):
                start = i + 1
        elif re.match(r"#{1,2} ", line):
            return "\n".join(lines[start:i])
    return None if start is None else "\n".join(lines[start:])


def bullet_names(body: str) -> list[str]:
    return [m.group(1) for line in body.splitlines() if (m := BULLET_RE.match(line))]


def convention_names() -> tuple[list[str], int | None]:
    """(convention names, whole rule-catalog size or None).

    While CLAUDE.md has a § Prevention Conventions heading, its bullets are the
    conventions. After the move to the overlay's § Rule catalog, the catalog
    also holds the former § Testing Patterns entries, so a like-for-like count
    is: the catalog entries that were Prevention Conventions bullets just
    before the move, plus every entry added to the catalog after it. The move
    commit is the first overlay commit containing the catalog heading.
    Raises when no source parses, so a layout change cannot yield a silent
    small count, and when a Prevention bullet did not reach the catalog by the
    same name at the move. Known limit: an entry renamed after the move reads
    as a new rule, so a renamed former Testing Patterns entry would count. At
    each refresh, check first that no catalog entry was renamed since
    2026-10-31 (none had been by 2026-11-17).
    """
    prevention = section((GDP / "CLAUDE.md").read_text(), PREVENTION_HEADING)
    if prevention is not None:
        return bullet_names(prevention), None
    overlay = GDP / CATALOG_FILE
    catalog_body = section(overlay.read_text(), CATALOG_HEADING) if overlay.is_file() else None
    if catalog_body is None:
        raise SystemExit(f"no {PREVENTION_HEADING!r} in CLAUDE.md and no "
                         f"{CATALOG_HEADING!r} in {CATALOG_FILE}: cannot count conventions")
    catalog = bullet_names(catalog_body)
    shas = git("log", "--reverse", "--format=%H", "-S", CATALOG_HEADING,
               "--", CATALOG_FILE).split()
    if not shas:
        raise SystemExit(f"{CATALOG_FILE} history never added {CATALOG_HEADING!r}")
    move = shas[0]
    try:
        before = section(git("show", f"{move}^:CLAUDE.md"), PREVENTION_HEADING)
        at_move = section(git("show", f"{move}:{CATALOG_FILE}"), CATALOG_HEADING)
    except subprocess.CalledProcessError:
        before = at_move = None
    if before is None or at_move is None:
        raise SystemExit(f"cannot read both sides of the catalog move at {move[:12]}")
    was_prevention, present_at_move = set(bullet_names(before)), set(bullet_names(at_move))
    if lost := sorted(was_prevention - present_at_move):
        raise SystemExit(f"{len(lost)} Prevention Conventions bullet(s) are not in the catalog by "
                         f"the same name at {move[:12]}, so the count cannot be like-for-like: {lost}")
    names = [n for n in catalog if n in was_prevention or n not in present_at_move]
    if not names:
        raise SystemExit("rule catalog parsed but no convention matched")
    return names, len(catalog)


def first_appearances(names: list[str]) -> dict[str, str]:
    """Earliest date each name appears as ``**name**`` in CLAUDE.md or the overlay's history."""
    dates: dict[str, str] = {}
    for path in ("CLAUDE.md", CATALOG_FILE):
        commits = [
            line.split(" ", 1)
            for line in git("log", "--reverse", "--format=%H %as", "--", path).splitlines()
        ]
        pending = {f"**{n}**": n for n in names}
        for sha, date in commits:
            if not pending:
                break
            try:
                blob = git("show", f"{sha}:{path}")
            except subprocess.CalledProcessError:
                continue
            for needle in [k for k in pending if k in blob]:
                name = pending.pop(needle)
                dates[name] = min(dates.get(name, date), date)
    return dates


# Vendored/generated paths excluded from the lines-changed denominator.
EXCLUDES = [
    ":(exclude,glob)**/node_modules/**", ":(exclude)node_modules",
    ":(exclude)google-cloud-sdk", ":(exclude,glob)**/package-lock.json",
    ":(exclude,glob)**/*.lock", ":(exclude)test-results", ":(exclude)logs",
    ":(exclude)data", ":(exclude)seed_data", ":(exclude)data_seed",
]


def lines_changed(since: str, until: str) -> tuple[int, int]:
    """(total effective lines changed, median raw lines per commit) for the window."""
    out = git("log", "--no-merges", f"--since={since} 00:00", f"--until={until} 00:00",
              "--numstat", "--format=", "--", ".", *EXCLUDES)
    total = sum(
        int(p[0]) + int(p[1])
        for line in out.splitlines()
        if len(p := line.split("\t")) == 3 and p[0] != "-"
    )
    raw = git("log", "--no-merges", f"--since={since} 00:00", f"--until={until} 00:00",
              "--shortstat", "--format=%H")
    sizes = []
    for line in raw.splitlines():
        if "changed" in line:
            n = 0
            for part in line.split(","):
                if "insertion" in part or "deletion" in part:
                    n += int(part.split()[0])
            sizes.append(n)
    sizes.sort()
    median = sizes[len(sizes) // 2] if sizes else 0
    return total, median


def monthly(rounds: list[dict]) -> list[dict]:
    """Aggregate by calendar month, normalized by commit activity in the window."""
    months: dict[str, dict] = {}
    for r in rounds:
        m = months.setdefault(
            r["date"][:7],
            {"month": r["date"][:7], "rounds": 0,
             "findings": 0, "critical": 0, "medium": 0, "low": 0},
        )
        m["rounds"] += 1
        for k in ("findings", "critical", "medium", "low"):
            m[k] += r[k]
    out = []
    for key in sorted(months):
        m = months[key]
        y, mo = int(key[:4]), int(key[5:7])
        until = f"{y + (mo == 12)}-{mo % 12 + 1:02d}-01"
        commits = int(git("rev-list", "--count",
                          f"--since={key}-01 00:00", f"--until={until} 00:00", "HEAD"))
        m["commits"] = commits
        eff, median = lines_changed(f"{key}-01", until)
        m["effective_lines_changed"] = eff
        m["median_lines_per_commit"] = median
        m["critical_per_100_commits"] = round(100 * m["critical"] / commits, 2)
        m["critical_per_10k_lines"] = round(10_000 * m["critical"] / eff, 2)
        m["findings_per_100_commits"] = round(100 * m["findings"] / commits, 1)
        m["critical_share_pct"] = round(100 * m["critical"] / m["findings"], 1)
        m["low_share_pct"] = round(100 * m["low"] / m["findings"], 1)
        out.append(m)
    return out


def main() -> int:
    rounds = merge_rounds(parse_rounds())
    names, catalog_count = convention_names()
    promoted = first_appearances(names)

    accretion = Counter(promoted.values())
    timeline = []
    total = 0
    for date in sorted(accretion):
        total += accretion[date]
        timeline.append({"date": date, "cumulative_conventions": total})

    result = {
        "source": "gdp-query-system review_tasks.md + review_tasks_archive.md + convention history "
                  "(CLAUDE.md, and " + CATALOG_FILE + " from the rule-catalog move)",
        "rounds": rounds,
        "monthly": monthly(rounds),
        "convention_count": len(names),
        "conventions_dated": len(promoted),
        "rule_catalog_count": catalog_count,
        "convention_accretion": timeline,
        "caveats": [
            "Reworded conventions get a later-than-true first-appearance date.",
            "Findings-per-round has no size denominator; the codebase grew throughout.",
            "Round type from section titles; untitled rounds classified 'other'.",
            "Late rounds file one task per call site (earlier rounds bundled), inflating "
            "late-period counts.",
            "Commit size (median_lines_per_commit) shrank ~5x from February to May, then "
            "grew roughly tenfold from July as squash-merged PRs (one commit per PR) rose from "
            "about 70% of commits (July) to 99% (September), so per-commit rates do not compare "
            "across that break — prefer critical_share_pct / low_share_pct (denominator-free) "
            "with critical_per_10k_lines as the activity-normalized check.",
            "A finding is any filed task row under a round heading, whatever its status (open, "
            "in progress, done, or dropped), so a round still being worked counts in full. A row "
            "belongs to the nearest level-2 heading above it: an undated 'Round N' continuation "
            "heading continues round N, and rows under any other heading (a Deferred block of "
            "re-listings, a follow-ups list) or above a file's first heading belong to no round.",
            "First month (2026-02) is the repo bootstrap; the last month is partial — "
            "anchor rate claims on interior full months.",
            "From 2026-10-31 the source keeps its conventions in a rule catalog, not "
            "CLAUDE.md § Prevention Conventions. convention_count keeps the old meaning "
            "(former Prevention Conventions plus rules added since); rule_catalog_count "
            "is the whole catalog, which also holds the former Testing Patterns entries.",
            "Not one reviewer throughout: Round 78 ingests a second vendor's (Codex) "
            "findings, Round 79 is a Claude + Codex union, and Rounds 81-83 were run by "
            "Codex.",
        ],
    }
    OUT.write_text(json.dumps(result, indent=2) + "\n")

    print(f"rounds: {len(rounds)}  findings: {sum(r['findings'] for r in rounds)}")
    print(f"conventions: {len(names)} current, {len(promoted)} dated in history")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
