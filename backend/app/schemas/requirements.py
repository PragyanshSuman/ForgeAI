"""Intake + requirements + groundability schemas."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


def _clean_list(v):
    if v is None:
        return []
    if isinstance(v, str):
        v = [v]
    out, seen = [], set()
    for x in v:
        s = str(x).strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


# ---------- LLM output models (kept small so 3B models can fill them) ----------

class ClarifyingQuestion(BaseModel):
    question: str
    why: str = ""
    suggested_answer: str = ""


class IntakeAnalysis(BaseModel):
    agent_name: str
    purpose: str
    audience: str
    tone: str
    requested_capabilities: list[str] = Field(
        description="Each distinct thing the brief asks the agent to do, one short phrase each")
    missing_information: list[str] = Field(default_factory=list)
    questions: list[ClarifyingQuestion] = Field(default_factory=list)

    _c = field_validator("requested_capabilities", "missing_information", mode="before")(_clean_list)

    @field_validator("requested_capabilities", mode="after")
    @classmethod
    def _humanize(cls, v):
        return [x.replace("_", " ").strip() for x in v]

    @field_validator("questions", mode="before")
    @classmethod
    def _cap(cls, v):
        return (v or [])[:10]  # small models over-ask; the interviewer trims to 5 after filtering


class RequirementsDraft(BaseModel):
    agent_name: str
    purpose: str
    scope: str
    target_audience: str
    tone: str
    supported_topics: list[str]
    must_answer_topics: list[str]
    must_refuse_topics: list[str]
    assumptions: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)

    _c = field_validator("supported_topics", "must_answer_topics", "must_refuse_topics", "assumptions",
                         "acceptance_criteria", mode="before")(_clean_list)


# ---------- Persisted artifacts ----------

class Clarification(BaseModel):
    question: str
    answer: str
    why: str = ""
    answered_by: Literal["requester", "default"] = "requester"


class DocumentCoverage(BaseModel):
    document: str
    doc_type: str
    summary: str
    topics: list[str] = Field(default_factory=list)


class Requirements(BaseModel):
    agent_name: str
    purpose: str
    brief: str
    scope: str
    target_audience: str
    tone: str
    requested_capabilities: list[str]
    supported_topics: list[str]
    must_answer_topics: list[str]
    must_refuse_topics: list[str]
    document_coverage: list[DocumentCoverage]
    unsupported_requirements: list[str] = Field(default_factory=list)
    partially_supported_requirements: list[str] = Field(default_factory=list)
    clarifications: list[Clarification] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    approved: bool = False
    approved_by: Literal["requester", "auto"] | None = None


class EvidenceSnippet(BaseModel):
    source: str
    chunk_id: str
    quote: str
    score: float


class GroundabilityVerdictLLM(BaseModel):
    status: Literal["supported", "partial", "unsupported"]
    rationale: str
    evidence_quotes: list[str] = Field(default_factory=list)
    recommendation: str = ""


class GroundabilityItem(BaseModel):
    requirement: str
    kind: Literal["capability", "topic"]
    status: Literal["supported", "partial", "unsupported"]
    rationale: str
    evidence: list[EvidenceSnippet] = Field(default_factory=list)
    verified_quotes: int = 0
    unverified_quotes: int = 0
    rejected_quotes: list[str] = Field(default_factory=list)  # model 'evidence' that does not exist in the documents
    satisfied_by_tool: str | None = None
    recommendation: str = ""
    status_overridden: str | None = None  # why deterministic checks changed the LLM verdict


class GroundabilityReport(BaseModel):
    items: list[GroundabilityItem]
    supported: int
    partial: int
    unsupported: int
    injection_warnings: dict[str, list[str]] = Field(default_factory=dict)
    blocking: bool = False
    summary: str
