"""POST /api/runs/{id}/pr: show the PR a finished issue run would open, or open it."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Request

from autopilot.github_client import GitHubClient, GitHubError, build_pr
from autopilot.pr_flow import PRFlowError, check_issue_owner, open_pr_from_run
from autopilot.server.db import TERMINAL_STATUSES, Run, session
from autopilot.server.errors import APIError
from autopilot.server.redact import redact_obj
from autopilot.server.schemas import ErrorBody, PROut, PRRequest
from autopilot.server.security import require_token
from autopilot.verifier import Check, VerificationReport, is_ignored_path, parse_diff

router = APIRouter(prefix="/api/runs", tags=["pull requests"])
_ERRORS = {code: {"model": ErrorBody} for code in (401, 403, 404, 409, 422, 502)}


def default_github() -> GitHubClient:
    return GitHubClient(os.getenv("GITHUB_TOKEN", ""))


def _saved(root: Path, run: Run) -> tuple[Path, dict[str, Any], VerificationReport, dict[str, tuple[str, int, int]]]:
    run_dir = (root / str(run.run_dir)).resolve()
    if not run.run_dir or root.resolve() not in run_dir.parents:
        raise APIError(409, "no_run_folder", f"Run {run.id} has no saved run folder.")
    try:
        result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
        ver = json.loads((run_dir / "verification.json").read_text(encoding="utf-8"))
        diff = (run_dir / "final.diff").read_text(encoding="utf-8")
    except (OSError, json.JSONDecodeError):
        raise APIError(409, "no_verification", f"Run {run.id} has no verification to build a PR from.") from None
    report = VerificationReport([Check(**c) for c in ver.get("checks", [])], ver.get("verdict", "unverified"),
                                ver.get("summary", ""))
    stats = {c.path: (c.status, len(c.added), c.removed) for c in parse_diff(diff) if not is_ignored_path(c.path)}
    return run_dir, result, report, stats


@router.post("/{run_id}/pr", response_model=PROut, responses=_ERRORS, dependencies=[Depends(require_token)])
def run_pr(run_id: str, body: PRRequest, request: Request) -> Any:
    """Dry run by default (the PR body). {"open": true} replays, re-verifies and opens it if verified."""
    app = request.app
    with session(app.state.engine) as s:
        run = s.get(Run, run_id)
    if run is None:
        raise APIError(404, "not_found", f"Run not found: {run_id}")
    if run.source_type != "issue_url":
        raise APIError(409, "not_an_issue_run", "Only runs started from a GitHub issue URL can open a PR.")
    if run.status not in TERMINAL_STATUSES:
        raise APIError(409, "run_not_finished", f"Run {run_id} is still {run.status}.")
    try:
        ref = check_issue_owner(run.source)
    except PRFlowError as exc:
        raise APIError(exc.status, exc.code, str(exc)) from None
    run_dir, result, report, stats = _saved(Path(app.state.settings.root), run)
    try:
        issue = getattr(app.state, "github_factory", default_github)().fetch_issue(ref)
    except GitHubError as exc:
        raise APIError(502, "github_error", str(exc)) from None
    draft = build_pr(issue, result, report, stats)
    out = {"title": draft.title, "branch": draft.branch, "body": draft.body, "verdict": report.verdict,
           "opened": False, "url": None}
    if body.open:
        if report.verdict != "verified":
            raise APIError(409, "not_verified", f"Not opening a PR: the verdict is '{report.verdict}', not 'verified'.")
        try:
            pr = getattr(app.state, "pr_opener", open_pr_from_run)(run_dir, run.source)
        except PRFlowError as exc:
            raise APIError(exc.status, exc.code, str(exc)) from None
        with session(app.state.engine) as s:
            stored = s.get(Run, run_id)
            if stored is not None:
                stored.pr_url = pr.url
                s.add(stored)
                s.commit()
        out.update(opened=True, url=pr.url)
    return redact_obj(out)
