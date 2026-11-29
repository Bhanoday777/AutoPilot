"""Day 7 Task 5: POST /api/runs/{id}/pr (fake GitHub client; no network, no Docker)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from autopilot.github_client import PRResult
from autopilot.server.db import Run, make_engine, session
from tests.server.conftest import AUTH

ISSUE_URL = "https://github.com/Bhanoday777/AutoPilot-demo/issues/1"


class FakeGitHub:
    def fetch_issue(self, ref: Any) -> Any:
        return SimpleNamespace(number=ref.number, title="median() is wrong", html_url=ISSUE_URL, private=False,
                               default_branch="main", clone_url="https://github.com/Bhanoday777/AutoPilot-demo.git")


def _finished_issue_run(settings: Any, run_id: str, verdict: str, issue_url: str = ISSUE_URL) -> None:
    run_dir = Path(settings.root) / "runs" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "final.diff").write_text("diff --git a/calc/stats.py b/calc/stats.py\n--- a/calc/stats.py\n"
                                        "+++ b/calc/stats.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n", encoding="utf-8")
    (run_dir / "verification.json").write_text(json.dumps(
        {"verdict": verdict, "summary": f"{verdict}: 9/9", "checks": [
            {"name": "Full test suite", "status": "pass", "reason": "4 passed"}]}), encoding="utf-8")
    (run_dir / "result.json").write_text(json.dumps({
        "summary": "Root cause: x", "steps": 8, "seconds": 90, "issue_url": issue_url, "verdict": verdict,
        "finish": {"root_cause": "median used the upper middle", "fix_description": "average the two middle values",
                   "test_evidence": "repro failed then passed", "gave_up": False},
        "usage": {"calls": 8, "prompt_tokens": 12000, "completion_tokens": 900, "calls_per_provider": {"groq": 8}}}),
        encoding="utf-8")
    (run_dir / "trajectory.json").write_text(json.dumps({"meta": {"issue": issue_url}, "steps": []}), encoding="utf-8")
    with session(make_engine(settings.db_url)) as s:
        s.add(Run(id=run_id, source_type="issue_url", source=issue_url, status="succeeded", verdict=verdict,
                  run_dir=f"runs/{run_id}"))
        s.commit()


@pytest.fixture
def pr_client(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("PR_ALLOWED_OWNERS", "Bhanoday777")
    client.app.state.github_factory = FakeGitHub  # type: ignore[attr-defined]
    opened: list[str] = []

    def fake_opener(run_dir: Path, issue_url: str) -> PRResult:
        opened.append(issue_url)
        return PRResult("https://github.com/Bhanoday777/AutoPilot-demo/pull/9", 9, created=True)

    client.app.state.pr_opener = fake_opener  # type: ignore[attr-defined]
    client.app.state.opened = opened  # type: ignore[attr-defined]
    return client


def test_dry_run_returns_the_body_without_opening(pr_client: TestClient, settings: Any) -> None:
    _finished_issue_run(settings, "ok-run", "verified")
    res = pr_client.post("/api/runs/ok-run/pr", json={}, headers=AUTH)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["opened"] is False and body["url"] is None and body["verdict"] == "verified"
    assert body["title"] == "Fix #1: median() is wrong" and body["branch"].startswith("autopilot/issue-1-")
    assert "Fixes #1" in body["body"] and "median used the upper middle" in body["body"]
    assert pr_client.app.state.opened == []  # type: ignore[attr-defined]


def test_open_only_for_verified_runs(pr_client: TestClient, settings: Any) -> None:
    _finished_issue_run(settings, "bad-run", "rejected")
    assert pr_client.post("/api/runs/bad-run/pr", json={}, headers=AUTH).status_code == 200  # dry run is fine
    res = pr_client.post("/api/runs/bad-run/pr", json={"open": True}, headers=AUTH)
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_verified"
    assert pr_client.app.state.opened == []  # type: ignore[attr-defined]


def test_open_verified_run_records_the_url(pr_client: TestClient, settings: Any) -> None:
    _finished_issue_run(settings, "ok-run", "verified")
    res = pr_client.post("/api/runs/ok-run/pr", json={"open": True}, headers=AUTH)
    assert res.status_code == 200 and res.json()["opened"] is True
    assert res.json()["url"] == "https://github.com/Bhanoday777/AutoPilot-demo/pull/9"
    assert pr_client.get("/api/runs/ok-run").json()["pr_url"].endswith("/pull/9")


def test_non_allowlisted_owner_is_refused(pr_client: TestClient, settings: Any) -> None:
    _finished_issue_run(settings, "other", "verified", "https://github.com/someone-else/repo/issues/3")
    for body in ({}, {"open": True}):
        res = pr_client.post("/api/runs/other/pr", json=body, headers=AUTH)
        assert res.status_code == 403 and res.json()["error"]["code"] == "owner_not_allowed"


def test_pr_needs_an_issue_run_that_finished(pr_client: TestClient, settings: Any) -> None:
    with session(make_engine(settings.db_url)) as s:
        s.add(Run(id="case-run", source_type="case", source="parse-220", status="succeeded", verdict="verified"))
        s.add(Run(id="busy", source_type="issue_url", source=ISSUE_URL, status="running"))
        s.commit()
    assert pr_client.post("/api/runs/case-run/pr", json={}, headers=AUTH).json()["error"]["code"] == "not_an_issue_run"
    assert pr_client.post("/api/runs/busy/pr", json={}, headers=AUTH).json()["error"]["code"] == "run_not_finished"
    assert pr_client.post("/api/runs/nope/pr", json={}, headers=AUTH).status_code == 404
