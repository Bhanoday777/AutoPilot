"""Day 7 Task 5: token auth on every POST, body limits, CORS, allowlist, and no leaks."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from autopilot.config import PROJECT_ROOT
from autopilot.server.db import Run, Step, make_engine, session
from tests.server.conftest import AUTH

POST_ROUTES = [("/api/runs", {"local_example": "toy"}), ("/api/runs/x/cancel", None), ("/api/runs/x/pr", {})]


@pytest.mark.parametrize("path,body", POST_ROUTES)
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "test-token"},
                                     {"Authorization": "Basic dGVzdA=="}])
def test_every_post_needs_the_token(client: TestClient, path: str, body: dict | None, headers: dict) -> None:
    res = client.post(path, json=body, headers=headers)
    assert res.status_code == 401, res.text
    assert res.json()["error"]["code"] == "unauthorized"
    assert client.get("/api/runs").json()["total"] == 0  # nothing was queued


def test_oversized_body_is_rejected(client: TestClient) -> None:
    res = client.post("/api/runs", content=b"{" + b" " * 70_000 + b"}", headers={**AUTH, "Content-Type": "application/json"})
    assert res.status_code == 413 and res.json()["error"]["code"] == "payload_too_large"


def test_cors_allows_only_the_frontend_origin(client: TestClient) -> None:
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization"}
    ok = client.options("/api/runs", headers={"Origin": "http://localhost:5173", **pre})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.options("/api/runs", headers={"Origin": "http://evil.example", **pre})
    assert "access-control-allow-origin" not in bad.headers


def test_issue_url_for_a_non_allowlisted_owner_is_refused(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PR_ALLOWED_OWNERS", "Bhanoday777")
    res = client.post("/api/runs", json={"issue_url": "https://github.com/someone-else/repo/issues/1"}, headers=AUTH)
    assert res.status_code == 403 and res.json()["error"]["code"] == "owner_not_allowed"
    assert client.get("/api/runs").json()["total"] == 0
    bad = client.post("/api/runs", json={"issue_url": "https://gitlab.com/a/b/issues/1"}, headers=AUTH)
    assert bad.status_code == 422


def test_no_secrets_or_absolute_paths_in_any_get(client: TestClient, settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_fake_secret_key_for_leak_test_123")
    monkeypatch.setenv("GITHUB_TOKEN", "github_pat_FAKE_leak_test_0123456789")
    abs_path = str(PROJECT_ROOT / "runs" / "leak")
    with session(make_engine(settings.db_url)) as s:
        s.add(Run(id="leak", source_type="local", source="toy", status="failed",
                  error=f"crashed in {abs_path} with gsk_fake_secret_key_for_leak_test_123 org_01k0w3jhxfed2bsb229nd7wx9j"))
        s.add(Step(run_id="leak", number=1, provider="groq", tool="run_command",
                   args=json.dumps({"command": "cat C:\\Users\\bhano\\.env"}),
                   result="GITHUB_TOKEN=github_pat_FAKE_leak_test_0123456789"))
        s.commit()
    bodies = [client.get(p).text for p in ("/api/health", "/api/runs", "/api/runs/leak", "/api/runs/leak/steps",
                                            "/api/runs/leak/events", "/api/cases", "/api/evals")]
    for body in bodies:
        for leaked in ("gsk_fake", "github_pat_FAKE", "org_01k0", str(PROJECT_ROOT), "C:\\\\Users", "C:\\Users"):
            assert leaked not in body, (leaked, body[:300])
    assert "runs/leak" in bodies[2]
