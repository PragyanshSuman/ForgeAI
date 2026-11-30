"""Declarative agent definition: everything the generic runtime needs to run an agent."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

PROMPT_SECTION_ORDER = [
    "role",
    "scope",
    "audience_tone",
    "domain_guidance",
    "grounding_rules",
    "refusal_policy",
    "citation_rules",
    "tool_usage",
    "output_format",
]


class ChunkingConfig(BaseModel):
    strategy: Literal["recursive", "csv_rows"] = "recursive"
    chunk_size: int = Field(900, ge=200, le=4000)
    chunk_overlap: int = Field(150, ge=0, le=1000)
    csv_rows_per_chunk: int = Field(1, ge=1, le=50)

    @field_validator("chunk_overlap")
    @classmethod
    def _overlap(cls, v, info):
        size = info.data.get("chunk_size", 900)
        return min(v, size // 2)


class EmbeddingConfig(BaseModel):
    provider: Literal["sentence_transformers", "tfidf"] = "sentence_transformers"
    model: str = "sentence-transformers/all-MiniLM-L6-v2"


class RetrievalConfig(BaseModel):
    top_k: int = Field(5, ge=1, le=15)
    min_score: float = Field(0.15, ge=0.0, le=1.0)
    hybrid_alpha: float = Field(0.65, ge=0.0, le=1.0, description="weight of dense vs lexical (BM25) score")
    query_expansion: bool = False
    max_context_chars: int = Field(6000, ge=1000, le=30000)
    similarity: Literal["cosine"] = "cosine"


class ToolBinding(BaseModel):
    name: str
    reason: str
    config: dict[str, Any] = Field(default_factory=dict)


class OutputContract(BaseModel):
    format: Literal["json"] = "json"
    fields: dict[str, str] = Field(
        default_factory=lambda: {
            "answer": "string - the answer in plain language, or a short refusal message",
            "citations": "array of {source, chunk_id} - every document chunk the answer relies on",
            "refused": "boolean - true when the question is out of scope or unsupported by the documents",
            "refusal_reason": "string|null - why it was refused",
            "confidence": "number 0..1",
        }
    )
    rules: list[str] = Field(
        default_factory=lambda: [
            "Citations must reference only chunk_ids present in the provided context.",
            "A non-refused answer must have at least one citation unless it relies only on a tool result.",
            "When refused=true the answer must not contain substantive claims.",
        ]
    )


class AgentDefinition(BaseModel):
    schema_version: str = "1.0"
    agent_id: str
    version: int = 0
    name: str
    description: str
    target_audience: str
    tone: str
    scope: str
    limitations: list[str] = Field(default_factory=list)
    in_scope_topics: list[str] = Field(default_factory=list)
    out_of_scope_topics: list[str] = Field(default_factory=list)
    prompt_sections: dict[str, str]
    system_prompt: str = ""
    chunking: ChunkingConfig = Field(default_factory=ChunkingConfig)
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)
    tools: list[ToolBinding] = Field(default_factory=list)
    rejected_tools: list[dict[str, str]] = Field(default_factory=list)
    output_contract: OutputContract = Field(default_factory=OutputContract)
    refusal_message: str = "I can't answer that from the documents I have access to."
    documents: list[str] = Field(default_factory=list)
    generator_model: str = ""
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @field_validator("prompt_sections")
    @classmethod
    def _sections(cls, v: dict[str, str]):
        missing = [k for k in PROMPT_SECTION_ORDER if k not in v]
        if missing:
            raise ValueError(f"prompt_sections missing: {missing}")
        return v

    def render_system_prompt(self) -> str:
        titles = {
            "role": "ROLE", "scope": "SCOPE", "audience_tone": "AUDIENCE AND TONE",
            "domain_guidance": "DOMAIN GUIDANCE", "grounding_rules": "GROUNDING RULES",
            "refusal_policy": "REFUSAL POLICY", "citation_rules": "CITATION RULES",
            "tool_usage": "TOOLS", "output_format": "OUTPUT FORMAT",
        }
        parts = [f"## {titles[k]}\n{self.prompt_sections[k].strip()}" for k in PROMPT_SECTION_ORDER
                 if self.prompt_sections.get(k, "").strip()]
        return "\n\n".join(parts)

    def finalize(self) -> "AgentDefinition":
        self.system_prompt = self.render_system_prompt()
        return self


class AgentDraftLLM(BaseModel):
    """What the generator LLM writes; the rest is assembled deterministically."""
    description: str
    role: str
    scope: str
    audience_tone: str
    domain_guidance: str
    refusal_policy: str
    limitations: list[str] = Field(default_factory=list)
    refusal_message: str

    @field_validator("description", "role", "scope", "audience_tone", "domain_guidance", "refusal_policy",
                     "refusal_message", mode="before")
    @classmethod
    def _join_lists(cls, v):
        # small models often return bullet lists where we asked for text
        if isinstance(v, list):
            return "\n".join(f"- {str(x).lstrip('- ').strip()}" for x in v)
        if isinstance(v, dict):
            return "\n".join(f"- {k}: {val}" for k, val in v.items())
        return v

    @field_validator("limitations", mode="before")
    @classmethod
    def _lim(cls, v):
        if isinstance(v, str):
            return [x.strip("-• ").strip() for x in v.splitlines() if x.strip()]
        return v


class ToolChoiceLLM(BaseModel):
    name: str
    needed: bool
    reason: str


class ToolSelectionLLM(BaseModel):
    tools: list[ToolChoiceLLM]
