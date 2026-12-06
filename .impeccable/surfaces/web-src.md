---
version: 1
slug: "web-src"
primary_target: "web/src"
related_targets: []
---

## Scope

The whole Autopilot web app (web/src): overview, runs list, run page (live and replay), new run, evals and compare, cases, settings. Visitor mode: Operate.

## Audience and job

The operator decides whether a run produced a trustworthy fix and acts on it (open the PR, retry, cancel); the reviewer understands one run and the eval honesty in minutes. Proof is the run's own evidence: the failing test, the diff, the verifier checks, the step trace.

## Direction contract

THESIS: A run is an incident report, not a log. Each run states its outcome in one sentence and backs it with three chapters of evidence (reproduced, changed, checked); the raw step log is the appendix. Refuses the admin-dashboard arrangement of title bar, metric strip, table and side panel with every step at equal weight.

OWN-WORLD: White content ground, a second warm-neutral layer for panels and code, a deep plum shell (top bar) carrying the magenta route accent. Schibsted Grotesk for all UI text on a 1.2 rem scale, JetBrains Mono only for code, paths and ids. Verdict colours fixed (green, red, amber) with icon and word. Signature move: the step ribbon, one mark per step across the step budget (stub read, bar edit, hollow refused, red fail, green pass, flag finish, dashes unused), drawn wherever a run appears.

STORY: The visitor sees what each run was about (the issue title), whether it worked, and why to believe it, then opens the PR, replays the steps, or compares evals.

FIRST VIEWPORT: Run page: plum top bar with standard nav and Start a run; the issue title as the h1 with source and run id beneath; verdict badge plus the one-sentence outcome; a band with the full-width ribbon and steps, time, tokens; chapter 1 beginning. Overview: running and needs-attention runs first, then recent runs as ribbon rows.

FORM: Run Report (direction 2 of two mocked directions, chosen over Flight Strip). Corrected after the finish review: the two directions were mocked without a concept-seed roll, and the user chose between them by approving the recommendation ("ok go ahead witht the frontend redesign" after "2, Run Report, keeping the magenta accent"); those words do not pin the world themselves. the concept-seed roll was skipped, not unavailable. seed: none

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
