"""Day 7 Task 6: export-demo writes API-shaped JSON for featured runs only, with no leaks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from autopilot.config import PROJECT_ROOT
from autopilot.server.db import make_engine
from autopilot.server.demo import export_demo
from autopilot.server.history import import_history
from autopilot.server.schemas import CaseOut, EvalOut, RunList, RunOut, StepOut, VerificationOut
from tests.server.test_db import _fake_history


@pytest.fixture
def demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, list[Path]]:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_demo_leak_test_secret_000")
    root = tmp_path / "repo"
    _fake_history(root)
    other = root / "runs" / "20261111-000000"
    other.mkdir()
    (other / "trajectory.json").write_text(json.dumps({"meta": {"issue": "x"}, "steps": []}), encoding="utf-8")
    run = root / "runs" / "20261110-205314"
    (run / "verification.json").write_text(json.dumps({"verdict": "verified", "summary": "verified: 9/9", "checks": [
        {"name": "Full test suite", "status": "pass", "reason": f"ran in {PROJECT_ROOT} with gsk_demo_leak_test_secret_000"}]}),
        encoding="utf-8")
    engine = make_engine(f"sqlite:///{tmp_path / 'd.db'}")
    import_history(engine, root)
    out = tmp_path / "demo"
    written = export_demo(engine, out, ["20261110-205314"], root=root)
    return out, written


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def test_only_featured_runs_are_exported(demo: tuple[Path, list[Path]]) -> None:
    out, _ = demo
    runs = RunList(**_load(out / "runs.json"))
    assert [r.id for r in runs.items] == ["20261110-205314"] and runs.total == 1
    assert (out / "runs" / "20261110-205314.json").is_file()
    assert not (out / "runs" / "20261111-000000.json").exists()


def test_files_have_the_api_shapes(demo: tuple[Path, list[Path]]) -> None:
    out, _ = demo
    RunOut(**_load(out / "runs" / "20261110-205314.json"))
    assert [StepOut(**s).number for s in _load(out / "runs" / "20261110-205314" / "steps.json")] == [1, 2]
    assert _load(out / "runs" / "20261110-205314" / "diff.json")["diff"].startswith("diff --git")
    VerificationOut(**_load(out / "runs" / "20261110-205314" / "verification.json"))
    assert len(_load(out / "cases.json")) >= 12 and CaseOut(**_load(out / "cases" / "inflect-242.json"))
    EvalOut(**_load(out / "evals" / "baseline.json"))
    assert {"health.json", "evals.json", "manifest.json"} <= {p.name for p in out.iterdir()}


def test_no_secrets_or_local_paths_in_any_exported_file(demo: tuple[Path, list[Path]]) -> None:
    out, written = demo
    assert written
    for path in out.rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        for leaked in ("gsk_demo_leak", str(PROJECT_ROOT), str(PROJECT_ROOT).replace("\\", "\\\\"), "C:\\\\Users"):
            assert leaked not in text, (path, leaked)
    for path in out.rglob("cases/*.json"):
        assert not {"hidden_tests", "fix_commit", "base_commit"} & set(_load(path))
