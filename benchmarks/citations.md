# Evidence for code-location answers

The controller sometimes supplied a useful helper name without enough code to explain it.
An answer could point to the right definition and still need another search. We tested two changes.

| Configuration | Revision | Change |
| --- | --- | --- |
| Control | [`dcf2a1d`](https://github.com/nace-ai/callosum/commit/dcf2a1d8fb5b7e80a53ceae4bcd1a2dc36b665ea) | Existing evidence and answer instructions. |
| Answer cue | [`f374060`](https://github.com/nace-ai/callosum/commit/f37406004bdf9b9345abcb22e06057fd0f2ce08b) | Ask for the file and symbol for each relevant step. Batch requests for any missing evidence before answering. |
| Cue + helper | [`ae661c0`](https://github.com/nace-ai/callosum/commit/ae661c01655c3a383ab3416c369ae77f63acf8fc) | Also share at most one short Python definition from the same file, chosen from existing candidates using calls in the excerpt. |

Each build ran once on the 23 location questions with each generator. We then ran two more
attempts on five cases selected after a missing citation or a second answer in development.
We rotated the order within each group. Keep the additional repeats separate. These prompts
were used for development and do not measure repository repair performance.

Dollars, seconds and System 1 / System 2 requests are means over all attempts. Cue and helper
count attempts using each feature. Looks counts generator requests for more evidence. Multiple
counts attempts with more than one written answer. First counts initial answers meeting the
same string checks used on the last answer. A matching name alone cannot establish that
the explanation was correct. The last column counts HTTP 429 responses.

| Group | Model | Build | Pass | Pass/$ | USD | Seconds | Requests | Cue | Helper | Looks | Multiple | First | 429s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All 23 | DeepSeek | Control | 23/23 | 1,008.04 | 0.00099 | 6.6 | 6.7 / 2.3 | 0 | 0 | 31 | 0 | 23 | 8 |
| All 23 | DeepSeek | Answer cue | 23/23 | 920.08 | 0.00109 | 6.9 | 7.3 / 2.5 | 23 | 0 | 37 | 0 | 23 | 12 |
| All 23 | DeepSeek | Cue + helper | 23/23 | 1,019.45 | 0.00098 | 6.0 | 6.8 / 2.1 | 23 | 7 | 27 | 0 | 23 | 7 |
| All 23 | Sonnet | Control | 23/23 | 73.19 | 0.01366 | 6.8 | 6.2 / 1.3 | 0 | 0 | 7 | 1 | 23 | 10 |
| All 23 | Sonnet | Answer cue | 23/23 | 65.23 | 0.01533 | 6.9 | 6.1 / 1.7 | 23 | 0 | 14 | 1 | 23 | 7 |
| All 23 | Sonnet | Cue + helper | 23/23 | 66.76 | 0.01498 | 6.7 | 6.0 / 1.5 | 22 | 5 | 12 | 0 | 23 | 11 |
| Five repeated | DeepSeek | Control | 10/10 | 977.59 | 0.00102 | 6.7 | 6.4 / 2.5 | 0 | 0 | 16 | 0 | 10 | 0 |
| Five repeated | DeepSeek | Answer cue | 10/10 | 999.87 | 0.00100 | 5.7 | 6.1 / 2.4 | 10 | 0 | 14 | 0 | 10 | 0 |
| Five repeated | DeepSeek | Cue + helper | 10/10 | 939.04 | 0.00106 | 5.8 | 6.1 / 2.3 | 10 | 4 | 13 | 0 | 10 | 0 |
| Five repeated | Sonnet | Control | 10/10 | 77.09 | 0.01297 | 6.3 | 5.4 / 1.5 | 0 | 0 | 3 | 2 | 10 | 0 |
| Five repeated | Sonnet | Answer cue | 10/10 | 66.93 | 0.01494 | 7.5 | 5.9 / 2.2 | 10 | 0 | 9 | 2 | 10 | 0 |
| Five repeated | Sonnet | Cue + helper | 10/10 | 85.37 | 0.01171 | 5.2 | 5.0 / 1.2 | 10 | 4 | 2 | 0 | 10 | 0 |

We kept the control. All three passed every string check. On the full set the cue
increased mean cost for both models. Adding the extra helper to the cue reduced that
cost, but Sonnet still spent more than the control. On the five repeated cases, the
same combination saved money with Sonnet and cost more with DeepSeek. The reversals
and small samples give us little reason to expand the default context.

[Design](citations.toml) · [Trial data](citations.csv) · [Event counts](citation-events.csv)
