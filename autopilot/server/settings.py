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

    @classmethod
    def from_env(cls, token: str) -> "Settings":
        origins = os.getenv("AUTOPILOT_CORS_ORIGINS", DEFAULT_CORS)
        return cls(token=token, cors_origins=[o.strip() for o in origins.split(",") if o.strip()])
