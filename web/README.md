# Autopilot web app

React + TypeScript + Vite front end for the Autopilot API. It has two modes:

| Mode | Command | Data | Writes |
|---|---|---|---|
| **Live** (default) | `npm run dev`, `npm run build` | the local API at `http://127.0.0.1:8000` | start/cancel runs, preview/open PRs (needs the token) |
| **Demo** | `npm run build:demo` | `public/demo/*.json` (from `python -m autopilot.cli export-demo`) | none: read-only, no token, hash routing, relative base for any GitHub Pages sub-path |

## Run it

```powershell
# from the repo root, terminal 1
python -m autopilot.cli serve
# terminal 2
cd web
npm install
npm run dev          # http://localhost:5173 (the only origin the API's CORS allows)
```

Open **Settings** and paste `AUTOPILOT_API_TOKEN` from the repo's `.env` (needed for POSTs only; GETs
and the live stream are open on localhost). The token stays in this browser's local storage.

## Scripts

| Script | What |
|---|---|
| `npm run dev` | dev server, live mode |
| `npm run build` / `build:demo` | colour check + typecheck + production build (`dist/`, `dist-demo/`) |
| `npm run lint` | ESLint + the banned-colour check + the contrast check |
| `npm run check:colors` | fails on any blue/indigo/violet/purple colour (hue 200°–300°) or colour class |
| `npm test` | Vitest unit and component tests |
| `npm run e2e` | Playwright: live app against a mocked API, plus a smoke test of the built demo |
| `npm run gen:api` | regenerate `src/api/schema.d.ts` from `src/api/openapi.json` |

To refresh the API types after a backend change: `python web/scripts/export_openapi.py`, then
`npm run gen:api`. Screenshots of every page at 1440, 1024 and 390 px in both themes:
`npx vite --mode demo --port 5174`, then `node scripts/screens.mjs http://localhost:5174/ screens`.

## Pages

- **Overview:** the animated proof hero, system status, what needs you, recent runs, and the latest eval as case tiles.
- **New run:** a case, a GitHub issue (allowlisted owners only) or the toy example; model and step limit.
- **Run (live):** steps arrive over SSE in plain language while the run matrix fills; a polite live region announces each one, and Elapsed, tokens and LLM calls refresh while it runs.
  Cancel stops it at the next step.
- **Run (replay):** finished runs. `j` / `k` move between steps, `o` opens one, **Play** re-enacts the
  run at 1×, 2× or 4×, and `?step=N` deep-links to a step (it opens on load).
- **Pull request panel:** for issue runs. Preview builds the PR from the saved verification; Open
  (verified runs only, after a confirmation) replays and re-verifies before opening it on GitHub.
- **Runs:** filter by status and verdict, page through.
- **Evals:** per-eval results by difficulty and outcome category; **Compare** shows per-case changes
  (newly resolved, regressed, ...), held-out cases and the caveats.
- **Cases:** each bug case, its issue text and its results across evals.
- **Settings:** API address and token (live only), theme (system, light, dark), animated background on or off.

## How it is built

```
src/
  api/         client.ts (fetch, errors, demo file mapping), queries.ts (TanStack Query),
               types.ts, schema.d.ts + openapi.json (generated)
  lib/         stream.ts (SSE reducer + reconnecting EventSource), useRunStream.ts, diff.ts (unified
               diff parser), highlight.ts (lazy Shiki), steps.ts, pr.ts, sanitize.ts, format.ts
  components/  Timeline, RunMatrix, ProofPanel, TestGrid, CaseTiles, DiffView, PrPanel, VerdictBadge, Charts (hand-built SVG), RunsTable, ...
  pages/       one file per page
  styles/      tokens.css (design tokens, light + dark), app.css
e2e/           Playwright specs and the mocked API (uses public/demo as data)
scripts/       check-colors.mjs, screens.mjs, export_openapi.py
```

- **Live stream.** `openRunStream` closes the EventSource on any error and reconnects itself with
  `?after=<last event id>` (1 s, 2 s, 4 s, 8 s, then every 15 s). The reducer drops any event at or below the last
  id, so a reconnect never duplicates a step, and the stream is closed for good on `end`.
- **Highlighting.** Shiki loads on first use in its own chunks (core, JS regex engine, Python grammar) with
  a CSS-variable theme, so syntax colours come from the design tokens.
- **Never shown:** secrets and absolute paths. The API redacts them; `sanitize()` does it again on every
  backend string the UI renders (tool output, errors, diffs, issue text).
- **Demo guards.** In demo mode `getToken()` is always empty, saving a token throws, every POST is
  refused before any network call, and run links only point at runs that were exported.

## Design: "Green Build"

The app looks like a build that goes green. Everything visual comes from CSS variables in
`src/styles/tokens.css`; components use tokens only.

| Token | Light | Dark | Used for |
|---|---|---|---|
| fog / bg | `#E8ECE4` | `#14221B` | page |
| paper / panel | `#F8FAF5` | `#1B2C23` | panels |
| pine / text | `#16271F` | `#E3EAE2` | ink, primary buttons, dark sections |
| moss / secondary | `#4A5A50` | `#9FB2A5` | secondary text |
| pass, pass-text | `#2F9E5E`, `#1E6B3E` | `#4CC27E` | fills, text |
| fail, fail-text, fail-tint | `#D4533B`, `#9E3624`, `#F6DED8` | `#E8735E` | fills, text, "before the fix" row |

`npm run check:contrast` checks every text pair in both themes for WCAG AA (70 pairs), and `check:colors`
still fails on any blue, indigo, violet or purple. Type: Bricolage Grotesque 800 for headlines and big
numbers, Schibsted Grotesk for the interface, Fragment Mono only for code, diffs and case ids. All three are
self-hosted (SIL OFL).

**What drives the background.** The overview hero is a 22 by 16 grid of "tests" (`lib/grid.ts` is the pure
model, `components/TestGrid.tsx` the DOM). Each column is a red layer with a green layer on top; CSS animates
the 22 column layers' opacity once (appear, then a left-to-right sweep in about 2.6 s) and stops. A tiny
timer (`lib/useProofSequence.ts`) sets three phases so the proof panel's "after the fix" and "verified" rows
arrive in step. About one cell in 30 stays hollow, like a skipped test. The proof panel uses the latest
verified run's real steps and verification; with no verified run the grid is neutral and says so. It pauses
while the tab is hidden, shows its finished frame under `prefers-reduced-motion`, restarts with **Replay the
proof**, and has an on/off switch in Settings.

**Performance.** Measured in Playwright on the dev server (so a production build is lighter): main-thread
time while the sweep plays is about 1.5 ms per frame at 60 fps, against 6.5 ms for the first version that
animated every cell. After it ends the cost is the same as with the background off (about 0.2 ms). A live run
with 60 streamed steps renders and handles 20 `j` key presses in about 1 s. `e2e/grid.spec.ts` asserts the
2 ms budget.

**The run matrix** (`components/RunMatrix.tsx`) draws one column per agent step from the API's `trace`
string: short and neutral for exploring and reading, medium for writing, outlined for a refused edit,
full-height red where a test failed, full-height green where it passed. It fills as steps stream in and, on
replay, step by step with the timeline.

Before and after images are in `design/green-build/compare/`; the reference board is
`references/green-build-board.png`.
