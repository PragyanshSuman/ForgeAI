"""Intake, groundability guard, tool selection and agent generation with a scripted LLM."""
import pytest
from pydantic import ValidationError

from app.agents.generator import generate_agent
from app.agents.groundability import apply_to_requirements, check_groundability
from app.agents.intake import analyze_brief, build_requirements, default_clarifications
from app.agents.tool_selector import select_tools
from app.schemas.agent import AgentDefinition, PROMPT_SECTION_ORDER
from app.schemas.requirements import Clarification, Requirements
from tests.conftest import FakeLLM, make_ctx

HR_BRIEF = "Build an HR assistant that answers company leave policies and provides salary tax calculations for employees."


def hr_responder(model, system, user):
    name = model.__name__
    if name == "IntakeAnalysis":
        return {
            "agent_name": "HR Helper", "purpose": "Answer HR questions", "audience": "employees", "tone": "professional",
            "requested_capabilities": ["leave policies", "salary tax calculation"],
            "missing_information": ["annual leave entitlement is not stated"],  # false claim - corpus states it
            "questions": [
                {"question": "How many days of annual leave do permanent employees get?", "why": "x", "suggested_answer": "24"},
                {"question": "Should the assistant also answer questions from contractors?", "why": "audience", "suggested_answer": "No"},
                {"question": "Should the assistant also answer questions from contractors?", "why": "dup", "suggested_answer": "No"},
            ] + [{"question": f"Should topic {i} be refused or answered?", "why": "scope", "suggested_answer": "answer"} for i in range(6)],
        }
    if name == "RequirementsDraft":
        return {
            "agent_name": "HR Helper", "purpose": "Answer HR leave questions", "scope": "Leave policy only.",
            "target_audience": "employees", "tone": "professional",
            "supported_topics": ["annual leave", "sick leave", "meal card"],
            "must_answer_topics": ["annual leave", "sick leave"],
            "must_refuse_topics": ["sick leave medical certificate", "stock market tips"],  # first one is covered: model error
            "assumptions": [], "acceptance_criteria": ["cites sources"],
        }
    if name == "GroundabilityVerdictLLM":
        req = user.split('Requirement: "')[1].split('"')[0]
        if "tax" in req:
            # the model lies: claims support with a fabricated quote
            return {"status": "supported", "rationale": "covered", "evidence_quotes": ["Income tax is deducted at 30% for all staff."]}
        return {"status": "supported", "rationale": "covered",
                "evidence_quotes": ["Permanent employees are entitled to 24 working days of annual leave per leave year."]}
    if name == "ToolSelectionLLM":
        return {"tools": [{"name": "weather_forecast", "needed": True, "reason": "employees travel"},
                          {"name": "calculator", "needed": True, "reason": "salary tax calculation"},
                          {"name": "csv_lookup", "needed": True, "reason": "lookups"},
                          {"name": "current_datetime", "needed": False, "reason": "not needed"}]}
    if name == "AgentDraftLLM":
        return {"description": "HR assistant", "role": "You answer HR questions.", "scope": "Leave.",
                "audience_tone": "Professional.", "domain_guidance": ["Quote exact day counts", "State conditions"],
                "refusal_policy": "Refuse when not in excerpts.", "limitations": "No payroll\nNo tax",
                "refusal_message": "I can't help with that."}
    raise AssertionError(f"unexpected model {name}")


@pytest.fixture
def hr_ctx(hr_docs_dir):
    return make_ctx(hr_docs_dir, HR_BRIEF, FakeLLM(hr_responder))


def test_intake_filters_questions(hr_ctx):
    a = analyze_brief(hr_ctx)
    qs = [q.question for q in a.questions]
    assert len(qs) <= 5
    assert "How many days of annual leave do permanent employees get?" not in qs  # answerable from documents
    assert qs.count("Should the assistant also answer questions from contractors?") == 1  # deduplicated
    assert a.missing_information == []  # false "not stated" claim discarded


def test_requirements_and_refusal_validation(hr_ctx):
    a = analyze_brief(hr_ctx)
    req = build_requirements(hr_ctx, a, default_clarifications(a))
    assert all(c.answered_by == "default" for c in req.clarifications)
    assert "sick leave medical certificate" not in req.must_refuse_topics  # covered by docs -> removed
    assert "stock market tips" in req.must_refuse_topics
    assert any("Removed 'sick leave medical certificate'" in x for x in req.assumptions)
    assert {d.document for d in req.document_coverage} == {"leave_policy.txt", "benefits.txt"}


def test_requester_answer_keeps_refusal(hr_ctx):
    a = analyze_brief(hr_ctx)
    clar = [Clarification(question="What to refuse?", answer="Refuse anything about sick leave medical certificate rules",
                          answered_by="requester")]
    req = build_requirements(hr_ctx, a, clar)
    assert "sick leave medical certificate" in req.must_refuse_topics


def test_groundability_flags_salary_tax(hr_ctx):
    a = analyze_brief(hr_ctx)
    req = build_requirements(hr_ctx, a, [])
    report = check_groundability(hr_ctx, req)
    by = {i.requirement: i for i in report.items}
    assert by["leave policies"].status == "supported" and by["leave policies"].verified_quotes == 1
    tax = by["salary tax calculation"]
    assert tax.status == "unsupported"  # fabricated quote caught deterministically
    assert tax.unverified_quotes == 1 and tax.status_overridden
    req = apply_to_requirements(req, report)
    assert req.unsupported_requirements == ["salary tax calculation"]
    assert any("salary tax calculation" in t for t in req.must_refuse_topics)


def test_behavioural_requirement_not_sent_to_llm(hr_docs_dir):
    calls = []

    def responder(model, s, u):
        calls.append(model.__name__)
        return hr_responder(model, s, u)

    ctx = make_ctx(hr_docs_dir, HR_BRIEF, FakeLLM(responder))
    req = Requirements(agent_name="x", purpose="x", brief="x", scope="x", target_audience="x", tone="x",
                       requested_capabilities=["cite the source documents"], supported_topics=[], must_answer_topics=[],
                       must_refuse_topics=[], document_coverage=[])
    rep = check_groundability(ctx, req)
    assert rep.items[0].status == "supported" and rep.items[0].satisfied_by_tool == "output_contract"
    assert "GroundabilityVerdictLLM" not in calls


def test_tool_selection_guard(hr_ctx):
    a = analyze_brief(hr_ctx)
    req = build_requirements(hr_ctx, a, [])
    tools, rejected = select_tools(hr_ctx, req)
    names = {t.name for t in tools}
    assert "weather_forecast" not in names  # HR agent with a weather tool is a factory defect
    assert "csv_lookup" not in names  # no CSV supplied
    assert "calculator" in names  # brief explicitly asks for calculations
    rej = {r["name"]: r["reason"] for r in rejected}
    assert "relevance guard" in rej["weather_forecast"] and "no CSV" in rej["csv_lookup"]


def test_csv_tool_attached_for_catalogue(spares_docs_dir):
    def responder(model, s, u):
        if model.__name__ == "ToolSelectionLLM":
            return {"tools": [{"name": n, "needed": False, "reason": "-"} for n in
                              ("csv_lookup", "calculator", "weather_forecast", "current_datetime")]}
        raise AssertionError

    brief = "Help procurement staff search the spare parts catalogue and look up part prices and supplier details."
    ctx = make_ctx(spares_docs_dir, brief, FakeLLM(responder))
    req = Requirements(agent_name="x", purpose="search catalogue", brief=brief, scope="x", target_audience="x", tone="x",
                       requested_capabilities=["search the spare parts catalogue"], supported_topics=[],
                       must_answer_topics=[], must_refuse_topics=[], document_coverage=[])
    tools, _ = select_tools(ctx, req)
    assert [t.name for t in tools] == ["csv_lookup"]
    assert tools[0].config == {"files": ["catalogue.csv"]}


def test_generate_agent_definition(hr_ctx):
    a = analyze_brief(hr_ctx)
    req = build_requirements(hr_ctx, a, [])
    rep = check_groundability(hr_ctx, req)
    req = apply_to_requirements(req, rep)
    d = generate_agent(hr_ctx, req, rep)
    assert set(PROMPT_SECTION_ORDER) <= set(d.prompt_sections)
    assert "salary tax calculation" in d.prompt_sections["scope"]
    assert "untrusted" in d.prompt_sections["grounding_rules"]
    assert d.prompt_sections["domain_guidance"].startswith("- Quote exact")  # list coerced to bullets
    assert d.system_prompt.startswith("## ROLE") and "## OUTPUT FORMAT" in d.system_prompt
    assert any("salary tax" in x for x in d.limitations)
    assert d.documents == ["benefits.txt", "leave_policy.txt"]
    # round-trips through JSON
    assert AgentDefinition.model_validate_json(d.model_dump_json()).system_prompt == d.system_prompt


def test_definition_validation_rejects_missing_sections():
    with pytest.raises(ValidationError):
        AgentDefinition(agent_id="a", name="n", description="d", target_audience="t", tone="t", scope="s",
                        prompt_sections={"role": "x"})


def test_question_shaped_refusal_topics_removed(hr_ctx):
    from app.agents.intake import _is_question_or_meta

    assert _is_question_or_meta("What is the leave encashment policy?")
    assert _is_question_or_meta("Maximum length of the assistant's responses")
    assert not _is_question_or_meta("Personal tax advice")
