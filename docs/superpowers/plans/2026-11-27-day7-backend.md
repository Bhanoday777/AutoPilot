# Day 7 Backend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local FastAPI backend that runs Autopilot jobs one at a time, indexes runs/evals in SQLite, streams steps over SSE, opens PRs on request and exports a static demo snapshot.

**Architecture:** `autopilot/server/` wraps the existing engine. A worker thread inside the server process takes queued jobs from SQLite and runs them through a `pipeline` module (the same steps as `cli fix`), saving each agent step as a Step row and a RunEvent row. SSE replays RunEvents after `Last-Event-ID` and then polls the DB for new ones, so there is no in-memory bus to lose events. `runs/<id>/` files are still written as today; the DB is an index.

**Tech Stack:** FastAPI, Uvicorn, SQLModel (SQLite), Pydantic, StreamingResponse for SSE, httpx (TestClient only).

**Spec:** `docs/superpowers/specs/2026-11-27-day7-backend-design.md` and the user's Day 7 prompt.

## Global Constraints

- Free, open-source packages only: fastapi, uvicorn, sqlmodel, httpx (tests). Nothing else without asking.
- Agent decisions, verifier checks and eval scoring unchanged; the CLI behaves exactly as before.
- DB file `data/autopilot.db` (gitignored). `runs/` stays the source of record.
- Bind `127.0.0.1` by default; `0.0.0.0` only with `--unsafe-public` (prints a warning).
- Every POST needs `Authorization: Bearer <AUTOPILOT_API_TOKEN>`; the token is generated into `.env` on first `serve`.
- CORS default origin `http://localhost:5173`, configurable (`AUTOPILOT_CORS_ORIGINS`, comma-separated).
- Errors are `{"error": {"code": str, "message": str}}` with a matching HTTP status.
- No response or log line may contain an API key, the GitHub token, the Groq org id, or an absolute local path.
- Request bodies over 64 KB are rejected (413).
- One job at a time; jobs left `running` at startup become `failed` with "server restarted while running".

## Review Focus

1. Reconnecting to `/events` with a `Last-Event-ID` from a finished run: must replay nothing new and close, not hang. (Task 4 test)
2. A POST with a missing or wrong token on any mutating route: 401, never runs the action. (Task 5 test, parametrised over all POST routes)
3. Cancelling a run that is still `queued`: becomes `cancelled` immediately and is never started. (Task 3 test)
4. An issue URL for a non-allowlisted owner: 403 before anything is queued. (Task 5 test)
5. Paths in stored results such as `C:\Users\...\runs\x`: returned as `runs/x`. (Task 1 redaction test, used by every response model)

---

### Task 1: Database models, redaction, import-history

**Files:**
- Create: `autopilot/server/__init__.py`, `autopilot/server/db.py`, `autopilot/server/redact.py`, `autopilot/server/history.py`
- Modify: `autopilot/cli.py` (add `import-history`), `.gitignore` (add `data/`), `requirements.txt`
- Test: `tests/server/test_db.py`, `tests/server/test_redact.py`

**Interfaces:**
- Produces: SQLModel tables `Run`, `Step`, `RunEvent`, `Eval`, `EvalCase` in `db.py`; `make_engine(url: str) -> Engine`; `session(engine) -> Session` context manager.
  - `Run`: id (str, the runs/ folder name or a new uuid-ish id), source_type (`local|case|issue_url`), source (str), status (`queued|running|succeeded|failed|cancelled`), verdict (str|None), provider (str|None), model (str|None), max_steps (int), steps, llm_calls, prompt_tokens, completion_tokens (int), queued_at, started_at, finished_at (datetime|None), error (str|None), run_dir (str|None, repo-relative), pr_url (str|None), cancel_requested (bool).
  - `Step`: id, run_id, number, timestamp, provider, text, tool, args (JSON str), result (truncated to 4000), ok.
  - `RunEvent`: id (autoincrement, the SSE event id), run_id, type (`status|step`), payload (JSON str), created_at.
  - `Eval`: name (pk), created, autopilot_commit, models (JSON), provider, headline (JSON). `EvalCase`: eval_name, case_id, category, verdict, steps, tokens, seconds, run_id (str|None).
- Produces: `redact(text: str) -> str` and `redact_obj(obj: Any) -> Any` in `redact.py`; `import_history(engine, root: Path) -> ImportStats` in `history.py`.

- [ ] **Step 1: Write failing tests**: `test_tables_create_and_roundtrip` (insert a Run + Step, read back); `test_redact_paths_and_secrets` asserting `redact(r"C:\Users\bhano\OneDrive\Desktop\AutoPilot\runs\x")` → `runs/x`, a value of `GROQ_API_KEY` from env → `***`, `org_01k0w3jhxfed2bsb229nd7wx9j` → `org_***`, `github_pat_abc123` → `***`; `test_import_history_is_idempotent` (fake runs/ and evals/ in tmp_path; import twice → same row counts).
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/server -q`, expect FAIL (module missing).
- [ ] **Step 3: Implement** the tables, `redact` (project root → relative, any absolute path under the user's home → basename-relative, known env secrets, `org_…`, `gsk_…`, `sk-or-…`, `github_pat_…`, `ghp_…`), and `import_history` (one Run per `runs/<dir>` with result.json/trajectory.json; steps from trajectory; evals from `evals/<name>/results.json`; upsert by id).
- [ ] **Step 4: Add** `import-history [--db data/autopilot.db]` to the CLI; run the tests, expect PASS; run the full suite, expect PASS.

### Task 2: Agent stop hook and the run pipeline

**Files:**
- Modify: `autopilot/agent.py` (optional `should_stop: Callable[[], bool] | None = None` in `Agent.__init__`; checked before each LLM call; status `cancelled` and summary "Cancelled by user." when it returns True)
- Create: `autopilot/server/pipeline.py`
- Test: `tests/test_agent_day6.py` (add `test_should_stop_cancels_between_steps`), `tests/server/test_pipeline.py`

**Interfaces:**
- Consumes: existing `Sandbox`, `checkout_case`, `prepare_case`, `GitHubClient.fetch_issue`, `Agent`, `verify`, `Trajectory`.
- Produces: `@dataclass JobSpec(source_type: str, source: str, provider: str | None, max_steps: int)`; `@dataclass JobOutcome(status: str, verdict: str | None, run_dir: str, result: dict, error: str | None)`; `run_job(spec: JobSpec, on_event: Callable[[StepEvent], None], should_stop: Callable[[], bool], on_sandbox: Callable[[Sandbox], None]) -> JobOutcome` in `pipeline.py`. Statuses: `succeeded` (agent finished, any verdict), `failed` (setup/sandbox/provider error), `cancelled`.

- [ ] **Step 1: Write failing tests**: agent stops before the next LLM call when `should_stop` flips (FakeLLM sees exactly N calls, status `cancelled`); `test_run_job_local_with_fakes` monkeypatches `Sandbox` and `LLM` with fakes and asserts a JobOutcome with run_dir under `runs/` and verdict from `verify`.
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement** `should_stop` in Agent (default None, so the CLI is unchanged) and `run_job` (same sequence as `cli.cmd_fix`: source setup → `prepare_case`/`install` → Agent → `verify` with hidden tests for cases → `traj.save_result` + verification.json, with `base_sha` and `issue_url` recorded as the CLI does).
- [ ] **Step 4: Run** tests and the full suite, expect PASS.

### Task 3: Job queue and worker

**Files:**
- Create: `autopilot/server/worker.py`
- Test: `tests/server/test_worker.py`

**Interfaces:**
- Consumes: Task 1 tables, Task 2 `run_job` (injected, so tests pass a fake).
- Produces: `class Worker(engine, runner=run_job)` with `start()`, `stop()`, `enqueue(spec: JobSpec) -> str` (run id), `cancel(run_id) -> Run`, `recover() -> int` (marks stale `running` rows failed). Each StepEvent becomes a Step row and a `step` RunEvent; status changes become `status` RunEvents.

- [ ] **Step 1: Write failing tests**: `test_jobs_run_in_order_one_at_a_time` (fake runner records start/finish; no overlap; FIFO); `test_cancel_queued_job_never_runs`; `test_cancel_running_job_stops_at_step_boundary` (fake runner loops on `should_stop`); `test_restart_recovery_marks_running_failed`; `test_steps_and_events_saved` (3 fake steps → 3 Step rows, event ids increasing).
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement** the thread loop (poll the oldest `queued` Run every 0.5 s; one at a time), cancel (queued → `cancelled` at once; running → `cancel_requested=True`, the sandbox removed via the `on_sandbox` handle after the agent stops).
- [ ] **Step 4: Run**, expect PASS.

### Task 4: API app, runs routes and SSE

**Files:**
- Create: `autopilot/server/app.py` (factory `create_app(engine, worker, settings) -> FastAPI`), `autopilot/server/schemas.py` (Pydantic response/request models), `autopilot/server/routes_runs.py`, `autopilot/server/sse.py`
- Test: `tests/server/test_api_runs.py`, `tests/server/test_sse.py`

**Interfaces:**
- Produces routes: `GET /api/health`; `POST /api/runs` (body `{case_id}` | `{issue_url}` | `{local_example: "toy"}` + optional `provider`, `max_steps` 1–50); `GET /api/runs?status=&verdict=&source=&limit=20&offset=0` → `{items, total, limit, offset}`; `GET /api/runs/{id}`, `/steps`, `/diff` (`{diff}`), `/verification`; `POST /api/runs/{id}/cancel`; `GET /api/runs/{id}/events`.
- SSE format: `id: <RunEvent.id>\nevent: <status|step|end>\ndata: <json>\n\n`; a comment line `: keep-alive` every 15 s; `end` is sent and the stream closes once the run is terminal and all events are sent.

- [ ] **Step 1: Write failing tests**: create a run (fake runner) → GET shows `queued`→`succeeded`; steps endpoint returns them in order; list filtering and pagination; unknown id → 404 with the error shape; invalid body (two sources, max_steps 0) → 422 in the error shape; SSE replays all events then `end`; SSE with `Last-Event-ID: <n>` returns only ids > n and no duplicates.
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement** the app factory, exception handlers mapping to `{error:{code,message}}`, response models passed through `redact_obj`, and the SSE generator (replay from DB, then poll every 0.5 s).
- [ ] **Step 4: Run**, expect PASS.

### Task 5: Security, PR, cases and evals routes

**Files:**
- Create: `autopilot/server/security.py` (token dependency, size limit middleware, CORS setup), `autopilot/server/routes_pr.py`, `autopilot/server/routes_catalog.py` (cases + evals)
- Modify: `autopilot/cli.py` (move the `--from-run` core into `autopilot/pr_flow.py:prepare_pr_from_run(run_dir: Path, issue_url: str, max_diff_lines: int) -> PreparedPR` and `open_prepared_pr(prepared) -> PRResult`; the CLI calls them and prints as before)
- Create: `autopilot/pr_flow.py`
- Test: `tests/server/test_security.py`, `tests/server/test_api_pr.py`, `tests/server/test_api_catalog.py`, existing `tests/test_replay.py` unchanged

**Interfaces:**
- Produces: `POST /api/runs/{id}/pr` body `{open: bool = false}` → `{title, branch, body, verdict, opened: bool, url: str | None}`; `GET /api/cases`, `GET /api/cases/{id}` (fields: id, repo, issue_url, issue_title, difficulty, notes, past results; never `hidden_tests`, `fix_commit`, `base_commit`); `GET /api/evals`, `GET /api/evals/{name}`, `GET /api/evals/compare?a=&b=` (the `compare` module's data as JSON, not markdown).

- [ ] **Step 1: Write failing tests**: every POST route without or with a wrong token → 401 (parametrised); a 70 KB body → 413; CORS preflight allowed for `http://localhost:5173`, refused for `http://evil.example`; PR on an unverified run → 409; PR for a non-allowlisted owner → 403; `POST /api/runs {issue_url}` for a non-allowlisted owner → 403; case responses never contain the keys `hidden_tests`, `fix_commit`, `base_commit`; compare returns the 2/9 → 3/9 numbers for the real evals folder; a leak test that sets fake keys in env, hits every GET route, and asserts no key, token or `C:\\Users` appears in any body.
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement** the token dependency (`secrets.compare_digest`), the size middleware, CORS from settings, the PR route (the GitHub client is injected so tests use a fake), the catalog routes, and the `pr_flow` refactor (the CLI output is unchanged; existing replay tests still pass).
- [ ] **Step 4: Run** tests and the full suite, expect PASS.

### Task 6: serve, token, export-demo

**Files:**
- Create: `autopilot/server/settings.py` (`Settings` from env: db url, cors origins, token), `autopilot/server/demo.py`, `demo/featured.json` (a list of run ids)
- Modify: `autopilot/cli.py` (`serve [--host 127.0.0.1] [--port 8000] [--unsafe-public]`, `export-demo --out web/public/demo [--featured demo/featured.json]`)
- Test: `tests/server/test_serve.py`, `tests/server/test_demo.py`

**Interfaces:**
- Produces: `ensure_token(env_path: Path) -> str` (reads `AUTOPILOT_API_TOKEN` or appends a new `secrets.token_urlsafe(32)` to .env); `export_demo(engine, out: Path, featured: list[str]) -> list[Path]`, writing `health.json`, `runs.json` (list shape), `runs/<id>.json`, `runs/<id>/steps.json`, `diff.json`, `verification.json`, `cases.json`, `cases/<id>.json`, `evals.json`, `evals/<name>.json`, `evals/compare-baseline-day6.json`, all built with the same Pydantic models as the API.

- [ ] **Step 1: Write failing tests**: `ensure_token` creates once and then reuses it; `serve` with `--host 0.0.0.0` and no `--unsafe-public` exits non-zero with a message; export writes only featured runs, the shapes validate against the API schemas, and the redaction leak test passes on every exported file.
- [ ] **Step 2: Run**, expect FAIL.
- [ ] **Step 3: Implement**; `serve` runs `import-history` on startup, then `worker.recover()`, then Uvicorn.
- [ ] **Step 4: Run** tests and the full suite, expect PASS.

### Task 7: End-to-end check and docs

**Files:**
- Modify: `README.md` (tick Day 7; architecture diagram: CLI and API → core engine → worker → Docker sandbox, SQLite index, runs/ folder; how to start; API overview; security model)

- [ ] **Step 1:** Start `python -m autopilot.cli serve`; POST `{local_example: "toy", provider: "groq"}` with the token via curl; watch `curl -N /api/runs/<id>/events`; confirm the run ends `succeeded` with verdict `verified` and the steps are in the DB.
- [ ] **Step 2:** Update the README; run the whole test suite, expect all PASS.
- [ ] **Step 3:** Give the user the git commands (commit "Day 7: backend API, job queue, live streaming, demo export") and the "what Day 8 needs to know" block.
