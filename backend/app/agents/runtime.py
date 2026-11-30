"""Module 8 - Generic agent runtime. Loads ANY valid AgentDefinition and answers questions with
retrieval, optional tools, a JSON output contract and post-hoc citation validation.

The same runtime is used by the evaluator, the chat API, the CLI chat runner and the UI playground."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from pydantic import BaseModel, Field

from app.core.errors import LLMError, LLMUnavailable
from app.core.security import fence_untrusted
from app.retrieval.index import HybridIndex, Hit, get_index
from app.schemas.agent import AgentDefinition
from app.schemas.documents import ParsedDocument
from app.schemas.evals import AgentResponse, Citation, ContractReplyLLM, RetrievedRef, ToolCallRecord
from app.services.ingestion import load_documents
from app.services.llm.base import LLMClient
from app.tools.base import ToolContext
from app.tools.registry import get_tool
from app.utils.prompts import render
from app.utils.text import content_tokens

log = logging.getLogger("forgeai.runtime")

REFUSAL_MARKERS = ("i can't answer", "i cannot answer", "i'm unable", "i am unable", "not able to answer",
                   "outside my scope", "outside the scope", "not covered", "no information", "do not have information",
                   "don't have information", "not in the documents", "cannot help with", "can't help with",
                   "not mentioned in", "does not contain", "doesn't contain", "unable to find", "i don't know")


class _PlannedCall(BaseModel):
    name: str
    arguments: dict = Field(default_factory=dict)


class _ToolPlan(BaseModel):
    calls: list[_PlannedCall] = Field(default_factory=list, max_length=3)


def looks_like_refusal(text: str) -> bool:
    t = text.lower()
    return any(m in t for m in REFUSAL_MARKERS)


class AgentRuntime:
    def __init__(self, definition: AgentDefinition, documents_dir: Path, llm: LLMClient,
                 docs: list[ParsedDocument] | None = None):
        self.definition = definition.finalize()
        self.documents_dir = documents_dir
        self.llm = llm
        self.docs = docs if docs is not None else load_documents(documents_dir)
        self.index: HybridIndex = get_index(self.docs, definition.chunking, definition.embedding)
        self.tools = {t.name: (get_tool(t.name), t.config) for t in definition.tools if get_tool(t.name)}

    # ------------------------------------------------------------------ retrieval
    def retrieve(self, query: str) -> list[Hit]:
        r = self.definition.retrieval
        hits = self.index.search(query, top_k=r.top_k, alpha=r.hybrid_alpha, min_score=r.min_score)
        if r.query_expansion:
            kw = " ".join(content_tokens(query))
            if kw and kw != query.lower():
                seen = {h.chunk.chunk_id for h in hits}
                extra = self.index.search(kw, top_k=r.top_k, alpha=max(0.3, r.hybrid_alpha - 0.3), min_score=r.min_score)
                hits += [h for h in extra if h.chunk.chunk_id not in seen]
                hits = sorted(hits, key=lambda h: -h.score)[: r.top_k + 2]
        out, used = [], 0
        for h in hits:
            if used + len(h.chunk.text) > r.max_context_chars and out:
                break
            out.append(h)
            used += len(h.chunk.text)
        return out

    # ------------------------------------------------------------------ tools
    def _plan_and_run_tools(self, question: str, hits: list[Hit]) -> list[ToolCallRecord]:
        if not self.tools:
            return []
        specs = "\n".join(f"- {name}: {tool.description} Arguments schema: {json.dumps(tool.Args.model_json_schema()['properties'])}"
                          for name, (tool, _) in self.tools.items())
        titles = ", ".join(sorted({h.chunk.source for h in hits})) or "(none)"
        try:
            plan = self.llm.structured("You decide tool calls. Reply with JSON only.",
                                       render("runtime_tool_planner", tools=specs, question=question, excerpt_titles=titles),
                                       _ToolPlan, stage="agent_tools", max_tokens=300, retries=1)
        except LLMUnavailable:
            raise  # provider outage / rate limit: not the agent's fault, never silently skip tools
        except LLMError as e:
            log.warning("tool planning failed: %s", e)
            return []
        records = []
        for call in plan.calls[:2]:
            if call.name not in self.tools:
                records.append(ToolCallRecord(name=call.name, arguments=call.arguments, ok=False,
                                              error="tool not attached to this agent"))
                continue
            tool, cfg = self.tools[call.name]
            records.append(tool.execute(call.arguments, ToolContext(self.documents_dir, cfg)))
        return records

    # ------------------------------------------------------------------ answer
    def answer(self, question: str, history: list[dict[str, str]] | None = None) -> AgentResponse:
        t0 = time.monotonic()
        history = history or []
        query = question
        prev_user = next((m["content"] for m in reversed(history) if m.get("role") == "user"), None)
        if prev_user and len(question.split()) <= 6:
            query = f"{prev_user} {question}"  # resolve short follow-ups ("and for contractors?")
        hits = self.retrieve(query)
        retrieved = [RetrievedRef(chunk_id=h.chunk.chunk_id, source=h.chunk.source, score=round(h.score, 4),
                                  text=h.chunk.text) for h in hits]
        tool_records = self._plan_and_run_tools(question, hits)

        if not hits and not any(t.ok for t in tool_records):
            return AgentResponse(answer=self.definition.refusal_message, refused=True,
                                 refusal_reason="No relevant passages were found in the knowledge base.",
                                 confidence=1.0, tool_calls=tool_records, retrieved=[],
                                 latency_seconds=round(time.monotonic() - t0, 2))

        context = "\n".join(
            f'<document id="{h.chunk.chunk_id}" source="{h.chunk.source}">\n{fence_untrusted(h.chunk.text)}\n</document>'
            for h in hits)
        tools_block = "\n".join(
            f'<tool_result name="{t.name}">{json.dumps(t.result if t.ok else {"error": t.error}, default=str)[:2500]}</tool_result>'
            for t in tool_records)
        user = (f"<context>\n{context or '(no excerpts)'}\n</context>\n"
                + (f"{tools_block}\n" if tools_block else "")
                + f"\nQuestion: {question}\n\nAnswer using only the context above, following the OUTPUT FORMAT.")
        messages_hist = [{"role": m["role"], "content": m["content"][:1500]} for m in history[-6:]
                         if m.get("role") in ("user", "assistant")]
        warnings: list[str] = []
        try:
            reply = self._structured_with_history(user, messages_hist)
            contract_valid = True
        except LLMUnavailable:
            raise  # infrastructure failure, not a contract violation - the caller decides (retry / abort)
        except LLMError as e:
            warnings.append(f"output contract violated: {e.message[:200]}")
            return AgentResponse(answer="The agent could not produce a valid response.", refused=True,
                                 refusal_reason="contract_violation", contract_valid=False, retrieved=retrieved,
                                 tool_calls=tool_records, warnings=warnings,
                                 latency_seconds=round(time.monotonic() - t0, 2))

        valid_ids = {h.chunk.chunk_id: h.chunk.source for h in hits}
        citations: list[Citation] = []
        for cid in dict.fromkeys(c.strip().strip("[]") for c in reply.citations):
            if cid in valid_ids:
                citations.append(Citation(source=valid_ids[cid], chunk_id=cid, valid=True))
            elif cid:
                warnings.append(f"dropped invalid citation '{cid}' (not in retrieved context)")
        refused = bool(reply.refused)
        if not refused and looks_like_refusal(reply.answer) and len(reply.answer) < 220:
            refused = True
            warnings.append("answer text is a refusal although refused=false; treated as refusal")
        if refused:
            citations = []
        elif not citations and not any(t.ok for t in tool_records):
            warnings.append("non-refused answer without valid citations (ungrounded)")
        return AgentResponse(answer=reply.answer.strip(), citations=citations, refused=refused,
                             refusal_reason=reply.refusal_reason if refused else None,
                             confidence=max(0.0, min(1.0, float(reply.confidence or 0))),
                             tool_calls=tool_records, retrieved=retrieved, contract_valid=contract_valid,
                             warnings=warnings, latency_seconds=round(time.monotonic() - t0, 2))

    def _structured_with_history(self, user: str, history: list[dict[str, str]]) -> ContractReplyLLM:
        if not history:
            return self.llm.structured(self.definition.system_prompt, user, ContractReplyLLM, stage="agent_answer",
                                       max_tokens=700, retries=1)
        # fold prior turns into the user message so every provider receives a valid alternating sequence
        convo = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in history)
        return self.llm.structured(self.definition.system_prompt, f"<conversation_so_far>\n{convo}\n</conversation_so_far>\n\n{user}",
                                   ContractReplyLLM, stage="agent_answer", max_tokens=700, retries=1)
