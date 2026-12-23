"""A flat `## Pre-merge verification` list is run, not skipped, by every reader.

WORKFLOW.md § 6.1 keeps the flat-list form valid beside the `### Always` /
`### Ratchet` split. `/review-close` read a flat list as `### Always`, but the
two executors (`/claim-task` Step 7e item 5, `/auto-build` Step 7c item 4b)
said "if both subsections are absent, skip", so on a consumer with a flat list
nothing verified the branch in its own worktree (wade-cms/sysop#1088; the live
consumer's section is a flat list). These tests pin the rule in each reader and
the absence of the subsection-keyed skip.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from _prose_guard_helpers import flat as _flat
from skill_runner_text import text_of

REPO = Path(__file__).resolve().parent.parent

EXECUTORS = {
    "claim-task": REPO / "core/skills/claim-task/SKILL.md",
    "auto-build": REPO / "core/skills/auto-build/SKILL.md",
}


def _item(text: str, opener: str) -> str:
    """The executor item that starts with `opener`, up to the next numbered item."""
    start = text.index(opener)
    nxt = re.compile(r"\n\s*\d+[a-z]?(?:-[a-z]+)?\. \*\*").search(text, start + len(opener))
    return text[start: nxt.start() if nxt else len(text)]


OPENERS = {
    "claim-task": "5. **Run the consumer's pre-merge verification gates.**",
    "auto-build": "4b. **Run the consumer's pre-merge verification gates.**",
}


@pytest.mark.parametrize("name", sorted(EXECUTORS))
def test_executor_runs_a_flat_list_as_always(name):
    item = _flat(_item(EXECUTORS[name].read_text(encoding="utf-8"), OPENERS[name]))
    assert re.search(r"a section with neither(?: subsection)? is a flat list", item, re.I), item
    assert "run every bullet under it as the `### Always` list" in item, item


@pytest.mark.parametrize("name", sorted(EXECUTORS))
def test_executor_skips_only_on_a_missing_section(name):
    item = _flat(_item(EXECUTORS[name].read_text(encoding="utf-8"), OPENERS[name]))
    # The defect: a skip keyed on the subsections, which a flat list also lacks.
    assert not re.search(r"both (?:subsections )?are absent", item, re.I), item
    assert re.search(
        r"If (?:the section is absent|the consumer ships no `## Pre-merge verification` section), skip",
        item,
    ), item
    # No other sentence may skip on the subsections: a correct skip beside a second one
    # keyed on "neither"/"both"/"subsection" would restore the defect and pass the above.
    for sentence in re.split(r"(?<=[.;])\s", item):
        if re.search(r"\bskip\b", sentence, re.I):
            assert not re.search(r"\bneither\b|\bboth\b|subsection", sentence, re.I), sentence


def test_review_close_keeps_its_flat_list_rule():
    text = _flat(text_of(REPO / "core/skills/review-close/SKILL.md"))
    assert (
        "If neither sub-heading exists, treat all bullets under `## Pre-merge verification` "
        "as the `### Always` list" in text
    )
