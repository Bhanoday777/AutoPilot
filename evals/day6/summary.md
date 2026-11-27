# Eval: day6

**Resolved 3/12 (25%)** · 0 excluded · pass@1

Autopilot `bf19ddf-dirty` · 2026-11-14 · step limit 25 · models: groq: `openai/gpt-oss-120b` · pinned provider: groq (no fallback) · explore limit 6

## Cases

| case | repo | difficulty | verdict | failure category | steps | tokens | time |
|---|---|---|---|---|---|---|---|
| boltons-393 | mahmoud/boltons | hard | rejected | no source change | 25 | 82,367 | 17m 04s |
| cachetools-405 | tkem/cachetools | easy | rejected | fix breaks existing tests | 25 | 115,324 | 21m 03s |
| cachetools-423 | tkem/cachetools | medium | verified | resolved | 10 | 31,589 | 6m 03s |
| emoji-117 | carpedm20/emoji | medium | rejected | no source change | 25 | 69,351 | 13m 08s |
| humanize-333 | python-humanize/humanize | easy | rejected | no source change | 25 | 71,345 | 13m 08s |
| inflect-242 | jaraco/inflect | easy | verified | resolved | 15 | 37,081 | 6m 05s |
| more-itertools-1304 | more-itertools/more-itertools | medium | rejected | no source change | 25 | 77,853 | 15m 05s |
| parse-220 | r1chardj0n3s/parse | hard | rejected | no source change | 25 | 102,756 | 21m 03s |
| semver-484 | python-semver/python-semver | medium | rejected | no source change | 25 | 75,185 | 17m 01s |
| tabulate-267 | astanin/python-tabulate | easy | rejected | no source change | 25 | 69,314 | 15m 04s |
| tenacity-478 | jd/tenacity | hard | rejected | no source change | 25 | 88,183 | 19m 06s |
| validators-373 | python-validators/validators | medium | verified | resolved | 25 | 90,128 | 16m 10s |

## Totals and averages

| scope | cases | steps | tokens | time | avg steps | avg tokens | avg time |
|---|---|---|---|---|---|---|---|
| all runs | 12 | 275 | 910,476 | 180m 01s | 22.9 | 75,873 | 15m 00s |
| resolved only | 3 | 50 | 158,798 | 28m 18s | 16.7 | 52,933 | 9m 26s |

## Failure categories

| category | cases |
|---|---|
| resolved | 3 |
| fix breaks existing tests | 1 |
| no source change | 8 |

## Resolved rate by difficulty

| difficulty | resolved |
|---|---|
| easy | 1/4 (25%) |
| medium | 2/5 (40%) |
| hard | 0/3 (0%) |
