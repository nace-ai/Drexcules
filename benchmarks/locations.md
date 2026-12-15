# Finding source without generating an answer

Each [row](locations.csv) represents a fresh request to locate code. No generator, code change or grader runs. Only the evaluator has the target ranges. A hit means a displayed excerpt overlaps one of them. A confident hit uses the historical threshold of 0.9 on the highest candidate probability.

The 20 [public questions](locations.toml) concern HTTPX and Rich. All 32 include 12 more questions about a private project. The 40 Verified development issues include 13 from the uncertain search panel. For comparability the target includes patch context and the line just after each original hunk. Overlap can be incidental. See [the end-to-end runs](measurements.md) for actual success.

Orientation uses the installed CLI’s 3,000-character `--scout-budget`. Search uses the 6,000-character lookup budget. Both run the standalone scout once. In a live session System 1 can directly open named files during orientation and choose a search as a separate step, even before the first generation. The [early evidence analysis](verified.md#did-the-first-lookup-reach-the-reference-change) measures those actual reads against the lines affected by the reference change.

Walk runs the standalone tree search from a local index, even on easy questions. The two search methods run separately. Median search time excludes index building. Index time is summed once per source tree. Requests include retries and rate limits. Asks count logical batches. The money column prices reported input at $0.04 per million. All volume and cost columns are totals.

## Public questions

| Build | Method | Hit | First | Hit when sure | Median s | Mean s | Index s | Asks | Failed asks | Requests | 429 | HTTP errors | Questions | In | Out | $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Drexon | Orientation (3,000) | 20/20 | 20 | 11/11 | 0.83 | 0.87 | 0.00 | 41 | 0 | 41 | 0 | 0 | 338 | 56182 | 32580 | 0.00225 |
| Previous | Orientation (3,000) | 16/20 | 16 | 16/17 | 0.60 | 0.63 | 0.00 | 40 | 0 | 40 | 0 | 0 | 480 | 148012 | 17381 | 0.00592 |
| Drexon | Search (6,000) | 20/20 | 20 | 11/11 | 0.81 | 0.82 | 0.00 | 40 | 0 | 40 | 0 | 0 | 326 | 53931 | 32151 | 0.00216 |
| Frozen e5003e8 | Search (6,000) | 20/20 | 20 | 11/11 | 0.94 | 0.96 | 0.00 | 40 | 0 | 40 | 0 | 0 | 326 | 53931 | 32151 | 0.00216 |
| First candidate | Search (6,000) | 20/20 | 20 | 11/11 | 0.85 | 0.83 | 0.00 | 40 | 0 | 40 | 0 | 0 | 323 | 53105 | 30325 | 0.00212 |
| Previous | Search (6,000) | 16/20 | 16 | 16/17 | 0.61 | 0.64 | 0.00 | 40 | 0 | 40 | 0 | 0 | 480 | 148012 | 17381 | 0.00592 |
| Drexon | Walk (6,000) | 20/20 | 19 | — | 5.10 | 5.74 | 2.89 | 1137 | 0 | 1350 | 213 | 213 | 3751 | 998785 | 139989 | 0.03995 |
| Previous | Walk (6,000) | 20/20 | 19 | — | 5.10 | 6.15 | 0.46 | 1132 | 0 | 1452 | 320 | 320 | 3805 | 979047 | 137283 | 0.03916 |

## All questions

| Build | Method | Hit | First | Hit when sure | Median s | Mean s | Index s | Asks | Failed asks | Requests | 429 | HTTP errors | Questions | In | Out | $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Drexon | Orientation (3,000) | 31/32 | 31 | 17/17 | 0.85 | 0.88 | 0.00 | 66 | 0 | 66 | 0 | 0 | 555 | 85362 | 45533 | 0.00341 |
| Previous | Orientation (3,000) | 26/32 | 26 | 26/29 | 0.62 | 0.65 | 0.00 | 64 | 0 | 64 | 0 | 0 | 768 | 253610 | 27856 | 0.01014 |
| Drexon | Search (6,000) | 31/32 | 31 | 17/17 | 0.81 | 0.81 | 0.00 | 64 | 0 | 64 | 0 | 0 | 531 | 80884 | 44676 | 0.00324 |
| Frozen e5003e8 | Search (6,000) | 31/32 | 31 | 17/17 | 0.95 | 0.98 | 0.00 | 64 | 0 | 64 | 0 | 0 | 531 | 80884 | 44676 | 0.00324 |
| First candidate | Search (6,000) | 31/32 | 31 | 17/17 | 0.83 | 0.83 | 0.00 | 64 | 0 | 64 | 0 | 0 | 527 | 79990 | 42724 | 0.00320 |
| Previous | Search (6,000) | 26/32 | 26 | 26/29 | 0.59 | 0.62 | 0.00 | 64 | 0 | 64 | 0 | 0 | 768 | 253610 | 27856 | 0.01014 |
| Drexon | Walk (6,000) | 32/32 | 30 | — | 5.32 | 5.87 | 2.95 | 1869 | 0 | 2266 | 397 | 397 | 5520 | 1545397 | 202435 | 0.06182 |
| Previous | Walk (6,000) | 32/32 | 30 | — | 5.84 | 6.39 | 0.64 | 1864 | 0 | 2511 | 647 | 647 | 5694 | 1525659 | 199729 | 0.06103 |

## Verified

| Build | Method | Hit | First | Hit when sure | Median s | Mean s | Index s | Asks | Failed asks | Requests | 429 | HTTP errors | Questions | In | Out | $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Drexon | Orientation (3,000) | 27/40 | 27 | 25/32 | 1.03 | 1.19 | 0.00 | 71 | 0 | 71 | 0 | 0 | 807 | 189573 | 40959 | 0.00758 |
| Previous | Orientation (3,000) | 23/40 | 23 | 23/32 | 1.15 | 1.18 | 0.00 | 80 | 0 | 80 | 0 | 0 | 960 | 369234 | 34801 | 0.01477 |
| Drexon | Search (6,000) | 31/40 | 30 | 28/32 | 1.06 | 1.21 | 0.00 | 71 | 0 | 71 | 0 | 0 | 807 | 189573 | 40959 | 0.00758 |
| Frozen e5003e8 | Search (6,000) | 29/40 | 29 | 27/32 | 1.17 | 1.41 | 0.00 | 73 | 0 | 73 | 0 | 0 | 831 | 193722 | 40822 | 0.00775 |
| First candidate | Search (6,000) | 29/40 | 29 | 27/32 | 1.13 | 1.31 | 0.00 | 73 | 0 | 73 | 0 | 0 | 831 | 193731 | 40823 | 0.00775 |
| Previous | Search (6,000) | 26/40 | 26 | 26/33 | 1.11 | 1.10 | 0.00 | 80 | 0 | 80 | 0 | 0 | 960 | 369162 | 34822 | 0.01477 |
