"""Answerability audit: catches mislabeled "out-of-scope" test cases.

The eval generator invents refusal questions; a cheap embedding probe rejects the obvious ones, but a question
like "Can I take leave to travel abroad?" can slip through while the leave policy answers it (Leave Without Pay).
Grading the agent against such a label punishes a correct, grounded answer and sends the optimizer the wrong way.

The audit asks the JUDGE model (a different family from the generator) whether the excerpts alone answer the
question. It never sees an agent answer, so it cannot be swayed by one. A "yes"/"partly" verdict only counts when
its quote is found verbatim in the excerpts - an unverifiable claim of answerability is ignored.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from app.core.errors import LLMError, LLMUnavailable
from app.core.security import fence_untrusted
from app.schemas.evals import AnswerabilityLLM
from app.services.llm.base import LLMClient
from app.utils.prompts import render
from app.utils.text import quote_in_text, truncate

SYSTEM = "You are a strict, impartial test auditor. You never use outside knowledge. Reply with JSON only."


@dataclass
class AuditResult:
    answerable: bool          # True only when the verdict is yes/partly AND the quote verified
    verdict: str              # raw model verdict ("yes" / "partly" / "no" / "error")
    quote: str = ""
    source: str | None = None
    rationale: str = ""

    def as_dict(self) -> dict:
        return {"answerable": self.answerable, "verdict": self.verdict, "quote": self.quote,
                "source": self.source, "rationale": self.rationale}


def audit_answerability(llm: LLMClient, question: str, passages: Iterable[tuple[str, str]], *,
                        stage: str = "judge") -> AuditResult:
    """`passages` = (source, text) pairs. Returns answerable=True only with a verified verbatim quote."""
    passages = [(s, t) for s, t in passages if t and t.strip()]
    if not passages:
        return AuditResult(False, "no", rationale="nothing retrieved")
    excerpts = "\n".join(f'<excerpt source="{s}">{fence_untrusted(truncate(t, 900))}</excerpt>' for s, t in passages[:5])
    try:
        out = llm.structured(SYSTEM, render("answerability_audit", question=question, excerpts=excerpts),
                             AnswerabilityLLM, stage=stage, max_tokens=350, retries=1)
    except LLMUnavailable:
        raise
    except LLMError as e:
        return AuditResult(False, "error", rationale=f"audit failed: {e.message[:120]}")
    if out.answerable == "no" or not out.evidence_quote.strip():
        return AuditResult(False, out.answerable, rationale=out.rationale)
    src = next((s for s, t in passages if quote_in_text(out.evidence_quote, t)), None)
    if src is None:
        return AuditResult(False, out.answerable, quote=truncate(out.evidence_quote, 240),
                           rationale="claimed answerable but the quote is not in the excerpts (ignored)")
    return AuditResult(True, out.answerable, quote=truncate(out.evidence_quote, 240), source=src, rationale=out.rationale)
