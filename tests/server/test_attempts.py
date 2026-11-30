"""Day 11: several independent attempts; the verifier picks the fix to keep."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

from autopilot.agent import StepEvent
from autopilot.config import ProviderConfig
from autopilot.server import pipeline
from autopilot.server.db import Run, Step, make_engine, session
from autopilot.server.pipeline import JobOutcome, JobSpec, run_job
from autopilot.server.worker import Worker
from tests.server.conftest import AUTH


def _out(verdict: str | None, status: str = "succeeded", n: int = 0, tokens: int = 100) -> JobOutcome:
    return JobOutcome(status, verdict, f"runs/a{n}",
                      {"usage": {"calls": 1, "prompt_tokens": tokens, "completion_tokens": 1}, "steps": 3})


@pytest.fixture
def scripted(monkeypatch: pytest.MonkeyPatch) -> Callable[[list[tuple[JobOutcome, int]]], list[int]]:
    """run_job with the per-attempt work replaced by a script of (outcome, checks passed)."""
    monkeypatch.setattr(pipeline, "_resolve", lambda spec: pipeline._Source("# Bug", "x", {}, title="Bug"))
    monkeypatch.setattr(pipeline, "load_providers", lambda only=None: [ProviderConfig("groq", "u", "k", "m")])

    def install(script: list[tuple[JobOutcome, int]]) -> list[int]:
        calls: list[int] = []

        def fake(spec: Any, src: Any, providers: Any, attempt: int, *rest: Any) -> tuple[JobOutcome, int]:
            calls.append(attempt)
            return script[attempt - 1]

        monkeypatch.setattr(pipeline, "_attempt", fake)
        return calls

    return install


def _run(attempts: int, seen_dirs: list[str] | None = None, stop: bool = False) -> JobOutcome:
    return run_job(JobSpec("local", "toy", None, 25, attempts), lambda e: None, lambda: stop, lambda sb: None,
                   on_run_dir=(seen_dirs.append if seen_dirs is not None else lambda d: None))


def test_stops_at_the_first_verified_attempt(scripted: Any) -> None:
    calls = scripted([(_out("rejected", n=1), 7), (_out("verified", n=2), 9), (_out("verified", n=3), 9)])
    out = _run(3)
    assert calls == [1, 2] and out.verdict == "verified" and out.run_dir == "runs/a2"
    assert out.result["chosen_attempt"] == 2
    assert out.result["usage"] == {"calls": 2, "prompt_tokens": 200, "completion_tokens": 2}  # both attempts


def test_without_a_verified_fix_keeps_the_attempt_with_the_most_passing_checks(scripted: Any) -> None:
    scripted([(_out("rejected", n=1), 5), (_out("rejected", n=2), 8), (_out("unverified", n=3), 6)])
    dirs: list[str] = []
    out = _run(3, dirs)
    assert out.run_dir == "runs/a2" and out.result["chosen_attempt"] == 2
    assert dirs[-1] == "runs/a2"  # the run points at the kept attempt's folder
    assert [a["checks_passed"] for a in out.result["attempts"]] == [5, 8, 6]


def test_a_single_attempt_is_unchanged(scripted: Any) -> None:
    calls = scripted([(_out("rejected", n=1), 5)])
    out = _run(1)
    assert calls == [1] and "chosen_attempt" not in out.result


def test_cancelling_or_running_out_of_time_stops_further_attempts(scripted: Any) -> None:
    calls = scripted([(_out(None, status="cancelled", n=1), 0), (_out("verified", n=2), 9)])
    assert _run(3).status == "cancelled" and calls == [1]
    calls = scripted([(_out("rejected", n=1), 5), (_out("verified", n=2), 9)])
    _run(3, stop=True)
    assert calls == [1]


def test_a_failure_before_any_run_folder_is_not_retried(scripted: Any) -> None:
    calls = scripted([(JobOutcome("failed", None, "", error="setup failed"), 0), (_out("verified", n=2), 9)])
    assert _run(3).status == "failed" and calls == [1]


def test_the_worker_tags_steps_with_their_attempt_and_records_the_kept_one(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 'a.db'}")

    def two_tries(spec: JobSpec, on_event: Callable[[StepEvent], None], should_stop: Any, on_sandbox: Any,
                  on_run_dir: Any, on_attempt: Callable[[int], None], **_: Any) -> JobOutcome:
        for attempt in (1, 2):
            on_attempt(attempt)
            on_event(StepEvent(1, 25, "groq", "", "read_file", {"path": "a.py"}, "ok", True, {"prompt": 10}))
        return JobOutcome("succeeded", "verified", "", {"chosen_attempt": 2})

    worker = Worker(engine, runner=two_tries, poll_interval=0.01)
    run_id = worker.enqueue(JobSpec("local", "toy", None, 25, attempts=2))
    worker.run_once()
    with session(engine) as s:
        run = s.get(Run, run_id)
        steps = s.exec(__import__("sqlmodel").select(Step).where(Step.run_id == run_id)).all()
    assert run is not None and (run.attempts, run.attempt) == (2, 2)
    assert [st.attempt for st in steps] == [1, 2]


def test_the_api_accepts_one_to_three_attempts(client: TestClient) -> None:
    ok = client.post("/api/runs", json={"local_example": "toy", "attempts": 3}, headers=AUTH)
    assert ok.status_code == 201 and ok.json()["attempts"] == 3
    assert client.post("/api/runs", json={"local_example": "toy", "attempts": 4}, headers=AUTH).status_code == 422
    assert client.post("/api/runs", json={"local_example": "toy", "attempts": 0}, headers=AUTH).status_code == 422
