# Autopilot

An AI agent that takes a GitHub issue, reproduces the bug inside a Docker sandbox,
fixes it, verifies the fix with tests and opens a pull request. Scope: Python repos.

## Runs 100% on free resources

- **LLMs:** free tiers only, no credit card: Google Gemini (AI Studio), Groq and
  OpenRouter (`:free` models only, which `config.py` enforces). They are called through
  the open-source `openai` SDK as an OpenAI-compatible client, never OpenAI's paid API.
- **Sandbox:** Docker Desktop (free for personal use) and the official `python:3.11-slim` image.
- **GitHub:** the free REST API with a personal access token. No Actions minutes are needed.
- **Libraries:** open source from PyPI only (`openai`, `docker`, `python-dotenv`, `rich`, `PyGithub`).
- **Hosting:** none. Everything runs locally.

## Quickstart (Windows, PowerShell)

You need Python 3.11+, Docker Desktop and Node 20+ (Node only to build the web app once).

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -e .                    # installs the `autopilot` command
Copy-Item .env.example .env         # then add at least one free API key
docker build -t autopilot-sandbox:latest -f docker/Dockerfile.sandbox .
cd web; npm ci; npm run build; cd ..
autopilot doctor                    # checks everything above and says how to fix what's missing
autopilot serve --open              # one URL: http://127.0.0.1:8000, opened in your browser, signed in
```

Free keys: [Gemini](https://aistudio.google.com/apikey), [Groq](https://console.groq.com/keys), [OpenRouter](https://openrouter.ai/keys).
To open pull requests, also set `GITHUB_TOKEN` (a fine-grained token with Contents, Pull requests and
Issues write access on your repos) and `PR_ALLOWED_OWNERS` (the users or orgs Autopilot may work on).

### Troubleshooting

| You see | Do this |
|---|---|
| "Docker isn't running" on the dashboard, or `Docker: FAIL` in `autopilot doctor` | Start Docker Desktop; wait until it says it's running |
| `Sandbox image ... not found` | `docker build -t autopilot-sandbox:latest -f docker/Dockerfile.sandbox .` from the project root |
| "Can't reach the API" in the web app | Start `autopilot serve`; if you changed the port, update the address in Settings |
| "Add your API token in Settings" | Open the app with `autopilot serve --open`, or paste `AUTOPILOT_API_TOKEN` from `.env` into Settings |
| A run waits with "Waiting for groq's daily token budget" | It was pinned to a provider that used up its free daily tokens; it starts by itself, or start a new run without pinning a model |
| "Stopped after the 60-minute time limit" | Raise `AUTOPILOT_RUN_TIMEOUT_MINUTES` in `.env` (0 turns the limit off) |
| `runs/` is getting big | `autopilot cleanup --older-than 30` lists what it would delete; add `--yes` to delete |

Settings in `.env`: `AUTOPILOT_DAILY_TOKENS` (default `groq=200000`; add others like `gemini=500000`),
`AUTOPILOT_RUN_TIMEOUT_MINUTES` (default 60), `PROVIDER_ORDER`, `AUTOPILOT_CORS_ORIGINS` (only for the
dev server). Smoke tests: `python scripts/smoke_test.py --sandbox` (no key needed) and
`python scripts/smoke_test.py` (2 LLM calls).

## Usage

```powershell
# Fix the toy bug (a local folder is copied into the sandbox)
python -m autopilot.cli fix --local examples/toy_repo --issue examples/toy_repo/ISSUE.md

# Fix a bug in a public repo (cloned into the sandbox, dependencies installed)
python -m autopilot.cli fix --repo https://github.com/user/repo.git --issue path/to/issue.md --ref main

# Fix a real GitHub issue. Dry run by default: shows the PR it WOULD open, pushes nothing.
python -m autopilot.cli fix --issue-url https://github.com/<you>/<repo>/issues/1

# Same, and open the PR (only if verified AND the owner is in PR_ALLOWED_OWNERS)
python -m autopilot.cli fix --issue-url https://github.com/<you>/<repo>/issues/1 --open-pr

# Open the PR from a dry run you reviewed, with no new agent run and no LLM calls.
# Refused unless the run was verified, was made for this issue, and the default branch hasn't moved;
# the saved diff is replayed in a fresh sandbox and re-verified first.
python -m autopilot.cli fix --issue-url https://github.com/<you>/<repo>/issues/1 --open-pr --from-run runs/<run_id>

# Options: --max-steps 25 (hard cap on LLM calls), --max-diff-lines 150 (verifier size limit)
python -m pytest            # offline unit tests, no LLM or network calls
```

Each run writes `runs/<timestamp>/trajectory.json` (every step), `final.diff`, `result.json` and
`verification.json`.

### Issue to pull request

`--issue-url` fetches the issue's title, body and first 3 comments (truncated), clones the repo
at its default branch and runs the agent. A PR is opened **only** when all of these hold:

1. `--open-pr` was passed (without it, the run is a dry run that prints the PR),
2. the verifier verdict is `verified`,
3. the repo owner is in `PR_ALLOWED_OWNERS` in `.env`. Anything else is refused, so Autopilot never
   opens PRs on other people's repositories.

The PR goes on branch `autopilot/issue-<n>-<short-slug>`; if a PR for that branch is already open,
it is updated, not duplicated. Its description says `Fixes #<n>` and contains the root cause and
change (from the agent's finish summary), the changed files, the verifier table, the run stats,
and a note that an AI agent generated it and it needs human review.

The fix is committed with GitHub's Git Data API from the host: the token never enters the
sandbox, a git config, a log line or a run file (errors and library logs are redacted). Private
repos aren't supported for the same reason, since the sandbox clones without a token.

**Token:** a free [fine-grained token](https://github.com/settings/personal-access-tokens) limited
to a single repo, with **Contents: read/write**, **Pull requests: read/write**, **Issues: read**.

## How the agent works

The agent loop sends the issue to a free LLM along with a set of tools, runs each tool call
inside the Docker sandbox and feeds the result back, until the agent calls `finish` or hits
the step cap. The system prompt enforces a strict workflow:

1. **Understand** the issue.
2. **Explore** the code (list, search, read).
3. **Reproduce:** write `tests/test_autopilot_repro.py` and confirm it **fails**.
4. **Fix:** the smallest change to the source code. Existing tests can't be edited.
5. **Verify:** the repro test and the full suite pass.
6. **Finish** with a summary of the root cause, the fix and the test evidence.

After the agent stops, an independent **verifier** (`autopilot/verifier.py`) decides whether the
fix is acceptable. It never trusts the agent's claims:

| Check | Fails when |
|---|---|
| Repro fails before fix | the agent's source changes are undone and its repro test still passes (it doesn't capture the bug), or there is no repro test |
| Repro passes after fix | the repro test fails with the fix applied |
| Full test suite | the suite fails with the fix (a case's `test_cmd` is respected) |
| Hidden upstream tests | bug cases only: the maintainers' tests from the real fix fail |
| Source diff non-empty | no source file changed |
| Existing tests untouched | an existing test file was modified or deleted |
| No skipped/xfail tests | a `skip`/`skipif`/`xfail` marker was added to a test |
| Diff size | more than 150 changed source lines (`--max-diff-lines`; the repro test doesn't count) |
| No debug leftovers | *warning only:* `print(`, `breakpoint()` or `pdb` added to source |
| No stray files | *warning only:* new files other than the repro test |

The verdict is **verified** (every check passes; warnings allowed), **unverified** (nothing proves
the bug existed: no repro test, or it passed on the original code) or **rejected** (any other
failure). The CLI prints it as a ✓/✗ table and saves it to `runs/<run>/verification.json`.

The loop also steers the agent away from patterns seen in real runs (the Day 6 ones come straight
from the baseline trajectories):

- **Reproduce first, with help.** A source edit before the repro test has failed is refused, and
  the refusal says where tests live, how to import the code, and gives a test skeleton (baseline:
  two easy cases found the right line, were blocked, and never wrote the test).
- **Exploration limit.** After 6 list/read/search calls in a row (`--explore-limit`) without an edit
  or a test run, further exploration is refused unless the agent states a hypothesis, and re-reading
  unchanged lines is refused outright (baseline: failures explored 11–23 of 25 steps).
- **Second fix attempt.** When tests fail after a fix, the output shows what is still failing,
  newly failing and now passing compared with before the edit, and the next source edit is refused
  until the agent writes a revised root-cause theory (baseline: no run ever edited twice).
- **finish needs green tests.** `finish` runs the full suite and is refused while it fails, unless
  the agent sets `gave_up=true`. It takes `root_cause`, `fix_description` and `test_evidence`,
  which the PR description uses directly.
- A fix that breaks an existing test gets a note naming the test and showing its code, and a long
  exploration with no repro test yet gets one nudge to write it.

| Tool | What it does |
|---|---|
| `list_files` | directory tree (skips .git, caches, venvs) |
| `read_file` | file with line numbers, 120 lines per call |
| `search_code` | ripgrep, max 30 matches |
| `edit_file` | exact, unique string replacement; refuses to edit existing tests |
| `create_file` | new files only (for the repro test) |
| `run_tests` | pytest (`-q --tb=short`), full suite or one target; output trimmed to the first failure + summary |
| `run_command` | allowlisted: python, pytest, pip install, rg, ls, cat, head, tail, grep, find, git status/diff/log |
| `git_diff` | current changes |
| `finish` | ends the run with `root_cause`, `fix_description`, `test_evidence` (and `gave_up`); refused while the suite fails |

**Staying inside free-tier limits.** The LLM client tracks each provider's requests and tokens
over a 60-second window and waits *before* a request would exceed its free limit (defaults in
`config.py`, overridable with `GROQ_TPM`, `GEMINI_RPM`, etc.). If a 429 still arrives, it waits as
long as the provider asks; if that's longer than a minute (daily quota gone) it falls through to
the next provider. When a model calls a tool that doesn't exist, the request is retried with a
short correction. Lines like `[llm] groq: pacing 12.3s` mean it is waiting, not stuck.

To save free-tier tokens, tool outputs are truncated (head + tail), and only the last 4 tool
outputs stay in full. Older ones are replaced with a one-line summary, and the long arguments of
those older calls (file contents, edit text) are stubbed too. Tools accept common argument-name
guesses (`line_start`, `file_path`, …), and if the model writes its summary as plain text right
after a passing full suite with no changes since, that is accepted as `finish`.

## Evaluation

```powershell
python -m autopilot.cli eval --name baseline                # every case in cases/
python -m autopilot.cli eval --name day6 --provider groq    # pinned to one provider, no fallback
python -m autopilot.cli eval --name baseline --only parse-220 tabulate-267
# Options: --pause 60 (seconds between cases), --max-steps 25, --max-diff-lines 150, --cases cases/,
#          --provider <name> (no fallback), --explore-limit 6
python -m autopilot.cli compare evals/baseline evals/day6   # writes evals/comparison.md
```

`compare` reports the original cases (in both evals) before vs after: the headline, a per-case
table with verdicts, steps and tokens, and the failure categories. Cases that exist only in the
newer eval are **held-out** cases and are reported separately. For a fair comparison, pin the
provider with `--provider` so no case is finished by a fallback model.

Each case runs once (pass@1), one at a time, through the full pipeline: checkout at the pre-fix
commit, the suite must pass before the agent starts, then the agent, then the verifier including
the hidden upstream tests. Results are saved after every case to `evals/<name>/results.json`,
`results.csv` and `summary.md`; the Autopilot commit, the model per provider, the step limit and
the date are recorded with them.

- **Resumable:** re-running the same `--name` skips finished cases, so a crash never loses results.
- **Quota-safe:** it pauses between cases, and when every provider fails (usually daily quotas) it
  stops cleanly and prints the command to resume. That case is retried on resume.
- **Failure categories,** decided from the verifier checks and the stop reason (no LLM call):
  resolved, fix breaks existing tests, fix fails hidden tests, no source change, couldn't
  reproduce, step limit, rejected by verifier (other), provider error, environment error.
  Environment errors (checkout fails, or the suite fails before the agent starts) and provider
  errors are shown but **not scored** as agent failures.

### How cases are chosen

Each case in `cases/<id>/case.json` is a real, closed bug from a public repo: the repo pinned to the
commit just before the upstream fix, the issue title and body copied word for word, and the test
files from the fix stored as hidden tests the agent never sees. Selection rules:

- small pure-Python libraries with a simple install and a test suite under 2 minutes,
- tests that run fully offline (no network, databases or external services),
- a closed issue that is clearly a bug, with a linked fix touching 1–2 source files,
- at least 5 different repos in the set, and a mix of easy / medium / hard (with a one-line reason
  in `notes`).

Every candidate is validated before it is added, in the sandbox with the network disconnected after
install: the suite passes at the base commit, and the upstream test fails at the base commit and
passes with the upstream fix. Candidates that failed validation were skipped (e.g. tests already
failing at base, or test dependencies a simple install doesn't provide).

An optional `setup_cmd` in `case.json` runs after install, while the sandbox is still online, for a
repo's test-only packages (e.g. `pip install -e ".[tests]"`); the tests themselves still run offline.
Only the Day 6 held-out cases use it.

**Held-out cases** (`humanize-333`, `emoji-117`, `tenacity-478`) were added and validated before
any Day 6 eval run and were never used while tuning the agent; they are only run in the final eval.
`emoji-117` is borderline: its hidden test also checks `emoji_count()`, which the issue doesn't
mention. A fourth candidate (`wcwidth` #8) was rejected because its 2015 issue asks for the
opposite of what the 2025 fix and its test expect.

## Results

### Baseline (before Day 6 improvements)

**Resolved 2/9 (22%)**, pass@1, 0 excluded. Agent code at commit `b907205` (the eval harness
itself was not yet committed, hence `b907205-dirty` in the raw results). Model: Groq
`openai/gpt-oss-120b`; when Groq's daily quota ran out mid-case, OpenRouter's
`nvidia/nemotron-3-ultra-550b-a55b:free` finished it (parse-220: 4 steps, validators-373: 11 steps).
Step limit 25. Run between 2026-11-07 and 2026-11-14 because of free-tier quotas. Full report:
[`evals/baseline/summary.md`](evals/baseline/summary.md).

| case | difficulty | result | failure category | steps | tokens |
|---|---|---|---|---|---|
| cachetools-423 | medium | ✅ verified | resolved | 13 | 40,749 |
| more-itertools-1304 | medium | ✅ verified | resolved | 16 | 48,298 |
| cachetools-405 | easy | ❌ rejected | fix breaks existing tests | 25 | 110,469 |
| inflect-242 | easy | ❌ rejected | no source change | 25 | 74,233 |
| tabulate-267 | easy | ❌ rejected | no source change | 25 | 80,010 |
| semver-484 | medium | ❌ rejected | no source change | 25 | 97,366 |
| validators-373 | medium | ❌ rejected | step limit | 25 | 109,477 |
| boltons-393 | hard | ❌ rejected | no source change | 25 | 90,620 |
| parse-220 | hard | ❌ rejected | step limit | 25 | 99,736 |

By difficulty: easy 0/3, medium 2/4, hard 0/2. Average per case: 22.7 steps, 83k tokens, 16 min;
resolved cases averaged 14.5 steps and 45k tokens.

**What the trajectories show.** Both resolved cases wrote a failing repro test by step 7 and spent
at most 10 of 25 steps reading and searching. Every failure spent 11–23 steps exploring, often
re-reading the same lines (up to 11 repeats). In two easy cases (inflect-242, tabulate-267) the agent
found the right line early, was blocked by the reproduce-first rule, and never wrote the repro
test afterwards. Nobody edited the code a second time after a first fix failed.

### Day 6: after the improvements

**Original cases: 2/9 (22%) → 3/9 (33%). Held-out: 0/3.** pass@1, pinned to Groq
`openai/gpt-oss-120b` with no fallback, step limit 25, exploration limit 6. Run between 2026-11-14 and
2026-11-27 because of free-tier quotas. Full report: [`evals/comparison.md`](evals/comparison.md).

| case | difficulty | baseline | Day 6 | change | steps | tokens |
|---|---|---|---|---|---|---|
| inflect-242 | easy | no source change | ✅ resolved | newly resolved | 25 → 15 | 74k → 37k |
| validators-373 | medium | step limit | ✅ resolved | newly resolved* | 25 → 25 | 109k → 90k |
| cachetools-423 | medium | ✅ resolved | ✅ resolved | still resolved | 13 → 10 | 41k → 32k |
| more-itertools-1304 | medium | ✅ resolved | no source change | **regressed** | 16 → 25 | 48k → 78k |
| cachetools-405 | easy | fix breaks existing tests | fix breaks existing tests | – | 25 → 25 | 110k → 115k |
| tabulate-267 | easy | no source change | no source change | – | 25 → 25 | 80k → 69k |
| semver-484 | medium | no source change | no source change | – | 25 → 25 | 97k → 75k |
| boltons-393 | hard | no source change | no source change | – | 25 → 25 | 91k → 82k |
| parse-220 | hard | step limit | no source change | – | 25 → 25 | 100k → 103k |

\* In the baseline, validators-373 was finished by the fallback model (Nemotron) for its last 11 steps,
so that row is not a strict same-model comparison.

Held-out cases (added and validated before any Day 6 run, never used while tuning): humanize-333
(easy), emoji-117 (medium, borderline), tenacity-478 (hard): all **no source change**.

**What changed, from the trajectories.**

- **The reproduce-first help worked.** In inflect-242 the agent was blocked, read the test skeleton,
  wrote the repro test right away and solved the case in 15 steps (the baseline never recovered).
- **The exploration limit backfired on this model.** It asks the agent to state a hypothesis in its
  reply, but gpt-oss-120b never writes reply text, only tool calls, so every refusal was a dead end
  that cost a step (9 refusals in a row in tabulate-267). In more-itertools-1304 the agent's correct
  fix was blocked at step 6 by the reproduce-first rule and, after those wasted steps, never re-applied:
  that is the regression.
- **The second-attempt note fired but rarely changed behaviour:** the model investigated further
  instead of making a different edit (cachetools-405).
- The most common failure is now clear: the agent **reproduces the bug correctly and then never
  edits the source** (5 of 7 failures, all 3 held-out).

**Honest verdict:** one case better on the original set (one gain each in inflect and validators,
one regression), which is within noise for 9 cases run once; no held-out case solved. The value of
Day 6 is in the evidence of *why*: next fixes are to take the hypothesis and revised theory as tool
**arguments** (which this model does fill in) instead of reply text, and to hold a blocked edit and
offer it back once the repro test fails.

## Known limitations

- **Data contamination:** the cases are public bugs fixed before the models' training cutoff, so the
  models may have seen the issues or the fixes. Results on these cases may be better than on
  genuinely new bugs.
- **Free-tier quotas** limit an eval to about 3 cases per day on Groq (200k tokens per rolling 24 hours,
  and a failing case uses 70–115k); the Day 6 eval took about two weeks of daily resumes. Groq is the only
  free, card-free host of `openai/gpt-oss-120b` we found, so pinning the model also pins the capacity.
- **pass@1 on a small set:** each case runs once, so a single result can be luck either way; one case is
  11 points of resolve rate on the original 9.
- **The baseline used a fallback model in two cases** (parse-220, validators-373), so those two
  comparisons are not strictly same-model.
- **Guardrails depend on the model's style.** The exploration limit and the revised-theory rule expect
  reply text, which `gpt-oss-120b` does not produce; they hurt more than they helped on this model.
- **Held-out set is small** (3 cases), and `emoji-117` is borderline (its hidden test also checks
  `emoji_count()`, which the issue doesn't mention).

## Backend API (Day 7)

The CLI and a local web API drive the **same core**: the API wraps the agent, verifier, PR flow and
eval data; it doesn't change what they do.

```
 CLI (python -m autopilot.cli fix | eval | compare)        Web app (web/, Day 8)       
            │                                                     │  HTTP + SSE (127.0.0.1)
            │                                        FastAPI app (autopilot/server/app.py)
            │                                   routes: runs · events (SSE) · pr · cases · evals
            │                                        │ enqueue / cancel      │ read
            │                                   Worker thread ──── SQLite index (data/autopilot.db)
            │                                   (one job at a time)   Run · Step · RunEvent · Eval
            ▼                                        ▼                       ▲
   ┌──────────────────── core engine (unchanged behaviour) ─────────────────┐│ import-history
   │ pipeline / cli fix → Agent ↔ LLM (free providers) → tools → Sandbox    ││
   │ verifier → runs/<id>/ (trajectory.json, result.json, final.diff, ...)  ├┘
   │ pr_flow (--from-run: replay + re-verify + publish) → GitHub REST API   │
   └──────────────────────────────── Docker sandbox ────────────────────────┘
```

- **The database is an index, not the record.** `runs/<id>/` files are written exactly as before;
  `python -m autopilot.cli import-history` (also run on every `serve`) indexes them, safely and repeatably.
- **One job at a time.** Jobs queue in SQLite in order; a job left `running` when the server stopped
  is marked `failed` ("server restarted while running") on the next start; queued jobs survive.
- **Live steps.** Every agent step is saved as a Step and a RunEvent; the SSE stream replays events
  after `Last-Event-ID` and then follows new ones, so a reconnect never misses or repeats a step.

### Start it

```powershell
python -m autopilot.cli serve              # http://127.0.0.1:8000, docs at http://127.0.0.1:8000/docs
python -m autopilot.cli serve --port 8765
python -m autopilot.cli export-demo --out web/public/demo   # read-only JSON snapshot (demo/featured.json)
```

### Endpoints (all under `/api`, documented at `/docs`)

| Method | Path | What |
|---|---|---|
| GET | `/api/health` | backend, Docker, providers (names + models only), DB, worker, queue |
| GET | `/api/usage` | tokens used per provider in the last 24 hours, against each daily budget |
| GET | `/api/watch` | the repo watcher: watched repos, its label, and the issues it picked up |
| POST | `/api/runs` | start a run: `{case_id}` \| `{issue_url}` \| `{local_example: "toy"}`, optional `provider`, `max_steps` (1–50), `attempts` (1–3) |
| GET | `/api/runs` | list, newest first; `status`, `verdict`, `source`, `limit` (≤100), `offset` |
| GET | `/api/runs/{id}` · `/steps` · `/diff` · `/verification` | one run, its steps, final diff, verifier report |
| GET | `/api/runs/{id}/events` | SSE: `status` and `step` events, then `end`; resume with `Last-Event-ID` |
| POST | `/api/runs/{id}/cancel` | queued → cancelled now; running → stops at the next step |
| POST | `/api/runs/{id}/pr` | dry run (PR title, branch, body); `{"open": true}` replays, re-verifies and opens it |
| GET | `/api/cases` · `/api/cases/{id}` | bug cases with past results (never hidden tests or commits) |
| GET | `/api/evals` · `/api/evals/{name}` · `/api/evals/compare?a=&b=` | eval results and before/after |

Errors always look like `{"error": {"code": "...", "message": "..."}}` with the matching HTTP status.

### Security model

This server can run code and open pull requests, so:

- **Local only by default:** it binds to `127.0.0.1`; any other address is refused unless you pass
  `--unsafe-public`, which prints a warning.
- **Token for every POST:** `Authorization: Bearer <AUTOPILOT_API_TOKEN>`. The token is generated into
  `.env` on the first `serve` and never printed or logged. Read-only GETs are open on localhost.
- **CORS** allows only `http://localhost:5173` (the Day 8 dev server); set `AUTOPILOT_CORS_ORIGINS`
  (comma-separated) to change it.
- **Allowlist:** issue URLs are accepted (for reading and for PRs) only for owners in `PR_ALLOWED_OWNERS`.
  Opening a PR is a separate action, only for a finished, `verified` issue run, and it goes through the
  same replay-and-re-verify chain as `--from-run`.
- **No leaks:** every response, stream event and demo-export file goes through redaction: API keys, the
  GitHub token, provider account ids and absolute local paths (shown repo-relative) are removed; tests
  fail if any of them appear.
- **Limits:** request bodies over 64 KB are rejected (413); every field is validated.

## Web app (Day 8)

A local web app to start runs, follow them live, replay finished ones step by step, preview and open
the pull request, and read the evals. The same app also builds as a **read-only demo** from the
exported JSON, for GitHub Pages. Details: [`web/README.md`](web/README.md).

![A finished run: the run matrix, the steps in plain language, and the proof beside them](docs/screenshots/run-replay-light.png)

| A rejected run | Overview | Eval compare (dark) | Phone (390 px) |
|---|---|---|---|
| ![A rejected run](docs/screenshots/run-rejected.png) | ![Overview](docs/screenshots/dashboard.png) | ![Eval compare](docs/screenshots/eval-compare-dark.png) | ![Run on a phone](docs/screenshots/run-phone.png) |

### Design: Green Build

The app looks like a build that goes green. Light and dark themes share one set of tokens
(`web/src/styles/tokens.css`): fog and paper surfaces, pine ink, a pass green and a fail red that each come
as a fill and as a text colour, every text pair checked for WCAG AA by `npm run check:contrast`. Type is
Bricolage Grotesque for headlines, Schibsted Grotesk for the interface and Fragment Mono only for code, diffs
and case ids. No blue or purple accents, and the lint enforces it.

Two things carry the identity. The **overview grid** is 22 by 16 tests that appear red, sweep to green once
and stop, beside a proof panel built from the latest verified run's real steps. It is driven by CSS
animation of 22 column layers (opacity only) and a small timer that reveals the proof rows in step, so it
costs about 1.5 ms of main-thread time per frame; it pauses while the tab is hidden, shows its finished frame
under reduced motion, and can be switched off in Settings. The **run matrix** is one column per agent step:
short and neutral for exploring, full-height red where a test failed, full-height green where it passed, and it
fills over the live stream or step by step on replay. Details and before/after images: [`web/README.md`](web/README.md).

```powershell
autopilot serve --open               # the built app and the API on one URL, opened signed in (Day 9)
cd web; npm run dev                  # working on the app itself: http://localhost:5173 against the API
npm run build:demo                   # read-only demo in web/dist-demo (deployed by .github/workflows/pages.yml)
```

### Full stack

```mermaid
flowchart LR
  subgraph Browser
    UI["React app (web/)<br/>Dashboard, Runs, Live run, Replay,<br/>PR panel, Evals, Cases, Settings"]
  end
  subgraph Local["Your machine (127.0.0.1 only)"]
    API["FastAPI<br/>autopilot/server"]
    DB[("SQLite index<br/>data/autopilot.db")]
    W["Worker thread<br/>one job at a time"]
    CORE["Core engine<br/>Agent, tools, verifier, pr_flow"]
    SB["Docker sandbox"]
    FILES["runs/&lt;id&gt;/ files"]
  end
  LLM["Free LLM providers<br/>Groq, Gemini, OpenRouter"]
  GH["GitHub REST API"]
  PAGES["GitHub Pages<br/>read-only demo"]

  UI -- "GET JSON, POST with Bearer token" --> API
  API -- "SSE: status, step, end<br/>(resume with ?after / Last-Event-ID)" --> UI
  API <--> DB
  API -- enqueue / cancel --> W
  W --> CORE
  CORE <--> SB
  CORE <--> LLM
  CORE --> FILES
  FILES -- import-history --> DB
  CORE -- "open PR (verified only, allowlisted owner)" --> GH
  API -- "export-demo: web/public/demo/*.json" --> PAGES
```

- **Live runs** follow the SSE stream; on a dropped connection the app reconnects itself with
  `?after=<last event id>` and drops any event it has already seen, and it closes the stream on `end`.
- **Design:** "Green Build" (system in [`DESIGN.md`](DESIGN.md), product context in
  [`PRODUCT.md`](PRODUCT.md)). Every run is a grid of tests getting to green. The two signatures are the
  overview **test grid** (red to green once, beside a proof panel from a real verified run) and the **run
  matrix** (one column per agent step, red where a test failed, green where it passed). Pine ink on a fog
  page, pass green and fail red with an icon and words, Bricolage Grotesque for headlines, Schibsted Grotesk
  for the UI, Fragment Mono only for code. No blue or purple: `npm run lint` fails on any hue in 200°–300°.
- **Safety in the UI:** the token lives only in this browser's local storage and is sent only on POSTs;
  the demo build never reads, stores or sends one, and refuses every write. Everything shown from the
  backend is redacted again in the browser (keys, tokens, absolute paths).

## Repo watcher (Day 10)

Label an issue `autopilot` and Autopilot takes it from there: it queues a run, comments on the issue
that it started, and when the run finishes either opens the pull request (only for a fix the verifier
passed, after the same replay and re-verification as the Open button) or comments why it couldn't.

```powershell
# .env
AUTOPILOT_WATCH=your-name/your-repo            # several: comma-separated; add ":no-pr" to only comment
PR_ALLOWED_OWNERS=your-name                    # every watched owner must be allowlisted
GITHUB_TOKEN=...                               # fine-grained: Contents, Pull requests and Issues read/write
```

- It polls every 2 minutes (`AUTOPILOT_WATCH_INTERVAL`), so it needs no public URL or webhook and stays free.
- Each issue is handled once. To try again, start a run on it from the app.
- The dashboard lists watched repos, every issue picked up, its state and its PR.
- Comments never include secrets or local paths, and say plainly that they come from an automated agent.

## Better fixes (Day 11)

- **Several attempts, the verifier picks.** A run (or an eval: `autopilot eval --attempts 2`) can try up
  to 3 times, each in a fresh sandbox. It stops at the first fix the verifier passes; otherwise it keeps
  the attempt that passed the most checks. Tokens and time are summed over every attempt, so
  comparisons stay honest, and the timeline shows where each attempt starts and which one was kept.
- **Guardrails that fit the model.** Day 6 found that `gpt-oss-120b` never writes reply text, so the
  "state your hypothesis" rules dead-ended. `read_file`, `search_code` and `edit_file` now take an
  optional `reason` argument, which counts as the stated hypothesis or revised theory, and is shown
  as the step's text in the app.

### Small eval (Day 11, `evals/day11-smoke/`)

Two easy cases on Groq (`openai/gpt-oss-120b`), up to 2 attempts each, against the same cases in Day 6:

| Case | Day 6 (1 attempt) | Day 11 (up to 2) | Tokens, Day 6 to Day 11 |
|---|---|---|---|
| inflect-242 | verified, 15 steps | verified on attempt 1, 18 steps | 37k to 46k |
| tabulate-267 | rejected (no source change) | **verified on attempt 2**, all 10 checks incl. hidden upstream tests | 69k to 134k (both attempts) |

`tabulate-267` had never been resolved before (baseline or Day 6). Two cases are far too few to call
this a rate change, and pass@2 costs up to twice the tokens of pass@1; the full eval is the real test:
`autopilot eval --name day11 --provider groq --attempts 2` (a few cases a day on the free Groq tier;
re-running the same name resumes it), then `autopilot compare evals/day6 evals/day11`.

## Layout

```
autopilot/
  config.py      # free providers (PROVIDER_ORDER), :free enforcement, sandbox limits
  llm.py         # LLM client: backoff, provider fall-through, usage tracking
  sandbox.py     # Docker sandbox: exec with timeout, copy_in, install, tests, diff
  tools.py       # agent tools (JSON schemas + implementations) with path/command safety
  prompts.py     # system prompt (reproduce -> fix -> verify) + task template
  agent.py       # the agent loop, context compaction, AgentResult
  trajectory.py  # step-by-step log in runs/<timestamp>/
  cases.py       # real bug cases (cases/<id>/case.json): checkout at the pre-fix commit
  verifier.py    # independent checks after the agent stops -> VerificationReport
  github_client.py  # fetch an issue; commit the fix + open/update the PR (token-safe)
  replay.py      # --from-run: check a saved run still matches before opening its PR
  eval.py        # eval harness: run every case, categorise failures, write evals/<name>/
  compare.py     # before/after comparison of two evals -> evals/comparison.md
  pr_flow.py     # --from-run safety chain (replay, re-verify, publish), shared by CLI and API
  cli.py         # python -m autopilot.cli fix | eval | compare | serve | import-history | export-demo
  ops.py         # `autopilot doctor` and `autopilot cleanup`
  server/        # API: app, routes, worker, pipeline (attempts), SSE, SQLite models + migrations, security,
                 # demo export, usage.py (token budgets), watcher.py (repo watcher), web.py (serves web/dist)
data/                # SQLite index (gitignored)
demo/featured.json   # runs included in the demo export
cases/               # real bug cases with hidden upstream tests
evals/<name>/        # eval results: results.json, results.csv, summary.md
docker/Dockerfile.sandbox
examples/toy_repo/   # planted bug (median of an even-length list) + ISSUE.md
scripts/smoke_test.py
tests/               # offline unit tests (fake sandbox + fake LLM, no API calls)
web/                 # Day 8 React app: src/ (pages, components, lib), e2e/, public/demo/ (exported JSON)
docs/screenshots/    # README screenshots
.github/workflows/pages.yml  # builds and publishes the read-only demo
```

## Roadmap

- [x] Day 1: LLM client + sandbox
- [x] Day 2: agent loop + tools
- [x] Day 3: real bugs + prompt tuning
- [x] Day 4: verifier + open PR
- [x] Day 5: eval set of 8–10 bugs
- [x] Day 6: fix failure patterns + results table
- [x] Day 7: backend API, job queue, live streaming, demo export
- [x] Day 8: web app (live runs, replay, evals, demo mode)
- [x] Day 9: one command and one URL, sign-in link, `doctor`, packaging, CI, migrations, token budgets, run time limit, cleanup
- [x] Day 10: repo watcher (labelled issue in, comment and verified PR out)
- [x] Day 11: several attempts with the verifier picking, model-fit guardrails (full eval still to run)
