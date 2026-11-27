"""GitHub client tests: a fake PyGithub, no network, no LLM."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

import pytest
from github import GithubException, UnknownObjectException

from autopilot.github_client import (
    GitHubClient, GitHubError, IssueRef, PRNotAllowed, branch_name, build_pr, check_owner_allowed,
    parse_allowed_owners, parse_issue_url, redact, slugify, split_summary,
)
from autopilot.verifier import Check, VerificationReport

TOKEN = "github_pat_TESTSECRET0123456789"


# ---- fakes -------------------------------------------------------------------

class FakeRepo:
    def __init__(self, prs: list[Any] | None = None, ref_exists: bool = False) -> None:
        self.full_name, self.default_branch, self.private = "me/demo", "main", False
        self.clone_url, self.html_url = "https://github.com/me/demo.git", "https://github.com/me/demo"
        self.prs = prs or []
        self.ref_exists = ref_exists
        self.calls: list[tuple[str, Any]] = []

    def get_issue(self, number: int) -> Any:
        comments = [SimpleNamespace(body="x" * 5000, user=SimpleNamespace(login=f"u{i}")) for i in range(6)]
        return SimpleNamespace(number=number, title="median() is wrong", body="Steps to reproduce...",
                               html_url=f"{self.html_url}/issues/{number}", pull_request=None,
                               get_comments=lambda: comments)

    def get_git_commit(self, sha: str) -> Any:
        return SimpleNamespace(sha=sha, tree=SimpleNamespace(sha="tree0"))

    def create_git_tree(self, elements: list[Any], base_tree: Any) -> Any:
        self.calls.append(("tree", elements))
        return SimpleNamespace(sha="tree1")

    def create_git_commit(self, message: str, tree: Any, parents: list[Any]) -> Any:
        self.calls.append(("commit", (message, [p.sha for p in parents])))
        return SimpleNamespace(sha="commit1")

    def get_git_ref(self, ref: str) -> Any:
        if not self.ref_exists:
            raise UnknownObjectException(404, {"message": "Not Found"}, None)
        return SimpleNamespace(edit=lambda sha, force: self.calls.append(("ref_update", (ref, sha, force))))

    def create_git_ref(self, ref: str, sha: str) -> Any:
        self.calls.append(("ref_create", (ref, sha)))

    def get_pulls(self, state: str, head: str) -> list[Any]:
        self.calls.append(("pulls", head))
        return self.prs

    def create_pull(self, title: str, body: str, base: str, head: str) -> Any:
        self.calls.append(("create_pull", (title, base, head)))
        return SimpleNamespace(number=7, html_url=f"{self.html_url}/pull/7")


class FakeGithub:
    def __init__(self, repo: FakeRepo) -> None:
        self.repo = repo

    def get_repo(self, name: str) -> FakeRepo:
        return self.repo


def _report(verdict: str = "verified") -> VerificationReport:
    return VerificationReport(checks=[Check("Repro fails before fix", "pass", "fails on the original code"),
                                      Check("Full test suite", "pass", "5 passed in 0.1s"),
                                      Check("No stray files", "warn", "new files: notes.txt"),
                                      Check("Hidden upstream tests", "skip", "not a bug case")],
                              verdict=verdict, summary=f"{verdict}: 3/3 checks passed (1 warning)")


RESULT = {"summary": "Root cause: median() returned the upper middle element for even lists.\n"
                     "Fix: average the two middle elements in calc/stats.py.\nTest evidence: repro failed, now passes.",
          "steps": 9, "seconds": 84.2,
          "usage": {"calls": 9, "prompt_tokens": 41000, "completion_tokens": 900,
                    "calls_per_provider": {"groq": 9}}}
ISSUE = SimpleNamespace(number=1, title="median() returns wrong value for even-length lists")


# ---- parsing, slugs, allowlist ----------------------------------------------------

def test_parse_issue_url() -> None:
    assert parse_issue_url("https://github.com/Bhanoday777/AutoPilot-demo/issues/1") == \
        IssueRef("Bhanoday777", "AutoPilot-demo", 1)
    assert parse_issue_url("github.com/a/b/issues/42/") == IssueRef("a", "b", 42)
    for bad in ("https://github.com/a/b/issues/", "https://github.com/a/b/pull/3", "https://gitlab.com/a/b/issues/1"):
        with pytest.raises(GitHubError):
            parse_issue_url(bad)


def test_slug_and_branch_name() -> None:
    assert slugify("median() returns wrong value for even-length lists!") == "median-returns-wrong-value-for-even"
    assert slugify("   ") == "fix"
    assert branch_name(1, "median() returns wrong value") == "autopilot/issue-1-median-returns-wrong-value"
    assert len(branch_name(12345, "x" * 200)) <= 60


def test_owner_allowlist() -> None:
    allowed = parse_allowed_owners(" Bhanoday777 , other ")
    assert allowed == {"bhanoday777", "other"}
    check_owner_allowed("bhanoday777", allowed)  # case-insensitive
    with pytest.raises(PRNotAllowed, match="not in PR_ALLOWED_OWNERS"):
        check_owner_allowed("someone-else", allowed)
    with pytest.raises(PRNotAllowed, match="PR_ALLOWED_OWNERS is empty"):
        check_owner_allowed("bhanoday777", parse_allowed_owners(""))


# ---- token safety -----------------------------------------------------------------------

def test_redact() -> None:
    assert redact(f"auth failed for {TOKEN}!", TOKEN) == "auth failed for ***!"
    assert redact("nothing here", TOKEN) == "nothing here"


def test_token_never_in_repr_errors_or_logs(caplog: pytest.LogCaptureFixture) -> None:
    class Boom(FakeRepo):
        def get_issue(self, number: int) -> Any:
            raise GithubException(401, {"message": f"Bad credentials {TOKEN}"}, None)

    client = GitHubClient(TOKEN, gh=FakeGithub(Boom()))
    assert TOKEN not in repr(client) and TOKEN not in str(client)
    with pytest.raises(GitHubError) as err:
        client.fetch_issue(IssueRef("me", "demo", 1))
    assert TOKEN not in str(err.value) and "***" in str(err.value)
    with caplog.at_level(logging.DEBUG, logger="github"):
        logging.getLogger("github").debug("header Authorization: token %s", TOKEN)
        logging.getLogger("github.Requester").debug(f"url https://x/?t={TOKEN}")
    assert caplog.records and TOKEN not in caplog.text


def test_client_requires_a_token() -> None:
    with pytest.raises(GitHubError, match="GITHUB_TOKEN"):
        GitHubClient("")


# ---- fetching an issue -------------------------------------------------------------------------

def test_fetch_issue_truncates_comments() -> None:
    issue = GitHubClient(TOKEN, gh=FakeGithub(FakeRepo())).fetch_issue(IssueRef("me", "demo", 1))
    assert issue.title == "median() is wrong" and issue.default_branch == "main"
    assert issue.clone_url == "https://github.com/me/demo.git"
    assert len(issue.comments) == 3 and all(len(c) < 1700 for c in issue.comments)
    text = issue.as_markdown()
    assert text.startswith("# median() is wrong") and "Steps to reproduce" in text and "@u0" in text


# ---- PR content -----------------------------------------------------------------------------------

def test_split_summary() -> None:
    root, change = split_summary(RESULT["summary"])
    assert root.startswith("median() returned") and change.startswith("average the two")
    assert "Test evidence" not in change
    assert split_summary("Just one paragraph.") == ("Just one paragraph.", "")


def test_split_summary_with_markdown_headings() -> None:
    """Demo issue #1 dry run: the agent used '**Fix implemented**' / '**Test evidence**' headings."""
    summary = ("The bug was in **`calc/stats.py`** where `median` returned the upper middle element.\n\n"
               "**Fix implemented**\n```python\nreturn (a + b) / 2\n```\nAdded logic for even lists.\n\n"
               "**Test evidence**\n- The repro test failed, then passed.")
    root, change = split_summary(summary)
    assert root == "The bug was in **`calc/stats.py`** where `median` returned the upper middle element."
    assert change.startswith("```python") and change.endswith("Added logic for even lists.")
    for heading in ("## Fix", "**Fix:**", "Fix applied:", "### The fix"):
        root, change = split_summary(f"## Root cause\nIt was off by one.\n{heading}\nUse n - 1.")
        assert (root, change) == ("It was off by one.", "Use n - 1."), heading
    assert split_summary("Fixed the bug by averaging.")[1] == ""  # 'Fixed' is a sentence, not a label


def test_pr_body_is_built_from_real_data() -> None:
    files = {"calc/stats.py": ("modified", 4, 1), "tests/test_autopilot_repro.py": ("added", 5, 0)}
    pr = build_pr(ISSUE, RESULT, _report(), files)
    assert pr.branch == "autopilot/issue-1-median-returns-wrong-value-for-even"
    assert pr.title == "Fix #1: median() returns wrong value for even-length lists"
    body = pr.body
    assert "Fixes #1" in body
    assert "median() returned the upper middle element" in body          # root cause from the summary
    assert "`calc/stats.py` (modified, +4/-1)" in body                     # changed files
    assert "| Repro fails before fix | ✅ pass |" in body and "⚠️ warn" in body  # verifier table
    assert "41,000" in body and "groq: 9" in body and "84" in body         # run stats
    assert "Autopilot" in body and "AI agent" in body and "human review" in body
    assert "Co-Authored-By" not in pr.commit_message and "Fix #1" in pr.commit_message


# ---- opening / updating the PR ------------------------------------------------------------------------

def _publish(repo: FakeRepo) -> Any:
    client = GitHubClient(TOKEN, gh=FakeGithub(repo))
    pr = build_pr(ISSUE, RESULT, _report(), {"calc/stats.py": ("modified", 4, 1)})
    return client.publish(IssueRef("me", "demo", 1), pr, base_sha="base123",
                          files={"calc/stats.py": "fixed\n", "old.py": None}, base_branch="main")


def test_publish_creates_branch_commit_and_pr() -> None:
    repo = FakeRepo()
    out = _publish(repo)
    assert out.created and out.url == "https://github.com/me/demo/pull/7"
    kinds = [k for k, _ in repo.calls]
    assert kinds == ["tree", "commit", "ref_create", "pulls", "create_pull"]
    tree = dict(repo.calls)["tree"]
    paths = {e._identity["path"]: e._identity.get("sha", "content") for e in tree}
    assert paths == {"calc/stats.py": "content", "old.py": None}  # deleted file -> sha None
    assert dict(repo.calls)["commit"][1] == ["base123"]  # parent = the commit that was tested
    assert dict(repo.calls)["ref_create"][0] == "refs/heads/autopilot/issue-1-median-returns-wrong-value-for-even"


def test_existing_pr_is_updated_not_duplicated() -> None:
    edits: list[tuple[str, str]] = []
    existing = SimpleNamespace(number=3, html_url="https://github.com/me/demo/pull/3",
                               edit=lambda title, body: edits.append((title, body)))
    repo = FakeRepo(prs=[existing], ref_exists=True)
    out = _publish(repo)
    assert not out.created and out.url.endswith("/pull/3") and edits
    assert "create_pull" not in [k for k, _ in repo.calls]
    assert ("ref_update", ("heads/autopilot/issue-1-median-returns-wrong-value-for-even", "commit1", True)) in repo.calls


def test_branch_head() -> None:
    repo = FakeRepo()
    repo.get_branch = lambda name: SimpleNamespace(commit=SimpleNamespace(sha=f"sha-of-{name}"))
    assert GitHubClient(TOKEN, gh=FakeGithub(repo)).branch_head(IssueRef("me", "demo", 1), "main") == "sha-of-main"


def test_pr_uses_the_structured_finish_and_commit_has_a_trailer() -> None:
    result = {**RESULT, "finish": {"root_cause": "tenfn indexed mill[] directly",
                                   "fix_description": "call self.millfn() so huge numbers raise NumOutOfRangeError",
                                   "test_evidence": "repro failed with IndexError, now passes; 246 passed",
                                   "gave_up": False}}
    pr = build_pr(ISSUE, result, _report(), {"inflect/__init__.py": ("modified", 1, 1)})
    assert "## Root cause\ntenfn indexed mill[] directly" in pr.body
    assert "call self.millfn()" in pr.body and "246 passed" in pr.body
    lines = pr.commit_message.rstrip().splitlines()
    assert lines[-1] == "Generated-by: Autopilot (AI agent)" and lines[-2] == ""  # git trailer block
    assert "Co-Authored-By" not in pr.commit_message
