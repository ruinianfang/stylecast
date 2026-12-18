"""Read a screenshot as a small set of colors. No OCR, tracing, or image rewriting."""

from __future__ import annotations

import io
import warnings

from ..io import fingerprint
from ..model import Adapter, Observation, Source, StyleError, color


def _distance(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b, strict=True)) ** 0.5


def _hex(rgb):
    return "#" + "".join(f"{v:02x}" for v in rgb)


def _colors(source):
    try:
        from PIL import Image
    except ImportError as exc:
        raise StyleError(
            "Screenshot palettes need Pillow. Install stylecast[visual] or pip install Pillow"
        ) from exc

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(source.data), formats=("PNG", "JPEG", "WEBP")) as im:
                if im.width * im.height > 24_000_000 or getattr(im, "is_animated", False):
                    raise StyleError("Use a still image up to 24 megapixels")
                im.thumbnail((480, 480), Image.Resampling.NEAREST)
                pixels = im.convert("RGBA")
                pixels = Image.alpha_composite(Image.new("RGBA", im.size, "white"), pixels)
                indexed = (
                    pixels.convert("RGB")
                    .quantize(colors=24, dither=Image.Dither.NONE)
                    .convert("RGB")
                )
                return sorted(indexed.getcolors(32) or [], reverse=True)
    except (OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise StyleError("Cannot read this PNG, JPEG or WebP image") from exc


class Screenshot(Adapter):
    domain, format, extensions = "visual", "image", (".png", ".jpg", ".jpeg", ".webp")
    features = {
        "background": color("Dominant color", auto=False),
        "ink": color("Contrasting foreground candidate", auto=False),
        "accent": color("Saturated accent candidate", auto=False),
    }

    def observe(self, source: Source) -> Observation:
        colors = _colors(source)
        if not colors:
            raise StyleError("No image colors found")
        total = sum(n for n, _ in colors)
        bg = colors[0][1]
        values = {"background": _hex(bg)}
        viable = [(n, c) for n, c in colors[1:] if n >= total * 0.001 and _distance(c, bg) > 45]
        chromatic = [(n, c) for n, c in viable if max(c) - min(c) > 36]
        if chromatic:
            _, accent = max(
                chromatic, key=lambda p: (max(p[1]) - min(p[1])) * (p[0] / total) ** 0.15
            )
            values["accent"] = _hex(accent)
        contrasting = [(n, c) for n, c in viable if _hex(c) != values.get("accent")] or viable
        if contrasting:
            _, ink = max(contrasting, key=lambda p: _distance(p[1], bg) * (p[0] / total) ** 0.1)
            values["ink"] = _hex(ink)
        return Observation(
            values,
            "",
            fingerprint(source.data),
            ("Palette estimate only. No OCR or text-overlap check for images.",),
        )

    def rewrite(self, source: Source, goals: dict) -> bytes:
        raise StyleError("Images are palette references only. Use an HTML, Office or chart target")
