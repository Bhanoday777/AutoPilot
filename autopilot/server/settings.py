"""Server settings, read from the environment (.env is loaded by autopilot.config)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from autopilot.config import PROJECT_ROOT

DEFAULT_CORS = "http://localhost:5173"
MAX_BODY_BYTES = 64 * 1024


def docker_status() -> tuple[bool, str]:
    """(reachable, server version or error) with a short timeout."""
    try:
        import docker

        client = docker.from_env(timeout=3)
        return True, str(client.version().get("Version", "unknown"))
    except Exception as exc:  # noqa: BLE001 - any failure means "not reachable"
        return False, type(exc).__name__


@dataclass
class Settings:
    """Everything the app factory needs; tests build one directly."""

    root: Path = PROJECT_ROOT  # where runs/ and evals/ live
    db_url: str = f"sqlite:///{PROJECT_ROOT / 'data' / 'autopilot.db'}"
    token: str = ""
    cors_origins: list[str] = field(default_factory=lambda: [DEFAULT_CORS])
    docker_check: Callable[[], tuple[bool, str]] = docker_status
    cases_root: Path = PROJECT_ROOT / "cases"
    max_body_bytes: int = MAX_BODY_BYTES
    sse_poll_seconds: float = 0.5
    sse_keepalive_seconds: float = 15.0
    web_dist: Path | None = None  # the built web app (web/dist); served at / when it exists

    @classmethod
    def from_env(cls, token: str) -> "Settings":
        origins = os.getenv("AUTOPILOT_CORS_ORIGINS", DEFAULT_CORS)
        return cls(token=token, cors_origins=[o.strip() for o in origins.split(",") if o.strip()],
                   web_dist=WEB_DIST if (WEB_DIST / "index.html").is_file() else None)


WEB_DIST = PROJECT_ROOT / "web" / "dist"
DEFAULT_RUN_TIMEOUT_MINUTES = 60
DEFAULT_DAILY_TOKENS = "groq=200000"  # Groq's free daily limit for openai/gpt-oss-120b, as observed on Day 6


def run_timeout_seconds() -> float:
    """Wall-clock limit for one run (AUTOPILOT_RUN_TIMEOUT_MINUTES, default 60; 0 turns it off)."""
    try:
        minutes = float(os.getenv("AUTOPILOT_RUN_TIMEOUT_MINUTES", DEFAULT_RUN_TIMEOUT_MINUTES))
    except ValueError:
        minutes = DEFAULT_RUN_TIMEOUT_MINUTES
    return max(minutes, 0) * 60


def daily_budgets() -> dict[str, int]:
    """Per-provider daily token budgets, from AUTOPILOT_DAILY_TOKENS ("groq=200000,gemini=500000")."""
    budgets: dict[str, int] = {}
    for part in os.getenv("AUTOPILOT_DAILY_TOKENS", DEFAULT_DAILY_TOKENS).split(","):
        name, _, value = part.partition("=")
        if name.strip() and value.strip().isdigit():
            budgets[name.strip()] = int(value.strip())
    return budgets
