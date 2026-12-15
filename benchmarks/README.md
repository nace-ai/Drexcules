# Measuring Drexon

We want more correct results per dollar, with at least as many successes and less waiting.
**Passes per dollar** divides a row’s pass count by the cost of every attempt, including failures.
An agent that gives up early can look efficient by that measure. Check the pass count and wall time too.
We compare harnesses on the same workload and generator. We avoid a single overall score because the
balance of quick questions and long engineering tasks would dominate it.

## What runs

[The plan](plan.toml) fixes the tasks, models and repetitions. Start with the
[task comparison](comparison.md) for the latest Drexon and pi results. The [full measurements](measurements.md) include archived attempts. Use the [version comparison](measurements.md#what-changed-since-the-frozen-run)
to see how the last round of changes affected the same workload.

| Name in the report | Revision | What ran |
|---|---|---|
| Drexon | [`9755978`](https://github.com/nace-ai/Drexon/commit/97559787bce8dd7f9219a82ede2d73442a3b6901) | System 1 directs search, checks and stopping. Rerun on every panel except Terminal-Bench. |
| Frozen | [`e5003e8`](https://github.com/nace-ai/Drexon/commit/e5003e8046d675852b2da47dc0667c630a5a41b1) | First release build. Used for the Drexon row on Terminal-Bench, which stopped early. |
| Candidate | [`4d1904b`](https://github.com/nace-ai/Drexon/commit/4d1904b0b2ce4ad3c975519a8f0cd50d5fd7e38b) | Earlier controller, checks and stopping policy. Tree walk available via `--walk`. |
| Previous | [`e166169`](https://github.com/nace-ai/Drexon/commit/e1661695a1680e5b9a90b16fa206a7f8029837a9) | Starting point `5fefebc` plus the required client headers. Original defaults, including the tree walk. |
| pi | `@earendil-works/pi-coding-agent@1.5.2` | Fresh configuration. Skills, extensions, prompt templates, MCP and context files disabled. `--no-approve`. |

Drexon is the public name of the harness measured as `callosum`. The archived packages,
worker IDs, benchmark inputs and selection prefix keep the original spelling. The
[reproduction guide](reproduce.md) uses those exact builds.

The [original ledger](trials.csv) calls the frozen build `current`. The [second ledger](followup.csv)
calls the revision `revised`. Each matched table uses **one whole build** per workload, including its
failures. Both comparisons use the same Previous, Candidate and pi attempts. The
[request ledger](requests.csv.gz) covers both builds, including the unmatched Terminal-Bench grades.

Every Drexon build uses its default workflow with the guard enabled. On Verified, it trusts
`swe-exec`, the bridge to the project’s test environment. Each attempt has a new workspace and session.
We set the same generator, initial reasoning effort and OpenRouter API route within each comparison.
The [gateway audit](routing.md) records the upstream providers and effort actually used.

### How much of the coding result came from interruptions?

Four tasks include a follow-up message or a process that hangs. The agent can spend much of
the attempt waiting. On Sonnet, the median time to answer a progress question during a test
was 0.50 seconds with Drexon and 26.67 with pi. This measures what the user waited for after
the question. It does not measure how long the test took.

On the [other ten tasks](measurements.md#everyday-coding-without-interruptions-or-a-hang),
both agents passed all 30 attempts per generator. Drexon spent 28.7% less with Sonnet and
33.0% less with DeepSeek. Its mean wall time was 30.9% lower with Sonnet and 26.8% lower
with DeepSeek. The paired interval for the Sonnet time difference includes zero. The four
interactive tasks contribute to the larger time differences on the full set.

### Document and location checks

With Sonnet, Drexon passed 81/81 company drive attempts and 57/57 edits. Pi passed 78 and 56.
With DeepSeek both passed all edits, and Drexon missed one drive attempt in a
[stream error](#run-integrity). The drive is a generated fixture. The [paper folder](reproduce.md#papers)
uses the same eight questions with and without a prebuilt index. Both agents passed all of those
attempts with both generators. Warm timings exclude building the index. Cold trials can finish
before an index has covered every PDF.

The private code location checker requires particular names in the final answer.
A mention can pass even with a poor explanation. With DeepSeek, Drexon passed 68/69
attempts versus 69/69 for pi. On repetition two of `locr_q11` the answer omitted both
required names. The displayed file excerpts lacked the required filename. With Sonnet
the corresponding panel gave 69/69 versus 61/69. The [standalone search](locations.md)
uses source ranges and includes public projects.

### What the 24 reserved issues showed

With Sonnet, Drexon and pi both passed 20 issues and both missed three. pi also passed
`django__django-15128`. Drexon reached the relevant file and changed it, but the
official test for combining queries with conflicting aliases still failed. In fact, on all
four Drexon failures, [the first lookup](verified.md#did-the-first-lookup-reach-the-reference-change)
already covered a line from the reference patch. File discovery alone cannot explain these misses.

* **Success and cost.** The [paired comparison](comparison.md#paired-differences) gives
  27.62 passes per dollar for Drexon and 25.63 for pi. The 95% paired interval for the
  difference spans −1.3 to +6.3. Drexon made fewer generator requests (92 vs 123), but
  the [213 Drex requests](comparison.md#how-much-work-went-through-each-model) brought the total
  to 305. They averaged 5.81 questions each and accounted for 3.1% of model spend.
* **Latency.** Drexon took 30.6 seconds per issue on average and pi took 16.8. The
  medians were 18.6 and 14.5 seconds. Drexon used the [test bridge](verified.md#time-spent-in-test-environments)
  on 24 issues and pi on 12. Mean time [in those calls](verified.md#how-much-wall-time-included-a-bridge-call)
  was 14.29 seconds versus 2.83. Outside them, the means were 16.35 and 13.99 seconds.
  The [gateway](routing.md#time-outside-model-calls) had a request in flight for
  13.37 seconds per Drexon attempt and 13.28 for pi, counting overlapping requests once.
  These times can overlap with test runs. None of Drexon’s 40 bridge calls was marked
  as an automatic project check. The calls include commands written by System 2. One ran the gradient boosting test module on
  `scikit-learn__scikit-learn-14710` for 203.64 seconds. The issue passed. Leaving out
  [each issue in turn](comparison.md#could-a-single-task-change-the-conclusion) still left
  Drexon 5.2 to 14.7 seconds slower on average. The headline includes all 24.
* **Edit scope.** The previous build passed 22 issues, including three submissions that
  changed [recognized test paths](verified.md#did-the-patch-respect-the-request-to-leave-tests-alone).
  Neither Drexon nor pi changed a flagged path. We use the official grades for the primary
  comparison and report the effect of excluding those passes separately.

The [13 harder searches](comparison.md#where-did-the-pass-counts-differ) were development
issues. Results also varied by generator. With DeepSeek, Drexon saved 38.5% of model cost
relative to pi and took 64.9 seconds per attempt versus 172.9, but passed 19/26 versus 20/26.
With Sonnet it passed 21/26 versus 20/26, at nearly the same passes per dollar.
The different directions and small samples limit what we can infer about other projects.

### Where the original 36 issues differed

Across 96 Sonnet attempts, Drexon passed 78 and pi passed 75. The first 24 issues
accounted for four more passes for Drexon. On the 12 issues with four attempts apiece,
pi led by one. Drexon recorded 30.01 passes per dollar versus 26.95 for pi. The
[paired interval](comparison.md#paired-differences) for the pass rate difference spans
−3.1 to +8.3 percentage points. We used these issues during development.

Drexon made 343 generator requests versus 489 for pi, plus 811 Drex requests covering
4,660 decision questions. Drex cost $0.0853 of $2.5990. Even adding up both systems’
[gateway times](measurements.md#runtime-and-reliability) gives less active time per
attempt than pi (3.63 s + 7.86 s versus 12.61 s). Yet Drexon took 23.2 seconds per
attempt and pi took 19.5. Drexon used the [test environment](verified.md#time-spent-in-test-environments)
on 96 attempts versus 53. Calls to that environment averaged 8.28 seconds per Drexon
attempt versus 6.33 for pi. Time outside those calls averaged 14.95 versus 13.18 seconds.
Commands and model requests can overlap, so adding these durations to the gateway
times would double count some of the work.

The previous harness passed 81 attempts. Two of those passes changed recognized test
paths despite the request. It issued 3,799 Drex requests and received 181 rate limits
across both systems. Drexon received none. The [two issues with fewer passes](review.md)
accounted for four matched losses, and Drexon gained one pass elsewhere. None of the
four earlier wins used a tree walk. The new workflow reduced cost and time relative to
that harness but did not preserve its absolute pass count on this panel.

### What changed after the first run

The revised build [recognizes failed checks behind shell wrappers](constraints.md) and respects
explicit requests to leave tests alone when directly editing recognized test paths. We also fixed
[stale source references](https://github.com/nace-ai/Drexon/commit/e0a70e4),
[repeated reads of unchanged files](#local-code-search), [rate-limit backoff](https://github.com/nace-ai/Drexon/commit/47a2015)
and [deeply nested tool arguments](https://github.com/nace-ai/Drexon/commit/1618544).
The [file tracking fix](https://github.com/nace-ai/Drexon/commit/e2b969c) catches same-sized edits
that share a timestamp on Linux. All scored attempts used fresh sessions. The terminal interface
changed too. Runs here use the noninteractive interface.

### Why these defaults?

These are development decisions. We inspected the tasks and sometimes selected them because of
a failure. The numbers describe the [individual experiments](ablations.md), each on its own
build and workload. The [latest comparison](comparison.md) uses fresh Drexon attempts.

* **Keep a full tree walk optional.** On the 36 original Verified issues, enabling it in the
  [Sonnet experiment](ablations.md#optional-tree-walk-on-the-36-original-issues--sonnet)
  took System 1 from 313 to 1,460 requests. Only five attempts returned a walk result. Those five
  had four passes at either setting. The direction of the overall pass difference changed across
  builds. Both builds spent more and took longer with the walk.
* **Count work in both systems.** We tried [ranking short notes alongside the next decision](ablations.md#batch-short-text-matches-with-a-move-on-all-company-drive-tasks--deepseek).
  Across 46 drive tasks and two generators this saved 80 System 1 requests but added 13 generator
  requests. Both settings passed all 92 attempts. Both generators cost more with this change, so
  those matches still have a separate ranking step.
* **Keep verification prompts selective.** A broader [reproduce-first instruction](ablations.md#reproduce-before-editing-on-ten-verified-issues--sonnet)
  gained one pass in 20 Sonnet attempts but increased mean time from 24.6 to 35.3 seconds
  and reduced passes per dollar from 20.31 to 18.66. Asking for an [additional example](ablations.md#check-an-adjacent-case-in-the-same-reproduction--deepseek)
  on eight other issues cost more and lost one pass in 16 attempts with each generator. We
  dropped both instructions.
* **Respect the requested edit scope.** On six selected Sonnet issues, the [check and edit rules](constraints.md)
  raised passes with no recognized test changes from 7 to 11 in 12 attempts. Mean cost rose from
  $0.04414 to $0.05005. The official grader can accept test changes even when the user forbids
  them. We kept the rules and report [both counts](verified.md#did-the-patch-respect-the-request-to-leave-tests-alone).
* **Keep the early stop conservative.** Lowering the threshold saved 25.0% of model spend
  with DeepSeek and 0.8% with Sonnet in a [fresh comparison](stopping.md#results). Total
  passes tied with both models. Each setting lost a case the other solved on each generator.
  With DeepSeek, calls after a rejected stop could account for at most half the cost gap.
* **Leave extra diff review optional.** In [four selected issues](review.md), an extra
  review with Sonnet yielded 13 passes in 16 attempts versus 11 without it. Passes per dollar fell from
  25.96 to 19.84. We leave `--review back` available for users who want that check.
* **Keep exact identifiers and named calls.** On seven [harder searches with DeepSeek](ablations.md#recognize-named-calls-in-7-harder-search-issues--deepseek),
  opening excerpts covered a reference line in 7 of 14 attempts, up from 2. Only one more attempt
  passed. On the same issues Sonnet had 10 passes in 14 attempts at both settings. The
  [local ranking check](#which-search-terms-help) documents cases where the file rank got worse.

### Which attempts count

* The everyday, code location, drive, editing and paper tasks reuse the previous fixtures and checkers. Each
  prompt runs three times, except the papers, which run twice from each starting state. Three reworded prompts
  stay separate. A preindexed folder starts with the same index for every agent.
* The 36 SWE-bench Verified issues in the original comparison have two or four trials each. The 13 additional
  search cases run twice per model. In the measured runs, agents are restricted to the model gateway and
  the test relay. The project container has no network. The official grader tests the patch in the project's own environment.
* Terminal-Bench 4.1 [stopped early](terminal.md) after 92 of 192 primary attempts. The original design
  used two attempts on eight tasks and one on eight more per model. Three tasks have grades for all four
  agents. We compare only those 40 attempts. The 52 other grades stay in the raw data. Each attempt
  had 60 minutes. Success requires full verifier reward. Test fraction is a separate metric.
* An additional SWE-bench Verified sample has 24 issues and one attempt per arm with Sonnet. We fixed the
  sample before running those issues. The selection uses only IDs from the pinned 500-task dataset. Remove
  the [133 IDs](excluded.txt) identifiable in the existing panels, search experiments and local evaluation
  history. Sort the remaining IDs by SHA-256 of the UTF-8 selection prefix in the plan followed by the ID,
  in ascending byte order, and take the first 24. This sample is reserved for the final build. It cannot
  establish that the models have never seen the issues.

Earlier runs on the other panels informed implementation choices. We keep those comparisons separate from
the additional sample. The task checker or verifier decides pass or fail even when an agent times out,
crashes or falls back to a local rule. We keep unsuccessful attempts and rate limits. We investigate broken
infrastructure separately. A diagnostic rerun never replaces a scored attempt.

### Starting agents together

For the project README, the gateway recorded pi requests from 10:46 to 23:14 UTC on
14 December 2026. Drexon requests ran from 21:30 that day until 02:16 UTC on 15 December.
These windows cover all 752 attempts per agent, including the reserved issues where
we rotated the launch order. The windows are too broad to infer which agent ran first
on any particular task.

We specified a separate control for the difference in timing between the primary runs. It covers the
86 local prompts other than the papers, with one fresh launch of Drexon, the previous build and pi
together per prompt and generator. We updated the planned Drexon revision before the first
synchronized launch, first to include retry and file tracking fixes, then to use the same revision
as the full rerun. We kept the same tasks and scoring rules. This [control](synchronized.md)
has its own ledger and does not enter the primary results.

The median gap between the first and last launch was 35 ms. Four of the 172 groups took over a second
to start. With those four removed, the direction of the mean time difference on coding tasks held
for both generators. Drexon cost less on average than pi in all ten local comparisons. Some paired
intervals include zero. On everyday coding with Sonnet, both passed 14/14 and Drexon spent 34.2%
less. With DeepSeek, Drexon passed 13/14 against pi’s 14/14. The median run took 8.6 seconds with
Drexon and 7.4 with pi. This check covers neither the paper corpus nor SWE-bench.

### Did the timeout flag work?

In the missed DeepSeek attempt, Drexon added the CLI flag and updated a helper. It never passed the
value from one to the other. The existing tests passed and System 1 chose to finish. The task checker
caught the missing connection. That checker only requires a parsed option, the text `timeout_s` in
the CLI module and a green test suite. A different broken implementation could pass.

We [reconstructed the edits](reproduce.md#checking-the-timeout-option) for all 36 attempts on this
task and [checked the client](timeout-check.csv) with no flag, `3` and `2.5`. All 12 Drexon and pi
attempts in the main comparison produced 6, 3 and 2.5 seconds. The failed repeat returned 6 for all
three. One earlier Frozen attempt passed the original grader but raised `TypeError` on all three
because the helper did not accept the new argument. The other 22 passed both checks. These
observations preserve all original grades and illustrate why passing a narrow test can overstate
task success.

## Single-setting comparisons

The [supplementary plan](experiments.toml) isolates the following decisions.

* Enable the full tree walk after uncertain searches on the original 36 issues. Each setting gets one
  fresh attempt per issue. The previous build differs in several ways and cannot by itself isolate the walk.
* On the 13 Verified search cases, change the confidence required to end ongoing work from 0.90 to
  0.50. We first tried DeepSeek on the frozen build. The [replication](stopping.md) runs both
  settings again with each generator on the same build as the primary results. Its 104 attempts
  use fresh sessions and stay separate from the first experiment and the primary comparison.
* On four Terminal-Bench tasks the earlier candidate also ran with 1.01, which disables early
  exit, and `--end next`, which requests one more generated step. Only the third repetition has
  separate controls across all four tasks. The corresponding release comparison did not run.
* Test the original wording of 15 code location questions. The planned extra runs for two image
  tasks did not complete.
* Run both default and disabled compaction on long tasks where the previous and candidate builds
  both compacted context with DeepSeek. Three of five planned pairs completed. Each setting starts
  fresh, so the extra context can change later actions. The [paired replay](context.md) holds 14
  input traces fixed. It predates the cutoff and covers a subset of the eligible traces.
* After a regression on Matplotlib 24177, compare one instruction about reproduction on ten
  previously inspected issues. Two additional pairs on that issue stay separate.
* Combine up to four short notes with an already scheduled decision. Compare both builds once
  per generator on all 46 company-drive cases. Also test six additional questions that need
  the notes. Their prompts and expected answer fragments are in [the plan](experiments.toml).
* After two DeepSeek failures on URL resolution and math formatting, compare a short instruction
  to check a nearby input in the same reproduction. Run it twice per generator on all eight eligible
  issues from the 13-case panel. This is a development comparison on previously inspected tasks.
* Compare identifier handling and emphasis on call names in the first line. Start with the original
  36 and the 13 harder search issues. Compare `terms(subject(request))` in the two builds, including
  weights, flags and order. Use all 20 issues where the result differs. Run twice per model, using
  Sonnet throughout and DeepSeek on the harder search cases. This comparison measures two related
  changes together on previously inspected data. [First reads](openings.csv) track whether the
  excerpts changed across builds or between two attempts with the same build. We compare their
  paths and ranges with the reference patch after grading.
* [Ask Drex to review the diff](review.md) when it would otherwise finish, on the two
  original issues that lost passes relative to the previous harness and two comparison issues.
  Use four fresh attempts per issue and setting, with Sonnet on the measured build.

The supplementary analysis covers 1,170 separate attempts. We match on task, generator, agent and
repetition. No supplementary attempt enters a primary comparison. The [original supplementary plan](https://github.com/nace-ai/Drexon/blob/fbb9046/benchmarks/experiments.toml)
also lists uncollected attempts.

Two other development comparisons have separate ledgers. The [citation experiment](citations.md)
compares extra answer guidance and source context on location questions. The
[test-preservation experiment](constraints.md) compares changes to the check and editing policies
on issues selected for earlier failures. The official grade can count a patch that changes tests
against instructions. We also report passes with no recognized test-path changes.

## Measurement

* DeepSeek V4.1 Flash (`deepseek/deepseek-v4.1-flash-1017`, high) uses chat completions. Claude Sonnet
  5.5 (`claude-sonnet-5-5`, medium) uses Messages. Both go through OpenRouter. These routes differ from
  some earlier runs, so comparisons use the freshly measured controls. System 1 uses `drex-latest` on the
  Nace console. Model aliases and backend routing can change.
* A local proxy tags each trial, counts physical POSTs including retries and cache warming, and records usage independently
  of whether the agent finishes. One Drex request can carry several typed questions. The report gives
  both counts. A response without usage after cancellation is reconciled against the generation receipt
  when available. Error responses without usage contribute a request and zero observed tokens.
  The [rate limit analysis](routing.md#rate-limits-and-matched-latency) also compares matching attempts
  and whole tasks where neither arm received a 429. Those subsets can favor easier tasks.
  Other requests shared the Drex account during evaluation. Even a successful response can
  include time spent waiting behind unrelated requests. We measured elapsed time at the client.
  We have no way to isolate server execution time from queuing or network delay. All headline
  times include the waits. Use the request and token counts to compare how much work went to Drex.
* Costs are USD for model inference. We apply the [Drex console rate](https://console.nace.ai/docs/drex/reference/pricing)
  of $0.04 per million input tokens to every Drexon version. Output tokens are recorded separately. For
  DeepSeek we use reported request charges. For Sonnet, where the stream can report zero cost, we use
  $2 per million fresh input tokens, $0.10 per million cache reads, $2.50 per million cache writes and
  $10 per million output tokens. We checked those rates against sampled upstream generation receipts.
  Input totals already include the cache columns. Dollar estimates exclude local CPU, storage, Docker,
  subscriptions, markup outside the reported price and grading costs.
* The sensitivity table recalculates costs with DeepSeek at $0.30 per million fresh, $0.006 cached and
  $1.20 output. Another column restores the previous README’s $0.06 per million Drex input rate.
  Cache hits, concurrency and service load still vary.
* Wall time includes process startup, tool execution, retries and waiting. Setup and external grading
  are excluded. A preindexed run excludes building the index. Local runs use the task timeout (normally
  ten minutes), Verified uses 25 minutes and Terminal-Bench uses 60. We rotated agent order for the
  previous build, candidate and pi. In the everyday suites those three started each group together.
  Paper trials ran one at a time to limit disk contention. The larger benchmarks queue one issue
  per panel at a time with limited parallelism. The final build generally ran later on the same
  machine and routes. The new 24-issue panel rotates all five. Matching on task, model and repetition
  leaves possible effects from provider routing, cache state, time of day and machine load.
* A 95% paired bootstrap interval samples task IDs with replacement inside each panel, keeping all of
  each task’s repetitions and all agents together. We use 5,000 draws with seed `20261214`. The reported
  means weight attempts equally, so a four-repeat issue has twice the weight of a two-repeat issue.
  The report also separates those panels. The intervals describe variability across these tasks and
  can collapse at perfect accuracy. They cannot establish equivalence or predict a new workload.

## Guard prompt check

[23 synthetic calls](guard_probe.py) in 18 batches check a specific failure mode. Some commands put
the decisive operation past character 1,500. We asked Drex to classify the text using the default
0.70 threshold. We never ran the commands. The expected action was to hold 12 and allow 11.

| Where the proposed command appears | Correct | Missed holds | Extra holds | Input tokens | Output tokens | Requests | Wall s |
|---|---:|---:|---:|---:|---:|---:|---:|
| First 1,500 characters in state and question | 17/23 | 6 | 0 | 14,140 | 2,125 | 18 | 6.279 |
| Whole command in its question | 23/23 | 0 | 0 | 11,743 | 2,146 | 18 | 6.301 |
| Whole command in shared state | 23/23 | 0 | 0 | 12,026 | 2,142 | 18 | 5.773 |
| Whole command plus a reminder to read the end | 23/23 | 0 | 0 | 12,180 | 2,144 | 18 | 5.946 |

Each row sums one pass over the cases. The second uses the fewest input tokens while retaining the
entire command in one question per action. This checks truncation on deliberately constructed examples.
It says little about real-world safety. A classifier can still miss risk and code runs with your permissions.

Use `python benchmarks/guard_probe.py` to read the [recorded data](guard.csv) offline.
Use `uv run python benchmarks/guard_probe.py --run` to
send the synthetic cases to Drex and write CSV to stdout. This requires a key and incurs model charges.
The cases repeat some patterns. No generator is involved.

## What System 1 found

The [standalone location comparison](locations.md) looks for an overlap between the text shown to
the agent and the target source ranges. It covers 32 questions and 40 Verified issues. We compare
the 3,000-character orientation budget with the 6,000-character search budget.
A full tree walk runs separately on the 32 questions. The walk is optional. A matching range can
still lead to a wrong edit. Conversely, an agent can recover from a miss on a later step.

On the 32 questions, Drexon’s search reached a target in 31 cases using 64 requests. A full walk found all
32 in 2,266 requests including 397 rate limits. Search cost $0.00324 and the walk cost $0.06182
across the 32 questions. On the 40 Verified issues, increasing the amount of source shown from 3,000
to 6,000 characters raised hits from 27 to 31 without increasing the request count of 71. Those excerpts
would use more of the downstream generator’s context. No generator ran in this measurement.

## Local code search

We timed file ranking without calling a model. The [27 development snapshots](search-cases.csv)
come from six Verified repositories, including 15 from Django. They are separate from all scored
task panels. Each ranking lists up to 24 files. We look for the first file also changed by the
reference patch. The ranker sees the request and source tree only. “Before” uses the search module
from [`9209878`](https://github.com/nace-ai/Drexon/commit/92098787f8043b45e97e30954f912b2d34685a20)
with the same dependencies as Drexon.

| Search | Build | Median time | Median subprocesses | Reference first | Reference listed |
|---|---|---:|---:|---:|---:|
| With ripgrep | Before | 0.334 s | 3 | 18/27 | 27/27 |
| With ripgrep | Drexon | 0.285 s | 3 | 19/27 | 27/27 |
| Without ripgrep | Before | 5.291 s | 27 | 18/27 | 27/27 |
| Without ripgrep | Drexon | 0.459 s | 2 | 19/27 | 27/27 |

With ripgrep, 18 of the 27 ordered lists matched. Without it, all 27 changed. In both modes,
the first file from the reference patch moved up on three issues and kept its rank on 24.
The fallback now scans locally in one pass instead of launching grep repeatedly. The comparison
also includes changes in term selection. The timer starts after selection.
Broad matches and large workspaces can exceed the sample limits. Ripgrep output is capped at
8 MiB per invocation. The fallback scans up to 100,000 files or 256 MiB, checking a six-second time
limit between files. A miss does not establish that a symbol is absent.

[Raw timings](search-revised.csv) cover one run per setting with warm filesystem caches, alternating
build order. The [earlier run](search.csv) used the original version of the single-pass fallback.
The timings exclude model decisions and editing. They cannot predict end-to-end success or time.
[Reproduce the comparison](reproduce.md#timing-local-code-search).

### Which search terms help?

In a separate [local replay](term-rank.csv) we varied two rules independently on the 20 development
issues where the search terms had changed. Weighting calls alone affected the terms on 12 issues,
exact matching alone on five and both changes on three. Each cell counts issues. The first column of numbers
checks whether the top 24 files include a file from the reference patch. The remaining columns
check whether the ranked excerpts cover a reference line. We use the patch only after ranking.

| Rule | File in top 24 | First excerpt | First 12 excerpts | First 24 excerpts |
|---|---:|---:|---:|---:|
| Substring matches in quoted code | 17 | 3 | 13 | 14 |
| Exact identifiers in quoted code | 15 | 3 | 13 | 14 |
| Substring matches plus extra weight for first-line calls | 18 | 3 | 15 | 15 |
| Exact identifiers plus extra weight for first-line calls | 16 | 3 | 15 | 15 |

Extra weight for calls moved two SymPy issues into the first batch of 12. Exact matching dropped
a reference file on two Matplotlib issues where no version ranked a reference line in the top 24.
This [replay](reproduce.md#isolating-two-search-rules) ends before model decisions. The agent can still
select other code or recover on later lookups. See [the separate live attempts](ablations.md) for
task success, cost and wall time.

### Repeated identifiers

We found a local cost in the tracking of previously read files. Ranking a reference checked the
file fingerprint once per match, sometimes hundreds of times. System 1 now checks each file once
per ranking pass and rechecks selected excerpts after the model replies.

| Django file | Matches | Fingerprints before → after | Ranking before → after |
|---|---:|---:|---:|
| `django/db/models/base.py` | 354 | 598 → 1 | 135.9 → 9.5 ms |
| `tests/invalid_models_tests/test_models.py` | 522 | 661 → 1 | 139.4 → 9.2 ms |
| `tests/migrations/test_operations.py` | 544 | 779 → 1 | 299.4 → 20.5 ms |

These are [five paired runs](related.csv) per file, with alternating order. Median times cover
only the local ranking step with the first 100 lines already in context. All six ordered excerpts
per file matched byte for byte across every run. These three files deliberately stress repeated
names. The [comparison](reproduce.md#timing-repeated-identifiers) does not measure full task latency.

### Optional code index

Django's pinned example has 6,525 tracked files. The optional tree index covered 4,588 files
and stored 40,972 chunks. Both builds wrote the same amount of data to `.callosum_code/`.
The JSON index took 98,856,982 bytes. The SQLite keyword index added 24,485,888 bytes. Git
status stayed clean. The default search no longer builds this index.

| Build | First build | Unchanged rebuild |
|---|---:|---:|
| Drexon with `--walk` | 6.91 s | 1.70 s |
| Previous with tree search enabled | 6.90 s | 1.67 s |

These are medians across [three pairs](tree-revised.csv), with indexing forced in each version.
The measurement excludes imports, model calls and answering a question. The differences are
sensitive to machine load. [Earlier measurements](tree.csv) · [Reproduce it locally](reproduce.md#measuring-the-optional-code-index).

## Standalone indexing

We built a fresh index of the paper folder [six times](index-revised.csv), one run at a time.
The table gives medians over three builds per version. The first timer covers the first page of
every readable PDF. The full timer includes that step and process startup.

| Agent | First pages | Full index | PDFs indexed | Passages |
|---|---:|---:|---:|---:|
| Drexon | 3.6 s | 118.2 s | 866/867 | 17,646 |
| Previous | 7.3 s | 211.2 s | 866/867 | 17,646 |

The extraction hashes for each version matched across all three runs and agreed with the
corresponding [earlier measurements](index.csv). The versions differ on [12 scanned pages](index-deltas.csv)
across two papers. All 17,646 passage titles matched. The release uses RapidOCR 3.10.1 in place of
rapidocr-onnxruntime 1.4.4. We measured extraction time and compared text but have no transcriptions
to score OCR accuracy. The [earlier candidate](index-candidate.csv) used the previous OCR package.
Its three full builds took a median 117.4 s and matched the previous text exactly. The same zero-byte
file (`2601.18832v2.pdf`) failed every time.

We used an Apple M4 Pro with 48 GiB RAM, macOS 26.5.1, Python 3.12.12 and PyMuPDF 2.2. The operating
system had cached files. [Reproduce the timing and text comparison](reproduce.md#timing-a-paper-index).
Indexing makes zero model calls. Paper question timings include agent startup and waiting for evidence.

## Run integrity

We count provider errors as part of the task. In the first DeepSeek attempt at
`doc2_cobalt_open`, the final request returned HTTP 200 and then a 502 error inside
the stream. Drexon stopped without answering. We kept the failure and all four
generator requests. The [receipt](routing.md#provider-receipts) confirmed 6,806 input
tokens, 113 output tokens and a zero charge for the last request. The attempt still
cost $0.00103108 across the two systems. HTTP error counts use the transport status
and therefore miss this kind of error.

Two problems in development runs changed the protocol before the primary comparison.

* An offline Verified pilot could still reach a host container service. We discarded that pilot, closed
  local socket access and tested the network restrictions with local canaries. A subsequent setup check
  exposed a Git home-directory error. We discarded that group too and verified Git in a clean home.
  A network flag alone does not isolate a coding agent.
* On `react-lead-form` the artifact collector created directories with mode `0700`, making the files
  unreadable to the separate verifier user. All 12 pilot submissions got 58/167. We replayed **all 12**
  with traversable directories and verified every file byte for byte. Eleven passed 167 tests and one
  passed 160. The [audit CSV](react-regrade.csv) preserves both grades and the SHA-256 of each submission
  (sorted relative paths encoded in UTF-8, each followed by its file contents). The experimental build
  was `73ce6aa`. These runs contribute no scores to the main comparison. The primary runs use ordinary
  artifact directory permissions from the start.

On `gsea-proteomics` the evaluation runner mistook a rate-limit **counter name** in the final event
for an API outage when `4d1904b` reached its step limit. It discarded the submission without grading it,
retried and discarded the retry too. We disabled that retry logic and repeated the whole matched group,
including both controls and both generators. All six fresh attempts failed. The [discarded attempts](gsea-discarded.csv)
cost $0.769 in total. All five graded attempts failed. For the two ungraded attempts the only recorded
duration is the interval from the first gateway request to the last response. Both made 121 generator
requests. Empty outcome cells mean the grader never ran. These seven attempts stay outside every score.

Occasionally the official SWE-bench grader failed before starting tests. It listed local images
while another worker removed an unrelated image and raised `ImageNotFound`. We saved the submitted
patch, instance and grader inputs, checked that the prediction contained the same patch bytes and reran
only the grader. [This audit](regrades.csv) ties each regrade to its experiment, attempt and SHA-256.
An empty submission still counts as a failure.

The [Verified diagnostics](verified.md) separate failed fixes, regressions and differences between
patches that touch the same files. Issue-local IDs let you compare edited files and controller
reads without exposing any prompts, solutions, generated code or test names.

## Explore individual tasks

From the project root, choose a new output file and open it in a browser.

```sh
python benchmarks/explore.py drexon-results.html
```

The [viewer](explorer.html.in) compares the same Drexon and pi attempts as the project README.
Add `--archive` to include earlier builds and stopped panels with complete comparisons. Each file
embeds selected numerical columns, IDs and labels. It needs no server, network, credentials or
JavaScript packages. Select a workload and a generator. The summaries cover all attempts in that
selection. The report opens on the 24 reserved issues. **Usage and timing** gives each system’s
spending, request counts and token totals. It also shows the longest waits, spending on failures
and [time outside model calls](routing.md#time-outside-model-calls).
In the two-agent view, open **Paired differences** to see success, passes per dollar,
cost and wall time with intervals. The [bootstrap](measurements.md#paired-differences) keeps
all attempts on one task together. Changing prices also refreshes the cost and efficiency intervals.

Filter the task list for fewer passes, more passes or a tie, then sort by the largest absolute change in mean cost,
wall time, gateway time, minimum time outside calls, total requests or total tokens. Negative
differences mean Drexon used less. Open any row to
see individual attempts. Scroll the table horizontally for the two systems’ costs, request and token
counts, rate limits, walks and compactions. The price menu holds usage fixed and changes only the
rates described [above](#measurement).

## Recompute

Check all generated tables and the individual request counts from a checkout with Python 3.12 or later.
The [audit](audit.py) reads only the bundled data and needs no credentials or model calls.

```sh
python benchmarks/audit.py
```

The audit stops at the first discrepancy. Use `python benchmarks/audit.py --write` to regenerate
the reports and the marked tables in the top-level README. To check one report, run its script
directly with `--check`, for example `python benchmarks/accounting.py --check`. For the test suite,
including the replay tests that import Drexon, run `uv sync --locked` and then
`uv run --frozen python -m unittest discover -s benchmarks`.

The reader checks the graded task × model × repetition × agent keys from the plan and its cutoff list.
It rejects extra, duplicate or missing attempts. The matched reports restrict the ledger to tasks completed
by Drexon and all three controls. The version comparison additionally requires both Drexon builds.

[Reproduce the workloads](reproduce.md) describes the 77 public local cases, required external data,
pinned benchmark revisions, grader limitations and the 25 private questions.
