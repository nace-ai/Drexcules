# When should the controller stop?

## Follow-up design

System 1 can propose stopping before System 2 has written a final answer. The default
requires 0.90 confidence in that choice. A generated answer, a missing change or a promised
step can each affect how the [controller](../src/callosum/runtime.py) acts. Lowering
`--done-sure` to 0.50 changes one check. System 1 still owns the next step.

On the 13 search issues, the [first experiment](ablations.md#stopping-confidence-on-13-verified-issues--deepseek)
with DeepSeek recorded 20 passes in 26 attempts at 0.90 and 23 at 0.50. It also recorded a
lower cost at 0.50. The issue sample is small. A fresh model response early in a run can
change both the submitted fix and how much it costs to check. We designed the replication
after seeing that result. Treat both experiments as development evidence.

We fixed the following plan before starting the replication.

* Use the [same wheel](https://github.com/nace-ai/callosum/commit/97559787bce8dd7f9219a82ede2d73442a3b6901)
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
