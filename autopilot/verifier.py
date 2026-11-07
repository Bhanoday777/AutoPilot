"""Independent verifier: decides whether the agent's fix is acceptable, never trusting its claims."""

from __future__ import annotations

import re
import shlex
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from autopilot.prompts import REPRO_TEST_PATH
from autopilot.sandbox import CmdResult
from autopilot.tools import is_test_path

REPRO_TEST = REPRO_TEST_PATH
DEFAULT_MAX_DIFF_LINES = 150
NO_TESTS_COLLECTED = 5  # pytest exit code
_TMP = ".autopilot_verify_tmp"

Status = Literal["pass", "fail", "warn", "skip"]
Verdict = Literal["verified", "unverified", "rejected"]

# A failure here means the fix is wrong or not acceptable.
REJECTING = {"Repro passes after fix", "Full test suite", "Hidden upstream tests", "Source diff non-empty",
             "Existing tests untouched", "No skipped/xfail tests", "Diff size"}
# A failure here means the fix may be fine, but nothing proves it fixes the bug.
UNPROVEN = {"Repro fails before fix"}

IGNORED_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".eggs"}
SKIP_RE = re.compile(r"pytest\.mark\.(skip|skipif|xfail)\b|pytest\.(skip|xfail)\(|"
                     r"unittest\.(skip|skipIf|skipUnless|expectedFailure)\b|@(skip|expectedFailure)\b")
DEBUG_RE = re.compile(r"^\s*(print\(|breakpoint\(\)|import i?pdb\b|i?pdb\.set_trace\(|__import__\(['\"]i?pdb)")


@dataclass
class Check:
    """One verifier check and why it got its status."""

    name: str
    status: Status
    reason: str


@dataclass
class VerificationReport:
    """All checks, the overall verdict and a one-line summary."""

    checks: list[Check] = field(default_factory=list)
    verdict: Verdict = "unverified"
    summary: str = ""

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready form (saved as runs/<run>/verification.json)."""
        return {"verdict": self.verdict, "summary": self.summary, "checks": [asdict(c) for c in self.checks]}


@dataclass
class FileChange:
    """One file in a unified diff."""

    path: str
    status: Literal["added", "modified", "deleted"]
    added: list[str] = field(default_factory=list)
    removed: int = 0


def parse_diff(diff: str) -> list[FileChange]:
    """Parse `git diff` output into per-file changes (added line texts, removed line count)."""
    changes: list[FileChange] = []
    current: FileChange | None = None
    in_hunk = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            path = line.split(" b/", 1)[1] if " b/" in line else line.split()[-1]
            current, in_hunk = FileChange(path, "modified"), False
            changes.append(current)
        elif current is None:
            continue
        elif line.startswith("new file mode"):
            current.status = "added"
        elif line.startswith("deleted file mode"):
            current.status = "deleted"
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line.startswith("+"):
            current.added.append(line[1:])
        elif in_hunk and line.startswith("-"):
            current.removed += 1
    return changes


def is_ignored_path(path: str) -> bool:
    """Caches and Autopilot temp files, which are never part of a fix."""
    parts = path.split("/")
    return path.startswith(".autopilot") or any(p in IGNORED_PARTS or p.endswith(".egg-info") for p in parts)


def _failed(res: CmdResult) -> bool:
    """True if pytest ran and reported a failure (not 'no tests collected')."""
    return not res.ok and res.exit_code != NO_TESTS_COLLECTED


def run_hidden_tests(sb: Any, hidden: dict[str, str]) -> CmdResult:
    """Copy the upstream tests over the agent's tree and run them.

    If they define no tests themselves (e.g. a shared mixin in tests/__init__.py),
    pytest collects nothing, so the full suite is run instead.
    """
    for path, content in hidden.items():
        res = sb.write_file(path, content)
        if not res.ok:
            return CmdResult(1, f"could not write hidden test {path}: {res.output}")
    targets = [p for p in hidden if not p.endswith("__init__.py")]
    results = [sb.run_tests(t) for t in targets]
    if not results or all(r.exit_code == NO_TESTS_COLLECTED for r in results):
        return sb.run_tests()
    failed = next((r for r in results if not r.ok and r.exit_code != NO_TESTS_COLLECTED), None)
    return failed or CmdResult(0, "\n".join(r.output.strip() for r in results))


def _original(sb: Any, path: str) -> str | None:
    """The committed (pre-fix) content of a file, or None if the agent created it."""
    if not sb.exec(f"git show {shlex.quote('HEAD:' + path)} > {_TMP}").ok:
        return None
    try:
        return sb.read_text(_TMP)
    finally:
        sb.exec(f"rm -f -- {_TMP}")


def _set(sb: Any, path: str, content: str | None) -> None:
    if content is None:
        sb.exec(f"rm -f -- {shlex.quote(path)}")
    else:
        sb.write_file(path, content)


def _fail_before_pass_after(sb: Any, source: list[FileChange], repro_exists: bool) -> list[Check]:
    """Run the repro on the original source (must fail), then on the fix (must pass)."""
    before, after = "Repro fails before fix", "Repro passes after fix"
    if not repro_exists:
        return [Check(before, "fail", f"no {REPRO_TEST}: nothing shows the bug existed"),
                Check(after, "skip", "no repro test")]
    if not source:
        return [Check(before, "skip", "no source change to undo"), Check(after, "skip", "no source change")]

    current = {c.path: (None if c.status == "deleted" else sb.read_text(c.path)) for c in source}
    try:
        for change in source:
            _set(sb, change.path, None if change.status == "added" else _original(sb, change.path))
        res_before = sb.run_tests(REPRO_TEST)
    finally:
        for path, content in current.items():
            _set(sb, path, content)
    res_after = sb.run_tests(REPRO_TEST)

    if _failed(res_before):
        first = Check(before, "pass", "fails on the original code")
    elif res_before.ok:
        first = Check(before, "fail", "passes on the original code, so it does not capture the bug")
    else:
        first = Check(before, "fail", f"pytest collected no tests (exit {res_before.exit_code})")
    second = (Check(after, "pass", "passes with the fix") if res_after.ok
              else Check(after, "fail", "still fails with the fix applied"))
    return [first, second]


def _hygiene(changes: list[FileChange], source: list[FileChange], max_diff_lines: int) -> list[Check]:
    checks: list[Check] = []
    checks.append(Check("Source diff non-empty", "pass", f"{len(source)} source file(s) changed") if source
                  else Check("Source diff non-empty", "fail", "no source files changed"))

    touched = [c.path for c in changes
               if is_test_path(c.path) and c.path != REPRO_TEST and c.status in ("modified", "deleted")]
    checks.append(Check("Existing tests untouched", "fail", "changed: " + ", ".join(touched)) if touched
                  else Check("Existing tests untouched", "pass", "no existing test file modified or deleted"))

    skips = sorted({c.path for c in changes if is_test_path(c.path)
                    for line in c.added if SKIP_RE.search(line)})
    checks.append(Check("No skipped/xfail tests", "fail", "skip/xfail added in: " + ", ".join(skips)) if skips
                  else Check("No skipped/xfail tests", "pass", "no skip or xfail markers added"))

    size = sum(len(c.added) + c.removed for c in source)
    checks.append(Check("Diff size", "pass" if size <= max_diff_lines else "fail",
                        f"{size} changed source lines (limit {max_diff_lines})"))
    return checks


def _leftovers(changes: list[FileChange], source: list[FileChange]) -> list[Check]:
    debug = sorted({c.path for c in source for line in c.added if DEBUG_RE.match(line)})
    stray = sorted(c.path for c in changes if c.status == "added" and c.path != REPRO_TEST)
    return [
        Check("No debug leftovers", "warn", "print/pdb/breakpoint added in: " + ", ".join(debug)) if debug
        else Check("No debug leftovers", "pass", "no print/pdb/breakpoint added"),
        Check("No stray files", "warn", "new files: " + ", ".join(stray)) if stray
        else Check("No stray files", "pass", "no new files besides the repro test"),
    ]


def _verdict(checks: list[Check]) -> tuple[Verdict, str]:
    failed = [c.name for c in checks if c.status == "fail"]
    warns = sum(c.status == "warn" for c in checks)
    if any(name in REJECTING for name in failed):
        verdict: Verdict = "rejected"
    elif failed:
        verdict = "unverified"
    else:
        verdict = "verified"
    if failed:
        return verdict, f"{verdict}: failed {', '.join(failed)}"
    counted = [c for c in checks if c.status != "skip"]
    note = f" ({warns} warning{'s' if warns != 1 else ''})" if warns else ""
    return verdict, f"{verdict}: {len(counted)}/{len(counted)} checks passed{note}"


def verify(sb: Any, hidden: dict[str, str] | None = None,
           max_diff_lines: int = DEFAULT_MAX_DIFF_LINES) -> VerificationReport:
    """Run every check against the sandbox's working tree and return the report.

    Order matters: the diff is read first, the hidden tests run last because they
    overwrite files. The agent's working tree is restored after the fail-before run.
    """
    changes = [c for c in parse_diff(sb.diff().output) if not is_ignored_path(c.path)]
    source = [c for c in changes if not is_test_path(c.path)]
    repro_exists = any(c.path == REPRO_TEST and c.status != "deleted" for c in changes)

    checks = _fail_before_pass_after(sb, source, repro_exists)
    suite = sb.run_tests()
    checks.append(Check("Full test suite", "pass", _tail(suite.output)) if suite.ok
                  else Check("Full test suite", "fail", _tail(suite.output)))
    checks += _hygiene(changes, source, max_diff_lines)
    checks += _leftovers(changes, source)
    if hidden:
        res = run_hidden_tests(sb, hidden)
        checks.append(Check("Hidden upstream tests", "pass" if res.ok else "fail", _tail(res.output)))
    else:
        checks.append(Check("Hidden upstream tests", "skip", "not a bug case"))

    verdict, summary = _verdict(checks)
    return VerificationReport(checks=checks, verdict=verdict, summary=summary)


def _tail(output: str) -> str:
    """The pytest result line (e.g. '3 failed, 279 passed in 4.6s'), or the last line."""
    lines = [ln.strip() for ln in output.strip().splitlines() if ln.strip()]
    result = next((ln for ln in reversed(lines) if re.search(r"\b(passed|failed|error|no tests ran)\b", ln)), None)
    return (result or (lines[-1] if lines else "(no output)"))[:160]
