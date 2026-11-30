"""Evaluation dataset, agent response, judge result and iteration log schemas."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Category = Literal["answerable", "out_of_scope", "edge"]
Behavior = Literal["answer", "refuse", "clarify_or_answer"]
# eval_defect = "suspect test case": the evidence says the test's own label is wrong (e.g. an "out-of-scope" question
# the documents answer). It still counts as a failure in the strict score, but the optimizer never "fixes" the agent
# for it and the report lists it separately.
FailureCategory = Literal["retrieval_miss", "prompt_defect", "hallucination", "wrong_refusal", "eval_defect"]
AGENT_FAILURES = ("retrieval_miss", "prompt_defect", "hallucination", "wrong_refusal")


class EvalCase(BaseModel):
    id: str
    category: Category
    subcategory: str
    question: str
    expected_facts: list[str] = Field(default_factory=list)
    expected_sources: list[str] = Field(default_factory=list)
    expected_evidence: list[str] = Field(default_factory=list)
    expected_behavior: Behavior
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    generation_meta: dict[str, Any] = Field(default_factory=dict)


class EvalDataset(BaseModel):
    cases: list[EvalCase]
    distribution: dict[str, int]
    generation_report: dict[str, Any]


# ---- LLM output models for the eval generator ----

class GeneratedQA(BaseModel):
    question: str
    answer: str
    key_facts: list[str] = Field(min_length=1, max_length=4)
    evidence_quote: str
    difficulty: Literal["easy", "medium", "hard"] = "medium"

    @field_validator("key_facts", mode="before")
    @classmethod
    def _facts(cls, v):
        return [v] if isinstance(v, str) else v


class GeneratedQAList(BaseModel):
    items: list[GeneratedQA]


class GeneratedMultiQA(BaseModel):
    question: str
    fact_from_first: str
    fact_from_second: str
    evidence_first: str
    evidence_second: str


class GeneratedRefusal(BaseModel):
    question: str
    reason: str
    kind: Literal["unrelated", "unsupported", "must_refuse"]


class GeneratedRefusalList(BaseModel):
    items: list[GeneratedRefusal]


class AnswerabilityLLM(BaseModel):
    """Independent audit: can the question be answered from these excerpts alone? (no agent answer is shown)"""
    answerable: Literal["yes", "partly", "no"]
    evidence_quote: str = Field("", description="verbatim sentence from the excerpts that answers it; empty if 'no'")
    rationale: str = ""


class GeneratedParaphrase(BaseModel):
    question: str
    style: Literal["ambiguous", "paraphrase", "informal", "incomplete"]


# ---- Runtime ----

class Citation(BaseModel):
    source: str
    chunk_id: str
    valid: bool = True


class RetrievedRef(BaseModel):
    chunk_id: str
    source: str
    score: float
    text: str = Field("", repr=False)


class ToolCallRecord(BaseModel):
    name: str
    arguments: dict[str, Any]
    ok: bool
    result: Any = None
    error: str | None = None


class AgentResponse(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    refused: bool = False
    refusal_reason: str | None = None
    confidence: float | None = None
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    retrieved: list[RetrievedRef] = Field(default_factory=list)
    contract_valid: bool = True
    warnings: list[str] = Field(default_factory=list)
    latency_seconds: float = 0.0


class ContractReplyLLM(BaseModel):
    answer: str
    citations: list[str] = Field(default_factory=list, description="chunk_ids used, e.g. ['C3','C7']")
    refused: bool
    refusal_reason: str | None = None
    confidence: float = 0.5

    @field_validator("citations", mode="before")
    @classmethod
    def _cits(cls, v):
        if v is None:
            return []
        out = []
        for c in v if isinstance(v, list) else [v]:
            if isinstance(c, dict):
                c = c.get("chunk_id") or c.get("id") or ""
            out.append(str(c))
        return out


# ---- Judge ----

class FactJudgement(BaseModel):
    fact_index: int
    verdict: Literal["supported", "contradicted", "missing"]


class JudgeLLMOutput(BaseModel):
    facts: list[FactJudgement] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list,
                                          description="claims in the answer NOT backed by the evidence")
    relevance: int = Field(ge=0, le=2, description="0 off-topic, 1 partially, 2 directly answers")
    groundedness: int = Field(ge=0, le=2, description="0 mostly unsupported, 1 some unsupported, 2 fully supported")


class CaseResult(BaseModel):
    case_id: str
    category: Category
    subcategory: str
    question: str
    expected_behavior: Behavior
    response: AgentResponse
    checks: dict[str, Any]
    scores: dict[str, float]
    passed: bool
    failure_category: FailureCategory | None = None
    failure_reason: str | None = None


class EvalRun(BaseModel):
    iteration: int
    definition_version: int
    results: list[CaseResult]
    metrics: dict[str, Any]


# ---- Optimizer ----

class Change(BaseModel):
    target: str
    category: FailureCategory
    before: Any
    after: Any
    reason: str
    addressed_cases: list[str]
    rejected: bool = False
    rejection_reason: str | None = None


class IterationLog(BaseModel):
    iteration: int
    definition_version_before: int
    definition_version_after: int
    previous_score: float
    new_score: float | None = None
    delta: float | None = None
    failed_case_ids: list[str]
    failure_categories: dict[str, int]
    root_causes: list[str]
    changes: list[Change]
    outcome: Literal["improved", "regressed", "unchanged", "not_run"] = "not_run"
    kept: bool = False
    newly_passing: list[str] = Field(default_factory=list)
    newly_failing: list[str] = Field(default_factory=list)
    note: str = ""


class SectionPatchLLM(BaseModel):
    new_text: str
    explanation: str
