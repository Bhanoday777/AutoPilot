"""export-demo: a static, read-only JSON snapshot in exactly the shapes the API returns.

Every file is produced by calling the real API routes in-process (no network, no worker), so
the Day 8 frontend's demo mode reads the same shapes, with the same redaction, as live mode.
Only runs listed in the featured-runs file are exported.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from autopilot.config import PROJECT_ROOT
from autopilot.server.app import create_app
from autopilot.server.pipeline import JobOutcome
from autopilot.server.redact import redact_obj
from autopilot.server.settings import Settings
from autopilot.server.worker import Worker

FEATURED_FILE = PROJECT_ROOT / "demo" / "featured.json"


def load_featured(path: Path = FEATURED_FILE) -> list[str]:
    """Run ids from {"runs": [...]}."""
    return [str(r) for r in json.loads(path.read_text(encoding="utf-8")).get("runs", [])]


def _never_runs(*args: Any, **kwargs: Any) -> JobOutcome:
    raise RuntimeError("the demo export never runs jobs")


def export_demo(engine: Engine, out: Path, featured: list[str], root: Path = PROJECT_ROOT) -> list[Path]:
    """Write the snapshot to `out` and return the files written."""
    settings = Settings(root=root, token="", docker_check=lambda: (False, "demo mode (read-only)"))
    app = create_app(engine, Worker(engine, runner=_never_runs), settings)
    client = TestClient(app)  # no `with`: the lifespan (and so the worker) never starts
    written: list[Path] = []

    def save(rel: str, data: Any) -> None:
        path = out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(redact_obj(data), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(path)

    def get(url: str, **params: Any) -> Any | None:
        res = client.get(url, params=params or None)
        return res.json() if res.status_code == 200 else None

    save("health.json", get("/api/health"))
    runs = []
    for run_id in featured:
        run = get(f"/api/runs/{run_id}")
        if run is None:
            continue
        runs.append(run)
        save(f"runs/{run_id}.json", run)
        save(f"runs/{run_id}/steps.json", get(f"/api/runs/{run_id}/steps") or [])
        for name in ("diff", "verification"):
            data = get(f"/api/runs/{run_id}/{name}")
            if data is not None:
                save(f"runs/{run_id}/{name}.json", data)
    save("runs.json", {"items": runs, "total": len(runs), "limit": len(runs), "offset": 0})

    cases = get("/api/cases") or []
    save("cases.json", cases)
    for case in cases:
        save(f"cases/{case['id']}.json", case)

    evals = get("/api/evals") or []
    save("evals.json", evals)
    names = [e["name"] for e in evals]
    for name in names:
        data = get(f"/api/evals/{name}")
        if data is not None:
            save(f"evals/{name}.json", data)
    if {"baseline", "day6"} <= set(names):
        save("evals/compare-baseline-day6.json", get("/api/evals/compare", a="baseline", b="day6"))

    save("manifest.json", {"generated_at": datetime.now(timezone.utc).isoformat(), "read_only": True,
                           "runs": [r["id"] for r in runs], "evals": names,
                           "compare": ["baseline", "day6"] if {"baseline", "day6"} <= set(names) else None})
    return written
