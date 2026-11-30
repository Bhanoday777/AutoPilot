"""Token use per provider over the last 24 hours, against each provider's daily budget.

Free tiers cap tokens per rolling day (Groq: about 200k for openai/gpt-oss-120b). Counting is
approximate: a run's tokens are attributed to the provider that answered its first call, and runs
made outside the server only count once they are imported.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func
from sqlalchemy.engine import Engine
from sqlmodel import select

from autopilot.server.db import Run, session, utcnow
from autopilot.server.settings import daily_budgets

WINDOW = timedelta(hours=24)
MIN_TOKENS_TO_START = 25_000  # a short run uses ~12-25k; don't start one that would surely hit the cap


@dataclass
class ProviderUsage:
    name: str
    tokens_24h: int
    daily_budget: int | None

    @property
    def remaining(self) -> int | None:
        return None if self.daily_budget is None else max(self.daily_budget - self.tokens_24h, 0)

    def as_dict(self) -> dict[str, object]:
        return {"name": self.name, "tokens_24h": self.tokens_24h, "daily_budget": self.daily_budget,
                "remaining": self.remaining}


def usage_by_provider(engine: Engine, providers: list[str]) -> list[ProviderUsage]:
    """Tokens used in the last 24 hours for each named provider (and any budgeted one)."""
    since = utcnow() - WINDOW
    when = func.coalesce(Run.started_at, Run.queued_at)
    with session(engine) as s:
        rows = s.exec(select(Run.provider, func.sum(Run.prompt_tokens + Run.completion_tokens))
                      .where(when >= since, Run.provider.is_not(None))  # type: ignore[union-attr]
                      .group_by(Run.provider)).all()
    used = {str(name): int(total or 0) for name, total in rows}
    budgets = daily_budgets()
    names = list(dict.fromkeys([*providers, *budgets]))
    return [ProviderUsage(n, used.get(n, 0), budgets.get(n)) for n in names]


def waiting_reason(engine: Engine, provider: str | None) -> str | None:
    """Why a run pinned to `provider` should wait, or None if it can start.

    Unpinned runs always start: the LLM client falls through to the next provider when one runs out.
    """
    if not provider:
        return None
    for u in usage_by_provider(engine, [provider]):
        if u.name == provider and u.remaining is not None and u.remaining < MIN_TOKENS_TO_START:
            return (f"Waiting for {provider}'s daily token budget: {u.tokens_24h:,} of {u.daily_budget:,} used in "
                    "the last 24 hours. It starts by itself when enough frees up.")
    return None
