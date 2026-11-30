"""Module 2 - Groundability guard.

For every requested capability and must-answer topic: retrieve evidence, ask the model for a verdict,
then VERIFY the verdict deterministically (quoted evidence must exist verbatim in the retrieved text,
retrieval scores must be plausible). Unsupported requirements are flagged and turned into refusals."""
from __future__ import annotations

from app.agents.context import FactoryContext
from app.agents.evidence import core_query, coverage, is_behavioural
from app.core.security import fence_untrusted
from app.schemas.requirements import (
    EvidenceSnippet,
    GroundabilityItem,
    GroundabilityReport,
    GroundabilityVerdictLLM,
    Requirements,
)
from app.utils.prompts import render
from app.utils.text import jaccard, quote_in_text, truncate

SYSTEM = "You are a strict evidence auditor. You never use outside knowledge. Reply with JSON only."

# Requirements that live tools satisfy without document evidence.
LIVE_TOOL_HINTS = {
    "weather_forecast": ("weather", "forecast", "temperature", "wind speed", "sea state"),
    "current_datetime": ("today's date", "current date", "current time", "what day is it"),
}
TOOL_NOTE = ("\nNote: the assistant will have a calculator, a CSV row-lookup and a date tool available. Tools can "
             "compute or look up rows but CANNOT supply facts (rates, rules, prices, policies) that are absent "
             "from the evidence.\n")

LOW_SCORE = 0.22


def check_groundability(ctx: FactoryContext, req: Requirements) -> GroundabilityReport:
    index = ctx.probe_index()
    items: list[GroundabilityItem] = []
    targets: list[tuple[str, str]] = []
    for c in req.requested_capabilities:
        if not any(_same_requirement(c, t) for t, _ in targets):
            targets.append((c, "capability"))
    for t in req.must_answer_topics:
        if not any(_same_requirement(t, c) for c, _ in targets):
            targets.append((t, "topic"))

    for requirement, kind in targets[:16]:
        tool = _live_tool_for(requirement)
        if tool:
            items.append(GroundabilityItem(requirement=requirement, kind=kind, status="supported",
                                           rationale=f"Satisfied by the live '{tool}' tool rather than documents.",
                                           satisfied_by_tool=tool))
            continue
        if is_behavioural(requirement):
            items.append(GroundabilityItem(
                requirement=requirement, kind=kind, status="supported",
                rationale="Behavioural requirement (answer style / citations), not a knowledge requirement. Enforced by the "
                          "generated prompt and the output contract; citations are validated against retrieved chunks at runtime.",
                satisfied_by_tool="output_contract"))
            continue
        query = core_query(requirement)
        hits = index.search(query, top_k=4, alpha=0.6)
        evidence_text = "\n".join(
            f'<excerpt id="{h.chunk.chunk_id}" source="{h.chunk.source}">{fence_untrusted(truncate(h.chunk.text, 600))}</excerpt>'
            for h in hits) or "(no excerpts found)"
        verdict = ctx.llm.structured(
            SYSTEM,
            render("groundability_check", requirement=requirement, evidence=evidence_text, tool_note=TOOL_NOTE),
            GroundabilityVerdictLLM, stage="groundability", max_tokens=400,
        )
        item = _verify(requirement, kind, verdict, hits)
        if item.status == "unsupported":
            cov = coverage(index, requirement)
            if cov.strong:  # the model said "unsupported" but the corpus plainly contains the topic
                item.status = "partial"
                item.status_overridden = (f"model said unsupported, but every core term of '{query}' appears in "
                                          f"{cov.source} (similarity {cov.dense:.2f}); downgraded to partial for review")
        items.append(item)
        ctx.log_event("groundability", f"{requirement!r}: {item.status}")

    sup = sum(i.status == "supported" for i in items)
    par = sum(i.status == "partial" for i in items)
    uns = sum(i.status == "unsupported" for i in items)
    injections = {d.filename: d.injection_flags for d in ctx.docs if d.injection_flags}
    caps = [i for i in items if i.kind == "capability"]
    blocking = bool(caps) and all(i.status == "unsupported" for i in caps)
    summary = (f"{sup} supported, {par} partially supported, {uns} unsupported of {len(items)} requirements checked."
               + (" BLOCKING: none of the requested capabilities are supported by the documents." if blocking else "")
               + (f" Possible prompt-injection text found in {len(injections)} document(s); it is treated as data only."
                  if injections else ""))
    return GroundabilityReport(items=items, supported=sup, partial=par, unsupported=uns,
                               injection_warnings=injections, blocking=blocking, summary=summary)


def _same_requirement(a: str, b: str) -> bool:
    """'leave policies' and 'answer employee questions about leave policies' are one requirement: once filler is
    stripped, one's content terms are a subset of the other's. Two style requirements ('cite source documents' /
    'source citations') are also one. Checking both separately just doubles the noise in the report."""
    if jaccard(a, b) >= 0.5:
        return True
    if is_behavioural(a) and is_behavioural(b):
        return True
    ka, kb = set(core_query(a).split()), set(core_query(b).split())
    return bool(ka and kb) and (ka <= kb or kb <= ka)


def _live_tool_for(requirement: str) -> str | None:
    r = requirement.lower()
    for tool, keys in LIVE_TOOL_HINTS.items():
        if any(k in r for k in keys):
            return tool
    return None


def _verify(requirement: str, kind: str, v: GroundabilityVerdictLLM, hits) -> GroundabilityItem:
    evidence: list[EvidenceSnippet] = []
    verified = unverified = 0
    rejected: list[str] = []
    for q in v.evidence_quotes[:3]:
        match = next((h for h in hits if quote_in_text(q, h.chunk.text)), None)
        if match:
            verified += 1
            evidence.append(EvidenceSnippet(source=match.chunk.source, chunk_id=match.chunk.chunk_id,
                                            quote=truncate(q, 300), score=round(match.score, 3)))
        else:
            unverified += 1
            rejected.append(truncate(q, 300))
    best = max((h.score for h in hits), default=0.0)
    status, override = v.status, None
    if v.status == "supported" and verified == 0:
        if best < LOW_SCORE:
            status, override = "unsupported", f"model claimed support but no quote verified and best retrieval score {best:.2f} is low"
        else:
            status, override = "partial", "model claimed support but none of its quotes exist in the documents"
    elif v.status == "partial" and verified == 0 and best < LOW_SCORE:
        status, override = "unsupported", f"no verifiable evidence; best retrieval score {best:.2f}"
    if not evidence and status != "unsupported":
        # attach top retrieved chunk as context for reviewers (marked by score, not as a verified quote)
        top = hits[0] if hits else None
        if top:
            evidence.append(EvidenceSnippet(source=top.chunk.source, chunk_id=top.chunk.chunk_id,
                                            quote=truncate(top.chunk.text, 240), score=round(top.score, 3)))
    if status == "supported":
        rec = v.recommendation or ""
    elif status == "partial" and verified:
        # the topic IS in the documents; only some aspects are missing - "add documents covering this" would be false
        rec = v.recommendation or ("The documents cover this topic in part; questions about aspects they do not "
                                   "cover will be refused. Add documents if full coverage is needed.")
    else:
        rec = v.recommendation or "Add documents covering this, or keep it out of scope so the agent refuses it."
    return GroundabilityItem(requirement=requirement, kind=kind, status=status, rationale=v.rationale,
                             evidence=evidence, verified_quotes=verified, unverified_quotes=unverified, rejected_quotes=rejected,
                             recommendation=rec, status_overridden=override)


def apply_to_requirements(req: Requirements, report: GroundabilityReport) -> Requirements:
    """Unsupported requirements are recorded and become must-refuse topics (never silently dropped)."""
    req.unsupported_requirements = [i.requirement for i in report.items if i.status == "unsupported"]
    req.partially_supported_requirements = [i.requirement for i in report.items if i.status == "partial"]
    refuse = list(req.must_refuse_topics)
    for u in req.unsupported_requirements:
        if all(jaccard(u, r) < 0.6 for r in refuse):
            refuse.append(f"{u} (not supported by the provided documents)")
    req.must_refuse_topics = refuse
    # A must-answer topic merged into an unsupported capability ('Income tax (TDS) on monthly salary' vs
    # 'calculate income tax (TDS) on monthly salary') was never checked on its own - it is unsupported too.
    dropped = [t for t in req.must_answer_topics
               if any(t == u or _same_requirement(t, u) for u in req.unsupported_requirements)]
    req.must_answer_topics = [t for t in req.must_answer_topics if t not in dropped]
    if dropped:
        req.assumptions.append("Removed from must-answer topics (not supported by the documents): " + "; ".join(dropped))
    return req
