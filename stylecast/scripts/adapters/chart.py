"""Restrict edits to Vega-Lite presentation properties. Keep data and encodings intact."""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator

from ..io import dumps, parse_json
from ..model import Adapter, Observation, Source, StyleError, choice, color, finite, metric
from ..palette import parse_color

MARKS = (
    "arc",
    "area",
    "bar",
    "boxplot",
    "circle",
    "errorband",
    "errorbar",
    "geoshape",
    "image",
    "line",
    "point",
    "rect",
    "rule",
    "square",
    "text",
    "tick",
    "trail",
)
PATHS = {
    "background": ("background",),
    "mark_color": ("mark", "color"),
    "opacity": ("mark", "opacity"),
    "stroke_width": ("mark", "strokeWidth"),
    "axis_size": ("config", "axis", "labelFontSize"),
    "axis_color": ("config", "axis", "labelColor"),
    "grid_color": ("config", "axis", "gridColor"),
    "grid": ("config", "axis", "grid"),
    "title_size": ("config", "title", "fontSize"),
    "legend_size": ("config", "legend", "labelFontSize"),
    "view_width": ("width",),
    "view_height": ("height",),
}


def leaves(value) -> Iterator[str]:
    if isinstance(value, dict):
        for v in value.values():
            yield from leaves(v)
    elif isinstance(value, list):
        for v in value:
            yield from leaves(v)
    elif value is not None:
        yield str(value)


def read_chart(source):
    spec = parse_json(source.text)
    if not isinstance(spec, dict) or not isinstance(spec.get("mark"), (str, dict)):
        raise StyleError("Expected a single-view Vega-Lite spec with a mark")
    if isinstance(spec["mark"], str):
        spec["mark"] = {"type": spec["mark"]}
    if spec["mark"].get("type") not in MARKS:
        raise StyleError("Unsupported Vega-Lite mark")
    return spec


def placement(spec, path, create=False):
    parent = spec
    for key in path[:-1]:
        if create:
            parent.setdefault(key, {})
        parent = parent.get(key)
        if not isinstance(parent, dict):
            return None
    return parent


class VegaLite(Adapter):
    domain, format, extensions = "chart", "vega_lite", (".json",)
    features = {
        "background": color("Canvas background"),
        "mark_color": color("Fixed mark color"),
        "axis_color": color("Axis label color", 18),
        "grid_color": color("Grid line color", 18),
        "opacity": metric("palette", "Mark opacity", 10, 0.7, low=0, high=1, step=0.01, auto=True),
        "stroke_width": metric(
            "layout", "Mark stroke width in px", 25, 3, high=20, step=0.1, auto=True
        ),
        "axis_size": metric(
            "typography", "Axis label size in px", 15, 10, low=6, high=72, auto=True
        ),
        "title_size": metric("typography", "Title size in px", 15, 16, low=6, high=100, auto=True),
        "legend_size": metric(
            "typography", "Legend label size in px", 30, 10, low=6, high=72, auto=True
        ),
        "grid": choice("layout", "Axis grid visible", 45, ("yes", "no"), auto=True),
        "view_width": metric("layout", "Plot width in px", 60, 400, low=32, high=4096, auto=True),
        "view_height": metric("layout", "Plot height in px", 60, 300, low=32, high=4096, auto=True),
        "mark": choice("structure", "Mark type subject to data fit", 70, MARKS),
    }

    def observe(self, source: Source) -> Observation:
        spec = read_chart(source)
        clean = copy.deepcopy(spec)
        values = {"mark": spec["mark"]["type"]}
        for name, path in PATHS.items():
            parent = placement(clean, path)
            if parent is None or path[-1] not in parent:
                continue
            value = parent[path[-1]]
            f = self.features[name]
            if f.kind == "color" and isinstance(value, str) and (parsed := parse_color(value)):
                values[name] = parsed
            elif name == "grid" and isinstance(value, bool):
                values[name] = "yes" if value else "no"
            elif f.kind == "number" and finite(value) and f.low <= value <= f.high:
                values[name] = f.quantize(value)
            else:
                continue
            del parent[path[-1]]
        if isinstance(clean.get("config"), dict):
            for key in ("axis", "title", "legend"):
                if clean["config"].get(key) == {}:
                    del clean["config"][key]
            if not clean["config"]:
                del clean["config"]
        invariant = json.dumps(clean, sort_keys=True, ensure_ascii=False, allow_nan=False)
        return Observation(values, "\n".join(leaves(clean)), invariant)

    def rewrite(self, source: Source, goals: dict) -> bytes:
        spec = read_chart(source)
        known = self.observe(source).values
        for name, value in goals.items():
            path = PATHS[name]
            parent = placement(spec, path, create=True)
            if parent is None or (path[-1] in parent and name not in known):
                continue
            if (
                name == "mark_color"
                and isinstance(spec.get("encoding"), dict)
                and any(channel in spec["encoding"] for channel in ("color", "fill", "stroke"))
            ):
                continue
            parent[path[-1]] = (value == "yes") if name == "grid" else value
        return source.encode(dumps(spec))
