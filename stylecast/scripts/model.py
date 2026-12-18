"""Small, closed vocabulary for measurable form. No free-text reference features."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from statistics import median
from typing import Any

from .patterns import TRUNCATED, edit_distance, valid_path

Value = int | float | str
Record = dict[str, Any]
SLUG = re.compile(r"[a-z][a-z0-9_]{0,62}")
HEX = re.compile(r"#[0-9a-f]{6}")
PRESETS = {"off": 0, "hint": 20, "balanced": 55, "close": 80, "strict": 100}


class StyleError(ValueError):
    """An actionable problem with a request or artifact."""


def strength(value: int | str) -> int:
    if isinstance(value, str):
        if value in PRESETS:
            return PRESETS[value]
        if re.fullmatch(r"[0-9]{1,3}", value):
            value = int(value)
    if type(value) is not int or not 0 <= value <= 100:
        raise StyleError("Strength must be 0..100 or one of " + ", ".join(PRESETS))
    return value


def channels(color: str) -> tuple[int, ...]:
    return tuple(int(color[i : i + 2], 16) for i in (1, 3, 5))


def blend(left: str, right: str, amount: float) -> str:
    pairs = zip(channels(left), channels(right), strict=True)
    return "#" + "".join(f"{round(a + amount * (b - a)):02x}" for a, b in pairs)


def finite(value: Any) -> bool:
    return type(value) in (int, float) and abs(value) <= 1e12 and math.isfinite(value)


@dataclass(frozen=True)
class Feature:
    """A typed signal. 'start' is the first active strength, in percent.

    A number's scale is a meaningful full-error distance for the scorer.
    A categorical value may only come from the adapter-defined vocabulary.
    """

    axis: str
    label: str
    start: int
    kind: str
    auto: bool = False
    choices: tuple[str, ...] = ()
    low: float = 0
    high: float = 100
    step: float = 1
    scale: float = 10

    def __post_init__(self):
        if not SLUG.fullmatch(self.axis) or not self.label or not 1 <= self.start <= 100:
            raise StyleError("Invalid feature description")
        if self.kind not in {"choice", "number", "color", "sequence"}:
            raise StyleError("Unknown feature kind")
        if self.kind == "choice" and not self.choices:
            raise StyleError("An enum needs at least one allowed choice")
        if self.kind == "sequence" and (
            self.auto
            or not self.choices
            or TRUNCATED in self.choices
            or any(not isinstance(x, str) or not SLUG.fullmatch(x) for x in self.choices)
        ):
            raise StyleError("Sequences need predefined role names and manual review")
        if self.kind == "number" and (
            not all(finite(x) for x in (self.low, self.high, self.scale, self.step))
            or self.low >= self.high
            or self.scale <= 0
            or self.step <= 0
        ):
            raise StyleError("Invalid number bounds")

    def quantize(self, x: float) -> float | int:
        bounded = min(self.high, max(self.low, x))
        n = round(round(bounded / self.step) * self.step, 6)
        n = min(self.high, max(self.low, n))
        return int(n) if float(n).is_integer() else n

    def validate(self, x: Any) -> None:
        if self.kind == "choice":
            ok = isinstance(x, str) and x in self.choices
        elif self.kind == "sequence":
            ok = valid_path(x, self.choices)
        elif self.kind == "color":
            ok = isinstance(x, str) and HEX.fullmatch(x)
        else:
            ok = finite(x) and self.low <= x <= self.high and self.quantize(x) == x
        if not ok:
            raise StyleError(f"Invalid or out-of-range value for {self.label}")

    def distance(self, x: Value, y: Value) -> float:
        if self.kind == "choice":
            return float(x != y)
        if self.kind == "sequence":
            return edit_distance(x, y)
        if self.kind == "color":
            return max(abs(a - b) for a, b in zip(channels(x), channels(y), strict=True))
        return abs(x - y)

    @property
    def span(self) -> float:
        return {"choice": 1, "sequence": 1, "color": 128, "number": self.scale}[self.kind]

    def aggregate(self, values: list[Value]) -> Record:
        if self.kind == "number":
            center = self.quantize(median(values))
        elif self.kind == "sequence":
            # Pick the observed sequence nearest the group. Preserve input order on ties.
            center = min(
                dict.fromkeys(values),
                key=lambda v: math.fsum(self.distance(v, other) for other in values),
            )
        else:
            # Pick an observed token even for colors. First source wins a tie.
            center = Counter(values).most_common(1)[0][0]
        divergence = sum(min(1, self.distance(center, x) / self.span) for x in values)
        return {
            "value": center,
            "seen": len(values),
            "agreement": round(1 - divergence / len(values), 4),
        }

    def goal(self, ref: Value, base: Value | None, level: int) -> Value:
        if base is None or self.kind in {"choice", "sequence"} or level == 100:
            return ref
        # Activation and interpolation are separate. A late-activating rule at
        # 80 still means 80 percent of the distance from draft to reference.
        fraction = level / 100
        if self.kind == "color":
            return blend(base, ref, fraction)
        return self.quantize(base + fraction * (ref - base))

    def tolerance(self, level: int) -> float:
        if self.kind == "choice" or level == 100:
            return 0
        raw = round(self.span * (1 - level / 100) * 0.4, 4)
        return max(raw, min(1, self.step)) if self.kind == "number" else raw


def metric(
    axis: str,
    label: str,
    start: int,
    scale: float,
    *,
    low: float = 0,
    high: float = 100,
    step: float = 1,
    auto: bool = False,
) -> Feature:
    return Feature(axis, label, start, "number", auto, low=low, high=high, step=step, scale=scale)


def choice(
    axis: str, label: str, start: int, values: tuple[str, ...], *, auto: bool = False
) -> Feature:
    return Feature(axis, label, start, "choice", auto, choices=values)


def sequence(axis: str, label: str, start: int, roles: tuple[str, ...]) -> Feature:
    """An observed order of abstract roles for an agent to reproduce when appropriate."""
    return Feature(axis, label, start, "sequence", choices=roles)


def color(label: str, start: int = 1, *, auto: bool = True) -> Feature:
    return Feature("palette", label, start, "color", auto)


@dataclass(frozen=True)
class Source:
    data: bytes
    suffix: str

    @property
    def text(self) -> str:
        try:
            text = self.data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise StyleError("Text inputs must be UTF-8") from exc
        if "\x00" in text:
            raise StyleError("Refusing binary data in a text artifact")
        return text

    def encode(self, text: str) -> bytes:
        encoding = "utf-8-sig" if self.data.startswith(b"\xef\xbb\xbf") else "utf-8"
        return text.encode(encoding)


@dataclass
class Observation:
    values: dict[str, Value]
    visible: str
    invariant: Any
    notes: tuple[str, ...] = ()


class Adapter:
    """Implement observe(), and optionally rewrite(), for a new domain/format."""

    domain: str
    format: str
    extensions: tuple[str, ...]
    features: dict[str, Feature]

    def observe(self, source: Source) -> Observation:
        raise NotImplementedError

    def automatic_goals(self, rules: Record) -> dict[str, Value]:
        return {k: r["goal"] for k, r in rules.items() if r["auto"] and r["base"] != r["goal"]}

    def rewrite(self, source: Source, goals: dict[str, Value]) -> bytes:
        return source.data

    def inspect(self, source: Source) -> Observation:
        try:
            obs = self.observe(source)
        except StyleError:
            raise
        except (ValueError, SyntaxError, RecursionError, OverflowError) as exc:
            raise StyleError(f"Invalid {self.format} input ({type(exc).__name__})") from exc
        for name, value in obs.values.items():
            if name not in self.features:
                raise StyleError(f"Adapter returned an undeclared feature {name!r}")
            self.features[name].validate(value)
        return obs
