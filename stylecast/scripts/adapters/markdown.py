"""A conservative line scanner. Leave fenced examples, frontmatter and indents alone."""

from __future__ import annotations

import re
from collections import Counter
from statistics import median

from ..model import Adapter, Observation, Source, choice, metric, sequence
from ..patterns import role_path
from .writing import lexemes, percent

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEADING = re.compile(r"^( {0,3}#{1,6})[ \t]+(.+?)\s*$")
BULLET = re.compile(r"^( {0,3})([-+*])([ \t]+)(\S.*)$")
ORDERED = re.compile(r"^( {0,3}\d{1,9})([.)])([ \t]+)(\S.*)$")
NESTED_BULLET = re.compile(r"^([ \t]+)([-+*])([ \t]+)(\S.*)$")
NESTED_ORDERED = re.compile(r"^([ \t]+\d{1,9})([.)])([ \t]+)(\S.*)$")
CHECK = re.compile(r"^\[([ xX])\]([ \t]+)(.+)$")
RULE = re.compile(r"^ {0,3}((?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
LINK = re.compile(r"^ {0,3}\[[^\]]+\]:\s+\S+")
HTML_BLOCK_OPEN = re.compile(
    r"(?i)^ {0,3}<(/?)(address|article|aside|base|basefont|blockquote|body|caption|center|col|"
    r"colgroup|dd|details|dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|"
    r"frameset|h[1-6]|head|header|hr|html|iframe|legend|li|link|main|menu|menuitem|nav|"
    r"noframes|ol|optgroup|option|p|param|pre|script|search|section|style|summary|table|"
    r"tbody|td|tfoot|th|thead|title|tr|track|ul)(?=[\s/>]|$)"
)
PUNCT = ("none", "colon", "period", "question", "other")


def mode(values):
    return Counter(values).most_common(1)[0][0]


def ending(text):
    last = text.rstrip()[-1:]
    if last in (":", "："):
        return "colon"
    if last in (".", "。"):
        return "period"
    if last in ("?", "？"):
        return "question"
    if last in ("!", "！", "…", ";", "；", "、"):
        return "other"
    return "none"


def _indent_width(prefix: str) -> int:
    return len(prefix.expandtabs(4))


def scan(text: str):
    lines = text.splitlines(keepends=True)
    end = -1
    if lines and lines[0].strip() == "---":
        for i, line in enumerate(lines[1:201], 1):
            if line.strip() in ("---", "..."):
                if any(re.match(r"^[\w.-]+\s*:", s) for s in lines[1:i]):
                    end = i
                break
    fence = ""
    comment = False
    html_block = ""
    list_indent: int | None = None
    for i, raw in enumerate(lines):
        line = raw.rstrip("\r\n")
        eol = raw[len(line) :]
        if i <= end:
            yield "protected", line, eol, None
            continue
        if fence:
            if re.fullmatch(
                r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}\s*", line
            ):
                fence = ""
            yield "protected", line, eol, None
            continue
        if comment:
            if "-->" in line:
                comment = False
            yield "protected", line, eol, None
            continue
        if re.match(r"^ {0,3}<!--", line):
            list_indent = None
            comment = "-->" not in line
            yield "protected", line, eol, None
            continue
        if html_block:
            if not line.strip():
                html_block = ""
                yield "empty", line, eol, None
                continue
            if re.search(rf"(?i)</{html_block}\s*>", line):
                html_block = ""
            yield "protected", line, eol, None
            continue
        if html_match := HTML_BLOCK_OPEN.match(line):
            list_indent = None
            closing, tag_name = bool(html_match[1]), html_match[2].lower()
            if (
                not closing
                and not re.search(rf"(?i)</{tag_name}\s*>", line)
                and not line.rstrip().endswith("/>")
            ):
                html_block = tag_name
            yield "protected", line, eol, None
            continue
        if match := FENCE.match(line):
            list_indent = None
            fence = match[1]
            yield "fence", line, eol, None
        elif not line.strip():
            yield "empty", line, eol, None
        elif LINK.match(line):
            list_indent = None
            yield "protected", line, eol, None
        elif line.startswith(("    ", "\t")):
            if list_indent is not None:
                if match := NESTED_BULLET.match(line):
                    depth = _indent_width(match[1])
                    if depth <= list_indent + 4:
                        list_indent = depth
                        yield "task" if CHECK.match(match[4]) else "bullet", line, eol, match
                        continue
                elif match := NESTED_ORDERED.match(line):
                    lead = match[1][: len(match[1]) - len(match[1].lstrip(" \t"))]
                    depth = _indent_width(lead)
                    if depth <= list_indent + 4:
                        list_indent = depth
                        yield "ordered", line, eol, match
                        continue
            yield "protected", line, eol, None
        elif RULE.fullmatch(line):
            list_indent = None
            yield "rule", line, eol, None
        elif match := HEADING.match(line):
            list_indent = None
            yield "heading", line, eol, match
        elif match := BULLET.match(line):
            list_indent = _indent_width(match[1])
            yield "task" if CHECK.match(match[4]) else "bullet", line, eol, match
        elif match := ORDERED.match(line):
            lead = match[1][: len(match[1]) - len(match[1].lstrip(" \t"))]
            list_indent = _indent_width(lead)
            yield "ordered", line, eol, match
        else:
            list_indent = None
            yield "text", line, eol, None


def canonical(kind, line, match):
    if kind in {"task", "bullet", "ordered"}:
        content = match[4]
        if kind == "task":
            content = re.sub(r"^\[X\]", "[x]", content)
        return (kind, match[1], match[3], content)
    return kind, line


def rewrite_lists(source: Source, goals: dict) -> bytes:
    lines = []
    for kind, line, eol, m in scan(source.text):
        if kind in {"bullet", "task", "ordered"}:
            key = "delimiter" if kind == "ordered" else "bullet"
            body = m[4]
            if kind == "task" and goals.get("checked_case"):
                body = re.sub(r"^\[[xX]\]", "[" + goals["checked_case"] + "]", body)
            line = m[1] + goals.get(key, m[2]) + m[3] + body
        lines.append(line + eol)
    return source.encode("".join(lines))


LIST_FEATURES = {
    "bullet": choice("conventions", "Unordered item marker", 15, ("-", "*", "+"), auto=True),
    "delimiter": choice("conventions", "Ordered item delimiter", 40, (".", ")"), auto=True),
    "checked_case": choice("conventions", "Completed task mark", 55, ("x", "X"), auto=True),
}


def block_roles(rows):
    for kind, line, _, m in rows:
        if kind == "heading":
            yield "h" + str(len(m[1].strip()))
        elif kind == "text":
            if line.lstrip().startswith(">"):
                yield "quote"
            elif line.count("|") >= 2:
                yield "table"
            elif line.lstrip().startswith("!["):
                yield "image"
            else:
                yield "prose"
        elif kind in {"bullet", "ordered", "task"}:
            yield "list"
        elif kind in {"fence", "rule"}:
            yield kind


def page_type(rows):
    for kind, text, _ in rows:
        if "![" in text:
            return "image"
        if kind == "fence":
            return "code"
        if kind == "text" and text.count("|") >= 2:
            return "table"
    if any(k in {"bullet", "ordered", "task"} for k, *_ in rows):
        return "list"
    return "text" if any(k == "text" for k, *_ in rows) else "title"


class Markdown(Adapter):
    domain, format, extensions = "document", "markdown", (".md", ".markdown")
    features = {
        **LIST_FEATURES,
        "block_order": sequence(
            "structure",
            "Block order (adjacent repeats grouped)",
            55,
            (
                "h1",
                "h2",
                "h3",
                "h4",
                "h5",
                "h6",
                "prose",
                "list",
                "table",
                "quote",
                "image",
                "fence",
                "rule",
            ),
        ),
        "heading_units": metric(
            "density", "Median heading length in words or CJK characters", 1, 10, high=5000
        ),
        "heading_depth": metric("structure", "Deepest ATX heading", 25, 3, low=1, high=6),
        "heading_ending": choice("conventions", "Heading terminal punctuation", 33, PUNCT),
        "list_pct": metric("density", "List lines per 100 body lines", 30, 40),
        "sections": metric("structure", "Number of headings", 70, 6, high=10000),
        "fenced_examples": metric("structure", "Fenced blocks", 75, 4, high=10000),
        "body_units": metric("density", "Median non-list body line length", 50, 35, high=10000),
        "opening": choice(
            "structure", "First block", 35, ("heading", "text", "list", "fence", "rule")
        ),
    }

    def observe(self, source: Source) -> Observation:
        rows = list(scan(source.text))
        values = {}
        items = [(k, m) for k, _, _, m in rows if k in {"bullet", "task", "ordered"}]
        bullets = [m[2] for k, m in items if k != "ordered"]
        delimiters = [m[2] for k, m in items if k == "ordered"]
        checks = [m[4][1] for k, m in items if k == "task" and m[4][1] in "xX"]
        for key, data in (("bullet", bullets), ("delimiter", delimiters), ("checked_case", checks)):
            if data:
                values[key] = mode(data)
        headings = [m for k, _, _, m in rows if k == "heading"]
        if headings:
            values.update(
                heading_depth=max(len(m[1].strip()) for m in headings),
                heading_units=min(5000, round(median(lexemes(m[2]) for m in headings))),
                heading_ending=mode(ending(m[2]) for m in headings),
            )
        body = [line for k, line, _, _ in rows if k == "text"]
        if body:
            values["body_units"] = min(10000, round(median(lexemes(s) for s in body)))
        visible = [k for k, *_ in rows if k not in ("empty", "protected")]
        if visible:
            values.update(
                block_order=role_path(block_roles(rows), collapse=True),
                list_pct=percent(len(items), len(body) + len(items)),
                sections=min(10000, len(headings)),
                fenced_examples=min(10000, visible.count("fence")),
                opening="list" if visible[0] in {"bullet", "ordered", "task"} else visible[0],
            )
        return Observation(values, source.text, tuple(canonical(k, s, m) for k, s, _, m in rows))

    def rewrite(self, source: Source, goals: dict) -> bytes:
        return rewrite_lists(source, goals)


class SlideMarkdown(Markdown):
    domain, format = "slides", "slide_markdown"
    features = {
        **LIST_FEATURES,
        "page_order": sequence(
            "structure",
            "Slide types in presentation order",
            60,
            ("title", "text", "list", "image", "code", "table"),
        ),
        "title_level": metric("structure", "Typical slide title level", 35, 3, low=1, high=6),
        "title_units": metric(
            "density", "Median words or CJK characters per title", 1, 12, high=5000
        ),
        "body_units": metric(
            "density", "Median words or CJK characters per slide body", 1, 60, high=10000
        ),
        "bullets_per_slide": metric("structure", "Median list items per slide", 25, 5, high=1000),
        "image_pct": metric("layout", "Slides containing a Markdown image (%)", 45, 50),
        "slides": metric("structure", "Slide count", 80, 6, high=10000, low=1),
    }

    def observe(self, source: Source) -> Observation:
        base = super().observe(source)
        values = {k: v for k, v in base.values.items() if k in LIST_FEATURES}
        pages = [[]]
        for kind, line, _, m in scan(source.text):
            if kind == "rule" and line.strip() == "---":
                pages.append([])
            elif kind not in {"protected", "empty"}:
                pages[-1].append((kind, line, m))
        pages = [page for page in pages if page]
        if pages:
            titles = [next((m for k, _, m in p if k == "heading"), None) for p in pages]
            titles = [h for h in titles if h]
            if titles:
                values["title_level"] = mode(len(h[1].strip()) for h in titles)
                values["title_units"] = min(5000, round(median(lexemes(h[2]) for h in titles)))
            values.update(
                body_units=min(
                    10000,
                    round(
                        median(sum(lexemes(s) for k, s, _ in p if k != "heading") for p in pages)
                    ),
                ),
                bullets_per_slide=min(
                    1000,
                    round(
                        median(
                            sum(k in {"bullet", "task", "ordered"} for k, _, _ in p) for p in pages
                        )
                    ),
                ),
                image_pct=percent(sum(any("![" in s for _, s, _ in p) for p in pages), len(pages)),
                slides=min(10000, len(pages)),
                page_order=role_path(page_type(page) for page in pages),
            )
        return Observation(values, base.visible, base.invariant)
