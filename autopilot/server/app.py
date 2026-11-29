"""The FastAPI app factory: wires the DB, the worker, security and every router."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Callable

from fastapi import FastAPI, Request
from sqlalchemy import func, text
from sqlalchemy.engine import Engine
from sqlmodel import select

from autopilot.config import ConfigError, load_providers
from autopilot.server.db import Run, session
from autopilot.server.errors import APIError, install_error_handlers
from autopilot.server.routes_catalog import router as catalog_router
from autopilot.server.routes_pr import router as pr_router
from autopilot.server.routes_runs import router as runs_router
from autopilot.server.schemas import HealthOut
from autopilot.server.security import install_security
from autopilot.server.settings import Settings
from autopilot.server.worker import Worker

API_VERSION = "1.0.0"


def default_issue_check(url: str) -> None:
    """Issue URLs are only accepted for owners in PR_ALLOWED_OWNERS (reading too)."""
    from autopilot.pr_flow import PRFlowError, check_issue_owner

    try:
        check_issue_owner(url)
    except PRFlowError as exc:
        raise APIError(exc.status, exc.code, str(exc)) from None


def create_app(engine: Engine, worker: Worker, settings: Settings,
               issue_check: Callable[[str], None] = default_issue_check) -> FastAPI:
    """Build the app; the worker starts with it and stops when it shuts down."""

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        worker.start()
        try:
            yield
        finally:
            worker.stop()

    app = FastAPI(title="Autopilot API", version=API_VERSION, lifespan=lifespan,
                  description="Local API for Autopilot: start runs, stream steps, inspect results, open PRs.")
    app.state.engine, app.state.worker, app.state.settings = engine, worker, settings
    app.state.check_issue_url = issue_check
    install_error_handlers(app)
    install_security(app, settings)
    app.include_router(runs_router)
    app.include_router(pr_router)
    app.include_router(catalog_router)

    @app.get("/api/health", response_model=HealthOut, tags=["health"])
    def health(request: Request) -> Any:
        """Backend, Docker, providers (names + models only) and DB status."""
        docker_ok, docker_detail = settings.docker_check()
        try:
            providers = [{"name": p.name, "model": p.model} for p in load_providers()]
        except ConfigError:
            providers = []
        db_ok = True
        try:
            with session(engine) as s:
                s.exec(text("SELECT 1"))  # type: ignore[call-overload]
                counts = {st: int(s.exec(select(func.count()).where(Run.status == st)).one())
                          for st in ("queued", "running")}
        except Exception:  # noqa: BLE001
            db_ok, counts = False, {"queued": 0, "running": 0}
        alive = bool(worker._thread and worker._thread.is_alive())
        return {"status": "ok" if docker_ok and db_ok and providers else "degraded",
                "docker": {"ok": docker_ok, "detail": docker_detail}, "providers": providers,
                "db": {"ok": db_ok}, "worker": {"running": alive}, "queue": counts}

    return app
