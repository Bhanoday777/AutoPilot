"""Day 7 Task 5: cases and evals routes, on the real cases/ and evals/ folders."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from autopilot.config import PROJECT_ROOT
from autopilot.server.db import make_engine
from autopilot.server.history import import_history

SECRET_KEYS = ("hidden_tests", "fix_commit", "base_commit")


@pytest.fixture
def catalog(client: TestClient, settings: Any) -> TestClient:
    import_history(make_engine(settings.db_url), PROJECT_ROOT)  # the real evals/ (runs/ too)
    client.app.state.settings.root = PROJECT_ROOT  # type: ignore[attr-defined]
    return client


def _walk_keys(obj: Any) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in _walk_keys(v)}
    if isinstance(obj, list):
        return {k for v in obj for k in _walk_keys(v)}
    return set()


def test_cases_never_expose_hidden_tests_or_commits(catalog: TestClient) -> None:
    cases = catalog.get("/api/cases").json()
    assert len(cases) == 12 and {"id", "repo", "issue_title", "difficulty"} <= set(cases[0])
    one = catalog.get("/api/cases/inflect-242").json()
    assert one["difficulty"] == "easy" and one["issue_title"]
    assert any(r["eval"] == "day6" and r["category"] == "resolved" for r in one["results"])
    for payload in (cases, one):
        assert not (_walk_keys(payload) & set(SECRET_KEYS))


def test_unknown_case_is_404(catalog: TestClient) -> None:
    assert catalog.get("/api/cases/nope").status_code == 404
    assert catalog.get("/api/cases/..%2F..%2Fetc").status_code in (404, 422)


def test_evals_list_and_detail(catalog: TestClient) -> None:
    evals = {e["name"]: e for e in catalog.get("/api/evals").json()}
    assert evals["baseline"]["headline"]["resolved"] == 2 and evals["baseline"]["headline"]["scored"] == 9
    day6 = catalog.get("/api/evals/day6").json()
    assert len(day6["cases"]) == 12 and day6["categories"]["resolved"] == 3
    assert day6["by_difficulty"]["easy"]["resolved"] == 1
    assert catalog.get("/api/evals/nope").status_code == 404


def test_compare_baseline_and_day6(catalog: TestClient) -> None:
    cmp = catalog.get("/api/evals/compare", params={"a": "baseline", "b": "day6"}).json()
    assert cmp["original"] == {"a_resolved": 2, "a_scored": 9, "b_resolved": 3, "b_scored": 9}
    assert cmp["held_out"] == {"resolved": 0, "scored": 3}
    change = {c["case_id"]: c["change"] for c in cmp["cases"]}
    assert change["inflect-242"] == "newly_resolved" and change["more-itertools-1304"] == "regressed"
    assert {c["case_id"] for c in cmp["held_out_cases"]} == {"emoji-117", "humanize-333", "tenacity-478"}
    assert catalog.get("/api/evals/compare", params={"a": "baseline", "b": "nope"}).status_code == 404
