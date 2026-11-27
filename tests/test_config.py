"""Provider configuration tests (no network)."""

from __future__ import annotations

import pytest

from autopilot.config import ConfigError, load_providers


def test_provider_pin_keeps_only_that_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fair comparison: the Day 6 eval must use the baseline's provider, with no fallback."""
    for key in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.setenv(key, "test-key")
    monkeypatch.setenv("PROVIDER_ORDER", "gemini,groq,openrouter")
    assert [p.name for p in load_providers()] == ["gemini", "groq", "openrouter"]
    assert [p.name for p in load_providers(only="groq")] == ["groq"]
    with pytest.raises(ConfigError, match="Unknown provider"):
        load_providers(only="cerebras")
    monkeypatch.setenv("GROQ_API_KEY", "")
    with pytest.raises(ConfigError, match="GROQ_API_KEY"):
        load_providers(only="groq")
