"""GitHub integration: fetch an issue, then open (or update) a pull request with the fix.

Only the free REST API is used, through PyGithub and the GITHUB_TOKEN from .env. The fix is
committed through the Git Data API from the host, so the token never enters the sandbox,
a git config, a log line or a run file.
"""

from __future__ import annotations

import logging
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator, Mapping

import requests
from github import Auth, Github, GithubException, InputGitTreeElement, UnknownObjectException

from autopilot.prompts import PR_BODY_TEMPLATE, PR_COMMIT_TEMPLATE
from autopilot.verifier import VerificationReport

BRANCH_PREFIX = "autopilot/issue-"
SLUG_MAX = 35
MAX_COMMENTS = 3
COMMENT_CHARS = 1500
BODY_CHARS = 6000
ICONS = {"pass": "✅", "fail": "❌", "warn": "⚠️", "skip": "➖"}
_ISSUE_URL_RE = re.compile(r"^(?:https?://)?(?:www\.)?github\.com/([\w.-]+)/([\w.-]+)/issues/(\d+)/?$")


class GitHubError(RuntimeError):
    """A GitHub API problem, with any token removed from the message."""


class PRNotAllowed(GitHubError):
    """Opening a PR on this repository is not allowed."""


@dataclass(frozen=True)
class IssueRef:
    """owner/repo#number."""

    owner: str
    repo: str
    number: int

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}"


@dataclass
class Issue:
    """The parts of a GitHub issue the agent needs."""

    number: int
    title: str
    body: str
    html_url: str
    clone_url: str
    default_branch: str
    private: bool
    comments: list[str] = field(default_factory=list)

    def as_markdown(self) -> str:
        """Issue text for the agent: title line, body, then the first comments."""
        text = f"# {self.title}\n\n{self.body.strip()}\n"
        if self.comments:
            text += "\n## Comments\n\n" + "\n\n".join(self.comments) + "\n"
        return text


@dataclass
class PullRequestDraft:
    """Everything a PR needs; shown as-is in a dry run."""

    title: str
    body: str
    branch: str
    commit_message: str


@dataclass
class PRResult:
    """The PR that was opened or updated."""

    url: str
    number: int
    created: bool


# ---- small helpers ---------------------------------------------------------------

def parse_issue_url(url: str) -> IssueRef:
    """Parse https://github.com/<owner>/<repo>/issues/<n>."""
    match = _ISSUE_URL_RE.match(url.strip())
    if not match:
        raise GitHubError(f"Not a GitHub issue URL: {url!r} (expected https://github.com/<owner>/<repo>/issues/<n>)")
    owner, repo, number = match.groups()
    return IssueRef(owner, repo.removesuffix(".git"), int(number))


def slugify(text: str, max_len: int = SLUG_MAX) -> str:
    """Lowercase words joined by '-', cut at a word boundary."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if len(slug) > max_len:
        cut = slug[:max_len + 1].rfind("-")
        slug = slug[:cut] if cut > 0 else slug[:max_len]
    return slug or "fix"


def branch_name(number: int, title: str) -> str:
    """autopilot/issue-<n>-<short-slug>."""
    return f"{BRANCH_PREFIX}{number}-{slugify(title)}"


def parse_allowed_owners(raw: str | None) -> set[str]:
    """PR_ALLOWED_OWNERS: comma-separated GitHub owners (case-insensitive)."""
    return {o.strip().lower() for o in (raw or "").split(",") if o.strip()}


def check_owner_allowed(owner: str, allowed: set[str]) -> None:
    """Refuse to open PRs on any repository whose owner is not allowlisted."""
    if not allowed:
        raise PRNotAllowed("PR_ALLOWED_OWNERS is empty in .env, so no pull requests may be opened.")
    if owner.lower() not in allowed:
        raise PRNotAllowed(f"'{owner}' is not in PR_ALLOWED_OWNERS ({', '.join(sorted(allowed))}). "
                           "Autopilot only opens pull requests on your own repositories.")


def redact(text: str, secret: str) -> str:
    """Replace the secret with *** (no-op for an empty secret)."""
    return text.replace(secret, "***") if secret else text


def _truncate(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit].rstrip() + " …[truncated]"


class _RedactFilter(logging.Filter):
    """Removes known tokens from log records of the GitHub / HTTP libraries."""

    def __init__(self) -> None:
        super().__init__()
        self.secrets: set[str] = set()

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if any(s in message for s in self.secrets):
            for secret in self.secrets:
                message = redact(message, secret)
            record.msg, record.args = message, None
        return True


_FILTER = _RedactFilter()
_LOGGERS = ("github", "github.Requester", "urllib3", "urllib3.connectionpool", "requests")


def _install_log_filter(token: str) -> None:
    _FILTER.secrets.add(token)
    names = set(_LOGGERS) | {n for n in logging.root.manager.loggerDict if n.startswith("github")}
    for name in names:
        logger = logging.getLogger(name)
        if _FILTER not in logger.filters:
            logger.addFilter(_FILTER)


# ---- PR content ----------------------------------------------------------------------

def _label(words: str) -> re.Pattern[str]:
    """A section label at the start of a line: 'Fix:', '**Fix:**', '**Fix implemented**', '## Fix'.

    A bare word followed by more text (e.g. 'Fixed the bug') is a sentence, not a label.
    """
    bold = r"(?:\*\*|__)"
    return re.compile(rf"(?im)^[ \t]*(?:#+[ \t]*)?{bold}?[ \t]*(?:{words})[ \t]*"
                      rf"(?::[ \t]*{bold}?|{bold}?[ \t]*:?[ \t]*$)[ \t]*\n?")


_ROOT_RE = _label(r"root[ \t]+cause")
_FIX_RE = _label(r"(?:the[ \t]+)?fix(?:[ \t]+(?:implemented|applied|made))?")
_EVIDENCE_RE = _label(r"test[ \t]+evidence|tests?|verification|evidence")


def split_summary(summary: str) -> tuple[str, str]:
    """Split the agent's finish summary into (root cause, what changed) using its own labels."""
    text = summary.strip()
    match = _FIX_RE.search(text)
    head, change = (text[:match.start()], text[match.end():]) if match else (text, "")
    root = _ROOT_RE.sub("", head, count=1).strip()
    evidence = _EVIDENCE_RE.search(change)
    return root, (change[:evidence.start()] if evidence else change).strip()


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _report_fields(result: Mapping[str, Any]) -> tuple[str, str, str]:
    """(root cause, what changed, test evidence) from the structured finish, or parsed from older summaries."""
    finish = result.get("finish") or {}
    if finish.get("root_cause"):
        return (str(finish["root_cause"]), str(finish.get("fix_description") or ""),
                str(finish.get("test_evidence") or ""))
    summary = str(result.get("summary") or "")
    root, change = split_summary(summary)
    evidence = _EVIDENCE_RE.search(summary)
    return root, change, summary[evidence.end():].strip() if evidence else ""


def build_pr(issue: Any, result: Mapping[str, Any], report: VerificationReport,
             files: Mapping[str, tuple[str, int, int]]) -> PullRequestDraft:
    """Fill the PR templates from the issue, the agent's result, the verifier and the diff.

    `files` maps path -> (status, added lines, removed lines).
    """
    root, change, evidence = _report_fields(result)
    file_lines = "\n".join(f"- `{p}` ({s}, +{a}/-{r})" for p, (s, a, r) in files.items()) or "- (no files)"
    changes = f"{change}\n\nFiles:\n{file_lines}" if change else f"Files:\n{file_lines}"
    checks = "\n".join(f"| {_cell(c.name)} | {ICONS[c.status]} {c.status} | {_cell(c.reason)} |"
                       for c in report.checks)
    usage = result.get("usage") or {}
    providers = ", ".join(f"{k}: {v}" for k, v in (usage.get("calls_per_provider") or {}).items()) or "-"
    root_text = root or "(the agent's summary did not state a root cause)"
    body = PR_BODY_TEMPLATE.format(
        number=issue.number, root_cause=root_text, changes=changes,
        test_evidence=evidence or "(the agent did not report test evidence; see the verification below)",
        verdict=report.verdict,
        verdict_summary=report.summary, checks=checks, steps=result.get("steps", 0),
        calls=usage.get("calls", 0), prompt_tokens=usage.get("prompt_tokens", 0),
        completion_tokens=usage.get("completion_tokens", 0), seconds=float(result.get("seconds") or 0),
        providers=providers,
    )
    commit = PR_COMMIT_TEMPLATE.format(number=issue.number, title=issue.title,
                                       root_cause=_truncate(root_text, 600), verdict_summary=report.summary)
    title = f"Fix #{issue.number}: {issue.title}"
    return PullRequestDraft(title=title[:120], body=body, branch=branch_name(issue.number, issue.title),
                            commit_message=commit)


# ---- the client ---------------------------------------------------------------------------

class GitHubClient:
    """Thin PyGithub wrapper whose errors and logs never contain the token."""

    def __init__(self, token: str, gh: Any = None) -> None:
        if not token:
            raise GitHubError("GITHUB_TOKEN is not set in .env (a fine-grained token for your repo).")
        self._token = token
        _install_log_filter(token)
        self._gh = gh or Github(auth=Auth.Token(token))

    def __repr__(self) -> str:
        return "GitHubClient(token=***)"

    __str__ = __repr__

    @contextmanager
    def _api(self, action: str) -> Iterator[None]:
        try:
            yield
        except (GithubException, requests.RequestException) as exc:
            raise GitHubError(redact(f"{action} failed: {exc}", self._token)) from None

    def fetch_issue(self, ref: IssueRef) -> Issue:
        """Title, body and the first few comments (each truncated) of an issue."""
        with self._api(f"Fetching {ref.full_name}#{ref.number}"):
            repo = self._gh.get_repo(ref.full_name)
            raw = repo.get_issue(ref.number)
            if raw.pull_request is not None:
                raise GitHubError(f"{ref.full_name}#{ref.number} is a pull request, not an issue.")
            comments = []
            for i, comment in enumerate(raw.get_comments()):
                if i >= MAX_COMMENTS:
                    break
                comments.append(f"@{comment.user.login}: {_truncate(comment.body, COMMENT_CHARS)}")
            return Issue(number=raw.number, title=raw.title, body=_truncate(raw.body or "", BODY_CHARS),
                         html_url=raw.html_url, clone_url=repo.clone_url, default_branch=repo.default_branch,
                         private=bool(repo.private), comments=comments)

    def labelled_issues(self, full_name: str, label: str) -> list[tuple[int, str, str]]:
        """Open issues (not pull requests) carrying `label`: (number, title, html_url), oldest first."""
        with self._api(f"Listing issues labelled '{label}' on {full_name}"):
            repo = self._gh.get_repo(full_name)
            found = []
            for raw in repo.get_issues(state="open", labels=[label], sort="created", direction="asc"):
                if raw.pull_request is None:
                    found.append((int(raw.number), str(raw.title), str(raw.html_url)))
            return found

    def comment(self, ref: IssueRef, body: str) -> None:
        """Post a comment on an issue. Needs the token's Issues: write permission."""
        with self._api(f"Commenting on {ref.full_name}#{ref.number}"):
            self._gh.get_repo(ref.full_name).get_issue(ref.number).create_comment(redact(body, self._token))

    def branch_head(self, ref: IssueRef, branch: str) -> str:
        """The commit SHA a branch currently points at."""
        with self._api(f"Reading {ref.full_name}@{branch}"):
            return str(self._gh.get_repo(ref.full_name).get_branch(branch).commit.sha)

    def publish(self, ref: IssueRef, pr: PullRequestDraft, base_sha: str,
                files: Mapping[str, str | None], base_branch: str) -> PRResult:
        """Commit `files` (None = delete) on top of base_sha to pr.branch, then open or update the PR."""
        with self._api(f"Opening a pull request on {ref.full_name}"):
            repo = self._gh.get_repo(ref.full_name)
            base = repo.get_git_commit(base_sha)
            elements = [InputGitTreeElement(path, "100644", "blob", sha=None) if content is None
                        else InputGitTreeElement(path, "100644", "blob", content=content)
                        for path, content in files.items()]
            tree = repo.create_git_tree(elements, base.tree)
            commit = repo.create_git_commit(pr.commit_message, tree, [base])
            try:
                repo.get_git_ref(f"heads/{pr.branch}").edit(sha=commit.sha, force=True)
            except UnknownObjectException:
                repo.create_git_ref(f"refs/heads/{pr.branch}", commit.sha)
            existing = list(repo.get_pulls(state="open", head=f"{ref.owner}:{pr.branch}"))
            if existing:
                existing[0].edit(title=pr.title, body=pr.body)
                return PRResult(existing[0].html_url, existing[0].number, created=False)
            new = repo.create_pull(title=pr.title, body=pr.body, base=base_branch, head=pr.branch)
            return PRResult(new.html_url, new.number, created=True)
