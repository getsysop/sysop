"""A copy Step 2b hands by path ends on a blank line and `END OF COPY <12 hex>`, the first 12 hex
of the sha256 of the copy's file name, a NUL and the text before it. `sections_of` returns that
text, after checking the end line names it and the name, so a test reads a copy's sections without
trusting the writer's own helper."""
from __future__ import annotations

import hashlib
import re

_END = re.compile(r"\n\nEND OF COPY ([0-9a-f]{12})\n\Z")


def digest(body: str, name: str) -> str:
    raw = name.encode("utf-8", "surrogatepass") + b"\0" + body.encode("utf-8", "surrogatepass")
    return hashlib.sha256(raw).hexdigest()[:12]


def sections_of(copy: str, name: str) -> str:
    """The text before the end line. The writer adds a newline when the text lacks one, so either
    reading may be the text: the digest decides."""
    m = _END.search(copy)
    assert m, f"no END OF COPY line ends this copy: {copy[-200:]!r}"
    before = copy[:m.start() + 1]
    for body in (before, before[:-1]):
        if digest(body, name) == m.group(1):
            return body
    raise AssertionError(f"END OF COPY {m.group(1)} names neither reading of the text before it")


def receipt_for(copy: str) -> str:
    """The `READ:` line a reviewer that paged the whole copy gives."""
    lines = copy.split("\n")
    lines = lines[:-1] if copy.endswith("\n") else lines
    return f"READ: {len(lines)} lines, last: {[ln for ln in lines if ln.strip()][-1]}\n"
