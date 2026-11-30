"""ForgeAI API entrypoint: `uvicorn app.main:app --reload --port 8000`."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import routes_agents, routes_runs, routes_system
from app.config import get_settings
from app.core.errors import ForgeError
from app.models.db import init_db
from app.services import executor
from app.services.agents_service import import_demos
from app.services.run_state import mark_interrupted_runs, restore_from_storage

settings = get_settings()
logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("forgeai")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    restored = restore_from_storage()
    if restored:
        log.info("restored %d run(s) from artifact storage", len(restored))
    n = mark_interrupted_runs()
    if n:
        log.warning("marked %d interrupted run(s) as failed", n)
    if settings.import_demos_on_startup:
        try:
            imported = import_demos()
            if imported:
                log.info("imported demo runs: %s", imported)
        except Exception:
            log.exception("demo import failed")
    yield
    executor.shutdown()


app = FastAPI(
    title="ForgeAI API",
    version=__version__,
    description="The agent that builds agents: intake -> groundability -> generation -> evals -> judge -> optimize -> report.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.exception_handler(ForgeError)
async def forge_error_handler(_: Request, exc: ForgeError):
    return JSONResponse(status_code=exc.status_code,
                        content={"error": exc.code, "message": exc.message, "details": exc.details})


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    errors = [{"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"error": "validation_failed", "message": "invalid request",
                                                  "details": {"errors": errors}})


@app.exception_handler(Exception)
async def unhandled_handler(_: Request, exc: Exception):
    log.exception("unhandled error")
    return JSONResponse(status_code=500, content={"error": "internal_error", "message": "unexpected server error"})


app.include_router(routes_system.router)
app.include_router(routes_runs.router)
app.include_router(routes_agents.router)


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {"name": "ForgeAI API", "docs": "/docs", "health": "/api/health"}
