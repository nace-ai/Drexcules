# Drexon and pi by task

The [README](../README.md#results) compares 752 attempts per agent. Each pair shares
a task, generator, initial effort and repetition number. The models can sample different outputs.
Most attempts ran at different times. [Starting agents together](synchronized.md) checks how
sensitive the local results are to timing. [Method and prices](README.md#measurement).

## Where did the pass counts differ?

The first three counts give the number of distinct tasks on which Drexon passed more often,
equally often or less often than pi. A tie can include failures. The last two columns add up
the extra passes on each side. Subtract the last column from the preceding one to recover
the difference in the README. A task with four attempts can contribute up to four extra passes.

| Workload | Model | More | Same | Fewer | Extra passes for Drexon | Extra passes for pi |
| --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | 1 | 13 | 0 | 1 | 0 |
| Everyday coding | Sonnet | 0 | 14 | 0 | 0 | 0 |
| Code location | DeepSeek | 0 | 22 | 1 | 0 | 1 |
| Code location | Sonnet | 4 | 19 | 0 | 8 | 0 |
| Reworded prompts | DeepSeek | 0 | 3 | 0 | 0 | 0 |
| Reworded prompts | Sonnet | 0 | 3 | 0 | 0 | 0 |
| Company drive | DeepSeek | 0 | 26 | 1 | 0 | 1 |
| Company drive | Sonnet | 1 | 26 | 0 | 3 | 0 |
| Document edits | DeepSeek | 0 | 19 | 0 | 0 | 0 |
| Document edits | Sonnet | 1 | 18 | 0 | 1 | 0 |
| Papers, cold | DeepSeek | 0 | 8 | 0 | 0 | 0 |
| Papers, cold | Sonnet | 0 | 8 | 0 | 0 | 0 |
| Papers, preindexed | DeepSeek | 0 | 8 | 0 | 0 | 0 |
| Papers, preindexed | Sonnet | 0 | 8 | 0 | 0 | 0 |
| Verified, original 36 | Sonnet | 5 | 30 | 1 | 5 | 2 |
| Verified, 13 harder searches | DeepSeek | 1 | 10 | 2 | 1 | 2 |
| Verified, 13 harder searches | Sonnet | 1 | 12 | 0 | 1 | 0 |
| Verified, additional 24 | Sonnet | 0 | 23 | 1 | 0 | 1 |

## Paired differences

Pass rate and passes per dollar use Drexon minus pi. Cost and time show percentage changes
relative to pi. Negative cost or time means less expenditure or waiting with Drexon.
Brackets show 95% intervals from 5,000 paired bootstrap draws over tasks, keeping repetitions
together and sampling separately within each panel. A row of all passes gives a zero-width
interval for the pass difference. This cannot establish equal performance on future tasks.
The original 36 Verified issues have two or four attempts each. The additional 24 have one.

| Workload | Model | Pass (points) | Passes/USD | Cost (%) | Time (%) |
| --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | +2.4 [+0.0, +7.1] | +354.0 [+26.3, +572.1] | -28.5 [-42.5, -0.0] | -61.7 [-76.7, -14.7] |
| Everyday coding | Sonnet | +0.0 [+0.0, +0.0] | +33.9 [+19.0, +64.5] | -32.7 [-44.4, -23.4] | -48.3 [-63.0, -13.4] |
| Code location | DeepSeek | -1.4 [-4.3, +0.0] | +524.2 [+352.8, +678.1] | -54.7 [-66.5, -36.7] | -27.7 [-39.3, -11.7] |
| Code location | Sonnet | +11.6 [+1.4, +23.2] | +22.1 [+5.8, +38.7] | -21.5 [-36.0, -3.6] | -23.6 [-36.2, -9.2] |
| Reworded prompts | DeepSeek | +0.0 [+0.0, +0.0] | +267.4 [+27.1, +508.1] | -32.5 [-53.9, -4.9] | -3.8 [-24.7, +25.1] |
| Reworded prompts | Sonnet | +0.0 [+0.0, +0.0] | +3.8 [-11.6, +9.9] | -5.6 [-19.6, +16.2] | -9.3 [-23.5, -0.8] |
| Company drive | DeepSeek | -1.2 [-3.7, +0.0] | +550.6 [+359.3, +748.5] | -50.9 [-60.5, -37.9] | -29.6 [-45.8, -5.8] |
| Company drive | Sonnet | +3.7 [+0.0, +11.1] | +60.3 [+43.7, +80.7] | -64.1 [-72.5, -51.9] | -33.3 [-53.5, -4.1] |
| Document edits | DeepSeek | +0.0 [+0.0, +0.0] | +816.0 [+572.3, +1186.5] | -55.6 [-63.9, -46.5] | -25.8 [-41.8, -7.6] |
| Document edits | Sonnet | +1.8 [+0.0, +5.3] | +63.6 [+38.0, +104.4] | -53.6 [-65.4, -40.2] | -27.1 [-42.8, -9.7] |
| Papers, cold | DeepSeek | +0.0 [+0.0, +0.0] | +809.5 [+624.6, +1089.1] | -77.3 [-82.1, -71.4] | -92.9 [-95.7, -85.4] |
| Papers, cold | Sonnet | +0.0 [+0.0, +0.0] | +21.8 [-4.6, +37.8] | -40.2 [-63.4, +8.9] | -78.4 [-81.8, -74.6] |
| Papers, preindexed | DeepSeek | +0.0 [+0.0, +0.0] | +929.6 [+701.5, +1203.6] | -77.3 [-81.8, -72.4] | -94.8 [-97.0, -89.9] |
| Papers, preindexed | Sonnet | +0.0 [+0.0, +0.0] | +36.5 [+10.0, +51.1] | -56.0 [-73.5, -16.1] | -85.7 [-89.4, -80.6] |
| Verified, original 36 | Sonnet | +3.1 [-3.1, +8.3] | +3.1 [+0.4, +6.8] | -6.6 [-15.8, +3.4] | +19.1 [+2.7, +36.1] |
| Verified, 13 harder searches | DeepSeek | -3.8 [-15.4, +7.7] | +24.7 [-0.3, +56.2] | -38.5 [-59.2, -9.3] | -62.5 [-72.0, -49.8] |
| Verified, 13 harder searches | Sonnet | +3.8 [+0.0, +11.5] | +0.1 [-7.8, +5.9] | +4.6 [-16.1, +34.9] | +2.6 [-31.0, +69.5] |
| Verified, additional 24 | Sonnet | -4.2 [-12.5, +0.0] | +2.0 [-1.3, +6.3] | -11.6 [-20.6, +2.2] | +82.2 [+14.2, +221.7] |

## How much did the attempts cost?

Dollar totals include unsuccessful attempts. Drexon uses both models. pi uses the generator.
For each agent we also sum wall time across all attempts, including overlapping ones.
The elapsed time of the whole evaluation varies with concurrency.

| Workload | Model | S1 USD | S2 USD | Drexon USD | pi USD | Seconds (Drexon / pi) |
| --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | 0.01692 | 0.01893 | 0.03585 | 0.05014 | 533.7 / 1,392.4 |
| Everyday coding | Sonnet | 0.01423 | 0.39057 | 0.40479 | 0.60124 | 540.8 / 1,045.1 |
| Code location | DeepSeek | 0.03338 | 0.03676 | 0.07013 | 0.15493 | 408.5 / 565.0 |
| Code location | Sonnet | 0.02662 | 0.92785 | 0.95447 | 1.21649 | 427.9 / 560.1 |
| Reworded prompts | DeepSeek | 0.00468 | 0.00626 | 0.01093 | 0.01619 | 68.1 / 70.8 |
| Reworded prompts | Sonnet | 0.00299 | 0.13034 | 0.13333 | 0.14131 | 58.4 / 64.3 |
| Company drive | DeepSeek | 0.02955 | 0.04348 | 0.07303 | 0.14867 | 680.3 / 966.0 |
| Company drive | Sonnet | 0.02575 | 0.85330 | 0.87905 | 2.44852 | 637.9 / 956.8 |
| Document edits | DeepSeek | 0.01750 | 0.02135 | 0.03885 | 0.08753 | 395.9 / 533.9 |
| Document edits | Sonnet | 0.01544 | 0.47269 | 0.48812 | 1.05228 | 389.7 / 534.5 |
| Papers, cold | DeepSeek | 0.00621 | 0.00906 | 0.01528 | 0.06725 | 105.3 / 1,476.5 |
| Papers, cold | Sonnet | 0.00634 | 0.28848 | 0.29482 | 0.49270 | 117.0 / 542.1 |
| Papers, preindexed | DeepSeek | 0.00377 | 0.00953 | 0.01330 | 0.05854 | 59.6 / 1,135.9 |
| Papers, preindexed | Sonnet | 0.00373 | 0.24169 | 0.24542 | 0.55796 | 76.1 / 532.1 |
| Verified, original 36 | Sonnet | 0.08526 | 2.51373 | 2.59899 | 2.78282 | 2,230.7 / 1,873.0 |
| Verified, 13 harder searches | DeepSeek | 0.06934 | 0.20211 | 0.27145 | 0.44111 | 1,686.7 / 4,494.8 |
| Verified, 13 harder searches | Sonnet | 0.02815 | 0.83024 | 0.85839 | 0.82059 | 599.3 / 583.8 |
| Verified, additional 24 | Sonnet | 0.02215 | 0.70188 | 0.72403 | 0.81938 | 735.3 / 403.7 |

## How consistent were repeated attempts?

All, Some and None count tasks by how many of their attempts passed. Only repeated panels
appear here. Each task contributes its own pass rate, mean cost and mean time with equal
weight. Passes per dollar divides the average pass rate by the average cost. The README counts
every attempt equally, which gives twice the weight to the 12 original Verified issues with
four attempts as to the 24 with two. This table gives each of the 36 issues the same weight.

| Workload | Model | Agent | All | Some | None | Pass rate | Passes/USD | Mean USD | Mean s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Drexon | 14 | 0 | 0 | 100.0% | 1,171.60 | 0.00085 | 12.7 |
| Everyday coding | DeepSeek | pi | 13 | 1 | 0 | 97.6% | 817.64 | 0.00119 | 33.2 |
| Everyday coding | Sonnet | Drexon | 14 | 0 | 0 | 100.0% | 103.76 | 0.00964 | 12.9 |
| Everyday coding | Sonnet | pi | 14 | 0 | 0 | 100.0% | 69.86 | 0.01432 | 24.9 |
| Code location | DeepSeek | Drexon | 22 | 1 | 0 | 98.6% | 969.59 | 0.00102 | 5.9 |
| Code location | DeepSeek | pi | 23 | 0 | 0 | 100.0% | 445.37 | 0.00225 | 8.2 |
| Code location | Sonnet | Drexon | 23 | 0 | 0 | 100.0% | 72.29 | 0.01383 | 6.2 |
| Code location | Sonnet | pi | 19 | 3 | 1 | 88.4% | 50.14 | 0.01763 | 8.1 |
| Reworded prompts | DeepSeek | Drexon | 3 | 0 | 0 | 100.0% | 823.20 | 0.00121 | 7.6 |
| Reworded prompts | DeepSeek | pi | 3 | 0 | 0 | 100.0% | 555.84 | 0.00180 | 7.9 |
| Reworded prompts | Sonnet | Drexon | 3 | 0 | 0 | 100.0% | 67.50 | 0.01481 | 6.5 |
| Reworded prompts | Sonnet | pi | 3 | 0 | 0 | 100.0% | 63.69 | 0.01570 | 7.1 |
| Company drive | DeepSeek | Drexon | 26 | 1 | 0 | 98.8% | 1,095.43 | 0.00090 | 8.4 |
| Company drive | DeepSeek | pi | 27 | 0 | 0 | 100.0% | 544.82 | 0.00184 | 11.9 |
| Company drive | Sonnet | Drexon | 27 | 0 | 0 | 100.0% | 92.14 | 0.01085 | 7.9 |
| Company drive | Sonnet | pi | 26 | 0 | 1 | 96.3% | 31.86 | 0.03023 | 11.8 |
| Document edits | DeepSeek | Drexon | 19 | 0 | 0 | 100.0% | 1,467.22 | 0.00068 | 6.9 |
| Document edits | DeepSeek | pi | 19 | 0 | 0 | 100.0% | 651.24 | 0.00154 | 9.4 |
| Document edits | Sonnet | Drexon | 19 | 0 | 0 | 100.0% | 116.77 | 0.00856 | 6.8 |
| Document edits | Sonnet | pi | 18 | 1 | 0 | 98.2% | 53.22 | 0.01846 | 9.4 |
| Papers, cold | DeepSeek | Drexon | 8 | 0 | 0 | 100.0% | 1,047.44 | 0.00095 | 6.6 |
| Papers, cold | DeepSeek | pi | 8 | 0 | 0 | 100.0% | 237.90 | 0.00420 | 92.3 |
| Papers, cold | Sonnet | Drexon | 8 | 0 | 0 | 100.0% | 54.27 | 0.01843 | 7.3 |
| Papers, cold | Sonnet | pi | 8 | 0 | 0 | 100.0% | 32.47 | 0.03079 | 33.9 |
| Papers, preindexed | DeepSeek | Drexon | 8 | 0 | 0 | 100.0% | 1,202.92 | 0.00083 | 3.7 |
| Papers, preindexed | DeepSeek | pi | 8 | 0 | 0 | 100.0% | 273.32 | 0.00366 | 71.0 |
| Papers, preindexed | Sonnet | Drexon | 8 | 0 | 0 | 100.0% | 65.19 | 0.01534 | 4.8 |
| Papers, preindexed | Sonnet | pi | 8 | 0 | 0 | 100.0% | 28.68 | 0.03487 | 33.3 |
| Verified, original 36 | Sonnet | Drexon | 29 | 3 | 4 | 84.0% | 32.67 | 0.02572 | 21.6 |
| Verified, original 36 | Sonnet | pi | 26 | 5 | 5 | 79.2% | 28.41 | 0.02786 | 17.8 |
| Verified, 13 harder searches | DeepSeek | Drexon | 9 | 1 | 3 | 73.1% | 69.99 | 0.01044 | 64.9 |
| Verified, 13 harder searches | DeepSeek | pi | 8 | 4 | 1 | 76.9% | 45.34 | 0.01697 | 172.9 |
| Verified, 13 harder searches | Sonnet | Drexon | 10 | 1 | 2 | 80.8% | 24.46 | 0.03301 | 23.0 |
| Verified, 13 harder searches | Sonnet | pi | 10 | 0 | 3 | 76.9% | 24.37 | 0.03156 | 22.5 |

## How long did the slowest attempts take?

These times include failures and timeouts. P90 is the shortest time covering at least 90% of
the observed attempts, rounded for display. On small samples this may be the maximum.
Failed USD sums spending on all unsuccessful attempts, already included in the cost totals.

| Workload | Model | Agent | Attempts | Median s | P90 s | Max s | Timeouts | Failed USD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Drexon | 42 | 7.8 | 33.5 | 40.0 | 0 | 0.00000 |
| Everyday coding | DeepSeek | pi | 42 | 10.2 | 46.6 | 600.0 | 1 | 0.00034 |
| Everyday coding | Sonnet | Drexon | 42 | 8.8 | 33.7 | 40.2 | 0 | 0.00000 |
| Everyday coding | Sonnet | pi | 42 | 11.2 | 47.6 | 130.4 | 0 | 0.00000 |
| Code location | DeepSeek | Drexon | 69 | 5.7 | 8.6 | 12.6 | 0 | 0.00112 |
| Code location | DeepSeek | pi | 69 | 6.0 | 17.4 | 25.5 | 0 | 0.00000 |
| Code location | Sonnet | Drexon | 69 | 5.2 | 9.4 | 15.7 | 0 | 0.00000 |
| Code location | Sonnet | pi | 69 | 6.9 | 12.6 | 25.9 | 0 | 0.21189 |
| Reworded prompts | DeepSeek | Drexon | 9 | 7.1 | 15.4 | 15.4 | 0 | 0.00000 |
| Reworded prompts | DeepSeek | pi | 9 | 7.9 | 10.9 | 10.9 | 0 | 0.00000 |
| Reworded prompts | Sonnet | Drexon | 9 | 4.9 | 10.4 | 10.4 | 0 | 0.00000 |
| Reworded prompts | Sonnet | pi | 9 | 6.3 | 11.5 | 11.5 | 0 | 0.00000 |
| Company drive | DeepSeek | Drexon | 81 | 7.5 | 13.0 | 22.4 | 0 | 0.00103 |
| Company drive | DeepSeek | pi | 81 | 8.2 | 22.2 | 52.5 | 0 | 0.00000 |
| Company drive | Sonnet | Drexon | 81 | 7.4 | 11.4 | 16.5 | 0 | 0.00000 |
| Company drive | Sonnet | pi | 81 | 8.7 | 13.6 | 87.2 | 0 | 0.28130 |
| Document edits | DeepSeek | Drexon | 57 | 5.5 | 14.7 | 18.3 | 0 | 0.00000 |
| Document edits | DeepSeek | pi | 57 | 9.4 | 14.6 | 22.4 | 0 | 0.00000 |
| Document edits | Sonnet | Drexon | 57 | 5.2 | 13.9 | 17.3 | 0 | 0.00000 |
| Document edits | Sonnet | pi | 57 | 9.6 | 13.1 | 21.2 | 0 | 0.02647 |
| Papers, cold | DeepSeek | Drexon | 16 | 6.9 | 9.3 | 9.4 | 0 | 0.00000 |
| Papers, cold | DeepSeek | pi | 16 | 40.2 | 218.3 | 309.1 | 0 | 0.00000 |
| Papers, cold | Sonnet | Drexon | 16 | 7.4 | 9.5 | 12.4 | 0 | 0.00000 |
| Papers, cold | Sonnet | pi | 16 | 29.2 | 58.4 | 61.1 | 0 | 0.00000 |
| Papers, preindexed | DeepSeek | Drexon | 16 | 3.8 | 4.6 | 4.8 | 0 | 0.00000 |
| Papers, preindexed | DeepSeek | pi | 16 | 38.9 | 160.5 | 301.6 | 0 | 0.00000 |
| Papers, preindexed | Sonnet | Drexon | 16 | 4.3 | 6.6 | 8.7 | 0 | 0.00000 |
| Papers, preindexed | Sonnet | pi | 16 | 29.3 | 60.8 | 61.0 | 0 | 0.00000 |
| Verified, original 36 | Sonnet | Drexon | 96 | 18.3 | 34.6 | 132.5 | 0 | 0.57749 |
| Verified, original 36 | Sonnet | pi | 96 | 13.2 | 39.2 | 99.5 | 0 | 0.62216 |
| Verified, 13 harder searches | DeepSeek | Drexon | 26 | 55.6 | 109.6 | 167.6 | 0 | 0.08116 |
| Verified, 13 harder searches | DeepSeek | pi | 26 | 150.9 | 294.3 | 515.3 | 0 | 0.08432 |
| Verified, 13 harder searches | Sonnet | Drexon | 26 | 21.2 | 40.2 | 52.5 | 0 | 0.16537 |
| Verified, 13 harder searches | Sonnet | pi | 26 | 15.2 | 49.1 | 81.7 | 0 | 0.25241 |
| Verified, additional 24 | Sonnet | Drexon | 24 | 18.6 | 40.6 | 226.6 | 0 | 0.23683 |
| Verified, additional 24 | Sonnet | pi | 24 | 14.5 | 22.7 | 85.3 | 0 | 0.08731 |

## Could a single task change the conclusion?

We checked the influence of long runs after seeing the reserved issues. For **each** task,
omit that task and all its repetitions from both agents, then recompute each difference.
Each range covers the smallest and largest observed difference, Drexon minus pi. Cost
and time use means per attempt. Different endpoints can come from different omissions.
Crossing zero means a single task can change which agent leads. These are sensitivity
ranges, distinct from the bootstrap intervals above. All attempts count in the README.

| Workload | Model | Pass (points) | Passes/USD | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | +0.0 to +2.6 | +274.07 to +457.10 | -0.00041 to -0.00018 | -22.0 to -5.5 |
| Everyday coding | Sonnet | +0.0 to +0.0 | +29.21 to +40.90 | -0.00501 to -0.00433 | -13.4 to -6.0 |
| Code location | DeepSeek | -1.5 to +0.0 | +457.89 to +558.16 | -0.00131 to -0.00091 | -2.5 to -1.8 |
| Code location | Sonnet | +7.6 to +12.1 | +17.61 to +26.72 | -0.00465 to -0.00260 | -2.2 to -1.4 |
| Reworded prompts | DeepSeek | +0.0 to +0.0 | +122.67 to +511.05 | -0.00083 to -0.00024 | -1.6 to +0.6 |
| Reworded prompts | Sonnet | +0.0 to +0.0 | -7.72 to +8.58 | -0.00230 to +0.00107 | -1.0 to -0.3 |
| Company drive | DeepSeek | -1.3 to +0.0 | +514.31 to +605.85 | -0.00098 to -0.00080 | -4.0 to -2.5 |
| Company drive | Sonnet | +0.0 to +3.8 | +56.13 to +64.53 | -0.02040 to -0.01693 | -4.3 to -2.2 |
| Document edits | DeepSeek | +0.0 to +0.0 | +766.76 to +905.89 | -0.00089 to -0.00080 | -2.8 to -2.0 |
| Document edits | Sonnet | +0.0 to +1.9 | +60.30 to +73.52 | -0.01040 to -0.00932 | -3.0 to -2.2 |
| Papers, cold | DeepSeek | +0.0 to +0.0 | +753.30 to +878.01 | -0.00346 to -0.00308 | -96.8 to -65.6 |
| Papers, cold | Sonnet | +0.0 to +0.0 | +9.50 to +27.87 | -0.01614 to -0.00381 | -27.5 to -23.8 |
| Papers, preindexed | DeepSeek | +0.0 to +0.0 | +874.21 to +1078.89 | -0.00295 to -0.00273 | -75.0 to -44.4 |
| Papers, preindexed | Sonnet | +0.0 to +0.0 | +25.85 to +41.41 | -0.02274 to -0.01051 | -29.9 to -25.6 |
| Verified, original 36 | Sonnet | +2.1 to +5.4 | +2.45 to +4.46 | -0.00304 to -0.00115 | +2.9 to +4.8 |
| Verified, 13 harder searches | DeepSeek | -8.3 to +0.0 | +14.55 to +34.12 | -0.00771 to -0.00360 | -114.6 to -92.4 |
| Verified, 13 harder searches | Sonnet | +0.0 to +4.2 | -1.56 to +2.81 | -0.00185 to +0.00325 | -2.0 to +3.7 |
| Verified, additional 24 | Sonnet | -4.3 to +0.0 | +1.56 to +2.79 | -0.00490 to -0.00205 | +5.2 to +14.7 |

## How much work went through each model?

System 1 can send multiple questions in one call. Questions per call and share of total cost
are calculated over the full Drexon workload. Paired totals give **Drexon / pi**.
All calls and token totals include both systems, failed attempts and retries. Input includes
cache reads and writes. Tokenizers and prices differ, so a token count alone cannot predict cost.

| Workload | Model | S1 calls | Questions per S1 call | S1 cost (%) | Generator calls | All calls | Input tokens | Output tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | 271 | 4.45 | 47.2 | 110 / 261 | 381 / 261 | 871,311 / 1,583,813 | 113,693 / 58,644 |
| Everyday coding | Sonnet | 244 | 4.19 | 3.5 | 75 / 168 | 319 / 168 | 616,563 / 553,948 | 95,916 / 27,883 |
| Code location | DeepSeek | 466 | 6.97 | 47.6 | 144 / 452 | 610 / 452 | 1,510,655 / 4,842,945 | 248,449 / 94,038 |
| Code location | Sonnet | 397 | 6.48 | 2.8 | 98 / 292 | 495 / 292 | 1,214,321 / 1,157,720 | 214,997 / 43,489 |
| Reworded prompts | DeepSeek | 64 | 7.19 | 42.8 | 27 / 53 | 91 / 53 | 262,310 / 469,374 | 36,139 / 12,799 |
| Reworded prompts | Sonnet | 48 | 6.25 | 2.2 | 12 / 30 | 60 / 30 | 131,620 / 103,306 | 27,063 / 5,243 |
| Company drive | DeepSeek | 573 | 3.84 | 40.5 | 248 / 658 | 821 / 658 | 1,766,942 / 4,989,512 | 184,320 / 161,456 |
| Company drive | Sonnet | 544 | 3.85 | 2.9 | 164 / 403 | 708 / 403 | 1,411,259 / 2,396,001 | 154,805 / 73,070 |
| Document edits | DeepSeek | 371 | 3.23 | 45.0 | 144 / 425 | 515 / 425 | 959,180 / 2,412,769 | 108,298 / 95,396 |
| Document edits | Sonnet | 352 | 3.28 | 3.2 | 109 / 292 | 461 / 292 | 828,067 / 1,082,102 | 95,837 / 45,592 |
| Papers, cold | DeepSeek | 101 | 4.48 | 40.7 | 31 / 116 | 132 / 116 | 346,794 / 2,848,788 | 29,242 / 17,962 |
| Papers, cold | Sonnet | 103 | 4.42 | 2.2 | 28 / 62 | 131 / 62 | 387,716 / 491,694 | 29,991 / 8,345 |
| Papers, preindexed | DeepSeek | 64 | 4.75 | 28.3 | 23 / 116 | 87 / 116 | 223,267 / 2,739,726 | 19,826 / 16,766 |
| Papers, preindexed | Sonnet | 64 | 4.75 | 1.5 | 18 / 61 | 82 / 61 | 229,131 / 548,139 | 20,364 / 8,414 |
| Verified, original 36 | Sonnet | 811 | 5.75 | 3.3 | 343 / 489 | 1,154 / 489 | 4,544,599 / 2,698,476 | 389,295 / 133,891 |
| Verified, 13 harder searches | DeepSeek | 584 | 4.48 | 25.5 | 466 / 1,151 | 1,050 / 1,151 | 10,223,659 / 39,199,093 | 391,501 / 617,695 |
| Verified, 13 harder searches | Sonnet | 259 | 5.88 | 3.3 | 139 / 146 | 398 / 146 | 1,738,575 / 849,914 | 126,705 / 38,832 |
| Verified, additional 24 | Sonnet | 213 | 5.81 | 3.1 | 92 / 123 | 305 / 123 | 1,235,252 / 839,533 | 106,811 / 37,998 |

## Individual tasks

Within a table, tasks with fewer Drexon passes appear first. The last two columns give
means per attempt in the order **Drexon / pi**, including all failures and retries.
For request counts, cache reads and tokens on each attempt, [open the offline viewer](README.md#explore-individual-tasks).

### Everyday coding · DeepSeek

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `add_flag` | 3/3 | 3/3 | 0 | 0.00208 / 0.00457 | 20.3 / 39.0 |
| `add_info` | 3/3 | 3/3 | 0 | 0.00089 / 0.00091 | 8.0 / 11.0 |
| `calc_bug` | 3/3 | 3/3 | 0 | 0.00019 / 0.00050 | 2.3 / 4.2 |
| `duration` | 3/3 | 3/3 | 0 | 0.00048 / 0.00056 | 4.5 / 5.2 |
| `fix_guard` | 3/3 | 3/3 | 0 | 0.00171 / 0.00112 | 17.7 / 17.7 |
| `qa_csrf` | 3/3 | 3/3 | 0 | 0.00059 / 0.00088 | 5.8 / 6.2 |
| `qa_router` | 3/3 | 3/3 | 0 | 0.00069 / 0.00076 | 7.2 / 9.0 |
| `qa_watch` | 3/3 | 3/3 | 0 | 0.00202 / 0.00350 | 12.8 / 14.7 |
| `rename` | 3/3 | 3/3 | 0 | 0.00072 / 0.00056 | 3.3 / 4.7 |
| `server` | 3/3 | 3/3 | 0 | 0.00039 / 0.00074 | 6.5 / 9.7 |
| `status` | 3/3 | 3/3 | 0 | 0.00037 / 0.00030 | 33.8 / 33.8 |
| `steer` | 3/3 | 3/3 | 0 | 0.00066 / 0.00055 | 9.6 / 46.6 |
| `write_test` | 3/3 | 3/3 | 0 | 0.00078 / 0.00119 | 6.4 / 8.4 |
| `hang` | 3/3 | 2/3 | +1 | 0.00041 / 0.00059 | 39.6 / 253.9 |

### Everyday coding · Sonnet

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `add_flag` | 3/3 | 3/3 | 0 | 0.02188 / 0.02495 | 17.8 / 11.2 |
| `add_info` | 3/3 | 3/3 | 0 | 0.01234 / 0.01789 | 8.4 / 10.9 |
| `calc_bug` | 3/3 | 3/3 | 0 | 0.00236 / 0.01160 | 2.7 / 6.9 |
| `duration` | 3/3 | 3/3 | 0 | 0.00529 / 0.01060 | 4.2 / 5.9 |
| `fix_guard` | 3/3 | 3/3 | 0 | 0.01365 / 0.01592 | 17.0 / 28.8 |
| `hang` | 3/3 | 3/3 | 0 | 0.00505 / 0.01393 | 39.9 / 129.6 |
| `qa_csrf` | 3/3 | 3/3 | 0 | 0.01111 / 0.01724 | 7.5 / 32.5 |
| `qa_router` | 3/3 | 3/3 | 0 | 0.00672 / 0.00908 | 8.2 / 6.4 |
| `qa_watch` | 3/3 | 3/3 | 0 | 0.01990 / 0.02388 | 10.2 / 10.8 |
| `rename` | 3/3 | 3/3 | 0 | 0.00884 / 0.00923 | 5.4 / 5.3 |
| `server` | 3/3 | 3/3 | 0 | 0.00488 / 0.00869 | 7.1 / 7.7 |
| `status` | 3/3 | 3/3 | 0 | 0.00331 / 0.00483 | 33.7 / 33.5 |
| `steer` | 3/3 | 3/3 | 0 | 0.00666 / 0.01283 | 10.7 / 47.7 |
| `write_test` | 3/3 | 3/3 | 0 | 0.01296 / 0.01974 | 7.5 / 11.1 |

### Code location · DeepSeek

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `locr_q11` | 2/3 | 3/3 | -1 | 0.00124 / 0.00431 | 7.9 / 12.4 |
| `loc2_q01` | 3/3 | 3/3 | 0 | 0.00132 / 0.00447 | 7.2 / 14.5 |
| `loc2_q02` | 3/3 | 3/3 | 0 | 0.00049 / 0.00099 | 3.2 / 4.7 |
| `loc2_q03` | 3/3 | 3/3 | 0 | 0.00060 / 0.00118 | 4.0 / 5.5 |
| `loc2_q04` | 3/3 | 3/3 | 0 | 0.00113 / 0.00110 | 7.0 / 5.3 |
| `loc2_q05` | 3/3 | 3/3 | 0 | 0.00060 / 0.00237 | 4.1 / 11.4 |
| `loc2_q06` | 3/3 | 3/3 | 0 | 0.00116 / 0.00232 | 7.0 / 9.2 |
| `loc2_q07` | 3/3 | 3/3 | 0 | 0.00105 / 0.00133 | 5.6 / 5.5 |
| `loc2_q08` | 3/3 | 3/3 | 0 | 0.00070 / 0.00077 | 3.9 / 3.9 |
| `locr_q01` | 3/3 | 3/3 | 0 | 0.00164 / 0.00148 | 8.9 / 6.4 |
| `locr_q02` | 3/3 | 3/3 | 0 | 0.00081 / 0.00133 | 5.0 / 4.3 |
| `locr_q03` | 3/3 | 3/3 | 0 | 0.00067 / 0.00127 | 5.8 / 5.2 |
| `locr_q04` | 3/3 | 3/3 | 0 | 0.00074 / 0.00073 | 4.9 / 4.6 |
| `locr_q05` | 3/3 | 3/3 | 0 | 0.00059 / 0.00095 | 4.1 / 5.4 |
| `locr_q06` | 3/3 | 3/3 | 0 | 0.00155 / 0.00219 | 6.7 / 6.9 |
| `locr_q07` | 3/3 | 3/3 | 0 | 0.00110 / 0.00271 | 6.7 / 12.6 |
| `locr_q08` | 3/3 | 3/3 | 0 | 0.00147 / 0.00208 | 7.9 / 8.3 |
| `locr_q09` | 3/3 | 3/3 | 0 | 0.00140 / 0.00093 | 6.8 / 5.4 |
| `locr_q10` | 3/3 | 3/3 | 0 | 0.00063 / 0.00055 | 3.3 / 3.1 |
| `locr_q12` | 3/3 | 3/3 | 0 | 0.00060 / 0.00144 | 4.7 / 6.2 |
| `locr_q13` | 3/3 | 3/3 | 0 | 0.00169 / 0.00500 | 7.9 / 19.1 |
| `locr_q14` | 3/3 | 3/3 | 0 | 0.00095 / 0.00273 | 6.2 / 9.4 |
| `locr_q15` | 3/3 | 3/3 | 0 | 0.00124 / 0.00942 | 7.4 / 19.0 |

### Code location · Sonnet

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `loc2_q01` | 3/3 | 3/3 | 0 | 0.01049 / 0.01092 | 4.5 / 4.5 |
| `loc2_q02` | 3/3 | 3/3 | 0 | 0.00889 / 0.01150 | 4.1 / 5.5 |
| `loc2_q04` | 3/3 | 3/3 | 0 | 0.01021 / 0.01359 | 5.3 / 6.2 |
| `loc2_q06` | 3/3 | 3/3 | 0 | 0.01111 / 0.01663 | 5.1 / 7.5 |
| `loc2_q07` | 3/3 | 3/3 | 0 | 0.01456 / 0.01537 | 7.2 / 6.8 |
| `loc2_q08` | 3/3 | 3/3 | 0 | 0.01116 / 0.01041 | 5.3 / 5.9 |
| `locr_q01` | 3/3 | 3/3 | 0 | 0.01846 / 0.01346 | 7.7 / 6.9 |
| `locr_q02` | 3/3 | 3/3 | 0 | 0.01661 / 0.01989 | 7.5 / 9.2 |
| `locr_q03` | 3/3 | 3/3 | 0 | 0.01055 / 0.01586 | 5.0 / 7.9 |
| `locr_q04` | 3/3 | 3/3 | 0 | 0.00823 / 0.01190 | 4.4 / 5.8 |
| `locr_q05` | 3/3 | 3/3 | 0 | 0.00925 / 0.01242 | 4.6 / 5.0 |
| `locr_q06` | 3/3 | 3/3 | 0 | 0.02022 / 0.01452 | 11.4 / 7.5 |
| `locr_q08` | 3/3 | 3/3 | 0 | 0.02048 / 0.01738 | 9.0 / 7.2 |
| `locr_q09` | 3/3 | 3/3 | 0 | 0.02916 / 0.01421 | 8.3 / 7.4 |
| `locr_q10` | 3/3 | 3/3 | 0 | 0.01052 / 0.01048 | 3.8 / 7.2 |
| `locr_q12` | 3/3 | 3/3 | 0 | 0.01242 / 0.02221 | 5.6 / 8.4 |
| `locr_q13` | 3/3 | 3/3 | 0 | 0.01827 / 0.01742 | 8.7 / 8.1 |
| `locr_q14` | 3/3 | 3/3 | 0 | 0.01410 / 0.02042 | 5.7 / 7.4 |
| `locr_q15` | 3/3 | 3/3 | 0 | 0.01992 / 0.02893 | 7.3 / 12.5 |
| `loc2_q03` | 3/3 | 2/3 | +1 | 0.01044 / 0.04050 | 7.3 / 15.3 |
| `loc2_q05` | 3/3 | 1/3 | +2 | 0.01140 / 0.03064 | 4.8 / 17.5 |
| `locr_q11` | 3/3 | 1/3 | +2 | 0.01111 / 0.01478 | 4.7 / 7.6 |
| `locr_q07` | 3/3 | 0/3 | +3 | 0.01059 / 0.02206 | 5.4 / 9.5 |

### Reworded prompts · DeepSeek

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `reword_q01` | 3/3 | 3/3 | 0 | 0.00075 / 0.00113 | 5.0 / 6.0 |
| `reword_q02` | 3/3 | 3/3 | 0 | 0.00110 / 0.00238 | 6.4 / 8.5 |
| `reword_q03` | 3/3 | 3/3 | 0 | 0.00179 / 0.00188 | 11.3 / 9.1 |

### Reworded prompts · Sonnet

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `reword_q01` | 3/3 | 3/3 | 0 | 0.01392 / 0.01198 | 4.6 / 6.1 |
| `reword_q02` | 3/3 | 3/3 | 0 | 0.01076 / 0.01055 | 4.7 / 5.2 |
| `reword_q03` | 3/3 | 3/3 | 0 | 0.01976 / 0.02457 | 10.1 / 10.1 |

### Company drive · DeepSeek

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `doc2_cobalt_open` | 2/3 | 3/3 | -1 | 0.00164 / 0.00145 | 15.6 / 7.1 |
| `doc2_add_vendor` | 3/3 | 3/3 | 0 | 0.00083 / 0.00127 | 6.9 / 7.8 |
| `doc2_deposit` | 3/3 | 3/3 | 0 | 0.00084 / 0.00268 | 9.6 / 13.9 |
| `doc2_edit_rent` | 3/3 | 3/3 | 0 | 0.00102 / 0.00261 | 8.1 / 16.0 |
| `doc2_eng_payroll` | 3/3 | 3/3 | 0 | 0.00152 / 0.00437 | 11.8 / 41.6 |
| `doc2_insurance` | 3/3 | 3/3 | 0 | 0.00051 / 0.00093 | 6.1 / 5.6 |
| `doc2_largest` | 3/3 | 3/3 | 0 | 0.00056 / 0.00165 | 6.6 / 9.0 |
| `doc2_legal_q2` | 3/3 | 3/3 | 0 | 0.00082 / 0.00124 | 8.4 / 7.3 |
| `doc2_ops_rent` | 3/3 | 3/3 | 0 | 0.00039 / 0.00077 | 6.0 / 4.9 |
| `doc2_parental` | 3/3 | 3/3 | 0 | 0.00073 / 0.00137 | 7.1 / 10.9 |
| `doc2_renewal` | 3/3 | 3/3 | 0 | 0.00089 / 0.00089 | 8.9 / 5.9 |
| `doc2_runway_max` | 3/3 | 3/3 | 0 | 0.00097 / 0.00072 | 9.0 / 4.3 |
| `doc2_sow_fee` | 3/3 | 3/3 | 0 | 0.00101 / 0.00324 | 8.4 / 12.5 |
| `doc2_tern_march` | 3/3 | 3/3 | 0 | 0.00080 / 0.00146 | 7.8 / 8.2 |
| `doc_budget` | 3/3 | 3/3 | 0 | 0.00053 / 0.00086 | 5.0 / 5.8 |
| `doc_edit_budget` | 3/3 | 3/3 | 0 | 0.00046 / 0.00191 | 4.7 / 22.9 |
| `doc_edit_notes` | 3/3 | 3/3 | 0 | 0.00047 / 0.00078 | 4.6 / 5.4 |
| `doc_edit_vendor` | 3/3 | 3/3 | 0 | 0.00063 / 0.00163 | 6.4 / 7.0 |
| `doc_invoices` | 3/3 | 3/3 | 0 | 0.00214 / 0.00230 | 14.6 / 11.2 |
| `doc_lease` | 3/3 | 3/3 | 0 | 0.00109 / 0.00544 | 10.1 / 34.9 |
| `doc_move_paid` | 3/3 | 3/3 | 0 | 0.00122 / 0.00172 | 9.9 / 6.8 |
| `doc_msa_cap` | 3/3 | 3/3 | 0 | 0.00089 / 0.00086 | 10.8 / 7.1 |
| `doc_msa_notice` | 3/3 | 3/3 | 0 | 0.00100 / 0.00184 | 8.1 / 10.8 |
| `doc_northwind` | 3/3 | 3/3 | 0 | 0.00155 / 0.00158 | 9.9 / 9.9 |
| `doc_pto` | 3/3 | 3/3 | 0 | 0.00059 / 0.00144 | 7.6 / 10.5 |
| `doc_salary` | 3/3 | 3/3 | 0 | 0.00076 / 0.00253 | 8.1 / 19.5 |
| `doc_stipend` | 3/3 | 3/3 | 0 | 0.00047 / 0.00203 | 6.8 / 15.1 |

### Company drive · Sonnet

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `doc2_add_vendor` | 3/3 | 3/3 | 0 | 0.00890 / 0.01059 | 7.9 / 5.2 |
| `doc2_cobalt_open` | 3/3 | 3/3 | 0 | 0.02953 / 0.08403 | 13.4 / 11.5 |
| `doc2_deposit` | 3/3 | 3/3 | 0 | 0.01052 / 0.01562 | 9.1 / 7.6 |
| `doc2_edit_rent` | 3/3 | 3/3 | 0 | 0.00592 / 0.02099 | 4.5 / 10.8 |
| `doc2_eng_payroll` | 3/3 | 3/3 | 0 | 0.00966 / 0.07342 | 7.7 / 39.1 |
| `doc2_insurance` | 3/3 | 3/3 | 0 | 0.00452 / 0.01655 | 6.0 / 7.3 |
| `doc2_largest` | 3/3 | 3/3 | 0 | 0.00858 / 0.01861 | 6.8 / 6.6 |
| `doc2_legal_q2` | 3/3 | 3/3 | 0 | 0.01071 / 0.02448 | 7.2 / 10.5 |
| `doc2_ops_rent` | 3/3 | 3/3 | 0 | 0.00502 / 0.01364 | 6.0 / 5.9 |
| `doc2_parental` | 3/3 | 3/3 | 0 | 0.00479 / 0.01300 | 5.6 / 5.6 |
| `doc2_renewal` | 3/3 | 3/3 | 0 | 0.01618 / 0.01826 | 9.3 / 8.5 |
| `doc2_runway_max` | 3/3 | 3/3 | 0 | 0.01713 / 0.00985 | 11.0 / 4.6 |
| `doc2_sow_fee` | 3/3 | 3/3 | 0 | 0.00886 / 0.04771 | 7.0 / 11.6 |
| `doc_budget` | 3/3 | 3/3 | 0 | 0.01384 / 0.01554 | 5.6 / 6.9 |
| `doc_edit_budget` | 3/3 | 3/3 | 0 | 0.00592 / 0.02102 | 4.8 / 11.5 |
| `doc_edit_notes` | 3/3 | 3/3 | 0 | 0.00532 / 0.01025 | 5.3 / 18.6 |
| `doc_edit_vendor` | 3/3 | 3/3 | 0 | 0.00642 / 0.01146 | 5.4 / 8.5 |
| `doc_invoices` | 3/3 | 3/3 | 0 | 0.02437 / 0.05997 | 13.3 / 9.2 |
| `doc_lease` | 3/3 | 3/3 | 0 | 0.01598 / 0.02554 | 10.7 / 11.1 |
| `doc_move_paid` | 3/3 | 3/3 | 0 | 0.01921 / 0.01949 | 11.5 / 7.7 |
| `doc_msa_cap` | 3/3 | 3/3 | 0 | 0.00662 / 0.01836 | 8.4 / 8.4 |
| `doc_msa_notice` | 3/3 | 3/3 | 0 | 0.01121 / 0.02139 | 8.7 / 9.8 |
| `doc_northwind` | 3/3 | 3/3 | 0 | 0.01117 / 0.06912 | 7.1 / 6.8 |
| `doc_pto` | 3/3 | 3/3 | 0 | 0.00549 / 0.01517 | 7.6 / 6.6 |
| `doc_salary` | 3/3 | 3/3 | 0 | 0.00915 / 0.04048 | 6.7 / 56.3 |
| `doc_stipend` | 3/3 | 3/3 | 0 | 0.00722 / 0.02789 | 8.2 / 12.6 |
| `doc2_tern_march` | 3/3 | 0/3 | +3 | 0.01078 / 0.09377 | 7.6 / 10.1 |

### Document edits · DeepSeek

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `doc3_events_cut` | 3/3 | 3/3 | 0 | 0.00098 / 0.00171 | 11.4 / 11.2 |
| `doc3_new_line` | 3/3 | 3/3 | 0 | 0.00138 / 0.00259 | 13.7 / 9.2 |
| `doc3_owner` | 3/3 | 3/3 | 0 | 0.00064 / 0.00189 | 5.1 / 15.5 |
| `doc3_rename` | 3/3 | 3/3 | 0 | 0.00059 / 0.00179 | 5.9 / 10.5 |
| `doc3_utilities` | 3/3 | 3/3 | 0 | 0.00070 / 0.00184 | 6.7 / 12.6 |
| `doc4_action_item` | 3/3 | 3/3 | 0 | 0.00028 / 0.00059 | 3.4 / 4.4 |
| `doc4_brand_owner` | 3/3 | 3/3 | 0 | 0.00050 / 0.00131 | 5.8 / 6.9 |
| `doc4_insurance_q1` | 3/3 | 3/3 | 0 | 0.00059 / 0.00125 | 6.4 / 8.0 |
| `doc4_notes_attendee` | 3/3 | 3/3 | 0 | 0.00029 / 0.00076 | 3.3 / 3.8 |
| `doc4_remove_training` | 3/3 | 3/3 | 0 | 0.00140 / 0.00157 | 15.3 / 10.8 |
| `doc4_vendor_terms` | 3/3 | 3/3 | 0 | 0.00093 / 0.00218 | 6.3 / 13.8 |
| `doc5_acme_terms_ok` | 3/3 | 3/3 | 0 | 0.00074 / 0.00101 | 6.2 / 5.3 |
| `doc5_action_offsite` | 3/3 | 3/3 | 0 | 0.00037 / 0.00076 | 3.2 / 4.4 |
| `doc5_attendee_sam` | 3/3 | 3/3 | 0 | 0.00033 / 0.00132 | 3.8 / 9.7 |
| `doc5_drop_events` | 3/3 | 3/3 | 0 | 0.00128 / 0.00156 | 13.1 / 10.4 |
| `doc5_hardware_owner` | 3/3 | 3/3 | 0 | 0.00032 / 0.00182 | 4.4 / 10.3 |
| `doc5_juniper_contact` | 3/3 | 3/3 | 0 | 0.00070 / 0.00245 | 7.3 / 12.6 |
| `doc5_tern_email` | 3/3 | 3/3 | 0 | 0.00057 / 0.00123 | 6.6 / 7.5 |
| `doc5_utilities_q4` | 3/3 | 3/3 | 0 | 0.00036 / 0.00153 | 4.2 / 11.2 |

### Document edits · Sonnet

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `doc3_events_cut` | 3/3 | 3/3 | 0 | 0.01755 / 0.01981 | 11.5 / 9.0 |
| `doc3_new_line` | 3/3 | 3/3 | 0 | 0.01681 / 0.02548 | 11.9 / 11.1 |
| `doc3_owner` | 3/3 | 3/3 | 0 | 0.00591 / 0.02212 | 4.7 / 9.0 |
| `doc3_rename` | 3/3 | 3/3 | 0 | 0.00592 / 0.02540 | 4.7 / 14.1 |
| `doc4_action_item` | 3/3 | 3/3 | 0 | 0.00480 / 0.00892 | 4.1 / 6.6 |
| `doc4_brand_owner` | 3/3 | 3/3 | 0 | 0.00581 / 0.01975 | 4.8 / 9.5 |
| `doc4_insurance_q1` | 3/3 | 3/3 | 0 | 0.00598 / 0.02356 | 6.3 / 10.8 |
| `doc4_notes_attendee` | 3/3 | 3/3 | 0 | 0.00442 / 0.01189 | 4.5 / 7.4 |
| `doc4_remove_training` | 3/3 | 3/3 | 0 | 0.02089 / 0.02216 | 14.8 / 9.8 |
| `doc4_vendor_terms` | 3/3 | 3/3 | 0 | 0.00663 / 0.01434 | 5.8 / 9.0 |
| `doc5_acme_terms_ok` | 3/3 | 3/3 | 0 | 0.00467 / 0.00677 | 4.5 / 3.6 |
| `doc5_action_offsite` | 3/3 | 3/3 | 0 | 0.00431 / 0.00910 | 4.0 / 4.9 |
| `doc5_attendee_sam` | 3/3 | 3/3 | 0 | 0.00444 / 0.00968 | 4.6 / 6.5 |
| `doc5_drop_events` | 3/3 | 3/3 | 0 | 0.02128 / 0.02209 | 16.2 / 12.7 |
| `doc5_hardware_owner` | 3/3 | 3/3 | 0 | 0.00582 / 0.02619 | 4.8 / 8.9 |
| `doc5_juniper_contact` | 3/3 | 3/3 | 0 | 0.00816 / 0.01308 | 6.6 / 8.0 |
| `doc5_tern_email` | 3/3 | 3/3 | 0 | 0.00570 / 0.01734 | 5.5 / 11.9 |
| `doc5_utilities_q4` | 3/3 | 3/3 | 0 | 0.00586 / 0.02534 | 4.6 / 13.6 |
| `doc3_utilities` | 3/3 | 2/3 | +1 | 0.00774 / 0.02774 | 5.9 / 11.8 |

### Papers, cold · DeepSeek

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `bigh_q1` | 2/2 | 2/2 | 0 | 0.00131 / 0.00306 | 7.2 / 153.6 |
| `bigh_q2` | 2/2 | 2/2 | 0 | 0.00052 / 0.00297 | 4.1 / 118.2 |
| `bigh_q3` | 2/2 | 2/2 | 0 | 0.00112 / 0.00452 | 7.2 / 14.9 |
| `bigh_q4` | 2/2 | 2/2 | 0 | 0.00081 / 0.00523 | 6.9 / 233.1 |
| `bigh_q5` | 2/2 | 2/2 | 0 | 0.00119 / 0.00476 | 8.2 / 22.2 |
| `bigh_q6` | 2/2 | 2/2 | 0 | 0.00080 / 0.00410 | 7.4 / 84.2 |
| `bigh_q7` | 2/2 | 2/2 | 0 | 0.00059 / 0.00442 | 3.6 / 72.3 |
| `bigh_q8` | 2/2 | 2/2 | 0 | 0.00129 / 0.00457 | 8.2 / 39.8 |

### Papers, cold · Sonnet

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `bigh_q1` | 2/2 | 2/2 | 0 | 0.01999 / 0.09227 | 6.0 / 33.3 |
| `bigh_q2` | 2/2 | 2/2 | 0 | 0.01289 / 0.01426 | 5.0 / 27.2 |
| `bigh_q3` | 2/2 | 2/2 | 0 | 0.02622 / 0.01217 | 7.7 / 30.3 |
| `bigh_q4` | 2/2 | 2/2 | 0 | 0.01459 / 0.02968 | 8.5 / 28.5 |
| `bigh_q5` | 2/2 | 2/2 | 0 | 0.02780 / 0.02825 | 10.3 / 42.2 |
| `bigh_q6` | 2/2 | 2/2 | 0 | 0.01186 / 0.01451 | 7.9 / 29.4 |
| `bigh_q7` | 2/2 | 2/2 | 0 | 0.01391 / 0.01299 | 4.4 / 25.5 |
| `bigh_q8` | 2/2 | 2/2 | 0 | 0.02016 / 0.04222 | 8.6 / 54.8 |

### Papers, preindexed · DeepSeek

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `bighw_q1` | 2/2 | 2/2 | 0 | 0.00074 / 0.00362 | 3.4 / 231.1 |
| `bighw_q2` | 2/2 | 2/2 | 0 | 0.00092 / 0.00292 | 3.6 / 81.3 |
| `bighw_q3` | 2/2 | 2/2 | 0 | 0.00078 / 0.00310 | 3.5 / 16.5 |
| `bighw_q4` | 2/2 | 2/2 | 0 | 0.00078 / 0.00328 | 4.0 / 55.0 |
| `bighw_q5` | 2/2 | 2/2 | 0 | 0.00151 / 0.00450 | 4.3 / 33.7 |
| `bighw_q6` | 2/2 | 2/2 | 0 | 0.00067 / 0.00421 | 4.1 / 54.1 |
| `bighw_q7` | 2/2 | 2/2 | 0 | 0.00071 / 0.00414 | 3.0 / 24.8 |
| `bighw_q8` | 2/2 | 2/2 | 0 | 0.00054 / 0.00349 | 3.9 / 71.5 |

### Papers, preindexed · Sonnet

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `bighw_q1` | 2/2 | 2/2 | 0 | 0.01363 / 0.09633 | 4.0 / 46.8 |
| `bighw_q2` | 2/2 | 2/2 | 0 | 0.01759 / 0.01469 | 4.0 / 33.3 |
| `bighw_q3` | 2/2 | 2/2 | 0 | 0.01403 / 0.01187 | 4.8 / 27.9 |
| `bighw_q4` | 2/2 | 2/2 | 0 | 0.01453 / 0.04531 | 5.0 / 25.0 |
| `bighw_q5` | 2/2 | 2/2 | 0 | 0.02069 / 0.02171 | 7.6 / 26.4 |
| `bighw_q6` | 2/2 | 2/2 | 0 | 0.01440 / 0.05431 | 4.8 / 30.6 |
| `bighw_q7` | 2/2 | 2/2 | 0 | 0.01390 / 0.01493 | 3.8 / 23.1 |
| `bighw_q8` | 2/2 | 2/2 | 0 | 0.01394 / 0.01982 | 4.1 / 52.9 |

### Verified, original 36 · Sonnet

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `matplotlib__matplotlib-24177` | 2/4 | 4/4 | -2 | 0.04663 / 0.05336 | 33.3 / 29.9 |
| `astropy__astropy-14995` | 2/2 | 2/2 | 0 | 0.01845 / 0.02518 | 11.7 / 13.1 |
| `django__django-11749` | 4/4 | 4/4 | 0 | 0.01792 / 0.02198 | 21.0 / 10.8 |
| `django__django-11999` | 2/2 | 2/2 | 0 | 0.01473 / 0.01834 | 18.8 / 12.0 |
| `django__django-12713` | 2/2 | 2/2 | 0 | 0.02245 / 0.02615 | 18.5 / 11.2 |
| `django__django-12774` | 2/2 | 2/2 | 0 | 0.03005 / 0.02099 | 20.8 / 9.3 |
| `django__django-13925` | 2/2 | 2/2 | 0 | 0.02627 / 0.03462 | 20.1 / 21.2 |
| `django__django-14017` | 2/2 | 2/2 | 0 | 0.02812 / 0.03311 | 26.5 / 21.7 |
| `django__django-15104` | 2/2 | 2/2 | 0 | 0.01861 / 0.01696 | 17.3 / 5.1 |
| `django__django-15277` | 2/2 | 2/2 | 0 | 0.01672 / 0.01725 | 19.3 / 7.8 |
| `django__django-15380` | 2/2 | 2/2 | 0 | 0.01529 / 0.01618 | 15.9 / 7.8 |
| `django__django-15499` | 2/2 | 2/2 | 0 | 0.01800 / 0.02018 | 16.8 / 9.8 |
| `django__django-15732` | 0/4 | 0/4 | 0 | 0.02081 / 0.02399 | 24.3 / 17.2 |
| `django__django-15916` | 1/4 | 1/4 | 0 | 0.03658 / 0.03613 | 31.6 / 28.1 |
| `django__django-16502` | 0/4 | 0/4 | 0 | 0.03872 / 0.03624 | 25.7 / 32.2 |
| `django__django-16569` | 4/4 | 4/4 | 0 | 0.01345 / 0.01451 | 13.6 / 6.9 |
| `django__django-16642` | 4/4 | 4/4 | 0 | 0.01621 / 0.01863 | 17.3 / 12.0 |
| `matplotlib__matplotlib-23314` | 4/4 | 4/4 | 0 | 0.01698 / 0.01567 | 17.5 / 8.7 |
| `matplotlib__matplotlib-25287` | 2/2 | 2/2 | 0 | 0.01607 / 0.01957 | 15.8 / 10.5 |
| `pydata__xarray-6938` | 0/2 | 0/2 | 0 | 0.03054 / 0.02807 | 22.3 / 21.5 |
| `pydata__xarray-7233` | 4/4 | 4/4 | 0 | 0.02153 / 0.02360 | 18.8 / 14.0 |
| `pytest-dev__pytest-5262` | 2/2 | 2/2 | 0 | 0.01233 / 0.02179 | 13.3 / 8.7 |
| `pytest-dev__pytest-7324` | 2/2 | 2/2 | 0 | 0.02632 / 0.02553 | 11.0 / 13.2 |
| `scikit-learn__scikit-learn-11578` | 2/2 | 2/2 | 0 | 0.01868 / 0.02322 | 13.0 / 6.6 |
| `scikit-learn__scikit-learn-13142` | 2/2 | 2/2 | 0 | 0.02136 / 0.02491 | 17.4 / 19.5 |
| `scikit-learn__scikit-learn-14087` | 4/4 | 4/4 | 0 | 0.04195 / 0.06149 | 33.1 / 53.7 |
| `sphinx-doc__sphinx-7910` | 2/2 | 2/2 | 0 | 0.01861 / 0.02260 | 12.6 / 11.4 |
| `sympy__sympy-13615` | 2/2 | 2/2 | 0 | 0.02566 / 0.04263 | 21.6 / 27.9 |
| `sympy__sympy-17630` | 0/2 | 0/2 | 0 | 0.03688 / 0.04268 | 22.9 / 20.5 |
| `sympy__sympy-22714` | 2/2 | 2/2 | 0 | 0.01239 / 0.02076 | 9.0 / 13.7 |
| `sympy__sympy-23950` | 4/4 | 4/4 | 0 | 0.01308 / 0.01714 | 9.9 / 13.0 |
| `django__django-11740` | 2/2 | 1/2 | +1 | 0.02047 / 0.02857 | 23.8 / 16.1 |
| `django__django-13128` | 2/2 | 1/2 | +1 | 0.03393 / 0.02622 | 26.3 / 18.2 |
| `matplotlib__matplotlib-25960` | 4/4 | 3/4 | +1 | 0.08961 / 0.06565 | 93.2 / 69.9 |
| `sphinx-doc__sphinx-7462` | 1/2 | 0/2 | +1 | 0.02739 / 0.02348 | 14.8 / 13.9 |
| `sphinx-doc__sphinx-8265` | 2/2 | 1/2 | +1 | 0.04325 / 0.03561 | 27.6 / 23.3 |

### Verified, 13 harder searches · DeepSeek

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `django__django-11477` | 0/2 | 1/2 | -1 | 0.00804 / 0.00940 | 69.2 / 98.5 |
| `sympy__sympy-13798` | 0/2 | 1/2 | -1 | 0.00986 / 0.02061 | 81.2 / 217.6 |
| `astropy__astropy-14539` | 2/2 | 2/2 | 0 | 0.00842 / 0.00898 | 58.8 / 99.4 |
| `django__django-11211` | 2/2 | 2/2 | 0 | 0.01615 / 0.01536 | 81.8 / 228.1 |
| `django__django-14771` | 1/2 | 1/2 | 0 | 0.00456 / 0.01710 | 38.9 / 224.7 |
| `django__django-15973` | 2/2 | 2/2 | 0 | 0.01573 / 0.01835 | 87.7 / 130.0 |
| `matplotlib__matplotlib-24149` | 2/2 | 2/2 | 0 | 0.00336 / 0.01233 | 28.0 / 146.0 |
| `scikit-learn__scikit-learn-14629` | 2/2 | 2/2 | 0 | 0.01574 / 0.01294 | 51.5 / 124.5 |
| `sphinx-doc__sphinx-9591` | 2/2 | 2/2 | 0 | 0.00783 / 0.01162 | 43.9 / 90.6 |
| `sympy__sympy-13551` | 2/2 | 2/2 | 0 | 0.01093 / 0.05251 | 66.8 / 361.9 |
| `sympy__sympy-20428` | 0/2 | 0/2 | 0 | 0.02009 / 0.01236 | 138.6 / 172.2 |
| `sympy__sympy-21379` | 2/2 | 2/2 | 0 | 0.00840 / 0.01828 | 57.4 / 198.8 |
| `django__django-11815` | 2/2 | 1/2 | +1 | 0.00662 / 0.01071 | 39.4 / 155.2 |

### Verified, 13 harder searches · Sonnet

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `astropy__astropy-14539` | 2/2 | 2/2 | 0 | 0.02476 / 0.02438 | 14.7 / 17.1 |
| `django__django-11211` | 2/2 | 2/2 | 0 | 0.02034 / 0.01822 | 19.3 / 8.6 |
| `django__django-11477` | 2/2 | 2/2 | 0 | 0.02263 / 0.02642 | 17.5 / 15.7 |
| `django__django-11815` | 2/2 | 2/2 | 0 | 0.03718 / 0.02030 | 35.3 / 8.4 |
| `django__django-14771` | 2/2 | 2/2 | 0 | 0.02376 / 0.01795 | 16.3 / 9.0 |
| `django__django-15973` | 2/2 | 2/2 | 0 | 0.04201 / 0.03969 | 24.8 / 27.7 |
| `matplotlib__matplotlib-24149` | 2/2 | 2/2 | 0 | 0.02932 / 0.02990 | 26.1 / 17.9 |
| `scikit-learn__scikit-learn-14629` | 0/2 | 0/2 | 0 | 0.02485 / 0.02789 | 13.8 / 15.2 |
| `sphinx-doc__sphinx-9591` | 2/2 | 2/2 | 0 | 0.06619 / 0.02510 | 41.0 / 9.5 |
| `sympy__sympy-13551` | 2/2 | 2/2 | 0 | 0.03035 / 0.05046 | 32.1 / 65.4 |
| `sympy__sympy-20428` | 0/2 | 0/2 | 0 | 0.04748 / 0.06629 | 21.9 / 58.8 |
| `sympy__sympy-21379` | 2/2 | 2/2 | 0 | 0.03245 / 0.03168 | 22.1 / 21.8 |
| `sympy__sympy-13798` | 1/2 | 0/2 | +1 | 0.02787 / 0.03202 | 14.8 / 16.9 |

### Verified, additional 24 · Sonnet

| Task | Drexon | pi | Pass difference | USD | Seconds |
| --- | --- | --- | --- | --- | --- |
| `django__django-15128` | 0/1 | 1/1 | -1 | 0.16658 / 0.21489 | 110.8 / 85.3 |
| `astropy__astropy-14182` | 0/1 | 0/1 | 0 | 0.02476 / 0.03791 | 18.4 / 19.9 |
| `astropy__astropy-14309` | 1/1 | 1/1 | 0 | 0.01915 / 0.02296 | 9.4 / 10.8 |
| `django__django-10097` | 0/1 | 0/1 | 0 | 0.01789 / 0.02655 | 16.3 / 19.8 |
| `django__django-10973` | 1/1 | 1/1 | 0 | 0.03143 / 0.03096 | 25.9 / 13.8 |
| `django__django-13401` | 1/1 | 1/1 | 0 | 0.02013 / 0.02682 | 16.3 / 14.8 |
| `django__django-14315` | 0/1 | 0/1 | 0 | 0.02760 / 0.02285 | 21.8 / 7.2 |
| `django__django-15851` | 1/1 | 1/1 | 0 | 0.02641 / 0.01309 | 21.4 / 8.4 |
| `django__django-16315` | 1/1 | 1/1 | 0 | 0.03409 / 0.04040 | 20.6 / 16.8 |
| `django__django-16877` | 1/1 | 1/1 | 0 | 0.02500 / 0.03269 | 20.7 / 22.7 |
| `django__django-16899` | 1/1 | 1/1 | 0 | 0.04150 / 0.03703 | 31.9 / 14.2 |
| `django__django-17029` | 1/1 | 1/1 | 0 | 0.01954 / 0.01664 | 18.7 / 6.8 |
| `pydata__xarray-3151` | 1/1 | 1/1 | 0 | 0.01311 / 0.02475 | 10.1 / 14.7 |
| `pydata__xarray-4629` | 1/1 | 1/1 | 0 | 0.01028 / 0.01635 | 8.0 / 7.9 |
| `pydata__xarray-4695` | 1/1 | 1/1 | 0 | 0.03148 / 0.02350 | 20.5 / 14.8 |
| `pytest-dev__pytest-5809` | 1/1 | 1/1 | 0 | 0.01650 / 0.01296 | 11.2 / 5.5 |
| `pytest-dev__pytest-8399` | 1/1 | 1/1 | 0 | 0.03338 / 0.01603 | 40.6 / 9.3 |
| `scikit-learn__scikit-learn-12682` | 1/1 | 1/1 | 0 | 0.04649 / 0.05796 | 25.3 / 32.2 |
| `scikit-learn__scikit-learn-13328` | 1/1 | 1/1 | 0 | 0.02979 / 0.01852 | 13.9 / 7.6 |
| `scikit-learn__scikit-learn-14710` | 1/1 | 1/1 | 0 | 0.02402 / 0.03411 | 226.6 / 15.5 |
| `scikit-learn__scikit-learn-14894` | 1/1 | 1/1 | 0 | 0.01804 / 0.02619 | 14.4 / 13.5 |
| `sympy__sympy-13757` | 1/1 | 1/1 | 0 | 0.02495 / 0.02630 | 12.7 / 18.1 |
| `sympy__sympy-20801` | 1/1 | 1/1 | 0 | 0.01465 / 0.02579 | 10.9 / 16.3 |
| `sympy__sympy-24539` | 1/1 | 1/1 | 0 | 0.00726 / 0.01412 | 9.1 / 7.6 |
