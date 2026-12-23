#!/usr/bin/env python3
"""Scope-overlap primitive for collision-aware claiming (Phase 102).

Given a *candidate* task id and the *in-progress set* (locks + worktrees),
return per in-flight task an overlap verdict — ``likely`` / ``unknown`` /
``possible`` / ``none``, in falling order of risk — plus the evidence (which
paths matched) or, for ``unknown``, the reason. The shared dependency for
both consumer legs of the collision-aware-claiming feature:

  Leg A  ``/claim-task`` Step 2 — a claim-time advisory (this ships in
         Phase 102).
  Leg B  ``/auto-build`` in-flight batch awareness (a fast follow).

Building the same inference twice would itself be a collision (and would drift
like the ``_sanitize_log`` copies did before Phase 68), so both legs call this
one helper rather than re-deriving the logic in skill prose.

Design stance — **advisory, not blocking.** Overlap is a rework cost (the
worktrees kept the builds isolated; a collision surfaces as a recoverable merge
conflict at ``/review-close``), not a data-loss risk. So this tool *warns* and
lets the human decide; it never forbids a claim, and — critically — it **never
breaks the caller's flow**: every normal or degraded path exits 0 (missing
index, absent PyYAML, no in-flight work, an unreadable worktree all degrade to
a note, not a failure). Only an unexpected crash exits non-zero (2). This is
the deliberate contrast with ``next_task.py`` (which exits 1 on invariant
violations because it *is* the operation, not an advisory feeding one).

Two asymmetric scope sources — the load-bearing insight:

- **The candidate's scope is a guess** — it hasn't been planned yet. Inferred,
  lowest-effort-first, from declared signals only (never by planning the task):
  the ``## Key files`` section of the body, then ``blast_radius`` as a coarse
  magnitude hint. Never fabricate paths (Phase 58a discipline). A ``none``
  verdict means "no declared overlap," NOT "provably safe."
- **An in-flight task's scope is a fact** — it is actively building in a
  worktree, so read the real changed set with
  ``git -C <worktree> diff --name-only refs/heads/<default branch>...HEAD`` (plus
  uncommitted). The base is **resolved**, never assumed to be ``main``
  (`Q-380`); when it cannot be resolved the committed half is skipped and the
  assessment says so in a note, rather than quietly reporting uncommitted work
  as the whole scope. Fall back to the lock's ``files_impacted:``, then the
  body's ``## Key files``, when the worktree diff is empty or unreadable.

``none`` and ``unknown`` are different answers. ``none`` means every input
was read and none declares an overlap. ``unknown`` means an input that was
declared could not be read — an unparseable lock, a task body the index names
and the tool cannot open, a ``git`` read that failed in a live worktree, an
unresolvable default branch, a locks directory that cannot be listed — and
what *was* read shows at most a ``possible`` overlap: what was not read could
hold an exact match. Only a ``likely`` found in what was read keeps its grade,
and it carries the reason too. An input that is simply absent (no ``## Key
files``, no ``files_impacted:``, a candidate the index does not list, a
workspace that no longer exists) is not a failed read, so it stays ``none``.
``unknown`` ranks above ``possible`` and below ``likely`` in every caller's
sort.

Usage:
    python3 sysop/scripts/scope_overlap.py <CANDIDATE_ID>            # text advisory
    python3 sysop/scripts/scope_overlap.py <CANDIDATE_ID> --json     # structured

Exit codes:
    0   assessment completed (including every "couldn't assess" degrade path)
    2   unexpected exception (top-level safety net)

``_sanitize_log`` and ``_resolve_canonical_locks_dir`` are duplicated from
``validate_tasks.py`` / ``next_task.py`` (not imported) so this tool matches
the standalone-runnable scripts-tier shape and stays trivially testable in
isolation. Keep them in sync.
"""
from __future__ import annotations

import argparse
import fnmatch
import glob
import io
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# PyYAML lives only in the project venv on PEP-668 hosts (BeanRider ISSUE-0049;
# internal tracker #321). The four fatal copies of this resolution live in
# validate_tasks.py / sitrep_survey.py / next_task.py /
# backfill_completed_dates.py; this one is deliberately NON-fatal and imports
# nothing, because every yaml use below is a local import whose ImportError is
# a documented degrade path. All it does is make that path rarer — extending
# sys.path can only add candidates, so a host that already resolves yaml is
# unaffected, and a host that resolves nothing still degrades exactly as before.
# It PROBES rather than assuming: a candidate is committed to sys.path only once
# `import yaml` actually succeeds from it, and is rolled back otherwise. The
# first draft stopped at the first venv-SHAPED directory, so one empty `.venv`
# disabled the whole search — including the main-checkout arm, which is the
# entire point of it — and a `.venv` shadowed a sibling `venv` that did have
# PyYAML. Order is script-anchored FIRST (this file's ancestors, then the MAIN
# checkout via git-common-dir, since a worktree carries the scripts but never a
# `.venv`), and only then the CWD — CWD-first let an unrelated project's venv
# win. Both layouts, at every root. The git probe strips git's discovery vars
# for the reason `tests/test_git_env_hermeticity.py` exists (BR ISSUE-0048).
# tests/test_venv_pyyaml_bootstrap.py pins this loop against the other four.
#
# Gated on the probe failing, not run unconditionally: prepending a venv's
# site-packages ahead of a *working* interpreter's own would shadow more than
# yaml, so a host that already resolves it must see no sys.path change at all.
try:
    import yaml as _yaml_probe  # noqa: F401
except ImportError:
    _roots = []
    # `list(...)` before the slice: slicing `PurePath.parents` is 3.10+
    # (bpo-35498), and on 3.9 it raises TypeError from inside this very
    # `except ImportError` — the interpreter the block exists to rescue.
    for _cand in list(Path(__file__).resolve().parents)[:3]:
        if _cand not in _roots:
            _roots.append(_cand)
    try:
        _r = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=str(Path(__file__).resolve().parent),
            capture_output=True,
            text=True,
            timeout=5,
            env={_k: _v for _k, _v in os.environ.items()
                 if _k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR",
                               "GIT_INDEX_FILE")},
        )
        if _r.returncode == 0 and _r.stdout.strip():
            _main = (Path(__file__).resolve().parent / _r.stdout.strip()).resolve().parent
            if _main not in _roots:
                _roots.append(_main)
    except (OSError, subprocess.SubprocessError):
        pass
    if Path.cwd() not in _roots:
        _roots.append(Path.cwd())
    _hit = False
    for _root in _roots:
        for _layout in (".venv", "venv"):
            for _site in glob.glob(str(_root / _layout / "lib/python*/site-packages")):
                sys.path.insert(0, _site)
                try:
                    import yaml
                except ImportError:
                    sys.path.remove(_site)
                    continue
                _hit = True
                break
            if _hit:
                break
        if _hit:
            break


# ---------------------------------------------------------------------------
# Constants & module-scope regex (precompile at module load, per convention).
# ---------------------------------------------------------------------------
# git shell-out ceiling — a single worktree diff should be near-instant; the
# timeout only guards a wedged git process from hanging the advisory.
_GIT_TIMEOUT_S = 10

# blast_radius enum (tasks/schema.md § Blast radius). "cross-module" and
# "architectural" are broad-surface — worth a coordinate-anyway note even when
# no path overlap is found, because they collide easily.
_BROAD_BLAST_RADII = {"cross-module", "architectural"}

# Section heading in a body file: ``## Key files`` / ``### Key files`` (2–6 #).
_SECTION_RE = re.compile(r"^(#{2,6})\s+(?P<title>.+?)\s*$")

# Bullet line under a section: ``- foo`` / ``* foo``.
_BULLET_RE = re.compile(r"^\s*[-*]\s+(?P<content>.+?)\s*$")

# Backtick-wrapped spans inside a bullet: ``- `src/api/routes.py` — note``.
_BACKTICK_SPAN_RE = re.compile(r"`([^`]+)`")

# Glob metacharacters — a token carrying any of these is treated as a pattern.
_GLOB_CHARS = set("*?[")

# Extensionless / dotfile config basenames a path heuristic would otherwise
# reject ("." in token is False for Makefile; a leading dot fails the
# not-startswith-"." guard for .env). These are the high-collision shared-infra
# / build-config files (schema.md § Blast radius) the advisory most wants to
# catch, so intake accepts them by exact (case-insensitive) basename match.
_CONFIG_BASENAMES = {
    "makefile", "dockerfile", "procfile", "rakefile", "gemfile", "jenkinsfile",
    "vagrantfile", "brewfile", "caddyfile", "justfile", "containerfile",
    ".env", ".gitignore", ".dockerignore", ".gitattributes", ".npmrc", ".nvmrc",
    ".editorconfig", ".prettierrc", ".eslintrc", ".babelrc",
}


# ---------------------------------------------------------------------------
# _sanitize_log — duplicated from validate_tasks.py / next_task.py so this
# script stays standalone-runnable. Keep the copies in sync.
# ---------------------------------------------------------------------------
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
_CONTROL_RE = re.compile(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _sanitize_log(value: object, max_len: int = 500) -> str:
    """Strip ANSI / control chars + truncate. Used on every printed note so a
    stray traceback or terminal escape can't bleed into stderr. Mirror of
    ``validate_tasks.py:_sanitize_log``."""
    text = str(value)
    text = _ANSI_ESCAPE_RE.sub("", text)
    text = _CONTROL_RE.sub("", text)
    text = text.replace("\n", " ").replace("\r", " ").replace("\0", " ")
    if len(text) > max_len:
        text = text[:max_len] + "..."
    return text


# ---------------------------------------------------------------------------
# Repo paths (monkeypatchable via the None-default function args, per the
# next_task.py pattern — Python snapshots defaults at def-time otherwise).
# ---------------------------------------------------------------------------
_REPO_ROOT = Path(__file__).resolve().parents[2]  # <repo>/sysop/scripts/X.py → <repo> (Phase 128)
_TASKS_DIR = _REPO_ROOT / "tasks"
_INDEX_PATH = _TASKS_DIR / "index.yml"


def _git_discovery_env() -> dict[str, str]:
    """`os.environ` minus git's discovery vars (BeanRider ISSUE-0048).

    `GIT_DIR`/`GIT_WORK_TREE`/`GIT_COMMON_DIR`/`GIT_INDEX_FILE` take precedence
    over `git -C` and git exports them into every hook; stripping them makes
    `-C` authoritative so a probe against a tmpdir resolves there, not the
    invoking repo. Verbatim mirror of validate_tasks.py:_git_discovery_env
    (same zero-dependency-duplicate rationale as _resolve_canonical_locks_dir)."""
    return {
        k: v
        for k, v in os.environ.items()
        if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")
    }


def _resolve_canonical_locks_dir(project_root: Path) -> Path:
    """Resolve the worktree-shared ``sysop/runtime/locks/`` (main repo via git-common-dir,
    Phase 32). Mirror of ``next_task.py:_resolve_canonical_locks_dir`` — kept a
    zero-dependency duplicate so this tool needs no path-shuffling to run."""
    try:
        completed = subprocess.run(
            ["git", "-C", str(project_root), "rev-parse", "--git-common-dir"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            env=_git_discovery_env(),
        )
    except (FileNotFoundError, subprocess.SubprocessError):
        return project_root / "sysop/runtime/locks"
    if completed.returncode != 0:
        return project_root / "sysop/runtime/locks"
    common_dir = completed.stdout.strip()
    if not common_dir:
        return project_root / "sysop/runtime/locks"
    common_path = Path(common_dir)
    if not common_path.is_absolute():
        common_path = (project_root / common_path).resolve()
    return common_path.parent / "sysop/runtime/locks"


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------
@dataclass
class CandidateScope:
    task_id: str
    paths: list[str]
    blast_radius: str
    # "key_files"          — paths came from the body's ## Key files section
    # "blast_radius_only"  — body present but no ## Key files (only the radius)
    # "none"               — candidate not in index, or no body/scope at all
    source: str
    # Why a DECLARED body could not be read ("" when it was read, or none was
    # declared). A body the index names is an input; failing to open it is not
    # the same as it declaring no files.
    unreadable: str = ""


class _ChangedPaths(list):
    """A worktree's changed set, plus what part of it could not be read.

    A list subclass, so the one-argument reader boundary keeps its shape: the
    caching wrappers in `next_task.py` and `/auto-build` store and return the
    object unchanged, and an injected test reader returning a plain list reads
    as fully read."""

    unreadable = ""


class _LockFields(dict):
    """A parsed lock, plus why it could not be read ("" when it was)."""

    unreadable = ""


@dataclass
class Overlap:
    task_id: str  # the in-flight task (or BATCH-N) the candidate may collide with
    verdict: str  # "likely" | "unknown" | "possible" | "none"
    evidence: list[str]  # matched paths (an "unknown" keeps any it did read)
    scope_source: str  # "worktree_diff" | "files_impacted" | "key_files" | "none"
    workspace: str = ""
    branch: str = ""
    reason: str = ""  # which declared input could not be read, on any grade


@dataclass
class Assessment:
    candidate: str
    candidate_scope_source: str
    candidate_paths: list[str]
    candidate_blast_radius: str
    in_flight_count: int  # in-flight tasks assessed (excludes the candidate's own lock)
    overlaps: list[Overlap]  # only verdict != "none"
    max_verdict: str  # "likely" | "unknown" | "possible" | "none"
    broad_radius_note: str = ""
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Index + body reading (soft — degrade to a note, never SystemExit)
# ---------------------------------------------------------------------------
_WARNED: set[str] = set()


def _warn_unreadable(path: Path, exc: BaseException, consequence: str,
                     notes: list | None = None) -> None:
    """Name an input the advisory absorbed. The advisory never blocks, but an
    unreadable file read as "no signal" is a quiet wrong answer. It goes into the
    assessment's `notes` (so `--json` carries it) and to stderr ONCE per file per
    process — `/auto-build` and `/next-task --avoid-inflight` assess many
    candidates in one run, and a per-candidate line repeated it N times."""
    msg = (f"could not read {_sanitize_log(path, 300)} "
           f"({_sanitize_log(f'{type(exc).__name__}: {exc}', 300)}) — {consequence}")
    if notes is not None and msg not in notes:
        notes.append(msg)
    if str(path) not in _WARNED:
        _WARNED.add(str(path))
        print(f"WARN: scope_overlap: {msg}", file=sys.stderr)


def _load_index_soft(index_path: Path) -> dict[str, Any] | None:
    """Load tasks/index.yml. Returns None (caller notes + exits 0) on any
    problem — advisory-non-blocking, so a broken/missing index must not break
    the claim flow."""
    try:
        if not index_path.is_file():
            return None
    except OSError:  # EACCES from a parent directory raises before 3.14; `assess` names it
        return None
    try:
        import yaml  # local import: absence degrades, doesn't crash at module load
    except ImportError:
        return None
    try:
        with open(index_path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
    except Exception as exc:  # any read or parse failure, not only YAMLError (`Q-621`)
        _warn_unreadable(index_path, exc, "no candidate scope can be inferred")
        return None
    return data if isinstance(data, dict) else None


def _resolve_body_path(body_rel: str, base_tasks_dir: Path, project_root: Path) -> Path | None:
    """Resolve a ``body:`` field to an absolute path with a containment check.

    Mirrors ``next_task.py:_resolve_body_path`` two-branch rule, but returns
    None on a containment violation (never SystemExit — an advisory must not
    abort). Refuses to follow a symlink out of the tree."""
    if body_rel.startswith("tasks/"):
        candidate = project_root / body_rel
    else:
        candidate = base_tasks_dir / body_rel
    real_candidate = os.path.realpath(str(candidate))
    base_real = os.path.realpath(str(base_tasks_dir))
    if not (real_candidate == base_real or real_candidate.startswith(base_real + os.sep)):
        return None
    return Path(real_candidate)


def _absent_or_inaccessible(path: Path | str) -> str:
    """"" when ``path`` is simply absent; otherwise why it could not be checked.

    ``Path.is_file()`` and ``os.path.isdir()`` answer False both for a path that
    does not exist and for one behind a directory this user cannot search (from
    Python 3.14, ``is_file`` stops raising for the second). Only ``os.stat``
    tells them apart."""
    try:
        os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return ""
    except (OSError, ValueError) as exc:  # ValueError: a NUL in the path (round 2)
        return f"could not be checked ({type(exc).__name__})"
    return ""


def _looks_like_path(token: str) -> bool:
    """Heuristic: a Key-files bullet token is a path/glob (has a separator, a
    glob char, a known config basename, or a dotted extension) rather than
    prose. Used to filter the *candidate*-side ## Key files bullets — the
    factual worktree diff is trusted verbatim, not shape-filtered."""
    token = token.strip()
    if not token or " " in token or token in (".", ".."):
        return False
    if any(ch in _GLOB_CHARS for ch in token):
        return True
    if "/" in token or token.endswith("/"):
        return True
    if token.lower() in _CONFIG_BASENAMES:  # Makefile / .env / Dockerfile / …
        return True
    # A bare dotted filename (e.g. ``schema.md``, ``routes.py``) with no slash.
    # Reject a leading-dot token that isn't a known dotfile (handled above).
    return "." in token and not token.startswith(".")


def _norm_path(token: str) -> str:
    """Normalize a scope token: strip surrounding quotes/backticks, a leading
    ``./`` or ``/``, and trailing punctuation. Preserves a trailing ``/`` (it
    marks a directory prefix for grading)."""
    t = token.strip().strip("`").strip('"').strip("'").strip()
    t = t.rstrip(",;")
    while t.startswith("./"):
        t = t[2:]
    t = t.lstrip("/")
    return t


def _bullet_scope_tokens(line: str) -> list[str]:
    """Extract path/glob tokens from a single bullet line. Prefers
    backtick-wrapped spans; falls back to whitespace-split path-ish tokens."""
    bm = _BULLET_RE.match(line)
    if not bm:
        return []
    content = bm.group("content")
    spans = _BACKTICK_SPAN_RE.findall(content)
    raw_tokens = spans if spans else content.split()
    out: list[str] = []
    for tok in raw_tokens:
        norm = _norm_path(tok)
        if norm and _looks_like_path(norm):
            out.append(norm)
    return out


def _extract_key_files(body_text: str) -> list[str]:
    """Return the normalized path/glob tokens under the body's ``## Key files``
    section (first matching heading of any level). Empty when absent."""
    in_section = False
    out: list[str] = []
    for line in body_text.splitlines():
        m = _SECTION_RE.match(line)
        if m:
            in_section = "key files" in m.group("title").strip().lower()
            continue
        if in_section:
            out.extend(_bullet_scope_tokens(line))
    # de-dupe, preserve order
    seen: set[str] = set()
    deduped: list[str] = []
    for p in out:
        if p not in seen:
            seen.add(p)
            deduped.append(p)
    return deduped


def _candidate_scope(
    candidate_id: str,
    index_data: dict[str, Any] | None,
    base_tasks_dir: Path,
    project_root: Path,
    notes: list | None = None,
) -> CandidateScope:
    """Infer the candidate's likely file scope from declared signals only."""
    if not index_data:
        return CandidateScope(candidate_id, [], "", "none")
    tasks = index_data.get("tasks") or []
    if not isinstance(tasks, list):  # `tasks: 5` used to end the advisory at exit 2
        return CandidateScope(candidate_id, [], "", "none",
                              unreadable="tasks/index.yml's `tasks:` is not a list, so "
                              f"{candidate_id}'s scope is unknown")
    entry = next(
        (t for t in tasks if isinstance(t, dict) and t.get("id") == candidate_id),
        None,
    )
    if entry is None:
        return CandidateScope(candidate_id, [], "", "none")
    blast = str(entry.get("blast_radius") or "")
    body_rel = entry.get("body")
    if not isinstance(body_rel, str) or not body_rel:
        # No body → radius is the only signal.
        return CandidateScope(candidate_id, [], blast, "blast_radius_only" if blast else "none")
    fallback = "blast_radius_only" if blast else "none"
    body_path = _resolve_body_path(body_rel, base_tasks_dir, project_root)
    if body_path is None:
        return CandidateScope(candidate_id, [], blast, fallback,
                              unreadable=f"{candidate_id}'s body {_sanitize_log(body_rel, 200)} "
                              "resolves outside tasks/, so it was not read")
    why = ""
    try:
        is_file = body_path.is_file()
    except OSError as exc:  # EACCES from a parent directory raises before 3.14
        is_file, why = False, f"could not be checked ({type(exc).__name__})"
    if not is_file and not why:
        why = _absent_or_inaccessible(body_path) or "is named in the index and is not a file"
    if not is_file:
        return CandidateScope(candidate_id, [], blast, fallback,
                              unreadable=f"{candidate_id}'s body "
                              f"{_sanitize_log(body_rel, 200)} {why}")
    try:
        text = body_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        _warn_unreadable(body_path, exc, f"{candidate_id}'s ## Key files are unknown; "
                         "only its blast_radius is used", notes)
        return CandidateScope(candidate_id, [], blast, fallback,
                              unreadable=f"{candidate_id}'s body could not be read "
                              f"({type(exc).__name__})")
    paths = _extract_key_files(text)
    if paths:
        return CandidateScope(candidate_id, paths, blast, "key_files")
    return CandidateScope(candidate_id, [], blast, fallback)


# ---------------------------------------------------------------------------
# Lock + worktree reading (the in-flight, factual side)
# ---------------------------------------------------------------------------
def _parse_lock_file(path: Path, notes: list | None = None) -> dict[str, Any]:
    """Lock files are YAML-shaped. Parse defensively; an empty mapping on
    failure, carrying ``.unreadable`` to say why. Follows
    ``sitrep_survey.py:_load_lock_file``: an empty file or a YAML list or scalar
    parses to no fields and is unreadable, while a mapping (even ``{}``) is a
    readable lock. Parsed by ``sitrep_survey.load_lock_text``, so ``workspace:``
    and ``branch:`` are read as their lines read."""
    out = _LockFields()
    try:
        import yaml  # noqa: F401  (availability probe: the parse is sitrep_survey's)
    except ImportError:
        out.unreadable = "its lock could not be parsed (PyYAML unavailable)"
        return out
    survey = _survey_module()
    if survey is None:
        out.unreadable = "its lock could not be parsed (sitrep_survey.py could not be imported)"
        return out
    try:
        data = survey.load_lock_text(path.read_text(encoding="utf-8"))
    except Exception as exc:  # PyYAML raises KeyError, TypeError, … too (`Q-621`)
        _warn_unreadable(path, exc, "this in-flight claim's lock fields are unknown",
                         notes)
        out.unreadable = f"its lock could not be read ({type(exc).__name__})"
        return out
    if isinstance(data, dict):
        out.update(data)
    else:
        out.unreadable = "its lock parsed to no fields"
    return out


# The `task_id` of the one overlap that stands for an unlistable locks directory.
LOCKS_UNREADABLE = "sysop/runtime/locks"


class _Locks(list):
    """The parsed locks, plus why the locks directory could not be listed ("")."""

    unreadable = ""


def _read_locks(project_root: Path, notes: list | None = None) -> _Locks:
    """Return the parsed lock dicts (id-bearing) under the canonical sysop/runtime/locks/.

    ``glob`` returns ``[]`` for a directory it cannot list, which read as "no work in
    flight"; the listing is taken with ``os.listdir`` so that failure is named."""
    locks_dir = _resolve_canonical_locks_dir(project_root)
    out = _Locks()
    try:
        is_dir = locks_dir.is_dir()
    except OSError:  # EACCES from a parent directory raises before 3.14
        is_dir = False
    if not is_dir:
        why = _absent_or_inaccessible(locks_dir)
        if why:
            out.unreadable = f"the locks directory {why}"
        return out
    try:
        names = os.listdir(locks_dir)
    except OSError as exc:
        out.unreadable = f"the locks directory could not be listed ({type(exc).__name__})"
        return out
    for p in sorted(str(locks_dir / n) for n in names if n.endswith(".lock")):
        if os.path.basename(p) == ".gitkeep":
            continue
        raw = _parse_lock_file(Path(p), notes)
        task_id = raw.get("task_id") or Path(p).stem
        raw["task_id"] = str(task_id)
        out.append(raw)
    return out


def _git_name(raw: bytes) -> str:
    """A path git printed under ``-z``, as text.

    A name that is not UTF-8 keeps its bytes as a visible ``\\xe9`` escape. It
    can match no task's key files either way, since those are UTF-8 text, and it
    is never handed back to git. What it must not become is a lone surrogate
    (``os.fsdecode``): every caller that prints this module's evidence would then
    die on a strict stdout, `/auto-build`'s pool read and `next_task
    --avoid-inflight` among them (Phase 334's round)."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("utf-8", "backslashreplace")


def _run_git_name_only(workspace: str, base: str) -> tuple[bool, list[str]]:
    """``git -C <ws> diff --name-only --no-renames -z <base>...HEAD``. Returns
    (base_resolved, paths). base_resolved is False when the ref doesn't exist / git errors.

    ``--no-renames`` lists a rename under its old path too: paired, a branch that moved
    ``src/a.py`` to another directory named only the new path, so a candidate keyed on
    ``src/a.py`` graded ``none`` while git's merge would carry its edit into the moved file.

    ``-z`` and ``_git_name``, not ``text=True`` (`Q-612`): without ``-z`` git
    prints a non-ASCII name as a quoted octal escape (``"n\\303\\251.py"``) under
    the default ``core.quotePath``, so it matched no task's key files, and under
    ``core.quotePath=false`` a non-UTF-8 name ended the advisory.

    ``base`` is the default branch's NAME, read as ``refs/heads/<name>``: bare, a
    same-named tag resolves first, and a tag at the branch's tip read every
    committed path as unchanged (`Q-703`)."""
    ref = base if base.startswith("refs/") else f"refs/heads/{base}"
    try:
        r = subprocess.run(
            ["git", "-C", workspace, "diff", "--name-only", "--no-renames", "-z", f"{ref}...HEAD"],
            capture_output=True,
            timeout=_GIT_TIMEOUT_S,
            check=False,
            env=_git_discovery_env(),  # a hook's GIT_DIR must not redirect the read (round 2)
        )
    except (FileNotFoundError, subprocess.SubprocessError):
        return False, []
    if r.returncode != 0:
        return False, []
    return True, [_git_name(n) for n in r.stdout.split(b"\0") if n]


def _run_git_porcelain(workspace: str) -> _ChangedPaths:
    """Uncommitted + untracked paths via ``git status --porcelain -z``. Best-effort
    — captures work not yet committed on the branch. On any error it returns an
    empty list whose ``.unreadable`` says so, because "nothing uncommitted" and
    "git could not say" must not reach the grade as the same answer.

    Under ``-z`` a name is never quoted, and a rename or copy is two fields,
    ``XY <new>`` then ``<old>``: both are kept, as the committed half's ``--no-renames``
    keeps both."""
    try:
        r = subprocess.run(
            ["git", "-C", workspace, "status", "--porcelain", "-z"],
            capture_output=True,
            timeout=_GIT_TIMEOUT_S,
            check=False,
            env=_git_discovery_env(),
        )
    except (FileNotFoundError, subprocess.SubprocessError) as exc:
        failed = _ChangedPaths()
        failed.unreadable = f"git status failed in its worktree ({type(exc).__name__})"
        return failed
    if r.returncode != 0:
        failed = _ChangedPaths()
        failed.unreadable = f"git status failed in its worktree (exit {r.returncode})"
        return failed
    out: list[str] = []
    fields = iter(r.stdout.split(b"\0"))
    for f in fields:
        if len(f) < 4:
            continue
        path = _git_name(f[3:])  # strip the 2-char XY status + separating space
        if path:
            out.append(path)
        if b"R" in f[:2] or b"C" in f[:2]:
            old = next(fields, None)  # the rename's or copy's source path
            if old:
                out.append(_git_name(old))
    return _ChangedPaths(out)


def _resolve_default_branch_for(checkout: str) -> str:
    """The repository's default branch NAME, or "" when it cannot be resolved.

    `Q-380`: this used to be the literal pair ``("main", "origin/main")``, so on
    a `master`-default consumer both probes failed, the committed half of every
    advisory came back empty, and nothing said so.

    The tree deliberately holds exactly **two** behaviourally-pinned resolvers
    (bash `_git_lib.sh`, Python `sitrep_survey.resolve_default_branch`, pinned
    to each other by `tests/test_default_branch_resolution.py`); a third copy
    here would be the defect, not the fix. So this imports the survey's rather
    than re-deriving it — both modules are loop-excluded (`install.sh`), so they
    always ship together.

    **The import is guarded, and that guard is load-bearing, not defensive
    boilerplate.** `sitrep_survey` resolves PyYAML at module scope and
    `sys.exit(2)`s when it cannot find it — so a plain import would convert this
    module's documented "absent PyYAML degrades to a note" path into a hard exit
    2, breaking the never-break-the-caller contract stated at the top of this
    file. `SystemExit` derives from `BaseException`, so it must be named
    explicitly; a bare ``except Exception`` would not catch it.
    """
    if not checkout:
        return ""
    survey = _survey_module()
    if survey is None:
        return ""
    try:
        return survey.resolve_default_branch(Path(checkout)) or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _survey_module():
    """``sitrep_survey``, imported under the guard `_resolve_default_branch_for`
    describes, or None when it cannot be imported."""
    _scripts = str(Path(__file__).resolve().parent)
    _added = _scripts not in sys.path
    if _added:
        sys.path.insert(0, _scripts)
    _stderr = sys.stderr
    try:
        # Silence the import, not just its exit: `sitrep_survey` PRINTS a PyYAML fix
        # message before the `sys.exit(2)` caught below, and swallowing the exit does not
        # unwrite the message. `/claim-task` Step 2 surfaces this tool's output verbatim,
        # so that text reached the operator naming a script they never invoked.
        sys.stderr = io.StringIO()
        import sitrep_survey
        return sitrep_survey
    except (ImportError, SystemExit):
        return None
    finally:
        sys.stderr = _stderr
        if _added and _scripts in sys.path:
            sys.path.remove(_scripts)


def _git_can_read(workspace: str) -> tuple[bool, str]:
    """Whether git can open ``workspace`` as a checkout at all, and why not.

    Asked before any other read, so a broken worktree (a dangling ``.git`` file)
    is reported as that, not as an unresolvable default branch with a remedy that
    cannot help."""
    try:
        r = subprocess.run(["git", "-C", workspace, "rev-parse", "--git-dir"],
                           capture_output=True, timeout=_GIT_TIMEOUT_S, check=False,
                           env=_git_discovery_env())
    except (FileNotFoundError, subprocess.SubprocessError) as exc:
        return False, f"git could not read its worktree ({type(exc).__name__})"
    if r.returncode != 0:
        return False, f"git could not read its worktree (exit {r.returncode})"
    return True, ""


def _worktree_changed_paths(workspace: str) -> list[str]:
    """The single git boundary (mocked in tests). Real changed set of a live
    worktree: committed-on-branch (``<default branch>...HEAD``) ∪ uncommitted.
    Returns [] when the workspace isn't a readable git worktree.

    **One argument, deliberately.** The suite injects this boundary by two
    equally-used routes — ``assess(..., worktree_reader=...)`` and
    monkeypatching this module attribute — and both pass a one-argument
    callable, so threading a resolved base in as a second parameter breaks the
    second route. The base is therefore resolved *here*, per workspace, which
    is also the more correct reading: a workspace is its own checkout and is
    entitled to its own answer.

    An unresolvable base skips the committed half entirely rather than falling
    back to a literal `main` — falling back is the `Q-380` defect. ``assess``
    emits the note that says it happened; dropping silently to uncommitted-only
    is what made the original wrong answer invisible.

    Whatever could not be read — the committed half for want of a base, or
    either git call failing — is named on the result's ``.unreadable``, so a
    grade built from what was left can say it is incomplete. A workspace that
    is not a directory is absent, not unreadable: there is no worktree to read."""
    if not workspace:
        return []
    if not os.path.isdir(workspace):
        why = _absent_or_inaccessible(workspace)
        if not why:
            return []
        failed = _ChangedPaths()
        failed.unreadable = f"its worktree {why}"
        return failed
    readable, why = _git_can_read(workspace)
    if not readable:
        failed = _ChangedPaths()
        failed.unreadable = why
        return failed
    missed: list[str] = []
    committed: list[str] = []
    base = _resolve_default_branch_for(workspace)
    if not base:
        missed.append("its default branch could not be resolved, so committed work "
                      "was not read")
    else:
        ok, lines = _run_git_name_only(workspace, base)
        if ok:
            committed = lines
        else:
            missed.append(f"git diff {_sanitize_log(base, 100)}...HEAD failed in its worktree")
    uncommitted = _run_git_porcelain(workspace)
    if uncommitted.unreadable:
        missed.append(uncommitted.unreadable)
    out = _ChangedPaths(sorted({_norm_path(p) for p in (committed + uncommitted) if p}))
    out.unreadable = "; ".join(missed)
    return out


def _lock_files_impacted(raw: dict[str, Any]) -> list[str]:
    """Extract paths from a lock's ``files_impacted:`` list. This is a *declared*
    factual scope (a fallback for the worktree diff), so it's trusted verbatim
    rather than shape-filtered — only placeholder-shaped entries are dropped:
    the ``(update manually or via git diff --name-only refs/heads/<default branch>...HEAD)`` seed
    claim_task.sh writes, and any parenthetical / spaced note (real repo paths
    carry no spaces). Trusting the list keeps extensionless config files
    (``Makefile``, ``.env``) the prose heuristic would otherwise discard."""
    items = raw.get("files_impacted") or []
    if not isinstance(items, list):
        return []
    out: list[str] = []
    for it in items:
        if not isinstance(it, str):
            continue
        stripped = it.strip()
        if not stripped or " " in stripped or stripped.startswith("("):
            continue  # the claim_task.sh placeholder or a placeholder-shaped note
        norm = _norm_path(it)
        if norm:
            out.append(norm)
    return out


def _inflight_scope(
    raw: dict[str, Any],
    base_tasks_dir: Path,
    project_root: Path,
    index_data: dict[str, Any] | None,
    worktree_reader,
    notes: list | None = None,
) -> tuple[list[str], str, list[str]]:
    """Resolve one in-flight lock's scope, best-source-first. Returns
    (paths, source, missed), where ``missed`` names every input on the way that
    was declared and could not be read. A source that was never consulted is
    not in it: a readable worktree diff means the body is not opened."""
    missed: list[str] = []
    lock_why = getattr(raw, "unreadable", "")
    if lock_why:
        missed.append(lock_why)
    workspace = str(raw.get("workspace") or "")
    diff_paths = worktree_reader(workspace) if workspace else []
    diff_why = getattr(diff_paths, "unreadable", "")
    if diff_why:
        missed.append(diff_why)
    if diff_paths:
        return diff_paths, "worktree_diff", missed
    impacted = _lock_files_impacted(raw)
    if impacted:
        return impacted, "files_impacted", missed
    # Last resort: the in-flight task's own body ## Key files.
    task_id = str(raw.get("task_id") or "")
    if task_id and index_data:
        cand = _candidate_scope(task_id, index_data, base_tasks_dir, project_root, notes)
        if cand.unreadable:
            missed.append(cand.unreadable)
        if cand.paths:
            return cand.paths, "key_files", missed
    return [], "none", missed


# ---------------------------------------------------------------------------
# Grading — pure, no I/O
# ---------------------------------------------------------------------------
def _is_glob(token: str) -> bool:
    return any(ch in _GLOB_CHARS for ch in token)


def _grade(candidate_paths: list[str], inflight_paths: list[str]) -> tuple[str, list[str]]:
    """Grade candidate (guessed) scope ∩ in-flight (actual) scope.

    exact path match → ``likely``; glob intersection or same directory →
    ``possible``; disjoint → ``none``. Pure function."""
    likely: set[str] = set()
    possible: set[str] = set()
    inflight = [p for p in inflight_paths if p]
    for c in candidate_paths:
        if not c:
            continue
        c_is_glob = _is_glob(c)
        c_is_dir = c.endswith("/")
        c_bare = c.rstrip("/")
        c_dir = os.path.dirname(c_bare)
        for i in inflight:
            # exact concrete match → likely
            if not c_is_glob and not c_is_dir and c == i:
                likely.add(i)
                continue
            # candidate is a directory prefix → possible
            if c_is_dir and (i == c_bare or i.startswith(c)):
                possible.add(i)
                continue
            # candidate glob matches the in-flight path → possible
            if c_is_glob and fnmatch.fnmatch(i, c):
                possible.add(i)
                continue
            # in-flight token is itself a glob matching the candidate → possible
            if _is_glob(i) and fnmatch.fnmatch(c_bare, i):
                possible.add(i)
                continue
            # same directory (both non-root) → possible
            if c_dir and c_dir == os.path.dirname(i):
                possible.add(i)
                continue
    if likely:
        return "likely", sorted(likely)
    if possible:
        return "possible", sorted(possible)
    return "none", []


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
# `unknown` sits above `possible` and below `likely` (the maintainer's call, Phase 339): an
# input that could not be read may hide an exact-path conflict, so it must not
# sort as clear or as a same-directory guess, but a KNOWN exact-path conflict
# is still the worse answer. `next_task.py` keeps a copy of this table.
_VERDICT_RANK = {"none": 0, "possible": 1, "unknown": 2, "likely": 3}


def assess(
    candidate_id: str,
    index_path: Path | None = None,
    base_tasks_dir: Path | None = None,
    project_root: Path | None = None,
    worktree_reader=None,
) -> Assessment:
    """Assess the candidate against every in-flight lock. ``worktree_reader``
    is injectable (defaults to the real git boundary) so tests drive the
    factual side without a git repo."""
    if index_path is None:
        index_path = _INDEX_PATH
    if base_tasks_dir is None:
        base_tasks_dir = _TASKS_DIR
    if project_root is None:
        project_root = _REPO_ROOT
    # `Q-380`: the reader resolves its own base per workspace. This second
    # resolve exists only to decide whether to SAY so — the defect filed was
    # not the empty answer, it was the silence around it. It runs only on the
    # real git boundary, because an injected reader means the boundary is faked
    # and the note would then describe a repository the test never built.
    # `Q-380`/`M2`: ask each WORKSPACE, not the project root. The reader resolves per
    # workspace, so a note derived from the root describes a different repository whenever
    # the two differ — which `mode: clone` makes routine. Resolving here duplicates the
    # reader's call; that is the price of a single-argument injectable boundary.
    #
    # Gated on the workspace being a real directory, NOT on how the reader was injected.
    # The first cut used `worktree_reader is None` and justified it as "an injected reader
    # means the boundary is faked" — which is false for the tree's only production
    # injection: `/auto-build` injects a CACHING WRAPPER around the real
    # `_worktree_changed_paths`, so the note this entry exists to add was silent on that
    # whole path (Phase 255 round, guards lens). A workspace that is not a readable
    # directory has no committed half to lose, so it needs no note either — which is the
    # same test `_worktree_changed_paths` already makes.
    if worktree_reader is None:
        worktree_reader = _worktree_changed_paths
    unresolved_workspaces: list[str] = []

    notes: list[str] = []
    index_data = _load_index_soft(index_path)
    if index_data is None:
        notes.append(
            "no readable tasks/index.yml (or PyYAML unavailable) — "
            "candidate scope could not be inferred"
        )

    cand = _candidate_scope(candidate_id, index_data, base_tasks_dir, project_root, notes)
    # What the candidate side could not read. An index that EXISTS and did not
    # load (unparseable, not a mapping, PyYAML missing) is a failed read; a
    # missing index is absent, and stays `none`.
    cand_missed: list[str] = []
    try:
        index_exists, index_why = index_path.is_file(), ""
    except OSError as exc:
        index_exists, index_why = False, f"could not be checked ({type(exc).__name__})"
    if not index_exists and not index_why:
        index_why = _absent_or_inaccessible(index_path)  # 3.14's is_file() answers False
    if index_data is None and (index_exists or index_why):
        cand_missed.append(f"tasks/index.yml {index_why or 'could not be read'}, so "
                           f"{candidate_id}'s scope is unknown")
    if cand.unreadable:
        cand_missed.append(cand.unreadable)
    if cand.source == "none" and index_data is not None:
        notes.append(
            f"{candidate_id} not found in index (or has no body) — "
            "overlap assessed only against in-flight facts I could read"
        )

    locks = _read_locks(project_root, notes)
    overlaps: list[Overlap] = []
    if locks.unreadable:
        # No lock could be read, so no in-flight task can be named: one overlap
        # stands for the whole unreadable set, and the count stays 0.
        overlaps.append(Overlap(task_id=LOCKS_UNREADABLE, verdict="unknown", evidence=[],
                                scope_source="none", reason=locks.unreadable))
    in_flight_count = 0
    for raw in locks:
        tid = str(raw.get("task_id") or "")
        if not tid or tid == candidate_id:
            continue  # skip the candidate's own lock (defensive) + unnamed locks
        in_flight_count += 1
        _ws = str(raw.get("workspace") or "")
        if _ws:
            # The probe runs only once resolution has failed: per candidate it
            # was one git call per lock, ~25% of a run (round 2, execution lens).
            if (os.path.isdir(_ws) and not _resolve_default_branch_for(_ws)
                    and _git_can_read(_ws)[0]):
                unresolved_workspaces.append(tid)
        paths, src, missed = _inflight_scope(
            raw, base_tasks_dir, project_root, index_data, worktree_reader, notes
        )
        verdict, evidence = _grade(cand.paths, paths)
        reason = "; ".join(cand_missed + missed)
        if reason and _VERDICT_RANK[verdict] < _VERDICT_RANK["unknown"]:
            # Something declared was not read, and it could hold an exact match.
            # Saying `none` (or `possible`) here is the silence `Q-613` filed.
            verdict = "unknown"
        if verdict != "none":
            overlaps.append(
                Overlap(
                    task_id=tid,
                    verdict=verdict,
                    evidence=evidence,
                    scope_source=src,
                    workspace=str(raw.get("workspace") or ""),
                    branch=str(raw.get("branch") or ""),
                    reason=reason,
                )
            )

    if unresolved_workspaces:
        notes.append(
            "could not resolve the default branch of "
            + ", ".join(sorted(unresolved_workspaces))
            + "'s workspace, so THAT task's scope was read from UNCOMMITTED changes only "
            "— work already committed on its branch is invisible to this advisory. "
            "fix: run `git remote set-head origin --auto` in that workspace"
        )

    overlaps.sort(key=lambda o: (-_VERDICT_RANK[o.verdict], o.task_id))
    max_verdict = "none"
    for o in overlaps:
        if _VERDICT_RANK[o.verdict] > _VERDICT_RANK[max_verdict]:
            max_verdict = o.verdict

    broad_note = ""
    if (
        cand.blast_radius in _BROAD_BLAST_RADII
        and in_flight_count > 0
        and max_verdict != "likely"
    ):
        broad_note = (
            f"{candidate_id} is {cand.blast_radius} — broad-surface work collides "
            "easily even without a declared path match; coordinate with the "
            "in-flight set before claiming."
        )

    return Assessment(
        candidate=candidate_id,
        candidate_scope_source=cand.source,
        candidate_paths=cand.paths,
        candidate_blast_radius=cand.blast_radius,
        in_flight_count=in_flight_count,
        overlaps=overlaps,
        max_verdict=max_verdict,
        broad_radius_note=broad_note,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
_VERDICT_PREFIX = {
    "likely": "likely merge conflict",
    "unknown": "overlap unknown",
    "possible": "possible overlap",
}


def render_text(a: Assessment) -> str:
    """Human-readable advisory for ``/claim-task`` to print. Warns on overlap;
    reassures when clean; states the honest 'this is a guess' caveat."""
    lines: list[str] = []
    if a.in_flight_count == 0 and not a.overlaps:
        lines.append(f"✓ No work in flight — nothing for {a.candidate} to collide with.")
        for n in a.notes:
            lines.append(f"  · note: {n}")
        return "\n".join(lines) + "\n"

    if not a.overlaps:
        lines.append(
            f"✓ No declared overlap between {a.candidate} and "
            f"{a.in_flight_count} task(s) in flight."
        )
        if a.candidate_scope_source == "key_files":
            lines.append(
                f"  (compared {a.candidate}'s ## Key files against each in-flight "
                "worktree's changed set — a pre-plan guess, not a guarantee.)"
            )
        else:
            lines.append(
                "  (couldn't read a ## Key files list for the candidate, so this "
                "is a weak signal — no path overlap detected, but scope is a guess.)"
            )
        if a.broad_radius_note:
            lines.append(f"  ⚠ {a.broad_radius_note}")
        for n in a.notes:
            lines.append(f"  · note: {n}")
        return "\n".join(lines) + "\n"

    if all(o.verdict == "unknown" for o in a.overlaps):
        header = "⚠  Overlap with work in flight could not be ruled out:"
    else:
        header = "⚠  Overlap with work in flight:"
    lines.append(header)
    for o in a.overlaps:
        where = f" · {o.workspace}" if o.workspace else ""
        label = _VERDICT_PREFIX.get(o.verdict, o.verdict)
        shared = ", ".join(o.evidence[:6])
        if len(o.evidence) > 6:
            shared += f", +{len(o.evidence) - 6} more"
        if o.task_id == LOCKS_UNREADABLE:  # a directory, not a task in flight
            lines.append(f"   {o.task_id}/ — {label}: no in-flight task can be named")
        elif o.verdict == "unknown":
            lines.append(f"   {o.task_id} (in flight{where}) — {label}")
        else:
            lines.append(f"   {o.task_id} (in flight{where}) — {label} at /review-close")
        if shared:
            lines.append(f"     shared: {shared}")
        if o.reason:
            lines.append(f"     why: {_sanitize_log(o.reason)}")
    if a.broad_radius_note:
        lines.append(f"   ⚠ {a.broad_radius_note}")
    lines.append(
        "   Overlap is recoverable rework, not corruption — claim anyway, or pick a "
        "non-overlapping task (/next-task surfaces the clear ones)."
    )
    for n in a.notes:
        lines.append(f"   · note: {n}")
    return "\n".join(lines) + "\n"


def render_json(a: Assessment) -> str:
    return (
        json.dumps(
            {
                "candidate": a.candidate,
                "candidate_scope_source": a.candidate_scope_source,
                "candidate_paths": a.candidate_paths,
                "candidate_blast_radius": a.candidate_blast_radius,
                "in_flight_count": a.in_flight_count,
                "max_verdict": a.max_verdict,
                "broad_radius_note": a.broad_radius_note,
                "overlaps": [
                    {
                        "task_id": o.task_id,
                        "verdict": o.verdict,
                        "evidence": o.evidence,
                        "scope_source": o.scope_source,
                        "workspace": o.workspace,
                        "branch": o.branch,
                        "reason": o.reason,
                    }
                    for o in a.overlaps
                ],
                "notes": a.notes,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Advisory scope-overlap check: does a candidate task collide with "
            "work already in flight? Non-blocking — always exits 0 unless it crashes."
        )
    )
    parser.add_argument("candidate", help="the candidate task ID to assess (e.g. FEAT-FOO)")
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit structured JSON instead of the text advisory",
    )
    args = parser.parse_args(argv)

    a = assess(args.candidate)
    if args.json:
        sys.stdout.write(render_json(a))
    else:
        sys.stdout.write(render_text(a))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001 — top-level safety net (advisory: never break the caller)
        print(
            f"WARN: scope_overlap.py could not complete: {_sanitize_log(str(e)[:500])}",
            file=sys.stderr,
        )
        # Exit 2 so a caller *can* distinguish a crash, but the advisory is
        # non-blocking: /claim-task treats any non-zero as "advisory unavailable,
        # proceed" rather than halting the claim.
        sys.exit(2)
