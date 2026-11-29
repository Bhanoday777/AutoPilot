"""Day 7 Task 4: runs routes (fake runner, no Docker, no LLM)."""

from __future__ import annotations

import time
from typing import Any

from fastapi.testclient import TestClient

from tests.server.conftest import AUTH


def _wait_done(client: TestClient, run_id: str, timeout: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while True:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] in ("succeeded", "failed", "cancelled"):
            return run
        assert time.monotonic() < deadline, run
        time.sleep(0.02)


def test_create_run_and_watch_it_finish(client: TestClient) -> None:
    res = client.post("/api/runs", json={"local_example": "toy", "provider": "groq", "max_steps": 10}, headers=AUTH)
    assert res.status_code == 201, res.text
    created = res.json()
    assert created["status"] == "queued" and created["source_type"] == "local" and created["max_steps"] == 10
    run = _wait_done(client, created["id"])
    assert run["status"] == "succeeded" and run["verdict"] == "verified" and run["steps"] == 3
    assert run["prompt_tokens"] == 300 and run["elapsed_seconds"] is not None
    steps = client.get(f"/api/runs/{created['id']}/steps").json()
    assert [s["number"] for s in steps] == [1, 2, 3] and steps[0]["args"] == {"path": "calc/stats.py"}
    assert client.get(f"/api/runs/{created['id']}/diff").json()["diff"].startswith("diff --git")
    ver = client.get(f"/api/runs/{created['id']}/verification").json()
    assert ver["verdict"] == "verified" and ver["checks"][0]["status"] == "pass"


def test_list_filters_and_pagination(client: TestClient) -> None:
    ids = [client.post("/api/runs", json={"case_id": "cachetools-423"}, headers=AUTH).json()["id"] for _ in range(3)]
    for run_id in ids:
        _wait_done(client, run_id)
    page = client.get("/api/runs", params={"limit": 2, "offset": 0}).json()
    assert page["total"] == 3 and len(page["items"]) == 2 and page["limit"] == 2 and page["offset"] == 0
    assert page["items"][0]["id"] == ids[-1]  # newest first
    assert client.get("/api/runs", params={"status": "succeeded"}).json()["total"] == 3
    assert client.get("/api/runs", params={"verdict": "rejected"}).json()["total"] == 0
    assert client.get("/api/runs", params={"source": "case"}).json()["total"] == 3
    assert client.get("/api/runs", params={"source": "issue_url"}).json()["total"] == 0


def test_unknown_run_is_404_in_the_error_shape(client: TestClient) -> None:
    res = client.get("/api/runs/nope")
    assert res.status_code == 404 and res.json() == {"error": {"code": "not_found", "message": "Run not found: nope"}}


def test_validation_errors_use_the_error_shape(client: TestClient) -> None:
    for body in ({}, {"case_id": "a", "local_example": "toy"}, {"local_example": "toy", "max_steps": 0},
                 {"local_example": "toy", "max_steps": 51}, {"local_example": "toy", "provider": "cerebras"},
                 {"local_example": "toy", "surprise": 1}, {"case_id": "../../etc"}):
        res = client.post("/api/runs", json=body, headers=AUTH)
        assert res.status_code == 422, (body, res.text)
        assert res.json()["error"]["code"] == "validation_error" and res.json()["error"]["message"]


def test_diff_and_verification_404_before_the_run_finishes(client: TestClient, settings: Any) -> None:
    from autopilot.server.db import Run, make_engine, session

    with session(make_engine(settings.db_url)) as s:
        s.add(Run(id="pending", source_type="case", source="x", status="queued"))
        s.commit()
    assert client.get("/api/runs/pending/diff").status_code == 404
    assert client.get("/api/runs/pending/verification").status_code == 404


def test_cancel_endpoint(client: TestClient, settings: Any) -> None:
    from autopilot.server.db import Run, make_engine, session

    with session(make_engine(settings.db_url)) as s:  # a queued run the worker hasn't picked up yet
        s.add(Run(id="later", source_type="case", source="x", status="running"))
        s.commit()
    res = client.post("/api/runs/later/cancel", headers=AUTH)
    assert res.status_code == 200 and res.json()["cancel_requested"] is True
    done = client.post(f"/api/runs/{_finished_run(client)}/cancel", headers=AUTH)
    assert done.status_code == 409 and done.json()["error"]["code"] == "run_finished"


def _finished_run(client: TestClient) -> str:
    run_id = client.post("/api/runs", json={"local_example": "toy"}, headers=AUTH).json()["id"]
    _wait_done(client, run_id)
    return run_id


def test_health(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["docker"] == {"ok": True, "detail": "24.0.0"}
    assert body["db"]["ok"] is True and "queue" in body
    assert all(set(p) == {"name", "model"} for p in body["providers"])
