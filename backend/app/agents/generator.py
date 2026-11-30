"""Module 3 - Agent generator: requirements + documents -> declarative AgentDefinition."""
from __future__ import annotations

import json

from app.agents import templates
from app.agents.context import FactoryContext
from app.agents.tool_selector import select_tools
from app.schemas.agent import (
    AgentDefinition,
    AgentDraftLLM,
    ChunkingConfig,
    RetrievalConfig,
)
from app.schemas.requirements import GroundabilityReport, Requirements
from app.tools.registry import REGISTRY
from app.utils.prompts import render

SYSTEM = "You are a senior prompt engineer who writes precise, grounded system prompts. Reply with JSON only."


def choose_retrieval(ctx: FactoryContext) -> tuple[ChunkingConfig, RetrievalConfig]:
    """Heuristic starting point from corpus statistics; the optimizer tunes it later."""
    prose = [d for d in ctx.docs if d.doc_type != "csv"]
    has_csv = any(d.doc_type == "csv" for d in ctx.docs)
    avg = sum(d.chars for d in prose) / len(prose) if prose else 0
    chunk_size = 700 if avg < 6000 else 900 if avg < 40000 else 1200
    chunking = ChunkingConfig(strategy="csv_rows" if has_csv and not prose else "recursive",
                              chunk_size=chunk_size, chunk_overlap=chunk_size // 6, csv_rows_per_chunk=1)
    retrieval = RetrievalConfig(top_k=6 if has_csv else 5, min_score=0.12,
                                hybrid_alpha=0.55 if has_csv else 0.7, query_expansion=False,
                                max_context_chars=6000)
    return chunking, retrieval


def generate_agent(ctx: FactoryContext, req: Requirements, ground: GroundabilityReport) -> AgentDefinition:
    req_view = req.model_dump(include={"agent_name", "purpose", "scope", "target_audience", "tone", "supported_topics",
                                       "must_answer_topics", "must_refuse_topics", "assumptions"})
    ground_view = {
        "supported": [i.requirement for i in ground.items if i.status == "supported"],
        "partial": [i.requirement for i in ground.items if i.status == "partial"],
        "unsupported": [i.requirement for i in ground.items if i.status == "unsupported"],
    }
    draft = ctx.llm.structured(
        SYSTEM, render("agent_generation", requirements=json.dumps(req_view, indent=1),
                       groundability=json.dumps(ground_view, indent=1)),
        AgentDraftLLM, stage="agent_generation", max_tokens=1800)

    tools, rejected = select_tools(ctx, req)
    chunking, retrieval = choose_retrieval(ctx)
    scope = draft.scope
    if ground_view["unsupported"] and not all(u.lower()[:25] in scope.lower() for u in ground_view["unsupported"]):
        scope += "\nOut of scope because the documents do not support it: " + "; ".join(ground_view["unsupported"]) + "."
    refusal = draft.refusal_policy
    if req.must_refuse_topics:
        refusal += "\nAlways refuse: " + "; ".join(req.must_refuse_topics) + "."
    tool_lines = [f"{t.name}: {REGISTRY[t.name].when_to_use}" for t in tools]
    limitations = list(dict.fromkeys(draft.limitations + [f"Cannot answer: {u}" for u in ground_view["unsupported"]]))

    definition = AgentDefinition(
        agent_id=ctx.run_id,
        version=0,
        name=req.agent_name,
        description=draft.description,
        target_audience=req.target_audience,
        tone=req.tone,
        scope=req.scope,
        limitations=limitations,
        in_scope_topics=req.supported_topics,
        out_of_scope_topics=req.must_refuse_topics,
        prompt_sections={
            "role": draft.role,
            "scope": scope,
            "audience_tone": draft.audience_tone,
            "domain_guidance": draft.domain_guidance,
            "grounding_rules": templates.GROUNDING_RULES,
            "refusal_policy": refusal,
            "citation_rules": templates.CITATION_RULES,
            "tool_usage": templates.tool_usage(tool_lines),
            "output_format": templates.OUTPUT_FORMAT,
        },
        chunking=chunking,
        embedding=ctx.embedding,
        retrieval=retrieval,
        tools=tools,
        rejected_tools=rejected,
        refusal_message=draft.refusal_message or "I can't answer that from the documents I have access to.",
        documents=[d.filename for d in ctx.docs],
        generator_model=ctx.llm.model_id,
    )
    return definition.finalize()
