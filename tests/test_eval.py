"""Eval harness tests: fake case results, no LLM, no Docker, no network."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pytest

from autopilot.cases import BugCase
from autopilot.eval import (
    BREAKS_EXISTING, ENV_ERROR, FAILS_HIDDEN, NO_REPRO, NO_SOURCE, OTHER_REJECTION, PROVIDER_ERROR, RESOLVED,
    STEP_LIMIT, CaseResult, EvalMeta, categorize, is_quota_exhausted, load_results, render_summary, run_eval,
)

QUOTA = ("All free providers failed:\n"
         "  - groq (openai/gpt-oss-120b) attempt 1: RateLimitError: Error code: 429 - tokens per day (TPD)\n"
         "  - openrouter (x:free) attempt 1: RateLimitError: Error code: 429 - free-models-per-day")
NOT_QUOTA = ("All free providers failed:\n  - gemini (g) attempt 1: NotFoundError: Error code: 404\n"
             "  - groq (o) attempt 1: RateLimitError: Error code: 429 - tokens per day")


def _checks(**status: str) -> list[dict[str, str]]:
    names = {"before": "Repro fails before fix", "after": "Repro passes after fix", "suite": "Full test suite",
             "source": "Source diff non-empty", "hidden": "Hidden upstream tests",
             "untouched": "Existing tests untouched"}
    return [{"name": names[k], "status": v, "reason": ""} for k, v in status.items()]


# ---- failure categories -----------------------------------------------------------

@pytest.mark.parametrize("stop, verdict, checks, error, expected", [
    ("finished", "verified", _checks(before="pass", after="pass", suite="pass", hidden="pass"), None, RESOLVED),
    ("step_limit", "rejected", _checks(source="fail", suite="fail", hidden="fail"), None, NO_SOURCE),
    ("finished", "unverified", _checks(before="fail", after="skip", source="pass", suite="pass"), None, NO_REPRO),
    ("step_limit", "rejected", _checks(before="pass", after="pass", source="pass", suite="fail", hidden="fail"),
     None, BREAKS_EXISTING),
    ("finished", "rejected", _checks(before="pass", after="pass", source="pass", suite="pass", hidden="fail"),
     None, FAILS_HIDDEN),
    ("step_limit", "rejected", _checks(before="pass", after="fail", source="pass", suite="fail", hidden="fail"),
     None, STEP_LIMIT),
    ("finished", "rejected", _checks(before="pass", after="pass", source="pass", suite="pass", hidden="pass",
                                     untouched="fail"), None, OTHER_REJECTION),
    ("error", "rejected", _checks(source="fail"), QUOTA, PROVIDER_ERROR),
    ("error", None, [], "clone failed: could not resolve host", ENV_ERROR),
])
def test_categorize(stop: str, verdict: str | None, checks: list[dict[str, str]], error: str | None,
                    expected: str) -> None:
    env = error if expected == ENV_ERROR else None
    assert categorize(stop, verdict, checks, summary=error or "", env_error=env) == expected


def test_quota_exhausted_only_when_every_provider_is_rate_limited() -> None:
    assert is_quota_exhausted(QUOTA)
    assert not is_quota_exhausted(NOT_QUOTA)
    assert not is_quota_exhausted("Step limit (25) reached without calling finish.")


# ---- the run loop: resume, quota stop, saving -----------------------------------------------

def _case(case_id: str, difficulty: str = "easy") -> BugCase:
    return BugCase(case_id=case_id, repo=f"https://github.com/o/{case_id}.git", base_commit="a" * 40,
                   issue_title="t", issue_body="b", fix_commit="b" * 40, hidden_tests=("tests/test_x.py",),
                   difficulty=difficulty)


def _result(case: BugCase, category: str = RESOLVED, **kw: Any) -> CaseResult:
    base: dict[str, Any] = dict(
        case_id=case.case_id, repo=case.repo, difficulty=case.difficulty or "", category=category,
        verdict="verified" if category == RESOLVED else "rejected", stop_reason="finished", checks=[],
        steps=10, llm_calls=10, prompt_tokens=40_000, completion_tokens=1_000, seconds=300.0,
        providers={"groq": 10}, run_dir=f"runs/{case.case_id}", autopilot_commit="abc1234", error=None)
    base.update(kw)
    return CaseResult(**base)


META = EvalMeta(name="baseline", autopilot_commit="abc1234", models={"groq": "openai/gpt-oss-120b"},
                max_steps=25, date="2026-11-08", pause_seconds=0)


def test_run_eval_saves_after_every_case_and_resumes(tmp_path: Path) -> None:
    cases = [_case("a"), _case("b"), _case("c")]
    ran: list[str] = []

    def runner(case: BugCase) -> CaseResult:
        ran.append(case.case_id)
        if case.case_id == "b":
            raise KeyboardInterrupt  # simulated crash in the middle of the eval
        return _result(case)

    with pytest.raises(KeyboardInterrupt):
        run_eval(cases, tmp_path, META, runner, sleep=lambda s: None, log=lambda m: None)
    saved = load_results(tmp_path)
    assert list(saved.cases) == ["a"]  # case a was saved before the crash

    ran.clear()
    run_eval(cases, tmp_path, META, lambda c: ran.append(c.case_id) or _result(c),
             sleep=lambda s: None, log=lambda m: None)
    assert ran == ["b", "c"]  # a was skipped
    assert list(load_results(tmp_path).cases) == ["a", "b", "c"]


def test_quota_exhaustion_stops_cleanly_and_case_is_retried_on_resume(tmp_path: Path) -> None:
    cases = [_case("a"), _case("b"), _case("c")]
    logs: list[str] = []

    def runner(case: BugCase) -> CaseResult:
        if case.case_id == "b":
            return _result(case, PROVIDER_ERROR, stop_reason="error", error=QUOTA)
        return _result(case)

    results = run_eval(cases, tmp_path, META, runner, sleep=lambda s: None, log=logs.append)
    assert results.stopped_for_quota
    assert list(load_results(tmp_path).cases) == ["a", "b"]  # c never started
    assert any("--name baseline" in m and "resume" in m.lower() for m in logs)
    assert not any("--provider" in m for m in logs)  # META is not pinned

    ran: list[str] = []
    run_eval(cases, tmp_path, META, lambda c: ran.append(c.case_id) or _result(c),
             sleep=lambda s: None, log=lambda m: None)
    assert ran == ["b", "c"]  # the quota-stopped case is retried
    assert load_results(tmp_path).cases["b"].category == RESOLVED


def test_resume_hint_keeps_the_provider_pin(tmp_path: Path) -> None:
    """Day 6: the hint said `eval --name day6`, which would have resumed WITH provider fallback."""
    logs: list[str] = []
    pinned = EvalMeta(**{**META.__dict__, "name": "day6", "provider": "groq"})
    run_eval([_case("a")], tmp_path, pinned,
             lambda c: _result(c, PROVIDER_ERROR, stop_reason="error", error=QUOTA),
             sleep=lambda s: None, log=logs.append)
    assert any("eval --name day6 --provider groq" in m for m in logs)


def test_any_all_providers_failed_case_stops_the_eval(tmp_path: Path) -> None:
    """Baseline day 1: groq + openrouter were out of quota, gemini answered 400 (not a quota error).
    Every later case would fail the same way, so the eval must stop rather than burn through them."""
    cases = [_case("a"), _case("b")]
    ran: list[str] = []

    def runner(case: BugCase) -> CaseResult:
        ran.append(case.case_id)
        return _result(case, PROVIDER_ERROR, stop_reason="error", error=NOT_QUOTA)

    results = run_eval(cases, tmp_path, META, runner, sleep=lambda s: None, log=lambda m: None)
    assert ran == ["a"] and results.stopped_for_quota


def test_pause_between_cases_but_not_after_the_last(tmp_path: Path) -> None:
    pauses: list[float] = []
    meta = EvalMeta(**{**META.__dict__, "pause_seconds": 60})
    run_eval([_case("a"), _case("b")], tmp_path, meta, _result, sleep=pauses.append, log=lambda m: None)
    assert pauses == [60]


def test_outputs_json_and_csv(tmp_path: Path) -> None:
    run_eval([_case("a"), _case("b", "hard")], tmp_path, META,
             lambda c: _result(c) if c.case_id == "a" else _result(c, NO_SOURCE), sleep=lambda s: None,
             log=lambda m: None)
    data = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert data["meta"]["autopilot_commit"] == "abc1234" and data["meta"]["models"]["groq"]
    rows = list(csv.DictReader((tmp_path / "results.csv").open(encoding="utf-8")))
    assert [r["case_id"] for r in rows] == ["a", "b"] and rows[1]["category"] == NO_SOURCE
    assert (tmp_path / "summary.md").is_file()


# ---- summary.md --------------------------------------------------------------------------------

def test_summary_headline_excludes_env_and_provider_errors() -> None:
    cases = [_case("a", "easy"), _case("b", "easy"), _case("c", "hard"), _case("d", "medium"), _case("e", "hard")]
    results = {c.case_id: r for c, r in zip(cases, [
        _result(cases[0]), _result(cases[1], BREAKS_EXISTING, steps=25, prompt_tokens=90_000),
        _result(cases[2], NO_SOURCE), _result(cases[3], ENV_ERROR, verdict=None, error="install failed"),
        _result(cases[4], PROVIDER_ERROR, stop_reason="error", error=NOT_QUOTA)])}
    md = render_summary(META, results)
    assert "Resolved 1/3 (33%)" in md
    assert "2 excluded" in md and "environment error: 1" in md and "provider error: 1" in md
    assert "| a | o/a | easy | verified | resolved | 10 | 41,000 | 5m 00s |" in md
    for heading in ("Totals and averages", "Failure categories", "Resolved rate by difficulty"):
        assert heading in md
    assert "| easy | 1/2 (50%) |" in md and "| hard | 0/1 (0%) |" in md  # excluded cases left out
    assert "abc1234" in md and "openai/gpt-oss-120b" in md and "25" in md


def test_summary_handles_no_results() -> None:
    assert "Resolved 0/0" in render_summary(META, {})


def test_case_notes_are_listed_in_the_summary_and_old_results_still_load(tmp_path: Path) -> None:
    case = _case("a")
    noted = _result(case, NO_SOURCE, note="category corrected: LICENSE came from the install, not the agent")
    md = render_summary(META, {"a": noted})
    assert "## Notes" in md and "- **a:** category corrected" in md
    assert "## Notes" not in render_summary(META, {"a": _result(case)})
    run_eval([case], tmp_path, META, lambda c: noted, sleep=lambda s: None, log=lambda m: None)
    data = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    del data["cases"][0]["note"]  # a results.json written before the field existed
    (tmp_path / "results.json").write_text(json.dumps(data), encoding="utf-8")
    assert load_results(tmp_path).cases["a"].note is None


def test_provider_account_ids_are_redacted_from_saved_errors(tmp_path: Path) -> None:
    """Day 6: a Groq 429 message stored the account's organisation id in results.json."""
    err = "429 - Rate limit reached for model `x` in organization `org_01k0w3jhxfed2bsb229nd7wx9j` service tier"
    run_eval([_case("a")], tmp_path, META, lambda c: _result(c, error=err), sleep=lambda s: None,
             log=lambda m: None)
    saved = (tmp_path / "results.json").read_text(encoding="utf-8")
    assert "org_01k0w3" not in saved and "org_***" in saved


def test_run_dirs_are_stored_relative_to_the_project() -> None:
    """Results get committed; an absolute path would publish the user's home directory."""
    from autopilot.config import PROJECT_ROOT
    from autopilot.eval import relative_run_dir

    assert relative_run_dir(PROJECT_ROOT / "runs" / "20261110-205000") == "runs/20261110-205000"
    assert relative_run_dir(Path("/somewhere/else/runs/x")) == "/somewhere/else/runs/x"  # outside: unchanged
