"""Day 7 Task 3: one job at a time, in order; cancel; restart recovery; steps saved as events."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

import pytest
from sqlmodel import select

from autopilot.agent import StepEvent
from autopilot.server.db import Run, RunEvent, Step, make_engine, session
from autopilot.server.history import import_history
from autopilot.server.pipeline import JobOutcome, JobSpec
from autopilot.server.worker import Worker


def _event(n: int, tool: str = "list_files") -> StepEvent:
    return StepEvent(step=n, max_steps=25, provider="groq", text="", tool=tool, args={"path": "."},
                     result=f"result {n}", ok=True, tokens={"prompt": 100, "completion": 10})


class FakeRunner:
    """Records start/finish order; emits `steps` events; optionally loops until cancelled."""

    def __init__(self, steps: int = 3, wait_for_cancel: bool = False) -> None:
        self.steps, self.wait_for_cancel = steps, wait_for_cancel
        self.log: list[str] = []
        self.running = threading.Event()

    def __call__(self, spec: JobSpec, on_event: Callable[[StepEvent], None], should_stop: Callable[[], bool],
                 on_sandbox: Callable[[Any], None], on_run_dir: Callable[[str], None] = lambda d: None, **_: Any) -> JobOutcome:
        self.log.append(f"start {spec.source}")
        self.running.set()
        for n in range(1, self.steps + 1):
            on_event(_event(n))
        if self.wait_for_cancel:
            deadline = time.monotonic() + 5
            while not should_stop() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.log.append(f"stop {spec.source}")
            return JobOutcome("cancelled", None, "runs/x", {})
        self.log.append(f"finish {spec.source}")
        return JobOutcome("succeeded", "verified", f"runs/{spec.source}",
                          {"steps": self.steps, "usage": {"calls": self.steps, "prompt_tokens": 300,
                                                          "completion_tokens": 30}})


def _wait(pred: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not pred():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.02)


def _status(engine: Any, run_id: str) -> str:
    with session(engine) as s:
        run = s.get(Run, run_id)
        return run.status if run else "?"


@pytest.fixture
def engine(tmp_path: Path) -> Any:
    return make_engine(f"sqlite:///{tmp_path / 'w.db'}")


def test_jobs_run_in_order_one_at_a_time(engine: Any) -> None:
    runner = FakeRunner()
    worker = Worker(engine, runner=runner, poll_interval=0.01)
    ids = [worker.enqueue(JobSpec("case", f"c{i}", "groq", 25)) for i in range(3)]
    worker.start()
    try:
        _wait(lambda: all(_status(engine, i) == "succeeded" for i in ids))
    finally:
        worker.stop()
    assert runner.log == ["start c0", "finish c0", "start c1", "finish c1", "start c2", "finish c2"]
    with session(engine) as s:
        run = s.get(Run, ids[0])
        assert run.verdict == "verified" and run.run_dir == "runs/c0" and run.steps == 3
        assert run.prompt_tokens == 300 and run.started_at and run.finished_at


def test_steps_and_events_saved(engine: Any) -> None:
    worker = Worker(engine, runner=FakeRunner(steps=3), poll_interval=0.01)
    run_id = worker.enqueue(JobSpec("local", "toy", None, 25))
    assert worker.run_once()
    with session(engine) as s:
        steps = s.exec(select(Step).where(Step.run_id == run_id).order_by(Step.number)).all()
        events = s.exec(select(RunEvent).where(RunEvent.run_id == run_id).order_by(RunEvent.id)).all()
    assert [st.number for st in steps] == [1, 2, 3] and json.loads(steps[0].args) == {"path": "."}
    ids = [e.id for e in events]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)
    assert [e.type for e in events] == ["status", "status", "step", "step", "step", "status"]
    assert [json.loads(e.payload).get("status") for e in events if e.type == "status"] == \
        ["queued", "running", "succeeded"]


def test_cancel_queued_job_never_runs(engine: Any) -> None:
    runner = FakeRunner()
    worker = Worker(engine, runner=runner, poll_interval=0.01)
    run_id = worker.enqueue(JobSpec("case", "c0", None, 25))
    assert worker.cancel(run_id).status == "cancelled"
    assert not worker.run_once()  # nothing left to run
    assert runner.log == [] and _status(engine, run_id) == "cancelled"


def test_cancel_running_job_stops_at_step_boundary(engine: Any) -> None:
    runner = FakeRunner(steps=1, wait_for_cancel=True)
    worker = Worker(engine, runner=runner, poll_interval=0.01)
    run_id = worker.enqueue(JobSpec("case", "c0", None, 25))
    worker.start()
    try:
        assert runner.running.wait(5)
        assert worker.cancel(run_id).cancel_requested
        _wait(lambda: _status(engine, run_id) == "cancelled")
    finally:
        worker.stop()
    assert runner.log == ["start c0", "stop c0"]


def test_runner_crash_marks_run_failed(engine: Any) -> None:
    def boom(*args: Any, **kwargs: Any) -> JobOutcome:
        raise RuntimeError("kaboom")

    worker = Worker(engine, runner=boom, poll_interval=0.01)
    run_id = worker.enqueue(JobSpec("case", "c0", None, 25))
    worker.run_once()
    with session(engine) as s:
        run = s.get(Run, run_id)
        assert run.status == "failed" and "kaboom" in (run.error or "")


def test_restart_recovery_marks_running_failed(engine: Any) -> None:
    with session(engine) as s:
        s.add(Run(id="stale", source_type="case", source="c0", status="running"))
        s.add(Run(id="waiting", source_type="case", source="c1", status="queued"))
        s.commit()
    assert Worker(engine, runner=FakeRunner()).recover() == 1
    with session(engine) as s:
        stale = s.get(Run, "stale")
        assert stale.status == "failed" and stale.error == "server restarted while running"
        assert s.get(Run, "waiting").status == "queued"  # queued jobs survive a restart


def test_import_history_skips_folders_owned_by_api_runs(engine: Any, tmp_path: Path) -> None:
    """A run started from the API owns runs/<folder>; importing must not add it a second time."""
    folder = tmp_path / "runs" / "20261129-100000"
    folder.mkdir(parents=True)
    (folder / "trajectory.json").write_text(json.dumps({"meta": {}, "steps": []}), encoding="utf-8")
    with session(engine) as s:
        s.add(Run(id="api-run-1", source_type="local", source="toy", status="succeeded",
                  run_dir="runs/20261129-100000"))
        s.commit()
    stats = import_history(engine, tmp_path)
    assert stats.runs == 0
    with session(engine) as s:
        assert [r.id for r in s.exec(select(Run)).all()] == ["api-run-1"]
