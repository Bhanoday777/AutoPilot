# Baseline vs day6

Original cases: **baseline 2/9 (22%) → day6 3/9 (33%)**
Held-out: **0/3 (0%)**

- baseline: `b907205-dirty` · 2026-11-07 · groq: `openai/gpt-oss-120b`, openrouter: `nvidia/nemotron-3-ultra-550b-a55b:free`, gemini: `gemini-3-flash-preview` · provider fallback allowed · step limit 25 · no explore limit
- day6: `bf19ddf-dirty` · 2026-11-14 · groq: `openai/gpt-oss-120b` · pinned to groq (no fallback) · step limit 25 · explore limit 6

## Original cases

| case | difficulty | baseline | day6 | change | steps | tokens |
|---|---|---|---|---|---|---|
| boltons-393 | hard | no source change | no source change | = still unresolved | 25 → 25 | 90,620 → 82,367 |
| cachetools-405 | easy | fix breaks existing tests | fix breaks existing tests | = still unresolved | 25 → 25 | 110,469 → 115,324 |
| cachetools-423 | medium | resolved | resolved | = still resolved | 13 → 10 | 40,749 → 31,589 |
| inflect-242 | easy | no source change | resolved | ✅ newly resolved | 25 → 15 | 74,233 → 37,081 |
| more-itertools-1304 | medium | resolved | no source change | ❌ regressed | 16 → 25 | 48,298 → 77,853 |
| parse-220 | hard | step limit | no source change | = still unresolved | 25 → 25 | 99,736 → 102,756 |
| semver-484 | medium | no source change | no source change | = still unresolved | 25 → 25 | 97,366 → 75,185 |
| tabulate-267 | easy | no source change | no source change | = still unresolved | 25 → 25 | 80,010 → 69,314 |
| validators-373 | medium | step limit | resolved | ✅ newly resolved | 25 → 25 | 109,477 → 90,128 |

## Held-out cases

Added before any Day 6 change and never used while tuning; run only in the final eval.

| case | difficulty | result | verdict | steps | tokens |
|---|---|---|---|---|---|
| emoji-117 | medium | no source change | rejected | 25 | 69,351 |
| humanize-333 | easy | no source change | rejected | 25 | 71,345 |
| tenacity-478 | hard | no source change | rejected | 25 | 88,183 |

## Failure categories (original cases)

| category | baseline | day6 |
|---|---|---|
| resolved | 2 | 3 |
| fix breaks existing tests | 1 | 1 |
| no source change | 4 | 5 |
| step limit | 2 | 0 |

## Notes

- **Small sample.** With 9 original cases, one case is 11 points of resolve rate, and each case ran once (pass@1). Changes of one or two cases may be noise; read the per-case table and the trajectories, not just the headline.
- **Mixed providers in the baseline** (its daily quota ran out mid-case, so these were finished by another model): parse-220: baseline used groq + openrouter; validators-373: baseline used groq + openrouter.
