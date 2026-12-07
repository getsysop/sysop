"""_key_value.py — the reader for `CLAUDE.md`'s `key: value` configuration sections.

`## Second reader`, `## Unattended close class` (`close_run.py`) and `## Convention sections`
(`convention_size.py`) are each a `## <title>` section of `key: value` lines. This is the one
reader for them, stdlib only, so `convention_size.py` and `gate_verdict.py` need no PyYAML (as
`close_run.py`, which imports it, does). Each caller passes the exception it raises.
"""
import re

BOM = "\ufeff"
# `## Unattended close class`, here so a reader can ask whether a project declares one without
# importing `close_run.py` (which needs PyYAML).
CLASS_TITLE = "Unattended close class"
CLASS_KEYS = ("allow", "exclude", "blast_radius", "code_owner", "gate_app", "attested")


def section_pairs_in(text: str, title: str, keys: tuple, repeatable: tuple = (),
                     where: str = "CLAUDE.md", error=ValueError) -> "list[tuple[str, str]] | None":
    """`section_pairs` on text already read: the (key, value) pairs of `## <title>`, or None
    when the text has no such section. <where> names the file in a refusal."""
    path = where
    heading = re.compile(r"[ ]{0,3}##\s+" + re.escape(title) + r"\s*#*\s*")
    lines, found, inside, fence = [], False, False, None
    for line in text.lstrip(BOM).splitlines():
        m = re.match(r"[ ]{0,3}(`{3,}|~{3,})", line)
        if m and m.group(1)[0] == "`" and "`" in line[m.end():]:
            m = None  # a backtick in a backtick run's info string: inline code, not a fence
        if m:
            if fence is None:
                fence = m.group(1)
            elif m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                    and not line.strip()[len(m.group(1)):].strip():
                fence = None
            if inside:
                lines.append(line)
            continue
        if fence is None and re.match(r"[ ]{0,3}#{1,2}\s", line):
            inside = bool(heading.fullmatch(line))
            if inside and found:
                raise error(f"{path} has two `## {title}` sections")
            found = found or inside
            continue
        if inside:
            lines.append(line)
    if not found:
        return None
    pairs: list[tuple[str, str]] = []
    for line in lines:
        s = line.strip()
        if not s or (s.startswith("<!--") and s.endswith("-->")):
            continue
        m = re.fullmatch(r"([a-z_]+)\s*:\s*(.*?)\s*", s)
        if not m or m.group(1) not in keys:
            raise error(f"`## {title}`: not a `key: value` line with a known key "
                         f"({', '.join(keys)}): {s!r}")
        if m.group(1) not in repeatable and any(k == m.group(1) for k, _ in pairs):
            raise error(f"`## {title}`: {m.group(1)} is given twice")
        pairs.append((m.group(1), m.group(2)))
    return pairs
