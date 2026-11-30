"""SQLite index over runs/ and evals/ (the files stay the source of record)."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from sqlalchemy import event, inspect, text
from sqlalchemy.engine import Engine
from sqlmodel import Field, Session, SQLModel, create_engine

RUN_STATUSES = ("queued", "running", "succeeded", "failed", "cancelled")
TERMINAL_STATUSES = ("succeeded", "failed", "cancelled")
SOURCE_TYPES = ("local", "case", "issue_url")


def utcnow() -> datetime:
    """Timezone-aware UTC now (SQLModel requires aware datetimes)."""
    return datetime.now(timezone.utc)


class Run(SQLModel, table=True):
    """One agent run: queued by the API or imported from runs/<id>/."""

    id: str = Field(primary_key=True)
    source_type: str  # local | case | issue_url
    source: str  # "toy", a case id, or an issue URL
    status: str = Field(default="queued", index=True)
    verdict: str | None = Field(default=None, index=True)
    provider: str | None = None
    model: str | None = None
    max_steps: int = 25
    steps: int = 0
    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    queued_at: datetime = Field(default_factory=utcnow, index=True)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None
    run_dir: str | None = None  # repo-relative, e.g. runs/20261127-181700
    pr_url: str | None = None
    cancel_requested: bool = False
    title: str | None = None  # the issue or case title, for people (Day 9)
    waiting: str | None = None  # why a queued run isn't starting yet (e.g. a provider's daily budget)
    attempts: int = 1  # independent tries asked for (Day 11)
    attempt: int = 1  # the try running now, or the one kept when finished


class Step(SQLModel, table=True):
    """One tool call the agent made (one row per StepEvent)."""

    id: int | None = Field(default=None, primary_key=True)
    run_id: str = Field(foreign_key="run.id", index=True)
    number: int
    timestamp: datetime = Field(default_factory=utcnow)
    provider: str = ""
    text: str = ""  # the agent's short reasoning, if any
    tool: str | None = None
    args: str = "{}"  # JSON
    result: str = ""  # truncated
    ok: bool = True
    attempt: int = 1  # which try this step belongs to (Day 11)


class RunEvent(SQLModel, table=True):
    """Everything the SSE stream sends; the autoincrement id is the SSE event id."""

    id: int | None = Field(default=None, primary_key=True)
    run_id: str = Field(foreign_key="run.id", index=True)
    type: str  # status | step
    payload: str  # JSON
    created_at: datetime = Field(default_factory=utcnow)


class Eval(SQLModel, table=True):
    """A named eval (evals/<name>/results.json)."""

    name: str = Field(primary_key=True)
    created: str = ""
    autopilot_commit: str = ""
    models: str = "{}"  # JSON {provider: model}
    provider: str | None = None  # pinned provider, if any
    max_steps: int = 25
    headline: str = "{}"  # JSON {resolved, scored, total, excluded}


class EvalCase(SQLModel, table=True):
    """One case's result inside an eval, linked to its Run when we have it."""

    id: int | None = Field(default=None, primary_key=True)
    eval_name: str = Field(foreign_key="eval.name", index=True)
    case_id: str
    difficulty: str = ""
    category: str = ""
    verdict: str | None = None
    steps: int = 0
    tokens: int = 0
    seconds: float = 0.0
    run_id: str | None = None
    note: str | None = None


class WatchedIssue(SQLModel, table=True):
    """An issue the repo watcher picked up (Day 10). Each issue is handled once."""

    id: int | None = Field(default=None, primary_key=True)
    repo: str = Field(index=True)  # owner/name
    number: int
    issue_url: str = Field(unique=True)
    title: str = ""
    run_id: str | None = Field(default=None, index=True)
    state: str = "queued"  # queued | running | pr_opened | ready | no_fix | pr_failed | cancelled | failed
    pr_url: str | None = None
    detail: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_connection, _record) -> None:  # type: ignore[no-untyped-def]
    """WAL lets the API read while the worker writes."""
    if type(dbapi_connection).__module__.startswith("sqlite3"):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()


def migrate(engine: Engine) -> list[str]:
    """Add columns that the models have but an older database lacks. Additive only and idempotent.

    create_all() creates missing tables but never alters existing ones. Every schema change so far is a
    new nullable or defaulted column, which this covers. Returns the "table.column" names it added.
    """
    added: list[str] = []
    existing = inspect(engine)
    with engine.begin() as conn:
        for table in SQLModel.metadata.sorted_tables:
            if not existing.has_table(table.name):
                continue
            have = {c["name"] for c in existing.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                ddl = col.type.compile(dialect=engine.dialect)
                default = col.default.arg if col.default is not None and not callable(col.default.arg) else None
                clause = ""
                if isinstance(default, bool):
                    clause = f" NOT NULL DEFAULT {int(default)}"
                elif isinstance(default, (int, float)):
                    clause = f" NOT NULL DEFAULT {default}"
                elif isinstance(default, str):
                    clause = " NOT NULL DEFAULT '{}'".format(default.replace("'", "''"))
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {ddl}{clause}'))
                added.append(f"{table.name}.{col.name}")
    return added


def make_engine(url: str) -> Engine:
    """Create the engine and the tables, then add any new columns to existing tables (idempotent)."""
    engine = create_engine(url, connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    migrate(engine)
    return engine


@contextmanager
def session(engine: Engine) -> Iterator[Session]:
    """A session that never expires loaded objects on commit (they're read after)."""
    with Session(engine, expire_on_commit=False) as s:
        yield s
