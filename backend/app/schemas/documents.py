from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ParsedDocument(BaseModel):
    doc_id: str
    filename: str
    doc_type: Literal["pdf", "docx", "txt", "md", "csv"]
    text: str = Field(repr=False)
    pages: int | None = None
    rows: int | None = None
    columns: list[str] | None = None
    # For CSV: each row rendered as "col: value; ..." to make it retrievable
    records: list[str] | None = Field(default=None, repr=False)
    injection_flags: list[str] = Field(default_factory=list)

    @property
    def chars(self) -> int:
        return len(self.text)


class DocumentSummary(BaseModel):
    doc_id: str
    filename: str
    doc_type: str
    chars: int
    pages: int | None = None
    rows: int | None = None
    columns: list[str] | None = None
    preview: str
    headings: list[str] = Field(default_factory=list)
    injection_flags: list[str] = Field(default_factory=list)


class Chunk(BaseModel):
    chunk_id: str
    doc_id: str
    source: str  # filename
    text: str
    position: int
    section: str | None = None
