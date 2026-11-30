"""Run metadata + stage tracking persisted in the database. Stage status reflects real backend progress."""
from __future__ import annotations

import copy
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm.attributes import flag_modified

from app.core.errors import NotFoundError
from app.models.db import RunRecord, session_scope

STAGES: list[tuple[str, str]] = [
    ("ingestion", "Document ingestion"),
    ("requirements", "Requirements analysis"),
    ("groundability", "Groundability checking"),
    ("generation", "Agent generation"),
    ("eval_generation", "Evaluation generation"),
    ("judging", "Automated judging"),
    ("optimization", "Critic & optimization"),
    ("reporting", "Final reporting"),
]
TERMINAL = {"completed", "failed"}
MAX_EVENTS = 300


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_run_id() -> str:
    return "run-" + uuid.uuid4().hex[:12]


def create_run(brief: str, options: dict[str, Any], run_id: str | None = None, source: str = "user") -> RunRecord:
    rec = RunRecord(
        id=run_id or new_run_id(), brief=brief, status="created", source=source, options=options,
        stages=[{"key": k, "label": l, "status": "pending", "message": None, "started_at": None,
                 "finished_at": None, "progress": None} for k, l in STAGES],
        events=[{"t": now(), "stage": "system", "msg": "run created"}], metrics={},
    )
    with session_scope() as s:
        s.add(rec)
    return rec


def get_run(run_id: str) -> RunRecord:
    with session_scope() as s:
        rec = s.get(RunRecord, run_id)
        if rec is None:
            raise NotFoundError(f"run '{run_id}' not found")
        s.expunge(rec)
        return rec


def list_runs(limit: int = 100) -> list[RunRecord]:
    with session_scope() as s:
        rows = s.query(RunRecord).order_by(RunRecord.created_at.desc()).limit(limit).all()
        for r in rows:
            s.expunge(r)
        return rows


def delete_run(run_id: str) -> None:
    with session_scope() as s:
        rec = s.get(RunRecord, run_id)
        if rec:
            s.delete(rec)


def _mutate(run_id: str, fn) -> None:
    with session_scope() as s:
        rec = s.get(RunRecord, run_id)
        if rec is None:
            raise NotFoundError(f"run '{run_id}' not found")
        # work on deep copies: plain JSON columns don't track in-place mutation
        rec.stages = copy.deepcopy(rec.stages or [])
        rec.events = list(rec.events or [])
        rec.metrics = copy.deepcopy(rec.metrics or {})
        rec.options = copy.deepcopy(rec.options or {})
        fn(rec)
        rec.events = rec.events[-MAX_EVENTS:]
        for col in ("stages", "events", "metrics", "options"):
            flag_modified(rec, col)


def set_status(run_id: str, status: str, error: str | None = None) -> None:
    def f(r: RunRecord):
        r.status = status
        if error is not None:
            r.error = error
        r.events.append({"t": now(), "stage": "system", "msg": f"status -> {status}" + (f": {error}" if error else "")})
    _mutate(run_id, f)


def event(run_id: str, stage: str, msg: str) -> None:
    _mutate(run_id, lambda r: r.events.append({"t": now(), "stage": stage, "msg": msg[:500]}))


def stage(run_id: str, key: str, status: str, message: str | None = None, progress: dict | None = None) -> None:
    def f(r: RunRecord):
        for st in r.stages:
            if st["key"] == key:
                if status == "running" and st["status"] != "running":
                    st["started_at"] = now()
                if status in ("completed", "failed", "skipped"):
                    st["finished_at"] = now()
                st["status"] = status
                if message is not None:
                    st["message"] = message[:400]
                if progress is not None:
                    st["progress"] = progress
        if status == "running":
            r.current_stage = key
        if message and status != "running":
            r.events.append({"t": now(), "stage": key, "msg": f"{status}: {message}"[:500]})
        elif status == "running" and message:
            r.events.append({"t": now(), "stage": key, "msg": message[:500]})
    _mutate(run_id, f)


def update(run_id: str, **fields: Any) -> None:
    def f(r: RunRecord):
        for k, v in fields.items():
            if k == "metrics":
                r.metrics = {**(r.metrics or {}), **v}
            elif k == "options":
                r.options = {**(r.options or {}), **v}
            else:
                setattr(r, k, v)
    _mutate(run_id, f)


def fail_running_stages(run_id: str, error: str) -> None:
    def f(r: RunRecord):
        for st in r.stages:
            if st["status"] == "running":
                st["status"] = "failed"
                st["finished_at"] = now()
                st["message"] = error[:400]
    _mutate(run_id, f)


def mark_interrupted_runs() -> int:
    """On startup: runs that were mid-flight when the process died cannot silently continue."""
    n = 0
    with session_scope() as s:
        for r in s.query(RunRecord).filter(RunRecord.status.in_(["running", "queued"])).all():
            r.status = "failed"
            r.error = "interrupted: the server restarted while this run was executing"
            r.stages = [dict(st, status="failed") if st["status"] == "running" else dict(st) for st in r.stages]
            n += 1
    return n


def to_dict(r: RunRecord) -> dict[str, Any]:
    return {
        "id": r.id, "brief": r.brief, "status": r.status, "current_stage": r.current_stage, "source": r.source,
        "agent_name": r.agent_name, "options": r.options, "stages": r.stages, "events": r.events[-80:],
        "metrics": r.metrics, "error": r.error,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


SNAPSHOT = "run_record.json"


def snapshot(run_id: str) -> None:
    """Persist the run record next to its artifacts so it survives an ephemeral database."""
    from app.services.storage import get_storage

    rec = get_run(run_id)
    get_storage().put_json(run_id, SNAPSHOT, to_dict(rec) | {"events": rec.events})


def restore_from_storage() -> list[str]:
    """Recreate DB rows for runs whose artifacts exist in storage but whose DB row is gone."""
    from app.services.storage import get_storage

    store = get_storage()
    restored = []
    for run_id in store.list_run_ids():
        if not store.exists(run_id, SNAPSHOT):
            continue
        with session_scope() as s:
            if s.get(RunRecord, run_id) is not None:
                continue
        snap = store.get_json(run_id, SNAPSHOT)
        status = snap.get("status", "failed")
        if status in ("running", "queued"):
            status, snap["error"] = "failed", "interrupted: the server restarted while this run was executing"
        with session_scope() as s:
            source = "demo" if run_id.startswith("demo-") else snap.get("source", "user")
            s.add(RunRecord(id=run_id, brief=snap.get("brief", ""), status=status, source=source,
                            current_stage=snap.get("current_stage"), agent_name=snap.get("agent_name"),
                            options=snap.get("options") or {}, stages=snap.get("stages") or [],
                            events=snap.get("events") or [], metrics=snap.get("metrics") or {}, error=snap.get("error")))
        restored.append(run_id)
    return restored
