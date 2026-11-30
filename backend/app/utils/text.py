"""Deterministic text matching used by the guard, eval validator and judge.

These checks are deliberately model-free: they are what lets the pipeline catch its own
LLM stages lying (quotes that don't exist, facts that aren't in the source, etc.)."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

STOPWORDS = set(
    """a an the and or but if of to in on at by for with from as is are was were be been being this that these
    those it its into than then there their they them he she his her we our you your i me my what which who whom
    whose when where why how all any each both few more most other some such no nor not only own same so too very
    can will just should would could may might must shall do does did done have has had having about above below
    over under again further once here per via also etc up out off down within without between through during
    before after while because until against among upon""".split()
)

_WORD = re.compile(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*")
_NUM = re.compile(r"(?<![a-z0-9])\d+(?:[.,]\d+)*(?![a-z0-9])", re.IGNORECASE)


def normalize(text: str) -> str:
    text = text.lower()
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = text.replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", text).strip()


def tokens(text: str) -> list[str]:
    return _WORD.findall(normalize(text))


def content_tokens(text: str) -> list[str]:
    return [t for t in tokens(text) if t not in STOPWORDS and len(t) > 1]


def numbers(text: str) -> set[str]:
    out = set()
    for n in _NUM.findall(text):
        n = n.replace(",", "")
        if n.endswith(".0"):
            n = n[:-2]
        out.add(n)
    return out


def _stem(t: str) -> str:
    for suf in ("ing", "ies", "es", "ed", "s"):
        if len(t) > 4 and t.endswith(suf):
            return t[: -len(suf)]
    return t


_MARKUP = re.compile(r"<[^>]{0,200}>|\[Section:[^\]]*\]|^\s*[\"'“”]+|[\"'“”]+\s*$")


def quote_in_text(quote: str, text: str, threshold: float = 0.82) -> bool:
    """True if `quote` appears (near-)verbatim in `text`. Robust to whitespace/punctuation drift.

    Small models often wrap quotes in the prompt's <excerpt ...> tags or surrounding quote marks; that
    markup is stripped before matching (it is not evidence)."""
    q = normalize(_MARKUP.sub(" ", quote))
    text = _MARKUP.sub(" ", text)
    t = normalize(text)
    if not q:
        return False
    if q in t:
        return True
    qs = " ".join(tokens(q))
    ts = " ".join(tokens(t))
    if qs and qs in ts:
        return True
    # sliding window fuzzy match
    qt, tt = tokens(q), tokens(t)
    if not qt or len(qt) > len(tt) + 5:
        return False
    w = len(qt)
    best = 0.0
    step = max(1, w // 4)
    for i in range(0, max(1, len(tt) - w + 1), step):
        window = " ".join(tt[i : i + w + 2])
        best = max(best, SequenceMatcher(None, qs, window).ratio())
        if best >= threshold:
            return True
    return best >= threshold


def fact_support(fact: str, text: str) -> float:
    """Fraction of a fact's key content that is present in `text` (0..1).

    Numbers are mandatory: if the fact contains a number that is absent from text, score is capped low."""
    ft = {_stem(t) for t in content_tokens(fact)}
    if not ft:
        return 1.0
    tt = {_stem(t) for t in content_tokens(text)}
    overlap = len(ft & tt) / len(ft)
    fnums = numbers(fact)
    if fnums:
        tnums = numbers(text)
        num_hit = len(fnums & tnums) / len(fnums)
        if num_hit == 0:
            return min(overlap, 0.3)
        return 0.5 * overlap + 0.5 * num_hit
    return overlap


def jaccard(a: str, b: str) -> float:
    sa, sb = set(content_tokens(a)), set(content_tokens(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def truncate(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


_HEADING_PATTERNS = re.compile(
    r"^(?:#{1,4}\s+.+"                                   # markdown
    r"|\d+(?:\.\d+)*\.?\s+[A-Z][^\n]{2,80}"              # 3.1 Carry Forward
    r"|[A-Z]\.\d+(?:\.\d+)*\s+[A-Z][^\n]{2,80}"          # A.1 Fixed Holidays
    r"|(?:Part|Section|Chapter|Annex|Appendix|Schedule)\s+[A-Z0-9]+\b[^\n]{0,80}"
    r"|[A-Z]{2,5}-\d{2,5}\s+[A-Z][^\n]{2,80}"            # SUP-101 Harbourline ...
    r"|[A-Z][A-Z0-9 &/,\-]{4,70})$"                      # ALL CAPS
)
_DATE_LINE = re.compile(r"^\d{1,2}\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{4}$", re.IGNORECASE)


def is_heading(line: str) -> bool:
    s = line.strip()
    if not (4 <= len(s) <= 90) or s.endswith((".", ",", ";")) or _DATE_LINE.match(s):
        return False
    return bool(_HEADING_PATTERNS.match(s))
