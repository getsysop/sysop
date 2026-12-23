"""The whitespace flatteners have one home (`Q-224`, Phase 542).

Twenty-six test modules each defined their own whitespace flattener (a `_flat`, `_norm`,
`flat` or `normalise`) whose whole body was `re.sub(r"\\s+", " ", text)` or
`" ".join(text.split())`. The entry that filed the duplication in August counted ten such
helpers; Phase 542 counted twenty-six. Each
module now imports `flat` or `flat_stripped` from `_prose_guard_helpers.py` under its old name,
and this module stops a twenty-seventh.

**The predicate** (`tools/phase542_census.py` applies the same one to count): a function
definition at any depth, or a lambda bound to a name, in `tests/*.py` other than
`_prose_guard_helpers.py`, whose body (less a docstring and imports) is one `return` of a
whitespace COLLAPSE of its one required parameter (`self` or `cls` aside in a method),
optionally followed by `.strip()`. A collapse is `<any>.sub(<ws>, " ", x)`, with a `count` of 0
and flags allowed unless they name ASCII (which narrows `\\s` to six characters);
`<compiled>.sub(" ", x)`, where `<compiled>` is `re.compile(<ws>)` inline or bound at module or
class level; or `" ".join(x.split())`. `<ws>` is `\\s+`, `[\\s]+` or `\\s{1,}`. A helper that
does more first (strips markup, lowercases, reads a file) is not counted: those differ on
purpose, and the entry's union normalizer reddened 24 tests by merging them.

**Shapes it does not see**, none of which any module used when Phase 542 counted:
`functools.partial(re.sub, ...)`, an alias of another module's helper, `re.sub` called with
`pattern=`/`repl=`/`string=` keywords, a collapse assigned and then returned, `x.split(None)`,
`str.split(x)` and `str.join(" ", ...)`.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from _prose_guard_helpers import flat, flat_stripped

TESTS = Path(__file__).resolve().parent
HOME = "_prose_guard_helpers.py"


_WS_PATTERNS = (r"\s+", r"[\s]+", r"\s{1,}")


def _is_ws_pattern(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value in _WS_PATTERNS


def _names_ascii(nodes: list[ast.AST]) -> bool:
    return any(
        (isinstance(n, ast.Attribute) and n.attr in ("A", "ASCII"))
        or (isinstance(n, ast.Name) and n.id in ("A", "ASCII"))
        for node in nodes for n in ast.walk(node)
    )


def _is_ws_compile(node: ast.AST) -> bool:
    """`re.compile(<ws>)`, with flags that do not name ASCII."""
    return (
        isinstance(node, ast.Call)
        and getattr(node.func, "attr", None) == "compile"
        and bool(node.args)
        and _is_ws_pattern(node.args[0])
        and not _names_ascii([*node.args[1:], *(k.value for k in node.keywords)])
    )


def _bound_compiles(body: list[ast.stmt]) -> set[str]:
    names: set[str] = set()
    for node in body:
        if isinstance(node, ast.Assign) and _is_ws_compile(node.value):
            names |= {t.id for t in node.targets if isinstance(t, ast.Name)}
        elif isinstance(node, ast.AnnAssign) and node.value is not None and _is_ws_compile(node.value):
            if isinstance(node.target, ast.Name):
                names.add(node.target.id)
    return names


def _compiled_names(tree: ast.Module) -> tuple[set[str], set[str]]:
    """Names bound to `re.compile(<ws>)`: (at module level, read as a bare name; in a class
    body, read as an attribute such as `self.WS`). Kept apart, so a class's `_RE` does not
    make another scope's unrelated `_RE.sub(" ", x)` a collapse."""
    classes: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            classes |= _bound_compiles(node.body)
    return _bound_compiles(tree.body), classes


def _flags_only(node: ast.Call, positional_extra: list[ast.AST]) -> bool:
    """Past `sub`'s three operands: a `count` of 0 and flags naming no ASCII, positional or
    keyword. `re.M` or `re.S` leaves `\\s+` the same collapse; `re.A` does not."""
    if any(k.arg not in ("flags", "count") for k in node.keywords):
        return False
    counts = [k.value for k in node.keywords if k.arg == "count"] + positional_extra[:1]
    if any(not (isinstance(c, ast.Constant) and c.value == 0) for c in counts):
        return False
    return not _names_ascii([*positional_extra[1:], *(k.value for k in node.keywords)])


def _collapsed_operand(node: ast.AST, compiled: tuple[set[str], set[str]]) -> ast.AST | None:
    """The operand `node` collapses, or None when `node` is not a whitespace collapse."""
    if (
        isinstance(node, ast.Call)
        and getattr(node.func, "attr", None) == "strip"
        and not node.keywords
        and (not node.args or (len(node.args) == 1 and isinstance(node.args[0], ast.Constant)
                               and node.args[0].value == " "))
    ):
        node = node.func.value  # after a collapse, `.strip(" ")` is `.strip()`
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "sub"
        and 3 <= len(node.args) <= 5
        and _is_ws_pattern(node.args[0])
    ):  # `from re import sub`
        args = node.args
        if isinstance(args[1], ast.Constant) and args[1].value == " " and _flags_only(node, args[3:]):
            return args[2]
        return None
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return None
    func, args = node.func, node.args
    if func.attr == "sub" and 3 <= len(args) <= 5 and _is_ws_pattern(args[0]):
        if isinstance(args[1], ast.Constant) and args[1].value == " " and _flags_only(node, args[3:]):
            return args[2]
        return None
    if func.attr == "sub" and len(args) == 2 and not node.keywords:
        target = func.value
        named = isinstance(target, ast.Name) and target.id in compiled[0]
        attr = isinstance(target, ast.Attribute) and target.attr in compiled[1]
        if (named or attr or _is_ws_compile(target)) and isinstance(args[0], ast.Constant) and args[0].value == " ":
            return args[1]
        return None
    if (
        func.attr == "join"
        and not node.keywords
        and isinstance(func.value, ast.Constant)
        and func.value.value == " "
        and len(args) == 1
        and isinstance(args[0], ast.Call)
        and getattr(args[0].func, "attr", None) == "split"
        and not args[0].args
        and not args[0].keywords
    ):
        return args[0].func.value
    return None


def _required_params(args: ast.arguments, *, method: bool) -> list[str]:
    """Parameter names with no default, `self`/`cls` aside in a method."""
    positional = [*args.posonlyargs, *args.args]
    required = positional[: len(positional) - len(args.defaults)]
    if method and required and required[0] is positional[0]:
        required = required[1:]
    kwonly = [a for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is None]
    return [a.arg for a in (*required, *kwonly)]


def _is_param(node: ast.AST | None, params: list[str]) -> bool:
    return len(params) == 1 and isinstance(node, ast.Name) and node.id == params[0]


def _is_method(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    if not isinstance(parents.get(node), ast.ClassDef):
        return False
    return not any(getattr(d, "id", None) == "staticmethod" for d in node.decorator_list)


def local_flatteners(source: str) -> list[tuple[int, str]]:
    """(line, name) of every local pure flattener in `source`, by the module docstring's
    predicate."""
    tree = ast.parse(source)
    compiled = _compiled_names(tree)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = [
                b for b in node.body
                if not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant))
                and not isinstance(b, (ast.Import, ast.ImportFrom))
            ]
            if len(body) == 1 and isinstance(body[0], ast.Return) and body[0].value is not None:
                params = _required_params(node.args, method=_is_method(node, parents))
                if _is_param(_collapsed_operand(body[0].value, compiled), params):
                    found.append((node.lineno, node.name))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Lambda):
            lam = node.value
            params = _required_params(lam.args, method=False)
            if _is_param(_collapsed_operand(lam.body, compiled), params):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name):
                        found.append((node.lineno, target.id))
    return found


def _population() -> list[Path]:
    return [path for path in sorted(TESTS.glob("*.py")) if path.name != HOME]


def test_the_scan_reads_every_module_but_the_home():
    names = {path.name for path in _population()}
    every = {path.name for path in TESTS.glob("*.py")}
    assert names == every - {HOME}, sorted(every - names)
    assert {"conftest.py", "_section_call_sites.py", "shape_lib.py"} <= names


def _offenders(paths: list[Path]) -> list[str]:
    return [
        f"{path.name}:{line} {name}"
        for path in paths
        for line, name in local_flatteners(path.read_text(encoding="utf-8"))
    ]


def test_the_scan_reports_each_planted_file_by_name(tmp_path):
    # Every positional control above reads a string; this one reads files, so a scan that
    # drops `conftest.py` or `_`-named modules, or reports only some names, is caught.
    planted = {
        "conftest.py": 'def _flat(t):\n    return " ".join(t.split())\n',
        "_helper.py": 'import re\ndef _norm(t):\n    return re.sub(r"\\s+", " ", t)\n',
        "test_x.py": 'def flat(t):\n    return " ".join(t.split())\n',
    }
    for name, src in planted.items():
        (tmp_path / name).write_text(src, encoding="utf-8")
    found = _offenders(sorted(tmp_path.glob("*.py")))
    assert found == ["_helper.py:2 _norm", "conftest.py:1 _flat", "test_x.py:1 flat"], found


def test_no_test_module_defines_its_own_flattener():
    offenders = _offenders(_population())
    assert not offenders, (
        "a test module defines its own whitespace flattener; import `flat` (edges kept) or "
        "`flat_stripped` (edges stripped) from `_prose_guard_helpers.py` under the local "
        "name instead:\n  " + "\n  ".join(offenders)
    )


def test_the_home_still_defines_both():
    found = {name for _, name in local_flatteners((TESTS / HOME).read_text(encoding="utf-8"))}
    assert {"flat", "flat_stripped"} <= found, found


# Each shape the predicate must catch, including the three a first census by helper shape
# missed: a function-local `import re as _re`, a compiled pattern, and the `.strip()` tail.
CAUGHT = {
    "re.sub": 'import re\ndef f(t):\n    return re.sub(r"\\s+", " ", t)\n',
    "re.sub + strip": 'import re\ndef f(t):\n    return re.sub(r"\\s+", " ", t).strip()\n',
    "join": 'def f(t):\n    return " ".join(t.split())\n',
    "docstring": 'def f(t):\n    """Flat."""\n    return " ".join(t.split())\n',
    "local import": 'def f(t):\n    import re as _re\n    return _re.sub(r"\\s+", " ", t)\n',
    "compiled": 'import re\n_WS = re.compile(r"\\s+")\ndef f(t):\n    return _WS.sub(" ", t)\n',
    "nested": 'def outer():\n    def f(t):\n        return " ".join(t.split())\n    return f\n',
    "lambda": 'f = lambda t: " ".join(t.split())\n',
    "annotated": 'def f(text: str) -> str:\n    return " ".join(text.split())\n',
    "flags keyword": 'import re\ndef f(t):\n    return re.sub(r"\\s+", " ", t, flags=re.M)\n',
    "positional count and flags": 'import re\ndef f(t):\n    return re.sub(r"\\s+", " ", t, 0, re.M)\n',
    "class pattern": 'import re\ndef f(t):\n    return re.sub(r"[\\s]+", " ", t)\n',
    "brace pattern": 'import re\ndef f(t):\n    return re.sub(r"\\s{1,}", " ", t)\n',
    "inline compile": 'import re\ndef f(t):\n    return re.compile(r"\\s+").sub(" ", t)\n',
    "class-level compile": 'import re\nclass H:\n    WS = re.compile(r"\\s+")\n    def f(self, t):\n        return self.WS.sub(" ", t)\n',
    "method": 'class H:\n    def f(self, t):\n        return " ".join(t.split())\n',
    "classmethod": 'class H:\n    @classmethod\n    def f(cls, t):\n        return " ".join(t.split())\n',
    "staticmethod": 'class H:\n    @staticmethod\n    def f(t):\n        return " ".join(t.split())\n',
    "positional-only": 'def f(t, /):\n    return " ".join(t.split())\n',
    "keyword-only": 'def f(*, t):\n    return " ".join(t.split())\n',
    "defaulted extra": 'def f(t, *, unused=None):\n    return " ".join(t.split())\n',
    "from re import sub": 'from re import sub\ndef f(t):\n    return sub(r"\\s+", " ", t)\n',
    "strip a space": 'def f(t):\n    return " ".join(t.split()).strip(" ")\n',
    "annotated lambda": 'from typing import Callable\nf: Callable = lambda t: " ".join(t.split())\n',
}

# Shapes it must leave alone: each does more than collapse, or collapses something else.
LEFT = {
    "lowercases": 'def f(t):\n    return " ".join(t.lower().split())\n',
    "strips markup": 'import re\ndef f(t):\n    return re.sub(r"\\s+", " ", t.replace("*", ""))\n',
    "two statements": 'import re\ndef f(t):\n    t = t.replace("`", "")\n    return re.sub(r"\\s+", " ", t)\n',
    "two params": 'def f(t, n):\n    return " ".join(t.split())\n',
    "collapses a constant": 'X = "a  b"\ndef f(t):\n    return " ".join(X.split())\n',
    "other pattern": 'import re\ndef f(t):\n    return re.sub(r"\\s", " ", t)\n',
    "other replacement": 'import re\ndef f(t):\n    return re.sub(r"\\s+", "", t)\n',
    "split on a separator": 'def f(t):\n    return " ".join(t.split(","))\n',
    "inline use": 'def test_x():\n    assert " ".join("a  b".split()) == "a b"\n',
    "ascii flag": 'import re\ndef f(t):\n    return re.sub(r"\\s+", " ", t, flags=re.ASCII)\n',
    "count keyword": 'import re\ndef f(t):\n    return re.sub(r"\\s+", " ", t, count=1)\n',
    "positional count": 'import re\ndef f(t):\n    return re.sub(r"\\s+", " ", t, 1)\n',
    "ascii imported by name": 'import re\nfrom re import ASCII\ndef f(t):\n    return re.sub(r"\\s+", " ", t, flags=ASCII)\n',
    "strip other characters": 'def f(t):\n    return " ".join(t.split()).strip(".")\n',
    "a class's compile, another scope's name": 'import re\nclass H:\n    _RE = re.compile(r"\\s+")\n_RE = re.compile(r",")\ndef f(t):\n    return _RE.sub(" ", t)\n',
    "ascii compile": 'import re\n_W = re.compile(r"\\s+", re.A)\ndef f(t):\n    return _W.sub(" ", t)\n',
    "method collapsing self": 'class H:\n    def f(self):\n        return " ".join(self.split())\n',
    "staticmethod, two params": 'class H:\n    @staticmethod\n    def f(t, n):\n        return " ".join(t.split())\n',
}


@pytest.mark.parametrize("shape", sorted(CAUGHT))
def test_the_predicate_catches(shape):
    assert local_flatteners(CAUGHT[shape]), f"{shape!r} is a pure flattener and was missed"


@pytest.mark.parametrize("shape", sorted(LEFT))
def test_the_predicate_leaves(shape):
    assert not local_flatteners(LEFT[shape]), f"{shape!r} is not a pure flattener"


_WHITESPACE = "".join(chr(c) for c in range(0x110000) if chr(c).isspace())

SAMPLES = [
    "", " ", "a", " a ", "\na\t", "a  b", "a\n\nb", _WHITESPACE, f"x{_WHITESPACE}y",
    f"{_WHITESPACE}x{_WHITESPACE}", "lead", "trail\n", "  in   the\tmiddle  ",
]


def test_regex_and_split_agree_on_whitespace():
    # The two spellings are the same collapse only if `\s` and `str.split()` see the same
    # characters; the shared module's comment rests on this.
    regex = {ch for ch in map(chr, range(0x110000)) if re.fullmatch(r"\s", ch)}
    assert regex == set(_WHITESPACE)


@pytest.mark.parametrize("text", SAMPLES)
def test_flat_stripped_is_flat_without_its_edges(text):
    assert flat_stripped(text) == flat(text).strip()


@pytest.mark.parametrize("text", SAMPLES)
def test_flat_collapses_every_run_to_one_space(text):
    out = flat(text)
    assert not re.search(r"\s\s", out) and all(c == " " or not c.isspace() for c in out)
    assert out.split() == text.split()


def test_flat_keeps_one_space_at_each_edge():
    # The difference the verbatim pins in `test_adversarial_review_gate.py` can observe.
    assert flat("\n a b \t") == " a b "
    assert flat_stripped("\n a b \t") == "a b"
