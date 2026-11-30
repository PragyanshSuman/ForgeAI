"""Module 1 - Intake interviewer: brief + documents -> clarifying questions -> requirements."""
from __future__ import annotations

import re

from app.agents.context import FactoryContext
from app.agents.evidence import asks_for_document_fact, coverage
from app.core.jsonutil import dumps
from app.schemas.requirements import (
    Clarification,
    ClarifyingQuestion,
    DocumentCoverage,
    IntakeAnalysis,
    Requirements,
    RequirementsDraft,
)
from app.utils.prompts import render
from app.utils.text import _stem, content_tokens, jaccard, truncate

SYSTEM = ("You are ForgeAI's requirements analyst. You are precise, never invent facts about the documents, "
          "and you reply with JSON only.")


def analyze_brief(ctx: FactoryContext) -> IntakeAnalysis:
    max_q = ctx.settings.max_clarifying_questions
    prompt = render("intake_analysis", brief=ctx.brief, documents=ctx.documents_digest(), max_questions=max_q)
    analysis = ctx.llm.structured(SYSTEM, prompt, IntakeAnalysis, stage="intake", max_tokens=1400)
    index = ctx.probe_index()
    kept = []
    for q in _dedupe_questions(analysis.questions, ctx.brief):
        if asks_for_document_fact(index, q.question):
            ctx.log_event("requirements", f"dropped clarifying question (answerable from the documents): {q.question!r}")
            continue
        kept.append(q)
    analysis.questions = kept[:max_q]
    # "missing information" claims are checked against the corpus; false claims are discarded
    analysis.missing_information = [m for m in analysis.missing_information if not coverage(index, m).strong]
    if not analysis.requested_capabilities:
        analysis.requested_capabilities = [truncate(ctx.brief, 160)]
    return analysis


_META = re.compile(r"(?<![a-z])(?:assistant|response|responses|format|length|words|style|tone)(?![a-z])", re.IGNORECASE)
_QWORD = re.compile(r"^(?:what|how|should|can|could|is|are|does|do|will|would|which|who|when|where|why)(?![a-z])", re.IGNORECASE)


def _is_question_or_meta(topic: str) -> bool:
    t = topic.strip()
    return t.endswith("?") or bool(_QWORD.match(t)) or bool(_META.search(t))


# Words that frame a refusal topic without naming its subject ("requests for X guidance", "questions about X").
_REFUSAL_FRAMING = set("""request requests question questions query queries guidance help information info content
details detail any about beyond outside supplied provided document documents covered not scope specific related
regarding policy policies topic topics matter matters""".split())
# "non-HR questions", "anything outside the documents": negated scope statements, never contradictions.
_NEGATED = re.compile(r"\b(?:non|not|unrelated|outside|beyond|other than|except|uncovered)\b", re.IGNORECASE)


def _subject_keys(text: str) -> set[str]:
    return {_stem(t)[:6] for t in content_tokens(text) if t not in _REFUSAL_FRAMING}


def contradicts_scope(topic: str, positive: list[str]) -> str | None:
    """The positive (in-scope) topic that a must-refuse topic contradicts, if any.

    'approval limit guidance' vs supported 'approval limits' -> contradiction. Advice categories ('medical advice')
    are standard refusals and never treated as contradictions, even when a document mentions the word."""
    if "advice" in topic.lower() or _NEGATED.search(topic):
        return None
    keys = _subject_keys(topic)
    if not keys:
        return None
    for p in positive:
        if keys <= {_stem(t)[:6] for t in content_tokens(p)}:
            return p
    return None


def validate_refusals(ctx: FactoryContext, req: Requirements) -> Requirements:
    """A must-refuse topic is a model error unless the requester asked for it when (a) the documents clearly cover
    it, or (b) it contradicts a supported / must-answer topic or a capability the brief asked for. Unattended
    default answers are assumptions, so they never count as the requester asking."""
    index = ctx.probe_index()
    requester_text = " ".join(c.answer.lower() for c in req.clarifications if c.answered_by == "requester")
    positive = req.must_answer_topics + req.supported_topics + req.requested_capabilities
    keep = []
    for topic in req.must_refuse_topics:
        if _is_question_or_meta(topic):
            req.assumptions.append(f"'{topic}' is a question/style preference, not a refusal topic; not used as one.")
            continue
        asked = any(t in requester_text for t in topic.lower().split() if len(t) > 4)
        clash = None if asked else contradicts_scope(topic, positive)
        if clash:
            req.assumptions.append(f"Removed '{topic}' from must-refuse topics: it contradicts the in-scope topic "
                                   f"'{clash}' and the requester did not ask to exclude it.")
            ctx.log_event("requirements", f"must-refuse topic {topic!r} contradicts in-scope {clash!r}; removed")
            continue
        cov = coverage(index, topic)
        if cov.strong and not asked:
            req.assumptions.append(f"Removed '{topic}' from must-refuse topics: the documents cover it ({cov.source}).")
            ctx.log_event("requirements", f"must-refuse topic {topic!r} is covered by {cov.source}; removed")
            continue
        keep.append(topic)
    defaults = ["Questions unrelated to the provided documents",
                "Personal legal, medical, financial or tax advice",
                "Information about specific individuals not stated in the documents"]
    for d in defaults:
        if all(jaccard(d, k) < 0.4 for k in keep):
            keep.append(d)
    req.must_refuse_topics = keep
    return req


def _dedupe_questions(qs: list[ClarifyingQuestion], brief: str) -> list[ClarifyingQuestion]:
    """Drop empty, near-duplicate, or brief-parroting questions (small models do all three)."""
    kept: list[ClarifyingQuestion] = []
    for q in qs:
        text = q.question.strip()
        if len(text) < 12 or not text.endswith("?") and len(text.split()) < 4:
            continue
        if any(jaccard(text, k.question) > 0.6 for k in kept):
            continue
        kept.append(q)
    return kept


def default_clarifications(analysis: IntakeAnalysis) -> list[Clarification]:
    """Unattended mode: accept the interviewer's own suggested defaults, clearly labelled as such."""
    return [Clarification(question=q.question, why=q.why,
                          answer=q.suggested_answer or "No preference - use best judgement within the documents.",
                          answered_by="default") for q in analysis.questions]


def build_requirements(ctx: FactoryContext, analysis: IntakeAnalysis, clarifications: list[Clarification]) -> Requirements:
    clar_text = "\n".join(f"Q: {c.question}\nA: {c.answer} ({c.answered_by})" for c in clarifications) or "(none asked)"
    prompt = render(
        "requirements_synthesis",
        brief=ctx.brief,
        analysis=dumps(analysis.model_dump(exclude={"questions"})),
        clarifications=clar_text,
        documents=ctx.documents_digest(700),
    )
    draft = ctx.llm.structured(SYSTEM, prompt, RequirementsDraft, stage="requirements", max_tokens=1600)
    coverage = [
        DocumentCoverage(
            document=s.filename,
            doc_type=s.doc_type,
            summary=_doc_summary(s),
            topics=s.headings[:12] if s.headings else (s.columns or [])[:12],
        )
        for s in ctx.summaries
    ]
    req = Requirements(
        agent_name=draft.agent_name or analysis.agent_name,
        purpose=draft.purpose or analysis.purpose,
        brief=ctx.brief,
        scope=draft.scope,
        target_audience=draft.target_audience or analysis.audience,
        tone=draft.tone or analysis.tone,
        requested_capabilities=analysis.requested_capabilities,
        supported_topics=draft.supported_topics,
        must_answer_topics=draft.must_answer_topics or draft.supported_topics[:5],
        must_refuse_topics=draft.must_refuse_topics,
        document_coverage=coverage,
        clarifications=clarifications,
        assumptions=draft.assumptions,
        acceptance_criteria=draft.acceptance_criteria or [
            "Every factual answer cites at least one source document.",
            "Questions outside the documents are refused without guessing.",
        ],
    )
    return validate_refusals(ctx, req)


def _doc_summary(s) -> str:
    if s.doc_type == "csv":
        return f"Table with {s.rows} rows; columns: {', '.join(s.columns or [])}"
    first = " ".join(s.preview.split())[:220]
    return first + ("…" if len(s.preview) > 220 else "")
