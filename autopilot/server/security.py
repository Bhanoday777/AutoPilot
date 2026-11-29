"""Bearer-token auth for mutating routes, a request size limit, and CORS."""

from __future__ import annotations

import logging
import secrets
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from autopilot.server.errors import APIError, error_response
from autopilot.server.redact import redact
from autopilot.server.settings import Settings

TOKEN_ENV = "AUTOPILOT_API_TOKEN"
log = logging.getLogger("autopilot.server")


def require_token(request: Request) -> None:
    """FastAPI dependency: every POST route uses it."""
    expected = request.app.state.settings.token
    header = request.headers.get("authorization", "")
    scheme, _, given = header.partition(" ")
    if not expected or scheme.lower() != "bearer" or not secrets.compare_digest(given.strip(), expected):
        raise APIError(401, "unauthorized", f"Send 'Authorization: Bearer <{TOKEN_ENV}>' to use this endpoint.")


class _BodyLimit(BaseHTTPMiddleware):
    def __init__(self, app: object, max_bytes: int) -> None:
        super().__init__(app)  # type: ignore[arg-type]
        self.max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > self.max_bytes:
            return error_response(413, "payload_too_large", f"Request body over {self.max_bytes} bytes.")
        if request.method in ("POST", "PUT", "PATCH"):
            body = await request.body()
            if len(body) > self.max_bytes:
                return error_response(413, "payload_too_large", f"Request body over {self.max_bytes} bytes.")
        try:
            return await call_next(request)
        except Exception as exc:  # noqa: BLE001 - answer here, inside CORS, and log one redacted line
            message = redact(f"{type(exc).__name__}: {exc}")
            log.error("unhandled error on %s %s: %s", request.method, request.url.path, message)
            return error_response(500, "internal_error", message)


def install_security(app: FastAPI, settings: Settings) -> None:
    app.add_middleware(_BodyLimit, max_bytes=settings.max_body_bytes)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
                       allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type", "Last-Event-ID"])


def ensure_token(env_path: Path, environ: dict[str, str]) -> str:
    """Return AUTOPILOT_API_TOKEN, generating it into .env on first start."""
    existing = environ.get(TOKEN_ENV, "").strip()
    if existing:
        return existing
    token = secrets.token_urlsafe(32)
    with env_path.open("a", encoding="utf-8") as fh:
        fh.write(f"\n# Day 7 API token (generated on first `serve`; send as 'Authorization: Bearer ...')\n"
                 f"{TOKEN_ENV}={token}\n")
    environ[TOKEN_ENV] = token
    return token
