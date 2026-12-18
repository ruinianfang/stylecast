"""Python styling via token positions. Verify syntax, AST, type comments and comments."""

from __future__ import annotations

import ast
import io
import re
import tokenize
from collections import Counter
from statistics import median

from ..model import Adapter, Observation, Source, StyleError, choice, metric, sequence
from ..patterns import role_path
from .writing import percent

INDENTS = {"spaces_2": "  ", "spaces_4": "    ", "spaces_8": "        ", "tab": "\t"}
QUOTES = {"single": "'", "double": '"'}


def parse(text: str):
    try:
        tree = ast.parse(text, type_comments=True)
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (SyntaxError, tokenize.TokenError, IndentationError, RecursionError, ValueError) as exc:
        raise StyleError("Target or reference must parse as Python on this interpreter") from exc
    return tree, tokens


def plain_literal(tok) -> bool:
    return (
        tok.type == tokenize.STRING
        and tok.start[0] == tok.end[0]
        and tok.string[0] in QUOTES.values()
        and not tok.string.startswith(("'''", '"""'))
    )


def indentation(tokens) -> str | None:
    marks = [t.string for t in tokens if t.type == tokenize.INDENT]
    if not marks:
        return None
    if all(not line.strip("\t") for line in marks):
        return "tab"
    if any("\t" in line for line in marks):
        return None
    smallest = min(map(len, marks))
    if smallest not in (2, 4, 8) or any(len(line) % smallest for line in marks):
        return None
    return f"spaces_{smallest}"


def naming(name: str) -> str:
    name = name.strip("_")
    if name.islower():
        return "snake_case"
    if name and name[0].isupper():
        return "PascalCase"
    if "_" not in name:
        return "camelCase"
    return "mixed"


def statement_role(node):
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return "import"
    if isinstance(node, ast.ClassDef):
        return "class"
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return "function"
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        return "binding"
    if (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    ):
        return "literal"
    return "statement"


class PythonCode(Adapter):
    domain, format, extensions = "code", "python", (".py", ".pyi")
    features = {
        "line_width": metric("density", "90th percentile line width", 1, 40, high=10000),
        "quote": choice("conventions", "Plain string quote", 15, tuple(QUOTES), auto=True),
        "indent": choice("layout", "Block indentation", 35, tuple(INDENTS), auto=True),
        "function_case": choice(
            "conventions", "Function naming", 35, ("snake_case", "camelCase", "PascalCase", "mixed")
        ),
        "module_order": sequence(
            "structure",
            "Top-level blocks (adjacent repeats grouped)",
            70,
            ("literal", "import", "binding", "class", "function", "statement"),
        ),
        "typed_pct": metric("conventions", "Functions with return annotations (%)", 45, 50),
        "docstring_pct": metric("structure", "Functions with docstrings (%)", 40, 50),
        "function_lines": metric(
            "structure", "Median function length in lines", 55, 20, high=10000
        ),
        "early_return_pct": metric(
            "structure", "Functions opening with an if-return/raise guard (%)", 65, 50
        ),
        "comment_pct": metric("density", "Comment lines (%)", 60, 30),
        "trailing_space": choice(
            "layout", "Trailing spaces on code lines", 75, ("strip", "present"), auto=False
        ),
    }

    def observe(self, source: Source) -> Observation:
        text = source.text
        tree, tokens = parse(text)
        funcs = [
            n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        lines = text.splitlines()
        widths = sorted(len(line.expandtabs(4)) for line in lines if line.strip())
        if not widths:
            return Observation({}, text, ())
        comments = tuple(t.string for t in tokens if t.type == tokenize.COMMENT)
        values = {
            "line_width": min(10000, widths[round((len(widths) - 1) * 0.9)]),
            "comment_pct": percent(len(comments), len(lines)),
            "trailing_space": "present" if any(s.rstrip() != s for s in lines) else "strip",
        }
        if tree.body:
            values["module_order"] = role_path(
                (statement_role(n) for n in tree.body), collapse=True
            )
        if indent := indentation(tokens):
            values["indent"] = indent
        quotes = Counter(t.string[0] for t in tokens if plain_literal(t))
        if quotes:
            values["quote"] = "single" if quotes.most_common(1)[0][0] == "'" else "double"
        if funcs:
            guarded = 0
            for f in funcs:
                body = f.body[int(ast.get_docstring(f) is not None) :]
                guarded += int(
                    bool(body)
                    and isinstance(body[0], ast.If)
                    and isinstance(body[0].body[-1], (ast.Return, ast.Raise))
                )
            values.update(
                function_case=Counter(naming(f.name) for f in funcs).most_common(1)[0][0],
                typed_pct=percent(sum(f.returns is not None for f in funcs), len(funcs)),
                docstring_pct=percent(
                    sum(ast.get_docstring(f) is not None for f in funcs), len(funcs)
                ),
                function_lines=min(
                    10000, round(median(f.end_lineno - f.lineno + 1 for f in funcs))
                ),
                early_return_pct=percent(guarded, len(funcs)),
            )
        invariant = (ast.dump(tree, include_attributes=False), comments)
        return Observation(values, text, invariant)

    def rewrite(self, source: Source, goals: dict) -> bytes:
        text = source.text
        _, tokens = parse(text)
        lines = text.splitlines(keepends=True)
        protected = set()
        quote = QUOTES.get(goals.get("quote"))
        for t in reversed(tokens):
            if t.end[0] > t.start[0]:
                protected.update(range(t.start[0] + 1, t.end[0] + 1))
            if not quote or not plain_literal(t) or t.string[0] == quote:
                continue
            content = t.string[1:-1]
            if quote in content or "\\" in content:
                continue
            i = t.start[0] - 1
            lines[i] = lines[i][: t.start[1]] + quote + content + quote + lines[i][t.end[1] :]
        old = INDENTS.get(indentation(tokens))
        new = INDENTS.get(goals.get("indent"))
        if old and new and old != new:
            for i, line in enumerate(lines):
                if i + 1 in protected or not line.strip():
                    continue
                lead = re.match(r"[ \t]*", line)[0]
                n = len(lead) // len(old)
                if n and lead == old * n:
                    lines[i] = new * n + line[len(lead) :]
        return source.encode("".join(lines))
