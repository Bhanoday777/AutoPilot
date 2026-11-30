"""Day 10: the repo watcher turns labelled issues into runs, comments, and verified pull requests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from autopilot.github_client import GitHubError, IssueRef, PRResult
from autopilot.pr_flow import PRFlowError
from autopilot.server.app import create_app
from autopilot.server.db import Run, WatchedIssue, make_engine, session
from autopilot.server.pipeline import JobSpec
from autopilot.server.watcher import SIGNATURE, Watcher, load_watch_config
from autopilot.server.worker import Worker
from tests.server.conftest import StepRunner

URL = "https://github.com/me/demo/issues/{}"


class FakeGitHub:
    def __init__(self, issues: dict[str, list[tuple[int, str, str]]] | None = None) -> None:
        self.issues = issues or {"me/demo": [(1, "median() is wrong", URL.format(1))]}
        self.comments: list[tuple[str, str]] = []
        self.fail_listing = False

    def labelled_issues(self, full_name: str, label: str) -> list[tuple[int, str, str]]:
        if self.fail_listing:
            raise GitHubError("Listing failed: 503")
        assert label == "autopilot"
        return self.issues.get(full_name, [])

    def comment(self, ref: IssueRef, body: str) -> None:
        self.comments.append((f"{ref.full_name}#{ref.number}", body))


class FakeOpener:
    def __init__(self, error: PRFlowError | None = None) -> None:
        self.calls: list[tuple[Path, str]] = []
        self.error = error

    def __call__(self, run_dir: Path, issue_url: str) -> PRResult:
        self.calls.append((run_dir, issue_url))
        if self.error:
            raise self.error
        return PRResult("https://github.com/me/demo/pull/7", 7, created=True)


def _setup(tmp_path: Path, verdict: str = "verified", env: dict[str, str] | None = None,
           opener: FakeOpener | None = None) -> tuple[Worker, Watcher, FakeGitHub, FakeOpener, Any]:
    (tmp_path / "runs").mkdir(exist_ok=True)
    engine = make_engine(f"sqlite:///{tmp_path / 'w.db'}")
    worker = Worker(engine, runner=StepRunner(tmp_path, verdict=verdict), poll_interval=0.01)
    gh, opener = FakeGitHub(), opener or FakeOpener()
    config = load_watch_config(env or {"AUTOPILOT_WATCH": "me/demo", "PR_ALLOWED_OWNERS": "me"})
    watcher = Watcher(engine, worker.enqueue, config, tmp_path, github=lambda: gh, opener=opener)
    return worker, watcher, gh, opener, engine


def _issue(engine: Any) -> WatchedIssue:
    with session(engine) as s:
        return s.exec(__import__("sqlmodel").select(WatchedIssue)).one()


def test_config_requires_allowlisted_owners_and_reads_the_no_pr_switch() -> None:
    cfg = load_watch_config({"AUTOPILOT_WATCH": "me/demo, me/other:no-pr, stranger/x, bad", "PR_ALLOWED_OWNERS": "me",
                             "AUTOPILOT_WATCH_INTERVAL": "5"})
    by = {r.full_name: r for r in cfg.repos}
    assert by["me/demo"].auto_pr and by["me/demo"].error is None
    assert not by["me/other:no-pr".split(":")[0]].auto_pr
    assert "PR_ALLOWED_OWNERS" in (by["stranger/x"].error or "")
    assert by["bad"].error == "Not an owner/repo name."
    assert cfg.interval == 30 and cfg.enabled
    assert not load_watch_config({}).enabled


def test_a_labelled_issue_becomes_one_run_and_a_comment(tmp_path: Path) -> None:
    worker, watcher, gh, _, engine = _setup(tmp_path)
    watcher.poll_once()
    watcher.poll_once()  # the same issue again: not queued twice
    with session(engine) as s:
        runs = s.exec(__import__("sqlmodel").select(Run)).all()
    assert [(r.source_type, r.source) for r in runs] == [("issue_url", URL.format(1))]
    assert len(gh.comments) == 1 and "picked this up" in gh.comments[0][1] and runs[0].id in gh.comments[0][1]
    assert gh.comments[0][1].endswith(SIGNATURE)
    assert _issue(engine).state == "queued"


def test_a_verified_run_opens_the_pr_and_says_so(tmp_path: Path) -> None:
    worker, watcher, gh, opener, engine = _setup(tmp_path)
    watcher.poll_once()
    worker.run_once()
    watcher.poll_once()
    issue = _issue(engine)
    assert issue.state == "pr_opened" and issue.pr_url == "https://github.com/me/demo/pull/7"
    assert opener.calls and opener.calls[0][1] == URL.format(1)
    assert "opened #7" in gh.comments[-1][1]
    with session(engine) as s:
        assert s.get(Run, issue.run_id).pr_url == issue.pr_url  # type: ignore[union-attr]
    watcher.poll_once()  # finished issues are left alone
    assert len(gh.comments) == 2 and len(opener.calls) == 1


def test_an_existing_pr_is_reported_as_updated(tmp_path: Path) -> None:
    class Updating(FakeOpener):
        def __call__(self, run_dir: Path, issue_url: str) -> PRResult:
            super().__call__(run_dir, issue_url)
            return PRResult("https://github.com/me/demo/pull/2", 2, created=False)

    worker, watcher, gh, _, engine = _setup(tmp_path, opener=Updating())
    watcher.poll_once()
    worker.run_once()
    watcher.poll_once()
    assert "updated #2" in gh.comments[-1][1]


def test_a_rejected_run_explains_and_opens_nothing(tmp_path: Path) -> None:
    worker, watcher, gh, opener, engine = _setup(tmp_path, verdict="rejected")
    watcher.poll_once()
    worker.run_once()
    watcher.poll_once()
    assert _issue(engine).state == "no_fix" and not opener.calls
    assert "couldn't produce a verified fix" in gh.comments[-1][1] and "rejected" in gh.comments[-1][1]


def test_no_pr_repos_wait_for_a_person(tmp_path: Path) -> None:
    worker, watcher, gh, opener, engine = _setup(
        tmp_path, env={"AUTOPILOT_WATCH": "me/demo:no-pr", "PR_ALLOWED_OWNERS": "me"})
    watcher.poll_once()
    worker.run_once()
    watcher.poll_once()
    assert _issue(engine).state == "ready" and not opener.calls
    assert "maintainer can open it" in gh.comments[-1][1]


def test_a_failed_pr_is_reported_not_retried(tmp_path: Path) -> None:
    opener = FakeOpener(PRFlowError(409, "replay_failed", "The saved diff no longer applies"))
    worker, watcher, gh, _, engine = _setup(tmp_path, opener=opener)
    watcher.poll_once()
    worker.run_once()
    watcher.poll_once()
    watcher.poll_once()
    assert _issue(engine).state == "pr_failed" and len(opener.calls) == 1
    assert "couldn't open the pull request" in gh.comments[-1][1]


def test_a_github_outage_is_recorded_and_the_next_poll_recovers(tmp_path: Path) -> None:
    _, watcher, gh, _, engine = _setup(tmp_path)
    gh.fail_listing = True
    watcher.poll_once()
    assert "Last poll failed" in (watcher.config.repos[0].error or "")
    gh.fail_listing = False
    watcher.poll_once()
    assert watcher.config.repos[0].error is None and _issue(engine).state == "queued"


def test_non_allowlisted_repos_are_never_polled(tmp_path: Path) -> None:
    _, watcher, gh, _, engine = _setup(tmp_path, env={"AUTOPILOT_WATCH": "stranger/x", "PR_ALLOWED_OWNERS": "me"})
    gh.issues = {"stranger/x": [(1, "t", "https://github.com/stranger/x/issues/1")]}
    watcher.poll_once()
    assert not gh.comments
    with session(engine) as s:
        assert s.exec(__import__("sqlmodel").select(WatchedIssue)).all() == []


def test_watch_endpoint(tmp_path: Path, settings: Any) -> None:
    worker, watcher, gh, _, engine = _setup(tmp_path)
    watcher.poll_once()
    app = create_app(engine, worker, settings, watcher=watcher)
    body = TestClient(app).get("/api/watch").json()
    assert body["enabled"] and body["label"] == "autopilot"
    assert body["repos"] == [{"repo": "me/demo", "auto_pr": True, "error": None}]
    assert body["issues"][0]["number"] == 1 and body["issues"][0]["state"] == "queued"


def test_watch_endpoint_without_a_watcher(client: TestClient) -> None:
    assert client.get("/api/watch").json()["enabled"] is False


def test_issue_titles_and_comments_are_redacted(tmp_path: Path) -> None:
    _, watcher, gh, _, engine = _setup(tmp_path)
    gh.issues = {"me/demo": [(2, "crash in C:\\Users\\someone\\proj\\a.py", URL.format(2))]}
    watcher.poll_once()
    assert "someone" not in _issue(engine).title
    assert all("someone" not in body for _, body in gh.comments)
    assert json.dumps(watcher.status()).count("someone") == 0


@pytest.mark.parametrize("state", ["queued", "running"])
def test_open_states_track_the_run(tmp_path: Path, state: str) -> None:
    worker, watcher, gh, _, engine = _setup(tmp_path)
    watcher.poll_once()
    with session(engine) as s:
        run = s.get(Run, _issue(engine).run_id)
        run.status = state  # type: ignore[union-attr]
        s.add(run)
        s.commit()
    watcher.poll_once()
    assert _issue(engine).state == state
    assert JobSpec  # imported for readers: watcher runs use JobSpec("issue_url", url, None, 25)
