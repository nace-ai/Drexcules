# When should the controller stop?

## Follow-up design

System 1 can propose stopping before System 2 has written a final answer. The default
requires 0.90 confidence in that choice. A generated answer, a missing change or a promised
step can each affect how the [controller](../src/drexon/runtime.py) acts. Lowering
`--done-sure` to 0.50 changes one check. System 1 still owns the next step.

On the 13 search issues, the [first experiment](ablations.md#stopping-confidence-on-13-verified-issues--deepseek)
with DeepSeek recorded 20 passes in 26 attempts at 0.90 and 23 at 0.50. It also recorded a
lower cost at 0.50. The issue sample is small. A fresh model response early in a run can
change both the submitted fix and how much it costs to check. We designed the replication
after seeing that result. Treat both experiments as development evidence.

We fixed the following plan before starting the replication.

* Use the [same wheel](https://github.com/nace-ai/Drexon/commit/97559787bce8dd7f9219a82ede2d73442a3b6901)
  as the main report. Run all 13 `swe-light` issues in [plan order](plan.toml).
  No issue from the 24-case reserved panel enters this analysis. Keep the primary defaults fixed.
* Run two **new** repetitions per issue at each setting with each generator, for 104
  attempts. Use the [Verified procedure](reproduce.md) with the same prompts, limits,
  environments and official grading. Add only `--done-sure 0.5` in the alternative.
  Alternate which setting runs first by issue, starting at 0.90. Start with DeepSeek then
  Sonnet, reversing generator order every two issues. Within an issue run repetition,
  then setting, then generator. Pair by issue, generator and repetition.
* Report each generator separately. Count successes, successes per dollar of total model
  cost, wall time, requests and tokens including failures. Bootstrap matched issues,
  keeping their repetitions together. The goal is to see whether the lower threshold
  preserves task success while saving cost and time on each generator. These samples
  cannot establish equivalence.
* On each 0.90 attempt, locate the first recorded `sure` decision with a 0.90 bar and a
  `done` probability in [0.50, 0.90). Count subsequent generation starts, elapsed trace
  time and successful direct edits or writes to submitted files outside recognized
  test paths. Shell edits can escape this count. These are observed continuations.
  Other guards may still have required more work at 0.50, and the final grade applies
  only to the submitted patch. A continuation does not imply that all of its cost was avoidable.
* Keep the two settings separate even if no such decision occurred. Include both
  repetitions in all totals. Do not select a setting by the best single run.

## Results

The earlier DeepSeek advantage of three additional passes at 0.50 did not repeat.
Fresh attempts on the final build produced equal pass counts at both settings.

| Generator | Confidence | Pass | Total model spend | Passes per dollar | Mean seconds |
| --- | --- | ---: | ---: | ---: | ---: |
| [DeepSeek](ablations.md#stopping-confidence-replication-on-13-verified-issues--deepseek) | 0.90 | 20/26 | $0.28187 | 70.95 | 72.7 |
| DeepSeek | 0.50 | 20/26 | $0.21129 | 94.66 | 56.2 |
| [Sonnet](ablations.md#stopping-confidence-replication-on-13-verified-issues--sonnet) | 0.90 | 21/26 | $0.81823 | 25.67 | 25.5 |
| Sonnet | 0.50 | 21/26 | $0.81164 | 25.87 | 20.6 |

At 0.50 the runs cost 25.0% less with DeepSeek and 0.8% less with Sonnet. They finished
sooner on average with both generators. Each generator had two pairs with different grades,
one win for each setting. Of these four pairs only one recorded a rejected stop at 0.90.
The 95% paired interval for the difference in pass rate spans −11.5 to +11.5 percentage
points with each generator. Both intervals for the difference in passes per dollar include
zero. The [attempts](experiments.csv) are fresh, so choices can differ before either
setting comes into play.

**Decision.** We kept 0.90 as the default. The time savings warrant a larger trial. These
13 issues leave material uncertainty about lost fixes, and the controller sometimes
changed submitted files after declining to finish. We have no early patch grade to tell
whether those changes helped. The 24 reserved issues stay outside this comparison.

## Spending after a rejected stop

How much of the cost difference could come from continuing after a `done` score between
0.50 and 0.90? We counted new requests after the first such rejection on each default
attempt. This is observed spending. A lower threshold could still require work, including
a final generation. A fresh run can also diverge much earlier.

* **DeepSeek.** The default cost $0.07058 more overall. Its calls started after rejection
  cost between $0.03215 and $0.03527. Even removing every one of those calls would explain
  only about half the difference.
* **Sonnet.** The default cost $0.00660 more overall. Its calls started after rejection cost
  between $0.05383 and $0.05539. Other differences between the attempts offset most of it.

The [gateway ledger](stopping-requests.csv.gz) covers 4,814 HTTP requests across the original
52 attempts and the 104 new ones. It uses the [same columns](routing.md#reading-the-file)
as the main ledger. Here `attempt` is the one-based position in [experiment order](experiments.toml)
after selecting just `light` and `finish`. The [trace summary](stopping.csv) records how many
generations started after rejection. We matched all 2,090 generation starts to their completed
usage by event ID, then checked tokens, cache usage and cost against the ordered generator
requests. Each start had one successful request and no generations overlapped in an attempt.

[The calculation](stopping.py) takes the last `later` generator requests in each attempt.
The gateway and controller use different time origins. We know that the previous generation
started before the rejection and the next one started after it. For the lower bound, include
Drex calls starting strictly after the next generator request began. For the upper bound,
include Drex calls starting at or after the previous generator request began. Without a next
generation no Drex call is certain to be later. Without a previous generation all are possible.
Attempts without a rejection contribute zero later cost to both bounds.
