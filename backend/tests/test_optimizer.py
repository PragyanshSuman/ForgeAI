"""Failure classification -> targeted fixes, leak guard, iteration cap and regression handling."""
from app.optimizers.fixes import FixContext, fix_retrieval, leak_violations, patch_section
from app.optimizers.optimizer import HARD_MAX_ITERATIONS, Optimizer
from app.schemas.evals import AgentResponse, CaseResult, EvalCase, EvalDataset, EvalRun
from app.services.ingestion import load_documents
from tests.conftest import FakeLLM
from tests.test_runtime import make_def

CASES = [EvalCase(id=f"TC{i:03d}", category="answerable", subcategory="single_doc", question=f"question about sick leave {i}",
                  expected_facts=["10 days of paid sick leave"], expected_sources=["leave_policy.txt"], expected_behavior="answer")
         for i in range(1, 5)]
DATASET = EvalDataset(cases=CASES, distribution={"answerable": 4}, generation_report={})


def result(case, passed, cat=None, reason=None, direction=None, refusal_reason=None):
    checks = {"refusal_direction": direction} if direction else {}
    return CaseResult(case_id=case.id, category=case.category, subcategory=case.subcategory, question=case.question,
                      expected_behavior=case.expected_behavior,
                      response=AgentResponse(answer="x", refused=bool(direction), refusal_reason=refusal_reason),
                      checks=checks, scores={"refusal": 1.0}, passed=passed, failure_category=cat, failure_reason=reason)


def run_of(passes, iteration=0, version=0, cat="wrong_refusal"):
    res = [result(c, p, None if p else cat, None if p else "refused", None if p else "over_refusal") for c, p in zip(CASES, passes)]
    score = sum(passes) / len(passes)
    return EvalRun(iteration=iteration, definition_version=version, results=res,
                   metrics={"overall_score": score, "passed": sum(passes), "failed": len(passes) - sum(passes)})


def patch_llm(text="- Answer whenever an excerpt is relevant, even if phrased differently.\n- Refuse only when nothing relevant was retrieved."):
    return FakeLLM(lambda m, s, u: {"new_text": text, "explanation": "narrowed refusals"})


def test_leak_guard():
    assert leak_violations("- Sick leave is 10 days of paid sick leave per year.", "old", CASES)
    assert leak_violations("Always answer: question about sick leave 3", "old", CASES)
    assert not leak_violations("- Include every number and condition stated in the excerpt.", "old", CASES)


def test_patch_rejected_by_leak_guard_falls_back(hr_docs_dir):
    d = make_def()
    fails = [result(CASES[0], False, "wrong_refusal", "refused", "over_refusal")]
    fx = FixContext(d, CASES, fails, load_documents(hr_docs_dir), patch_llm("Employees get 10 days of paid sick leave; answer it."))
    ch = patch_section(fx, d, "refusal_policy:over", "wrong_refusal", fails)
    assert ch.rejection_reason and "leak guard" in ch.rejection_reason
    assert "Do not refuse when an excerpt addresses the question" in d.prompt_sections["refusal_policy"]
    assert ch.target == "prompt_sections.refusal_policy" and ch.addressed_cases == ["TC001"]


def test_retrieval_fix_changes_only_retrieval(hr_docs_dir):
    d = make_def()
    before_prompt = dict(d.prompt_sections)
    fails = [result(CASES[0], False, "retrieval_miss", "missed", refusal_reason="No relevant passages were found")]
    fx = FixContext(d, CASES, fails, load_documents(hr_docs_dir), patch_llm())
    changes = fix_retrieval(fx, d, fails)
    assert changes and all(c.target.startswith(("retrieval.", "chunking.")) for c in changes)
    assert changes[0].target == "retrieval.min_score"  # empty-retrieval refusals -> lower threshold first
    assert d.prompt_sections == before_prompt
    # next attempt does not repeat the same step
    changes2 = fix_retrieval(fx, d, fails)
    assert changes2 and changes2[0].target != "retrieval.min_score"


def test_optimizer_keeps_improvement_and_reverts_regression(hr_docs_dir):
    scripted = {1: [True, True, True, False], 2: [True, False, False, False], 3: [True, True, True, False]}

    def evaluate(defn, it):
        return run_of(scripted[it], it, defn.version)

    opt = Optimizer(patch_llm(), load_documents(hr_docs_dir), threshold=0.99, max_iterations=10)
    assert opt.max_iterations == HARD_MAX_ITERATIONS == 3
    res = opt.optimize(make_def(), DATASET, evaluate, baseline=run_of([True, False, False, False]))
    assert len(res.logs) <= 3
    assert res.logs[0].outcome == "improved" and res.logs[0].kept
    assert res.logs[1].outcome == "regressed" and not res.logs[1].kept and "reverted" in res.logs[1].note
    assert res.best_run.metrics["overall_score"] == 0.75
    assert res.best_definition.version == res.logs[0].definition_version_after
    # second attempt on the same section is the deterministic rule, not a re-rolled LLM rewrite
    assert "deterministic targeted rule" in res.logs[1].changes[0].reason
    executed = [l for l in res.logs if l.outcome != "not_run"]
    for log in executed:  # every change is logged with what/why/which cases/before-after scores
        assert log.changes and log.previous_score is not None and log.new_score is not None
        assert all(c.reason and c.addressed_cases for c in log.changes)
    # with both fixes for this section spent, the loop stops instead of repeating itself
    assert res.logs[-1].outcome == "not_run" and "no untried targeted fix" in res.logs[-1].note
    assert res.stop_reason == "no further targeted fixes available"
    assert [s["iteration"] for s in res.scores_by_iteration] == list(range(len(executed) + 1))


def test_optimizer_stops_at_threshold(hr_docs_dir):
    opt = Optimizer(patch_llm(), load_documents(hr_docs_dir), threshold=0.5, max_iterations=3)
    res = opt.optimize(make_def(), DATASET, lambda d, i: None, baseline=run_of([True, True, True, False]))
    assert res.logs == [] and "threshold" in res.stop_reason
