#!/usr/bin/env python3
"""Shared claim-return validation and pinned review-diff helpers for non-Claude lifecycle adapters."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess

from gate_verdict import Refuse as GateRefuse, ends
from parse_subagent_envelope import _find_review_report_block, _parse_envelope, _write_json
from review_pins import PINS, _ENV as GIT_ENV


class Refuse(Exception):
    """The adapter could not verify the result."""


OBJECT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
REVIEW_TIMEOUT = 900
LABELS = {"codex": "Codex", "agy": "Antigravity"}


def git(directory, *args, input_bytes=None):
    return subprocess.run(
        ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(directory), *args],
        env=dict(GIT_ENV, GIT_NO_LAZY_FETCH="1"), input=input_bytes, capture_output=True,
    )


def git_bytes(directory, *args, input_bytes=None):
    result = git(directory, *args, input_bytes=input_bytes)
    if result.returncode:
        raise Refuse(f"git {' '.join(args)} failed in {directory}: {os.fsdecode(result.stderr).strip()}")
    return result.stdout


def git_value(directory, *args):
    return os.fsdecode(git_bytes(directory, *args)).removesuffix("\n")


def primary_checkout():
    root = Path(git_value(Path.cwd(), "rev-parse", "--show-toplevel")).resolve()
    common = Path(git_value(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    if Path.cwd().resolve() != root or common.parent.resolve() != root:
        raise Refuse("run the adapter from the primary checkout root")
    return root, common


def read_receipt(path):
    if path.is_symlink():
        raise Refuse(f"{path.name} is redirected")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise Refuse(f"unable to read {path.name}: {exc}") from exc
    if not isinstance(data, dict):
        raise Refuse(f"{path.name} must be a JSON object")
    return data


def claim_run_dir(root, task, run):
    if not re.fullmatch(r"[A-Z][A-Z0-9-]{2,80}", task) or not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}", run):
        raise Refuse("use the claim and run IDs printed by the claim skill")
    path = root / "sysop/runtime/claim" / task / run
    if path.resolve() != path or not path.is_dir():
        raise Refuse("the claim run directory is missing or redirected")
    return path


def claim_paths(args):
    root, common = primary_checkout()
    worktree = args.worktree.resolve()
    if worktree == root or worktree != args.worktree:
        raise Refuse("the task checkout must be a separate linked worktree on the claimed branch")
    wt_top = git_value(worktree, "rev-parse", "--show-toplevel")
    wt_common = git_value(worktree, "rev-parse", "--path-format=absolute", "--git-common-dir")
    wt_head = git_value(worktree, "symbolic-ref", "HEAD")
    if wt_top != str(worktree) or wt_common != str(common) or wt_head != f"refs/heads/{args.branch}":
        raise Refuse("the task checkout must be a separate linked worktree on the claimed branch")
    return root, claim_run_dir(root, args.task, args.run)


def primary_fingerprint(root):
    parts = [
        git_bytes(root, "rev-parse", "HEAD"),
        git_bytes(root, "symbolic-ref", "--quiet", "HEAD"),
        git_bytes(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=dirty"),
    ]
    for extra in ((), ("--cached",)):
        parts.append(git_bytes(root, "diff", "--no-ext-diff", "--no-textconv",
                               "--ignore-submodules=dirty", "--binary", *extra))
    for name in git_bytes(root, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0"):
        if name:
            path = root / os.fsdecode(name)
            if path.is_symlink():
                content = os.fsencode(os.readlink(path))
            elif path.is_file():
                content = path.read_bytes()
            elif name.endswith(b"/") and path.is_dir():
                # Git lists an embedded repository as one directory entry.
                # Its name belongs to this checkout, its contents to the other.
                content = b""
            else:
                raise Refuse(f"cannot fingerprint untracked path {path}")
            parts.extend((name, content))
    digest = hashlib.sha256()
    for part in parts:
        digest.update(hashlib.sha256(part).digest())
    return digest.hexdigest()


def write_receipt(path, record):
    if path.is_symlink() or not _write_json(str(path), record):
        raise Refuse(f"could not write {path.name}")


def claim_start(args, harness="codex"):
    root, run = claim_paths(args)
    nonce = secrets.token_hex(16)
    request = {"run": args.run, "nonce": nonce, "phase": args.phase, "worktree": str(args.worktree),
               "branch": args.branch, "primary": primary_fingerprint(root),
               "head": git_value(args.worktree, "rev-parse", "HEAD")}
    write_receipt(run / f"{harness}-{args.phase}-dispatch.json", request)
    if args.phase == "review" and (run / "review.md").exists():
        (run / "review.md").rename(run / f"review-before-{nonce}.md")
    return f"RUN: {args.run}\nDISPATCH: {nonce}\n"


def plan_review_report(message, harness="codex"):
    label = LABELS[harness]
    report = _find_review_report_block(message) or ""
    verdicts = re.findall(r"(?m)^[ \t]+verdict:[ \t]*(CLEAN|FINDINGS)[ \t]*$", report)
    if len(verdicts) != 1:
        raise Refuse(f"the {label} plan reviewer returned no unambiguous REVIEW_REPORT verdict")
    return report


def bound_claim_return(message, task, run, phase, worktree, branch, nonce, harness="codex"):
    label = LABELS[harness]
    envelope = _parse_envelope(message)
    if envelope is None:
        raise Refuse(f"the {label} subagent did not return a Sysop envelope")
    for field, expected in (("task", task), ("phase", phase), ("branch", branch)):
        if envelope.get(field) != expected:
            raise Refuse(f"the {label} envelope has the wrong {field}")
    reported_path = envelope.get("worktree") or ""
    if not Path(reported_path).is_absolute() or Path(reported_path).resolve() != worktree:
        raise Refuse(f"the {label} envelope has the wrong worktree")
    for field, expected in (("RUN", run), ("DISPATCH", nonce)):
        found = re.findall(rf"(?m)^{field}:[ \t]*(\S+)[ \t]*$", envelope["_raw_block"])
        if found != [expected]:
            raise Refuse(f"the {label} envelope has the wrong {field}")
    status = envelope.get("status")
    allowed = {"EXECUTED", "FAILED"} if phase in {"plan", "review"} else {
        "EXECUTED", "BLOCKED", "FAILED"
    }
    if status not in allowed:
        raise Refuse(f"the {label} envelope has no recognized status")
    return status


def claim_result(args, message, harness="codex"):
    label = LABELS[harness]
    root, run = claim_paths(args)
    request = read_receipt(run / f"{harness}-{args.phase}-dispatch.json")
    nonce = request.get("nonce")
    if (not isinstance(nonce, str) or not re.fullmatch(r"[0-9a-f]{32}", nonce)
            or request.get("run") != args.run or request.get("phase") != args.phase
            or request.get("worktree") != str(args.worktree) or request.get("branch") != args.branch):
        raise Refuse("dispatch receipt does not match this claim")
    if request.get("primary") != primary_fingerprint(root):
        raise Refuse("the primary checkout changed during the claim dispatch")
    status = bound_claim_return(message, args.task, args.run, args.phase, args.worktree, args.branch, nonce, harness)
    if args.phase in {"exec", "answers"} and status == "EXECUTED":
        before = request.get("head")
        after = git_value(args.worktree, "rev-parse", "HEAD")
        if (not isinstance(before, str) or not OBJECT_ID.fullmatch(before) or before == after
                or git(args.worktree, "merge-base", "--is-ancestor", before, after).returncode != 0):
            raise Refuse("the executor did not advance the claimed branch")
    if args.phase == "review" and status == "EXECUTED":
        plan_review_report(message, harness)
        if (run / "review.md").is_symlink() or not (run / "review.md").is_file():
            raise Refuse(f"the {label} reviewer left no durable review.md")
        record = {"run": args.run, "nonce": nonce, "message": message,
                  "sha256": hashlib.sha256(message.encode("utf-8")).hexdigest(),
                  "review_sha256": hashlib.sha256((run / "review.md").read_bytes()).hexdigest()}
        write_receipt(run / f"{harness}-review-return.json", record)
    return message


def read_plan_review(run, task, harness="codex"):
    label = LABELS[harness]
    request = read_receipt(run / f"{harness}-review-dispatch.json")
    returned = read_receipt(run / f"{harness}-review-return.json")
    message = returned.get("message")
    if (request.get("run") != run.name or request.get("phase") != "review"
            or returned.get("run") != run.name or returned.get("nonce") != request.get("nonce")
            or not isinstance(message, str)
            or not isinstance(request.get("nonce"), str) or not re.fullmatch(r"[0-9a-f]{32}", request["nonce"])
            or not isinstance(request.get("worktree"), str) or not isinstance(request.get("branch"), str)
            or returned.get("sha256") != hashlib.sha256(message.encode("utf-8")).hexdigest()):
        raise Refuse(f"the saved {label} review return does not match this dispatch")
    status = bound_claim_return(message, task, run.name, "review", Path(request["worktree"]),
                                request["branch"], request["nonce"], harness)
    review_file = run / "review.md"
    if (status != "EXECUTED" or review_file.is_symlink() or not review_file.is_file()
            or returned.get("review_sha256") != hashlib.sha256(review_file.read_bytes()).hexdigest()):
        raise Refuse(f"the saved {label} review is incomplete")
    return plan_review_report(message, harness)


def check_pin(root, pin, sha):
    expected_dir = root / PINS
    if (pin.parent != expected_dir or pin.resolve() != pin
            or not re.fullmatch(rf"2b-{sha[:12]}-[0-9a-f]{{6}}", pin.name)):
        raise Refuse("use the absolute PINNED path printed by review_pins.py add")
    if (git_value(pin, "rev-parse", "--show-toplevel") != str(pin)
            or git_value(pin, "rev-parse", "--path-format=absolute", "--git-common-dir")
            != git_value(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
            or git(pin, "symbolic-ref", "-q", "HEAD").returncode != 1
            or git_value(pin, "rev-parse", "HEAD") != sha):
        raise Refuse("the reviewer checkout is no longer detached at the expected commit")
    if git_value(pin, "status", "--porcelain", "--untracked-files=all",
                 "--ignored=matching", "--ignore-submodules=dirty"):
        raise Refuse("the pinned reviewer checkout is dirty")


def checked_review(message, sha, fix_recheck):
    lines = message.splitlines()
    verdicts = [line for line in lines if line.startswith("VERDICT:")]
    if not lines or lines[0] != sha:
        raise Refuse("the reviewer did not report the pinned SHA on its first line")
    if verdicts not in (["VERDICT: APPROVED"], ["VERDICT: BLOCKED"]):
        raise Refuse("the reviewer did not return one valid verdict")
    if "ROUTING:" not in lines:
        raise Refuse("the reviewer returned no ROUTING section")
    if not fix_recheck and not any(line in ("NOTES:", "NOTES: none") for line in lines):
        raise Refuse("the reviewer returned no NOTES section")
    return message


def review_patch(root, args):
    if args.fix_recheck:
        if args.target or args.default_branch:
            raise Refuse("a fix re-check uses the pinned commit's parent as its base")
        base = git_value(root, "rev-parse", "--verify", args.sha + "^")
    else:
        if not args.target or not args.default_branch:
            raise Refuse("supply the target and default branch for the Sysop close")
        try:
            tip, base = ends(args.target, args.default_branch)
        except GateRefuse as exc:
            raise Refuse(str(exc)) from exc
        if tip != args.sha:
            raise Refuse("the review target moved since the pin was created")
    patch = git_bytes(root, "--no-pager", "diff", "--no-ext-diff", "--no-textconv",
                      "--ignore-submodules=dirty", base, args.sha, "--")
    if not patch:
        raise Refuse("no review verdict: diff is empty")
    try:
        patch.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Refuse("no review verdict: the diff could not be decoded as UTF-8") from exc
    return patch
