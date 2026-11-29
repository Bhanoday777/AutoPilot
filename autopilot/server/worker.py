"""The job queue: one background thread runs ONE job at a time, in the order they were queued.

The queue lives in SQLite (Run rows with status "queued"), so it survives a restart. Every agent
step becomes a Step row and a RunEvent; every status change becomes a RunEvent. The SSE stream
reads those events, so nothing is lost if a browser disconnects.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
from datetime import datetime
from typing import Any, Callable

from sqlalchemy import update
from sqlalchemy.engine import Engine
from sqlmodel import select

from autopilot.agent import StepEvent
from autopilot.server.db import TERMINAL_STATUSES, Run, RunEvent, Step, session, utcnow
from autopilot.server.history import STEP_RESULT_LIMIT
from autopilot.server.pipeline import JobOutcome, JobSpec, run_job
from autopilot.server.redact import redact, redact_obj

Runner = Callable[..., JobOutcome]
RESTART_REASON = "server restarted while running"
log = logging.getLogger("autopilot.server.worker")


def new_run_id() -> str:
    """Sortable and unique: 20261129-101500-a3f9c2."""
    return f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"


def status_payload(run: Run) -> dict[str, Any]:
    """What a `status` event carries (also the shape the frontend polls)."""
    return {"status": run.status, "verdict": run.verdict, "steps": run.steps, "error": run.error,
            "cancel_requested": run.cancel_requested}


def step_payload(step: Step) -> dict[str, Any]:
    """What a `step` event carries (same fields as GET /api/runs/{id}/steps items)."""
    return {"number": step.number, "timestamp": step.timestamp.isoformat(), "provider": step.provider,
            "text": step.text, "tool": step.tool, "args": json.loads(step.args or "{}"), "result": step.result,
            "ok": step.ok}


class Worker:
    """Runs queued jobs one at a time in a daemon thread."""

    def __init__(self, engine: Engine, runner: Runner = run_job, poll_interval: float = 0.5) -> None:
        self.engine = engine
        self.runner = runner
        self.poll_interval = poll_interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- lifecycle ------------------------------------------------------------------------

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="autopilot-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                ran = self.run_once()
            except Exception as exc:  # noqa: BLE001 - one bad iteration must never stop the queue
                log.error("worker error: %s", redact(f"{type(exc).__name__}: {exc}"))
                ran = False
            if not ran:
                self._stop.wait(self.poll_interval)

    def recover(self) -> int:
        """Mark runs left 'running' by a previous server process as failed. Queued runs are kept."""
        with session(self.engine) as s:
            stale = s.exec(select(Run).where(Run.status == "running")).all()
            for run in stale:
                run.status, run.error, run.finished_at = "failed", RESTART_REASON, utcnow()
                s.add(run)
                self._emit(s, run.id, "status", status_payload(run))
            s.commit()
        return len(stale)

    # ---- queue ------------------------------------------------------------------------------

    def enqueue(self, spec: JobSpec) -> str:
        run = Run(id=new_run_id(), source_type=spec.source_type, source=spec.source, status="queued",
                  provider=spec.provider, max_steps=spec.max_steps)
        with session(self.engine) as s:
            s.add(run)
            s.flush()
            self._emit(s, run.id, "status", status_payload(run))
            s.commit()
        return run.id

    def cancel(self, run_id: str) -> Run | None:
        """Queued: cancelled at once. Running: stops at the next step boundary. Finished: unchanged.

        Conditional UPDATEs, so a run that finished a moment ago never gets a stale status event.
        """
        with session(self.engine) as s:
            changed = s.exec(update(Run).where(Run.id == run_id, Run.status == "queued")  # type: ignore[call-overload]
                             .values(status="cancelled", finished_at=utcnow(), cancel_requested=True)).rowcount
            if not changed:
                changed = s.exec(update(Run).where(Run.id == run_id, Run.status == "running")  # type: ignore[call-overload]
                                 .values(cancel_requested=True)).rowcount
            run = s.exec(select(Run).where(Run.id == run_id)).first()
            if changed and run is not None:
                self._emit(s, run.id, "status", status_payload(run))
            s.commit()
            return run

    def run_once(self) -> bool:
        """Run the oldest queued job, if any. Returns whether a job ran."""
        with session(self.engine) as s:
            run = s.exec(select(Run).where(Run.status == "queued").order_by(Run.queued_at, Run.id)).first()
            if run is None:
                return False
            run.status, run.started_at = "running", utcnow()
            s.add(run)
            self._emit(s, run.id, "status", status_payload(run))
            s.commit()
            spec = JobSpec(run.source_type, run.source, run.provider, run.max_steps)
            run_id = run.id
        try:
            outcome = self.runner(spec, on_event=lambda ev: self._save_step(run_id, ev),
                                  should_stop=lambda: self._cancel_requested(run_id), on_sandbox=lambda sb: None,
                                  on_run_dir=lambda d: self._set_run_dir(run_id, d))
        except Exception as exc:  # noqa: BLE001 - a crashing job must never kill the worker
            outcome = JobOutcome("failed", None, "", error=redact(f"{type(exc).__name__}: {exc}"))
        try:
            self._finish(run_id, outcome)
        except Exception as exc:  # noqa: BLE001 - never leave a run stuck in "running"
            log.error("could not record the result of %s: %s", run_id, redact(f"{type(exc).__name__}: {exc}"))
            self._finish(run_id, JobOutcome("failed", None, outcome.run_dir,
                                            error=redact(f"could not record the result: {type(exc).__name__}: {exc}")))
        return True

    # ---- internals ----------------------------------------------------------------------------

    @staticmethod
    def _emit(s: Any, run_id: str, kind: str, payload: dict[str, Any]) -> None:
        s.add(RunEvent(run_id=run_id, type=kind, payload=json.dumps(redact_obj(payload))))

    def _set_run_dir(self, run_id: str, run_dir: str) -> None:
        with session(self.engine) as s:
            run = s.get(Run, run_id)
            if run is not None:
                run.run_dir = run_dir
                s.add(run)
                s.commit()

    def _cancel_requested(self, run_id: str) -> bool:
        with session(self.engine) as s:
            run = s.get(Run, run_id)
            return bool(run and run.cancel_requested)

    def _save_step(self, run_id: str, ev: StepEvent) -> None:
        step = Step(run_id=run_id, number=ev.step, provider=ev.provider, text=redact(ev.text or ""), tool=ev.tool,
                    args=json.dumps(redact_obj(ev.args or {})), result=redact(ev.result or "")[:STEP_RESULT_LIMIT],
                    ok=ev.ok)
        with session(self.engine) as s:
            s.add(step)
            run = s.get(Run, run_id)
            if run is not None:
                run.steps = max(run.steps, ev.step)
                if ev.tokens:  # set on the first event of each LLM call
                    run.llm_calls += 1
                    run.prompt_tokens += int(ev.tokens.get("prompt") or 0)
                    run.completion_tokens += int(ev.tokens.get("completion") or 0)
                    run.provider = run.provider or ev.provider
                s.add(run)
            s.flush()
            self._emit(s, run_id, "step", step_payload(step))
            s.commit()

    def _finish(self, run_id: str, outcome: JobOutcome) -> None:
        with session(self.engine) as s:
            run = s.get(Run, run_id)
            if run is None:
                return
            usage = outcome.result.get("usage") or {}
            run.status = outcome.status
            run.verdict = outcome.verdict
            run.run_dir = outcome.run_dir or run.run_dir
            run.error = outcome.error
            run.finished_at = utcnow()
            run.steps = int(outcome.result.get("steps") or run.steps)
            run.llm_calls = int(usage.get("calls") or run.llm_calls)
            run.prompt_tokens = int(usage.get("prompt_tokens") or run.prompt_tokens)
            run.completion_tokens = int(usage.get("completion_tokens") or run.completion_tokens)
            s.add(run)
            self._emit(s, run.id, "status", status_payload(run))
            s.commit()
