"""The agent loop: LLM -> tool calls in the sandbox -> repeat until finish."""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from autopilot.llm import LLM, LLMError
from autopilot.prompts import (
    EXPLORE_BLOCK_MARK, EXPLORE_NUDGE, FINISH_REFUSED, FIX_FAILED_MARK, LOW_STEPS_WARNING, NUDGE, REPRO_TEST_PATH,
    SYSTEM_PROMPT, THEORY_REQUIRED, explore_block, fix_failed_note, repro_help, reread_block, task_prompt,
)
from autopilot.tools import (
    FINISH_FIELDS, TOOL_SCHEMAS, ToolError, as_bool, execute_tool, is_error, is_test_path, normalize_args,
    run_tests, safe_path,
)
from autopilot.trajectory import Trajectory

__all__ = ["Agent", "AgentResult", "StepEvent", "EXPLORE_BLOCK_MARK", "FIX_FAILED_MARK", "message_to_dict"]

EXPLORE_TOOLS = {"list_files", "read_file", "search_code"}
PROGRESS_TOOLS = {"edit_file", "create_file", "run_tests", "run_command"}  # reset the exploration count
DEFAULT_EXPLORE_LIMIT = 6  # baseline successes explored <= 10 of 25 steps; failures 11-23
MIN_THEORY_CHARS = 20  # an assistant reply this long counts as a stated hypothesis / theory
MAX_NUDGES = 2
ARG_KEEP_CHARS = 200  # string arguments longer than this are stubbed once their result is compacted
MIN_SUMMARY_CHARS = 20
FILE_CHANGING_TOOLS = {"edit_file", "create_file", "run_command"}
WARN_STEPS_LEFT = 3
REPEAT_MARK = "NOTE: you already read"
BROKEN_TEST_MARK = "NOTE: your change broke existing test(s)"
READ_WINDOW = 120  # read_file returns this many lines when end_line is omitted
_FAILED_RE = re.compile(r"^FAILED (\S+)", re.MULTILINE)
_FRAME_RE = re.compile(r"^(\S+\.py):(\d+): in (\w+)", re.MULTILINE)  # pytest --tb=short frames
FAILING_CODE_MAX_LINES = 40


@dataclass
class AgentResult:
    """Outcome of one agent run."""

    status: str  # "finished" | "step_limit" | "error"
    summary: str
    diff: str
    steps: int
    usage: dict[str, Any] = field(default_factory=dict)
    seconds: float = 0.0
    # Estimated prompt tokens per category, summed over all calls (see prompt_breakdown).
    token_breakdown: dict[str, int] = field(default_factory=dict)
    finish: dict[str, Any] | None = None  # structured finish: root_cause, fix_description, test_evidence, gave_up
    gave_up: bool = False

    def as_dict(self) -> dict[str, Any]:
        """Return the result as a plain dict."""
        return asdict(self)


@dataclass
class StepEvent:
    """One step, emitted to the UI callback."""

    step: int
    max_steps: int
    provider: str
    text: str
    tool: str | None
    args: dict[str, Any]
    result: str
    ok: bool
    tokens: dict[str, Any] | None = None  # set on the first event of each LLM call


BREAKDOWN_KEYS = ("system_prompt", "tool_schemas", "task", "tool_outputs", "history")


def prompt_breakdown(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> dict[str, int]:
    """Estimate (~4 chars/token) how a request's prompt splits into categories.

    history = the model's own earlier replies (text + tool-call arguments) and nudges.
    """
    chars = dict.fromkeys(BREAKDOWN_KEYS, 0)
    chars["tool_schemas"] = len(json.dumps(tools)) if tools else 0
    for i, msg in enumerate(messages):
        size = len(json.dumps(msg, default=str))
        if msg["role"] == "system":
            chars["system_prompt"] += size
        elif msg["role"] == "tool":
            chars["tool_outputs"] += size
        elif i == 1 and msg["role"] == "user":
            chars["task"] += size
        else:
            chars["history"] += size
    return {k: v // 4 for k, v in chars.items()}


def message_to_dict(msg: Any) -> dict[str, Any]:
    """Convert an SDK assistant message into a plain dict all three providers accept."""
    calls: list[dict[str, Any]] = []
    for tc in getattr(msg, "tool_calls", None) or []:
        args = tc.function.arguments
        if not isinstance(args, str):
            args = json.dumps(args or {})
        call: dict[str, Any] = {
            "id": tc.id or f"call_{uuid.uuid4().hex[:12]}",
            "type": "function",
            "function": {"name": tc.function.name, "arguments": args.strip() or "{}"},
        }
        # Gemini attaches thought signatures here; it needs them echoed back.
        extra = getattr(tc, "model_extra", None) or {}
        if "extra_content" in extra:
            call["extra_content"] = extra["extra_content"]
        calls.append(call)
    content = getattr(msg, "content", None) or None
    out: dict[str, Any] = {"role": "assistant", "content": content if (content or calls) else ""}
    if calls:
        out["tool_calls"] = calls
    return out


def _reason(args: dict[str, Any] | str) -> str:
    """The hypothesis given as a tool argument (`reason`, or a common alias), if any."""
    if not isinstance(args, dict):
        return ""
    for key in ("reason", "hypothesis", "theory", "why"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _parse_args(raw: str) -> dict[str, Any] | str:
    try:
        parsed = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        return raw  # execute_tool turns this into a clear error for the model
    return parsed if isinstance(parsed, dict) else raw


def _stub_long_args(raw: str) -> str:
    """Shorten long string values in a JSON arguments string, keeping it valid JSON."""
    try:
        args = json.loads(raw)
    except json.JSONDecodeError:
        return raw if len(raw) <= ARG_KEEP_CHARS else json.dumps({"raw": f"[{len(raw)} chars omitted]"})
    if not isinstance(args, dict):
        return raw
    changed = False
    for key, val in args.items():
        if isinstance(val, str) and len(val) > ARG_KEEP_CHARS:
            args[key] = f"[{len(val)} chars omitted]"
            changed = True
    return json.dumps(args) if changed else raw


def _source_edit_path(name: str, args: dict[str, Any] | str) -> str | None:
    """The path of an edit_file call on a non-test file, else None."""
    if name != "edit_file" or not isinstance(args, dict):
        return None
    try:
        path = safe_path(str(args.get("path") or args.get("file_path") or ""))
    except ToolError:
        return None  # let the tool report the bad path
    return None if is_test_path(path) else path


def _tests_dir(sandbox: Any) -> str:
    """Where the repo keeps its tests (tests/ or test/)."""
    return next((d for d in ("tests", "test") if sandbox.exists(d)), "tests")


def _needs_repro_first(name: str, args: dict[str, Any] | str, sandbox: Any) -> str | None:
    """Refuse source edits until the repro test has been seen failing, explaining how to write it.

    Baseline: inflect-242 and tabulate-267 found the right line, were blocked by a one-line
    message, and never wrote the repro test in the remaining ~20 steps.
    """
    path = _source_edit_path(name, args)
    return None if path is None else repro_help(path, _tests_dir(sandbox))


def _failing_ids(result: str) -> set[str]:
    """Failing test ids from a run_tests result (a placeholder if pytest named none)."""
    ids = set(_FAILED_RE.findall(result))
    return ids or {"(tests failed; see output)"}


def _next_action(repro_created: bool, repro_failed: bool, source_edited: bool) -> str:
    if not repro_created:
        return f"create_file {REPRO_TEST_PATH} with a failing test from the issue's example"
    if repro_failed and not source_edited:
        return "make the source edit your hypothesis points to"
    return "run the tests"


def _repro_seen_failing(target: str, result: str) -> bool:
    """True if a test run shows the repro test failing (exit 1 = tests ran and failed)."""
    if not result.startswith("exit_code=1"):
        return False
    return target.startswith(REPRO_TEST_PATH) or (not target and REPRO_TEST_PATH in result)


def _repro_command_failed(args: dict[str, Any], result: str) -> bool:
    """True if run_command ran the repro test file (pytest or plain python) and it failed.

    Round 2: a model reproduced the bug with `python3 tests/test_autopilot_repro.py`
    instead of run_tests, which left source edits locked.
    """
    command = str(args.get("command") or "")
    runs_python = command.split(maxsplit=1)[:1] in (["python"], ["python3"], ["pytest"])
    return runs_python and REPRO_TEST_PATH in command and result.startswith("exit_code=1")


class _ReadLog:
    """Remembers which line ranges were read, so re-reading unchanged code can be flagged.

    Round 3: semver-484 re-read the same ranges of version.py up to four times and made its
    first edit on its last step. The content is still returned (old outputs get compacted,
    so a re-read can be legitimate), but with a note that pushes the agent to act.
    """

    def __init__(self) -> None:
        self.reads: dict[str, list[tuple[int, int, int]]] = {}  # path -> (start, end, step)

    @staticmethod
    def _range(args: dict[str, Any] | str) -> tuple[str, int, int] | None:
        try:
            a = normalize_args("read_file", args) if isinstance(args, dict) else None
            if a is None:
                return None
            path = safe_path(str(a.get("path") or ""))
            start = max(1, int(a.get("start_line") or 1))
            return path, start, int(a.get("end_line") or start + READ_WINDOW - 1)
        except (ToolError, TypeError, ValueError):
            return None

    def earlier(self, args: dict[str, Any] | str) -> tuple[str, int, int, int] | None:
        """(path, start, end, step) if these lines were already read and are unchanged."""
        rng = self._range(args)
        if rng is None:
            return None
        path, start, end = rng
        step = next((n for s, e, n in self.reads.get(path, []) if s <= start and end <= e), None)
        return None if step is None else (path, start, end, step)

    def note(self, args: dict[str, Any] | str, step: int) -> str | None:
        rng = self._range(args)
        if rng is None:
            return None
        seen = self.earlier(args)
        self.reads.setdefault(rng[0], []).append((rng[1], rng[2], step))
        if seen is None:
            return None
        path, start, end, earlier = seen
        return (f"{REPEAT_MARK} lines {start}-{end} of {path} at step {earlier} and the file has not "
                "changed since. Stop re-reading: write or run the repro test, or make an edit.")

    def changed(self, path: str | None) -> None:
        """Forget reads of a changed file (None = anything may have changed)."""
        if path is None:
            self.reads.clear()
        else:
            self.reads.pop(path, None)


def _failing_test_code(result: str, sandbox: Any) -> str | None:
    """Code of the test function where the first failing assertion sits, with that line marked.

    Round 4: cachetools-405's FAILED ids pointed at a 9-line file (the test is inherited); the
    real check was in a helper in tests/__init__.py that only the traceback named. Two models
    searched for it and ran out of steps, so show it directly.
    """
    frames = [(p, int(n), f) for p, n, f in _FRAME_RE.findall(result)
              if is_test_path(p) and not p.startswith(REPRO_TEST_PATH)]
    if not frames:
        return None
    path, lineno, func = frames[-1]  # deepest test frame = where the assertion failed
    try:
        lines = sandbox.read_text(path).replace("\r\n", "\n").splitlines()
    except (FileNotFoundError, OSError):
        return None
    if not 1 <= lineno <= len(lines):
        return None
    start = next((i for i in range(lineno - 1, -1, -1)
                  if re.match(rf"\s*(async\s+)?def {re.escape(func)}\b", lines[i])), None)
    if start is None:
        return None
    indent = len(lines[start]) - len(lines[start].lstrip())
    end = start + 1
    while end < len(lines) and end - start < FAILING_CODE_MAX_LINES:
        text = lines[end]
        if text.strip() and len(text) - len(text.lstrip()) <= indent:
            break
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    body = "\n".join(f"{'>>' if i + 1 == lineno else '  '} {i + 1:>4}  {lines[i]}" for i in range(start, end))
    return f"The failing check is {func}() in {path} (line {lineno}, marked >>):\n{body}"


def _broken_tests_note(result: str, sandbox: Any = None) -> str | None:
    """Name existing tests that fail in a full-suite run (the repro test is not one of them)."""
    broken = [t for t in _FAILED_RE.findall(result) if not t.startswith(REPRO_TEST_PATH)]
    if not broken:
        return None
    more = f" (+{len(broken) - 5} more)" if len(broken) > 5 else ""
    note = (f"{BROKEN_TEST_MARK}: {', '.join(broken[:5])}{more}. Their expected values are requirements: "
            "change your fix so these tests and the repro pass. Never edit existing tests.")
    code = _failing_test_code(result, sandbox) if sandbox is not None else None
    return f"{note}\n{code}" if code else note


def _changed_path(name: str, args: dict[str, Any]) -> str | None:
    try:
        return safe_path(str(args.get("path") or args.get("file_path") or ""))
    except ToolError:
        return None


def _status_of(name: str, result: str) -> str:
    if result.startswith("exit_code="):
        return "exit=" + result.split("\n", 1)[0].split("=", 1)[1]
    return "error" if is_error(result) else "ok"


@dataclass
class _RunState:
    """What the loop knows about the run so far (drives the guardrails)."""

    suite_green: bool = False      # full suite passed and nothing has changed since
    repro_failed: bool = False     # the repro test has been seen failing
    repro_created: bool = False
    source_edited: bool = False
    explore_nudged: bool = False
    explore_streak: int = 0        # list/read/search calls since the last edit or test run
    fix_attempts: int = 0          # source edits applied
    last_failing: set[str] = field(default_factory=set)        # ids failing in the latest failed run
    failing_before_fix: set[str] = field(default_factory=set)  # ids failing just before the latest edit
    awaiting_theory: bool = False  # a fix failed; the next source edit needs a stated theory
    read_log: _ReadLog = field(default_factory=_ReadLog)

    def next_action(self) -> str:
        return _next_action(self.repro_created, self.repro_failed, self.source_edited)


class Agent:
    """Runs the reproduce -> fix -> verify loop against a Sandbox."""

    def __init__(
        self,
        llm: LLM | None = None,
        max_steps: int = 25,
        keep_full_results: int = 4,
        trajectory: Trajectory | None = None,
        on_event: Callable[[StepEvent], None] | None = None,
        require_repro: bool = True,
        explore_limit: int = DEFAULT_EXPLORE_LIMIT,
        should_stop: Callable[[], bool] | None = None,
    ) -> None:
        self.llm = llm or LLM()
        self.require_repro = require_repro
        self.max_steps = max_steps
        self.keep_full_results = keep_full_results
        self.trajectory = trajectory
        self.on_event = on_event
        self.explore_limit = explore_limit
        self.should_stop = should_stop  # Day 7: the server's cancel button; the CLI never sets it

    def run(self, issue_text: str, sandbox: Any) -> AgentResult:
        """Run the agent on an issue until finish, the step limit, or an LLM failure."""
        start = time.monotonic()
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": task_prompt(issue_text, self.max_steps)},
        ]
        tool_log: list[tuple[int, str, str]] = []  # (message index, tool name, status)
        status, summary, steps, nudges = "step_limit", "", 0, 0
        finish_report: dict[str, Any] | None = None
        breakdown_total = dict.fromkeys(BREAKDOWN_KEYS, 0)
        st = _RunState(repro_failed=not self.require_repro)
        nudge_step = max(3, self.max_steps // 3)  # steps allowed before a repro test exists

        while steps < self.max_steps:
            if self.should_stop is not None and self.should_stop():
                status, summary = "cancelled", "Cancelled by user."
                break
            self._compact(messages, tool_log)
            estimate = prompt_breakdown(messages, TOOL_SCHEMAS)
            try:
                msg, provider = self.llm.chat(messages, tools=TOOL_SCHEMAS)
            except LLMError as exc:
                status, summary = "error", str(exc)
                break
            steps += 1
            for key, val in estimate.items():
                breakdown_total[key] += val
            prompt_tokens, completion_tokens = getattr(self.llm, "last_usage", (0, 0))
            tokens = {"prompt": prompt_tokens, "completion": completion_tokens, "estimate": estimate}
            assistant = message_to_dict(msg)
            text = (assistant.get("content") or "").strip()
            calls = assistant.get("tool_calls", [])

            if not calls:
                if st.suite_green and len(text) >= MIN_SUMMARY_CHARS:
                    # The model wrote its summary as text instead of calling finish. The full
                    # suite already passed with no changes since, so accept it rather than
                    # spending another call (and free-tier tokens) on a nudge.
                    self._emit(steps, provider, text, None, {},
                               "(accepted as finish: full suite passed, no changes since)", True, tokens)
                    status, summary = "finished", text
                    break
                self._emit(steps, provider, text, None, {}, "(no tool call)", False, tokens)
                if nudges >= MAX_NUDGES:
                    status, summary = "error", "Model stopped calling tools. Last reply: " + text[:500]
                    break
                nudges += 1
                if text:
                    messages.append(assistant)
                messages.append({"role": "user", "content": NUDGE})
                continue

            nudges = 0
            messages.append(assistant)
            finished = False
            for i, call in enumerate(calls):
                name = call["function"]["name"]
                args = _parse_args(call["function"]["arguments"])
                blocked = self._guard(name, args, text, st, sandbox)
                result = blocked or execute_tool(sandbox, name, args)
                report = None
                if name == "finish" and not is_error(result):
                    result, report = self._check_finish(args, result, st, sandbox)
                if not blocked:
                    note = self._after(name, args, result, steps, st, sandbox)
                    if note:
                        result = f"{result}\n\n{note}"
                messages.append({"role": "tool", "tool_call_id": call["id"], "name": name, "content": result})
                tool_log.append((len(messages) - 1, name, _status_of(name, result)))
                shown_args = args if isinstance(args, dict) else {"raw": args}
                said = text if i == 0 and text else _reason(args)  # the reply, or the call's reason
                self._emit(steps, provider, said, name, shown_args, result,
                           not is_error(result), tokens if i == 0 else None)
                if report is not None:
                    finished, finish_report, summary = True, report, _finish_summary(report)
            if finished:
                status = "finished"
                break
            if not st.repro_created and not st.explore_nudged and steps >= nudge_step:
                st.explore_nudged = True
                messages.append({"role": "user", "content": EXPLORE_NUDGE})
            if self.max_steps - steps == WARN_STEPS_LEFT:
                messages.append({"role": "user", "content": LOW_STEPS_WARNING.format(n=WARN_STEPS_LEFT)})

        if status == "step_limit":
            summary = f"Step limit ({self.max_steps}) reached without calling finish."
        return AgentResult(
            status=status,
            summary=summary,
            diff=sandbox.diff().output,
            steps=steps,
            usage=self.llm.usage.as_dict(),
            seconds=round(time.monotonic() - start, 1),
            token_breakdown=breakdown_total,
            finish=finish_report,
            gave_up=bool(finish_report and finish_report["gave_up"]),
        )

    # ---- guardrails ----------------------------------------------------------------------------

    def _guard(self, name: str, args: dict[str, Any] | str, text: str, st: _RunState, sandbox: Any) -> str | None:
        """Refuse a call before it runs: an error string, or None to let it run."""
        if not st.repro_failed:
            blocked = _needs_repro_first(name, args, sandbox)
            if blocked:
                return blocked
        has_theory = len(text) >= MIN_THEORY_CHARS or len(_reason(args)) >= MIN_THEORY_CHARS
        if st.awaiting_theory and _source_edit_path(name, args) and not has_theory:
            return THEORY_REQUIRED
        if name in EXPLORE_TOOLS and st.explore_streak >= self.explore_limit:
            seen = st.read_log.earlier(args) if name == "read_file" else None
            if seen:  # re-reading unchanged lines past the limit is never useful
                path, lo, hi, step = seen
                return reread_block(path, lo, hi, step, st.next_action())
            if not has_theory:
                return explore_block(st.explore_streak, st.next_action())
        return None

    def _after(self, name: str, args: dict[str, Any] | str, result: str, step: int, st: _RunState,
               sandbox: Any) -> str | None:
        """Update the run state after a call ran, and return a note to append to its output."""
        shown = args if isinstance(args, dict) else {}
        ok = not result.startswith("ERROR")
        if name in EXPLORE_TOOLS:
            st.explore_streak += 1
            return st.read_log.note(args, step) if name == "read_file" and not is_error(result) else None
        if name in PROGRESS_TOOLS and ok:
            st.explore_streak = 0

        if name == "run_tests":
            target = str(shown.get("target") or "").strip()
            if not target:
                st.suite_green = result.startswith("exit_code=0")
            st.repro_failed = st.repro_failed or _repro_seen_failing(target, result)
            if result.startswith("exit_code=0"):
                st.awaiting_theory = False
                st.last_failing = set()
                return None
            failing = _failing_ids(result)
            notes: list[str | None] = []
            if st.source_edited:
                if not target:
                    notes.append(_broken_tests_note(result, sandbox))
                notes.append(self._fix_failed(failing, target, st))
            st.last_failing = failing
            return "\n\n".join(n for n in notes if n) or None

        if name in FILE_CHANGING_TOOLS and ok:
            st.suite_green = False
            changed = None if name == "run_command" else _changed_path(name, shown)
            st.read_log.changed(changed)
            if changed == REPRO_TEST_PATH:
                st.repro_created = True
            elif name == "edit_file" and changed and not is_test_path(changed):
                st.source_edited = True
                st.fix_attempts += 1
                st.failing_before_fix = set(st.last_failing)
                st.awaiting_theory = False
            if name == "run_command":
                st.repro_failed = st.repro_failed or _repro_command_failed(shown, result)
        return None

    @staticmethod
    def _fix_failed(failing: set[str], target: str, st: _RunState) -> str:
        """Compare the failures with those just before the latest edit, and ask for a new theory."""
        before = st.failing_before_fix
        if target:  # a targeted run only says something about that target
            prefix = target.split("::")[0]
            before = {t for t in before if t.startswith(prefix)}
        st.awaiting_theory = True
        return fix_failed_note(st.fix_attempts, sorted(failing & before), sorted(failing - before),
                               sorted(before - failing))

    @staticmethod
    def _check_finish(args: dict[str, Any] | str, result: str, st: _RunState,
                      sandbox: Any) -> tuple[str, dict[str, Any] | None]:
        """Accept finish only on a green full suite, unless the agent explicitly gives up."""
        fields = normalize_args("finish", args) if isinstance(args, dict) else {}
        report: dict[str, Any] = {k: str(fields.get(k, "")).strip() for k in FINISH_FIELDS}
        report["gave_up"] = as_bool(fields.get("gave_up", False))
        if report["gave_up"]:
            return result, report
        suite = run_tests(sandbox)
        st.suite_green = suite.startswith("exit_code=0")
        if not st.suite_green:
            return FINISH_REFUSED + suite, None
        return result, report


    def _compact(self, messages: list[dict[str, Any]], tool_log: list[tuple[int, str, str]]) -> None:
        """Replace all but the last N tool outputs with a one-line summary, and stub the
        long arguments (file contents, edit text) of the calls that produced them."""
        cutoff = len(tool_log) - self.keep_full_results
        old_ids: set[str] = set()
        for idx, name, status in tool_log[: max(cutoff, 0)]:
            messages[idx]["content"] = f"[output of {name} truncated, {status}]"
            old_ids.add(messages[idx]["tool_call_id"])
        if not old_ids:
            return
        for msg in messages:
            for call in msg.get("tool_calls") or []:
                # Gemini-signed calls must be echoed back unmodified, so leave those alone.
                if call["id"] in old_ids and "extra_content" not in call:
                    call["function"]["arguments"] = _stub_long_args(call["function"]["arguments"])

    def _emit(self, step: int, provider: str, text: str, tool: str | None,
              args: dict[str, Any], result: str, ok: bool, tokens: dict[str, Any] | None = None) -> None:
        if self.trajectory:
            self.trajectory.add_step(step, provider, text, tool, args, result, ok, tokens)
        if self.on_event:
            self.on_event(StepEvent(step, self.max_steps, provider, text, tool, args, result, ok, tokens))


def _finish_summary(report: dict[str, Any]) -> str:
    """The structured finish as labelled text (also read by the PR builder for older runs)."""
    text = (f"Root cause: {report['root_cause']}\nFix: {report['fix_description']}\n"
            f"Test evidence: {report['test_evidence']}")
    return text + ("\n(The agent gave up.)" if report["gave_up"] else "")
