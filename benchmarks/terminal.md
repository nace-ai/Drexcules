# Terminal-Bench 4.1 ended early

Collection stopped by request at 2026-12-14T16:39:52Z after **92 of 192** primary attempts received grades. The four-way comparison contains **40 attempts on 3 tasks**. The queues ran in different orders. This intersection is a small, nonrandom sample. It cannot establish overall benchmark performance.

The [original plan](plan.toml) includes all 16 tasks. The cutoff section records exactly which builds finished each. Every reported build completed both generators and all planned repetitions of that task. Frozen refers to `e5003e8`. There are no measurements of the later build. The table combines generators only to show coverage. Each entry is passes over attempts. A dash means there was no grade. The [matched report](measurements.md#terminal-bench-partial-credit) separates generators and includes the verifier fractions.

| Task | Compared | Frozen | Previous | pi | Candidate |
| --- | --- | --- | --- | --- | --- |
| `bun-sourcemap-leak` | No | — | — | — | — |
| `embedding-drift-monitor` | No | — | — | — | — |
| `interleaved-vigenere` | No | — | — | — | — |
| `session-window-debug` | No | — | — | — | — |
| `react-lead-form` | No | — | — | — | — |
| `mvcc-lsm-compaction` | No | — | 0/4 | 2/4 | 1/4 |
| `fin-saccr-rwa` | Yes | 2/4 | 1/4 | 2/4 | 2/4 |
| `roy-polymorph-cn` | Yes | 0/4 | 0/4 | 1/4 | 0/4 |
| `glycan-ms2-elucidation` | Yes | 0/2 | 0/2 | 0/2 | 0/2 |
| `gsea-proteomics` | No | — | 0/2 | 0/2 | 0/2 |
| `music-harmony` | No | — | 0/2 | 0/2 | 0/2 |
| `foodstuff-beta-activity` | No | — | 0/2 | 0/2 | 0/2 |
| `nextjs-performance` | No | — | 0/2 | 0/2 | 0/2 |
| `mp-checkpoint-consolidation` | No | — | 1/2 | 2/2 | 2/2 |
| `intrastat-meldung` | No | — | 0/2 | 1/2 | 1/2 |
| `cad-model` | No | — | 0/2 | 0/2 | — |

## Accounting for the cutoff

All graded primary attempts stay in the [trial ledger](trials.csv) and [gateway audit](routing.md). Only complete four-way groups contribute to performance comparisons. Summed wall seconds can overlap.

| Primary group | Attempts | Model USD | Wall s | S1 requests | S2 requests | S1 input | S1 output | S2 input | S2 output |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Matched | 40 | 3.52095 | 9511.8 | 1,155 | 867 | 3,711,712 | 184,386 | 46,481,593 | 2,012,912 |
| Unmatched | 52 | 10.26225 | 23701.5 | 2,634 | 1,753 | 7,333,603 | 454,272 | 96,644,084 | 2,082,820 |

Three [interrupted attempts](interrupted.csv) have no verifier result. We count their observed model usage separately. Two generation receipts recovered missing usage from interrupted streams. Observed seconds measure the interval from the first model request through the last response at the gateway. All three used DeepSeek. The additional attempts used `--done-sure 0.5` on the release build.

| Group | Task | Agent | Repeat | Observed s | S1 requests | S2 requests | Model USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| additional | roy-polymorph-cn | Frozen 0.5 | 1 | 8.531 | 6 | 4 | 0.0010466 |
| additional | roy-polymorph-cn | Frozen 0.5 | 2 | 9.979 | 6 | 4 | 0.0009429 |
| primary | cad-model | Candidate | 1 | 416.225 | 47 | 32 | 0.0559370 |

Interrupted work cost $0.057926. None enters a pass rate or cost comparison. We also kept the [completed experiments](ablations.md) on the earlier candidate’s stopping policies and three pairs with and without context compaction. The proposed image and extended stopping panels did not complete. [Pilot results](development.md) stay separate.
