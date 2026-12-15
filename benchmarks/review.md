# Can System 1 catch a weak patch before stopping?

The first comparison on the 36 original Verified issues gave Drexon 78 passes in 96
attempts and the previous harness 81. Two issues accounted for all four matched losses.
Drexon also gained one pass elsewhere. [Initial reads and submissions](verified.md)
and the graded traces suggested two different problems.

* On `django__django-15916`, every Drexon patch edited the forms module. Only one
  passed. The three failures missed a custom field callback defined in form metadata.
* On `matplotlib__matplotlib-24177`, all four initial lookups focused on `_axes.py`.
  Both failing fixes changed that file. Both passing fixes changed `_base.py`,
  where the axes calculate limits for a patch. The missing behavior concerned
  autoscaling a small range.

The previous harness recorded no tree walk on the four attempts it won. Drexon returned
a local summary on all eight attempts across both issues. The summaries reported local
checks or their absence. Local success did not always predict the official grade.

## Plan

We fixed this comparison after inspecting the failures, before collecting new attempts.
It is a development diagnostic on selected issues. It uses none of the 24 reserved issues.

1. Use both regressions and one comparison issue per repository from the same four-repeat
   panel. For each repository take the lowest numeric issue ID where Drexon, the previous
   harness and pi each passed all four attempts.
2. Use [the measured build](https://github.com/nace-ai/Drexon/commit/97559787bce8dd7f9219a82ede2d73442a3b6901),
   the [Verified worker](reproduce.md#larger-benchmarks) and Sonnet with medium effort.
   Run both conditions four times per issue in fresh sessions, for 32 attempts in all.
   Use one worker for this experiment. Within an issue, run both settings for each
   repetition in the order below.

| Issue | Role | First setting |
| --- | --- | --- |
| `django__django-15916` | Regression | Review |
| `django__django-11749` | Comparison | Default |
| `matplotlib__matplotlib-24177` | Regression | Default |
| `matplotlib__matplotlib-23314` | Comparison | Review |

3. For **Default**, use the normal worker command. For **Review**, add only
   `--review back` after the executable. When System 1 is ready to finish after an edit,
   it can [read the diff](../src/drexon/abilities/finish/__init__.py) against the request.
   An estimate below 0.85 can trigger one return to System 2 for an edit. There is no
   early acceptance based on that estimate. System 1 still owns the loop.
4. Report grades per issue and setting. Count completed review decisions, scores below
   0.85, subsequent generation starts and direct edits after a low score. Also report
   passes per dollar, costs, requests, tokens and times including failures. No alternate
   setting replaces a primary score. Separate trials can diverge before a review.
   A pass after a low score alone cannot establish that the review fixed the patch.
