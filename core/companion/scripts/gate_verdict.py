#!/usr/bin/env python3
"""gate_verdict.py — `/review-close` Step 2b: reuse a gate verdict whose inputs have not moved (`Q-667`).

A relaunched close used to re-run both Step 2b gates on a branch whose head had not moved.
This records a gate's `APPROVED` against everything the agent's review depended on, and a
later run that finds the same key reports the recorded verdict instead of spawning. The
skill text is the contract: Step 2b says when each subcommand runs and what each exit means.

The key is a sha256 over, in order:

    gate       convention | security
    tip        the target's commit: the branch tip, or `HEAD` for `unpushed-main`
    base       for a branch, its newest common ancestor with either `<default branch>` or
               `origin/<default branch>`, or, when a usable recorded PR head holds part of it,
               where that head and the branch meet (`branch_base`); for `unpushed-main`, the merge-base
               with `origin/<default branch>`: the two ends of the diff basis
    sources    sha256 of what the agent can be handed: for `convention`, the whole of
               `CLAUDE.md`, the section names (given, or else derived by `convention_size.py`'s
               `derive`, the set Step 2b hands the agent), and the convention map and its overlay
               (Step 2b hands a cut of them), and the convention-map program
               `## Convention sections` declares, when it does, or else, when a convention map
               exists, `convention_map.py` and the two scripts below, which cut it; for `security`, the security map and
               its overlay, and `security_map_filter.py` and `security_partition.py` beside
               this script, which cut the target's copy of them (`Q-666`). An absent file is hashed as absent. Whole files, not sections:
               a section cut by heading ends early at a fenced `## ` line, misses a heading
               with trailing space and reads only the first of two, and in a key each of
               those would reuse a verdict over a rule the agent was handed and never had.
    template   sha256 of the `### 2b.` section of the skill's `SKILL.md`, which holds both
               gates' prompts, with each arm marker in it replaced by its step file (Phase
               406: the twin's spawn and two of the convention gate's hand-overs live there).
               An update that changes the step or one of its arms changes every key.
    model      the model on the role's spawn line in that section
    effort     the effort on the same line. A line with none (`served_models.yml`: a role
               mapped to a model with no effort entry passes none) runs at the session's
               effort, which no key can see, so it is never reused.

Records are `sysop/runtime/gate-verdicts/<gate>-<hash of target>.json` in the MAIN checkout
(resolved through git-common-dir, like `close_arms.py`), one per gate and target, replaced
on each record. Only an `APPROVED` with `NOTES: none` is recorded: a reused verdict carries
no notes, so one with notes must run again or `4a-fix` would lose them.

A record also names the model that answered and any advisor that did (`Q-825`), read from the
agent's transcript. They are not in the key, because no lookup can know them before a spawn; the
`REUSE` line prints them instead.

Subcommands, run from the repo root (the sources are read from the top level of the
checkout either way):

    lookup <gate> <target> <default-branch> <skill-dir> [<section>...]
        Exit 0, printing `REUSE <target> — verdict reused from <utc> (<key>), answered by
        <model>[, advised by <model>]`: the recorded key equals this one. Exit 3, printing `MISS <target> (<key>): <why>`: no record, one
        for other inputs, or a spawn line with no effort; every miss but the last then prints
        `KEY: <the whole key>`. Run it before reading anything the agent will be handed, so
        that `record`'s comparison covers every read. Exit 2: the key could not be computed; the message says why.
    answered <agent-id>...
        After the agents report, one line each, from the agent's transcript:
        `ANSWERED: <id> by <model>[, advised by <model>]`; `UNREADABLE: <id> — <why>`, a verdict
        that counts and that `record` refuses; or `FALLBACK: <id> started on <model> and
        was taken over by <model>`, a verdict that is void. (The first model is left out when no
        message names it.) Exit 4 when any line is `FALLBACK:`, else 0. Exit 2: no id, or one left as a placeholder. Under Codex or Antigravity it prints
        `NOT CHECKED:` and exits 0: neither writes these transcripts.
    record <gate> <target> <default-branch> <skill-dir> <echoed-sha> <key> <agent-id> [<section>...]
        After the agent returned `VERDICT: APPROVED` and `NOTES: none`. `<echoed-sha>` is the
        first line the agent reported, its pinned checkout's `HEAD`; `<key>` is the `KEY:` the
        lookup printed; `<agent-id>` is the agent `answered` checked, whose transcript is read
        again here. Exit 0, printing `RECORDED <target> (<key>)`. Exit 2, recording
        nothing: that transcript is `UNREADABLE:` or `FALLBACK:`, or never names the echoed
        commit (the id of another target's agent; the target's other gate reviews the same
        commit, so its id passes this); the echo is not the target's commit now (a misplaced agent, or a tip that
        moved after the spawn), `<key>` is not 64 hex characters, the key is not this one (an
        input moved after the lookup, so the agent reviewed other inputs), the spawn line names
        no effort, or the key could not be computed.

`<section>` arguments are the `convention` gate's and optional: with none, the set is the one
`convention_size.py` derives from `CLAUDE.md`, which is what Step 2b passes. The `security`
gate takes none. `unpushed-main` names the unpushed-main group, so a branch of
that name is refused: its verdict and the group's would share one record.
"""
import contextlib
import datetime
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from close_arms import HARNESS_LABELS, Refuse, active_harness, harness_hint

GATES = {"convention": "convention-gate", "security": "security-gate"}
UNPUSHED = "unpushed-main"
SOURCES = {
    "convention": ("CLAUDE.md", ".claude/convention_map.md", ".claude/convention_map.project.md"),
    "security": (".claude/security_map.md", ".claude/security_map.project.md"),
}
# The security agent is handed the target's copy of the maps, which the filter cuts with the
# heading pattern it imports.
FILTER = tuple(Path(__file__).resolve().with_name(n) for n in ("security_map_filter.py", "security_partition.py"))
# With no program declared, `convention_map.py` cuts the convention maps itself, with `FILTER`'s cut.
BUILTIN_CUT = (Path(__file__).resolve().with_name("convention_map.py"),) + FILTER
FIELDS = ("gate", "tip", "base", "sources", "template", "model", "effort")
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")

GIT_ENV = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")}


def utc() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git(*args: str) -> str:
    p = subprocess.run(["git", *args], capture_output=True, env=GIT_ENV)
    out = os.fsdecode(p.stdout).strip()
    if p.returncode != 0 or not out:
        err = os.fsdecode(p.stderr).strip().splitlines()
        raise Refuse(f"`git {' '.join(args)}` failed: {err[-1] if err else 'no output'}")
    return out


def main_root() -> Path:
    found = Path(git("rev-parse", "--git-common-dir"))
    return (found if found.is_absolute() else (Path.cwd() / found).resolve()).parent


def read_bytes(p: Path):
    """The file's bytes, or None when it does not exist. Anything else is a refusal."""
    try:
        return p.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as e:
        raise Refuse(f"{p} could not be read ({type(e).__name__}: {e})") from e


def read_text(p: Path) -> str:
    data = read_bytes(p)
    if data is None:
        raise Refuse(f"{p} does not exist")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise Refuse(f"{p} is not UTF-8 ({e})") from e


def ends(target: str, default: str) -> tuple:
    if target == UNPUSHED:
        named = subprocess.run(["git", "show-ref", "--verify", "--quiet", f"refs/heads/{UNPUSHED}"],
                               capture_output=True, env=GIT_ENV)
        if named.returncode == 0:
            raise Refuse(f"a branch is named {UNPUSHED}, the name of the unpushed-main group: "
                         "rename it, or this gate runs every time")
        tip = git("rev-parse", "--verify", "HEAD^{commit}")
        upstream = git("rev-parse", "--verify", f"origin/{default}^{{commit}}")
        return tip, git("merge-base", upstream, tip)
    tip = git("rev-parse", "--verify", f"refs/heads/{target}^{{commit}}")
    return tip, branch_base(tip, default)


HEADS = "refs/sysop/merged-pr-heads/"


def recorded_head(run, ref: str, excludes: list) -> tuple:
    """`pr_head_check.py`'s rule, shared with `branch_base` so Step 2 and Step 4a pick a head
    the same way: of the recorded PR heads, the one holding the most of the branch's own
    commits (`ref` less every ref in `excludes`), the first on a tie. `run(*args)` runs one git
    command and returns its output split on whitespace. Returns `(head, skip, replay, extra)`:
    `head` is `""` when none holds any; `skip` the own commits it holds; `replay` what
    `--onto <head>` would replay; `extra` the replayed commits that are not the branch's own,
    which make the head not usable."""
    heads = run("for-each-ref", "--format=%(refname)", HEADS)
    not_ = ["^" + e for e in excludes]
    own = run("rev-list", ref, *not_)
    # One walk first: a branch none of whose own commits any head holds (the usual case) skips
    # the walk per head, which costs a second a close on a consumer with sixty heads.
    if not heads or set(own) <= set(run("rev-list", ref, *not_, "--not", f"--glob={HEADS}*")):
        return "", [], [], set()
    best, skip = "", []
    for head in heads:
        rest = set(run("rev-list", ref, *not_, "^" + head))
        stale = [c for c in own if c not in rest]
        if len(stale) > len(skip):
            best, skip = head, stale
    if not best:
        return "", [], [], set()
    replay = run("rev-list", ref, "^" + best)
    return best, skip, replay, set(replay) - set(own)


def _words(*args: str) -> list:
    p = subprocess.run(["git", *args], capture_output=True, env=GIT_ENV)
    if p.returncode != 0:
        err = os.fsdecode(p.stderr).strip().splitlines()
        raise Refuse(f"`git {' '.join(args)}` failed: {err[-1] if err else 'exit ' + str(p.returncode)}")
    return os.fsdecode(p.stdout).split()


def branch_base(tip: str, default: str) -> str:
    """A feature branch's diff base: its newest common ancestor with either the local
    `<default>` or `origin/<default>`. Local `<default>` alone is wrong when it is behind
    `origin`: upstream work the branch was cut over then reads as the branch's own. `origin`
    alone is wrong for a branch cut from a local-only commit, which the unpushed-main group
    already reviews. With no `origin/<default>` the local branch is the only side.

    A branch a recorded PR head holds part of starts where that head and the branch last
    met, the range Step 4a then merges: from the fork point, the commits the
    head's squash landed read as the branch's own. Only for a usable head with commits past
    it; a landed branch (none past it) keeps the fork point."""
    local = git("rev-parse", "--verify", f"refs/heads/{default}^{{commit}}")
    remote = f"refs/remotes/origin/{default}"
    has_remote = subprocess.run(["git", "show-ref", "--verify", "--quiet", remote],
                                capture_output=True, env=GIT_ENV).returncode == 0
    sides = [local]
    if has_remote:
        origin = git("rev-parse", "--verify", f"{remote}^{{commit}}")
        sides.append(origin)
        bases = git("merge-base", "--all", tip, local, origin).split()
        # More than one (a branch holding a local-only commit that merged `origin` in): take
        # origin's, so only local-only commits, which the unpushed-main group reviews, can show.
        base = bases[0] if len(bases) == 1 else git("merge-base", tip, origin)
    else:
        base = git("merge-base", tip, local)
    head, _, replay, extra = recorded_head(_words, tip, sides)
    if not head or extra or not replay:
        return base
    met = _words("merge-base", "--all", head, tip)
    # Past the fork point by construction: every commit of the tip the head lacks is the
    # branch's own, so the head holds the fork point. Two meeting points (a criss-cross) keep
    # the wider range.
    return met[0] if len(met) == 1 else base


def top_level() -> Path:
    """Where the sources are read: the top level of the checkout the command runs in. A
    relative path read from a subdirectory finds no file, hashes as absent, and stops seeing
    every edit to it."""
    found = Path(git("rev-parse", "--show-toplevel"))
    return found if found.is_absolute() else (Path.cwd() / found).resolve()


def hash_files(paths) -> str:
    h, root = hashlib.sha256(), top_level()
    for rel in paths:
        data = read_bytes(root / rel)
        h.update(f"{rel}\0{'absent' if data is None else sha256(data)}\n".encode())
    return h.hexdigest()


def sources(gate: str, sections: list) -> str:
    if gate == "security":
        if sections:
            raise Refuse("the security gate takes no sections")
        cut = ",".join("absent" if d is None else sha256(d) for d in map(read_bytes, FILTER))
        return f"security:{hash_files(SOURCES['security'])}:{cut}"
    bad = [s for s in sections if not s.strip() or re.match(r"#+\s", s) or re.search(r"<[^<>]*>", s)]
    if bad:
        raise Refuse(f"pass each section's name as one argument, without its `## `, or none: {bad!r}")
    if not sections:
        # The set `convention_size.py` derives and hands the agent, by the same function. Imported
        # here: it imports `security_map_filter`, which imports this module.
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        try:
            # An older `convention_size.py` measures its arguments when imported: keep its
            # output out of this script's.
            with contextlib.redirect_stdout(io.StringIO()):
                from convention_size import Unreadable, derive, load
        except (ImportError, SystemExit) as e:
            raise Refuse(f"convention_size.py beside this script is older than it ({e}): run "
                         "`install.sh --update`") from e
        path = top_level() / "CLAUDE.md"
        try:
            sections = derive(load(path))[0] if path.exists() else []
        except Unreadable as e:
            if isinstance(e.__cause__, UnicodeDecodeError):
                raise Refuse(f"CLAUDE.md is not UTF-8 ({e.__cause__})") from e
            raise Refuse(str(e)) from e
    names = sha256("\0".join(sections).encode())
    return f"convention:{names}:" + hash_files(SOURCES["convention"]) + map_program()


def map_program() -> str:
    """The bytes of the convention-map program `## Convention sections` declares, when it does:
    a changed program cuts a different copy, so a verdict on the old one is not reused. With none
    declared, the bytes of the built-in cut's code, `convention_map.py` and `FILTER`, when a
    convention map exists for it to cut (`convention_map.py check`'s `MAP: built-in`). Empty when
    the project has neither, so that key is the key it was before."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            from convention_size import Unreadable, config, load
    except (ImportError, SystemExit) as e:
        raise Refuse(f"convention_size.py beside this script is older than it ({e}): run "
                     "`install.sh --update`") from e
    path = top_level() / "CLAUDE.md"
    try:
        value = config(load(path))["map"] if path.exists() else ""
    except Unreadable as e:
        raise Refuse(str(e)) from e
    if not value:
        if not any((top_level() / rel).is_file() for rel in SOURCES["convention"][1:]):
            return ""
        cut = ",".join("absent" if d is None else sha256(d) for d in map(read_bytes, BUILTIN_CUT))
        return f":map:built-in:{cut}"
    program = top_level() / value.split()[0]
    data = read_bytes(program)
    return f":map:{'absent' if data is None else sha256(data)}"


ARM_MARKER = re.compile(r"<!-- sysop:arm=(\S+) -->[ \t]*\r?\n?")
# The splice's own rules (`tests/skill_runner_text.py`): a marker inside a fence is an example,
# and a name is `/`-separated segments that each start with a letter or digit, so `..` cannot
# climb out of `steps/`.
ARM_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*")
FENCE = re.compile(r"(\s*)(`{3,}|~{3,})(.*)")


def _fenced(lines: list) -> list:
    """Per line, whether it is inside a fence (or is one), by CommonMark's pairing: a closer is
    the opener's character, at least as long, with nothing after it."""
    out, opener = [], None
    for ln in lines:
        m = FENCE.fullmatch(ln.rstrip("\r\n"))
        if opener is None:
            if m and not (m.group(2)[0] == "`" and "`" in m.group(3)):
                opener = m.group(2)
                out.append(True)
            else:
                out.append(False)
        else:
            out.append(True)
            if m and m.group(2)[0] == opener[0] and len(m.group(2)) >= len(opener) and not m.group(3).strip():
                opener = None
    return out


def step_2b(skill_dir: str) -> str:
    """From the `### 2b.` heading to the next line that starts `### `, or the end, with each
    arm marker in it replaced by its `steps/<arm>.md` (Phase 406): the step's arms hold text
    the agents are handed and the twin's spawn line, so the key covers what the runner reads."""
    lines = read_text(Path(skill_dir) / "SKILL.md").splitlines(keepends=True)
    starts = [i for i, ln in enumerate(lines) if ln.startswith("### 2b. ")]
    if len(starts) != 1:
        raise Refuse(f"{skill_dir}/SKILL.md has {len(starts)} `### 2b.` headings, not 1")
    end = next((i for i in range(starts[0] + 1, len(lines)) if lines[i].startswith("### ")), len(lines))
    out = []
    section = lines[starts[0]:end]
    for ln, fenced in zip(section, _fenced(section)):
        m = None if fenced else ARM_MARKER.fullmatch(ln)
        if not m:
            out.append(ln)
            continue
        if not ARM_NAME.fullmatch(m.group(1)):
            raise Refuse(f"Step 2b marks an arm named {m.group(1)!r}, which is not a step file's name")
        body = read_text(Path(skill_dir) / "steps" / f"{m.group(1)}.md")
        # The marker line becomes the file less one trailing newline, as the splice reads it.
        out.append((body[:-1] if body.endswith("\n") else body) + ln[len(ln.rstrip("\r\n")):])
    return "".join(out)


def spawn_line(section: str, role: str) -> tuple:
    lines = [ln for ln in section.splitlines() if f"<!-- sysop:role={role} -->" in ln]
    if len(lines) != 1:
        raise Refuse(f"Step 2b has {len(lines)} lines marked `sysop:role={role}`, not 1")
    model = re.search(r'model: "([^"]+)"', lines[0])
    effort = re.search(r'effort: "([^"]+)"', lines[0])
    if not model:
        raise Refuse(f"the `sysop:role={role}` line names no model")
    return model.group(1), effort.group(1) if effort else ""


# A model id as a transcript names it. It is printed and stored, so nothing else passes.
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]{0,199}")
AGENT_ID = re.compile(r"[A-Za-z0-9_-]+")
# What Claude Code writes in place of a model on a message it made itself.
SYNTHETIC = "<synthetic>"


class Unread(Exception):
    """The transcript cannot say which model answered."""


def _model(value) -> str:
    if not isinstance(value, str) or not MODEL_ID.fullmatch(value):
        raise Unread("a message in its transcript names no model this script can read")
    return value


def transcript(agent: str) -> bytes:
    """The one transcript Claude Code wrote for `agent`, in whichever session spawned it: agent
    ids do not repeat, and a resumed close need not know the session. The path and the format
    are Claude Code's own and undocumented, so every surprise is `Unread`."""
    if not AGENT_ID.fullmatch(agent):
        raise Unread("the id is not one a transcript file is named by")
    try:
        home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        # Resolved: a linked project directory shows one file twice.
        found = {f.resolve() for f in home.glob(f"projects/*/*/subagents/**/agent-{agent}.jsonl")}
        if len(found) != 1:
            raise Unread(f"{len(found)} transcripts are named for it under {ascii(str(home / 'projects'))}, not 1")
        return found.pop().read_bytes()
    except (OSError, RuntimeError) as e:
        raise Unread(f"its transcript could not be read ({type(e).__name__})") from e


def _named(model) -> str:
    """The model a fallback mark names: its id, or the block's `{"model": id}`."""
    try:
        return _model(model.get("model") if isinstance(model, dict) else model)
    except Unread:
        return "a model its transcript does not name"


def answered_by(data: bytes) -> tuple:
    """`(started, over, advisors)` from a transcript: the model the agent started on, every
    model that took over from it, and every model that answered an advisor call, each without
    repeats. An advisor call that got no answer advised nothing.

    A takeover shows in any of three ways, and one is enough: two models wrote messages (a
    refused one counts), the agent was told two identities, or one response was finished by
    another model. The API marks that with a `fallback_message` usage entry and a `fallback`
    content block, and it may show in no other way: every later message can then name the second
    model alone. Anything that cannot be read makes the transcript `Unread` only when the rest
    shows no takeover, and a mark that names no model is still a takeover.

    Messages are compared with messages and identities with identities: a gateway can spell the
    two differently, and the spawn line's alias can be mapped to any id. So a run on an
    unexpected model from its first message is named by the line and not void."""
    wrote, told, asked, fell, advisors, odd = [], [], [], [], [], None
    for line in data.split(b"\n"):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            note = row.get("attachment")
            if isinstance(note, dict) and note.get("type") == "model":
                told.append(_model(note["identity"]["modelId"]))
            if row.get("type") != "assistant" or row["message"].get("model") == SYNTHETIC:
                continue
            usage = row["message"].get("usage")
            turns = (usage.get("iterations") if isinstance(usage, dict) else usage) or []
            content = row["message"].get("content")
            # The takeover marks and the author first: a field that cannot be read stops the row.
            blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
            fell += [_named(t.get("model")) for t in (turns if isinstance(turns, list) else []) if isinstance(t, dict) and t.get("type") == "fallback_message"]
            fell += [_named(b.get("to")) for b in blocks if b.get("type") == "fallback"]
            wrote.append(_model(row["message"].get("model")))
            asked += [_model(t.get("model")) for t in turns if t.get("type") == "message" and t.get("model")]
            advisors += [_model(t.get("model")) for t in turns if t.get("type") == "advisor_message"]
        except Unread as e:
            odd = odd or e
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as e:
            odd = odd or Unread(f"its transcript is not in the form this script knows ({type(e).__name__})")
    started = next((m for m in wrote + told + asked if m not in fell), "")
    over = [m for m in dict.fromkeys(wrote + fell) if m != started] if fell or len(set(wrote)) > 1 else []
    if not over and len(set(told)) > 1:
        started, *over = dict.fromkeys(told)
    if not over and odd:
        raise odd
    if not over and not wrote:
        raise Unread("its transcript holds no message from a model")
    return started, over, list(dict.fromkeys(advisors))


def taken_over(started: str, over: list) -> str:
    return (f"started on {started} and " if started else "") + f"was taken over by {', '.join(over)}"


def by_line(model: str, advisors: list) -> str:
    return f"by {model}" + (f", advised by {', '.join(advisors)}" if advisors else "")


def cmd_answered(args: list) -> int:
    harness, _ = active_harness()
    if harness != "claude":
        print(f"NOT CHECKED: {HARNESS_LABELS[harness]} writes no Claude Code transcript")
        return 0
    if not args or any(not a.strip() or re.search(r"[<>]", a) for a in args):
        raise Refuse("pass the id each agent's completion notice names, one argument each")
    void = False
    for agent in args:
        try:
            started, over, advisors = answered_by(transcript(agent))
        except Unread as e:
            print(f"UNREADABLE: {agent if AGENT_ID.fullmatch(agent) else ascii(agent)} — {e}")
            continue
        if over:
            void = True
            print(f"FALLBACK: {agent} {taken_over(started, over)}")
        else:
            print(f"ANSWERED: {agent} {by_line(started, advisors)}")
    return 4 if void else 0


def key_fields(args: list, with_echo: bool) -> tuple:
    need = 7 if with_echo else 4
    if len(args) < need:
        raise Refuse("missing arguments; see the usage in this script's docstring")
    gate, target, default, skill_dir = args[:4]
    echo = tuple(args[4:7]) if with_echo else None
    sections = args[need:]
    if gate not in GATES:
        raise Refuse(f"{gate!r} is not a gate: {' or '.join(GATES)}")
    if not target.strip() or not default.strip() or re.search(r"<[^<>]*>", target + default + skill_dir):
        raise Refuse("substitute the target, the default branch and the skill directory")
    tip, base = ends(target, default)
    section = step_2b(skill_dir)
    model, effort = spawn_line(section, GATES[gate])
    fields = {"gate": gate, "tip": tip, "base": base, "sources": sources(gate, sections),
              "template": sha256(section.encode()), "model": model, "effort": effort}
    return target, fields, echo


def key_of(fields: dict) -> str:
    return sha256("".join(f"{k}={fields[k]}\n" for k in FIELDS).encode())


def record_path(gate: str, target: str) -> Path:
    return main_root() / "sysop" / "runtime" / "gate-verdicts" / f"{gate}-{sha256(target.encode())[:16]}.json"


def cmd_lookup(args: list) -> int:
    harness, source = active_harness()
    if harness != "claude":
        label = HARNESS_LABELS[harness]
        print(f"MISS: {label} does not reuse Claude Code gate verdicts. {harness_hint(harness, source)}")
        return 3
    target, fields, _ = key_fields(args, with_echo=False)
    key = key_of(fields)
    if not fields["effort"]:
        # No `KEY:` line: the skill records only a target whose lookup printed one.
        print(f"MISS {target} ({key[:12]}): the {GATES[fields['gate']]} spawn line names no "
              "effort, so it runs at the session's, and is never reused")
        return 3
    p = record_path(fields["gate"], target)
    data = read_bytes(p)
    if data is None:
        print(f"MISS {target} ({key[:12]}): no recorded verdict")
        print(f"KEY: {key}")
        return 3
    try:
        rec = json.loads(data.decode("utf-8"))
        stored = {k: rec[k] for k in FIELDS}
        verdict, when = rec["verdict"], rec["recorded"]
        if not isinstance(rec["advised_by"], list):
            raise Unread("`advised_by` is not a list")
        by = by_line(_model(rec["answered_by"]), [_model(m) for m in rec["advised_by"]])
    except (ValueError, KeyError, TypeError, Unread) as e:
        print(f"MISS {target} ({key[:12]}): the record could not be read ({type(e).__name__})")
        print(f"KEY: {key}")
        return 3
    if rec.get("key") != key or stored != fields or verdict != "APPROVED":
        moved = [k for k in FIELDS if stored.get(k) != fields[k]] or ["verdict"]
        print(f"MISS {target} ({key[:12]}): {', '.join(moved)} changed since {when}")
        print(f"KEY: {key}")
        return 3
    print(f"REUSE {target} — verdict reused from {when} ({key[:12]}), answered {by}")
    return 0


def cmd_record(args: list) -> int:
    harness, source = active_harness()
    if harness != "claude":
        label = HARNESS_LABELS[harness]
        raise Refuse(f"{label} cannot write Claude Code gate verdicts. {harness_hint(harness, source)}")
    target, fields, (echo, given, agent) = key_fields(args, with_echo=True)
    echo = echo.strip().lower()
    if not SHA.fullmatch(echo) or echo != fields["tip"]:
        raise Refuse(f"not recorded: the agent echoed {echo!r} and {target} is {fields['tip']} now")
    if not fields["effort"]:
        raise Refuse(f"not recorded: the {GATES[fields['gate']]} spawn line names no effort")
    given = given.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", given):
        raise Refuse(f"not recorded: {given[:20]!r} is not a key: pass the 64 characters the "
                     "lookup printed after `KEY:`")
    key = key_of(fields)
    if given != key:
        raise Refuse(f"not recorded: the key is {key[:12]} now and the lookup before the spawn "
                     f"printed {given[:12]!r}: an input moved while the agent ran")
    try:
        data = transcript(agent)
        started, over, advisors = answered_by(data)
    except Unread as e:
        raise Refuse(f"not recorded: which model answered as {agent!a} could not be read: {e}") from e
    if over:
        raise Refuse(f"not recorded: {agent} {taken_over(started, over)}")
    if echo.encode() not in data:
        raise Refuse(f"not recorded: {agent}'s transcript never names {echo}: pass the id of the "
                     "agent that echoed it")
    p = record_path(fields["gate"], target)
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = {"key": key, "target": target, **fields, "verdict": "APPROVED", "notes": "none",
           "answered_by": started, "advised_by": advisors, "recorded": utc()}
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".gate-verdict-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(rec, f, indent=1)
            f.write("\n")
        os.replace(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    print(f"RECORDED {target} ({key[:12]})")
    return 0


COMMANDS = {"lookup": cmd_lookup, "answered": cmd_answered, "record": cmd_record}


def main(argv: list) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # a locale that cannot print an em dash ends in a traceback
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    if not argv or argv[0] not in COMMANDS:
        print(f"usage: gate_verdict.py {{{'|'.join(COMMANDS)}}} ...", file=sys.stderr)
        return 2
    try:
        return COMMANDS[argv[0]](argv[1:])
    except Refuse as e:
        print(f"gate_verdict: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
