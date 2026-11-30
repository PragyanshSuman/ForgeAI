"""The factory pipeline. Three resumable phases separated by human checkpoints:

  phase_intake        ingestion -> intake analysis            -> (awaiting_clarification)
  phase_requirements  requirements -> groundability guard     -> (awaiting_approval)
  phase_forge         generation -> eval generation -> judging -> optimization -> reporting

Each phase reads its inputs from stored artifacts, so phases can run in different requests/processes.
In unattended mode (auto_answer + auto_approve) the phases chain automatically."""
from __future__ import annotations

import logging
import threading

from app.agents.context import FactoryContext
from app.agents.generator import generate_agent
from app.agents.groundability import apply_to_requirements, check_groundability
from app.agents.intake import analyze_brief, build_requirements, default_clarifications
from app.config import get_settings
from app.core.budget import Budget
from app.core.errors import BudgetExceeded, ForgeError, ValidationFailed
from app.evaluators.eval_generator import EvalGenerator
from app.evaluators.judge import Judge
from app.evaluators.runner import run_evaluation
from app.optimizers.optimizer import OptimizationResult, Optimizer
from app.schemas.agent import AgentDefinition
from app.schemas.evals import EvalDataset, EvalRun
from app.schemas.requirements import Clarification, GroundabilityReport, IntakeAnalysis, Requirements
from app.services import reporting
from app.services import run_state as rs
from app.services.ingestion import load_documents, summarize
from app.services.llm.factory import generator_client, judge_client
from app.services.storage import get_storage

log = logging.getLogger("forgeai.pipeline")
_budgets: dict[str, Budget] = {}
_budget_lock = threading.Lock()


def budget_for(run_id: str) -> Budget:
    s = get_settings()
    with _budget_lock:
        if run_id not in _budgets:
            _budgets[run_id] = Budget(s.max_llm_calls_per_run, s.max_tokens_per_run, s.max_run_minutes * 60)
        return _budgets[run_id]


class FactoryPipeline:
    def __init__(self, run_id: str):
        self.run_id = run_id
        self.settings = get_settings()
        self.store = get_storage()
        self.budget = budget_for(run_id)

    # ------------------------------------------------------------------ helpers
    def _ctx(self) -> FactoryContext:
        rec = rs.get_run(self.run_id)
        docs_dir = self.store.materialize(self.run_id, "documents/") / "documents"
        if not docs_dir.exists():
            raise ValidationFailed("No documents uploaded for this run.")
        docs = load_documents(docs_dir)
        return FactoryContext(
            run_id=self.run_id, brief=rec.brief, documents_dir=docs_dir, docs=docs,
            summaries=[summarize(d) for d in docs], settings=self.settings,
            llm=generator_client(self.budget), judge=judge_client(self.budget), budget=self.budget,
            log_event=lambda stage, msg: rs.event(self.run_id, stage, msg),
        )

    def _save_budget(self) -> None:
        self.store.put_json(self.run_id, "budget.json", self.budget.snapshot())
        rs.update(self.run_id, metrics={"budget": self.budget.snapshot()})
        rs.snapshot(self.run_id)

    def _guard(self, stage_key: str, fn):
        try:
            return fn()
        except ForgeError as e:
            rs.stage(self.run_id, stage_key, "failed", e.message)
            rs.set_status(self.run_id, "failed", e.message)
            self._save_budget()
            raise
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"
            log.exception("stage %s crashed", stage_key)
            rs.stage(self.run_id, stage_key, "failed", msg)
            rs.set_status(self.run_id, "failed", msg)
            self._save_budget()
            raise

    # ------------------------------------------------------------------ phase 1
    def phase_intake(self) -> None:
        rs.set_status(self.run_id, "running")
        opts = rs.get_run(self.run_id).options

        def ingest():
            rs.stage(self.run_id, "ingestion", "running", "parsing documents")
            docs_dir = self.store.materialize(self.run_id, "documents/") / "documents"
            if not docs_dir.exists():
                raise ValidationFailed("No documents uploaded for this run.")
            docs = load_documents(docs_dir)
            self.store.put_json(self.run_id, "documents_summary.json", [summarize(d).model_dump() for d in docs])
            flagged = [d.filename for d in docs if d.injection_flags]
            rs.stage(self.run_id, "ingestion", "completed",
                     f"{len(docs)} documents parsed, {sum(d.chars for d in docs):,} characters"
                     + (f"; injection-like text flagged in {flagged}" if flagged else ""))

        self._guard("ingestion", ingest)

        def intake():
            rs.stage(self.run_id, "requirements", "running", "intake interviewer analysing brief and documents")
            ctx = self._ctx()  # LLM clients are built here, so a missing provider fails this stage with a setup hint
            analysis = analyze_brief(ctx)
            self.store.put_json(self.run_id, "intake_analysis.json", analysis)
            rs.update(self.run_id, agent_name=analysis.agent_name)
            return analysis

        analysis = self._guard("requirements", intake)
        self._save_budget()
        if analysis.questions and not opts.get("auto_answer", False):
            rs.stage(self.run_id, "requirements", "waiting",
                     f"{len(analysis.questions)} clarifying question(s) for the requester")
            rs.set_status(self.run_id, "awaiting_clarification")
            return
        clar = default_clarifications(analysis)
        if clar:
            rs.event(self.run_id, "requirements", f"unattended mode: {len(clar)} question(s) answered with interviewer defaults")
        self.phase_requirements(clar)

    # ------------------------------------------------------------------ phase 2
    def phase_requirements(self, clarifications: list[Clarification]) -> None:
        rs.set_status(self.run_id, "running")
        opts = rs.get_run(self.run_id).options
        analysis = IntakeAnalysis.model_validate(self.store.get_json(self.run_id, "intake_analysis.json"))
        ctx = self._ctx()

        def requirements():
            rs.stage(self.run_id, "requirements", "running", "writing requirements document")
            req = build_requirements(ctx, analysis, clarifications)
            rs.stage(self.run_id, "requirements", "completed",
                     f"{len(req.must_answer_topics)} must-answer, {len(req.must_refuse_topics)} must-refuse topics")
            return req

        req = self._guard("requirements", requirements)

        def ground():
            rs.stage(self.run_id, "groundability", "running", "checking every requirement against document evidence")
            report = check_groundability(ctx, req)
            return report

        report = self._guard("groundability", ground)
        req2 = apply_to_requirements(req, report)
        self.store.put_json(self.run_id, "groundability_report.json", report)
        self.store.put_text(self.run_id, "groundability_report.md", reporting.groundability_md(report))
        self._save_requirements(req2)
        self._save_budget()
        if report.blocking:
            msg = "Groundability guard blocked generation: none of the requested capabilities are supported by the documents."
            rs.stage(self.run_id, "groundability", "failed", msg)
            rs.set_status(self.run_id, "failed", msg)
            return
        rs.stage(self.run_id, "groundability", "completed", report.summary)
        if opts.get("require_approval", False) and not opts.get("auto_approve", False):
            rs.set_status(self.run_id, "awaiting_approval")
            rs.event(self.run_id, "groundability", "waiting for requester to approve the requirements document")
            return
        req2.approved, req2.approved_by = True, "auto"
        self._save_requirements(req2)
        self.phase_forge()

    def _save_requirements(self, req: Requirements) -> None:
        self.store.put_json(self.run_id, "requirements.json", req)
        self.store.put_text(self.run_id, "requirements.md", reporting.requirements_md(req))

    # ------------------------------------------------------------------ phase 3
    def phase_forge(self) -> None:
        rs.set_status(self.run_id, "running")
        ctx = self._ctx()
        req = Requirements.model_validate(self.store.get_json(self.run_id, "requirements.json"))
        ground = GroundabilityReport.model_validate(self.store.get_json(self.run_id, "groundability_report.json"))

        def gen():
            rs.stage(self.run_id, "generation", "running", "generating agent definition")
            d = generate_agent(ctx, req, ground)
            self._save_definition(d, final=True)
            rs.stage(self.run_id, "generation", "completed",
                     f"tools: {[t.name for t in d.tools] or 'none'}; top_k={d.retrieval.top_k}, chunk={d.chunking.chunk_size}")
            return d

        definition: AgentDefinition = self._guard("generation", gen)
        rs.update(self.run_id, agent_name=definition.name)

        def evals():
            rs.stage(self.run_id, "eval_generation", "running", "generating test cases from the documents")
            ds = EvalGenerator(ctx, req).generate()
            self.store.put_json(self.run_id, "eval_dataset.json", ds)
            if len(ds.cases) < self.settings.eval_min_cases:
                rs.event(self.run_id, "eval_generation",
                         f"WARNING: only {len(ds.cases)} valid cases after validation (minimum {self.settings.eval_min_cases})")
            rs.stage(self.run_id, "eval_generation", "completed",
                     f"{len(ds.cases)} validated cases ({ds.generation_report['rejected_count']} rejected): "
                     + ", ".join(f"{k}={v}" for k, v in ds.distribution.items() if not k.startswith("sub:")))
            return ds

        dataset: EvalDataset = self._guard("eval_generation", evals)
        judge = Judge(ctx.judge, ctx.llm.model_id)
        if judge.same_family:
            rs.event(self.run_id, "judging", "WARNING: judge and generator share a model family (self-preference risk)")

        def evaluate(defn: AgentDefinition, iteration: int) -> EvalRun:
            key = "judging" if iteration == 0 else "optimization"
            label = "baseline" if iteration == 0 else f"iteration {iteration}"

            def progress(i: int, n: int, msg: str):
                rs.stage(self.run_id, key, "running", f"{label}: {msg}", progress={"done": i, "total": n, "label": label})

            run = run_evaluation(defn, dataset, documents_dir=ctx.documents_dir, docs=ctx.docs, llm=ctx.llm,
                                 judge=judge, iteration=iteration, progress=progress)
            self.store.put_json(self.run_id, f"evaluations/iteration_{iteration}.json", reporting.strip_run(run))
            return run

        def baseline():
            rs.stage(self.run_id, "judging", "running", "running agent on every test case and judging answers")
            run = evaluate(definition, 0)
            rs.stage(self.run_id, "judging", "completed",
                     f"baseline score {run.metrics['overall_score']:.1%} ({run.metrics['passed']}/{run.metrics['total']})")
            rs.update(self.run_id, metrics={"initial_score": run.metrics["overall_score"]})
            return run

        run0: EvalRun = self._guard("judging", baseline)
        optimizer = Optimizer(ctx.llm, ctx.docs, threshold=self.settings.quality_threshold,
                              max_iterations=self.settings.max_optimization_iterations,
                              min_gain=self.settings.min_iteration_gain,
                              log_event=lambda s, m: rs.event(self.run_id, s, m))

        def on_iter(res: OptimizationResult):
            self.store.put_json(self.run_id, "iteration_logs.json", [l.model_dump(mode="json") for l in res.logs])
            for v in res.versions:
                self.store.put_json(self.run_id, f"definitions/v{v.version}.json", v)

        def optimize():
            rs.stage(self.run_id, "optimization", "running", "classifying failures and applying targeted fixes")
            try:
                res = optimizer.optimize(definition, dataset, evaluate, baseline=run0, on_iteration=on_iter)
            except BudgetExceeded as e:
                rs.event(self.run_id, "optimization", f"budget exhausted: {e.message}")
                res = OptimizationResult(definition, run0, [run0], [], [definition], f"budget exhausted: {e.message}",
                                         run0.metrics["overall_score"],
                                         [{"iteration": 0, "version": 0, "score": run0.metrics["overall_score"], "kept": True,
                                           "metrics": run0.metrics}])
            on_iter(res)
            n_it = len(res.logs)
            rs.stage(self.run_id, "optimization", "completed",
                     f"{n_it} iteration(s); {res.initial_score:.1%} -> {res.best_run.metrics['overall_score']:.1%}; {res.stop_reason}")
            return res

        res: OptimizationResult = self._guard("optimization", optimize)

        def report():
            rs.stage(self.run_id, "reporting", "running", "writing final report")
            best = res.best_definition
            self._save_definition(best, final=True)
            self.store.put_json(self.run_id, "evaluation_results.json", {
                "final_iteration": res.best_run.iteration,
                "final_definition_version": best.version,
                "final_metrics": res.best_run.metrics,
                "judge_bias_controls": judge.bias_controls(),
                "runs": [reporting.strip_run(r) for r in res.runs],
            })
            self.store.put_json(self.run_id, "scorecard.json", res.scores_by_iteration)
            self.store.put_json(self.run_id, "iteration_logs.json", [l.model_dump(mode="json") for l in res.logs])
            models = {"generator": ctx.llm.model_id, "judge": ctx.judge.model_id,
                      "embedding": f"{best.embedding.provider}:{best.embedding.model}"}
            final = reporting.build_final_report(
                run_id=self.run_id, req=req, ground=ground, definition=best, dataset=dataset, runs=res.runs,
                best_run=res.best_run, logs=res.logs, stop_reason=res.stop_reason, scores=res.scores_by_iteration,
                budget=self.budget.snapshot(), judge_controls=judge.bias_controls(), models=models)
            self.store.put_json(self.run_id, "final_report.json", final)
            self.store.put_text(self.run_id, "final_report.md", reporting.final_report_md(final))
            m = res.best_run.metrics
            rs.update(self.run_id, metrics={
                "final_score": m["overall_score"], "initial_score": res.initial_score, "passed": m["passed"],
                "total": m["total"], "iterations": len(res.logs), "groundedness": m["groundedness"],
                "correctness": m["correctness"], "refusal_accuracy": m["refusal_accuracy"],
                "citation_accuracy": m["citation_accuracy"], "models": models})
            self._save_budget()
            rs.stage(self.run_id, "reporting", "completed", f"final score {m['overall_score']:.1%}")

        self._guard("reporting", report)
        rs.set_status(self.run_id, "completed")

    def _save_definition(self, d: AgentDefinition, final: bool) -> None:
        d.finalize()
        self.store.put_json(self.run_id, f"definitions/v{d.version}.json", d)
        if final:
            self.store.put_json(self.run_id, "agent_definition.json", d)
            self.store.put_text(self.run_id, "agent_definition.md", reporting.agent_definition_md(d))
