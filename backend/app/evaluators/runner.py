"""Run an agent definition against an eval dataset and judge every case."""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Callable

from app.agents.runtime import AgentRuntime
from app.core.errors import BudgetExceeded, LLMError, LLMUnavailable
from app.evaluators.judge import Judge, aggregate
from app.schemas.agent import AgentDefinition
from app.schemas.documents import ParsedDocument
from app.schemas.evals import AgentResponse, EvalDataset, EvalRun
from app.services.llm.base import LLMClient

log = logging.getLogger("forgeai.eval")
PROVIDER_COOLDOWN_SECONDS = 60.0  # one extra wait-and-retry per case before the evaluation is aborted


def run_evaluation(
    definition: AgentDefinition,
    dataset: EvalDataset,
    *,
    documents_dir: Path,
    docs: list[ParsedDocument],
    llm: LLMClient,
    judge: Judge,
    iteration: int,
    progress: Callable[[int, int, str], None] | None = None,
) -> EvalRun:
    runtime = AgentRuntime(definition, documents_dir, llm, docs=docs)
    results = []
    total = len(dataset.cases)
    for i, case in enumerate(dataset.cases, start=1):
        result = None
        for attempt in (1, 2):
            try:
                try:
                    resp = runtime.answer(case.question)
                except LLMUnavailable:
                    raise
                except LLMError as e:  # e.g. a non-retryable HTTP error: genuinely the agent call failing
                    log.warning("agent call failed for %s: %s", case.id, e)
                    resp = AgentResponse(answer="", refused=True, refusal_reason="runtime_error", contract_valid=False,
                                         warnings=[f"runtime error: {e.message[:200]}"])
                result = judge.judge(case, resp)
                break
            except BudgetExceeded:
                raise
            except LLMUnavailable as e:
                # Rate limits / outages are infrastructure. Scoring them would report the provider's quota as the
                # agent's quality, so wait once, then abort this evaluation with a clear error.
                if attempt == 2:
                    raise LLMUnavailable(f"evaluation aborted at {case.id} (case {i}/{total}): {e.message}") from e
                wait = PROVIDER_COOLDOWN_SECONDS
                log.warning("provider unavailable at %s; cooling down %.0fs before retrying", case.id, wait)
                if progress:
                    progress(i - 1, total, f"{case.id} provider unavailable - waiting {wait:.0f}s")
                time.sleep(wait)
        results.append(result)
        if progress:
            progress(i, total, f"{case.id} {'PASS' if result.passed else 'FAIL'}"
                               + (f" ({result.failure_category})" if result.failure_category else ""))
    metrics = aggregate(results)
    return EvalRun(iteration=iteration, definition_version=definition.version, results=results, metrics=metrics)
