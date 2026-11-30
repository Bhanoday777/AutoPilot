"""Index existing runs/ and evals/ folders into SQLite (idempotent: safe to run twice)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.engine import Engine
from sqlmodel import delete, select

from autopilot.server.db import Eval, EvalCase, Run, Step, session
from autopilot.server.redact import redact

STEP_RESULT_LIMIT = 4000
EXCLUDED_CATEGORIES = ("environment error", "provider error")


@dataclass
class ImportStats:
    """What import_history found."""

    runs: int = 0
    steps: int = 0
    evals: int = 0
    skipped: int = 0


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _time(value: Any) -> datetime | None:
    """Trajectory timestamps are naive local times; make them timezone-aware."""
    try:
        return datetime.fromisoformat(str(value)).astimezone() if value else None
    except ValueError:
        return None


def _status(result: dict[str, Any] | None) -> str:
    if result is None:
        return "failed"
    return {"finished": "succeeded", "step_limit": "succeeded", "cancelled": "cancelled"}.get(
        str(result.get("status")), "failed")


def _source(meta: dict[str, Any]) -> tuple[str, str]:
    if meta.get("case_id"):
        return "case", str(meta["case_id"])
    issue = str(meta.get("issue") or "")
    if issue.startswith("http"):
        return "issue_url", issue
    return "local", redact(str(meta.get("source") or issue or "local"))


def _title(meta: dict[str, Any], source_type: str, source: str, root: Path) -> str | None:
    """The run's title: recorded in the trajectory since Day 9; for older case runs, from case.json."""
    if meta.get("title"):
        return redact(str(meta["title"]))[:300]
    if source_type == "case":
        case = _read_json(root / "cases" / source / "case.json") or {}
        if case.get("issue_title"):
            return redact(str(case["issue_title"]))[:300]
    return None


def _import_run(s: Any, run_dir: Path, root: Path) -> int | None:
    traj = _read_json(run_dir / "trajectory.json")
    if traj is None:
        return None
    meta, steps = traj.get("meta") or {}, traj.get("steps") or []
    result = _read_json(run_dir / "result.json")
    verification = _read_json(run_dir / "verification.json") or {}
    usage = (result or {}).get("usage") or {}
    provider, _, model = (meta.get("providers") or [""])[0].partition(":")
    source_type, source = _source(meta)
    started = _time(steps[0].get("timestamp")) if steps else None
    run = Run(
        id=run_dir.name, source_type=source_type, source=source, status=_status(result),
        verdict=(result or {}).get("verdict") or verification.get("verdict"),
        provider=provider or None, model=model or None, max_steps=int(meta.get("max_steps") or 25),
        steps=int((result or {}).get("steps") or len(steps)), llm_calls=int(usage.get("calls") or 0),
        prompt_tokens=int(usage.get("prompt_tokens") or 0), completion_tokens=int(usage.get("completion_tokens") or 0),
        queued_at=started or datetime.fromtimestamp(run_dir.stat().st_mtime).astimezone(), started_at=started,
        finished_at=_time(steps[-1].get("timestamp")) if steps else None,
        error=None if result else "no result recorded (the run did not finish)",
        run_dir=run_dir.relative_to(root).as_posix(), title=_title(meta, source_type, source, root),
    )
    s.merge(run)
    s.exec(delete(Step).where(Step.run_id == run.id))
    for st in steps:
        s.add(Step(run_id=run.id, number=int(st.get("step") or 0), timestamp=_time(st.get("timestamp")) or run.queued_at,
                   provider=str(st.get("provider") or ""), text=str(st.get("text") or ""), tool=st.get("tool"),
                   args=json.dumps(st.get("args") or {}), result=str(st.get("result") or "")[:STEP_RESULT_LIMIT],
                   ok=bool(st.get("ok", True))))
    return len(steps)


def _import_eval(s: Any, results_file: Path, known_runs: set[str]) -> None:
    data = _read_json(results_file) or {}
    meta, cases = data.get("meta") or {}, data.get("cases") or []
    scored = [c for c in cases if c.get("category") not in EXCLUDED_CATEGORIES]
    headline = {"resolved": sum(c.get("category") == "resolved" for c in scored), "scored": len(scored),
                "total": len(cases), "excluded": len(cases) - len(scored)}
    name = str(meta.get("name") or results_file.parent.name)
    s.merge(Eval(name=name, created=str(meta.get("date") or ""), autopilot_commit=str(meta.get("autopilot_commit") or ""),
                 models=json.dumps(meta.get("models") or {}), provider=meta.get("provider"),
                 max_steps=int(meta.get("max_steps") or 25), headline=json.dumps(headline)))
    s.exec(delete(EvalCase).where(EvalCase.eval_name == name))
    for c in cases:
        run_id = Path(str(c.get("run_dir") or "")).name or None
        s.add(EvalCase(eval_name=name, case_id=str(c.get("case_id")), difficulty=str(c.get("difficulty") or ""),
                       category=str(c.get("category") or ""), verdict=c.get("verdict"), steps=int(c.get("steps") or 0),
                       tokens=int(c.get("prompt_tokens") or 0) + int(c.get("completion_tokens") or 0),
                       seconds=float(c.get("seconds") or 0), run_id=run_id if run_id in known_runs else None,
                       note=c.get("note")))


def import_history(engine: Engine, root: Path) -> ImportStats:
    """Upsert every run in root/runs and every eval in root/evals."""
    stats = ImportStats()
    known: set[str] = set()
    with session(engine) as s:
        # Folders written by API runs belong to those runs (which have their own ids): don't import twice.
        owned = {r.run_dir for r in s.exec(select(Run).where(Run.run_dir.is_not(None))).all()  # type: ignore[union-attr]
                 if r.run_dir and r.id != Path(r.run_dir).name}
        for run_dir in sorted(p for p in (root / "runs").glob("*") if p.is_dir()):
            if run_dir.relative_to(root).as_posix() in owned:
                continue
            count = _import_run(s, run_dir, root)
            if count is None:
                stats.skipped += 1
                continue
            stats.runs += 1
            stats.steps += count
            known.add(run_dir.name)
        s.commit()
        for results_file in sorted((root / "evals").glob("*/results.json")):
            _import_eval(s, results_file, known)
            stats.evals += 1
        s.commit()
    return stats
