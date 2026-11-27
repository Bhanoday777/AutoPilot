"""compare: baseline vs after, from fake results (no LLM, no Docker, no network)."""

from __future__ import annotations

from pathlib import Path
from autopilot.compare import compare_markdown, write_comparison
from autopilot.eval import (
    BREAKS_EXISTING, ENV_ERROR, NO_SOURCE, RESOLVED, STEP_LIMIT, CaseResult, EvalMeta, EvalResults, save_results,
)


def _r(case_id: str, category: str, difficulty: str = "easy", steps: int = 25, tokens: int = 80_000,
       providers: dict[str, int] | None = None) -> CaseResult:
    return CaseResult(case_id=case_id, repo=f"https://github.com/o/{case_id}.git", difficulty=difficulty,
                      category=category, verdict="verified" if category == RESOLVED else "rejected",
                      stop_reason="finished", checks=[], steps=steps, llm_calls=steps, prompt_tokens=tokens,
                      completion_tokens=0, seconds=600.0, providers=providers or {"groq": steps},
                      run_dir=f"runs/{case_id}", autopilot_commit="abc")


def _evals(before: list[CaseResult], after: list[CaseResult]) -> tuple[EvalResults, EvalResults]:
    meta_b = EvalMeta("baseline", "b907205", {"groq": "openai/gpt-oss-120b"}, 25, "2026-11-07", 60)
    meta_a = EvalMeta("day6", "c0ffee1", {"groq": "openai/gpt-oss-120b"}, 25, "2026-11-15", 60,
                      provider="groq", explore_limit=6)
    return (EvalResults(meta_b, {c.case_id: c for c in before}),
            EvalResults(meta_a, {c.case_id: c for c in after}))


BEFORE = [_r("a", RESOLVED, "medium", 13, 40_000), _r("b", NO_SOURCE), _r("c", BREAKS_EXISTING, "hard"),
          _r("d", STEP_LIMIT, providers={"groq": 14, "openrouter": 11})]
AFTER = [_r("a", NO_SOURCE, "medium"), _r("b", RESOLVED, steps=12, tokens=30_000), _r("c", RESOLVED, "hard", 15),
         _r("d", STEP_LIMIT), _r("h1", RESOLVED, "medium"), _r("h2", NO_SOURCE, "hard")]


def test_headline_original_vs_held_out() -> None:
    md = compare_markdown(*_evals(BEFORE, AFTER))
    assert "Original cases: **baseline 1/4 (25%) → day6 2/4 (50%)**" in md
    assert "Held-out: **1/2 (50%)**" in md


def test_per_case_changes_and_steps_tokens() -> None:
    md = compare_markdown(*_evals(BEFORE, AFTER))
    assert "| a | medium | resolved | no source change | ❌ regressed | 13 → 25 | 40,000 → 80,000 |" in md
    assert "| b | easy | no source change | resolved | ✅ newly resolved | 25 → 12 | 80,000 → 30,000 |" in md
    assert "| d | easy | step limit | step limit | = still unresolved |" in md
    held = md.split("## Held-out cases", 1)[1]
    assert "| h1 | medium | resolved |" in held and "| a |" not in held


def test_category_breakdown_before_and_after() -> None:
    md = compare_markdown(*_evals(BEFORE, AFTER))
    section = md.split("## Failure categories", 1)[1]
    assert "| resolved | 1 | 2 |" in section and "| no source change | 1 | 1 |" in section
    assert "| fix breaks existing tests | 1 | 0 |" in section


def test_honest_notes_noise_and_mixed_providers() -> None:
    md = compare_markdown(*_evals(BEFORE, AFTER))
    assert "noise" in md.lower() and "25 points" in md  # one case out of 4 = 25 percentage points
    assert "d: baseline used groq + openrouter" in md


def test_excluded_and_missing_cases_are_shown_not_scored() -> None:
    after = [_r("a", RESOLVED, "medium"), _r("b", ENV_ERROR)]
    md = compare_markdown(*_evals(BEFORE, after))
    assert "Original cases: **baseline 1/4 (25%) → day6 1/1 (100%)**" in md
    assert "| b | easy | no source change | environment error | – excluded |" in md
    assert "| c | hard | fix breaks existing tests | – | not run yet |" in md
    assert "not run yet: 2" in md and "excluded: 1" in md


def test_write_comparison_reads_two_eval_dirs(tmp_path: Path) -> None:
    before, after = _evals(BEFORE, AFTER)
    save_results(tmp_path / "baseline", before)
    save_results(tmp_path / "day6", after)
    out = write_comparison(tmp_path / "baseline", tmp_path / "day6", tmp_path / "comparison.md")
    assert out.read_text(encoding="utf-8").startswith("# Baseline vs day6")
