"""The zsh modifier class (Phase 533, `Q-338`).

In zsh a word after `$name:` is read as a history modifier, inside double quotes
too: `"$branch:tasks/x"` applies `:t` to `$branch` and git is handed
`<branch tail>asks/x`. Quoting does not prevent it; braces do (`"${branch}:..."`).
Measured on zsh 5.9, the letters that rewrite silently are `a A c e h l P q Q r t u`,
`f F g w` too when another of those follows, and `s` is a hard error.

A skill that hands an agent a `<rev>:<path>` template leaves the agent to
substitute variables into it, and its section must say to brace. The census is
every inline `git` template in `core/skills/**` (step files folded) whose revision
is a placeholder: `HEAD:<file>` and `git show <path>` carry no variable before the
colon and cannot meet the hazard. It is not narrowed to the path guard's per-item
sites: "read each with …" names no loop and still hands one (the round found Step
2d's test-file read that way).

The text guard is what binds on CI, which has no zsh. The shell test below runs
the skills' own braced example where zsh exists and proves it is the safe form.
"""
import pathlib
import re
import shutil
import subprocess
import sys
from pathlib import Path as _P

sys.path.insert(0, str(_P(__file__).resolve().parent))

import pytest  # noqa: E402
import test_zsh_path_clobber_guard as clobber  # noqa: E402
from skill_runner_text import text_of  # noqa: E402

# A placeholder revision before the colon: `<sha>:`, `<rev>:`, `refs/heads/<branch>:`.
PLACEHOLDER_REV = re.compile(r"(?:refs/heads/)?<[a-z][^>]*>:")

# The remedy: the instruction, a braced example, and the shell it is about.
BRACE_WORD = re.compile(r"\bbrace\b", re.I)
BRACED_EXAMPLE = re.compile(r"\$\{[a-z_]+\}:")
# The instruction revoked: quoting offered as the defence, or braces as optional.
# Widened by the round: "brace only if you like" and "zsh applies no modifiers … cosmetic"
# each revoked a site and stayed green.
REVOCATION = re.compile(
    r"quot(?:e|ing)\s+(?:alone\s+)?(?:is\s+)?(?:enough|sufficient|suffices)"
    r"|braces?\s+(?:are|is)\s+(?:optional|not\s+(?:needed|required)|unnecessary|cosmetic)"
    r"|brac(?:e|ing)\s+(?:is\s+)?(?:optional|only\s+if)"
    r"|no\s+need\s+to\s+brace|if\s+you\s+(?:like|prefer)"
    r"|applies\s+no\s+modifiers|no\s+modifiers\s+(?:apply|inside)",
    re.I,
)


# Any inline code span that runs git, directly or through the read-only wrapper, on a
# reading subcommand. The round's survivors used `git cat-file -p <rev>:<file>` and
# `git_ro.py "<pinned>" show <sha>:<entry>`.
TEMPLATE = re.compile(r"`([^`]*\b(?:git|git_ro\.py)\b[^`]*\b(?:show|cat-file|rev-parse|diff)\b[^`]*)`")

# Templates no agent fills with a variable. Each must still exist, so a stale entry fails.
EXEMPT = {
    ("core/skills/_shared/adversarial-review.md", 'git show "<branch>:<body path>"'):
        "a past round's command, quoted as history in the author-side pass",
    ("core/skills/auto-build/SKILL.md", "git show refs/heads/<branch>:open/..."):
        "a comment inside a Python block whose read builds the operand with format()",
}


def _all_templates():
    out = []
    for f in clobber.SKILLS:
        lines = text_of(f).split("\n")
        fenced = clobber._fenced(lines)
        for i, ln in enumerate(lines):
            for tmpl in TEMPLATE.findall(ln):
                if not PLACEHOLDER_REV.search(tmpl):
                    continue
                window = lines[clobber._section_start(lines, i, fenced):
                               clobber._section_end(lines, i, fenced)]
                out.append((f, i + 1, tmpl, window))
    return out


def _sites():
    return [s for s in _all_templates() if (str(s[0]), s[2]) not in EXEMPT]


# Per file, so a template reworded past the detector or a decoy elsewhere shows.
EXPECTED_SITES = {
    "core/skills/_shared/adversarial-review.md": 1,
    "core/skills/codebase-review/SKILL.md": 1,
    "core/skills/review-close/SKILL.md": 5,
    "core/skills/security-audit/SKILL.md": 1,
}


def test_every_exemption_names_a_live_template():
    live = {(str(f), tmpl) for f, _l, tmpl, _w in _all_templates()}
    stale = sorted(k for k in EXEMPT if k not in live)
    assert not stale, f"these exemptions name no template any more: {stale}"


def test_the_site_census_is_exact():
    got = {}
    for f, _line, _tmpl, _w in _sites():
        got[str(f)] = got.get(str(f), 0) + 1
    assert got == EXPECTED_SITES, (
        "the placeholder-revision template census changed.\n"
        f"  expected: {EXPECTED_SITES}\n"
        f"  actual  : {got}\n"
        "A lost site is a template reworded past the detector or removed; a gained "
        "one is a new template that needs the brace rule. Read before re-baselining."
    )


@pytest.mark.parametrize(
    "site", _sites(), ids=lambda s: f"{s[0].parent.name}:{s[1]}" if isinstance(s, tuple) else ""
)
def test_every_placeholder_rev_template_carries_the_brace_rule(site):
    f, line, tmpl, window = site
    text = "\n".join(window)
    assert BRACE_WORD.search(text) and BRACED_EXAMPLE.search(text) and re.search(r"zsh", text), (
        f"{f}:{line} hands an agent the template `{tmpl}` with no instruction to brace "
        "the variable before the colon. In zsh `\"$sha:core/...\"` applies `:c` even "
        "inside quotes and git reads a revision that does not exist."
    )
    assert not REVOCATION.search(text), (
        f"{f}:{line}'s section offers quoting as the defence or makes braces optional"
    )


def test_step_2d_authoring_comment_prescribes_braces():
    """The entry's own residual: Step 2d said only "Quote the operand"."""
    body = text_of(pathlib.Path("core/skills/review-close/SKILL.md"))
    i = body.find("### 2d. Test-Decision Verification")
    assert i > 0, "### 2d. is gone -- this guard has lost its subject"
    j = body.find("\n### ", i + 10)
    step = body[i : j if j > 0 else len(body)]
    k = step.find("Quote the operand")
    assert k > 0, "Step 2d's quoting instruction is gone -- this guard has lost its anchor"
    comment = step[k : step.index("```", k)]
    assert re.search(r"[Qq]uoting\s+does\s+not\s+stop\s+zsh", comment.replace("> #", " ")), (
        "Step 2d's authoring comment no longer says quoting does not stop the modifier"
    )
    assert re.search(r'`"refs/heads/\$\{branch\}:tasks/\$\{entry\}"`', comment), (
        "Step 2d's authoring comment lost its braced example"
    )
    assert not REVOCATION.search(comment.replace("> #", " ")), (
        "Step 2d's authoring comment makes the braces optional"
    )


def test_the_shared_source_text_carries_the_brace_rule():
    """`_shared/adversarial-review.md` is the text the shipped prompts instantiate."""
    text = pathlib.Path("core/skills/_shared/adversarial-review.md").read_text(encoding="utf-8")
    i = text.find("**Reviewers must not mutate the working tree**")
    assert i >= 0, "the reviewer-mutation paragraph is gone -- this guard lost its subject"
    para = text[i : text.index("\n\n", i)]
    assert "`git show <sha>:<path>`" in para
    assert re.search(r"brace\s+a\s+variable\s+before\s+the\s+colon", para, re.I), (
        "the shared source text no longer tells the round author to brace"
    )
    assert BRACED_EXAMPLE.search(para) and "inside double quotes" in para
    assert re.search(r"zsh\s+applies\s+modifiers", para) and not REVOCATION.search(para), (
        "the shared source text no longer says zsh applies the modifiers, or revokes the rule"
    )


ZSH = shutil.which("zsh")


@pytest.mark.skipif(ZSH is None, reason="zsh is not installed; the text guard above binds")
@pytest.mark.parametrize("example,variables,expected", [
    ('"refs/heads/${branch}:tasks/${entry}"',
     {"branch": "feat/x", "entry": "open/T-1.md"},
     "refs/heads/feat/x:tasks/open/T-1.md"),
    ('"${sha}:${entry}"', {"sha": "abc123", "entry": "core/a.md"}, "abc123:core/a.md"),
])
def test_the_braced_example_expands_intact_and_the_unbraced_one_does_not(
        example, variables, expected):
    """The braced form the skills prescribe is the literal join under zsh, and the
    unbraced form with a literal directory after the colon is not -- the control that
    shows this test can see the hazard at all."""
    skills = "\n".join(text_of(p) for p in clobber.SKILLS)
    assert example.strip('"') in skills, f"no shipped skill carries `{example}` any more"
    assigns = "; ".join(f"{k}={v}" for k, v in variables.items())

    def expand(word):
        r = subprocess.run([str(ZSH), "-f", "-c", f"{assigns}; print -r -- {word}"],
                           capture_output=True, text=True)
        return r.returncode, r.stdout.rstrip("\n")

    assert expand(example) == (0, expected)
    rev = next(iter(variables))
    unbraced = f'"${rev}:tasks/x"' if rev == "branch" else f'"${rev}:core/x"'
    code, out = expand(unbraced)
    assert (code, out) != (0, f"{variables[rev]}:{unbraced.split(':', 1)[1].rstrip(chr(34))}"), (
        "the unbraced control expanded intact: this zsh does not apply the modifier, "
        "so the test proves nothing here"
    )
