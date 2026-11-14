# Eval: baseline

**Resolved 2/9 (22%)** · 0 excluded · pass@1

Autopilot `b907205-dirty` · 2026-11-07 · step limit 25 · models: groq: `openai/gpt-oss-120b`, openrouter: `nvidia/nemotron-3-ultra-550b-a55b:free`, gemini: `gemini-3-flash-preview`

## Cases

| case | repo | difficulty | verdict | failure category | steps | tokens | time |
|---|---|---|---|---|---|---|---|
| boltons-393 | mahmoud/boltons | hard | rejected | no source change | 25 | 90,620 | 17m 01s |
| cachetools-405 | tkem/cachetools | easy | rejected | fix breaks existing tests | 25 | 110,469 | 20m 07s |
| cachetools-423 | tkem/cachetools | medium | verified | resolved | 13 | 40,749 | 8m 05s |
| inflect-242 | jaraco/inflect | easy | rejected | no source change | 25 | 74,233 | 17m 15s |
| more-itertools-1304 | more-itertools/more-itertools | medium | verified | resolved | 16 | 48,298 | 8m 04s |
| parse-220 | r1chardj0n3s/parse | hard | rejected | step limit | 25 | 99,736 | 21m 35s |
| semver-484 | python-semver/python-semver | medium | rejected | no source change | 25 | 97,366 | 17m 06s |
| tabulate-267 | astanin/python-tabulate | easy | rejected | no source change | 25 | 80,010 | 16m 04s |
| validators-373 | python-validators/validators | medium | rejected | step limit | 25 | 109,477 | 19m 29s |

## Totals and averages

| scope | cases | steps | tokens | time | avg steps | avg tokens | avg time |
|---|---|---|---|---|---|---|---|
| all runs | 9 | 204 | 750,958 | 144m 46s | 22.7 | 83,440 | 16m 05s |
| resolved only | 2 | 29 | 89,047 | 16m 09s | 14.5 | 44,524 | 8m 04s |

## Failure categories

| category | cases |
|---|---|
| resolved | 2 |
| fix breaks existing tests | 1 |
| no source change | 4 |
| step limit | 2 |

## Resolved rate by difficulty

| difficulty | resolved |
|---|---|
| easy | 0/3 (0%) |
| medium | 2/4 (50%) |
| hard | 0/2 (0%) |

## Notes

- **inflect-242:** category corrected from 'step limit' to 'no source change': the only 'source' change was a LICENSE file that inflect's build tooling wrote during install, not the agent (harness bug, fixed in Sandbox.install). The agent made no source edit; verdict unchanged (rejected).
- **parse-220:** Groq's daily quota ran out mid-case: 21 steps on groq gpt-oss-120b, 4 on openrouter nemotron-3-ultra:free.
- **validators-373:** Groq's daily quota ran out mid-case: 14 steps on groq gpt-oss-120b, 11 on openrouter nemotron-3-ultra:free.
