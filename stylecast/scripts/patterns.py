"""Small ordered sketches over a finite role vocabulary. Never store a source excerpt."""

from __future__ import annotations

from collections.abc import Iterable
from itertools import groupby, islice

LIMIT = 24
SEPARATOR = " > "
TRUNCATED = "more"


def role_path(roles: Iterable[str], *, collapse: bool = False) -> str:
    """Keep the opening roles in order, optionally grouping consecutive repeats."""
    stream = (name for name, _ in groupby(roles)) if collapse else iter(roles)
    tokens = list(islice(stream, LIMIT + 1))
    if len(tokens) > LIMIT:
        tokens[-1] = TRUNCATED
    return SEPARATOR.join(tokens)


def valid_path(value: object, choices: tuple[str, ...]) -> bool:
    if not isinstance(value, str) or len(value) > (LIMIT + 1) * 66:
        return False
    tokens = value.split(SEPARATOR)
    if len(tokens) == LIMIT + 1 and tokens[-1] == TRUNCATED:
        tokens.pop()
    return len(tokens) <= LIMIT and all(token in choices for token in tokens)


def edit_distance(left: str, right: str) -> float:
    """Minimum unit-cost edits divided by the longer path length."""
    if left == right:
        return 0.0
    a, b = left.split(SEPARATOR), right.split(SEPARATOR)
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(prev[j] + 1, row[-1] + 1, prev[j - 1] + int(x != y)))
        prev = row
    return prev[-1] / max(len(a), len(b))
