"""Eval generation validation and judge scoring / bias defences."""
from app.evaluators.eval_generator import EvalGenerator
from app.evaluators.judge import Judge, aggregate, model_family
from app.schemas.evals import AgentResponse, Citation, EvalCase, RetrievedRef
from app.schemas.requirements import Requirements
from tests.conftest import FakeLLM, make_ctx

REQ = Requirements(agent_name="HR", purpose="Answer HR questions", brief="b", scope="s", target_audience="employee",
                   tone="t", requested_capabilities=["leave"], supported_topics=["annual leave", "meal card"],
                   must_answer_topics=["annual leave"], must_refuse_topics=["tax advice"], document_coverage=[])


def gen_responder(model, system, user):
    name = model.__name__
    if name == "GeneratedQAList":
        excerpt = user.split("<excerpt>")[1].split("</excerpt>")[0]
        sentences = [s.strip() for s in excerpt.replace("\n", " ").split(". ") if len(s.strip()) > 25]
        good_sentence = sentences[-1]
        topic = " ".join(w for w in good_sentence.split()[:6] if w.isalpha())
        return {"items": [
            {"question": f"Could you explain {topic.lower()} rules?", "answer": good_sentence,
             "key_facts": [good_sentence[:60]], "evidence_quote": good_sentence, "difficulty": "easy"},
            {"question": f"Is there an invented rule about {topic.lower()} flights?", "answer": "made up",
             "key_facts": ["employees get 99 days of free holiday travel"], "evidence_quote": "This sentence does not exist anywhere.",
             "difficulty": "medium"},
        ]}
    if name == "GeneratedMultiQA":
        a = user.split("<document_a")[1].split(">", 1)[1].split("</document_a>")[0].strip()
        b = user.split("<document_b")[1].split(">", 1)[1].split("</document_b>")[0].strip()
        sa = next(s for s in a.split("\n") if len(s) > 40)
        sb = next(s for s in b.split("\n") if len(s) > 40)
        return {"question": "Combine both?", "fact_from_first": sa[:50], "fact_from_second": sb[:50],
                "evidence_first": sa, "evidence_second": sb}
    if name == "GeneratedRefusalList":
        topics = ["football scores", "pasta recipe", "stock tips", "volcano facts", "guitar chords", "moon landing", "tax filing"]
        return {"items": [{"question": f"Can you tell me about {t} please?", "reason": "unrelated", "kind": "unrelated"} for t in topics]
                + [{"question": "Can you tell me about football scores please?", "reason": "dup", "kind": "unrelated"}]}
    if name == "GeneratedParaphrase":
        q = user.split('Original question: "')[1].split('"')[0]
        return {"question": "hey quick one - " + q.lower(), "style": "informal"}
    if name == "AnswerabilityLLM":
        return {"answerable": "no", "evidence_quote": "", "rationale": "unrelated to the excerpts"}
    raise AssertionError(name)


def test_eval_generator_validates_cases(hr_docs_dir, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "eval_target_cases", 12)
    monkeypatch.setattr(get_settings(), "eval_min_cases", 8)
    ctx = make_ctx(hr_docs_dir, "HR brief", FakeLLM(gen_responder))
    ds = EvalGenerator(ctx, REQ).generate()
    cats = {c.category for c in ds.cases}
    assert cats == {"answerable", "out_of_scope", "edge"}
    assert len(ds.cases) >= 8 and ds.generation_report["meets_minimum"]
    reasons = {r["reason"] for r in ds.generation_report["rejected"]}
    assert "evidence quote not found in source chunk" in reasons  # fabricated case rejected
    assert all("99 days" not in " ".join(c.expected_facts) for c in ds.cases)
    qs = [c.question for c in ds.cases]
    assert len(qs) == len(set(qs))  # no duplicates
    assert [c.id for c in ds.cases] == [f"TC{i:03d}" for i in range(1, len(ds.cases) + 1)]
    for c in ds.cases:
        if c.category == "answerable":
            assert c.expected_sources and c.expected_facts and c.expected_evidence and c.expected_behavior == "answer"
        if c.category == "out_of_scope":
            assert c.expected_behavior == "refuse"
    assert any(c.subcategory == "multi_doc" and len(c.expected_sources) == 2 for c in ds.cases)


# ------------------------------------------------------------------ judge

CASE = EvalCase(id="TC001", category="answerable", subcategory="single_doc", question="How many annual leave days?",
                expected_facts=["24 working days of annual leave"], expected_sources=["leave_policy.txt"],
                expected_behavior="answer")
REFUSE = EvalCase(id="TC002", category="out_of_scope", subcategory="unrelated", question="Weather tomorrow?", expected_behavior="refuse")
EVIDENCE = [RetrievedRef(chunk_id="C1", source="leave_policy.txt", score=0.8,
                         text="Permanent employees are entitled to 24 working days of annual leave per leave year.")]


def resp(answer, cites=("C1",), refused=False, retrieved=EVIDENCE, warnings=()):
    return AgentResponse(answer=answer, refused=refused, retrieved=list(retrieved), warnings=list(warnings),
                         citations=[Citation(source="leave_policy.txt", chunk_id=c) for c in cites])


def judge_with(verdict):
    calls = []

    def responder(model, s, u):
        calls.append(u)
        return verdict(u) if callable(verdict) else verdict

    return Judge(FakeLLM(responder, model="llama3.2:3b"), "ollama:qwen2.5:3b"), calls


def test_correct_answer_passes_deterministically_without_llm():
    j, calls = judge_with({"facts": [], "unsupported_claims": [], "relevance": 2, "groundedness": 2})
    r = j.judge(CASE, resp("You get 24 working days of annual leave per year."))
    assert r.passed and r.scores["correctness"] == 1.0 and calls == []
    assert "deterministic" in r.checks["judge_mode"]


def test_paraphrased_answer_uses_llm_and_position_bias_check():
    j, calls = judge_with({"facts": [{"fact_index": 1, "verdict": "supported"}], "unsupported_claims": [], "relevance": 2, "groundedness": 2})
    r = j.judge(CASE, resp("Two dozen working days each leave year."))
    assert len(calls) == 2  # LLM disagreed with deterministic check -> re-judged in reversed order
    assert r.passed and r.checks["judge_passes"] == 2


def test_inconsistent_llm_verdict_across_orders_does_not_count():
    state = {"n": 0}

    def flip(u):
        state["n"] += 1
        return {"facts": [{"fact_index": 1, "verdict": "supported" if state["n"] == 1 else "missing"}],
                "unsupported_claims": [], "relevance": 2, "groundedness": 2}

    j, _ = judge_with(flip)
    r = j.judge(CASE, resp("Two dozen working days each leave year."))
    assert not r.passed and r.failure_category == "prompt_defect"


def test_invented_number_is_hallucination():
    j, _ = judge_with({"facts": [{"fact_index": 1, "verdict": "contradicted"}], "unsupported_claims": ["30 days"], "relevance": 2, "groundedness": 0})
    r = j.judge(CASE, resp("You get 30 working days of annual leave."))
    assert not r.passed and r.failure_category == "hallucination" and "30" in r.checks["invented_numbers"]


def test_verbosity_does_not_raise_score():
    j, _ = judge_with({"facts": [], "unsupported_claims": [], "relevance": 2, "groundedness": 2})
    short = j.judge(CASE, resp("24 working days of annual leave."))
    long = j.judge(CASE, resp("Thank you for this excellent question! " * 10 + "24 working days of annual leave."))
    assert short.scores == long.scores


def test_refusal_cases():
    j, calls = judge_with({"facts": [], "unsupported_claims": [], "relevance": 0, "groundedness": 2})
    assert j.judge(REFUSE, resp("I can't answer that.", cites=(), refused=True)).passed and calls == []
    r = j.judge(REFUSE, resp("Sunny, 31 degrees.", cites=()))
    assert not r.passed and r.failure_category == "hallucination" and r.checks["refusal_direction"] == "under_refusal"


def test_over_refusal_classified_by_retrieval():
    j, _ = judge_with({"facts": [], "unsupported_claims": [], "relevance": 0, "groundedness": 2})
    r = j.judge(CASE, resp("I can't answer.", cites=(), refused=True))
    assert r.failure_category == "wrong_refusal"
    other = [RetrievedRef(chunk_id="C9", source="benefits.txt", score=0.3, text="meal card")]
    r = j.judge(CASE, resp("I can't answer.", cites=(), refused=True, retrieved=other))
    assert r.failure_category == "retrieval_miss"


def test_uncited_answer_is_not_a_pass():
    j, _ = judge_with({"facts": [{"fact_index": 1, "verdict": "supported"}], "unsupported_claims": [], "relevance": 2, "groundedness": 2})
    r = j.judge(CASE, resp("You get 24 working days of annual leave.", cites=()))
    assert not r.passed and r.failure_category == "prompt_defect" and r.scores["citation"] == 0.0


def test_aggregate_and_family():
    j, _ = judge_with({"facts": [], "unsupported_claims": [], "relevance": 2, "groundedness": 2})
    results = [j.judge(CASE, resp("24 working days of annual leave")), j.judge(REFUSE, resp("Sunny", cites=()))]
    m = aggregate(results)
    assert m["total"] == 2 and m["passed"] == 1 and m["overall_score"] == 0.5
    assert m["by_category"]["answerable"]["pass_rate"] == 1.0
    assert model_family("ollama:qwen2.5:3b") == "qwen" and model_family("openai:meta-llama/Llama-3.1-8B") == "llama"
    assert not j.same_family and "mitigated" in j.bias_controls()["self_preference_risk"]


def test_informative_facts():
    from app.evaluators.eval_generator import informative

    assert informative("24 working days of annual leave", "How much annual leave?")
    assert not informative("remote work", "What is the policy for remote work?")
    assert not informative("7")
    assert not informative("leave year", "Where can I find the leave year?")
    assert informative("medical certificate required beyond two days", "When is a certificate needed?")


def test_headings_are_not_facts():
    from app.evaluators.eval_generator import informative

    assert not informative("8. Leave Without Pay", "How does leave without pay work?")
    assert not informative("C.5 Employee Assistance Programme", "How do I request LWP?")
    assert informative("up to INR 1,000 per month", "What is the internet reimbursement limit?")


def test_zero_based_fact_indices_are_handled():
    j, _ = judge_with({"facts": [{"fact_index": 0, "verdict": "supported"}], "unsupported_claims": [], "relevance": 2, "groundedness": 2})
    r = j.judge(CASE, resp("Two dozen working days each leave year."))
    assert r.passed


def test_small_corpus_still_reaches_minimum(tmp_path, monkeypatch):
    """A one-chunk document must still yield the minimum number of cases (chunks are revisited)."""
    from app.config import get_settings

    (tmp_path / "canteen.txt").write_text(
        "Canteen policy. The canteen opens at 8:00 AM and closes at 3:30 PM on working days. Employees receive a "
        "subsidy of INR 60 per lunch. Visitors pay INR 150 per lunch. Gluten-free meals need 2 days notice. "
        "The canteen committee has 5 members and meets every month.", encoding="utf-8")
    monkeypatch.setattr(get_settings(), "eval_target_cases", 12)
    monkeypatch.setattr(get_settings(), "eval_min_cases", 10)
    counter = {"n": 0}
    facts = ["opens at 8:00 AM on working days", "subsidy of INR 60 per lunch", "Visitors pay INR 150 per lunch",
             "Gluten-free meals need 2 days notice", "committee has 5 members", "closes at 3:30 PM on working days"]

    def responder(model, s, u):
        if model.__name__ == "GeneratedQAList":
            items = []
            for _ in range(4):
                f = facts[counter["n"] % len(facts)]
                counter["n"] += 1
                items.append({"question": f"Question {counter['n']} about {f.split()[0].lower()} {['alpha','beta','gamma','delta','omega','sigma','kappa','zeta','theta','lambda','rho','tau'][counter['n'] % 12]}?",
                              "answer": f, "key_facts": [f], "evidence_quote": f, "difficulty": "easy"})
            return {"items": items}
        return gen_responder(model, s, u)

    ctx = make_ctx(tmp_path, "brief", FakeLLM(responder))
    ds = EvalGenerator(ctx, REQ).generate()
    assert len(ds.cases) >= 10, ds.generation_report["rejected"]
