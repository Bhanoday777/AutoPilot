"""Shared fixtures for the API tests: a temp DB, a fake runner, and a TestClient."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from autopilot.agent import StepEvent
from autopilot.server.app import create_app
from autopilot.server.db import make_engine
from autopilot.server.pipeline import JobOutcome, JobSpec
from autopilot.server.settings import Settings
from autopilot.server.worker import Worker

TOKEN = "test-token-0123456789abcdef"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class StepRunner:
    """A fake job: writes a run folder with a diff + verification, emits `steps` steps."""

    def __init__(self, root: Path, steps: int = 3, verdict: str = "verified") -> None:
        self.root, self.steps, self.verdict = root, steps, verdict
        self.specs: list[JobSpec] = []

    def __call__(self, spec: JobSpec, on_event: Callable[[StepEvent], None], should_stop: Callable[[], bool],
                 on_sandbox: Callable[[Any], None], on_run_dir: Callable[[str], None] = lambda d: None, **_: Any) -> JobOutcome:
        self.specs.append(spec)
        run_dir = self.root / "runs" / f"fake-{len(self.specs)}"
        run_dir.mkdir(parents=True)
        for n in range(1, self.steps + 1):
            on_event(StepEvent(n, spec.max_steps, "groq", "", "read_file", {"path": "calc/stats.py"},
                               f"line {n}", True, {"prompt": 100, "completion": 5}))
        (run_dir / "final.diff").write_text("diff --git a/calc/stats.py b/calc/stats.py\n+x = 2\n", encoding="utf-8")
        (run_dir / "verification.json").write_text(json.dumps(
            {"verdict": self.verdict, "summary": f"{self.verdict}: 9/9 checks passed",
             "checks": [{"name": "Full test suite", "status": "pass", "reason": "4 passed"}]}), encoding="utf-8")
        (run_dir / "result.json").write_text(json.dumps({"summary": "Root cause: x", "verdict": self.verdict}),
                                             encoding="utf-8")
        return JobOutcome("succeeded", self.verdict, f"runs/{run_dir.name}",
                          {"steps": self.steps, "usage": {"calls": self.steps, "prompt_tokens": 300,
                                                          "completion_tokens": 15}})


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    (tmp_path / "runs").mkdir()
    return Settings(root=tmp_path, db_url=f"sqlite:///{tmp_path / 'api.db'}", token=TOKEN,
                    cors_origins=["http://localhost:5173"], docker_check=lambda: (True, "24.0.0"))


@pytest.fixture
def runner(settings: Settings) -> StepRunner:
    return StepRunner(settings.root)


@pytest.fixture
def client(settings: Settings, runner: StepRunner) -> Iterator[TestClient]:
    engine = make_engine(settings.db_url)
    worker = Worker(engine, runner=runner, poll_interval=0.01)
    app = create_app(engine, worker, settings)
    with TestClient(app) as c:
        yield c
