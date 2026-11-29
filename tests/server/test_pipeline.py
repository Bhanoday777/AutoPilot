"""Day 7 Task 2: run_job wraps the same flow as `cli fix` (fake sandbox + fake LLM)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from autopilot.agent import StepEvent
from autopilot.config import ProviderConfig
from autopilot.sandbox import CmdResult
from autopilot.server import pipeline
from autopilot.server.pipeline import JobSpec, run_job
from tests.fakes import FakeLLM, FakeSandbox, tool_msg

GIVE_UP = tool_msg("finish", json.dumps({"root_cause": "median uses the upper middle", "fix_description": "none",
                                         "test_evidence": "repro fails", "gave_up": True}), "cf")


class PipelineSandbox(FakeSandbox):
    """Enough of Sandbox for run_job: context manager, copy_in, install, rev-parse."""

    instances: list["PipelineSandbox"] = []

    def __init__(self, test_cmd: str | None = None) -> None:
        super().__init__({"calc/stats.py": "x = 1\n"}, tests_pass=True)
        self.container_id = "fake-container"
        self.closed = False
        PipelineSandbox.instances.append(self)

    def __enter__(self) -> "PipelineSandbox":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.closed = True

    def copy_in(self, local_dir: Any) -> CmdResult:
        return CmdResult(0, "")

    def install(self, timeout: int = 600) -> CmdResult:
        return CmdResult(0, "")

    def exec(self, cmd: str, workdir: str = "", timeout: int = 120) -> CmdResult:
        if cmd == "git rev-parse HEAD":
            return CmdResult(0, "abc123\n")
        return super().exec(cmd, workdir, timeout)


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[Any]:
    script: list[Any] = [tool_msg("list_files", "{}", "c1"), GIVE_UP]
    monkeypatch.setattr(pipeline, "Sandbox", PipelineSandbox)
    monkeypatch.setattr(pipeline, "load_providers",
                        lambda only=None: [ProviderConfig("groq", "https://x", "k", "openai/gpt-oss-120b")])
    monkeypatch.setattr(pipeline, "LLM", lambda providers: FakeLLM(script))
    monkeypatch.setattr(pipeline, "RUNS_ROOT", tmp_path / "runs")
    PipelineSandbox.instances.clear()
    return script


def test_run_job_local_example(fakes: list[Any]) -> None:
    events: list[StepEvent] = []
    sandboxes: list[Any] = []
    out = run_job(JobSpec("local", "toy", "groq", 25), on_event=events.append, should_stop=lambda: False,
                  on_sandbox=sandboxes.append)
    assert out.status == "succeeded" and out.error is None
    assert out.run_dir.startswith("runs/") and out.verdict in ("verified", "unverified", "rejected")
    assert [e.tool for e in events] == ["list_files", "finish"]
    assert sandboxes and sandboxes[0].container_id == "fake-container"
    saved = Path(fakes and pipeline.RUNS_ROOT.parent / out.run_dir)
    assert (saved / "result.json").is_file() and (saved / "verification.json").is_file()
    assert out.result["steps"] == 2 and out.result["usage"]["calls"] == 2


def test_run_job_cancelled_skips_verification(fakes: list[Any]) -> None:
    out = run_job(JobSpec("local", "toy", None, 25), on_event=lambda e: None, should_stop=lambda: True,
                  on_sandbox=lambda sb: None)
    assert out.status == "cancelled" and out.verdict is None
    assert PipelineSandbox.instances[0].closed  # the sandbox was removed


def test_unknown_local_example_fails_cleanly(fakes: list[Any]) -> None:
    out = run_job(JobSpec("local", "nope", None, 25), on_event=lambda e: None, should_stop=lambda: False,
                  on_sandbox=lambda sb: None)
    assert out.status == "failed" and "Unknown local example" in (out.error or "")
