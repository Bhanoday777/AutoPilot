"""Eval harness: run every bug case once (pass@1) through agent + verifier, and report the results."""

from __future__ import annotations

import csv
import json
import re
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from autopilot.agent import DEFAULT_EXPLORE_LIMIT, Agent, StepEvent
from autopilot.cases import BugCase, checkout_case, load_case, prepare_case
from autopilot.config import PROJECT_ROOT, ProviderConfig
from autopilot.llm import LLM
from autopilot.sandbox import Sandbox, SandboxError
from autopilot.trajectory import Trajectory
from autopilot.verifier import DEFAULT_MAX_DIFF_LINES, verify

RESOLVED = "resolved"
BREAKS_EXISTING = "fix breaks existing tests"
FAILS_HIDDEN = "fix fails hidden tests"
NO_SOURCE = "no source change"
NO_REPRO = "couldn't reproduce"
STEP_LIMIT = "step limit"
OTHER_REJECTION = "rejected by verifier (other)"
PROVIDER_ERROR = "provider error"
ENV_ERROR = "environment error"
CATEGORIES = (RESOLVED, BREAKS_EXISTING, FAILS_HIDDEN, NO_SOURCE, NO_REPRO, STEP_LIMIT, OTHER_REJECTION,
              PROVIDER_ERROR, ENV_ERROR)
EXCLUDED = (ENV_ERROR, PROVIDER_ERROR)  # not the agent's fault: shown, but not scored
DIFFICULTIES = ("easy", "medium", "hard")
PROVIDERS_FAILED = "All free providers failed"
CSV_FIELDS = ("case_id", "repo", "difficulty", "verdict", "category", "stop_reason", "steps", "llm_calls",
              "prompt_tokens", "completion_tokens", "seconds", "providers", "run_dir", "autopilot_commit", "error")


@dataclass
class CaseResult:
    """One case's outcome in an eval."""

    case_id: str
    repo: str
    difficulty: str
    category: str
    verdict: str | None
    stop_reason: str
    checks: list[dict[str, str]]
    steps: int
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int
    seconds: float
    providers: dict[str, int]
    run_dir: str
    autopilot_commit: str
    error: str | None = None
    note: str | None = None
    gave_up: bool = False  # a human correction or remark, shown in summary.md

    @property
    def tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@dataclass
class EvalMeta:
    """What is needed to reproduce an eval."""

    name: str
    autopilot_commit: str
    models: dict[str, str]
    max_steps: int
    date: str
    pause_seconds: float
    provider: str | None = None  # pinned provider (no fallback), if any
    explore_limit: int | None = None  # None: run before the exploration limit existed
    attempts: int = 1  # independent tries per case; the verifier picks (Day 11). 1 = pass@1


def best_of(runner: Callable[[BugCase], CaseResult], attempts: int) -> Callable[[BugCase], CaseResult]:
    """Wrap a case runner to try up to `attempts` times, stopping at the first verified fix.

    The result kept is the verified one, else the one passing the most checks; its tokens, calls and
    time are the sum over every try, so cost comparisons stay honest.
    """
    if attempts <= 1:
        return runner

    def run(case: BugCase) -> CaseResult:
        tries: list[CaseResult] = []
        for _ in range(attempts):
            res = runner(case)
            tries.append(res)
            if res.verdict == "verified" or res.category == PROVIDER_ERROR:
                break
        passed = [sum(1 for c in r.checks if c.get("status") == "pass") for r in tries]
        best_i = max(range(len(tries)), key=lambda i: (tries[i].verdict == "verified", passed[i], -i))
        best = tries[best_i]
        best.prompt_tokens = sum(r.prompt_tokens for r in tries)
        best.completion_tokens = sum(r.completion_tokens for r in tries)
        best.llm_calls = sum(r.llm_calls for r in tries)
        best.seconds = round(sum(r.seconds for r in tries), 1)
        tag = f"attempt {best_i + 1} of {len(tries)} kept"
        best.note = f"{best.note}; {tag}" if best.note else tag
        return best

    return run


@dataclass
class EvalResults:
    """All results of one named eval so far."""

    meta: EvalMeta
    cases: dict[str, CaseResult] = field(default_factory=dict)
    stopped_for_quota: bool = False


# ---- categorisation -------------------------------------------------------------------

def is_quota_exhausted(text: str | None) -> bool:
    """True when every provider failed with a rate-limit / quota error."""
    if not text or not text.startswith(PROVIDERS_FAILED):
        return False
    lines = [ln for ln in text.splitlines() if ln.strip().startswith("- ")]
    return bool(lines) and all("RateLimitError" in ln or " 429" in ln for ln in lines)


def categorize(stop_reason: str, verdict: str | None, checks: list[dict[str, str]], summary: str = "",
               env_error: str | None = None) -> str:
    """Failure category from the stop reason and the verifier checks (no LLM needed)."""
    if env_error:
        return ENV_ERROR
    if verdict == "verified":
        return RESOLVED
    if stop_reason == "error" and summary.startswith(PROVIDERS_FAILED):
        return PROVIDER_ERROR
    status = {c["name"]: c["status"] for c in checks}
    if status.get("Source diff non-empty") == "fail":
        return NO_SOURCE
    if status.get("Repro fails before fix") == "fail":
        return NO_REPRO
    if status.get("Full test suite") == "fail" and status.get("Repro passes after fix") == "pass":
        return BREAKS_EXISTING
    if status.get("Hidden upstream tests") == "fail" and status.get("Repro passes after fix") == "pass":
        return FAILS_HIDDEN
    if stop_reason == "step_limit":
        return STEP_LIMIT
    return OTHER_REJECTION


# ---- running one case --------------------------------------------------------------------

def git_commit(root: Path = PROJECT_ROOT) -> str:
    """Short HEAD hash of Autopilot itself, with '-dirty' if there are uncommitted changes."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True).stdout.strip()
    sha = git("rev-parse", "--short", "HEAD") or "unknown"
    return sha + ("-dirty" if git("status", "--porcelain", "--untracked-files=no") else "")


def relative_run_dir(path: Path) -> str:
    """runs/<id> relative to the project (results are committed; no home-directory paths)."""
    try:
        return Path(path).resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return Path(path).as_posix()


def _env_result(case: BugCase, traj: Trajectory, commit: str, error: str) -> CaseResult:
    return CaseResult(case.case_id, case.repo, case.difficulty or "", ENV_ERROR, None, "error", [], 0, 0, 0, 0,
                      0.0, {}, relative_run_dir(traj.dir), commit, error[-500:])


def run_case(case: BugCase, providers: list[ProviderConfig], max_steps: int, commit: str,
             max_diff_lines: int = DEFAULT_MAX_DIFF_LINES,
             on_event: Callable[[StepEvent], None] | None = None,
             explore_limit: int = DEFAULT_EXPLORE_LIMIT) -> CaseResult:
    """Full pipeline for one case: checkout, baseline suite, agent, verifier with hidden tests."""
    traj = Trajectory(meta={"issue": f"case {case.case_id}", "title": case.issue_title, "case_id": case.case_id, "source": case.repo,
                            "ref": case.base_commit, "max_steps": max_steps,
                            "providers": [f"{p.name}:{p.model}" for p in providers]})
    try:
        with Sandbox(test_cmd=case.test_cmd) as sb:
            res, hidden = checkout_case(sb, case)
            if not res.ok:
                return _env_result(case, traj, commit, f"checkout failed: {res.output}")
            setup = prepare_case(sb, case)
            if not setup.ok:
                return _env_result(case, traj, commit, f"setup_cmd failed: {setup.output}")
            baseline = sb.run_tests()
            if not baseline.ok:  # the agent can't be judged against a suite that's already broken
                return _env_result(case, traj, commit, f"test suite fails before the agent starts: {baseline.output}")
            agent = Agent(LLM(providers), max_steps=max_steps, trajectory=traj, on_event=on_event,
                          explore_limit=explore_limit)
            result = agent.run(case.issue_text, sb)
            report = verify(sb, hidden=hidden or None, max_diff_lines=max_diff_lines)
    except SandboxError as exc:
        return _env_result(case, traj, commit, f"sandbox error: {exc}")

    checks = report.as_dict()["checks"]
    traj.save_result({**result.as_dict(), "verdict": report.verdict, "verification": report.as_dict(),
                      "case_id": case.case_id, "base_sha": case.base_commit}, result.diff)
    (traj.dir / "verification.json").write_text(json.dumps(report.as_dict(), indent=2), encoding="utf-8")
    usage = result.usage
    category = categorize(result.status, report.verdict, checks, result.summary)
    return CaseResult(
        case_id=case.case_id, repo=case.repo, difficulty=case.difficulty or "", category=category,
        verdict=report.verdict, stop_reason=result.status, checks=checks, steps=result.steps,
        llm_calls=usage.get("calls", 0), prompt_tokens=usage.get("prompt_tokens", 0),
        completion_tokens=usage.get("completion_tokens", 0), seconds=result.seconds,
        providers=dict(usage.get("calls_per_provider", {})), run_dir=relative_run_dir(traj.dir),
        autopilot_commit=commit,
        error=result.summary if result.status == "error" else None, gave_up=result.gave_up,
    )


# ---- the eval loop -------------------------------------------------------------------------

def load_cases(root: str | Path, only: Iterable[str] | None = None) -> list[BugCase]:
    """Every cases/<id>/case.json, sorted by id (optionally only some ids)."""
    wanted = set(only or ())
    cases = [load_case(p) for p in sorted(Path(root).glob("*/case.json"))]
    if wanted:
        unknown = wanted - {c.case_id for c in cases}
        if unknown:
            raise ValueError(f"Unknown case id(s): {', '.join(sorted(unknown))}")
        cases = [c for c in cases if c.case_id in wanted]
    return cases


def load_results(out_dir: Path) -> EvalResults:
    """Results saved by an earlier (possibly interrupted) run of the same eval."""
    data = json.loads((out_dir / "results.json").read_text(encoding="utf-8"))
    cases = {c["case_id"]: CaseResult(**c) for c in data["cases"]}
    return EvalResults(EvalMeta(**data["meta"]), cases, bool(data.get("stopped_for_quota")))


_ACCOUNT_ID_RE = re.compile(r"\borg_[A-Za-z0-9]+")  # provider account ids inside error messages


def _redact(text: str | None) -> str | None:
    """Results get committed: keep provider account ids out of them."""
    return _ACCOUNT_ID_RE.sub("org_***", text) if text else text


def save_results(out_dir: Path, results: EvalResults) -> None:
    """Write results.json, results.csv and summary.md (called after every case)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for case in results.cases.values():
        case.error = _redact(case.error)
    data = {"meta": asdict(results.meta), "stopped_for_quota": results.stopped_for_quota,
            "cases": [asdict(c) for c in results.cases.values()]}
    tmp = out_dir / "results.json.tmp"
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(out_dir / "results.json")  # atomic: a crash never leaves half a file
    with (out_dir / "results.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for c in results.cases.values():
            row = {k: getattr(c, k) for k in CSV_FIELDS}
            row["providers"] = json.dumps(c.providers)
            row["error"] = (c.error or "").splitlines()[0] if c.error else ""
            writer.writerow(row)
    (out_dir / "summary.md").write_text(render_summary(results.meta, results.cases), encoding="utf-8")


def run_eval(cases: list[BugCase], out_dir: Path, meta: EvalMeta, runner: Callable[[BugCase], CaseResult],
             sleep: Callable[[float], None] = time.sleep, log: Callable[[str], None] = print) -> EvalResults:
    """Run each unfinished case once, saving after every case. Resumable; stops cleanly on quota exhaustion."""
    results = load_results(out_dir) if (out_dir / "results.json").is_file() else EvalResults(meta)
    results.stopped_for_quota = False
    done = {cid for cid, r in results.cases.items() if r.category != PROVIDER_ERROR}
    todo = [c for c in cases if c.case_id not in done]
    skipped = len(cases) - len(todo)
    if skipped:
        log(f"Resuming '{meta.name}': {skipped} case(s) already done, {len(todo)} to run.")
    for i, case in enumerate(todo):
        if i:
            log(f"Pausing {meta.pause_seconds:.0f}s between cases (free-tier quota)…")
            sleep(meta.pause_seconds)
        log(f"[{i + 1}/{len(todo)}] {case.case_id} ({case.difficulty or '?'})")
        result = runner(case)
        results.cases[case.case_id] = result
        order = [c.case_id for c in cases]
        results.cases = dict(sorted(results.cases.items(),
                                    key=lambda kv: order.index(kv[0]) if kv[0] in order else len(order)))
        save_results(out_dir, results)
        log(f"    -> {result.category} ({result.verdict or 'no verdict'}, {result.steps} steps)")
        if result.category == PROVIDER_ERROR:
            # Every provider failed; the next case would too. Stop, and retry this case on resume.
            results.stopped_for_quota = True
            save_results(out_dir, results)
            why = "report their daily quota exhausted" if is_quota_exhausted(result.error) else "failed"
            log(f"All providers {why}. Results so far are saved in {out_dir}.\n"
                f"Resume later with the same name: python -m autopilot.cli eval --name {meta.name}"
                + (f" --provider {meta.provider}" if meta.provider else ""))
            break
    return results


# ---- summary.md -------------------------------------------------------------------------------

def _pct(n: int, d: int) -> str:
    return f"{round(100 * n / d) if d else 0}%"


def _time(seconds: float) -> str:
    m, s = divmod(int(round(seconds)), 60)
    return f"{m}m {s:02d}s"


def _repo(url: str) -> str:
    return url.removesuffix(".git").split("github.com/")[-1]


def _totals_row(label: str, rows: list[CaseResult]) -> str:
    n = len(rows)
    steps, tokens, secs = sum(r.steps for r in rows), sum(r.tokens for r in rows), sum(r.seconds for r in rows)
    if not n:
        return f"| {label} | 0 | - | - | - | - | - | - |"
    return (f"| {label} | {n} | {steps} | {tokens:,} | {_time(secs)} | {steps / n:.1f} | "
            f"{round(tokens / n):,} | {_time(secs / n)} |")


def render_summary(meta: EvalMeta, cases: dict[str, CaseResult]) -> str:
    """Markdown report: headline, per-case table, totals, failure categories, rate by difficulty."""
    rows = list(cases.values())
    excluded = [r for r in rows if r.category in EXCLUDED]
    scored = [r for r in rows if r.category not in EXCLUDED]
    resolved = [r for r in scored if r.category == RESOLVED]
    ex_detail = ", ".join(f"{cat}: {sum(r.category == cat for r in excluded)}" for cat in EXCLUDED
                          if any(r.category == cat for r in excluded))
    models = ", ".join(f"{k}: `{v}`" for k, v in meta.models.items())
    lines = [
        f"# Eval: {meta.name}", "",
        f"**Resolved {len(resolved)}/{len(scored)} ({_pct(len(resolved), len(scored))})** · "
        f"{len(excluded)} excluded" + (f" ({ex_detail})" if ex_detail else "") + " · pass@1", "",
        f"Autopilot `{meta.autopilot_commit}` · {meta.date} · step limit {meta.max_steps} · models: {models}"
        + (f" · pinned provider: {meta.provider} (no fallback)" if meta.provider else "")
        + (f" · explore limit {meta.explore_limit}" if meta.explore_limit else ""), "",
        "## Cases", "",
        "| case | repo | difficulty | verdict | failure category | steps | tokens | time |",
        "|---|---|---|---|---|---|---|---|",
    ]
    lines += [f"| {r.case_id} | {_repo(r.repo)} | {r.difficulty or '-'} | {r.verdict or '-'} | {r.category} | "
              f"{r.steps} | {r.tokens:,} | {_time(r.seconds)} |" for r in rows]
    lines += ["", "## Totals and averages", "",
              "| scope | cases | steps | tokens | time | avg steps | avg tokens | avg time |",
              "|---|---|---|---|---|---|---|---|",
              _totals_row("all runs", rows), _totals_row("resolved only", resolved),
              "", "## Failure categories", "", "| category | cases |", "|---|---|"]
    lines += [f"| {cat}{' (excluded)' if cat in EXCLUDED else ''} | {sum(r.category == cat for r in rows)} |"
              for cat in CATEGORIES if any(r.category == cat for r in rows)]
    lines += ["", "## Resolved rate by difficulty", "", "| difficulty | resolved |", "|---|---|"]
    for level in DIFFICULTIES:
        group = [r for r in scored if r.difficulty == level]
        if group:
            won = sum(r.category == RESOLVED for r in group)
            lines.append(f"| {level} | {won}/{len(group)} ({_pct(won, len(group))}) |")
    notes = [r for r in rows if r.note]
    if notes:
        lines += ["", "## Notes", ""] + [f"- **{r.case_id}:** {r.note}" for r in notes]
    return "\n".join(lines) + "\n"
