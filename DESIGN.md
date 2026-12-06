---
name: Autopilot
description: Green Build. Every run is a grid of tests trying to get to green; a fix counts only when the tests say so.
colors:
  fog: "#e8ece4"
  paper: "#f8faf5"
  pine: "#16271f"
  moss: "#4a5a50"
  faint: "#5b6b61"
  line: "#c5cec3"
  line-soft: "#dde3da"
  edge: "#7d8c82"
  pass: "#2f9e5e"
  pass-text: "#1e6b3e"
  pass-tint: "#dcefe2"
  on-pass: "#0d1a13"
  fail: "#d4533b"
  fail-text: "#9e3624"
  fail-tint: "#f6ded8"
  warn: "#a8741a"
  warn-text: "#7a5000"
  warn-tint: "#f3e7c9"
  neutral-cell: "#c5d0c3"
  sunk: "#16271f"
  on-sunk: "#e3eae2"
  on-sunk-muted: "#9fb2a5"
  sunk-add: "#1f3b2b"
  sunk-del: "#3b2420"
  fog-dark: "#14221b"
  paper-dark: "#1b2c23"
  text-dark: "#e3eae2"
  moss-dark: "#9fb2a5"
  pass-dark: "#4cc27e"
  fail-dark: "#e8735e"
typography:
  hero:
    fontFamily: "Bricolage Grotesque, Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "4.25rem"
    fontWeight: 800
    lineHeight: 0.98
    letterSpacing: "-0.03em"
  display:
    fontFamily: "Bricolage Grotesque, Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "2.75rem"
    fontWeight: 800
    lineHeight: 1.04
    letterSpacing: "-0.03em"
  headline:
    fontFamily: "Bricolage Grotesque, Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "2rem"
    fontWeight: 800
    lineHeight: 1.05
    letterSpacing: "-0.03em"
  title:
    fontFamily: "Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 700
    lineHeight: 1.15
    letterSpacing: "-0.015em"
  subtitle:
    fontFamily: "Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "1.1875rem"
    fontWeight: 650
    lineHeight: 1.3
  body:
    fontFamily: "Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
  body-small:
    fontFamily: "Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Schibsted Grotesk, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 500
    lineHeight: 1.5
  code:
    fontFamily: "Fragment Mono, ui-monospace, Cascadia Mono, Consolas, monospace"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: 1.6
rounded:
  cell: "6px"
  tile: "10px"
  panel: "18px"
  pill: "999px"
spacing:
  s1: "4px"
  s2: "8px"
  s3: "12px"
  s4: "16px"
  s5: "24px"
  s6: "32px"
  s7: "48px"
  s8: "72px"
components:
  button-primary:
    backgroundColor: "{colors.pine}"
    textColor: "{colors.paper}"
    rounded: "{rounded.pill}"
    padding: "0 24px"
    height: "44px"
  button-secondary:
    backgroundColor: "{colors.fog}"
    textColor: "{colors.pine}"
    rounded: "{rounded.pill}"
    padding: "0 24px"
    height: "44px"
  input-text:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.pine}"
    rounded: "14px"
    padding: "8px 16px"
    height: "46px"
  badge-verified:
    backgroundColor: "{colors.pass-tint}"
    textColor: "{colors.pass-text}"
    typography: "{typography.body-small}"
    rounded: "{rounded.pill}"
    padding: "4px 12px 4px 9px"
  badge-rejected:
    backgroundColor: "{colors.fail-tint}"
    textColor: "{colors.fail-text}"
    typography: "{typography.body-small}"
    rounded: "{rounded.pill}"
    padding: "4px 12px 4px 9px"
  badge-pending:
    backgroundColor: "{colors.warn-tint}"
    textColor: "{colors.warn-text}"
    typography: "{typography.body-small}"
    rounded: "{rounded.pill}"
    padding: "4px 12px 4px 9px"
  rail-link-active:
    backgroundColor: "{colors.pine}"
    textColor: "{colors.paper}"
    rounded: "{rounded.pill}"
    padding: "10px 16px"
  panel:
    backgroundColor: "{colors.paper}"
    rounded: "{rounded.panel}"
    padding: "24px"
  proof-before:
    backgroundColor: "{colors.fail-tint}"
    textColor: "{colors.fail-text}"
    rounded: "14px"
    padding: "16px 24px"
  proof-after:
    backgroundColor: "{colors.pass}"
    textColor: "{colors.on-pass}"
    rounded: "14px"
    padding: "16px 24px"
  diff-panel:
    backgroundColor: "{colors.sunk}"
    textColor: "{colors.on-sunk}"
    rounded: "{rounded.panel}"
    padding: "24px"
  case-tile-resolved:
    backgroundColor: "{colors.pass}"
    textColor: "{colors.on-pass}"
    rounded: "{rounded.tile}"
    padding: "12px 16px"
---

# Design System: Autopilot

## Overview

**Creative North Star: "Green Build"**

Every run is a grid of tests trying to get to green. Red means the bug is reproduced; green means the fix is proven. The interface borrows that one picture and spends all of its boldness there: a fog-coloured page, paper panels, pine ink, and two places where colour is loud, the test grid on the overview and the run matrix on every run. Everything around them stays quiet so the red-to-green story reads first.

The page is soft and rounded rather than flat and ruled: panels at 18px, pill buttons, 6px cells. Depth comes from one soft shadow on a few raised panels and from tone (fog under paper, a dark pine panel for code and diffs). The dark theme keeps the same structure on a deep green-black ground; it follows the OS and has a manual toggle (system, light, dark) at the foot of the left rail.

Navigation is a left rail: a lowercase "autopilot" wordmark in Bricolage, the five pages, the active page as a filled pine pill, and at the foot the queue status (three pulsing cells while a run is going), the Start a run button and the theme toggle. Under 900px the rail becomes a top bar.

**Key Characteristics:**
- Fog page, paper panels, pine ink; pass green and fail red as the only saturated colours.
- Verdicts never travel alone: colour, an icon and words ("Verified, 9 of 9 checks").
- Bricolage Grotesque 800 for headlines and big numbers, Schibsted Grotesk for the interface, Fragment Mono only for code, diffs and case ids.
- The test grid (overview) and the run matrix (every run) are the two signatures, and both mirror real data.
- No gradients except the fade mask that dissolves the hero grid behind the headline.

## Colors

A quiet green-grey palette with two saturated verdict hues. Every text and background pair clears WCAG AA in both themes (`npm run check:contrast` checks 70 pairs).

### Surfaces and ink
- **Fog** (`#e8ece4`, dark `#14221b`): the page.
- **Paper** (`#f8faf5`, dark `#1b2c23`): panels, inputs, the run feed.
- **Pine** (`#16271f`, dark text `#e3eae2`): ink, primary buttons, the active rail pill. In dark mode the interactive surface inverts (`--ink` and `--on-ink`).
- **Moss** (`#4a5a50`) for secondary text, **faint** (`#5b6b61`) for tertiary, **line** and **line-soft** for borders and dividers, **edge** (`#7d8c82`) for input borders that must reach 3:1.

### Verdicts
- **Pass** (`#2f9e5e`, dark `#4cc27e`) is a fill: green cells, the "after the fix" panel, resolved tiles, filled check squares. Text on it is **on-pass** (`#0d1a13`). **Pass-text** (`#1e6b3e`) is the colour for green words on light grounds.
- **Fail** (`#d4533b`, dark `#e8735e`) is a fill: red cells and columns. **Fail-text** (`#9e3624`) is for red words; **fail-tint** (`#f6ded8`) is the "before the fix" panel.
- **Warn** amber (`#a8741a`, text `#7a5000`, tint `#f3e7c9`) means running, queued or unverified.
- **Neutral cell** (`#c5d0c3`) is a step that neither passed nor failed (reading, searching).

### The dark pine panel
**Sunk** (`#16271f`, `#0e1a14` in dark mode) holds diffs, code, tool output and the "how it works" band in both themes, with its own text, add and delete tones. Syntax colours come from the Shiki variables in `tokens.css`.

### Named Rules
**The No Cool Hue Rule.** No blue, indigo, violet or purple anywhere (hue 200 to 300). `web/scripts/check-colors.mjs` fails the build on it, including named colours and Tailwind-style utility classes.

**The Verdict Never Alone Rule.** Pass, fail and warn always arrive with an icon and a word. A filled square is passed, an outlined square is not applicable or not resolved; colour is never the only signal.

**The Green Is Earned Rule.** Green means a test passed or a fix was verified. It is not a brand decoration; the primary action is pine, not green.

**The AA Pair Rule.** A new token pair is added to `scripts/check-contrast.mjs` before it ships.

## Typography

**Display Font:** Bricolage Grotesque 800 (with Schibsted Grotesk, system-ui)
**Body Font:** Schibsted Grotesk 400, 500, 600 (with system-ui, sans-serif)
**Mono Font:** Fragment Mono (with ui-monospace, Cascadia Mono, Consolas, monospace)

**Character:** Bricolage is a heavy, slightly quirky grotesque that gives the headline, the issue title and the big "3 of 12" real weight at tight tracking and a line height near 1. Schibsted carries everything people read. Fragment Mono is kept for what a developer would copy: code, diffs, case ids.

All three are self-hosted variable or static woff2 files (latin and latin-ext, SIL OFL 1.1, licences in `web/src/assets/fonts/`). No third-party font requests.

### Hierarchy
- **Hero** (Bricolage 800, 4.25rem, 0.98, -0.03em): the overview headline "Bug report in. Proven fix out." Drops to 3rem under 900px.
- **Display** (Bricolage 800, 2.75rem, 1.04): run page title (the issue title, held to 26ch) and page titles. 2.125rem under 640px.
- **Headline** (Bricolage 800, 2rem): section headlines on the overview ("Tested on real bugs, scored honestly.") and eval names. The big score is Bricolage at 4.5rem.
- **Title** (Schibsted 700, 1.5rem): section h2s such as Recent runs and The proof.
- **Subtitle** (650, 1.1875rem): run row titles, the outcome sentence.
- **Body** (400, 1rem, 1.5): prose and table cells; measure up to 64ch.
- **Body small** (0.875rem): metadata, help text, badges.
- **Label** (0.8125rem, 500): fact labels, table headers, proof row labels; sentence case, never uppercase or tracked out.
- **Code** (Fragment Mono, 0.8125rem, 1.6): diffs, tool arguments, run and case ids. Ligatures off.

### Named Rules
**The Mono Is For Copyables Rule.** Fragment Mono appears only on code, diffs and case or run ids. Labels, numbers, headings and buttons are Schibsted or Bricolage.

**The Display Is For Few Words Rule.** Bricolage is for headlines and big numbers. It is never used for body text or small labels.

**The Whole Headline Rule.** A headline is set in one weight and one colour; no single word is accented.

## Layout

A left rail of 232px beside a main column of at most 1160px (780px for forms and settings) with 48px top and 32px side padding. Panels are separated by 48px (72px around the dark band); inside panels the rhythm is 12 to 24px. Spacing uses 4, 8, 12, 16, 24, 32, 48, 72.

**Overview.** The hero is two columns: headline, lead and buttons on the left; the test grid behind the right half, dissolving toward the headline with a mask, and a proof card from the latest verified run floating on it. Below: system status, what needs you, recent runs (a hairline-divided feed, each row with its own run matrix), the dark "how it works" band, and the latest eval as a big score above case tiles.

**Run page.** Head (issue title, meta, large verdict badge, actions), the outcome sentence, a panel holding the full-width run matrix and its facts, then two columns: "What the agent did" (the step list, 1.15fr) and "The proof" (1fr): before and after rows, the verifier checks, the fix in the pine diff panel, the pull request.

**Responsive.** At 1100px the two-column areas stack. At 900px the rail becomes a top bar (wordmark, Start a run and theme button on one row, the nav wrapping below) and the hero stacks with the grid under the copy, masked toward the bottom. At 640px, tables become label and value stacks using each cell's `data-label`, and large type steps down.

## Elevation & Depth

Mostly tonal: fog under paper, paper under a dark pine panel. One soft shadow style (`--shadow`: a 1px contact shadow plus a 28px ambient one) is used on raised cards: the proof card, the step list, verifier checks. Hairlines (line-soft) divide rows inside a panel.

### Named Rules
**The One Shadow Rule.** There is a single shadow definition. Nothing gets a second, harder, or coloured shadow.

## Shapes

Soft and consistent. Panels 18px, tiles 10px, test cells and step cells 5 to 6px, proof rows 14px, inputs 14px. Buttons, badges, the rail pill and segmented controls are pills. The run matrix's columns have rounded tops; hollow shapes (a skipped test, a refused edit, an unresolved case) are outlined at 1.5px in the same radius, never a different shape.

## Components

### Buttons
Pill-shaped, 44px high (36px small), 1.5px pine outline for secondary, solid pine (`--ink`) for the one primary action in a region. Labels are plain verbs with no arrows: Start a run, Replay the proof, Preview pull request. Press scales to 0.97 over 120ms; hover tint is gated to `(hover: hover) and (pointer: fine)`.

### Verdict Badge
A pill with an icon, the word and, when there is one, the detail right after it ("Verified, 9 of 9 checks"). Tints are pass-tint, fail-tint and warn-tint; the large variant sits in the run header.

### Inputs / Fields
Paper fill, 1.5px edge border, 14px radius, 46px high. Switches are a pill track with a round thumb; checked is pass green.

### Navigation
The left rail described above. The active item is a filled pine pill; hover is a line-soft wash. The queue status is a polite live region.

### Test Grid (signature 1)
22 by 16 rounded cells. Each column is a red layer under a green layer; CSS animates the 22 column layers' opacity once on load: columns appear red (about 0.5s), then sweep to green left to right (about 2.6s in all), then stop. About 1 cell in 30 is hollow, like a skipped test. The proof panel's "after the fix" and "verified" rows reveal in step with the sweep through a small timer. It pauses while the tab is hidden, shows the finished green frame under `prefers-reduced-motion`, restarts with Replay the proof, and can be switched off in Settings. With no verified run the cells are neutral and the page says so. Cost is about 1.5 ms of main-thread time per frame.

### Run Matrix (signature 2)
One column per agent step, drawn from the API's `trace` string (`autopilot/server/trace.py`):
- `e` read or search, and `n` a reply without a tool: a short neutral column.
- `w` write: a medium column in edge grey.
- `r` refused by a guardrail: an outlined column in fail red.
- `f` test failed: a full-height red column.
- `p` test passed: a full-height green column.
- `d` finished: a medium pine column.
- Unused budget: a thin dash; while live, the next slot pulses.
- `|` a new attempt: a gap.

Sizes s, m, l and xl. It is an image whose accessible name is a generated sentence ("11 of 25 steps: ..."). It fills over the live stream and, on replay, step by step in sync with the timeline.

### Proof Panel
"Before the fix: Fails (returned 3, expected 2.5)" on fail-tint, then "After the fix: Passes (full suite 4 passed)" as a solid pass-green row, then the verdict line. The verifier checklist beside it uses filled squares for passed checks and outlined squares for not applicable.

### Step List
Plain-language sentences ("Ran the new test", "Wrote the new test"), each with a small cell that says how it went and a chip (Passes, Fails, Refused, Done). The raw tool call, the model's reason, any diff and the tool output appear only when a step is expanded.

### Case Tiles
The eval's cases as tiles: filled pass green is resolved, outlined is not. Each shows the case id (mono) and the outcome in words, and links to the case.

### Diff Panel
The pine panel in both themes, Fragment Mono, add and delete lines on sunk-add and sunk-del, with a sign column and line numbers.

## Motion

One orchestrated moment: the hero sequence. Everything else answers an action: button press (120ms), chevron rotation (150ms), a new live step arriving (220ms), the switch thumb. All use `cubic-bezier(0.23, 1, 0.32, 1)`. Pulses (skeletons, the live slot, the rail dots) stop under reduced motion.

## Do's and Don'ts

### Do:
- **Do** pair every verdict colour with its icon and its words.
- **Do** keep green for passing tests and verified fixes, and red for failing ones.
- **Do** draw the run matrix wherever a run appears, using the trace alphabet's marks and no new ones.
- **Do** write plain, active, sentence-case copy: "Ran the new test", "Queue is empty".
- **Do** use only real data in the grid's proof panel; with none, say so.
- **Do** add every new text and background pair to the contrast check.
- **Do** respect reduced motion and pause the grid while the tab is hidden.

### Don't:
- **Don't** use any blue, indigo, violet or purple.
- **Don't** set eyebrows in capitals, join meta text with middle dots, or put arrows on buttons.
- **Don't** set small labels in mono.
- **Don't** accent one word of a headline.
- **Don't** add gradients; the hero mask is the only one.
- **Don't** chop content into identical card grids; vary the form (feed rows, tiles, a dark band, a big number).
- **Don't** load fonts from a third party.
