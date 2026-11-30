"""Background execution of factory phases so HTTP requests never block on LLM work.

A small in-process thread pool is used deliberately (no Redis/Celery): runs are tracked in the DB and
the frontend polls /status. On Render this runs inside the single web service; see docs/DEPLOYMENT.md."""
from __future__ import annotations

import concurrent.futures as cf
import logging
import threading
from typing import Callable

from app.config import get_settings
from app.services import run_state as rs

log = logging.getLogger("forgeai.executor")
_pool: cf.ThreadPoolExecutor | None = None
_active: dict[str, cf.Future] = {}
_lock = threading.Lock()


def _get_pool() -> cf.ThreadPoolExecutor:
    global _pool
    if _pool is None:
        _pool = cf.ThreadPoolExecutor(max_workers=get_settings().max_workers, thread_name_prefix="factory")
    return _pool


def is_active(run_id: str) -> bool:
    with _lock:
        f = _active.get(run_id)
        return f is not None and not f.done()


def submit(run_id: str, fn: Callable[[], None]) -> None:
    def wrapped():
        try:
            fn()
        except Exception as e:  # pipeline already recorded the failure; make sure status is terminal
            log.error("run %s failed: %s", run_id, e)
            try:
                rec = rs.get_run(run_id)
                if rec.status not in rs.TERMINAL:
                    rs.fail_running_stages(run_id, str(e))
                    rs.set_status(run_id, "failed", getattr(e, "message", str(e)))
            except Exception:
                log.exception("could not record failure for %s", run_id)
        finally:
            try:
                rs.snapshot(run_id)
            except Exception:
                log.exception("could not snapshot run %s", run_id)
            with _lock:
                _active.pop(run_id, None)

    with _lock:
        rs.set_status(run_id, "queued")
        _active[run_id] = _get_pool().submit(wrapped)


def shutdown() -> None:
    if _pool is not None:
        _pool.shutdown(wait=False, cancel_futures=True)
