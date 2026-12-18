"""Public StyleCast API. Paths can be strings or pathlib.Path objects."""

from .scripts.adapters import available, load_builtin, register
from .scripts.engine import apply, brief, check, compose, learn, plan, rank, transfer, validate_plan
from .scripts.guard import review_text
from .scripts.model import (
    Adapter,
    Feature,
    Observation,
    Source,
    StyleError,
    choice,
    color,
    metric,
    sequence,
)
from .scripts.patterns import role_path

__version__ = "0.1.0"
load_builtin()

__all__ = [
    "Adapter",
    "Feature",
    "Observation",
    "Source",
    "StyleError",
    "apply",
    "available",
    "brief",
    "check",
    "choice",
    "color",
    "compose",
    "learn",
    "metric",
    "plan",
    "rank",
    "register",
    "review_text",
    "role_path",
    "sequence",
    "transfer",
    "validate_plan",
]
