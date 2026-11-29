"""Keep secrets and local paths out of everything the server returns, logs or exports."""

from __future__ import annotations

import os
import re
from typing import Any

from autopilot.config import PROJECT_ROOT

MASK = "***"
_SECRET_ENV_SUFFIXES = ("_API_KEY", "_TOKEN", "_SECRET")
_TOKEN_PATTERNS = [
    re.compile(r"gsk_[A-Za-z0-9_]{8,}"),          # Groq
    re.compile(r"sk-or-[A-Za-z0-9-]{8,}"),         # OpenRouter
    re.compile(r"github_pat_[A-Za-z0-9_]{8,}"),    # GitHub fine-grained
    re.compile(r"gh[pousr]_[A-Za-z0-9]{12,}"),     # GitHub classic / app tokens
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),         # Google
]
_ORG_RE = re.compile(r"\borg_[A-Za-z0-9]{10,}")
_PATH_CHARS = r"[^\s'\"`<>|]*"
# Separators may be doubled: str(OSError) and repr() print Windows paths as C:\\Users\\...
_SEP = r"[\\/]+"
_HOME_PATH_RE = re.compile(r"(?:[A-Za-z]:" + _SEP + r"(?:Users|home)" + _SEP + r"|/(?:home|Users)/)" + _PATH_CHARS,
                           re.IGNORECASE)


def _project_root_re() -> re.Pattern[str]:
    root = str(PROJECT_ROOT).rstrip("\\/")
    parts = [re.escape(p) for p in re.split(r"[\\/]+", root)]
    return re.compile(_SEP.join(parts) + r"(?:" + _SEP + r"(" + _PATH_CHARS + r"))?", re.IGNORECASE)


_ROOT_RE = _project_root_re()


def _secret_values() -> list[str]:
    return sorted({v for k, v in os.environ.items()
                   if k.upper().endswith(_SECRET_ENV_SUFFIXES) and v and len(v) >= 8}, key=len, reverse=True)


def redact(text: str) -> str:
    """Mask known secrets, make project paths repo-relative, and strip other home-directory paths."""
    if not text:
        return text
    for secret in _secret_values():
        text = text.replace(secret, MASK)
    for pattern in _TOKEN_PATTERNS:
        text = pattern.sub(MASK, text)
    text = _ORG_RE.sub("org_***", text)
    text = _ROOT_RE.sub(lambda m: re.sub(r"[\\/]+", "/", m.group(1) or "."), text)
    return _HOME_PATH_RE.sub(lambda m: "<local>/" + re.split(r"[\\/]+", m.group(0).rstrip("\\/"))[-1], text)


def redact_obj(obj: Any) -> Any:
    """redact() every string inside nested dicts/lists/tuples."""
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {k: redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact_obj(v) for v in obj]
    return obj
