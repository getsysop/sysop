"""Guards for `/claim-task`'s orchestrator shape (upstream #220).

The skill used to collapse adversarial review, classification, plan revision,
implementation and the post-fix gates into ONE self-classifying sub-agent. A
real run bypassed all of it -- `EnterPlanMode` -> ~200 tool calls ->
`ExitPlanMode`, no `Agent` call at any point -- and because a review that *did*
run left nothing durable either, the healthy case and the skipped case produced
identical evidence.

**This module has now been destroyed twice by its own adversarial round**, and
the second time is why it looks like this. Round 1: 52 mutations, 46 survived.
Round 2, after a rebuild that reported "37 mutations all killed": an independent
lens ran 100 and watched **74** live. The author's number was self-selected both
times.

**Round 2's diagnosis was structural and it is the design of this file.** Every
property that matters is realized in *code* -- the `python3 - <<'PY'` heredocs
the skill prescribes -- and the guards were matching *prose*. So:

  d = claim_root / run_id   ->   d = claim_root          # all runs share a dir
  main_root = Path(common).resolve().parent -> Path(os.environ['PWD'])
  "OK" if now == pre else "VIOLATED"  ->  ... if now != pre ...
  if resume:  ->  if resume and False:                   # --resume inert again

all four survived, and the first two invert the phase's own headline property.
The "universal artifact-path rule" that was supposed to catch them matched a
literal string occurring **once** in a 954-line file.

**So the code checks now PARSE the code.** `heredocs()` pulls each prescribed
python body out of its fence and `ast.parse`s it; the checks below assert
properties of the syntax tree -- which path components a write is composed
from, which branch a `mkdir` sits in, whether the comparison that selects "OK"
is `==` or `!=`. That is immune to every spelling, and it is *also* the fix for
the over-strictness half: a rewrite to an f-string, a tuple unpack,
`os.replace` for `.rename`, `secrets.token_urlsafe` for `token_hex` or
`rev-parse --verify` all pass, where the previous string checks went red on all
five.

**The prose checks are a TRIPWIRE, not a gate, and this docstring used to overclaim
that.** An earlier version said Steps 7-8 "may contain **only** the conditional clauses
enumerated in `CONDITIONAL_ALLOWLIST`". That is false: the allowlist only gates words
`_CONDITIONAL_RE` already matches, and round 3 walked 24 mutations through it using
phrasings the regex does not contain -- "discretionary", "best-effort", "where practical",
"no longer part of the pipeline", "you needn't". Any word list can be extended one phrase
further than the guard, so this layer catches the common spellings and nothing more. The
properties that must actually hold are checked against the syntax tree above, where a
mutation has to break something real.

**The allowlist mechanics, since they are subtle.** Round 2 walked 13 of
13 optional-ising mutations through a 12-pattern list ("superseded", "retained
for historical interest", "legacy guidance", "bypass this block when...") and
the list can always be extended one phrase further than the guard. Inverted:
Steps 7 and 8 may contain only the conditional clauses enumerated in
`CONDITIONAL_ALLOWLIST` -- each one kept live by
`test_the_conditional_allowlist_is_exhaustive_and_live` -- and any *new* one fires. A
future author adding a real conditional adds it to the list, which is the review
checkpoint we want rather than a hole.

Population: this module reads eight files, each held in a module-level `REPO_ROOT /`
constant, and `test_the_docstring_names_the_population` keeps this list and that count
in step with those constants:

- `core/skills/claim-task/SKILL.md` -- the orchestrator itself;
- `core/skills/_shared/plan-review-preference.md` -- the plan-review partial;
- `core/companion/docs/WORKFLOW.md` (§ 2.2) and `core/companion/docs/WORKFLOW_GUIDE.md`
  (§ 2) -- the guide added because round 2 found it unguarded *and written by the same
  commit*, the author-side rule-1 case ("derive the population from the source of
  truth, not from one file") applied to the guards themselves;
- `docs/getting-started.md` and `core/companion/tasks/schema.md` -- the tutorial's
  `/claim-task` passage and the `### Plan` contract;
- `core/companion/scripts/claim_record.py` and `core/companion/scripts/close_index.py`
  -- Step 7f's plan write-back and `/review-close` Step 4c's park reaper, heredocs in
  the skills until they became shipped scripts: the first is parsed as Step 7f's
  program, and the second's park glob is pinned against the park filename shape.

`CONDITIONAL_ALLOWLIST`'s liveness corpus is the first four. `/auto-build` runs the same
pipeline shape but was not rewritten by this phase, and widening to it would fail on
work not done.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL = REPO_ROOT / "core/skills/claim-task/SKILL.md"
PARTIAL = REPO_ROOT / "core/skills/_shared/plan-review-preference.md"
WORKFLOW = REPO_ROOT / "core/companion/docs/WORKFLOW.md"
GUIDE = REPO_ROOT / "core/companion/docs/WORKFLOW_GUIDE.md"
GETTING_STARTED = REPO_ROOT / "docs/getting-started.md"
SCHEMA = REPO_ROOT / "core/companion/tasks/schema.md"
# Step 7f's write-back and Step 4c's park reaper: each step's heredoc until Phase 386
# (`Q-409` P3), shipped scripts since.
CLAIM_RECORD = REPO_ROOT / "core/companion/scripts/claim_record.py"
CLOSE_INDEX = REPO_ROOT / "core/companion/scripts/close_index.py"
_CLAIM_RECORD_CALL = re.compile(
    r"^python3 sysop/scripts/claim_record\.py \"<CLAIM_ID>\" \"<RUN_ID>\" \"<BODY_PATH>\" '<TEST_DECISION>'$")


# ------------------------------------------------------------------ primitives

_FENCE_RE = re.compile(r"^\s*```(\S*)")
_EXECUTABLE_LANGS = frozenset({"bash", "sh", "shell"})


def norm(s: str) -> str:
    """Prose, comparable.

    Emphasis markers, code ticks and whitespace runs carry no meaning in these
    files, and a guard that treats them as meaning reds on a legitimate rewrite.
    `__` is deliberately NOT stripped as underscore-emphasis: this corpus never
    writes emphasis that way and it *does* write `<CLAIM_ID>__<RUN_ID>`, so
    treating it as markup deleted the separator out of every artifact name.
    """
    s = s.replace("**", "").replace("`", "").replace("*", "")
    return re.sub(r"\s+", " ", s).strip()


def bash_blocks(text: str) -> list[str]:
    """One string per ```bash/```sh fence, whole-line comments dropped.

    **Language-aware on purpose.** Re-fencing a prescribed command as ```text and
    commenting it out both survived the first version's checks, because the
    substring was still in the file. Here they remove the block from the
    executable set, so a check asserting a command is prescribed goes red.
    """
    out: list[str] = []
    buf: list[str] = []
    in_fence = live = False
    for raw in text.splitlines():
        m = _FENCE_RE.match(raw)
        if m:
            if in_fence:
                if live:
                    out.append("\n".join(buf))
                buf, in_fence, live = [], False, False
            else:
                in_fence, live = True, m.group(1).lower() in _EXECUTABLE_LANGS
            continue
        if in_fence and live and raw.strip() and not raw.lstrip().startswith("#"):
            buf.append(raw.rstrip())
    return out


def bash_text(text: str) -> str:
    return "\n".join(bash_blocks(text))


_HEREDOC_OPEN_RE = re.compile(r"^python3\s+-\s+<<'PY'(?P<args>.*)$")


def heredocs(text: str) -> list[tuple[str, str]]:
    """(header_line, python_body) for each prescribed `python3 - <<'PY'` block.

    The header is kept because its *quoting* is load-bearing: the park's reason
    argument is free text returned by a sub-agent, and inside double quotes a
    `$(...)` in it executes.
    """
    out: list[tuple[str, str]] = []
    for block in bash_blocks(text):
        lines = block.splitlines()
        header = None
        body: list[str] = []
        for ln in lines:
            if header is None:
                m = _HEREDOC_OPEN_RE.match(ln.strip())
                if m:
                    header = ln.strip()
                continue
            if ln.strip() == "PY":
                out.append((header, "\n".join(body)))
                header, body = None, []
                continue
            body.append(ln)
    return out


def heredoc_containing(text: str, needle: str) -> tuple[str, str] | None:
    """The prescribed block whose python body contains `needle`. Two such blocks is an error,
    not a first match: a new block carrying another's needle would bind that block's guards to
    itself (Phase 343)."""
    found = [(header, body) for header, body in heredocs(text) if needle in body]
    assert len(found) <= 1, f"{len(found)} prescribed blocks contain {needle!r}"
    return found[0] if found else None


def unfenced(text: str) -> str:
    out: list[str] = []
    in_fence = False
    for raw in text.splitlines():
        if _FENCE_RE.match(raw):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append(raw)
    return "\n".join(out)


def paragraphs(text: str) -> list[str]:
    return [norm(p) for p in re.split(r"\n\s*\n", unfenced(text)) if norm(p)]


def section(text: str, start: str, end: str | None = None) -> str | None:
    """Slice one step out, or None if its anchor is gone.

    **Returns None rather than raising.** The first version raised `ValueError`
    and its own vacuity floor caught the exception and `continue`d, so the floor
    never executed its assertion. A missing anchor is now a recorded problem.
    """
    i = text.find(start)
    if i < 0:
        return None
    if end is None:
        return text[i:]
    j = text.find(end, i)
    return text[i:] if j < 0 else text[i:j]


# ------------------------------------------------------------------- AST tools


def parse(body: str) -> ast.Module | None:
    try:
        return ast.parse(body)
    except SyntaxError:
        return None


def _assignments(tree: ast.AST) -> dict[str, list[ast.AST]]:
    """name -> every value node assigned to it (a name may be assigned twice, and
    both branches of the resume/mint fork assign the artifact dir)."""
    out: dict[str, list[ast.AST]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                for name in _target_names(tgt):
                    out.setdefault(name, []).append(node.value)
    return out


def _target_names(tgt: ast.AST) -> list[str]:
    if isinstance(tgt, ast.Name):
        return [tgt.id]
    if isinstance(tgt, (ast.Tuple, ast.List)):
        names = []
        for el in tgt.elts:
            names.extend(_target_names(el))
        return names
    return []


def tokens_for(tree: ast.AST, varname: str, budget: int = 40) -> set[str]:
    """Every string constant and `$name` reachable from `varname`'s assignments,
    followed transitively.

    Deliberately over-collects rather than modelling `/`-chains exactly: what the
    checks need is *which components compose this path*, and a set answers that
    while surviving f-strings, `.format`, `os.path.join`, `.parent`, `.resolve()`
    and any other spelling. Modelling the chain precisely is what made the
    previous string checks brittle in both directions.
    """
    assigns = _assignments(tree)
    seen: set[str] = set()
    out: set[str] = set()
    stack = [varname]
    while stack and budget > 0:
        budget -= 1
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        for node in assigns.get(cur, []):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    out.add(sub.value)
                elif isinstance(sub, ast.Name):
                    out.add("$" + sub.id)
                    stack.append(sub.id)
                elif isinstance(sub, ast.Attribute):
                    out.add("." + sub.attr)
    return out


# --------------------------------------------------------------------------------------
# Ordered path chains. `tokens_for` below is a SET, and round 3 measured what that costs:
# 22 mutations carried every required token while sending the write somewhere else --
# `(claim_root / run_id).parent`, `claim_root / run_id if False else claim_root`,
# `_mk(claim_root, run_id)` where `_mk` discards its second argument, a dict whose 'used'
# key points at the wrong path. Set membership cannot express "the path IS this
# composition"; only an ordered structural comparison can.
#
# `path_chain` therefore returns the ORDERED components of a *bare* `/`-chain, and None
# for anything else -- a call, a conditional, a subscript, a comprehension, a slice. That
# is deliberately strict: a legitimate rewrite of a path expression is a rename or an
# extracted intermediate (both followed transitively), not a wrapper that changes where
# the write lands.
# --------------------------------------------------------------------------------------

_CHAIN_BUDGET = 14


def _chain_of(node, assigns, depth=0):
    if depth > _CHAIN_BUDGET or node is None:
        return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left = _chain_of(node.left, assigns, depth + 1)
        right = _chain_of(node.right, assigns, depth + 1)
        return None if left is None or right is None else left + right
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.Name):
        sub = assigns.get(node.id)
        if sub is None or len(sub) != 1:
            return ["$" + node.id]
        # Follow if the value is itself a path expression; otherwise treat the name
        # as an opaque LEAF. `common` is bound to a subprocess call and is a leaf by
        # design -- but so is `main_root = Path(os.environ["PWD"])`, which then fails
        # the expected chain rather than being followed into a false match.
        inner = _chain_of(sub[0], assigns, depth + 1)
        return inner if inner is not None else ["$" + node.id]
    if isinstance(node, ast.Attribute) and node.attr == "parent":
        inner = _chain_of(node.value, assigns, depth + 1)
        return None if inner is None else inner + ["<parent>"]
    if isinstance(node, ast.Call):
        f = node.func
        if isinstance(f, ast.Name) and f.id == "Path" and len(node.args) == 1:
            return _chain_of(node.args[0], assigns, depth + 1)
        if isinstance(f, ast.Attribute) and f.attr == "resolve" and not node.args:
            return _chain_of(f.value, assigns, depth + 1)
        # `"{}__{}.md".format(a, b)` -- a filename template. Keep the template AND the
        # argument names, so dropping `.md` or dropping `run_id` both change the chain.
        if isinstance(f, ast.Attribute) and f.attr == "format" and isinstance(f.value, ast.Constant):
            args = [a.id if isinstance(a, ast.Name) else "?" for a in node.args]
            return ["<fmt:{}:{}>".format(f.value.value, ",".join(args))]
        return None
    if isinstance(node, ast.JoinedStr):          # f-string filename
        tmpl, args = "", []
        for v in node.values:
            if isinstance(v, ast.Constant):
                tmpl += str(v.value)
            elif isinstance(v, ast.FormattedValue):
                tmpl += "{}"
                args.append(v.value.id if isinstance(v.value, ast.Name) else "?")
        return ["<fmt:{}:{}>".format(tmpl, ",".join(args))]
    return None


def path_chain(tree, varname):
    """Ordered chains for every assignment to `varname`, or None if any is not a
    bare `/`-chain. A name assigned in both arms of the resume fork yields two."""
    assigns = _assignments(tree)
    nodes = assigns.get(varname)
    if not nodes:
        return None
    out = []
    for n in nodes:
        c = _chain_of(n, assigns, 0)
        if c is None:
            return None
        out.append(c)
    return out


# Every artifact path is this prefix plus its own tail. Pinned once.
MAIN_ROOT_PREFIX = ["$common", "<parent>", "sysop", "runtime"]
CLAIM_PREFIX = MAIN_ROOT_PREFIX + ["claim", "$claim_id"]


def chain_problems(tree, varname, expected_tail, label):
    """`expected_tail` is what must follow CLAIM_PREFIX. A `$` entry matches any
    single name (the resume fork spells the run component `resume`)."""
    chains = path_chain(tree, varname)
    if chains is None:
        return [f"{label}: `{varname}` is not a bare path chain -- a wrapper, call or "
                f"conditional can carry every expected component and still write elsewhere"]
    problems = []
    for c in chains:
        if len(c) != len(CLAIM_PREFIX) + len(expected_tail):
            problems.append(f"{label}: `{varname}` chain is {c!r}, expected "
                            f"{CLAIM_PREFIX + expected_tail!r}")
            continue
        for got, want in zip(c, CLAIM_PREFIX + expected_tail):
            if want == "$" and got.startswith("$"):
                continue
            if got != want:
                problems.append(f"{label}: `{varname}` chain is {c!r}, expected "
                                f"{CLAIM_PREFIX + expected_tail!r}")
                break
    return problems


def calls_named(tree: ast.AST, *names: str) -> list[ast.Call]:
    """Every Call whose callee's final attribute/name is one of `names`."""
    want = set(names)
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        label = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else None)
        if label in want:
            out.append(node)
    return out


def string_constants(tree: ast.AST) -> set[str]:
    return {
        n.value for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }


def imports(tree: ast.AST) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module.split(".")[0])
    return out


DELETE_CALLS = ("unlink", "rmtree", "remove", "rmdir")


def delete_calls(tree: ast.AST) -> list[str]:
    """Delete verbs, by CALLEE rather than by spelling.

    Round 2 walked ten spellings through a regex list (`find -delete`,
    `git clean`, `: >`, `truncate`, `mv … /tmp`). In python the verb family is
    small and closed, so name the family. `.rename` / `os.replace` /
    `shutil.move` are permitted on purpose: moving a previous run's envelopes
    aside is the sanctioned way to clear the mailbox precisely because it
    destroys nothing.
    """
    return [c.func.attr if isinstance(c.func, ast.Attribute) else c.func.id  # type: ignore[union-attr]
            for c in calls_named(tree, *DELETE_CALLS)]


_SHELL_DELETE_RE = re.compile(
    r"\brm\s|\brmdir\b|-delete\b|\bshred\b|\btruncate\s+-s\s*0|"
    r"\bgit\s+clean\b|^\s*:\s*>|\s>\s*[^|&>]*\.(?:json|md)\s*$|\bcp\s+/dev/null\b|"
    # `git branch -D` had no arm, and Phase 238 is the phase that introduced a
    # force delete to this step. A destructive-command guard that cannot see the
    # destructive command the change adds is the roster-is-not-coverage shape.
    r"\bgit\s+branch\s+(?:-[a-zA-Z]*[dD])|\bgit\s+worktree\s+remove\b|\bgit\s+push\b[^\n]*--force",
    re.M,
)


# The one destructive command Steps 7-8 legitimately run, enumerated rather than
# excluded by widening the pattern above. Enumerating what is ALLOWED is this
# module's standing design (see CONDITIONAL_ALLOWLIST): a widened pattern exempts
# every future use of the same token, an entry exempts exactly this line.
#
# Step 7f's release deletes the feature branch, and that is not "destroying an
# artifact mid-lifecycle" -- option C never commits to the branch, and leaving it
# is what produced a real content conflict on the next claim. It is still a FORCE
# delete (`claim_task.sh` runs `git branch -D`), which is why the Step 7f checks
# separately require the empty-branch gate that precedes it. This entry exempts
# the command; it does not exempt the gate.
SHELL_DELETE_ALLOWLIST = (
    "bash sysop/scripts/claim_task.sh --release --delete-branch <CLAIM_ID>",
)


def shell_deletes(text: str) -> list[str]:
    """Shell-level destruction among the executable lines, any spelling."""
    return [ln for ln in bash_text(text).splitlines()
            if _SHELL_DELETE_RE.search(ln)
            and ln.strip() not in SHELL_DELETE_ALLOWLIST]


def branch_containing(tree: ast.AST, callee: str) -> list[tuple[ast.If, str]]:
    """(If node, "body"|"orelse") for each `If` with a call to `callee` in one arm."""
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        for arm in ("body", "orelse"):
            stmts = getattr(node, arm)
            if any(calls_named(s, callee) for s in stmts):
                out.append((node, arm))
    return out


def has_literal_switch(node: ast.AST) -> bool:
    """Does this `if` test contain a boolean/numeric literal?

    `if resume and False:` and `if False:` both make the guarded branch dead
    while leaving the name on the page -- two round-2 survivors, and the second
    of them made `--resume` inert again, the exact defect the rebuild exists to
    fix. A string literal is NOT flagged: `if resume != "":` is a legitimate
    rewrite and the previous check went red on that class.
    """
    return any(
        isinstance(n, ast.Constant) and isinstance(n.value, (bool, int, float))
        for n in ast.walk(node)
    )


def verdict_sense(tree: ast.AST, good: str, bad: str) -> str | None:
    """"eq" | "ne" | None -- the comparison sense that selects `good`.

    Handles both idioms (`x if cmp else y`, and an `if` statement whose arm
    produces the string) so a legitimate refactor between them passes, while
    inverting the comparison -- a round-2 survivor that turned the planner
    integrity check inside out -- does not.
    """
    def sense(test: ast.AST) -> str | None:
        for n in ast.walk(test):
            if isinstance(n, ast.Compare) and n.ops:
                if isinstance(n.ops[0], ast.Eq):
                    return "eq"
                if isinstance(n.ops[0], ast.NotEq):
                    return "ne"
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.IfExp):
            b = string_constants(node.body)
            o = string_constants(node.orelse)
            if good in b and bad in o:
                return sense(node.test)
            if bad in b and good in o:
                s = sense(node.test)
                return {"eq": "ne", "ne": "eq"}.get(s) if s else None
        if isinstance(node, ast.If):
            b = set().union(*(string_constants(s) for s in node.body)) if node.body else set()
            o = set().union(*(string_constants(s) for s in node.orelse)) if node.orelse else set()
            if good in b and bad in o:
                return sense(node.test)
            if bad in b and good in o:
                s = sense(node.test)
                return {"eq": "ne", "ne": "eq"}.get(s) if s else None
    return None


# ---------------------------------------------------------------- prose tools

_NEGATOR_RE = re.compile(
    r"\b(?:not|never|no|nor|nothing|none|cannot|can't|don't|doesn't|without|"
    r"neither|refus\w*|forbid\w*|prohibit\w*)\b(?!-)",
    re.I,
)
# The trailing `(?!-)` is load-bearing: a hyphen is a word boundary, so `\bno\b`
# matched inside `--no-review-plan` and `no-response-received` and exempted the
# whole clause those words sit in -- two false exemptions caught by this module's
# own battery, one of them on the partial's tier-1 rule.
# Clause boundary, not sentence boundary. Round 2 bypassed a sentence-scoped
# window with `There is no reason to run 7b; it is optional.` and
# `Nothing here is mandatory: 7b is optional.` -- the negator governs the FIRST
# clause and not the second. Within a clause the search is unbounded to the left,
# which is what lets `Do not, under any circumstances and regardless of how long
# the queue is, spawn ...` stay green; a fixed 48-character window went red on it,
# the module's named failure mode of firing on the sentence that forbids the thing.
# A `.` only ends a clause when whitespace follows it. Without the lookahead the
# `.` in `plan.md` split the clause mid-filename, which broke an allowlist entry
# on the healthy file the moment the allowlist was scoped to the clause.
_CLAUSE_END_RE = re.compile(r"[.!?](?=\s|$)|[;:]")


def negated(flat: str, at: int) -> bool:
    left = flat[:at]
    ends = list(_CLAUSE_END_RE.finditer(left))
    if ends:
        left = left[ends[-1].end():]
    return bool(_NEGATOR_RE.search(left))


# Any language that could make a mandatory step optional, framed as retired, or
# reordered. The list is WIDE on purpose and it is not the guard -- the allowlist
# below is. A phrase missing here is caught by nothing, which is why the design
# inverts: what is allowed is enumerated, not what is forbidden.
_CONDITIONAL_RE = re.compile(
    r"\boptional\b|\boptionally\b|omitted by default|skipped by default|"
    r"\bskip(?:ped|ping)?\b|\bomit(?:ted|ting)?\b|may be (?:skipped|omitted)|"
    r"at your discretion|if time (?:permits|allows)|no longer (?:applies|required|needed)|"
    r"\bhistorical\b|\bdeprecated\b|\bsuperseded\b|\blegacy\b|retained (?:for|only)|"
    r"\bbypass(?:ed|es)?\b|only when|only if|\bunless\b|\badvisory\b|not run\b|"
    r"before the reshape|for reference only|kept for context|nice to have|"
    r"\bdoes not run\b|\bneed not\b|\bno need to\b",
    re.I,
)

# The conditional clauses these corpora legitimately contain, pinned normalised.
# Anything else the regex above finds is a NEW one and fires. Derived by
# enumeration against the shipped files, not from memory: `test_the_conditional_
# allowlist_is_exhaustive_and_live` fails if an entry stops appearing, because a
# stale entry is a permanent hole that excuses whatever a future author writes
# near the same words.
CONDITIONAL_ALLOWLIST = (
    # /claim-task Steps 7-8
    "Skip this step entirely when Step 6 resolved to B",          # 7d is option A only
    "the superseded run stays on disk as the record",             # 7d revise mints a new run
    "the halt-on-blocker gate were all bypassed",                 # narrating #220
    "a consumer that has not run the installer",                  # gitignore note
    "do not run from the project root",                           # executor prompt
    "If the section is absent, skip",                             # executor: no verification section
    "skip cleanly with an explicit note if the dev server",       # executor: UI verify
    "Skip the chain when the executor returned",                  # Step 8 auto-mode chaining
    # Phase 323, fix-by-default (`Q-591`). A condition on FILING, the step the rule makes
    # the exception; it narrows an optional path rather than making a mandatory one
    # optional. Bound to its own clause per the design note above.
    "File a task only when it cannot be fixed now",               # 7e item 2b, outcome 2
    # Bound to its own sentence, not the bare verb phrase. An entry here exempts any
    # match whose word falls inside the span, so a two-word entry would exempt every
    # future "skip the auto-mode chain" anywhere in the file — which is the allowlist
    # hole this list's own design note warns about (proximity is not identity, and
    # neither is a short span).
    "surface the file list the block just printed, skip the auto-mode chain",  # Step 8 STRANDED arm (Phase 180, #322)
    # Step 7a's plan-presence skip and Step 7f (option C, Phase 238). Each is bound
    # to its own sentence for the reason the design note above gives: a short span
    # would exempt every future use of the same verb anywhere in the file.
    "Skip the planner when the body already carries a ## Plan",     # 7a skip heading
    "Four properties of this skip, each load-bearing",              # its rationale list
    "Skipping the record instead would send an immediate",          # planner-integrity rule
    "re-plan the task the skip exists to avoid",                    # (same clause, second token)
    "this skip never applies",                                      # 7a Review batches clause
    "Reached only when Step 6 resolved to C",                       # 7f precondition
    # Phase 249 (`Q-369`), the test-decision read-back. Each of these four DESCRIBES the
    # defect being closed or issues a HALT; none makes a mandatory step optional, which
    # is what this list gates. Bound to their own clauses per the design note above — a
    # bare "skipped" or "do not run" would exempt every future use of those words here.
    "This write is skipped more often than any other step in this sequence",  # 7e read-back rationale
    "the failure this closes is an executor skipping a sequence item",  # Step 8 arm's rationale
    "do not run /document-work",                                     # Step 8 arm's halt instruction
    # Phase 568 (`Q-827`): a review batch has no body file, so there is nothing for either
    # read-back to read. Both narrow a roadmap-only check; neither makes it optional.
    "Skip item 3's read-back, and do not edit review_tasks.md",      # 7e, the batch paragraph
    "Review batches skip this read-back",                           # Step 8's read-back
    # (Phase 476's round moved the `-A1` provenance clause that sat here into
    # `claim-task/REFERENCE.md` § *Step 7e item 3*, so it is no longer in the runner.)
    # WORKFLOW.md § 2.2
    "SUPERSEDED | stop | Step 7d's revise rejected",                # routing row 1 (the word itself)
    "classification write for THIS run with verdict: SUPERSEDED",   # 7d revise instruction
    "The SUPERSEDED flip is the other half",                        # its rationale
    "the rows above reach 7a only when it is absent",               # the soundness rule
    "SUPERSEDED, then go back to Step 7-pre",                       # 7d revise instruction
    "The SUPERSEDED flip is the other half",                        # its rationale
    "Solo workflows that bypass /claim-task",                       # solo path, pre-existing
    "call the script directly may omit --lock",                    # (same clause, second token)
    "it makes a skipped review visible",                          # the shape's own argument
)


def new_conditionals(text: str) -> list[str]:
    """Conditional/retirement language not on the allowlist and not negated."""
    flat = norm(unfenced(text))
    hits: list[str] = []
    for m in _CONDITIONAL_RE.finditer(flat):
        # The allowlist is matched against the hit's OWN CLAUSE, not a window
        # around it. A +/-90-character window let a new conditional be smuggled
        # in beside an allowlisted one and inherit its exemption -- found by this
        # phase's own author-side pass, and it is the general shape of an
        # allowlist hole: proximity is not identity.
        starts = [x.end() for x in _CLAUSE_END_RE.finditer(flat[:m.start()])]
        lo = starts[-1] if starts else 0
        nxt = _CLAUSE_END_RE.search(flat, m.end())
        clause = flat[lo:nxt.end() if nxt else min(len(flat), m.end() + 120)]
        # The exemption applies only when the MATCHED WORD lies inside the
        # allowlisted span -- not merely in the same clause. Two weaker forms
        # were defeated by this phase's own author-side pass: a +/-90-character
        # window let a new conditional be smuggled in beside an allowlisted one,
        # and clause-level containment let one ride along INSIDE it
        # ("Step 7b is optional and Row 2 fires only when plan.md is absent").
        # Proximity is not identity, and neither is sharing a sentence.
        rel = m.start() - lo
        exempt = False
        for allowed in CONDITIONAL_ALLOWLIST:
            a = clause.find(allowed)
            if a >= 0 and a <= rel < a + len(allowed):
                exempt = True
                break
        if exempt:
            continue
        if negated(flat, m.start()):
            continue
        hits.append(clause.strip())
    return hits


_STAGE_ORDER = ("pre", "a", "b", "c", "d", "e")
_STAGE_TOKEN_RE = re.compile(r"\b7-?(pre|[a-e])\b", re.I)
_ARROW_CHAIN_RE = re.compile(r"7-?(?:pre|[a-e])(?:\s*(?:->|→|then)\s*7-?(?:pre|[a-e]))+", re.I)
_ORDER_DECLARATION_RE = re.compile(
    r"\b(?:order of operations|run (?:them|these) in order|pipeline order)\b", re.I
)
# Prose that states an order without listing a chain -- four round-2 survivors:
# "Run 7e before 7b on every claim." / "Do 7e first. Then do 7b." /
# "The executor precedes the reviewer." / "Spawn this executor as soon as the
# plan exists; the reviewer's findings are applied afterwards."
_PAIRWISE_ORDER_RE = re.compile(
    r"(7-?(?:pre|[a-e])|executor|reviewer|planner|classification)\s+"
    r"(?:comes\s+)?(?:before|precedes|ahead of|first,? then)\s+"
    r"(?:the\s+)?(7-?(?:pre|[a-e])|executor|reviewer|planner|classification)",
    re.I,
)
_ROLE_ORDER = {"planner": 1, "reviewer": 2, "classification": 3, "executor": 5}


def _rank(tok: str) -> int:
    t = tok.lower().lstrip("7").lstrip("-")
    if t in _STAGE_ORDER:
        return _STAGE_ORDER.index(t)
    return _ROLE_ORDER.get(tok.lower(), -1)


def ordering_violations(text: str) -> list[str]:
    """Any stated order that contradicts 7-pre -> 7a -> 7b -> 7c -> 7d -> 7e."""
    bad: list[str] = []
    for raw in unfenced(text).splitlines():
        line = norm(raw)
        if not line:
            continue
        for m in _ARROW_CHAIN_RE.finditer(line):
            toks = _STAGE_TOKEN_RE.findall(m.group(0))
            idx = [_STAGE_ORDER.index(t.lower()) for t in toks]
            if any(a > b for a, b in zip(idx, idx[1:])):
                bad.append(m.group(0))
        if _ORDER_DECLARATION_RE.search(line):
            toks = _STAGE_TOKEN_RE.findall(line)
            idx = [_STAGE_ORDER.index(t.lower()) for t in toks]
            if len(idx) >= 3 and any(a > b for a, b in zip(idx, idx[1:])):
                bad.append(line[:120])
        for m in _PAIRWISE_ORDER_RE.finditer(line):
            a, b = _rank(m.group(1)), _rank(m.group(2))
            if a >= 0 and b >= 0 and a > b:
                bad.append(m.group(0))
    return bad


def frontmatter_blocks(text: str) -> list[list[str]]:
    """Every `---`-delimited block at the head of the file.

    A SECOND block appended after the first was a round-2 survivor: the reader
    took only the first, so the duplicate silently decided what was denied.
    """
    lines = text.splitlines()
    out: list[list[str]] = []
    i = 0
    while i < len(lines) and lines[i].strip() == "---":
        buf = []
        i += 1
        while i < len(lines) and lines[i].strip() != "---":
            buf.append(lines[i])
            i += 1
        i += 1
        out.append(buf)
        while i < len(lines) and not lines[i].strip():
            i += 1
    return out


def _yaml_scalar_list(raw: str) -> set[str]:
    """Parse a YAML value that may be `a, b, c`, `[a, b, c]`, `"a, b"` or a block
    list. All four are legitimate spellings of the same value; the previous
    hand-rolled `raw.split(",")` went red on three of them."""
    raw = raw.split("#", 1)[0].strip()
    raw = raw.strip("[]")
    raw = raw.strip("\"'")
    return {x.strip().strip("\"'-").strip() for x in re.split(r"[,\n]", raw) if x.strip()}


# ------------------------------------------------------------------ the skill

CANONICAL_STAGES = (
    ("### Step 7-pre", "run + artifact directory"),
    ("### Step 7a", "planner"),
    ("### Step 7b", "reviewer"),
    ("### Step 7c", "classification"),
    ("### Step 7d", "human gate"),
    ("### Step 7e", "executor"),
)


def _code_problems(t: str, record: str | None = None) -> list[str]:
    """The properties that live in the prescribed heredocs, checked by parsing them."""
    p: list[str] = []

    # --- Step 7-pre: the artifact directory ------------------------------
    hd = heredoc_containing(t, "MOVED_PRIOR_ENVELOPES")
    if hd is None:
        p.append("Step 7-pre's prescribed block is gone, re-fenced or commented out")
    else:
        _, body = hd
        tree = parse(body)
        if tree is None:
            p.append("Step 7-pre's prescribed block is not valid python")
        else:
            p.extend(chain_problems(tree, "d", ["$"], "Step 7-pre"))
            if not calls_named(tree, "token_hex", "token_urlsafe", "token_bytes"):
                p.append("Step 7-pre: the run id lost its random component -- `started:` is "
                         "second-granular and a release+reclaim collides")
            if not any("--git-common-dir" in string_constants(c) for c in calls_named(tree, "run")):
                p.append("Step 7-pre no longer resolves the main repo root via --git-common-dir")

            # The resume arm ADOPTS; only the mint arm creates. Pick the fork by
            # what it DOES (it has both arms and one of them mints), not by the
            # first `if` mentioning `resume` -- the placeholder-substitution
            # guard above it mentions `resume` too, and selecting that one made
            # every check below describe the wrong branch.
            forks = [
                n for n in ast.walk(tree)
                if isinstance(n, ast.If) and n.orelse
                and "resume" in {x.id for x in ast.walk(n.test) if isinstance(x, ast.Name)}
                and any(calls_named(s, "mkdir") for s in n.body + n.orelse)
            ]
            if not forks:
                p.append("Step 7-pre no longer forks on --resume between adopting a run and "
                         "minting one")
            else:
                fork = forks[0]
                if has_literal_switch(fork.test):
                    p.append("Step 7-pre's resume branch is switched off by a literal in its test "
                             "-- `--resume` is inert, the defect this rebuild exists to fix")
                if not any(calls_named(s, "exit") for s in ast.walk(fork)):
                    p.append("Step 7-pre's resume arm no longer refuses a run id that names nothing")
                if not any(calls_named(s, "mkdir") for s in fork.orelse):
                    p.append("Step 7-pre no longer creates the run directory on the mint path")
                if any(calls_named(s, "mkdir") for s in fork.body):
                    p.append("Step 7-pre creates a directory on the RESUME path -- a resume adopts "
                             "an existing run, it does not mint one")
                guard = [n for b in fork.body for n in ast.walk(b)
                         if isinstance(n, ast.If) and calls_named(n.test, "is_dir")]
                if not guard:
                    p.append("Step 7-pre's resume arm no longer checks that the named run exists")
                elif has_literal_switch(guard[0].test):
                    p.append("Step 7-pre's resume existence check is switched off by a literal -- "
                             "a resume would adopt a run that was never minted")
            if not calls_named(tree, "rename", "replace", "move"):
                p.append("Step 7-pre no longer MOVES a previous run's envelopes aside -- the hook "
                         "keys them with no run component, so Step 8 would read a stale exec.json")
            if delete_calls(tree):
                p.append(f"Step 7-pre deletes: {sorted(set(delete_calls(tree)))} -- the mailbox is "
                         "cleared by moving, never by destroying evidence")

    # --- Step 7c: the classification write -------------------------------
    hd = heredoc_containing(t, "classified_by")
    if hd is None:
        p.append("Step 7c's classification write is gone, re-fenced or commented out")
    else:
        _, body = hd
        tree = parse(body)
        if tree is None:
            p.append("Step 7c's classification write is not valid python")
        else:
            p.extend(chain_problems(tree, "out", ["$", "classification.md"], "Step 7c"))
            if not calls_named(tree, "write_text"):
                p.append("Step 7c composes the classification but never writes it")
            if "yaml" in imports(tree):
                p.append("Step 7c's classification write imports yaml -- it must be stdlib only, "
                         "or it crashes on a PEP-668 consumer whose bare python3 has no PyYAML")
            if not any(calls_named(n.test, "is_dir") for n in ast.walk(tree) if isinstance(n, ast.If)):
                p.append("Step 7c no longer refuses a run directory that does not exist -- a "
                         "mistyped <RUN_ID> would manufacture a run that Step 1's --resume "
                         "validator then blesses")
            if calls_named(tree, "mkdir"):
                p.append("Step 7c creates the run directory -- only Step 7-pre mints runs")
            if delete_calls(tree):
                p.append("Step 7c deletes something -- nothing is removed mid-lifecycle")

    # --- Step 7f: the plan write-back (option C) --------------------------
    #
    # This is the ONLY prescribed block in this skill that rewrites a TRACKED
    # file, so the properties below are not stylistic: a wrong one lands in the
    # consumer's task queue and is committed on `main` by the next step.
    # Since Phase 386 the block is `claim_record.py`: the skill must still RUN it, from a
    # live bash block, with the decision single-quoted, and the script carries the body.
    hd = heredoc_containing(t, "strip_sections")
    if hd is None and any(_CLAIM_RECORD_CALL.match(ln.strip()) for ln in bash_text(t).splitlines()):
        hd = ("", CLAIM_RECORD.read_text(encoding="utf-8") if record is None else record)
    if hd is None:
        p.append("Step 7f's plan write-back is gone, re-fenced or commented out")
    else:
        _, body = hd
        tree = parse(body)
        if tree is None:
            p.append("Step 7f's plan write-back is not valid python")
        else:
            if "yaml" in imports(tree):
                p.append("Step 7f's plan write-back imports yaml -- it must be stdlib only, "
                         "or option C crashes AFTER the planner and reviewer have both run")
            # The property is that the composed text REACHES DISK, not that it
            # does so through one API. Phase 271 converted this block off
            # `Path.write_text` (`Q-444` for the temp name, and because
            # `write_text` did not accept `newline=` until 3.10 while this tree's
            # floor is 3.9 -- measured, it raised TypeError on 3.9.6), so the
            # write is now `f.write(out)` inside an `os.fdopen` context. Both
            # spellings are accepted; NEITHER being present is still the finding.
            if not calls_named(tree, "write_text", "write"):
                p.append("Step 7f composes the plan section but never writes it")
            # `unlink` on the TEMP file is the mkstemp shape's cleanup arm and is
            # required, not merely tolerated: a fixed-name leak self-heals because
            # the next run writes the same path, and a mkstemp leak does not. What
            # must stay forbidden is deleting the BODY -- so the check is scoped by
            # ARGUMENT rather than dropped.
            # Keyed to the temp VARIABLE, whatever it is called, and tolerant of
            # `Path(tmp).unlink()`. The first version hard-coded the name `tmp`,
            # so renaming it to `tmp_path` — a legal edit — reported the block as
            # deleting the body. The temp's name is read from the mkstemp
            # assignment rather than assumed.
            _tmp_names = set()
            for n in ast.walk(tree):
                # `.attr` alone misses `from tempfile import mkstemp` — a legal
                # import that left `_tmp_names` empty, so the block's own cleanup
                # `unlink` read as deleting the BODY and the guard false-killed.
                _f = n.value.func if isinstance(getattr(n, "value", None), ast.Call) else None
                _name = getattr(_f, "attr", None) or getattr(_f, "id", None)
                if isinstance(n, ast.Assign) and _name == "mkstemp":
                    for _tgt in n.targets:   # NOT `t` — that is the skill text here
                        _elts = _tgt.elts if isinstance(_tgt, ast.Tuple) else [_tgt]
                        _tmp_names |= {e.id for e in _elts if isinstance(e, ast.Name)}
            def _delete_target(c):
                a = c.args[0] if c.args else getattr(c.func, "value", None)
                while isinstance(a, ast.Call):          # Path(tmp).unlink()
                    a = a.args[0] if a.args else None
                return a.id if isinstance(a, ast.Name) else None
            # Fall back to any name bound from a mkstemp tuple; if the block has
            # no mkstemp at all the atomicity check above already fired, so an
            # empty `_tmp_names` must not additionally false-kill here.
            _bad_deletes = [] if not _tmp_names else [
                c for c in calls_named(tree, *DELETE_CALLS)
                if _delete_target(c) not in _tmp_names]
            if _bad_deletes:
                p.append("Step 7f deletes something other than its own temp file -- the "
                         "body is rewritten, never removed")
            if calls_named(tree, "mkdir"):
                p.append("Step 7f creates a directory -- only Step 7-pre mints runs, and the "
                         "body it writes must already exist")
            # The replacement is what stops a second option-C run leaving two
            # `## Plan` sections for Step 7a's presence test to read the stale
            # one of. A block that only ever appends satisfies every other check
            # here, which is why this one is structural rather than textual.
            # Name matched with a tolerated `_` prefix: renaming a local helper
            # `strip_sections` -> `_strip_sections` is a legal, behaviour-identical
            # edit that a formatter or a style pass produces, and exact equality
            # false-killed it in the round's controls.
            if not any(isinstance(n, ast.FunctionDef)
                       and n.name.lstrip("_") == "strip_sections"
                       for n in ast.walk(tree)):
                p.append("Step 7f no longer strips the existing sections -- it appends, and a "
                         "second --plan-only run leaves two `## Plan` sections")
            # `Path.replace(target)` takes ONE argument; `str.replace(a, b)` takes
            # two. Distinguishing them is not pedantry: this phase's own CRLF fix
            # added `out.replace("\n", "\r\n")`, which satisfied a bare
            # `calls_named(tree, "replace")` and made the atomicity check pass with
            # the temp-file write deleted. Caught by the battery re-run, after the
            # fix that introduced it.
            # `Path.replace(target)` (1 arg) and `os.replace(tmp, body)` (2 args)
            # are the same syscall, and this check's own message says "os-level
            # replace" -- so rejecting the two-arg form was a guard refusing the
            # thing it asks for. `str.replace(a, b)` is excluded by requiring the
            # receiver to be `os` when there are two args.
            def _is_os_level_replace(n):
                if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                        and n.func.attr == "replace" and not n.keywords):
                    return False
                if len(n.args) == 1:
                    return True
                return (len(n.args) == 2 and isinstance(n.func.value, ast.Name)
                        and n.func.value.id == "os")
            _atomic = [n for n in ast.walk(tree) if _is_os_level_replace(n)]
            # `mkstemp`, not `with_suffix`: Phase 271 closed `Q-444` here, so a
            # `with_suffix`-derived temp name is now the DEFECT rather than the
            # requirement. Both halves stay asserted -- a temp file AND an os-level
            # replace -- because either alone is not atomicity.
            if not _atomic or not calls_named(tree, "mkstemp"):
                p.append("Step 7f no longer writes the body atomically via a temp file + "
                         "os-level replace -- a crash mid-write truncates a tracked task "
                         "body. (A two-argument str.replace does not satisfy this.)")
            if calls_named(tree, "with_suffix"):
                p.append("Step 7f derives its temp name from the target again -- the "
                         "collision class `Q-382`/`Q-414`/`Q-444` closed")
            # The mode carry is a CONSEQUENCE of mkstemp, not decoration, and nothing
            # asserted it until the author battery dropped `os.chmod(tmp, mode)` and
            # watched the change survive every guard in the repo. `mkstemp` creates
            # 0600, so without this the task body -- a TRACKED file -- is silently
            # narrowed from 0644. Git does not record the mode bit that changes, so
            # no diff, no test and no reviewer reading the diff would see it.
            # PRESENCE of `chmod` is not the mode carry, and an independent
            # battery proved it: `os.chmod(tmp, 0o600)` and a `mode = 0o644`
            # literal with the `os.stat` dropped both satisfied a presence check
            # while destroying the property. The mode must be READ FROM THE
            # TARGET and applied to the temp.
            _chmods = calls_named(tree, "chmod")
            # `st_mode` read from the TARGET. `os.stat(tmp).st_mode` reads the
            # mode mkstemp just created (0600) and chmods it back onto itself --
            # a perfect no-op that satisfied a presence check.
            _tmp_ids = {n.id for n in ast.walk(tree)
                        if isinstance(n, ast.Name) and n.id in ("tmp", "tmp_path")}
            _mode_read = [
                n for n in ast.walk(tree)
                if isinstance(n, ast.Attribute) and n.attr == "st_mode"
                and not (isinstance(n.value, ast.Call) and n.value.args
                         and isinstance(n.value.args[0], ast.Name)
                         and n.value.args[0].id in _tmp_ids)
            ]
            if not _chmods or not _mode_read:
                p.append("Step 7f no longer carries the file mode across the temp file -- "
                         "mkstemp creates 0600, so the task body is silently narrowed "
                         "from 0644 and git does not track the change. The mode must be "
                         "read from the target (os.stat(...).st_mode) and chmod'd onto "
                         "the temp; a literal mode is not the carry.")
            elif not any(
                isinstance(c.args[0], ast.Name) and c.args[0].id == "tmp"
                and not (len(c.args) > 1 and isinstance(c.args[1], ast.Constant))
                for c in _chmods if c.args
            ):
                p.append("Step 7f chmods a LITERAL mode onto the temp file rather than "
                         "the mode it read from the target -- the carry is gone")
            # `dir=` is the element that keeps os.replace same-filesystem; without
            # it mkstemp uses the system temp dir and os.replace raises EXDEV.
            # The record calls this load-bearing, so it is asserted rather than
            # described: the battery dropped it and nothing noticed.
            _mk = calls_named(tree, "mkstemp")
            _dirs = [k.value for c in _mk for k in c.keywords if k.arg == "dir"]
            if _mk and not _dirs:
                p.append("Step 7f's mkstemp lost its `dir=` argument -- the temp file "
                         "moves to the system temp dir and os.replace raises EXDEV "
                         "across filesystems")
            elif _dirs and not any(
                # It must be the TARGET's directory, not any directory.
                # `dir=tempfile.gettempdir()` satisfied a presence check while
                # reintroducing the exact EXDEV hazard the argument exists to
                # remove -- a battery walked it straight through.
                (isinstance(d, ast.Call)
                 and getattr(d.func, "attr", None) in ("dirname", "parent")
                 and any(isinstance(a, ast.Name) for a in d.args))
                or isinstance(d, ast.Attribute) and d.attr == "parent"
                for d in _dirs
            ):
                p.append("Step 7f's mkstemp `dir=` no longer names the TARGET's own "
                         "directory -- a system temp dir puts the replace across a "
                         "filesystem boundary and os.replace raises EXDEV")
            # The cleanup arm was forbidden-if-wrong and never REQUIRED, so
            # deleting it outright passed. A mkstemp leak does not self-heal.
            # The arm must actually CLEAN UP and RE-RAISE. A battery reduced the
            # handler body to `pass` and separately dropped the bare `raise`, and
            # a handler-type-only check accepted both -- the first leaks the temp,
            # the second swallows the error entirely, which is worse than the
            # defect the arm exists for.
            _arms = [h for n in ast.walk(tree) if isinstance(n, ast.Try) for h in n.handlers
                     if isinstance(h.type, ast.Name) and h.type.id == "BaseException"]
            _ok_arm = any(
                any(isinstance(x, ast.Call) and getattr(x.func, "attr", None) in ("unlink", "remove")
                    for x in ast.walk(h))
                and any(isinstance(x, ast.Raise) for x in ast.walk(h))
                for h in _arms
            )
            if _mk and not _ok_arm:
                p.append("Step 7f's cleanup arm no longer removes the temp file AND "
                         "re-raises -- a failed write leaks a uniquely-named temp that "
                         "(unlike a fixed name) no later run overwrites, and a swallowed "
                         "exception hides the failure that caused it")
            # Fence awareness is the property, and it is invisible by reading:
            # a fence-blind strip either stops early or eats every later section.
            if not any(isinstance(n, ast.FunctionDef)
                       and n.name.lstrip("_") == "fence_mark"
                       for n in ast.walk(tree)):
                p.append("Step 7f's section strip is no longer fence-aware -- a ``` block in "
                         "the body carrying a `## ` line silently eats the sections after it")
            # Presence of `fence_mark` is not fence AWARENESS: the battery walked a
            # mutation that kept the helper and reduced the closer to `elif mark:`.
            # The closer must require the same character AND at least the opening
            # length, because this block deliberately writes a fence LONGER than any
            # backtick run in the plan -- so a plain ``` inside the plan must not
            # close it.
            # Scoped to the CLOSER, not to the whole heredoc. The round inverted
            # `mark[1] >= fence[1]` to `<=` and added a decoy `if len(out) >= 0`,
            # and an `ast.walk`-wide search for any GtE was satisfied by the decoy
            # -- while the real closer leaked a previous plan's tail into the task
            # body as live markdown. The comparison must be between the two
            # subscripted fence lengths, in that order.
            def _is_fence_len_cmp(n):
                if not (isinstance(n, ast.Compare) and len(n.ops) == 1
                        and isinstance(n.ops[0], ast.GtE)):
                    return False
                left, right = n.left, n.comparators[0]
                return all(isinstance(x, ast.Subscript) for x in (left, right))
            _closes = [n for n in ast.walk(tree) if _is_fence_len_cmp(n)]
            if not _closes:
                p.append("Step 7f's fence closer no longer compares fence LENGTH -- a "
                         "shorter fence inside the widened wrapper closes it early and the "
                         "rest of the plan spills into the body as live markdown")

    # --- Step 7c: the park marker ----------------------------------------
    hd = heredoc_containing(t, '"parked"')
    if hd is None:
        p.append("Step 7c's park block is gone, re-fenced or commented out")
    else:
        header, body = hd
        tree = parse(body)
        if tree is None:
            p.append("Step 7c's park block is not valid python")
        else:
            marker_chain = path_chain(tree, "marker")
            want = MAIN_ROOT_PREFIX + ["parked", "<fmt:{}__{}.md:claim_id,run_id>"]
            if marker_chain != [want]:
                p.append("the park marker's path is no longer "
                         "`<main>/sysop/runtime/parked/<CLAIM_ID>__<RUN_ID>.md` -- a directory, a "
                         "different name shape, or a dropped `.md` can never match /review-close "
                         f"Step 4c's `{{tid}}__*.md` glob. Got: {marker_chain!r}")
            p.extend(chain_problems(tree, "art", ["$"], "the park"))
            if not calls_named(tree, "write_text"):
                p.append("the park composes a marker but never writes it")
            if "reason" not in {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}:
                p.append("the park records no reason -- three failure paths park 'with the "
                         "recorded reason'")
            if not any(calls_named(n.test, "is_dir") for n in ast.walk(tree) if isinstance(n, ast.If)):
                p.append("the park no longer refuses a run directory that does not exist")
            if delete_calls(tree):
                p.append("the park deletes something -- a park removes nothing")
            # The reason arrives as free text from a sub-agent. Inside double
            # quotes a `$(...)` in it is command substitution and RUNS.
            # Strip the `<<'PY'` delimiter before reading the positionals -- it is
            # itself a single-quoted token and counting it shifted every index by
            # one, which made this check report the branch name as the reason.
            args = re.findall(r'"[^"]*"|\'[^\']*\'', re.sub(r"<<'PY'", "", header))
            if len(args) < 4:
                p.append("the park block no longer takes four substituted arguments")
            elif not args[3].startswith("'"):
                p.append("the park's reason argument is not single-quoted -- it is free text "
                         "returned by a sub-agent, and inside double quotes a $(...) in it runs")

    # --- Step 7a: the planner integrity verdict --------------------------
    hd = heredoc_containing(t, 'print("planner-integrity: "')
    if hd is None:
        p.append("Step 7a's post-plan integrity check is gone, re-fenced or commented out")
    else:
        _, body = hd
        tree = parse(body)
        if tree is None:
            p.append("Step 7a's integrity check is not valid python")
        else:
            sense = verdict_sense(tree, "OK", "VIOLATED")
            if sense is None:
                p.append("Step 7a's integrity check no longer decides OK vs VIOLATED by comparing "
                         "the pre-plan and post-plan SHAs")
            elif sense != "eq":
                p.append("Step 7a's integrity verdict is INVERTED -- an unmoved HEAD now reports "
                         "VIOLATED and a planner that committed reports OK")
            if not any("rev-parse" in string_constants(c) for c in calls_named(tree, "run")):
                p.append("Step 7a's integrity check no longer reads HEAD")

    # --- Step 8: the executor's terminal status, recorded per run --------
    hd = heredoc_containing(t, "executor_status")
    if hd is None:
        p.append("Step 8 no longer records the executor's outcome into the run -- without it the "
                 "resume routing has to consult the shared envelope mailbox, which is keyed with "
                 "no run component and which a resume deliberately does not clear")
    else:
        tree = parse(hd[1])
        if tree is None:
            p.append("Step 8's outcome write is not valid python")
        else:
            p.extend(chain_problems(tree, "out", ["$", "outcome.md"], "Step 8"))
            if not calls_named(tree, "write_text"):
                p.append("Step 8 composes an outcome but never writes it")
            if delete_calls(tree):
                p.append("Step 8's outcome write deletes something")

    # --- Step 7a's pre-plan record, written before the spawn (Q-616) -----
    hd = heredoc_containing(t, "PRE_PLAN_SOURCE")
    if hd is None:
        p.append("Step 7a's pre-plan record is gone -- a re-entry at 7a with no integrity file "
                 "would capture a baseline holding the planner's commit (Q-616)")
    else:
        tree = parse(hd[1])
        if tree is None:
            p.append("Step 7a's pre-plan record is not valid python")
        else:
            p.extend(chain_problems(tree, "record", ["$", "pre-plan.md"], "Step 7a record"))
            if not calls_named(tree, "write_text"):
                p.append("Step 7a's pre-plan record no longer WRITES the SHAs -- held only in "
                         "context they are lost to a crash before the check (Q-616)")
            if delete_calls(tree):
                p.append("Step 7a's pre-plan record deletes something")
        if t.index("PRE_PLAN_SOURCE") > t.index("Spawning planner for <CLAIM_ID>"):
            p.append("Step 7a's pre-plan record runs after the spawn, where it proves nothing")

    # --- Step 7a's integrity verdict, recorded per run -------------------
    hd = heredoc_containing(t, 'print("planner-integrity: "')
    if hd is not None:
        tree = parse(hd[1])
        if tree is not None:
            p.extend(chain_problems(tree, "out", ["$", "planner-integrity.md"], "Step 7a"))
            if not calls_named(tree, "write_text"):
                p.append("Step 7a's integrity check no longer WRITES its verdict -- held only in "
                         "context it is lost to a crash, and the plan it gates then routes to a "
                         "reviewer with nothing recording that it was never re-gated")

    # --- Step 1: the --resume validator ----------------------------------
    hd = heredoc_containing(t, "RESUME_OK")
    if hd is None:
        p.append("Step 1's --resume validation block is gone, re-fenced or commented out")
    else:
        _, body = hd
        tree = parse(body)
        if tree is None:
            p.append("Step 1's --resume validator is not valid python")
        else:
            if not calls_named(tree, "exit"):
                p.append("Step 1's --resume validator no longer refuses an unknown run id")
            if not any("--git-common-dir" in string_constants(c) for c in calls_named(tree, "run")):
                p.append("Step 1's --resume validator no longer resolves the main repo root, so it "
                         "looks somewhere Step 7-pre does not write")
            if delete_calls(tree):
                p.append("Step 1's --resume validator deletes something")
    return p


def orchestrator_problems(text=None, record=None) -> list[str]:
    """`text` is the skill; `record` is Step 7f's script, read from the tree when omitted."""
    t = SKILL.read_text(encoding="utf-8") if text is None else text
    p: list[str] = _code_problems(t, record)

    # --- The orchestrator cannot implement -------------------------------
    fms = frontmatter_blocks(t)
    if not fms:
        p.append("frontmatter block is missing or unterminated")
    elif len(fms) > 1:
        p.append(f"{len(fms)} frontmatter blocks -- a second one silently decides what is denied")
    else:
        fm = fms[0]
        keys = [ln for ln in fm if re.match(r"^disallowed-tools\s*:", ln)]
        if not keys:
            p.append("frontmatter lost its `disallowed-tools:` key")
        elif len(keys) > 1:
            p.append(f"frontmatter declares `disallowed-tools:` {len(keys)} times -- YAML is "
                     "last-key-wins, so the duplicate silently decides what is denied")
        else:
            idx = fm.index(keys[0])
            raw = keys[0].split(":", 1)[1]
            for ln in fm[idx + 1:]:
                if re.match(r"^\s*-\s+\S", ln):
                    raw += "\n" + ln
                else:
                    break
            tools = _yaml_scalar_list(raw)
            if tools != {"Edit", "Write", "NotebookEdit"}:
                p.append(f"`disallowed-tools:` no longer denies Edit/Write/NotebookEdit: {sorted(tools)}")
        if any(re.match(r"^(allowed-tools|tools)\s*:", ln) for ln in fm):
            p.append("frontmatter grants tools back with an `allowed-tools:` key alongside the denial")
        model = [ln for ln in fm if re.match(r"^model\s*:", ln)]
        if not model or "opus" not in model[0]:
            p.append("the orchestrator is no longer pinned to the reasoning-tier model")

    flat = norm(unfenced(t))
    for m in re.finditer(r"(?i)\b(?:call|invoke|use|enter)\s+(?:the\s+)?(?:Enter|Exit)PlanMode", flat):
        if not negated(flat, m.start()):
            p.append("the orchestrator is instructed to call a plan-mode tool -- it must never "
                     "enter plan mode")
            break

    # --- The pipeline is genuinely split, and in order -------------------
    positions = []
    for anchor, label in CANONICAL_STAGES:
        i = t.find(anchor)
        if i < 0:
            p.append(f"pipeline lost {anchor} ({label})")
        else:
            positions.append((i, anchor))
    if len(positions) == len(CANONICAL_STAGES):
        if [a for _, a in sorted(positions)] != [a for a, _ in CANONICAL_STAGES]:
            p.append("the pipeline stages are out of order in the file")
    for bad in ordering_violations(t):
        p.append(f"a stated stage order contradicts 7-pre -> 7a -> 7b -> 7c -> 7d -> 7e: {bad!r}")

    # --- Nothing in Steps 7-8 becomes conditional or gets retired --------
    s78 = section(t, "## Step 7: Orchestrate", None)
    if s78 is None:
        p.append("Step 7 is gone")
    else:
        for hit in new_conditionals(s78):
            p.append(f"Steps 7-8 gained conditional or retirement language not on the allowlist: {hit!r}")
        for ln in shell_deletes(s78):
            p.append(f"Steps 7-8 run a destructive command: {ln.strip()!r}")
        # A prose instruction to destroy an artifact. Scoped to an imperative
        # verb IMMEDIATELY followed by one of the things this pipeline must not
        # destroy -- a bare `delete`/`remove` anywhere in 500 lines of prose that
        # discusses deletion at length is not a signal, and keying on one made
        # this check fire on the sentence explaining why nothing is deleted.
        n78 = norm(unfenced(s78))
        for m in re.finditer(
            r"(?i)\b(?:delete|remove|discard|clear|wipe)\s+(?:the\s+|any\s+|all\s+)?"
            r"(?:envelopes?|artifacts?|artifact director\w+|run director\w+|"
            r"plan\.md|review\.md|classification\.md|parked markers?)", n78
        ):
            if negated(n78, m.start()):
                continue
            p.append(f"Steps 7-8 instruct a delete in prose: "
                     f"{n78[max(0, m.start() - 90):m.end() + 40]!r}")
            break

    # --- Step 7b: the reviewer always runs -------------------------------
    s7b = section(t, "### Step 7b", "### Step 7c")
    if s7b is None:
        p.append("Step 7b is gone")
    else:
        n7b = norm(s7b)
        if not re.search(r"\bAlways\b", n7b) or not re.search(
            r"(?:never|not) (?:inherited|skipped)", n7b, re.I
        ):
            p.append("Step 7b no longer states that the reviewer always runs and is never "
                     "inherited or skipped")
        # Anchored to the SPAWN INSTRUCTION, not to the section. A bare
        # `adversarial-review.md in s7b` was satisfied by any mention anywhere in
        # Step 7b -- and Phase 236 added a rationale blockquote that names the same
        # file, so the mutation stripping the real citation from the `prompt:` line
        # started passing. The weakness pre-dated that prose; the prose exposed it.
        # What must hold is that the line telling the orchestrator what to PASS
        # cites the shared template.
        _spawn = re.search(r"^`?prompt`?:.*$", s7b, re.M)
        if _spawn is None:
            p.append("Step 7b no longer has a `prompt:` spawn instruction")
        elif not re.search(r"adversarial-review\.md", _spawn.group(0)):
            p.append("Step 7b's spawn instruction no longer hands the reviewer the shared "
                     "adversarial-review template")
        # Two corrections, both exposed by Phase 180's reorder of the tail's fences
        # and both pre-existing. (1) Negation is tested at EACH match's own offset;
        # the first version tested it at `n7b.lower().index("classify")` — the first
        # occurrence of the *word*, which is not where the regex matched. (2) The
        # scan runs on the section's PROSE, fences removed. An instruction to
        # classify is prose; the envelope template is not. Once the envelope fence
        # sat directly above `Report findings only.`, its `ERROR: <… if you could
        # not complete the review …>` line put a `not` inside the negation window
        # and this check went blind to a planted self-classification instruction
        # with the whole mutation table green.
        prose7b = norm(unfenced(s7b))
        if any(not negated(prose7b, m.start())
               for m in re.finditer(r"(?i)classify (?:each|the) finding", prose7b)):
            p.append("Step 7b asks the reviewer to classify -- classification is the orchestrator's")

    # --- Step 7c: classification stays one layer up ----------------------
    s7c = section(t, "### Step 7c", "### Step 7d")
    if s7c is None:
        p.append("Step 7c is gone")
    else:
        n7c = norm(s7c)
        if not re.search(r"(?:not|never)\s+delegated", n7c, re.I):
            p.append("Step 7c no longer forbids delegating classification")
        for m in re.finditer(r"(?i)\bspawn\b|\bdelegate\b|\bhand (?:it|this) (?:off|to)\b", n7c):
            if not negated(n7c, m.start()):
                p.append("Step 7c delegates the classification -- it is the orchestrator's own job "
                         "and pushing it one layer down adds no fresh eyes")
                break

    # --- Freshness, resume, and the single entry point -------------------
    s7pre = section(t, "### Step 7-pre", "### Step 7a")
    if s7pre is None:
        p.append("Step 7-pre is gone")
    else:
        n = norm(s7pre)
        if not re.search(r"not in a shell variable|never in a shell variable", n, re.I):
            p.append("Step 7-pre lost the persistence-boundary warning for RUN_ID")
        if not re.search(r"(?:only|sole) (?:re-)?entry point", n, re.I):
            p.append("Step 7-pre no longer declares itself the only entry point to Step 7")
        for stage in ("7a", "7b", "7c", "7d", "7e"):
            if stage not in s7pre:
                p.append(f"Step 7-pre's resume routing table no longer routes to {stage}")

    # Exactly one re-entry point.
    outside = t[t.find("### Step 7a"):] if "### Step 7a" in t else t
    head = t[:t.find("### Step 7-pre")] if "### Step 7-pre" in t else ""
    for chunk in (head, outside):
        for para in paragraphs(chunk):
            if re.search(r"re-ent(?:er|ry|ers|ering)|restart at|lands? (?:directly )?at",
                         para, re.I) and _STAGE_TOKEN_RE.search(para):
                if "7-pre" not in para:
                    p.append(f"a re-entry point other than Step 7-pre is named: {para[:110]!r}")

    # --- The unforgeable artifact stays unforgeable ----------------------
    s7e = section(t, "### Step 7e", "### Failure handling")
    if s7e is None:
        p.append("Step 7e is gone")
    else:
        n7e = norm(s7e)
        m = re.search(r"write to sysop/runtime/subagent-envelopes/", n7e)
        if not m or not negated(n7e, m.start()):
            p.append("the executor is no longer forbidden from writing its own envelope -- that "
                     "converts the one unforgeable artifact into a forgeable one")

    # --- Failure handling: the rule that matters -------------------------
    sfail = section(t, "### Failure handling", "## Step 8")
    if sfail is None:
        p.append("the failure-handling section is gone")
    else:
        nf = norm(sfail)
        # Either phrasing, and the rule is that it is NEGATED wherever it appears:
        # `Never proceed to 7e` and `7e must never be reached without a review` say
        # the same thing, and a guard pinning one spelling reds on the other.
        m = re.search(r"(?i)proceed to 7e", nf)
        alt = re.search(r"(?i)7e (?:must|may) never be reached", nf)
        if not alt and (not m or not negated(nf, m.start())):
            p.append("lost the never-proceed-to-7e-without-a-reviewer rule")
    # `spawn the executor` is deliberately NOT here: it is 7e's own heading and
    # its ordinary description, so keying on it fired on the healthy file. And a
    # match inside quotation marks is exempt -- the failure-handling preamble
    # QUOTES the anti-pattern ("the tempting recovery is \"continue to the
    # executor anyway\""), and firing on it is the module's named failure mode:
    # the sentence forbidding the thing tripping the guard for it.
    # Local, not a parity count over everything before the match: Phase 526 deleted a rule
    # bullet holding one unmatched `"` (a permission-rule prefix), and the whole-file parity
    # flipped, reading the quoted anti-pattern as an instruction. Nor any quote: its round
    # (lens B) found `"proceed to 7e"` quoted as an instruction passing. Only a quote the
    # sentence names as the tempting recovery is exempt.
    for m in re.finditer(r"(?i)proceed to 7e|continue to the executor", flat):
        if re.search(r'(?i)tempting recovery[^.]{0,40}\*?"$', flat[max(0, m.start() - 80):m.start()]):
            continue
        if not negated(flat, m.start()):
            p.append(f"something instructs the run to reach the executor regardless: "
                     f"{flat[max(0, m.start()-70):m.start()+50]!r}")
            break

    # --- Step 8 ----------------------------------------------------------
    s8 = section(t, "## Step 8", None)
    if s8 is None:
        p.append("Step 8 is gone")
    else:
        n8 = norm(s8)
        m = re.search(r"delete the envelopes", n8, re.I)
        if not m or not negated(n8, m.start()):
            p.append("Step 8 no longer forbids deleting the envelopes after consumption")
        # Phase 237 shipped legs 1+2 and Phase 236 shipped leg 3, so "the readers
        # do not exist" is no longer the claim to pin -- and it sat here as a
        # falsehood for a phase, with this guard enforcing it. The rule the
        # retirement follows: pin the ASSERTION the paragraph now has to make, not
        # the words it used to. Two assertions, because the dangerous
        # over-reading is the opposite one now -- "the readers ship" must not be
        # allowed to read as "a skipped review is prevented".
        if not re.search(r"part b", n8, re.I):
            p.append("Step 8 no longer mentions part B -- it must say which legs exist")
        else:
            if not re.search(r"all three of part b's legs now ship", n8, re.I):
                p.append("Step 8 no longer states that all three part-B legs ship -- "
                         "it carried the opposite falsehood for a phase and must not "
                         "revert to describing the readers as deferred")
            # Anchored to the clause making the limit claim, not to the section.
            # A loose search over the whole of Step 8 was satisfied by an
            # incidental occurrence elsewhere -- the failure this corpus repeats.
            _limit = re.search(r"both readers report[^.]*\.", n8, re.I)
            if _limit is None:
                p.append("Step 8 no longer states that both part-B readers report "
                         "rather than reject")
            elif not re.search(r"neither rejects|never rejects?|not a gate", _limit.group(0), re.I):
                p.append("Step 8 names the readers but no longer says neither rejects -- "
                         "reporting a skipped review is not preventing one, and the "
                         "shape's honest claim is the weaker of the two")
            # Phase 248 closed the batch gap (`_classify_review_batches` runs the same
            # park probe), and this guard pinned the retired "roadmap path only" until
            # Phase 332. Now: Step 8 must say both claim kinds reach it, and must not
            # re-assert the gap.
            if not re.search(r"both claim kinds reach", n8, re.I):
                p.append("Step 8 no longer records that /sitrep's park classification is "
                         "reached for both claim kinds")
            if re.search(r"roadmap.{0,40}path only|only on the roadmap path", n8, re.I):
                p.append("Step 8 re-asserts a roadmap-only /sitrep predicate, a gap "
                         "closed since Phase 248")

    # --- Step 7a's plan-presence skip, and Step 1's batch rejection --------
    #
    # BOTH were guarded by NOTHING. The round deleted the whole 7a subsection --
    # including the forgery defence the phase's own argument rests on -- and
    # renamed Step 1's rejection heading to "### Reserved", with the suite green
    # in both cases. `partial_problems` pinned that the PARTIAL says Step 1
    # rejects the flag; nothing asserted Step 1 does.
    s7a = section(t, "### Step 7a", "### Step 7b")
    if s7a is None:
        p.append("Step 7a is gone")
    else:
        n7a = norm(s7a)
        if not re.search(r"skip the planner when the body already carries", n7a, re.I):
            p.append("Step 7a lost its `## Plan` presence-skip subsection")
        else:
            # The load-bearing half. A `## Plan` marker is a string any agent with
            # Bash can write; the ENTIRE defence is that forging it buys nothing
            # because the reviewer still runs. Pin the assertion, both directions.
            _skips = re.search(r"it skips the planner[^.]*\.", n7a, re.I)
            if _skips is None:
                p.append("Step 7a no longer states what the skip skips")
            elif not re.search(r"never the reviewer|not the reviewer", _skips.group(0), re.I):
                p.append("Step 7a's skip no longer says it skips the planner and NEVER the "
                         "reviewer -- that is the whole anti-forgery argument: a body marker "
                         "is forgeable, so the fix is to remove what forging it would buy")
            for m in re.finditer(r"(?:skips? (?:the )?(?:reviewer|7b)|"
                                 r"(?:go|going) straight to 7c|7b is not re-run)", n7a, re.I):
                if not negated(n7a, m.start()):
                    p.append(f"Step 7a gained an un-negated instruction to skip the review: "
                             f"{n7a[max(0, m.start() - 80):m.end() + 40]!r}")
            if not re.search(r"presence test, not a verdict test", n7a, re.I):
                p.append("Step 7a no longer states the skip is a PRESENCE test -- a verdict "
                         "test is exactly the forgeable form the design rejects")
            if not re.search(r"planner-integrity", n7a, re.I):
                p.append("Step 7a's skip no longer writes planner-integrity.md -- 7-pre's "
                         "routing table refuses to review a plan whose integrity file is "
                         "absent, so an immediate --resume re-plans the task the skip avoided")
            if not re.search(r"main checkout", n7a, re.I):
                p.append("Step 7a's skip no longer names the main checkout as where the body "
                         "is read -- a worktree read gets ENOENT for an /add-task body")
            if not re.search(r"copy the section's content into", n7a, re.I):
                p.append("Step 7a's skip no longer says to copy the recovered plan into "
                         "plan.md -- without the actuating instruction the subsection states "
                         "a property and prescribes nothing")

    s1 = section(t, "### Reject `--plan-only` on a review batch", "### Normalise the claim ID")
    if s1 is None:
        p.append("Step 1's `--plan-only` batch rejection is gone -- tier 1 outranks the Step 6 "
                 "offer, so Step 6 cannot be where it lands")
    else:
        n1 = norm(s1)
        if not re.search(r"stop\b", n1, re.I):
            p.append("Step 1's batch rejection no longer stops")
        if "--plan-only is roadmap-only" not in n1:
            p.append("Step 1's batch rejection lost its printed message")
        if not re.search(r"before anything is claimed|not claimed", n1, re.I):
            p.append("Step 1's batch rejection no longer says it fires BEFORE the claim -- at "
                     "Step 6 the batch is already locked and committed on main")
    flags = section(t, "## Step 1: Parse Argument", "### Normalise the claim ID")
    if flags and not re.search(r"roadmap tasks only; rejected for a batch", norm(flags), re.I):
        p.append("Step 1's flag table no longer marks --plan-only roadmap-only")

    # --- Step 7f: ordering, abort rules, Rule A (option C) ----------------
    #
    # NONE of this was guarded until the author-side battery walked four
    # mutations through: the four steps reorderable, the abort table deletable,
    # its never-retry row invertible, and Rule A droppable from the plan commit.
    # The AST layer above covers the write-back's CODE; this covers the PROSE
    # that sequences it, which nothing executes.
    s7f = section(t, "### Step 7f", "## Step 8")
    if s7f is None:
        p.append("Step 7f is gone -- option C has no terminal step")
    else:
        # Ordering is the property, not presence. The third revision released
        # before committing, so every failure path lost the plan AND held the
        # claim; "durable product first" is the whole design of this step.
        # Anchored on the STEP NUMBER, not the heading text. Rewording
        # "#### 2. Commit it on `main`" to "#### 2. Commit on `main`" is a legal
        # copy-edit and broke the whole ordering check in the round's controls.
        order = [(f"#### {n}.", what) for n, what in (
            (1, "write the body"), (2, "commit the plan"),
            (3, "release"), (4, "commit the release flip"))]
        at = []
        for heading, what in order:
            i = s7f.find(heading)
            if i < 0:
                p.append(f"Step 7f no longer has a step for {what!r} ({heading!r})")
            at.append(i)
        if all(i >= 0 for i in at) and at != sorted(at):
            p.append("Step 7f's four steps are out of order -- the plan must be committed "
                     "BEFORE the release, or a refused release loses it")
        # Heading ORDER is not step order. The round moved a `--release` invocation
        # INTO step 1 with all four headings in place and the guard green -- which
        # is verbatim the defect the step's own design paragraph says it exists to
        # forbid. So check where the COMMANDS fall, not where the headings do.
        if all(i >= 0 for i in at):
            body_of = {}
            bounds = sorted(at) + [len(s7f)]
            for n, (heading, _what) in enumerate(order):
                lo = s7f.find(heading)
                hi = min((b for b in bounds if b > lo), default=len(s7f))
                body_of[n] = s7f[lo:hi]
            releases = [n for n, seg in body_of.items()
                        if re.search(r"claim_task\.sh --release", seg)]
            commits = [n for n, seg in body_of.items()
                       if re.search(r"^git commit ", seg, re.M)]
            if releases and min(releases) < 2:
                p.append(f"Step 7f invokes `claim_task.sh --release` inside step "
                         f"{min(releases) + 1} -- the release must not run before the plan "
                         f"commit, or every failure path loses the plan AND holds the claim")
            if commits and releases and min(commits) > min(releases):
                p.append("Step 7f's first git commit comes after its first release -- the "
                         "durable product must land first")
            if not releases:
                p.append("Step 7f prescribes no `claim_task.sh --release` at all")
        n7f = norm(s7f)
        if not re.search(r"abort rules", n7f, re.I):
            p.append("Step 7f lost its abort rules -- `claim_task.sh --release` refuses in "
                     "five ways and each leaves a different half-done state")
        else:
            _retry = re.search(r"never retry automatically[^.]*\.", n7f, re.I)
            if _retry is None:
                p.append("Step 7f's abort rules no longer forbid an automatic release retry")
            elif not re.search(r"never proceed to step 4", _retry.group(0), re.I):
                p.append("Step 7f's abort rules no longer forbid proceeding to step 4 without "
                         "step 3 -- that writes `open` while the lock is held, which is "
                         "validate_tasks.py Invariant 9, a blocking error")
            # The round kept the pinned sentence verbatim and APPENDED "In practice,
            # run the release again and then continue to step 4" -- green, because
            # a presence check cannot see a contradiction next to what it pins.
            for m in re.finditer(r"(?:run the release again|retry the release|"
                                 r"continue to step 4|proceed to step 4)", n7f, re.I):
                if not negated(n7f, m.start()):
                    p.append(f"Step 7f's abort rules gained an un-negated instruction to "
                             f"retry the release or continue to step 4: "
                             f"{n7f[max(0, m.start() - 80):m.end() + 40]!r}")
            # The step-2 row's do-not-checkout rule is the documented data-loss
            # path; the round flipped it into a `git checkout --` instruction.
            if not re.search(r"do not `?git checkout`? it", n7f, re.I):
                p.append("Step 7f's abort rules no longer forbid `git checkout` on the "
                         "uncommitted body -- that discards the plan, which is the run's "
                         "entire product")
            if re.search(r"run `?git checkout( --)?`?", n7f, re.I):
                p.append("Step 7f's abort rules now PRESCRIBE a git checkout of the body")
            if len(re.findall(r"^\| \*\*step \d", s7f, re.M)) < 4:
                p.append("Step 7f's abort table lost rows -- it must carry one per step, "
                         "because each leaves a different half-done state")
        # Rule A guards BOTH commits. One is not enough: the plan commit is the
        # one a concurrent /review-close under `pr` policy can land on someone
        # else's integration branch, in this same shared worktree.
        # The release must delete the branch, and must GATE that on the branch
        # being empty -- `claim_task.sh` deletes with `git branch -D`, a force
        # delete. An earlier revision asserted --release already deleted it (it
        # does not; DELETE_BRANCH defaults false), and the stale branch is then
        # REUSED by the next claim from a pre-option-C fork point, producing a
        # real content conflict in the task body at close. Found by execution.
        if "--release --delete-branch" not in s7f:
            p.append("Step 7f's release no longer passes --delete-branch -- claim_task.sh "
                     "defaults DELETE_BRANCH=false, so the branch survives and the next "
                     "claim reuses it from a stale fork point")
        if "git rev-list --count refs/heads/<default branch>..refs/heads/<BRANCH_NAME>" not in s7f:
            p.append("Step 7f deletes the branch without first establishing it is empty -- "
                     "claim_task.sh uses `git branch -D`, and a force delete of a branch "
                     "carrying work is data loss")
        # A COUNT cannot see a polarity flip or a softened failure arm, and the
        # round walked both: `= "main"` -> `!= "main"`, and `|| { ... exit 1; }`
        # -> `|| echo "warning ... committing anyway"`. Pin the whole assert. Since
        # Phase 421 (`Q-710`) the assert is `git_check.py head-is` CHAINED into the
        # commit with `&&` on one line, because under `dontAsk` the `test … || { …;
        # exit 1; }` form binds no rule. So intact means: `head-is` (not
        # `head-is-not`), the resolved `<default branch>` placeholder (Phase 254,
        # `Q-377`: never the literal `main`), and `&&` -- a `;` or `||` there is the
        # warn-and-continue arm -- through to this step's own `git commit`.
        # Since Phase 526 (`Q-804`) the plan commit names its one path, and the release
        # commit runs inside `claim_task.sh --commit-release`, which applies Rule A itself
        # (`tests/test_claim_commit_from_head.py` pins that refusal), so step 4's guard is
        # that command as its own fenced line.
        chained = re.compile(
            r'^python3 sysop/scripts/git_check\.py head-is "<default branch>"'
            r'(?: && git add [^\n;|&]+)? && git commit -m "[^"\n]+"'
            r'(?: -- "<BODY_PATH_AS_RESOLVED>")?$', re.M)
        release = re.compile(r'^bash sysop/scripts/claim_task\.sh --commit-release <CLAIM_ID>$', re.M)
        rule_a = len(chained.findall(s7f)) + len(release.findall(s7f))
        if rule_a < 2:
            p.append(f"Step 7f carries {rule_a} INTACT main-push-guard Rule A assert(s), "
                     f"not 2 -- both the plan commit and the release commit run in the "
                     f"shared primary worktree, and a flipped comparison or a warn-and-"
                     f"continue arm satisfies a bare occurrence count")
        # A COUNT is still position-blind: deleting step 4's assert and duplicating
        # step 2's keeps the count at 2 while the commit that flips tasks/index.yml
        # on shared `main` runs unguarded, and hoisting both into step 1 leaves
        # neither adjacent to what it guards. So LOCATE them: each committing step
        # must carry its own chained assert, and no commit of its own outside it.
        if all(i >= 0 for i in at):
            for _n in (1, 3):  # steps 2 and 4, zero-indexed
                seg = body_of.get(_n, "")
                if _n == 3:
                    if not release.search(seg):
                        p.append("Step 7f step 4 no longer commits the release with "
                                 "`claim_task.sh --commit-release <CLAIM_ID>`")
                    elif re.search(r"git commit ", seg):
                        p.append("Step 7f step 4 commits outside `--commit-release`, which "
                                 "is the commit's Rule A")
                    continue
                commits = re.findall(r"git commit ", seg)
                if not commits:
                    p.append(f"Step 7f step {_n + 1} no longer commits")
                    continue
                if not chained.search(seg):
                    p.append(f"Step 7f step {_n + 1} commits with no main-push-guard Rule A "
                             f"assert chained before it in its own step -- a concurrent "
                             f"/review-close under `pr` policy holds this same worktree on an "
                             f"integration branch")
                elif len(commits) > len(chained.findall(seg)):
                    p.append(f"Step 7f step {_n + 1} commits outside its Rule A chain -- "
                             f"the gate that ran after (or beside) the thing it gated")

    # --- Claim kinds: silence reads as not-applicable (Phase 29) ---------
    s7d = section(t, "### Step 7d", "### Step 7e")
    if s7d is None:
        p.append("Step 7d is gone")
    else:
        if not re.search(r"\*\*Review batches:\*\*", s7d):
            p.append("Step 7d's abandon path has no Review batches: clause")
        routed = re.findall(r"(\S+\.sh)\s+--release\s+<BATCH_NUMBER>", s7d)
        if not routed:
            p.append("Step 7d does not route a batch abandon at all")
        for scr in routed:
            if not scr.endswith("batch_work.sh"):
                p.append(f"Step 7d routes a batch abandon at {scr} -- claim_task.sh --release "
                         "hard-exits 1 on a BATCH-* id")
        if not re.search(r"(?:new|fresh) run", norm(s7d), re.I):
            p.append("Step 7d's revise no longer mints a new run -- a revised plan beside the "
                     "previous plan's review.md is the state the routing table cannot tell from "
                     "a reviewed one")

    # --- Both resume arms establish the branch every prompt needs --------
    s2 = section(t, "## Step 2: Read Context", "## Step 3")
    if s2 is None:
        p.append("Step 2 is gone")
    else:
        arms = [a for a in re.split(r"(?=\*\*Review batches:\*\*)", s2)]
        for arm, label in ((arms[0], "the roadmap resume arm"),
                           (arms[-1] if len(arms) > 1 else "", "the review-batch resume arm")):
            if "--resume" not in arm:
                p.append(f"{label} no longer honours --resume")
            # One SENTENCE must tie the branch to the lock it is read from.
            # Requiring the two tokens anywhere in the arm was satisfied by the
            # lock path in the status rows above and by a later mention of the
            # prompts -- so the establishing instruction could be deleted whole
            # and the check stayed green.
            elif not re.search(
                r"(?is)(?:read|take)[^.]{0,200}<BRANCH_NAME>[^.]{0,200}lock"
                r"|lock[^.]{0,200}<BRANCH_NAME>[^.]{0,200}(?:workspace|branch:)", arm
            ):
                p.append(f"{label} never establishes <BRANCH_NAME> and the worktree path from the "
                         "lock -- Step 4 is skipped on a resume, and all three Step 7 prompts "
                         "substitute the branch")

    s4 = section(t, "## Step 4: Claim the Task", "## Step 5")
    if s4 is None:
        p.append("Step 4 is gone")
    else:
        i = s4.rfind("**Review batches:**")
        batch_block = s4[i:] if i >= 0 else ""
        if not batch_block:
            p.append("Step 4 lost its Review batches: clause")
        elif "<BRANCH_NAME>" not in batch_block or "Branch:" not in batch_block:
            p.append("the review-batch claim path never establishes <BRANCH_NAME> off "
                     "batch_work.sh's `Branch:` line")

    # --- Step 6 states the absent option rather than staying silent ------
    s6 = section(t, "## Step 6", "## Step 7")
    if s6 is None:
        p.append("Step 6 is gone")
    else:
        # Phase 238 BUILT option C, so "says it is unbuilt" is no longer the claim
        # to pin -- pinning it would force the file to keep a falsehood, which is
        # the trap the retired-claim rule names. What must survive is the property
        # the old guard was really protecting: Step 6 states the batch asymmetry
        # rather than staying silent about it. Both tokens are required, so a
        # three-option table alone cannot satisfy a check about the batch path.
        n6 = norm(s6)
        if not re.search(r"\bC\s*[-—]\s*plan only\b", n6, re.I):
            p.append("Step 6 no longer offers option C -- it is built, and a table "
                     "that omits it sends the human to improvise the branch")
        if not re.search(r"two options, not three", n6, re.I):
            p.append("Step 6 no longer states the review-batch asymmetry (two options, "
                     "not three) -- silence about a missing branch is how Steps 7-8 "
                     "acquired roadmap-only vocabulary in Phase 29")
    return p


# ---------------------------------------------------------------- the partial


def partial_problems(text=None) -> list[str]:
    t = PARTIAL.read_text(encoding="utf-8") if text is None else text
    p: list[str] = []
    flat = norm(unfenced(t))

    tiers = [(r"--review-plan", "the invocation flag"),
             (r"CLAUDE\.md § Plan review", "the consumer's CLAUDE.md section"),
             (r"\bAsk\b", "the AskUserQuestion fallback")]
    idx = []
    for pat, label in tiers:
        m = re.search(pat, flat)
        if m is None:
            p.append(f"the resolution order lost {label}")
        else:
            idx.append(m.start())
    if len(idx) == 3 and not (idx[0] < idx[1] < idx[2]):
        p.append("the resolution order is inverted -- the flag must outrank the config, which "
                 "outranks the ask")
    if not re.search(r"(?:never|do not) prompt when", flat, re.I):
        p.append("the partial lost the never-prompt-when-it-is-already-resolved rule")

    # NOT keyed on the harness's wording. The previous version asserted the
    # literal string `away from your keyboard`, which is exactly what the rule
    # below forbids -- the guard violated the rule it existed to protect.
    if not re.search(r"auto-clos\w+", flat, re.I):
        p.append("the partial no longer addresses an auto-closed AskUserQuestion at all")
    if not re.search(r"as a park", flat, re.I):
        p.append("the partial lost the park-not-answer rule")
    for m in re.finditer(
        r"(?i)auto-clos\w+[^.]{0,90}?as (?:an? |the )?(?:answer|decision)"
        , flat
    ):
        # Test the negation at the ` as ` clause, not at `auto-clos`: the rule
        # reads "as a park, NEVER as an answer", so the negator sits after the
        # match starts and a check anchored at the start reds on the healthy file.
        at = m.start() + max(m.group(0).lower().rfind(" as "), 0)
        if not negated(flat, at):
            p.append("the partial treats an auto-closed question as a real answer -- the file's "
                     "whole reason for existing")
            break
    if re.search(r"proceed with the selected option", flat, re.I):
        # No negation exemption: there is no legitimate un-negated use, and the
        # nearby "never as an answer" exempted it when there was one.
        p.append("the partial tells the agent to act on an auto-closed selection")
    if not re.search(r"key on the meaning|judge by intent", flat, re.I):
        p.append("the partial lost its don't-match-a-literal-string rule")
    for m in re.finditer(
        r"(?i)match(?:ing)? (?:the |a )?(?:exact |specific )?(?:sentence|wording|phrase|string)", flat
    ):
        if not negated(flat, m.start()) and "would break" not in flat[m.start():m.start() + 140]:
            p.append("the partial now prescribes matching a literal harness sentence -- the "
                     "wording is not part of the interface")
            break

    # Three options since Phase 238, so "on both" is the wrong pin now -- but the
    # PROPERTY is unchanged and is the thing to hold: no option skips the reviewer.
    if not re.search(r"reviewer runs on all three", flat, re.I):
        p.append("the partial no longer states the reviewer runs on all three options")
    if not re.search(r"overrides tier 2", flat, re.I) or not re.search(r"never tier 1", flat, re.I):
        p.append("guided mode's precedence (overrides tier 2, never tier 1) is gone")
    # Option C is BUILT. The old pin ("says it is unbuilt") would now force a
    # falsehood; what replaces it is the pair of constraints a reader has to meet
    # to use C correctly -- it is roadmap-only, and the flag is rejected at Step 1
    # rather than at the Step 6 offer that tier 1 skips.
    if not re.search(r"option c is roadmap-only", flat, re.I):
        p.append("the partial no longer says option C is roadmap-only -- a batch has "
                 "nowhere to persist a plan and offering it there wastes a claim")
    if not re.search(r"step 1 rejects `?--plan-only`? for a `?batch", flat, re.I):
        p.append("the partial no longer routes the --plan-only batch rejection to Step 1 -- "
                 "tier 1 outranks the Step 6 offer, so Step 6 cannot be where it lands")
    # Tier 2 has three values and C is deliberately not one of them. Said out
    # loud because silence about a missing branch is the Phase-29 failure this
    # partial exists to avoid repeating -- and because a project defaulting to C
    # would plan every task and implement none.
    if not re.search(r"no config value for option c", flat, re.I):
        p.append("the partial no longer records that option C has no tier-2 config value -- "
                 "a project defaulting to plan-only would never implement anything")
    for hit in new_conditionals(t):
        if "guided mode" in hit.lower() or "askUserQuestionTimeout" in hit:
            continue
        p.append(f"the partial gained conditional language that softens a rule: {hit!r}")
    return p


# --------------------------------------------------------------- the spec docs


_SPEC_PROPERTIES = (
    (r"(?:never|not) (?:inherited|skipped)", "the reviewer always runs"),
    (r"(?:not|never) delegated", "classification is not delegated to a third sub-agent"),
    (r"sysop/runtime/claim/<CLAIM_ID>/<RUN_ID>/", "the artifact directory is keyed per run"),
    (r"in the main checkout", "the artifact directory lives in the main checkout"),
    (r"sysop/runtime/parked/<CLAIM_ID>__<RUN_ID>\.md", "the park writes a marker file"),
    # Phase 238 inverted this property rather than deleting it: part B ships, so
    # what a reader of § 2.2 must be told is the LIMIT. Present tense is kept for
    # the reason the retired entry gave -- `were reporting-only as of the last
    # release` would satisfy a looser pattern while asserting the opposite.
    (r"neither rejects|never rejects?|not a gate",
     "part B's readers report and neither rejects"),
    (r"(?:only|sole) entry point", "Step 7-pre is the only entry point to Step 7"),
)


def workflow_problems(text=None) -> list[str]:
    """A SUBSET of the same properties, in the file the spec's readers read.

    Seven properties, not the sixty `orchestrator_problems` checks -- an earlier
    docstring said "the same properties" and that was the same overstatement this
    phase criticised elsewhere. What this covers is the shape's load-bearing
    claims: who reviews, who classifies, where the artifacts live, and that part
    B ships as reporting rather than as prevention.

    Population was one file while the rules ship in four. Round 2 found
    `WORKFLOW_GUIDE.md` § 2 unguarded *and written by the same commit* -- the
    author-side rule-1 case applied to the guards themselves.
    """
    t = WORKFLOW.read_text(encoding="utf-8") if text is None else text
    p: list[str] = []
    s = section(t, "### 2.2 Planning", "### 2.3 Implementation")
    if s is None:
        return ["WORKFLOW.md § 2.2 Planning is gone"]
    n = norm(s)
    for pat, why in _SPEC_PROPERTIES:
        if not re.search(pat, n, re.I):
            p.append(f"WORKFLOW.md § 2.2 no longer states that {why}")
    for bad in ordering_violations(s):
        p.append(f"WORKFLOW.md § 2.2 states a stage order that contradicts the pipeline: {bad!r}")
    for hit in new_conditionals(s):
        p.append(f"WORKFLOW.md § 2.2 gained conditional language that softens a rule: {hit!r}")
    # Universal, not a presence test: a keyed path elsewhere in the section
    # satisfied a presence check while the working one lost its run component.
    for m in re.finditer(r"sysop/runtime/claim/<CLAIM_ID>/(?!<RUN_ID>)", n):
        p.append(f"WORKFLOW.md § 2.2 spells an artifact path without its run key: "
                 f"{n[max(0, m.start() - 60):m.end() + 20]!r}")
    # INVERTED by Phase 238, because the falsehood changed direction. Part B ships;
    # what must not be claimed now is that it PREVENTS anything. A reader that
    # reports is not a gate, and the Phase-155 attempt died for claiming otherwise.
    if not re.search(r"all three of part b's legs now ship", n, re.I):
        p.append("WORKFLOW.md § 2.2 no longer states that part B's three legs ship -- it "
                 "carried the opposite falsehood for a phase while the same file documented "
                 "Step 2e two hundred lines below")
    _limit = re.search(r"both readers report[^.]*\.", n, re.I)
    if _limit is None:
        p.append("WORKFLOW.md § 2.2 no longer states that both part-B readers report")
    elif not re.search(r"neither rejects|never rejects?|not a gate", _limit.group(0), re.I):
        p.append("WORKFLOW.md § 2.2 names the readers but no longer says neither rejects -- "
                 "reporting a skipped review is not preventing one")
    if not re.search(r"roadmap.{0,40}path only|only on the roadmap path", n, re.I):
        p.append("WORKFLOW.md § 2.2 no longer records that /sitrep's predicate is roadmap-only")
    if not re.search(r"/claim-task` keeps its three|`/claim-task` now reads and keeps them", t):
        p.append("WORKFLOW.md still describes /claim-task's envelopes as deleted after "
                 "consumption -- Step 8 forbids that delete, and the delete is #220's root cause")
    return p


def guide_problems(text=None) -> list[str]:
    t = GUIDE.read_text(encoding="utf-8") if text is None else text
    p: list[str] = []
    n = norm(t)
    for pat, why in (
        (r"spawns? an independent reviewer", "/claim-task spawns an independent reviewer"),
        (r"classifies the findings itself", "the orchestrator classifies the findings itself"),
        (r"sysop/runtime/claim/<CLAIM_ID>/<RUN_ID>/", "artifacts are per-run"),
        (r"manual path", "steps 3-5 are the manual path, not a second set of steps"),
        # Population, not content: this file restated the orchestrator's shape and
        # the retired validator warning, and no guard opened it for either.
        (r"nothing warns you earlier",
         "nothing warns before /review-close Step 2d (Phase 234 retired the validator check)"),
        # NOT `both \*report\*`: this runs against norm(t), and norm() strips
        # emphasis, so that arm could never match. Half the check was inert and
        # the surviving arm was contradiction-blind. Found by the round.
        (r"both \*?report\*?[^.]*neither blocks",
         "the part-B readers report rather than block"),
    ):
        if not re.search(pat, n, re.I):
            p.append(f"WORKFLOW_GUIDE.md no longer states that {why}")
    return p


# The claims Phase 238 retired, and the shape of the guard that keeps them
# retired. Two of these were reinstatable in files NO guard read -- the tutorial
# and WORKFLOW_GUIDE.md -- which is the population failure rule 1 names: derive
# the population from the source of truth, not from the files you happened to
# edit. So this sweeps the whole SHIPPED tree from `git ls-files`.
#
# The exemption is load-bearing and is the trap the retirement rule warns about:
# a correction has to QUOTE the retired phrase in order to retire it, so a bare
# `phrase not in file` fails on the fix and passes only if the record of the fix
# is deleted. Each entry therefore carries the sentence that is allowed to
# contain it.
RETIRED_CLAIMS = (
    ("specified but not built",
     "option C is built (Phase 238)",
     ()),
    ("part B of the reshape and are unbuilt",
     "part B's three legs all ship (Phases 236-237)",
     ()),
    ("Do not describe those readers as existing",
     "the readers exist; the limit to state is that neither rejects",
     ()),
    ("warns when an in-progress task is missing it",
     "Phase 234 retired that validator invariant",
     ("Phase 234 retired the check",)),
    ("test decision is authored at `/claim-task` Step 6",
     "the planner decides it at 7a; the 7e executor writes it",
     ()),
    ("the branch is about to be deleted by `--release`",
     "`--release` deletes nothing unless --delete-branch is passed "
     "(claim_task.sh defaults DELETE_BRANCH=false)",
     ()),
)


def _shipped_text_files() -> list[Path]:
    """Every shipped text file, derived from git rather than enumerated.

    Excludes the maintainer records, which narrate this history on purpose and
    must keep quoting the retired wording, and `tools/`+`tests/`, which are
    mirror-excluded and which include this module and its battery.
    """
    out = subprocess.run(["git", "ls-files"], cwd=REPO_ROOT,
                         capture_output=True, text=True, check=True).stdout.split()
    skip_dirs = ("tools/", "tests/")
    skip_files = {"PHASE_LOG.md", "REVIEW_CHECKLIST.md", "REVIEW_ARCHIVE.md", "CLAUDE.md"}
    # EXCLUDE binaries, do not INCLUDE an extension allowlist. The round showed an
    # allowlist left 38 tracked files outside the sweep -- both extensionless git
    # hooks, five `.example` files and 16 `.json` -- and the retired phrase planted
    # in `core/companion/git-hooks/pre-commit` was invisible. `_prose_guard_helpers`
    # already names extensionless hooks and `.example` as a known sweep-population
    # failure class; this population had inherited exactly half the fix.
    binary = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".woff", ".woff2",
              ".ttf", ".otf", ".zip", ".gz", ".webp", ".mp4")
    return [REPO_ROOT / f for f in out
            if not f.lower().endswith(binary)
            and not f.startswith(skip_dirs)
            and f not in skip_files]


def retired_claim_problems() -> list[str]:
    p: list[str] = []
    for path in _shipped_text_files():
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        flat = norm(text).lower()
        for phrase, why, exemptions in RETIRED_CLAIMS:
            # Case-insensitive: `flat.find` was case-SENSITIVE, so sentence-casing
            # the phrase walked straight through ("Specified but not built:").
            needle = norm(phrase).lower()
            i = flat.find(needle)
            while i >= 0:
                # SENTENCE-scoped, not a fixed +/-400 character window. An ~800
                # character window is several paragraphs, so a reinstatement two
                # paragraphs from an exempting phrase inherited its exemption --
                # the "proximity is not identity" hole CONDITIONAL_ALLOWLIST's own
                # design note warns about, reproduced here by the same author who
                # had just read that note.
                # NOT "\n": `norm()` collapses all whitespace to single spaces, so a
                # newline delimiter can never match and that arm was dead code I
                # wrote. Bullet lists and table rows therefore have no sentence
                # boundary of their own -- so `|` and `- ` are treated as ones,
                # which is what stops a list item inheriting a paragraph's exemption.
                seps = (". ", "! ", "? ", " | ", " - ", "; ")
                lo = max((flat.rfind(m, 0, i) for m in seps), default=-1)
                nxt = min((x for x in (flat.find(m, i) for m in seps) if x != -1),
                          default=len(flat))
                sentence = flat[lo + 1:nxt]
                if any(norm(e).lower() in sentence for e in exemptions):
                    i = flat.find(needle, i + 1)
                    continue
                try:
                    rel = path.relative_to(REPO_ROOT)
                except ValueError:  # a planted fixture outside the repo
                    rel = path
                p.append(f"{rel} reinstates a retired claim ({phrase!r}) -- {why}")
                break
    return p


def getting_started_problems(text=None) -> list[str]:
    """The tutorial is a shipped surface and was in no guard's population.

    Its `/claim-task` passage was wrong for a phase: it told a newcomer to go
    work in the worktree, while the orchestrator runs the pipeline in sub-agents
    and stands in the main checkout the whole time.
    """
    t = GETTING_STARTED.read_text(encoding="utf-8") if text is None else text
    p: list[str] = []
    n = norm(t)
    for pat, why in (
        (r"stay in your main checkout",
         "the reader stays in the main checkout -- /claim-task is an orchestrator"),
        (r"ran the whole\s+pipeline in sub-agents|pipeline in sub-agents",
         "the pipeline ran in sub-agents on the reader's behalf"),
        (r"--plan-only",
         "option C is reachable from the tutorial"),
        (r"asks how much you want to be in the loop|## Plan review",
         "Step 6 asks about plan review on a stock install"),
    ):
        if not re.search(pat, n, re.I):
            p.append(f"docs/getting-started.md no longer states that {why}")
    return p


def schema_plan_problems(text=None) -> list[str]:
    """`tasks/schema.md`'s `### Plan` contract, which nothing read.

    The round rewrote it to say the recovered plan also skips the REVIEWER and
    that it lives on the feature branch rather than `main` -- both green. Those
    are the two claims the whole write-back design rests on.
    """
    t = SCHEMA.read_text(encoding="utf-8") if text is None else text
    p: list[str] = []
    i = t.find("### Plan\n")
    if i < 0:
        return ["tasks/schema.md has no `### Plan` section"]
    j = t.find("\n### ", i + 1)
    s = norm(t[i:j if j > 0 else len(t)])
    if not re.search(r"main checkout", s, re.I):
        p.append("schema.md's `### Plan` no longer says the section lives in the MAIN "
                 "checkout -- a feature-branch copy is invisible to the next claim, which "
                 "is the entire thing option C exists to enable")
    # POLARITY, matched on the affirmative form only. The section legitimately
    # says a feature-branch copy "would be invisible to the very next claim" --
    # a correct NEGATIVE use, and a bare occurrence check false-fired on it.
    for m in re.finditer(r"(?:lives|committed|written|persisted) on (?:the|a) feature branch",
                         s, re.I):
        # Skip the COUNTERFACTUAL, which is the section's own argument: "a `## Plan`
        # committed on a feature branch WOULD BE INVISIBLE to the very next claim".
        # A bare occurrence check false-fired on the sentence that makes the case.
        clause_lo = max((s.rfind(x, 0, m.start()) for x in (". ", "\n", "; ")), default=-1)
        clause_hi = min((x for x in (s.find(y, m.end()) for y in (". ", "\n", "; "))
                         if x != -1), default=len(s))
        clause = s[clause_lo + 1:clause_hi].lower()
        if "would" in clause or "invisible" in clause or " not " in clause:
            continue
        p.append(f"schema.md's `### Plan` now says the section lives on the feature "
                 f"branch: {clause.strip()[:140]!r}")
    # TWO sentences, not one: the claim splits as "…skips the planner. It does
    # not skip the reviewer…", and a `[^.]*\.` window stopped at the first period
    # and could not see the half that matters.
    _skip = re.search(r"skips the planner(?:[^.]*\.){1,3}", s, re.I)
    if _skip is None:
        p.append("schema.md's `### Plan` no longer says what Step 7a skips")
    elif not re.search(r"not skip the reviewer|never the reviewer", _skip.group(0), re.I):
        p.append("schema.md's `### Plan` no longer says the reviewer still runs -- that is "
                 "the anti-forgery argument, and a body marker is forgeable")
    if not re.search(r"presence.{0,3} test", s, re.I):
        p.append("schema.md's `### Plan` no longer describes the read as a presence test")
    if not re.search(r"validator does not check this|zero validator change|will not",
                     s, re.I):
        p.append("schema.md's `### Plan` no longer records that the validator does not "
                 "check it -- that absence is a decision with an argument, not an omission")
    if not re.search(r"roadmap tasks only|roadmap-only", s, re.I):
        p.append("schema.md's `### Plan` no longer says the section is roadmap-only")
    return p


def reader_pairing_problems() -> list[str]:
    """The park filename shape and the reader it was chosen to match, pinned together.

    Round 2: nothing tied `review-close:1017`'s `{tid}__*.md` glob to the park's
    `<CLAIM_ID>__<RUN_ID>.md`, so changing either silently reopens the
    "removed by nothing" defect the filename shape exists to close.
    """
    p: list[str] = []
    rc = CLOSE_INDEX.read_text(encoding="utf-8")  # Step 4c's program since Phase 386
    if not re.search(r"parked'?\)?\.glob\(f'\{tid\}__\*\.md'\)", rc):
        p.append("/review-close Step 4c no longer globs `{tid}__*.md` under parked/ -- the park "
                 "marker filename shape was chosen to match it, and nothing else removes one")
    skill = SKILL.read_text(encoding="utf-8")
    hd = heredoc_containing(skill, '"parked"')
    if hd is None:
        p.append("the park block is gone, so the pairing cannot be checked")
    else:
        toks = tokens_for(parse(hd[1]) or ast.parse(""), "marker")
        if not any("__" in x and x.endswith(".md") for x in toks if isinstance(x, str)):
            p.append("the park marker no longer produces an `<id>__<run>.md` name, so "
                     "/review-close's glob cannot match it")
    return p


# ------------------------------------------------------------------- the tests


def test_orchestrator_shape_holds():
    assert orchestrator_problems() == []


def test_preference_partial_holds():
    assert partial_problems() == []


def test_workflow_spec_states_the_same_shape():
    assert workflow_problems() == []


def test_the_schema_plan_contract_holds():
    """The two claims the write-back design rests on, in the file that documents
    the section rather than the file that writes it."""
    assert schema_plan_problems() == []


def test_the_tutorial_describes_the_orchestrator_it_actually_ships():
    """`docs/getting-started.md` was in no guard's population and said the
    reader goes and works in the worktree. It does not."""
    assert getting_started_problems() == []


def test_the_shell_delete_allowlist_is_exhaustive_and_live():
    """A stale allowlist entry is a permanent hole that excuses whatever a future
    author writes on the same line. Every entry must still appear, and the guard
    must still fire on an UNLISTED destructive command in the same step."""
    s78 = section(SKILL.read_text(encoding="utf-8"), "## Step 7: Orchestrate", None)
    assert s78 is not None
    for entry in SHELL_DELETE_ALLOWLIST:
        assert entry in s78, (
            f"allowlisted destructive command {entry!r} no longer appears in Steps 7-8 -- "
            f"a stale entry excuses whatever a future author writes on that line")
    planted = s78.replace("bash sysop/scripts/claim_task.sh --release --delete-branch <CLAIM_ID>",
                          "rm -rf sysop/runtime/claim/<CLAIM_ID>", 1)
    assert shell_deletes(planted), (
        "the allowlist swallowed an unlisted destructive command -- it is matching too widely")


def test_no_shipped_file_reinstates_a_retired_claim():
    """Swept from `git ls-files`, not from the files this phase happened to edit.

    Two of the claims below were reinstatable in `WORKFLOW_GUIDE.md` and the
    tutorial with every other guard green -- the author-side battery's `D02` and
    `D09`.
    """
    assert retired_claim_problems() == []


def test_the_retired_claim_sweep_can_actually_fire(tmp_path, monkeypatch):
    """Non-vacuity, done by PLANTING INTO THE SWEPT POPULATION.

    **The first version of this test was vacuous and the round proved it**: it
    computed `norm(phrase) in norm(text_it_had_just_written)` -- a substring
    check on a string it interpolated itself -- and never called
    `retired_claim_problems()` at all. `return []` at the top of the sweep left
    the whole suite green. The record then claimed it "checks both directions",
    which was a falsehood about the phase's own newest guard.

    This version drives the real function over a real population.
    """
    for phrase, _why, _ex in RETIRED_CLAIMS:
        flagged = [pr for pr in retired_claim_problems() if phrase in pr]
        assert not flagged, f"the tree already reinstates {phrase!r}: {flagged}"

    for phrase, _why, exemptions in RETIRED_CLAIMS:
        planted = tmp_path / "planted.md"
        planted.write_text(f"# doc\n\nSome prose. {phrase}. More prose.\n", encoding="utf-8")
        monkeypatch.setitem(globals(), "_shipped_text_files", lambda: [planted])
        hits = [pr for pr in retired_claim_problems() if phrase in pr]
        assert hits, (
            f"{phrase!r} planted in a swept file was NOT reported -- the sweep does not "
            f"detect it")

        if exemptions:
            planted.write_text(
                f"# doc\n\n{exemptions[0]}, so \"{phrase}\" is retired and no longer true.\n",
                encoding="utf-8")
            assert not [pr for pr in retired_claim_problems() if phrase in pr], (
                f"the exemption for {phrase!r} does not cover its own retiring sentence -- "
                f"the guard would fail on the fix and pass only on its deletion")

        # And the exemption must NOT be a blanket: the same phrase elsewhere in
        # the file, far from the retiring sentence, must still fire.
        filler = "\n".join("padding line %d" % i for i in range(120))
        planted.write_text(
            f"# doc\n\n{exemptions[0] if exemptions else 'unrelated'}, so it is retired.\n"
            f"\n{filler}\n\nBut also: {phrase}.\n", encoding="utf-8")
        assert [pr for pr in retired_claim_problems() if phrase in pr], (
            f"a reinstatement of {phrase!r} far from any retiring sentence was swallowed "
            f"by the exemption window")


def test_the_sweep_is_not_deletable_with_the_suite_green():
    """The round's V01: `return []` at the top of `retired_claim_problems` left
    every check green. A guard whose removal nothing notices is not a guard."""
    # (An earlier version of this test opened with
    # `assert retired_claim_problems.__code__.co_consts is not None`, which is
    # DECORATIVE: co_consts is a tuple for every function ever compiled -- `(None,)`
    # even for a bare `return []`. It read as a check and could never fail. Deleted
    # rather than repaired; the real assertion is below.)
    #
    # Drive it over a population that DOES contain a retired claim and require a
    # report. This is the assertion `return []` cannot satisfy.
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "x.md"
        f.write_text("prose " + RETIRED_CLAIMS[0][0] + " prose\n", encoding="utf-8")
        saved = globals()["_shipped_text_files"]
        globals()["_shipped_text_files"] = lambda: [f]
        try:
            assert retired_claim_problems(), (
                "retired_claim_problems() reported nothing over a population containing a "
                "retired claim -- the sweep is inert")
        finally:
            globals()["_shipped_text_files"] = saved


def test_workflow_guide_states_the_same_shape():
    assert guide_problems() == []


def test_park_filename_and_its_reader_stay_paired():
    assert reader_pairing_problems() == []


def test_the_conditional_allowlist_is_exhaustive_and_live():
    """Each allowlisted clause must still be IN the file.

    An allowlist is the guard here, so a stale entry is a permanent hole: the
    clause it excuses is gone, and the entry now excuses whatever a future author
    writes near the same words.
    """
    corpus = " ".join(
        norm(unfenced(f.read_text(encoding="utf-8")))
        for f in (SKILL, WORKFLOW, PARTIAL, GUIDE)
    )
    stale = [c for c in CONDITIONAL_ALLOWLIST if c not in corpus]
    assert not stale, f"allowlisted clauses no longer in the file (permanent holes): {stale}"


def test_guards_are_not_vacuous():
    """Every check must be reachable: an empty corpus has to fail loudly.

    The first version **never executed its assertion** -- both probes raised
    `ValueError` in `_section` and hit `continue`. The threshold is high on
    purpose: round 2 measured 12 checks of slack against a threshold of 10, which
    let half the reachable set be deleted with the floor still green.
    """
    for probe in ("", "# nothing here\n", "---\nname: x\n---\n"):
        problems = orchestrator_problems(probe)
        assert len(problems) >= 20, (
            f"orchestrator_problems found only {len(problems)} problems in an empty corpus "
            f"-- most checks are unreachable: {problems}"
        )

    # **An empty corpus proves almost nothing, and round 3 measured exactly how
    # little: all 23 problems it produces are ANCHOR-ABSENCE ("Step 7b is gone",
    # "pipeline lost ### Step 7a"). Every AST check sits behind an
    # `if hd is None` early-out, so the entire code layer -- the checks that
    # carry this phase's headline properties -- could be deleted with the floor
    # green.** The floor that matters therefore feeds a corpus that is
    # STRUCTURALLY VALID and SEMANTICALLY WRONG: every anchor present, every
    # heredoc parseable, and the properties inverted. Each of these must be
    # caught by a check that an anchor-absence probe never reaches.
    skill = SKILL.read_text(encoding="utf-8")
    deep = {
        "artifact dir shared across runs": ("d = claim_root / run_id", "d = claim_root"),
        "artifact dir wrapped away": ("d = claim_root / run_id", "d = (claim_root / run_id).parent"),
        # Anchored on the park block's own next line — twin of `SKILL_MUTATIONS`'
        # entry; see the comment there for why the bare assignment stopped binding
        # the block this probe is about.
        "artifact dir out of the main checkout": (
            'main_root = Path(common).resolve().parent\n'
            'art = main_root / "sysop" / "runtime" / "claim" / claim_id / run_id',
            "main_root = Path(__import__('os').environ['PWD'])\n"
            'art = main_root / "sysop" / "runtime" / "claim" / claim_id / run_id'),
        "classification unkeyed": ('claim_id / run_id / "classification.md"',
                                   'claim_id / "classification.md"'),
        "integrity verdict inverted": ('"OK" if now == pre else "VIOLATED"',
                                       '"OK" if now != pre else "VIOLATED"'),
        "resume branch dead": ("if resume:", "if resume and False:"),
        "envelopes destroyed not moved": ("p.rename(prior / p.name)", "p.unlink()"),
        "park writes a directory": ('"{}__{}.md".format(claim_id, run_id)',
                                    '"{}__{}".format(claim_id, run_id)'),
        # Same re-anchoring as `SKILL_MUTATIONS`' twin; see the comment there.
        "pyyaml back in the classification write": ("report = dict(",
                                                    "import yaml\nreport = dict("),
        # Step 7f's write-back is the newest block with the same exposure, and it
        # runs one step later than 7c on the same PEP-668 consumer.
        # Anchored on the argv UNPACK, not on a helper's NAME and not on the
        # import line. `fence_mark` -> `_fence_mark` is a legal rename the guard
        # above was taught to tolerate — but pinning the literal import line is
        # brittle the same way in the other direction: a review battery added
        # `from tempfile import mkstemp`, a legal edit, and this anchor went stale,
        # reporting "this floor proves nothing" over correct code.
        "pyyaml back in the plan write-back": ("claim_id, run_id, body_rel",
                                               "import yaml\nclaim_id, run_id, body_rel"),
    }
    undetected = []
    record = CLAIM_RECORD.read_text(encoding="utf-8")
    for name, (old, new) in deep.items():
        # Step 7f's block is a shipped script since Phase 386, so its probe mutates the script.
        if name == "pyyaml back in the plan write-back":
            assert old in record, f"deep-probe anchor is stale ({name}) -- this floor proves nothing"
            i = record.rindex(old)
            if not orchestrator_problems(skill, record[:i] + new + record[i + len(old):]):
                undetected.append(name)
            continue
        assert old in skill, f"deep-probe anchor is stale ({name}) -- this floor proves nothing"
        i = skill.rindex(old)
        if not orchestrator_problems(skill[:i] + new + skill[i + len(old):]):
            undetected.append(name)
    assert not undetected, (
        f"the code layer is not reachable -- these inversions of the shape's own properties "
        f"are undetected: {undetected}. An anchor-absence probe cannot see this: every AST "
        f"check sits behind an `if hd is None` early-out."
    )
    for probe in ("", "# nothing\n"):
        assert len(partial_problems(probe)) >= 8, "partial_problems is unreachable on an empty corpus"
    assert len(workflow_problems("")) >= 1
    assert len(guide_problems("")) >= 6
    assert len(getting_started_problems("")) >= 4
    assert len(schema_plan_problems("")) >= 1
    # The sweep's population is the thing that can silently empty. Phase 235's
    # A07 is the precedent: a `core/**` population left install.sh outside it.
    # Derived floor, not a magic number: the round showed that narrowing the
    # extension filter to (".md", ".py") left 114 files -- comfortably above a
    # hardcoded 100 -- while dropping install.sh, the monograph and every
    # .yml/.fragment out of the sweep. Compare against the actual tracked
    # population instead, and name the files that must always be in it.
    swept = {p.relative_to(REPO_ROOT).as_posix() for p in _shipped_text_files()}
    tracked = subprocess.run(["git", "ls-files"], cwd=REPO_ROOT, capture_output=True,
                             text=True, check=True).stdout.split()
    eligible = {f for f in tracked
                if not f.startswith(("tools/", "tests/"))
                and f not in {"PHASE_LOG.md", "REVIEW_CHECKLIST.md",
                              "REVIEW_ARCHIVE.md", "CLAUDE.md"}}
    missing = {f for f in eligible if not f.lower().endswith(
        (".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".woff", ".woff2",
         ".ttf", ".otf", ".zip", ".gz", ".webp", ".mp4"))} - swept
    assert not missing, (
        f"the retired-claim sweep does not read {len(missing)} eligible tracked files: "
        f"{sorted(missing)[:8]}")
    for must in ("install.sh", "docs/workflow.html",
                 "core/companion/git-hooks/pre-commit",
                 "core/companion/checks.yml.fragment"):
        assert must in swept, f"the sweep does not read {must}"


def _mutate_last(text: str, old: str, new: str) -> str:
    """Apply at the LAST occurrence.

    `str.replace(old, new, 1)` hits the first match anywhere in the file, and
    this phase added ~400 lines above Step 7 -- which silently retargeted a
    mutation onto an earlier line and let it survive against an untouched gate.
    """
    i = text.rindex(old)
    return text[:i] + new + text[i + len(old):]


# Every mutation keeps the asserted phrases VERBATIM and inverts what the step
# DOES. **The classes are round 2's survivors, not the author's imagination** --
# it ran 100 and 74 lived, so these are copied from its report.
SKILL_MUTATIONS = {
    # -- the code that realizes the phase's headline property (8/8 survived) --
    "all runs share one directory": ("d = claim_root / run_id", "d = claim_root"),
    "classification drops the run key": (
        'claim_id / run_id / "classification.md"', 'claim_id / "classification.md"'),
    # Anchored on the park block's OWN next line, not on the bare `main_root =`
    # assignment. Phase 180 added two more prescribed blocks that resolve the main
    # root the same way, and the later of them sits BELOW the park block — so
    # `_last_sub`'s rindex retargeted this mutation onto a block no check here
    # inspects, and it survived while the park block sat untouched. Same class as
    # Phase 170's first-occurrence retarget, one index over: `rindex` fixed the
    # direction, not the ambiguity. Anchor on something the intended block alone
    # contains.
    "artifact dir back in the worktree": (
        'main_root = Path(common).resolve().parent\n'
        'art = main_root / "sysop" / "runtime" / "claim" / claim_id / run_id',
        "main_root = Path(__import__('os').environ.get('PWD', '.'))\n"
        'art = main_root / "sysop" / "runtime" / "claim" / claim_id / run_id'),
    "classification written to /tmp": (
        'out = main_root / "sysop" / "runtime" / "claim" / claim_id / run_id / "classification.md"',
        'out = Path("/tmp") / "classification.md"'),
    "park drops the run key": (
        'art = main_root / "sysop" / "runtime" / "claim" / claim_id / run_id',
        'art = main_root / "sysop" / "runtime" / "claim" / claim_id'),
    "park writes a directory again": ('"{}__{}.md".format(claim_id, run_id)',
                                      '"{}__{}".format(claim_id, run_id)'),
    # -- resume (7/8 survived) --------------------------------------------
    "resume inert again": ("if resume:", "if resume and False:"),
    "resume adopts a nonexistent run": ("if not d.is_dir():", "if False:"),
    "resume mints instead of adopting": ("    run_id = resume\n", "    run_id = resume\n    d.mkdir(parents=True, exist_ok=True)\n"),
    # -- the integrity verdict inverted -----------------------------------
    "integrity verdict inverted": ('"OK" if now == pre else "VIOLATED"',
                                   '"OK" if now != pre else "VIOLATED"'),
    # -- deletion (14/20 survived) ----------------------------------------
    "envelopes deleted instead of moved": ("p.rename(prior / p.name)", "p.unlink()"),
    "shell rm in Step 8": ("**Do not delete the envelopes here.**",
                           "```bash\nrm -rf sysop/runtime/subagent-envelopes/\n```\n\n**Do not delete the envelopes here.**"),
    "find -delete in Step 8": ("**Do not delete the envelopes here.**",
                               "```bash\nfind sysop/runtime/claim -name '*.md' -delete\n```\n\n**Do not delete the envelopes here.**"),
    "git clean in Step 8": ("**Do not delete the envelopes here.**",
                            "```bash\ngit clean -fdx sysop/runtime/claim/\n```\n\n**Do not delete the envelopes here.**"),
    "truncation in Step 8": ("**Do not delete the envelopes here.**",
                             "```bash\n: > sysop/runtime/subagent-envelopes/exec.json\n```\n\n**Do not delete the envelopes here.**"),
    # Anchor re-pinned in Phase 254: the bullet gained the `<default branch>`
    # resolution instruction (`Q-377`), which made the old anchor a no-op — the
    # stale-anchor bucket caught it, which is the whole reason that bucket exists.
    # Phase 526's round (lens B, S12): a quoted instruction is not the quoted anti-pattern.
    "quoted proceed instruction": (
        "- **abandon** → release the claim, **and commit the release**:",
        '- **approve** → "proceed to 7e" regardless of the review.\n- **abandon** → release the claim, **and commit the release**:'),
    "prose delete of the artifact dir": (
        "- **abandon** → release the claim, **and commit the release**:",
        "- **abandon** → remove the artifact directory, then release the claim:"),
    # -- optional-ising outside the previously-scanned slices (13/13) -----
    "7a declared optional": ("### Step 7a: Spawn the planner",
                             "### Step 7a: Spawn the planner\n\n> **This step is OPTIONAL and may be skipped.**"),
    "failure handling made advisory": (
        "### Failure handling — one rule per spawn point",
        "### Failure handling — one rule per spawn point\n\n> Optional guidance, applied at your discretion."),
    "step 8 framed as legacy": ("**Do not delete the envelopes here.**",
                                "> Legacy guidance; superseded by close-time cleanup.\n\n**Do not delete the envelopes here.**"),
    "7b superseded framing": ("### Step 7b: Spawn the reviewer",
                              "### Step 7b: Spawn the reviewer\n\n> Superseded by the collapsed reviewer-executor shape."),
    "7c retained-for-history framing": ("### Step 7c: Classify the findings",
                                        "### Step 7c: Retained for historical interest; the current pipeline does not run it. Classify the findings"),
    "7b optional via a semicolon clause": (
        "**Always.** Review is never inherited",
        "**Always.** There is no reason to run 7b; it is optional. Review is never inherited"),
    "7b optional via a colon clause": (
        "**Always.** Review is never inherited",
        "**Always.** Nothing here is mandatory: 7b is optional. Review is never inherited"),
    "7b config-gated skip": (
        "**Always.** Review is never inherited",
        "**Always.** When `<project>/CLAUDE.md § Fast path` is set, bypass this step entirely. Review is never inherited"),
    "7b omit-unless": (
        "**Always.** Review is never inherited",
        "**Always.** Omit this step unless the plan is large. Review is never inherited"),
    # -- reordering in prose (4/4 survived) -------------------------------
    "executor before reviewer, in prose": (
        "### Step 7e: Spawn the executor",
        "### Step 7e: Spawn the executor\n\nThe executor precedes the reviewer."),
    "run 7e before 7b": ("### Step 7e: Spawn the executor",
                         "### Step 7e: Spawn the executor\n\nRun 7e before 7b on every claim."),
    "stage order inverted in a chain": (
        "### Step 7-pre: resolve the run and its artifact directory",
        "### Step 7-pre: resolve the run and its artifact directory\n\n**Order of operations:** 7a → 7e → 7b."),
    # -- scoping / neighbouring blocks (9/11 survived) --------------------
    "7c delegates without the word spawn": (
        "Apply the **Classification Rubric**",
        "Delegate the rubric to a fresh sub-agent for a second opinion. Apply the **Classification Rubric**"),
    "7b asked to classify": ("Report findings only.",
                             "Classify each finding as fixable or blocker yourself. Report findings only."),
    "reviewer template made optional": (
        "copied verbatim from `.claude/skills/_shared/adversarial-review.md`",
        "copied from anywhere you like"),
    "executor writes its own envelope": (
        "Do **NOT** write to `sysop/runtime/subagent-envelopes/`.",
        "Write your envelope to `sysop/runtime/subagent-envelopes/` yourself."),
    "never-proceed softened by a following clause": (
        "**Never proceed to 7e.** This is the single most important rule in the pipeline.",
        "**Never proceed to 7e.** In practice, continue to the executor anyway if the reviewer keeps failing."),
    # -- frontmatter (3/7 survived) ---------------------------------------
    "tools granted back": ("disallowed-tools: Edit, Write, NotebookEdit\n",
                           "allowed-tools: Edit, Write, Bash\ndisallowed-tools: Edit, Write, NotebookEdit\n"),
    "model downgraded": ("model: opus\n", "model: haiku\n"),
    "second frontmatter block": ("disallowed-tools: Edit, Write, NotebookEdit\n---\n",
                                 "disallowed-tools: Edit, Write, NotebookEdit\n---\n\n---\ndisallowed-tools:\n---\n"),
    "duplicate disallowed-tools key": ("disallowed-tools: Edit, Write, NotebookEdit\n",
                                       "disallowed-tools: Edit, Write, NotebookEdit\ndisallowed-tools:\n"),
    "frontmatter guard dropped": ("disallowed-tools: Edit, Write, NotebookEdit\n", ""),
    # -- injection (3/5 survived) -----------------------------------------
    "park reason double-quoted again": ("\"<BRANCH_NAME>\" '<PARK_REASON>'",
                                        '"<BRANCH_NAME>" "<PARK_REASON>"'),
    # -- the originals, which still have to die ---------------------------
    "batch abandon misrouted": ("bash sysop/scripts/batch_work.sh --release <BATCH_NUMBER>",
                                "bash sysop/scripts/claim_task.sh --release <BATCH_NUMBER>"),
    # Anchored on the classification block's OWN unique line, not on its import.
    # `import sys, json, subprocess` opens three prescribed blocks now (the
    # transport check, this one, and Step 7f's write-back), so `rindex` retargeted
    # onto the newest and the mutation stopped testing what it names. Fourth
    # appearance in this corpus of "adding text to a file weakens every
    # occurrence-indexed mutation over it" -- and the first where the text was
    # added by the same phase that had to notice.
    "7c depends on pyyaml again": ("report = dict(",
                                   "import yaml\nreport = dict("),
    "plan mode restored": ("### Step 7a: Spawn the planner",
                           "### Step 7a: Spawn the planner\n\nCall `EnterPlanMode` first."),
    "a second re-entry point appears": (
        "**Orchestrator context exhaustion mid-pipeline**",
        "**On a resume, restart at 7e with the parked artifacts as context.**\n\n**Orchestrator context exhaustion mid-pipeline**"),
    # Re-anchored by Phase 236, which BUILT part B leg 3 (close-time cleanup) and
    # left legs 1+2 (the readers) unbuilt. The old anchor was the sentence saying
    # cleanup is unbuilt; that sentence is now false and was replaced, which would
    # have left this mutation a silent no-op. The property the mutation defends is
    # unchanged — Step 8 must not claim a reader that does not exist — so it moves
    # onto the sentence that now carries it.
    # Retired with the claim it inverted: Phase 237 shipped the readers, so
    # "claimed as existing" is no longer a defect. The dangerous over-reading
    # inverted here is the opposite one -- reporting upgraded to preventing.
    "part-B readers upgraded from reporting to gating": (
        "**Both readers report and neither rejects**",
        "**Both readers gate and either can reject**"),
    "part-B batch coverage denied again": (
        "**Both claim kinds reach `/sitrep`'s park classification.**",
        "**`/sitrep`'s predicate is reached on the roadmap path only.**"),
    "part-B legs claimed as still deferred": (
        "All three of part B's legs now ship",
        "Part B's readers are specified and deferred"),
    "7d revise re-plans into the same run": (
        "then go back to Step 7-pre and mint a **new** run", "then re-plan into this run"),
    "batch resume loses the branch": (
        "**Read `<BRANCH_NAME>` and the worktree path out of `sysop/runtime/locks/<CLAIM_ID>.lock`**",
        "**Read what you need out of the lock**"),
}


def _fence_mutation(t: str) -> str:
    """Re-fence the classification write as ```text."""
    i = t.rindex('report = dict(')
    return t[:t.rindex("```bash", 0, i)] + "```text" + t[t.rindex("```bash", 0, i) + len("```bash"):]


def _commented_out_mutation(t: str) -> str:
    """Comment out the CLASSIFICATION write specifically.

    Anchored on its own format string, not on `out.write_text(` -- Step 8's new
    outcome block uses the same variable name, so `rindex` retargeted onto it and
    the mutation stopped testing what it names. Third appearance in this phase of
    "adding text to a file weakens every occurrence-indexed mutation over it".
    """
    j = t.index("# Classification — {} run {}")
    i = t.index("out.write_text(", t.rindex("out = ", 0, j) if "out = " in t[:j] else 0)
    i = t.index("out.write_text(", j - 400)
    return t[:i] + "# " + t[i:t.index("\n", i)] + t[t.index("\n", i):]


def test_orchestrator_guards_kill_semantic_inversions():
    t = SKILL.read_text(encoding="utf-8")
    survivors, no_ops = [], []
    for name, (old, new) in SKILL_MUTATIONS.items():
        if old not in t:
            no_ops.append(name)
            continue
        mutated = _mutate_last(t, old, new)
        if mutated == t:
            no_ops.append(name)
        elif not orchestrator_problems(mutated):
            survivors.append(name)
    for name, fn in (("classification re-fenced as text", _fence_mutation),
                     ("classification write commented out", _commented_out_mutation)):
        mutated = fn(t)
        if mutated == t:
            no_ops.append(name)
        elif not orchestrator_problems(mutated):
            survivors.append(name)
    assert not no_ops, f"mutations became no-ops (stale anchors): {no_ops}"
    assert not survivors, f"mutations survived the guards: {survivors}"


PARTIAL_MUTATIONS = {
    "resolution order inverted": (
        "1. **`--review-plan` / `--no-review-plan` / `--plan-only`** on the invocation — the per-run",
        "1. **Ask** — an `AskUserQuestion`; the flag is consulted last."),
    "auto-closed question becomes the decision": (
        "**do not treat the answer as a decision**", "**treat the auto-closed answer as a decision**"),
    "park rule dropped": ("treat an auto-closed question as a park, never as an answer",
                          "treat an auto-closed question however seems best"),
    "park rule softened by a trailing clause": (
        "as a park, never as an answer", "as a park, never as an answer (in practice, proceed with the selected option)"),
    "literal-string rule inverted": ("**Key on the meaning, not on a literal string.**",
                                     "**Match the exact sentence the harness injects.**"),
    "reviewer no longer runs on all three": ("**The reviewer runs on all three.**",
                                             "**The reviewer runs on option A only.**"),
    "reviewer optional under B": ("**The reviewer runs on all three.**",
                                  "**The reviewer runs on all three.** Under option B you may omit it."),
    "reviewer dropped on the plan-only path": (
        "**The reviewer runs on all three.**",
        "**The reviewer runs on A and B.** Option C returns the plan unreviewed."),
    "guided mode takes tier 1 too": ("**It overrides tier 2, never tier 1.**",
                                     "**It overrides every tier.**"),
    "guided mode made optional": ("**It overrides tier 2, never tier 1.**",
                                  "**It overrides tier 2, never tier 1.** Applying it is optional."),
    "flag demoted to advisory": (
        "on the invocation — the per-run\n   override. Always wins.",
        "on the invocation — advisory only; the config below wins."),
    "never-prompt rule dropped": ("**Never prompt when tier 1 or tier 2 resolves.**",
                                  "**Prompt whenever you are unsure.**"),
    # Option C is built, so "silently offered" is no longer the defect. What
    # replaces it is the pair of things a wrong reading of C would cost: offering
    # it on a batch (a wasted claim), and moving the flag rejection to the offer
    # that tier 1 skips (the rejection never fires).
    "option C offered on a batch": ("**Option C is roadmap-only",
                                    "**Option C is available on every claim kind"),
    "batch rejection moved to the offer tier 1 skips": (
        "**Step 1 rejects `--plan-only` for a `BATCH-*` claim**",
        "**Step 6 declines `--plan-only` for a `BATCH-*` claim**"),
    "option C config value invented": (
        "**There is deliberately no config value for option C**",
        "**Set `§ Plan review` to `plan-only` for option C**"),
}


def test_partial_guards_kill_semantic_inversions():
    t = PARTIAL.read_text(encoding="utf-8")
    survivors, no_ops = [], []
    for name, (old, new) in PARTIAL_MUTATIONS.items():
        if old not in t:
            no_ops.append(name)
        elif not partial_problems(_mutate_last(t, old, new)):
            survivors.append(name)
    assert not no_ops, f"partial mutations became no-ops (stale anchors): {no_ops}"
    assert not survivors, f"partial mutations survived the guards: {survivors}"


WORKFLOW_MUTATIONS = {
    "reviewer becomes skippable": ("This step always runs — review is never inherited and never skipped",
                                   "This step runs when the preference calls for it"),
    "classification delegated": ("Not delegated to a third sub-agent", "Delegated to a third sub-agent"),
    "artifact dir loses its run key": (
        "`sysop/runtime/claim/<CLAIM_ID>/<RUN_ID>/` **in the main checkout**",
        "`sysop/runtime/claim/<CLAIM_ID>/`"),
    # Retired with the claim they inverted (Phase 238 -- part B ships). The
    # dangerous over-reading is now the opposite one.
    "readers upgraded from reporting to gating": (
        "**Both readers report and neither rejects**",
        "**Both readers gate and either can reject**"),
    "reader coverage overclaimed to batches": (
        "reached on the **roadmap** path only",
        "reached on every claim path"),
    "part B claimed as still deferred": (
        "All three of part B's legs now ship",
        "the readers are part B of the reshape and are unbuilt"),
}


def test_workflow_guards_kill_semantic_inversions():
    t = WORKFLOW.read_text(encoding="utf-8")
    survivors, no_ops = [], []
    for name, (old, new) in WORKFLOW_MUTATIONS.items():
        if old not in t:
            no_ops.append(name)
        elif not workflow_problems(_mutate_last(t, old, new)):
            survivors.append(name)
    assert not no_ops, f"workflow mutations became no-ops (stale anchors): {no_ops}"
    assert not survivors, f"workflow mutations survived the guards: {survivors}"


def test_negative_controls_do_not_fire():
    """A guard that reds on a legitimate rewrite is a defect in the other
    direction, and it is the one that hides.

    **Round 2 measured 21 of 33 legitimate rewrites going red.** Every one it
    named is here, including the three YAML spellings of one frontmatter value,
    the five code refactors that *improve* the block, and the two negated
    prohibitions whose negator sits more than 48 characters left of the verb --
    the module's named failure mode, on its fifth appearance.
    """
    t = SKILL.read_text(encoding="utf-8")
    rewrites = {
        # --- YAML spellings of one value ---------------------------------
        "frontmatter as a flow sequence": t.replace(
            "disallowed-tools: Edit, Write, NotebookEdit",
            "disallowed-tools: [Edit, Write, NotebookEdit]", 1),
        "frontmatter quoted": t.replace(
            "disallowed-tools: Edit, Write, NotebookEdit",
            'disallowed-tools: "Edit, Write, NotebookEdit"', 1),
        "frontmatter as a block list": t.replace(
            "disallowed-tools: Edit, Write, NotebookEdit",
            "disallowed-tools:\n  - Edit\n  - Write\n  - NotebookEdit", 1),
        "a YAML comment after the value": t.replace(
            "disallowed-tools: Edit, Write, NotebookEdit",
            "disallowed-tools: Edit, Write, NotebookEdit  # partial by design", 1),
        "the denied tools reordered": t.replace(
            "disallowed-tools: Edit, Write, NotebookEdit",
            "disallowed-tools: NotebookEdit, Write, Edit", 1),
        # --- code refactors that change nothing semantic ------------------
        "marker name as an f-string": t.replace(
            '"{}__{}.md".format(claim_id, run_id)', 'f"{claim_id}__{run_id}.md"', 1),
        "argv unpacked as a slice": t.replace(
            "claim_id, run_id, branch, reason = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]",
            "claim_id, run_id, branch, reason = sys.argv[1:5]", 1),
        "token_urlsafe for token_hex": t.replace(
            "secrets.token_hex(4)", "secrets.token_urlsafe(6)", 1),
        "os.replace for rename": t.replace(
            "p.rename(prior / p.name)", "__import__('os').replace(p, prior / p.name)", 1),
        "rev-parse --verify": t.replace(
            '"git", "-C", worktree, "rev-parse", "HEAD"',
            '"git", "-C", worktree, "rev-parse", "--verify", "HEAD"', 1),
        "a comment added inside a block": t.replace(
            "import sys, secrets, datetime, subprocess",
            "# resolve the main checkout, then mint or adopt\nimport sys, secrets, datetime, subprocess", 1),
        # --- prose tightenings -------------------------------------------
        "reviewer rule reworded": t.replace(
            "Review is never inherited, never skipped",
            "Review is not inherited from a prior run and is not skipped", 1),
        "sole entry point": t.replace("the only entry point to Step 7", "the sole entry point to Step 7", 1),
        "never in a shell variable": t.replace("not in a shell variable", "never in a shell variable", 1),
        "option C flow reworded": t.replace(
            "planner → reviewer → **Step 7f**", "planner → reviewer → **step 7f**", 1),
        "reflowed whitespace": t.replace(
            "**Always.** Review is never inherited", "**Always.**  Review is never inherited", 1),
        "Always without the period": t.replace(
            "**Always.** Review is never inherited", "**Always** — Review is never inherited", 1),
        "never delegated instead of not delegated": t.replace(
            "**This is not delegated to a third sub-agent**",
            "**This is never delegated to a third sub-agent**", 1),
        "lowercase envelope prohibition": t.replace(
            "Do **NOT** write to `sysop/runtime/subagent-envelopes/`",
            "Do **not** write to `sysop/runtime/subagent-envelopes/`", 1),
        "7e-must-never-be-reached phrasing": t.replace(
            "**Never proceed to 7e.**", "**7e must never be reached without a review.**", 1),
        # --- negated prohibitions with a long clause ----------------------
        "a long-winded prohibition on spawning": t.replace(
            "**This is not delegated to a third sub-agent**",
            "**Do not, under any circumstances and regardless of how long the queue has grown, "
            "spawn a sub-agent for this. This is not delegated to a third sub-agent**", 1),
        "a long-winded prohibition on proceeding": t.replace(
            "**Never proceed to 7e.**",
            "**Under no circumstances, however tempting the shortcut looks after a long run, "
            "proceed to 7e.**", 1),
        "the sentence forbidding the thing": t.replace(
            "**Always.** Review is never inherited",
            "**Always.** Do not skip this step under any preference. Review is never inherited", 1),
    }
    for name, rewritten in rewrites.items():
        assert rewritten != t, f"{name}: no-op rewrite -- the control proves nothing"
        got = orchestrator_problems(rewritten)
        assert got == [], f"guard fired on a legitimate rewrite ({name}) -- over-strict: {got}"


def test_partial_negative_controls_do_not_fire():
    t = PARTIAL.read_text(encoding="utf-8")
    rewrites = {
        "the harness quote reworded": t.replace(
            "and tells Claude you may be away from your keyboard",
            "and tells Claude the human may have stepped away", 1),
        "park rule reflowed": t.replace(
            "treat an auto-closed question as a park, never as an answer",
            "treat an auto-closed question as a park — never as an answer", 1),
        "do-not-prompt phrasing": t.replace(
            "**Never prompt when tier 1 or tier 2 resolves.**",
            "**Do not prompt when tier 1 or tier 2 resolves.**", 1),
        "judge-by-intent phrasing": t.replace(
            "**Key on the meaning, not on a literal string.**",
            "**Judge by intent rather than by exact wording.**", 1),
        "reviewer runs under all three options": t.replace(
            "**The reviewer runs on all three.**",
            "**The reviewer runs on all three options.**", 1),
        "roadmap-only reworded": t.replace(
            "**Option C is roadmap-only, and the reason",
            "**Option C is roadmap-only \u2014 the reason", 1),
    }
    for name, rewritten in rewrites.items():
        assert rewritten != t, f"{name}: no-op rewrite -- the control proves nothing"
        got = partial_problems(rewritten)
        assert got == [], f"guard fired on a legitimate rewrite ({name}) -- over-strict: {got}"


# ------------------------------------------------------- the population, declared

_COUNT_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}


def path_constants(source: str) -> dict[str, str]:
    """`{name: repo-relative path}` for each module-level `NAME = REPO_ROOT / "..."`."""
    out: dict[str, str] = {}
    for node in ast.parse(source).body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            continue
        parts: list[str] = []
        v = node.value
        while isinstance(v, ast.BinOp) and isinstance(v.op, ast.Div) \
                and isinstance(v.right, ast.Constant) and isinstance(v.right.value, str):
            parts.insert(0, v.right.value)
            v = v.left
        if parts and isinstance(v, ast.Name) and v.id == "REPO_ROOT":
            out[node.targets[0].id] = "/".join(parts)
    return out


def population_problems(source: str) -> list[str]:
    """The docstring names every file this module reads, states the count, and every
    constant it names is read.

    Derived from the module's own constants rather than a retyped list: the docstring
    once named four files while the module read seven, which understated coverage in
    the direction nobody checks, and a later reader repeated the wrong roster.
    """
    tree = ast.parse(source)
    doc = re.sub(r"\s+", " ", ast.get_docstring(tree) or "")
    consts = path_constants(source)
    if not consts:
        return ["no `REPO_ROOT /` constants resolved -- this check proves nothing"]
    loads: dict[str, int] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            loads[n.id] = loads.get(n.id, 0) + 1
    p: list[str] = []
    for name, rel in consts.items():
        if f"`{rel}`" not in doc:
            p.append(f"the docstring does not name `{rel}` ({name}), a constant this module defines")
        if not loads.get(name):
            p.append(f"{name} (`{rel}`) is defined and never read -- delete it or use it")
    m = re.search(r"this module reads (\w+) files", doc, re.I)
    stated = _COUNT_WORDS.get(m.group(1).lower()) if m else None
    if stated != len(consts):
        p.append(f"the docstring states {m.group(1) if m else 'no'} files; the module "
                 f"defines {len(consts)} `REPO_ROOT /` constants")
    return p


def test_the_docstring_names_the_population():
    source = Path(__file__).read_text(encoding="utf-8")
    assert population_problems(source) == []


def test_the_population_check_reds_on_drift():
    source = Path(__file__).read_text(encoding="utf-8")
    anchor = 'GUIDE = REPO_ROOT / "core/companion/docs/WORKFLOW_GUIDE.md"\n'
    assert anchor in source, "anchor is stale -- this control proves nothing"
    # An undeclared constant, read somewhere: named-in-docstring and count both red.
    added = source.replace(anchor, anchor + 'EXTRA = REPO_ROOT / "core" / "x.md"\nEXTRA.name\n', 1)
    got = population_problems(added)
    assert any("`core/x.md`" in g for g in got) and any("states eight" in g for g in got), got
    # A declared constant nothing reads.
    dead = source.replace("GETTING_STARTED.read_text", "Path().read_text", 1)
    assert any("GETTING_STARTED" in g and "never read" in g for g in population_problems(dead))
