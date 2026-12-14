# Measuring Callosum

The goal is to solve at least as many tasks with lower total inference cost and less waiting. A pass costs the
same whether it took one request or fifty only if the sum of their charges is the same. We compare **passes per
dollar** within the same panel and model. A faster failure can raise that ratio. Always read the pass count
and elapsed time beside it.

## What runs

[The plan](plan.toml) names every task, repetition and model in the comparison. Every row has three arms.
The starting point is the version on main when work began, with client identification added to Drex calls.
The other two are Callosum with the new defaults and pi 1.5.2. Both Callosum builds use the same model
credentials, effort settings and guard policy for a given task. We use a fresh workspace and session per trial.
These panels test particular workloads. Combining tiny questions with hour-long tasks would produce a number
that says more about the mix than the agent.

* The everyday, code location, drive, editing and paper tasks reuse the previous fixtures and checkers. Each
  prompt runs three times, except the papers, which run twice from each starting state. Three reworded prompts
  stay separate. A preindexed folder starts with the same index for all three agents.
* The 36 SWE-bench Verified issues in the original comparison have two or four trials each. The 13 additional
  search cases run twice per model. All SWE-bench work runs with network access closed to the agent except
  for model calls. The official grader tests the patch in the project's own environment.
* Terminal-Bench 4.1 has two attempts on eight tasks and one on eight more per model. Each attempt gets
  60 minutes. Success requires the full verifier reward. The fraction of tests passed is a separate metric.
* An additional SWE-bench Verified sample has 24 issues and one attempt per arm with Sonnet. We fixed the
  sample before running those issues. The selection uses only IDs from the pinned 500-task dataset. Remove
  the [133 IDs](excluded.txt) identifiable in the existing panels, search experiments and local evaluation
  history. Sort the remaining IDs by SHA-256 of the UTF-8 selection prefix in the plan followed by the ID,
  in ascending byte order, and take the first 24. This sample is reserved for the final build. It cannot
  establish that the models have never seen the issues.

Earlier runs on the other panels informed implementation choices. We keep those comparisons separate from
the additional sample and distinguish development experiments from the main results. A refusal, fallback,
timeout or agent crash counts in the score. A broken grading environment is investigated before interpreting
a result. A repeat made to diagnose a failure does not replace the original attempt.
