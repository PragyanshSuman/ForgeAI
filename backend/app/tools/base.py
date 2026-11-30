"""Tool contract. Tools are pure-Python, validated, time-boxed; generated agents can never
execute arbitrary code or shell commands - they can only call these registered functions."""
from __future__ import annotations

import concurrent.futures as cf
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar

from pydantic import BaseModel, ValidationError

from app.config import get_settings
from app.schemas.evals import ToolCallRecord

_pool = cf.ThreadPoolExecutor(max_workers=4, thread_name_prefix="tool")


@dataclass
class ToolContext:
    documents_dir: Path | None = None
    config: dict[str, Any] = field(default_factory=dict)


class Tool(ABC):
    name: ClassVar[str]
    description: ClassVar[str]
    when_to_use: ClassVar[str]
    # Deterministic relevance guard: at least one of these must appear in the brief/requirements
    # for the factory to keep this tool, regardless of what the LLM proposes.
    relevance_keywords: ClassVar[tuple[str, ...]]
    requires_csv: ClassVar[bool] = False
    Args: ClassVar[type[BaseModel]]

    @abstractmethod
    def run(self, args: BaseModel, ctx: ToolContext) -> Any: ...

    def spec(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "when_to_use": self.when_to_use,
                "parameters": self.Args.model_json_schema()}

    def execute(self, raw_args: dict[str, Any], ctx: ToolContext, timeout: float | None = None) -> ToolCallRecord:
        timeout = timeout or get_settings().tool_timeout_seconds
        try:
            args = self.Args.model_validate(raw_args or {})
        except ValidationError as e:
            return ToolCallRecord(name=self.name, arguments=raw_args or {}, ok=False, error=f"invalid arguments: {e.errors()[:3]}")
        fut = _pool.submit(self.run, args, ctx)
        try:
            result = fut.result(timeout=timeout)
            return ToolCallRecord(name=self.name, arguments=args.model_dump(), ok=True, result=result)
        except cf.TimeoutError:
            fut.cancel()
            return ToolCallRecord(name=self.name, arguments=args.model_dump(), ok=False, error=f"timed out after {timeout}s")
        except Exception as e:  # tool errors are reported to the agent, never raised into the runtime
            return ToolCallRecord(name=self.name, arguments=args.model_dump(), ok=False, error=f"{type(e).__name__}: {e}")
