#!/usr/bin/env python3
"""Antigravity (`agy`) lifecycle hooks: `stop` (nonce-bound envelopes) and `session-start` (full CLAUDE.md)."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parse_subagent_envelope as pse  # noqa: E402

# Antigravity truncates rule files (`AGENTS.md`) at 24,000 bytes after `@[label](path)`
# expansion, and truncates a single `SessionStart` `systemMessage` around ~48 KB.
# Multi-chunk `injectSteps` (<= 32,000 bytes each) delivers full `CLAUDE.md` without
# truncation (measured on agy 1.5.23 with 5 x 35 KB = 175 KB).
AGY_RULE_CAP_BYTES = 24000
OVERLAP_START_BYTES = 22000
MAX_CHUNK_BYTES = 32000
MAX_CHUNKS = 16
AGENTS_INCLUDE_TOKEN = "@[CLAUDE.md](CLAUDE.md)"

CLAIM_PHASES = frozenset({"plan", "review", "exec", "answers"})
_RUN_ID_RE = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")
_NONCE_RE = re.compile(r"[0-9a-f]{32}")

_GIT_ENV = {
    k: v for k, v in os.environ.items()
    if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")
}


def _checkout_root(cwd: str) -> Path:
    """Resolve the checkout top level from hook payload `cwd` (never `.agents/`)."""
    base = Path(cwd) if cwd else Path.cwd()
    try:
        proc = subprocess.run(
            ["git", "-C", str(base), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, env=_GIT_ENV, timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return Path(proc.stdout.strip()).resolve()
    except (OSError, subprocess.SubprocessError):
        pass
    return base.resolve()


def _extract_model_responses(transcript_path: str) -> list[str]:
    """Read ONLY model outputs (`source == MODEL` and `type == PLANNER_RESPONSE`) from agy JSONL.

    Tool outputs carry `source == MODEL, type == GENERIC` and prompts carry
    `source == SYSTEM, type == SYSTEM_MESSAGE`; filtering strictly on both fields
    ensures we never adopt prompt templates or tool results as a subagent envelope.
    """
    if not transcript_path:
        return []
    p = Path(transcript_path)
    if not p.is_file():
        return []
    out: list[str] = []
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        if obj.get("source") == "MODEL" and obj.get("type") == "PLANNER_RESPONSE":
            content = obj.get("content")
            if isinstance(content, str) and content.strip():
                out.append(content)
    return out


def _pick_final_model_message(responses: list[str]) -> str:
    """Return strictly the final non-empty PLANNER_RESPONSE (never an earlier draft)."""
    return responses[-1] if responses else ""


def _claim_dispatch_binding(
    repo_root: str, safe_task_id: str, safe_phase: str, raw_block: str, conv_id: str
) -> tuple[dict[str, Any] | None, str | None]:
    """Verify PHASE, RUN, and DISPATCH and atomically claim the single active unconsumed dispatch.

    Returns ``(binding, error_reason)``. Refuses any envelope without a valid claim `PHASE:`
    (never sealing an unbound `<TASK>.json`), refuses any stale run/phase/nonce that does not
    match `sysop/runtime/claim/<TASK>/agy-active-dispatch.json` and `agy-<phase>-dispatch.json`,
    and uses an atomic `O_EXCL` marker (`.agy-<phase>-<nonce>.consumed`) so concurrent `Stop`
    hooks racing on one nonce can never seal more than once or mismatch `consumed_by`/`agent_id`.
    """
    if not safe_phase:
        return None, "envelope missing PHASE: field (refusing to seal unbound <TASK>.json)"
    if safe_phase not in CLAIM_PHASES:
        return None, f"envelope carries unrecognized claim PHASE: {safe_phase!r}"

    runs = re.findall(r"(?m)^RUN:[ \t]*(\S+)[ \t]*$", raw_block)
    nonces = re.findall(r"(?m)^DISPATCH:[ \t]*(\S+)[ \t]*$", raw_block)
    if len(runs) != 1 or not _RUN_ID_RE.fullmatch(runs[0]):
        return None, "envelope missing a valid RUN: field for claim dispatch binding"
    if len(nonces) != 1 or not _NONCE_RE.fullmatch(nonces[0]):
        return None, "envelope missing a valid DISPATCH: nonce for claim dispatch binding"
    run_id, nonce = runs[0], nonces[0]

    claim_task_dir = Path(repo_root) / "sysop" / "runtime" / "claim" / safe_task_id
    active_path = claim_task_dir / "agy-active-dispatch.json"
    if active_path.is_symlink() or not active_path.is_file():
        return None, f"no active agy dispatch pointer for {safe_task_id}"
    try:
        active = json.loads(active_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
        return None, f"active dispatch pointer unreadable: {exc}"
    if not isinstance(active, dict):
        return None, "active dispatch pointer is not a JSON object"
    if active.get("consumed") is True:
        return None, "active agy dispatch receipt was already consumed; run a fresh claim-start"
    if (
        active.get("task") != safe_task_id
        or active.get("run") != run_id
        or active.get("phase") != safe_phase
        or active.get("nonce") != nonce
    ):
        return None, (
            f"envelope RUN/PHASE/DISPATCH ({run_id}/{safe_phase}) does not match active "
            f"dispatch ({active.get('run')}/{active.get('phase')})"
        )

    receipt_path = claim_task_dir / run_id / f"agy-{safe_phase}-dispatch.json"
    if receipt_path.is_symlink() or not receipt_path.is_file():
        return None, f"no matching agy dispatch receipt at {receipt_path.name} for RUN {run_id}"
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
        return None, f"dispatch receipt unreadable: {exc}"
    if not isinstance(receipt, dict):
        return None, "dispatch receipt is not a JSON object"
    if receipt.get("envelope_sealed") is True:
        return None, f"agy dispatch receipt {receipt_path.name} was already sealed; run a fresh claim-start"
    if (
        receipt.get("run") != run_id
        or receipt.get("nonce") != nonce
        or receipt.get("phase") != safe_phase
    ):
        return None, "envelope RUN/DISPATCH does not match active agy dispatch receipt"

    # Atomic single-winner gate: only one concurrent Stop process can create this file.
    consume_marker = claim_task_dir / run_id / f".agy-{safe_phase}-{nonce}.consumed"
    try:
        fd = os.open(str(consume_marker), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return None, (
            "active agy dispatch receipt was already consumed (or interrupted after claim); "
            "run a fresh claim-start"
        )
    except OSError as exc:
        return None, f"could not atomically claim active agy dispatch receipt: {exc}"
    try:
        marker_bytes = json.dumps({
            "task": safe_task_id,
            "run": run_id,
            "phase": safe_phase,
            "nonce": nonce,
            "consumed_by": conv_id,
        }).encode("utf-8")
        os.write(fd, marker_bytes)
    finally:
        os.close(fd)

    return {
        "run_id": run_id,
        "nonce": nonce,
        "active_path": active_path,
        "active": active,
        "receipt_path": receipt_path,
        "receipt": receipt,
    }, None


def _update_json_if_same_dispatch(
    path: Path, run_id: str, phase: str, nonce: str, updates: dict[str, Any]
) -> bool | None:
    """Re-read *path* and apply *updates* only if it still names the same `(run, phase, nonce)`.

    Returns ``True`` on write success, ``False`` on write failure, and ``None`` when the file
    was already superseded by a newer `claim-start` (avoiding clobbering the new dispatch).
    """
    if path.is_symlink() or not path.is_file():
        return None
    try:
        current = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return False
    if not isinstance(current, dict):
        return False
    if (
        current.get("run") != run_id
        or current.get("phase") != phase
        or current.get("nonce") != nonce
    ):
        return None
    current.update(updates)
    return pse._write_json(str(path), current)


def seal_dispatch_envelope(
    repo_root: str,
    last_message: str,
    *,
    session_id: str,
    agent_id: str,
    transcript_path: str = "",
    message_source: str = "agy_transcript",
) -> tuple[bool, str | None]:
    """Parse, atomically claim (via O_EXCL marker), and seal a subagent envelope.

    Called by `handle_stop` so concurrent `Stop` hooks can never seal the same dispatch nonce
    more than once.
    """
    envelopes_dir = os.path.join(repo_root, pse.ENVELOPES_DIR)
    # Reclaim `_unparseable_*.json` diagnostics older than `DIAGNOSTIC_RETENTION_DAYS` (7-day bound).
    pse._reclaim_stale_diagnostics(envelopes_dir)

    envelope = pse._parse_envelope(last_message)
    review_report_block = pse._find_review_report_block(last_message)

    def _write_diag(reason: str, extra: dict[str, Any] | None = None) -> tuple[bool, str]:
        diag_name = (
            "_unparseable_"
            + pse._sanitize_for_filename(session_id, "unknown-session")
            + "_"
            + pse._sanitize_for_filename(agent_id, "unknown-agent")
            + ".json"
        )
        body: dict[str, Any] = {
            "parsed": False,
            "reason": reason,
            "session_id": session_id,
            "agent_id": agent_id,
            "agent_transcript_path": transcript_path,
            "message_source": message_source,
            "last_assistant_message_excerpt": last_message[-2000:],
        }
        if extra:
            body.update(extra)
        pse._write_json(os.path.join(envelopes_dir, diag_name), body)
        return False, reason

    if envelope is None:
        return _write_diag("no fenced YAML block with TASK: and STATUS: in final agy PLANNER_RESPONSE")

    task_id = envelope.get("task") or ""
    safe_task_id = pse._sanitize_for_filename(task_id, "")
    if not safe_task_id or not pse._TASK_ID_SHAPE_RE.match(task_id):
        return _write_diag(
            f"envelope parsed but TASK field {task_id!r} does not match <PREFIX>-<ID> shape",
            {
                "parsed": True,
                "task_id_valid": False,
                "envelope": {k: v for k, v in envelope.items() if k != "_raw_block"},
            },
        )

    phase_raw = envelope.get("phase")
    safe_phase = ""
    if phase_raw:
        safe_phase = pse._sanitize_for_filename(
            phase_raw.lower(), ""
        )[:pse._PHASE_MAX_LEN].strip("._")

    binding, bind_err = _claim_dispatch_binding(
        repo_root, safe_task_id, safe_phase, envelope.get("_raw_block") or "", agent_id
    )
    if bind_err is not None or binding is None:
        return _write_diag(
            bind_err or "dispatch binding failed",
            {
                "parsed": True,
                "dispatch_verified": False,
                "task_id": task_id,
                "phase": safe_phase or None,
            },
        )

    run_id = binding["run_id"]
    nonce = binding["nonce"]
    record: dict[str, Any] = {
        "parsed": True,
        "task_id": task_id,
        "phase": safe_phase,
        "phase_raw": phase_raw or None,
        "status": envelope.get("status"),
        "worktree": envelope.get("worktree"),
        "branch": envelope.get("branch"),
        "error": envelope.get("error"),
        "blocker_question": envelope.get("blocker_question"),
        "parked_reason": envelope.get("parked_reason"),
        "unmeasured": envelope.get("unmeasured"),
        "review_report_raw": review_report_block,
        "session_id": session_id,
        "agent_id": agent_id,
        "agent_transcript_path": transcript_path,
        "message_source": message_source,
        "run": run_id,
        "dispatch": nonce,
        "dispatch_verified": True,
    }
    filename = f"{safe_task_id}.{safe_phase}.json"
    if not pse._write_json(os.path.join(envelopes_dir, filename), record):
        _update_json_if_same_dispatch(
            binding["active_path"],
            run_id,
            safe_phase,
            nonce,
            {"consumed": True, "consumed_by": agent_id, "envelope_write_failed": True},
        )
        print(f"agy_hooks: could not write sealed envelope {filename}", file=sys.stderr)
        return _write_diag(
            f"could not write sealed envelope {filename}",
            {
                "parsed": True,
                "dispatch_verified": True,
                "envelope_write_failed": True,
                "task_id": task_id,
                "phase": safe_phase,
            },
        )

    if _update_json_if_same_dispatch(
        binding["active_path"],
        run_id,
        safe_phase,
        nonce,
        {"consumed": True, "consumed_by": agent_id},
    ) is False:
        print(f"agy_hooks: could not update {binding['active_path']}", file=sys.stderr)
    if _update_json_if_same_dispatch(
        binding["receipt_path"],
        run_id,
        safe_phase,
        nonce,
        {"envelope_sealed": True, "sealed_by": agent_id},
    ) is False:
        print(f"agy_hooks: could not update {binding['receipt_path']}", file=sys.stderr)
    return True, None


def handle_stop(payload: dict[str, Any]) -> dict[str, Any]:
    """Extract a subagent's Sysop YAML envelope from its final model message and bind its nonce."""
    conv_id = str(payload.get("conversationId") or "")
    root_conv_id = str(payload.get("rootConversationId") or "")
    # Ignore root orchestrator turns; only subagents carry conversationId != rootConversationId.
    if not conv_id or not root_conv_id or conv_id == root_conv_id:
        return {}

    transcript_path = str(payload.get("transcriptPath") or "")
    responses = _extract_model_responses(transcript_path)
    last_message = _pick_final_model_message(responses)
    if not last_message:
        return {}

    cwd = str(payload.get("cwd") or "")
    if not cwd:
        return {}
    repo_root = pse._main_repo_root(cwd)
    seal_dispatch_envelope(
        repo_root,
        last_message,
        session_id=root_conv_id,
        agent_id=conv_id,
        transcript_path=transcript_path,
        message_source="agy_transcript",
    )
    return {}


def _slice_after_bridge_prefix(text: str, overlap_start: int = OVERLAP_START_BYTES) -> str:
    """Return *text* starting on the line containing byte *overlap_start*."""
    if overlap_start <= 0:
        return text
    lines = text.splitlines(keepends=True)
    seen = 0
    for idx, ln in enumerate(lines):
        next_seen = seen + len(ln.encode("utf-8"))
        if next_seen >= overlap_start:
            return "".join(lines[idx:])
        seen = next_seen
    return ""


def _split_oversized_line(line: str, max_bytes: int) -> list[str]:
    """Split a single line exceeding *max_bytes* into consecutive UTF-8-safe pieces without dropping bytes."""
    pieces: list[str] = []
    cur: list[str] = []
    cur_bytes = 0
    for ch in line:
        ch_bytes = len(ch.encode("utf-8"))
        if cur and cur_bytes + ch_bytes > max_bytes:
            pieces.append("".join(cur))
            cur = [ch]
            cur_bytes = ch_bytes
        else:
            cur.append(ch)
            cur_bytes += ch_bytes
    if cur:
        pieces.append("".join(cur))
    return pieces


def _chunk_text(text: str, max_bytes: int = MAX_CHUNK_BYTES, max_chunks: int = MAX_CHUNKS) -> tuple[list[str], bool]:
    """Split *text* on line boundaries (and character boundaries for oversized lines) into <= *max_bytes* chunks."""
    chunks: list[str] = []
    buf: list[str] = []
    buf_bytes = 0
    truncated = False
    for line in text.splitlines(keepends=True):
        line_bytes = len(line.encode("utf-8"))
        if buf and buf_bytes + line_bytes > max_bytes:
            chunks.append("".join(buf))
            buf = []
            buf_bytes = 0
            if len(chunks) >= max_chunks:
                truncated = True
                break
        if line_bytes > max_bytes:
            for piece in _split_oversized_line(line, max_bytes):
                if len(chunks) >= max_chunks:
                    truncated = True
                    break
                chunks.append(piece)
            if truncated:
                break
            continue
        buf.append(line)
        buf_bytes += line_bytes
    if buf and not truncated:
        if len(chunks) < max_chunks:
            chunks.append("".join(buf))
        else:
            truncated = True
    return chunks, truncated


def _resolve_inside_root(path: Path, resolved_root: Path) -> tuple[Path | None, bool]:
    """Return ``(resolved_path, escaped_symlink)`` without reading files outside *resolved_root*."""
    if not path.exists() and not path.is_symlink():
        return None, False
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return None, path.is_symlink()
    if not resolved.is_relative_to(resolved_root):
        return None, True
    if not resolved.is_file():
        return None, False
    return resolved, False


def handle_session_start(payload: dict[str, Any]) -> dict[str, Any]:
    """Inject the portion of `CLAUDE.md` past agy's 24 KB rule cap as chunked systemMessages."""
    cwd = str(payload.get("cwd") or "")
    if not cwd:
        return {}
    root = _checkout_root(cwd)
    resolved_root = root.resolve()

    claude_md = root / "CLAUDE.md"
    resolved_claude, escaped = _resolve_inside_root(claude_md, resolved_root)
    if escaped:
        return {
            "injectSteps": [{
                "systemMessage": {
                    "systemMessage": (
                        "[Sysop CLAUDE.md skipped: CLAUDE.md is a symlink resolving outside the "
                        "repository root; Sysop will not inject files outside the checkout.]"
                    )
                }
            }]
        }
    if resolved_claude is None:
        return {}
    try:
        raw = resolved_claude.read_bytes()
    except OSError:
        return {}

    agents_md = root / "AGENTS.md"
    resolved_agents, _ = _resolve_inside_root(agents_md, resolved_root)
    has_bridge = False
    preamble_bytes = 0
    if resolved_agents is not None:
        try:
            agents_text = resolved_agents.read_bytes().decode("utf-8", errors="replace")
        except OSError:
            agents_text = ""
        idx = agents_text.find(AGENTS_INCLUDE_TOKEN)
        if idx >= 0:
            has_bridge = True
            preamble_bytes = len(agents_text[:idx].encode("utf-8"))

    effective_bytes = len(raw) + (preamble_bytes if has_bridge else 0)
    if effective_bytes <= AGY_RULE_CAP_BYTES:
        return {}

    text = raw.decode("utf-8", errors="replace")
    if has_bridge:
        overlap_start = max(0, OVERLAP_START_BYTES - preamble_bytes)
        body = _slice_after_bridge_prefix(text, overlap_start)
    else:
        body = text
    if not body.strip():
        return {}

    header_reserve = 256
    chunks, truncated = _chunk_text(body, max_bytes=MAX_CHUNK_BYTES - header_reserve, max_chunks=MAX_CHUNKS)
    if not chunks:
        return {}

    total = len(chunks)
    scope = "continuation past 24 KB rule cap" if has_bridge else "full policy"
    steps = []
    for i, chunk in enumerate(chunks, 1):
        suffix = (
            "\n\n[sysop: CLAUDE.md exceeded the SessionStart chunk ceiling; "
            "use read_file on CLAUDE.md for any remaining sections.]\n"
            if truncated and i == total else ""
        )
        msg = f"[Sysop CLAUDE.md ({scope}, part {i}/{total})]\n\n{chunk}{suffix}"
        steps.append({"systemMessage": {"systemMessage": msg}})
    return {"injectSteps": steps}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event", choices=("stop", "session-start"))
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            payload = {}
    except (ValueError, OSError):
        payload = {}
    try:
        result = handle_stop(payload) if args.event == "stop" else handle_session_start(payload)
    except Exception as exc:  # noqa: BLE001 — hooks must never crash or block agy
        print(f"agy_hooks: {exc}", file=sys.stderr)
        result = {}
    sys.stdout.write(json.dumps(result) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
