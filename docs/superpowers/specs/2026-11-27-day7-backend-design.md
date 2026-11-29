# Day 7: backend API (design)

Approved 2026-11-27. Full requirements: the user's Day 7 prompt (summarised here).

## Intent
Wrap the existing Autopilot engine in a local web backend so the Day 8 React frontend can start
runs, watch them live, browse history and evals, and open PRs. The agent, the verifier and the
eval scoring keep their behaviour; the CLI keeps working exactly as before.

## Goals
- FastAPI + Uvicorn app in `autopilot/server/`, started with `python -m autopilot.cli serve`.
- SQLite (SQLModel) index in `data/autopilot.db`: Run, Step, Eval (+ per-case results). `runs/`
  files stay the source of record; `import-history` indexes existing runs/ and evals/ idempotently.
- One background worker thread, one job at a time, queue persisted in SQLite; jobs left `running`
  at startup become `failed` with a clear reason.
- SSE `/api/runs/{id}/events` with event ids and Last-Event-ID resume (no gaps, no duplicates).
- Cancel at the next step boundary; sandbox container removed.
- PR as a separate action reusing the `--from-run` logic (dry run by default).
- `export-demo` writes static JSON in the same shapes as the API, for featured runs only.
- Security: 127.0.0.1 by default (`--unsafe-public` for 0.0.0.0, with a warning), Bearer token for all
  POSTs (`AUTOPILOT_API_TOKEN`, generated into .env on first start), CORS for http://localhost:5173
  (configurable), redaction of secrets and absolute paths, request size limits.

## Non-goals
No change to agent decisions, verifier checks or eval scoring. No auth for GETs on localhost. No
multi-user features, no hosting.

## Approaches considered
1. **Worker thread inside the server process** (chosen): simplest, one process to start, the queue
   lives in SQLite so restarts are safe.
2. Separate worker process: more isolation, but two processes to start and IPC for live events.
3. External queue (Redis/Celery): not free-to-run locally without extra services; rejected.

## Decisions
- The agent already exposes `on_event` (per step); the worker uses it to save and publish steps.
  The only agent addition is an optional `should_stop()` check between steps for cancel; it is
  never set by the CLI.
- SSE through FastAPI's `StreamingResponse` (no extra SSE library).
- New dependencies: fastapi, uvicorn, sqlmodel; httpx for TestClient (approved by the user).
- Tests use a fake agent and fake sandbox; one manual end-to-end check on the toy repo with Groq.

## Left to the builder
Exact module layout inside `autopilot/server/`, pagination shape, featured-runs config format.
