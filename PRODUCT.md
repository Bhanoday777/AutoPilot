# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Two audiences, weighted equally:

- **The operator:** a developer running Autopilot locally on repositories they own. They start runs (a bug case, a GitHub issue, the toy example), follow them live, decide whether to trust a fix, and open the pull request. With the repo watcher on, they mostly come back to see what happened to labelled issues.
- **The reviewer:** someone opening the read-only demo on GitHub Pages (a recruiter, interviewer or engineer) with no context, judging in a few minutes what the project does and whether its results are honest.

## Product Purpose

Autopilot takes a GitHub issue, reproduces the bug inside a Docker sandbox, fixes it, has an independent verifier check the fix, and opens a pull request only when the fix is verified. The web app is where runs are started, watched, replayed and judged, and where eval results are read. Success: the operator can tell at a glance whether a run produced a trustworthy fix and why, and the reviewer understands the loop and its evidence without a walkthrough.

## Positioning

Only verified fixes ship. Every fix starts with a failing reproduction test written from the issue; a separate verifier (repro fails before and passes after, existing tests untouched, no skipped tests, small diff, and hidden upstream tests for eval cases) must pass before any PR is opened. Evals are reported honestly, failures and small-sample caveats included.

## Operating Context

- Runs on the operator's machine: `autopilot serve` serves the app and API on 127.0.0.1; Docker Desktop provides the sandbox.
- Free LLM tiers only (Groq, Gemini, OpenRouter). Runs take minutes and include deliberate pacing waits; Groq's free tier allows about 200k tokens a day.
- A run is a sequence of up to 25 agent steps (read, search, edit, run tests, finish), optionally repeated in up to 3 attempts, followed by the verifier.
- The repo watcher turns issues labelled `autopilot` into runs, comments and pull requests on allowlisted repositories.
- Evals run the agent once per bug case (pass@1, or best of N) and compare versions (baseline, day6, day11-smoke).

## Capabilities and Constraints

- Pages: overview, new run, run (live and replay), runs list, evals and eval comparison, cases, settings.
- Live runs stream over SSE; replay supports keyboard stepping and deep links to a step.
- The demo build is read-only, static, and never handles a token.
- Never display secrets or absolute local paths; everything from the backend is redacted twice.
- No blue, indigo, violet or purple accent (hue 200°–300°), enforced by `npm run check:colors`. Verdict colours are fixed: pass green, fail red, running or unverified amber, always paired with an icon and a word.
- Free resources only: no paid services, fonts are self-hosted (Bricolage Grotesque, Schibsted Grotesk, Fragment Mono).

## Evidence on Hand

- Real runs, steps, diffs and verifier reports in `web/public/demo/` and `runs/`.
- Real evals: `evals/baseline` (2 of 9), `evals/day6` (3 of 9 original, 0 of 3 held-out), `evals/day11-smoke` (2 cases, both verified with up to 2 attempts).
- 12 real bug cases from open-source Python projects in `cases/`.
- A real issue-to-PR loop on `Bhanoday777/AutoPilot-demo` (issue #1, PR #2).
- No users, testimonials or benchmarks beyond these; never invent any.

## Product Principles

1. Evidence before claims: show the failing test, the diff and the checks that justify every verdict.
2. Honesty over polish: failures, refusals, limits and small samples are shown plainly.
3. Tell the run's story: a person should see what happened in a run without reading every step.
4. The operator's time is scarce: the state of every run and labelled issue is readable at a glance.

## Accessibility & Inclusion

WCAG 2.2 AA: contrast checked for every token pair in both themes, visible focus, keyboard operation (including run replay), a polite live region for new steps, and reduced motion respected.
