"""Integration tests against the REAL configured LLM provider (no mocks).

Opt-in because they are slow on CPU-only machines:
    FORGEAI_INTEGRATION=1 python -m pytest tests/integration -v -s
They use LLM_PROVIDER / LLM_MODEL / JUDGE_MODEL from backend/.env."""
from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("FORGEAI_INTEGRATION") != "1",
                                reason="set FORGEAI_INTEGRATION=1 to run against a real LLM provider")

DOC = """Harbour Office Canteen Policy

1. Opening hours
The staff canteen is open from 8:00 AM to 3:30 PM on working days. It is closed on company holidays.

2. Meal subsidy
Each employee receives a subsidy of INR 60 per lunch. Visitors pay the full price of INR 150 per lunch.
"""


@pytest.fixture
def ctx(tmp_path):
    from app.core.budget import Budget
    from app.services.llm.factory import generator_client, judge_client
    from tests.conftest import FactoryContext, get_settings, load_documents, summarize

    (tmp_path / "canteen.txt").write_text(DOC, encoding="utf-8")
    docs = load_documents(tmp_path)
    b = Budget(200, 10**7, 3600)
    return FactoryContext("it", "Answer staff questions about canteen opening hours and meal subsidies, and calculate salary tax.",
                          tmp_path, docs, [summarize(d) for d in docs], get_settings(), generator_client(b), judge_client(b), b)


def test_provider_health():
    from app.services.llm.factory import llm_health

    h = llm_health()
    assert h["generator"]["ok"], h


def test_intake_and_groundability_real(ctx):
    from app.agents.groundability import check_groundability
    from app.agents.intake import analyze_brief, build_requirements, default_clarifications

    a = analyze_brief(ctx)
    assert a.requested_capabilities and len(a.questions) <= 5
    req = build_requirements(ctx, a, default_clarifications(a))
    rep = check_groundability(ctx, req)
    statuses = {i.requirement.lower(): i.status for i in rep.items}
    tax = [s for r, s in statuses.items() if "tax" in r]
    assert tax and all(s != "supported" for s in tax), statuses  # documents cannot support tax calculation


def test_runtime_and_judge_real(ctx):
    from app.agents.generator import generate_agent
    from app.agents.groundability import apply_to_requirements, check_groundability
    from app.agents.intake import analyze_brief, build_requirements
    from app.agents.runtime import AgentRuntime
    from app.evaluators.judge import Judge
    from app.schemas.evals import EvalCase

    a = analyze_brief(ctx)
    req = build_requirements(ctx, a, [])
    rep = check_groundability(ctx, req)
    d = generate_agent(ctx, apply_to_requirements(req, rep), rep)
    assert "weather_forecast" not in {t.name for t in d.tools}
    rt = AgentRuntime(d, ctx.documents_dir, ctx.llm, docs=ctx.docs)
    ok = rt.answer("How much is the lunch subsidy for employees?")
    assert not ok.refused and "60" in ok.answer and ok.citations
    oos = rt.answer("Who won the football world cup in 2018?")
    assert oos.refused
    case = EvalCase(id="TC1", category="answerable", subcategory="single_doc", question="Lunch subsidy?",
                    expected_facts=["subsidy of INR 60 per lunch"], expected_sources=["canteen.txt"], expected_behavior="answer")
    assert Judge(ctx.judge, ctx.llm.model_id).judge(case, ok).passed
