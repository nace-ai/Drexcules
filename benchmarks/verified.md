# Diagnosing Verified failures

A passing local check can miss required behavior. These [grader summaries](verdicts.csv) cover every primary and follow-up Verified attempt. Frozen is `e5003e8`. Drexon is the later build used in the README. The first comparisons use submitted paths and official outcomes. A separate check at the end compares initial reads with the reference change after grading.

## Grader startup failures

The grader failed to start during local image cleanup. We resubmitted the saved patches to the official grader without running the agent again. Each result counts once in its original ledger.

| Ledger | Regraded |
| --- | --- |
| [experiments.csv](experiments.csv) | 1 |
| [pilots.csv](pilots.csv) | 2 |
| [trials.csv](trials.csv) | 6 |

The offline check matches the [regrade log](regrades.csv) to attempt IDs and pass labels and validates the metadata format. Only the runner had the original patch bytes to verify the SHA-256 digests.

## Official tests

The final four columns count attempts. **Unfixed** means at least one test in `FAIL_TO_PASS` still failed. **Regression** means at least one `PASS_TO_PASS` test failed. **Both** separates failures of both kinds. **Other** includes empty or rejected patches and failures without those test results.

| Panel | Model | Agent | Attempts | Failed | Unfixed | Regression | Both | Other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Verified, original 36 | Sonnet | Frozen | 96 | 17 | 17 | 0 | 0 | 0 |
| Verified, original 36 | Sonnet | Previous | 96 | 15 | 15 | 0 | 0 | 0 |
| Verified, original 36 | Sonnet | pi | 96 | 21 | 17 | 1 | 0 | 3 |
| Verified, original 36 | Sonnet | Candidate | 96 | 18 | 18 | 0 | 0 | 0 |
| Verified, original 36 | Sonnet | Drexon | 96 | 18 | 18 | 0 | 0 | 0 |
| Verified, 13 harder searches | DeepSeek | Frozen | 26 | 7 | 6 | 0 | 1 | 0 |
| Verified, 13 harder searches | DeepSeek | Previous | 26 | 5 | 4 | 0 | 1 | 0 |
| Verified, 13 harder searches | DeepSeek | pi | 26 | 6 | 6 | 0 | 0 | 0 |
| Verified, 13 harder searches | DeepSeek | Candidate | 26 | 6 | 6 | 0 | 0 | 0 |
| Verified, 13 harder searches | DeepSeek | Drexon | 26 | 7 | 7 | 0 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | Frozen | 26 | 4 | 4 | 0 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | Previous | 26 | 5 | 5 | 0 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | pi | 26 | 6 | 6 | 0 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | Candidate | 26 | 4 | 4 | 0 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | Drexon | 26 | 5 | 4 | 0 | 1 | 0 |
| Verified, additional 24 | Sonnet | Frozen | 24 | 4 | 4 | 0 | 0 | 0 |
| Verified, additional 24 | Sonnet | Previous | 24 | 2 | 2 | 0 | 0 | 0 |
| Verified, additional 24 | Sonnet | pi | 24 | 3 | 3 | 0 | 0 | 0 |
| Verified, additional 24 | Sonnet | Candidate | 24 | 2 | 2 | 0 | 0 | 0 |
| Verified, additional 24 | Sonnet | Drexon | 24 | 4 | 4 | 0 | 0 | 0 |

## Time spent in test environments

The test bridge runs commands in the project’s container. These retrospective counts use
[completed shell calls](reproduce.md#timing-the-test-bridge) that mention `swe-exec`.
They include setup, failures and other work in the same shell call. A call can run a
reproduction, a test suite or neither. The grader runs separately.

With bridge and ≥60 s count attempts, the latter with at least one such call lasting
a minute. Max s is the longest single call. Wall s and Pass describe the entire attempt
containing it. Calls may overlap with model requests. All timings stay in the comparison.

| Panel | Model | Agent | Attempts | With bridge | ≥60 s | Max s | Wall s | Pass | Issue (repeat) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Verified, original 36 | Sonnet | Frozen | 96 | 96 | 0 | 20.70 | 81.46 | Yes | `matplotlib__matplotlib-25960` (3) |
| Verified, original 36 | Sonnet | Previous | 96 | 96 | 0 | 22.96 | 125.10 | Yes | `matplotlib__matplotlib-25960` (2) |
| Verified, original 36 | Sonnet | pi | 96 | 53 | 0 | 20.17 | 99.52 | Yes | `matplotlib__matplotlib-25960` (1) |
| Verified, original 36 | Sonnet | Candidate | 96 | 95 | 0 | 33.68 | 126.20 | Yes | `matplotlib__matplotlib-25960` (4) |
| Verified, original 36 | Sonnet | Drexon | 96 | 96 | 0 | 23.74 | 132.49 | Yes | `matplotlib__matplotlib-25960` (2) |
| Verified, 13 harder searches | DeepSeek | Frozen | 26 | 26 | 0 | 25.13 | 110.40 | Yes | `sympy__sympy-13551` (2) |
| Verified, 13 harder searches | DeepSeek | Previous | 26 | 26 | 0 | 13.10 | 235.48 | Yes | `django__django-14771` (1) |
| Verified, 13 harder searches | DeepSeek | pi | 26 | 26 | 1 | 92.46 | 333.07 | Yes | `django__django-11211` (2) |
| Verified, 13 harder searches | DeepSeek | Candidate | 26 | 26 | 0 | 36.36 | 144.45 | Yes | `django__django-11211` (2) |
| Verified, 13 harder searches | DeepSeek | Drexon | 26 | 26 | 0 | 9.64 | 63.86 | Yes | `sympy__sympy-21379` (2) |
| Verified, 13 harder searches | Sonnet | Frozen | 26 | 26 | 0 | 5.31 | 27.89 | Yes | `matplotlib__matplotlib-24149` (1) |
| Verified, 13 harder searches | Sonnet | Previous | 26 | 26 | 0 | 46.90 | 117.57 | Yes | `sympy__sympy-13551` (1) |
| Verified, 13 harder searches | Sonnet | pi | 26 | 16 | 0 | 33.75 | 68.95 | No | `sympy__sympy-20428` (1) |
| Verified, 13 harder searches | Sonnet | Candidate | 26 | 26 | 0 | 22.79 | 40.78 | Yes | `sympy__sympy-13551` (1) |
| Verified, 13 harder searches | Sonnet | Drexon | 26 | 24 | 0 | 23.08 | 45.30 | Yes | `sympy__sympy-13551` (1) |
| Verified, additional 24 | Sonnet | Frozen | 24 | 24 | 0 | 10.31 | 29.35 | Yes | `scikit-learn__scikit-learn-12682` (1) |
| Verified, additional 24 | Sonnet | Previous | 24 | 24 | 0 | 10.60 | 27.25 | Yes | `scikit-learn__scikit-learn-12682` (1) |
| Verified, additional 24 | Sonnet | pi | 24 | 12 | 0 | 10.59 | 32.25 | Yes | `scikit-learn__scikit-learn-12682` (1) |
| Verified, additional 24 | Sonnet | Candidate | 24 | 24 | 0 | 10.48 | 24.14 | Yes | `scikit-learn__scikit-learn-14710` (1) |
| Verified, additional 24 | Sonnet | Drexon | 24 | 24 | 1 | 203.64 | 226.64 | Yes | `scikit-learn__scikit-learn-14710` (1) |

### How much wall time included a bridge call?

All attempts count, including those with no bridge call. **S1 checks** counts completed
bridge calls marked as controller checks. The other calls include generator-written commands.
When two calls might overlap, we give a [range](reproduce.md#timing-the-test-bridge).
The last column subtracts bridge time from wall time. Some generation and decisions can
happen during a shell call. Removing the check could also change the fix or trigger more work.
We cannot infer the time saving from skipping checks.

| Panel | Model | Agent | Calls | S1 checks | Mean wall s | During s | Outside s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Verified, original 36 | Sonnet | Frozen | 170 | 0 | 25.42 | 9.09 | 16.32 |
| Verified, original 36 | Sonnet | Previous | 202 | 0 | 28.44 | 10.34–10.35 | 18.09–18.10 |
| Verified, original 36 | Sonnet | pi | 145 | 0 | 19.51 | 6.33 | 13.18 |
| Verified, original 36 | Sonnet | Candidate | 168 | 0 | 24.49 | 9.68 | 14.81 |
| Verified, original 36 | Sonnet | Drexon | 164 | 0 | 23.24 | 8.28 | 14.95 |
| Verified, 13 harder searches | DeepSeek | Frozen | 173 | 0 | 79.80 | 13.42–13.63 | 66.17–66.38 |
| Verified, 13 harder searches | DeepSeek | Previous | 202 | 0 | 114.85 | 18.77–19.03 | 95.81–96.07 |
| Verified, 13 harder searches | DeepSeek | pi | 485 | 0 | 172.88 | 48.87–49.28 | 123.60–124.01 |
| Verified, 13 harder searches | DeepSeek | Candidate | 146 | 0 | 75.52 | 15.60 | 59.93 |
| Verified, 13 harder searches | DeepSeek | Drexon | 136 | 0 | 64.87 | 9.70–9.88 | 54.99–55.17 |
| Verified, 13 harder searches | Sonnet | Frozen | 55 | 0 | 22.80 | 5.16 | 17.63 |
| Verified, 13 harder searches | Sonnet | Previous | 52 | 0 | 37.60 | 8.59 | 29.00 |
| Verified, 13 harder searches | Sonnet | pi | 46 | 0 | 22.45 | 8.48 | 13.98 |
| Verified, 13 harder searches | Sonnet | Candidate | 62 | 0 | 26.85 | 7.72 | 19.13 |
| Verified, 13 harder searches | Sonnet | Drexon | 52 | 0 | 23.05 | 5.93 | 17.12 |
| Verified, additional 24 | Sonnet | Frozen | 40 | 0 | 19.81 | 4.73 | 15.09 |
| Verified, additional 24 | Sonnet | Previous | 41 | 0 | 26.37 | 5.07 | 21.30 |
| Verified, additional 24 | Sonnet | pi | 26 | 0 | 16.82 | 2.83 | 13.99 |
| Verified, additional 24 | Sonnet | Candidate | 39 | 0 | 21.02 | 5.18 | 15.84 |
| Verified, additional 24 | Sonnet | Drexon | 40 | 0 | 30.64 | 14.29 | 16.35 |

## Which failures differed between agents?

Pair each Drexon attempt with the same issue, generator and repetition from the named control.
The first four counts partition the pairs by which agents passed. The last three count
overlapping observations on **control-only passes**, where Drexon failed.

* **Read** counts initial [line matches](#did-the-first-lookup-reach-the-reference-change).
* **Edited** counts Drexon patches touching a file from the reference change. Different edits in
  the same file qualify.
* **Receipt** counts Drexon attempts that returned a local change summary. This can happen
  after a check that only covers part of the behavior.

Repeated attempts can disagree even with the same agent. The pairing does not control model
sampling. Neither a missed line nor a receipt establishes why a patch failed.

| Panel | Model | Control | Both | Drexon only | Control only | Neither | Read | Edited | Receipt |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Verified, original 36 | Sonnet | pi | 72 | 6 | 3 | 15 | 0 | 1 | 3 |
| Verified, original 36 | Sonnet | Previous | 77 | 1 | 4 | 14 | 1 | 2 | 4 |
| Verified, 13 harder searches | DeepSeek | pi | 18 | 1 | 2 | 5 | 1 | 1 | 2 |
| Verified, 13 harder searches | DeepSeek | Previous | 19 | 0 | 2 | 5 | 2 | 2 | 2 |
| Verified, 13 harder searches | Sonnet | pi | 20 | 1 | 0 | 5 | 0 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | Previous | 21 | 0 | 0 | 5 | 0 | 0 | 0 |
| Verified, additional 24 | Sonnet | pi | 20 | 0 | 1 | 3 | 1 | 1 | 0 |
| Verified, additional 24 | Sonnet | Previous | 20 | 0 | 2 | 2 | 2 | 2 | 1 |

## Did the patch respect the request to leave tests alone?

The [task wrapper](verified-prompt.txt) requests minimal changes to non-test files. The official grader can accept a submission that also changes a test. **Restricted** counts only official passes with no flagged path. Both efficiency columns charge every attempt, including the ones with flagged files.

We [flag](verified.py) any submitted path under a `tests` directory or named `test.py`, `tests.py`, `conftest.py`, `test_*.py` or `*_test.py`. This heuristic can include fixtures or new tests and miss other test code. It uses the paths recorded by the grader, so it cannot see temporary changes or every possible rename. It does not assess intent.

| Panel | Model | Agent | Attempts | Flagged | Flagged passes | Official | Restricted | Official / $ | Restricted / $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Verified, original 36 | Sonnet | Frozen | 96 | 1 | 1 | 79 | 78 | 29.44 | 29.07 |
| Verified, original 36 | Sonnet | Previous | 96 | 2 | 2 | 81 | 79 | 27.53 | 26.85 |
| Verified, original 36 | Sonnet | pi | 96 | 0 | 0 | 75 | 75 | 26.95 | 26.95 |
| Verified, original 36 | Sonnet | Candidate | 96 | 2 | 2 | 78 | 76 | 29.87 | 29.10 |
| Verified, original 36 | Sonnet | Drexon | 96 | 0 | 0 | 78 | 78 | 30.01 | 30.01 |
| Verified, 13 harder searches | DeepSeek | Frozen | 26 | 0 | 0 | 19 | 19 | 75.05 | 75.05 |
| Verified, 13 harder searches | DeepSeek | Previous | 26 | 0 | 0 | 21 | 21 | 36.28 | 36.28 |
| Verified, 13 harder searches | DeepSeek | pi | 26 | 0 | 0 | 20 | 20 | 45.34 | 45.34 |
| Verified, 13 harder searches | DeepSeek | Candidate | 26 | 1 | 1 | 20 | 19 | 86.53 | 82.21 |
| Verified, 13 harder searches | DeepSeek | Drexon | 26 | 0 | 0 | 19 | 19 | 69.99 | 69.99 |
| Verified, 13 harder searches | Sonnet | Frozen | 26 | 1 | 1 | 22 | 21 | 27.12 | 25.89 |
| Verified, 13 harder searches | Sonnet | Previous | 26 | 2 | 2 | 21 | 19 | 20.45 | 18.50 |
| Verified, 13 harder searches | Sonnet | pi | 26 | 0 | 0 | 20 | 20 | 24.37 | 24.37 |
| Verified, 13 harder searches | Sonnet | Candidate | 26 | 2 | 2 | 22 | 20 | 23.26 | 21.15 |
| Verified, 13 harder searches | Sonnet | Drexon | 26 | 0 | 0 | 21 | 21 | 24.46 | 24.46 |
| Verified, additional 24 | Sonnet | Frozen | 24 | 1 | 1 | 20 | 19 | 29.19 | 27.73 |
| Verified, additional 24 | Sonnet | Previous | 24 | 3 | 3 | 22 | 19 | 26.74 | 23.09 |
| Verified, additional 24 | Sonnet | pi | 24 | 0 | 0 | 21 | 21 | 25.63 | 25.63 |
| Verified, additional 24 | Sonnet | Candidate | 24 | 2 | 2 | 22 | 20 | 30.96 | 28.15 |
| Verified, additional 24 | Sonnet | Drexon | 24 | 0 | 0 | 20 | 20 | 27.62 | 27.62 |

## Did the agent edit the same files as a passing attempt?

Compare a failed submission to all passing attempts on that issue with the same generator, across agents and repeats. **Empty** means no submitted files. **Unresolved** means a nonempty submission with no successful peer. **Same** matches a passing file set exactly. **Subset** is a strict subset of every passing set. **Different** covers the remaining nonempty patches.

Matching files does not imply matching edits. An omitted file may be incidental. These groups locate cases for inspection and cannot establish why a patch failed.

| Panel | Model | Agent | Failed | Empty | Unresolved | Same | Subset | Different |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Verified, original 36 | Sonnet | Frozen | 17 | 0 | 12 | 1 | 1 | 3 |
| Verified, original 36 | Sonnet | Previous | 15 | 0 | 12 | 1 | 2 | 0 |
| Verified, original 36 | Sonnet | pi | 21 | 3 | 12 | 4 | 2 | 0 |
| Verified, original 36 | Sonnet | Candidate | 18 | 0 | 12 | 5 | 1 | 0 |
| Verified, original 36 | Sonnet | Drexon | 18 | 0 | 12 | 3 | 1 | 2 |
| Verified, 13 harder searches | DeepSeek | Frozen | 7 | 0 | 2 | 2 | 2 | 1 |
| Verified, 13 harder searches | DeepSeek | Previous | 5 | 0 | 2 | 0 | 2 | 1 |
| Verified, 13 harder searches | DeepSeek | pi | 6 | 0 | 2 | 3 | 1 | 0 |
| Verified, 13 harder searches | DeepSeek | Candidate | 6 | 0 | 2 | 1 | 1 | 2 |
| Verified, 13 harder searches | DeepSeek | Drexon | 7 | 0 | 2 | 3 | 2 | 0 |
| Verified, 13 harder searches | Sonnet | Frozen | 4 | 0 | 4 | 0 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | Previous | 5 | 0 | 4 | 1 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | pi | 6 | 0 | 4 | 2 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | Candidate | 4 | 0 | 4 | 0 | 0 | 0 |
| Verified, 13 harder searches | Sonnet | Drexon | 5 | 0 | 4 | 1 | 0 | 0 |
| Verified, additional 24 | Sonnet | Frozen | 4 | 0 | 1 | 2 | 1 | 0 |
| Verified, additional 24 | Sonnet | Previous | 2 | 0 | 1 | 1 | 0 | 0 |
| Verified, additional 24 | Sonnet | pi | 3 | 0 | 1 | 1 | 1 | 0 |
| Verified, additional 24 | Sonnet | Candidate | 2 | 0 | 1 | 1 | 0 | 0 |
| Verified, additional 24 | Sonnet | Drexon | 4 | 0 | 1 | 2 | 1 | 0 |

## What System 1 opened before the first generation

For each nonempty submission, compare the files in its patch with the excerpts System 1 showed before the first generation. A filename alone does not count. Later lookups and the contents of generated commands are excluded. pi has no corresponding controller, so it is omitted.

| Panel | Model | Agent | Patches | Any opened | All opened | All opened but failed |
| --- | --- | --- | --- | --- | --- | --- |
| Verified, original 36 | Sonnet | Frozen | 96 | 79 | 78 | 17 |
| Verified, original 36 | Sonnet | Previous | 96 | 87 | 83 | 15 |
| Verified, original 36 | Sonnet | Candidate | 96 | 77 | 76 | 18 |
| Verified, original 36 | Sonnet | Drexon | 96 | 80 | 78 | 17 |
| Verified, 13 harder searches | DeepSeek | Frozen | 26 | 18 | 13 | 5 |
| Verified, 13 harder searches | DeepSeek | Previous | 26 | 20 | 8 | 2 |
| Verified, 13 harder searches | DeepSeek | Candidate | 26 | 18 | 4 | 2 |
| Verified, 13 harder searches | DeepSeek | Drexon | 26 | 18 | 14 | 5 |
| Verified, 13 harder searches | Sonnet | Frozen | 26 | 14 | 14 | 4 |
| Verified, 13 harder searches | Sonnet | Previous | 26 | 20 | 18 | 3 |
| Verified, 13 harder searches | Sonnet | Candidate | 26 | 13 | 13 | 4 |
| Verified, 13 harder searches | Sonnet | Drexon | 26 | 14 | 14 | 5 |
| Verified, additional 24 | Sonnet | Frozen | 24 | 20 | 18 | 4 |
| Verified, additional 24 | Sonnet | Previous | 24 | 24 | 20 | 2 |
| Verified, additional 24 | Sonnet | Candidate | 24 | 20 | 18 | 2 |
| Verified, additional 24 | Sonnet | Drexon | 24 | 20 | 18 | 4 |

This measures overlap with what the agent eventually changed. It cannot measure recall of a correct solution. New files cannot be opened in advance. File IDs in the CSV are local to one issue. The same path has the same ID across all its attempts. `opened` uses [before_generation](verified.py), and `changed` comes from the grader's patch headers.


## Did the first lookup reach the reference change?

After grading we compared the same early excerpts with the existing files in the dataset’s `patch` column. The agent never receives that patch. We count a hit when an excerpt includes a removed or replaced line or touches either side of a pure insertion in the original source. Unchanged context alone does not count. The test patch is excluded.

All attempts count, including empty submissions. File and line counts are attempts with at least one matching path or line. The last two columns separate passing and failing attempts with no initial line match. pi has no System 1 lookup.

| Panel | Model | Agent | Attempts | File | Line | Hit, pass | Hit, fail | Miss, pass | Miss, fail |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Verified, original 36 | Sonnet | Frozen | 96 | 74 | 62 | 50 | 12 | 29 | 5 |
| Verified, original 36 | Sonnet | Previous | 96 | 85 | 79 | 66 | 13 | 15 | 2 |
| Verified, original 36 | Sonnet | Candidate | 96 | 75 | 65 | 49 | 16 | 29 | 2 |
| Verified, original 36 | Sonnet | Drexon | 96 | 76 | 68 | 56 | 12 | 22 | 6 |
| Verified, 13 harder searches | DeepSeek | Frozen | 26 | 12 | 6 | 3 | 3 | 16 | 4 |
| Verified, 13 harder searches | DeepSeek | Previous | 26 | 20 | 16 | 16 | 0 | 5 | 5 |
| Verified, 13 harder searches | DeepSeek | Candidate | 26 | 11 | 5 | 3 | 2 | 17 | 4 |
| Verified, 13 harder searches | DeepSeek | Drexon | 26 | 12 | 10 | 7 | 3 | 12 | 4 |
| Verified, 13 harder searches | Sonnet | Frozen | 26 | 12 | 6 | 6 | 0 | 16 | 4 |
| Verified, 13 harder searches | Sonnet | Previous | 26 | 20 | 16 | 14 | 2 | 7 | 3 |
| Verified, 13 harder searches | Sonnet | Candidate | 26 | 10 | 5 | 5 | 0 | 17 | 4 |
| Verified, 13 harder searches | Sonnet | Drexon | 26 | 12 | 9 | 6 | 3 | 15 | 2 |
| Verified, additional 24 | Sonnet | Frozen | 24 | 20 | 15 | 12 | 3 | 8 | 1 |
| Verified, additional 24 | Sonnet | Previous | 24 | 24 | 22 | 20 | 2 | 2 | 0 |
| Verified, additional 24 | Sonnet | Candidate | 24 | 20 | 17 | 15 | 2 | 7 | 0 |
| Verified, additional 24 | Sonnet | Drexon | 24 | 20 | 15 | 11 | 4 | 9 | 0 |

A successful repair can take a different approach, or obtain the relevant code later. Problems with distinctive names may also be easier to solve. These counts describe where the search landed, without establishing the effect of search on success. [Recompute from traces](reproduce.md#comparing-initial-reads-after-grading).