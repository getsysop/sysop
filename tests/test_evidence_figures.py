"""The published evidence figures equal the dataset they are drawn from (Q-103, Phase 501).

`docs/analysis/gdp_review_metrics.json` is the mined review history behind the landing page's
§ II, the monograph's Fig. 7, README's opening and `docs/analysis/REPORT.md`. Every figure on
those pages was hand-maintained against it and nothing compared them, so the July 2026 figures
outlived the November refresh.

What this module checks, recomputed from the JSON at a named site: the stat band, both data
tables, the chart marks (bar heights, line points) and their labels and tooltips, the window's
end day, the counts in captions and prose, and the quantitative sentences in the prose that a
refresh would move. What it does not check: figures drawn from the source project's private
archive (path buckets, per-round notes, the comparison report's counts), which the JSON does not
carry; and stale text added beside a current phrase, because it asserts sites, not absence.

It asserts sites, not an absence, on purpose. Dated mentions of the July snapshot stay true where
they are dated (`docs/history.md`'s 2026-07-13 entry, the covered-class study's scope, REPORT's
older revision notes), so a ban on the old numbers would be wrong. Text is matched with runs of
whitespace collapsed, so a re-wrapped line is not a failure; each extraction counts its matches,
so a site that stops matching fails instead of passing on nothing.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "docs" / "analysis" / "gdp_review_metrics.json").read_text())
MONTHS = DATA["monthly"]
ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
FULL = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
        "October", "November", "December"]

ROUNDS = len(DATA["rounds"])
FINDINGS = sum(r["findings"] for r in DATA["rounds"])
CONVENTIONS = DATA["convention_count"]
FIRST = min(r["date"] for r in DATA["rounds"])
LAST = max(r["date"] for r in DATA["rounds"])
END_DAY = int(LAST[8:])

# The landing chart's scales (docs/index.html § II) and Fig. 7's (docs/workflow.html).
LANDING_BAR_PX = 142.7 / 21.4
LANDING_CONV_TOP, LANDING_CONV_BASE = 40, 180
FIG7_PX, FIG7_BASE = 3.2, 330


def _read(rel: str) -> str:
    return (ROOT / rel).read_text()


def _flat(rel: str) -> str:
    return re.sub(r"\s+", " ", _read(rel))


def _abbr(month: dict) -> str:
    return ABBR[int(month["month"][5:]) - 1]


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _cumulative(month: str) -> int:
    total = 0
    for point in DATA["convention_accretion"]:
        if point["date"][:7] <= month:
            total = point["cumulative_conventions"]
    return total


def _pct(month: dict, key: str) -> int:
    """Whole percent from the raw counts, half-up (the pages' convention for whole percents)."""
    return int(100 * month[key] / month["findings"] + 0.5)


def _one(pattern: str, text: str, where: str) -> re.Match:
    found = list(re.finditer(pattern, text, re.S))
    assert len(found) == 1, f"{where}: expected one match for {pattern!r}, found {len(found)}"
    return found[0]


def _landing_figure() -> str:
    return _one(r'<figure class="figure">(.*?)</figure>', _flat("docs/index.html"),
                "docs/index.html § II figure").group(1)


def _fig7() -> str:
    return _one(r'<svg[^>]*aria-label="Critical share of findings[^"]*">(.*?)</svg>',
                _flat("docs/workflow.html"), "docs/workflow.html Fig. 7").group(1)


def _phrases_once(rel: str, phrases: list[str]) -> list[str]:
    text = _flat(rel)
    return [f"{rel}: {p!r} occurs {text.count(p)} times" for p in phrases if text.count(p) != 1]


def test_the_dataset_is_not_empty():
    assert len(MONTHS) >= 2 and ROUNDS > 0 and FINDINGS > 0 and CONVENTIONS > 0
    assert sum(m["findings"] for m in MONTHS) == FINDINGS


# ---- docs/index.html ----

def test_the_stat_band_reads_the_dataset():
    page = _flat("docs/index.html")
    for label, want in (("Review rounds", ROUNDS), ("Findings mined", FINDINGS),
                        ("Promoted conventions", CONVENTIONS)):
        got = _one(rf'<div class="num">([\d,]+)</div> ?<div class="lbl">{label}</div>', page,
                   f"stat tile {label!r}").group(1)
        assert got == f"{want:,}", f"stat tile {label!r} reads {got}; the dataset gives {want:,}"


def test_the_data_table_has_one_row_per_month_and_each_row_matches():
    table = _one(r'<details class="data">.*?<tbody>(.*?)</tbody>', _flat("docs/index.html"),
                 "docs/index.html data table").group(1)
    rows = re.findall(r"<tr><td>([^<]*)</td><td>(\d+)</td><td>([\d,]+)</td><td>([\d.]+)%</td></tr>", table)
    assert len(rows) == len(MONTHS) == len(re.findall(r"<tr\b", table)), (len(rows), len(MONTHS))
    for (label, conv, findings, share), m in zip(rows, MONTHS):
        assert label.startswith(f"{_abbr(m)} {m['month'][:4]}"), (label, m["month"])
        assert int(conv) == _cumulative(m["month"]), (label, conv)
        assert findings == f"{m['findings']:,}", (label, findings)
        assert share == f"{m['critical_share_pct']:.1f}", (label, share)
    assert rows[-1][0].endswith(f"(to the {_ordinal(END_DAY)})"), rows[-1][0]


def test_the_convention_panel_follows_the_accretion():
    figure = _landing_figure()
    dots = re.findall(r'<circle class="fig-dot" cx="[\d.]+" cy="([\d.]+)" r="4.5"><title>([^<]*)</title></circle>',
                      figure)
    assert len(dots) == len(MONTHS), dots
    top = max(_cumulative(m["month"]) for m in MONTHS)
    scale = (LANDING_CONV_BASE - LANDING_CONV_TOP) / top
    for (cy, title), m in zip(dots, MONTHS):
        c = _cumulative(m["month"])
        assert f"{_abbr(m)} " in title and title.endswith(f"— {c} conventions"), title
        assert cy == f"{LANDING_CONV_BASE - c * scale:.1f}", (title, cy)
    assert f"{_abbr(MONTHS[-1])} {END_DAY} (partial month)" in dots[-1][1], dots[-1][1]
    line = _one(r'<polyline class="fig-conv-line" points="([^"]*)"/>', figure, "convention line").group(1)
    assert [p.split(",")[1] for p in line.split()] == [cy for cy, _ in dots], line
    values = re.findall(r'class="fig-val fig-convval"[^>]*>(\d+)</text>', figure)
    assert set(values) <= {str(_cumulative(m["month"])) for m in MONTHS} and str(top) in values, values


def test_the_share_panel_bars_and_labels_follow_the_months():
    figure = _landing_figure()
    bars = re.findall(r'<rect class="fig-bar" x="[\d.]+" y="[\d.]+" width="[\d.]+" height="([\d.]+)" rx="4">'
                      r'<title>(\w+) — ([\d.]+)%', figure)
    want = [(f"{m['critical_share_pct'] * LANDING_BAR_PX:.1f}", FULL[int(m["month"][5:]) - 1],
             f"{m['critical_share_pct']:.1f}") for m in MONTHS if m["critical"]]
    assert bars == want, (bars, want)
    assert figure.count('class="fig-bar"') == len(want)
    labels = re.findall(r'class="fig-val fig-critval"[^>]*>([\d.]+)%', figure)
    assert labels == [f"{m['critical_share_pct']:.1f}" for m in MONTHS], labels
    axis = re.findall(r'<text class="fig-axis" x="[\d.]+" y="440"[^>]*>(\w+)</text>', figure)
    assert axis == [_abbr(m) for m in MONTHS], axis
    assert f"Nov is partial, to the {_ordinal(END_DAY)}" in figure


def test_the_landing_prose_quotes_the_dataset():
    month_name = FULL[int(LAST[5:7]) - 1]
    assert not _phrases_once("docs/index.html", [
        f"ran {ROUNDS} review rounds between",
        f"— {ROUNDS} rounds, {FINDINGS:,} findings, February to {END_DAY} {month_name} 2026",
        f"ran {ROUNDS} review rounds and {FINDINGS:,} findings.",
    ])


# ---- docs/workflow.html ----

def test_fig7_marks_and_labels_follow_the_months():
    fig = _fig7()
    crit = re.findall(r'style="fill:var\(--accent-ink\)">([\d.]+)%', fig)
    assert crit == [f"{m['critical_share_pct']:.1f}" for m in MONTHS], crit
    low = re.findall(r'style="fill:var\(--steel\)(?:; text-anchor:(?:start|end))?">(\d+)%', fig)
    assert low == [str(_pct(m, "low")) for m in MONTHS], low
    heights = re.findall(r'<rect x="\d+" y="\d+" width="\d+" height="(\d+)" class="fill-accent"/>', fig)
    assert heights == [str(round(m["critical_share_pct"] * FIG7_PX)) for m in MONTHS
                       if round(m["critical_share_pct"] * FIG7_PX)], heights
    # The legend draws one marker of the same shape before the line; the data dots follow it.
    after_line = fig[fig.index("<polyline"):]
    dots = re.findall(r'<circle cx="\d+" cy="(\d+)" r="4" fill="var\(--steel\)"/>', after_line)
    assert dots == [str(round(FIG7_BASE - m["low_share_pct"] * FIG7_PX)) for m in MONTHS], dots
    months = re.findall(r'<text x="\d+" y="354" class="diag-caption">([^<]*)</text>', fig)
    assert [x.split()[0] for x in months] == [_abbr(m) for m in MONTHS], months


def test_the_monograph_quotes_the_dataset():
    month_name = FULL[int(LAST[5:7]) - 1]
    assert not _phrases_once("docs/workflow.html", [
        f"{ROUNDS} review rounds and {FINDINGS:,} findings from the upstream",
        f"archive ({ROUNDS} rounds, {FINDINGS:,} findings, to {END_DAY} {month_name} 2026)",
        f"convention history ({CONVENTIONS} entries, all dated)",
    ])


# ---- README.md ----

def test_the_readme_quotes_the_dataset():
    assert not _phrases_once("README.md", [
        f"whose {ROUNDS} review rounds and {FINDINGS:,} findings had, by {LAST[:7]}, promoted "
        f"{CONVENTIONS} conventions",
        f"The {ROUNDS} / {FINDINGS:,} / {CONVENTIONS} figures above",
    ])


# ---- docs/analysis/REPORT.md ----

def test_the_report_source_line_quotes_the_dataset():
    sources = [line for line in _read("docs/analysis/REPORT.md").splitlines() if line.startswith("**Source:**")]
    assert len(sources) == 1, sources
    assert f"({ROUNDS} rounds, {FINDINGS:,} findings, {FIRST} → {LAST})" in sources[0], sources[0]
    assert f"{CONVENTIONS} conventions, all dated" in sources[0], sources[0]


def test_the_report_monthly_table_matches_every_column():
    report = _read("docs/analysis/REPORT.md")
    rows = re.findall(r"^\| (\d{4}-\d{2})(?: [¹²³])? \| (.*) \|$", report, re.M)
    assert [r[0] for r in rows] == [m["month"] for m in MONTHS], [r[0] for r in rows]
    for (month, rest), m in zip(rows, MONTHS):
        want = [str(m["rounds"]), f"{m['commits']:,}", f"{m['effective_lines_changed']:,}",
                str(m["median_lines_per_commit"]), f"{m['findings']:,}", str(m["critical"]),
                f"{m['critical'] / m['commits'] * 100:.1f}",
                f"{m['critical'] / m['effective_lines_changed'] * 1e4:.1f}",
                f"{m['critical_share_pct']:.1f}%", f"{_pct(m, 'low')}%"]
        assert [c.strip() for c in rest.split("|")] == want, (month, rest, want)


# ---- figures inside prose ----
#
# The sentences below carry a dataset figure in running text. A whole-page ban cannot tell a
# current figure from a dated one, so each sentence is named here with its figures computed from
# the JSON. Reword one of these sentences and this table changes with it; refresh the dataset and
# every one of them must be re-read, which is the point.

def _month(abbr: str) -> dict:
    found = [m for m in MONTHS if _abbr(m) == abbr]
    assert len(found) == 1, abbr
    return found[0]


def _round(number: int) -> dict:
    found = [r for r in DATA["rounds"] if r["round"] == number]
    assert len(found) == 1, number
    return found[0]


def _share(r: dict) -> str:
    return f"{100 * r['critical'] / r['findings']:.1f}"


def _prose_phrases() -> dict[str, list[str]]:
    feb, mar, apr, may, jun, jul, aug, sep, oct_, nov = (
        _month(a) for a in ("Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"))
    r70, r76, r78, r79, r80, r84 = (_round(n) for n in (70, 76, 78, 79, 80, 84))
    c = {k: _pct(m, "critical") for k, m in
         (("feb", feb), ("apr", apr), ("may", may), ("jun", jun), ("jul", jul), ("aug", aug))}
    one = {k: f"{m['critical_share_pct']:.1f}" for k, m in
           (("may", may), ("jun", jun), ("jul", jul), ("aug", aug), ("sep", sep), ("oct", oct_), ("nov", nov))}
    low = {k: _pct(m, "low") for k, m in (("feb", feb), ("jun", jun), ("aug", aug), ("nov", nov))}
    rounds = sorted(DATA["rounds"], key=lambda r: r["round"])
    quarter = len(rounds) // 4
    q1 = sum(r["findings"] for r in rounds[:quarter]) / quarter
    q4_rows = rounds[3 * quarter:]
    q4 = sum(r["findings"] for r in q4_rows) / len(q4_rows)
    summer = [r["findings"] for r in DATA["rounds"] if r["date"][:7] in (jun["month"], jul["month"])]

    def line(m):
        return m["critical"] / m["effective_lines_changed"] * 1e4

    nov_rounds = sum(1 for r in DATA["rounds"] if r["date"][:7] == nov["month"])
    return {
        "docs/index.html": [
            f"climbed from zero to {_cumulative(may['month'])} by May and {CONVENTIONS} by October",
            f"to {_cumulative(may['month'])} by May, hold there through June, and reach {CONVENTIONS} by October",
            f"30 of its {r76['critical']} criticals",
            f"so their {one['oct']}% and {one['nov']}% are not compared",
            f"June and July are {jun['findings']} and {jul['findings']} findings.",
            f"({sep['findings']}, {oct_['findings']} and {nov['findings']} findings)",
            f"against the {min(summer)}–{max(summer)} a single round filed in June and July",
            f"Round 76, with its security leg and carry-over, holds {r76['findings']})",
            f"fall from {c['feb']}% in February to {c['apr']}% in April, rise to {c['may']}% in May",
            f"read {c['jun']}% and {c['jul']}% in June and July, rise to {c['aug']}% in August",
            f"read {one['sep']}%, {one['oct']}% and {one['nov']}% from September to mid-November",
        ],
        "docs/workflow.html": [
            f"findings fell from {c['feb']}% in February to {c['apr']}% in April",
            f"to {c['may']}% in May, when",
            f"{c['jun']}% in June and {c['jul']}% in July; {c['aug']}% in August, when",
            f"30 of that round's {r76['critical']} criticals",
            f"{one['sep']}% in September, after a refute-by-default verifier",
            f"and {one['oct']}% and {one['nov']}% in October and partial November",
            f"{low['feb']}% in February, a {low['jun']}% peak in June, {low['aug']}% in August, "
            f"{low['nov']}% in partial November",
            f"June and July were thin — {jun['findings']} and {jul['findings']} findings",
            f"against the {min(summer)}–{max(summer)} a single round filed in June and July",
            f"Round 76, with its security leg and carry-over, holds {r76['findings']})",
            f"fell roughly {round(line(mar) / line(may))}× from the March peak to May",
            f">{r70['critical']} criticals are promoted conventions amplified",
            f"rises to {c['aug']} percent in August",
            f"reads {one['sep']}, {one['oct']} and {one['nov']} percent from September to partial November",
        ],
        "docs/analysis/REPORT.md": [
            f"Q1 averaged {q1:.1f}",
            f"Q4 averaged {q4:.1f}",
            f"**{feb['critical_share_pct']:.1f}% (Feb) to {apr['critical_share_pct']:.1f}% (Apr)** — the last full month",
            f"({line(mar):.1f}) to May ({line(may):.1f})",
            f"**{one['may']}% in May**",
            f"{one['jun']}% in June and {one['jul']}% in July",
            f"**{one['aug']}% in August**",
            f"{one['sep']}% in September (after a refute-by-default severity check",
            f"and {one['oct']}% and {one['nov']}% in October and partial November",
            f"August's {aug['critical']} criticals come from two rounds",
            f"**Round 76 (2026-08-02), {r76['critical']} of {r76['findings']} ({_share(r76)}%)**",
            f"**Round 78 (2026-08-05), {r78['critical']} of {r78['findings']} ({_share(r78)}%)**",
            f"30 of Round 76's {r76['critical']} criticals",
            f"Round 76 (August) {_share(r76)}%",
            f"Round 80 (October) {r80['critical']} of {r80['findings']} ({_share(r80)}%) and Round 84 "
            f"(November) {r84['critical']} of {r84['findings']} ({_share(r84)}%)",
            f"after which {r79['critical']} criticals remained",
            f"{CONVENTIONS} conventions as of {LAST}",
            f"The catalog holds {DATA['rule_catalog_count']} entries",
            f"² Partial month — November to {LAST}, "
            f"{['no', 'one', 'two', 'three', 'four', 'five', 'six'][nov_rounds]} rounds",
        ],
    }


def test_the_prose_figures_follow_the_dataset():
    problems = []
    for rel, phrases in _prose_phrases().items():
        problems += _phrases_once(rel, phrases)
    assert not problems, "\n".join(problems)


# ---- the footnote marks, the line, the frame ----
#
# Three months carry a footnote mark on every surface that shows them: May (*), August (†) and
# September (‡). The marks are editorial, not data, so they are named here; each must sit on its
# month's label and nowhere else, and each must have its footnote.

MARKS = {"2026-05": "*", "2026-08": "†", "2026-09": "‡"}


def test_each_mark_sits_on_its_month_and_has_its_footnote():
    landing = re.findall(r'class="fig-val fig-critval"[^>]*>[\d.]+%([*†‡]?)</text>', _landing_figure())
    fig7 = re.findall(r'style="fill:var\(--accent-ink\)">[\d.]+%(?: ([*†‡]))?</text>', _fig7())
    want = [MARKS.get(m["month"], "") for m in MONTHS]
    assert landing == want, landing
    assert fig7 == want, fig7
    for mark in set(MARKS.values()):
        assert re.search(rf'class="fig-axis"[^>]*>[^<]*{re.escape(mark)} \w', _landing_figure()), mark
        assert re.search(rf'class="diag-caption italic">{re.escape(mark)} ', _fig7()), mark
    table = _one(r'<details class="data">.*?<tbody>(.*?)</tbody>', _flat("docs/index.html"), "table").group(1)
    labels = re.findall(r"<tr><td>([^<]*)</td>", table)
    assert [lab.endswith(" ‡") for lab in labels] == [MARKS.get(m["month"]) == "‡" for m in MONTHS], labels
    rows = re.findall(r"^\| (\d{4}-\d{2})( [¹²³])? \|", _read("docs/analysis/REPORT.md"), re.M)
    sup = {m: s.strip() for m, s in rows}
    assert sup.get("2026-09") == "³" and sup.get(MONTHS[0]["month"]) == "¹" and sup.get(MONTHS[-1]["month"]) == "²", sup
    assert "\n³ " in _read("docs/analysis/REPORT.md")


def test_the_lines_pass_through_their_dots():
    fig = _fig7()
    after_line = fig[fig.index("<polyline"):]
    points = _one(r'<polyline points="([^"]*)"', fig, "Fig. 7 line").group(1).split()
    dots = re.findall(r'<circle cx="(\d+)" cy="(\d+)" r="4" fill="var\(--steel\)"/>', after_line)
    assert points == [f"{x},{y}" for x, y in dots], (points, dots)
    figure = _landing_figure()
    line = _one(r'<polyline class="fig-conv-line" points="([^"]*)"/>', figure, "convention line").group(1).split()
    cdots = re.findall(r'<circle class="fig-dot" cx="([\d.]+)" cy="([\d.]+)"', figure)
    assert line == [f"{x},{y}" for x, y in cdots], (line, cdots)


def test_the_frames_hold_their_text():
    for rel, pattern, body in (("docs/index.html", r'<figure class="figure"> ?<svg viewBox="0 0 (\d+) (\d+)"', _landing_figure()),
                               ("docs/workflow.html", r'<svg viewBox="0 0 (\d+) (\d+)"[^>]*aria-label="Critical share', None)):
        width, height = map(int, _one(pattern, _flat(rel), f"{rel} viewBox").groups())
        text = body if body is not None else _fig7()
        ys = [float(y) for y in re.findall(r'<text[^>]* y="([\d.]+)"', text)]
        assert ys and max(ys) + 6 <= height, (rel, max(ys), height)


def test_the_tooltips_and_panel_values_are_exact():
    figure = _landing_figure()
    last = re.findall(r'<title>(\w+) — [\d.]+%([^<]*)</title></rect>', figure)[-1]
    assert last[0] == FULL[int(MONTHS[-1]["month"][5:]) - 1] and f"to the {_ordinal(END_DAY)})" in last[1], last
    conv = [_cumulative(m["month"]) for m in MONTHS]
    may = next(i for i, m in enumerate(MONTHS) if m["month"].endswith("-05"))
    values = re.findall(r'class="fig-val fig-convval"[^>]*>(\d+)</text>', figure)
    assert values == [str(conv[0]), str(conv[1]), str(conv[may]), str(max(conv))], values
