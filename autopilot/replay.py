"""--from-run: open a PR from a saved, reviewed run instead of running the agent again."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autopilot.github_client import GitHubError, IssueRef, parse_issue_url


class ReplayError(RuntimeError):
    """The saved run can't be used for this PR."""


@dataclass
class SavedRun:
    """What a finished --issue-url run saved in runs/<run_id>/."""

    path: Path
    issue_url: str
    base_sha: str | None
    diff: str
    result: dict[str, Any]

    @property
    def verdict(self) -> str:
        return str(self.result.get("verdict") or "")


def _read(path: Path, name: str) -> str:
    file = path / name
    if not file.is_file():
        raise ReplayError(f"{file} is missing; is this a complete run directory?")
    return file.read_text(encoding="utf-8")


def load_saved_run(path: str | Path) -> SavedRun:
    """Load trajectory meta, result and final.diff from a run directory."""
    run = Path(path)
    if not run.is_dir():
        raise ReplayError(f"Run directory not found: {run}")
    try:
        meta = json.loads(_read(run, "trajectory.json")).get("meta", {})
        result = json.loads(_read(run, "result.json"))
    except json.JSONDecodeError as exc:
        raise ReplayError(f"{run} has a corrupt JSON file: {exc}") from None
    diff = _read(run, "final.diff")
    base_sha = result.get("base_sha") or meta.get("base_sha")
    issue_url = str(result.get("issue_url") or meta.get("issue") or "")
    return SavedRun(path=run, issue_url=issue_url, base_sha=base_sha, diff=diff, result=result)


def check_saved_run(saved: SavedRun, ref: IssueRef, head_sha: str) -> None:
    """Refuse unless the run is a verified fix for this exact issue, made on today's default branch."""
    try:
        run_ref = parse_issue_url(saved.issue_url)
    except GitHubError:
        raise ReplayError(f"{saved.path} is not a --issue-url run (it was for {saved.issue_url!r}).") from None
    if (run_ref.owner.lower(), run_ref.repo.lower(), run_ref.number) != \
            (ref.owner.lower(), ref.repo.lower(), ref.number):
        raise ReplayError(f"{saved.path} was made for {saved.issue_url}, "
                          f"not {ref.full_name}#{ref.number}.")
    if not saved.base_sha:
        raise ReplayError(f"{saved.path} has no recorded base commit, so it can't be checked against "
                          "the repository. Run the agent again to create a new run.")
    if saved.verdict != "verified":
        raise ReplayError(f"{saved.path}: the run's verdict was '{saved.verdict}', not 'verified'.")
    if not saved.diff.strip():
        raise ReplayError(f"{saved.path}: final.diff has no changes.")
    if head_sha != saved.base_sha:
        raise ReplayError(f"The default branch has moved since the run (run: {saved.base_sha[:10]}, "
                          f"now: {head_sha[:10]}). Run the agent again on the current code.")
