"""--from-run tests: loading a saved run and refusing every mismatch. No network, no LLM."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from autopilot.github_client import IssueRef
from autopilot.replay import ReplayError, SavedRun, check_saved_run, load_saved_run

BASE = "4740aafe50" + "0" * 30
URL = "https://github.com/Bhanoday777/AutoPilot-demo/issues/1"
REF = IssueRef("Bhanoday777", "AutoPilot-demo", 1)
DIFF = "diff --git a/calc/stats.py b/calc/stats.py\n--- a/calc/stats.py\n+++ b/calc/stats.py\n@@ -1 +1 @@\n-a\n+b\n"


def _write_run(tmp_path: Path, issue: str = URL, base_sha: str | None = BASE, verdict: str = "verified",
               diff: str = DIFF, skip: tuple[str, ...] = ()) -> Path:
    run = tmp_path / "runs" / "20261107-130000"
    run.mkdir(parents=True)
    files: dict[str, Any] = {
        "trajectory.json": {"meta": {"issue": issue, "source": "https://github.com/Bhanoday777/AutoPilot-demo.git"},
                            "steps": []},
        "result.json": {"summary": "Root cause: x. Fix: y.", "steps": 12, "verdict": verdict,
                        **({"base_sha": base_sha} if base_sha else {}),
                        "usage": {"calls": 12, "prompt_tokens": 18802, "completion_tokens": 1261,
                                  "calls_per_provider": {"groq": 12}}},
    }
    for name, data in files.items():
        if name not in skip:
            (run / name).write_text(json.dumps(data), encoding="utf-8")
    if "final.diff" not in skip:
        (run / "final.diff").write_text(diff, encoding="utf-8")
    return run


def test_load_saved_run(tmp_path: Path) -> None:
    saved = load_saved_run(_write_run(tmp_path))
    assert isinstance(saved, SavedRun)
    assert saved.issue_url == URL and saved.base_sha == BASE and saved.diff == DIFF
    assert saved.result["steps"] == 12 and saved.verdict == "verified"


@pytest.mark.parametrize("missing", ["trajectory.json", "result.json", "final.diff"])
def test_missing_run_files_are_refused(tmp_path: Path, missing: str) -> None:
    with pytest.raises(ReplayError, match=missing):
        load_saved_run(_write_run(tmp_path, skip=(missing,)))


def test_missing_run_dir_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ReplayError, match="not found"):
        load_saved_run(tmp_path / "runs" / "nope")


def test_matching_run_passes(tmp_path: Path) -> None:
    check_saved_run(load_saved_run(_write_run(tmp_path)), REF, head_sha=BASE)


@pytest.mark.parametrize("other", [
    "https://github.com/Bhanoday777/AutoPilot-demo/issues/2",     # another issue
    "https://github.com/Bhanoday777/Other-repo/issues/1",         # another repo
    "https://github.com/someone-else/AutoPilot-demo/issues/1",    # another owner
])
def test_issue_mismatch_is_refused(tmp_path: Path, other: str) -> None:
    saved = load_saved_run(_write_run(tmp_path, issue=other))
    with pytest.raises(ReplayError, match="was made for"):
        check_saved_run(saved, REF, head_sha=BASE)


def test_run_that_was_not_an_issue_run_is_refused(tmp_path: Path) -> None:
    saved = load_saved_run(_write_run(tmp_path, issue="case cachetools-423"))
    with pytest.raises(ReplayError, match="not a --issue-url run"):
        check_saved_run(saved, REF, head_sha=BASE)


def test_moved_default_branch_is_refused(tmp_path: Path) -> None:
    saved = load_saved_run(_write_run(tmp_path))
    with pytest.raises(ReplayError, match="has moved since the run"):
        check_saved_run(saved, REF, head_sha="f" * 40)


def test_run_without_base_commit_is_refused(tmp_path: Path) -> None:
    saved = load_saved_run(_write_run(tmp_path, base_sha=None))
    with pytest.raises(ReplayError, match="base commit"):
        check_saved_run(saved, REF, head_sha=BASE)


def test_unverified_or_empty_run_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ReplayError, match="verdict was 'rejected'"):
        check_saved_run(load_saved_run(_write_run(tmp_path, verdict="rejected")), REF, head_sha=BASE)
    with pytest.raises(ReplayError, match="no changes"):
        check_saved_run(load_saved_run(_write_run(tmp_path / "b", diff="")), REF, head_sha=BASE)
