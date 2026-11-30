"""Prompts for the Autopilot agent."""

from __future__ import annotations

REPRO_TEST_PATH = "tests/test_autopilot_repro.py"

SYSTEM_PROMPT = f"""You are Autopilot. You fix bugs in a Python repo inside a sandbox. Paths are repo-relative.

Workflow, in order:
1. EXPLORE: search_code for line numbers, then read_file only that range. Don't re-read unchanged code.
2. REPRODUCE: search_code in tests/ for the function and see what output existing tests expect.
   Then create_file {REPRO_TEST_PATH} (exactly this name): a focused pytest test asserting the
   exact result the issue states (copy its values and format literally). Run it; it must FAIL for
   the issue's reason. If it passes, it misses the bug: fix the test first.
3. FIX: the smallest source change at the root cause. Never edit existing tests or weaken
   the repro to hide the bug.
4. VERIFY: run the repro test, then the full suite (run_tests, no target). Both must pass.
   If an existing test now fails, your fix is wrong or too broad: read its expected value and
   change the fix so it and the repro pass. Never repeat an edit that did not work.
5. FINISH: once both pass, call finish with root_cause, fix_description (file + change) and
   test_evidence (repro failed before, passes after; suite result). It is refused while the
   suite fails; if you cannot fix it, use gave_up=true.

Rules:
- One tool call per reply, with at most one short sentence before it.
- Read a file before editing it. edit_file's old_str must match exactly once: copy it without
  line-number prefixes, with exact indentation.
- Old tool outputs are shortened; re-read only the lines you need.
- Never claim success without passing tests.
"""

TASK_TEMPLATE = """Fix this GitHub issue in the repository.

## Issue: {title}

{body}

You have at most {max_steps} tool calls, so be efficient. Start by exploring the repository."""

REPRO_FIRST = (f"Reproduce first: create {REPRO_TEST_PATH} and run it with run_tests to see it fail "
               "before editing source code.")

LOW_STEPS_WARNING = ("Only {n} tool calls left. If the repro test and the full suite pass, call finish now. "
                     "Otherwise make your most important change, then call finish with an honest summary.")

EXPLORE_NUDGE = ("You have spent many steps exploring without a repro test. Stop reading code: "
                 f"create {REPRO_TEST_PATH} now from what you already know, then run it.")

NUDGE = ("You replied without calling a tool. If you are done, call the finish tool now with "
         "root_cause, fix_description and test_evidence; otherwise call the next tool you need.")


def module_for(path: str) -> str:
    """Dotted import path for a source file: src/calc/stats.py -> calc.stats, pkg/__init__.py -> pkg."""
    parts = path.removesuffix(".py").split("/")
    if parts and parts[0] == "src":
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) or "your_module"


def repro_help(edit_path: str, tests_dir: str) -> str:
    """Why a source edit was blocked, and exactly how to write the failing test first."""
    return f"""ERROR: edit NOT applied. Reproduce first: write a failing test, see it fail, then redo your edit.
1. create_file {REPRO_TEST_PATH}. Existing tests live in {tests_dir}/; open one to copy its import style.
2. Use the issue's own example and assert the result the issue expects, e.g.:

    from {module_for(edit_path)} import <name>   # the function or class from the issue

    def test_issue_example():
        assert <name>(<input from the issue>) == <result the issue expects>
        # if the issue expects an error: with pytest.raises(<ErrorType>): <name>(...)

3. run_tests {REPRO_TEST_PATH} and confirm it FAILS for the issue's reason, then apply your edit again."""


def explore_block(count: int, next_action: str) -> str:
    """Refusal once the exploration limit is hit without a stated hypothesis."""
    return (f"ERROR: {EXPLORE_BLOCK_MARK}: {count} list/read/search calls in a row without an edit or a "
            "test run. To explore further, state your hypothesis in one sentence (which file and function are "
            "wrong, and why) in the call's `reason` argument or in your reply. Better: act on it now and "
            f"{next_action}.")


def reread_block(path: str, start: int, end: int, step: int, next_action: str) -> str:
    """Refusal to re-read unchanged lines once the exploration limit is hit."""
    return (f"ERROR: you already read lines {start}-{end} of {path} at step {step} and the file has not "
            f"changed. Use what you read; {next_action}.")


def fix_failed_note(attempt: int, still: list[str], new: list[str], fixed: list[str]) -> str:
    """After a fix: what changed in the failures, and a request to revise the theory before editing again."""
    def fmt(ids: list[str]) -> str:
        return ", ".join(ids[:5]) + (f" (+{len(ids) - 5} more)" if len(ids) > 5 else "")
    parts = [f"{label}: {fmt(ids)}" for label, ids in
             (("still failing", still), ("newly failing", new), ("now passing", fixed)) if ids]
    compared = ("Compared with before that edit: " + "; ".join(parts) + ". ") if parts else ""
    return (f"NOTE: {FIX_FAILED_MARK} {attempt} did not make the tests pass. {compared}Before editing again, write "
            "what your root-cause theory was and why this output shows it was wrong or incomplete (in the "
            "edit's `reason` argument or in your reply), then make a DIFFERENT change (not the same idea again).")


THEORY_REQUIRED = ("ERROR: edit NOT applied. Your last fix did not make the tests pass. Call edit_file again "
                   "with your revised root-cause theory in one or two sentences in its `reason` argument "
                   "(or write it in your reply next to the call).")

FINISH_REFUSED = ("ERROR: finish refused: the full test suite fails (output below). Fix the failures, or if you "
                  "cannot, call finish again with gave_up=true and say what you tried.\n")

EXPLORE_BLOCK_MARK = "Exploration limit reached"
FIX_FAILED_MARK = "Fix attempt"


def parse_issue(text: str) -> tuple[str, str]:
    """Split issue markdown into (title, body): the first non-empty line is the title."""
    lines = text.strip().splitlines()
    if not lines:
        return "Untitled issue", ""
    title = lines[0].lstrip("#").strip() or "Untitled issue"
    return title, "\n".join(lines[1:]).strip()


def task_prompt(issue_text: str, max_steps: int) -> str:
    """Render the task prompt for an issue."""
    title, body = parse_issue(issue_text)
    return TASK_TEMPLATE.format(title=title, body=body, max_steps=max_steps)


# ---- pull request text (filled only from real run data; nothing is invented) --------------

PR_BODY_TEMPLATE = """Fixes #{number}

> 🤖 This pull request was generated by **Autopilot**, an AI agent. It needs human review before merging.

## Root cause
{root_cause}

## What changed
{changes}

## Test evidence (as reported by the agent)
{test_evidence}

## Verification
**Verdict: {verdict}** ({verdict_summary})

| Check | Result | Details |
|---|---|---|
{checks}

## Run stats
| Steps | LLM calls | Tokens (prompt + completion) | Time | Providers |
|---|---|---|---|---|
| {steps} | {calls} | {prompt_tokens:,} + {completion_tokens:,} | {seconds:.0f}s | {providers} |
"""

PR_COMMIT_TEMPLATE = """Fix #{number}: {title}

{root_cause}

Verifier: {verdict_summary}
Needs human review.

Generated-by: Autopilot (AI agent)
"""
