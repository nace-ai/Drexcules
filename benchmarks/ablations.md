# Supplementary experiments

The [plan](experiments.toml) covers 1170 [additional attempts](experiments.csv). None count in the primary report. Terminal-Bench [stopped early](terminal.md). The Terminal-Bench stopping comparison covers the earlier candidate only. Every ratio includes the cost of failures and timeouts.

Passes, walks and receipts are totals. Cost, requests and tokens are means per attempt. Test share averages reported verifier fractions and gives the sample count in parentheses. Requests count HTTP attempts. Input tokens include cache reads. The walk and stop conditions change only the indicated flags on the same build. Previous uses the earlier Drexon build with its own defaults. Frozen is the `e5003e8` build. pi uses the same generator with its own agent loop.

Differences subtract the alternative from the named reference. Ratios use the listed alternative as denominator. Brackets are 95% paired task bootstrap intervals. They preserve all attempts for a sampled task. These are small diagnostic sets, especially the three long tasks. Paired runs can still differ in time of day, provider, load and cache state. A difference between builds can reflect multiple changes.

## Optional tree walk on the 36 original issues · Sonnet

Was there a tree walk result on the enabled run? We group both attempts by that observation. Unique passes count successes where the other setting on that build failed. S1 requests and HTTP 429s are totals. A flag can also change indexing and the local search path. The generator and decision model can give different replies on repeats, even without a walk. These groups help locate differences but cannot isolate a causal effect.

| Setting | Walk result | Passed | Unique passes | S1 requests | 429s | Mean $ | Mean s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | Yes | 4/5 | 0 | 52 | 0 | 0.02256 | 19.4 |
| With walk | Yes | 4/5 | 0 | 1217 | 44 | 0.03973 | 43.6 |
| Frozen | No | 27/31 | 2 | 261 | 16 | 0.02601 | 22.4 |
| With walk | No | 25/31 | 0 | 243 | 8 | 0.02450 | 21.8 |
| Candidate | Yes | 4/5 | 0 | 55 | 0 | 0.02566 | 22.8 |
| Candidate with walk | Yes | 4/5 | 0 | 1238 | 61 | 0.04132 | 45.6 |
| Candidate | No | 25/31 | 0 | 237 | 0 | 0.02366 | 22.0 |
| Candidate with walk | No | 28/31 | 3 | 267 | 0 | 0.02652 | 24.5 |


With walk uses `--walk`. Candidate with walk uses `--walk`.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | 31/36 | 33.73 | 0.02553 | 22.0 | 15.9 | 0.00088 | 0 | 36 | — |
| With walk | 29/36 | 30.27 | 0.02661 | 24.8 | 20.4 | 0.00279 | 5 | 33 | — |
| Candidate | 29/36 | 33.65 | 0.02394 | 22.1 | 18.7 | 0.00086 | 0 | 34 | — |
| Candidate with walk | 32/36 | 31.11 | 0.02857 | 27.5 | 24.5 | 0.00287 | 5 | 29 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | 8.7 | 3.7 | 21,992 | 3,150 | 25,373 | 914 | 19,967 | 0.02465 |
| With walk | 40.6 | 3.3 | 69,631 | 5,471 | 21,693 | 932 | 16,551 | 0.02383 |
| Candidate | 8.1 | 3.5 | 21,439 | 3,024 | 22,407 | 871 | 17,350 | 0.02308 |
| Candidate with walk | 41.8 | 3.7 | 71,755 | 5,613 | 26,058 | 1,020 | 20,683 | 0.02570 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Frozen | With walk | +5.6 [+0.0, +13.9] | +3.5 [-0.0, +7.0] | -4.1 [-14.6, +6.9] | -11.2 [-25.2, +3.3] |
| Frozen | Candidate | +5.6 [+0.0, +13.9] | +0.1 [-3.9, +3.9] | +6.6 [-4.9, +20.4] | -0.2 [-15.4, +23.0] |
| Candidate | Candidate with walk | -8.3 [-19.4, +0.0] | +2.5 [-1.8, +7.3] | -16.2 [-25.3, -5.4] | -19.6 [-30.8, -8.2] |

## Stopping confidence on 13 Verified issues · DeepSeek

0.5 uses `--done-sure 0.5`.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | 20/26 | 67.17 | 0.01145 | 80.4 | 71.4 | 0.00293 | 0 | 26 | — |
| 0.5 | 23/26 | 121.62 | 0.00727 | 57.3 | 52.3 | 0.00207 | 0 | 26 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | 25.3 | 21.7 | 73,287 | 7,235 | 466,167 | 11,184 | 424,231 | 0.00852 |
| 0.5 | 18.2 | 15.6 | 51,814 | 5,843 | 277,137 | 7,927 | 245,504 | 0.00520 |

We observed 564 generation starts at 0.90 and 406 at 0.50 (+158). Total wall time differed by +601.6 seconds. At 0.90, the work after the first rejection totaled 65 starts and 272.1 seconds. The two settings use fresh model calls. Earlier steps can diverge too.

Total model spend was $0.29774 at 0.90 and $0.18911 at 0.50. At 0.90, generations started after the first rejected stop cost $0.02810. Including Drex, the [request order](stopping.md#spending-after-a-rejected-stop) places that spend between $0.03768 and $0.04104. The lower setting can still require a final answer or more work.

Matched by issue and repetition, 0 passed only at 0.90 and 3 only at 0.50. Of the 3 pairs with different outcomes, 1 recorded a rejected stop at 0.90.

On the 0.90 setting, how much work followed the first [rejected stop](stopping.md)?
These are [trace totals](stopping.csv). Starts count generations launched by the controller.
The meter counts HTTP attempts, including retries. Later columns start at the first rejection.
Edits count attempts with a later successful direct edit or write to a submitted file outside
recognized test paths. This can include scratch files and miss changes made in a shell.
The grade is for the final patch. Time after rejection includes tests and other tools.

| Rejected | Pass | Starts | Later starts | Later s | Later edits |
| --- | --- | --- | --- | --- | --- |
| Yes | 15/18 | 468 | 65 | 272.1 | 3 |
| No | 5/8 | 96 | — | — | — |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Frozen | 0.5 | -11.5 [-23.1, +0.0] | -54.4 [-90.7, -28.8] | +57.4 [+15.5, +106.9] | +40.4 [+8.9, +81.3] |

## Stopping confidence replication on 13 Verified issues · DeepSeek

This [replication](stopping.md) uses two fresh attempts per setting and issue. Drexon uses the measured default of 0.90. Both settings use the same build. Only the confidence required to accept a stop changes. The first experiment with the frozen build used DeepSeek only.

0.5 uses `--done-sure 0.5`.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Drexon | 20/26 | 70.95 | 0.01084 | 72.7 | 66.0 | 0.00256 | 0 | 23 | — |
| 0.5 | 20/26 | 94.66 | 0.00813 | 56.2 | 48.8 | 0.00243 | 0 | 25 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Drexon | 21.5 | 17.1 | 64,089 | 6,571 | 296,934 | 11,387 | 263,537 | 0.00828 |
| 0.5 | 20.7 | 16.3 | 60,833 | 5,966 | 288,489 | 7,414 | 260,145 | 0.00569 |

We observed 445 generation starts at 0.90 and 425 at 0.50 (+20). Total wall time differed by +429.0 seconds. At 0.90, the work after the first rejection totaled 57 starts and 267.0 seconds. The two settings use fresh model calls. Earlier steps can diverge too.

Total model spend was $0.28187 at 0.90 and $0.21129 at 0.50. At 0.90, generations started after the first rejected stop cost $0.02297. Including Drex, the [request order](stopping.md#spending-after-a-rejected-stop) places that spend between $0.03215 and $0.03527. The lower setting can still require a final answer or more work.

Matched by issue and repetition, 1 passed only at 0.90 and 1 only at 0.50. Of the 2 pairs with different outcomes, 0 recorded a rejected stop at 0.90.

On the 0.90 setting, how much work followed the first [rejected stop](stopping.md)?
These are [trace totals](stopping.csv). Starts count generations launched by the controller.
The meter counts HTTP attempts, including retries. Later columns start at the first rejection.
Edits count attempts with a later successful direct edit or write to a submitted file outside
recognized test paths. This can include scratch files and miss changes made in a shell.
The grade is for the final patch. Time after rejection includes tests and other tools.

| Rejected | Pass | Starts | Later starts | Later s | Later edits |
| --- | --- | --- | --- | --- | --- |
| Yes | 14/18 | 331 | 57 | 267.0 | 1 |
| No | 6/8 | 114 | — | — | — |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Drexon | 0.5 | +0.0 [-11.5, +11.5] | -23.7 [-55.1, +2.2] | +33.4 [+1.5, +81.8] | +29.3 [+1.6, +70.5] |

## Stopping confidence replication on 13 Verified issues · Sonnet

This [replication](stopping.md) uses two fresh attempts per setting and issue. Drexon uses the measured default of 0.90. Both settings use the same build. Only the confidence required to accept a stop changes. The first experiment with the frozen build used DeepSeek only.

0.5 uses `--done-sure 0.5`.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Drexon | 21/26 | 25.67 | 0.03147 | 25.5 | 22.5 | 0.00111 | 0 | 19 | — |
| 0.5 | 21/26 | 25.87 | 0.03122 | 20.6 | 18.2 | 0.00101 | 0 | 22 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Drexon | 10.1 | 5.0 | 27,832 | 3,905 | 36,569 | 1,134 | 30,167 | 0.03036 |
| 0.5 | 9.0 | 4.7 | 25,178 | 3,685 | 35,322 | 1,058 | 28,612 | 0.03021 |

We observed 129 generation starts at 0.90 and 121 at 0.50 (+8). Total wall time differed by +126.7 seconds. At 0.90, the work after the first rejection totaled 15 starts and 76.7 seconds. The two settings use fresh model calls. Earlier steps can diverge too.

Total model spend was $0.81823 at 0.90 and $0.81164 at 0.50. At 0.90, generations started after the first rejected stop cost $0.05157. Including Drex, the [request order](stopping.md#spending-after-a-rejected-stop) places that spend between $0.05383 and $0.05539. The lower setting can still require a final answer or more work.

Matched by issue and repetition, 1 passed only at 0.90 and 1 only at 0.50. Of the 2 pairs with different outcomes, 1 recorded a rejected stop at 0.90.

On the 0.90 setting, how much work followed the first [rejected stop](stopping.md)?
These are [trace totals](stopping.csv). Starts count generations launched by the controller.
The meter counts HTTP attempts, including retries. Later columns start at the first rejection.
Edits count attempts with a later successful direct edit or write to a submitted file outside
recognized test paths. This can include scratch files and miss changes made in a shell.
The grade is for the final patch. Time after rejection includes tests and other tools.

| Rejected | Pass | Starts | Later starts | Later s | Later edits |
| --- | --- | --- | --- | --- | --- |
| Yes | 7/11 | 57 | 15 | 76.7 | 1 |
| No | 14/15 | 72 | — | — | — |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Drexon | 0.5 | +0.0 [-11.5, +11.5] | -0.2 [-6.6, +4.0] | +0.8 [-11.1, +15.0] | +23.7 [+1.8, +49.8] |

## System 1 diff review on two regressions and two comparison issues · Sonnet

Review uses `--review back`.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Drexon | 11/16 | 25.96 | 0.02648 | 22.0 | 17.7 | 0.00089 | 0 | 15 | — |
| Review | 13/16 | 19.84 | 0.04095 | 32.3 | 24.1 | 0.00121 | 0 | 12 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Drexon | 8.2 | 4.1 | 22,205 | 3,098 | 28,992 | 1,018 | 23,774 | 0.02559 |
| Review | 11.9 | 5.8 | 30,338 | 3,691 | 49,324 | 1,720 | 41,987 | 0.03974 |

The [plan](review.md) selected two regressions and two comparison issues after seeing the primary
grades. Each setting uses the same measured build and fresh attempts. The first two columns after
the issue give passes. The remaining columns count [events](review.csv) with review enabled.
Low means a score below 0.85. Later starts count generations launched after that score. Later edits
count successful direct edits or writes after it. Shell changes are outside that count. Runs can
diverge before the review, so a grade difference alone cannot establish that a review changed a fix.

| Issue | Default | Review | Scores | Low | Later starts | Later edits |
| --- | --- | --- | --- | --- | --- | --- |
| `django__django-15916` | 0/4 | 2/4 | 4 | 3 | 12 | 3 |
| `django__django-11749` | 4/4 | 4/4 | 4 | 0 | 0 | 0 |
| `matplotlib__matplotlib-24177` | 3/4 | 3/4 | 4 | 1 | 3 | 0 |
| `matplotlib__matplotlib-23314` | 4/4 | 4/4 | 4 | 0 | 0 | 0 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Drexon | Review | -12.5 [-37.5, +0.0] | +6.1 [-2.3, +18.6] | -35.3 [-51.0, -19.7] | -31.9 [-48.5, -10.8] |

## Candidate stopping policies, first two repetitions · DeepSeek

The candidate’s three alternatives ran three times per task. Only repetition three has separate controls on all four tasks. The first two compare a 0.50 threshold with disabling early exit (1.01) or asking for another step (Next). The third also includes the candidate’s 0.90 default, Previous and pi. No release run of this experiment completed.

Candidate 0.5 uses `--done-sure 0.5`. Candidate 1.01 uses `--done-sure 1.01`. Candidate Next uses `--end next`.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Candidate 0.5 | 4/8 | 36.23 | 0.01380 | 201.7 | 135.4 | 0.00260 | 0 | 8 | 0.914 (8) |
| Candidate 1.01 | 3/8 | 7.66 | 0.04895 | 306.9 | 212.5 | 0.00597 | 0 | 4 | 0.853 (8) |
| Candidate Next | 5/8 | 26.74 | 0.02338 | 254.6 | 262.1 | 0.00382 | 0 | 8 | 0.896 (8) |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Candidate 0.5 | 29.4 | 17.0 | 65,066 | 5,879 | 428,637 | 30,894 | 384,320 | 0.01120 |
| Candidate 1.01 | 62.1 | 36.2 | 149,347 | 12,612 | 1,786,950 | 62,848 | 1,639,968 | 0.04297 |
| Candidate Next | 40.2 | 22.6 | 95,399 | 7,926 | 859,996 | 42,774 | 776,096 | 0.01956 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Candidate 0.5 | Candidate 1.01 | +12.5 [+0.0, +37.5] | +28.6 [+4.7, +75.2] | -71.8 [-86.9, -5.4] | -34.3 [-75.6, +54.2] |
| Candidate 0.5 | Candidate Next | -12.5 [-37.5, +0.0] | +9.5 [-18.0, +36.3] | -41.0 [-59.0, -5.8] | -20.8 [-51.2, +6.9] |

## Candidate stopping policies, third repetition with controls · DeepSeek

The candidate’s three alternatives ran three times per task. Only repetition three has separate controls on all four tasks. The first two compare a 0.50 threshold with disabling early exit (1.01) or asking for another step (Next). The third also includes the candidate’s 0.90 default, Previous and pi. No release run of this experiment completed.

Candidate 0.5 uses `--done-sure 0.5`. Candidate 1.01 uses `--done-sure 1.01`. Candidate Next uses `--end next`.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Candidate | 2/4 | 35.06 | 0.01426 | 208.4 | 228.9 | 0.00257 | 0 | 4 | 0.878 (4) |
| Candidate 0.5 | 2/4 | 16.02 | 0.03122 | 243.2 | 281.6 | 0.00373 | 0 | 4 | 0.922 (4) |
| Candidate 1.01 | 2/4 | 21.94 | 0.02279 | 227.3 | 243.0 | 0.00407 | 0 | 1 | 0.876 (4) |
| Candidate Next | 1/4 | 12.08 | 0.02069 | 209.4 | 164.4 | 0.00408 | 0 | 3 | 0.860 (4) |
| Previous | 3/4 | 23.67 | 0.03168 | 272.6 | 286.9 | 0.00684 | 6 | 3 | 0.917 (4) |
| pi | 2/4 | 17.10 | 0.02924 | 384.1 | 347.7 | 0.00000 | 0 | 0 | 0.878 (4) |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Candidate | 30.5 | 17.2 | 64,128 | 6,032 | 522,064 | 31,684 | 473,120 | 0.01170 |
| Candidate 0.5 | 41.0 | 25.2 | 93,252 | 8,005 | 922,012 | 52,292 | 860,544 | 0.02749 |
| Candidate 1.01 | 46.8 | 28.5 | 101,800 | 8,965 | 968,192 | 47,091 | 903,296 | 0.01872 |
| Candidate Next | 40.2 | 24.5 | 102,080 | 8,556 | 799,155 | 43,668 | 738,688 | 0.01661 |
| Previous | 92.0 | 31.5 | 170,989 | 13,819 | 1,471,975 | 49,634 | 1,369,792 | 0.02484 |
| pi | 0.0 | 39.5 | 0 | 0 | 2,458,576 | 66,186 | 2,352,384 | 0.02924 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Candidate | Candidate 0.5 | +0.0 [-75.0, +75.0] | +19.0 [-47.8, +49.6] | -54.3 [-71.3, -2.3] | -14.3 [-33.5, +8.9] |
| Candidate | Candidate 1.01 | +0.0 [-75.0, +75.0] | +13.1 [-22.1, +49.6] | -37.4 [-73.2, -13.6] | -8.3 [-42.0, +7.6] |
| Candidate | Candidate Next | +25.0 [+0.0, +75.0] | +23.0 [+0.0, +56.0] | -31.1 [-44.2, -9.6] | -0.5 [-46.5, +110.9] |
| Candidate | Previous | -25.0 [-75.0, +0.0] | +11.4 [-48.3, +32.3] | -55.0 [-65.4, -33.5] | -23.5 [-47.3, +8.4] |
| Candidate | pi | +0.0 [+0.0, +0.0] | +18.0 [+0.0, +34.4] | -51.2 [-61.4, -38.7] | -45.7 [-68.2, -11.2] |

## Code location A with the original wording · DeepSeek

On the original wording, 31/45 pi attempts mentioned an installed pi package path in tool arguments. Of those, 10 missed the answer check.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | 45/45 | 999.32 | 0.00100 | 5.8 | 5.6 | 0.00048 | 0 | 0 | — |
| Previous | 45/45 | 434.47 | 0.00230 | 8.8 | 6.2 | 0.00169 | 17 | 0 | — |
| pi | 35/45 | 179.34 | 0.00434 | 13.5 | 11.9 | 0.00000 | 0 | 0 | — |
| Candidate | 43/45 | 856.34 | 0.00112 | 6.7 | 5.7 | 0.00051 | 0 | 0 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | 6.8 | 2.1 | 12,123 | 3,293 | 9,869 | 439 | 4,474 | 0.00052 |
| Previous | 44.7 | 2.2 | 42,146 | 4,651 | 11,392 | 512 | 4,628 | 0.00062 |
| pi | 0.0 | 8.8 | 0 | 0 | 171,904 | 2,347 | 131,823 | 0.00434 |
| Candidate | 7.2 | 2.4 | 12,863 | 3,141 | 11,867 | 488 | 5,618 | 0.00060 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Frozen | Previous | +0.0 [+0.0, +0.0] | +564.9 [+387.8, +694.1] | -56.5 [-66.6, -38.7] | -33.8 [-46.7, -13.3] |
| Frozen | pi | +22.2 [+6.7, +40.0] | +820.0 [+699.5, +955.7] | -76.9 [-81.5, -69.6] | -56.7 [-62.8, -48.5] |
| Frozen | Candidate | +4.4 [+0.0, +11.1] | +143.0 [-132.8, +381.7] | -10.3 [-29.2, +14.8] | -13.2 [-30.2, +5.9] |

## Code location A with the original wording · Sonnet

On the original wording, 21/45 pi attempts mentioned an installed pi package path in tool arguments. Of those, 18 missed the answer check.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | 45/45 | 67.28 | 0.01486 | 6.4 | 5.9 | 0.00039 | 0 | 0 | — |
| Previous | 45/45 | 63.82 | 0.01567 | 7.7 | 5.8 | 0.00117 | 10 | 0 | — |
| pi | 25/45 | 22.33 | 0.02488 | 10.7 | 8.5 | 0.00000 | 0 | 0 | — |
| Candidate | 45/45 | 65.01 | 0.01538 | 6.8 | 5.9 | 0.00039 | 0 | 0 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | 5.8 | 1.5 | 9,721 | 2,833 | 8,258 | 395 | 4,215 | 0.01447 |
| Previous | 30.5 | 1.2 | 29,223 | 3,283 | 7,708 | 358 | 3,477 | 0.01450 |
| pi | 0.0 | 4.5 | 0 | 0 | 23,391 | 829 | 17,450 | 0.02488 |
| Candidate | 5.9 | 1.6 | 9,819 | 2,601 | 8,926 | 416 | 4,783 | 0.01499 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Frozen | Previous | +0.0 [+0.0, +0.0] | +3.5 [-5.7, +12.3] | -5.1 [-17.3, +8.9] | -16.9 [-36.0, +10.2] |
| Frozen | pi | +44.4 [+22.2, +66.7] | +45.0 [+28.3, +57.2] | -40.3 [-55.6, -15.1] | -40.6 [-57.1, -18.3] |
| Frozen | Candidate | +0.0 [+0.0, +0.0] | +2.3 [-5.1, +11.1] | -3.4 [-16.1, +7.5] | -6.4 [-15.8, +3.4] |

## Keeping full context on three long tasks · DeepSeek

We chose five tasks with a live DeepSeek compaction in both Previous and Candidate before the release runs. Three completed both settings before the cutoff. Both settings use fresh runs. The model can take a different path and never reach the threshold. All attempts count.

Keep full context uses `--forget-above 0`.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | 0/3 | 0.00 | 0.07897 | 763.0 | 605.0 | 0.01183 | 0 | 2 | 0.833 (3) |
| Keep full context | 1/3 | 9.88 | 0.03373 | 356.8 | 346.0 | 0.00691 | 0 | 1 | 0.861 (3) |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | 106.0 | 57.3 | 295,737 | 16,117 | 3,158,747 | 107,027 | 2,843,744 | 0.06714 |
| Keep full context | 49.0 | 27.3 | 172,630 | 7,760 | 1,101,341 | 83,789 | 976,725 | 0.02682 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Frozen | Keep full context | -33.3 [-100.0, +0.0] | -9.9 [-41.9, +0.0] | +134.1 [-23.1, +514.4] | +113.8 [-0.1, +303.3] |

## Reproduce before editing on ten Verified issues · Sonnet

We compared [the control](https://github.com/nace-ai/Drexon/commit/ae661c01655c3a383ab3416c369ae77f63acf8fc) and [one extra instruction](https://github.com/nace-ai/Drexon/commit/73e42b0ba4983bcbc6744400efc8c8e1c2e8c684) in the first scheduled generation. The cue asks for a focused check before and after editing. The ten issues are the cases from the original 49 with an explicit request for both steps, a parseable Python example containing a call, and no Python traceback. The original instruction required a traceback and an import statement. These are development cases.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Control | 13/20 | 20.31 | 0.03200 | 24.6 | 21.1 | 0.00111 | 0 | 14 | — |
| Before and after | 14/20 | 18.66 | 0.03750 | 35.3 | 25.5 | 0.00137 | 0 | 17 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Control | 10.1 | 4.7 | 27,698 | 3,923 | 33,563 | 1,193 | 27,057 | 0.03089 |
| Before and after | 12.5 | 5.3 | 34,201 | 4,295 | 42,561 | 1,485 | 35,463 | 0.03614 |

Each column counts [attempts](relay.csv). Cue means the extra instruction appeared in
a generation. Edit requires a successful direct edit or write to a submitted non-test file.
Relay counts completed bash calls mentioning `swe-exec`, including failed checks.
Before requires a result before the first edit is scheduled. After requires a new
call scheduled after the last edit ends. Calls in the same batch are scheduled together
even if execution is serialized. Shell edits and unobserved calls can escape
this [audit](relay.py). Both establishes ordering only. The two commands can test
different things and neither need reproduce the bug.

| Build | Attempts | Cue | Edit | Relay | Before | After | Both |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Control | 20 | 0 | 14 | 20 | 2 | 9 | 2 |
| Before and after | 20 | 20 | 12 | 20 | 9 | 8 | 6 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Before and after | Control | +5.0 [+0.0, +15.0] | -1.6 [-6.2, +3.5] | +17.2 [-1.5, +35.4] | +43.1 [+9.9, +88.3] |

## Two more attempts on the Matplotlib regression · Sonnet

Matplotlib 24177 regressed during development. We reserved two further attempts per setting on this issue alone. We keep them separate from the ten-issue comparison. Repeats on one case cannot estimate variation across issues.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Control | 1/2 | 11.74 | 0.04259 | 32.1 | 32.1 | 0.00114 | 0 | 2 | — |
| Before and after | 1/2 | 12.77 | 0.03914 | 30.5 | 30.5 | 0.00107 | 0 | 2 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Control | 9.5 | 6.5 | 28,428 | 3,560 | 56,926 | 1,774 | 49,416 | 0.04145 |
| Before and after | 8.5 | 5.0 | 26,650 | 3,492 | 43,948 | 1,536 | 36,312 | 0.03808 |

Each column counts [attempts](relay.csv). Cue means the extra instruction appeared in
a generation. Edit requires a successful direct edit or write to a submitted non-test file.
Relay counts completed bash calls mentioning `swe-exec`, including failed checks.
Before requires a result before the first edit is scheduled. After requires a new
call scheduled after the last edit ends. Calls in the same batch are scheduled together
even if execution is serialized. Shell edits and unobserved calls can escape
this [audit](relay.py). Both establishes ordering only. The two commands can test
different things and neither need reproduce the bug.

| Build | Attempts | Cue | Edit | Relay | Before | After | Both |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Control | 2 | 0 | 2 | 2 | 1 | 0 | 0 |
| Before and after | 2 | 2 | 2 | 2 | 2 | 1 | 1 |

## Batch short text matches with a move on all company drive tasks · DeepSeek

[Separate request](https://github.com/nace-ai/Drexon/commit/8aab5c4776e55e52323d67d5bd35033647ad3a57) and [Batched](https://github.com/nace-ai/Drexon/commit/a3fe32d2341663c268431d597585097f130c8608) differ only in when short plain-text matches are ranked. The latter can ask up to four relevance questions alongside the next move. Both use the same 104-file drive.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Separate request | 46/46 | 1,246.49 | 0.00080 | 8.0 | 6.7 | 0.00036 | 0 | 10 | — |
| Batched | 46/46 | 1,094.89 | 0.00091 | 7.8 | 6.7 | 0.00038 | 0 | 11 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Separate request | 7.2 | 2.9 | 9,101 | 1,569 | 12,257 | 596 | 8,362 | 0.00044 |
| Batched | 6.4 | 3.2 | 9,395 | 1,640 | 12,904 | 589 | 8,334 | 0.00054 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Batched | Separate request | +0.0 [+0.0, +0.0] | -151.6 [-353.9, +17.8] | +13.8 [-1.6, +33.0] | -1.8 [-13.3, +9.3] |

## Batch short text matches with a move on all company drive tasks · Sonnet

[Separate request](https://github.com/nace-ai/Drexon/commit/8aab5c4776e55e52323d67d5bd35033647ad3a57) and [Batched](https://github.com/nace-ai/Drexon/commit/a3fe32d2341663c268431d597585097f130c8608) differ only in when short plain-text matches are ranked. The latter can ask up to four relevance questions alongside the next move. Both use the same 104-file drive.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Separate request | 46/46 | 105.46 | 0.00948 | 7.4 | 6.9 | 0.00030 | 0 | 16 | — |
| Batched | 46/46 | 100.76 | 0.00992 | 7.5 | 6.7 | 0.00031 | 0 | 14 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Separate request | 6.6 | 1.9 | 7,556 | 1,464 | 8,201 | 350 | 6,174 | 0.00918 |
| Batched | 5.7 | 1.9 | 7,739 | 1,497 | 8,712 | 379 | 6,647 | 0.00962 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Batched | Separate request | +0.0 [+0.0, +0.0] | -4.7 [-16.4, +8.1] | +4.7 [-7.7, +16.7] | +0.8 [-6.6, +9.1] |

## Questions requiring facts from notes · DeepSeek

[Separate request](https://github.com/nace-ai/Drexon/commit/8aab5c4776e55e52323d67d5bd35033647ad3a57) and [Batched](https://github.com/nace-ai/Drexon/commit/a3fe32d2341663c268431d597585097f130c8608) differ only in when short plain-text matches are ranked. The latter can ask up to four relevance questions alongside the next move. Both use the same 104-file drive.
These six extra cases use simple [answer fragments](experiments.toml) and can accept a wrong explanation. They test specifically for loss of evidence from notes.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Separate request | 6/6 | 5,396.42 | 0.00019 | 2.6 | 2.5 | 0.00010 | 0 | 0 | — |
| Batched | 6/6 | 4,653.91 | 0.00021 | 2.5 | 2.2 | 0.00012 | 0 | 0 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Separate request | 3.0 | 1.2 | 2,487 | 597 | 2,630 | 112 | 1,835 | 0.00009 |
| Batched | 2.5 | 1.2 | 3,046 | 742 | 2,664 | 77 | 1,685 | 0.00009 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Batched | Separate request | +0.0 [+0.0, +0.0] | -742.5 [-2063.1, +1201.4] | +16.0 [-18.8, +58.7] | -2.5 [-25.8, +23.9] |

## Questions requiring facts from notes · Sonnet

[Separate request](https://github.com/nace-ai/Drexon/commit/8aab5c4776e55e52323d67d5bd35033647ad3a57) and [Batched](https://github.com/nace-ai/Drexon/commit/a3fe32d2341663c268431d597585097f130c8608) differ only in when short plain-text matches are ranked. The latter can ask up to four relevance questions alongside the next move. Both use the same 104-file drive.
These six extra cases use simple [answer fragments](experiments.toml) and can accept a wrong explanation. They test specifically for loss of evidence from notes.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Separate request | 6/6 | 386.26 | 0.00259 | 3.2 | 3.2 | 0.00010 | 0 | 0 | — |
| Batched | 6/6 | 391.67 | 0.00255 | 2.4 | 2.2 | 0.00010 | 0 | 0 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Separate request | 3.0 | 1.0 | 2,502 | 596 | 3,028 | 81 | 2,454 | 0.00249 |
| Batched | 2.2 | 1.0 | 2,463 | 653 | 3,032 | 76 | 2,454 | 0.00245 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Batched | Separate request | +0.0 [+0.0, +0.0] | +5.4 [-56.9, +42.5] | -1.4 [-11.7, +13.7] | -22.9 [-33.0, -13.4] |

## Check an adjacent case in the same reproduction · DeepSeek

Compared with [the control](https://github.com/nace-ai/Drexon/commit/761ab2310fe0bae36c034b5188d919adf78fced7), [the new cue](https://github.com/nace-ai/Drexon/commit/8faae60e77b8ab82cf7fb219f59cf4098b173d6e) asks the generator to find where the first incorrect value appears and include one nearby input in a requested reproduction. These are all eight of the 13 additional issues with explicit instructions for a before and after check and edge cases but no qualifying Python example. Earlier failures informed this change. The two builds share the same test protections.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Control | 10/16 | 51.32 | 0.01218 | 77.8 | 57.5 | 0.00267 | 0 | 16 | — |
| Before and after | 9/16 | 45.74 | 0.01230 | 88.0 | 63.4 | 0.00292 | 0 | 15 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Control | 22.6 | 17.9 | 66,752 | 6,326 | 385,399 | 9,898 | 348,704 | 0.00951 |
| Before and after | 24.6 | 20.4 | 72,901 | 6,918 | 403,975 | 10,191 | 363,240 | 0.00938 |

Each column counts [attempts](relay.csv). Cue means the extra instruction appeared in
a generation. Edit requires a successful direct edit or write to a submitted non-test file.
Relay counts completed bash calls mentioning `swe-exec`, including failed checks.
Before requires a result before the first edit is scheduled. After requires a new
call scheduled after the last edit ends. Calls in the same batch are scheduled together
even if execution is serialized. Shell edits and unobserved calls can escape
this [audit](relay.py). Both establishes ordering only. The two commands can test
different things and neither need reproduce the bug.

| Build | Attempts | Cue | Edit | Relay | Before | After | Both |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Control | 16 | 0 | 16 | 16 | 12 | 16 | 12 |
| Before and after | 16 | 16 | 16 | 16 | 13 | 16 | 13 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Before and after | Control | -6.2 [-18.8, +0.0] | -5.6 [-44.3, +6.6] | +1.0 [-21.6, +46.9] | +13.2 [-7.8, +41.5] |

## Check an adjacent case in the same reproduction · Sonnet

Compared with [the control](https://github.com/nace-ai/Drexon/commit/761ab2310fe0bae36c034b5188d919adf78fced7), [the new cue](https://github.com/nace-ai/Drexon/commit/8faae60e77b8ab82cf7fb219f59cf4098b173d6e) asks the generator to find where the first incorrect value appears and include one nearby input in a requested reproduction. These are all eight of the 13 additional issues with explicit instructions for a before and after check and edge cases but no qualifying Python example. Earlier failures informed this change. The two builds share the same test protections.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Control | 13/16 | 24.94 | 0.03257 | 23.6 | 19.9 | 0.00103 | 0 | 13 | — |
| Before and after | 12/16 | 20.30 | 0.03694 | 33.5 | 28.5 | 0.00121 | 0 | 13 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Control | 9.6 | 4.8 | 25,804 | 3,718 | 34,293 | 1,181 | 27,499 | 0.03154 |
| Before and after | 11.5 | 5.1 | 30,204 | 3,983 | 39,753 | 1,473 | 32,658 | 0.03573 |

Each column counts [attempts](relay.csv). Cue means the extra instruction appeared in
a generation. Edit requires a successful direct edit or write to a submitted non-test file.
Relay counts completed bash calls mentioning `swe-exec`, including failed checks.
Before requires a result before the first edit is scheduled. After requires a new
call scheduled after the last edit ends. Calls in the same batch are scheduled together
even if execution is serialized. Shell edits and unobserved calls can escape
this [audit](relay.py). Both establishes ordering only. The two commands can test
different things and neither need reproduce the bug.

| Build | Attempts | Cue | Edit | Relay | Before | After | Both |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Control | 16 | 0 | 15 | 16 | 0 | 12 | 0 |
| Before and after | 16 | 16 | 14 | 16 | 10 | 12 | 9 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Before and after | Control | -6.2 [-18.8, +0.0] | -4.6 [-12.5, +0.5] | +13.4 [-8.3, +42.0] | +42.0 [+1.8, +97.8] |

## Recognize named calls in 13 original issues · Sonnet

[The control](https://github.com/nace-ai/Drexon/commit/b777f645e814e77640bce8cea4668760b61f2261) treated any substring of pasted code as a code mention. [Named calls](https://github.com/nace-ai/Drexon/commit/4f7b3b8b229444cfbe9c4aab0b0569a760f46a1b) matches complete identifiers there and gives extra weight to function calls in the first line. We selected all issues in this panel whose ordered search terms or weights changed. This tests the two changes together. The issues were previously inspected. [Local ranking](README.md#which-search-terms-help) separates the rules before any model calls.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Substring | 24/26 | 38.32 | 0.02409 | 17.5 | 16.1 | 0.00074 | 0 | 24 | — |
| Named calls | 25/26 | 41.41 | 0.02322 | 18.2 | 15.5 | 0.00076 | 0 | 22 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Substring | 6.8 | 3.7 | 18,442 | 2,513 | 22,600 | 870 | 17,437 | 0.02335 |
| Named calls | 7.1 | 3.5 | 19,020 | 2,527 | 22,640 | 850 | 17,764 | 0.02246 |


The ordered [opening excerpts](openings.csv) differed in 7/26 matched attempts.
A selection ID stands for a sequence of paths and line ranges on one issue. Zero means no excerpts.
We stop at the first generation. File and line hits use the [reference patch](verified.md#did-the-first-lookup-reach-the-reference-change) after grading.
Repeat changes count issues where the same build showed different ranges across its two attempts.
Variation within a build also affects between-build comparisons. A line hit alone cannot establish the cause of a pass.

| Build | Attempts | Repeat changes | File | Line | Pass after line hit | Pass after miss |
| --- | --- | --- | --- | --- | --- | --- |
| Substring | 26 | 1/13 | 22 | 16 | 14/16 | 10/10 |
| Named calls | 26 | 4/13 | 22 | 19 | 18/19 | 7/7 |

The pairs below share an issue, generator and repetition number. Even with identical opening
ranges the decisions, later searches and generated output can differ. Grouping by the observed
ranges is a diagnostic after the run. It cannot isolate a causal effect.

| Opening ranges | Build | Pass | Total USD | Total s | S1 calls | S2 calls |
| --- | --- | --- | --- | --- | --- | --- |
| Same | Substring | 17/19 | 0.46161 | 347.5 | 136 | 74 |
| Same | Named calls | 18/19 | 0.44917 | 364.5 | 134 | 73 |
| Different | Substring | 7/7 | 0.16466 | 107.5 | 42 | 21 |
| Different | Named calls | 7/7 | 0.15458 | 107.8 | 51 | 17 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Substring | Named calls | -3.8 [-11.5, +0.0] | -3.1 [-10.7, +1.6] | +3.7 [-8.8, +22.3] | -3.7 [-18.6, +15.9] |

## Recognize named calls in 7 harder search issues · DeepSeek

[The control](https://github.com/nace-ai/Drexon/commit/b777f645e814e77640bce8cea4668760b61f2261) treated any substring of pasted code as a code mention. [Named calls](https://github.com/nace-ai/Drexon/commit/4f7b3b8b229444cfbe9c4aab0b0569a760f46a1b) matches complete identifiers there and gives extra weight to function calls in the first line. We selected all issues in this panel whose ordered search terms or weights changed. This tests the two changes together. The issues were previously inspected. [Local ranking](README.md#which-search-terms-help) separates the rules before any model calls.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Substring | 8/14 | 51.31 | 0.01114 | 87.8 | 79.9 | 0.00345 | 0 | 13 | — |
| Named calls | 9/14 | 53.84 | 0.01194 | 91.8 | 68.3 | 0.00355 | 0 | 13 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Substring | 27.9 | 22.5 | 86,292 | 7,559 | 490,168 | 12,653 | 447,067 | 0.00768 |
| Named calls | 29.4 | 25.0 | 88,842 | 7,695 | 570,143 | 13,884 | 525,239 | 0.00839 |


The ordered [opening excerpts](openings.csv) differed in 8/14 matched attempts.
A selection ID stands for a sequence of paths and line ranges on one issue. Zero means no excerpts.
We stop at the first generation. File and line hits use the [reference patch](verified.md#did-the-first-lookup-reach-the-reference-change) after grading.
Repeat changes count issues where the same build showed different ranges across its two attempts.
Variation within a build also affects between-build comparisons. A line hit alone cannot establish the cause of a pass.

| Build | Attempts | Repeat changes | File | Line | Pass after line hit | Pass after miss |
| --- | --- | --- | --- | --- | --- | --- |
| Substring | 14 | 1/7 | 8 | 2 | 0/2 | 8/12 |
| Named calls | 14 | 2/7 | 8 | 7 | 6/7 | 3/7 |

The pairs below share an issue, generator and repetition number. Even with identical opening
ranges the decisions, later searches and generated output can differ. Grouping by the observed
ranges is a diagnostic after the run. It cannot isolate a causal effect.

| Opening ranges | Build | Pass | Total USD | Total s | S1 calls | S2 calls |
| --- | --- | --- | --- | --- | --- | --- |
| Same | Substring | 1/6 | 0.07196 | 572.7 | 185 | 142 |
| Same | Named calls | 1/6 | 0.09856 | 780.5 | 234 | 203 |
| Different | Substring | 7/8 | 0.08395 | 656.3 | 206 | 173 |
| Different | Named calls | 8/8 | 0.06859 | 505.1 | 177 | 147 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Substring | Named calls | -7.1 [-21.4, +0.0] | -2.5 [-35.4, +31.6] | -6.7 [-42.2, +48.2] | -4.4 [-29.9, +37.0] |

## Recognize named calls in 7 harder search issues · Sonnet

[The control](https://github.com/nace-ai/Drexon/commit/b777f645e814e77640bce8cea4668760b61f2261) treated any substring of pasted code as a code mention. [Named calls](https://github.com/nace-ai/Drexon/commit/4f7b3b8b229444cfbe9c4aab0b0569a760f46a1b) matches complete identifiers there and gives extra weight to function calls in the first line. We selected all issues in this panel whose ordered search terms or weights changed. This tests the two changes together. The issues were previously inspected. [Local ranking](README.md#which-search-terms-help) separates the rules before any model calls.

| Setting | Passed | Passes/$ | $ | Mean s | Median s | Drex $ | Walks | Receipts | Test share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Substring | 10/14 | 22.88 | 0.03122 | 22.8 | 18.6 | 0.00106 | 0 | 12 | — |
| Named calls | 10/14 | 22.99 | 0.03107 | 22.9 | 18.7 | 0.00105 | 0 | 14 | — |

| Setting | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out | Cached input | S2 $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Substring | 9.2 | 4.4 | 26,564 | 3,748 | 33,256 | 1,139 | 26,819 | 0.03016 |
| Named calls | 9.3 | 4.8 | 26,242 | 3,285 | 35,348 | 1,110 | 28,935 | 0.03002 |


The ordered [opening excerpts](openings.csv) differed in 9/14 matched attempts.
A selection ID stands for a sequence of paths and line ranges on one issue. Zero means no excerpts.
We stop at the first generation. File and line hits use the [reference patch](verified.md#did-the-first-lookup-reach-the-reference-change) after grading.
Repeat changes count issues where the same build showed different ranges across its two attempts.
Variation within a build also affects between-build comparisons. A line hit alone cannot establish the cause of a pass.

| Build | Attempts | Repeat changes | File | Line | Pass after line hit | Pass after miss |
| --- | --- | --- | --- | --- | --- | --- |
| Substring | 14 | 2/7 | 7 | 2 | 2/2 | 8/12 |
| Named calls | 14 | 1/7 | 8 | 6 | 3/6 | 7/8 |

The pairs below share an issue, generator and repetition number. Even with identical opening
ranges the decisions, later searches and generated output can differ. Grouping by the observed
ranges is a diagnostic after the run. It cannot isolate a causal effect.

| Opening ranges | Build | Pass | Total USD | Total s | S1 calls | S2 calls |
| --- | --- | --- | --- | --- | --- | --- |
| Same | Substring | 3/5 | 0.18890 | 120.6 | 33 | 24 |
| Same | Named calls | 4/5 | 0.19479 | 143.5 | 39 | 26 |
| Different | Substring | 7/9 | 0.24817 | 198.4 | 96 | 38 |
| Different | Named calls | 6/9 | 0.24019 | 177.3 | 91 | 41 |

| Reference | Alternative | Pass Δ (points) | Passes/$ Δ | Cost Δ (%) | Time Δ (%) |
| --- | --- | --- | --- | --- | --- |
| Substring | Named calls | +0.0 [-21.4, +21.4] | -0.1 [-4.8, +8.7] | +0.5 [-6.1, +9.4] | -0.6 [-18.3, +30.3] |
