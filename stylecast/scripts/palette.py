"""Explicit color-role mapping and strict CSS/SVG color parsing."""

from __future__ import annotations

import colorsys
import re

from .model import Adapter, Record, StyleError

HEX_COLOR = re.compile(r"#([0-9a-f]{6}|[0-9a-f]{3})", re.I)
RGB_COLOR = re.compile(
    r"rgb\(\s*(\d{1,3})\s*(?:,\s*|\s+)(\d{1,3})\s*(?:,\s*|\s+)(\d{1,3})\s*\)", re.I
)
HSL_COLOR = re.compile(
    r"hsl\(\s*(-?\d+(?:\.\d+)?)(?:deg)?\s*(?:,\s*|\s+)(\d+(?:\.\d+)?)%\s*(?:,\s*|\s+)(\d+(?:\.\d+)?)%\s*\)",
    re.I,
)
# Standard opaque W3C CSS/SVG named colors (lowercase -> #rrggbb).
NAMED_COLORS: dict[str, str] = {
    "aliceblue": "#f0f8ff",
    "antiquewhite": "#faebd7",
    "aqua": "#00ffff",
    "aquamarine": "#7fffd4",
    "azure": "#f0ffff",
    "beige": "#f5f5dc",
    "bisque": "#ffe4c4",
    "black": "#000000",
    "blanchedalmond": "#ffebcd",
    "blue": "#0000ff",
    "blueviolet": "#8a2be2",
    "brown": "#a52a2a",
    "burlywood": "#deb887",
    "cadetblue": "#5f9ea0",
    "chartreuse": "#7fff00",
    "chocolate": "#d2691e",
    "coral": "#ff7f50",
    "cornflowerblue": "#6495ed",
    "cornsilk": "#fff8dc",
    "crimson": "#dc143c",
    "cyan": "#00ffff",
    "darkblue": "#00008b",
    "darkcyan": "#008b8b",
    "darkgoldenrod": "#b8860b",
    "darkgray": "#a9a9a9",
    "darkgreen": "#006400",
    "darkgrey": "#a9a9a9",
    "darkkhaki": "#bdb76b",
    "darkmagenta": "#8b008b",
    "darkolivegreen": "#556b2f",
    "darkorange": "#ff8c00",
    "darkorchid": "#9932cc",
    "darkred": "#8b0000",
    "darksalmon": "#e9967a",
    "darkseagreen": "#8fbc8f",
    "darkslateblue": "#483d8b",
    "darkslategray": "#2f4f4f",
    "darkslategrey": "#2f4f4f",
    "darkturquoise": "#00ced1",
    "darkviolet": "#9400d3",
    "deeppink": "#ff1493",
    "deepskyblue": "#00bfff",
    "dimgray": "#696969",
    "dimgrey": "#696969",
    "dodgerblue": "#1e90ff",
    "firebrick": "#b22222",
    "floralwhite": "#fffaf0",
    "forestgreen": "#228b22",
    "fuchsia": "#ff00ff",
    "gainsboro": "#dcdcdc",
    "ghostwhite": "#f8f8ff",
    "gold": "#ffd700",
    "goldenrod": "#daa520",
    "gray": "#808080",
    "green": "#008000",
    "greenyellow": "#adff2f",
    "grey": "#808080",
    "honeydew": "#f0fff0",
    "hotpink": "#ff69b4",
    "indianred": "#cd5c5c",
    "indigo": "#4b0082",
    "ivory": "#fffff0",
    "khaki": "#f0e68c",
    "lavender": "#e6e6fa",
    "lavenderblush": "#fff0f5",
    "lawngreen": "#7cfc00",
    "lemonchiffon": "#fffacd",
    "lightblue": "#add8e6",
    "lightcoral": "#f08080",
    "lightcyan": "#e0ffff",
    "lightgoldenrodyellow": "#fafad2",
    "lightgray": "#d3d3d3",
    "lightgreen": "#90ee90",
    "lightgrey": "#d3d3d3",
    "lightpink": "#ffb6c1",
    "lightsalmon": "#ffa07a",
    "lightseagreen": "#20b2aa",
    "lightskyblue": "#87cefa",
    "lightslategray": "#778899",
    "lightslategrey": "#778899",
    "lightsteelblue": "#b0c4de",
    "lightyellow": "#ffffe0",
    "lime": "#00ff00",
    "limegreen": "#32cd32",
    "linen": "#faf0e6",
    "magenta": "#ff00ff",
    "maroon": "#800000",
    "mediumaquamarine": "#66cdaa",
    "mediumblue": "#0000cd",
    "mediumorchid": "#ba55d3",
    "mediumpurple": "#9370db",
    "mediumseagreen": "#3cb371",
    "mediumslateblue": "#7b68ee",
    "mediumspringgreen": "#00fa9a",
    "mediumturquoise": "#48d1cc",
    "mediumvioletred": "#c71585",
    "midnightblue": "#191970",
    "mintcream": "#f5fffa",
    "mistyrose": "#ffe4e1",
    "moccasin": "#ffe4b5",
    "navajowhite": "#ffdead",
    "navy": "#000080",
    "oldlace": "#fdf5e6",
    "olive": "#808000",
    "olivedrab": "#6b8e23",
    "orange": "#ffa500",
    "orangered": "#ff4500",
    "orchid": "#da70d6",
    "palegoldenrod": "#eee8aa",
    "palegreen": "#98fb98",
    "paleturquoise": "#afeeee",
    "palevioletred": "#db7093",
    "papayawhip": "#ffefd5",
    "peachpuff": "#ffdab9",
    "peru": "#cd853f",
    "pink": "#ffc0cb",
    "plum": "#dda0dd",
    "powderblue": "#b0e0e6",
    "purple": "#800080",
    "rebeccapurple": "#663399",
    "red": "#ff0000",
    "rosybrown": "#bc8f8f",
    "royalblue": "#4169e1",
    "saddlebrown": "#8b4513",
    "salmon": "#fa8072",
    "sandybrown": "#f4a460",
    "seagreen": "#2e8b57",
    "seashell": "#fff5ee",
    "sienna": "#a0522d",
    "silver": "#c0c0c0",
    "skyblue": "#87ceeb",
    "slateblue": "#6a5acd",
    "slategray": "#708090",
    "slategrey": "#708090",
    "snow": "#fffafa",
    "springgreen": "#00ff7f",
    "steelblue": "#4682b4",
    "tan": "#d2b48c",
    "teal": "#008080",
    "thistle": "#d8bfd8",
    "tomato": "#ff6347",
    "turquoise": "#40e0d0",
    "violet": "#ee82ee",
    "wheat": "#f5deb3",
    "white": "#ffffff",
    "whitesmoke": "#f5f5f5",
    "yellow": "#ffff00",
    "yellowgreen": "#9acd32",
}


def parse_color(raw: str) -> str | None:
    """Parse an opaque hex, rgb(), hsl() or CSS/SVG named color to lowercase #rrggbb."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if match := HEX_COLOR.fullmatch(text):
        h = match[1].lower()
        return "#" + (h if len(h) == 6 else "".join(ch * 2 for ch in h))
    if match := RGB_COLOR.fullmatch(text):
        vals = tuple(int(match[i]) for i in (1, 2, 3))
        if all(0 <= v <= 255 for v in vals):
            return "#" + "".join(f"{v:02x}" for v in vals)
        return None
    if match := HSL_COLOR.fullmatch(text):
        h = (float(match[1]) % 360) / 360.0
        s = float(match[2]) / 100.0
        lightness = float(match[3]) / 100.0
        if 0 <= s <= 1 and 0 <= lightness <= 1:
            r, g, b = colorsys.hls_to_rgb(h, lightness, s)
            return "#" + "".join(f"{round(c * 255):02x}" for c in (r, g, b))
        return None
    return NAMED_COLORS.get(text.lower())


# The first signal in a role is preferred as a source. Projection may
# assign that signal to more than one destination slot with the same role.
ROLES = {
    "web": {"background": ("page_bg",), "ink": ("ink",), "accent": ("accent",)},
    "image": {"background": ("background",), "ink": ("ink",), "accent": ("accent",)},
    "pptx": {
        "background": ("background",),
        "ink": ("body_color",),
        "accent": ("title_color", "rule_color"),
    },
    "docx": {"ink": ("body_color", "table_color"), "accent": ("title_color", "heading_color")},
    "svg": {
        "background": ("background",),
        "ink": ("ink", "title_color"),
        "accent": ("mark_color", "stroke_color"),
    },
    "vega_lite": {"background": ("background",), "ink": ("axis_color",), "accent": ("mark_color",)},
}


def project(profile: Record, destination: Adapter) -> Record:
    source = ROLES.get(profile["format"], {})
    target = ROLES.get(destination.format, {})
    signals = {}
    for role, destinations in target.items():
        observed = next(
            (profile["signals"][n] for n in source.get(role, ()) if n in profile["signals"]), None
        )
        if observed:
            for key in destinations:
                destination.features[key].validate(observed["value"])
                signals[key] = {k: observed[k] for k in ("value", "seen", "agreement", "pool")}
    if not signals:
        raise StyleError("No common palette roles between these formats")
    return {
        "schema": profile["schema"],
        "domain": destination.domain,
        "format": destination.format,
        "reference_sha256": list(profile["reference_sha256"]),
        "signals": signals,
    }
