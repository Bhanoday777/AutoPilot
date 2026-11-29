"""Day 7 Task 1: nothing secret or local leaves the server."""

from __future__ import annotations

import pytest

from autopilot.config import PROJECT_ROOT
from autopilot.server.redact import redact, redact_obj


def test_redacts_absolute_project_paths() -> None:
    abs_path = str(PROJECT_ROOT / "runs" / "x")
    assert redact(abs_path) == "runs/x"
    assert redact(f"saved in {abs_path}\\trajectory.json") == "saved in runs/x/trajectory.json"


def test_redacts_other_home_paths() -> None:
    out = redact(r"error in C:\Users\someone\AppData\Local\Temp\tmp1\file.py")
    assert "C:\\Users" not in out and "someone" not in out and "file.py" in out
    assert "/home/someone" not in redact("see /home/someone/project/a.py")


def test_redacts_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_live_secret_value_123456")
    monkeypatch.setenv("GITHUB_TOKEN", "github_pat_11ABCDEFG0123456789")
    text = ("keys gsk_live_secret_value_123456 and github_pat_11ABCDEFG0123456789 and "
            "sk-or-v1-abcdef0123456789 org `org_01k0w3jhxfed2bsb229nd7wx9j` ghp_abcdefghijklmnop1234")
    out = redact(text)
    for leaked in ("gsk_live", "github_pat_11", "sk-or-v1-abc", "org_01k0", "ghp_abcdef"):
        assert leaked not in out, leaked
    assert "org_***" in out


def test_redact_obj_walks_nested_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-zzz999")
    data = {"a": [str(PROJECT_ROOT / "runs" / "y"), {"k": "sk-or-v1-zzz999"}], "n": 3, "none": None}
    assert redact_obj(data) == {"a": ["runs/y", {"k": "***"}], "n": 3, "none": None}
