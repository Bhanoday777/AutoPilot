"""Day 6 agent improvements, each from a baseline failure pattern (fake LLM, fake sandbox)."""

from __future__ import annotations

import json
from typing import Any

from openai.types.chat import ChatCompletionMessage

from autopilot.agent import EXPLORE_BLOCK_MARK, FIX_FAILED_MARK, Agent
from autopilot.sandbox import CmdResult
from tests.fakes import FakeLLM, FakeSandbox, tool_msg
from tests.test_agent import FINISH, SRC_EDIT, _read, _results

REPRO_FILE = "tests/test_autopilot_repro.py"


def _with_text(text: str, name: str, args: dict[str, Any], call_id: str) -> Any:
    """An assistant message that says something and calls one tool."""
    return ChatCompletionMessage.model_validate({
        "role": "assistant", "content": text,
        "tool_calls": [{"id": call_id, "type": "function",
                        "function": {"name": name, "arguments": json.dumps(args)}}]})


def _structured_finish(gave_up: bool = False, call_id: str = "cf") -> Any:
    return tool_msg("finish", json.dumps({"root_cause": "median used the upper middle element",
                                          "fix_description": "average the two middle elements in calc/stats.py",
                                          "test_evidence": "repro failed then passed; full suite passes",
                                          "gave_up": gave_up}), call_id)


class ScriptedTestsSandbox(FakeSandbox):
    """run_tests returns scripted outputs in order (repeating the last)."""

    def __init__(self, files: dict[str, str], outputs: list[CmdResult]) -> None:
        super().__init__(files)
        self.outputs = outputs
        self.test_calls = 0

    def run_tests(self, target: str = "", timeout: int = 300) -> CmdResult:
        self.commands.append(f"pytest {target}".strip())
        out = self.outputs[min(self.test_calls, len(self.outputs) - 1)]
        self.test_calls += 1
        return out


def _fail(*ids: str) -> CmdResult:
    lines = "\n".join(f"FAILED {i} - AssertionError: wrong value" for i in ids)
    return CmdResult(1, f"F\n=== short test summary info ===\n{lines}\n{len(ids)} failed in 0.1s")


# ---- 1. the reproduce-first block explains how to write the test --------------------------

def _blocked_edit_message(files: dict[str, str], path: str) -> str:
    edit = tool_msg("edit_file", json.dumps({"path": path, "old_str": "x = 1", "new_str": "x = 2"}), "ce")
    llm = FakeLLM([edit, FINISH])
    sb = FakeSandbox(files)
    Agent(llm).run("# Bug", sb)
    assert sb.files[path] == "x = 1\n"  # still not applied
    return _results(llm)["ce"]


def test_repro_block_explains_how_to_write_the_test() -> None:
    """Baseline inflect-242 / tabulate-267: blocked at steps 5-8, then never wrote the repro test."""
    msg = _blocked_edit_message({"src/calc/stats.py": "x = 1\n", "tests/test_stats.py": "def test_a(): ...\n"},
                                "src/calc/stats.py")
    assert msg.startswith("ERROR") and "NOT applied" in msg
    assert REPRO_FILE in msg and "tests/" in msg          # where the test goes, where tests live
    assert "from calc.stats import" in msg                # how to import the code (src/ layout stripped)
    assert "def test_" in msg and "assert" in msg         # a skeleton to fill in


def test_repro_block_handles_a_test_dir_and_a_package_init() -> None:
    msg = _blocked_edit_message({"tabulate/__init__.py": "x = 1\n", "test/test_input.py": "def test_a(): ...\n"},
                                "tabulate/__init__.py")
    assert "test/" in msg and "from tabulate import" in msg


# ---- 2. exploration limit: a hypothesis is required, re-reads are refused ---------------------

def _explore(n: int, prefix: str = "s") -> list[Any]:
    return [tool_msg("search_code", json.dumps({"pattern": f"{prefix}{i}"}), f"{prefix}{i}") for i in range(n)]


def test_exploration_limit_requires_a_hypothesis() -> None:
    """Baseline: every failure spent 11-23 of 25 steps exploring; both successes at most 10."""
    llm = FakeLLM(_explore(5) + [FINISH])
    Agent(llm, explore_limit=4).run("# Bug", FakeSandbox())
    res = _results(llm)
    assert not any(res[f"s{i}"].startswith("ERROR") for i in range(4))
    assert res["s4"].startswith("ERROR") and EXPLORE_BLOCK_MARK in res["s4"] and "hypothesis" in res["s4"]


def test_hypothesis_text_lets_exploration_continue() -> None:
    hyp = _with_text("Hypothesis: tenfn indexes mill[] directly instead of calling millfn().",
                     "search_code", {"pattern": "millfn"}, "s4")
    llm = FakeLLM(_explore(4) + [hyp, FINISH])
    Agent(llm, explore_limit=4).run("# Bug", FakeSandbox())
    assert not _results(llm)["s4"].startswith("ERROR")


def test_running_tests_resets_the_exploration_count() -> None:
    llm = FakeLLM(_explore(3) + [tool_msg("run_tests", "{}", "rt")] + _explore(3, "q") + [FINISH])
    Agent(llm, explore_limit=4).run("# Bug", FakeSandbox())
    assert not any(v.startswith("ERROR") for k, v in _results(llm).items() if k[0] in "sq")


def test_rereading_past_the_limit_is_refused_explicitly() -> None:
    sb = FakeSandbox({"m.py": "".join(f"x{i} = {i}\n" for i in range(50))})
    llm = FakeLLM(_explore(3) + [_read("m.py", 1, 20, "r1"), _read("m.py", 5, 10, "r2"), FINISH])
    Agent(llm, explore_limit=4).run("# Bug", sb)
    res = _results(llm)["r2"]
    assert res.startswith("ERROR") and "already read lines 5-10 of m.py at step 4" in res


# ---- 3. a failed fix shows what changed and asks for a revised theory ------------------------------

def _unlocked(outputs: list[CmdResult]) -> ScriptedTestsSandbox:
    return ScriptedTestsSandbox({"m.py": "x = 1\ny = 1\n", REPRO_FILE: "def test_r(): ...\n"}, outputs)


RUN_REPRO = tool_msg("run_tests", json.dumps({"target": REPRO_FILE}), "cr")
RERUN_REPRO = tool_msg("run_tests", json.dumps({"target": REPRO_FILE}), "cr2")


def test_failed_fix_compares_attempts_and_asks_for_a_new_theory() -> None:
    """Baseline: no run ever edited a second time after its first fix failed."""
    sb = _unlocked([_fail(f"{REPRO_FILE}::test_r"), _fail(f"{REPRO_FILE}::test_r"),
                    _fail("tests/test_a.py::test_x", "tests/test_b.py::test_y")])
    llm = FakeLLM([RUN_REPRO, SRC_EDIT, RERUN_REPRO, tool_msg("run_tests", "{}", "rs"), FINISH])
    Agent(llm).run("# Bug", sb)
    res = _results(llm)
    assert FIX_FAILED_MARK in res["cr2"] and "attempt 1" in res["cr2"] and "root-cause" in res["cr2"]
    assert f"still failing: {REPRO_FILE}::test_r" in res["cr2"]
    assert "newly failing: tests/test_a.py::test_x, tests/test_b.py::test_y" in res["rs"]
    assert f"now passing: {REPRO_FILE}::test_r" in res["rs"]


def test_next_edit_after_a_failed_fix_needs_a_revised_theory() -> None:
    sb = _unlocked([_fail(f"{REPRO_FILE}::test_r")])
    silent = tool_msg("edit_file", json.dumps({"path": "m.py", "old_str": "y = 1", "new_str": "y = 2"}), "ce2")
    theory = _with_text("My theory was wrong: y, not x, holds the size, so I am changing y instead.",
                        "edit_file", {"path": "m.py", "old_str": "y = 1", "new_str": "y = 2"}, "ce3")
    llm = FakeLLM([RUN_REPRO, SRC_EDIT, RERUN_REPRO, silent, theory, FINISH])
    Agent(llm).run("# Bug", sb)
    res = _results(llm)
    assert res["ce2"].startswith("ERROR") and "theory" in res["ce2"]  # a silent retry is refused
    assert res["ce3"].startswith("Edited m.py") and sb.files["m.py"] == "x = 2\ny = 2\n"


# ---- 4. finish is refused while the full suite fails, unless the agent gives up -----------------------

def test_finish_is_refused_while_the_suite_fails() -> None:
    llm = FakeLLM([_structured_finish(), _structured_finish(gave_up=True, call_id="cf2")])
    res = Agent(llm).run("# Bug", FakeSandbox(tests_pass=False))
    first = _results(llm)["cf"]
    assert first.startswith("ERROR") and "1 failed" in first and "gave_up" in first
    assert res.status == "finished" and res.gave_up and res.steps == 2


def test_finish_runs_the_suite_and_accepts_when_green() -> None:
    sb = FakeSandbox(tests_pass=True)
    res = Agent(FakeLLM([_structured_finish()])).run("# Bug", sb)
    assert res.status == "finished" and not res.gave_up and "pytest" in sb.commands


# ---- Day 7: cancel at a step boundary ------------------------------------------------------------------------

def test_should_stop_cancels_between_steps() -> None:
    calls = {"n": 0}
    llm = FakeLLM([tool_msg("list_files", "{}", f"c{i}") for i in range(10)])

    def stop() -> bool:
        calls["n"] += 1
        return calls["n"] > 3  # allow 3 LLM calls, then stop before the 4th

    res = Agent(llm, should_stop=stop).run("# Bug", FakeSandbox())
    assert res.status == "cancelled" and res.summary == "Cancelled by user." and res.steps == 3
    assert len(llm.sent) == 3


def test_no_should_stop_keeps_cli_behaviour() -> None:
    res = Agent(FakeLLM([tool_msg("list_files", "{}")]), max_steps=2).run("# Bug", FakeSandbox())
    assert res.status == "step_limit"


# ---- 5. finish is structured --------------------------------------------------------------------------------

def test_structured_finish_is_recorded() -> None:
    res = Agent(FakeLLM([_structured_finish()])).run("# Bug", FakeSandbox(tests_pass=True))
    assert res.finish == {"root_cause": "median used the upper middle element",
                          "fix_description": "average the two middle elements in calc/stats.py",
                          "test_evidence": "repro failed then passed; full suite passes", "gave_up": False}
    assert res.summary.startswith("Root cause: median used") and "\nFix: average" in res.summary


# ---- Day 11: the hypothesis can be a tool argument (models that never write reply text) -------------------

def test_a_reason_argument_counts_as_the_hypothesis() -> None:
    hyp = tool_msg("search_code", json.dumps({"pattern": "millfn",
                                              "reason": "tenfn indexes mill[] directly instead of calling millfn()"}), "s4")
    llm = FakeLLM(_explore(4) + [hyp, FINISH])
    Agent(llm, explore_limit=4).run("# Bug", FakeSandbox())
    assert not _results(llm)["s4"].startswith("ERROR")


def test_a_short_reason_does_not_count() -> None:
    llm = FakeLLM(_explore(4) + [tool_msg("search_code", json.dumps({"pattern": "x", "reason": "look"}), "s4"), FINISH])
    Agent(llm, explore_limit=4).run("# Bug", FakeSandbox())
    assert _results(llm)["s4"].startswith("ERROR") and "reason" in _results(llm)["s4"]


def test_a_revised_theory_in_the_edit_reason_unlocks_the_edit() -> None:
    sb = _unlocked([_fail(f"{REPRO_FILE}::test_r")])
    theory = tool_msg("edit_file", json.dumps({"path": "m.py", "old_str": "y = 1", "new_str": "y = 2",
                                               "reason": "my theory was wrong: y, not x, holds the size"}), "ce3")
    llm = FakeLLM([RUN_REPRO, SRC_EDIT, RERUN_REPRO, theory, FINISH])
    Agent(llm).run("# Bug", sb)
    assert _results(llm)["ce3"].startswith("Edited m.py") and sb.files["m.py"] == "x = 2\ny = 2\n"


def test_the_reason_is_shown_as_the_steps_text_and_not_passed_to_the_tool() -> None:
    seen: list[str] = []
    call = tool_msg("read_file", json.dumps({"path": "m.py", "reason": "median uses the upper middle element"}), "r1")
    Agent(FakeLLM([call, FINISH]), on_event=lambda ev: seen.append(ev.text)).run("# Bug", FakeSandbox({"m.py": "x = 1\n"}))
    assert seen[0] == "median uses the upper middle element"
