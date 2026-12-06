"""/api/cases and /api/evals: the bug cases (public fields only) and eval results."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query, Request
from sqlmodel import select

from autopilot.cases import CaseError, load_case
from autopilot.compare import compare_data
from autopilot.eval import load_results
from autopilot.server.trace import traces
from autopilot.server.db import Eval, EvalCase, session
from autopilot.server.errors import APIError
from autopilot.server.redact import redact_obj
from autopilot.server.schemas import CaseOut, CompareOut, ErrorBody, EvalOut, EvalSummaryOut

router = APIRouter(prefix="/api", tags=["catalog"])
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_ERRORS: dict[int | str, dict[str, Any]] = {404: {"model": ErrorBody}, 422: {"model": ErrorBody}}


def _traces(request: Request, run_ids: list[str | None]) -> dict[str, str]:
    """Step traces for the runs that eval and case rows point to (for the step ribbon)."""
    return traces(request.app.state.engine, [r for r in run_ids if r])


def _results_by_case(request: Request) -> dict[str, list[dict[str, Any]]]:
    with session(request.app.state.engine) as s:
        rows = s.exec(select(EvalCase)).all()
    found = _traces(request, [r.run_id for r in rows])
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(r.case_id, []).append({"eval": r.eval_name, "category": r.category, "verdict": r.verdict,
                                              "steps": r.steps, "tokens": r.tokens, "run_id": r.run_id,
                                              "trace": found.get(r.run_id or "", "")})
    return out


def _case_out(case: Any, results: list[dict[str, Any]]) -> dict[str, Any]:
    return redact_obj(CaseOut(id=case.case_id, repo=case.repo, issue_url=case.issue_url, issue_title=case.issue_title,
                              issue_body=case.issue_body, difficulty=case.difficulty, notes=case.notes,
                              results=results).model_dump(mode="json"))


@router.get("/cases", response_model=list[CaseOut])
def list_cases(request: Request) -> Any:
    """Every bug case with its past eval results (never hidden tests or commits)."""
    results = _results_by_case(request)
    root = Path(request.app.state.settings.cases_root)
    cases = []
    for path in sorted(root.glob("*/case.json")):
        try:
            case = load_case(path)
        except CaseError:
            continue
        cases.append(_case_out(case, results.get(case.case_id, [])))
    return cases


@router.get("/cases/{case_id}", response_model=CaseOut, responses=_ERRORS)
def get_case(case_id: str, request: Request) -> Any:
    path = Path(request.app.state.settings.cases_root) / case_id / "case.json"
    if not _ID_RE.match(case_id) or not path.is_file():
        raise APIError(404, "not_found", f"Case not found: {case_id}")
    return _case_out(load_case(path), _results_by_case(request).get(case_id, []))


def _summary(ev: Eval) -> dict[str, Any]:
    return EvalSummaryOut(name=ev.name, created=ev.created, autopilot_commit=ev.autopilot_commit,
                          models=json.loads(ev.models), provider=ev.provider, max_steps=ev.max_steps,
                          headline=json.loads(ev.headline)).model_dump(mode="json")


@router.get("/evals", response_model=list[EvalSummaryOut])
def list_evals(request: Request) -> Any:
    with session(request.app.state.engine) as s:
        evals = s.exec(select(Eval).order_by(Eval.created, Eval.name)).all()
    return redact_obj([_summary(e) for e in evals])


def _eval_dir(request: Request, name: str) -> Path:
    path = Path(request.app.state.settings.root) / "evals" / name
    if not _ID_RE.match(name) or not (path / "results.json").is_file():
        raise APIError(404, "not_found", f"Eval not found: {name}")
    return path


@router.get("/evals/compare", response_model=CompareOut, responses=_ERRORS)
def compare_evals(request: Request, a: str = Query(..., max_length=64), b: str = Query(..., max_length=64)) -> Any:
    """Original cases (in both evals) before vs after; cases only in `b` are reported as held-out."""
    data = compare_data(load_results(_eval_dir(request, a)), load_results(_eval_dir(request, b)))
    with session(request.app.state.engine) as s:
        rows = s.exec(select(EvalCase).where(EvalCase.eval_name.in_([a, b]))).all()  # type: ignore[attr-defined]
    run_of = {(r.eval_name, r.case_id): r.run_id for r in rows}
    found = _traces(request, list(run_of.values()))
    for row in data["cases"]:  # type: ignore[union-attr]
        for side, name in (("a", a), ("b", b)):
            if row.get(side):
                row[side]["trace"] = found.get(run_of.get((name, row["case_id"])) or "", "")
    for row in data["held_out_cases"]:  # type: ignore[union-attr]
        row["trace"] = found.get(run_of.get((b, row["case_id"])) or "", "")
    return redact_obj(data)


@router.get("/evals/{name}", response_model=EvalOut, responses=_ERRORS)
def get_eval(name: str, request: Request) -> Any:
    _eval_dir(request, name)
    with session(request.app.state.engine) as s:
        ev = s.get(Eval, name)
        rows = s.exec(select(EvalCase).where(EvalCase.eval_name == name).order_by(EvalCase.case_id)).all()
    if ev is None:
        raise APIError(404, "not_found", f"Eval not found: {name} (run import-history)")
    found = _traces(request, [r.run_id for r in rows])
    cases = [{"case_id": r.case_id, "difficulty": r.difficulty, "category": r.category, "verdict": r.verdict,
              "steps": r.steps, "tokens": r.tokens, "seconds": r.seconds, "run_id": r.run_id, "note": r.note,
              "trace": found.get(r.run_id or "", "")}
             for r in rows]
    by_diff: dict[str, dict[str, int]] = {}
    categories: dict[str, int] = {}
    for r in rows:
        categories[r.category] = categories.get(r.category, 0) + 1
        if r.category in ("environment error", "provider error"):
            continue
        slot = by_diff.setdefault(r.difficulty or "unknown", {"resolved": 0, "scored": 0})
        slot["scored"] += 1
        slot["resolved"] += r.category == "resolved"
    return redact_obj({**_summary(ev), "cases": cases, "by_difficulty": by_diff, "categories": categories})
