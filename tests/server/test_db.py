"""Day 7 Task 1: SQLite tables and import-history (no network, no Docker, no LLM)."""

from __future__ import annotations

import json
from pathlib import Path

from sqlmodel import select

from autopilot.server.db import Eval, EvalCase, Run, Step, make_engine, session
from autopilot.server.history import import_history


def test_tables_create_and_roundtrip(tmp_path: Path) -> None:
    engine = make_engine(f"sqlite:///{tmp_path / 'a.db'}")
    with session(engine) as s:
        s.add(Run(id="r1", source_type="case", source="parse-220", status="queued", max_steps=25))
        s.add(Step(run_id="r1", number=1, provider="groq", text="", tool="read_file",
                   args=json.dumps({"path": "parse.py"}), result="ok", ok=True))
        s.commit()
    with session(engine) as s:
        run = s.get(Run, "r1")
        assert run is not None and run.status == "queued" and run.cancel_requested is False
        steps = s.exec(select(Step).where(Step.run_id == "r1")).all()
        assert [st.tool for st in steps] == ["read_file"]


def _fake_history(root: Path) -> None:
    run = root / "runs" / "20261110-205314"
    run.mkdir(parents=True)
    (run / "trajectory.json").write_text(json.dumps({
        "meta": {"issue": "case cachetools-423", "case_id": "cachetools-423", "source": "https://x/y.git",
                 "max_steps": 25, "providers": ["groq:openai/gpt-oss-120b"]},
        "steps": [{"step": 1, "timestamp": "2026-11-10T20:53:20", "provider": "groq", "text": "",
                   "tool": "search_code", "args": {"pattern": "popitem"}, "result": "src/x.py:1", "ok": True},
                  {"step": 2, "timestamp": "2026-11-10T20:53:40", "provider": "groq", "text": "",
                   "tool": "finish", "args": {}, "result": "Finished.", "ok": True}]}), encoding="utf-8")
    (run / "result.json").write_text(json.dumps({
        "status": "finished", "summary": "Root cause: x", "steps": 2, "seconds": 61.5, "verdict": "verified",
        "usage": {"calls": 2, "prompt_tokens": 3000, "completion_tokens": 100,
                  "calls_per_provider": {"groq": 2}}}), encoding="utf-8")
    (run / "final.diff").write_text("diff --git a/x b/x\n", encoding="utf-8")
    ev = root / "evals" / "baseline"
    ev.mkdir(parents=True)
    (ev / "results.json").write_text(json.dumps({
        "meta": {"name": "baseline", "autopilot_commit": "b907205", "models": {"groq": "openai/gpt-oss-120b"},
                 "max_steps": 25, "date": "2026-11-07", "pause_seconds": 60},
        "stopped_for_quota": False,
        "cases": [{"case_id": "cachetools-423", "repo": "https://github.com/tkem/cachetools.git",
                   "difficulty": "medium", "category": "resolved", "verdict": "verified", "stop_reason": "finished",
                   "checks": [], "steps": 2, "llm_calls": 2, "prompt_tokens": 3000, "completion_tokens": 100,
                   "seconds": 61.5, "providers": {"groq": 2}, "run_dir": "runs/20261110-205314",
                   "autopilot_commit": "b907205"}]}), encoding="utf-8")


def test_import_history_is_idempotent(tmp_path: Path) -> None:
    _fake_history(tmp_path)
    engine = make_engine(f"sqlite:///{tmp_path / 'a.db'}")
    first = import_history(engine, tmp_path)
    second = import_history(engine, tmp_path)
    assert first.runs == 1 and first.evals == 1 and second.runs == 1
    with session(engine) as s:
        assert len(s.exec(select(Run)).all()) == 1
        assert len(s.exec(select(Step)).all()) == 2
        run = s.get(Run, "20261110-205314")
        assert run is not None and run.status == "succeeded" and run.verdict == "verified"
        assert run.source_type == "case" and run.source == "cachetools-423" and run.run_dir == "runs/20261110-205314"
        assert run.prompt_tokens == 3000 and run.provider == "groq" and run.model == "openai/gpt-oss-120b"
        assert s.get(Eval, "baseline") is not None
        cases = s.exec(select(EvalCase)).all()
        assert len(cases) == 1 and cases[0].run_id == "20261110-205314"


def test_import_skips_incomplete_run_dirs(tmp_path: Path) -> None:
    (tmp_path / "runs" / "broken").mkdir(parents=True)  # no trajectory.json
    engine = make_engine(f"sqlite:///{tmp_path / 'a.db'}")
    stats = import_history(engine, tmp_path)
    assert stats.runs == 0 and stats.skipped == 1
