"""Tool selection: LLM proposal + deterministic relevance guard (only attach what the brief needs)."""
from __future__ import annotations

import json
import re

from app.agents.context import FactoryContext
from app.schemas.agent import ToolBinding, ToolSelectionLLM
from app.schemas.requirements import Requirements
from app.tools.registry import REGISTRY
from app.utils.prompts import render

SYSTEM = "You configure AI assistants conservatively. Reply with JSON only."


def requirement_text(req: Requirements) -> str:
    parts = [req.brief, req.purpose, req.scope, *req.requested_capabilities, *req.must_answer_topics,
             *(c.answer for c in req.clarifications if c.answered_by == "requester")]
    return " ".join(parts).lower()


def keyword_hits(tool_name: str, text: str) -> list[str]:
    """Whole-word matches (plus simple inflections): 'sum' must not match 'summarize', 'cost' not 'costume'."""
    return [k for k in REGISTRY[tool_name].relevance_keywords
            if re.search(r"(?<![a-z])" + re.escape(k) + r"(?:s|es|d|ed|ing)?(?![a-z])", text)]


def only_for_unsupported(tool_name: str, req: Requirements) -> str | None:
    """The unsupported requirement that is a tool's ONLY justification, if any.

    'explain how income tax is calculated' mentions calculation, but the groundability guard turned it into a
    refusal: a calculator attached for a capability the agent will refuse is a factory defect. The raw brief is
    excluded here because it still contains the unsupported wording."""
    unsupported = [u for u in req.unsupported_requirements if keyword_hits(tool_name, u.lower())]
    if not unsupported:
        return None
    supported_caps = [c for c in req.requested_capabilities if c not in req.unsupported_requirements]
    # purpose/scope are model-written and restate the unsupported wording ("...and salary tax calculations"),
    # so only the itemised in-scope requirements count as evidence that the tool is needed
    supported = " ".join([*supported_caps, *req.must_answer_topics,
                          *(c.answer for c in req.clarifications if c.answered_by == "requester")]).lower()
    return None if keyword_hits(tool_name, supported) else unsupported[0]


def select_tools(ctx: FactoryContext, req: Requirements) -> tuple[list[ToolBinding], list[dict[str, str]]]:
    doc_types = sorted({d.doc_type for d in ctx.docs})
    has_csv = "csv" in doc_types
    tools_desc = "\n".join(
        f"- {t.name}: {t.description} When to use: {t.when_to_use}" + (" (needs a CSV document)" if t.requires_csv else "")
        for t in REGISTRY.values())
    req_view = {"purpose": req.purpose, "scope": req.scope, "capabilities": req.requested_capabilities,
                "must_answer_topics": req.must_answer_topics}
    proposal = ctx.llm.structured(
        SYSTEM, render("tool_selection", requirements=json.dumps(req_view, indent=1), doc_types=", ".join(doc_types),
                       tools=tools_desc),
        ToolSelectionLLM, stage="tool_selection", max_tokens=700)
    proposed = {t.name: t for t in proposal.tools if t.name in REGISTRY}
    text = requirement_text(req)

    selected: list[ToolBinding] = []
    rejected: list[dict[str, str]] = []
    for name, tool in REGISTRY.items():
        choice = proposed.get(name)
        hits = keyword_hits(name, text)
        if tool.requires_csv and not has_csv:
            if choice and choice.needed:
                rejected.append({"name": name, "reason": "proposed by model but no CSV document was supplied"})
            continue
        if choice and choice.needed:
            blocked_by = only_for_unsupported(name, req) if hits else None
            if blocked_by:
                rejected.append({"name": name, "reason": f"model proposed it ('{choice.reason}') but it is only needed for "
                                                         f"'{blocked_by}', which the documents do not support and the agent "
                                                         "will refuse - rejected by relevance guard"})
            elif hits:
                selected.append(ToolBinding(name=name, reason=f"{choice.reason} (guard: brief mentions {', '.join(hits[:3])})",
                                            config=_config(name, ctx)))
            else:
                rejected.append({"name": name, "reason": f"model proposed it ('{choice.reason}') but nothing in the "
                                                         "brief or requirements needs it - rejected by relevance guard"})
        elif name == "csv_lookup" and has_csv and len(hits) >= 2:
            selected.append(ToolBinding(name=name, reason="CSV table supplied and the brief requires searching it "
                                                          f"(guard: {', '.join(hits[:3])}); exact row filtering beats "
                                                          "semantic search for codes and part numbers.",
                                        config=_config(name, ctx)))
        else:
            rejected.append({"name": name, "reason": (choice.reason if choice else "not proposed") + " - not attached"})
    return selected, rejected


def _config(name: str, ctx: FactoryContext) -> dict:
    if name == "csv_lookup":
        return {"files": [d.filename for d in ctx.docs if d.doc_type == "csv"]}
    return {}
