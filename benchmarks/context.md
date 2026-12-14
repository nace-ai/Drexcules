# Replaying the first context compaction

We replayed 14 Terminal-Bench prefixes under the Frozen (`e5003e8`) and Previous policies. Each is the first compaction in a primary run of Previous or Candidate. These were the available traces when the replay batch ran. Later traces were never replayed because [collection stopped](terminal.md). The [cutoff list](plan.toml) names the sources. Both policies see the same events through that point. No commands or generator requests run in this replay.

The event logs include 466,838 characters in 448 tool results from generator calls. 35 reach the logging limit of 4,000 characters. Long outputs are tails. A duplicate in a replay can have a different unseen beginning. The live policy compares complete outputs. These measurements exclude reasoning and do not estimate the size or price of the next prompt.

| Policy | Eligible | Judged | Shortened | Chars saved | Batches | HTTP | HTTP errors | Failed batches | S1 in | S1 out | USD | Median s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Frozen | 94 | 94 | 56 | 151,950 | 19 | 19 | 0 | 0 | 84,877 | 3,272 | $0.00340 | 0.517 |
| Previous | 94 | 94 | 56 | 151,950 | 19 | 19 | 0 | 0 | 84,877 | 3,272 | $0.00340 | 0.471 |

Counts and costs are totals. Both policies protect the six most recent steps. The current policy removes older exact copies and judges up to 32 of the largest remaining outputs in at most four batches. Previous judges all eligible outputs. HTTP includes retries. Median wall time covers candidate selection, decisions and shortening per prefix.

| Source of trace | Traces | More characters saved by current | Same | Fewer |
| --- | --- | --- | --- | --- |
| Candidate | 8 | 0 | 8 | 0 |
| Previous | 6 | 0 | 6 | 0 |

Small differences can reflect decision variability. The 147 historical event streams used in the earlier README were unavailable. This fresh comparison cannot reproduce its prompt reduction estimate. See [the data](context.csv), [replay instructions](reproduce.md#replay-a-compaction), and [live context changes](measurements.md#live-context-compaction-on-terminal-bench).
