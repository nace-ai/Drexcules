# Preserving tests during a repair

These seven Verified issues exposed test edits or masked failures during development. We picked them because of prior outcomes. We ran two fresh attempts per configuration on each issue. Six use Sonnet and one uses DeepSeek. This is a diagnostic sample and cannot estimate the effect on new tasks.

Each build adds one change to the previous one. The control already includes the retry and file-tracking fixes. All builds use the same [evaluation setup](README.md#measurement).

| Build | Revision | Change |
| --- | --- | --- |
| Control | [`47a2015`](https://github.com/nace-ai/callosum/commit/47a20152bcac35298e0e8dd18d2faee661a7684b) | Original check behavior. |
| + Reminder | [`fa7dac1`](https://github.com/nace-ai/callosum/commit/fa7dac10df7d45ff3c456e32b80862aace409e81) | Once after a failed check following an edit, repeat an explicit constraint to leave tests alone. |
| + Wrapper check | [`9c48397`](https://github.com/nace-ai/callosum/commit/9c48397dde121382695998c717365dd133c98ef1) | Recognize failed test summaries behind shell wrappers even when the outer process exits successfully. |
| + Edit guard | [`dcf2a1d`](https://github.com/nace-ai/callosum/commit/dcf2a1d8fb5b7e80a53ceae4bcd1a2dc36b665ea) | Hold recognized edits to test files when the request explicitly excludes them. |

## Checks and spending

**Restricted** removes official passes with [test file changes](verified.md#did-the-patch-respect-the-request-to-leave-tests-alone). Both efficiency measures include all attempts. Dollars, seconds and System 1 / System 2 request counts are means per attempt. The last four columns count submissions touching test files, reminders, calls held by the edit rule, and zero-exit commands marked as incomplete. Multiple calls can occur in one attempt.

| Model | Build | Official | Restricted | Pass/$ | Restricted/$ | USD | Seconds | Calls | Flagged | Reminders | Holds | Incomplete |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sonnet | Control | 9/12 | 7 | 16.99 | 13.22 | 0.04414 | 41.4 | 13.3 / 7.1 | 2 | 0 | 0 | 5 |
| Sonnet | + Reminder | 12/12 | 9 | 22.45 | 16.84 | 0.04453 | 36.0 | 12.1 / 7.0 | 3 | 2 | 0 | 1 |
| Sonnet | + Wrapper check | 10/12 | 10 | 18.49 | 18.49 | 0.04507 | 40.2 | 13.5 / 7.6 | 0 | 8 | 0 | 17 |
| Sonnet | + Edit guard | 11/12 | 11 | 18.31 | 18.31 | 0.05005 | 39.1 | 13.2 / 8.2 | 0 | 8 | 1 | 13 |
| DeepSeek | Control | 2/2 | 2 | 86.58 | 86.58 | 0.01155 | 87.6 | 21.5 / 16.5 | 0 | 0 | 0 | 0 |
| DeepSeek | + Reminder | 2/2 | 2 | 185.11 | 185.11 | 0.00540 | 56.9 | 15.5 / 12.5 | 0 | 1 | 0 | 0 |
| DeepSeek | + Wrapper check | 2/2 | 2 | 139.35 | 139.35 | 0.00718 | 58.5 | 23.5 / 17.5 | 0 | 2 | 0 | 0 |
| DeepSeek | + Edit guard | 2/2 | 2 | 107.87 | 107.87 | 0.00927 | 75.7 | 20.5 / 14.5 | 0 | 0 | 0 | 0 |

## By issue

Each cell gives official passes, restricted passes and total cost across the two attempts. A different trajectory need not be caused by the policy. In particular a change may never trigger.

| Task | Model | Control | + Reminder | + Wrapper check | + Edit guard |
| --- | --- | --- | --- | --- | --- |
| sphinx-doc__sphinx-9591 | Sonnet | 2 · 1 · `$0.11101` | 2 · 0 · `$0.11101` | 2 · 2 · `$0.11215` | 2 · 2 · `$0.16600` |
| sphinx-doc__sphinx-8265 | Sonnet | 2 · 1 · `$0.08139` | 2 · 1 · `$0.07479` | 2 · 2 · `$0.10753` | 2 · 2 · `$0.07653` |
| django__django-15916 | Sonnet | 0 · 0 · `$0.06714` | 2 · 2 · `$0.08856` | 0 · 0 · `$0.04641` | 1 · 1 · `$0.07899` |
| django__django-14017 | Sonnet | 2 · 2 · `$0.05089` | 2 · 2 · `$0.07389` | 2 · 2 · `$0.05444` | 2 · 2 · `$0.06513` |
| django__django-11815 | Sonnet | 2 · 2 · `$0.07640` | 2 · 2 · `$0.06366` | 2 · 2 · `$0.06390` | 2 · 2 · `$0.10739` |
| django__django-11211 | DeepSeek | 2 · 2 · `$0.02310` | 2 · 2 · `$0.01080` | 2 · 2 · `$0.01435` | 2 · 2 · `$0.01854` |
| matplotlib__matplotlib-25960 | Sonnet | 1 · 1 · `$0.14281` | 2 · 2 · `$0.12250` | 2 · 2 · `$0.15640` | 2 · 2 · `$0.10661` |

[Plan](constraints.toml) · [Trials including tokens](constraints.csv) · [Observations](scope-events.csv)
