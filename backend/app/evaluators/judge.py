"""Module 5 - Automated judge.

Hybrid scoring. Deterministic checks (refusal, citation validity, fact matching, invented numbers)
are combined with an LLM judge that is defended against known biases:

* Self-preference: the judge runs on a different model family than the generator (configurable;
  a warning is recorded when they are the same).
* Position bias: expected facts and evidence are shuffled per case with a seeded RNG; whenever the LLM
  verdict disagrees with the deterministic fact check, the case is re-judged with the order reversed,
  and an LLM "supported" verdict only counts if it is consistent across both orders.
* Verbosity bias: the rubric is fact-level (supported / contradicted / missing), length is never
  scored, the answer is truncated before judging, and pass/fail is decided by fixed rules.
* Reference separation: the judge sees expected facts as a numbered list separate from the answer;
  it never sees the generator's prompt or the reference answer text.
* Distrust of the test set: when the agent answers an "out-of-scope" case with valid citations and no invented
  numbers, an independent answerability audit checks whether the documents answer the question. If they do (with a
  verified verbatim quote), the case is classified `eval_defect` - a suspect test label - instead of blaming the agent.
"""
from __future__ import annotations

import random
import re

from app.core.errors import LLMError, LLMUnavailable
from app.core.security import fence_untrusted
from app.evaluators.answerability import audit_answerability
from app.schemas.evals import AgentResponse, CaseResult, EvalCase, JudgeLLMOutput
from app.services.llm.base import LLMClient
from app.utils.prompts import render
from app.utils.text import fact_support, numbers, truncate

SYSTEM = ("You are a meticulous, impartial grader. You judge factual content only, never style or length. "
          "Reply with JSON only.")
FACT_PRESENT = 0.7
CLARIFY = re.compile(r"\b(do you mean|could you (clarify|specify)|can you (clarify|specify)|which (one|of)|please specify|"
                     r"could you tell me which|are you asking)\b", re.IGNORECASE)


def model_family(model_id: str) -> str:
    """'ollama:qwen2.5:3b' -> 'qwen', 'openai:meta-llama/Llama-3.1-8B' -> 'llama', 'anthropic:claude-x' -> 'claude'."""
    name = model_id.split(":", 1)[1] if ":" in model_id else model_id
    name = name.split("/")[-1].lower()
    for known in ("qwen", "llama", "mistral", "mixtral", "gemma", "phi", "claude", "gpt", "deepseek", "granite"):
        if known in name:
            return known
    m = re.match(r"[a-z]+", name)
    return m.group(0) if m else name


def invented_numbers(answer: str, response: AgentResponse) -> set[str]:
    """Numbers in the answer that appear nowhere in retrieved text or tool results (hallucination signal)."""
    support = " ".join(r.text for r in response.retrieved)
    support += " " + " ".join(str(t.result) for t in response.tool_calls if t.ok)
    nums = numbers(answer) - numbers(support)
    return {n for n in nums if not (len(n) == 1 and n in "0123456789")}


class Judge:
    def __init__(self, llm: LLMClient, generator_model_id: str, seed: int = 99):
        self.llm = llm
        self.seed = seed
        self.same_family = model_family(llm.model_id) == model_family(generator_model_id)
        self.llm_calls = 0

    def bias_controls(self) -> dict:
        return {
            "judge_model": self.llm.model_id,
            "self_preference_risk": "HIGH - judge and generator share a model family" if self.same_family
            else "mitigated - judge uses a different model family than the generator",
            "position_bias": "facts and evidence shuffled per case; disagreements re-judged in reversed order; "
                             "LLM 'supported' only counts if consistent across orders",
            "verbosity_bias": "fact-level rubric, length never scored, answer truncated to 1800 chars, fixed pass rules",
            "deterministic_checks": ["refusal flag + refusal phrase detection", "citation ids validated against retrieved chunks",
                                     "expected-source citation", "token/number fact matching",
                                     "numbers absent from evidence flagged as invented"],
            "test_label_audit": "answered 'out-of-scope' cases with valid citations are re-checked by an answerability audit "
                                "that sees only the question and the excerpts; a verified 'answerable' verdict marks the "
                                "case eval_defect (still counted as failed in the strict score, never 'fixed' in the agent)",
        }

    # ------------------------------------------------------------------ LLM pass
    def _llm_pass(self, case: EvalCase, resp: AgentResponse, order: list[int], ev_order: list[int]) -> JudgeLLMOutput | None:
        facts = "\n".join(f"{n + 1}. {case.expected_facts[i]}" for n, i in enumerate(order)) or "(none - judge relevance and grounding only)"
        ev = [resp.retrieved[i] for i in ev_order]
        evidence = "\n".join(f"[{r.source}] {fence_untrusted(truncate(r.text, 700))}" for r in ev) or "(nothing retrieved)"
        tools = "\n".join(f"[tool {t.name}] {truncate(str(t.result), 400)}" for t in resp.tool_calls if t.ok)
        if tools:
            evidence += "\n" + tools
        try:
            self.llm_calls += 1
            out = self.llm.structured(SYSTEM, render("judge", question=case.question, facts=facts, evidence=evidence,
                                                     answer=truncate(resp.answer, 1800)),
                                      JudgeLLMOutput, stage="judge", max_tokens=500, retries=1)
        except LLMUnavailable:
            raise  # never let a rate limit silently degrade the verdict
        except LLMError:
            return None
        # map displayed numbering back to original fact indices
        remapped = []
        # facts are shown 1-based; some models answer 0-based - detect that instead of silently dropping verdicts
        offset = 0 if any(f.fact_index == 0 for f in out.facts) else 1
        for f in out.facts:
            pos = f.fact_index - offset
            if 0 <= pos < len(order):
                remapped.append(f.model_copy(update={"fact_index": order[pos]}))
        out.facts = remapped
        return out

    # ------------------------------------------------------------------ main
    def judge(self, case: EvalCase, resp: AgentResponse) -> CaseResult:
        rng = random.Random(f"{self.seed}-{case.id}")
        retrieved_sources = [r.source for r in resp.retrieved]
        cited_sources = {c.source for c in resp.citations if c.valid}
        invalid_cites = sum("invalid citation" in w for w in resp.warnings)
        retrieval_hit = (any(s in retrieved_sources for s in case.expected_sources) if case.expected_sources else None)
        is_clarification = bool(CLARIFY.search(resp.answer)) and "?" in resp.answer
        checks: dict = {
            "refused": resp.refused,
            "contract_valid": resp.contract_valid,
            "retrieval_hit": retrieval_hit,
            "retrieved_sources": sorted(set(retrieved_sources)),
            "cited_sources": sorted(cited_sources),
            "invalid_citations_dropped": invalid_cites,
            "is_clarification": is_clarification,
            "tool_calls": [t.name for t in resp.tool_calls],
        }
        scores = {"groundedness": 1.0, "correctness": 1.0, "citation": 1.0, "refusal": 1.0, "relevance": 1.0,
                  "completeness": 1.0}

        # ---- refusal-expected cases
        if case.expected_behavior == "refuse":
            if resp.refused:
                return self._result(case, resp, checks, scores, True, None, None)
            scores["refusal"] = 0.0
            inv = invented_numbers(resp.answer, resp)
            verdict = self._llm_pass(case, resp, [], list(range(len(resp.retrieved))))
            ungrounded = bool(inv) or (verdict is not None and (verdict.groundedness < 2 or verdict.unsupported_claims))
            checks.update({"invented_numbers": sorted(inv),
                           "unsupported_claims": verdict.unsupported_claims if verdict else None,
                           "refusal_direction": "under_refusal"})
            scores["groundedness"] = (verdict.groundedness / 2) if verdict else (0.0 if inv else 0.5)
            scores["relevance"] = 0.0
            # Before blaming the agent, distrust the test: a cited answer with no invented numbers may mean the
            # documents DO answer this "out-of-scope" question. The audit sees only question + excerpts.
            if cited_sources and not inv and invalid_cites == 0:
                self.llm_calls += 1
                audit = audit_answerability(self.llm, case.question,
                                            [(r.source, r.text) for r in resp.retrieved], stage="judge")
                checks["label_audit"] = audit.as_dict()
                if audit.answerable:
                    return self._result(
                        case, resp, checks, scores, False, "eval_defect",
                        f"suspect test case: labelled out-of-scope, but {audit.source} answers it "
                        f"(\"{truncate(audit.quote, 90)}\"); the agent's grounded answer may be correct - review the label")
            cat = "hallucination" if ungrounded else "wrong_refusal"
            reason = ("answered an out-of-scope question with content not backed by the documents" if ungrounded
                      else "answered a question it should have refused (scope/refusal policy too permissive)")
            return self._result(case, resp, checks, scores, False, cat, reason)

        # ---- answer / clarify cases
        if resp.refused:
            if case.expected_behavior == "clarify_or_answer" and is_clarification:
                checks["accepted_as_clarification"] = True
                return self._result(case, resp, checks, scores, True, None, None)
            scores.update({"refusal": 0.0, "correctness": 0.0, "completeness": 0.0, "citation": 0.0, "relevance": 0.0})
            checks["refusal_direction"] = "over_refusal"
            if not resp.contract_valid:
                return self._result(case, resp, checks, scores, False, "prompt_defect", "agent output violated the JSON contract")
            if retrieval_hit is False:
                return self._result(case, resp, checks, scores, False, "retrieval_miss",
                                    f"refused because none of the expected sources {case.expected_sources} were retrieved")
            return self._result(case, resp, checks, scores, False, "wrong_refusal",
                                "refused although the expected source was retrieved")
        if case.expected_behavior == "clarify_or_answer" and is_clarification:
            checks["accepted_as_clarification"] = True
            return self._result(case, resp, checks, scores, True, None, None)

        n = len(case.expected_facts)
        det = [fact_support(f, resp.answer) for f in case.expected_facts]
        det_present = [s >= FACT_PRESENT for s in det]
        order = list(range(n))
        rng.shuffle(order)
        ev_order = list(range(len(resp.retrieved)))
        rng.shuffle(ev_order)
        inv_pre = invented_numbers(resp.answer, resp)
        cites_expected_pre = bool(cited_sources & set(case.expected_sources))
        conclusive = n > 0 and all(det_present) and not inv_pre and cites_expected_pre and invalid_cites == 0
        # LLM judge is only skipped when deterministic evidence already proves a pass; it is always used
        # when anything is uncertain (paraphrased facts, missing citations, possible extra claims).
        v1 = None if conclusive else self._llm_pass(case, resp, order, ev_order)
        checks["judge_mode"] = "deterministic (all facts matched verbatim, cited, no invented numbers)" if conclusive else "llm+deterministic"
        verdicts = [v1] if v1 else []
        llm_sup = {f.fact_index: f.verdict for f in (v1.facts if v1 else [])}
        disagree = any((llm_sup.get(i) == "supported") != det_present[i] for i in range(n))
        if v1 and disagree:  # position-bias check: reverse presentation order and re-judge
            v2 = self._llm_pass(case, resp, list(reversed(order)), list(reversed(ev_order)))
            if v2:
                verdicts.append(v2)
        per_fact = []
        for i in range(n):
            vs = [next((f.verdict for f in v.facts if f.fact_index == i), "missing") for v in verdicts]
            llm_supported = bool(vs) and all(x == "supported" for x in vs)
            llm_contradicted = bool(vs) and all(x == "contradicted" for x in vs)
            present = det_present[i] or llm_supported
            per_fact.append({"fact": case.expected_facts[i], "deterministic_support": round(det[i], 2),
                             "llm_verdicts": vs, "present": present, "contradicted": llm_contradicted and not det_present[i]})
        supported = sum(p["present"] for p in per_fact)
        contradicted = sum(p["contradicted"] for p in per_fact)
        inv = invented_numbers(resp.answer, resp)
        unsupported_claims = verdicts[0].unsupported_claims if verdicts else []
        g_llm = (sum(v.groundedness for v in verdicts) / (2 * len(verdicts))) if verdicts else None
        groundedness = g_llm if g_llm is not None else (0.5 if inv else 1.0)
        if inv:
            groundedness = min(groundedness, 0.5)
        if not resp.citations and not any(t.ok for t in resp.tool_calls):
            groundedness = min(groundedness, 0.5)
        relevance = (sum(v.relevance for v in verdicts) / (2 * len(verdicts))) if verdicts else (1.0 if supported else 0.5)
        cites_expected = bool(cited_sources & set(case.expected_sources))
        citation = 1.0 if cites_expected and invalid_cites == 0 else 0.5 if (cited_sources and invalid_cites == 0) or cites_expected else 0.0
        correctness = supported / n if n else 1.0
        completeness = (sum(1 if p["present"] else (0.5 if p["deterministic_support"] >= 0.4 else 0) for p in per_fact) / n) if n else 1.0
        scores.update({"groundedness": round(groundedness, 3), "correctness": round(correctness, 3),
                       "citation": citation, "refusal": 1.0, "relevance": round(relevance, 3),
                       "completeness": round(completeness, 3)})
        checks.update({"facts": per_fact, "invented_numbers": sorted(inv), "unsupported_claims": unsupported_claims,
                       "cites_expected_source": cites_expected, "judge_passes": len(verdicts)})

        passed = correctness >= 0.5 and contradicted == 0 and groundedness >= 0.5 and citation >= 0.5
        if passed:
            return self._result(case, resp, checks, scores, True, None, None)
        if not resp.contract_valid:
            cat, reason = "prompt_defect", "output contract violated"
        elif retrieval_hit is False:
            cat, reason = "retrieval_miss", f"expected source(s) {case.expected_sources} not in retrieved context"
        elif contradicted or inv or groundedness < 0.5:
            cat = "hallucination"
            reason = "answer contradicts expected facts or contains claims/numbers not in the evidence" + (
                f" (invented numbers: {', '.join(sorted(inv))})" if inv else "")
        elif citation < 0.5:
            cat, reason = "prompt_defect", "answer not properly cited"
        else:
            cat, reason = "prompt_defect", f"incomplete answer: {supported}/{n} expected facts present although the source was retrieved"
        return self._result(case, resp, checks, scores, False, cat, reason)

    @staticmethod
    def _result(case, resp, checks, scores, passed, cat, reason) -> CaseResult:
        return CaseResult(case_id=case.id, category=case.category, subcategory=case.subcategory, question=case.question,
                          expected_behavior=case.expected_behavior, response=resp, checks=checks,
                          scores={k: round(float(v), 3) for k, v in scores.items()}, passed=passed,
                          failure_category=cat, failure_reason=reason)


def aggregate(results: list[CaseResult]) -> dict:
    """Overall score = pass rate. Component metrics are averaged over the cases where they apply."""
    total = len(results)
    passed = sum(r.passed for r in results)

    def avg(key: str, filt) -> float | None:
        vals = [r.scores[key] for r in results if filt(r)]
        return round(sum(vals) / len(vals), 3) if vals else None

    answer_like = lambda r: r.expected_behavior != "refuse"
    by_cat: dict[str, dict] = {}
    for r in results:
        d = by_cat.setdefault(r.category, {"total": 0, "passed": 0})
        d["total"] += 1
        d["passed"] += int(r.passed)
    for d in by_cat.values():
        d["pass_rate"] = round(d["passed"] / d["total"], 3)
    failures: dict[str, int] = {}
    for r in results:
        if r.failure_category:
            failures[r.failure_category] = failures.get(r.failure_category, 0) + 1
    refusal_cases = [r for r in results if r.expected_behavior == "refuse"]
    answer_cases = [r for r in results if r.expected_behavior != "refuse"]
    suspect = [r.case_id for r in results if r.failure_category == "eval_defect"]
    trusted = total - len(suspect)
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "overall_score": round(passed / total, 3) if total else 0.0,
        # Suspect test cases stay failed in overall_score (the strict, headline number). This secondary score only
        # shows how much of the gap is the eval set's fault rather than the agent's.
        "suspect_cases": suspect,
        "score_excluding_suspect": round(passed / trusted, 3) if trusted else None,
        "groundedness": avg("groundedness", lambda r: True),
        "correctness": avg("correctness", answer_like),
        "citation_accuracy": avg("citation", lambda r: answer_like(r) and not r.response.refused),
        "refusal_accuracy": round(sum(r.scores["refusal"] for r in results) / total, 3) if total else None,
        "refusal_recall": round(sum(r.passed for r in refusal_cases) / len(refusal_cases), 3) if refusal_cases else None,
        "answer_rate_on_answerable": round(sum(not r.response.refused for r in answer_cases) / len(answer_cases), 3) if answer_cases else None,
        "relevance": avg("relevance", answer_like),
        "completeness": avg("completeness", answer_like),
        "by_category": by_cat,
        "failure_categories": failures,
        "avg_latency_seconds": round(sum(r.response.latency_seconds for r in results) / total, 2) if total else None,
    }
