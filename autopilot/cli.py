"""Command-line entry point: python -m autopilot.cli fix ..."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from autopilot.agent import DEFAULT_EXPLORE_LIMIT, Agent, AgentResult, StepEvent
from autopilot.cases import BugCase, CaseError, checkout_case, load_case, prepare_case
from autopilot.compare import write_comparison
from autopilot.config import PROJECT_ROOT, PROVIDERS, ConfigError, load_providers
from autopilot.eval import CaseResult, EvalMeta, best_of, git_commit, load_cases, run_case, run_eval
from autopilot.github_client import (
    GitHubClient, GitHubError, Issue, IssueRef, build_pr, check_owner_allowed, parse_allowed_owners,
    parse_issue_url,
)
from autopilot.llm import LLM
from autopilot.pr_flow import PRFlowError, changed_files, prepare_pr_from_run
from autopilot.sandbox import Sandbox, SandboxError
from autopilot.trajectory import Trajectory
from autopilot.verifier import DEFAULT_MAX_DIFF_LINES, VerificationReport, verify

console = Console()


def _preview(args: dict[str, Any], limit: int = 90) -> str:
    """Short one-line preview of tool arguments."""
    parts = []
    for key, val in args.items():
        s = str(val).replace("\n", "⏎")
        parts.append(f"{key}={s[:40] + '…' if len(s) > 40 else s}")
    out = " ".join(parts)
    return out[:limit] + ("…" if len(out) > limit else "")


def show_step(ev: StepEvent) -> None:
    """Print one line per step, with the model's reasoning dimmed above it."""
    if ev.text:
        console.print(Text("    " + ev.text.replace("\n", " ")[:300], style="dim"))
    line = Text.assemble(
        (f"[{ev.step:>2}/{ev.max_steps}] ", "bold"),
        (f"{ev.provider:<10} ", "cyan"),
        (f"{ev.tool or '(text only)':<12} ", "magenta"),
        (_preview(ev.args) + " ", ""),
        ("✓" if ev.ok else "✗", "green" if ev.ok else "red"),
    )
    if ev.tokens:
        line.append(f"  {ev.tokens['prompt']}+{ev.tokens['completion']} tok", style="dim")
    console.print(line)


def token_table(breakdown: dict[str, int], prompt_total: int) -> Table:
    """Where the prompt tokens went: estimated share per category, scaled to the real total."""
    table = Table(title="Where prompt tokens went (estimated split of the real total)", title_justify="left")
    table.add_column("category")
    table.add_column("tokens", justify="right")
    table.add_column("share", justify="right")
    est_total = sum(breakdown.values()) or 1
    for key, est in sorted(breakdown.items(), key=lambda kv: -kv[1]):
        share = est / est_total
        table.add_row(key.replace("_", " "), f"{round(share * prompt_total):,}", f"{share:.0%}")
    return table


STATUS_STYLE = {"pass": ("✓ pass", "green"), "fail": ("✗ fail", "red"),
                "warn": ("! warn", "yellow"), "skip": ("– skip", "dim")}
VERDICT_STYLE = {"verified": "bold green", "unverified": "bold yellow", "rejected": "bold red"}


def verification_table(report: VerificationReport) -> Table:
    """The verifier's checks as a ✓/✗ table."""
    title = Text.assemble("Verification: ", (report.verdict.upper(), VERDICT_STYLE[report.verdict]))
    table = Table(title=title, title_justify="left")
    table.add_column("check")
    table.add_column("result")
    table.add_column("details", overflow="fold")
    for check in report.checks:
        label, style = STATUS_STYLE[check.status]
        table.add_row(check.name, Text(label, style=style), check.reason)
    return table


IssueSource = tuple[str, str, BugCase | None, Issue | None, IssueRef | None]


def _load_issue(args: argparse.Namespace) -> IssueSource | int:
    """Resolve the issue text from a bug case, a GitHub issue URL or a markdown file."""
    if args.case:
        try:
            case = load_case(args.case)
        except CaseError as exc:
            console.print(f"[red]{exc}[/]")
            return 2
        return case.issue_text, f"case {case.case_id}", case, None, None
    if args.issue_url:
        try:
            ref = parse_issue_url(args.issue_url)
            if args.open_pr:  # fail fast, before spending any LLM quota
                check_owner_allowed(ref.owner, parse_allowed_owners(os.getenv("PR_ALLOWED_OWNERS")))
            issue = GitHubClient(os.getenv("GITHUB_TOKEN", "")).fetch_issue(ref)
        except GitHubError as exc:
            console.print(f"[red]{exc}[/]")
            return 2
        if issue.private:
            console.print("[red]Private repositories are not supported: the sandbox clones without a "
                          "token, so the token never enters it.[/]")
            return 2
        return issue.as_markdown(), issue.html_url, None, issue, ref
    if not args.issue:
        console.print("[red]--issue is required with --local or --repo[/]")
        return 2
    issue_path = Path(args.issue)
    if not issue_path.is_file():
        console.print(f"[red]Issue file not found: {issue_path}[/]")
        return 2
    return issue_path.read_text(encoding="utf-8"), str(issue_path), None, None, None


def cmd_from_run(args: argparse.Namespace) -> int:
    """Open a PR from a saved, reviewed run: replay its diff, re-verify, no LLM calls at all."""
    try:
        prepared = prepare_pr_from_run(Path(args.from_run), args.issue_url, args.max_diff_lines,
                                       log=lambda m: console.print(m))
    except PRFlowError as exc:
        message = str(exc).removeprefix("Refusing --from-run: ")
        console.print(f"[red]Refusing --from-run: {message}[/]")
        return 1 if exc.code in ("replay_failed", "sandbox_error") else 2
    console.rule("[bold]Verifier (replayed diff)")
    console.print(verification_table(prepared.report))
    return _pull_request(args, prepared.issue, prepared.ref, prepared.result, prepared.report, prepared.base_sha,
                         prepared.contents, prepared.file_stats)


def cmd_fix(args: argparse.Namespace) -> int:
    """Run the agent on an issue, verify the fix independently and, optionally, open a PR."""
    if args.open_pr and not args.issue_url:
        console.print("[red]--open-pr only works with --issue-url[/]")
        return 2
    if args.from_run:
        if not (args.issue_url and args.open_pr):
            console.print("[red]--from-run needs --issue-url and --open-pr[/]")
            return 2
        return cmd_from_run(args)
    loaded = _load_issue(args)
    if isinstance(loaded, int):
        return loaded
    issue_text, issue_label, case, issue, ref = loaded

    try:
        providers = load_providers(only=args.provider)
        llm = LLM(providers)
    except ConfigError as exc:
        console.print(f"[red]{exc}[/]")
        return 2
    console.print("Free providers: " + ", ".join(f"[cyan]{p.name}[/] ({p.model})" for p in providers))

    traj = Trajectory(meta={
        "issue": issue_label,
        "title": issue.title if issue else (case.issue_title if case else issue_text.strip().splitlines()[0].lstrip("# ").strip()),
        "case_id": case.case_id if case else None,
        "source": case.repo if case else (issue.clone_url if issue else (args.local or args.repo)),
        "ref": case.base_commit if case else (issue.default_branch if issue else args.ref),
        "max_steps": args.max_steps,
        "providers": [f"{p.name}:{p.model}" for p in providers],
    })

    hidden: dict[str, str] = {}
    try:
        with Sandbox(test_cmd=case.test_cmd if case else None) as sb:
            if case:
                console.print(f"Case [bold]{case.case_id}[/]: cloning {case.repo} at {case.base_commit[:10]}…")
                res, hidden = checkout_case(sb, case)
            elif issue:
                console.print(f"Issue [bold]{issue.html_url}[/]: cloning {issue.clone_url} "
                              f"({issue.default_branch})…")
                res = sb.clone(issue.clone_url, issue.default_branch)
            elif args.local:
                console.print(f"Copying [bold]{args.local}[/] into the sandbox…")
                res = sb.copy_in(args.local)
            else:
                console.print(f"Cloning [bold]{args.repo}[/]…")
                res = sb.clone(args.repo, args.ref)
            if not res.ok:
                console.print(Panel(Text(res.output), title="[red]Setup failed"))
                return 1
            base_sha = sb.exec("git rev-parse HEAD").output.strip()
            console.print("Installing dependencies (best effort)…")
            if case:
                prepare_case(sb, case)  # install + the case's setup_cmd, if any
            else:
                sb.install()

            console.rule("[bold]Agent")
            agent = Agent(llm, max_steps=args.max_steps, trajectory=traj, on_event=show_step,
                          explore_limit=args.explore_limit)
            result = agent.run(issue_text, sb)

            contents, file_stats = changed_files(sb)  # before verifying: hidden tests overwrite files
            console.rule("[bold]Verifier")
            report = verify(sb, hidden=hidden or None, max_diff_lines=args.max_diff_lines)
    except SandboxError as exc:
        console.print(f"[red]{exc}[/]")
        return 1

    record: dict[str, Any] = {**result.as_dict(), "verdict": report.verdict, "verification": report.as_dict(),
                              "base_sha": base_sha, "issue_url": issue.html_url if issue else None}
    if case:
        hidden_check = next(c for c in report.checks if c.name == "Hidden upstream tests")
        record |= {"case_id": case.case_id, "hidden_tests_passed": hidden_check.status == "pass",
                   "resolved": report.verdict == "verified"}
    traj.save_result(record, result.diff)
    (traj.dir / "verification.json").write_text(json.dumps(report.as_dict(), indent=2), encoding="utf-8")

    _print_summary(args, result, report, traj)
    console.print(verification_table(report))
    if issue and ref:
        return _pull_request(args, issue, ref, result.as_dict(), report, base_sha, contents, file_stats)
    return 0 if result.status == "finished" and report.verdict == "verified" else 1


def _print_summary(args: argparse.Namespace, result: AgentResult, report: VerificationReport,
                   traj: Trajectory) -> None:
    """The run's outcome, token split and diff."""
    u = result.usage
    table = Table.grid(padding=(0, 2))
    colour = {"finished": "green", "step_limit": "yellow"}.get(result.status, "red")
    table.add_row("Status", Text(result.status, style=f"bold {colour}"))
    table.add_row("Verdict", Text(report.summary, style=VERDICT_STYLE[report.verdict]))
    table.add_row("Steps", f"{result.steps}/{args.max_steps}")
    table.add_row("LLM calls", f"{u['calls']} {u['calls_per_provider']}")
    table.add_row("Tokens", f"prompt={u['prompt_tokens']} completion={u['completion_tokens']}")
    table.add_row("Time", f"{result.seconds}s")
    table.add_row("Run log", str(traj.dir))
    table.add_row("Summary", Text(result.summary))
    console.print(Panel(table, title="Result"))
    if result.token_breakdown:
        console.print(token_table(result.token_breakdown, u["prompt_tokens"]))
    console.print(Panel(Syntax(result.diff.strip() or "(no changes)", "diff"), title="Diff"))


def _pull_request(args: argparse.Namespace, issue: Issue, ref: IssueRef, result: dict[str, Any],
                  report: VerificationReport, base_sha: str, contents: dict[str, str | None],
                  file_stats: dict[str, tuple[str, int, int]]) -> int:
    """Show the PR (dry run by default), or open/update it when every condition holds."""
    draft = build_pr(issue, result, report, file_stats)
    console.rule("[bold]Pull request" + ("" if args.open_pr else " (dry run)"))
    console.print(f"[bold]Repo:[/]   {ref.full_name} (base: {issue.default_branch} @ {base_sha[:10]})")
    console.print(f"[bold]Branch:[/] {draft.branch}")
    console.print(f"[bold]Title:[/]  {draft.title}")
    console.print("[bold]Files:[/]  " + (", ".join(contents) or "(none)"))
    console.print(Panel(Markdown(draft.body), title="PR description"))
    if not args.open_pr:
        console.print("[yellow]Dry run: nothing was pushed. Re-run with --open-pr to open this PR.[/]")
        return 0 if report.verdict == "verified" else 1
    if report.verdict != "verified":
        console.print(f"[red]Not opening a PR: the verifier verdict is '{report.verdict}', not 'verified'.[/]")
        return 1
    if not contents:
        console.print("[red]Not opening a PR: there are no changes.[/]")
        return 1
    try:
        check_owner_allowed(ref.owner, parse_allowed_owners(os.getenv("PR_ALLOWED_OWNERS")))
        pr = GitHubClient(os.getenv("GITHUB_TOKEN", "")).publish(
            ref, draft, base_sha=base_sha, files=contents, base_branch=issue.default_branch)
    except GitHubError as exc:
        console.print(f"[red]{exc}[/]")
        return 1
    console.print(f"[bold green]{'Opened' if pr.created else 'Updated'} PR #{pr.number}:[/] {pr.url}")
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    """Run every bug case once through agent + verifier; resumable, saved after each case."""
    try:
        cases = load_cases(args.cases, args.only)
        providers = load_providers(only=args.provider)
    except (CaseError, ConfigError, ValueError) as exc:
        console.print(f"[red]{exc}[/]")
        return 2
    if not cases:
        console.print(f"[red]No cases found in {args.cases}[/]")
        return 2
    commit = git_commit()
    meta = EvalMeta(name=args.name, autopilot_commit=commit, models={p.name: p.model for p in providers},
                    max_steps=args.max_steps, date=date.today().isoformat(), pause_seconds=args.pause,
                    provider=args.provider, explore_limit=args.explore_limit, attempts=args.attempts)
    out_dir = PROJECT_ROOT / "evals" / args.name
    console.print(f"Eval [bold]{args.name}[/]: {len(cases)} case(s), Autopilot {commit}, results in {out_dir}")

    def runner(case: BugCase) -> CaseResult:
        console.rule(f"[bold]{case.case_id}")
        return run_case(case, providers, args.max_steps, commit, args.max_diff_lines, on_event=show_step,
                        explore_limit=args.explore_limit)

    results = run_eval(cases, out_dir, meta, best_of(runner, args.attempts), log=console.print)
    console.print(Markdown((out_dir / "summary.md").read_text(encoding="utf-8")))
    return 3 if results.stopped_for_quota else 0


def cmd_compare(args: argparse.Namespace) -> int:
    """Write a before/after comparison of two evals."""
    before, after = Path(args.before), Path(args.after)
    for folder in (before, after):
        if not (folder / "results.json").is_file():
            console.print(f"[red]No results.json in {folder}[/]")
            return 2
    out = write_comparison(before, after, Path(args.out))
    console.print(Markdown(out.read_text(encoding="utf-8")))
    console.print(f"Written to {out}")
    return 0


LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def cmd_serve(args: argparse.Namespace) -> int:
    """Start the local API (FastAPI + worker) on 127.0.0.1 by default."""
    if args.host not in LOCAL_HOSTS and not args.unsafe_public:
        console.print(f"[red]Refusing to listen on {args.host}: this server runs code and opens PRs. "
                      "Use the default 127.0.0.1, or pass --unsafe-public if you really mean it.[/]")
        return 2
    if args.host not in LOCAL_HOSTS:
        console.print(f"[bold yellow]WARNING: listening on {args.host}. Anyone who can reach this port and has "
                      "the API token can run code on this machine.[/]")
    import uvicorn

    from autopilot.server.app import create_app
    from autopilot.server.db import make_engine
    from autopilot.server.history import import_history
    from autopilot.server.security import ensure_token
    from autopilot.server.settings import Settings
    from autopilot.server.worker import Worker

    token = ensure_token(PROJECT_ROOT / ".env", os.environ)
    settings = Settings.from_env(token)
    db = PROJECT_ROOT / "data" / "autopilot.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    engine = make_engine(f"sqlite:///{db}")
    worker = Worker(engine)
    recovered = worker.recover()  # before importing: interrupted API runs keep their own folders
    stats = import_history(engine, PROJECT_ROOT)
    console.print(f"Indexed {stats.runs} runs and {stats.evals} evals"
                  + (f"; marked {recovered} interrupted run(s) failed" if recovered else "") + ".")
    from autopilot.github_client import GitHubClient
    from autopilot.server.watcher import Watcher, load_watch_config

    watch = load_watch_config()
    watcher = None
    if watch.repos:
        if not os.getenv("GITHUB_TOKEN", "").strip():
            for repo in watch.repos:
                repo.error = repo.error or "GITHUB_TOKEN is not set in .env."
        watcher = Watcher(engine, worker.enqueue, watch, PROJECT_ROOT,
                          github=lambda: GitHubClient(os.getenv("GITHUB_TOKEN", "")))
        for repo in watch.repos:
            state = f"[yellow]not watched: {repo.error}[/]" if repo.error else (
                "watching" + ("" if repo.auto_pr else " (PRs opened by hand)"))
            console.print(f"  {repo.full_name}: {state}")
        if watch.enabled:
            console.print(f"Watching for issues labelled '{watch.label}' every {int(watch.interval)} s.")
    url = f"http://{'127.0.0.1' if args.host in LOCAL_HOSTS else args.host}:{args.port}"
    if settings.web_dist is not None:
        console.print(f"Autopilot on {url}  (API docs: {url}/docs)")
    else:
        console.print(f"API on {url}  (docs: /docs). The web app isn't built: cd web; npm ci; npm run build")
    if args.open:
        _open_signed_in(url, token, wait_for=f"{url}/api/health")
    else:
        console.print("Run with --open to open the web app signed in, or paste AUTOPILOT_API_TOKEN from .env "
                      "into Settings.")
    uvicorn.run(create_app(engine, worker, settings, watcher=watcher), host=args.host, port=args.port,
                log_level="info")
    return 0


def _open_signed_in(url: str, token: str, wait_for: str) -> None:
    """Open the web app with the token in the URL fragment, once the server answers.

    The fragment (#token=...) never reaches the server or its logs; the app stores it and removes it
    from the address bar. The token is not printed.
    """
    import threading
    import time
    import urllib.request
    import webbrowser

    def go() -> None:
        for _ in range(60):
            try:
                with urllib.request.urlopen(wait_for, timeout=1):  # noqa: S310 - our own local URL
                    break
            except OSError:
                time.sleep(0.5)
        webbrowser.open(f"{url}/#token={token}")

    threading.Thread(target=go, name="open-browser", daemon=True).start()
    console.print("Opening the web app in your browser, signed in.")


def cmd_doctor(_: argparse.Namespace) -> int:
    """Check that this machine is ready to run Autopilot, and say how to fix what isn't."""
    from autopilot.ops import doctor_checks

    marks = {"ok": "[green]ok[/]", "warn": "[yellow]warn[/]", "fail": "[red]FAIL[/]"}
    table = Table(title="autopilot doctor", show_lines=False)
    for col in ("Check", "", "Detail", "How to fix"):
        table.add_column(col)
    checks = doctor_checks()
    for c in checks:
        table.add_row(c.name, marks[c.level], c.detail, c.fix)
    console.print(table)
    failed = [c for c in checks if c.level == "fail"]
    if failed:
        console.print(f"[red]{len(failed)} problem(s) to fix before Autopilot can run.[/]")
        return 1
    console.print("[green]Ready.[/] Start it with: python -m autopilot.cli serve --open")
    return 0


def cmd_cleanup(args: argparse.Namespace) -> int:
    """Delete old run folders that no eval, demo, open PR or live run refers to."""
    from autopilot.ops import apply_cleanup, plan_cleanup

    plan = plan_cleanup(args.older_than)
    mb = plan.bytes_freed / 1_000_000
    console.print(f"{len(plan.remove)} run folder(s) older than {args.older_than} days can go ({mb:.1f} MB); "
                  f"{plan.kept_referenced} old one(s) are kept because evals, the demo or a PR use them.")
    if not plan.remove:
        return 0
    if not args.yes:
        for folder in plan.remove[:20]:
            console.print(f"  runs/{folder.name}")
        if len(plan.remove) > 20:
            console.print(f"  ... and {len(plan.remove) - 20} more")
        console.print("Nothing deleted. Run again with --yes to delete them.")
        return 0
    apply_cleanup(plan)
    console.print(f"Deleted {len(plan.remove)} folder(s).")
    return 0


def cmd_export_demo(args: argparse.Namespace) -> int:
    """Write the read-only demo snapshot for the frontend's GitHub Pages build."""
    from autopilot.server.db import make_engine
    from autopilot.server.demo import export_demo, load_featured
    from autopilot.server.history import import_history

    db = PROJECT_ROOT / "data" / "autopilot.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    engine = make_engine(f"sqlite:///{db}")
    import_history(engine, PROJECT_ROOT)
    written = export_demo(engine, Path(args.out), load_featured(Path(args.featured)))
    console.print(f"Wrote {len(written)} files to {args.out}.")
    return 0


def cmd_import_history(args: argparse.Namespace) -> int:
    """Index runs/ and evals/ into SQLite; safe to run any number of times."""
    from autopilot.server.db import make_engine
    from autopilot.server.history import import_history

    db = Path(args.db)
    db.parent.mkdir(parents=True, exist_ok=True)
    stats = import_history(make_engine(f"sqlite:///{db}"), PROJECT_ROOT)
    console.print(f"Imported {stats.runs} runs ({stats.steps} steps) and {stats.evals} evals"
                  f"{f'; skipped {stats.skipped} incomplete run folders' if stats.skipped else ''}.")
    return 0


def _agent_options(parser: argparse.ArgumentParser) -> None:
    """Options shared by fix and eval."""
    parser.add_argument("--provider", choices=sorted(PROVIDERS),
                        help="use only this provider, with no fallback (for fair comparisons)")
    parser.add_argument("--explore-limit", type=int, default=DEFAULT_EXPLORE_LIMIT,
                        help=f"list/read/search calls in a row before a hypothesis is required "
                             f"(default {DEFAULT_EXPLORE_LIMIT})")


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and dispatch."""
    parser = argparse.ArgumentParser(prog="autopilot", description="Fix a bug from an issue, in a sandbox.")
    sub = parser.add_subparsers(dest="command", required=True)
    fix = sub.add_parser("fix", help="reproduce, fix and verify an issue")
    src = fix.add_mutually_exclusive_group(required=True)
    src.add_argument("--local", help="local folder to copy into the sandbox")
    src.add_argument("--repo", help="git URL to clone into the sandbox")
    src.add_argument("--case", help="bug case directory, e.g. cases/<case_id> (repo, commit and issue)")
    src.add_argument("--issue-url", help="GitHub issue URL: fetch the issue and clone its repository")
    fix.add_argument("--issue", help="markdown file with the issue (first line = title); not used with --case")
    fix.add_argument("--ref", default=None, help="branch/tag/commit to check out (with --repo)")
    fix.add_argument("--max-steps", type=int, default=25, help="hard cap on LLM steps (default 25)")
    _agent_options(fix)
    fix.add_argument("--max-diff-lines", type=int, default=DEFAULT_MAX_DIFF_LINES,
                     help=f"verifier limit on changed source lines (default {DEFAULT_MAX_DIFF_LINES})")
    fix.add_argument("--open-pr", action="store_true",
                     help="with --issue-url: open the PR if verified and the owner is allowlisted "
                          "(default: a dry run that only shows the PR)")
    fix.add_argument("--from-run", metavar="RUN_DIR",
                     help="with --issue-url --open-pr: open the PR from a saved run (runs/<run_id>) "
                          "instead of running the agent again; replays and re-verifies its diff, no LLM calls")
    ev = sub.add_parser("eval", help="run the bug cases (pass@1) and write evals/<name>/")
    ev.add_argument("--cases", default="cases", help="directory of cases/<id>/case.json (default: cases)")
    ev.add_argument("--only", nargs="+", metavar="CASE_ID", help="run only these case ids")
    ev.add_argument("--name", default="baseline", help="eval name; re-running a name resumes it (default: baseline)")
    ev.add_argument("--pause", type=float, default=60, help="seconds to wait between cases (default 60)")
    ev.add_argument("--max-steps", type=int, default=25, help="hard cap on LLM steps per case (default 25)")
    ev.add_argument("--attempts", type=int, default=1, choices=[1, 2, 3],
                    help="independent tries per case; the verifier picks (default 1 = pass@1)")
    _agent_options(ev)
    ev.add_argument("--max-diff-lines", type=int, default=DEFAULT_MAX_DIFF_LINES,
                    help=f"verifier limit on changed source lines (default {DEFAULT_MAX_DIFF_LINES})")
    cmp = sub.add_parser("compare", help="compare two evals, e.g. evals/baseline evals/day6")
    cmp.add_argument("before", help="the earlier eval folder (e.g. evals/baseline)")
    cmp.add_argument("after", help="the later eval folder (e.g. evals/day6)")
    cmp.add_argument("--out", default=str(PROJECT_ROOT / "evals" / "comparison.md"),
                     help="where to write the report (default: evals/comparison.md)")
    imp = sub.add_parser("import-history", help="index runs/ and evals/ into the SQLite database (idempotent)")
    imp.add_argument("--db", default=str(PROJECT_ROOT / "data" / "autopilot.db"), help="database file")
    srv = sub.add_parser("serve", help="start the local API on 127.0.0.1 (docs at /docs)")
    srv.add_argument("--host", default="127.0.0.1", help="interface to bind (default 127.0.0.1)")
    srv.add_argument("--port", type=int, default=8000, help="port (default 8000)")
    srv.add_argument("--unsafe-public", action="store_true", help="allow binding to a non-local address")
    srv.add_argument("--open", action="store_true", help="open the web app in your browser, signed in")
    sub.add_parser("doctor", help="check Docker, keys, the sandbox image and the web app; say how to fix problems")
    cln = sub.add_parser("cleanup", help="delete old run folders nothing refers to (dry run unless --yes)")
    cln.add_argument("--older-than", type=int, default=30, metavar="DAYS", help="age in days (default 30)")
    cln.add_argument("--yes", action="store_true", help="actually delete")
    exp = sub.add_parser("export-demo", help="write a read-only JSON snapshot for the demo frontend")
    exp.add_argument("--out", default="web/public/demo", help="output folder (default web/public/demo)")
    exp.add_argument("--featured", default=str(PROJECT_ROOT / "demo" / "featured.json"),
                     help='JSON file {"runs": [run ids]} (default demo/featured.json)')
    args = parser.parse_args(argv)
    if args.command == "serve":
        return cmd_serve(args)
    if args.command == "doctor":
        return cmd_doctor(args)
    if args.command == "cleanup":
        return cmd_cleanup(args)
    if args.command == "export-demo":
        return cmd_export_demo(args)
    if args.command == "import-history":
        return cmd_import_history(args)
    if args.command == "fix":
        return cmd_fix(args)
    if args.command == "eval":
        return cmd_eval(args)
    if args.command == "compare":
        return cmd_compare(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
