#!/usr/bin/env python3
"""close_arms.py — the trigger receipt behind `/review-close`'s step files (`Q-409` P2).

Some of `/review-close`'s text lives in step files under the skill's `steps/` directory
instead of `SKILL.md`, and the runner reads one only when its arm fires. A `Read` leaves
nothing a later step can check, so a command decides each trigger and records that the arm
became due, and each arm's first command records its load with a digest of the arm file the
runner was handed, checked against that file. Step 8's `check` then names every arm that was
due and never loaded. The skill text is the contract: each step says what the output and
each exit mean.

The receipt is `sysop/runtime/close-arms/<close-id>.tsv` in the MAIN checkout (resolved
through git-common-dir, like the other runtime readers, so every linked worktree finds the
same one). It is append-only, one tab-separated record per line, and a line of any other
shape makes the receipt unreadable:

    begin     <utc>
    policy    <direct|pr>  <source>
    required  <arm-id>     <utc>
    loaded    <arm-id>     <digest>  <utc>
    checked   <utc>        <ok | missing N>
    reviewed  <branch>     <sha>     <utc>
    codex     <mode>       <utc>
    codex-source  <selector at begin>

A `reviewed` record is the commit a branch's review read, for Step 4a's `tip`. Branch names
cannot hold a tab or a newline (`git check-ref-format`), so they fit a field.

Subcommands (each prints one line per fact):

    begin <flags> scripts=<digest> <arm-id>...
        Before the flag sections and Step 1, from the main checkout's top level. `<flags>` is
        one argument: the invocation's flags, each with its value, space-separated, or empty.
        `scripts=<digest>` is the stamp of the scripts the skill shipped with, and must be
        `SCRIPTS_DIGEST`. The arm ids are every arm the skill's `SKILL.md` marks. Prints `CLOSE: <close-id>`,
        then `ARM: prepare-resume` when the flags hold `--prepare` or `--resume`,
        `ARM: request-review-land` when they hold `--request-review` or `--land`, and
        `ARM: 4d-pr` as well under `--land`, which runs Step 4d's `pr` commands without
        reaching Step 4d; each is recorded `required`. With none of those, `ARM: none`.
        Then one `KEPT: <path>` line per script the main checkout's `.claude/sysop.lock`
        lists under `kept_behind_upstream`: an update kept the consumer's edited copy while
        upstream's copy differs from the one the edit was based on, so the copy may not take
        what this skill passes it.
        Under `--land` it also records the `pr` policy it has just read, since a land runs no
        Step 4-pre and its Step 6 runs `arm`.
        Exit 2, creating nothing: a flag it does not know, a flag without its value or given
        twice, a combination the skill does not run (`FLAG_SETS`), `--request-review`,
        `--land` or `--agent` under a merge policy other than `pr`, a missing or different
        `scripts=` stamp or arms that are not the ones this script
        knows (the skill and `sysop/scripts/` are from different versions), or a merge policy
        `policy` would refuse. Each stops the close before any step that changes a worktree.
        Also removes receipts
        older than 30 days that have nothing left to report: a Step 8 checked them, or they
        hold no arm required and never loaded. An unchecked receipt with an unloaded arm, or
        one that cannot be read, stays until a human deletes it.
    policy <close-id>
        Step 4-pre. Reads `## Merge policy` from the `CLAUDE.md` at the top level of the
        checkout it runs in, records it, and prints `POLICY: <direct|pr>` and `SOURCE: <why>`.
        Under `pr` it then records `required 4-pre-pr` and prints `ARM: 4-pre-pr`, Step
        4-pre's two `pr` shapes; under `direct`, `ARM: none`. Step 4d's `arm` refuses a close
        whose policy was never recorded, so this trigger runs on every close that runs Step 4d's
        `arm`. A `--land` invocation runs neither, and applies none of the arm's rules; its
        policy is recorded by `begin`.
        The read: fenced lines skipped (a fence closes on a bare marker of its character at
        least as long, indented at most three columns past its opener, and a backtick run with
        a backtick after it opens none; a leading byte-order mark dropped); the first non-blank
        line after the heading, which must be one word (split on spaces and tabs, backticks and
        emphasis marks dropped, lower-cased); `direct` when the file or the section is absent,
        or the section is empty (that line is a level-1 or level-2 heading, or there is none).
        It refuses a word other than `direct` or `pr`, a line of more than one word, a deeper
        heading as that line, or one whose text is empty, `direct` or `pr` (`## pr`), and any other heading that starts with the words, whatever marks
        or separators surround them, numbered, in a quote or list item, or behind a character
        a Markdown reader does not show (`## Merge policy: pr`, `### Merge Policy`,
        `## Merge policy — pr`, `## Merge-policy`, `## **Merge policy**`, a setext
        `Merge policy` above a line of `-` or `=`, and an unrelated `### Merge policy history`,
        which the message says to rename).
        A fence reader can pair fences wrongly, so the answer must also be unambiguous: every
        line shaped like those headings is read again with fences ignored, each giving the
        word under it the same way (fence-marker lines skipped; a heading other than exactly
        `## Merge policy` gives none). It answers only when those words are one word and the
        fenced read gives it too, or cannot decide (a fence that never closes over the
        section); otherwise it refuses, naming the lines, and says to keep one section outside
        any code block, or above the file's first one. A `## Merge policy` inside a code block
        is an example, so a file whose only one is fenced refuses unless it says `direct`.
        Exit 2, recording nothing: any refusal. A close must not push `main` on a guess.
    read-policy <dir>
        The same read of `<dir>/CLAUDE.md`, recording nothing: prints the policy, or exits 2
        with the refusal. `close_batch.sh` reads the policy through it, so there is one reader.
    arm <close-id> <step>
        Where the arms a step runs follow from a recorded fact: the latest recorded policy.
        Step `4d`: under `direct` it records `required 4d-direct` and prints `ARM: 4d-direct`;
        under `pr`, `required 4d-pr` and `ARM: 4d-pr`. Step `6`, run when Step 6 runs (so a
        close that stops before Step 6 records nothing): under `direct`, `6-direct`; under
        `pr`, `6-pr-gate` then `6-pr-cleanup`, each recorded and printed. Exit 2: no policy
        recorded.
    conflicts <close-id>
        Step 4a item 4, at each stop of a merge or rebase. Prints
        `CONFLICTED: <path>` per path git left unmerged (`CONFLICTED: none` for none). When
        one is a Sysop-written shared append file (`tasks/index.yml`, `review_tasks.md`, or any
        `.md` under `tasks/`, the task bodies among them) it records
        `required 4a-append` and prints `ARM: 4a-append`; otherwise `ARM: none`. Exit 2: git
        could not list the unmerged paths.
    notes <close-id> <count>
        Step 4a-fix, after the merges: `<count>` is the number of notes Step 2b collected,
        one per bullet under a `NOTES:` block (`NOTES: none` is 0). Above 0 it records `required 4a-fix` and prints `ARM: 4a-fix`; at 0 it
        prints `ARM: none`. Exit 2: the count is not a whole number.
    reviewed <close-id> <branch> [--own-commit | --expect <sha>]
        Step 2a step 1, before the branch's diff is read, and again whenever Step 2a re-runs for
        it. Records `refs/heads/<branch>`'s commit as the one this close reviews and prints
        `REVIEWED: <branch> <sha>`. The latest record for a branch is the one `tip` compares.
        A resume records the prepare's commits with `close_run.py reviewed` instead.
        `--own-commit`: after Step 2a step 3a commits ignored files to the branch, or Step 2b's
        `2b-fix` arm commits its fix. Records the
        new commit only when its only parent is the commit recorded last, so neither a commit
        someone else made beneath it nor a merge is taken in; otherwise prints `NOT RECORDED: <branch> …` and exits 1,
        recording nothing, and Step 4a's `tip` shows the commits.
        `--expect <sha>`: records only when the branch is still at `<sha>`, the full commit its
        review read. A Codex close records the branch the checkout has checked out (its
        unpushed default-branch group, whose reviewers are pinned at `HEAD`) only with it.
        In a Codex close, the unpushed group's validated reviews must all name that commit.
        A moved tip, missing review or mixed set resets the group for a fresh pass (exit 2).
        An invalid branch or a checked-out Codex branch without `--expect` also exits 2.
    tip <close-id> <branch> [--peek]
        Step 4a item 1, before a branch is merged. When the
        branch is still at the latest commit `reviewed` recorded for it, prints
        `TIP: <branch> <sha>` and `ARM: none`. Otherwise it records `required 4a-moved` and
        prints one of `MOVED: <branch> …` (the reviewed commit is in the branch's history:
        the commits added since follow, newest first), `REWRITTEN: <branch> …` (it is not:
        the reviewed commits no longer on it follow, marked `<`, then the new ones, marked `>`,
        each side capped on its own), or `UNRECORDED: <branch> …` (no commit was recorded for
        it in this close), then `ARM: 4a-moved`. `--peek`, the `pr` arm's reuse probe: the
        first line alone, recording nothing; Step 4a's own `tip` makes the arm due. Exit 2, recording nothing: the
        branch is empty, a placeholder or not a local branch, or git could not compare.
    exited <close-id> <arm-id> <code>
        Where an arm's trigger is a command's exit code, run after that command with the code
        written out. Today nine steps' sixteen arms (`EXIT_ARMS`): Step 1b's tracked-file
        check (`1b-dirty-primary`, on any non-zero exit of `git_check.py tracked-clean`); Step 2a's ignored-file
        check (`2a-ignored-refs`, on any non-zero exit, and the resume, with a literal `1`,
        when a Step 2a step 3a question is recorded); Step 2b's conventions
        measure (`2b-no-conventions`, on a `TOTAL` of `0`), its map copy check (`2b-map`,
        on `convention_map.py check`'s exit 3, a declared program or the built-in cut, written out), its security gate (`2b-twin-spawn`, on
        `SPAWN`), its leak assertion (`2b-leak`, any of the five commands printing other
        than its clean line) and its blocked targets (`2b-fix`, when step 4 found a
        `VERDICT: BLOCKED` or a void verdict), each run with a literal `1`; Step
        3b's collect (`3b-collect-exit`) and its `git worktree remove` (`3b-rollback`); Step
        3c's smoke detection (`3c-signals`, on `SMOKE_REQUIRED`, and the resume when a Step 3c
        question is recorded), run with a literal `1`; Step 4a's published arm
        (`4a-published`, when `git_check.py published` exited 0), run with a literal `1`;
        Step 4a-post's failure arms
        (`4a-post-failure`, when a gate command failed or timed out), run with a
        literal `1`; its pre-scan (`4a-post-prescan`, when `run_checks.sh` exited non-zero
        or is absent), run with a literal `1`; Step 4b's batch set (`4b-batches`,
        when `review_index.py --list --merged` printed a row), run with a literal `1`; and
        Step 4c's `close_check.py` (`4c-check-exit`) and 1b's merge count (`4c-unmerged`, which
        the core runs with a literal `1` when `rev-list` printed anything but `0`). A code other than 0
        records `required <arm-id>` and prints `ARM: <arm-id>`; 0 prints `ARM: none`. Exit 2,
        recording nothing: an arm `EXIT_ARMS` does not hold, or a code that is not a whole
        number from 0 to 255.
    loaded <close-id> <arm-id> <digest> <skill-dir>
        An arm file's first command. Records the load when `<digest>` is the digest of
        `<skill-dir>/steps/<arm-id>.md`: the first 16 hex of the sha256 of its text with this
        line left out, and every line carrying a `<!-- sysop:role=... -->` marker, whose model
        and effort the install-time resolver rewrites to the consumer's mapping. Exit 2, recording nothing: the arm is unknown, the file is missing,
        or the digest is not that file's.
    check <close-id> [<skill-dir>]
        Step 8. Prints `ARMS: required <n>, loaded <n>` and one `ARM NOT LOADED: <arm-id>`
        per arm required and never loaded. With the skill's directory it also prints what
        the run paid: `CORE: <bytes>` (`SKILL.md`), `LOADED: <arm-id> <bytes>` per arm
        loaded, and `SHARED: <file> <bytes>` per shared file the core reads on every close
        that lands. Exit 1 when an arm is named: the receipt stays, recorded as checked.
        Exit 0: the receipt is removed, since Step 8 carries its lines.
    unchecked [--hours <h>]
        For `self_check.sh`: one `UNCHECKED: <close-id> <arm-id>` line per receipt older
        than <h> hours (default 24) that no `check` read and that holds a required arm no
        `loaded` matched, and one `UNREADABLE: <file> (<why>)` per receipt that cannot be
        read. Prints nothing when there is neither, or no receipt directory.

Exit 2 also covers a malformed close id, a missing receipt, and not being in a repository.
"""
import datetime
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

# The arms this script knows. `begin` refuses a skill that marks any other set.
ARMS = frozenset({"1b-dirty-primary", "2a-ignored-refs", "2b-fix", "2b-leak", "2b-map", "2b-no-conventions",
                  "2b-twin-spawn", "3b-collect-exit", "3b-rollback", "3c-signals", "4-pre-pr",
                  "4a-append", "4a-fix", "4a-moved", "4a-post-failure", "4a-post-prescan",
                  "4a-published", "4b-batches", "4c-check-exit", "4c-unmerged", "4d-direct", "4d-pr", "6-direct",
                  "6-pr-cleanup", "6-pr-gate", "prepare-resume", "request-review-land"})
# The digest of the scripts this file shipped with: every tracked file in Sysop's
# `core/companion/scripts/`, this line's value left out. The skill's `begin` line carries the
# same value as `scripts=<digest>`, so a skill and scripts from different Sysop commits meet
# here and stop, instead of a later step passing an old script text it does not read.
# `python3 tests/_scripts_stamp.py --write` refreshes both.
SCRIPTS_DIGEST = "285b1fd684ba529a"
# Step 4-pre's two `pr` shapes: `policy` records it due when it reads `pr`.
POLICY_ARM = "4-pre-pr"
# (step, recorded policy) -> the arms that step runs, in the order `arm` prints them.
ARM_FOR = {
    ("4d", "direct"): ("4d-direct",),
    ("4d", "pr"): ("4d-pr",),
    ("6", "direct"): ("6-direct",),
    ("6", "pr"): ("6-pr-gate", "6-pr-cleanup"),
}
# The flags `/review-close` takes. A value flag's next word is its value.
VALUE_FLAGS = {"--resume", "--land", "--agent"}
FLAGS = VALUE_FLAGS | {"--dry-run", "--prepare", "--request-review", "--unattended",
                       "--skip-permission-guard", "--headless"}
# The combinations the skill runs, `--skip-permission-guard` aside, which goes with any, and
# `--headless` aside, which goes with `--prepare`, `--resume` or `--land … --unattended` (Phases
# 421 and 423, `Q-665`: the launcher's word that the session runs under `dontAsk`, which it
# cannot see for itself; an attended land has a human, so it is not headless).
FLAG_SETS = {frozenset(s) for s in (
    (), ("--dry-run",), ("--prepare",), ("--prepare", "--agent"), ("--resume",),
    ("--resume", "--request-review"), ("--resume", "--request-review", "--agent"),
    ("--resume", "--request-review", "--agent", "--unattended"),
    ("--request-review",), ("--request-review", "--agent"),
    ("--land",), ("--land", "--agent", "--unattended"),
)}
# flag -> the flag arm it makes due, in the order `begin` prints them.
FLAG_ARMS = (("--prepare", "prepare-resume"), ("--resume", "prepare-resume"),
             ("--request-review", "request-review-land"), ("--land", "request-review-land"),
             ("--land", "4d-pr"))
# A value's shape: a run id (`close_run.py`'s) or an agent name (`claim_task.sh`'s rule).
VALUE = {"--resume": re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{4}"),
         "--land": re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{4}"),
         "--agent": re.compile(r"[A-Za-z0-9][A-Za-z0-9._@+-]{0,63}")}
# The arms `conflicts`, `notes` and `tip` make due.
CONFLICT_ARM = "4a-append"
NOTES_ARM = "4a-fix"
MOVED_ARM = "4a-moved"
# How many of the commits since review `tip` prints before it names the rest by count.
TIP_LOG_MAX = 20
# The arms `exited` makes due: each one's trigger is a command's non-zero exit, or a value a
# command printed that the core compares with a literal and passes on as `1`.
EXIT_ARMS = frozenset({"1b-dirty-primary", "2a-ignored-refs", "2b-fix", "2b-leak", "2b-map",
                       "2b-no-conventions", "2b-twin-spawn", "3b-collect-exit", "3b-rollback", "3c-signals",
                       "4a-post-failure", "4a-post-prescan", "4a-published", "4b-batches",
                       "4c-check-exit", "4c-unmerged"})
ID = re.compile(r"\d{8}T\d{6}Z-[0-9a-f]{4}")
# How many ids `begin` draws before it refuses: each draw that meets an existing receipt is a
# 1-in-65,536 collision, so running out means something else is filling the directory.
ID_DRAWS = 16
LOADED_LINE = re.compile(r"close_arms\.py loaded ")
# `resolve_skill_models.py` rewrites the pin on a line carrying this marker (`_model_roles.py`
# `_PIN_MARKER_RE`), so the digest cannot include it or a consumer's role override would make
# every load a mismatch.
ROLE_LINE = re.compile(r"<!--\s*sysop:role=")


class Refuse(Exception):
    """Exit 2 with the message."""


def utc() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


GIT_ENV = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}


def rev_parse(flag: str) -> Path:
    p = subprocess.run(["git", "rev-parse", flag], capture_output=True, env=GIT_ENV)
    out = os.fsdecode(p.stdout).strip()
    if p.returncode != 0 or not out:
        raise Refuse("not inside a git repository")
    found = Path(out)
    return found if found.is_absolute() else (Path.cwd() / found).resolve()


def main_root() -> Path:
    """Where runtime state lives: the parent of the git common directory, as every other
    runtime reader resolves it (`close_run.py`, `sitrep_survey.py`, `self_check.sh`)."""
    return rev_parse("--git-common-dir").parent


def top_level() -> Path:
    """Where `CLAUDE.md` is read: the top level of the checkout the command runs in, as
    `close_batch.sh` reads it. The common directory's parent is not the repository under
    `--separate-git-dir` or in a submodule, and a `pr` policy read from there is `direct`."""
    return rev_parse("--show-toplevel")


def receipts(root: Path) -> Path:
    return root / "sysop" / "runtime" / "close-arms"


def receipt(close_id: str, must_exist: bool = True, root: "Path | None" = None) -> Path:
    if not ID.fullmatch(close_id):
        raise Refuse(f"{close_id!r} is not a close id: substitute the one `begin` printed")
    p = receipts(root if root is not None else main_root()) / f"{close_id}.tsv"
    if must_exist and not p.is_file():
        raise Refuse(f"no receipt for {close_id}: `begin` did not run in this "
                     "repository, or the id is not this close's")
    return p


def append(p: Path, *fields: str) -> None:
    # Only begin creates a receipt, and only a new one: FileExistsError means another close
    # drew the same id, and `begin` draws again. A reviewer may finish after its close was pruned.
    def opener(path, flags):
        return os.open(path, flags | os.O_EXCL if fields[0] == "begin" else flags & ~os.O_CREAT, 0o666)

    try:
        with open(p, "a", encoding="utf-8", opener=opener) as f:
            f.write("\t".join(fields) + "\n")
    except FileNotFoundError as exc:
        raise Refuse(f"no receipt for {p.stem}") from exc


# record kind -> its field count, the kind included.
SHAPES = {"begin": 2, "policy": 3, "required": 3, "loaded": 4, "checked": 3, "reviewed": 4,
          "codex-review": 3, "codex-review-reset": 2,
          "codex": 3, "codex-source": 2, "codex-approved": 2, "codex-approved-set": 3,
          "agy-review": 3, "agy-review-reset": 2,
          "agy": 3, "agy-source": 2, "agy-approved": 2, "agy-approved-set": 3}


class Vanished(Exception):
    """The receipt was removed after it was listed: a concurrent Step 8 or prune."""


def records(p: Path) -> list:
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise Vanished(p.name) from e
    except (OSError, UnicodeDecodeError) as e:
        raise Refuse(f"receipt {p.name} could not be read ({type(e).__name__}: {e})") from e
    out = []
    for n, ln in enumerate(text.split("\n"), 1):
        if not ln and n == text.count("\n") + 1:
            break
        r = ln.split("\t")
        if SHAPES.get(r[0]) != len(r) or not all(r):
            raise Refuse(f"receipt {p.name} is damaged at line {n}: {ln[:60]!r}")
        out.append(r)
    return out


# Any heading that starts with the words. Narrowing it to the forms that name the setting was
# tried in Phase 388 and its third round found `## Merge policy — pr` read as no section, so
# `direct`: a refusal is loud and a wrong `direct` pushes `main`. An unrelated heading such as
# `### Merge policy history` is refused too, and the message says to rename it. Marks or
# other separators around the words (`## Merge-policy`, a non-breaking space,
# `## **Merge policy**`), numbered (`## 6.1 Merge policy`), inside a quote or a list item, or
# behind a character a Markdown reader does not show (a byte-order mark past the file's first, a
# zero-width, non-breaking or other Unicode space) are the heading written another way, and are
# refused the same way, at any indent (four spaces make it code; refusing that is loud).
# Letters that only look Latin (a Cyrillic `М`) are not recognised.
#: Format characters `shaped` removes before it matches, so one inside a word hides nothing.
INVISIBLE = re.compile("[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
#: Any Unicode space, then container markers (a quote's `>`, a list item's `-`, `*`, `+`, `1.`
#: or `1)`) each followed by spaces. Each repeat must take a marker, which no `\s` matches, so
#: the match is linear: a pattern of adjacent optional runs over overlapping classes took
#: seconds on a line of 1,000 non-breaking spaces.
PREFIX = re.compile(r"\s*(?:(?:>|[-*+](?=\s)|\d{1,9}[.)](?=\s))\s*)*")
#: A section number or letter before the words: `6.`, `6.1`, `A)`.
NUMBER = r"(?:(?:\d+(?:\.\d+)*|[A-Za-z]{1,3})(?:[.)][\W_]*|[\W_]+))?"
#: Matched from where `PREFIX` ends.
HEADING_AT = re.compile(r"#{1,6}[\W_]*" + NUMBER + r"merge[\W_]*policy\b", re.I)
#: A setext heading (`Merge policy` above a line of `-` or `=`) is shaped too: `shaped`.
SETEXT_TEXT = re.compile(r"[\W_]*" + NUMBER + r"merge[\W_]*policy\b", re.I)
SETEXT_RULE = re.compile(r"[ \t]{0,3}(?:=+|-+)[ \t]*")
#: An ATX heading; at level 1 or 2 it ends `## Merge policy`, deeper it sits inside it. Indented
#: by spaces only: a tab is four columns, so a tab-indented `#` line is code, not a heading.
ATX = re.compile(r" {0,3}(#{1,6})(?:[ \t]|$)")


def shaped(lines: list, i: int) -> bool:
    """True when line `i` is merge-policy-shaped: an ATX heading that starts with the words,
    or the text line of a setext heading that does."""
    line = INVISIBLE.sub("", lines[i])
    at = PREFIX.match(line).end()
    if HEADING_AT.match(line, at):
        return True
    return (i + 1 < len(lines) and bool(SETEXT_TEXT.match(line, at))
            and bool(SETEXT_RULE.fullmatch(lines[i + 1])))


def value_of(line: str) -> tuple:
    """The first non-blank line under `## Merge policy`, read as `(kind, value)`: `("word",
    w)` when the line is one word (`w` with backticks and emphasis marks dropped, lower-cased),
    `("empty", "")` for a level-1 or level-2 heading, which ends the section, `("sub", line)`
    for a deeper one or one whose text is empty, `direct` or `pr`, and `("line", line)` for
    more than one word. Only a `word` of `direct`
    or `pr` is a setting; `empty` is the documented default `direct`; the rest refuse."""
    m = ATX.match(line)
    if m:
        # A level-1 or level-2 heading ends the section, unless its own text is empty or is
        # one of the two words: `## pr` under the heading means `pr`, not an empty section.
        text = re.sub(r"[`*_]", "", line[m.end():].strip().rstrip("#").strip()).lower()
        if len(m.group(1)) <= 2 and text not in ("", "direct", "pr"):
            return "empty", ""
        return "sub", line.strip()
    words = [w for w in re.split(r"[ \t]+", line) if w]
    if len(words) > 1:
        return "line", line.strip()
    return "word", re.sub(r"[`*_]", "", words[0]).lower()


def fence_mark(line: str):
    """`(char, length)` if the line is a fence marker, else None: `security_map_filter.py`'s
    rule without its indent leg. A backtick run followed by another backtick is an inline span,
    not a fence (CommonMark). A marker at any indent counts: a fence in a list item sits four
    spaces in."""
    s = line.lstrip(" \t\f\v")
    for ch in ("`", "~"):
        if s.startswith(ch * 3):
            n = len(s) - len(s.lstrip(ch))
            if ch == "`" and "`" in s[n:]:
                return None
            return ch, n
    return None


def indent_of(line: str) -> int:
    """Columns of leading whitespace, a tab to the next multiple of four."""
    col = 0
    for ch in line:
        if ch == "\t":
            col += 4 - col % 4
        elif ch in " \f\v":
            col += 1
        else:
            break
    return col


def fence_closes(line: str, open_mark, open_indent: int = 0) -> bool:
    """Same character, at least as long, no info string, and indented at most three columns
    past the opener: a list item's four-space ``` inside a column-0 block is content."""
    mark = fence_mark(line)
    return (bool(mark) and mark[0] == open_mark[0] and mark[1] >= open_mark[1]
            and not line.strip().strip(mark[0]) and indent_of(line) <= open_indent + 3)


def fenced_read(lines: list) -> tuple:
    """`(policy, why, open)`: the section read with fences skipped. `open` is True when a fence
    that never closes hides a merge-policy-shaped line or the section's word, so this read
    cannot decide; `policy` is then "direct" and means nothing."""
    fence, at, hidden, found = None, 0, False, False
    for i, ln in enumerate(lines):
        if fence:
            if fence_closes(ln, fence, at):
                fence = None
            elif shaped(lines, i):
                hidden = True
            continue
        if fence_mark(ln):
            fence, at, hidden = fence_mark(ln), indent_of(ln), False
            continue
        words = [w for w in re.split(r"[ \t]+", ln) if w]
        if found and words:
            kind, value = value_of(ln)
            if kind == "word" and value in ("direct", "pr"):
                return value, "declared in CLAUDE.md ## Merge policy", False
            if kind == "empty":
                return "direct", "## Merge policy in CLAUDE.md is empty; default direct", False
            if kind == "sub":
                return "", (f"## Merge policy in CLAUDE.md is followed by the heading {value!r}: "
                            "write `direct` or `pr` on the first line under `## Merge policy` "
                            "itself, with no heading between"), False
            if kind == "line":
                return "", (f"## Merge policy in CLAUDE.md holds {value!r}: write only `direct` "
                            "or `pr` on the first line under the heading, and put any note on "
                            "a later line"), False
            return "", f"## Merge policy in CLAUDE.md holds {words[0]!r}, not direct or pr", False
        if found:
            continue
        if re.fullmatch(r"## Merge policy[ \t]*", ln):
            found = True
        elif shaped(lines, i):
            return "", (f"CLAUDE.md has the heading {ln.strip()!r}. If it is the merge policy, "
                        "write the heading as exactly `## Merge policy` with `direct` or `pr` "
                        "below it; if it is about something else, rename it so it does not start "
                        "with the words `Merge policy`"), False
    if fence and (found or hidden):
        return "direct", "", True
    if found:
        return "direct", "## Merge policy in CLAUDE.md is empty; default direct", False
    return "direct", "no ## Merge policy in CLAUDE.md; default direct", False


def shaped_words(lines: list) -> list:
    """`(line number, word)` for every merge-policy-shaped line, fences not read: the word is
    the next line that is neither blank nor a fence marker, read by `value_of` as the section
    rule reads it, and `direct` when that line ends the section or there is none. A line the
    section rule refuses (a sub-heading, more than one word) gets `the heading '<line>'` or
    `the line '<line>'`, and so does a shaped line that is not exactly `## Merge policy`:
    neither is ever one of the two."""
    out = []
    for i, ln in enumerate(lines):
        if not shaped(lines, i):
            continue
        if not re.fullmatch(r"## Merge policy[ \t]*", ln):
            out.append((i + 1, f"the heading {ln.strip()!r}"))
            continue
        word = "direct"
        for nxt in lines[i + 1:]:
            words = [w for w in re.split(r"[ \t]+", nxt) if w]
            if words and not fence_mark(nxt):
                kind, value = value_of(nxt)
                if kind == "word":
                    word = value
                elif kind != "empty":
                    word = f"the {'heading' if kind == 'sub' else 'line'} {value!r}"
                break
        out.append((i + 1, word))
    return out


def read_policy(root: Path) -> tuple:
    """`(policy, why)`, or `("", why)` for a refusal. See `policy` above for the rules."""
    f = root / "CLAUDE.md"
    try:
        # Bytes, decoded with `replace`: an undecodable byte elsewhere in a consumer's
        # CLAUDE.md must not change the answer.
        text = f.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return "direct", "no readable CLAUDE.md"
    # A byte-order mark is not part of the first line: unstripped, a first-line
    # `## Merge policy` is no heading.
    text = text[1:] if text.startswith("\ufeff") else text
    lines = re.split(r"\r\n|\r|\n", text)   # CommonMark's line endings
    policy, why, undecided = fenced_read(lines)
    if not policy and not undecided:
        return policy, why
    shaped = shaped_words(lines)
    if not shaped:
        return policy, why
    # A fence reader can pair a fence wrongly, and a wrong `direct` pushes the default branch:
    # answer only when every merge-policy line and the fenced read give one word.
    words = {w for _, w in shaped}
    if len(words) == 1 and words <= {"direct", "pr"}:
        (word,) = words
        if undecided:
            return word, "declared in CLAUDE.md ## Merge policy"
        if word == policy:
            return policy, why
    where = ", ".join(f"line {n}: {w if w.startswith(('the heading ', 'the line ')) else repr(w)}"
                      for n, w in shaped)
    if undecided:
        how = ", and a code fence that never closes hides one of them"
    elif len(words) == 1 and words <= {"direct", "pr"}:
        how = f" once its code fences are read (they read {policy!r})"
    else:
        how = ""
    return "", (f"CLAUDE.md's merge-policy lines ({where}) do not give one answer{how}. A "
                "`## Merge policy` inside a code block is an example, not the setting: keep one "
                "`## Merge policy` section, outside any code block, with `direct` or `pr` under "
                "it, and reword any other line named here that starts with `#` and the words "
                "`Merge policy`, a comment in a code block included. If it still refuses, move the "
                "section above the file's first code block, where no fence can be misread")


def digest_of(text: str) -> str:
    kept = [ln for ln in text.split("\n")
            if not LOADED_LINE.search(ln) and not ROLE_LINE.search(ln)]
    return hashlib.sha256("\n".join(kept).encode("utf-8")).hexdigest()[:16]


PRUNE_DAYS = 30


def parse_flags(text: str) -> dict:
    """`{flag: value or ""}` for `begin`'s `<flags>` argument, or a refusal."""
    words = text.split()
    out: dict = {}
    i = 0
    while i < len(words):
        w = words[i]
        if w not in FLAGS:
            raise Refuse(f"{w!r} is not a /review-close flag: write out only the flags the "
                         f"invocation gave, each with its value ({' '.join(sorted(FLAGS))})")
        if w in out:
            raise Refuse(f"{w} is given twice")
        value = ""
        if w in VALUE_FLAGS:
            value = words[i + 1] if i + 1 < len(words) else ""
            if not VALUE[w].fullmatch(value):
                raise Refuse(f"{w} takes a value and {value!r} is not one: "
                             + ("a run id, `<yyyymmdd>T<hhmmss>Z-<4 hex>`" if w != "--agent"
                                else "an agent name"))
            i += 1
        out[w] = value
        i += 1
    if "--headless" in out and not ({"--prepare", "--resume"} & set(out)
                                     or {"--land", "--unattended"} <= set(out)):
        raise Refuse("--headless goes with --prepare, --resume or --land --unattended: it is the "
                     "launcher's word that an unattended night's session runs under dontAsk")
    if frozenset(out) - {"--skip-permission-guard", "--headless"} not in FLAG_SETS:
        raise Refuse(f"/review-close does not run with the flags {' '.join(sorted(out))}. "
                     "It runs with no flags, --dry-run, --prepare [--agent <name>], "
                     "--resume <run-id> [--request-review [--agent <name> [--unattended]]], "
                     "--request-review [--agent <name>], or --land <run-id> "
                     "[--unattended --agent <name>]; --skip-permission-guard goes with any, "
                     "and --headless with --prepare, --resume or --land --unattended")
    return out


HARNESS_LABELS = {"codex": "Codex", "agy": "Antigravity"}
HARNESS_ENV_VARS = {"codex": "SYSOP_CODEX_LIFECYCLE", "agy": "SYSOP_AGY_LIFECYCLE"}


def active_harness() -> tuple:
    """Return ``(harness, source)`` where *harness* is ``"claude"``, ``"codex"``, or ``"agy"``.

    Only ``SYSOP_AGY_LIFECYCLE=1`` selects Antigravity; with ``SYSOP_AGY_LIFECYCLE`` unset or ``0``,
    selection matches ``main``'s ``codex_source()`` identically for every input.
    """
    codex_override = os.environ.get("SYSOP_CODEX_LIFECYCLE")
    if codex_override is not None and codex_override not in ("0", "1"):
        raise Refuse(f"SYSOP_CODEX_LIFECYCLE must be 0 (Claude Code) or 1 (Codex), got {codex_override!r}")
    agy_override = os.environ.get("SYSOP_AGY_LIFECYCLE")
    if agy_override is not None and agy_override not in ("0", "1"):
        raise Refuse(f"SYSOP_AGY_LIFECYCLE must be 0 (Claude Code) or 1 (Antigravity), got {agy_override!r}")
    if codex_override == "1" and agy_override == "1":
        raise Refuse("SYSOP_CODEX_LIFECYCLE=1 and SYSOP_AGY_LIFECYCLE=1 cannot both be set")
    if agy_override == "1":
        return "agy", "SYSOP_AGY_LIFECYCLE=1"
    if codex_override is not None:
        return ("codex", "SYSOP_CODEX_LIFECYCLE=1") if codex_override == "1" else ("claude", "")
    if os.environ.get("CLAUDECODE") == "1":
        return "claude", ""
    if os.environ.get("CODEX_THREAD_ID"):
        return "codex", "CODEX_THREAD_ID"
    return "claude", ""


def codex_source() -> str:
    """The selector that chose Codex, or an empty string for Claude Code."""
    harness, source = active_harness()
    return source if harness == "codex" else ""


def harness_hint(harness: str, source: str) -> str:
    if harness == "codex":
        if source == "CODEX_THREAD_ID":
            return "CODEX_THREAD_ID selected Codex. For Claude Code, unset CODEX_THREAD_ID or set SYSOP_CODEX_LIFECYCLE=0"
        if source == "SYSOP_CODEX_LIFECYCLE=1":
            return "SYSOP_CODEX_LIFECYCLE=1 selected Codex. For Claude Code, set SYSOP_CODEX_LIFECYCLE=0"
        return ("The original close receipt did not record which variable selected Codex. "
                "For Claude Code, set SYSOP_CODEX_LIFECYCLE=0")
    if harness == "agy":
        if source == "SYSOP_AGY_LIFECYCLE=1":
            return "SYSOP_AGY_LIFECYCLE=1 selected Antigravity. For Claude Code, set SYSOP_AGY_LIFECYCLE=0"
        return ("The original close receipt did not record which variable selected Antigravity. "
                "For Claude Code, set SYSOP_AGY_LIFECYCLE=0")
    return ""


def codex_hint(source: str) -> str:
    return harness_hint("codex", source)


def receipt_harness(recs: list) -> str:
    for row in recs:
        if row[0] in ("codex", "agy"):
            return row[0]
    return "claude"


def require_receipt_harness(p: Path, harness: str) -> None:
    """Refuse unless the close whose receipt is *p* was begun under *harness* (``codex`` or ``agy``)."""
    try:
        recorded = receipt_harness(records(p))
    except Vanished as e:
        raise Refuse(f"receipt {p.name} was removed") from e
    if recorded != harness:
        held = HARNESS_LABELS.get(recorded, "Claude Code")
        raise Refuse(f"close {p.stem} was begun under {held}, not {HARNESS_LABELS[harness]}: "
                     f"run its reviews under {held}, or begin a new close with "
                     f"{HARNESS_ENV_VARS[harness]}=1 set")


def cmd_begin(args: list) -> int:
    if not args:
        raise Refuse("usage: begin <flags> <arm-id>...")
    if args[0] in ARMS or args[0].startswith("scripts="):
        raise Refuse("begin takes the flags first, as one argument (\"\" for none), then the "
                     "arm ids. If the skill's `begin` line has `\"<flags>\"`, write it out; if it "
                     "has none, the skill and sysop/scripts/ are from different versions: run "
                     "sysop/scripts/sysop-update.sh (with --yes in a non-interactive shell), then the close")
    stamp = args[1] if len(args) > 1 and args[1].startswith("scripts=") else ""
    if stamp != f"scripts={SCRIPTS_DIGEST}":
        held = f"`{stamp}`" if stamp else "no `scripts=` stamp"
        raise Refuse(f"the skill's begin line carries {held} and sysop/scripts/ holds "
                     f"`scripts={SCRIPTS_DIGEST}`: the skill and sysop/scripts/ are from different "
                     "versions. Run sysop/scripts/sysop-update.sh (with --yes in a non-interactive "
                     "shell); if the stamps still differ, update the Sysop plugin, or run the "
                     "/review-close the installer copied into .claude/skills/. Then the close. A copy of "
                     "this skill you made yourself takes the installed skill's begin line. A "
                     "close_arms.py the update kept for your edits keeps its old stamp: take "
                     "upstream's with --accept-upstream sysop/scripts/close_arms.py")
    flags, arms = parse_flags(args[0]), args[2:]
    harness, source = active_harness()
    if harness != "claude" and set(flags) - {"--dry-run", "--prepare", "--resume"}:
        label = HARNESS_LABELS[harness]
        raise Refuse(f"{label} preview supports attended close, dry-run, prepare and resume. {harness_hint(harness, source)}")
    if set(arms) != ARMS or len(arms) != len(ARMS):
        raise Refuse(f"the skill marks arms {sorted(arms)} and this close_arms.py knows "
                     f"{sorted(ARMS)}: the skill and sysop/scripts/ are from different "
                     "versions. Run sysop/scripts/sysop-update.sh (with --yes in a non-interactive shell), then the close")
    policy, why = read_policy(top_level())
    if not policy:
        raise Refuse(why)
    if policy != "pr" and {"--request-review", "--land", "--agent"} & set(flags):
        raise Refuse(f"--request-review, --land and --agent need `## Merge policy` `pr` in CLAUDE.md, "
                     f"and it reads {policy} ({why})")
    due = list(dict.fromkeys(arm for flag, arm in FLAG_ARMS if flag in flags))
    root = main_root()
    d = receipts(root)
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise Refuse(f"cannot create the receipts directory {d} ({type(e).__name__}: {e})") from e
    now = time.time()
    for old in sorted(d.glob("*.tsv")):
        try:
            if (now - old.stat().st_mtime) / 86400 < PRUNE_DAYS:
                continue
            recs = records(old)
            if missing_arms(recs) and not any(r[0] == "checked" for r in recs):
                continue
            old.unlink()
        except (OSError, Refuse, Vanished):
            continue
    # Two closes in one second can draw the same four hex digits; sharing a receipt would
    # hand the second close the first's `required`, `policy` and harness records.
    for _ in range(ID_DRAWS):
        close_id = f"{utc()}-{secrets.token_hex(2)}"
        p = receipt(close_id, must_exist=False, root=root)
        try:
            append(p, "begin", utc())
            break
        except FileExistsError:
            continue
        except OSError as e:
            raise Refuse(f"cannot create the receipt {p} ({type(e).__name__}: {e})") from e
    else:
        raise Refuse(f"{ID_DRAWS} close ids in a row were already taken in {d}: "
                     "read what is writing receipts there before starting a close")
    if harness != "claude":
        mode = "prepare" if "--prepare" in flags else "dry-run" if "--dry-run" in flags else "merge"
        append(p, harness, mode, utc())
        append(p, f"{harness}-source", source)
    if "--land" in flags:
        append(p, "policy", policy, why)
    for arm in due:
        append(p, "required", arm, utc())
    print(f"CLOSE: {close_id}")
    for arm in due or ["none"]:
        print(f"ARM: {arm}")
    for line in kept_scripts(root):
        print(f"KEPT: {line}")
    return 0


def kept_scripts(root: Path) -> list:
    """The scripts `.claude/sysop.lock` records as kept with the consumer's edits while
    upstream's copy differs from the one the edits were based on. A warning, never a refusal: a consumer may keep a patch on purpose.
    No lock, or no such key, is none; a lock that cannot be read says so rather than none."""
    lock = root / ".claude" / "sysop.lock"
    try:
        data = json.loads(lock.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError, RecursionError) as e:
        return [f"{lock} could not be read ({type(e).__name__}), so the scripts an update kept "
                "with your edits are unknown"]
    if not isinstance(data, dict):
        return [f"{lock} is not a JSON object, so the scripts an update kept with your edits "
                "are unknown"]
    kept = data.get("kept_behind_upstream")
    if kept is None:
        return []
    if not isinstance(kept, list) or not all(
            isinstance(k, str) and k.startswith("sysop/scripts/") and k.isprintable() for k in kept):
        return [f"{lock}'s kept_behind_upstream is not a list of paths, so the scripts an "
                "update kept with your edits are unknown"]
    return [f"{k} (an update kept your edited copy while upstream's copy differs from the one "
            "your edit was based on, so it may not do "
            f"what this release's skills expect; sysop/scripts/sysop-update.sh --accept-upstream {k} "
            "takes upstream's, then re-apply your edit)" for k in kept]


def close_harness_hint(recs):
    harness = receipt_harness(recs)
    if harness == "claude":
        harness = "codex"
    source = next((r[1] for r in recs if r[0] == f"{harness}-source"), "")
    return f"{harness_hint(harness, source)} and start a fresh close."


def reviewed_set(recs):
    # The latest row for a branch is the commit Step 4a's tip check uses.
    tips = {r[1]: r[2] for r in recs if r[0] == "reviewed"}
    if not tips:
        harness = receipt_harness(recs)
        label = HARNESS_LABELS.get(harness, "Codex")
        raise Refuse(f"{label} approval requires at least one reviewed branch and commit. {close_harness_hint(recs)}")
    return sorted(tips.items())


def approval_key(tips):
    pairs = "".join(f"{branch}\t{sha}\n" for branch, sha in tips)
    return hashlib.sha256(pairs.encode("utf-8")).hexdigest()


def require_harness_approval(recs):
    harness = receipt_harness(recs)
    if harness != "claude":
        label = HARNESS_LABELS[harness]
        cmd = f"approve-{harness}"
        key = approval_key(reviewed_set(recs))
        approved = [r[1] for r in recs if r[0] == f"{harness}-approved-set"]
        if not approved:
            raise Refuse(f"{label} close has no approval for this set of reviewed commits: run {cmd} "
                         f"after the human approves it. {close_harness_hint(recs)}")
        if approved[-1] != key:
            raise Refuse("the reviewed commits changed after the human approved them: show the new "
                         f"branches and SHAs, ask again, and run {cmd} on a yes. "
                         f"{close_harness_hint(recs)}")


require_codex_approval = require_harness_approval


def _approve_harness(args: list, harness: str) -> int:
    cmd = f"approve-{harness}"
    label = HARNESS_LABELS[harness]
    if len(args) != 1:
        raise Refuse(f"usage: {cmd} <close-id>")
    p = receipt(args[0])
    recs = records(p)
    kinds = {row[0] for row in recs}
    if "checked" in kinds or not any(row[:2] == [harness, "merge"] for row in recs):
        raise Refuse(f"{cmd} requires an active {label} close that can merge")
    tips = reviewed_set(recs)
    append(p, f"{harness}-approved-set", approval_key(tips), utc())
    for branch, sha in tips:
        print(f"REVIEWED: {branch} {sha}")
    print(f"{harness.upper()} APPROVAL RECORDED: {args[0]}")
    return 0


def _require_harness(args: list, harness: str) -> int:
    cmd = f"require-{harness}"
    label = HARNESS_LABELS[harness]
    if len(args) != 1:
        raise Refuse(f"usage: {cmd} <close-id>")
    recs = records(receipt(args[0]))
    if not any(row[0] == harness for row in recs):
        article = "an" if label[0] in "AEIOU" else "a"
        raise Refuse(f"this close ID was not started as {article} {label} close")
    require_harness_approval(recs)
    return 0


def cmd_approve_codex(args: list) -> int:
    return _approve_harness(args, "codex")


def cmd_require_codex(args: list) -> int:
    return _require_harness(args, "codex")


def cmd_approve_agy(args: list) -> int:
    return _approve_harness(args, "agy")


def cmd_require_agy(args: list) -> int:
    return _require_harness(args, "agy")


def cmd_policy(args: list) -> int:
    if len(args) != 1:
        raise Refuse("usage: policy <close-id>")
    p = receipt(args[0])
    require_codex_approval(records(p))
    policy, source = read_policy(top_level())
    if not policy:
        raise Refuse(source)
    append(p, "policy", policy, source)
    if policy == "pr":
        append(p, "required", POLICY_ARM, utc())
    print(f"POLICY: {policy}")
    print(f"SOURCE: {source}")
    print(f"ARM: {POLICY_ARM if policy == 'pr' else 'none'}")
    return 0


def cmd_read_policy(args: list) -> int:
    if len(args) != 1:
        raise Refuse("usage: read-policy <dir>")
    policy, why = read_policy(Path(args[0]))
    if not policy:
        raise Refuse(why)
    print(policy)
    return 0


def cmd_arm(args: list) -> int:
    if len(args) != 2:
        raise Refuse("usage: arm <close-id> <step>")
    if args[1] not in {step for step, _ in ARM_FOR}:
        raise Refuse(f"unknown step {args[1]!r}: the steps with arms are "
                     f"{sorted({step for step, _ in ARM_FOR})}")
    p = receipt(args[0])
    policies = [r[1] for r in records(p) if r[0] == "policy" and len(r) > 1]
    if not policies:
        raise Refuse(f"no policy recorded for {args[0]}: run Step 4-pre's "
                     "`close_arms.py policy` first")
    arms = ARM_FOR.get((args[1], policies[-1]))
    if not arms:
        print("ARM: none")
        return 0
    for arm in arms:
        append(p, "required", arm, utc())
        print(f"ARM: {arm}")
    return 0


def shared_append(path: str) -> bool:
    """A path whose conflict `steps/4a-append.md` resolves: `tasks/index.yml`,
    `review_tasks.md`, and any `.md` under `tasks/`, which takes in the body files that
    conflict beside their index entries. Over-matching costs one read of the arm."""
    return path in ("tasks/index.yml", "review_tasks.md") or (
        path.startswith("tasks/") and path.endswith(".md"))


def cmd_conflicts(args: list) -> int:
    if len(args) != 1:
        raise Refuse("usage: conflicts <close-id>")
    p = receipt(args[0])
    # `--no-relative`: a consumer's `diff.relative` would list only the paths under the
    # directory the command runs in, and hide a shared file's conflict.
    g = subprocess.run(["git", "diff", "--name-only", "--no-relative", "--diff-filter=U", "-z"],
                       capture_output=True, env=GIT_ENV)
    if g.returncode != 0:
        raise Refuse("git could not list the unmerged paths: "
                     f"{os.fsdecode(g.stderr).strip() or 'exit ' + str(g.returncode)}")
    paths = list(dict.fromkeys(x for x in g.stdout.split(b"\0") if x))
    arm = CONFLICT_ARM if any(shared_append(os.fsdecode(x)) for x in paths) else None
    if arm:
        append(p, "required", arm, utc())
    # Bytes, as git gave them: a path that is not UTF-8 must not stop the report.
    out = sys.stdout.buffer
    for path in paths:
        out.write(b"CONFLICTED: " + path + b"\n")
    if not paths:
        out.write(b"CONFLICTED: none\n")
    out.write(f"ARM: {arm or 'none'}\n".encode())
    out.flush()
    return 0


def cmd_notes(args: list) -> int:
    if len(args) != 2:
        raise Refuse("usage: notes <close-id> <count>")
    p = receipt(args[0])
    if not re.fullmatch(r"[0-9]+", args[1]):
        raise Refuse(f"{args[1]!r} is not a count: write out the number of notes Step 2b "
                     "collected, one per bullet under a NOTES: block")
    if int(args[1]) == 0:
        print("ARM: none")
        return 0
    append(p, "required", NOTES_ARM, utc())
    print(f"ARM: {NOTES_ARM}")
    return 0


def branch_commit(branch: str) -> str:
    """The commit `refs/heads/<branch>` names, or a refusal. The ref is read exactly: a bare
    name resolves a same-named tag first, and `rev-parse` would take `feat~1` as a revision."""
    if not branch.strip() or "<" in branch:
        raise Refuse(f"branch {branch!r} is empty or not substituted: write the branch out")
    g = subprocess.run(["git", "show-ref", "--verify", "--hash", f"refs/heads/{branch}"],
                       capture_output=True, env=GIT_ENV)
    sha = os.fsdecode(g.stdout).strip()
    if g.returncode != 0 or not sha:
        raise Refuse(f"{branch!r} is not a local branch (no refs/heads/{branch})")
    return sha


def record_reviewed(p: Path, branch: str, sha: str) -> None:
    """One `reviewed` record. `close_run.py reviewed` writes the prepare's commits through it."""
    if not branch or "\t" in branch or "\n" in branch or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
        raise Refuse(f"not a branch and commit to record: {branch!r} {sha!r}")
    append(p, "reviewed", branch, sha, utc())


def checked_out(branch: str) -> bool:
    """Whether the checkout this runs in has `refs/heads/<branch>` checked out."""
    g = subprocess.run(["git", "symbolic-ref", "-q", "HEAD"], capture_output=True, env=GIT_ENV)
    return g.returncode == 0 and os.fsdecode(g.stdout).strip() == f"refs/heads/{branch}"


def cmd_reviewed(args: list) -> int:
    rest = args[2:]
    if len(args) < 2 or not (rest in ([], ["--own-commit"])
                             or (len(rest) == 2 and rest[0] == "--expect")):
        raise Refuse("usage: reviewed <close-id> <branch> [--own-commit | --expect <sha>]")
    p = receipt(args[0])
    sha = branch_commit(args[1])
    if rest[:1] == ["--expect"]:
        recs = records(p)
        harness = receipt_harness(recs)
        unpushed_main = harness != "claude" and checked_out(args[1])
        problem = ""
        if sha != rest[1]:  # a short or mistyped SHA never equals the full one
            problem = f"{args[1]} is at {sha}, not the reviewed {rest[1]}"
        elif unpushed_main:
            pins = set()
            reset_kind = f"{harness}-review-reset"
            review_kind = f"{harness}-review"
            for row in recs:
                if row[:2] == [reset_kind, "unpushed-main"]:
                    pins.clear()
                elif row[:2] == [review_kind, "unpushed-main"]:
                    pins.add(row[2])
            if not pins:
                problem = "no review of unpushed-main was recorded in this pass"
            elif pins != {rest[1]}:
                problem = f"the unpushed-main reviewers did not all review {rest[1]}"
        if problem:
            if unpushed_main:
                append(p, f"{harness}-review-reset", "unpushed-main")
            raise Refuse(f"{problem}: review it again at its current commit")
        rest = []
    elif not rest and checked_out(args[1]):
        harness = receipt_harness(records(p))
        if harness != "claude":
            label = HARNESS_LABELS[harness]
            article = "an" if label[0] in "AEIOU" else "a"
            # The unpushed default-branch group: its reviewers are pinned at HEAD, and the branch
            # can move between that pin and this record, so the record must name the pinned commit.
            raise Refuse(f"{article} {label} close records the checked-out {args[1]} only with "
                         "--expect <the SHA its review read>")
    if rest:
        was = [r[2] for r in records(p) if r[0] == "reviewed" and r[1] == args[1]]
        g = subprocess.run(["git", "rev-parse", "--verify", "-q", f"{sha}^1"],
                           capture_output=True, env=GIT_ENV)
        parent = os.fsdecode(g.stdout).strip() if g.returncode == 0 else ""
        # A merge commit brings in a second line of history no review read.
        merge = subprocess.run(["git", "rev-parse", "--verify", "-q", f"{sha}^2"],
                               capture_output=True, env=GIT_ENV).returncode == 0
        if not was or parent != was[-1] or merge:
            print(f"NOT RECORDED: {args[1]} is at {sha}, which is not a single non-merge commit on top of "
                  + (f"the recorded {was[-1]}" if was else "a recorded commit")
                  + ": Step 4a's tip check shows the commits")
            return 1
    record_reviewed(p, args[1], sha)
    print(f"REVIEWED: {args[1]} {sha}")
    return 0


# Read-only log flags: no external diff, textconv, signature check (`log.showSignature` runs
# gpg) or colour, whatever the consumer's config says.
LOG = ["git", "log", "--no-color", "--no-ext-diff", "--no-textconv", "--no-show-signature",
       "--no-notes", "--stat", "--format=%h %s"]


def git_out(args: list, what: str) -> bytes:
    g = subprocess.run(args, capture_output=True, env=GIT_ENV)
    if g.returncode != 0:
        raise Refuse(f"git could not {what}: "
                     f"{os.fsdecode(g.stderr).strip() or 'exit ' + str(g.returncode)}")
    return g.stdout


def side(mark: str, rng: str, what: str) -> bytes:
    """One side of a rewrite, newest first and capped, each commit marked."""
    n = int(git_out(["git", "rev-list", "--count", rng], "count the commits").strip() or b"0")
    log = git_out(LOG + [f"--format={mark} %h %s", f"--max-count={TIP_LOG_MAX}", rng], what)
    if n > TIP_LOG_MAX:
        log += f"... and {n - TIP_LOG_MAX} more: git log {rng}\n".encode()
    return log


def cmd_tip(args: list) -> int:
    if len(args) not in (2, 3) or args[2:] not in ([], ["--peek"]):
        raise Refuse("usage: tip <close-id> <branch> [--peek]")
    close_id, branch = args[:2]
    peek = args[2:] == ["--peek"]
    p = receipt(close_id)
    now = branch_commit(branch)
    was = [r[2] for r in records(p) if r[0] == "reviewed" and r[1] == branch]
    if was and was[-1] == now:
        print(f"TIP: {branch} {now}")
        if not peek:
            print("ARM: none")
        return 0
    lines: list = []
    if not was:
        lines.append(f"UNRECORDED: {branch} is at {now}, and no commit was recorded for it at "
                     "Step 2a in this close".encode())
        log = b""
    else:
        old = was[-1]
        a = subprocess.run(["git", "merge-base", "--is-ancestor", old, now],
                           capture_output=True, env=GIT_ENV)
        if a.returncode not in (0, 1):
            raise Refuse(f"git could not compare {old} with {now}: "
                         f"{os.fsdecode(a.stderr).strip() or 'exit ' + str(a.returncode)}")
        if a.returncode == 0:
            rng = f"{old}..{now}"
            n = int(git_out(["git", "rev-list", "--count", rng], "count the commits").strip() or b"0")
            lines.append(f"MOVED: {branch} was {old} at review and is {now}: "
                         f"{n} commit(s) added since".encode())
            log = git_out(LOG + [f"--max-count={TIP_LOG_MAX}", rng], "list the commits")
            if n > TIP_LOG_MAX:
                log += f"... and {n - TIP_LOG_MAX} more: git log {rng}\n".encode()
        else:
            gone = int(git_out(["git", "rev-list", "--count", f"{now}..{old}"], "count the commits").strip() or b"0")
            new = int(git_out(["git", "rev-list", "--count", f"{old}..{now}"], "count the commits").strip() or b"0")
            lines.append(f"REWRITTEN: {branch} was {old} at review and is {now}, and the reviewed "
                         f"commit is no longer in its history: {gone} reviewed commit(s) are gone "
                         f"(`<`) and {new} are new (`>`)".encode())
            # Each side capped on its own, the reviewed side first, so neither hides the other.
            log = (side("<", f"{now}..{old}", "list the reviewed commits")
                   + side(">", f"{old}..{now}", "list the new commits"))
    if peek:
        sys.stdout.buffer.write(lines[0] + b"\n")
        sys.stdout.buffer.flush()
        return 0
    append(p, "required", MOVED_ARM, utc())
    # Bytes, as git gave them: a commit subject that is not UTF-8 must not stop the report.
    out = sys.stdout.buffer
    for ln in lines:
        out.write(ln + b"\n")
    out.write(log)
    out.write(f"ARM: {MOVED_ARM}\n".encode())
    out.flush()
    return 0


def cmd_exited(args: list) -> int:
    if len(args) != 3:
        raise Refuse("usage: exited <close-id> <arm-id> <code>")
    close_id, arm, code = args
    if arm not in EXIT_ARMS:
        raise Refuse(f"unknown arm {arm!r}: the arms an exit code makes due are "
                     f"{sorted(EXIT_ARMS)}")
    if not re.fullmatch(r"[0-9]{1,3}", code) or int(code) > 255:
        raise Refuse(f"{code!r} is not an exit code: write out the number the command "
                     "exited with, 0 to 255")
    p = receipt(close_id)
    if int(code) == 0:
        print("ARM: none")
        return 0
    append(p, "required", arm, utc())
    print(f"ARM: {arm}")
    return 0


def cmd_loaded(args: list) -> int:
    if len(args) != 4:
        raise Refuse("usage: loaded <close-id> <arm-id> <digest> <skill-dir>")
    close_id, arm, digest, skill = args
    p = receipt(close_id)
    if arm not in ARMS:
        raise Refuse(f"unknown arm {arm!r}")
    step = Path(skill) / "steps" / f"{arm}.md"
    try:
        text = step.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Refuse(f"{step} could not be read ({type(e).__name__}): write the skill "
                     "directory the stub in SKILL.md named in place of <skill directory>") from e
    if digest != digest_of(text):
        raise Refuse(f"DIGEST MISMATCH for {arm}: {digest!r} is not the digest of {step}. "
                     "Either the line was not copied from that file, or the file was edited "
                     "after it shipped; `sysop/scripts/sysop-update.sh` (with --yes in a non-interactive shell) restores it")
    append(p, "loaded", arm, digest, utc())
    print(f"LOADED: {arm}")
    return 0


def missing_arms(recs: list) -> list:
    loaded = {r[1] for r in recs if r[0] == "loaded" and len(r) > 1}
    out = []
    for r in recs:
        if r[0] == "required" and len(r) > 1 and r[1] not in loaded and r[1] not in out:
            out.append(r[1])
    return out


# Shared files the core reads on every close that lands (Step 4d's push).
SHARED = ("_shared/main-push-guard.md",)


def size(p: Path) -> str:
    try:
        return str(p.stat().st_size)
    except OSError:
        return "unknown"


def cmd_check(args: list) -> int:
    if len(args) not in (1, 2):
        raise Refuse("usage: check <close-id> [<skill-dir>]")
    p = receipt(args[0])
    recs = records(p)
    required = {r[1] for r in recs if r[0] == "required" and len(r) > 1}
    loaded = [r[1] for r in recs if r[0] == "loaded" and len(r) > 1]
    missing = missing_arms(recs)
    print(f"ARMS: required {len(required)}, loaded {len(set(loaded) & required)}")
    for arm in missing:
        print(f"ARM NOT LOADED: {arm}")
    skill = Path(args[1]) if len(args) == 2 and args[1] else None
    if skill is not None and (skill / "SKILL.md").is_file():
        print(f"CORE: {size(skill / 'SKILL.md')}")
        for arm in dict.fromkeys(loaded):
            print(f"LOADED: {arm} {size(skill / 'steps' / f'{arm}.md')}")
        for rel in SHARED:
            print(f"SHARED: {rel} {size(skill.parent / rel)}")
    elif len(args) == 2:
        print(f"CORE: unknown (no SKILL.md in {args[1]!r})")
    if missing:
        append(p, "checked", utc(), f"missing {len(missing)}")
        return 1
    p.unlink()
    return 0


def cmd_unchecked(args: list) -> int:
    hours = 24.0
    if args:
        if len(args) != 2 or args[0] != "--hours":
            raise Refuse("usage: unchecked [--hours <h>]")
        try:
            hours = float(args[1])
        except ValueError:
            raise Refuse(f"--hours takes a number, not {args[1]!r}") from None
    d = receipts(main_root())
    if not d.is_dir():
        return 0
    now = time.time()
    for p in sorted(d.glob("*.tsv")):
        try:
            if (now - p.stat().st_mtime) / 3600 < hours:
                continue
        except OSError:   # removed by a concurrent Step 8 since the glob
            continue
        try:
            recs = records(p)
        except Vanished:
            continue
        except Refuse as e:
            print(f"UNREADABLE: {p.name} ({e})")
            continue
        if any(r[0] == "checked" for r in recs):
            continue
        for arm in missing_arms(recs):
            print(f"UNCHECKED: {p.stem} {arm}")
    return 0


COMMANDS = {"begin": cmd_begin, "approve-codex": cmd_approve_codex,
            "require-codex": cmd_require_codex, "approve-agy": cmd_approve_agy,
            "require-agy": cmd_require_agy, "policy": cmd_policy, "read-policy": cmd_read_policy, "arm": cmd_arm,
            "conflicts": cmd_conflicts, "notes": cmd_notes, "reviewed": cmd_reviewed,
            "tip": cmd_tip, "exited": cmd_exited,
            "loaded": cmd_loaded, "check": cmd_check, "unchecked": cmd_unchecked}


def main(argv: list) -> int:
    if not argv or argv[0] not in COMMANDS:
        print(f"usage: close_arms.py {{{'|'.join(COMMANDS)}}} ...", file=sys.stderr)
        return 2
    try:
        return COMMANDS[argv[0]](argv[1:])
    except (Refuse, Vanished) as e:
        print(f"close_arms: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
