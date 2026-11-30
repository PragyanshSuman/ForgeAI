"""Generated-agent endpoints: list, inspect and chat through the generic runtime."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool

from app.schemas.api import ChatRequest
from app.services import agents_service

router = APIRouter(prefix="/api/agents", tags=["agents"])


@router.get("", summary="List all generated agents")
def list_agents() -> list[dict]:
    return agents_service.list_agents()


@router.get("/{agent_id}", summary="Agent definition")
def get_agent(agent_id: str) -> dict:
    return agents_service.load_definition(agent_id).model_dump(mode="json")


@router.post("/{agent_id}/chat", summary="Chat with a generated agent")
async def chat(agent_id: str, body: ChatRequest) -> dict:
    def _run():
        rt = agents_service.get_runtime(agent_id)
        resp = rt.answer(body.message, [m.model_dump() for m in body.history])
        return rt.definition, resp

    definition, resp = await run_in_threadpool(_run)
    data = resp.model_dump(mode="json")
    for r in data["retrieved"]:
        r["text"] = r["text"][:600]
    return {"agent_id": agent_id, "agent_name": definition.name, "definition_version": definition.version, **data}
