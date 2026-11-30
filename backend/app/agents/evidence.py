"""Deterministic evidence probes shared by the interviewer and the groundability guard.

Small models confidently claim things about documents ("the documents don't cover X") that are false.
These helpers check such claims against the actual corpus with retrieval + token coverage."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.retrieval.index import HybridIndex
from app.utils.text import _stem, content_tokens

# Words that describe *how* an assistant should behave or that pad a capability phrase;
# they carry no information about which document content is needed.
FILLER = set("""provide provides providing clear clearly answer answers answering answered question questions query queries
help helps helping assist assists assistant user users employee's give gives explain explains explaining able ability
information info details detail regarding related relevant identify identifies identifying understand understanding
response responses reply replies answer answers output outputs
check checks checking search searches searching find finds look lookup support supports respond responds staff
specific general various company many much get gets got does tell know need want like stated mentioned specified provided covered
available unclear missing exact exactly policy policies rule rules procedure current worked currently
our we you""".split())
BEHAVIOURAL = set("""cite cites citing citation citations source sources document documents reference references refer clear
clearly concise concisely accurate accurately polite politely friendly professional professionally simple simply
language plain tone format formatted brief briefly""".split())


def core_query(requirement: str) -> str:
    """Strip filler so retrieval targets the content words: 'provide clear answers about employee benefits' -> 'employee benefits'."""
    toks = [t for t in content_tokens(requirement) if t not in FILLER]
    return " ".join(toks) or requirement


def is_behavioural(requirement: str) -> bool:
    """True for requirements about answer style/citations rather than knowledge ('cite the source documents')."""
    toks = [t for t in content_tokens(requirement) if t not in FILLER]
    return bool(toks) and all(t in BEHAVIOURAL for t in toks)


def _key(token: str) -> str:
    """Crude stemming for coverage checks: 'entitlement'/'entitled' -> 'entitl'."""
    return _stem(token)[:6]


@dataclass
class Coverage:
    source: str | None
    dense: float
    token_coverage: float
    snippet: str

    @property
    def strong(self) -> bool:
        # MiniLM: in-domain questions score ~0.45+, unrelated ones ~0.2; the term-coverage path covers TF-IDF mode
        # all core terms in one chunk + modest similarity also counts (small corpora have diluted, whole-doc chunks)
        return (self.dense >= 0.42 or (self.dense >= 0.3 and self.token_coverage >= 0.75)
                or (self.dense >= 0.2 and self.token_coverage >= 1.0))


def coverage(index: HybridIndex, text: str, top_k: int = 4) -> Coverage:
    """How well the corpus covers `text`: best dense score and best per-chunk token coverage of its core terms."""
    q = core_query(text)
    terms = {_key(t) for t in q.split()}
    hits = index.search(q, top_k=top_k, alpha=0.6, pool=top_k)
    if not hits:
        return Coverage(None, 0.0, 0.0, "")
    scored = []
    for h in hits:
        ctoks = {_key(t) for t in content_tokens(h.chunk.text)}
        scored.append((len(terms & ctoks) / len(terms) if terms else 0.0, h))
    best_cov, best_hit = max(scored, key=lambda x: (x[0], x[1].dense))
    return Coverage(best_hit.chunk.source, max(h.dense for h in hits), best_cov, best_hit.chunk.text[:200])


_PREFERENCE = re.compile(r"\b(should|would you|do you want|prefer|preference|is it ok|may the assistant|allowed to|"
                         r"want the assistant|how formal|which language|who will)\b", re.IGNORECASE)


def asks_for_document_fact(index: HybridIndex, question: str) -> bool:
    """A clarifying question is useless if it asks for content that is already in the documents."""
    if _PREFERENCE.search(question):
        return False
    return coverage(index, question).strong
