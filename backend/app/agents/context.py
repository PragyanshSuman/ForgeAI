"""Shared state handed to every factory stage."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from app.config import Settings
from app.core.budget import Budget
from app.retrieval.index import HybridIndex, get_index
from app.schemas.agent import ChunkingConfig, EmbeddingConfig
from app.schemas.documents import DocumentSummary, ParsedDocument
from app.services.llm.base import LLMClient
from app.utils.text import truncate

log = logging.getLogger("forgeai.factory")


@dataclass
class FactoryContext:
    run_id: str
    brief: str
    documents_dir: Path
    docs: list[ParsedDocument]
    summaries: list[DocumentSummary]
    settings: Settings
    llm: LLMClient
    judge: LLMClient
    budget: Budget
    log_event: Callable[[str, str], None] = lambda stage, msg: log.info("[%s] %s", stage, msg)
    _probe_index: HybridIndex | None = field(default=None, repr=False)

    @property
    def embedding(self) -> EmbeddingConfig:
        return EmbeddingConfig(provider=self.settings.embedding_provider, model=self.settings.embedding_model)

    def probe_index(self) -> HybridIndex:
        """A default-configured index used by the guard and eval generator (independent of agent config)."""
        if self._probe_index is None:
            self._probe_index = get_index(self.docs, ChunkingConfig(chunk_size=900, chunk_overlap=150), self.embedding)
        return self._probe_index

    def documents_digest(self, per_doc_chars: int = 900) -> str:
        """Compact description of the corpus for prompts (fits small-model context windows)."""
        budget = max(300, min(per_doc_chars, 5000 // max(1, len(self.summaries))))
        parts = []
        for s in self.summaries:
            meta = f"type={s.doc_type}, {s.chars} chars"
            if s.pages:
                meta += f", {s.pages} pages"
            if s.rows is not None:
                meta += f", {s.rows} rows, columns: {', '.join(s.columns or [])}"
            heads = ("\nSections: " + "; ".join(s.headings[:15])) if s.headings else ""
            parts.append(f'<document name="{s.filename}" {meta}>{heads}\nStart of content:\n'
                         f"{truncate(s.preview, budget)}\n</document>")
        return "\n".join(parts)
