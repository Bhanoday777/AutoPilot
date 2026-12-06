"""Pydantic request/response models: the API contract (and the demo export's file shapes)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from autopilot.config import PROVIDERS
from autopilot.server.db import Run, Step

ProviderName = Literal[tuple(PROVIDERS)]  # type: ignore[valid-type]
RunStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
SourceType = Literal["local", "case", "issue_url"]
CASE_ID_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,63}$"


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorBody(BaseModel):
    error: ErrorDetail


class CreateRun(BaseModel):
    """Exactly one of case_id, issue_url, local_example."""

    model_config = ConfigDict(extra="forbid")
    case_id: str | None = Field(default=None, pattern=CASE_ID_PATTERN, max_length=64)
    issue_url: HttpUrl | None = Field(default=None)
    local_example: Literal["toy"] | None = None
    provider: ProviderName | None = None  # pin one provider, no fallback
    max_steps: int = Field(default=25, ge=1, le=50)
    attempts: int = Field(default=1, ge=1, le=3)  # independent tries; the verifier picks the fix to keep

    @model_validator(mode="after")
    def _exactly_one_source(self) -> "CreateRun":
        given = [n for n in ("case_id", "issue_url", "local_example") if getattr(self, n) is not None]
        if len(given) != 1:
            raise ValueError("give exactly one of case_id, issue_url, local_example")
        return self


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class RunOut(BaseModel):
    id: str
    source_type: SourceType
    source: str
    status: RunStatus
    verdict: str | None
    provider: str | None
    model: str | None
    max_steps: int
    steps: int
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int
    queued_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    elapsed_seconds: float | None
    error: str | None
    run_dir: str | None
    pr_url: str | None
    cancel_requested: bool
    title: str | None = None
    waiting: str | None = None
    attempts: int = 1
    attempt: int = 1
    trace: str = ""  # one character per step, see autopilot/server/trace.py

    @classmethod
    def of(cls, run: Run) -> "RunOut":
        started, finished = _aware(run.started_at), _aware(run.finished_at)
        elapsed = None
        if started is not None:
            elapsed = round(((finished or datetime.now(timezone.utc)) - started).total_seconds(), 1)
        data = run.model_dump()
        data.update(queued_at=_aware(run.queued_at), started_at=started, finished_at=finished, elapsed_seconds=elapsed)
        return cls(**data)


class RunList(BaseModel):
    items: list[RunOut]
    total: int
    limit: int
    offset: int


class StepOut(BaseModel):
    number: int
    timestamp: datetime
    provider: str
    text: str
    tool: str | None
    args: dict[str, Any]
    result: str
    ok: bool
    attempt: int = 1

    @classmethod
    def of(cls, step: Step) -> "StepOut":
        import json

        return cls(number=step.number, timestamp=_aware(step.timestamp) or datetime.now(timezone.utc),
                   provider=step.provider, text=step.text, tool=step.tool, args=json.loads(step.args or "{}"),
                   result=step.result, ok=step.ok, attempt=step.attempt or 1)


class DiffOut(BaseModel):
    diff: str


class CheckOut(BaseModel):
    name: str
    status: Literal["pass", "fail", "warn", "skip"]
    reason: str


class VerificationOut(BaseModel):
    verdict: Literal["verified", "unverified", "rejected"]
    summary: str
    checks: list[CheckOut]


class ProviderOut(BaseModel):
    name: str
    model: str


class ProviderUsageOut(BaseModel):
    name: str
    tokens_24h: int
    daily_budget: int | None
    remaining: int | None


class UsageOut(BaseModel):
    window_hours: int
    providers: list[ProviderUsageOut]


class WatchedRepoOut(BaseModel):
    repo: str
    auto_pr: bool
    error: str | None


class WatchedIssueOut(BaseModel):
    repo: str
    number: int
    title: str
    issue_url: str
    run_id: str | None
    state: str
    pr_url: str | None
    detail: str | None
    updated_at: str


class WatchOut(BaseModel):
    enabled: bool
    running: bool
    label: str
    interval_seconds: int
    last_poll: str | None
    repos: list[WatchedRepoOut]
    issues: list[WatchedIssueOut]


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    docker: dict[str, Any]
    providers: list[ProviderOut]
    db: dict[str, Any]
    worker: dict[str, Any]
    queue: dict[str, int]


class PRRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    open: bool = False


class PROut(BaseModel):
    title: str
    branch: str
    body: str
    verdict: str
    opened: bool
    url: str | None


class CaseOut(BaseModel):
    """Public case data only: never hidden tests, base commit or fix commit."""

    id: str
    repo: str
    issue_url: str | None
    issue_title: str
    issue_body: str
    difficulty: str | None
    notes: str | None
    results: list[dict[str, Any]]


class EvalSummaryOut(BaseModel):
    name: str
    created: str
    autopilot_commit: str
    models: dict[str, str]
    provider: str | None
    max_steps: int
    headline: dict[str, int]


class EvalOut(EvalSummaryOut):
    cases: list[dict[str, Any]]
    by_difficulty: dict[str, dict[str, int]]
    categories: dict[str, int]


class CompareOut(BaseModel):
    a: str
    b: str
    original: dict[str, Any]
    held_out: dict[str, Any]
    cases: list[dict[str, Any]]
    held_out_cases: list[dict[str, Any]]
    categories: list[dict[str, Any]]
    notes: list[str]
