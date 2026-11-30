"""Write the backend's OpenAPI schema to web/src/api/openapi.json.

Run from anywhere: python web/scripts/export_openapi.py
Builds the app against a throwaway in-memory database; nothing is started or served.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))  # so autopilot.* imports without installing the package

from autopilot.server.app import create_app  # noqa: E402
from autopilot.server.db import make_engine  # noqa: E402
from autopilot.server.settings import Settings  # noqa: E402
from autopilot.server.worker import Worker  # noqa: E402

OUT = ROOT / "web" / "src" / "api" / "openapi.json"

if __name__ == "__main__":
    engine = make_engine("sqlite://")
    app = create_app(engine, Worker(engine), Settings(token="unused"))
    OUT.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT).as_posix()}")
