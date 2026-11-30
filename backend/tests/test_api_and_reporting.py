"""REST API (health, validation, uploads, lifecycle, artifacts) and report generation."""
import io
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.reporting import build_final_report, final_report_md
from app.services.storage import get_storage


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    deep = client.get("/api/health?deep=true").json()
    assert deep["llm_ready"] is False and "No LLM provider configured" in deep["llm"]["generator"]["hint"]


def test_create_run_validation(client):
    r = client.post("/api/runs", json={"brief": "too short"})
    assert r.status_code == 422 and r.json()["error"] == "validation_failed"
    assert client.post("/api/runs", json={}).status_code == 422


def create(client):
    r = client.post("/api/runs", json={"brief": "Build an assistant that answers canteen questions for office staff.",
                                       "auto_answer": True, "require_approval": False})
    assert r.status_code == 201
    return r.json()["id"]


def test_upload_validation_and_listing(client):
    rid = create(client)
    r = client.post(f"/api/runs/{rid}/documents", files=[("files", ("bad.exe", b"MZ", "application/octet-stream"))])
    assert r.status_code == 422 and "Unsupported file type" in r.json()["details"]["rejected"][0]["reason"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("menu.txt", "The canteen opens at 8 AM.")
        zf.writestr("../escape.txt", "nope")
    r = client.post(f"/api/runs/{rid}/documents", files=[
        ("files", ("policy.txt", b"Lunch subsidy is INR 60.", "text/plain")),
        ("files", ("docs.zip", buf.getvalue(), "application/zip")),
    ])
    assert r.status_code == 200
    assert sorted(f["filename"] for f in r.json()["files"]) == ["menu.txt", "policy.txt"]
    assert sorted(client.get(f"/api/runs/{rid}/documents").json()["files"]) == ["menu.txt", "policy.txt"]


def test_start_requires_documents(client):
    rid = create(client)
    r = client.post(f"/api/runs/{rid}/start")
    assert r.status_code == 422


def test_run_without_llm_fails_with_setup_message(client):
    rid = create(client)
    client.post(f"/api/runs/{rid}/documents", files=[("files", ("p.txt", b"The canteen opens at 8 AM on working days.", "text/plain"))])
    assert client.post(f"/api/runs/{rid}/start").status_code == 202
    for _ in range(100):
        st = client.get(f"/api/runs/{rid}/status").json()
        if st["status"] == "failed":
            break
        time.sleep(0.1)
    assert st["status"] == "failed"
    assert "No LLM provider configured" in st["error"]  # helpful setup error, never fake output
    stages = {s["key"]: s["status"] for s in st["stages"]}
    assert stages["ingestion"] == "completed" and stages["requirements"] == "failed"
    assert stages["generation"] == "pending"  # later stages are never shown as done


def test_state_machine_conflicts(client):
    rid = create(client)
    assert client.post(f"/api/runs/{rid}/clarifications", json={"answers": []}).status_code == 409
    assert client.post(f"/api/runs/{rid}/approve", json={"approved": True}).status_code == 409


def test_not_found_and_artifacts(client):
    assert client.get("/api/runs/run-doesnotexist/status").status_code == 404
    assert client.get("/api/runs/bad id!/status").status_code in (404, 422)
    rid = create(client)
    get_storage().put_text(rid, "final_report.md", "# Report")
    arts = client.get(f"/api/runs/{rid}/artifacts").json()
    assert {"path": "final_report.md", "bytes": 8} in arts
    assert client.get(f"/api/runs/{rid}/artifacts/final_report.md").text == "# Report"
    assert client.get(f"/api/runs/{rid}/artifacts/..%2F..%2Fsecret").status_code in (404, 422)
    z = client.get(f"/api/runs/{rid}/download")
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    assert f"{rid}/final_report.md" in zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert client.get(f"/api/runs/{rid}/report").status_code == 404
    assert client.post("/api/agents/run-nope/chat", json={"message": "hi"}).status_code == 404
    assert client.post(f"/api/agents/{rid}/chat", json={"message": ""}).status_code == 422


def test_dashboard_and_tools(client):
    d = client.get("/api/dashboard").json()
    assert d["total_runs"] >= 1 and "recent" in d
    assert len(client.get("/api/tools").json()) == 4


def test_final_report_is_honest():
    from app.schemas.agent import AgentDefinition
    from app.schemas.evals import AgentResponse, CaseResult, EvalDataset, EvalRun, IterationLog
    from app.schemas.requirements import GroundabilityReport, Requirements
    from tests.test_runtime import make_def

    fail = CaseResult(case_id="TC002", category="answerable", subcategory="single_doc", question="q?", expected_behavior="answer",
                      response=AgentResponse(answer="wrong"), checks={}, scores={}, passed=False,
                      failure_category="hallucination", failure_reason="invented number")
    ok = fail.model_copy(update={"case_id": "TC001", "passed": True, "failure_category": None})
    metrics = {"total": 2, "passed": 1, "failed": 1, "overall_score": 0.5, "groundedness": 0.75, "correctness": 0.5,
               "citation_accuracy": 1.0, "refusal_accuracy": 1.0, "relevance": 1.0, "completeness": 0.5,
               "by_category": {"answerable": {"total": 2, "passed": 1, "pass_rate": 0.5}},
               "failure_categories": {"hallucination": 1}}
    run = EvalRun(iteration=0, definition_version=0, results=[ok, fail], metrics=metrics)
    req = Requirements(agent_name="A", purpose="p", brief="b", scope="s", target_audience="t", tone="t", requested_capabilities=[],
                       supported_topics=[], must_answer_topics=[], must_refuse_topics=[], document_coverage=[])
    g = GroundabilityReport(items=[], supported=0, partial=0, unsupported=1, summary="1 unsupported")
    rep = build_final_report(run_id="r", req=req, ground=g, definition=make_def(), dataset=EvalDataset(cases=[], distribution={}, generation_report={}),
                             runs=[run], best_run=run, logs=[], stop_reason="max iterations reached",
                             scores=[{"iteration": 0, "version": 0, "score": 0.5, "kept": True, "metrics": metrics}],
                             budget={"llm_calls": 3, "total_tokens": 100, "elapsed_seconds": 60},
                             judge_controls={"self_preference_risk": "mitigated"}, models={"generator": "g", "judge": "j"})
    assert rep["final_score"] == 0.5 and rep["remaining_failures"][0]["case_id"] == "TC002"
    assert any("hallucination" in w for w in rep["why_it_still_fails"])
    md = final_report_md(rep)
    assert "50.0%" in md and "TC002" in md and "What still fails and why" in md
    assert isinstance(AgentDefinition.model_validate(make_def().model_dump()), AgentDefinition)
    assert IterationLog  # schema import sanity


def test_runs_restored_from_storage_snapshot():
    from app.models.db import RunRecord, session_scope
    from app.services import run_state as rs

    rec = rs.create_run("Restore me: an assistant for testing restore.", {})
    rs.set_status(rec.id, "completed")
    rs.snapshot(rec.id)
    rs.delete_run(rec.id)  # simulate an ephemeral database being wiped
    assert rec.id in rs.restore_from_storage()
    with session_scope() as s:
        assert s.get(RunRecord, rec.id).status == "completed"
