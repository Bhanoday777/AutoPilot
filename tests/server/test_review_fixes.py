"""Fixes from the Day 7 whole-branch review; each test reproduces a reviewer finding."""

from __future__ import annotations

import json
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from autopilot.config import PROJECT_ROOT
from autopilot.server import sse as sse_module
from autopilot.server.app import create_app
from autopilot.server.db import Run, RunEvent, make_engine, session
from autopilot.server.history import import_history
from autopilot.server.pipeline import JobOutcome, JobSpec, run_job
from autopilot.server.redact import redact
from autopilot.server.sse import stream_events
from autopilot.server.worker import Worker, status_payload
from tests.server.conftest import StepRunner


# ---- Important 1: escaped Windows paths (str(OSError), repr) were not redacted -------------------

def test_redacts_escaped_windows_paths() -> None:
    target = PROJECT_ROOT / "runs" / "x.json"
    err = str(FileNotFoundError(2, "No such file or directory", str(target)))  # doubles the backslashes
    assert "\\\\" in err or "/" in str(target)
    out = redact(err)
    assert str(PROJECT_ROOT) not in out and "OneDrive" not in out and "runs/x.json" in out
    assert "bhano" not in redact(repr(str(Path("C:/Users/bhano/AppData/tmp/a.py"))))
    assert "someone" not in redact(r"c:\users\someone\project\a.py")  # lowercase drive and folder


# ---- Important 2: the final status event could be skipped (SSE end race) ---------------------------

def test_stream_never_ends_before_the_final_status_event(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 's.db'}")
    with session(engine) as s:
        s.add(Run(id="r", source_type="local", source="toy", status="running"))
        s.commit()
    finished = {"done": False}

    def finish_now() -> None:  # what Worker._finish does, in one transaction
        with session(engine) as s:
            run = s.get(Run, "r")
            run.status, run.verdict = "succeeded", "verified"
            s.add(run)
            s.add(RunEvent(run_id="r", type="status", payload=json.dumps(status_payload(run))))
            s.commit()
        finished["done"] = True

    real_session = sse_module.session

    @contextmanager
    def racing_session(eng: Any) -> Iterator[Session]:
        with real_session(eng) as s:
            original_exec = s.exec

            def exec_then_finish(stmt: Any, *a: Any, **kw: Any) -> Any:
                result = original_exec(stmt, *a, **kw)
                if not finished["done"]:
                    rows = result.all()
                    finish_now()  # the worker commits right after the events query ran
                    return _Rows(rows)
                return result

            s.exec = exec_then_finish  # type: ignore[method-assign]
            yield s

    monkeypatch.setattr(sse_module, "session", racing_session)
    text = "".join(stream_events(engine, "r", 0, poll=0.0, keepalive=60))
    kinds = [line.split(": ", 1)[1] for line in text.splitlines() if line.startswith("event: ")]
    assert kinds == ["status", "end"], text


class _Rows:
    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows

    def all(self) -> list[Any]:
        return self.rows


# ---- Important 3: interrupted API runs were imported a second time ---------------------------------

def test_run_dir_is_recorded_before_the_job_can_crash(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 'w.db'}")
    folder = tmp_path / "runs" / "20261129-101501"

    def crash_after_folder(spec: JobSpec, on_event: Any, should_stop: Any, on_sandbox: Any,
                           on_run_dir: Any, **_: Any) -> JobOutcome:
        folder.mkdir(parents=True)
        (folder / "trajectory.json").write_text(json.dumps({"meta": {}, "steps": []}), encoding="utf-8")
        on_run_dir("runs/20261129-101501")
        raise RuntimeError("worker died mid-run")

    worker = Worker(engine, runner=crash_after_folder, poll_interval=0.01)
    run_id = worker.enqueue(JobSpec("local", "toy", None, 25))
    worker.run_once()
    import_history(engine, tmp_path)
    with session(engine) as s:
        runs = s.exec(select(Run)).all()
    assert [(r.id, r.status, r.run_dir) for r in runs] == [(run_id, "failed", "runs/20261129-101501")]


def test_run_job_reports_its_folder_early(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.server.test_pipeline import GIVE_UP, PipelineSandbox
    from autopilot.config import ProviderConfig
    from autopilot.server import pipeline
    from tests.fakes import FakeLLM

    monkeypatch.setattr(pipeline, "Sandbox", PipelineSandbox)
    monkeypatch.setattr(pipeline, "load_providers", lambda only=None: [ProviderConfig("groq", "u", "k", "m")])
    monkeypatch.setattr(pipeline, "LLM", lambda providers: FakeLLM([GIVE_UP]))
    monkeypatch.setattr(pipeline, "RUNS_ROOT", tmp_path / "runs")
    seen: list[str] = []
    out = run_job(JobSpec("local", "toy", None, 25), lambda e: None, lambda: False, lambda sb: None,
                  on_run_dir=seen.append)
    assert seen == [out.run_dir]


# ---- Re-graded Important 4: cancel emitted a stale "running" event after the terminal one ------------

def test_cancel_never_emits_a_stale_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 'c.db'}")
    with session(engine) as s:
        s.add(Run(id="r", source_type="local", source="toy", status="succeeded"))
        s.commit()
    stale = Run(id="r", source_type="local", source="toy", status="running")  # what cancel read before _finish
    monkeypatch.setattr(Session, "get", lambda self, model, key, **kw: stale if model is Run else None)
    Worker(engine, runner=StepRunner(tmp_path)).cancel("r")
    monkeypatch.undo()
    with session(engine) as s:
        events = s.exec(select(RunEvent).where(RunEvent.run_id == "r")).all()
        assert s.get(Run, "r").status == "succeeded"
    assert events == []


# ---- Re-graded Important 5: one DB error killed the worker thread for good ---------------------------

def test_worker_survives_an_internal_error(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 'k.db'}")
    worker = Worker(engine, runner=StepRunner(tmp_path), poll_interval=0.01)
    real_finish, calls = worker._finish, {"n": 0}

    def flaky_finish(run_id: str, outcome: JobOutcome) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database is locked")
        real_finish(run_id, outcome)

    worker._finish = flaky_finish  # type: ignore[method-assign]
    first = worker.enqueue(JobSpec("local", "toy", None, 25))
    second = worker.enqueue(JobSpec("local", "toy", None, 25))
    worker.start()
    try:
        deadline = time.monotonic() + 5
        while True:
            with session(engine) as s:
                statuses = (s.get(Run, first).status, s.get(Run, second).status)
            if statuses[1] == "succeeded":
                break
            assert time.monotonic() < deadline, statuses
            time.sleep(0.02)
    finally:
        worker.stop()
    assert statuses[0] == "failed"  # the run whose finish crashed is marked failed, not left running


# ---- Re-graded Important 7: queued issue runs weren't re-checked against the allowlist ---------------

def test_issue_run_rechecks_the_allowlist_when_it_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PR_ALLOWED_OWNERS", "Bhanoday777")
    out = run_job(JobSpec("issue_url", "https://github.com/someone-else/repo/issues/1", None, 25),
                  lambda e: None, lambda: False, lambda sb: None)
    assert out.status == "failed" and "PR_ALLOWED_OWNERS" in (out.error or "")


# ---- Re-graded Important 3b: 500s lost CORS headers and printed unredacted tracebacks -----------------

def test_unexpected_errors_are_clean_json_with_cors(settings: Any, capsys: pytest.CaptureFixture[str]) -> None:
    engine = make_engine(settings.db_url)
    app = create_app(engine, Worker(engine, runner=StepRunner(settings.root)), settings)

    @app.get("/api/boom")
    def boom() -> None:
        raise RuntimeError(f"failed reading {PROJECT_ROOT / 'runs' / 'x.json'}")

    client = TestClient(app, raise_server_exceptions=False)
    res = client.get("/api/boom", headers={"Origin": "http://localhost:5173"})
    assert res.status_code == 500 and res.json()["error"]["code"] == "internal_error"
    assert str(PROJECT_ROOT) not in res.text and "runs/x.json" in res.text
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"
    captured = capsys.readouterr()
    assert str(PROJECT_ROOT) not in captured.out + captured.err
