"""Day 11: best-of-N in the eval harness (stop at the first verified fix; costs are summed)."""

from __future__ import annotations

from typing import Any

from autopilot.eval import PROVIDER_ERROR, CaseResult, best_of


def _res(verdict: str | None, passed: int, category: str = "no source change", tokens: int = 100) -> CaseResult:
    checks = [{"name": f"c{i}", "status": "pass" if i < passed else "fail", "reason": ""} for i in range(9)]
    return CaseResult(case_id="c", repo="r", difficulty="easy", category=category, verdict=verdict,
                      stop_reason="finished", checks=checks, steps=5, llm_calls=5, prompt_tokens=tokens,
                      completion_tokens=10, seconds=60.0, providers={"groq": 5}, run_dir="runs/x",
                      autopilot_commit="abc")


def _script(*results: CaseResult) -> tuple[Any, list[int]]:
    calls: list[int] = []

    def runner(case: Any) -> CaseResult:
        calls.append(len(calls) + 1)
        return results[len(calls) - 1]

    return runner, calls


def test_one_attempt_is_plain_pass_at_1() -> None:
    runner, _ = _script(_res("rejected", 5))
    assert best_of(runner, 1) is runner


def test_stops_at_the_first_verified_and_sums_the_cost() -> None:
    runner, calls = _script(_res("rejected", 7), _res("verified", 9, category="resolved"), _res("verified", 9))
    out = best_of(runner, 3)(None)  # type: ignore[arg-type]
    assert calls == [1, 2] and out.verdict == "verified"
    assert (out.prompt_tokens, out.llm_calls, out.seconds) == (200, 10, 120.0)
    assert out.note == "attempt 2 of 2 kept"


def test_keeps_the_try_with_the_most_passing_checks() -> None:
    runner, calls = _script(_res("rejected", 4), _res("rejected", 8), _res("rejected", 6))
    out = best_of(runner, 3)(None)  # type: ignore[arg-type]
    assert calls == [1, 2, 3] and out.note == "attempt 2 of 3 kept" and out.prompt_tokens == 300


def test_a_provider_error_is_not_retried() -> None:
    runner, calls = _script(_res(None, 0, category=PROVIDER_ERROR), _res("verified", 9))
    best_of(runner, 3)(None)  # type: ignore[arg-type]
    assert calls == [1]
