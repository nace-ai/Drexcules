# Development experiments

These 1,200 attempts were used to debug behavior or compare alternatives. They are excluded from the primary results. Tasks were chosen as problems surfaced. Repeated attempts at one task share the same instructions and tests. The sets overlap, so adding the wins across experiments would overstate the evidence.

The [retrospective task list](pilots.toml) and [trial data](pilots.csv) include failures and discarded variants. See the [builds](variants/builds.toml) for each revision, patch and command flag. Cost in USD, latency in seconds, physical requests and tokens are per-attempt means except for the median column. Cost includes both systems. Provider load and cache state varied between runs. Small differences can occur even when running the same code twice.

To check all package hashes from a full Git clone run `python benchmarks/variants/restore.py`. To recreate one source tree run `python benchmarks/variants/restore.py labels /tmp/callosum-labels` with a new destination. Use the additional flags printed for that build. See the [reproduction guide](reproduce.md) for runner details and data availability.

Early Terminal-Bench pilots ran before a submitted-directory permissions problem was found. One verifier also timed out. Their raw scores appear for audit only. Use the fresh [main runs](measurements.md) for task performance.

## Using the requested verification environment

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet | `v1` | 6/6 | 27.62 | 0.03620 | 21.3 | 21.1 | 9.0 | 4.3 | 22,892 | 3,038 | 38,738 | 809 |
| Sonnet | `envfix` | 6/6 | 59.21 | 0.01689 | 17.3 | 16.6 | 6.3 | 3.5 | 16,274 | 2,424 | 16,204 | 652 |

## Opening a small named directory

**Grading uncertain.** Do not use these outcomes to infer an effect on success.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `v1` | 0/2 | 0.00 | 0.01494 | 187.3 | 187.3 | 25.0 | 18.0 | 56,452 | 5,158 | 597,490 | 46,348 |
| DeepSeek | `folder` | 0/2 | 0.00 | 0.01552 | 218.8 | 218.8 | 27.5 | 20.0 | 60,188 | 4,840 | 597,454 | 54,488 |
| Sonnet | `v1` | 0/2 | 0.00 | 0.05793 | 31.3 | 31.3 | 15.5 | 7.5 | 33,600 | 3,892 | 63,758 | 3,006 |
| Sonnet | `folder` | 0/2 | 0.00 | 0.07574 | 39.4 | 39.4 | 16.0 | 8.5 | 32,020 | 2,900 | 85,175 | 4,281 |

## Running checks in projects with a lockfile

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `scope` | 6/6 | 424.74 | 0.00235 | 16.6 | 15.0 | 12.7 | 6.5 | 26,186 | 3,660 | 39,614 | 966 |
| DeepSeek | `uvcheck` | 5/6 | 347.73 | 0.00240 | 17.9 | 18.3 | 10.5 | 4.7 | 22,557 | 3,377 | 26,068 | 1,319 |
| Sonnet | `scope` | 6/6 | 44.53 | 0.02246 | 18.2 | 18.7 | 9.7 | 3.7 | 18,883 | 2,937 | 22,294 | 704 |
| Sonnet | `uvcheck` | 6/6 | 45.71 | 0.02187 | 19.2 | 18.1 | 9.7 | 3.3 | 19,945 | 3,131 | 21,956 | 702 |

## Prompting for a complete edit and behavior check

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `focus` | 11/12 | 557.67 | 0.00164 | 14.0 | 11.1 | 8.9 | 4.2 | 20,159 | 3,096 | 21,881 | 830 |
| DeepSeek | `cues` | 11/12 | 615.51 | 0.00149 | 18.9 | 11.3 | 8.1 | 3.7 | 18,491 | 2,860 | 18,449 | 832 |

## Following a new flag to its consumer

All repetitions concern **one** Python task. A correct solution must connect the argument parser to the existing behavior.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `brief` | 2/6 | 192.07 | 0.00174 | 18.9 | 18.1 | 10.2 | 4.5 | 20,328 | 3,393 | 27,789 | 1,106 |
| DeepSeek | `wire` | 6/6 | 589.98 | 0.00169 | 19.4 | 19.6 | 9.5 | 4.8 | 19,441 | 3,188 | 27,306 | 1,411 |

## Comparing matching page windows in one decision

These questions include two edits. Both touch spreadsheets and were investigated again below.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `longdoc` | 27/27 | 971.33 | 0.00103 | 9.0 | 8.1 | 10.1 | 3.0 | 13,897 | 2,040 | 11,532 | 621 |
| DeepSeek | `excerpts` | 27/27 | 1,034.83 | 0.00097 | 9.5 | 7.5 | 8.3 | 3.8 | 10,264 | 1,748 | 15,970 | 699 |
| Sonnet | `longdoc` | 27/27 | 81.85 | 0.01222 | 9.5 | 8.6 | 9.6 | 2.3 | 12,432 | 1,888 | 10,502 | 465 |
| Sonnet | `excerpts` | 25/27 | 67.63 | 0.01369 | 9.8 | 7.3 | 8.3 | 2.4 | 8,978 | 1,661 | 11,915 | 484 |

## Asking for a check across changed modules

**Grading uncertain.** Do not use these outcomes to infer an effect on success.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet | `wire` | 0/9 | 0.00 | 0.05113 | 36.5 | 29.3 | 11.6 | 4.8 | 24,436 | 2,538 | 39,262 | 3,308 |
| Sonnet | `proof` | 0/9 | 0.00 | 0.04476 | 30.6 | 27.2 | 12.2 | 5.4 | 24,635 | 2,617 | 45,803 | 2,896 |

## Asking for interaction evidence on an uncertain stop

**Grading uncertain.** Do not use these outcomes to infer an effect on success.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet | `highev` | 0/6 | 0.00 | 0.07036 | 67.0 | 66.2 | 21.5 | 7.7 | 38,365 | 3,909 | 74,993 | 4,380 |
| Sonnet | `anyev` | 0/6 | 0.00 | 0.06094 | 53.7 | 54.3 | 19.7 | 6.0 | 32,127 | 3,659 | 51,887 | 3,835 |

## Reading definitions behind called imports

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `aux` | 30/30 | 967.03 | 0.00103 | 5.8 | 5.5 | 6.9 | 2.2 | 12,215 | 3,124 | 10,556 | 399 |
| DeepSeek | `nav` | 30/30 | 962.66 | 0.00104 | 5.6 | 5.4 | 6.7 | 2.0 | 11,908 | 3,126 | 9,327 | 411 |

## Focusing the query and bounding definition reads

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet | `nav` | 6/8 | 21.58 | 0.03476 | 25.2 | 24.3 | 11.1 | 4.2 | 31,045 | 4,656 | 35,988 | 1,241 |
| Sonnet | `guided` | 6/8 | 23.82 | 0.03149 | 24.7 | 19.8 | 10.8 | 4.0 | 29,384 | 4,443 | 30,726 | 1,163 |

## Editing one spreadsheet cell with a receipt, hints and row labels

The four builds were run in stages. The first adds an exact cell editor, the next suggests it when relevant and the last uses sheet labels to disambiguate repeated values.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `metered` | 18/18 | 588.05 | 0.00170 | 15.3 | 15.1 | 12.4 | 5.3 | 18,406 | 2,293 | 26,359 | 1,319 |
| DeepSeek | `cells` | 17/18 | 812.81 | 0.00116 | 13.1 | 10.1 | 9.9 | 3.7 | 13,196 | 1,954 | 14,954 | 892 |
| DeepSeek | `cellcue` | 17/18 | 774.95 | 0.00122 | 15.4 | 10.0 | 9.9 | 3.9 | 13,188 | 1,956 | 17,746 | 981 |
| DeepSeek | `labels` | 18/18 | 1,237.37 | 0.00081 | 10.0 | 6.1 | 7.1 | 2.4 | 8,598 | 1,581 | 9,922 | 584 |
| Sonnet | `metered` | 18/18 | 79.33 | 0.01261 | 10.2 | 9.6 | 9.2 | 2.9 | 10,296 | 1,802 | 11,644 | 606 |
| Sonnet | `cells` | 16/18 | 83.32 | 0.01067 | 8.4 | 8.2 | 7.8 | 2.4 | 8,678 | 1,589 | 10,182 | 452 |
| Sonnet | `cellcue` | 18/18 | 112.21 | 0.00891 | 7.2 | 5.7 | 6.2 | 1.6 | 6,774 | 1,403 | 6,403 | 403 |
| Sonnet | `labels` | 18/18 | 161.79 | 0.00618 | 5.0 | 4.7 | 5.3 | 1.0 | 5,790 | 1,261 | 3,757 | 200 |

## Requesting file and symbol citations for imported helpers

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `v2` | 21/24 | 982.71 | 0.00089 | 6.3 | 5.7 | 6.4 | 2.0 | 11,049 | 3,082 | 9,369 | 394 |
| DeepSeek | `cite` | 24/24 | 1,194.48 | 0.00084 | 5.6 | 5.5 | 6.0 | 1.7 | 10,354 | 2,910 | 7,546 | 439 |
| Sonnet | `v2` | 22/24 | 68.04 | 0.01347 | 5.8 | 5.4 | 5.5 | 1.3 | 9,001 | 2,691 | 7,502 | 322 |
| Sonnet | `cite` | 24/24 | 72.56 | 0.01378 | 6.4 | 5.8 | 5.4 | 1.3 | 8,975 | 2,670 | 7,507 | 356 |

## Two runs of the same build

An overlay did not apply. Both labels have the same source digest and flags. This is a repeatability check. The next experiment applies and verifies the change.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet | `v3` | 10/12 | 21.59 | 0.03861 | 27.2 | 27.1 | 11.2 | 5.9 | 31,542 | 4,440 | 51,341 | 1,331 |
| Sonnet | `spelling` | 10/12 | 21.79 | 0.03825 | 27.7 | 25.6 | 11.6 | 6.2 | 32,920 | 4,521 | 51,485 | 1,392 |

## Matching bare filenames with exact case

Six issue texts contain unquoted words that match a different filename on a case-insensitive filesystem.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet | `v3` | 8/12 | 21.53 | 0.03096 | 21.3 | 21.7 | 9.4 | 5.0 | 27,167 | 4,058 | 38,319 | 1,001 |
| Sonnet | `exactcase` | 8/12 | 21.41 | 0.03114 | 23.0 | 21.9 | 10.0 | 5.4 | 27,606 | 4,154 | 38,899 | 1,144 |

## Reminding the generator about a required test runner

These were the first four cases in the uncertain search panel. The extra reminder applies when a custom test runner is named in the request.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `v3` | 7/8 | 122.28 | 0.00716 | 63.5 | 52.1 | 20.6 | 17.5 | 61,221 | 5,922 | 239,555 | 9,250 |
| DeepSeek | `runner` | 7/8 | 100.12 | 0.00874 | 81.6 | 72.5 | 21.0 | 16.9 | 65,958 | 6,156 | 317,136 | 13,462 |

## Restricting the loop to inspection

Both builds ran on the same 26 code questions. Only `inspect` disables writing files and running commands.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `viewing` | 26/26 | 1,087.44 | 0.00092 | 6.1 | 5.8 | 6.9 | 2.0 | 12,498 | 3,180 | 8,599 | 454 |
| DeepSeek | `inspect` | 26/26 | 842.67 | 0.00119 | 7.5 | 7.0 | 6.8 | 2.7 | 11,473 | 2,683 | 12,293 | 806 |
| Sonnet | `viewing` | 26/26 | 74.85 | 0.01336 | 6.6 | 5.8 | 6.0 | 1.3 | 9,485 | 2,648 | 7,122 | 360 |
| Sonnet | `inspect` | 26/26 | 69.71 | 0.01435 | 7.0 | 6.1 | 5.8 | 1.3 | 8,870 | 2,294 | 5,543 | 491 |

## Narrowing the answer prompt in inspection mode

Both use `--inspect`. The second build asks for a concise answer and a specific description of any evidence still needed.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `inspect` | 25/26 | 839.18 | 0.00115 | 7.9 | 7.6 | 6.8 | 2.5 | 11,814 | 2,690 | 11,058 | 900 |
| DeepSeek | `succinct` | 26/26 | 1,020.52 | 0.00098 | 7.0 | 6.6 | 6.8 | 2.3 | 11,436 | 2,736 | 8,825 | 667 |
| Sonnet | `inspect` | 26/26 | 62.08 | 0.01611 | 7.7 | 6.6 | 5.7 | 1.5 | 8,790 | 2,232 | 6,919 | 569 |
| Sonnet | `succinct` | 26/26 | 68.74 | 0.01455 | 6.6 | 5.8 | 5.6 | 1.4 | 8,469 | 2,202 | 6,607 | 444 |

## Returning evidence for held lookups on coding issues

These four issues had at least five held lookups with Sonnet in earlier logs. A held lookup is a proposed search that the controller handles internally. The second build can resolve more literal alternatives and local subdirectories.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet | `whole` | 7/8 | 24.62 | 0.03553 | 30.8 | 28.7 | 11.6 | 6.1 | 31,985 | 4,864 | 46,548 | 1,385 |
| Sonnet | `held` | 7/8 | 24.48 | 0.03574 | 27.5 | 24.7 | 11.8 | 6.0 | 31,693 | 4,771 | 44,780 | 1,413 |

## Returning evidence for held lookups on uncertain searches

These three issues had at least two held lookups with DeepSeek in earlier logs. This targeted experiment overrepresents cases where more search evidence might help.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `whole` | 6/6 | 115.40 | 0.00867 | 73.7 | 69.3 | 24.5 | 20.2 | 74,290 | 7,353 | 339,828 | 9,404 |
| DeepSeek | `held` | 5/6 | 86.40 | 0.00964 | 82.2 | 78.5 | 27.7 | 20.5 | 82,397 | 7,585 | 355,412 | 10,688 |

## Using auxiliary reads in the same step on an everyday task

The next three panels cover the four tasks where a generated command or change also received auxiliary reads in an earlier trace. The second build consumes the excerpts immediately. Both preserve the option for the controller to open files and decide again.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `scan` | 3/3 | 607.67 | 0.00165 | 16.5 | 18.4 | 8.7 | 4.0 | 18,375 | 2,954 | 20,310 | 814 |
| DeepSeek | `batch` | 3/3 | 481.42 | 0.00208 | 16.6 | 13.4 | 10.0 | 5.0 | 22,812 | 3,476 | 27,010 | 1,279 |
| Sonnet | `scan` | 3/3 | 71.58 | 0.01397 | 16.3 | 16.3 | 8.0 | 2.0 | 16,788 | 2,920 | 8,435 | 284 |
| Sonnet | `batch` | 3/3 | 66.04 | 0.01514 | 16.8 | 16.7 | 8.0 | 2.0 | 17,321 | 2,986 | 8,964 | 267 |

## Using auxiliary reads in the same step on two Verified issues

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet | `scan` | 2/4 | 14.75 | 0.03390 | 22.6 | 21.9 | 8.0 | 5.0 | 23,427 | 2,758 | 32,416 | 1,349 |
| Sonnet | `batch` | 2/4 | 13.30 | 0.03760 | 24.9 | 24.5 | 6.5 | 5.8 | 20,873 | 2,573 | 36,862 | 1,625 |

## Using auxiliary reads in the same step on an uncertain search

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `scan` | 2/2 | 460.92 | 0.00217 | 21.7 | 21.7 | 7.5 | 5.5 | 24,862 | 2,872 | 37,288 | 1,622 |
| DeepSeek | `batch` | 2/2 | 256.83 | 0.00389 | 40.3 | 40.3 | 14.0 | 8.0 | 42,806 | 5,588 | 72,037 | 4,156 |

## Budget reminders on long command sequences

On three Terminal-Bench tasks an earlier DeepSeek trial used at least 50 steps. The second build can add a reminder during command-heavy work and near the step limit. Each attempt still gets up to 120 work steps.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `batch` | 0/6 | 0.00 | 0.08280 | 737.6 | 637.5 | 132.7 | 71.7 | 376,482 | 22,366 | 4,190,408 | 150,090 |
| DeepSeek | `pace` | 0/6 | 0.00 | 0.10338 | 758.0 | 725.1 | 141.2 | 77.0 | 421,264 | 24,946 | 3,917,276 | 118,114 |

## Describing the local temporary folder for spreadsheets

These four spreadsheet tasks and the next two groups of issues saw denied writes to /tmp in earlier trials. The second build reports an available local $TMPDIR when /tmp is unwritable. Shell commands in a separate test container can have different permissions.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `pace` | 15/16 | 811.62 | 0.00116 | 11.6 | 9.2 | 8.8 | 3.6 | 11,138 | 1,705 | 17,775 | 1,180 |
| DeepSeek | `tempenv` | 16/16 | 1,034.44 | 0.00097 | 9.7 | 5.9 | 8.6 | 2.8 | 10,848 | 1,617 | 12,713 | 834 |

## Describing the local temporary folder on four Verified issues

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet | `pace` | 2/8 | 7.74 | 0.03231 | 22.6 | 19.4 | 9.2 | 4.0 | 26,528 | 2,842 | 31,236 | 1,236 |
| Sonnet | `tempenv` | 2/8 | 8.02 | 0.03117 | 22.7 | 21.2 | 8.5 | 3.8 | 25,149 | 2,824 | 28,415 | 1,187 |

## Describing the local temporary folder on an uncertain search

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `pace` | 2/2 | 61.78 | 0.01619 | 137.4 | 137.4 | 43.0 | 36.5 | 134,291 | 11,966 | 722,420 | 21,152 |
| DeepSeek | `tempenv` | 2/2 | 80.48 | 0.01243 | 129.0 | 129.0 | 35.0 | 26.0 | 85,558 | 8,514 | 533,945 | 20,913 |

## Quoting tool calls in answers about an agent

Two phrasings of the same question about recovering tool calls. A previous trial retried a correct answer after mistaking a quoted example for malformed tool arguments. The second build requires an explicit tool finish signal by default.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `asprose` | 11/16 | 404.73 | 0.00170 | 8.8 | 8.5 | 9.6 | 3.8 | 19,673 | 4,880 | 22,085 | 762 |
| DeepSeek | `markup` | 16/16 | 571.73 | 0.00175 | 8.0 | 8.1 | 9.1 | 3.6 | 18,699 | 4,613 | 20,986 | 562 |

## Choosing symbols in two plausible files together

Eight location prompts where an initial search gave a second file a probability of at least 0.65. The paired variant compares symbols in both files within one decision request. These prompts include rewordings of the same question.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `single` | 24/24 | 694.62 | 0.00144 | 8.8 | 7.4 | 8.6 | 3.3 | 15,900 | 3,811 | 19,531 | 802 |
| DeepSeek | `paired` | 23/24 | 713.41 | 0.00134 | 8.9 | 7.3 | 7.5 | 3.3 | 14,195 | 4,050 | 20,552 | 833 |
| Sonnet | `single` | 24/24 | 55.95 | 0.01787 | 8.6 | 8.6 | 6.2 | 1.9 | 10,597 | 2,773 | 10,435 | 574 |
| Sonnet | `paired` | 21/24 | 46.17 | 0.01895 | 7.9 | 7.2 | 5.7 | 1.6 | 9,727 | 3,274 | 10,205 | 589 |

## Adding matching Python calls to symbol choices

The previous two-file experiment mixed up two functions that both process output. This rerun compares the original one-file approach to the two-file variant with actual Python call names included. The same eight prompts informed its design.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `solo` | 24/24 | 701.74 | 0.00143 | 8.7 | 7.9 | 8.2 | 3.3 | 15,367 | 3,597 | 19,534 | 807 |
| DeepSeek | `linked` | 24/24 | 874.95 | 0.00114 | 7.6 | 6.2 | 6.7 | 2.5 | 12,249 | 3,680 | 14,227 | 768 |
| Sonnet | `solo` | 24/24 | 53.38 | 0.01873 | 8.6 | 7.9 | 6.4 | 2.0 | 10,916 | 2,819 | 11,886 | 591 |
| Sonnet | `linked` | 24/24 | 60.17 | 0.01662 | 7.5 | 6.4 | 5.5 | 1.4 | 9,208 | 3,183 | 7,555 | 528 |

## Solving repository tasks from the local checkout

The [command scan](signals.py) uses the same patterns as the offline Verified report. A match can include a local package install or a blocked call. Counts alone do not show successful access.

| Build | Attempts | With marker | Matching commands | With connection error |
| --- | --- | --- | --- | --- |
| `linked` | 8 | 6 | 17 | 5 |
| `checkout` | 8 | 0 | 0 | 0 |

Four of the first seven completed issues on the uncertain-search panel had DeepSeek attempts to fetch a remote resource. The sandbox denied network access. One line in the system prompt asks the generator to solve from the working copy without seeking an upstream fix.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| DeepSeek | `linked` | 7/8 | 61.91 | 0.01413 | 154.8 | 122.1 | 40.4 | 29.9 | 119,236 | 10,057 | 580,206 | 15,708 |
| DeepSeek | `checkout` | 7/8 | 116.21 | 0.00753 | 62.2 | 62.2 | 21.0 | 17.5 | 64,627 | 6,329 | 257,443 | 8,858 |

## Rerunning a supplied example when the user requests it

A first work cue draws attention to an explicit request to rerun a Python example. On three of these five issues the candidate previously ran successful test commands without any other successful shell command in at least one attempt. Two controls already had separate commands. One of the three issues motivated the change.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet | `usual` | 8/10 | 30.27 | 0.02643 | 20.4 | 14.3 | 8.6 | 4.7 | 24,745 | 3,391 | 35,093 | 826 |
| Sonnet | `repro` | 10/10 | 28.98 | 0.03451 | 29.8 | 19.3 | 10.8 | 5.2 | 29,783 | 3,646 | 41,470 | 1,283 |

## A focused command for the requested example

These three prompts include both a Python example and a traceback. Two of the issues also appear in the previous comparison. The third build requests a single focused verification command. All three variants use the same budget.

| Generator | Build | Passed | Passes/$ | $ | Mean s | Median s | S1 requests | S2 requests | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet | `usual` | 5/6 | 38.56 | 0.02161 | 19.5 | 16.4 | 6.2 | 3.2 | 18,383 | 2,422 | 20,004 | 749 |
| Sonnet | `repro` | 6/6 | 31.79 | 0.03146 | 33.8 | 29.7 | 9.2 | 4.3 | 24,951 | 2,810 | 30,325 | 1,269 |
| Sonnet | `checkonce` | 6/6 | 32.73 | 0.03056 | 27.8 | 20.4 | 8.7 | 3.8 | 23,931 | 2,673 | 26,004 | 1,224 |
