"""Day 7 Task 6: the API token and the 127.0.0.1-only default."""

from __future__ import annotations

from pathlib import Path

import pytest

from autopilot.cli import main
from autopilot.server.security import TOKEN_ENV, ensure_token


def test_token_is_generated_once_then_reused(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("GROQ_API_KEY=x\n", encoding="utf-8")
    environ: dict[str, str] = {}
    first = ensure_token(env_file, environ)
    assert len(first) >= 32 and environ[TOKEN_ENV] == first
    assert env_file.read_text(encoding="utf-8").count(TOKEN_ENV) == 1
    assert ensure_token(env_file, environ) == first
    assert env_file.read_text(encoding="utf-8").count(TOKEN_ENV) == 1  # not appended twice


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "::"])
def test_public_bind_needs_the_unsafe_flag(host: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["serve", "--host", host]) == 2
    assert "--unsafe-public" in capsys.readouterr().out
