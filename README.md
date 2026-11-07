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

## Setup (Windows, PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
Copy-Item .env.example .env         # then add at least one free API key
docker build -t autopilot-sandbox:latest -f docker/Dockerfile.sandbox .
python scripts/smoke_test.py --sandbox   # no API key needed
python scripts/smoke_test.py             # full check (2 LLM calls)
```

Free keys: [Gemini](https://aistudio.google.com/apikey) · [Groq](https://console.groq.com/keys) · [OpenRouter](https://openrouter.ai/keys)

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

The loop also steers the agent away from patterns seen in real runs: re-reading unchanged code
gets a note to act instead, a fix that breaks an existing test gets a note naming that test, and a
long exploration with no repro test yet gets one nudge to write it.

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
| `finish` | ends the run with a summary |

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
  cli.py         # python -m autopilot.cli fix ...
cases/               # real bug cases with hidden upstream tests
docker/Dockerfile.sandbox
examples/toy_repo/   # planted bug (median of an even-length list) + ISSUE.md
scripts/smoke_test.py
tests/               # offline unit tests (fake sandbox + fake LLM, no API calls)
```

## Roadmap

- [x] Day 1: LLM client + sandbox
- [x] Day 2: agent loop + tools
- [x] Day 3: real bugs + prompt tuning
- [x] Day 4: verifier + open PR
- [ ] Day 5: eval set of 8–10 bugs
- [ ] Day 6: fix failure patterns + results table
- [ ] Day 7: README polish + demo video
