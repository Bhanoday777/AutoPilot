"""Operational commands: `doctor` (is this machine ready?) and `cleanup` (old run folders)."""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from autopilot.config import PROJECT_ROOT, PROVIDERS, ConfigError, load_providers, load_sandbox
from autopilot.sandbox import BUILD_CMD

Level = Literal["ok", "warn", "fail"]


@dataclass
class Check:
    name: str
    level: Level
    detail: str
    fix: str = ""


def _docker() -> tuple[bool, str, object | None]:
    try:
        import docker

        client = docker.from_env(timeout=3)
        return True, str(client.version().get("Version", "unknown")), client
    except Exception as exc:  # noqa: BLE001 - any failure means "not reachable"
        return False, type(exc).__name__, None


def doctor_checks(root: Path = PROJECT_ROOT) -> list[Check]:
    """Everything a first run needs, in the order to fix it. Nothing here makes a network call
    except asking the local Docker daemon for its version and the sandbox image."""
    checks: list[Check] = []
    py = sys.version_info
    checks.append(Check("Python", "ok" if py >= (3, 11) else "fail", f"{py.major}.{py.minor}.{py.micro}",
                        "" if py >= (3, 11) else "Install Python 3.11 or newer."))

    env = root / ".env"
    checks.append(Check(".env file", "ok" if env.is_file() else "fail",
                        "found" if env.is_file() else "missing",
                        "" if env.is_file() else "Copy .env.example to .env and add at least one free LLM key."))

    try:
        providers = load_providers()
        names = ", ".join(p.name for p in providers)
        checks.append(Check("LLM providers", "ok" if providers else "fail", names or "no key set",
                            "" if providers else "Add a free key, e.g. GROQ_API_KEY (" + PROVIDERS["groq"].key_url + ")."))
    except ConfigError as exc:
        checks.append(Check("LLM providers", "fail", str(exc), "Fix PROVIDER_ORDER or the keys in .env."))

    ok, detail, client = _docker()
    checks.append(Check("Docker", "ok" if ok else "fail", f"engine {detail}" if ok else f"not reachable ({detail})",
                        "" if ok else "Start Docker Desktop, then run this again."))
    image = load_sandbox().image
    if client is not None:
        try:
            client.images.get(image)  # type: ignore[attr-defined]
            checks.append(Check("Sandbox image", "ok", image))
        except Exception:  # noqa: BLE001
            checks.append(Check("Sandbox image", "fail", f"{image} not built", f"From the project root: {BUILD_CMD}"))
    else:
        checks.append(Check("Sandbox image", "warn", "not checked (Docker is down)", "Start Docker, then run doctor again."))

    gh = bool(os.getenv("GITHUB_TOKEN", "").strip())
    checks.append(Check("GitHub token", "ok" if gh else "warn", "set" if gh else "not set",
                        "" if gh else "Needed to open PRs and watch repos: a fine-grained token in GITHUB_TOKEN."))
    owners = os.getenv("PR_ALLOWED_OWNERS", "").strip()
    checks.append(Check("Allowed owners", "ok" if owners else "warn", owners or "not set",
                        "" if owners else "Set PR_ALLOWED_OWNERS to the GitHub users/orgs Autopilot may work on."))
    token = bool(os.getenv("AUTOPILOT_API_TOKEN", "").strip())
    checks.append(Check("API token", "ok" if token else "warn", "set" if token else "not set yet",
                        "" if token else "Created in .env the first time you run `autopilot serve`."))

    web = root / "web" / "dist" / "index.html"
    checks.append(Check("Web app", "ok" if web.is_file() else "warn", "built" if web.is_file() else "not built",
                        "" if web.is_file() else "cd web; npm ci; npm run build  (or use the API alone)"))

    data = root / "data"
    try:
        data.mkdir(parents=True, exist_ok=True)
        probe = data / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        checks.append(Check("Data folder", "ok", "writable"))
    except OSError as exc:
        checks.append(Check("Data folder", "fail", type(exc).__name__, f"Make {data.name}/ writable."))
    return checks


# ---- cleanup ---------------------------------------------------------------------------------------


@dataclass
class CleanupPlan:
    remove: list[Path]
    kept_referenced: int
    bytes_freed: int


def _referenced_runs(root: Path) -> set[str]:
    """Run ids that evals, the demo or the API database still point to."""
    keep: set[str] = set()
    for results in (root / "evals").glob("*/results.json"):
        try:
            data = json.loads(results.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for case in data.get("cases", data if isinstance(data, list) else []):
            run_dir = str(case.get("run_dir") or case.get("run_id") or "")
            if run_dir:
                keep.add(Path(run_dir).name)
    featured = root / "demo" / "featured.json"
    if featured.is_file():
        try:
            keep.update(json.loads(featured.read_text(encoding="utf-8")).get("runs", []))
        except ValueError:
            pass
    db = root / "data" / "autopilot.db"
    if db.is_file():
        import sqlite3

        con = sqlite3.connect(db)
        try:
            for (run_dir,) in con.execute("SELECT run_dir FROM run WHERE run_dir IS NOT NULL AND "
                                          "(pr_url IS NOT NULL OR status IN ('queued', 'running'))"):
                keep.add(Path(run_dir).name)
        except sqlite3.DatabaseError:
            pass
        finally:
            con.close()
    return keep


def _size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def plan_cleanup(older_than_days: int, root: Path = PROJECT_ROOT, now: datetime | None = None) -> CleanupPlan:
    """Run folders older than N days that nothing references (evals, the demo, open PRs, live runs)."""
    cutoff = (now or datetime.now()) - timedelta(days=older_than_days)
    keep = _referenced_runs(root)
    remove, kept = [], 0
    for folder in sorted((root / "runs").glob("*")):
        if not folder.is_dir() or datetime.fromtimestamp(folder.stat().st_mtime) > cutoff:
            continue
        if folder.name in keep:
            kept += 1
            continue
        remove.append(folder)
    return CleanupPlan(remove, kept, sum(_size(f) for f in remove))


def apply_cleanup(plan: CleanupPlan, root: Path = PROJECT_ROOT) -> None:
    """Delete the planned folders and their rows in the API database."""
    db = root / "data" / "autopilot.db"
    ids = [f.name for f in plan.remove]
    for folder in plan.remove:
        shutil.rmtree(folder)
    if db.is_file() and ids:
        import sqlite3

        con = sqlite3.connect(db)
        try:
            dirs = [f"runs/{i}" for i in ids]
            marks = ",".join("?" * len(dirs))
            run_ids = [r[0] for r in con.execute(f"SELECT id FROM run WHERE run_dir IN ({marks})", dirs)]  # noqa: S608
            if run_ids:
                rm = ",".join("?" * len(run_ids))
                for table in ("step", "runevent", "run"):
                    column = "id" if table == "run" else "run_id"
                    con.execute(f"DELETE FROM {table} WHERE {column} IN ({rm})", run_ids)  # noqa: S608
            con.commit()
        finally:
            con.close()
