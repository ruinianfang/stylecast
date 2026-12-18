"""A standalone extension. Run 'python examples/extension/subtitles.py --help'."""

from __future__ import annotations

import re
import sys
import textwrap
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import stylecast as sw  # noqa: E402
from stylecast.scripts.cli import main  # noqa: E402

TIME = re.compile(r"\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3}")


def parse(text):
    """Limit this example to plain, space-separated SRT captions."""
    for section in re.split(r"\r?\n\r?\n+", text.strip()):
        rows = section.splitlines()
        if (
            len(rows) < 3
            or not rows[0].isdigit()
            or not TIME.fullmatch(rows[1])
            or any(any(x in line for x in ("<", ">", "{", "}")) for line in rows[2:])
        ):
            raise sw.StyleError("Expected plain SRT with a numeric cue and a timestamp range")
        yield rows[0], rows[1], rows[2:]


class Subtitles(sw.Adapter):
    domain = "subtitles"
    format = "srt"
    extensions = (".srt",)
    features = {
        "width": sw.metric(
            "layout", "Median longest line per cue", 1, 24, low=1, high=2000, auto=True
        ),
        "lines": sw.metric("density", "Median lines per cue", 60, 3, low=1, high=100),
    }

    def observe(self, source):
        cues = list(parse(source.text))
        values = {
            "width": round(median(max(map(len, rows)) for _, _, rows in cues)),
            "lines": round(median(len(rows) for _, _, rows in cues)),
        }
        visible = "\n".join(" ".join(rows) for _, _, rows in cues)
        identity = tuple((index, time, tuple(" ".join(rows).split())) for index, time, rows in cues)
        return sw.Observation(values, visible, identity)

    def rewrite(self, source, goals):
        if "width" not in goals:
            return source.data
        eol = "\r\n" if "\r\n" in source.text else "\n"
        cues = []
        for index, time, rows in parse(source.text):
            lines = textwrap.wrap(
                " ".join(rows), width=goals["width"], break_long_words=False, break_on_hyphens=False
            )
            cues.append(eol.join([index, time, *lines]))
        return source.encode((eol * 2).join(cues) + eol)


if __name__ == "__main__":
    sw.register(Subtitles())
    raise SystemExit(main())
