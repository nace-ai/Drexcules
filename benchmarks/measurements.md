# Trial measurements

Rebuild with `python benchmarks/report.py`. See the [method](README.md) and [individual attempts](trials.csv).

Drexon uses the [revised defaults](followup.csv) **except on Terminal-Bench**, which uses the frozen `e5003e8` run. The [version comparison](#what-changed-since-the-frozen-run) keeps both runs separate. The controls are shared.
Previous uses the starting defaults. Candidate is the earlier experimental build run alongside Previous and pi. Every comparison requires all four builds on the same task, model and repetition. [Terminal-Bench stopped early](terminal.md). The three completed tasks are a small, nonrandom subset. The other graded attempts remain in the ledger. The release rerun generally came later, so provider and load changes can affect the comparisons.

## Outcomes

Costs include both systems. Dollars and wall seconds are per attempt. Passes per dollar divides all passes by all spend in that row. A timeout stays in the denominator.

| Workload | Model | Harness | Passed | Passes/$ | Mean $ | Mean s | Median s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Drexon | 42/42 | 1,171.60 | 0.00085 | 12.7 | 7.8 |
| Everyday coding | DeepSeek | Previous | 42/42 | 839.74 | 0.00119 | 14.5 | 9.1 |
| Everyday coding | DeepSeek | pi | 41/42 | 817.64 | 0.00119 | 33.2 | 10.2 |
| Everyday coding | DeepSeek | Candidate | 42/42 | 1,203.75 | 0.00083 | 13.1 | 7.9 |
| Everyday coding | Sonnet | Drexon | 42/42 | 103.76 | 0.00964 | 12.9 | 8.8 |
| Everyday coding | Sonnet | Previous | 42/42 | 95.62 | 0.01046 | 13.8 | 9.0 |
| Everyday coding | Sonnet | pi | 42/42 | 69.86 | 0.01432 | 24.9 | 11.2 |
| Everyday coding | Sonnet | Candidate | 42/42 | 101.94 | 0.00981 | 13.0 | 8.2 |
| Code location | DeepSeek | Drexon | 68/69 | 969.59 | 0.00102 | 5.9 | 5.7 |
| Code location | DeepSeek | Previous | 68/69 | 457.72 | 0.00215 | 8.0 | 4.9 |
| Code location | DeepSeek | pi | 69/69 | 445.37 | 0.00225 | 8.2 | 6.0 |
| Code location | DeepSeek | Candidate | 69/69 | 1,074.73 | 0.00093 | 5.9 | 5.6 |
| Code location | Sonnet | Drexon | 69/69 | 72.29 | 0.01383 | 6.2 | 5.2 |
| Code location | Sonnet | Previous | 69/69 | 65.27 | 0.01532 | 6.8 | 4.8 |
| Code location | Sonnet | pi | 61/69 | 50.14 | 0.01763 | 8.1 | 6.9 |
| Code location | Sonnet | Candidate | 69/69 | 75.25 | 0.01329 | 5.9 | 5.2 |
| Reworded prompts | DeepSeek | Drexon | 9/9 | 823.20 | 0.00121 | 7.6 | 7.1 |
| Reworded prompts | DeepSeek | Previous | 9/9 | 479.30 | 0.00209 | 8.8 | 7.2 |
| Reworded prompts | DeepSeek | pi | 9/9 | 555.84 | 0.00180 | 7.9 | 7.9 |
| Reworded prompts | DeepSeek | Candidate | 9/9 | 788.53 | 0.00127 | 7.4 | 6.2 |
| Reworded prompts | Sonnet | Drexon | 9/9 | 67.50 | 0.01481 | 6.5 | 4.9 |
| Reworded prompts | Sonnet | Previous | 9/9 | 56.66 | 0.01765 | 8.0 | 8.0 |
| Reworded prompts | Sonnet | pi | 9/9 | 63.69 | 0.01570 | 7.1 | 6.3 |
| Reworded prompts | Sonnet | Candidate | 9/9 | 66.28 | 0.01509 | 7.7 | 7.9 |
| Company drive | DeepSeek | Drexon | 80/81 | 1,095.43 | 0.00090 | 8.4 | 7.5 |
| Company drive | DeepSeek | Previous | 81/81 | 631.21 | 0.00158 | 11.4 | 9.3 |
| Company drive | DeepSeek | pi | 81/81 | 544.82 | 0.00184 | 11.9 | 8.2 |
| Company drive | DeepSeek | Candidate | 81/81 | 1,271.52 | 0.00079 | 8.0 | 7.0 |
| Company drive | Sonnet | Drexon | 81/81 | 92.14 | 0.01085 | 7.9 | 7.4 |
| Company drive | Sonnet | Previous | 81/81 | 81.42 | 0.01228 | 9.0 | 8.8 |
| Company drive | Sonnet | pi | 78/81 | 31.86 | 0.03023 | 11.8 | 8.7 |
| Company drive | Sonnet | Candidate | 81/81 | 103.25 | 0.00968 | 7.6 | 6.9 |
| Document edits | DeepSeek | Drexon | 57/57 | 1,467.22 | 0.00068 | 6.9 | 5.5 |
| Document edits | DeepSeek | Previous | 57/57 | 679.16 | 0.00147 | 11.3 | 10.6 |
| Document edits | DeepSeek | pi | 57/57 | 651.24 | 0.00154 | 9.4 | 9.4 |
| Document edits | DeepSeek | Candidate | 56/57 | 1,321.08 | 0.00074 | 6.8 | 5.6 |
| Document edits | Sonnet | Drexon | 57/57 | 116.77 | 0.00856 | 6.8 | 5.2 |
| Document edits | Sonnet | Previous | 57/57 | 78.77 | 0.01270 | 9.5 | 9.3 |
| Document edits | Sonnet | pi | 56/57 | 53.22 | 0.01846 | 9.4 | 9.6 |
| Document edits | Sonnet | Candidate | 57/57 | 108.52 | 0.00922 | 7.0 | 5.2 |
| Papers, cold | DeepSeek | Drexon | 16/16 | 1,047.44 | 0.00095 | 6.6 | 6.9 |
| Papers, cold | DeepSeek | Previous | 16/16 | 623.43 | 0.00160 | 11.3 | 12.5 |
| Papers, cold | DeepSeek | pi | 16/16 | 237.90 | 0.00420 | 92.3 | 40.2 |
| Papers, cold | DeepSeek | Candidate | 16/16 | 1,077.36 | 0.00093 | 7.0 | 7.8 |
| Papers, cold | Sonnet | Drexon | 16/16 | 54.27 | 0.01843 | 7.3 | 7.4 |
| Papers, cold | Sonnet | Previous | 16/16 | 51.85 | 0.01929 | 11.9 | 13.2 |
| Papers, cold | Sonnet | pi | 16/16 | 32.47 | 0.03079 | 33.9 | 29.2 |
| Papers, cold | Sonnet | Candidate | 16/16 | 63.81 | 0.01567 | 7.5 | 8.5 |
| Papers, preindexed | DeepSeek | Drexon | 16/16 | 1,202.92 | 0.00083 | 3.7 | 3.8 |
| Papers, preindexed | DeepSeek | Previous | 16/16 | 786.09 | 0.00127 | 4.6 | 3.7 |
| Papers, preindexed | DeepSeek | pi | 16/16 | 273.32 | 0.00366 | 71.0 | 38.9 |
| Papers, preindexed | DeepSeek | Candidate | 16/16 | 1,497.77 | 0.00067 | 4.3 | 4.2 |
| Papers, preindexed | Sonnet | Drexon | 16/16 | 65.19 | 0.01534 | 4.8 | 4.3 |
| Papers, preindexed | Sonnet | Previous | 16/16 | 56.96 | 0.01756 | 4.0 | 3.9 |
| Papers, preindexed | Sonnet | pi | 16/16 | 28.68 | 0.03487 | 33.3 | 29.3 |
| Papers, preindexed | Sonnet | Candidate | 16/16 | 64.75 | 0.01544 | 4.6 | 4.4 |
| Verified, original 36 | Sonnet | Drexon | 78/96 | 30.01 | 0.02707 | 23.2 | 18.3 |
| Verified, original 36 | Sonnet | Previous | 81/96 | 27.53 | 0.03065 | 28.4 | 19.1 |
| Verified, original 36 | Sonnet | pi | 75/96 | 26.95 | 0.02899 | 19.5 | 13.2 |
| Verified, original 36 | Sonnet | Candidate | 78/96 | 29.87 | 0.02720 | 24.5 | 18.8 |
| Verified, 13 harder searches | DeepSeek | Drexon | 19/26 | 69.99 | 0.01044 | 64.9 | 55.6 |
| Verified, 13 harder searches | DeepSeek | Previous | 21/26 | 36.28 | 0.02226 | 114.8 | 93.1 |
| Verified, 13 harder searches | DeepSeek | pi | 20/26 | 45.34 | 0.01697 | 172.9 | 150.9 |
| Verified, 13 harder searches | DeepSeek | Candidate | 20/26 | 86.53 | 0.00889 | 75.5 | 69.4 |
| Verified, 13 harder searches | Sonnet | Drexon | 21/26 | 24.46 | 0.03301 | 23.0 | 21.2 |
| Verified, 13 harder searches | Sonnet | Previous | 21/26 | 20.45 | 0.03950 | 37.6 | 31.5 |
| Verified, 13 harder searches | Sonnet | pi | 20/26 | 24.37 | 0.03156 | 22.5 | 15.2 |
| Verified, 13 harder searches | Sonnet | Candidate | 22/26 | 23.26 | 0.03637 | 26.9 | 21.4 |
| Verified, additional 24 | Sonnet | Drexon | 20/24 | 27.62 | 0.03017 | 30.6 | 18.6 |
| Verified, additional 24 | Sonnet | Previous | 22/24 | 26.74 | 0.03428 | 26.4 | 20.4 |
| Verified, additional 24 | Sonnet | pi | 21/24 | 25.63 | 0.03414 | 16.8 | 14.5 |
| Verified, additional 24 | Sonnet | Candidate | 22/24 | 30.96 | 0.02961 | 21.0 | 18.7 |
| Terminal-Bench 4.1, partial | DeepSeek | Drexon | 0/5 | 0.00 | 0.04172 | 457.9 | 402.1 |
| Terminal-Bench 4.1, partial | DeepSeek | Previous | 0/5 | 0.00 | 0.04129 | 375.9 | 310.9 |
| Terminal-Bench 4.1, partial | DeepSeek | pi | 2/5 | 8.62 | 0.04638 | 375.3 | 278.8 |
| Terminal-Bench 4.1, partial | DeepSeek | Candidate | 1/5 | 4.51 | 0.04437 | 394.2 | 354.0 |
| Terminal-Bench 4.1, partial | Sonnet | Drexon | 2/5 | 3.56 | 0.11251 | 64.3 | 66.0 |
| Terminal-Bench 4.1, partial | Sonnet | Previous | 1/5 | 1.23 | 0.16282 | 99.7 | 92.9 |
| Terminal-Bench 4.1, partial | Sonnet | pi | 1/5 | 1.36 | 0.14760 | 70.6 | 96.7 |
| Terminal-Bench 4.1, partial | Sonnet | Candidate | 1/5 | 1.86 | 0.10750 | 64.4 | 40.9 |

## Paired differences

Drexon minus each comparator. Success is in percentage points. Δ passes/$ is the change in successes per dollar. Cost and time use the percentage change in the mean. Brackets give 95% intervals over 5,000 paired task bootstrap samples, stratified by panel. Each draw keeps all repeats of an issue together. Intervals reflect only these tasks. Saturated pass rates can give zero-width intervals.

| Workload | Model | Compared with | Success (pp) | Δ passes/$ | Cost (%) | Wall (%) |
| --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Previous | +0.0 [+0.0, +0.0] | +331.9 [+3.8, +622.1] | -28.3 [-43.9, -0.3] | -12.6 [-23.8, -3.9] |
| Everyday coding | DeepSeek | pi | +2.4 [+0.0, +7.1] | +354.0 [+26.3, +572.1] | -28.5 [-42.5, -0.0] | -61.7 [-76.7, -14.7] |
| Everyday coding | DeepSeek | Candidate | +0.0 [+0.0, +0.0] | -32.1 [-233.0, +141.2] | +2.7 [-11.0, +19.0] | -3.0 [-10.3, +2.5] |
| Everyday coding | Sonnet | Previous | +0.0 [+0.0, +0.0] | +8.1 [-18.6, +24.9] | -7.8 [-23.2, +16.5] | -6.7 [-20.1, +4.9] |
| Everyday coding | Sonnet | pi | +0.0 [+0.0, +0.0] | +33.9 [+19.0, +64.5] | -32.7 [-44.4, -23.4] | -48.3 [-63.0, -13.4] |
| Everyday coding | Sonnet | Candidate | +0.0 [+0.0, +0.0] | +1.8 [-5.0, +6.2] | -1.7 [-6.5, +3.8] | -1.1 [-4.6, +1.6] |
| Code location | DeepSeek | Previous | +0.0 [+0.0, +0.0] | +511.9 [+334.8, +674.6] | -52.8 [-63.7, -36.3] | -26.4 [-40.1, -7.7] |
| Code location | DeepSeek | pi | -1.4 [-4.3, +0.0] | +524.2 [+352.8, +678.1] | -54.7 [-66.5, -36.7] | -27.7 [-39.3, -11.7] |
| Code location | DeepSeek | Candidate | -1.4 [-4.3, +0.0] | -105.1 [-237.0, +21.1] | +9.2 [-2.8, +23.1] | +0.6 [-7.4, +9.4] |
| Code location | Sonnet | Previous | +0.0 [+0.0, +0.0] | +7.0 [-1.1, +16.6] | -9.7 [-21.1, +1.5] | -9.1 [-26.9, +14.5] |
| Code location | Sonnet | pi | +11.6 [+1.4, +23.2] | +22.1 [+5.8, +38.7] | -21.5 [-36.0, -3.6] | -23.6 [-36.2, -9.2] |
| Code location | Sonnet | Candidate | +0.0 [+0.0, +0.0] | -3.0 [-9.8, +1.4] | +4.1 [-2.0, +13.5] | +4.9 [-4.1, +17.6] |
| Reworded prompts | DeepSeek | Previous | +0.0 [+0.0, +0.0] | +343.9 [-246.1, +683.8] | -41.8 [-72.4, +44.1] | -13.7 [-50.3, +39.5] |
| Reworded prompts | DeepSeek | pi | +0.0 [+0.0, +0.0] | +267.4 [+27.1, +508.1] | -32.5 [-53.9, -4.9] | -3.8 [-24.7, +25.1] |
| Reworded prompts | DeepSeek | Candidate | +0.0 [+0.0, +0.0] | +34.7 [-105.4, +147.6] | -4.2 [-11.1, +11.6] | +2.8 [-14.7, +16.6] |
| Reworded prompts | Sonnet | Previous | +0.0 [+0.0, +0.0] | +10.8 [-16.1, +52.8] | -16.1 [-56.8, +31.9] | -18.6 [-42.6, +7.4] |
| Reworded prompts | Sonnet | pi | +0.0 [+0.0, +0.0] | +3.8 [-11.6, +9.9] | -5.6 [-19.6, +16.2] | -9.3 [-23.5, -0.8] |
| Reworded prompts | Sonnet | Candidate | +0.0 [+0.0, +0.0] | +1.2 [-2.1, +3.3] | -1.8 [-6.5, +2.9] | -16.1 [-39.1, -3.3] |
| Company drive | DeepSeek | Previous | -1.2 [-3.7, +0.0] | +464.2 [+359.6, +587.2] | -43.1 [-51.2, -33.5] | -26.0 [-35.1, -15.6] |
| Company drive | DeepSeek | pi | -1.2 [-3.7, +0.0] | +550.6 [+359.3, +748.5] | -50.9 [-60.5, -37.9] | -29.6 [-45.8, -5.8] |
| Company drive | DeepSeek | Candidate | -1.2 [-3.7, +0.0] | -176.1 [-323.5, -50.1] | +14.6 [+2.5, +29.7] | +5.6 [-3.4, +14.9] |
| Company drive | Sonnet | Previous | +0.0 [+0.0, +0.0] | +10.7 [-1.8, +27.0] | -11.6 [-25.0, +2.2] | -12.6 [-23.8, -1.3] |
| Company drive | Sonnet | pi | +3.7 [+0.0, +11.1] | +60.3 [+43.7, +80.7] | -64.1 [-72.5, -51.9] | -33.3 [-53.5, -4.1] |
| Company drive | Sonnet | Candidate | +0.0 [+0.0, +0.0] | -11.1 [-17.4, -4.7] | +12.1 [+4.5, +20.9] | +4.1 [-0.7, +9.1] |
| Document edits | DeepSeek | Previous | +0.0 [+0.0, +0.0] | +788.1 [+550.2, +1129.0] | -53.7 [-62.9, -44.2] | -38.3 [-50.9, -25.4] |
| Document edits | DeepSeek | pi | +0.0 [+0.0, +0.0] | +816.0 [+572.3, +1186.5] | -55.6 [-63.9, -46.5] | -25.8 [-41.8, -7.6] |
| Document edits | DeepSeek | Candidate | +1.8 [+0.0, +5.3] | +146.1 [-127.3, +337.5] | -8.4 [-20.1, +8.1] | +1.7 [-6.9, +12.9] |
| Document edits | Sonnet | Previous | +0.0 [+0.0, +0.0] | +38.0 [+19.4, +68.8] | -32.5 [-45.6, -20.3] | -27.9 [-40.6, -14.8] |
| Document edits | Sonnet | pi | +1.8 [+0.0, +5.3] | +63.6 [+38.0, +104.4] | -53.6 [-65.4, -40.2] | -27.1 [-42.8, -9.7] |
| Document edits | Sonnet | Candidate | +0.0 [+0.0, +0.0] | +8.3 [-5.7, +27.6] | -7.1 [-20.8, +4.5] | -2.6 [-12.5, +7.2] |
| Papers, cold | DeepSeek | Previous | +0.0 [+0.0, +0.0] | +424.0 [+288.1, +605.8] | -40.5 [-49.2, -31.5] | -41.8 [-48.7, -32.5] |
| Papers, cold | DeepSeek | pi | +0.0 [+0.0, +0.0] | +809.5 [+624.6, +1089.1] | -77.3 [-82.1, -71.4] | -92.9 [-95.7, -85.4] |
| Papers, cold | DeepSeek | Candidate | +0.0 [+0.0, +0.0] | -29.9 [-216.3, +202.3] | +2.9 [-16.6, +21.7] | -6.1 [-12.7, +2.1] |
| Papers, cold | Sonnet | Previous | +0.0 [+0.0, +0.0] | +2.4 [-10.5, +12.2] | -4.5 [-21.6, +20.5] | -38.5 [-44.6, -28.2] |
| Papers, cold | Sonnet | pi | +0.0 [+0.0, +0.0] | +21.8 [-4.6, +37.8] | -40.2 [-63.4, +8.9] | -78.4 [-81.8, -74.6] |
| Papers, cold | Sonnet | Candidate | +0.0 [+0.0, +0.0] | -9.5 [-19.3, +1.4] | +17.6 [-2.5, +40.8] | -2.5 [-14.3, +7.3] |
| Papers, preindexed | DeepSeek | Previous | +0.0 [+0.0, +0.0] | +416.8 [+286.6, +615.3] | -34.7 [-42.9, -26.7] | -19.7 [-37.0, -0.1] |
| Papers, preindexed | DeepSeek | pi | +0.0 [+0.0, +0.0] | +929.6 [+701.5, +1203.6] | -77.3 [-81.8, -72.4] | -94.8 [-97.0, -89.9] |
| Papers, preindexed | DeepSeek | Candidate | +0.0 [+0.0, +0.0] | -294.9 [-624.7, +82.6] | +24.5 [-5.9, +59.1] | -14.3 [-19.4, -9.0] |
| Papers, preindexed | Sonnet | Previous | +0.0 [+0.0, +0.0] | +8.2 [+4.9, +11.1] | -12.6 [-17.9, -7.3] | +18.7 [+8.3, +28.0] |
| Papers, preindexed | Sonnet | pi | +0.0 [+0.0, +0.0] | +36.5 [+10.0, +51.1] | -56.0 [-73.5, -16.1] | -85.7 [-89.4, -80.6] |
| Papers, preindexed | Sonnet | Candidate | +0.0 [+0.0, +0.0] | +0.4 [-1.5, +3.3] | -0.7 [-5.2, +2.4] | +3.1 [-5.2, +10.8] |
| Verified, original 36 | Sonnet | Previous | -3.1 [-9.4, +2.1] | +2.5 [-0.2, +6.0] | -11.7 [-21.0, -0.9] | -18.3 [-28.0, -7.1] |
| Verified, original 36 | Sonnet | pi | +3.1 [-3.1, +8.3] | +3.1 [+0.4, +6.8] | -6.6 [-15.8, +3.4] | +19.1 [+2.7, +36.1] |
| Verified, original 36 | Sonnet | Candidate | +0.0 [-7.3, +8.3] | +0.1 [-1.9, +2.5] | -0.5 [-8.7, +7.7] | -5.1 [-14.2, +8.1] |
| Verified, 13 harder searches | DeepSeek | Previous | -7.7 [-19.2, +0.0] | +33.7 [+11.1, +63.9] | -53.1 [-65.8, -35.1] | -43.5 [-57.2, -26.6] |
| Verified, 13 harder searches | DeepSeek | pi | -3.8 [-15.4, +7.7] | +24.7 [-0.3, +56.2] | -38.5 [-59.2, -9.3] | -62.5 [-72.0, -49.8] |
| Verified, 13 harder searches | DeepSeek | Candidate | -3.8 [-11.5, +0.0] | -16.5 [-33.6, +2.4] | +17.4 [-6.7, +45.4] | -14.1 [-30.8, +8.4] |
| Verified, 13 harder searches | Sonnet | Previous | +0.0 [+0.0, +0.0] | +4.0 [+1.6, +6.7] | -16.4 [-24.9, -6.6] | -38.7 [-48.6, -27.5] |
| Verified, 13 harder searches | Sonnet | pi | +3.8 [+0.0, +11.5] | +0.1 [-7.8, +5.9] | +4.6 [-16.1, +34.9] | +2.6 [-31.0, +69.5] |
| Verified, 13 harder searches | Sonnet | Candidate | -3.8 [-11.5, +0.0] | +1.2 [-5.4, +5.5] | -9.2 [-30.2, +11.5] | -14.2 [-32.2, +3.7] |
| Verified, additional 24 | Sonnet | Previous | -8.3 [-20.8, +0.0] | +0.9 [-3.7, +8.6] | -12.0 [-31.4, +10.7] | +16.2 [-34.0, +99.2] |
| Verified, additional 24 | Sonnet | pi | -4.2 [-12.5, +0.0] | +2.0 [-1.3, +6.3] | -11.6 [-20.6, +2.2] | +82.2 [+14.2, +221.7] |
| Verified, additional 24 | Sonnet | Candidate | -8.3 [-20.8, +0.0] | -3.3 [-7.8, +3.9] | +1.9 [-14.4, +18.0] | +45.7 [-7.5, +142.2] |
| Terminal-Bench 4.1, partial | DeepSeek | Previous | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | +1.0 [-5.4, +10.7] | +21.8 [+18.7, +26.0] |
| Terminal-Bench 4.1, partial | DeepSeek | pi | -40.0 [-40.0, -40.0] | -8.6 [-21.8, -5.4] | -10.0 [-37.2, +100.2] | +22.0 [+2.2, +62.5] |
| Terminal-Bench 4.1, partial | DeepSeek | Candidate | -20.0 [-40.0, +0.0] | -4.5 [-9.1, +0.0] | -6.0 [-17.8, +5.9] | +16.2 [+11.2, +20.3] |
| Terminal-Bench 4.1, partial | Sonnet | Previous | +20.0 [+0.0, +40.0] | +2.3 [+0.0, +3.2] | -30.9 [-35.1, -14.8] | -35.6 [-37.3, -29.5] |
| Terminal-Bench 4.1, partial | Sonnet | pi | +20.0 [+0.0, +40.0] | +2.2 [+0.0, +2.8] | -23.8 [-34.3, -19.4] | -9.0 [-26.2, -1.8] |
| Terminal-Bench 4.1, partial | Sonnet | Candidate | +20.0 [+0.0, +40.0] | +1.7 [+0.0, +2.4] | +4.7 [+0.1, +21.0] | -0.3 [-3.0, +9.6] |

## Model traffic

Means per trial. Requests count physical attempts, including retries. Questions count every typed decision sent, including repeated batches. Input tokens include cache reads and writes.

| Workload | Model | Harness | S1 requests | Questions | S2 requests | S1 in | S1 out | S2 in | S2 out | Cache read | Cache write |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Drexon | 6.5 | 28.7 | 2.6 | 10,071 | 2,100 | 10,675 | 607 | 6,760 | 0 |
| Everyday coding | DeepSeek | Previous | 11.8 | 39.2 | 3.8 | 15,602 | 2,322 | 12,099 | 665 | 7,262 | 0 |
| Everyday coding | DeepSeek | pi | 0.0 | 0.0 | 6.2 | 0 | 0 | 37,710 | 1,396 | 26,520 | 0 |
| Everyday coding | DeepSeek | Candidate | 6.3 | 27.7 | 2.6 | 9,833 | 2,051 | 10,077 | 603 | 5,861 | 0 |
| Everyday coding | Sonnet | Drexon | 5.8 | 24.3 | 1.8 | 8,469 | 1,869 | 6,211 | 414 | 4,320 | 1,885 |
| Everyday coding | Sonnet | Previous | 6.7 | 22.0 | 2.5 | 9,007 | 1,495 | 8,966 | 481 | 7,134 | 1,825 |
| Everyday coding | Sonnet | pi | 0.0 | 0.0 | 4.0 | 0 | 0 | 13,189 | 664 | 10,538 | 2,641 |
| Everyday coding | Sonnet | Candidate | 5.9 | 25.6 | 1.9 | 8,919 | 1,929 | 6,666 | 427 | 4,781 | 1,879 |
| Code location | DeepSeek | Drexon | 6.8 | 47.1 | 2.1 | 12,093 | 3,179 | 9,801 | 421 | 4,482 | 0 |
| Code location | DeepSeek | Previous | 40.6 | 108.1 | 2.1 | 39,681 | 4,419 | 11,090 | 433 | 5,424 | 0 |
| Code location | DeepSeek | pi | 0.0 | 0.0 | 6.6 | 0 | 0 | 70,188 | 1,363 | 49,497 | 0 |
| Code location | DeepSeek | Candidate | 6.7 | 46.2 | 2.0 | 11,800 | 3,097 | 8,841 | 407 | 3,953 | 0 |
| Code location | Sonnet | Drexon | 5.8 | 37.3 | 1.4 | 9,645 | 2,771 | 7,953 | 345 | 4,119 | 3,830 |
| Code location | Sonnet | Previous | 24.4 | 69.9 | 1.3 | 25,696 | 2,996 | 7,552 | 343 | 3,338 | 4,209 |
| Code location | Sonnet | pi | 0.0 | 0.0 | 4.2 | 0 | 0 | 16,779 | 630 | 12,756 | 4,012 |
| Code location | Sonnet | Candidate | 5.7 | 36.7 | 1.3 | 9,372 | 2,622 | 7,225 | 335 | 3,542 | 3,678 |
| Reworded prompts | DeepSeek | Drexon | 7.1 | 51.1 | 3.0 | 12,989 | 3,327 | 16,157 | 689 | 9,771 | 0 |
| Reworded prompts | DeepSeek | Previous | 24.4 | 83.4 | 3.0 | 31,582 | 3,525 | 16,818 | 817 | 8,164 | 0 |
| Reworded prompts | DeepSeek | pi | 0.0 | 0.0 | 5.9 | 0 | 0 | 52,153 | 1,422 | 33,991 | 0 |
| Reworded prompts | DeepSeek | Candidate | 7.7 | 55.1 | 3.0 | 13,963 | 3,385 | 15,083 | 692 | 7,652 | 0 |
| Reworded prompts | Sonnet | Drexon | 5.3 | 33.3 | 1.3 | 8,297 | 2,559 | 6,327 | 448 | 2,420 | 3,902 |
| Reworded prompts | Sonnet | Previous | 5.7 | 40.0 | 1.8 | 15,645 | 1,883 | 9,745 | 593 | 5,526 | 4,214 |
| Reworded prompts | Sonnet | pi | 0.0 | 0.0 | 3.3 | 0 | 0 | 11,478 | 583 | 7,840 | 3,630 |
| Reworded prompts | Sonnet | Candidate | 6.0 | 38.0 | 1.8 | 9,779 | 2,681 | 8,412 | 518 | 4,795 | 3,611 |
| Company drive | DeepSeek | Drexon | 7.1 | 27.2 | 3.1 | 9,119 | 1,633 | 12,695 | 643 | 8,154 | 0 |
| Company drive | DeepSeek | Previous | 13.5 | 45.8 | 4.6 | 21,585 | 2,560 | 20,326 | 876 | 14,333 | 0 |
| Company drive | DeepSeek | pi | 0.0 | 0.0 | 8.1 | 0 | 0 | 61,599 | 1,993 | 44,541 | 0 |
| Company drive | DeepSeek | Candidate | 7.2 | 27.3 | 2.9 | 9,164 | 1,653 | 10,764 | 528 | 6,904 | 0 |
| Company drive | Sonnet | Drexon | 6.7 | 25.9 | 2.0 | 7,949 | 1,540 | 9,474 | 371 | 7,024 | 2,444 |
| Company drive | Sonnet | Previous | 8.7 | 32.3 | 2.9 | 11,835 | 1,827 | 11,438 | 480 | 8,993 | 2,437 |
| Company drive | Sonnet | pi | 0.0 | 0.0 | 5.0 | 0 | 0 | 29,580 | 902 | 21,974 | 7,595 |
| Company drive | Sonnet | Candidate | 6.7 | 25.4 | 1.9 | 7,594 | 1,506 | 8,256 | 350 | 6,148 | 2,102 |
| Document edits | DeepSeek | Drexon | 6.5 | 21.0 | 2.5 | 7,675 | 1,384 | 9,152 | 516 | 5,976 | 0 |
| Document edits | DeepSeek | Previous | 12.8 | 33.8 | 4.8 | 19,495 | 2,255 | 19,255 | 996 | 12,872 | 0 |
| Document edits | DeepSeek | pi | 0.0 | 0.0 | 7.5 | 0 | 0 | 42,329 | 1,674 | 28,214 | 0 |
| Document edits | DeepSeek | Candidate | 6.6 | 20.9 | 2.5 | 7,953 | 1,380 | 8,525 | 533 | 5,392 | 0 |
| Document edits | Sonnet | Drexon | 6.2 | 20.2 | 1.9 | 6,770 | 1,321 | 7,757 | 360 | 6,125 | 1,627 |
| Document edits | Sonnet | Previous | 8.4 | 24.9 | 3.0 | 11,422 | 1,682 | 11,592 | 615 | 9,538 | 2,046 |
| Document edits | Sonnet | pi | 0.0 | 0.0 | 5.1 | 0 | 0 | 18,984 | 800 | 15,413 | 3,559 |
| Document edits | Sonnet | Candidate | 6.4 | 21.0 | 2.1 | 7,382 | 1,367 | 8,761 | 394 | 7,052 | 1,703 |
| Papers, cold | DeepSeek | Drexon | 6.3 | 28.2 | 1.9 | 9,709 | 1,625 | 11,966 | 203 | 5,704 | 0 |
| Papers, cold | DeepSeek | Previous | 10.4 | 50.7 | 1.9 | 28,299 | 2,581 | 11,431 | 215 | 6,192 | 0 |
| Papers, cold | DeepSeek | pi | 0.0 | 0.0 | 7.2 | 0 | 0 | 178,049 | 1,123 | 137,200 | 0 |
| Papers, cold | DeepSeek | Candidate | 6.4 | 27.6 | 1.8 | 9,660 | 1,598 | 10,557 | 228 | 5,152 | 0 |
| Papers, cold | Sonnet | Drexon | 6.4 | 28.4 | 1.8 | 9,910 | 1,638 | 14,323 | 236 | 8,391 | 5,926 |
| Papers, cold | Sonnet | Previous | 11.7 | 57.2 | 1.6 | 28,534 | 2,601 | 13,342 | 238 | 7,330 | 6,007 |
| Papers, cold | Sonnet | pi | 0.0 | 0.0 | 3.9 | 0 | 0 | 30,731 | 522 | 21,352 | 9,369 |
| Papers, cold | Sonnet | Candidate | 6.6 | 29.6 | 1.4 | 9,920 | 1,682 | 10,060 | 195 | 4,927 | 5,128 |
| Papers, preindexed | DeepSeek | Drexon | 4.0 | 19.0 | 1.4 | 5,888 | 1,073 | 8,066 | 166 | 2,976 | 0 |
| Papers, preindexed | DeepSeek | Previous | 6.5 | 32.9 | 1.8 | 18,996 | 1,669 | 11,637 | 265 | 5,856 | 0 |
| Papers, preindexed | DeepSeek | pi | 0.0 | 0.0 | 7.2 | 0 | 0 | 171,233 | 1,048 | 136,528 | 0 |
| Papers, preindexed | DeepSeek | Candidate | 4.1 | 19.2 | 1.6 | 6,080 | 1,096 | 9,344 | 207 | 4,256 | 0 |
| Papers, preindexed | Sonnet | Drexon | 4.0 | 19.0 | 1.1 | 5,834 | 1,071 | 8,486 | 202 | 3,385 | 5,097 |
| Papers, preindexed | Sonnet | Previous | 6.1 | 32.2 | 1.1 | 18,082 | 1,608 | 8,491 | 161 | 2,500 | 5,987 |
| Papers, preindexed | Sonnet | pi | 0.0 | 0.0 | 3.8 | 0 | 0 | 34,259 | 526 | 23,345 | 10,904 |
| Papers, preindexed | Sonnet | Candidate | 4.0 | 19.0 | 1.1 | 5,828 | 1,071 | 8,346 | 195 | 3,167 | 5,175 |
| Verified, original 36 | Sonnet | Drexon | 8.4 | 48.5 | 3.6 | 22,203 | 3,052 | 25,136 | 1,003 | 19,449 | 5,678 |
| Verified, original 36 | Sonnet | Previous | 39.6 | 110.0 | 4.0 | 70,729 | 4,934 | 27,196 | 1,174 | 21,630 | 5,557 |
| Verified, original 36 | Sonnet | pi | 0.0 | 0.0 | 5.1 | 0 | 0 | 28,109 | 1,395 | 23,011 | 5,086 |
| Verified, original 36 | Sonnet | Candidate | 8.8 | 49.7 | 3.9 | 23,286 | 3,173 | 27,657 | 990 | 21,986 | 5,661 |
| Verified, 13 harder searches | DeepSeek | Drexon | 22.5 | 100.7 | 17.9 | 66,671 | 6,782 | 326,546 | 8,276 | 280,645 | 0 |
| Verified, 13 harder searches | DeepSeek | Previous | 240.5 | 598.7 | 24.0 | 366,640 | 24,822 | 537,299 | 11,598 | 494,346 | 0 |
| Verified, 13 harder searches | DeepSeek | pi | 0.0 | 0.0 | 44.3 | 0 | 0 | 1,507,657 | 23,758 | 1,434,782 | 0 |
| Verified, 13 harder searches | DeepSeek | Candidate | 23.5 | 104.2 | 19.0 | 71,846 | 7,238 | 337,774 | 9,073 | 304,935 | 0 |
| Verified, 13 harder searches | Sonnet | Drexon | 10.0 | 58.6 | 5.3 | 27,070 | 3,799 | 39,798 | 1,074 | 32,624 | 7,162 |
| Verified, 13 harder searches | Sonnet | Previous | 135.3 | 281.9 | 4.5 | 227,851 | 11,212 | 31,308 | 1,136 | 24,685 | 6,612 |
| Verified, 13 harder searches | Sonnet | pi | 0.0 | 0.0 | 5.6 | 0 | 0 | 32,689 | 1,494 | 27,121 | 5,555 |
| Verified, 13 harder searches | Sonnet | Candidate | 11.0 | 65.2 | 5.8 | 31,280 | 4,365 | 49,213 | 1,323 | 42,139 | 7,060 |
| Verified, additional 24 | Sonnet | Drexon | 8.9 | 51.6 | 3.8 | 23,075 | 3,271 | 28,394 | 1,180 | 22,306 | 6,078 |
| Verified, additional 24 | Sonnet | Previous | 57.5 | 128.2 | 4.2 | 84,456 | 5,554 | 29,123 | 1,129 | 22,163 | 6,949 |
| Verified, additional 24 | Sonnet | pi | 0.0 | 0.0 | 5.1 | 0 | 0 | 34,981 | 1,583 | 28,807 | 6,161 |
| Verified, additional 24 | Sonnet | Candidate | 8.4 | 52.2 | 3.7 | 22,745 | 3,303 | 24,234 | 1,079 | 17,779 | 6,445 |
| Terminal-Bench 4.1, partial | DeepSeek | Drexon | 57.0 | 112.4 | 35.8 | 197,452 | 9,625 | 1,604,434 | 104,770 | 1,413,939 | 0 |
| Terminal-Bench 4.1, partial | DeepSeek | Previous | 71.2 | 119.0 | 29.8 | 259,992 | 10,391 | 1,425,562 | 92,349 | 1,248,461 | 0 |
| Terminal-Bench 4.1, partial | DeepSeek | pi | 0.0 | 0.0 | 51.0 | 0 | 0 | 4,450,430 | 75,054 | 4,285,952 | 0 |
| Terminal-Bench 4.1, partial | DeepSeek | Candidate | 52.8 | 112.2 | 31.2 | 179,228 | 9,407 | 1,487,617 | 95,554 | 1,313,792 | 0 |
| Terminal-Bench 4.1, partial | Sonnet | Drexon | 10.6 | 20.0 | 5.8 | 24,653 | 1,778 | 61,240 | 7,294 | 47,710 | 13,516 |
| Terminal-Bench 4.1, partial | Sonnet | Previous | 28.8 | 45.6 | 7.8 | 55,792 | 3,738 | 113,070 | 10,661 | 95,289 | 17,762 |
| Terminal-Bench 4.1, partial | Sonnet | pi | 0.0 | 0.0 | 6.2 | 0 | 0 | 102,828 | 9,247 | 84,140 | 18,673 |
| Terminal-Bench 4.1, partial | Sonnet | Candidate | 10.6 | 22.0 | 5.8 | 25,225 | 1,939 | 51,138 | 7,653 | 40,784 | 10,340 |

## Totals including unsuccessful attempts

The time column sums agent wall seconds across all attempts, including concurrent ones. USD covers all observed inference. pi uses only the generator. S2 in/req and out/req divide token totals by physical generator requests including retries.

| Workload | Model | Harness | USD | Seconds | S1 requests | S2 requests | S1 input | S1 output | S2 input | S2 output | S2 in/req | S2 out/req |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Drexon | 0.03585 | 533.7 | 271 | 110 | 422,970 | 88,201 | 448,341 | 25,492 | 4,076 | 232 |
| Everyday coding | DeepSeek | Previous | 0.05002 | 610.9 | 495 | 161 | 655,266 | 97,515 | 508,160 | 27,928 | 3,156 | 173 |
| Everyday coding | DeepSeek | pi | 0.05014 | 1,392.4 | 0 | 261 | 0 | 0 | 1,583,813 | 58,644 | 6,068 | 225 |
| Everyday coding | DeepSeek | Candidate | 0.03489 | 549.9 | 265 | 109 | 412,974 | 86,123 | 423,227 | 25,320 | 3,883 | 232 |
| Everyday coding | Sonnet | Drexon | 0.40479 | 540.8 | 244 | 75 | 355,701 | 78,513 | 260,862 | 17,403 | 3,478 | 232 |
| Everyday coding | Sonnet | Previous | 0.43923 | 579.8 | 283 | 107 | 378,294 | 62,804 | 376,568 | 20,196 | 3,519 | 189 |
| Everyday coding | Sonnet | pi | 0.60124 | 1,045.1 | 0 | 168 | 0 | 0 | 553,948 | 27,883 | 3,297 | 166 |
| Everyday coding | Sonnet | Candidate | 0.41199 | 546.7 | 248 | 78 | 374,590 | 80,999 | 279,954 | 17,919 | 3,589 | 230 |
| Code location | DeepSeek | Drexon | 0.07013 | 408.5 | 466 | 144 | 834,397 | 219,368 | 676,258 | 29,081 | 4,696 | 202 |
| Code location | DeepSeek | Previous | 0.14856 | 555.1 | 2,801 | 147 | 2,737,955 | 304,933 | 765,207 | 29,877 | 5,205 | 203 |
| Code location | DeepSeek | pi | 0.15493 | 565.0 | 0 | 452 | 0 | 0 | 4,842,945 | 94,038 | 10,714 | 208 |
| Code location | DeepSeek | Candidate | 0.06420 | 405.9 | 459 | 138 | 814,219 | 213,706 | 610,021 | 28,075 | 4,420 | 203 |
| Code location | Sonnet | Drexon | 0.95447 | 427.9 | 397 | 98 | 665,532 | 191,186 | 548,789 | 23,811 | 5,600 | 243 |
| Code location | Sonnet | Previous | 1.05710 | 470.6 | 1,685 | 90 | 1,773,037 | 206,697 | 521,102 | 23,639 | 5,790 | 263 |
| Code location | Sonnet | pi | 1.21649 | 560.1 | 0 | 292 | 0 | 0 | 1,157,720 | 43,489 | 3,965 | 149 |
| Code location | Sonnet | Candidate | 0.91689 | 407.8 | 390 | 92 | 646,700 | 180,935 | 498,511 | 23,145 | 5,419 | 252 |
| Reworded prompts | DeepSeek | Drexon | 0.01093 | 68.1 | 64 | 27 | 116,900 | 29,942 | 145,410 | 6,197 | 5,386 | 230 |
| Reworded prompts | DeepSeek | Previous | 0.01878 | 78.9 | 220 | 27 | 284,240 | 31,725 | 151,363 | 7,356 | 5,606 | 272 |
| Reworded prompts | DeepSeek | pi | 0.01619 | 70.8 | 0 | 53 | 0 | 0 | 469,374 | 12,799 | 8,856 | 241 |
| Reworded prompts | DeepSeek | Candidate | 0.01141 | 66.3 | 69 | 27 | 125,671 | 30,462 | 135,747 | 6,230 | 5,028 | 231 |
| Reworded prompts | Sonnet | Drexon | 0.13333 | 58.4 | 48 | 12 | 74,677 | 23,034 | 56,943 | 4,029 | 4,745 | 336 |
| Reworded prompts | Sonnet | Previous | 0.15886 | 71.7 | 51 | 16 | 140,808 | 16,950 | 87,707 | 5,334 | 5,482 | 333 |
| Reworded prompts | Sonnet | pi | 0.14131 | 64.3 | 0 | 30 | 0 | 0 | 103,306 | 5,243 | 3,444 | 175 |
| Reworded prompts | Sonnet | Candidate | 0.13578 | 69.6 | 54 | 16 | 88,011 | 24,133 | 75,705 | 4,659 | 4,732 | 291 |
| Company drive | DeepSeek | Drexon | 0.07303 | 680.3 | 573 | 248 | 738,663 | 132,262 | 1,028,279 | 52,058 | 4,146 | 210 |
| Company drive | DeepSeek | Previous | 0.12832 | 919.6 | 1,097 | 372 | 1,748,396 | 207,343 | 1,646,429 | 70,962 | 4,426 | 191 |
| Company drive | DeepSeek | pi | 0.14867 | 966.0 | 0 | 658 | 0 | 0 | 4,989,512 | 161,456 | 7,583 | 245 |
| Company drive | DeepSeek | Candidate | 0.06370 | 644.2 | 587 | 234 | 742,292 | 133,887 | 871,847 | 42,802 | 3,726 | 183 |
| Company drive | Sonnet | Drexon | 0.87905 | 637.9 | 544 | 164 | 643,866 | 124,754 | 767,393 | 30,051 | 4,679 | 183 |
| Company drive | Sonnet | Previous | 0.99483 | 729.9 | 701 | 231 | 958,602 | 147,995 | 926,450 | 38,891 | 4,011 | 168 |
| Company drive | Sonnet | pi | 2.44852 | 956.8 | 0 | 403 | 0 | 0 | 2,396,001 | 73,070 | 5,945 | 181 |
| Company drive | Sonnet | Candidate | 0.78448 | 613.1 | 540 | 156 | 615,132 | 121,946 | 668,716 | 28,354 | 4,287 | 182 |
| Document edits | DeepSeek | Drexon | 0.03885 | 395.9 | 371 | 144 | 437,496 | 78,895 | 521,684 | 29,403 | 3,623 | 204 |
| Document edits | DeepSeek | Previous | 0.08393 | 641.7 | 731 | 273 | 1,111,228 | 128,553 | 1,097,517 | 56,748 | 4,020 | 208 |
| Document edits | DeepSeek | pi | 0.08753 | 533.9 | 0 | 425 | 0 | 0 | 2,412,769 | 95,396 | 5,677 | 224 |
| Document edits | DeepSeek | Candidate | 0.04239 | 389.2 | 374 | 141 | 453,327 | 78,647 | 485,906 | 30,360 | 3,446 | 215 |
| Document edits | Sonnet | Drexon | 0.48812 | 389.7 | 352 | 109 | 385,899 | 75,305 | 442,168 | 20,532 | 4,057 | 188 |
| Document edits | Sonnet | Previous | 0.72362 | 540.5 | 481 | 173 | 651,078 | 95,874 | 660,744 | 35,072 | 3,819 | 203 |
| Document edits | Sonnet | pi | 1.05228 | 534.5 | 0 | 292 | 0 | 0 | 1,082,102 | 45,592 | 3,706 | 156 |
| Document edits | Sonnet | Candidate | 0.52526 | 400.1 | 367 | 120 | 420,780 | 77,894 | 499,395 | 22,483 | 4,162 | 187 |
| Papers, cold | DeepSeek | Drexon | 0.01528 | 105.3 | 101 | 31 | 155,344 | 25,998 | 191,450 | 3,244 | 6,176 | 105 |
| Papers, cold | DeepSeek | Previous | 0.02566 | 180.7 | 167 | 30 | 452,781 | 41,292 | 182,900 | 3,438 | 6,097 | 115 |
| Papers, cold | DeepSeek | pi | 0.06725 | 1,476.5 | 0 | 116 | 0 | 0 | 2,848,788 | 17,962 | 24,559 | 155 |
| Papers, cold | DeepSeek | Candidate | 0.01485 | 112.1 | 102 | 28 | 154,558 | 25,576 | 168,916 | 3,645 | 6,033 | 130 |
| Papers, cold | Sonnet | Drexon | 0.29482 | 117.0 | 103 | 28 | 158,553 | 26,209 | 229,163 | 3,782 | 8,184 | 135 |
| Papers, cold | Sonnet | Previous | 0.30859 | 190.1 | 187 | 26 | 456,537 | 41,609 | 213,480 | 3,815 | 8,211 | 147 |
| Papers, cold | Sonnet | pi | 0.49270 | 542.1 | 0 | 62 | 0 | 0 | 491,694 | 8,345 | 7,931 | 135 |
| Papers, cold | Sonnet | Candidate | 0.25076 | 120.0 | 106 | 22 | 158,717 | 26,913 | 160,952 | 3,127 | 7,316 | 142 |
| Papers, preindexed | DeepSeek | Drexon | 0.01330 | 59.6 | 64 | 23 | 94,215 | 17,163 | 129,052 | 2,663 | 5,611 | 116 |
| Papers, preindexed | DeepSeek | Previous | 0.02035 | 74.3 | 104 | 29 | 303,939 | 26,700 | 186,187 | 4,242 | 6,420 | 146 |
| Papers, preindexed | DeepSeek | pi | 0.05854 | 1,135.9 | 0 | 116 | 0 | 0 | 2,739,726 | 16,766 | 23,618 | 145 |
| Papers, preindexed | DeepSeek | Candidate | 0.01068 | 69.6 | 66 | 26 | 97,288 | 17,531 | 149,507 | 3,318 | 5,750 | 128 |
| Papers, preindexed | Sonnet | Drexon | 0.24542 | 76.1 | 64 | 18 | 93,349 | 17,138 | 135,782 | 3,226 | 7,543 | 179 |
| Papers, preindexed | Sonnet | Previous | 0.28091 | 64.1 | 98 | 17 | 289,319 | 25,726 | 135,860 | 2,572 | 7,992 | 151 |
| Papers, preindexed | Sonnet | pi | 0.55796 | 532.1 | 0 | 61 | 0 | 0 | 548,139 | 8,414 | 8,986 | 138 |
| Papers, preindexed | Sonnet | Candidate | 0.24711 | 73.8 | 64 | 18 | 93,249 | 17,136 | 133,529 | 3,119 | 7,418 | 173 |
| Verified, original 36 | Sonnet | Drexon | 2.59899 | 2,230.7 | 811 | 343 | 2,131,526 | 293,034 | 2,413,073 | 96,261 | 7,035 | 281 |
| Verified, original 36 | Sonnet | Previous | 2.94195 | 2,730.2 | 3,799 | 382 | 6,790,014 | 473,698 | 2,610,850 | 112,718 | 6,835 | 295 |
| Verified, original 36 | Sonnet | pi | 2.78282 | 1,873.0 | 0 | 489 | 0 | 0 | 2,698,476 | 133,891 | 5,518 | 274 |
| Verified, original 36 | Sonnet | Candidate | 2.61165 | 2,350.6 | 845 | 371 | 2,235,500 | 304,580 | 2,655,077 | 95,059 | 7,157 | 256 |
| Verified, 13 harder searches | DeepSeek | Drexon | 0.27145 | 1,686.7 | 584 | 466 | 1,733,455 | 176,322 | 8,490,204 | 215,179 | 18,219 | 462 |
| Verified, 13 harder searches | DeepSeek | Previous | 0.57880 | 2,986.0 | 6,252 | 625 | 9,532,641 | 645,372 | 13,969,781 | 301,544 | 22,352 | 482 |
| Verified, 13 harder searches | DeepSeek | pi | 0.44111 | 4,494.8 | 0 | 1,151 | 0 | 0 | 39,199,093 | 617,695 | 34,057 | 537 |
| Verified, 13 harder searches | DeepSeek | Candidate | 0.23112 | 1,963.6 | 611 | 494 | 1,867,999 | 188,198 | 8,782,121 | 235,896 | 17,778 | 478 |
| Verified, 13 harder searches | Sonnet | Drexon | 0.85839 | 599.3 | 259 | 139 | 703,815 | 98,782 | 1,034,760 | 27,923 | 7,444 | 201 |
| Verified, 13 harder searches | Sonnet | Previous | 1.02691 | 977.5 | 3,519 | 116 | 5,924,124 | 291,515 | 814,020 | 29,538 | 7,017 | 255 |
| Verified, 13 harder searches | Sonnet | pi | 0.82059 | 583.8 | 0 | 146 | 0 | 0 | 849,914 | 38,832 | 5,821 | 266 |
| Verified, 13 harder searches | Sonnet | Candidate | 0.94571 | 698.2 | 287 | 150 | 813,271 | 113,499 | 1,279,531 | 34,398 | 8,530 | 229 |
| Verified, additional 24 | Sonnet | Drexon | 0.72403 | 735.3 | 213 | 92 | 553,802 | 78,493 | 681,450 | 28,318 | 7,407 | 308 |
| Verified, additional 24 | Sonnet | Previous | 0.82278 | 632.8 | 1,381 | 101 | 2,026,942 | 133,286 | 698,947 | 27,106 | 6,920 | 268 |
| Verified, additional 24 | Sonnet | pi | 0.81938 | 403.7 | 0 | 123 | 0 | 0 | 839,533 | 37,998 | 6,825 | 309 |
| Verified, additional 24 | Sonnet | Candidate | 0.71054 | 504.6 | 202 | 88 | 545,884 | 79,276 | 581,615 | 25,886 | 6,609 | 294 |
| Terminal-Bench 4.1, partial | DeepSeek | Drexon | 0.20860 | 2,289.3 | 285 | 179 | 987,262 | 48,125 | 8,022,170 | 523,848 | 44,817 | 2,927 |
| Terminal-Bench 4.1, partial | DeepSeek | Previous | 0.20647 | 1,879.7 | 356 | 149 | 1,299,961 | 51,955 | 7,127,808 | 461,747 | 47,838 | 3,099 |
| Terminal-Bench 4.1, partial | DeepSeek | pi | 0.23190 | 1,876.6 | 0 | 255 | 0 | 0 | 22,252,150 | 375,269 | 87,263 | 1,472 |
| Terminal-Bench 4.1, partial | DeepSeek | Candidate | 0.22187 | 1,970.9 | 264 | 156 | 896,139 | 47,036 | 7,438,086 | 477,772 | 47,680 | 3,063 |
| Terminal-Bench 4.1, partial | Sonnet | Drexon | 0.56256 | 321.3 | 53 | 29 | 123,266 | 8,888 | 306,201 | 36,468 | 10,559 | 1,258 |
| Terminal-Bench 4.1, partial | Sonnet | Previous | 0.81408 | 498.7 | 144 | 39 | 278,958 | 18,688 | 565,349 | 53,306 | 14,496 | 1,367 |
| Terminal-Bench 4.1, partial | Sonnet | pi | 0.73798 | 353.1 | 0 | 31 | 0 | 0 | 514,138 | 46,235 | 16,585 | 1,491 |
| Terminal-Bench 4.1, partial | Sonnet | Candidate | 0.53749 | 322.2 | 53 | 29 | 126,126 | 9,694 | 255,691 | 38,267 | 8,817 | 1,320 |

## Cost sensitivity

USD per attempt. The last two columns hold generator prices fixed or restore the historical Drex input rate. Both alternatives retain actual token volumes.

| Workload | Model | Harness | S1 | S2 | Total | Fixed S2 rates | Old S1 rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Drexon | 0.00040 | 0.00045 | 0.00085 | 0.00235 | 0.00105 |
| Everyday coding | DeepSeek | Previous | 0.00062 | 0.00057 | 0.00119 | 0.00292 | 0.00150 |
| Everyday coding | DeepSeek | pi | 0.00000 | 0.00119 | 0.00119 | 0.00519 | 0.00119 |
| Everyday coding | DeepSeek | Candidate | 0.00039 | 0.00044 | 0.00083 | 0.00242 | 0.00103 |
| Everyday coding | Sonnet | Drexon | 0.00034 | 0.00930 | 0.00964 | 0.00964 | 0.00981 |
| Everyday coding | Sonnet | Previous | 0.00036 | 0.01010 | 0.01046 | 0.01046 | 0.01064 |
| Everyday coding | Sonnet | pi | 0.00000 | 0.01432 | 0.01432 | 0.01432 | 0.01432 |
| Everyday coding | Sonnet | Candidate | 0.00036 | 0.00945 | 0.00981 | 0.00981 | 0.00999 |
| Code location | DeepSeek | Drexon | 0.00048 | 0.00053 | 0.00102 | 0.00261 | 0.00126 |
| Code location | DeepSeek | Previous | 0.00159 | 0.00057 | 0.00215 | 0.00384 | 0.00295 |
| Code location | DeepSeek | pi | 0.00000 | 0.00225 | 0.00225 | 0.00814 | 0.00225 |
| Code location | DeepSeek | Candidate | 0.00047 | 0.00046 | 0.00093 | 0.00245 | 0.00117 |
| Code location | Sonnet | Drexon | 0.00039 | 0.01345 | 0.01383 | 0.01383 | 0.01403 |
| Code location | Sonnet | Previous | 0.00103 | 0.01429 | 0.01532 | 0.01532 | 0.01583 |
| Code location | Sonnet | pi | 0.00000 | 0.01763 | 0.01763 | 0.01763 | 0.01763 |
| Code location | Sonnet | Candidate | 0.00037 | 0.01291 | 0.01329 | 0.01329 | 0.01348 |
| Reworded prompts | DeepSeek | Drexon | 0.00052 | 0.00070 | 0.00121 | 0.00332 | 0.00147 |
| Reworded prompts | DeepSeek | Previous | 0.00126 | 0.00082 | 0.00209 | 0.00489 | 0.00272 |
| Reworded prompts | DeepSeek | pi | 0.00000 | 0.00180 | 0.00180 | 0.00736 | 0.00180 |
| Reworded prompts | DeepSeek | Candidate | 0.00056 | 0.00071 | 0.00127 | 0.00366 | 0.00155 |
| Reworded prompts | Sonnet | Drexon | 0.00033 | 0.01448 | 0.01481 | 0.01481 | 0.01498 |
| Reworded prompts | Sonnet | Previous | 0.00063 | 0.01702 | 0.01765 | 0.01765 | 0.01796 |
| Reworded prompts | Sonnet | pi | 0.00000 | 0.01570 | 0.01570 | 0.01570 | 0.01570 |
| Reworded prompts | Sonnet | Candidate | 0.00039 | 0.01470 | 0.01509 | 0.01509 | 0.01528 |
| Company drive | DeepSeek | Drexon | 0.00036 | 0.00054 | 0.00090 | 0.00255 | 0.00108 |
| Company drive | DeepSeek | Previous | 0.00086 | 0.00072 | 0.00158 | 0.00380 | 0.00202 |
| Company drive | DeepSeek | pi | 0.00000 | 0.00184 | 0.00184 | 0.00778 | 0.00184 |
| Company drive | DeepSeek | Candidate | 0.00037 | 0.00042 | 0.00079 | 0.00220 | 0.00097 |
| Company drive | Sonnet | Drexon | 0.00032 | 0.01053 | 0.01085 | 0.01085 | 0.01101 |
| Company drive | Sonnet | Previous | 0.00047 | 0.01181 | 0.01228 | 0.01228 | 0.01252 |
| Company drive | Sonnet | pi | 0.00000 | 0.03023 | 0.03023 | 0.03023 | 0.03023 |
| Company drive | Sonnet | Candidate | 0.00030 | 0.00938 | 0.00968 | 0.00968 | 0.00984 |
| Document edits | DeepSeek | Drexon | 0.00031 | 0.00037 | 0.00068 | 0.00191 | 0.00084 |
| Document edits | DeepSeek | Previous | 0.00078 | 0.00069 | 0.00147 | 0.00397 | 0.00186 |
| Document edits | DeepSeek | pi | 0.00000 | 0.00154 | 0.00154 | 0.00641 | 0.00154 |
| Document edits | DeepSeek | Candidate | 0.00032 | 0.00043 | 0.00074 | 0.00193 | 0.00090 |
| Document edits | Sonnet | Drexon | 0.00027 | 0.00829 | 0.00856 | 0.00856 | 0.00870 |
| Document edits | Sonnet | Previous | 0.00046 | 0.01224 | 0.01270 | 0.01270 | 0.01292 |
| Document edits | Sonnet | pi | 0.00000 | 0.01846 | 0.01846 | 0.01846 | 0.01846 |
| Document edits | Sonnet | Candidate | 0.00030 | 0.00892 | 0.00922 | 0.00922 | 0.00936 |
| Papers, cold | DeepSeek | Drexon | 0.00039 | 0.00057 | 0.00095 | 0.00254 | 0.00115 |
| Papers, cold | DeepSeek | Previous | 0.00113 | 0.00047 | 0.00160 | 0.00300 | 0.00217 |
| Papers, cold | DeepSeek | pi | 0.00000 | 0.00420 | 0.00420 | 0.01443 | 0.00420 |
| Papers, cold | DeepSeek | Candidate | 0.00039 | 0.00054 | 0.00093 | 0.00231 | 0.00112 |
| Papers, cold | Sonnet | Drexon | 0.00040 | 0.01803 | 0.01843 | 0.01843 | 0.01862 |
| Papers, cold | Sonnet | Previous | 0.00114 | 0.01815 | 0.01929 | 0.01929 | 0.01986 |
| Papers, cold | Sonnet | pi | 0.00000 | 0.03079 | 0.03079 | 0.03079 | 0.03079 |
| Papers, cold | Sonnet | Candidate | 0.00040 | 0.01528 | 0.01567 | 0.01567 | 0.01587 |
| Papers, preindexed | DeepSeek | Drexon | 0.00024 | 0.00060 | 0.00083 | 0.00198 | 0.00095 |
| Papers, preindexed | DeepSeek | Previous | 0.00076 | 0.00051 | 0.00127 | 0.00285 | 0.00165 |
| Papers, preindexed | DeepSeek | pi | 0.00000 | 0.00366 | 0.00366 | 0.01249 | 0.00366 |
| Papers, preindexed | DeepSeek | Candidate | 0.00024 | 0.00042 | 0.00067 | 0.00204 | 0.00079 |
| Papers, preindexed | Sonnet | Drexon | 0.00023 | 0.01511 | 0.01534 | 0.01534 | 0.01546 |
| Papers, preindexed | Sonnet | Previous | 0.00072 | 0.01683 | 0.01756 | 0.01756 | 0.01792 |
| Papers, preindexed | Sonnet | pi | 0.00000 | 0.03487 | 0.03487 | 0.03487 | 0.03487 |
| Papers, preindexed | Sonnet | Candidate | 0.00023 | 0.01521 | 0.01544 | 0.01544 | 0.01556 |
| Verified, original 36 | Sonnet | Drexon | 0.00089 | 0.02618 | 0.02707 | 0.02707 | 0.02752 |
| Verified, original 36 | Sonnet | Previous | 0.00283 | 0.02782 | 0.03065 | 0.03065 | 0.03206 |
| Verified, original 36 | Sonnet | pi | 0.00000 | 0.02899 | 0.02899 | 0.02899 | 0.02899 |
| Verified, original 36 | Sonnet | Candidate | 0.00093 | 0.02627 | 0.02720 | 0.02720 | 0.02767 |
| Verified, 13 harder searches | DeepSeek | Drexon | 0.00267 | 0.00777 | 0.01044 | 0.02805 | 0.01177 |
| Verified, 13 harder searches | DeepSeek | Previous | 0.01467 | 0.00760 | 0.02226 | 0.04444 | 0.02959 |
| Verified, 13 harder searches | DeepSeek | pi | 0.00000 | 0.01697 | 0.01697 | 0.05898 | 0.01697 |
| Verified, 13 harder searches | DeepSeek | Candidate | 0.00287 | 0.00602 | 0.00889 | 0.02544 | 0.01033 |
| Verified, 13 harder searches | Sonnet | Drexon | 0.00108 | 0.03193 | 0.03301 | 0.03301 | 0.03356 |
| Verified, 13 harder searches | Sonnet | Previous | 0.00911 | 0.03038 | 0.03950 | 0.03950 | 0.04405 |
| Verified, 13 harder searches | Sonnet | pi | 0.00000 | 0.03156 | 0.03156 | 0.03156 | 0.03156 |
| Verified, 13 harder searches | Sonnet | Candidate | 0.00125 | 0.03512 | 0.03637 | 0.03637 | 0.03700 |
| Verified, additional 24 | Sonnet | Drexon | 0.00092 | 0.02924 | 0.03017 | 0.03017 | 0.03063 |
| Verified, additional 24 | Sonnet | Previous | 0.00338 | 0.03090 | 0.03428 | 0.03428 | 0.03597 |
| Verified, additional 24 | Sonnet | pi | 0.00000 | 0.03414 | 0.03414 | 0.03414 | 0.03414 |
| Verified, additional 24 | Sonnet | Candidate | 0.00091 | 0.02870 | 0.02961 | 0.02961 | 0.03006 |
| Terminal-Bench 4.1, partial | DeepSeek | Drexon | 0.00790 | 0.03382 | 0.04172 | 0.19925 | 0.04567 |
| Terminal-Bench 4.1, partial | DeepSeek | Previous | 0.01040 | 0.03089 | 0.04129 | 0.18184 | 0.04649 |
| Terminal-Bench 4.1, partial | DeepSeek | pi | 0.00000 | 0.04638 | 0.04638 | 0.16512 | 0.04638 |
| Terminal-Bench 4.1, partial | DeepSeek | Candidate | 0.00717 | 0.03720 | 0.04437 | 0.18186 | 0.04796 |
| Terminal-Bench 4.1, partial | Sonnet | Drexon | 0.00099 | 0.11153 | 0.11251 | 0.11251 | 0.11300 |
| Terminal-Bench 4.1, partial | Sonnet | Previous | 0.00223 | 0.16058 | 0.16282 | 0.16282 | 0.16393 |
| Terminal-Bench 4.1, partial | Sonnet | pi | 0.00000 | 0.14760 | 0.14760 | 0.14760 | 0.14760 |
| Terminal-Bench 4.1, partial | Sonnet | Candidate | 0.00101 | 0.10649 | 0.10750 | 0.10750 | 0.10800 |

## Runtime and reliability

The first two numeric columns measure mean active seconds at the gateway. Overlapping requests to the same system count once. Both systems can run at once. All other columns are totals. A failed HTTP attempt can be retried successfully. An unanswered decision can fall back to local rules.

| Workload | Model | Harness | S1 s | S2 s | Walks | HTTP errors | 429s | Failed S1 asks | Timeouts | Recovered usage | Missing usage |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Drexon | 2.57 | 3.18 | 0 | 1 | 1 | 0 | 0 | 0 | 0 |
| Everyday coding | DeepSeek | Previous | 2.94 | 4.23 | 16 | 4 | 4 | 0 | 0 | 1 | 0 |
| Everyday coding | DeepSeek | pi | 0.00 | 7.34 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| Everyday coding | DeepSeek | Candidate | 2.34 | 3.42 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Everyday coding | Sonnet | Drexon | 2.37 | 3.40 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Everyday coding | Sonnet | Previous | 2.07 | 4.36 | 2 | 1 | 1 | 0 | 0 | 0 | 0 |
| Everyday coding | Sonnet | pi | 0.00 | 7.36 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Everyday coding | Sonnet | Candidate | 2.21 | 3.58 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Code location | DeepSeek | Drexon | 2.57 | 2.63 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Code location | DeepSeek | Previous | 4.26 | 2.86 | 20 | 149 | 149 | 0 | 0 | 0 | 0 |
| Code location | DeepSeek | pi | 0.00 | 7.58 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Code location | DeepSeek | Candidate | 2.42 | 2.67 | 0 | 1 | 1 | 0 | 0 | 0 | 0 |
| Code location | Sonnet | Drexon | 2.30 | 3.28 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Code location | Sonnet | Previous | 2.98 | 3.08 | 15 | 105 | 105 | 0 | 0 | 0 | 0 |
| Code location | Sonnet | pi | 0.00 | 7.78 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Code location | Sonnet | Candidate | 2.09 | 3.08 | 0 | 2 | 2 | 0 | 0 | 0 | 0 |
| Reworded prompts | DeepSeek | Drexon | 2.75 | 4.08 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Reworded prompts | DeepSeek | Previous | 3.32 | 4.49 | 2 | 9 | 9 | 0 | 0 | 0 | 0 |
| Reworded prompts | DeepSeek | pi | 0.00 | 7.28 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Reworded prompts | DeepSeek | Candidate | 2.61 | 4.04 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Reworded prompts | Sonnet | Drexon | 2.07 | 3.86 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Reworded prompts | Sonnet | Previous | 1.73 | 5.71 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Reworded prompts | Sonnet | pi | 0.00 | 6.79 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Reworded prompts | Sonnet | Candidate | 2.15 | 4.91 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Company drive | DeepSeek | Drexon | 2.76 | 3.89 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Company drive | DeepSeek | Previous | 8.09 | 5.75 | 24 | 1 | 0 | 0 | 0 | 0 | 0 |
| Company drive | DeepSeek | pi | 0.00 | 10.14 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Company drive | DeepSeek | Candidate | 2.65 | 3.38 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Company drive | Sonnet | Drexon | 2.60 | 3.56 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Company drive | Sonnet | Previous | 2.52 | 4.85 | 2 | 6 | 6 | 0 | 0 | 0 | 0 |
| Company drive | Sonnet | pi | 0.00 | 9.86 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Company drive | Sonnet | Candidate | 2.36 | 3.33 | 0 | 3 | 3 | 1 | 0 | 0 | 0 |
| Document edits | DeepSeek | Drexon | 2.47 | 3.07 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Document edits | DeepSeek | Previous | 3.92 | 5.71 | 14 | 0 | 0 | 0 | 0 | 0 | 0 |
| Document edits | DeepSeek | pi | 0.00 | 8.52 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Document edits | DeepSeek | Candidate | 2.31 | 3.08 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Document edits | Sonnet | Drexon | 2.37 | 3.14 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Document edits | Sonnet | Previous | 2.80 | 5.23 | 0 | 2 | 2 | 0 | 0 | 0 | 0 |
| Document edits | Sonnet | pi | 0.00 | 8.92 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Document edits | Sonnet | Candidate | 2.27 | 3.28 | 0 | 3 | 3 | 0 | 0 | 0 | 0 |
| Papers, cold | DeepSeek | Drexon | 2.55 | 1.87 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Papers, cold | DeepSeek | Previous | 3.12 | 1.73 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Papers, cold | DeepSeek | pi | 0.00 | 7.85 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Papers, cold | DeepSeek | Candidate | 2.37 | 1.79 | 0 | 1 | 1 | 0 | 0 | 0 | 0 |
| Papers, cold | Sonnet | Drexon | 2.64 | 2.60 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Papers, cold | Sonnet | Previous | 3.13 | 2.22 | 0 | 18 | 18 | 0 | 0 | 0 | 0 |
| Papers, cold | Sonnet | pi | 0.00 | 6.74 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Papers, cold | Sonnet | Candidate | 2.38 | 2.08 | 0 | 1 | 1 | 0 | 0 | 0 | 0 |
| Papers, preindexed | DeepSeek | Drexon | 1.61 | 1.16 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Papers, preindexed | DeepSeek | Previous | 1.87 | 2.08 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Papers, preindexed | DeepSeek | pi | 0.00 | 7.57 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Papers, preindexed | DeepSeek | Candidate | 1.44 | 1.83 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Papers, preindexed | Sonnet | Drexon | 1.57 | 2.26 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Papers, preindexed | Sonnet | Previous | 1.69 | 1.66 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Papers, preindexed | Sonnet | pi | 0.00 | 6.31 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Papers, preindexed | Sonnet | Candidate | 1.47 | 2.04 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Verified, original 36 | Sonnet | Drexon | 3.63 | 7.86 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Verified, original 36 | Sonnet | Previous | 5.54 | 9.20 | 15 | 181 | 181 | 0 | 0 | 0 | 0 |
| Verified, original 36 | Sonnet | pi | 0.00 | 12.61 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Verified, original 36 | Sonnet | Candidate | 3.52 | 8.08 | 0 | 3 | 3 | 0 | 0 | 0 | 0 |
| Verified, 13 harder searches | DeepSeek | Drexon | 9.85 | 38.35 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Verified, 13 harder searches | DeepSeek | Previous | 41.98 | 52.26 | 42 | 324 | 323 | 0 | 0 | 0 | 0 |
| Verified, 13 harder searches | DeepSeek | pi | 0.00 | 106.69 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Verified, 13 harder searches | DeepSeek | Candidate | 9.38 | 45.08 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | Drexon | 4.44 | 9.46 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | Previous | 12.83 | 10.21 | 17 | 222 | 222 | 0 | 0 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | pi | 0.00 | 13.35 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | Candidate | 4.51 | 11.13 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Verified, additional 24 | Sonnet | Drexon | 3.72 | 9.66 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Verified, additional 24 | Sonnet | Previous | 7.20 | 9.24 | 8 | 84 | 84 | 0 | 0 | 0 | 0 |
| Verified, additional 24 | Sonnet | pi | 0.00 | 13.28 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Verified, additional 24 | Sonnet | Candidate | 3.53 | 8.71 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Terminal-Bench 4.1, partial | DeepSeek | Drexon | 23.09 | 388.06 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Terminal-Bench 4.1, partial | DeepSeek | Previous | 25.74 | 333.44 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| Terminal-Bench 4.1, partial | DeepSeek | pi | 0.00 | 303.49 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Terminal-Bench 4.1, partial | DeepSeek | Candidate | 21.15 | 364.05 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Terminal-Bench 4.1, partial | Sonnet | Drexon | 3.99 | 55.00 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Terminal-Bench 4.1, partial | Sonnet | Previous | 7.10 | 81.87 | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| Terminal-Bench 4.1, partial | Sonnet | pi | 0.00 | 68.59 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Terminal-Bench 4.1, partial | Sonnet | Candidate | 3.92 | 57.84 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## Who gathered evidence and checked the work

Drexon event counts and seconds per attempt. First S2 measures time from the first user event to the first generation request, where recorded. Move sums decision latency. Watch sums decisions about running processes. Search sums search event durations, including local work. These can overlap other activity. Reads count evidence events, each of which can contain multiple files. Checks are tool executions chosen by the controller. Receipts are summaries rendered from the observed results. pi has no equivalent events.

| Workload | Model | Harness | First S2 s | Move s | Watch s | Search s | Confident searches | Uncertain searches | S1 reads | S2 reads | S1 checks | Receipts |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Drexon | 3.81 | 1.93 | 0.31 | 0.41 | 0.26 | 0.26 | 1.79 | 1.19 | 0.79 | 0.67 |
| Everyday coding | DeepSeek | Previous | 0.93 | 1.62 | 0.27 | 1.08 | 0.52 | 0.00 | 1.60 | 1.21 | 0.00 | 0.62 |
| Everyday coding | DeepSeek | Candidate | 3.80 | 1.75 | 0.30 | 0.37 | 0.21 | 0.19 | 1.90 | 1.10 | 0.79 | 0.69 |
| Everyday coding | Sonnet | Drexon | 3.82 | 1.70 | 0.31 | 0.40 | 0.21 | 0.21 | 1.93 | 0.24 | 0.50 | 0.69 |
| Everyday coding | Sonnet | Previous | 0.95 | 1.37 | 0.22 | 0.44 | 0.38 | 0.00 | 1.71 | 0.40 | 0.00 | 0.64 |
| Everyday coding | Sonnet | Candidate | 3.78 | 1.65 | 0.29 | 0.36 | 0.21 | 0.19 | 1.95 | 0.29 | 0.62 | 0.71 |
| Code location | DeepSeek | Drexon | 2.01 | 1.67 | 0.00 | 1.18 | 0.71 | 0.55 | 2.22 | 1.16 | 0.00 | 0.00 |
| Code location | DeepSeek | Previous | 2.66 | 1.12 | 0.00 | 3.75 | 1.06 | 0.07 | 2.00 | 1.00 | 0.00 | 0.00 |
| Code location | DeepSeek | Candidate | 1.99 | 1.59 | 0.00 | 1.13 | 0.62 | 0.57 | 2.19 | 1.07 | 0.00 | 0.00 |
| Code location | Sonnet | Drexon | 2.11 | 1.48 | 0.00 | 1.08 | 0.54 | 0.48 | 2.22 | 0.33 | 0.00 | 0.00 |
| Code location | Sonnet | Previous | 2.71 | 1.08 | 0.00 | 2.38 | 0.87 | 0.00 | 2.00 | 0.26 | 0.00 | 0.00 |
| Code location | Sonnet | Candidate | 2.06 | 1.40 | 0.00 | 1.01 | 0.52 | 0.48 | 2.22 | 0.30 | 0.00 | 0.00 |
| Reworded prompts | DeepSeek | Drexon | 2.00 | 1.83 | 0.00 | 1.22 | 0.78 | 0.67 | 2.33 | 2.11 | 0.00 | 0.00 |
| Reworded prompts | DeepSeek | Previous | 1.48 | 1.16 | 0.00 | 2.78 | 1.33 | 0.11 | 2.00 | 1.89 | 0.00 | 0.00 |
| Reworded prompts | DeepSeek | Candidate | 1.89 | 1.70 | 0.00 | 1.17 | 0.89 | 0.67 | 2.44 | 2.00 | 0.00 | 0.00 |
| Reworded prompts | Sonnet | Drexon | 1.84 | 1.42 | 0.00 | 0.88 | 0.33 | 0.67 | 2.33 | 0.33 | 0.00 | 0.00 |
| Reworded prompts | Sonnet | Previous | 1.45 | 1.11 | 0.00 | 0.84 | 1.33 | 0.00 | 2.00 | 0.78 | 0.00 | 0.00 |
| Reworded prompts | Sonnet | Candidate | 1.93 | 1.54 | 0.00 | 0.85 | 0.33 | 0.67 | 2.56 | 0.78 | 0.00 | 0.00 |
| Company drive | DeepSeek | Drexon | 3.33 | 1.83 | 0.00 | 0.01 | 0.00 | 0.04 | 0.96 | 1.43 | 0.00 | 0.09 |
| Company drive | DeepSeek | Previous | 2.81 | 1.96 | 0.01 | 0.64 | 0.01 | 0.00 | 0.93 | 1.41 | 0.00 | 0.06 |
| Company drive | DeepSeek | Candidate | 3.34 | 1.76 | 0.02 | 0.00 | 0.00 | 0.04 | 0.96 | 0.99 | 0.00 | 0.10 |
| Company drive | Sonnet | Drexon | 3.30 | 1.66 | 0.00 | 0.00 | 0.00 | 0.00 | 0.96 | 0.52 | 0.00 | 0.16 |
| Company drive | Sonnet | Previous | 2.77 | 1.51 | 0.00 | 0.05 | 0.00 | 0.00 | 0.93 | 0.51 | 0.00 | 0.09 |
| Company drive | Sonnet | Candidate | 3.26 | 1.52 | 0.01 | 0.00 | 0.00 | 0.00 | 0.96 | 0.48 | 0.00 | 0.12 |
| Document edits | DeepSeek | Drexon | 2.37 | 1.56 | 0.00 | 0.00 | 0.00 | 0.00 | 0.79 | 0.42 | 0.00 | 0.42 |
| Document edits | DeepSeek | Previous | 2.21 | 2.04 | 0.00 | 0.38 | 0.02 | 0.00 | 0.79 | 0.89 | 0.00 | 0.18 |
| Document edits | DeepSeek | Candidate | 2.29 | 1.41 | 0.00 | 0.00 | 0.00 | 0.00 | 0.81 | 0.40 | 0.00 | 0.44 |
| Document edits | Sonnet | Drexon | 2.38 | 1.47 | 0.00 | 0.00 | 0.00 | 0.00 | 0.79 | 0.00 | 0.00 | 0.56 |
| Document edits | Sonnet | Previous | 2.20 | 1.66 | 0.00 | 0.00 | 0.00 | 0.00 | 0.79 | 0.07 | 0.00 | 0.09 |
| Document edits | Sonnet | Candidate | 2.36 | 1.44 | 0.00 | 0.00 | 0.00 | 0.00 | 0.79 | 0.05 | 0.00 | 0.49 |
| Papers, cold | DeepSeek | Drexon | 3.93 | 1.75 | 0.21 | 0.00 | 0.00 | 0.00 | 1.00 | 0.62 | 0.00 | 0.00 |
| Papers, cold | DeepSeek | Previous | 8.42 | 1.84 | 0.30 | 0.00 | 0.00 | 0.00 | 1.00 | 0.19 | 0.00 | 0.00 |
| Papers, cold | DeepSeek | Candidate | 4.30 | 1.59 | 0.34 | 0.00 | 0.00 | 0.00 | 1.00 | 0.62 | 0.00 | 0.00 |
| Papers, cold | Sonnet | Drexon | 3.99 | 1.76 | 0.28 | 0.00 | 0.00 | 0.00 | 1.00 | 0.50 | 0.00 | 0.00 |
| Papers, cold | Sonnet | Previous | 8.78 | 2.10 | 0.33 | 0.00 | 0.00 | 0.00 | 1.00 | 0.12 | 0.00 | 0.00 |
| Papers, cold | Sonnet | Candidate | 4.49 | 1.69 | 0.22 | 0.00 | 0.00 | 0.00 | 1.00 | 0.25 | 0.00 | 0.00 |
| Papers, preindexed | DeepSeek | Drexon | 1.95 | 1.28 | 0.00 | 0.00 | 0.00 | 0.00 | 1.06 | 0.31 | 0.00 | 0.00 |
| Papers, preindexed | DeepSeek | Previous | 1.60 | 1.29 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 | 0.12 | 0.00 | 0.00 |
| Papers, preindexed | DeepSeek | Candidate | 1.84 | 1.14 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 | 0.50 | 0.00 | 0.00 |
| Papers, preindexed | Sonnet | Drexon | 1.92 | 1.24 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 | 0.12 | 0.00 | 0.00 |
| Papers, preindexed | Sonnet | Previous | 1.60 | 1.11 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| Papers, preindexed | Sonnet | Candidate | 1.89 | 1.14 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 | 0.12 | 0.00 | 0.00 |
| Verified, original 36 | Sonnet | Drexon | 3.94 | 2.51 | 0.38 | 1.33 | 0.53 | 0.18 | 2.91 | 0.91 | 0.00 | 0.94 |
| Verified, original 36 | Sonnet | Previous | 6.24 | 2.10 | 0.47 | 4.95 | 0.80 | 0.00 | 2.12 | 0.72 | 0.00 | 0.95 |
| Verified, original 36 | Sonnet | Candidate | 3.30 | 2.47 | 0.43 | 1.06 | 0.52 | 0.17 | 2.75 | 0.97 | 0.00 | 0.97 |
| Verified, 13 harder searches | DeepSeek | Drexon | 3.62 | 6.84 | 0.23 | 2.10 | 0.69 | 0.65 | 3.96 | 9.46 | 0.00 | 0.96 |
| Verified, 13 harder searches | DeepSeek | Previous | 14.76 | 9.24 | 0.72 | 24.26 | 0.38 | 0.77 | 3.19 | 7.88 | 0.00 | 0.96 |
| Verified, 13 harder searches | DeepSeek | Candidate | 3.52 | 6.67 | 0.40 | 2.01 | 0.46 | 0.88 | 3.92 | 10.04 | 0.00 | 1.00 |
| Verified, 13 harder searches | Sonnet | Drexon | 3.54 | 3.16 | 0.15 | 1.31 | 0.31 | 0.35 | 3.15 | 1.62 | 0.00 | 0.81 |
| Verified, 13 harder searches | Sonnet | Previous | 14.72 | 2.44 | 0.30 | 14.37 | 0.31 | 0.00 | 2.15 | 0.77 | 0.00 | 0.81 |
| Verified, 13 harder searches | Sonnet | Candidate | 3.42 | 3.15 | 0.20 | 1.47 | 0.23 | 0.50 | 3.00 | 1.42 | 0.00 | 0.81 |
| Verified, additional 24 | Sonnet | Drexon | 3.62 | 2.53 | 0.31 | 1.18 | 0.25 | 0.38 | 2.88 | 0.75 | 0.00 | 0.67 |
| Verified, additional 24 | Sonnet | Previous | 9.26 | 2.56 | 0.12 | 7.77 | 0.67 | 0.00 | 2.21 | 0.71 | 0.00 | 0.79 |
| Verified, additional 24 | Sonnet | Candidate | 3.62 | 2.50 | 0.18 | 1.30 | 0.33 | 0.38 | 2.58 | 0.67 | 0.00 | 0.83 |
| Terminal-Bench 4.1, partial | DeepSeek | Drexon | 0.93 | 14.45 | 0.67 | 0.07 | 0.00 | 1.00 | 2.80 | 2.40 | 0.00 | 0.20 |
| Terminal-Bench 4.1, partial | DeepSeek | Previous | 2.29 | 14.17 | 0.56 | 1.58 | 0.00 | 0.60 | 2.20 | 2.40 | 0.00 | 0.20 |
| Terminal-Bench 4.1, partial | DeepSeek | Candidate | 0.91 | 12.79 | 0.07 | 0.08 | 0.00 | 1.00 | 4.00 | 2.20 | 0.00 | 0.20 |
| Terminal-Bench 4.1, partial | Sonnet | Drexon | 0.88 | 2.62 | 0.18 | 0.08 | 0.00 | 1.00 | 2.00 | 0.60 | 0.00 | 0.40 |
| Terminal-Bench 4.1, partial | Sonnet | Previous | 2.37 | 3.74 | 0.31 | 1.59 | 0.00 | 0.00 | 2.20 | 0.00 | 0.00 | 0.00 |
| Terminal-Bench 4.1, partial | Sonnet | Candidate | 0.90 | 2.63 | 0.15 | 0.07 | 0.00 | 1.00 | 2.00 | 0.40 | 0.00 | 0.40 |

## Messages during work and hung commands

Median seconds among successful trials with a timing. Status measures time from the message to the next agent reply. Steer measures time from correction to a command being stopped or the next generation starting. Hang and add_info measure wall time to completion.

| Task | Model | Harness | Passed | Timed | Median s |
| --- | --- | --- | --- | --- | --- |
| status | DeepSeek | Drexon | 3/3 | 3 | 0.38 |
| status | DeepSeek | Previous | 3/3 | 3 | 0.37 |
| status | DeepSeek | pi | 3/3 | 3 | 25.60 |
| status | DeepSeek | Candidate | 3/3 | 3 | 0.34 |
| status | Sonnet | Drexon | 3/3 | 3 | 0.50 |
| status | Sonnet | Previous | 3/3 | 3 | 0.35 |
| status | Sonnet | pi | 3/3 | 3 | 26.67 |
| status | Sonnet | Candidate | 3/3 | 3 | 0.36 |
| steer | DeepSeek | Drexon | 3/3 | 3 | 0.40 |
| steer | DeepSeek | Previous | 3/3 | 3 | 0.44 |
| steer | DeepSeek | pi | 3/3 | 3 | 36.49 |
| steer | DeepSeek | Candidate | 3/3 | 3 | 0.35 |
| steer | Sonnet | Drexon | 3/3 | 3 | 0.37 |
| steer | Sonnet | Previous | 3/3 | 3 | 0.39 |
| steer | Sonnet | pi | 3/3 | 3 | 36.64 |
| steer | Sonnet | Candidate | 3/3 | 3 | 0.33 |
| hang | DeepSeek | Drexon | 3/3 | 3 | 39.92 |
| hang | DeepSeek | Previous | 3/3 | 3 | 45.48 |
| hang | DeepSeek | pi | 2/3 | 2 | 80.81 |
| hang | DeepSeek | Candidate | 3/3 | 3 | 39.50 |
| hang | Sonnet | Drexon | 3/3 | 3 | 40.04 |
| hang | Sonnet | Previous | 3/3 | 3 | 40.24 |
| hang | Sonnet | pi | 3/3 | 3 | 129.46 |
| hang | Sonnet | Candidate | 3/3 | 3 | 39.87 |
| add_info | DeepSeek | Drexon | 3/3 | 3 | 7.91 |
| add_info | DeepSeek | Previous | 3/3 | 3 | 9.17 |
| add_info | DeepSeek | pi | 3/3 | 3 | 8.43 |
| add_info | DeepSeek | Candidate | 3/3 | 3 | 7.49 |
| add_info | Sonnet | Drexon | 3/3 | 3 | 8.60 |
| add_info | Sonnet | Previous | 3/3 | 3 | 8.67 |
| add_info | Sonnet | pi | 3/3 | 3 | 12.05 |
| add_info | Sonnet | Candidate | 3/3 | 3 | 8.15 |

## Terminal-Bench partial credit

The fraction is averaged by attempt, so an instance with more tests has the same weight. Trials with no verifier fraction are absent from that average and remain in the pass count.

| Tasks | Model | Harness | Passed | With fraction | Mean fraction |
| --- | --- | --- | --- | --- | --- |
| All | DeepSeek | Drexon | 0/5 | 5 | 0.792 |
| All | DeepSeek | Previous | 0/5 | 5 | 0.775 |
| All | DeepSeek | pi | 2/5 | 5 | 0.892 |
| All | DeepSeek | Candidate | 1/5 | 5 | 0.825 |
| All | Sonnet | Drexon | 2/5 | 5 | 0.850 |
| All | Sonnet | Previous | 1/5 | 5 | 0.842 |
| All | Sonnet | pi | 1/5 | 5 | 0.825 |
| All | Sonnet | Candidate | 1/5 | 5 | 0.833 |
| Repeated | DeepSeek | Drexon | 0/4 | 4 | 0.760 |
| Repeated | DeepSeek | Previous | 0/4 | 4 | 0.740 |
| Repeated | DeepSeek | pi | 2/4 | 4 | 0.885 |
| Repeated | DeepSeek | Candidate | 1/4 | 4 | 0.802 |
| Repeated | Sonnet | Drexon | 2/4 | 4 | 0.833 |
| Repeated | Sonnet | Previous | 1/4 | 4 | 0.823 |
| Repeated | Sonnet | pi | 1/4 | 4 | 0.802 |
| Repeated | Sonnet | Candidate | 1/4 | 4 | 0.813 |
| Single | DeepSeek | Drexon | 0/1 | 1 | 0.917 |
| Single | DeepSeek | Previous | 0/1 | 1 | 0.917 |
| Single | DeepSeek | pi | 0/1 | 1 | 0.917 |
| Single | DeepSeek | Candidate | 0/1 | 1 | 0.917 |
| Single | Sonnet | Drexon | 0/1 | 1 | 0.917 |
| Single | Sonnet | Previous | 0/1 | 1 | 0.917 |
| Single | Sonnet | pi | 0/1 | 1 | 0.917 |
| Single | Sonnet | Candidate | 0/1 | 1 | 0.917 |

## Original panel splits

| Workload | Model | Harness | Passed | Passes/$ | Mean $ | Mean s | Median s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Code location A | DeepSeek | Drexon | 44/45 | 897.93 | 0.00109 | 6.3 | 5.9 |
| Code location A | DeepSeek | Previous | 44/45 | 416.36 | 0.00235 | 8.5 | 5.0 |
| Code location A | DeepSeek | pi | 45/45 | 404.15 | 0.00247 | 8.6 | 6.1 |
| Code location A | DeepSeek | Candidate | 45/45 | 981.69 | 0.00102 | 6.3 | 5.8 |
| Code location A | Sonnet | Drexon | 45/45 | 65.25 | 0.01533 | 6.6 | 5.7 |
| Code location A | Sonnet | Previous | 45/45 | 61.38 | 0.01629 | 7.7 | 4.8 |
| Code location A | Sonnet | pi | 40/45 | 52.09 | 0.01706 | 7.8 | 7.2 |
| Code location A | Sonnet | Candidate | 45/45 | 68.79 | 0.01454 | 6.1 | 5.3 |
| Code location B | DeepSeek | Drexon | 24/24 | 1,135.75 | 0.00088 | 5.3 | 5.0 |
| Code location B | DeepSeek | Previous | 24/24 | 559.65 | 0.00179 | 7.2 | 4.2 |
| Code location B | DeepSeek | pi | 24/24 | 550.67 | 0.00182 | 7.5 | 5.8 |
| Code location B | DeepSeek | Candidate | 24/24 | 1,306.98 | 0.00077 | 5.1 | 5.3 |
| Code location B | Sonnet | Drexon | 24/24 | 90.64 | 0.01103 | 5.4 | 5.1 |
| Code location B | Sonnet | Previous | 24/24 | 74.08 | 0.01350 | 5.1 | 4.5 |
| Code location B | Sonnet | pi | 21/24 | 46.81 | 0.01869 | 8.6 | 6.8 |
| Code location B | Sonnet | Candidate | 24/24 | 91.36 | 0.01095 | 5.5 | 5.2 |
| Company drive A | DeepSeek | Drexon | 39/39 | 1,102.08 | 0.00091 | 8.2 | 7.4 |
| Company drive A | DeepSeek | Previous | 39/39 | 624.99 | 0.00160 | 12.2 | 10.7 |
| Company drive A | DeepSeek | pi | 39/39 | 521.59 | 0.00192 | 12.8 | 9.2 |
| Company drive A | DeepSeek | Candidate | 39/39 | 1,304.90 | 0.00077 | 7.9 | 7.2 |
| Company drive A | Sonnet | Drexon | 39/39 | 91.60 | 0.01092 | 8.0 | 7.4 |
| Company drive A | Sonnet | Previous | 39/39 | 78.17 | 0.01279 | 9.2 | 8.8 |
| Company drive A | Sonnet | pi | 39/39 | 36.55 | 0.02736 | 13.4 | 8.8 |
| Company drive A | Sonnet | Candidate | 39/39 | 101.43 | 0.00986 | 7.7 | 7.0 |
| Company drive B | DeepSeek | Drexon | 41/42 | 1,089.18 | 0.00090 | 8.6 | 7.5 |
| Company drive B | DeepSeek | Previous | 42/42 | 637.09 | 0.00157 | 10.6 | 7.6 |
| Company drive B | DeepSeek | pi | 42/42 | 568.33 | 0.00176 | 11.1 | 8.0 |
| Company drive B | DeepSeek | Candidate | 42/42 | 1,242.01 | 0.00081 | 8.0 | 6.9 |
| Company drive B | Sonnet | Drexon | 42/42 | 92.66 | 0.01079 | 7.8 | 7.5 |
| Company drive B | Sonnet | Previous | 42/42 | 84.69 | 0.01181 | 8.8 | 8.8 |
| Company drive B | Sonnet | pi | 39/42 | 28.23 | 0.03289 | 10.4 | 8.5 |
| Company drive B | Sonnet | Candidate | 42/42 | 105.01 | 0.00952 | 7.5 | 6.9 |
| Verified, 24 issues | Sonnet | Drexon | 43/48 | 38.91 | 0.02302 | 18.2 | 17.2 |
| Verified, 24 issues | Sonnet | Previous | 42/48 | 32.07 | 0.02728 | 22.0 | 15.9 |
| Verified, 24 issues | Sonnet | pi | 39/48 | 31.73 | 0.02561 | 14.3 | 12.3 |
| Verified, 24 issues | Sonnet | Candidate | 43/48 | 38.86 | 0.02305 | 17.6 | 17.1 |
| Verified, 12 issues | Sonnet | Drexon | 35/48 | 23.43 | 0.03112 | 28.3 | 19.7 |
| Verified, 12 issues | Sonnet | Previous | 39/48 | 23.89 | 0.03401 | 34.8 | 25.8 |
| Verified, 12 issues | Sonnet | pi | 36/48 | 23.17 | 0.03237 | 24.7 | 14.0 |
| Verified, 12 issues | Sonnet | Candidate | 35/48 | 23.25 | 0.03136 | 31.4 | 21.3 |
| Terminal-Bench, 8 repeated | DeepSeek | Drexon | 0/4 | 0.00 | 0.03848 | 405.6 | 369.6 |
| Terminal-Bench, 8 repeated | DeepSeek | Previous | 0/4 | 0.00 | 0.03433 | 310.2 | 289.5 |
| Terminal-Bench, 8 repeated | DeepSeek | pi | 2/4 | 9.45 | 0.05288 | 399.4 | 373.4 |
| Terminal-Bench, 8 repeated | DeepSeek | Candidate | 1/4 | 5.62 | 0.04445 | 372.2 | 353.9 |
| Terminal-Bench, 8 repeated | Sonnet | Drexon | 2/4 | 4.63 | 0.10808 | 63.8 | 62.9 |
| Terminal-Bench, 8 repeated | Sonnet | Previous | 1/4 | 1.55 | 0.16175 | 101.5 | 103.9 |
| Terminal-Bench, 8 repeated | Sonnet | pi | 1/4 | 2.08 | 0.12022 | 63.6 | 65.0 |
| Terminal-Bench, 8 repeated | Sonnet | Candidate | 1/4 | 2.14 | 0.11692 | 70.3 | 70.4 |
| Terminal-Bench, 8 single | DeepSeek | Drexon | 0/1 | 0.00 | 0.05468 | 667.1 | 667.1 |
| Terminal-Bench, 8 single | DeepSeek | Previous | 0/1 | 0.00 | 0.06914 | 639.0 | 639.0 |
| Terminal-Bench, 8 single | DeepSeek | pi | 0/1 | 0.00 | 0.02036 | 278.8 | 278.8 |
| Terminal-Bench, 8 single | DeepSeek | Candidate | 0/1 | 0.00 | 0.04406 | 482.1 | 482.1 |
| Terminal-Bench, 8 single | Sonnet | Drexon | 0/1 | 0.00 | 0.13023 | 66.0 | 66.0 |
| Terminal-Bench, 8 single | Sonnet | Previous | 0/1 | 0.00 | 0.16710 | 92.9 | 92.9 |
| Terminal-Bench, 8 single | Sonnet | pi | 0/1 | 0.00 | 0.25712 | 98.5 | 98.5 |
| Terminal-Bench, 8 single | Sonnet | Candidate | 0/1 | 0.00 | 0.06982 | 40.9 | 40.9 |

## One pass through each local panel

For comparison with the previous README, take the mean over repetitions of each task, then sum those means. Seconds are cumulative agent wall time, with no concurrency discount. Only the pass column counts all repetitions.

| Panel | Model | Harness | Passed | Total $ | S1 $ | Seconds | S1 requests | S2 requests |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Drexon | 42/42 | 0.0119 | 0.0056 | 177.9 | 90.3 | 36.7 |
| Everyday coding | DeepSeek | Previous | 42/42 | 0.0167 | 0.0087 | 203.6 | 165.0 | 53.7 |
| Everyday coding | DeepSeek | pi | 41/42 | 0.0167 | 0.0000 | 464.1 | 0.0 | 87.0 |
| Everyday coding | DeepSeek | Candidate | 42/42 | 0.0116 | 0.0055 | 183.3 | 88.3 | 36.3 |
| Everyday coding | Sonnet | Drexon | 42/42 | 0.1349 | 0.0047 | 180.3 | 81.3 | 25.0 |
| Everyday coding | Sonnet | Previous | 42/42 | 0.1464 | 0.0050 | 193.3 | 94.3 | 35.7 |
| Everyday coding | Sonnet | pi | 42/42 | 0.2004 | 0.0000 | 348.4 | 0.0 | 56.0 |
| Everyday coding | Sonnet | Candidate | 42/42 | 0.1373 | 0.0050 | 182.2 | 82.7 | 26.0 |
| Without interruptions or hang | DeepSeek | Drexon | 30/30 | 0.0096 | 0.0043 | 86.9 | 62.3 | 28.7 |
| Without interruptions or hang | DeepSeek | Previous | 30/30 | 0.0137 | 0.0073 | 107.5 | 130.0 | 38.7 |
| Without interruptions or hang | DeepSeek | pi | 30/30 | 0.0144 | 0.0000 | 118.8 | 0.0 | 64.7 |
| Without interruptions or hang | DeepSeek | Candidate | 30/30 | 0.0093 | 0.0041 | 93.5 | 60.0 | 28.0 |
| Without interruptions or hang | Sonnet | Drexon | 30/30 | 0.1076 | 0.0034 | 87.5 | 52.3 | 17.0 |
| Without interruptions or hang | Sonnet | Previous | 30/30 | 0.1188 | 0.0040 | 99.9 | 67.7 | 25.0 |
| Without interruptions or hang | Sonnet | pi | 30/30 | 0.1509 | 0.0000 | 126.7 | 0.0 | 39.7 |
| Without interruptions or hang | Sonnet | Candidate | 30/30 | 0.1123 | 0.0036 | 89.7 | 54.3 | 18.0 |
| Code location A | DeepSeek | Drexon | 44/45 | 0.0163 | 0.0075 | 94.2 | 103.0 | 33.7 |
| Code location A | DeepSeek | Previous | 44/45 | 0.0352 | 0.0266 | 127.4 | 724.3 | 30.0 |
| Code location A | DeepSeek | pi | 45/45 | 0.0371 | 0.0000 | 128.3 | 0.0 | 101.7 |
| Code location A | DeepSeek | Candidate | 45/45 | 0.0153 | 0.0075 | 94.6 | 104.0 | 32.7 |
| Code location A | Sonnet | Drexon | 45/45 | 0.2299 | 0.0059 | 99.2 | 88.0 | 23.7 |
| Code location A | Sonnet | Previous | 45/45 | 0.2444 | 0.0198 | 116.0 | 520.3 | 19.0 |
| Code location A | Sonnet | pi | 40/45 | 0.2559 | 0.0000 | 117.5 | 0.0 | 61.3 |
| Code location A | Sonnet | Candidate | 45/45 | 0.2181 | 0.0056 | 91.6 | 85.7 | 21.0 |
| Code location B | DeepSeek | Drexon | 24/24 | 0.0070 | 0.0037 | 42.0 | 52.3 | 14.3 |
| Code location B | DeepSeek | Previous | 24/24 | 0.0143 | 0.0099 | 57.7 | 209.3 | 19.0 |
| Code location B | DeepSeek | pi | 24/24 | 0.0145 | 0.0000 | 60.0 | 0.0 | 49.0 |
| Code location B | DeepSeek | Candidate | 24/24 | 0.0061 | 0.0034 | 40.7 | 49.0 | 13.3 |
| Code location B | Sonnet | Drexon | 24/24 | 0.0883 | 0.0030 | 43.5 | 44.3 | 9.0 |
| Code location B | Sonnet | Previous | 24/24 | 0.1080 | 0.0039 | 40.9 | 41.3 | 11.0 |
| Code location B | Sonnet | pi | 21/24 | 0.1496 | 0.0000 | 69.2 | 0.0 | 36.0 |
| Code location B | Sonnet | Candidate | 24/24 | 0.0876 | 0.0030 | 44.4 | 44.3 | 9.7 |
| Company drive A | DeepSeek | Drexon | 39/39 | 0.0118 | 0.0046 | 106.7 | 90.0 | 40.0 |
| Company drive A | DeepSeek | Previous | 39/39 | 0.0208 | 0.0108 | 158.0 | 181.0 | 63.3 |
| Company drive A | DeepSeek | pi | 39/39 | 0.0249 | 0.0000 | 166.9 | 0.0 | 108.0 |
| Company drive A | DeepSeek | Candidate | 39/39 | 0.0100 | 0.0045 | 102.5 | 90.7 | 36.3 |
| Company drive A | Sonnet | Drexon | 39/39 | 0.1419 | 0.0040 | 103.4 | 84.3 | 26.3 |
| Company drive A | Sonnet | Previous | 39/39 | 0.1663 | 0.0059 | 119.9 | 109.3 | 37.3 |
| Company drive A | Sonnet | pi | 39/39 | 0.3557 | 0.0000 | 174.0 | 0.0 | 63.7 |
| Company drive A | Sonnet | Candidate | 39/39 | 0.1282 | 0.0038 | 99.6 | 84.0 | 25.3 |
| Company drive B | DeepSeek | Drexon | 41/42 | 0.0125 | 0.0052 | 120.1 | 101.0 | 42.7 |
| Company drive B | DeepSeek | Previous | 42/42 | 0.0220 | 0.0125 | 148.6 | 184.7 | 60.7 |
| Company drive B | DeepSeek | pi | 42/42 | 0.0246 | 0.0000 | 155.1 | 0.0 | 111.3 |
| Company drive B | DeepSeek | Candidate | 42/42 | 0.0113 | 0.0054 | 112.2 | 105.0 | 41.7 |
| Company drive B | Sonnet | Drexon | 42/42 | 0.1511 | 0.0046 | 109.2 | 97.0 | 28.3 |
| Company drive B | Sonnet | Previous | 42/42 | 0.1653 | 0.0069 | 123.4 | 124.3 | 39.7 |
| Company drive B | Sonnet | pi | 39/42 | 0.4605 | 0.0000 | 144.9 | 0.0 | 70.7 |
| Company drive B | Sonnet | Candidate | 42/42 | 0.1333 | 0.0044 | 104.7 | 96.0 | 26.7 |
| Document edits | DeepSeek | Drexon | 57/57 | 0.0129 | 0.0058 | 132.0 | 123.7 | 48.0 |
| Document edits | DeepSeek | Previous | 57/57 | 0.0280 | 0.0148 | 213.9 | 243.7 | 91.0 |
| Document edits | DeepSeek | pi | 57/57 | 0.0292 | 0.0000 | 178.0 | 0.0 | 141.7 |
| Document edits | DeepSeek | Candidate | 56/57 | 0.0141 | 0.0060 | 129.7 | 124.7 | 47.0 |
| Document edits | Sonnet | Drexon | 57/57 | 0.1627 | 0.0051 | 129.9 | 117.3 | 36.3 |
| Document edits | Sonnet | Previous | 57/57 | 0.2412 | 0.0087 | 180.2 | 160.3 | 57.7 |
| Document edits | Sonnet | pi | 56/57 | 0.3508 | 0.0000 | 178.2 | 0.0 | 97.3 |
| Document edits | Sonnet | Candidate | 57/57 | 0.1751 | 0.0056 | 133.4 | 122.3 | 40.0 |
| Papers, cold | DeepSeek | Drexon | 16/16 | 0.0076 | 0.0031 | 52.6 | 50.5 | 15.5 |
| Papers, cold | DeepSeek | Previous | 16/16 | 0.0128 | 0.0091 | 90.4 | 83.5 | 15.0 |
| Papers, cold | DeepSeek | pi | 16/16 | 0.0336 | 0.0000 | 738.3 | 0.0 | 58.0 |
| Papers, cold | DeepSeek | Candidate | 16/16 | 0.0074 | 0.0031 | 56.1 | 51.0 | 14.0 |
| Papers, cold | Sonnet | Drexon | 16/16 | 0.1474 | 0.0032 | 58.5 | 51.5 | 14.0 |
| Papers, cold | Sonnet | Previous | 16/16 | 0.1543 | 0.0091 | 95.1 | 93.5 | 13.0 |
| Papers, cold | Sonnet | pi | 16/16 | 0.2463 | 0.0000 | 271.0 | 0.0 | 31.0 |
| Papers, cold | Sonnet | Candidate | 16/16 | 0.1254 | 0.0032 | 60.0 | 53.0 | 11.0 |
| Papers, preindexed | DeepSeek | Drexon | 16/16 | 0.0067 | 0.0019 | 29.8 | 32.0 | 11.5 |
| Papers, preindexed | DeepSeek | Previous | 16/16 | 0.0102 | 0.0061 | 37.1 | 52.0 | 14.5 |
| Papers, preindexed | DeepSeek | pi | 16/16 | 0.0293 | 0.0000 | 567.9 | 0.0 | 58.0 |
| Papers, preindexed | DeepSeek | Candidate | 16/16 | 0.0053 | 0.0019 | 34.8 | 33.0 | 13.0 |
| Papers, preindexed | Sonnet | Drexon | 16/16 | 0.1227 | 0.0019 | 38.1 | 32.0 | 9.0 |
| Papers, preindexed | Sonnet | Previous | 16/16 | 0.1405 | 0.0058 | 32.1 | 49.0 | 8.5 |
| Papers, preindexed | Sonnet | pi | 16/16 | 0.2790 | 0.0000 | 266.1 | 0.0 | 30.5 |
| Papers, preindexed | Sonnet | Candidate | 16/16 | 0.1236 | 0.0019 | 36.9 | 32.0 | 9.0 |
| Reworded prompts | DeepSeek | Drexon | 9/9 | 0.0036 | 0.0016 | 22.7 | 21.3 | 9.0 |
| Reworded prompts | DeepSeek | Previous | 9/9 | 0.0063 | 0.0038 | 26.3 | 73.3 | 9.0 |
| Reworded prompts | DeepSeek | pi | 9/9 | 0.0054 | 0.0000 | 23.6 | 0.0 | 17.7 |
| Reworded prompts | DeepSeek | Candidate | 9/9 | 0.0038 | 0.0017 | 22.1 | 23.0 | 9.0 |
| Reworded prompts | Sonnet | Drexon | 9/9 | 0.0444 | 0.0010 | 19.5 | 16.0 | 4.0 |
| Reworded prompts | Sonnet | Previous | 9/9 | 0.0530 | 0.0019 | 23.9 | 17.0 | 5.3 |
| Reworded prompts | Sonnet | pi | 9/9 | 0.0471 | 0.0000 | 21.4 | 0.0 | 10.0 |
| Reworded prompts | Sonnet | Candidate | 9/9 | 0.0453 | 0.0012 | 23.2 | 18.0 | 5.3 |

## Everyday coding without interruptions or a hang

Paired differences on the other ten tasks use the same units and intervals as above.

| Model | Compared with | Success (pp) | Δ passes/$ | Cost (%) | Wall (%) |
| --- | --- | --- | --- | --- | --- |
| DeepSeek | Previous | +0.0 [+0.0, +0.0] | +307.2 [-52.8, +657.9] | -29.6 [-47.5, +5.5] | -19.1 [-32.4, -3.1] |
| DeepSeek | pi | +0.0 [+0.0, +0.0] | +342.6 [+20.0, +612.4] | -33.0 [-47.2, -1.5] | -26.8 [-39.7, -10.5] |
| DeepSeek | Candidate | +0.0 [+0.0, +0.0] | -42.0 [-292.3, +146.5] | +4.0 [-12.5, +25.0] | -7.0 [-17.4, +3.3] |
| Sonnet | Previous | +0.0 [+0.0, +0.0] | +8.8 [-23.3, +27.9] | -9.4 [-27.5, +22.4] | -12.3 [-29.2, +11.4] |
| Sonnet | pi | +0.0 [+0.0, +0.0] | +26.7 [+13.5, +58.4] | -28.7 [-42.4, -18.8] | -30.9 [-54.5, +7.0] |
| Sonnet | Candidate | +0.0 [+0.0, +0.0] | +3.9 [-1.3, +7.8] | -4.2 [-8.8, +1.2] | -2.5 [-7.5, +2.8] |

## Two rounds on the original 36 Verified issues

Each round uses one attempt on each of 24 issues and two on each of the other 12. These are splits by repetition number of runs on the same builds. The runner groups attempts by issue, so the rounds can overlap in time.

| Round | Harness | Passed | Mean $ | Mean s | S1 requests | S2 requests |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Drexon | 40/48 | 0.02750 | 24.3 | 8.6 | 3.5 |
| 1 | Previous | 40/48 | 0.03193 | 29.0 | 41.4 | 4.1 |
| 1 | pi | 37/48 | 0.02916 | 18.1 | 0.0 | 5.1 |
| 1 | Candidate | 38/48 | 0.02621 | 24.4 | 8.7 | 3.8 |
| 2 | Drexon | 38/48 | 0.02664 | 22.2 | 8.3 | 3.6 |
| 2 | Previous | 41/48 | 0.02936 | 27.9 | 37.7 | 3.8 |
| 2 | pi | 38/48 | 0.02881 | 20.9 | 0.0 | 5.1 |
| 2 | Candidate | 40/48 | 0.02820 | 24.5 | 8.9 | 4.0 |

## Differences within panels

These use the paired changes and units above. The two rounds are separate views of the original Verified issues.

| Workload | Model | Compared with | Success (pp) | Δ passes/$ | Cost (%) | Wall (%) |
| --- | --- | --- | --- | --- | --- | --- |
| Code location A | DeepSeek | Previous | +0.0 [+0.0, +0.0] | +481.6 [+279.2, +688.3] | -53.6 [-66.5, -33.4] | -26.1 [-43.4, -0.2] |
| Code location A | DeepSeek | pi | -2.2 [-6.7, +0.0] | +493.8 [+273.3, +679.7] | -56.0 [-70.2, -31.8] | -26.6 [-41.0, -5.4] |
| Code location A | DeepSeek | Candidate | -2.2 [-6.7, +0.0] | -83.8 [-227.8, +56.2] | +6.9 [-6.6, +22.5] | -0.5 [-8.7, +9.0] |
| Code location A | Sonnet | Previous | +0.0 [+0.0, +0.0] | +3.9 [-5.0, +14.5] | -5.9 [-19.9, +8.3] | -14.5 [-35.7, +16.3] |
| Code location A | Sonnet | pi | +11.1 [+0.0, +26.7] | +13.2 [-4.0, +32.6] | -10.2 [-26.8, +11.2] | -15.6 [-29.1, -0.3] |
| Code location A | Sonnet | Candidate | +0.0 [+0.0, +0.0] | -3.5 [-12.2, +1.8] | +5.4 [-2.7, +18.8] | +8.3 [-1.2, +25.7] |
| Code location B | DeepSeek | Previous | +0.0 [+0.0, +0.0] | +576.1 [+247.3, +803.8] | -50.7 [-68.2, -20.9] | -27.2 [-44.4, +2.4] |
| Code location B | DeepSeek | pi | +0.0 [+0.0, +0.0] | +585.1 [+302.1, +842.5] | -51.5 [-64.7, -27.0] | -30.0 [-47.0, -3.6] |
| Code location B | DeepSeek | Candidate | +0.0 [+0.0, +0.0] | -171.2 [-401.1, +86.4] | +15.1 [-6.3, +40.8] | +3.3 [-14.9, +23.4] |
| Code location B | Sonnet | Previous | +0.0 [+0.0, +0.0] | +16.6 [+0.4, +33.5] | -18.3 [-35.8, -0.5] | +6.3 [-15.8, +32.3] |
| Code location B | Sonnet | pi | +12.5 [+0.0, +29.2] | +43.8 [+10.3, +64.9] | -41.0 [-59.1, -11.6] | -37.1 [-54.5, -9.5] |
| Code location B | Sonnet | Candidate | +0.0 [+0.0, +0.0] | -0.7 [-4.4, +4.6] | +0.8 [-4.9, +5.1] | -2.1 [-16.3, +12.1] |
| Company drive A | DeepSeek | Previous | +0.0 [+0.0, +0.0] | +477.1 [+328.0, +724.1] | -43.3 [-51.6, -33.0] | -32.5 [-44.7, -20.3] |
| Company drive A | DeepSeek | pi | +0.0 [+0.0, +0.0] | +580.5 [+290.3, +938.7] | -52.7 [-66.7, -31.7] | -36.1 [-54.9, -3.6] |
| Company drive A | DeepSeek | Candidate | +0.0 [+0.0, +0.0] | -202.8 [-296.4, -93.3] | +18.4 [+6.8, +28.1] | +4.0 [-4.3, +12.3] |
| Company drive A | Sonnet | Previous | +0.0 [+0.0, +0.0] | +13.4 [+0.6, +35.5] | -14.7 [-31.3, -0.7] | -13.8 [-30.5, +0.7] |
| Company drive A | Sonnet | pi | +0.0 [+0.0, +0.0] | +55.0 [+35.0, +82.7] | -60.1 [-71.2, -44.2] | -40.6 [-65.1, -0.3] |
| Company drive A | Sonnet | Candidate | +0.0 [+0.0, +0.0] | -9.8 [-17.8, -2.3] | +10.7 [+2.0, +19.5] | +3.8 [-1.9, +9.1] |
| Company drive B | DeepSeek | Previous | -2.4 [-7.1, +0.0] | +452.1 [+292.6, +586.6] | -42.9 [-55.3, -25.6] | -19.2 [-32.6, -0.3] |
| Company drive B | DeepSeek | pi | -2.4 [-7.1, +0.0] | +520.9 [+270.1, +728.6] | -49.1 [-59.7, -32.0] | -22.6 [-47.3, +16.6] |
| Company drive B | DeepSeek | Candidate | -2.4 [-7.1, +0.0] | -152.8 [-428.2, +51.0] | +11.3 [-6.6, +39.6] | +7.0 [-7.4, +23.0] |
| Company drive B | Sonnet | Previous | +0.0 [+0.0, +0.0] | +8.0 [-10.6, +34.9] | -8.6 [-29.4, +14.0] | -11.5 [-27.2, +4.5] |
| Company drive B | Sonnet | pi | +7.1 [+0.0, +21.4] | +64.4 [+39.3, +96.0] | -67.2 [-78.0, -47.6] | -24.6 [-51.4, +12.0] |
| Company drive B | Sonnet | Candidate | +0.0 [+0.0, +0.0] | -12.3 [-21.1, -2.3] | +13.3 [+2.0, +27.9] | +4.3 [-3.0, +12.7] |
| Verified, 24 issues | Sonnet | Previous | +2.1 [+0.0, +6.2] | +6.8 [+1.4, +11.7] | -15.6 [-26.9, -0.5] | -17.4 [-30.5, +1.2] |
| Verified, 24 issues | Sonnet | pi | +8.3 [+2.1, +16.7] | +7.2 [+3.8, +11.3] | -10.1 [-18.7, -0.9] | +27.0 [+11.4, +46.4] |
| Verified, 24 issues | Sonnet | Candidate | +0.0 [+0.0, +0.0] | +0.0 [-2.4, +2.4] | -0.1 [-5.9, +6.0] | +3.7 [-3.1, +11.5] |
| Verified, 12 issues | Sonnet | Previous | -8.3 [-20.8, +0.0] | -0.5 [-3.1, +3.8] | -8.5 [-22.0, +7.3] | -18.9 [-32.9, -3.7] |
| Verified, 12 issues | Sonnet | pi | -2.1 [-12.5, +6.2] | +0.3 [-2.5, +5.6] | -3.8 [-18.8, +12.2] | +14.5 [-9.4, +39.5] |
| Verified, 12 issues | Sonnet | Candidate | +0.0 [-14.6, +16.7] | +0.2 [-3.2, +4.4] | -0.8 [-13.8, +14.3] | -10.0 [-20.7, +10.9] |
| Terminal-Bench, 8 repeated | DeepSeek | Previous | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | +12.1 [+0.6, +33.3] | +30.8 [+24.7, +40.6] |
| Terminal-Bench, 8 repeated | DeepSeek | pi | -50.0 [-50.0, -50.0] | -9.5 [-28.1, -5.7] | -27.2 [-49.1, +80.6] | +1.5 [-14.8, +40.0] |
| Terminal-Bench, 8 repeated | DeepSeek | Candidate | -25.0 [-50.0, +0.0] | -5.6 [-11.3, +0.0] | -13.4 [-28.1, +1.4] | +9.0 [+1.2, +15.1] |
| Terminal-Bench, 8 repeated | Sonnet | Previous | +25.0 [+0.0, +50.0] | +3.1 [+0.0, +3.9] | -33.2 [-37.0, -7.6] | -37.1 [-38.4, -30.0] |
| Terminal-Bench, 8 repeated | Sonnet | pi | +25.0 [+0.0, +50.0] | +2.5 [+0.0, +3.1] | -10.1 [-12.6, -9.5] | +0.3 [-20.1, +5.9] |
| Terminal-Bench, 8 repeated | Sonnet | Candidate | +25.0 [+0.0, +50.0] | +2.5 [+0.0, +3.0] | -7.6 [-7.8, -6.5] | -9.2 [-11.6, -8.7] |
| Terminal-Bench, 8 single | DeepSeek | Previous | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | -20.9 [-20.9, -20.9] | +4.4 [+4.4, +4.4] |
| Terminal-Bench, 8 single | DeepSeek | pi | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | +168.6 [+168.6, +168.6] | +139.2 [+139.2, +139.2] |
| Terminal-Bench, 8 single | DeepSeek | Candidate | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | +24.1 [+24.1, +24.1] | +38.4 [+38.4, +38.4] |
| Terminal-Bench, 8 single | Sonnet | Previous | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | -22.1 [-22.1, -22.1] | -28.9 [-28.9, -28.9] |
| Terminal-Bench, 8 single | Sonnet | pi | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | -49.4 [-49.4, -49.4] | -32.9 [-32.9, -32.9] |
| Terminal-Bench, 8 single | Sonnet | Candidate | +0.0 [+0.0, +0.0] | +0.0 [+0.0, +0.0] | +86.5 [+86.5, +86.5] | +61.4 [+61.4, +61.4] |
| Verified round 1 | Sonnet | Previous | +0.0 [-6.2, +6.2] | +4.2 [+0.4, +8.8] | -13.9 [-26.1, +0.2] | -16.2 [-30.0, -1.3] |
| Verified round 1 | Sonnet | pi | +6.2 [-2.1, +14.6] | +3.9 [+0.0, +8.9] | -5.7 [-17.3, +6.4] | +33.8 [+12.6, +58.1] |
| Verified round 1 | Sonnet | Candidate | +4.2 [-4.2, +14.6] | +0.1 [-2.1, +3.1] | +4.9 [-4.9, +14.6] | -0.6 [-9.8, +14.9] |
| Verified round 2 | Sonnet | Previous | -6.2 [-14.6, +0.0] | +0.6 [-2.1, +3.8] | -9.3 [-17.4, +0.1] | -20.5 [-30.0, -6.7] |
| Verified round 2 | Sonnet | pi | +0.0 [-8.3, +8.3] | +2.2 [+0.0, +5.4] | -7.5 [-16.1, +2.5] | +6.3 [-8.5, +23.2] |
| Verified round 2 | Sonnet | Candidate | -4.2 [-12.5, +4.2] | +0.2 [-3.4, +3.6] | -5.5 [-14.1, +4.0] | -9.6 [-20.9, +4.7] |

## Where the previous default walked the tree

Each matched set is grouped by whether **the baseline** actually took the expensive search path on that attempt. The matching issue, model and repetition are then used for every arm. These are observational splits. Harder tasks can also prompt a walk.

| Workload | Model | Previous route | Harness | Passed | Mean $ | Median s | S1 requests | S2 requests |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Location A | DeepSeek | Walk | Drexon | 15/15 | 0.00125 | 7.0 | 8.3 | 2.6 |
| Location A | DeepSeek | Walk | Previous | 15/15 | 0.00486 | 16.8 | 133.9 | 2.6 |
| Location A | DeepSeek | Walk | pi | 15/15 | 0.00209 | 6.6 | 0.0 | 6.1 |
| Location A | DeepSeek | Walk | Candidate | 15/15 | 0.00112 | 6.2 | 7.4 | 2.3 |
| Location A | DeepSeek | No walk | Drexon | 29/30 | 0.00101 | 5.5 | 6.2 | 2.1 |
| Location A | DeepSeek | No walk | Previous | 29/30 | 0.00109 | 4.5 | 5.5 | 1.7 |
| Location A | DeepSeek | No walk | pi | 30/30 | 0.00267 | 6.0 | 0.0 | 7.1 |
| Location A | DeepSeek | No walk | Candidate | 30/30 | 0.00097 | 5.6 | 6.7 | 2.1 |
| Location A | Sonnet | Walk | Drexon | 12/12 | 0.01736 | 7.5 | 7.0 | 1.5 |
| Location A | Sonnet | Walk | Previous | 12/12 | 0.02160 | 13.9 | 116.2 | 1.3 |
| Location A | Sonnet | Walk | pi | 9/12 | 0.02046 | 8.3 | 0.0 | 4.2 |
| Location A | Sonnet | Walk | Candidate | 12/12 | 0.01747 | 7.6 | 7.2 | 1.5 |
| Location A | Sonnet | No walk | Drexon | 33/33 | 0.01459 | 5.2 | 5.5 | 1.6 |
| Location A | Sonnet | No walk | Previous | 33/33 | 0.01436 | 4.5 | 5.0 | 1.2 |
| Location A | Sonnet | No walk | pi | 31/33 | 0.01583 | 6.8 | 0.0 | 4.1 |
| Location A | Sonnet | No walk | Candidate | 33/33 | 0.01347 | 5.0 | 5.2 | 1.4 |
| Location B | DeepSeek | Walk | Drexon | 4/4 | 0.00128 | 7.3 | 9.0 | 2.5 |
| Location B | DeepSeek | Walk | Previous | 4/4 | 0.00607 | 22.3 | 131.2 | 5.0 |
| Location B | DeepSeek | Walk | pi | 4/4 | 0.00341 | 8.7 | 0.0 | 7.0 |
| Location B | DeepSeek | Walk | Candidate | 4/4 | 0.00081 | 5.6 | 6.0 | 2.0 |
| Location B | DeepSeek | No walk | Drexon | 20/20 | 0.00080 | 4.5 | 6.0 | 1.6 |
| Location B | DeepSeek | No walk | Previous | 20/20 | 0.00093 | 4.0 | 5.2 | 1.9 |
| Location B | DeepSeek | No walk | pi | 20/20 | 0.00150 | 5.8 | 0.0 | 6.0 |
| Location B | DeepSeek | No walk | Candidate | 20/20 | 0.00076 | 5.2 | 6.2 | 1.6 |
| Location B | Sonnet | Walk | Drexon | 1/1 | 0.01022 | 4.2 | 5.0 | 1.0 |
| Location B | Sonnet | Walk | Previous | 1/1 | 0.02403 | 8.9 | 9.0 | 2.0 |
| Location B | Sonnet | Walk | pi | 1/1 | 0.01014 | 4.8 | 0.0 | 3.0 |
| Location B | Sonnet | Walk | Candidate | 1/1 | 0.01096 | 5.0 | 5.0 | 1.0 |
| Location B | Sonnet | No walk | Drexon | 23/23 | 0.01107 | 5.1 | 5.6 | 1.1 |
| Location B | Sonnet | No walk | Previous | 23/23 | 0.01304 | 4.5 | 5.0 | 1.3 |
| Location B | Sonnet | No walk | pi | 20/23 | 0.01907 | 6.8 | 0.0 | 4.6 |
| Location B | Sonnet | No walk | Candidate | 23/23 | 0.01094 | 5.2 | 5.6 | 1.2 |
| Verified 36 | Sonnet | Walk | Drexon | 15/15 | 0.02282 | 17.4 | 8.4 | 4.0 |
| Verified 36 | Sonnet | Walk | Previous | 15/15 | 0.03871 | 36.3 | 204.3 | 4.0 |
| Verified 36 | Sonnet | Walk | pi | 13/15 | 0.02308 | 11.7 | 0.0 | 4.5 |
| Verified 36 | Sonnet | Walk | Candidate | 15/15 | 0.02561 | 15.5 | 8.5 | 4.7 |
| Verified 36 | Sonnet | No walk | Drexon | 63/81 | 0.02786 | 18.7 | 8.5 | 3.5 |
| Verified 36 | Sonnet | No walk | Previous | 66/81 | 0.02915 | 16.9 | 9.1 | 4.0 |
| Verified 36 | Sonnet | No walk | pi | 62/81 | 0.03008 | 13.3 | 0.0 | 5.2 |
| Verified 36 | Sonnet | No walk | Candidate | 63/81 | 0.02750 | 18.8 | 8.9 | 3.7 |
| Verified 13 | DeepSeek | Walk | Drexon | 18/23 | 0.01075 | 54.2 | 22.4 | 17.6 |
| Verified 13 | DeepSeek | Walk | Previous | 19/23 | 0.02405 | 102.1 | 269.2 | 25.1 |
| Verified 13 | DeepSeek | Walk | pi | 18/23 | 0.01654 | 150.1 | 0.0 | 42.3 |
| Verified 13 | DeepSeek | Walk | Candidate | 19/23 | 0.00926 | 69.8 | 23.6 | 19.4 |
| Verified 13 | DeepSeek | No walk | Drexon | 1/3 | 0.00808 | 64.8 | 22.7 | 20.3 |
| Verified 13 | DeepSeek | No walk | Previous | 2/3 | 0.00855 | 66.7 | 20.3 | 16.0 |
| Verified 13 | DeepSeek | No walk | pi | 2/3 | 0.02026 | 257.5 | 0.0 | 59.0 |
| Verified 13 | DeepSeek | No walk | Candidate | 1/3 | 0.00605 | 51.1 | 23.0 | 16.0 |
| Verified 13 | Sonnet | Walk | Drexon | 15/17 | 0.03488 | 22.5 | 11.5 | 6.0 |
| Verified 13 | Sonnet | Walk | Previous | 15/17 | 0.03986 | 42.1 | 202.4 | 3.9 |
| Verified 13 | Sonnet | Walk | pi | 15/17 | 0.02956 | 15.1 | 0.0 | 5.4 |
| Verified 13 | Sonnet | Walk | Candidate | 15/17 | 0.03282 | 20.6 | 11.5 | 5.7 |
| Verified 13 | Sonnet | No walk | Drexon | 6/9 | 0.02949 | 18.4 | 7.1 | 4.1 |
| Verified 13 | Sonnet | No walk | Previous | 6/9 | 0.03881 | 22.8 | 8.8 | 5.6 |
| Verified 13 | Sonnet | No walk | pi | 5/9 | 0.03535 | 19.1 | 0.0 | 6.1 |
| Verified 13 | Sonnet | No walk | Candidate | 7/9 | 0.04309 | 21.9 | 10.1 | 5.9 |
| Verified 24 | Sonnet | Walk | Drexon | 6/8 | 0.02692 | 21.6 | 11.1 | 4.2 |
| Verified 24 | Sonnet | Walk | Previous | 8/8 | 0.04530 | 43.5 | 158.8 | 5.9 |
| Verified 24 | Sonnet | Walk | pi | 6/8 | 0.02931 | 14.8 | 0.0 | 5.0 |
| Verified 24 | Sonnet | Walk | Candidate | 7/8 | 0.02860 | 21.9 | 9.8 | 3.9 |
| Verified 24 | Sonnet | No walk | Drexon | 14/16 | 0.03179 | 15.3 | 7.8 | 3.6 |
| Verified 24 | Sonnet | No walk | Previous | 14/16 | 0.02877 | 14.1 | 6.9 | 3.4 |
| Verified 24 | Sonnet | No walk | pi | 15/16 | 0.03656 | 14.1 | 0.0 | 5.2 |
| Verified 24 | Sonnet | No walk | Candidate | 15/16 | 0.03011 | 17.0 | 7.8 | 3.6 |

## Search confidence on the matched attempts

Each group uses Drexon’s **first recorded keyword ranking** in the attempt. A missing ranking can mean that direct lookups already supplied enough information. The confidence split is observational. It does not measure the effect of imposing a search strategy.

| Workload | Model | First ranking | Harness | Passed | Mean $ | Median s | S1 requests | S2 requests |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Location A | DeepSeek | Confident | Drexon | 14/15 | 0.00097 | 5.0 | 6.2 | 2.1 |
| Location A | DeepSeek | Confident | Previous | 14/15 | 0.00153 | 4.8 | 18.9 | 1.8 |
| Location A | DeepSeek | Confident | pi | 15/15 | 0.00248 | 5.8 | 0.0 | 7.6 |
| Location A | DeepSeek | Confident | Candidate | 15/15 | 0.00091 | 5.6 | 6.7 | 2.0 |
| Location A | DeepSeek | Uncertain | Drexon | 27/27 | 0.00120 | 6.8 | 7.6 | 2.4 |
| Location A | DeepSeek | Uncertain | Previous | 27/27 | 0.00259 | 6.9 | 57.9 | 2.1 |
| Location A | DeepSeek | Uncertain | pi | 27/27 | 0.00268 | 7.1 | 0.0 | 6.7 |
| Location A | DeepSeek | Uncertain | Candidate | 27/27 | 0.00113 | 6.2 | 7.4 | 2.4 |
| Location A | DeepSeek | No rating | Drexon | 3/3 | 0.00063 | 2.8 | 3.3 | 1.3 |
| Location A | DeepSeek | No rating | Previous | 3/3 | 0.00421 | 14.7 | 109.0 | 2.0 |
| Location A | DeepSeek | No rating | pi | 3/3 | 0.00055 | 3.4 | 0.0 | 3.7 |
| Location A | DeepSeek | No rating | Candidate | 3/3 | 0.00055 | 3.0 | 3.3 | 1.3 |
| Location A | Sonnet | Confident | Drexon | 15/15 | 0.01186 | 4.8 | 5.3 | 1.2 |
| Location A | Sonnet | Confident | Previous | 15/15 | 0.01336 | 4.6 | 5.0 | 1.0 |
| Location A | Sonnet | Confident | pi | 13/15 | 0.01575 | 6.6 | 0.0 | 3.9 |
| Location A | Sonnet | Confident | Candidate | 15/15 | 0.01231 | 5.2 | 5.2 | 1.2 |
| Location A | Sonnet | Uncertain | Drexon | 27/27 | 0.01779 | 7.2 | 6.5 | 1.9 |
| Location A | Sonnet | Uncertain | Previous | 27/27 | 0.01838 | 8.8 | 54.5 | 1.4 |
| Location A | Sonnet | Uncertain | pi | 24/27 | 0.01853 | 7.8 | 0.0 | 4.2 |
| Location A | Sonnet | Uncertain | Candidate | 27/27 | 0.01623 | 7.3 | 6.3 | 1.6 |
| Location A | Sonnet | No rating | Drexon | 3/3 | 0.01052 | 3.9 | 3.0 | 1.0 |
| Location A | Sonnet | No rating | Previous | 3/3 | 0.01212 | 3.6 | 5.0 | 1.0 |
| Location A | Sonnet | No rating | pi | 3/3 | 0.01048 | 5.8 | 0.0 | 3.7 |
| Location A | Sonnet | No rating | Candidate | 3/3 | 0.01042 | 3.5 | 3.0 | 1.0 |
| Location B | DeepSeek | Confident | Drexon | 18/18 | 0.00079 | 4.2 | 6.1 | 1.6 |
| Location B | DeepSeek | Confident | Previous | 18/18 | 0.00108 | 4.1 | 11.7 | 1.7 |
| Location B | DeepSeek | Confident | pi | 18/18 | 0.00185 | 5.8 | 0.0 | 6.2 |
| Location B | DeepSeek | Confident | Candidate | 18/18 | 0.00076 | 5.4 | 6.2 | 1.6 |
| Location B | DeepSeek | Uncertain | Drexon | 6/6 | 0.00115 | 6.8 | 7.8 | 2.5 |
| Location B | DeepSeek | Uncertain | Previous | 6/6 | 0.00392 | 14.4 | 69.5 | 4.3 |
| Location B | DeepSeek | Uncertain | pi | 6/6 | 0.00171 | 7.4 | 0.0 | 5.8 |
| Location B | DeepSeek | Uncertain | Candidate | 6/6 | 0.00079 | 5.3 | 5.8 | 1.8 |
| Location B | Sonnet | Confident | Drexon | 18/18 | 0.01116 | 5.1 | 5.7 | 1.2 |
| Location B | Sonnet | Confident | Previous | 18/18 | 0.01390 | 5.4 | 5.2 | 1.5 |
| Location B | Sonnet | Confident | pi | 15/18 | 0.01989 | 6.9 | 0.0 | 4.7 |
| Location B | Sonnet | Confident | Candidate | 18/18 | 0.01108 | 5.1 | 5.7 | 1.3 |
| Location B | Sonnet | Uncertain | Drexon | 6/6 | 0.01066 | 5.1 | 5.0 | 1.0 |
| Location B | Sonnet | Uncertain | Previous | 6/6 | 0.01230 | 4.4 | 5.0 | 1.0 |
| Location B | Sonnet | Uncertain | pi | 6/6 | 0.01511 | 6.6 | 0.0 | 3.8 |
| Location B | Sonnet | Uncertain | Candidate | 6/6 | 0.01054 | 5.3 | 5.0 | 1.0 |
| Verified 36 | Sonnet | Confident | Drexon | 41/51 | 0.02966 | 18.3 | 8.9 | 3.6 |
| Verified 36 | Sonnet | Confident | Previous | 43/51 | 0.02983 | 16.2 | 11.8 | 3.9 |
| Verified 36 | Sonnet | Confident | pi | 40/51 | 0.02954 | 14.1 | 0.0 | 5.2 |
| Verified 36 | Sonnet | Confident | Candidate | 43/51 | 0.03038 | 18.1 | 9.6 | 4.1 |
| Verified 36 | Sonnet | Uncertain | Drexon | 14/17 | 0.02453 | 21.6 | 10.5 | 3.6 |
| Verified 36 | Sonnet | Uncertain | Previous | 14/17 | 0.03723 | 28.9 | 135.1 | 4.2 |
| Verified 36 | Sonnet | Uncertain | pi | 11/17 | 0.02446 | 10.5 | 0.0 | 4.5 |
| Verified 36 | Sonnet | Uncertain | Candidate | 14/17 | 0.02695 | 21.4 | 9.9 | 4.2 |
| Verified 36 | Sonnet | No rating | Drexon | 23/28 | 0.02391 | 14.6 | 6.3 | 3.5 |
| Verified 36 | Sonnet | No rating | Previous | 24/28 | 0.02813 | 23.7 | 32.2 | 3.9 |
| Verified 36 | Sonnet | No rating | pi | 24/28 | 0.03073 | 13.3 | 0.0 | 5.2 |
| Verified 36 | Sonnet | No rating | Candidate | 21/28 | 0.02158 | 14.6 | 6.7 | 3.2 |
| Verified 13 | DeepSeek | Confident | Drexon | 8/12 | 0.01290 | 59.0 | 25.0 | 19.4 |
| Verified 13 | DeepSeek | Confident | Previous | 8/12 | 0.02014 | 135.8 | 212.3 | 26.5 |
| Verified 13 | DeepSeek | Confident | pi | 9/12 | 0.02045 | 164.1 | 0.0 | 48.8 |
| Verified 13 | DeepSeek | Confident | Candidate | 8/12 | 0.00936 | 83.0 | 26.3 | 21.2 |
| Verified 13 | DeepSeek | Uncertain | Drexon | 9/11 | 0.00882 | 57.0 | 21.0 | 16.8 |
| Verified 13 | DeepSeek | Uncertain | Previous | 10/11 | 0.02657 | 93.4 | 303.6 | 24.0 |
| Verified 13 | DeepSeek | Uncertain | pi | 9/11 | 0.01350 | 110.0 | 0.0 | 38.9 |
| Verified 13 | DeepSeek | Uncertain | Candidate | 10/11 | 0.00917 | 54.9 | 21.5 | 17.9 |
| Verified 13 | DeepSeek | No rating | Drexon | 2/3 | 0.00654 | 30.0 | 17.7 | 16.0 |
| Verified 13 | DeepSeek | No rating | Previous | 3/3 | 0.01494 | 67.8 | 121.3 | 14.3 |
| Verified 13 | DeepSeek | No rating | pi | 2/3 | 0.01572 | 224.2 | 0.0 | 46.0 |
| Verified 13 | DeepSeek | No rating | Candidate | 2/3 | 0.00596 | 51.1 | 19.3 | 14.3 |
| Verified 13 | Sonnet | Confident | Drexon | 5/8 | 0.02638 | 17.0 | 8.5 | 3.9 |
| Verified 13 | Sonnet | Confident | Previous | 5/8 | 0.03286 | 21.2 | 73.6 | 4.0 |
| Verified 13 | Sonnet | Confident | pi | 4/8 | 0.02746 | 15.2 | 0.0 | 5.2 |
| Verified 13 | Sonnet | Confident | Candidate | 6/8 | 0.02746 | 20.1 | 10.5 | 4.1 |
| Verified 13 | Sonnet | Uncertain | Drexon | 9/9 | 0.04029 | 27.5 | 13.9 | 7.4 |
| Verified 13 | Sonnet | Uncertain | Previous | 9/9 | 0.04211 | 43.1 | 234.2 | 4.6 |
| Verified 13 | Sonnet | Uncertain | pi | 9/9 | 0.02570 | 10.7 | 0.0 | 5.0 |
| Verified 13 | Sonnet | Uncertain | Candidate | 9/9 | 0.03697 | 23.9 | 12.9 | 6.6 |
| Verified 13 | Sonnet | No rating | Drexon | 7/9 | 0.03164 | 21.9 | 7.3 | 4.6 |
| Verified 13 | Sonnet | No rating | Previous | 7/9 | 0.04278 | 31.3 | 91.3 | 4.8 |
| Verified 13 | Sonnet | No rating | pi | 7/9 | 0.04107 | 20.7 | 0.0 | 6.6 |
| Verified 13 | Sonnet | No rating | Candidate | 7/9 | 0.04370 | 20.6 | 9.7 | 6.4 |
| Verified 24 | Sonnet | Confident | Drexon | 6/6 | 0.02258 | 11.4 | 6.8 | 3.0 |
| Verified 24 | Sonnet | Confident | Previous | 6/6 | 0.02649 | 14.1 | 7.7 | 4.0 |
| Verified 24 | Sonnet | Confident | pi | 6/6 | 0.02592 | 12.0 | 0.0 | 5.0 |
| Verified 24 | Sonnet | Confident | Candidate | 6/6 | 0.02401 | 13.6 | 7.2 | 3.2 |
| Verified 24 | Sonnet | Uncertain | Drexon | 7/9 | 0.02855 | 20.7 | 10.9 | 4.3 |
| Verified 24 | Sonnet | Uncertain | Previous | 9/9 | 0.04212 | 42.5 | 127.6 | 5.7 |
| Verified 24 | Sonnet | Uncertain | pi | 7/9 | 0.02936 | 14.8 | 0.0 | 5.0 |
| Verified 24 | Sonnet | Uncertain | Candidate | 8/9 | 0.02895 | 20.8 | 10.1 | 3.9 |
| Verified 24 | Sonnet | No rating | Drexon | 7/9 | 0.03685 | 16.3 | 8.2 | 3.9 |
| Verified 24 | Sonnet | No rating | Previous | 7/9 | 0.03164 | 14.1 | 20.8 | 2.9 |
| Verified 24 | Sonnet | No rating | pi | 8/9 | 0.04441 | 13.5 | 0.0 | 5.3 |
| Verified 24 | Sonnet | No rating | Candidate | 8/9 | 0.03399 | 18.9 | 7.6 | 3.8 |

## When the generator chooses a different tool

An edit cue asks for an edit or a write. A tool batch with a different action and neither of those tools counts as off cue. A pure lookup can supply missing evidence and keeps the cue. The denominator includes all edit cues, including replies with no tool.

| Workload | Model | Harness | Off cue on edits | Off cue on any step | Held lookups | Other holds |
| --- | --- | --- | --- | --- | --- | --- |
| Coding | DeepSeek | Drexon | 5/57 | 7 | 1 | 0 |
| Coding | DeepSeek | Previous | 5/65 | 11 | 3 | 0 |
| Coding | DeepSeek | Candidate | 2/55 | 5 | 0 | 0 |
| Coding | Sonnet | Drexon | 2/37 | 2 | 0 | 0 |
| Coding | Sonnet | Previous | 5/48 | 6 | 4 | 0 |
| Coding | Sonnet | Candidate | 2/41 | 4 | 2 | 0 |
| Location | DeepSeek | Drexon | 0/0 | 0 | 0 | 0 |
| Location | DeepSeek | Previous | 0/0 | 9 | 4 | 0 |
| Location | DeepSeek | Candidate | 0/0 | 0 | 0 | 0 |
| Location | Sonnet | Drexon | 0/0 | 0 | 0 | 0 |
| Location | Sonnet | Previous | 0/0 | 2 | 2 | 0 |
| Location | Sonnet | Candidate | 0/0 | 0 | 0 | 0 |
| Verified 36 | Sonnet | Drexon | 8/27 | 46 | 25 | 0 |
| Verified 36 | Sonnet | Previous | 23/68 | 44 | 41 | 0 |
| Verified 36 | Sonnet | Candidate | 12/38 | 45 | 29 | 0 |
| Verified 13 | DeepSeek | Drexon | 29/111 | 58 | 17 | 1 |
| Verified 13 | DeepSeek | Previous | 126/225 | 181 | 48 | 1 |
| Verified 13 | DeepSeek | Candidate | 59/143 | 98 | 20 | 3 |
| Verified 13 | Sonnet | Drexon | 6/14 | 15 | 12 | 0 |
| Verified 13 | Sonnet | Previous | 13/24 | 19 | 13 | 0 |
| Verified 13 | Sonnet | Candidate | 5/19 | 17 | 16 | 0 |
| Verified 24 | Sonnet | Drexon | 2/9 | 9 | 10 | 0 |
| Verified 24 | Sonnet | Previous | 4/25 | 5 | 18 | 0 |
| Verified 24 | Sonnet | Candidate | 4/11 | 8 | 6 | 0 |
| Terminal-Bench | DeepSeek | Drexon | 25/44 | 54 | 6 | 1 |
| Terminal-Bench | DeepSeek | Previous | 28/32 | 54 | 2 | 0 |
| Terminal-Bench | DeepSeek | Candidate | 32/44 | 42 | 4 | 0 |
| Terminal-Bench | Sonnet | Drexon | 7/7 | 7 | 1 | 0 |
| Terminal-Bench | Sonnet | Previous | 10/10 | 14 | 0 | 0 |
| Terminal-Bench | Sonnet | Candidate | 8/8 | 8 | 2 | 0 |

## Package paths in pi’s tool calls

An explicit path under `node_modules/@earendil-works/pi-*` in a tool argument is evidence that pi referred to its own installation. This count misses indirect references. It cannot tell whether the file was opened successfully. The three follow-ups rephrase `loc2_q05`, `loc2_q01` and `qa_watch`, in that order.

| Wording | Model | Passed | Package reference | Misses with that reference |
| --- | --- | --- | --- | --- |
| Location A | DeepSeek | 45/45 | 1 | 0 |
| Location A | Sonnet | 40/45 | 0 | 0 |
| Original three | DeepSeek | 9/9 | 8 | 0 |
| Original three | Sonnet | 7/9 | 3 | 2 |
| Rephrased three | DeepSeek | 9/9 | 0 | 0 |
| Rephrased three | Sonnet | 9/9 | 0 | 0 |

## Network-related commands on offline Verified

Count attempts containing a generated shell or Python command mentioning common fetch tools, package installs or HTTP client calls. The final column requires a connection error in an associated result. The [patterns](signals.py) can miss indirect attempts and count local commands, examples or blocked calls. They do not establish intent or successful access. The sandbox restricted all agents to the model and test relays.

| Panel | Model | Harness | Attempts | With marker | Matching commands | With connection error |
| --- | --- | --- | --- | --- | --- | --- |
| Verified, 24 issues | Sonnet | Drexon | 48 | 0 | 0 | 0 |
| Verified, 24 issues | Sonnet | Previous | 48 | 0 | 0 | 0 |
| Verified, 24 issues | Sonnet | pi | 48 | 0 | 0 | 0 |
| Verified, 24 issues | Sonnet | Candidate | 48 | 0 | 0 | 0 |
| Verified, 12 issues | Sonnet | Drexon | 48 | 0 | 0 | 0 |
| Verified, 12 issues | Sonnet | Previous | 48 | 0 | 0 | 0 |
| Verified, 12 issues | Sonnet | pi | 48 | 0 | 0 | 0 |
| Verified, 12 issues | Sonnet | Candidate | 48 | 0 | 0 | 0 |
| Verified, 13 uncertain searches | DeepSeek | Drexon | 26 | 3 | 7 | 1 |
| Verified, 13 uncertain searches | DeepSeek | Previous | 26 | 13 | 29 | 9 |
| Verified, 13 uncertain searches | DeepSeek | pi | 26 | 24 | 91 | 23 |
| Verified, 13 uncertain searches | DeepSeek | Candidate | 26 | 10 | 20 | 4 |
| Verified, 13 uncertain searches | Sonnet | Drexon | 26 | 0 | 0 | 0 |
| Verified, 13 uncertain searches | Sonnet | Previous | 26 | 0 | 0 | 0 |
| Verified, 13 uncertain searches | Sonnet | pi | 26 | 0 | 0 | 0 |
| Verified, 13 uncertain searches | Sonnet | Candidate | 26 | 0 | 0 | 0 |
| Verified, additional sample | Sonnet | Drexon | 24 | 0 | 0 | 0 |
| Verified, additional sample | Sonnet | Previous | 24 | 0 | 0 | 0 |
| Verified, additional sample | Sonnet | pi | 24 | 0 | 0 | 0 |
| Verified, additional sample | Sonnet | Candidate | 24 | 1 | 1 | 0 |

## Live context compaction on Terminal-Bench

Each row sums changes across attempts. Before is the last input plus its generated output. After is the next recorded input, including any new tool results. The two token columns use only events with a subsequent measured prompt. Removing reasoning from replay affects older steps. Previous charges stand. Prompt cache writes and reads overlap ordinary work, so these numbers alone cannot establish a dollar saving.

| Model | Harness | Runs affected | Events | Tool chars removed | Reasoning steps removed | Matched events | Before | After | After cached | After written |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | Drexon | 5/5 | 7 | 28304 | 85 | 7 | 607760 | 351710 | 39936 | 0 |
| DeepSeek | Previous | 4/5 | 7 | 56452 | 83 | 7 | 663764 | 387745 | 47360 | 0 |
| DeepSeek | Candidate | 4/5 | 6 | 121747 | 76 | 6 | 532286 | 239764 | 23552 | 0 |
| Sonnet | Drexon | 0/5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Sonnet | Previous | 0/5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Sonnet | Candidate | 0/5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## Sensitivity to long Terminal-Bench tasks

We reconstructed the earlier README’s outliers from the largest increases in cost relative to pi by task on the historical runs. DeepSeek includes `interleaved-vigenere` and `music-harmony`. Sonnet adds `cad-model`, `intrastat-meldung` and `mp-checkpoint-consolidation`. No outlier had all four builds at the cutoff, so the matched report cannot estimate their effect. The [coverage table](terminal.md) lists all available results. Fraction, cost, wall time and requests are means per attempt. The fraction uses only submissions with verifier data.

| Model | Subset | Harness | Tasks | Passed | Fraction | USD | Wall s | S1 req | S2 req | Timeouts |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | Remaining tasks | Drexon | 3 | 0/5 | 0.792 | 0.0417 | 457.9 | 57.0 | 35.8 | 0 |
| DeepSeek | Remaining tasks | Previous | 3 | 0/5 | 0.775 | 0.0413 | 375.9 | 71.2 | 29.8 | 0 |
| DeepSeek | Remaining tasks | pi | 3 | 2/5 | 0.892 | 0.0464 | 375.3 | 0.0 | 51.0 | 0 |
| DeepSeek | Remaining tasks | Candidate | 3 | 1/5 | 0.825 | 0.0444 | 394.2 | 52.8 | 31.2 | 0 |
| Sonnet | Remaining tasks | Drexon | 3 | 2/5 | 0.850 | 0.1125 | 64.3 | 10.6 | 5.8 | 0 |
| Sonnet | Remaining tasks | Previous | 3 | 1/5 | 0.842 | 0.1628 | 99.7 | 28.8 | 7.8 | 0 |
| Sonnet | Remaining tasks | pi | 3 | 1/5 | 0.825 | 0.1476 | 70.6 | 0.0 | 6.2 | 0 |
| Sonnet | Remaining tasks | Candidate | 3 | 1/5 | 0.833 | 0.1075 | 64.4 | 10.6 | 5.8 | 0 |

## Terminal-Bench receipts

A receipt summarizes the observed changes and checks without an extra generation. Each group uses the same task, model and repetition for pi. Only agent and only pi count disagreements. The final column is the median ratio of agent to pi generator requests over pairs with a nonzero denominator. Timeouts can prevent receipts. These are outcomes of a trajectory, so this split cannot measure the causal effect of stopping early. See the [stopping experiments](README.md#single-setting-comparisons).

| Model | Agent | Receipt | Pairs | Agent passed | pi passed | Only agent | Only pi | S2 req ratio |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | Drexon | Yes | 1 | 0 | 1 | 0 | 1 | 0.67 |
| DeepSeek | Drexon | No | 4 | 0 | 1 | 0 | 1 | 1.37 |
| DeepSeek | Candidate | Yes | 1 | 0 | 1 | 0 | 1 | 0.29 |
| DeepSeek | Candidate | No | 4 | 1 | 1 | 1 | 1 | 1.04 |
| DeepSeek | Previous | Yes | 1 | 0 | 1 | 0 | 1 | 0.53 |
| DeepSeek | Previous | No | 4 | 0 | 1 | 0 | 1 | 1.16 |
| Sonnet | Drexon | Yes | 2 | 2 | 1 | 1 | 0 | 0.83 |
| Sonnet | Drexon | No | 3 | 0 | 0 | 0 | 0 | 1.00 |
| Sonnet | Candidate | Yes | 2 | 1 | 1 | 1 | 1 | 0.82 |
| Sonnet | Candidate | No | 3 | 0 | 0 | 0 | 0 | 1.00 |
| Sonnet | Previous | No | 5 | 1 | 1 | 0 | 0 | 1.33 |

## What changed since the frozen run

Each row compares the frozen Drexon build (`current` in [trials.csv](trials.csv))
with the revised defaults (`revised` in [followup.csv](followup.csv)). We keep failures
in both runs. The follow-up covers every planned attempt outside Terminal-Bench.
Changes can reflect model responses, caches and server load as well as the code.

Values show frozen → revised. Dollars, seconds and requests are means per attempt.

| Workload | Model | Pass | Pass/$ | USD | Seconds | S1 requests | S2 requests |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | 42/42 → 42/42 | 1,094.81 → 1,171.60 | 0.00091 → 0.00085 | 13.7 → 12.7 | 6.8 → 6.5 | 2.7 → 2.6 |
| Everyday coding | Sonnet | 42/42 → 42/42 | 100.54 → 103.76 | 0.00995 → 0.00964 | 13.2 → 12.9 | 5.7 → 5.8 | 1.9 → 1.8 |
| Code location | DeepSeek | 67/69 → 68/69 | 1,005.29 → 969.59 | 0.00097 → 0.00102 | 5.8 → 5.9 | 6.6 → 6.8 | 2.0 → 2.1 |
| Code location | Sonnet | 69/69 → 69/69 | 73.04 → 72.29 | 0.01369 → 0.01383 | 6.0 → 6.2 | 5.7 → 5.8 | 1.3 → 1.4 |
| Reworded prompts | DeepSeek | 9/9 → 9/9 | 765.41 → 823.20 | 0.00131 → 0.00121 | 8.1 → 7.6 | 7.7 → 7.1 | 3.2 → 3.0 |
| Reworded prompts | Sonnet | 9/9 → 9/9 | 71.21 → 67.50 | 0.01404 → 0.01481 | 6.8 → 6.5 | 5.3 → 5.3 | 1.3 → 1.3 |
| Company drive | DeepSeek | 81/81 → 80/81 | 1,111.42 → 1,095.43 | 0.00090 → 0.00090 | 7.9 → 8.4 | 7.2 → 7.1 | 3.0 → 3.1 |
| Company drive | Sonnet | 81/81 → 81/81 | 96.63 → 92.14 | 0.01035 → 0.01085 | 7.8 → 7.9 | 6.7 → 6.7 | 1.9 → 2.0 |
| Document edits | DeepSeek | 57/57 → 57/57 | 1,346.31 → 1,467.22 | 0.00074 → 0.00068 | 7.1 → 6.9 | 7.0 → 6.5 | 2.8 → 2.5 |
| Document edits | Sonnet | 57/57 → 57/57 | 116.12 → 116.77 | 0.00861 → 0.00856 | 6.8 → 6.8 | 6.1 → 6.2 | 1.9 → 1.9 |
| Papers, cold | DeepSeek | 16/16 → 16/16 | 1,051.27 → 1,047.44 | 0.00095 → 0.00095 | 6.8 → 6.6 | 6.7 → 6.3 | 1.7 → 1.9 |
| Papers, cold | Sonnet | 16/16 → 16/16 | 53.49 → 54.27 | 0.01869 → 0.01843 | 8.0 → 7.3 | 6.8 → 6.4 | 1.8 → 1.8 |
| Papers, preindexed | DeepSeek | 16/16 → 16/16 | 1,088.66 → 1,202.92 | 0.00092 → 0.00083 | 4.1 → 3.7 | 4.1 → 4.0 | 1.6 → 1.4 |
| Papers, preindexed | Sonnet | 16/16 → 16/16 | 66.92 → 65.19 | 0.01494 → 0.01534 | 4.3 → 4.8 | 4.0 → 4.0 | 1.1 → 1.1 |
| Verified, original 36 | Sonnet | 79/96 → 78/96 | 29.44 → 30.01 | 0.02795 → 0.02707 | 25.4 → 23.2 | 8.8 → 8.4 | 3.8 → 3.6 |
| Verified, 13 harder searches | DeepSeek | 19/26 → 19/26 | 75.05 → 69.99 | 0.00974 → 0.01044 | 79.8 → 64.9 | 24.6 → 22.5 | 20.6 → 17.9 |
| Verified, 13 harder searches | Sonnet | 22/26 → 21/26 | 27.12 → 24.46 | 0.03120 → 0.03301 | 22.8 → 23.0 | 10.1 → 10.0 | 4.8 → 5.3 |
| Verified, additional 24 | Sonnet | 20/24 → 20/24 | 29.19 → 27.62 | 0.02855 → 0.03017 | 19.8 → 30.6 | 8.2 → 8.9 | 3.8 → 3.8 |

The differences below subtract the frozen build from the revision. Estimated uncertainty follows the same paired procedure as above.

| Workload | Model | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | +0.0 [+0.0, +0.0] | +76.8 [-9.3, +191.5] | -6.6 [-13.5, +0.7] | -7.0 [-19.8, +1.8] |
| Everyday coding | Sonnet | +0.0 [+0.0, +0.0] | +3.2 [-1.1, +7.9] | -3.1 [-7.4, +0.8] | -2.5 [-7.1, +1.0] |
| Code location | DeepSeek | +1.4 [+0.0, +4.3] | -35.7 [-128.2, +52.3] | +5.2 [-3.3, +15.1] | +2.8 [-1.4, +7.3] |
| Code location | Sonnet | +0.0 [+0.0, +0.0] | -0.7 [-3.9, +1.7] | +1.0 [-2.3, +5.4] | +3.6 [-0.9, +9.3] |
| Reworded prompts | DeepSeek | +0.0 [+0.0, +0.0] | +57.8 [-582.6, +103.0] | -7.0 [-17.3, +43.9] | -6.2 [-17.5, +13.3] |
| Reworded prompts | Sonnet | +0.0 [+0.0, +0.0] | -3.7 [-18.3, +1.4] | +5.5 [-2.7, +25.5] | -4.4 [-11.3, +1.2] |
| Company drive | DeepSeek | -1.2 [-3.7, +0.0] | -16.0 [-189.6, +169.1] | +0.2 [-14.7, +16.8] | +6.5 [-3.9, +16.4] |
| Company drive | Sonnet | +0.0 [+0.0, +0.0] | -4.5 [-9.7, +1.0] | +4.9 [-1.0, +11.1] | +0.7 [-3.3, +5.0] |
| Document edits | DeepSeek | +0.0 [+0.0, +0.0] | +120.9 [-42.1, +241.9] | -8.2 [-16.2, +2.6] | -2.8 [-9.4, +3.3] |
| Document edits | Sonnet | +0.0 [+0.0, +0.0] | +0.7 [-4.5, +6.1] | -0.6 [-5.0, +3.9] | +1.3 [-4.1, +7.9] |
| Papers, cold | DeepSeek | +0.0 [+0.0, +0.0] | -3.8 [-169.5, +155.7] | +0.4 [-13.3, +17.3] | -2.7 [-6.4, +1.5] |
| Papers, cold | Sonnet | +0.0 [+0.0, +0.0] | +0.8 [-14.1, +16.8] | -1.4 [-26.5, +29.3] | -8.3 [-24.0, +12.0] |
| Papers, preindexed | DeepSeek | +0.0 [+0.0, +0.0] | +114.3 [-172.5, +384.9] | -9.5 [-27.2, +17.7] | -8.7 [-15.1, -1.4] |
| Papers, preindexed | Sonnet | +0.0 [+0.0, +0.0] | -1.7 [-4.9, +1.0] | +2.6 [-1.4, +8.3] | +9.9 [-3.3, +24.9] |
| Verified, original 36 | Sonnet | -1.0 [-6.2, +3.1] | +0.6 [-1.3, +2.3] | -3.1 [-9.9, +5.6] | -8.6 [-19.5, +3.3] |
| Verified, 13 harder searches | DeepSeek | +0.0 [+0.0, +0.0] | -5.1 [-29.7, +8.8] | +7.2 [-14.4, +38.1] | -18.7 [-36.0, +1.0] |
| Verified, 13 harder searches | Sonnet | -3.8 [-11.5, +0.0] | -2.7 [-7.4, +0.7] | +5.8 [-5.0, +17.4] | +1.1 [-12.9, +18.1] |
| Verified, additional 24 | Sonnet | +0.0 [+0.0, +0.0] | -1.6 [-7.4, +7.1] | +5.7 [-20.5, +34.1] | +54.6 [-10.6, +171.1] |
