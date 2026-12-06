"""/api/runs: start, list, inspect, stream and cancel runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func
from sqlmodel import select

from autopilot.server.db import TERMINAL_STATUSES, Run, Step, session
from autopilot.server.errors import APIError
from autopilot.server.pipeline import JobSpec
from autopilot.server.redact import redact_obj
from autopilot.server.schemas import (
    CreateRun, DiffOut, ErrorBody, RunList, RunOut, RunStatus, SourceType, StepOut, VerificationOut,
)
from autopilot.server.security import require_token
from autopilot.server.trace import traces
from autopilot.server.sse import stream_events

router = APIRouter(prefix="/api/runs", tags=["runs"])
ERRORS: dict[int | str, dict[str, Any]] = {404: {"model": ErrorBody}, 422: {"model": ErrorBody}}


def _get_run(request: Request, run_id: str) -> Run:
    with session(request.app.state.engine) as s:
        run = s.get(Run, run_id)
    if run is None:
        raise APIError(404, "not_found", f"Run not found: {run_id}")
    return run


def _run_file(request: Request, run: Run, name: str) -> Path:
    """A file inside the run's folder, only once the run is finished and the file exists."""
    if run.status not in TERMINAL_STATUSES or not run.run_dir:
        raise APIError(404, "not_ready", f"Run {run.id} has no {name} yet (status: {run.status}).")
    root = Path(request.app.state.settings.root).resolve()
    path = (root / run.run_dir / name).resolve()
    if root not in path.parents or not path.is_file():
        raise APIError(404, "not_found", f"Run {run.id} has no {name}.")
    return path


def _out(model: Any) -> Any:
    """Every response goes through redaction, even if a stored value leaked a path or a key."""
    return redact_obj(model.model_dump(mode="json"))


@router.post("", status_code=201, response_model=RunOut, responses=ERRORS | {401: {"model": ErrorBody}},
             dependencies=[Depends(require_token)])
def create_run(body: CreateRun, request: Request) -> Any:
    """Queue a run from a bug case, a GitHub issue URL, or a local example."""
    app = request.app
    if body.case_id is not None:
        if not (Path(app.state.settings.cases_root) / body.case_id / "case.json").is_file():
            raise APIError(422, "validation_error", f"case_id: unknown case {body.case_id}")
        spec = JobSpec("case", body.case_id, body.provider, body.max_steps, body.attempts)
    elif body.issue_url is not None:
        url = str(body.issue_url)
        app.state.check_issue_url(url)
        spec = JobSpec("issue_url", url, body.provider, body.max_steps, body.attempts)
    else:
        spec = JobSpec("local", str(body.local_example), body.provider, body.max_steps, body.attempts)
    run_id = app.state.worker.enqueue(spec)
    return _out(RunOut.of(_get_run(request, run_id)))


@router.get("", response_model=RunList, responses=ERRORS)
def list_runs(request: Request, status: RunStatus | None = None, verdict: str | None = Query(None, max_length=20),
              source: SourceType | None = None, limit: int = Query(20, ge=1, le=100),
              offset: int = Query(0, ge=0)) -> Any:
    """Newest first. Filter by status, verdict and source type."""
    query = select(Run)
    if status:
        query = query.where(Run.status == status)
    if verdict:
        query = query.where(Run.verdict == verdict)
    if source:
        query = query.where(Run.source_type == source)
    with session(request.app.state.engine) as s:
        total = s.exec(select(func.count()).select_from(query.subquery())).one()
        rows = s.exec(query.order_by(Run.queued_at.desc(), Run.id.desc()).offset(offset).limit(limit)).all()  # type: ignore[attr-defined]
    found = traces(request.app.state.engine, [r.id for r in rows])
    items = [RunOut.of(r).model_copy(update={"trace": found.get(r.id, "")}) for r in rows]
    return _out(RunList(items=items, total=int(total), limit=limit, offset=offset))


@router.get("/{run_id}", response_model=RunOut, responses=ERRORS)
def get_run(run_id: str, request: Request) -> Any:
    run = _get_run(request, run_id)
    trace = traces(request.app.state.engine, [run.id]).get(run.id, "")
    return _out(RunOut.of(run).model_copy(update={"trace": trace}))


@router.get("/{run_id}/steps", response_model=list[StepOut], responses=ERRORS)
def get_steps(run_id: str, request: Request) -> Any:
    _get_run(request, run_id)
    with session(request.app.state.engine) as s:
        steps = s.exec(select(Step).where(Step.run_id == run_id).order_by(Step.number, Step.id)).all()
    return [redact_obj(StepOut.of(st).model_dump(mode="json")) for st in steps]


@router.get("/{run_id}/diff", response_model=DiffOut, responses=ERRORS)
def get_diff(run_id: str, request: Request) -> Any:
    path = _run_file(request, _get_run(request, run_id), "final.diff")
    return _out(DiffOut(diff=path.read_text(encoding="utf-8")))


@router.get("/{run_id}/verification", response_model=VerificationOut, responses=ERRORS)
def get_verification(run_id: str, request: Request) -> Any:
    path = _run_file(request, _get_run(request, run_id), "verification.json")
    return _out(VerificationOut(**json.loads(path.read_text(encoding="utf-8"))))


@router.get("/{run_id}/events", responses=ERRORS | {200: {"content": {"text/event-stream": {}}}})
def run_events(run_id: str, request: Request, last_event_id: str | None = Header(None),
               after: int | None = Query(None, ge=0, description="same as the Last-Event-ID header")) -> StreamingResponse:
    """Live SSE stream of `status` and `step` events; reconnect with Last-Event-ID to resume."""
    _get_run(request, run_id)
    start = after or 0
    if last_event_id is not None:
        if not last_event_id.strip().isdigit():
            raise APIError(422, "validation_error", "Last-Event-ID must be a non-negative integer.")
        start = int(last_event_id)
    st = request.app.state.settings
    return StreamingResponse(stream_events(request.app.state.engine, run_id, start, st.sse_poll_seconds,
                                           st.sse_keepalive_seconds),
                             media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/{run_id}/cancel", response_model=RunOut, responses=ERRORS | {401: {"model": ErrorBody},
                                                                            409: {"model": ErrorBody}},
             dependencies=[Depends(require_token)])
def cancel_run(run_id: str, request: Request) -> Any:
    """Queued runs are cancelled at once; running runs stop at the next step boundary."""
    run = _get_run(request, run_id)
    if run.status in TERMINAL_STATUSES:
        raise APIError(409, "run_finished", f"Run {run_id} already {run.status}.")
    return _out(RunOut.of(request.app.state.worker.cancel(run_id)))
