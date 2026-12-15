# Model request audit

The [request ledger](requests.csv.gz) contains 62,427 gateway POSTs across 3,852 primary and follow-up attempts. Recomputing the token counts, model costs, request counts, error counts and active times from these rows matches [trials.csv](trials.csv) and [followup.csv](followup.csv) within rounding. Attempts retain failed calls. No trial relies on a final agent cost summary.

Frozen is `e5003e8`. Drexon is the later build used for the README outside Terminal-Bench. Both use the same baseline and pi controls.

## Generator routing

Effort records the request that reached the gateway. For Sonnet, pi uses a [per-message setting](https://platform.claude.com/docs/en/build-with-claude/effort-per-message). Its last system message sets the active effort over a top-level `low`. We record the last override. Drexon sets the request-level field. These observations cannot confirm what an upstream provider ultimately executed.

All agents start with the same configured effort per model. Drexon can lower it after a reasoning-only reply exhausts the output allowance. OpenRouter selects the upstream provider. The table uses physical requests, so a long run can contribute many observations. A different provider mix or cache hit rate can affect both cost and speed.

| Model | Agent | POSTs | Configured | Other effort | Most frequent providers | Rest |
| --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | Frozen | 1452 | high | 0 | Relace (1,295), DeepInfra (51), Pearl Research (30) | 76 |
| DeepSeek | Previous | 2285 | high | 1 medium | Relace (2,079), Sail Research (69), PrimeIntellect (28) | 109 |
| DeepSeek | pi | 3909 | high | 0 | Relace (3,675), Ionstream (105), Morph (74) | 55 |
| DeepSeek | Candidate | 1758 | high | 0 | Relace (1,350), Wafer (100), Ionstream (91) | 217 |
| DeepSeek | Drexon | 1193 | high | 0 | Relace (988), Ionstream (60), Morph (34) | 111 |
| Sonnet | Frozen | 1108 | medium | 0 | Anthropic (1,108) | 0 |
| Sonnet | Previous | 1452 | medium | 0 | Anthropic (1,452) | 0 |
| Sonnet | pi | 2241 | medium | 0 | Anthropic (2,241) | 0 |
| Sonnet | Candidate | 1296 | medium | 0 | Anthropic (1,296) | 0 |
| Sonnet | Drexon | 1078 | medium | 0 | Anthropic (1,078) | 0 |

## Provider receipts

We compared a [sample of provider receipts](receipts.csv) with the ledger. Input, output and cached read counts match exactly. The charge matches within 0.0000000011 USD per request. For Sonnet, this checks the cache-aware rate card against upstream inference cost. DeepSeek uses the reported total charge. Calls recovered from receipts are counted separately because their stream data was incomplete.

| Route | Cross-checked calls | Recovered calls | Cross-checked USD |
| --- | --- | --- | --- |
| Sonnet | 78 | 0 | 1.097985 |
| DeepSeek | 42 | 1 | 0.042034 |

The sample covers available generation IDs during periodic checks. It is a spot check. It cannot establish the billed amount of calls for which the gateway saw no response.

The following DeepSeek calls reported tokens and an explicit zero charge. Each has a
matching receipt. We retain the requests, tokens, elapsed time and original grades.
The fixed-rate sensitivity analysis prices these tokens at the same rates as other calls.

| Panel | Task | Agent | Rep | Request | Input | Output | Passed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| doc2 | `doc2_cobalt_open` | Drexon | 1 | 10 | 6806 | 113 | 0 |

For the two agents in the README we also checked large charges. Each cell below covers
generator calls with a positive observed cost. The first two ratios count independently
verified calls and their cost against the totals. The last counts panels where at least
one highest-cost call matched, using individual [panel IDs](plan.toml) before aggregation.
A receipt used to recover missing usage cannot independently verify that same charge.

| Agent | Generator | Calls | USD | Panel maxima |
| --- | --- | --- | --- | --- |
| Drexon | DeepSeek | 10/1,192 | 0.011367 / 0.347482 | 10/10 |
| Drexon | Sonnet | 13/1,078 | 0.234791 / 7.350753 | 13/13 |
| pi | DeepSeek | 20/3,232 | 0.023775 / 1.024363 | 10/10 |
| pi | Sonnet | 27/2,066 | 0.514052 / 10.933281 | 13/13 |

## Usage and retries

The gateway submitted 154,514 typed questions in 44,655 System 1 requests. Successful responses reported `drex-max-v2` (43,484).

HTTP 429 appeared 1,169 times. Generation receipts restored usage on 1 interrupted calls. Errors without usage contribute zero **observed** tokens. If the gateway received no response, the actual bill can be higher even when a retry succeeded.

The rows below received no HTTP response. For sensitivity, the last column estimates the extra cost **if** the unconfirmed call was billed like the first successful request with the same body. That estimate stays outside the primary totals.

| Panel | Task | Rep | Generator | Agent | Route | Gateway s | Possible USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| doc2 | doc2_cobalt_open | 1 | DeepSeek | Previous | drex | 360.0 | $0.0003265 |
| swe-light | sphinx-doc__sphinx-9591 | 2 | DeepSeek | Previous | drex | 360.0 | $0.0000352 |

## Rate limits and matched latency

For each agent we count attempts with at least one HTTP 429, then individual rate-limited requests by system. The gateway ledger includes all graded attempts, including unmatched Terminal-Bench work. The comparison below uses only matched tasks and keeps rate-limited attempts in the unfiltered rows. Overlapping requests and retry delays mean that subtracting time spent on 429 responses would give a misleading estimate.

| Agent | Affected attempts | S1 429s | S2 429s |
| --- | --- | --- | --- |
| Frozen | 12/762 | 36 | 0 |
| Previous | 101/780 | 1107 | 0 |
| pi | 0/780 | 0 | 0 |
| Candidate | 10/778 | 25 | 0 |
| Drexon | 1/752 | 1 | 0 |

Read each cell as **Frozen vs the named comparator**. The first filter removes both attempts if either saw a 429 on that repetition. The stricter filter removes all repetitions of any affected task. We omit unchanged comparisons and identical filters. USD and seconds are means per attempt. The filters can select easier tasks or shorter runs, especially when one policy generates more requests. These subsets cannot tell us what would have happened without rate limits.

| Workload | Generator | Against | Selection | Tasks | Pass | Pass/$ | USD | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Previous | All | 14 | 42/42 vs 42/42 | 1,094.81 vs 839.74 | 0.00091 vs 0.00119 | 13.7 vs 14.5 |
| Everyday coding | DeepSeek | Previous | No 429 in pair | 14 | 41/41 vs 41/41 | 1,146.43 vs 909.09 | 0.00087 vs 0.00110 | 13.5 vs 14.2 |
| Everyday coding | DeepSeek | Previous | No 429 on task | 13 | 39/39 vs 39/39 | 1,212.96 vs 1,034.74 | 0.00082 vs 0.00097 | 13.2 vs 13.5 |
| Everyday coding | Sonnet | Previous | All | 14 | 42/42 vs 42/42 | 100.54 vs 95.62 | 0.00995 vs 0.01046 | 13.2 vs 13.8 |
| Everyday coding | Sonnet | Previous | No 429 in pair | 14 | 41/41 vs 41/41 | 104.02 vs 101.19 | 0.00961 vs 0.00988 | 13.1 vs 13.3 |
| Everyday coding | Sonnet | Previous | No 429 on task | 13 | 39/39 vs 39/39 | 111.72 vs 114.67 | 0.00895 vs 0.00872 | 12.7 vs 12.5 |
| Code location | DeepSeek | Previous | All | 23 | 67/69 vs 68/69 | 1,005.29 vs 457.72 | 0.00097 vs 0.00215 | 5.8 vs 8.0 |
| Code location | DeepSeek | Previous | No 429 in pair | 20 | 49/51 vs 50/51 | 1,070.60 vs 941.07 | 0.00090 vs 0.00104 | 5.4 vs 4.5 |
| Code location | DeepSeek | Previous | No 429 on task | 13 | 37/39 vs 38/39 | 1,116.81 vs 966.49 | 0.00085 vs 0.00101 | 5.2 vs 4.3 |
| Code location | DeepSeek | Candidate | All | 23 | 67/69 vs 69/69 | 1,005.29 vs 1,074.73 | 0.00097 vs 0.00093 | 5.8 vs 5.9 |
| Code location | DeepSeek | Candidate | No 429 in pair | 23 | 66/68 vs 68/68 | 999.22 vs 1,071.64 | 0.00097 vs 0.00093 | 5.8 vs 5.9 |
| Code location | DeepSeek | Candidate | No 429 on task | 22 | 65/66 vs 66/66 | 1,000.46 vs 1,065.40 | 0.00098 vs 0.00094 | 5.8 vs 5.9 |
| Code location | Sonnet | Previous | All | 23 | 69/69 vs 69/69 | 73.04 vs 65.27 | 0.01369 vs 0.01532 | 6.0 vs 6.8 |
| Code location | Sonnet | Previous | No 429 in pair | 20 | 58/58 vs 58/58 | 77.23 vs 70.11 | 0.01295 vs 0.01426 | 5.7 vs 5.2 |
| Code location | Sonnet | Previous | No 429 on task | 19 | 57/57 vs 57/57 | 78.05 vs 71.43 | 0.01281 vs 0.01400 | 5.7 vs 5.1 |
| Code location | Sonnet | Candidate | All | 23 | 69/69 vs 69/69 | 73.04 vs 75.25 | 0.01369 vs 0.01329 | 6.0 vs 5.9 |
| Code location | Sonnet | Candidate | No 429 in pair | 23 | 67/67 vs 67/67 | 74.08 vs 76.31 | 0.01350 vs 0.01310 | 5.9 vs 5.8 |
| Code location | Sonnet | Candidate | No 429 on task | 22 | 66/66 vs 66/66 | 74.72 vs 76.91 | 0.01338 vs 0.01300 | 5.9 vs 5.8 |
| Reworded prompts | DeepSeek | Previous | All | 3 | 9/9 vs 9/9 | 765.41 vs 479.30 | 0.00131 vs 0.00209 | 8.1 vs 8.8 |
| Reworded prompts | DeepSeek | Previous | No 429 in pair | 3 | 8/8 vs 8/8 | 780.55 vs 574.60 | 0.00128 vs 0.00174 | 8.2 vs 7.6 |
| Reworded prompts | DeepSeek | Previous | No 429 on task | 2 | 6/6 vs 6/6 | 742.72 vs 879.40 | 0.00135 vs 0.00114 | 9.1 vs 6.7 |
| Company drive | Sonnet | Previous | All | 27 | 81/81 vs 81/81 | 96.63 vs 81.42 | 0.01035 vs 0.01228 | 7.8 vs 9.0 |
| Company drive | Sonnet | Previous | No 429 in pair | 27 | 78/78 vs 78/78 | 97.51 vs 82.14 | 0.01026 vs 0.01217 | 7.8 vs 8.9 |
| Company drive | Sonnet | Previous | No 429 on task | 24 | 72/72 vs 72/72 | 101.54 vs 82.41 | 0.00985 vs 0.01213 | 7.7 vs 9.0 |
| Company drive | Sonnet | pi | All | 27 | 81/81 vs 78/81 | 96.63 vs 31.86 | 0.01035 vs 0.03023 | 7.8 vs 11.8 |
| Company drive | Sonnet | pi | No 429 in pair | 27 | 80/80 vs 77/80 | 97.48 vs 32.59 | 0.01026 vs 0.02953 | 7.8 vs 11.8 |
| Company drive | Sonnet | pi | No 429 on task | 26 | 78/78 vs 75/78 | 101.70 vs 34.15 | 0.00983 vs 0.02816 | 7.7 vs 11.8 |
| Company drive | Sonnet | Candidate | All | 27 | 81/81 vs 81/81 | 96.63 vs 103.25 | 0.01035 vs 0.00968 | 7.8 vs 7.6 |
| Company drive | Sonnet | Candidate | No 429 in pair | 27 | 79/79 vs 79/79 | 97.70 vs 105.53 | 0.01024 vs 0.00948 | 7.8 vs 7.5 |
| Company drive | Sonnet | Candidate | No 429 on task | 25 | 75/75 vs 75/75 | 102.03 vs 107.89 | 0.00980 vs 0.00927 | 7.7 vs 7.4 |
| Document edits | Sonnet | Previous | All | 19 | 57/57 vs 57/57 | 116.12 vs 78.77 | 0.00861 vs 0.01270 | 6.8 vs 9.5 |
| Document edits | Sonnet | Previous | No 429 in pair | 19 | 56/56 vs 56/56 | 119.84 vs 80.14 | 0.00834 vs 0.01248 | 6.6 vs 9.3 |
| Document edits | Sonnet | Previous | No 429 on task | 18 | 54/54 vs 54/54 | 125.74 vs 81.71 | 0.00795 vs 0.01224 | 6.4 vs 9.2 |
| Document edits | Sonnet | Candidate | All | 19 | 57/57 vs 57/57 | 116.12 vs 108.52 | 0.00861 vs 0.00922 | 6.8 vs 7.0 |
| Document edits | Sonnet | Candidate | No 429 in pair | 19 | 56/56 vs 56/56 | 119.84 vs 110.38 | 0.00834 vs 0.00906 | 6.6 vs 6.9 |
| Document edits | Sonnet | Candidate | No 429 on task | 18 | 54/54 vs 54/54 | 125.74 vs 115.50 | 0.00795 vs 0.00866 | 6.4 vs 6.7 |
| Papers, cold | DeepSeek | Candidate | All | 8 | 16/16 vs 16/16 | 1,051.27 vs 1,077.36 | 0.00095 vs 0.00093 | 6.8 vs 7.0 |
| Papers, cold | DeepSeek | Candidate | No 429 in pair | 8 | 15/15 vs 15/15 | 1,039.56 vs 1,065.59 | 0.00096 vs 0.00094 | 6.7 vs 6.9 |
| Papers, cold | DeepSeek | Candidate | No 429 on task | 7 | 14/14 vs 14/14 | 1,047.87 vs 1,052.89 | 0.00095 vs 0.00095 | 6.6 vs 6.9 |
| Papers, cold | Sonnet | Previous | All | 8 | 16/16 vs 16/16 | 53.49 vs 51.85 | 0.01869 vs 0.01929 | 8.0 vs 11.9 |
| Papers, cold | Sonnet | Previous | No 429 in pair | 8 | 14/14 vs 14/14 | 53.54 vs 52.95 | 0.01868 vs 0.01889 | 8.1 vs 11.4 |
| Papers, cold | Sonnet | Previous | No 429 on task | 6 | 12/12 vs 12/12 | 54.99 vs 62.18 | 0.01819 vs 0.01608 | 8.0 vs 10.7 |
| Papers, cold | Sonnet | Candidate | All | 8 | 16/16 vs 16/16 | 53.49 vs 63.81 | 0.01869 vs 0.01567 | 8.0 vs 7.5 |
| Papers, cold | Sonnet | Candidate | No 429 in pair | 8 | 15/15 vs 15/15 | 59.35 vs 63.45 | 0.01685 vs 0.01576 | 7.4 vs 7.4 |
| Papers, cold | Sonnet | Candidate | No 429 on task | 7 | 14/14 vs 14/14 | 58.83 vs 63.07 | 0.01700 vs 0.01585 | 7.2 vs 7.3 |
| Verified, original 36 | Sonnet | Previous | All | 36 | 79/96 vs 81/96 | 29.44 vs 27.53 | 0.02795 vs 0.03065 | 25.4 vs 28.4 |
| Verified, original 36 | Sonnet | Previous | No 429 in pair | 31 | 60/74 vs 59/74 | 28.08 vs 29.15 | 0.02888 vs 0.02735 | 25.4 vs 25.0 |
| Verified, original 36 | Sonnet | Previous | No 429 on task | 27 | 54/68 vs 53/68 | 27.26 vs 28.59 | 0.02913 vs 0.02726 | 25.3 vs 24.9 |
| Verified, original 36 | Sonnet | pi | All | 36 | 79/96 vs 75/96 | 29.44 vs 26.95 | 0.02795 vs 0.02899 | 25.4 vs 19.5 |
| Verified, original 36 | Sonnet | pi | No 429 in pair | 35 | 74/88 vs 67/88 | 30.69 vs 28.04 | 0.02740 vs 0.02715 | 23.9 vs 18.6 |
| Verified, original 36 | Sonnet | pi | No 429 on task | 33 | 70/84 vs 63/84 | 30.68 vs 28.18 | 0.02716 vs 0.02661 | 23.4 vs 17.8 |
| Verified, original 36 | Sonnet | Candidate | All | 36 | 79/96 vs 78/96 | 29.44 vs 29.87 | 0.02795 vs 0.02720 | 25.4 vs 24.5 |
| Verified, original 36 | Sonnet | Candidate | No 429 in pair | 35 | 73/87 vs 71/87 | 30.99 vs 32.73 | 0.02708 vs 0.02494 | 23.2 vs 23.0 |
| Verified, original 36 | Sonnet | Candidate | No 429 on task | 32 | 66/80 vs 65/80 | 35.01 vs 35.85 | 0.02356 vs 0.02266 | 19.0 vs 18.9 |
| Verified, 13 harder searches | DeepSeek | Previous | All | 13 | 19/26 vs 21/26 | 75.05 vs 36.28 | 0.00974 vs 0.02226 | 79.8 vs 114.8 |
| Verified, 13 harder searches | DeepSeek | Previous | No 429 in pair | 2 | 2/4 vs 3/4 | 72.50 vs 86.34 | 0.00690 vs 0.00869 | 57.1 vs 65.7 |
| Verified, 13 harder searches | DeepSeek | pi | All | 13 | 19/26 vs 20/26 | 75.05 vs 45.34 | 0.00974 vs 0.01697 | 79.8 vs 172.9 |
| Verified, 13 harder searches | DeepSeek | pi | No 429 in pair | 13 | 19/25 vs 20/25 | 81.93 vs 46.27 | 0.00928 vs 0.01729 | 78.3 vs 174.7 |
| Verified, 13 harder searches | DeepSeek | pi | No 429 on task | 12 | 19/24 vs 20/24 | 97.54 vs 48.03 | 0.00812 vs 0.01735 | 75.1 vs 172.9 |
| Verified, 13 harder searches | DeepSeek | Candidate | All | 13 | 19/26 vs 20/26 | 75.05 vs 86.53 | 0.00974 vs 0.00889 | 79.8 vs 75.5 |
| Verified, 13 harder searches | DeepSeek | Candidate | No 429 in pair | 13 | 19/25 vs 20/25 | 81.93 vs 89.44 | 0.00928 vs 0.00894 | 78.3 vs 75.2 |
| Verified, 13 harder searches | DeepSeek | Candidate | No 429 on task | 12 | 19/24 vs 20/24 | 97.54 vs 96.43 | 0.00812 vs 0.00864 | 75.1 vs 73.5 |
| Verified, 13 harder searches | Sonnet | Previous | All | 13 | 22/26 vs 21/26 | 27.12 vs 20.45 | 0.03120 vs 0.03950 | 22.8 vs 37.6 |
| Verified, 13 harder searches | Sonnet | Previous | No 429 in pair | 3 | 6/6 vs 5/6 | 50.82 vs 28.00 | 0.01968 vs 0.02977 | 17.0 vs 19.9 |
| Verified, 13 harder searches | Sonnet | pi | All | 13 | 22/26 vs 20/26 | 27.12 vs 24.37 | 0.03120 vs 0.03156 | 22.8 vs 22.5 |
| Verified, 13 harder searches | Sonnet | pi | No 429 in pair | 12 | 22/24 vs 20/24 | 31.44 vs 29.07 | 0.02916 vs 0.02867 | 21.9 vs 19.4 |
| Verified, 13 harder searches | Sonnet | Candidate | All | 13 | 22/26 vs 22/26 | 27.12 vs 23.26 | 0.03120 vs 0.03637 | 22.8 vs 26.9 |
| Verified, 13 harder searches | Sonnet | Candidate | No 429 in pair | 12 | 22/24 vs 22/24 | 31.44 vs 30.58 | 0.02916 vs 0.02997 | 21.9 vs 24.0 |
| Verified, additional 24 | Sonnet | Previous | All | 24 | 20/24 vs 22/24 | 29.19 vs 26.74 | 0.02855 vs 0.03428 | 19.8 vs 26.4 |
| Verified, additional 24 | Sonnet | Previous | No 429 in pair | 16 | 14/16 vs 14/16 | 33.05 vs 30.41 | 0.02648 vs 0.02877 | 17.8 vs 18.3 |

The same filters below use **Drexon vs the named comparator**. The later build has no Terminal-Bench measurements.

| Workload | Generator | Against | Selection | Tasks | Pass | Pass/$ | USD | Wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Previous | All | 14 | 42/42 vs 42/42 | 1,171.60 vs 839.74 | 0.00085 vs 0.00119 | 12.7 vs 14.5 |
| Everyday coding | DeepSeek | Previous | No 429 in pair | 14 | 40/40 vs 40/40 | 1,183.81 vs 897.23 | 0.00084 vs 0.00111 | 12.0 vs 13.7 |
| Everyday coding | DeepSeek | Previous | No 429 on task | 12 | 36/36 vs 36/36 | 1,262.27 vs 988.17 | 0.00079 vs 0.00101 | 10.3 vs 11.9 |
| Everyday coding | DeepSeek | pi | All | 14 | 42/42 vs 41/42 | 1,171.60 vs 817.64 | 0.00085 vs 0.00119 | 12.7 vs 33.2 |
| Everyday coding | DeepSeek | pi | No 429 in pair | 14 | 41/41 vs 40/41 | 1,155.40 vs 801.86 | 0.00087 vs 0.00122 | 12.2 vs 33.2 |
| Everyday coding | DeepSeek | pi | No 429 on task | 13 | 39/39 vs 38/39 | 1,122.24 vs 771.75 | 0.00089 vs 0.00126 | 11.1 vs 33.1 |
| Everyday coding | DeepSeek | Candidate | All | 14 | 42/42 vs 42/42 | 1,171.60 vs 1,203.75 | 0.00085 vs 0.00083 | 12.7 vs 13.1 |
| Everyday coding | DeepSeek | Candidate | No 429 in pair | 14 | 41/41 vs 41/41 | 1,155.40 vs 1,187.15 | 0.00087 vs 0.00084 | 12.2 vs 12.6 |
| Everyday coding | DeepSeek | Candidate | No 429 on task | 13 | 39/39 vs 39/39 | 1,122.24 vs 1,153.71 | 0.00089 vs 0.00087 | 11.1 vs 11.5 |
| Everyday coding | Sonnet | Previous | All | 14 | 42/42 vs 42/42 | 103.76 vs 95.62 | 0.00964 vs 0.01046 | 12.9 vs 13.8 |
| Everyday coding | Sonnet | Previous | No 429 in pair | 14 | 41/41 vs 41/41 | 106.81 vs 101.19 | 0.00936 vs 0.00988 | 12.7 vs 13.3 |
| Everyday coding | Sonnet | Previous | No 429 on task | 13 | 39/39 vs 39/39 | 114.99 vs 114.67 | 0.00870 vs 0.00872 | 12.5 vs 12.5 |
| Code location | DeepSeek | Previous | All | 23 | 68/69 vs 68/69 | 969.59 vs 457.72 | 0.00102 vs 0.00215 | 5.9 vs 8.0 |
| Code location | DeepSeek | Previous | No 429 in pair | 20 | 50/51 vs 50/51 | 1,051.46 vs 941.07 | 0.00093 vs 0.00104 | 5.5 vs 4.5 |
| Code location | DeepSeek | Previous | No 429 on task | 13 | 38/39 vs 38/39 | 1,098.08 vs 966.49 | 0.00089 vs 0.00101 | 5.3 vs 4.3 |
| Code location | DeepSeek | Candidate | All | 23 | 68/69 vs 69/69 | 969.59 vs 1,074.73 | 0.00102 vs 0.00093 | 5.9 vs 5.9 |
| Code location | DeepSeek | Candidate | No 429 in pair | 23 | 67/68 vs 68/68 | 964.87 vs 1,071.64 | 0.00102 vs 0.00093 | 6.0 vs 5.9 |
| Code location | DeepSeek | Candidate | No 429 on task | 22 | 65/66 vs 66/66 | 951.04 vs 1,065.40 | 0.00104 vs 0.00094 | 6.0 vs 5.9 |
| Code location | Sonnet | Previous | All | 23 | 69/69 vs 69/69 | 72.29 vs 65.27 | 0.01383 vs 0.01532 | 6.2 vs 6.8 |
| Code location | Sonnet | Previous | No 429 in pair | 20 | 58/58 vs 58/58 | 75.73 vs 70.11 | 0.01320 vs 0.01426 | 6.0 vs 5.2 |
| Code location | Sonnet | Previous | No 429 on task | 19 | 57/57 vs 57/57 | 76.39 vs 71.43 | 0.01309 vs 0.01400 | 6.0 vs 5.1 |
| Code location | Sonnet | Candidate | All | 23 | 69/69 vs 69/69 | 72.29 vs 75.25 | 0.01383 vs 0.01329 | 6.2 vs 5.9 |
| Code location | Sonnet | Candidate | No 429 in pair | 23 | 67/67 vs 67/67 | 73.28 vs 76.31 | 0.01365 vs 0.01310 | 6.1 vs 5.8 |
| Code location | Sonnet | Candidate | No 429 on task | 22 | 66/66 vs 66/66 | 73.91 vs 76.91 | 0.01353 vs 0.01300 | 6.1 vs 5.8 |
| Reworded prompts | DeepSeek | Previous | All | 3 | 9/9 vs 9/9 | 823.20 vs 479.30 | 0.00121 vs 0.00209 | 7.6 vs 8.8 |
| Reworded prompts | DeepSeek | Previous | No 429 in pair | 3 | 8/8 vs 8/8 | 828.72 vs 574.60 | 0.00121 vs 0.00174 | 7.6 vs 7.6 |
| Reworded prompts | DeepSeek | Previous | No 429 on task | 2 | 6/6 vs 6/6 | 785.53 vs 879.40 | 0.00127 vs 0.00114 | 8.2 vs 6.7 |
| Company drive | Sonnet | Previous | All | 27 | 81/81 vs 81/81 | 92.14 vs 81.42 | 0.01085 vs 0.01228 | 7.9 vs 9.0 |
| Company drive | Sonnet | Previous | No 429 in pair | 27 | 79/79 vs 79/79 | 91.99 vs 81.25 | 0.01087 vs 0.01231 | 7.9 vs 9.0 |
| Company drive | Sonnet | Previous | No 429 on task | 25 | 75/75 vs 75/75 | 91.36 vs 80.47 | 0.01095 vs 0.01243 | 7.9 vs 9.1 |
| Company drive | Sonnet | Candidate | All | 27 | 81/81 vs 81/81 | 92.14 vs 103.25 | 0.01085 vs 0.00968 | 7.9 vs 7.6 |
| Company drive | Sonnet | Candidate | No 429 in pair | 27 | 80/80 vs 80/80 | 92.25 vs 103.52 | 0.01084 vs 0.00966 | 7.9 vs 7.5 |
| Company drive | Sonnet | Candidate | No 429 on task | 26 | 78/78 vs 78/78 | 92.12 vs 103.95 | 0.01086 vs 0.00962 | 7.9 vs 7.5 |
| Document edits | Sonnet | Previous | All | 19 | 57/57 vs 57/57 | 116.77 vs 78.77 | 0.00856 vs 0.01270 | 6.8 vs 9.5 |
| Document edits | Sonnet | Previous | No 429 in pair | 19 | 56/56 vs 56/56 | 119.80 vs 80.14 | 0.00835 vs 0.01248 | 6.7 vs 9.3 |
| Document edits | Sonnet | Previous | No 429 on task | 18 | 54/54 vs 54/54 | 124.00 vs 81.71 | 0.00806 vs 0.01224 | 6.6 vs 9.2 |
| Document edits | Sonnet | Candidate | All | 19 | 57/57 vs 57/57 | 116.77 vs 108.52 | 0.00856 vs 0.00922 | 6.8 vs 7.0 |
| Document edits | Sonnet | Candidate | No 429 in pair | 19 | 56/56 vs 56/56 | 119.80 vs 110.38 | 0.00835 vs 0.00906 | 6.7 vs 6.9 |
| Document edits | Sonnet | Candidate | No 429 on task | 18 | 54/54 vs 54/54 | 124.00 vs 115.50 | 0.00806 vs 0.00866 | 6.6 vs 6.7 |
| Papers, cold | DeepSeek | Candidate | All | 8 | 16/16 vs 16/16 | 1,047.44 vs 1,077.36 | 0.00095 vs 0.00093 | 6.6 vs 7.0 |
| Papers, cold | DeepSeek | Candidate | No 429 in pair | 8 | 15/15 vs 15/15 | 1,038.68 vs 1,065.59 | 0.00096 vs 0.00094 | 6.6 vs 6.9 |
| Papers, cold | DeepSeek | Candidate | No 429 on task | 7 | 14/14 vs 14/14 | 1,025.00 vs 1,052.89 | 0.00098 vs 0.00095 | 6.5 vs 6.9 |
| Papers, cold | Sonnet | Previous | All | 8 | 16/16 vs 16/16 | 54.27 vs 51.85 | 0.01843 vs 0.01929 | 7.3 vs 11.9 |
| Papers, cold | Sonnet | Previous | No 429 in pair | 8 | 14/14 vs 14/14 | 55.54 vs 52.95 | 0.01801 vs 0.01889 | 7.2 vs 11.4 |
| Papers, cold | Sonnet | Previous | No 429 on task | 6 | 12/12 vs 12/12 | 60.33 vs 62.18 | 0.01658 vs 0.01608 | 6.6 vs 10.7 |
| Papers, cold | Sonnet | Candidate | All | 8 | 16/16 vs 16/16 | 54.27 vs 63.81 | 0.01843 vs 0.01567 | 7.3 vs 7.5 |
| Papers, cold | Sonnet | Candidate | No 429 in pair | 8 | 15/15 vs 15/15 | 53.55 vs 63.45 | 0.01867 vs 0.01576 | 7.2 vs 7.4 |
| Papers, cold | Sonnet | Candidate | No 429 on task | 7 | 14/14 vs 14/14 | 52.70 vs 63.07 | 0.01897 vs 0.01585 | 7.1 vs 7.3 |
| Verified, original 36 | Sonnet | Previous | All | 36 | 78/96 vs 81/96 | 30.01 vs 27.53 | 0.02707 vs 0.03065 | 23.2 vs 28.4 |
| Verified, original 36 | Sonnet | Previous | No 429 in pair | 32 | 62/80 vs 65/80 | 27.92 vs 28.24 | 0.02775 vs 0.02877 | 23.8 vs 25.5 |
| Verified, original 36 | Sonnet | Previous | No 429 on task | 28 | 56/72 vs 57/72 | 28.94 vs 29.55 | 0.02688 vs 0.02680 | 23.6 vs 24.3 |
| Verified, original 36 | Sonnet | Candidate | All | 36 | 78/96 vs 78/96 | 30.01 vs 29.87 | 0.02707 vs 0.02720 | 23.2 vs 24.5 |
| Verified, original 36 | Sonnet | Candidate | No 429 in pair | 36 | 76/94 vs 77/94 | 30.37 vs 31.02 | 0.02662 vs 0.02641 | 22.8 vs 23.6 |
| Verified, original 36 | Sonnet | Candidate | No 429 on task | 34 | 70/88 vs 73/88 | 33.77 vs 34.12 | 0.02355 vs 0.02432 | 19.6 vs 19.8 |
| Verified, 13 harder searches | DeepSeek | Previous | All | 13 | 19/26 vs 21/26 | 69.99 vs 36.28 | 0.01044 vs 0.02226 | 64.9 vs 114.8 |
| Verified, 13 harder searches | DeepSeek | Previous | No 429 in pair | 3 | 2/5 vs 3/5 | 30.04 vs 50.77 | 0.01331 vs 0.01182 | 87.1 vs 92.1 |
| Verified, 13 harder searches | DeepSeek | Previous | No 429 on task | 2 | 2/4 vs 3/4 | 38.44 vs 86.34 | 0.01301 vs 0.00869 | 81.5 vs 65.7 |
| Verified, 13 harder searches | Sonnet | Previous | All | 13 | 21/26 vs 21/26 | 24.46 vs 20.45 | 0.03301 vs 0.03950 | 23.0 vs 37.6 |
| Verified, 13 harder searches | Sonnet | Previous | No 429 in pair | 4 | 5/8 vs 5/8 | 21.13 vs 15.81 | 0.02958 vs 0.03952 | 18.4 vs 26.5 |
| Verified, additional 24 | Sonnet | Previous | All | 24 | 20/24 vs 22/24 | 27.62 vs 26.74 | 0.03017 vs 0.03428 | 30.6 vs 26.4 |
| Verified, additional 24 | Sonnet | Previous | No 429 in pair | 16 | 14/16 vs 14/16 | 27.52 vs 30.41 | 0.03179 vs 0.02877 | 22.4 vs 18.3 |

## Time outside model calls

S1 and S2 are mean seconds with a gateway request in flight for that system. The gateway
column counts time with either system active, counting overlapping intervals just once.
It includes network time and queuing on the shared account. These client measurements
cannot separate a provider’s execution time from the wait for a response.

For each attempt we subtract gateway time from wall time and clamp at zero. The last
column averages that **lower bound** on time outside requests. It includes startup,
local work, commands and retry delays. A test can run during generation, so some
tool time also falls inside the gateway interval. These durations cannot predict
what would happen if a model returned instantly.

In 4 primary or follow-up attempts the span from the first request start to the last response or timeout exceeded the agent’s wall time by more than 10 ms. A request can continue after the agent stops waiting. We retain its full gateway duration and any reported usage. Other attempts can also have a late response.

| Panel | Task | Rep | Model | Agent | Wall s | Gateway s |
| --- | --- | --- | --- | --- | --- | --- |
| doc2 | doc2_cobalt_open | 1 | DeepSeek | Previous | 29.68 | 371.27 |
| swe-light | sphinx-doc__sphinx-9591 | 2 | DeepSeek | Previous | 108.05 | 388.77 |
| loc2 | loc2_q04 | 3 | DeepSeek | Drexon | 7.86 | 8.75 |
| doc | doc_edit_notes | 2 | DeepSeek | Drexon | 6.26 | 7.75 |

| Workload | Model | Agent | Attempts | Wall s | S1 s | S2 s | Gateway s | Min outside s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Drexon | 42 | 12.71 | 2.57 | 3.18 | 5.76 | 6.95 |
| Everyday coding | DeepSeek | pi | 42 | 33.15 | 0.00 | 7.34 | 7.34 | 25.82 |
| Everyday coding | Sonnet | Drexon | 42 | 12.88 | 2.37 | 3.40 | 5.77 | 7.11 |
| Everyday coding | Sonnet | pi | 42 | 24.88 | 0.00 | 7.36 | 7.36 | 17.53 |
| Code location | DeepSeek | Drexon | 69 | 5.92 | 2.57 | 2.63 | 5.20 | 0.74 |
| Code location | DeepSeek | pi | 69 | 8.19 | 0.00 | 7.58 | 7.58 | 0.61 |
| Code location | Sonnet | Drexon | 69 | 6.20 | 2.30 | 3.28 | 5.58 | 0.62 |
| Code location | Sonnet | pi | 69 | 8.12 | 0.00 | 7.78 | 7.78 | 0.34 |
| Reworded prompts | DeepSeek | Drexon | 9 | 7.57 | 2.75 | 4.08 | 6.83 | 0.74 |
| Reworded prompts | DeepSeek | pi | 9 | 7.87 | 0.00 | 7.28 | 7.28 | 0.58 |
| Reworded prompts | Sonnet | Drexon | 9 | 6.48 | 2.07 | 3.86 | 5.93 | 0.55 |
| Reworded prompts | Sonnet | pi | 9 | 7.15 | 0.00 | 6.79 | 6.79 | 0.35 |
| Company drive | DeepSeek | Drexon | 81 | 8.40 | 2.76 | 3.89 | 6.65 | 1.76 |
| Company drive | DeepSeek | pi | 81 | 11.93 | 0.00 | 10.14 | 10.14 | 1.79 |
| Company drive | Sonnet | Drexon | 81 | 7.88 | 2.60 | 3.56 | 6.16 | 1.72 |
| Company drive | Sonnet | pi | 81 | 11.81 | 0.00 | 9.86 | 9.86 | 1.95 |
| Document edits | DeepSeek | Drexon | 57 | 6.95 | 2.47 | 3.07 | 5.54 | 1.40 |
| Document edits | DeepSeek | pi | 57 | 9.37 | 0.00 | 8.52 | 8.52 | 0.85 |
| Document edits | Sonnet | Drexon | 57 | 6.84 | 2.37 | 3.14 | 5.50 | 1.33 |
| Document edits | Sonnet | pi | 57 | 9.38 | 0.00 | 8.92 | 8.92 | 0.46 |
| Papers, cold | DeepSeek | Drexon | 16 | 6.58 | 2.55 | 1.87 | 4.21 | 2.37 |
| Papers, cold | DeepSeek | pi | 16 | 92.28 | 0.00 | 7.85 | 7.85 | 84.44 |
| Papers, cold | Sonnet | Drexon | 16 | 7.31 | 2.64 | 2.60 | 4.99 | 2.32 |
| Papers, cold | Sonnet | pi | 16 | 33.88 | 0.00 | 6.74 | 6.74 | 27.14 |
| Papers, preindexed | DeepSeek | Drexon | 16 | 3.73 | 1.61 | 1.16 | 2.78 | 0.95 |
| Papers, preindexed | DeepSeek | pi | 16 | 70.99 | 0.00 | 7.57 | 7.57 | 63.43 |
| Papers, preindexed | Sonnet | Drexon | 16 | 4.76 | 1.57 | 2.26 | 3.83 | 0.92 |
| Papers, preindexed | Sonnet | pi | 16 | 33.26 | 0.00 | 6.31 | 6.31 | 26.94 |
| Verified, original 36 | Sonnet | Drexon | 96 | 23.24 | 3.63 | 7.86 | 11.47 | 11.76 |
| Verified, original 36 | Sonnet | pi | 96 | 19.51 | 0.00 | 12.61 | 12.61 | 6.90 |
| Verified, 13 harder searches | DeepSeek | Drexon | 26 | 64.87 | 9.85 | 38.35 | 48.19 | 16.68 |
| Verified, 13 harder searches | DeepSeek | pi | 26 | 172.88 | 0.00 | 106.69 | 106.69 | 66.19 |
| Verified, 13 harder searches | Sonnet | Drexon | 26 | 23.05 | 4.44 | 9.46 | 13.90 | 9.15 |
| Verified, 13 harder searches | Sonnet | pi | 26 | 22.45 | 0.00 | 13.35 | 13.35 | 9.11 |
| Verified, additional 24 | Sonnet | Drexon | 24 | 30.64 | 3.72 | 9.66 | 13.37 | 17.27 |
| Verified, additional 24 | Sonnet | pi | 24 | 16.82 | 0.00 | 13.28 | 13.28 | 3.54 |

## Reading the file

`attempt` is the one-based position in `results.measured_keys()`, the primary positions followed by the follow-up positions in the ordered [plan](plan.toml). Within an attempt, `number` counts requests by start time. `body` identifies the first identical payload in that attempt. It does not distinguish a retry from an intentional repeat. Times are microseconds relative to the first gateway request. `status` 0 means no response. Active time counts overlapping intervals once per system and can extend beyond the client’s exit. It differs from task wall time.

Input includes cache reads and writes. `reported_usd` is the upstream charge when supplied. For Drex and for Sonnet with a zero field, use the [measurement rates](README.md#measurement). A DeepSeek response with tokens and a zero price requires an independent receipt. `recovered` marks a receipt obtained after a stream stopped. The ledger omits request and response text, payload hashes, credentials, provider IDs and absolute timestamps.
