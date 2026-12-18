"""Adapter registry. Extensions are explicit Python objects, never imported from data."""

from __future__ import annotations

from pathlib import Path

from ..io import PathLike
from ..model import SLUG, Adapter, StyleError

_REGISTRY: dict[tuple[str, str], Adapter] = {}


def register(adapter: Adapter) -> None:
    key = (adapter.domain, adapter.format)
    if key in _REGISTRY:
        raise StyleError(f"Duplicate adapter {key}")
    if (
        not adapter.features
        or not adapter.extensions
        or not all(SLUG.fullmatch(s) for s in (*key, *adapter.features))
        or not all(s.startswith(".") and s.islower() for s in adapter.extensions)
    ):
        raise StyleError("Check domain, format, feature names and file extensions")
    _REGISTRY[key] = adapter


def available() -> list[Adapter]:
    return list(_REGISTRY.values())


def by_id(domain: str, format_name: str) -> Adapter:
    if not isinstance(domain, str) or not isinstance(format_name, str):
        raise StyleError("Missing adapter identity")
    try:
        return _REGISTRY[domain, format_name]
    except KeyError as exc:
        raise StyleError(f"Unknown adapter {domain}/{format_name}") from exc


def resolve(path: PathLike, domain: str | None = None) -> Adapter:
    filename = Path(path).name.lower()
    suffix = Path(path).suffix.lower()
    if domain is None:
        if filename.endswith((".vl.json", ".vega.json")):
            domain = "chart"
        elif filename.endswith((".slides.md", ".deck.md")):
            domain = "slides"
        elif filename.endswith((".workflow.md", ".workflow.json")):
            domain = "workflow"
        elif suffix in (".md", ".markdown"):
            domain = "document"
    matches = [
        a for a in available() if suffix in a.extensions and (not domain or a.domain == domain)
    ]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise StyleError(
            f"Ambiguous {suffix}. Choose --domain from " + ", ".join(a.domain for a in matches)
        )
    raise StyleError(
        f"Unsupported file type {suffix!r} for {domain or 'auto'}. Run 'domains' for formats"
    )


def load_builtin() -> None:
    from .chart import VegaLite
    from .code import PythonCode
    from .frontend import Frontend
    from .markdown import Markdown, SlideMarkdown
    from .powerpoint import PowerPoint
    from .ui import Web
    from .vector import VectorChart
    from .visual import Screenshot
    from .word import Word
    from .workflow import Checklist, Pipeline
    from .writing import Writing

    for adapter in (
        Writing(),
        Markdown(),
        Word(),
        SlideMarkdown(),
        PowerPoint(),
        PythonCode(),
        Frontend(),
        Web(),
        Screenshot(),
        VegaLite(),
        VectorChart(),
        Checklist(),
        Pipeline(),
    ):
        register(adapter)
