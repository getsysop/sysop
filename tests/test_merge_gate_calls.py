"""Phase 563 (`Q-826` (a) and (b), and the failed-check ruling of 2026-12-23): Step 4d's merge.

Commands 4, 4b, 5 and 6 were one fenced block with command 4b's stop stated after it, so a runner
that sent the block as one call had merged before it could read the count. Command 4 named no
timeout, and any count of 1 or more read as "command 4 already waited". And an attended close
merged over a failed check GitHub does not require, which the unattended land refuses.

What is executable is executed: the listing's `jq` program runs over canned checks in every
bucket `gh` has, and "passed" is held to `close_run.py`'s `CHECK_PASSED`. What is not is pinned:
which commands share a call and the routes in order, here; the text whole, as `review-close 4d
gate` and its neighbours in `test_fix_in_branch_tier.py`.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_phase360_close_paths import _run_jq  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
STEP = REPO / "core/skills/review-close/steps/4d-pr.md"
SCRIPTS = REPO / "core/companion/scripts"

WAIT = 'gh pr checks "<PR>" --watch'
COUNT = 'gh pr view "<PR>" --json statusCheckRollup'
LIST = 'gh pr checks "<PR>" --json name,bucket,link --jq \'"'
MERGEABLE = 'gh pr view "<PR>" --json state,mergeStateStatus'
MERGE = 'gh pr merge "<PR>" --squash --delete-branch'
VERDICT = 'gh pr view "<PR>" --json state,mergedAt'


def _step2() -> str:
    text = STEP.read_text(encoding="utf-8")
    return text[text.index("**Step 2 — wait for checks"):text.index("##### 4d-1.")]


def _blocks() -> list[list[str]]:
    """The live command lines of each top-level bash fence in Step 2, in order."""
    return [[ln for ln in body.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
            for body in re.findall(r"^```bash\n(.*?)^```$", _step2(), re.M | re.S)]


def _block_of(command: str) -> int:
    hits = [i for i, b in enumerate(_blocks()) for ln in b if ln.startswith(command)]
    assert len(hits) == 1, f"{command!r} is a live line {len(hits)} times"
    return hits[0]


def test_the_wait_the_gate_the_merge_and_the_verdict_are_separate_calls_in_order():
    at = [_block_of(c) for c in (WAIT, COUNT, MERGE, VERDICT)]
    assert at == sorted(set(at)), f"two of them share a block, or the order moved: {at}"


def test_the_merge_and_the_wait_each_have_a_call_to_themselves():
    blocks = _blocks()
    for command in (WAIT, MERGE, VERDICT):
        assert len(blocks[_block_of(command)]) == 1, blocks[_block_of(command)]


def test_the_gates_three_reads_are_one_call_that_writes_nothing():
    block = _blocks()[_block_of(COUNT)]
    assert [_block_of(c) for c in (LIST, MERGEABLE)] == [_block_of(COUNT)] * 2
    assert len(block) == 3 and block[0].startswith(COUNT), block


def test_the_wait_has_a_timeout_and_does_not_leave_at_the_first_failure():
    """`--fail-fast` ends the wait with checks pending, and a second wait would return at once."""
    wait = _blocks()[_block_of(WAIT)][0]
    # Whole: `--fail-fast` leaves early, `--required` waits for some checks only, and the tail
    # names the next command.
    assert wait == ('gh pr checks "<PR>" --watch || echo "checks reported non-zero — not the '
                    'verdict; continue to command 4b"')
    assert "stop that task** before you go on" in _step2()
    assert "**Pass `timeout: 600000` to command 4's Bash call (10 min)**" in _step2()


def test_the_runner_is_told_to_read_a_block_before_it_sends_the_next():
    assert "one block per call: read what a block printed before you send the next." in _step2()


def test_an_attended_land_asks_for_a_new_review_only_when_something_needs_a_fix():
    land = (STEP.parent / "request-review-land.md").read_text(encoding="utf-8")
    item = land[land.index("2. **Merge, with Step 4d's Step 2 commands**"):]
    item = item[:item.index("\n")]
    assert "command 4, then command 4b, routed as its note says, then command 5 as" in item
    assert item.endswith("Any other stop at command 4b leaves nothing to fix and no review to ask for: "
                         "report it, and run `--land` again later.")


def _listing() -> str:
    line = _blocks()[_block_of(COUNT)][1]
    m = re.fullmatch(r"gh pr checks \"<PR>\" --json name,bucket,link --jq '([^']*)'", line)
    assert m, line
    return m.group(1)


def _check(name: str, bucket: str) -> dict:
    return {"name": name, "bucket": bucket, "link": f"https://x/{name}"}


@pytest.mark.parametrize("buckets,want", [
    (["pass", "pass"], ["2 of 2 passed"]),
    (["pass", "skipping"], ["2 of 2 passed"]),
    (["pass", "pending"], ["1 of 2 passed", "pending\tc1\thttps://x/c1"]),
    (["fail", "pass"], ["1 of 2 passed", "fail\tc0\thttps://x/c0"]),
    # `gh pr checks` exits 0 on a cancelled check, so only the bucket shows it.
    (["pass", "cancel"], ["1 of 2 passed", "cancel\tc1\thttps://x/c1"]),
    (["fail", "pending", "pass"],
     ["1 of 3 passed", "fail\tc0\thttps://x/c0", "pending\tc1\thttps://x/c1"]),
    # `gh` errors on a PR with no checks; an empty list must still not read as all passed.
    ([], ["0 of 0 passed"]),
    # A bucket `gh` does not have today is listed, never counted as passed, and has a route.
    (["pass", "novel"], ["1 of 2 passed", "novel\tc1\thttps://x/c1"]),
])
def test_the_listing_counts_the_passed_and_names_every_other(buckets, want):
    checks = [_check(f"c{i}", b) for i, b in enumerate(buckets)]
    assert _run_jq(_listing(), checks).splitlines() == want


#: `gh` 2.102.0, `pkg/cmd/pr/checks/aggregate.go`: every state it does not name is `pending`.
GH_BUCKET = {"SUCCESS": "pass", "SKIPPED": "skipping", "NEUTRAL": "skipping", "ERROR": "fail",
             "FAILURE": "fail", "TIMED_OUT": "fail", "ACTION_REQUIRED": "fail",
             "CANCELLED": "cancel", "STALE": "pending", "STARTUP_FAILURE": "pending"}


def test_passed_means_what_the_unattended_land_means_by_it():
    sys.path.insert(0, str(SCRIPTS))
    import close_run
    listed = {s for s, b in GH_BUCKET.items()
              if _run_jq(_listing(), [_check("c", b)]).splitlines() == ["1 of 1 passed"]}
    assert listed == set(close_run.CHECK_PASSED)


ROUTES = [
    "> - **`state` is `MERGED` or `CLOSED`**",
    "> - **the count is `0`**",
    "> - **A read errors, or the count is 1 or more and no `<N> of <M> passed` line printed (or `0 of 0`), or a line starts with a word other than `pending`, `fail` or `cancel`**",
    "> - **Any `pending` line**",
    "> - **A `fail` or `cancel` line, and `mergeStateStatus` is `BLOCKED`, `BEHIND`, `DIRTY` or `DRAFT`**",
    "> - **A `fail` or `cancel` line, and any other `mergeStateStatus`**",
    "> - **No such line: `<N> of <N> passed`**",
]


def test_the_routes_are_read_in_order_and_only_the_last_merges_unasked():
    """Pending outranks a failure: an ask with checks still running would offer a merge over them."""
    note = _step2()
    note = note[note.index("> **Command 4b is a gate"):note.index("> **Why this reads")]
    assert "take the first of these that fits" in note
    bullets = [ln for ln in note.splitlines() if ln.startswith("> - ")]
    assert len(bullets) == len(ROUTES)
    for bullet, start in zip(bullets, ROUTES):
        assert bullet.startswith(start), bullet[:120]
    assert [("Run command 5." in b) for b in bullets] == [False] * 6 + [True]
    settled, zero, unread, pending, refused, failed, _ = bullets
    assert "On `MERGED`, skip command 5 and run command 6." in settled
    assert "a `gh` older than 2.50" in unread
    assert "resume at command 4 when they have finished" in pending
    assert "**STOP. Do not run command 5.**" in zero
    assert "Same answer: stop." in unread
    assert "**Do this once.**" in pending and "**STOP. Do not run command 5**, whatever else printed" in pending
    assert "Do not run command 5: go to 4d-1." in refused
    assert "`Stop: leave the PR open` (Recommended), or `Merge anyway`" in failed
    assert "**Under `--headless`, ask nothing: go to 4d-1.**" in failed

