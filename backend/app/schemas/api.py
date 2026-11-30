"""Request/response models for the REST API."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class CreateRunRequest(BaseModel):
    brief: str = Field(..., min_length=20, max_length=4000, description="One-paragraph description of the agent")
    auto_answer: bool = Field(False, description="Unattended: answer clarifying questions with interviewer defaults")
    require_approval: bool = Field(True, description="Pause for the requester to approve requirements (human checkpoint)")
    auto_approve: bool = False

    @field_validator("brief")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v.split()) < 5:
            raise ValueError("brief must be at least a sentence describing the assistant")
        return v


class ClarificationAnswer(BaseModel):
    question: str = Field(..., max_length=600)
    answer: str = Field("", max_length=2000)


class ClarificationsRequest(BaseModel):
    answers: list[ClarificationAnswer] = Field(default_factory=list, max_length=5)
    use_defaults_for_blank: bool = True


class ApproveRequest(BaseModel):
    approved: bool = True
    edits: dict[str, Any] | None = Field(None, description="Optional edited fields of the requirements document")


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=6000)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: list[ChatMessage] = Field(default_factory=list, max_length=30)


class UploadResult(BaseModel):
    run_id: str
    files: list[dict[str, Any]]
    rejected: list[dict[str, str]]
