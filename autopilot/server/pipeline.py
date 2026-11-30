"""Run one job end to end, the same way `autopilot.cli fix` does, but driven by the server.

Source setup -> install -> agent -> verifier -> runs/<id>/ files. Steps are reported through
`on_event`, the cancel button through `should_stop`, and the live sandbox through `on_sandbox`
(so the worker can remove its container on cancel).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from autopilot.agent import Agent, StepEvent
from autopilot.cases import CaseError, checkout_case, load_case, prepare_case
from autopilot.config import PROJECT_ROOT, ConfigError, load_providers
from autopilot.github_client import GitHubClient, GitHubError, parse_issue_url
from autopilot.llm import LLM
from autopilot.pr_flow import PRFlowError, check_issue_owner
from autopilot.sandbox import Sandbox, SandboxError
from autopilot.server.redact import redact
from autopilot.trajectory import Trajectory
from autopilot.verifier import verify

RUNS_ROOT = PROJECT_ROOT / "runs"
CASES_ROOT = PROJECT_ROOT / "cases"
LOCAL_EXAMPLES: dict[str, Path] = {"toy": PROJECT_ROOT / "examples" / "toy_repo"}
_CASE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


@dataclass
class JobSpec:
    """What to run."""

    source_type: str  # local | case | issue_url
    source: str  # example name, case id, or issue URL
    provider: str | None = None  # pin one provider (no fallback)
    max_steps: int = 25
    attempts: int = 1  # independent tries; the verifier picks (Day 11)


@dataclass
class JobOutcome:
    """How it ended."""

    status: str  # succeeded | failed | cancelled
    verdict: str | None
    run_dir: str  # repo-relative, "" if it failed before a run folder existed
    result: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@dataclass
class _Source:
    issue_text: str
    label: str
    meta: dict[str, Any]
    case: Any = None
    issue: Any = None
    local_dir: Path | None = None
    title: str = ""


def _first_heading(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip().lstrip("#").strip()[:200]
    return ""


def _resolve(spec: JobSpec) -> _Source:
    """Turn a JobSpec into the issue text and what to check out."""
    if spec.source_type == "case":
        if not _CASE_ID_RE.match(spec.source) or not (CASES_ROOT / spec.source / "case.json").is_file():
            raise CaseError(f"Unknown case: {spec.source}")
        case = load_case(CASES_ROOT / spec.source)
        return _Source(case.issue_text, f"case {case.case_id}", {"case_id": case.case_id, "source": case.repo,
                                                                    "ref": case.base_commit}, case=case,
                       title=case.issue_title)
    if spec.source_type == "issue_url":
        check_issue_owner(spec.source)  # again at run time: the allowlist may have changed while queued
        ref = parse_issue_url(spec.source)
        issue = GitHubClient(os.getenv("GITHUB_TOKEN", "")).fetch_issue(ref)
        if issue.private:
            raise GitHubError("Private repositories are not supported (the sandbox clones without a token).")
        return _Source(issue.as_markdown(), issue.html_url, {"case_id": None, "source": issue.clone_url,
                                                             "ref": issue.default_branch}, issue=issue,
                       title=issue.title)
    if spec.source_type == "local":
        folder = LOCAL_EXAMPLES.get(spec.source)
        if folder is None:
            raise CaseError(f"Unknown local example: {spec.source} (available: {', '.join(LOCAL_EXAMPLES)})")
        text = (folder / "ISSUE.md").read_text(encoding="utf-8")
        return _Source(text, f"examples/{folder.name}/ISSUE.md",
                       {"case_id": None, "source": f"examples/{folder.name}", "ref": None}, local_dir=folder,
                       title=_first_heading(text))
    raise CaseError(f"Unknown source type: {spec.source_type}")


def _setup(sb: Sandbox, src: _Source) -> tuple[Any, dict[str, str]]:
    if src.case is not None:
        res, hidden = checkout_case(sb, src.case)
        return res, hidden
    if src.issue is not None:
        return sb.clone(src.issue.clone_url, src.issue.default_branch), {}
    return sb.copy_in(src.local_dir), {}


def run_job(spec: JobSpec, on_event: Callable[[StepEvent], None], should_stop: Callable[[], bool],
            on_sandbox: Callable[[Sandbox], None],
            on_run_dir: Callable[[str], None] = lambda run_dir: None,
            on_title: Callable[[str], None] = lambda title: None,
            on_attempt: Callable[[int], None] = lambda attempt: None) -> JobOutcome:
    """Run one job; never raises for expected failures (they come back as status "failed").

    With spec.attempts > 1 the agent gets up to that many independent tries, each in a fresh sandbox
    and its own run folder. It stops at the first verified fix; otherwise the attempt that passed the
    most verifier checks is kept. Token use is summed over every attempt.
    """
    try:
        src = _resolve(spec)
        if src.title:
            on_title(redact(src.title))
        providers = load_providers(only=spec.provider)
        if not providers:
            raise ConfigError("No LLM provider has an API key configured.")
    except (CaseError, ConfigError, GitHubError, PRFlowError, SandboxError, OSError) as exc:
        return JobOutcome("failed", None, "", error=redact(str(exc)))

    tries: list[tuple[JobOutcome, int]] = []
    for attempt in range(1, max(spec.attempts, 1) + 1):
        on_attempt(attempt)
        outcome, passed = _attempt(spec, src, providers, attempt, on_event, should_stop, on_sandbox, on_run_dir)
        tries.append((outcome, passed))
        if outcome.verdict == "verified" and outcome.status == "succeeded":
            break
        if outcome.status == "cancelled" or should_stop() or not outcome.run_dir:
            break  # cancelled, out of time, or a failure no retry fixes (setup never got a run folder)
    return _choose(tries, on_run_dir)


def _score(item: tuple[int, tuple[JobOutcome, int]]) -> tuple[int, int, int, int]:
    index, (outcome, passed) = item
    return (outcome.verdict == "verified" and outcome.status == "succeeded", outcome.status == "succeeded",
            passed, -index)


def _choose(tries: list[tuple[JobOutcome, int]], on_run_dir: Callable[[str], None]) -> JobOutcome:
    """The verified attempt, else the one with the most passing checks (earliest on a tie)."""
    index, (best, _) = max(enumerate(tries), key=_score)
    if len(tries) == 1:
        return best
    usage = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
    for outcome, _ in tries:
        for key in usage:
            usage[key] += int((outcome.result.get("usage") or {}).get(key) or 0)
    if best.run_dir:
        on_run_dir(best.run_dir)
    best.result = {**best.result, "usage": usage, "chosen_attempt": index + 1,
                   "attempts": [{"attempt": i + 1, "run_dir": o.run_dir, "status": o.status, "verdict": o.verdict,
                                 "checks_passed": p} for i, (o, p) in enumerate(tries)]}
    return best


def _attempt(spec: JobSpec, src: _Source, providers: list[Any], attempt: int,
             on_event: Callable[[StepEvent], None], should_stop: Callable[[], bool],
             on_sandbox: Callable[[Sandbox], None], on_run_dir: Callable[[str], None]) -> tuple[JobOutcome, int]:
    """One try in a fresh sandbox: (outcome, number of verifier checks passed)."""
    traj: Trajectory | None = None
    try:
        traj = Trajectory(root=RUNS_ROOT, meta={"issue": src.label, "title": src.title, **src.meta,
                                                "max_steps": spec.max_steps, "attempt": attempt,
                                                "providers": [f"{p.name}:{p.model}" for p in providers]})
        run_dir = traj.dir.relative_to(RUNS_ROOT.parent).as_posix()
        on_run_dir(run_dir)  # recorded now, so a crash or restart can't orphan the folder
        with Sandbox(test_cmd=src.case.test_cmd if src.case else None) as sb:
            on_sandbox(sb)
            res, hidden = _setup(sb, src)
            if not res.ok:
                return JobOutcome("failed", None, run_dir, error=redact(f"setup failed: {res.output[-500:]}")), 0
            base_sha = sb.exec("git rev-parse HEAD").output.strip()
            if src.case is not None:
                prepare_case(sb, src.case)
            else:
                sb.install()
            agent = Agent(LLM(providers), max_steps=spec.max_steps, trajectory=traj, on_event=on_event,
                          should_stop=should_stop)
            result = agent.run(src.issue_text, sb)
            record: dict[str, Any] = {**result.as_dict(), "base_sha": base_sha,
                                      "issue_url": src.issue.html_url if src.issue else None,
                                      "case_id": src.case.case_id if src.case else None}
            if result.status == "cancelled":
                traj.save_result(record, result.diff)
                return JobOutcome("cancelled", None, run_dir, record), 0
            report = verify(sb, hidden=hidden or None)
    except (CaseError, ConfigError, GitHubError, PRFlowError, SandboxError, OSError) as exc:
        return JobOutcome("failed", None, _rel(traj), error=redact(str(exc))), 0

    record |= {"verdict": report.verdict, "verification": report.as_dict()}
    traj.save_result(record, result.diff)
    (traj.dir / "verification.json").write_text(json.dumps(report.as_dict(), indent=2), encoding="utf-8")
    passed = sum(1 for c in report.checks if c.status == "pass")
    if result.status == "error":
        return JobOutcome("failed", report.verdict, run_dir, record, error=redact(result.summary[:500])), passed
    return JobOutcome("succeeded", report.verdict, run_dir, record), passed


def _rel(traj: Trajectory | None) -> str:
    return traj.dir.relative_to(RUNS_ROOT.parent).as_posix() if traj else ""
