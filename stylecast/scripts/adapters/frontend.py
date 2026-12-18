"""Optional syntax-aware JavaScript and TypeScript transfer, without evaluating code."""

from __future__ import annotations

from collections import Counter
from statistics import median

from ..model import Adapter, Observation, Source, StyleError, choice, metric, sequence
from ..patterns import role_path
from .code import INDENTS, QUOTES
from .writing import percent

OPAQUE = {"comment", "regex", "template_string", "jsx_text", "hash_bang_line"}
BLOCK_CONTAINERS = {
    "statement_block",
    "class_body",
    "interface_body",
    "enum_body",
    "switch_body",
    "object",
    "object_type",
    "array",
    "named_imports",
    "export_clause",
}
STATEMENTS = {
    "lexical_declaration",
    "variable_declaration",
    "expression_statement",
    "return_statement",
    "throw_statement",
    "import_statement",
}
FUNCTIONS = {"function_declaration", "function_expression", "arrow_function", "method_definition"}


def parse(source):
    try:
        import tree_sitter_javascript as js
        import tree_sitter_typescript as ts
        from tree_sitter import Language, Parser
    except ImportError as exc:
        raise StyleError(
            "JS and TS need the frontend extra: pip install 'stylecast[frontend]'"
        ) from exc
    grammar = {
        ".tsx": ts.language_tsx,
        ".ts": ts.language_typescript,
        ".mts": ts.language_typescript,
        ".cts": ts.language_typescript,
    }.get(source.suffix, js.language)
    data = source.text.encode("utf-8")
    root = Parser(Language(grammar())).parse(data).root_node
    if root.has_error:
        raise StyleError("Invalid or unsupported JavaScript/TypeScript syntax")
    return data, root


def _infer_indent(prefixes: list[bytes]) -> str | None:
    if not prefixes:
        return None
    if all(not x.strip(b"\t") for x in prefixes):
        return "tab"
    if any(b"\t" in x for x in prefixes):
        return None
    n = min(map(len, prefixes))
    if n in (2, 4, 8) and all(len(x) % n == 0 for x in prefixes):
        return f"spaces_{n}"
    return None


def block_mark(lines, protected, block_rows=()):
    preferred = []
    fallback = []
    block_set = set(block_rows)
    for i, line in enumerate(lines):
        if i in protected or not line.strip():
            continue
        lead = line[: len(line) - len(line.lstrip(b" \t"))]
        if lead:
            fallback.append(lead)
            if i in block_set:
                preferred.append(lead)
    return _infer_indent(preferred) if preferred else _infer_indent(fallback)


def module_blocks(root):
    for node in root.named_children:
        if node.type in {"comment", "hash_bang_line"}:
            continue
        if node.type == "export_statement":
            decl = node.child_by_field_name("declaration")
            if decl is None:
                yield "export"
                continue
            node = decl
        yield {
            "import_statement": "import",
            "interface_declaration": "type",
            "type_alias_declaration": "type",
            "enum_declaration": "type",
            "function_declaration": "function",
            "generator_function_declaration": "function",
            "class_declaration": "class",
            "variable_declaration": "binding",
            "lexical_declaration": "binding",
        }.get(node.type, "statement")


def inspect_tree(source):
    data, root = parse(source)
    lines = data.split(b"\n")
    protected = set()
    block_rows = set()
    atoms, literals, func_sizes = [], [], []
    marks = Counter()
    stack = [root]
    while stack:
        node = stack.pop()
        t = node.type
        if len(atoms) >= 250_000:
            raise StyleError("Split source files larger than 250,000 syntax nodes")
        if t in BLOCK_CONTAINERS:
            for child in node.named_children:
                if child.start_point.row > node.start_point.row:
                    block_rows.add(child.start_point.row)
        if t in OPAQUE or t in {"string", "jsx_element", "jsx_self_closing_element"}:
            protected.update(range(node.start_point.row + 1, node.end_point.row + 1))
        is_jsx_attr = node.parent is not None and node.parent.type == "jsx_attribute"
        if (
            t == "string"
            and not is_jsx_attr
            and node.text[:1] in (b"'", b'"')
            and node.text[-1:] == node.text[:1]
        ):
            value = node.text[1:-1]
            if b"\\" not in value and b"\n" not in value and b"\r" not in value:
                atoms.append(("literal", value))
                literals.append((node.start_byte, node.end_byte, node.text[:1], value))
                marks[node.text[:1]] += 1
            else:
                atoms.append((t, node.text))
            continue
        if t in OPAQUE or not node.child_count:
            atoms.append((t, node.text))
        else:
            atoms.append((t, node.child_count))
            stack.extend(reversed(node.children))
        if t in STATEMENTS:
            marks["statements"] += 1
            marks["semi"] += int(node.children[-1].type == ";")
        if t in FUNCTIONS:
            func_sizes.append(1 + node.end_point.row - node.start_point.row)
            marks["arrow"] += int(t == "arrow_function")
        if t in ("let", "const", "var"):
            marks["bindings"] += 1
            marks["const"] += int(t == "const")
    widths = sorted(len(line.expandtabs(4)) for line in source.text.splitlines() if line.strip())
    values = {}
    if order := role_path(module_blocks(root), collapse=True):
        values["module_order"] = order
    if widths:
        values["line_width"] = min(10000, widths[round((len(widths) - 1) * 0.9)])
    if mark := block_mark(lines, protected, block_rows):
        values["indent"] = mark
    if literals:
        values["quote"] = "single" if marks[b"'"] >= marks[b'"'] else "double"
    if func_sizes:
        values["arrow_pct"] = percent(marks["arrow"], len(func_sizes))
        values["function_lines"] = min(10000, round(median(func_sizes)))
    if marks["statements"]:
        values["semicolon_pct"] = percent(marks["semi"], marks["statements"])
    if marks["bindings"]:
        values["const_pct"] = percent(marks["const"], marks["bindings"])
    return Observation(values, source.text, tuple(atoms)), literals, protected, data


class Frontend(Adapter):
    domain, format = "code", "ecmascript"
    extensions = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")
    features = {
        "module_order": sequence(
            "structure",
            "Top-level blocks (adjacent repeats grouped)",
            70,
            ("import", "type", "class", "function", "binding", "export", "statement"),
        ),
        "line_width": metric("density", "90th percentile line width", 1, 40, high=10000),
        "quote": choice("conventions", "Unescaped string quotes", 15, tuple(QUOTES), auto=True),
        "indent": choice("layout", "Block indentation", 35, tuple(INDENTS), auto=True),
        "semicolon_pct": metric("conventions", "Explicit statement terminators (%)", 40, 65),
        "arrow_pct": metric("structure", "Arrow functions (%)", 45, 50),
        "const_pct": metric("conventions", "Constant declarations (%)", 55, 40),
        "function_lines": metric(
            "structure", "Median function length in lines", 60, 20, high=10000
        ),
    }

    def observe(self, source: Source) -> Observation:
        return inspect_tree(source)[0]

    def rewrite(self, source: Source, goals: dict) -> bytes:
        obs, literals, protected, data = inspect_tree(source)
        if "quote" in goals:
            desired = QUOTES[goals["quote"]].encode()
            result = bytearray(data)
            for left, right, old, value in literals:
                if desired != old and desired not in value:
                    result[left : left + 1] = result[right - 1 : right] = desired
            data = bytes(result)
        if "indent" in goals and "indent" in obs.values:
            old = INDENTS[obs.values["indent"]].encode()
            new = INDENTS[goals["indent"]].encode()
            lines = data.split(b"\n")
            for i, line in enumerate(lines):
                if i in protected or not line.strip():
                    continue
                body = line.lstrip(b" \t")
                n = (len(line) - len(body)) // len(old)
                if n and old * n + body == line:
                    lines[i] = new * n + body
            data = b"\n".join(lines)
        return source.encode(data.decode("utf-8"))
