"""The repo watcher (Day 10): labelled issues in, verified pull requests out.

Every few minutes it lists the open issues labelled `autopilot` in each watched repository, queues a
run for each new one and comments on the issue. When that run finishes it either opens the pull
request (only when the verifier said "verified", after the same replay and re-verification as the Open
button) or comments why it couldn't. Each issue is handled once.

Configuration (.env):
  AUTOPILOT_WATCH=owner/repo, owner/other:no-pr   repos to watch; ":no-pr" = comment, but leave
                                                  opening the PR to you in the web app
  AUTOPILOT_WATCH_LABEL=autopilot                 the label that asks for a fix
  AUTOPILOT_WATCH_INTERVAL=120                    seconds between polls (at least 30)
Every watched owner must also be in PR_ALLOWED_OWNERS.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

from sqlalchemy.engine import Engine
from sqlmodel import select

from autopilot.github_client import GitHubError, IssueRef, check_owner_allowed, parse_allowed_owners
from autopilot.pr_flow import PRFlowError, open_pr_from_run
from autopilot.server.db import TERMINAL_STATUSES, Run, WatchedIssue, session, utcnow
from autopilot.server.pipeline import JobSpec
from autopilot.server.redact import redact

log = logging.getLogger("autopilot.server.watcher")
SIGNATURE = "\n\n<sub>Autopilot, an automated agent. It works in a sandbox and only opens a pull request for a fix its verifier passed.</sub>"
OPEN_STATES = ("queued", "running")


class GitHubLike(Protocol):
    def labelled_issues(self, full_name: str, label: str) -> list[tuple[int, str, str]]: ...
    def comment(self, ref: IssueRef, body: str) -> None: ...


@dataclass
class WatchedRepo:
    full_name: str
    auto_pr: bool = True
    error: str | None = None  # why it isn't watched (e.g. not allowlisted), or the last poll error

    @property
    def owner(self) -> str:
        return self.full_name.split("/", 1)[0]


@dataclass
class WatchConfig:
    repos: list[WatchedRepo]
    label: str = "autopilot"
    interval: float = 120.0
    max_steps: int = 25

    @property
    def enabled(self) -> bool:
        return any(r.error is None for r in self.repos)


def load_watch_config(environ: dict[str, str] | None = None) -> WatchConfig:
    env = os.environ if environ is None else environ
    allowed = parse_allowed_owners(env.get("PR_ALLOWED_OWNERS"))
    repos: list[WatchedRepo] = []
    for raw in env.get("AUTOPILOT_WATCH", "").split(","):
        entry = raw.strip()
        if not entry:
            continue
        name, _, flag = entry.partition(":")
        name = name.strip().strip("/")
        repo = WatchedRepo(name, auto_pr=flag.strip().lower() != "no-pr")
        if name.count("/") != 1 or not all(name.split("/")):
            repo.error = "Not an owner/repo name."
        else:
            try:
                check_owner_allowed(repo.owner, allowed)
            except GitHubError as exc:
                repo.error = str(exc)
        repos.append(repo)
    try:
        interval = max(float(env.get("AUTOPILOT_WATCH_INTERVAL", "120")), 30.0)
    except ValueError:
        interval = 120.0
    return WatchConfig(repos, label=env.get("AUTOPILOT_WATCH_LABEL", "autopilot").strip() or "autopilot",
                       interval=interval)


def _ref(issue: WatchedIssue) -> IssueRef:
    owner, name = issue.repo.split("/", 1)
    return IssueRef(owner, name, issue.number)


def _summary(root: Path, run: Run) -> str:
    """The verifier's one-line summary for a run, if it saved one."""
    if not run.run_dir:
        return ""
    try:
        data = json.loads((root / run.run_dir / "verification.json").read_text(encoding="utf-8"))
        return str(data.get("summary") or "")
    except (OSError, ValueError):
        return ""


class Watcher:
    """Polls watched repos in a daemon thread. `poll_once` does one full pass (tests call it directly)."""

    def __init__(self, engine: Engine, enqueue: Callable[[JobSpec], str], config: WatchConfig, root: Path,
                 github: Callable[[], GitHubLike], opener: Callable[[Path, str], Any] = open_pr_from_run) -> None:
        self.engine, self.enqueue, self.config, self.root = engine, enqueue, config, root
        self.github, self.opener = github, opener
        self.last_poll: str | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not self.config.enabled or (self._thread and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="autopilot-watcher", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.poll_once()
            except Exception as exc:  # noqa: BLE001 - one bad pass must never stop the watcher
                log.error("watcher error: %s", redact(f"{type(exc).__name__}: {exc}"))
            self._stop.wait(self.config.interval)

    # ---- one pass -------------------------------------------------------------------------------

    def poll_once(self) -> None:
        gh = self.github()
        for repo in self.config.repos:
            if repo.error and not repo.error.startswith("Last poll failed"):
                continue
            try:
                found = gh.labelled_issues(repo.full_name, self.config.label)
                repo.error = None
            except GitHubError as exc:
                repo.error = f"Last poll failed: {redact(str(exc))}"
                continue
            for number, title, url in found:
                self._pick_up(gh, repo, number, title, url)
        self._follow_up(gh)
        self.last_poll = utcnow().isoformat()

    def _pick_up(self, gh: GitHubLike, repo: WatchedRepo, number: int, title: str, url: str) -> None:
        with session(self.engine) as s:
            if s.exec(select(WatchedIssue).where(WatchedIssue.issue_url == url)).first() is not None:
                return
        run_id = self.enqueue(JobSpec("issue_url", url, None, self.config.max_steps))
        issue = WatchedIssue(repo=repo.full_name, number=number, issue_url=url, title=redact(title)[:300],
                             run_id=run_id, state="queued")
        with session(self.engine) as s:
            s.add(issue)
            s.commit()
        self._comment(gh, issue, "Autopilot picked this up and is working on a fix in a sandbox "
                                 f"(run `{run_id}`). It will comment here again when it's done.")

    def _follow_up(self, gh: GitHubLike) -> None:
        with session(self.engine) as s:
            pending = s.exec(select(WatchedIssue).where(WatchedIssue.state.in_(OPEN_STATES))).all()  # type: ignore[attr-defined]
        for issue in pending:
            with session(self.engine) as s:
                run = s.get(Run, issue.run_id) if issue.run_id else None
            if run is None:
                self._settle(issue, "failed", "The run record is missing.")
                continue
            if run.status not in TERMINAL_STATUSES:
                if issue.state != run.status:
                    self._settle(issue, run.status, None)
                continue
            self._finish(gh, issue, run)

    def _finish(self, gh: GitHubLike, issue: WatchedIssue, run: Run) -> None:
        repo = next((r for r in self.config.repos if r.full_name == issue.repo), WatchedRepo(issue.repo))
        steps = f"{run.steps} step{'s' if run.steps != 1 else ''}"
        if run.status == "cancelled":
            self._settle(issue, "cancelled", "Cancelled from the app.")
            self._comment(gh, issue, "Autopilot stopped: the run was cancelled. Nothing was changed.")
            return
        if run.status == "succeeded" and run.verdict == "verified" and run.run_dir:
            if not repo.auto_pr:
                self._settle(issue, "ready", "Verified; waiting for someone to open the PR from the app.")
                self._comment(gh, issue, f"Autopilot found a fix that passed verification ({steps}). "
                                         "A maintainer can open it as a pull request from the Autopilot app.")
                return
            try:
                pr = self.opener(self.root / run.run_dir, issue.issue_url)
            except PRFlowError as exc:
                detail = redact(str(exc))
                self._settle(issue, "pr_failed", detail)
                self._comment(gh, issue, f"Autopilot found a verified fix ({steps}) but couldn't open the pull "
                                         f"request: {detail}")
                return
            with session(self.engine) as s:
                stored = s.get(Run, run.id)
                if stored is not None:
                    stored.pr_url = pr.url
                    s.add(stored)
                    s.commit()
            self._settle(issue, "pr_opened", None, pr_url=pr.url)
            verb = "opened" if getattr(pr, "created", True) else "updated"
            self._comment(gh, issue, f"Autopilot {verb} #{pr.number} with a fix that passed verification "
                                     f"({steps}): the reproduction test failed before the change and passes "
                                     "after it, and the existing tests still pass. Please review it like any PR.")
            return
        reason = _summary(self.root, run) or run.error or f"the verdict was {run.verdict or 'not verified'}"
        self._settle(issue, "no_fix", redact(reason)[:500])
        self._comment(gh, issue, f"Autopilot couldn't produce a verified fix this time ({steps}): "
                                 f"{redact(reason)[:400]}. No pull request was opened.")

    def _settle(self, issue: WatchedIssue, state: str, detail: str | None, pr_url: str | None = None) -> None:
        with session(self.engine) as s:
            stored = s.get(WatchedIssue, issue.id)
            if stored is None:
                return
            stored.state, stored.detail, stored.updated_at = state, detail, utcnow()
            if pr_url:
                stored.pr_url = pr_url
            s.add(stored)
            s.commit()

    def _comment(self, gh: GitHubLike, issue: WatchedIssue, text: str) -> None:
        try:
            gh.comment(_ref(issue), text + SIGNATURE)
        except GitHubError as exc:  # a failed comment never blocks the work itself
            log.warning("could not comment on %s: %s", issue.issue_url, redact(str(exc)))

    # ---- for the API ------------------------------------------------------------------------------

    def status(self) -> dict[str, Any]:
        with session(self.engine) as s:
            issues = s.exec(select(WatchedIssue).order_by(WatchedIssue.created_at.desc()).limit(50)).all()  # type: ignore[attr-defined]
        return {
            "enabled": self.config.enabled, "running": self.running, "label": self.config.label,
            "interval_seconds": int(self.config.interval), "last_poll": self.last_poll,
            "repos": [{"repo": r.full_name, "auto_pr": r.auto_pr, "error": r.error} for r in self.config.repos],
            "issues": [{"repo": i.repo, "number": i.number, "title": i.title, "issue_url": i.issue_url,
                        "run_id": i.run_id, "state": i.state, "pr_url": i.pr_url, "detail": i.detail,
                        "updated_at": i.updated_at.isoformat()} for i in issues],
        }
