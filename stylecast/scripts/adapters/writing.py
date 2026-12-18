"""Bilingual cadence and voice. Only rearrange safe paragraph boundaries offline."""

from __future__ import annotations

import re
from statistics import mean, median, pstdev

from ..model import Adapter, Observation, Source, choice, metric, sequence
from ..patterns import role_path

LEXEME = re.compile(
    r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7a3]|[^\W_\u3400-\u9fff\u3040-\u30ff\uac00-\ud7a3]+"
)
URL = re.compile(r"https?://[^\s<>\"'。！？]+", re.I)
BOUNDARY = re.compile(r"""[。！？!?]+[”’」』"')）]*|(?<!\b[A-Za-z])\.+[”’"')\]]*(?=\s|$)""")
ADDRESSES = {
    "reader": re.compile(r"你[们]?|您|(?i:\b(?:you|your|yours)\b)"),
    "inclusive": re.compile(r"我们|咱们|(?i:\b(?:we|us|our)\b)"),
    "first_person": re.compile(r"(?<![你您自忘敌无真本超舍物])我(?!们)|(?i:\b(?:i|my|mine|me)\b)"),
}
STRUCTURED = re.compile(
    r"(?m)^(?:[ \t]|#{1,6}\s|[-*+>]\s|\d+[.)]\s|[*_~-]{3}|[|<]|" + r"\x60{3}" + r")"
)
PROTECTED_DOT = re.compile(
    r"(?i)(?:\b(?:mr|ms|mrs|dr|prof|sr|jr|st|vs|fig|figs|eq|eqs|sec|ch|no|vol|pp|ed|eds|al|"
    r"dept|est|approx|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec|e\.g|i\.e)|\b[A-Z]\.[A-Z])\.$"
)
TAIL_ABBREV = re.compile(r"(?i)\b(?:etc|inc|ltd|corp|co)\.$")


def lexemes(text: str) -> int:
    return len(LEXEME.findall(text))


def _url_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    for m in URL.finditer(text):
        trimmed = m[0].rstrip(".!?")
        if trimmed:
            spans.append((m.start(), m.start() + len(trimmed)))
    return spans


def _strip_urls(text: str) -> str:
    return URL.sub("", text)


def sentences(text: str) -> list[str]:
    result = []
    start = 0
    urls = _url_spans(text)
    for match in BOUNDARY.finditer(text):
        if any(u0 <= match.start() < u1 for u0, u1 in urls):
            continue
        end = match.end()
        tail = text[max(start, end - 14) : end]
        if PROTECTED_DOT.search(tail):
            continue
        if TAIL_ABBREV.search(tail):
            rest = text[end:].lstrip()
            if rest and not rest[0].isupper():
                continue
        if text[start:end].strip():
            result.append(text[start:end].strip())
        start = end
    if text[start:].strip():
        result.append(text[start:].strip())
    return result


def percent(n: int, total: int) -> int:
    return round(100 * n / max(total, 1))


def paragraph_list(text: str) -> list[str]:
    return [x.strip() for x in re.split(r"(?:\r?\n[ \t]*){2,}", text) if x.strip()]


def move(sentence: str) -> str:
    clean = _strip_urls(sentence)
    if re.search(r"[?？]", clean):
        return "question"
    if re.search(r"[!！]", clean):
        return "exclamation"
    if re.match(
        r"(?i)^(?:请(?!求|示|假|教|客|愿)|先(?!前|后|生|辈|进|锋|例|天|兆|决|驱|秦|烈|民|知|行)|"
        r"试试|让|别(?!人|处|的|名|称|样|致|扭|离|墅|具)|记得|"
        r"try\b|start\b|take\b|use\b|please\b|imagine\b)",
        clean,
    ):
        return "invitation"
    if re.search(r"\d", clean):
        return "quantified"
    return "statement"


CUES = (
    ("example", re.compile(r"(?i)^(?:例如|比如|举个例子|以.+?为例|for (?:example|instance)\b)")),
    ("condition", re.compile(r"(?i)^(?:如果|若|只要|要是|当|一旦|if\b|unless\b|when\b)")),
    ("contrast", re.compile(r"(?i)^(?:但|不过|然而|相反|可是|but\b|however\b|yet\b|instead\b)")),
    ("reason", re.compile(r"(?i)^(?:因为|由于|原因是|because\b|since\b)")),
    ("conclusion", re.compile(r"(?i)^(?:所以|因此|总之|可见|thus\b|so\b|therefore\b|in short\b)")),
    (
        "invitation",
        re.compile(
            r"(?i)^(?:把(?!握|持|守|控|戏|柄|脉|关)(?!.*(?:后.+了|已经|曾经))|"
            r"接着|再给|给.+?一点|不妨|你可以|试着|let's\b|remember\b)"
        ),
    ),
)


def discourse_role(sentence: str) -> str:
    basic = move(sentence)
    if basic in {"question", "invitation"}:
        return basic
    return next((k for k, pattern in CUES if pattern.search(sentence)), basic)


def join_sentences(parts: list[str]) -> str:
    out = []
    for part in parts:
        if out and not (
            re.search(r"[。！？][”’」』）]*$", out[-1]) and re.match(r"[\u3400-\u9fff“「]", part)
        ):
            out.append(" ")
        out.append(part)
    return "".join(out)


class Writing(Adapter):
    domain, format, extensions = "writing", "prose", (".txt", ".md", ".markdown")
    _moves = ("question", "exclamation", "invitation", "quantified", "statement")
    features = {
        "sentence_units": metric(
            "rhythm", "Median sentence length in words or CJK characters", 1, 20, high=10000
        ),
        "sentences_per_paragraph": metric(
            "rhythm", "Median sentences per paragraph", 1, 4, low=1, high=50, auto=True
        ),
        "voice": choice("tone", "Dominant pronoun perspective", 12, (*ADDRESSES, "impersonal")),
        "opening": choice("tone", "Opening move", 20, _moves),
        "question_pct": metric("tone", "Questions per 100 sentences", 30, 35),
        "length_variation": metric(
            "rhythm", "Sentence length coefficient of variation (%)", 40, 60, high=500
        ),
        "closing": choice("structure", "Closing move", 45, _moves),
        "short_pct": metric("rhythm", "Sentences of at most 8 units (%)", 50, 40),
        "exclamation_pct": metric("tone", "Exclamations per 100 sentences", 60, 25),
        "sentence_flow": sequence(
            "structure",
            "Sentence functions in order",
            55,
            (*_moves, "example", "condition", "contrast", "reason", "conclusion"),
        ),
        "sentence_rhythm": sequence(
            "rhythm",
            "Sentence lengths (short ≤8, medium 9–20, long ≥21)",
            65,
            ("short", "medium", "long"),
        ),
        "paragraphs": metric("structure", "Paragraph count", 80, 5, high=10000, low=1, auto=True),
    }

    def observe(self, source: Source) -> Observation:
        text = source.text
        paragraphs = paragraph_list(text)
        groups = [sentences(p) for p in paragraphs]
        units = [s for part in groups for s in part]
        if not units or not lexemes(text):
            return Observation({}, text, text)
        counts = {k: len(p.findall(text)) for k, p in ADDRESSES.items()}
        lengths = [lexemes(s) for s in units]
        values = {
            "sentence_units": min(10000, round(median(lengths))),
            "sentences_per_paragraph": min(50, max(1, round(median(map(len, groups))))),
            "voice": max(counts, key=counts.get) if any(counts.values()) else "impersonal",
            "opening": move(units[0]),
            "sentence_flow": role_path(discourse_role(s) for s in units),
            "sentence_rhythm": role_path(
                "short" if n <= 8 else "medium" if n <= 20 else "long" for n in lengths
            ),
            "closing": move(units[-1]),
            "question_pct": percent(
                sum("?" in _strip_urls(s) or "？" in _strip_urls(s) for s in units), len(units)
            ),
            "exclamation_pct": percent(
                sum("!" in _strip_urls(s) or "！" in _strip_urls(s) for s in units), len(units)
            ),
            "short_pct": percent(sum(n <= 8 for n in lengths), len(lengths)),
            "paragraphs": min(10000, len(paragraphs)),
        }
        if len(lengths) >= 2:
            values["length_variation"] = min(
                500, round(100 * pstdev(lengths) / max(1, mean(lengths)))
            )
        notes = ()
        if source.suffix != ".txt" or STRUCTURED.search(text):
            notes = ("Structured prose: paragraph reflow disabled. Use an agent for edits.",)
        elif len(lengths) < 3:
            notes = ("Very short sample. Treat voice and rhythm as weak evidence.",)
        return Observation(values, text, tuple(units), notes)

    def automatic_goals(self, rules):
        coupled = ("sentences_per_paragraph", "paragraphs")
        if any(rules.get(k, {}).get("action") == "keep" for k in coupled):
            return {}
        changed = super().automatic_goals(rules)
        if changed and "paragraphs" in rules:
            changed["paragraphs"] = rules["paragraphs"]["goal"]
        return changed

    def rewrite(self, source: Source, goals: dict) -> bytes:
        text = source.text
        if source.suffix != ".txt" or STRUCTURED.search(text) or not goals:
            return source.data
        parts = [s for p in paragraph_list(text) for s in sentences(p)]
        if not parts:
            return source.data
        count = goals.get("paragraphs")
        if count is None:
            count = max(1, round(len(parts) / goals["sentences_per_paragraph"]))
        count = min(int(count), len(parts))
        # Distribute complete sentences as evenly as possible. Keep a short
        # opening and closing when the middle can absorb the remainder.
        size, extra = divmod(len(parts), count)
        sizes = [size] * count
        for i in range(extra):
            sizes[(i + 1) % count] += 1
        newline = "\r\n" if "\r\n" in text else "\n"
        paras, start = [], 0
        for n in sizes:
            paras.append(join_sentences(parts[start : start + n]))
            start += n
        draft = (newline * 2).join(paras) + (newline if text.endswith("\n") else "")
        output = source.encode(draft)
        # Joining incomplete fragments can fuse sentences. Leave the input intact in that case.
        if self.observe(Source(output, source.suffix)).invariant != tuple(parts):
            return source.data
        return output
