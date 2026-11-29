"""Day 7 Task 4: the SSE stream replays from the DB and resumes after Last-Event-ID."""

from __future__ import annotations

import json
import time
from typing import Any

from fastapi.testclient import TestClient

from tests.server.conftest import AUTH


def _parse(raw: str) -> list[dict[str, Any]]:
    events = []
    for block in raw.strip().split("\n\n"):
        fields: dict[str, Any] = {}
        for line in block.splitlines():
            if line.startswith(":"):
                continue
            key, _, value = line.partition(": ")
            fields[key] = value
        if fields:
            events.append(fields)
    return events


def _finished(client: TestClient) -> str:
    run_id = client.post("/api/runs", json={"local_example": "toy"}, headers=AUTH).json()["id"]
    deadline = time.monotonic() + 5
    while client.get(f"/api/runs/{run_id}").json()["status"] != "succeeded":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    return run_id


def test_stream_replays_everything_then_ends(client: TestClient) -> None:
    run_id = _finished(client)
    res = client.get(f"/api/runs/{run_id}/events")
    assert res.headers["content-type"].startswith("text/event-stream")
    events = _parse(res.text)
    kinds = [e["event"] for e in events]
    assert kinds == ["status", "status", "step", "step", "step", "status", "end"]
    ids = [int(e["id"]) for e in events if "id" in e]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)
    assert json.loads(events[2]["data"])["number"] == 1
    assert json.loads(events[-1]["data"])["status"] == "succeeded"


def test_reconnect_with_last_event_id_has_no_duplicates(client: TestClient) -> None:
    run_id = _finished(client)
    all_events = [e for e in _parse(client.get(f"/api/runs/{run_id}/events").text) if "id" in e]
    cut = int(all_events[2]["id"])  # pretend the browser saw the first three events
    resumed = [e for e in _parse(client.get(f"/api/runs/{run_id}/events", headers={"Last-Event-ID": str(cut)}).text)
               if "id" in e]
    assert [int(e["id"]) for e in resumed] == [int(e["id"]) for e in all_events if int(e["id"]) > cut]


def test_reconnect_after_the_last_event_just_ends(client: TestClient) -> None:
    run_id = _finished(client)
    last = max(int(e["id"]) for e in _parse(client.get(f"/api/runs/{run_id}/events").text) if "id" in e)
    resumed = _parse(client.get(f"/api/runs/{run_id}/events", headers={"Last-Event-ID": str(last)}).text)
    assert [e["event"] for e in resumed] == ["end"]


def test_bad_last_event_id_is_rejected(client: TestClient) -> None:
    run_id = _finished(client)
    res = client.get(f"/api/runs/{run_id}/events", headers={"Last-Event-ID": "abc"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "validation_error"


def test_stream_for_unknown_run_is_404(client: TestClient) -> None:
    assert client.get("/api/runs/nope/events").status_code == 404
