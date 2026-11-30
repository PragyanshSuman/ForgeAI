"""Health, dashboard statistics and tool registry."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool

from app.config import get_settings
from app.services import run_state as rs
from app.services.llm.factory import llm_health
from app.tools.registry import registry_specs

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health", summary="Service and LLM provider health")
async def health(deep: bool = False) -> dict:
    s = get_settings()
    out = {"status": "ok", "env": s.app_env, "llm_provider": s.llm_provider, "llm_model": s.llm_model,
           "judge_model": s.effective_judge_model, "embedding": f"{s.embedding_provider}:{s.embedding_model}",
           "storage": s.storage_backend}
    if deep:
        out["llm"] = await run_in_threadpool(llm_health)
        out["llm_ready"] = all(v.get("ok") for v in out["llm"].values())
    return out


@router.get("/dashboard", summary="Aggregate statistics for the dashboard")
def dashboard() -> dict:
    runs = rs.list_runs(500)
    completed = [r for r in runs if r.status == "completed"]
    scores = [r.metrics.get("final_score") for r in completed if (r.metrics or {}).get("final_score") is not None]
    eval_runs = sum(1 + int((r.metrics or {}).get("iterations") or 0) for r in completed)
    return {
        "total_runs": len(runs),
        "agents_generated": sum(1 for r in runs if r.status == "completed"),
        "failed_runs": sum(1 for r in runs if r.status == "failed"),
        "in_progress": sum(1 for r in runs if r.status not in ("completed", "failed", "created")),
        "evaluation_runs": eval_runs,
        "average_quality": round(sum(scores) / len(scores), 3) if scores else None,
        "total_iterations": sum(int((r.metrics or {}).get("iterations") or 0) for r in completed),
        "recent": [rs.to_dict(r) | {"events": []} for r in runs[:10]],
    }


@router.get("/tools", summary="Tool registry available to the factory")
def tools() -> list[dict]:
    return registry_specs()
