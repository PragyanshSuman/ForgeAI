"""Module 6 - Critic-optimizer loop.

baseline eval (iteration 0) -> for at most 3 iterations:
    classify failures -> apply targeted fixes to a COPY of the best definition -> re-run the full suite
    -> keep the new version only if it scores strictly better; otherwise revert and log the regression.
Stops when no fixable agent failure is left (or the quality threshold is met), the budget runs out, no untried
targeted fix remains, or two iterations in a row stop paying for themselves.

Suspect test cases (failure category `eval_defect`) are never "fixed": changing the agent to satisfy a mislabeled
test would make it worse. They stay failed in the strict score and are reported separately.
"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

from app.core.errors import BudgetExceeded, LLMUnavailable
from app.optimizers.fixes import STRATEGIES, FixContext, root_cause_summary
from app.schemas.agent import AgentDefinition
from app.schemas.documents import ParsedDocument
from app.schemas.evals import AGENT_FAILURES, EvalDataset, EvalRun, IterationLog
from app.services.llm.base import LLMClient

log = logging.getLogger("forgeai.optimizer")
HARD_MAX_ITERATIONS = 3  # assignment requirement; settings may lower it but never raise it
CATEGORY_PRIORITY = ["retrieval_miss", "hallucination", "wrong_refusal", "prompt_defect"]


@dataclass
class OptimizationResult:
    best_definition: AgentDefinition
    best_run: EvalRun
    runs: list[EvalRun]
    logs: list[IterationLog]
    versions: list[AgentDefinition]
    stop_reason: str
    initial_score: float
    scores_by_iteration: list[dict] = field(default_factory=list)


class Optimizer:
    def __init__(self, llm: LLMClient, docs: list[ParsedDocument], *, threshold: float, max_iterations: int,
                 min_gain: float = 0.0, max_categories_per_iteration: int = 2,
                 log_event: Callable[[str, str], None] | None = None):
        self.llm = llm
        self.docs = docs
        self.threshold = threshold
        self.max_iterations = min(max_iterations, HARD_MAX_ITERATIONS)
        self.min_gain = min_gain
        self.max_categories = max_categories_per_iteration
        self.log_event = log_event or (lambda s, m: log.info("[%s] %s", s, m))

    def optimize(self, definition: AgentDefinition, dataset: EvalDataset,
                 evaluate: Callable[[AgentDefinition, int], EvalRun],
                 baseline: EvalRun | None = None,
                 on_iteration: Callable[[OptimizationResult], None] | None = None) -> OptimizationResult:
        run0 = baseline or evaluate(definition, 0)
        best_def, best_run = definition, run0
        versions = [definition]
        runs = [run0]
        logs: list[IterationLog] = []
        attempted: set[str] = set()
        scores = [{"iteration": 0, "version": 0, "score": run0.metrics["overall_score"], "kept": True,
                   "metrics": _brief(run0.metrics)}]
        stop = "max iterations reached"
        result = OptimizationResult(best_def, best_run, runs, logs, versions, stop, run0.metrics["overall_score"], scores)
        stale = 0

        for it in range(1, self.max_iterations + 1):
            prev = best_run.metrics["overall_score"]
            if prev >= self.threshold:
                stop = f"quality threshold {self.threshold:.0%} met before iteration {it}"
                break
            fails = [r for r in best_run.results if not r.passed and r.failure_category in AGENT_FAILURES]
            if not fails:
                suspect = sum(1 for r in best_run.results if r.failure_category == "eval_defect")
                stop = ("no fixable agent failures left" +
                        (f" ({suspect} remaining failure(s) are suspect test cases, not agent defects)" if suspect else ""))
                break
            cats = Counter(f.failure_category for f in fails)
            ordered = sorted(cats, key=lambda c: (-cats[c], CATEGORY_PRIORITY.index(c)))
            new_def = best_def.model_copy(deep=True)
            new_def.version = max(v.version for v in versions) + 1
            fx = FixContext(new_def, dataset.cases, fails, self.docs, self.llm, attempted)
            changes = []
            used_cats = []
            for cat in ordered:
                if len(used_cats) >= self.max_categories:
                    break
                try:
                    ch = STRATEGIES[cat](fx, new_def, [f for f in fails if f.failure_category == cat])
                except BudgetExceeded:
                    raise
                if ch:
                    changes += ch
                    used_cats.append(cat)
            entry = IterationLog(
                iteration=it, definition_version_before=best_def.version, definition_version_after=new_def.version,
                previous_score=prev, failed_case_ids=[f.case_id for f in fails], failure_categories=dict(cats),
                root_causes=root_cause_summary(fails), changes=changes)
            if not changes:
                entry.note = "no untried targeted fix available for the remaining failure categories"
                logs.append(entry)
                stop = "no further targeted fixes available"
                break
            new_def.finalize()
            versions.append(new_def)
            self.log_event("optimization", f"iteration {it}: {len(changes)} change(s) to "
                                           f"{sorted({c.target for c in changes})}; re-running eval suite")
            try:
                run = evaluate(new_def, it)
            except BudgetExceeded as e:
                entry.note = f"evaluation aborted: {e.message}"
                logs.append(entry)
                stop = f"budget exhausted during iteration {it}"
                break
            except LLMUnavailable as e:
                # A rate limit is not evidence about the fix: discard the iteration rather than score it.
                entry.note = f"evaluation aborted, iteration discarded (LLM provider unavailable): {e.message[:200]}"
                logs.append(entry)
                stop = f"LLM provider unavailable during iteration {it}; kept the best version evaluated so far"
                break
            runs.append(run)
            new = run.metrics["overall_score"]
            before_pass = {r.case_id for r in best_run.results if r.passed}
            after_pass = {r.case_id for r in run.results if r.passed}
            entry.new_score = new
            entry.delta = round(new - prev, 3)
            entry.newly_passing = sorted(after_pass - before_pass)
            entry.newly_failing = sorted(before_pass - after_pass)
            if new > prev:
                entry.outcome, entry.kept = "improved", True
                best_def, best_run = new_def, run
                stale = 0
            else:
                entry.outcome = "regressed" if new < prev else "unchanged"
                entry.kept = False
                entry.note = (f"score {'fell' if new < prev else 'did not improve'} ({prev:.3f} -> {new:.3f}); "
                              f"reverted to version {best_def.version}")
                stale += 1
            logs.append(entry)
            scores.append({"iteration": it, "version": new_def.version, "score": new, "kept": entry.kept,
                           "metrics": _brief(run.metrics)})
            self.log_event("optimization", f"iteration {it}: {prev:.3f} -> {new:.3f} ({entry.outcome})")
            result = OptimizationResult(best_def, best_run, runs, logs, versions, stop, run0.metrics["overall_score"], scores)
            if on_iteration:
                on_iteration(result)
            if entry.delta is not None and entry.delta <= self.min_gain and stale >= 2:
                stop = f"early stop: two consecutive iterations without gain (budget control)"
                break
        else:
            stop = "max iterations reached" if best_run.metrics["overall_score"] < self.threshold else \
                f"quality threshold {self.threshold:.0%} met"
        return OptimizationResult(best_def, best_run, runs, logs, versions, stop, run0.metrics["overall_score"], scores)


def _brief(m: dict) -> dict:
    keys = ("overall_score", "passed", "failed", "groundedness", "correctness", "citation_accuracy",
            "refusal_accuracy", "failure_categories", "by_category", "suspect_cases", "score_excluding_suspect")
    return {k: m.get(k) for k in keys}
