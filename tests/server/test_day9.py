"""Day 9: migrations, serving the web app, titles, time limits, token budgets, auth fixes, doctor, cleanup."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

from autopilot.ops import apply_cleanup, doctor_checks, plan_cleanup
from autopilot.server.app import create_app
from autopilot.server.db import Run, make_engine, session, utcnow
from autopilot.server.pipeline import JobOutcome, JobSpec
from autopilot.server.settings import Settings, daily_budgets
from autopilot.server.usage import usage_by_provider, waiting_reason
from autopilot.server.worker import Worker
from tests.server.conftest import AUTH, TOKEN, StepRunner


# ---- migrations ------------------------------------------------------------------------------------

def test_an_older_database_gets_the_new_columns(tmp_path: Path) -> None:
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)  # the Day 7 run table, without title / waiting
    con.execute("CREATE TABLE run (id VARCHAR PRIMARY KEY, source_type VARCHAR NOT NULL, source VARCHAR NOT NULL, "
                "status VARCHAR NOT NULL, verdict VARCHAR, provider VARCHAR, model VARCHAR, max_steps INTEGER NOT NULL, "
                "steps INTEGER NOT NULL, llm_calls INTEGER NOT NULL, prompt_tokens INTEGER NOT NULL, "
                "completion_tokens INTEGER NOT NULL, queued_at DATETIME NOT NULL, started_at DATETIME, "
                "finished_at DATETIME, error VARCHAR, run_dir VARCHAR, pr_url VARCHAR, cancel_requested BOOLEAN NOT NULL)")
    con.execute("INSERT INTO run VALUES ('r1','local','toy','succeeded',NULL,NULL,NULL,25,3,3,1,1,"
                "'2026-11-29 10:00:00',NULL,NULL,NULL,NULL,NULL,0)")
    con.commit()
    con.close()
    engine = make_engine(f"sqlite:///{db}")
    with session(engine) as s:
        run = s.get(Run, "r1")
        assert run is not None and run.title is None and run.waiting is None and run.steps == 3
        run.title = "works"
        s.add(run)
        s.commit()
    make_engine(f"sqlite:///{db}")  # idempotent: a second start adds nothing and fails on nothing


# ---- the web app is served by the API ----------------------------------------------------------------

@pytest.fixture
def web_client(tmp_path: Path, settings: Settings) -> TestClient:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Autopilot</title>", encoding="utf-8")
    (dist / "assets" / "app-1234.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("not for the web", encoding="utf-8")
    settings.web_dist = dist
    engine = make_engine(settings.db_url)
    return TestClient(create_app(engine, Worker(engine, runner=StepRunner(settings.root)), settings))


def test_serves_the_app_its_assets_and_deep_links(web_client: TestClient) -> None:
    assert "<title>Autopilot</title>" in web_client.get("/").text
    deep = web_client.get("/runs/20261107-152317?step=9")
    assert deep.status_code == 200 and "<title>Autopilot</title>" in deep.text
    asset = web_client.get("/assets/app-1234.js")
    assert asset.text == "console.log(1)" and "immutable" in asset.headers["cache-control"]
    assert web_client.get("/").headers["x-content-type-options"] == "nosniff"


def test_api_routes_and_docs_win_over_the_app(web_client: TestClient) -> None:
    assert web_client.get("/api/health").json()["db"]["ok"] is True
    missing = web_client.get("/api/nope")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"
    assert web_client.get("/openapi.json").json()["info"]["title"] == "Autopilot API"


def test_paths_cannot_escape_the_app_folder(web_client: TestClient) -> None:
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"):
        assert "not for the web" not in web_client.get(path).text


# ---- titles, time limits ------------------------------------------------------------------------------

def test_the_run_title_is_recorded_when_the_job_reports_it(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 't.db'}")

    def titled(spec: JobSpec, on_event: Any, should_stop: Any, on_sandbox: Any, on_run_dir: Any,
               on_title: Callable[[str], None], **_: Any) -> JobOutcome:
        on_title("median() returns the wrong value for even-length lists")
        return JobOutcome("succeeded", "verified", "")

    worker = Worker(engine, runner=titled, poll_interval=0.01)
    run_id = worker.enqueue(JobSpec("local", "toy", None, 25))
    worker.run_once()
    with session(engine) as s:
        assert s.get(Run, run_id).title == "median() returns the wrong value for even-length lists"  # type: ignore[union-attr]


def test_a_run_over_the_time_limit_is_stopped_and_says_why(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 't.db'}")

    def slow(spec: JobSpec, on_event: Any, should_stop: Callable[[], bool], **_: Any) -> JobOutcome:
        while not should_stop():
            time.sleep(0.01)
        return JobOutcome("cancelled", None, "")

    worker = Worker(engine, runner=slow, poll_interval=0.01, run_timeout=0.05)
    run_id = worker.enqueue(JobSpec("local", "toy", None, 25))
    worker.run_once()
    with session(engine) as s:
        run = s.get(Run, run_id)
    assert run is not None and run.status == "failed" and "time limit" in (run.error or "")


# ---- token budgets ------------------------------------------------------------------------------------

def _spent(engine: Any, provider: str, tokens: int, hours_ago: float = 1) -> None:
    with session(engine) as s:
        s.add(Run(id=f"spent-{provider}-{hours_ago}", source_type="local", source="toy", status="succeeded",
                  provider=provider, prompt_tokens=tokens, completion_tokens=0,
                  started_at=utcnow() - timedelta(hours=hours_ago)))
        s.commit()


def test_usage_counts_only_the_last_24_hours(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTOPILOT_DAILY_TOKENS", "groq=200000")
    engine = make_engine(f"sqlite:///{tmp_path / 'u.db'}")
    _spent(engine, "groq", 150_000)
    _spent(engine, "groq", 90_000, hours_ago=30)  # outside the window
    [groq, gemini] = usage_by_provider(engine, ["groq", "gemini"])
    assert (groq.tokens_24h, groq.remaining) == (150_000, 50_000)
    assert (gemini.tokens_24h, gemini.daily_budget, gemini.remaining) == (0, None, None)


def test_a_pinned_run_waits_for_its_budget_and_others_go_ahead(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTOPILOT_DAILY_TOKENS", "groq=200000")
    engine = make_engine(f"sqlite:///{tmp_path / 'w.db'}")
    _spent(engine, "groq", 190_000)
    runner = StepRunner(tmp_path)
    worker = Worker(engine, runner=runner, poll_interval=0.01)
    pinned = worker.enqueue(JobSpec("local", "toy", "groq", 25))
    free = worker.enqueue(JobSpec("local", "toy", None, 25))
    assert worker.run_once() is True  # the unpinned one ran
    assert [s.provider for s in runner.specs] == [None]
    with session(engine) as s:
        waiting = s.get(Run, pinned)
        assert waiting.status == "queued" and "groq" in (waiting.waiting or "")  # type: ignore[union-attr]
        assert s.get(Run, free).status == "succeeded"  # type: ignore[union-attr]
    assert worker.run_once() is False
    assert waiting_reason(engine, None) is None


def test_budgets_parse_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTOPILOT_DAILY_TOKENS", "groq=1000, gemini=x, openrouter=5")
    assert daily_budgets() == {"groq": 1000, "openrouter": 5}


def test_usage_endpoint(client: TestClient) -> None:
    body = client.get("/api/usage").json()
    assert body["window_hours"] == 24 and all("tokens_24h" in p for p in body["providers"])


# ---- auth fixes from the Day 7 review ------------------------------------------------------------------

def test_a_non_ascii_token_is_a_401_not_a_500(client: TestClient) -> None:
    res = client.post("/api/runs", json={"local_example": "toy"},
                      headers={"Authorization": "Bearer töken".encode("utf-8")})
    assert res.status_code == 401


def test_a_bad_body_without_a_token_is_a_401(client: TestClient) -> None:
    res = client.post("/api/runs", content=b"{not json", headers={"Content-Type": "application/json"})
    assert res.status_code == 401
    res = client.post("/api/runs", content=b"{not json", headers={"Content-Type": "application/json", **AUTH})
    assert res.status_code == 422


# ---- doctor and cleanup --------------------------------------------------------------------------------

def test_doctor_reports_every_check_with_a_fix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "GITHUB_TOKEN", "PR_ALLOWED_OWNERS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr("autopilot.ops._docker", lambda: (False, "DockerException", None))
    checks = {c.name: c for c in doctor_checks(tmp_path)}
    assert checks[".env file"].level == "fail" and checks["Docker"].level == "fail"
    assert checks["LLM providers"].level == "fail" and "GROQ_API_KEY" in checks["LLM providers"].fix
    assert checks["GitHub token"].level == "warn" and checks["Web app"].level == "warn"
    assert all(c.fix for c in checks.values() if c.level != "ok")


def test_cleanup_keeps_runs_that_evals_the_demo_or_prs_use(tmp_path: Path) -> None:
    for name in ("old-eval", "old-demo", "old-free", "new-free"):
        (tmp_path / "runs" / name).mkdir(parents=True)
        (tmp_path / "runs" / name / "trajectory.json").write_text("{}", encoding="utf-8")
    old = time.time() - 40 * 86400
    for name in ("old-eval", "old-demo", "old-free"):
        os.utime(tmp_path / "runs" / name, (old, old))
    (tmp_path / "evals" / "e").mkdir(parents=True)
    (tmp_path / "evals" / "e" / "results.json").write_text(json.dumps({"cases": [{"run_dir": "runs/old-eval"}]}),
                                                          encoding="utf-8")
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "featured.json").write_text(json.dumps({"runs": ["old-demo"]}), encoding="utf-8")
    plan = plan_cleanup(30, root=tmp_path)
    assert [p.name for p in plan.remove] == ["old-free"] and plan.kept_referenced == 2
    apply_cleanup(plan, root=tmp_path)
    assert sorted(p.name for p in (tmp_path / "runs").iterdir()) == ["new-free", "old-demo", "old-eval"]


def test_token_constant_is_still_the_fixture_token() -> None:
    assert TOKEN.startswith("test-token")


# ---- redesign: the step trace in run lists --------------------------------------------------------------

def test_step_kinds() -> None:
    from autopilot.server.trace import step_kind
    assert [step_kind("read_file", "calc.py (lines"), step_kind("edit_file", "Edited x"), step_kind("search_code", "ERROR: x"),
            step_kind("run_tests", "exit_code=1\n"), step_kind("run_tests", "exit_code=0\n"), step_kind("finish", "Finished."),
            step_kind(None, "(accepted as finish: x)"), step_kind(None, "(no tool call)"),
            step_kind("run_command", "exit_code=2")] == list("ewrfpddnf")


def test_runs_carry_their_trace(client: TestClient) -> None:
    run_id = client.post("/api/runs", json={"local_example": "toy"}, headers=AUTH).json()["id"]
    deadline = time.monotonic() + 5
    while client.get(f"/api/runs/{run_id}").json()["status"] != "succeeded":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert client.get(f"/api/runs/{run_id}").json()["trace"] == "eee"  # StepRunner: three read_file steps
    assert client.get("/api/runs").json()["items"][0]["trace"] == "eee"
