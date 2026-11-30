"""Serve the built web app (web/dist) from the API, so one process and one URL run everything.

Files under dist/ are served as they are; any other non-API path gets index.html, so the app's own
routes (/runs/<id>, /evals/compare, ...) work on reload. Paths can't escape dist/.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from autopilot.server.errors import APIError

IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}  # hashed file names under assets/
NO_CACHE = {"Cache-Control": "no-cache"}


def install_web(app: FastAPI, dist: Path) -> None:
    root = dist.resolve()
    index = root / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise APIError(404, "not_found", "No such API endpoint.")
        if path:
            target = (root / path).resolve()
            if target.is_file() and target.is_relative_to(root):
                return FileResponse(target, headers=IMMUTABLE if path.startswith("assets/") else NO_CACHE)
        return FileResponse(index, headers=NO_CACHE)
