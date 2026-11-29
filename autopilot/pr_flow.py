"""Open a PR from a saved run: the --from-run safety chain, shared by the CLI and the API.

Check the issue and allowlist -> load the saved run -> refuse if the default branch moved ->
replay the saved diff in a fresh sandbox -> re-verify -> (open only if verified) publish.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from autopilot.github_client import (
    GitHubClient, GitHubError, Issue, IssueRef, PRResult, build_pr, check_owner_allowed, parse_allowed_owners,
    parse_issue_url,
)
from autopilot.replay import ReplayError, check_saved_run, load_saved_run
from autopilot.sandbox import Sandbox, SandboxError
from autopilot.verifier import DEFAULT_MAX_DIFF_LINES, VerificationReport, is_ignored_path, parse_diff, verify

REPLAY_DIFF = ".autopilot_replay.diff"


class PRFlowError(RuntimeError):
    """Why a PR can't be prepared or opened (status/code map onto HTTP errors)."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code = status, code


@dataclass
class PreparedPR:
    """A saved run replayed and re-verified, ready to show or publish."""

    issue: Issue
    ref: IssueRef
    result: dict[str, Any]
    report: VerificationReport
    base_sha: str
    contents: dict[str, str | None]
    file_stats: dict[str, tuple[str, int, int]]


def changed_files(sb: Sandbox) -> tuple[dict[str, str | None], dict[str, tuple[str, int, int]]]:
    """The agent's changes: path -> new content (None = deleted), and path -> (status, +lines, -lines)."""
    contents: dict[str, str | None] = {}
    stats: dict[str, tuple[str, int, int]] = {}
    for change in parse_diff(sb.diff().output):
        if is_ignored_path(change.path):
            continue
        contents[change.path] = None if change.status == "deleted" else sb.read_text(change.path)
        stats[change.path] = (change.status, len(change.added), change.removed)
    return contents, stats


def check_issue_owner(issue_url: str) -> IssueRef:
    """Parse the URL and refuse owners outside PR_ALLOWED_OWNERS."""
    try:
        ref = parse_issue_url(issue_url)
        check_owner_allowed(ref.owner, parse_allowed_owners(os.getenv("PR_ALLOWED_OWNERS")))
    except GitHubError as exc:
        code = "owner_not_allowed" if "PR_ALLOWED_OWNERS" in str(exc) else "bad_issue_url"
        raise PRFlowError(403 if code == "owner_not_allowed" else 422, code, str(exc)) from None
    return ref


def prepare_pr_from_run(run_dir: Path, issue_url: str, max_diff_lines: int = DEFAULT_MAX_DIFF_LINES,
                        log: Callable[[str], None] = lambda m: None) -> PreparedPR:
    """Replay a saved run's diff on the run's base commit and re-verify it (no LLM calls)."""
    ref = check_issue_owner(issue_url)
    try:
        saved = load_saved_run(run_dir)
        client = GitHubClient(os.getenv("GITHUB_TOKEN", ""))
        issue = client.fetch_issue(ref)
        check_saved_run(saved, ref, client.branch_head(ref, issue.default_branch))
    except ReplayError as exc:
        raise PRFlowError(409, "run_mismatch", f"Refusing --from-run: {exc}") from None
    except GitHubError as exc:
        raise PRFlowError(502, "github_error", f"Refusing --from-run: {exc}") from None
    if issue.private:
        raise PRFlowError(422, "private_repo", "Private repositories are not supported.")
    base_sha = str(saved.base_sha)
    log(f"Run {saved.path} matches {issue.html_url} and {issue.default_branch} @ {base_sha[:10]}.")
    try:
        with Sandbox() as sb:
            log(f"Cloning {issue.clone_url} at {base_sha[:10]} and replaying the saved diff…")
            res = sb.clone(issue.clone_url, base_sha)
            if not res.ok or sb.exec("git rev-parse HEAD").output.strip() != base_sha:
                raise PRFlowError(409, "replay_failed", f"Could not check out the run's base commit: {res.output}")
            sb.install()
            sb.write_file(REPLAY_DIFF, saved.diff)
            applied = sb.exec(f"git apply --whitespace=nowarn {REPLAY_DIFF} && rm -f {REPLAY_DIFF}")
            if not applied.ok:
                raise PRFlowError(409, "replay_failed", f"The saved diff no longer applies: {applied.output}")
            contents, file_stats = changed_files(sb)
            report = verify(sb, max_diff_lines=max_diff_lines)
    except SandboxError as exc:
        raise PRFlowError(503, "sandbox_error", str(exc)) from None
    return PreparedPR(issue, ref, saved.result, report, base_sha, contents, file_stats)


def publish_prepared(prepared: PreparedPR) -> PRResult:
    """Open (or update) the PR, only when the re-verification is 'verified' and there are changes."""
    if prepared.report.verdict != "verified":
        raise PRFlowError(409, "not_verified",
                          f"Not opening a PR: the verifier verdict is '{prepared.report.verdict}', not 'verified'.")
    if not prepared.contents:
        raise PRFlowError(409, "no_changes", "Not opening a PR: there are no changes.")
    check_issue_owner(prepared.issue.html_url)
    draft = build_pr(prepared.issue, prepared.result, prepared.report, prepared.file_stats)
    try:
        return GitHubClient(os.getenv("GITHUB_TOKEN", "")).publish(
            prepared.ref, draft, base_sha=prepared.base_sha, files=prepared.contents,
            base_branch=prepared.issue.default_branch)
    except GitHubError as exc:
        raise PRFlowError(502, "github_error", str(exc)) from None


def open_pr_from_run(run_dir: Path, issue_url: str) -> PRResult:
    """The API's 'Open PR' action: prepare (replay + re-verify) then publish."""
    return publish_prepared(prepare_pr_from_run(run_dir, issue_url))
