"""Detect newly introduced sample text without including excerpts in the report."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence

from .model import Record, StyleError

MAX_VISIBLE = 350_000
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7a3\U00020000-\U0002fa1f]")
CONTACT = re.compile(r"(?i)(?:https?://[^\s<>\"']+|[\w.+-]{1,64}@[\w.-]{1,253}\.[a-z]{2,63})")
NUMBER = re.compile(r"(?<![a-zA-Z0-9_])[-+]?\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?(?:[ \t]*%)?")
BREAK = re.compile(r"[\r\n。！？!?]+|\.(?=\s|$)")


def compact(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def _windows(text: str, width: int):
    if width == 12 and not CJK.search(text):
        return
    for index in range(len(text) - width + 1):
        fragment = text[index : index + width]
        if width == 12 and len(CJK.findall(fragment)) < 6:
            continue
        yield index, fragment


def _overlaps(candidate: str, target: str, samples: Sequence[str]) -> list[Record]:
    """Count matching sliding windows, subtracting those already in the target."""
    results = [{"windows": 0, "longest": 0, "short_exact": False} for _ in samples]
    if not candidate or not samples or candidate == target:
        return results
    for width in (12, 36):
        possible = {fragment for _, fragment in _windows(candidate, width)}
        if target:
            possible.difference_update(fragment for _, fragment in _windows(target, width))
        if not possible:
            continue
        for sample, row in zip(samples, results, strict=True):
            if width == 12 and not CJK.search(sample):
                continue
            shared = possible.intersection(fragment for _, fragment in _windows(sample, width))
            if not shared:
                continue
            # Longest continuous coverage in the candidate; not an edit distance.
            previous = -2
            run = 0
            for i, fragment in _windows(candidate, width):
                if fragment in shared:
                    run = run + 1 if i == previous + 1 else width
                    previous = i
                    row["longest"] = max(row["longest"], run)
                    row["windows"] += 1
    for sample, row in zip(samples, results, strict=True):
        if 6 <= len(sample) < 36 and sample in candidate and sample not in target:
            row["short_exact"] = True
        if 6 <= len(candidate) < 36 and candidate in sample and candidate not in target:
            row["short_exact"] = True
    return results


def _numbers(text: str):
    normalized = unicodedata.normalize("NFKC", text).replace("−", "-")
    return Counter("".join(item.split()) for item in NUMBER.findall(normalized))


def _short_units(text: str):
    # A copied sentence or heading can be shorter than a general-purpose window.
    for part in BREAK.split(text):
        unit = compact(part)
        if 6 <= len(unit) < 36 and (len(unit) >= 18 or len(CJK.findall(unit)) >= 6):
            yield unit


def _contacts(text: str):
    if "@" not in text and "://" not in text:
        return []
    return [s.rstrip(".,。，；！") for s in CONTACT.findall(text)]


def review_text(
    candidate: str,
    samples: Sequence[str],
    target: str | None = None,
    required: Sequence[str] = (),
    forbidden: Sequence[str] = (),
    *,
    keep_numbers: bool = False,
) -> Record:
    """Inputs are visible text, code content or data extracted by a domain adapter."""
    if keep_numbers and target is None:
        raise StyleError("Number preservation requires the original target")
    if any(isinstance(s, str) for s in (samples, required, forbidden)):
        raise StyleError("Pass a sequence of strings for samples and literals")
    if any(not isinstance(x, str) or not x for x in (*required, *forbidden)):
        raise StyleError("Literal checks need non-empty strings")
    if samples and any(len(s) > MAX_VISIBLE for s in (candidate, target or "", *samples)):
        raise StyleError(
            f"Split large inputs before checking overlap ({MAX_VISIBLE} visible characters)"
        )
    missing = [i for i, x in enumerate(required, 1) if x not in candidate]
    found = [i for i, x in enumerate(forbidden, 1) if x in candidate]
    current, baseline = compact(candidate), compact(target or "")
    overlaps = _overlaps(current, baseline, [compact(x) for x in samples])
    new_units = set()
    if current != baseline and samples:
        new_units = set(_short_units(candidate)) - set(_short_units(target or ""))
    new_contacts = set(_contacts(candidate)) - set(_contacts(target or ""))
    reused_numbers: set[str] = set()
    after, before = _numbers(candidate), _numbers(target or "")
    numbers_equal = (after == before) if target is not None else None
    introduced = (after - before).keys()
    matches = []
    for i, (s, row) in enumerate(zip(samples, overlaps, strict=True), 1):
        contacts = len(new_contacts.intersection(_contacts(s)))
        reused_numbers.update(introduced & _numbers(s).keys())
        if new_units and not new_units.isdisjoint(_short_units(s)):
            row["short_exact"] = True
        if 1 < len(current) < 6 and current == compact(s) and current not in baseline:
            row["short_exact"] = True
        if row["windows"] or row["short_exact"] or contacts:
            matches.append({"reference": i, "contacts": contacts, **row})
    return {
        "overlap": "review" if matches else ("clear" if samples else "unchecked"),
        "compared": len(samples),
        "baseline_supplied": target is not None,
        "matches": matches,
        "missing_required": missing,
        "found_forbidden": found,
        "shared_new_numbers": len(reused_numbers),
        "numbers_equal": numbers_equal,
        "passed": not (matches or missing or found or (keep_numbers and not numbers_equal)),
    }
