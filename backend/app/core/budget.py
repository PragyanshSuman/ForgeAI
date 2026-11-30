"""Per-run budget tracking: LLM calls, tokens, wall-clock time (stretch goal: budget enforcement)."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from app.core.errors import BudgetExceeded


@dataclass
class Budget:
    max_calls: int
    max_tokens: int
    max_seconds: float
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    started: float = field(default_factory=time.monotonic)
    per_stage: dict[str, dict[str, float]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def check(self) -> None:
        if self.calls >= self.max_calls:
            raise BudgetExceeded(f"LLM call budget exhausted ({self.calls}/{self.max_calls})")
        if self.tokens >= self.max_tokens:
            raise BudgetExceeded(f"token budget exhausted ({self.tokens}/{self.max_tokens})")
        if self.elapsed >= self.max_seconds:
            raise BudgetExceeded(f"time budget exhausted ({self.elapsed:.0f}s/{self.max_seconds:.0f}s)")

    def record(self, stage: str, prompt_tokens: int, completion_tokens: int, seconds: float) -> None:
        with self._lock:
            self.calls += 1
            self.prompt_tokens += prompt_tokens
            self.completion_tokens += completion_tokens
            s = self.per_stage.setdefault(stage, {"calls": 0, "tokens": 0, "seconds": 0.0})
            s["calls"] += 1
            s["tokens"] += prompt_tokens + completion_tokens
            s["seconds"] = round(s["seconds"] + seconds, 2)

    def snapshot(self) -> dict:
        return {
            "llm_calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.tokens,
            "elapsed_seconds": round(self.elapsed, 1),
            "limits": {"max_calls": self.max_calls, "max_tokens": self.max_tokens, "max_seconds": self.max_seconds},
            "per_stage": self.per_stage,
        }
