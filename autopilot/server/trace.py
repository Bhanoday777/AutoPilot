"""A run's step trace: one character per step, so lists can draw each run's shape without its steps.

  e  explore (read, search, list, a command that worked)   w  write (edit or create a file)
  r  refused by a guardrail or a bad call                  f  tests or a command failed
  p  tests passed                                          d  done (finish accepted)
  n  a reply with no tool call                             |  a new attempt starts
"""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import func
from sqlalchemy.engine import Engine
from sqlmodel import select

from autopilot.server.db import Step, session

WRITE_TOOLS = ("edit_file", "create_file")


def step_kind(tool: str | None, result: str) -> str:
    """The trace character for one step, from its tool and the start of its result."""
    if tool is None:
        return "d" if result.startswith("(accepted as finish") else "n"
    if result.startswith("ERROR"):
        return "r"
    if tool == "finish":
        return "d"
    if tool == "run_tests":
        return "p" if result.startswith("exit_code=0") else "f"
    if tool == "run_command" and result.startswith("exit_code=") and not result.startswith("exit_code=0"):
        return "f"
    return "w" if tool in WRITE_TOOLS else "e"


def traces(engine: Engine, run_ids: list[str]) -> dict[str, str]:
    """Traces for several runs in one query (only the first characters of each result are read)."""
    if not run_ids:
        return {}
    out: dict[str, list[str]] = defaultdict(list)
    last_attempt: dict[str, int] = {}
    with session(engine) as s:
        rows = s.exec(select(Step.run_id, Step.tool, func.substr(Step.result, 1, 24), Step.attempt)
                      .where(Step.run_id.in_(run_ids))  # type: ignore[attr-defined]
                      .order_by(Step.run_id, Step.id)).all()
    for run_id, tool, head, attempt in rows:
        attempt = attempt or 1
        if run_id in last_attempt and attempt != last_attempt[run_id]:
            out[run_id].append("|")
        last_attempt[run_id] = attempt
        out[run_id].append(step_kind(tool, head or ""))
    return {k: "".join(v) for k, v in out.items()}
