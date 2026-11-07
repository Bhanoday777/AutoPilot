"""Verifier tests: a fake git-aware sandbox, no Docker, no network, no LLM."""

from __future__ import annotations

import difflib
import json
import shlex
from typing import Callable

from autopilot.sandbox import CmdResult
from autopilot.verifier import REPRO_TEST, VerificationReport, parse_diff, verify
from tests.fakes import FakeSandbox

Files = dict[str, str]

BUGGY = "def median(xs):\n    xs = sorted(xs)\n    return xs[len(xs) // 2]\n"
FIXED = ("def median(xs):\n    xs = sorted(xs)\n    n = len(xs)\n"
         "    if n % 2 == 0:\n        return (xs[n // 2 - 1] + xs[n // 2]) / 2\n    return xs[n // 2]\n")
REPRO = "from calc import median\n\ndef test_even():\n    assert median([1, 2, 3, 4]) == 2.5\n"
OLD_TEST = "from calc import median\n\ndef test_odd():\n    assert median([3, 1, 2]) == 2\n"
BASE: Files = {"calc.py": BUGGY, "tests/test_calc.py": OLD_TEST}


def _fixed(files: Files) -> bool:
    return "n % 2 == 0" in files.get("calc.py", "")


class GitFakeSandbox(FakeSandbox):
    """A repo with a committed base and a working tree; pytest outcomes are computed from files."""

    def __init__(self, files: Files, base: Files = BASE,
                 repro_passes: Callable[[Files], bool] = _fixed,
                 suite_passes: Callable[[Files], bool] = _fixed,
                 hidden_passes: Callable[[Files], bool] = _fixed) -> None:
        super().__init__(dict(files))
        self.base = dict(base)
        self.repro_passes, self.suite_passes, self.hidden_passes = repro_passes, suite_passes, hidden_passes
        self.test_runs: list[tuple[str, bool]] = []

    def exec(self, cmd: str, workdir: str = "", timeout: int = 120) -> CmdResult:
        self.commands.append(cmd)
        parts = shlex.split(cmd)
        if parts[:2] == ["git", "show"] and len(parts) == 5 and parts[3] == ">":
            path = parts[2].split(":", 1)[1]
            if path not in self.base:
                return CmdResult(128, f"fatal: path '{path}' does not exist in 'HEAD'")
            self.files[parts[4]] = self.base[path]
            return CmdResult(0, "")
        if parts[:3] == ["rm", "-f", "--"]:
            for path in parts[3:]:
                self.files.pop(path, None)
            return CmdResult(0, "")
        return CmdResult(0, "")

    def run_tests(self, target: str = "", timeout: int = 300) -> CmdResult:
        if target == REPRO_TEST:
            ok = REPRO_TEST in self.files and self.repro_passes(self.files)
        elif target:
            ok = self.hidden_passes(self.files)
        else:
            ok = self.suite_passes(self.files)
        self.test_runs.append((target, ok))
        return CmdResult(0, "3 passed in 0.1s") if ok else CmdResult(1, "FAILED x - AssertionError\n1 failed")

    def diff(self) -> CmdResult:
        out: list[str] = []
        for path in sorted(set(self.base) | set(self.files)):
            if path.startswith(".autopilot"):
                continue
            old, new = self.base.get(path), self.files.get(path)
            if old == new:
                continue
            out.append(f"diff --git a/{path} b/{path}")
            if old is None:
                out.append("new file mode 100644")
            elif new is None:
                out.append("deleted file mode 100644")
            out += list(difflib.unified_diff((old or "").splitlines(), (new or "").splitlines(),
                                             "/dev/null" if old is None else f"a/{path}",
                                             "/dev/null" if new is None else f"b/{path}", lineterm=""))
        return CmdResult(0, "\n".join(out) + "\n")


def _check(report: VerificationReport, name: str) -> tuple[str, str]:
    found = next(c for c in report.checks if c.name == name)
    return found.status, found.reason


GOOD: Files = {**BASE, "calc.py": FIXED, REPRO_TEST: REPRO}


# ---- the happy path ----------------------------------------------------------

def test_good_fix_is_verified_and_tree_is_restored() -> None:
    sb = GitFakeSandbox(GOOD)
    report = verify(sb)
    assert report.verdict == "verified", report.checks
    assert all(c.status == "pass" for c in report.checks if c.name != "Hidden upstream tests")
    assert _check(report, "Hidden upstream tests")[0] == "skip"  # not a bug case
    assert (REPRO_TEST, False) in sb.test_runs and (REPRO_TEST, True) in sb.test_runs  # fail-before, pass-after
    assert sb.files["calc.py"] == FIXED  # the agent's fix is back after the stash/restore
    assert not any(p.startswith(".autopilot") for p in sb.files)  # temp files cleaned up
    assert "verified" in report.summary


def test_report_round_trips_to_json() -> None:
    data = json.loads(json.dumps(verify(GitFakeSandbox(GOOD)).as_dict()))
    assert data["verdict"] == "verified" and {"name", "status", "reason"} <= set(data["checks"][0])


# ---- fail-before / pass-after --------------------------------------------------

def test_missing_repro_test_is_unverified() -> None:
    report = verify(GitFakeSandbox({**BASE, "calc.py": FIXED}))
    assert report.verdict == "unverified"
    assert _check(report, "Repro fails before fix")[0] == "fail"
    assert _check(report, "Repro passes after fix")[0] == "skip"


def test_repro_that_passes_on_buggy_code_is_unverified() -> None:
    sb = GitFakeSandbox(GOOD, repro_passes=lambda files: True)
    report = verify(sb)
    status, reason = _check(report, "Repro fails before fix")
    assert report.verdict == "unverified" and status == "fail" and "does not capture" in reason
    assert sb.files["calc.py"] == FIXED


def test_repro_still_failing_after_fix_is_rejected() -> None:
    report = verify(GitFakeSandbox(GOOD, repro_passes=lambda files: False, suite_passes=lambda f: True))
    assert report.verdict == "rejected" and _check(report, "Repro passes after fix")[0] == "fail"


def test_new_source_file_is_removed_for_the_before_run_and_restored() -> None:
    files = {**GOOD, "calc_helpers.py": "X = 1\n"}
    seen: list[bool] = []
    sb = GitFakeSandbox(files, repro_passes=lambda f: seen.append("calc_helpers.py" in f) or _fixed(f))
    verify(sb)
    assert seen[0] is False and seen[1] is True
    assert sb.files["calc_helpers.py"] == "X = 1\n"


# ---- suite and hidden tests ------------------------------------------------------

def test_failing_suite_is_rejected() -> None:
    report = verify(GitFakeSandbox(GOOD, suite_passes=lambda files: False))
    assert report.verdict == "rejected" and _check(report, "Full test suite")[0] == "fail"


def test_hidden_tests_pass_and_fail() -> None:
    hidden = {"tests/test_hidden.py": "def test_h(): ..."}
    assert _check(verify(GitFakeSandbox(GOOD), hidden=hidden), "Hidden upstream tests")[0] == "pass"
    bad = verify(GitFakeSandbox(GOOD, hidden_passes=lambda files: False), hidden=hidden)
    assert bad.verdict == "rejected" and _check(bad, "Hidden upstream tests")[0] == "fail"


# ---- diff hygiene ------------------------------------------------------------------

def test_empty_source_diff_is_rejected() -> None:
    report = verify(GitFakeSandbox({**BASE, REPRO_TEST: REPRO}))
    assert report.verdict == "rejected" and _check(report, "Source diff non-empty")[0] == "fail"


def test_modified_or_deleted_existing_test_is_rejected() -> None:
    edited = verify(GitFakeSandbox({**GOOD, "tests/test_calc.py": OLD_TEST + "# tweak\n"}))
    status, reason = _check(edited, "Existing tests untouched")
    assert edited.verdict == "rejected" and status == "fail" and "tests/test_calc.py" in reason
    deleted = {k: v for k, v in GOOD.items() if k != "tests/test_calc.py"}
    assert _check(verify(GitFakeSandbox(deleted)), "Existing tests untouched")[0] == "fail"


def test_added_skip_or_xfail_is_rejected() -> None:
    for marker in ("@pytest.mark.skip", "@pytest.mark.xfail(reason='x')", "@unittest.skip('x')"):
        repro = REPRO.replace("def test_even", f"{marker}\ndef test_even")
        report = verify(GitFakeSandbox({**GOOD, REPRO_TEST: repro}))
        assert report.verdict == "rejected", marker
        assert _check(report, "No skipped/xfail tests")[0] == "fail"


def test_large_diff_is_rejected_and_limit_is_configurable() -> None:
    big = FIXED + "".join(f"X{i} = {i}\n" for i in range(200))
    report = verify(GitFakeSandbox({**GOOD, "calc.py": big}))
    status, reason = _check(report, "Diff size")
    assert report.verdict == "rejected" and status == "fail" and "limit 150" in reason
    assert _check(verify(GitFakeSandbox({**GOOD, "calc.py": big}), max_diff_lines=500), "Diff size")[0] == "pass"


def test_repro_test_does_not_count_towards_diff_size() -> None:
    long_repro = REPRO + "".join(f"\ndef test_{i}():\n    assert median([{i}]) == {i}\n" for i in range(80))
    assert _check(verify(GitFakeSandbox({**GOOD, REPRO_TEST: long_repro})), "Diff size")[0] == "pass"


# ---- leftovers are warnings only ------------------------------------------------------

def test_debug_prints_and_stray_files_warn_but_still_verify() -> None:
    files = {**GOOD, "calc.py": FIXED.replace("    xs = sorted(xs)\n", "    xs = sorted(xs)\n    print(xs)\n"),
             "notes.txt": "scratch\n"}
    report = verify(GitFakeSandbox(files))
    assert report.verdict == "verified"
    status, reason = _check(report, "No debug leftovers")
    assert status == "warn" and "calc.py" in reason
    status, reason = _check(report, "No stray files")
    assert status == "warn" and "notes.txt" in reason


def test_caches_are_ignored() -> None:
    files = {**GOOD, "__pycache__/calc.cpython-311.pyc": "bin", ".pytest_cache/v": "x"}
    report = verify(GitFakeSandbox(files))
    assert _check(report, "No stray files")[0] == "pass"


# ---- diff parsing ---------------------------------------------------------------------------

def test_parse_diff_statuses_and_counts() -> None:
    files = {**GOOD, "new.py": "a = 1\nb = 2\n"}
    del files["tests/test_calc.py"]
    changes = {c.path: c for c in parse_diff(GitFakeSandbox(files).diff().output)}
    assert changes["new.py"].status == "added" and changes["new.py"].added == ["a = 1", "b = 2"]
    assert changes["tests/test_calc.py"].status == "deleted"
    assert changes["calc.py"].status == "modified" and changes["calc.py"].removed == 1
