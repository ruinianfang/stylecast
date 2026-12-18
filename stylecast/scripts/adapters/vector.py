"""SVG chart styling. Preserve the geometry, labels, references and data attributes."""

from __future__ import annotations

import re
from collections import defaultdict

from ..model import Adapter, Observation, Source, StyleError, color, metric
from ..palette import parse_color
from .ooxml import part_xml

NS = "{http://www.w3.org/2000/svg}"
SHAPES = {"rect", "path", "line", "circle", "ellipse", "polyline", "polygon"}
IGNORE = {
    "defs",
    "symbol",
    "mask",
    "clipPath",
    "script",
    "style",
    "foreignObject",
    "pattern",
    "marker",
}
NUMBER = re.compile(r"([0-9]{1,3}(?:\.[0-9]+)?)(px)?")
STYLE_DECL = re.compile(r"(?:^|;)\s*([a-zA-Z-]+)\s*:\s*([^;]+)")


def _inline_style_prop(style_text: str, prop: str) -> tuple[str, int, int] | None:
    target = prop.lower()
    found = None
    for m in STYLE_DECL.finditer(style_text):
        if m[1].lower() != target:
            continue
        raw = m[2]
        trimmed = re.sub(r"\s*!\s*important\s*$", "", raw.rstrip(), flags=re.I)
        if trimmed:
            val_start = m.start(2)
            found = (trimmed, val_start, val_start + len(trimmed))
    return found


def _apply_slots(slots: dict, values_by_key: dict[str, str]) -> bool:
    changed = False
    style_edits = defaultdict(list)
    for key, rows in slots.items():
        if key not in values_by_key:
            continue
        replacement = values_by_key[key]
        for node, attr, _, unit, style_span in rows:
            rendered = replacement + unit
            if style_span is None:
                node.set(attr, rendered)
            else:
                style_edits[node].append((style_span[0], style_span[1], rendered))
            changed = True
    for node, edits in style_edits.items():
        text = node.get("style", "")
        for start, end, rendered in sorted(edits, key=lambda x: x[0], reverse=True):
            text = text[:start] + rendered + text[end:]
        node.set("style", text)
    return changed


def parse(source):
    root = part_xml(source.data, "SVG")
    if root.tag not in (NS + "svg", "svg"):
        raise StyleError("Expected an SVG root")
    return root


def local(element):
    return element.tag.removeprefix(NS) if isinstance(element.tag, str) else ""


def attributes(root):
    for e in root.iter():
        kind = local(e)
        if kind not in SHAPES | {"text", "tspan"}:
            continue
        parents = list(e.iterancestors())
        if any(local(p) in IGNORE for p in parents):
            continue
        roles = set()
        for p in (e, *parents):
            roles.update(p.get("class", "").lower().split())
            roles.add(p.get("id", "").lower())
        if kind in ("text", "tspan"):
            title = bool(roles.intersection({"title", "heading", "chart-title"}))
            yield e, "font-size", "title_size" if title else "label_size"
            yield e, "fill", "title_color" if title else "ink"
        elif roles.intersection({"background", "bg", "canvas"}) or (
            kind == "rect" and e.get("width") == "100%" and e.get("height") == "100%"
        ):
            yield e, "fill", "background"
        elif roles.intersection({"axis", "grid", "gridline", "domain", "tick"}):
            yield e, "stroke", "grid_color"
            yield e, "stroke-width", "grid_width"
        else:
            yield e, "fill", "mark_color"
            yield e, "stroke", "stroke_color"
            yield e, "stroke-width", "stroke_width"


def serialize(root, declaration=False):
    from lxml import etree

    return etree.tostring(root.getroottree(), encoding="UTF-8", xml_declaration=declaration)


class VectorChart(Adapter):
    domain, format, extensions = "chart", "svg", (".svg",)
    features = {
        "background": color("SVG canvas"),
        "mark_color": color("Single mark fill"),
        "stroke_color": color("Single series stroke"),
        "ink": color("Chart label color"),
        "title_color": color("Chart title color", 10),
        "grid_color": color("Axis and grid stroke", 15),
        "title_size": metric(
            "typography",
            "Title font size in SVG units",
            10,
            16,
            low=5,
            high=100,
            step=0.5,
            auto=True,
        ),
        "label_size": metric(
            "typography",
            "Label font size in SVG units",
            15,
            10,
            low=5,
            high=72,
            step=0.5,
            auto=True,
        ),
        "grid_width": metric(
            "layout", "Grid stroke width", 35, 2, low=0.1, high=20, step=0.1, auto=True
        ),
        "stroke_width": metric(
            "layout", "Series stroke width", 40, 3, low=0.1, high=20, step=0.1, auto=True
        ),
    }

    def _read(self, root):
        samples = defaultdict(list)
        for node, attr, key in attributes(root):
            feature = self.features[key]
            candidates = []
            if (raw_attr := node.get(attr)) is not None and raw_attr.strip():
                candidates.append((raw_attr.strip(), None))
            if (style_text := node.get("style")) and (
                found := _inline_style_prop(style_text, attr)
            ):
                candidates.append((found[0], (found[1], found[2])))
            for raw, style_span in candidates:
                if feature.kind == "color":
                    parsed = parse_color(raw)
                    if parsed is not None:
                        samples[key].append((node, attr, parsed, "", style_span))
                        break
                elif m := NUMBER.fullmatch(raw):
                    n = float(m[1])
                    if feature.low <= n <= feature.high:
                        samples[key].append(
                            (node, attr, feature.quantize(n), m[2] or "", style_span)
                        )
                        break
        # Avoid collapsing multiple visual encodings into one color or width.
        unique = {k: rows for k, rows in samples.items() if len({v for _, _, v, _, _ in rows}) == 1}
        return unique, len(unique) < len(samples)

    def observe(self, source: Source) -> Observation:
        root = parse(source)
        slots, mixed = self._read(root)
        values = {key: rows[0][2] for key, rows in slots.items()}
        _apply_slots(slots, {key: "STYLE-" + key for key in slots})
        visible = "\n".join(
            "".join(e.itertext()) for e in root.iter() if local(e) in ("title", "desc", "text")
        )
        notes = (
            ("Multiple values for a visual role. Left that encoding unchanged.",) if mixed else ()
        )
        return Observation(values, visible, serialize(root), notes)

    def rewrite(self, source: Source, goals: dict) -> bytes:
        root = parse(source)
        slots, _ = self._read(root)
        changed = _apply_slots(slots, {k: str(v) for k, v in goals.items()})
        return (
            serialize(root, source.data.lstrip().startswith(b"<?xml")) if changed else source.data
        )
