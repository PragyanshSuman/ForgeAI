"""Factory run endpoints."""
from __future__ import annotations

import mimetypes
from pathlib import PurePosixPath

from fastapi import APIRouter, File, Response, UploadFile, status

from app.config import get_settings
from app.core.errors import ConflictError, ForgeError, NotFoundError, ValidationFailed
from app.schemas.api import ApproveRequest, ClarificationsRequest, CreateRunRequest, UploadResult
from app.schemas.requirements import Clarification, IntakeAnalysis, Requirements
from app.services import executor
from app.services import run_state as rs
from app.services.ingestion import expand_upload
from app.services.pipeline import FactoryPipeline
from app.services.reporting import requirements_md
from app.services.storage import get_storage

router = APIRouter(prefix="/api/runs", tags=["runs"])


def _json_or_none(run_id: str, rel: str):
    store = get_storage()
    return store.get_json(run_id, rel) if store.exists(run_id, rel) else None


@router.post("", status_code=status.HTTP_201_CREATED, summary="Create a factory run from a brief")
def create_run(body: CreateRunRequest) -> dict:
    rec = rs.create_run(body.brief, {"auto_answer": body.auto_answer, "require_approval": body.require_approval,
                                     "auto_approve": body.auto_approve})
    get_storage().put_text(rec.id, "brief.txt", body.brief + "\n")
    return rs.to_dict(rs.get_run(rec.id))


@router.get("", summary="List factory runs")
def list_runs(limit: int = 100) -> list[dict]:
    return [rs.to_dict(r) | {"events": []} for r in rs.list_runs(min(max(limit, 1), 500))]


@router.get("/{run_id}", summary="Run details")
def get_run(run_id: str) -> dict:
    return rs.to_dict(rs.get_run(run_id))


@router.delete("/{run_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a run and its artifacts")
def delete_run(run_id: str) -> Response:
    rec = rs.get_run(run_id)
    if executor.is_active(run_id):
        raise ConflictError("run is executing; wait for it to finish")
    if rec.source == "demo":
        raise ConflictError("demo runs are read-only")
    get_storage().delete_run(run_id)
    rs.delete_run(run_id)
    return Response(status_code=204)


@router.post("/{run_id}/documents", response_model=UploadResult, summary="Upload documents (PDF, DOCX, TXT, MD, CSV or ZIP)")
async def upload_documents(run_id: str, files: list[UploadFile] = File(...)) -> UploadResult:
    rec = rs.get_run(run_id)
    if rec.status not in ("created", "failed"):
        raise ConflictError(f"documents can only be added before the run starts (status: {rec.status})")
    s = get_settings()
    store = get_storage()
    existing = [p for p in store.list(run_id) if p.startswith("documents/")]
    saved, rejected = [], []
    for uf in files:
        data = await uf.read(s.max_upload_mb * 1024 * 1024 + 1)
        try:
            for name, content in expand_upload(uf.filename or "upload", data):
                if len(existing) + len(saved) >= s.max_files_per_run:
                    raise ValidationFailed(f"maximum {s.max_files_per_run} documents per run")
                store.put(run_id, f"documents/{name}", content)
                saved.append({"filename": name, "bytes": len(content)})
        except ForgeError as e:
            rejected.append({"filename": uf.filename or "upload", "reason": e.message})
    if not saved and rejected:
        raise ValidationFailed("no files accepted", details={"rejected": rejected})
    rs.event(run_id, "ingestion", f"uploaded {len(saved)} file(s)" + (f", rejected {len(rejected)}" if rejected else ""))
    return UploadResult(run_id=run_id, files=saved, rejected=rejected)


@router.get("/{run_id}/documents", summary="List uploaded documents")
def list_documents(run_id: str) -> dict:
    rs.get_run(run_id)
    store = get_storage()
    files = [p.split("/", 1)[1] for p in store.list(run_id) if p.startswith("documents/")]
    return {"files": files, "summaries": _json_or_none(run_id, "documents_summary.json")}


@router.post("/{run_id}/start", status_code=status.HTTP_202_ACCEPTED, summary="Start the factory (runs in background)")
def start_run(run_id: str) -> dict:
    rec = rs.get_run(run_id)
    if executor.is_active(run_id) or rec.status in ("running", "queued"):
        raise ConflictError("run is already executing")
    if rec.status not in ("created", "failed"):
        raise ConflictError(f"cannot start a run in status '{rec.status}'")
    if not any(p.startswith("documents/") for p in get_storage().list(run_id)):
        raise ValidationFailed("upload at least one document before starting")
    if rec.status == "failed":  # restart from scratch
        rs.update(run_id, error=None, stages=[{"key": k, "label": l, "status": "pending", "message": None,
                                                "started_at": None, "finished_at": None, "progress": None}
                                               for k, l in rs.STAGES])
    executor.submit(run_id, lambda: FactoryPipeline(run_id).phase_intake())
    return rs.to_dict(rs.get_run(run_id))


@router.get("/{run_id}/status", summary="Poll run status and per-stage progress")
def run_status(run_id: str) -> dict:
    d = rs.to_dict(rs.get_run(run_id))
    d["active"] = executor.is_active(run_id)
    return d


@router.get("/{run_id}/requirements", summary="Intake analysis, clarifying questions, requirements and groundability")
def get_requirements(run_id: str) -> dict:
    rec = rs.get_run(run_id)
    store = get_storage()
    return {
        "status": rec.status,
        "brief": rec.brief,
        "intake_analysis": _json_or_none(run_id, "intake_analysis.json"),
        "requirements": _json_or_none(run_id, "requirements.json"),
        "requirements_md": store.get(run_id, "requirements.md").decode() if store.exists(run_id, "requirements.md") else None,
        "groundability": _json_or_none(run_id, "groundability_report.json"),
    }


@router.post("/{run_id}/clarifications", status_code=status.HTTP_202_ACCEPTED, summary="Answer clarifying questions")
def submit_clarifications(run_id: str, body: ClarificationsRequest) -> dict:
    rec = rs.get_run(run_id)
    if rec.status != "awaiting_clarification":
        raise ConflictError(f"run is not waiting for clarifications (status: {rec.status})")
    analysis = IntakeAnalysis.model_validate(get_storage().get_json(run_id, "intake_analysis.json"))
    given = {a.question.strip(): a.answer.strip() for a in body.answers}
    clar: list[Clarification] = []
    for q in analysis.questions:
        ans = given.get(q.question.strip(), "")
        if ans:
            clar.append(Clarification(question=q.question, answer=ans, why=q.why, answered_by="requester"))
        elif body.use_defaults_for_blank:
            clar.append(Clarification(question=q.question, answer=q.suggested_answer or "No preference.", why=q.why,
                                      answered_by="default"))
    get_storage().put_json(run_id, "clarifications.json", [c.model_dump() for c in clar])
    executor.submit(run_id, lambda: FactoryPipeline(run_id).phase_requirements(clar))
    return rs.to_dict(rs.get_run(run_id))


EDITABLE = {"agent_name", "purpose", "scope", "target_audience", "tone", "supported_topics", "must_answer_topics",
            "must_refuse_topics", "assumptions", "acceptance_criteria"}


@router.post("/{run_id}/approve", status_code=status.HTTP_202_ACCEPTED, summary="Approve (optionally edit) requirements")
def approve_requirements(run_id: str, body: ApproveRequest) -> dict:
    rec = rs.get_run(run_id)
    if rec.status != "awaiting_approval":
        raise ConflictError(f"run is not waiting for approval (status: {rec.status})")
    store = get_storage()
    req = Requirements.model_validate(store.get_json(run_id, "requirements.json"))
    if not body.approved:
        rs.set_status(run_id, "failed", "requirements rejected by requester")
        return rs.to_dict(rs.get_run(run_id))
    if body.edits:
        bad = set(body.edits) - EDITABLE
        if bad:
            raise ValidationFailed(f"fields not editable: {sorted(bad)}")
        req = Requirements.model_validate(req.model_dump() | body.edits)
    req.approved, req.approved_by = True, "requester"
    store.put_json(run_id, "requirements.json", req)
    store.put_text(run_id, "requirements.md", requirements_md(req))
    rs.event(run_id, "requirements", "requirements approved by requester" + (" with edits" if body.edits else ""))
    executor.submit(run_id, lambda: FactoryPipeline(run_id).phase_forge())
    return rs.to_dict(rs.get_run(run_id))


@router.get("/{run_id}/agent", summary="Generated agent definition (final/best version) and version history")
def get_agent(run_id: str) -> dict:
    rs.get_run(run_id)
    store = get_storage()
    d = _json_or_none(run_id, "agent_definition.json")
    if d is None:
        raise NotFoundError("agent definition not generated yet")
    versions = sorted((p for p in store.list(run_id) if p.startswith("definitions/v")),
                      key=lambda p: int(PurePosixPath(p).stem[1:]))
    md = store.get(run_id, "agent_definition.md").decode() if store.exists(run_id, "agent_definition.md") else None
    return {"definition": d, "markdown": md, "versions": [store.get_json(run_id, v) for v in versions]}


@router.get("/{run_id}/evaluations", summary="Generated eval dataset and judged results")
def get_evaluations(run_id: str) -> dict:
    rs.get_run(run_id)
    store = get_storage()
    results = _json_or_none(run_id, "evaluation_results.json")
    if results is None:  # in-progress run: expose per-iteration files written so far
        its = sorted((p for p in store.list(run_id) if p.startswith("evaluations/iteration_")),
                     key=lambda p: int(p.rsplit("_", 1)[1].split(".")[0]))
        runs = [store.get_json(run_id, p) for p in its]
        results = {"final_iteration": None, "runs": runs, "final_metrics": runs[-1]["metrics"] if runs else None}
    return {"dataset": _json_or_none(run_id, "eval_dataset.json"), "results": results}


@router.get("/{run_id}/iterations", summary="Optimization iteration logs and scorecard")
def get_iterations(run_id: str) -> dict:
    rs.get_run(run_id)
    return {"logs": _json_or_none(run_id, "iteration_logs.json") or [],
            "scorecard": _json_or_none(run_id, "scorecard.json") or []}


@router.get("/{run_id}/report", summary="Final quality report (JSON + Markdown)")
def get_report(run_id: str) -> dict:
    rs.get_run(run_id)
    store = get_storage()
    rep = _json_or_none(run_id, "final_report.json")
    if rep is None:
        raise NotFoundError("final report not available yet")
    return {"report": rep, "markdown": store.get(run_id, "final_report.md").decode()}


@router.get("/{run_id}/artifacts", summary="List all artifact files of a run")
def list_artifacts(run_id: str) -> list[dict]:
    rs.get_run(run_id)
    store = get_storage()
    return [{"path": p, "bytes": len(store.get(run_id, p))} for p in store.list(run_id)]


@router.get("/{run_id}/artifacts/{path:path}", summary="Download a single artifact")
def get_artifact(run_id: str, path: str) -> Response:
    rs.get_run(run_id)
    data = get_storage().get(run_id, path)
    mt = mimetypes.guess_type(path)[0] or "application/octet-stream"
    if path.endswith(".md"):
        mt = "text/markdown; charset=utf-8"
    name = PurePosixPath(path).name
    return Response(content=data, media_type=mt, headers={"Content-Disposition": f'inline; filename="{name}"'})


@router.get("/{run_id}/download", summary="Download every artifact of the run as a ZIP")
def download_zip(run_id: str) -> Response:
    rs.get_run(run_id)
    data = get_storage().zip_run(run_id)
    return Response(content=data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="forgeai-{run_id}.zip"'})
