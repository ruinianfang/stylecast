"""Static CSS analysis for standalone sheets and HTML style blocks.

Recognize a narrow set of semantic roles. Never transplant selectors, executable
markup, URLs, expressions or entire declarations from a reference.
"""

from __future__ import annotations

import re
from collections import defaultdict
from html.parser import HTMLParser

from ..model import Adapter, Observation, Source, choice, color, metric, sequence
from ..palette import HEX_COLOR, HSL_COLOR, NAMED_COLORS, RGB_COLOR, parse_color
from ..patterns import role_path

FONTS = (
    "sans-serif",
    "serif",
    "monospace",
    "system-ui",
    "Arial",
    "Georgia",
    "Verdana",
    "Tahoma",
    "Helvetica",
    "Inter",
    "Roboto",
    "Menlo",
    "Cambria",
    "Garamond",
)
TOKEN_MAP = {
    "--bg": "page_bg",
    "--background": "page_bg",
    "--bg-color": "page_bg",
    "--page-bg": "page_bg",
    "--color-bg": "page_bg",
    "--color-background": "page_bg",
    "--canvas": "page_bg",
    "--text": "ink",
    "--text-color": "ink",
    "--text-main": "ink",
    "--text-primary": "ink",
    "--ink": "ink",
    "--fg": "ink",
    "--foreground": "ink",
    "--color-text": "ink",
    "--color-ink": "ink",
    "--color-fg": "ink",
    "--primary": "accent",
    "--primary-color": "accent",
    "--color-primary": "accent",
    "--accent": "accent",
    "--accent-color": "accent",
    "--color-accent": "accent",
    "--brand": "accent",
    "--btn-bg": "accent",
    "--surface": "surface",
    "--surface-color": "surface",
    "--color-surface": "surface",
    "--card": "surface",
    "--card-bg": "surface",
    "--panel": "surface",
    "--muted": "muted",
    "--muted-color": "muted",
    "--text-muted": "muted",
    "--text-secondary": "muted",
    "--button-ink": "button_ink",
    "--btn-color": "button_ink",
    "--on-primary": "button_ink",
    "--heading-ink": "heading_ink",
    "--heading-color": "heading_ink",
    "--border": "border",
    "--border-color": "border",
    "--color-border": "border",
    "--radius": "radius",
    "--border-radius": "radius",
    "--gap": "gap",
    "--space": "gap",
    "--font-size": "body_size",
    "--body-size": "body_size",
    "--text-size": "body_size",
    "--padding": "padding",
    "--heading-size": "heading_size",
    "--max-width": "max_width",
    "--container-width": "max_width",
    "--line-height": "line_height",
    "--font-family": "font",
    "--font-body": "font",
    "--font-sans": "font",
}
ROLE = re.compile(r"[a-z][\w-]*")
ATTR_SEL = re.compile(r"\[[^\]]*\]")
PSEUDO_SEL = re.compile(r"::?[a-z][\w-]*(?:\([^)]*\))?", re.I)
MASK = re.compile(r"""(?s)/\*.*?(?:\*/|$)|"(?:\\.|[^"\\])*(?:"|$)|'(?:\\.|[^'\\])*(?:'|$)|\\.""")
DECL = re.compile(r"^\s*([-\w]+)\s*:\s*(.+?)\s*(?:!\s*important\s*)?$", re.S | re.I)
LENGTH = re.compile(r"(\d+(?:\.\d+)?)(px|rem)", re.I)
BORDER_COLOR_TOKEN = re.compile(
    rf"{HEX_COLOR.pattern}|{RGB_COLOR.pattern}|{HSL_COLOR.pattern}|\b[a-z]{{3,20}}\b", re.I
)
HEADING = {"h1", "h2", "h3", "title", "headline", "display", "heading"}
ACTION_BTN = {"button", "btn", "primary", "cta", "action"}
ACTION_BG = ACTION_BTN | {"accent"}
LINK = {"a", "link", "accent"}
MUTED = {"muted", "small", "caption", "subtle"}
PAGE = {"body", "html", "root"}
PAGE_SELECTORS = {"body", "html", ":root", "main"}
REGIONS = ("header", "nav", "main", "section", "article", "aside", "form", "figure", "footer")


class HTMLStyles(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.offsets = [0] + [m.end() for m in re.finditer("\n", text)]
        self.blocks = []
        self.text = []
        self.tags = []
        self.inside = None
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.text.extend(
            value
            for name, value in attrs
            if value and name in ("alt", "aria-label", "title", "placeholder")
        )
        if tag in ("style", "script"):
            self.inside = tag

    def handle_endtag(self, tag):
        if tag == self.inside:
            self.inside = None

    def handle_data(self, data):
        if self.inside == "style":
            row, col = self.getpos()
            self.blocks.append((self.offsets[row - 1] + col, data))
        elif self.inside != "script":
            self.text.append(data)


def declarations(css: str):
    # Tokenize only standalone literals inside ordinary rules (and @layer wrappers).
    # Skip comments, quoted templates and conditional/keyframe at-rules.
    def mask(match):
        # Comments may occur before a name, around a colon, or after a color.
        # Keep byte-for-byte spans. Quoted literals remain opaque to the scanner.
        return (" " if match[0].startswith("/*") else "@") * len(match[0])

    masked = MASK.sub(mask, css)
    stack = []
    start, depth = 0, 0
    for i, c in enumerate(masked):
        if c == "(":
            depth += 1
        elif c == ")" and depth:
            depth -= 1
        elif depth == 0 and c in "{};":
            token = masked[start:i]
            if c == "{":
                stack.append(token.strip())
            else:
                if (
                    stack
                    and all(s.lstrip().lower().startswith("@layer") for s in stack[:-1])
                    and not stack[-1].lstrip().startswith("@")
                ):
                    m = DECL.match(token)
                    if m:
                        prop = m[1]
                        val_start, val_end = start + m.start(2), start + m.end(2)
                        orig = css[val_start:val_end]
                        is_font = prop.lower() == "font-family" or TOKEN_MAP.get(prop) == "font"
                        if "@" not in m[2]:
                            yield stack[-1], prop, m[2], val_start, val_end
                        elif is_font and not any(ch in orig for ch in "{};("):
                            yield stack[-1], prop, orig, val_start, val_end
                if c == "}" and stack:
                    stack.pop()
            start = i + 1


def _subject_tokens(selector: str) -> tuple[set[str], set[str]]:
    """Extract subject-only simple tokens (exact and hyphen-split) without ancestor bleed."""
    whole: set[str] = set()
    parts: set[str] = set()
    for branch in selector.split(","):
        cleaned = ATTR_SEL.sub("", branch)
        cleaned = re.sub(r"(?i):root\b", " root ", cleaned)
        cleaned = PSEUDO_SEL.sub("", cleaned).strip()
        if not cleaned:
            continue
        subject = re.split(r"[\s>+~]+", cleaned)[-1].lower()
        for tok in ROLE.findall(subject):
            whole.add(tok)
            parts.add(tok)
            for piece in re.split(r"[-_]+", tok):
                if piece:
                    parts.add(piece)
    return whole, parts


def _is_page_selector(selector: str) -> bool:
    branches = [b.strip().lower() for b in selector.split(",") if b.strip()]
    return bool(branches) and all(b in PAGE_SELECTORS for b in branches)


def role(selector: str, prop: str) -> str | None:
    if prop.startswith("--"):
        return TOKEN_MAP.get(prop)
    prop = prop.lower()
    whole, parts = _subject_tokens(selector)
    if prop in ("background", "background-color"):
        if parts & ACTION_BG:
            return "accent"
        return "page_bg" if whole & PAGE else "surface"
    if prop == "color":
        if parts & ACTION_BTN:
            return "button_ink"
        if parts & MUTED:
            return "muted"
        if parts & LINK:
            return "accent"
        return "heading_ink" if parts & HEADING else "ink"
    if prop == "font-size":
        return "heading_size" if parts & HEADING else ("body_size" if whole & PAGE else None)
    if prop == "font-weight":
        return "heading_weight" if parts & HEADING else None
    return {
        "border": "border",
        "border-color": "border",
        "border-radius": "radius",
        "gap": "gap",
        "padding": "padding",
        "max-width": "max_width",
        "line-height": "line_height",
        "font-family": "font",
        "display": "display",
    }.get(prop)


class Web(Adapter):
    domain, format, extensions = "ui", "web", (".html", ".htm", ".css")
    features = {
        "accent": color("Primary action or link"),
        "page_bg": color("Page background"),
        "ink": color("Body foreground"),
        "heading_ink": color("Heading foreground", 10),
        "surface": color("Surface background", 5),
        "muted": color("Secondary foreground", 15),
        "button_ink": color("Action foreground", 8),
        "border": color("Border color", 18),
        "heading_size": metric(
            "typography", "Heading size in px", 10, 36, low=8, high=180, auto=True
        ),
        "body_size": metric("typography", "Body size in px", 15, 10, low=8, high=48, auto=True),
        "line_height": metric(
            "typography", "Unitless line height", 25, 1, step=0.01, low=0.8, high=3, auto=True
        ),
        "heading_weight": metric(
            "typography", "Heading weight", 30, 400, step=100, low=100, high=900, auto=True
        ),
        "font": choice("typography", "Single generic or common font", 45, FONTS, auto=True),
        "radius": metric("layout", "Corner radius in px", 12, 24, high=200, auto=True),
        "gap": metric("layout", "Gap in px", 25, 32, high=160, auto=True),
        "padding": metric("layout", "Single-value padding in px", 25, 40, high=160, auto=True),
        "max_width": metric(
            "layout", "Content width limit in px", 55, 500, low=200, high=3000, auto=True
        ),
        "display": choice(
            "structure", "Dominant display model", 50, ("grid", "flex", "block", "inline-block")
        ),
        "region_order": sequence("structure", "HTML regions in source order", 60, REGIONS),
        "heading_count": metric("structure", "Heading count", 75, 6, high=10000),
        "actions": metric("structure", "Links and buttons", 75, 6, high=10000),
    }

    def _parse(self, name, raw, prop, start, end):
        f = self.features[name]
        if prop.lower() == "border":
            hits = []
            for m in BORDER_COLOR_TOKEN.finditer(raw):
                token = m[0]
                if token.isalpha() and token.lower() not in NAMED_COLORS:
                    continue
                parsed = parse_color(token)
                if parsed is not None:
                    hits.append((parsed, start + m.start(), start + m.end()))
            if len(hits) == 1:
                return (*hits[0], "")
            return None
        if f.kind == "color":
            parsed = parse_color(raw)
            return (parsed, start, end, "") if parsed is not None else None
        if name == "font":
            head = raw.split(",", 1)[0]
            m = re.search(r"\S(?:.*\S)?", head)
            if not m:
                return None
            token = m[0]
            if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
                token = token[1:-1].strip()
            matched = next((v for v in f.choices if token.lower() == v.lower()), None)
            if matched is not None:
                return matched, start + m.start(), start + m.end(), ""
            return None
        if f.kind == "choice":
            matched = next((v for v in f.choices if raw.lower() == v.lower()), None)
            return (matched, start, end, "") if matched is not None else None
        if name in ("heading_weight", "line_height"):
            match = re.fullmatch(r"(\d{1,4}(?:\.\d+)?)", raw)
            if match and f.low <= float(match[1]) <= f.high:
                return f.quantize(float(match[1])), start, end, ""
            return None
        match = LENGTH.fullmatch(raw)
        if match:
            unit = match[2].lower()
            amount = float(match[1]) * (16.0 if unit == "rem" else 1.0)
            if f.low <= amount <= f.high:
                return f.quantize(amount), start, end, unit
        return None

    def _extract(self, source):
        text = source.text
        html = HTMLStyles(text) if source.suffix != ".css" else None
        blocks = html.blocks if html else [(0, text)]
        spans = []
        samples = defaultdict(list)
        priority = defaultdict(int)
        literals = []
        for offset, css in blocks:
            literals.extend(m[0] for m in MASK.finditer(css))
            for selector, prop, raw, start, end in declarations(css):
                name = role(selector, prop)
                if not name:
                    continue
                parsed = self._parse(name, raw, prop, start, end)
                if parsed is None:
                    continue
                value, span_start, span_end, unit = parsed
                # Prefer explicit design tokens, then page-level styles. Do not
                # collapse local overrides into the global typography or spacing.
                rank = 3 if prop.startswith("--") else (2 if _is_page_selector(selector) else 1)
                if rank > priority[name]:
                    samples[name].clear()
                    priority[name] = rank
                if rank == priority[name]:
                    samples[name].append(value)
                if self.features[name].auto:
                    spans.append((offset + span_start, offset + span_end, name, value, rank, unit))
        values = {}
        for k, items in samples.items():
            feature = self.features[k]
            center = feature.aggregate(items)["value"]
            values[k] = min(items, key=lambda x: feature.distance(x, center))
        # Keep page-level literals synchronized with :root tokens when they carry the same baseline.
        active_spans = []
        var_mismatch = False
        for s_start, s_end, name, value, rank, unit in spans:
            if rank == priority[name]:
                active_spans.append((s_start, s_end, name, value, unit))
            elif priority[name] == 3 and rank == 2:
                if value == values[name]:
                    active_spans.append((s_start, s_end, name, value, unit))
                else:
                    var_mismatch = True
        if html:
            order = role_path(t for t in html.tags if t in REGIONS)
            if order:
                values["region_order"] = order
            values["heading_count"] = min(
                10000, sum(t in {"h1", "h2", "h3", "h4", "h5", "h6"} for t in html.tags)
            )
            values["actions"] = min(10000, sum(t in {"button", "a"} for t in html.tags))
        visible = "\n".join([*(html.text if html else []), *literals])
        return values, active_spans, visible, var_mismatch

    def observe(self, source: Source) -> Observation:
        values, spans, visible, var_mismatch = self._extract(source)
        text = source.text
        chunks = []
        pos = 0
        for start, end, name, _, _ in spans:
            chunks.append((text[pos:start], name))
            pos = end
        notes = []
        if not spans:
            notes.append(
                "No editable CSS literals. Inline styles and external sheets are left untouched."
            )
        if var_mismatch:
            notes.append(
                "CSS variable and page-level rule define different values for a role; verify visual result."
            )
        return Observation(values, visible, (tuple(chunks), text[pos:]), tuple(notes))

    def rewrite(self, source: Source, goals: dict) -> bytes:
        values, spans, _, _ = self._extract(source)
        text = source.text
        chunks = []
        pos = 0
        for start, end, name, current, unit in spans:
            if name not in goals or current != values[name]:
                continue
            value = goals[name]
            if unit == "rem":
                rendered = f"{round(value / 16.0, 4):g}rem"
            elif unit == "px":
                rendered = f"{value}px"
            else:
                rendered = str(value)
            chunks.extend((text[pos:start], rendered))
            pos = end
        chunks.append(text[pos:])
        return source.encode("".join(chunks))
