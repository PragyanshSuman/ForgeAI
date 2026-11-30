"""Load generated agents for chat, and import committed demo runs into storage on startup."""
from __future__ import annotations

import json
import logging
import threading
from collections import OrderedDict

from app.agents.runtime import AgentRuntime
from app.config import get_settings
from app.core.errors import ConflictError, NotFoundError
from app.models.db import RunRecord, session_scope
from app.schemas.agent import AgentDefinition
from app.services import run_state as rs
from app.services.llm.factory import generator_client
from app.services.storage import get_storage

log = logging.getLogger("forgeai.agents")
_runtimes: "OrderedDict[str, AgentRuntime]" = OrderedDict()
_lock = threading.Lock()

DEMO_FILES_ORDER = ["requirements.json", "agent_definition.json", "eval_dataset.json", "final_report.json"]


def load_definition(run_id: str) -> AgentDefinition:
    store = get_storage()
    if not store.exists(run_id, "agent_definition.json"):
        raise NotFoundError(f"no agent definition for '{run_id}' yet - the factory run has not generated one")
    return AgentDefinition.model_validate(store.get_json(run_id, "agent_definition.json"))


def get_runtime(agent_id: str) -> AgentRuntime:
    defn = load_definition(agent_id)
    key = f"{agent_id}:v{defn.version}:{defn.created_at}"
    with _lock:
        if key in _runtimes:
            _runtimes.move_to_end(key)
            return _runtimes[key]
    docs_dir = get_storage().materialize(agent_id, "documents/") / "documents"
    if not docs_dir.exists():
        raise ConflictError(f"documents for agent '{agent_id}' are missing from storage")
    rt = AgentRuntime(defn, docs_dir, generator_client())
    with _lock:
        _runtimes[key] = rt
        while len(_runtimes) > 6:
            _runtimes.popitem(last=False)
    return rt


def list_agents() -> list[dict]:
    store = get_storage()
    out = []
    for r in rs.list_runs(200):
        if store.exists(r.id, "agent_definition.json"):
            try:
                d = store.get_json(r.id, "agent_definition.json")
            except Exception:
                continue
            out.append({"agent_id": r.id, "name": d.get("name"), "description": d.get("description"),
                        "version": d.get("version"), "tools": [t["name"] for t in d.get("tools", [])],
                        "documents": d.get("documents", []), "status": r.status, "source": r.source,
                        "final_score": (r.metrics or {}).get("final_score")})
    return out


def import_demos() -> list[str]:
    """Copy committed demo artifacts (repo/demos/<name>/) into storage as read-only demo runs."""
    s = get_settings()
    imported = []
    if not s.demos_dir.exists():
        return imported
    store = get_storage()
    for folder in sorted(p for p in s.demos_dir.iterdir() if p.is_dir()):
        if not (folder / "agent_definition.json").exists() or not (folder / "documents").is_dir():
            continue
        run_id = "demo-" + "".join(c if c.isalnum() or c in "-_" else "-" for c in folder.name)
        with session_scope() as sess:
            if sess.get(RunRecord, run_id) is not None:
                continue
        for f in folder.rglob("*"):
            if f.is_file() and "synthesis" not in f.relative_to(folder).parts[0]:
                store.put(run_id, f.relative_to(folder).as_posix(), f.read_bytes())
        brief = (folder / "brief.txt").read_text(encoding="utf-8").strip() if (folder / "brief.txt").exists() else ""
        status_file = folder / "run_status.json"
        snap = json.loads(status_file.read_text(encoding="utf-8")) if status_file.exists() else {}
        rec = rs.create_run(brief or snap.get("brief", ""), {"demo": True}, run_id=run_id, source="demo")
        rs.update(run_id, status=snap.get("status", "completed"), agent_name=snap.get("agent_name"),
                  stages=snap.get("stages", rec.stages), events=snap.get("events", rec.events),
                  metrics=snap.get("metrics", {}), error=snap.get("error"))
        imported.append(run_id)
        log.info("imported demo run %s", run_id)
    return imported


def export_run(run_id: str, dest) -> None:
    """Copy all artifacts of a run to a folder (used by the CLI to commit demo runs)."""
    store = get_storage()
    dest.mkdir(parents=True, exist_ok=True)
    for rel in store.list(run_id):
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(store.get(run_id, rel))
    rec = rs.get_run(run_id)
    (dest / "run_status.json").write_text(json.dumps(rs.to_dict(rec) | {"events": rec.events}, indent=2, default=str),
                                          encoding="utf-8")
    (dest / "brief.txt").write_text(rec.brief + "\n", encoding="utf-8")
