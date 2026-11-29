"""Compare two evals (e.g. baseline vs day6) and write a markdown report.

Cases in both evals are the "original" cases; cases only in the newer eval are "held-out"
cases (added later and never used while tuning), reported separately.
"""

from __future__ import annotations

from pathlib import Path

from autopilot.eval import CATEGORIES, EXCLUDED, RESOLVED, CaseResult, EvalMeta, EvalResults, load_results


def _rate(rows: list[CaseResult]) -> tuple[int, int]:
    """(resolved, scored) over rows that aren't excluded."""
    scored = [r for r in rows if r.category not in EXCLUDED]
    return sum(r.category == RESOLVED for r in scored), len(scored)


def _fmt(won: int, total: int) -> str:
    return f"{won}/{total} ({round(100 * won / total) if total else 0}%)"


def _change(before: CaseResult, after: CaseResult | None) -> str:
    if after is None:
        return "not run yet"
    if after.category in EXCLUDED:
        return "– excluded"
    was, now = before.category == RESOLVED, after.category == RESOLVED
    if now and not was:
        return "✅ newly resolved"
    if was and not now:
        return "❌ regressed"
    return "= still resolved" if now else "= still unresolved"


def _settings(meta: EvalMeta) -> str:
    models = ", ".join(f"{k}: `{v}`" for k, v in meta.models.items())
    pin = f"pinned to {meta.provider} (no fallback)" if meta.provider else "provider fallback allowed"
    explore = f"explore limit {meta.explore_limit}" if meta.explore_limit else "no explore limit"
    return f"`{meta.autopilot_commit}` · {meta.date} · {models} · {pin} · step limit {meta.max_steps} · {explore}"


def compare_markdown(before: EvalResults, after: EvalResults) -> str:
    """The comparison report as markdown."""
    a_name, b_name = before.meta.name, after.meta.name
    original = list(before.cases)
    held_out = [cid for cid in after.cases if cid not in before.cases]
    after_original = [after.cases[c] for c in original if c in after.cases]
    won_b, n_b = _rate(list(before.cases.values()))
    won_a, n_a = _rate(after_original)
    won_h, n_h = _rate([after.cases[c] for c in held_out])
    missing = [c for c in original if c not in after.cases]
    excluded = [r for r in after_original if r.category in EXCLUDED]
    per_case_pts = round(100 / n_b) if n_b else 0

    lines = [
        f"# Baseline vs {b_name}", "",
        f"Original cases: **{a_name} {_fmt(won_b, n_b)} → {b_name} {_fmt(won_a, n_a)}**",
        f"Held-out: **{_fmt(won_h, n_h)}**" if held_out else "Held-out: none",
        "",
        f"- {a_name}: {_settings(before.meta)}",
        f"- {b_name}: {_settings(after.meta)}",
    ]
    if missing or excluded:
        lines.append(f"- {b_name} not run yet: {len(missing)} · excluded: {len(excluded)} "
                     "(environment / provider errors are shown but not scored)")
    lines += ["", "## Original cases", "",
              f"| case | difficulty | {a_name} | {b_name} | change | steps | tokens |",
              "|---|---|---|---|---|---|---|"]
    for cid in original:
        b, a = before.cases[cid], after.cases.get(cid)
        if a is None:
            lines.append(f"| {cid} | {b.difficulty or '-'} | {b.category} | – | not run yet | {b.steps} | {b.tokens:,} |")
            continue
        lines.append(f"| {cid} | {b.difficulty or '-'} | {b.category} | {a.category} | {_change(b, a)} | "
                     f"{b.steps} → {a.steps} | {b.tokens:,} → {a.tokens:,} |")

    if held_out:
        lines += ["", "## Held-out cases", "",
                  "Added before any Day 6 change and never used while tuning; run only in the final eval.", "",
                  "| case | difficulty | result | verdict | steps | tokens |", "|---|---|---|---|---|---|"]
        for cid in held_out:
            r = after.cases[cid]
            lines.append(f"| {cid} | {r.difficulty or '-'} | {r.category} | {r.verdict or '-'} | "
                         f"{r.steps} | {r.tokens:,} |")

    lines += ["", "## Failure categories (original cases)", "", f"| category | {a_name} | {b_name} |", "|---|---|---|"]
    for cat in CATEGORIES:
        nb = sum(r.category == cat for r in before.cases.values())
        na = sum(r.category == cat for r in after_original)
        if nb or na:
            lines.append(f"| {cat} | {nb} | {na} |")

    mixed = [f"{cid}: {a_name} used {' + '.join(r.providers)}" for cid, r in before.cases.items()
             if len(r.providers) > 1]
    lines += ["", "## Notes", "",
              f"- **Small sample.** With {n_b} original cases, one case is {per_case_pts} points of resolve rate, "
              "and each case ran once (pass@1). Changes of one or two cases may be noise; read the per-case "
              "table and the trajectories, not just the headline."]
    if mixed:
        lines.append("- **Mixed providers in the baseline** (its daily quota ran out mid-case, so these were "
                     "finished by another model): " + "; ".join(mixed) + ".")
    return "\n".join(lines) + "\n"


_CHANGE_CODES = {"✅ newly resolved": "newly_resolved", "❌ regressed": "regressed",
                 "= still resolved": "still_resolved", "= still unresolved": "still_unresolved",
                 "– excluded": "excluded", "not run yet": "not_run"}


def _row(r: CaseResult) -> dict[str, object]:
    return {"category": r.category, "verdict": r.verdict, "steps": r.steps, "tokens": r.tokens,
            "seconds": r.seconds, "difficulty": r.difficulty}


def compare_data(before: EvalResults, after: EvalResults) -> dict[str, object]:
    """The same comparison as compare_markdown, as plain data (for the API)."""
    original = list(before.cases)
    held_out = [cid for cid in after.cases if cid not in before.cases]
    won_b, n_b = _rate(list(before.cases.values()))
    won_a, n_a = _rate([after.cases[c] for c in original if c in after.cases])
    won_h, n_h = _rate([after.cases[c] for c in held_out])
    cases = [{"case_id": cid, "difficulty": before.cases[cid].difficulty,
              "change": _CHANGE_CODES[_change(before.cases[cid], after.cases.get(cid))],
              "a": _row(before.cases[cid]), "b": _row(after.cases[cid]) if cid in after.cases else None}
             for cid in original]
    categories = [{"category": cat, "a": sum(r.category == cat for r in before.cases.values()),
                   "b": sum(after.cases[c].category == cat for c in original if c in after.cases)}
                  for cat in CATEGORIES]
    notes = [f"Small sample: with {n_b} original cases, one case is {round(100 / n_b) if n_b else 0} points of "
             "resolve rate, and each case ran once (pass@1); changes of one or two cases may be noise."]
    mixed = [cid for cid, r in before.cases.items() if len(r.providers) > 1]
    if mixed:
        notes.append(f"Mixed providers in {before.meta.name} (a fallback model finished these): {', '.join(mixed)}.")
    return {"a": before.meta.name, "b": after.meta.name,
            "original": {"a_resolved": won_b, "a_scored": n_b, "b_resolved": won_a, "b_scored": n_a},
            "held_out": {"resolved": won_h, "scored": n_h}, "cases": cases,
            "held_out_cases": [{"case_id": cid, **_row(after.cases[cid])} for cid in held_out],
            "categories": [c for c in categories if c["a"] or c["b"]], "notes": notes}


def write_comparison(before_dir: Path, after_dir: Path, out: Path) -> Path:
    """Load two eval folders and write the comparison markdown."""
    out.write_text(compare_markdown(load_results(before_dir), load_results(after_dir)), encoding="utf-8")
    return out
