"""Server-Sent Events for one run: replay from the DB after Last-Event-ID, then follow live.

Format per event:  id: <RunEvent.id>\\nevent: <status|step>\\ndata: <json>\\n\\n
A final `event: end` (no id) is sent once the run is finished and every event was sent.
A `: keep-alive` comment goes out while waiting, so proxies don't close the connection.
"""

from __future__ import annotations

import json
import time
from typing import Iterator

from sqlalchemy.engine import Engine
from sqlmodel import select

from autopilot.server.db import TERMINAL_STATUSES, Run, RunEvent, session


def format_event(event_id: int | None, kind: str, data: str) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {kind}\ndata: {data}\n\n"


def stream_events(engine: Engine, run_id: str, last_id: int, poll: float, keepalive: float) -> Iterator[str]:
    """Yield SSE text for run_id after last_id, until the run is finished."""
    last_sent = time.monotonic()
    while True:
        with session(engine) as s:
            # Run first, events second: every terminal status is committed together with its event,
            # so if the run was already finished at this read, its final event is in the query below.
            run = s.get(Run, run_id)
            events = s.exec(select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.id > last_id)
                            .order_by(RunEvent.id)).all()
        for ev in events:
            last_id = int(ev.id or last_id)
            last_sent = time.monotonic()
            yield format_event(ev.id, ev.type, ev.payload)
        if run is None or (run.status in TERMINAL_STATUSES and not events):
            status = run.status if run else "unknown"
            yield format_event(None, "end", json.dumps({"status": status, "last_event_id": last_id}))
            return
        if time.monotonic() - last_sent >= keepalive:
            last_sent = time.monotonic()
            yield ": keep-alive\n\n"
        time.sleep(poll)
