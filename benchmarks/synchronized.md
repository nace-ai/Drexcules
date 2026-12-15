# Starting all three agents together

Did the difference in start times between the primary runs change the comparisons?
We ran one extra attempt per agent in 172 matched groups on the local tasks.
Each group used the same prompt template, generator, effort and original checker. The server
task supplied a different local port to each worker. We rotated launch order and waited for
each group to finish before starting another. Each process used its own workspace, home and
session. These attempts stay outside all primary scores.

Drexon ran at [`9755978`](https://github.com/nace-ai/Drexon/commit/97559787bce8dd7f9219a82ede2d73442a3b6901),
the same revision as the [final local evaluation](followup.csv). The two controls used the
same versions as in the original evaluation. We fixed all revisions before this check.
The median spread from first to last launch was 34.6 ms. The maximum
was 3025.7 ms. These are monotonic offsets just before starting each process.
Both decision clients shared a Drex account. Concurrent traffic can add queuing delay.
Provider routing, cache state, machine load and random sampling can still differ.
One repeat gives little precision. These local tasks exclude the paper corpus and SWE-bench.

[Plan](plan.toml) · [Launch procedure](reproduce.md#starting-three-agents-together) · [Launch offsets](starts.csv) · [Individual attempts](synchronized.csv)

## Cost, completion and usage

Costs include failures and both systems. Pairs show System 1 / System 2. Costs, requests and
tokens are means per attempt. Cached reads are included in System 2 input. The last column
counts all HTTP 429 responses in the row. [Fixed prices](README.md#measurement) hold usage constant.

| Workload | Generator | Agent | Pass | Pass/$ | $ | Mean s | Median s | Fixed $ | Requests | Input | Output | Cached reads | 429s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Drexon | 13/14 | 1,133.98 | 0.00082 | 12.2 | 8.6 | 0.00232 | 6.5 / 2.7 | 10,225 / 10,566 | 2,132 / 619 | 6,811 | 0 |
| Everyday coding | DeepSeek | Previous | 14/14 | 785.75 | 0.00127 | 14.0 | 8.2 | 0.00318 | 14.9 / 4.0 | 18,306 / 14,374 | 2,520 / 698 | 9,179 | 3 |
| Everyday coding | DeepSeek | pi | 14/14 | 1,090.07 | 0.00092 | 18.1 | 7.4 | 0.00390 | 0.0 / 5.6 | 0 / 28,235 | 0 / 944 | 19,401 | 0 |
| Everyday coding | Sonnet | Drexon | 14/14 | 104.72 | 0.00955 | 12.6 | 8.0 | 0.00955 | 5.9 / 1.8 | 8,751 / 6,174 | 1,915 / 404 | 4,281 | 0 |
| Everyday coding | Sonnet | Previous | 14/14 | 86.44 | 0.01157 | 13.6 | 8.2 | 0.01157 | 5.2 / 2.5 | 7,680 / 9,965 | 1,322 / 490 | 7,730 | 0 |
| Everyday coding | Sonnet | pi | 14/14 | 68.95 | 0.01450 | 23.2 | 10.1 | 0.01450 | 0.0 / 4.0 | 0 / 13,211 | 0 / 663 | 10,476 | 0 |
| Code location | DeepSeek | Drexon | 23/23 | 941.66 | 0.00106 | 6.0 | 5.0 | 0.00259 | 6.9 / 2.4 | 12,476 / 11,489 | 3,235 / 438 | 6,389 | 0 |
| Code location | DeepSeek | Previous | 23/23 | 709.09 | 0.00141 | 6.2 | 4.6 | 0.00300 | 20.5 / 1.9 | 23,561 / 8,935 | 2,745 / 420 | 3,818 | 25 |
| Code location | DeepSeek | pi | 23/23 | 463.54 | 0.00216 | 8.2 | 6.3 | 0.00780 | 0.0 / 6.9 | 0 / 77,577 | 0 / 1,409 | 58,396 | 0 |
| Code location | Sonnet | Drexon | 23/23 | 70.58 | 0.01417 | 6.2 | 5.6 | 0.01417 | 5.7 / 1.5 | 9,654 / 8,568 | 2,712 / 358 | 4,672 | 0 |
| Code location | Sonnet | Previous | 23/23 | 64.10 | 0.01560 | 7.0 | 5.1 | 0.01560 | 20.4 / 1.4 | 21,952 / 8,628 | 2,565 / 366 | 4,378 | 26 |
| Code location | Sonnet | pi | 22/23 | 53.50 | 0.01788 | 8.3 | 6.4 | 0.01788 | 0.0 / 4.4 | 0 / 17,330 | 0 / 623 | 13,196 | 0 |
| Reworded prompts | DeepSeek | Drexon | 3/3 | 901.60 | 0.00111 | 7.2 | 5.3 | 0.00338 | 6.3 / 3.3 | 10,838 / 19,716 | 2,917 / 771 | 13,227 | 0 |
| Reworded prompts | DeepSeek | Previous | 3/3 | 474.16 | 0.00211 | 9.6 | 6.9 | 0.00412 | 41.0 / 2.3 | 36,884 / 11,424 | 4,019 / 729 | 5,632 | 7 |
| Reworded prompts | DeepSeek | pi | 3/3 | 568.28 | 0.00176 | 8.9 | 10.5 | 0.00742 | 0.0 / 6.3 | 0 / 54,231 | 0 / 1,744 | 37,205 | 0 |
| Reworded prompts | Sonnet | Drexon | 3/3 | 64.02 | 0.01562 | 7.1 | 5.1 | 0.01562 | 5.3 / 1.3 | 8,313 / 6,338 | 2,553 / 477 | 2,219 | 0 |
| Reworded prompts | Sonnet | Previous | 3/3 | 47.67 | 0.02098 | 7.0 | 6.4 | 0.02098 | 5.0 / 1.7 | 12,779 / 9,999 | 1,593 / 576 | 4,289 | 0 |
| Reworded prompts | Sonnet | pi | 3/3 | 59.19 | 0.01689 | 8.8 | 7.7 | 0.01689 | 0.0 / 3.7 | 0 / 12,854 | 0 / 667 | 9,129 | 0 |
| Company drive | DeepSeek | Drexon | 27/27 | 1,197.87 | 0.00083 | 7.6 | 7.0 | 0.00233 | 6.9 / 2.9 | 8,662 / 11,198 | 1,574 / 584 | 7,055 | 0 |
| Company drive | DeepSeek | Previous | 27/27 | 589.67 | 0.00170 | 10.8 | 10.9 | 0.00395 | 14.8 / 4.5 | 25,299 / 19,998 | 2,894 / 876 | 13,995 | 0 |
| Company drive | DeepSeek | pi | 27/27 | 587.79 | 0.00170 | 12.0 | 6.9 | 0.00715 | 0.0 / 7.8 | 0 / 57,581 | 0 / 2,002 | 42,619 | 0 |
| Company drive | Sonnet | Drexon | 27/27 | 95.98 | 0.01042 | 7.7 | 7.4 | 0.01042 | 6.6 / 2.0 | 7,906 / 9,021 | 1,526 / 360 | 6,685 | 0 |
| Company drive | Sonnet | Previous | 27/27 | 77.80 | 0.01285 | 8.8 | 8.7 | 0.01285 | 8.3 / 3.0 | 11,740 / 11,930 | 1,767 / 479 | 9,260 | 0 |
| Company drive | Sonnet | pi | 27/27 | 32.84 | 0.03045 | 10.2 | 8.8 | 0.03045 | 0.0 / 4.9 | 0 / 29,873 | 0 / 810 | 21,802 | 0 |
| Document edits | DeepSeek | Drexon | 19/19 | 1,167.52 | 0.00086 | 7.3 | 5.4 | 0.00218 | 7.0 / 2.8 | 8,825 / 11,021 | 1,475 / 613 | 7,545 | 0 |
| Document edits | DeepSeek | Previous | 19/19 | 788.00 | 0.00127 | 10.4 | 10.8 | 0.00354 | 10.5 / 4.9 | 16,566 / 18,774 | 1,974 / 1,005 | 13,460 | 0 |
| Document edits | DeepSeek | pi | 19/19 | 848.67 | 0.00118 | 7.7 | 6.4 | 0.00497 | 0.0 / 7.1 | 0 / 38,362 | 0 / 1,457 | 28,187 | 0 |
| Document edits | Sonnet | Drexon | 19/19 | 114.88 | 0.00870 | 6.8 | 5.3 | 0.00870 | 6.4 / 2.0 | 7,389 / 8,315 | 1,391 / 361 | 6,659 | 0 |
| Document edits | Sonnet | Previous | 19/19 | 82.41 | 0.01213 | 9.5 | 9.6 | 0.01213 | 8.2 / 2.8 | 10,922 / 10,746 | 1,647 / 586 | 8,761 | 0 |
| Document edits | Sonnet | pi | 19/19 | 53.95 | 0.01854 | 9.2 | 9.3 | 0.01854 | 0.0 / 5.1 | 0 / 19,097 | 0 / 785 | 15,438 | 0 |

## Same comparison, different launch window

Differences use Drexon minus the indicated control. Positive pass differences mean more
successes. Negative cost and time differences mean less spent and faster completion. We use
the same [paired task bootstrap](README.md#measurement) as the main report. Primary rows have
three attempts per prompt. Together rows have one. This comparison cannot isolate a time effect.

| Workload | Generator | Control | Launch | Pass, pp | Pass/$ | Cost, % | Mean time, % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | Previous | Primary | +0.0 [+0.0, +0.0] | +331.9 [+3.8, +622.1] | -28.3 [-43.9, -0.3] | -12.6 [-23.8, -3.9] |
| Everyday coding | DeepSeek | Previous | Together | -7.1 [-21.4, +0.0] | +348.2 [-9.7, +707.4] | -35.7 [-51.7, -8.3] | -12.6 [-23.5, -0.3] |
| Everyday coding | DeepSeek | pi | Primary | +2.4 [+0.0, +7.1] | +354.0 [+26.3, +572.1] | -28.5 [-42.5, -0.0] | -61.7 [-76.7, -14.7] |
| Everyday coding | DeepSeek | pi | Together | -7.1 [-21.4, +0.0] | +43.9 [-191.9, +251.2] | -10.7 [-29.8, +14.7] | -32.5 [-51.3, -3.7] |
| Everyday coding | Sonnet | Previous | Primary | +0.0 [+0.0, +0.0] | +8.1 [-18.6, +24.9] | -7.8 [-23.2, +16.5] | -6.7 [-20.1, +4.9] |
| Everyday coding | Sonnet | Previous | Together | +0.0 [+0.0, +0.0] | +18.3 [-17.4, +40.3] | -17.5 [-36.6, +15.4] | -6.9 [-20.0, +4.5] |
| Everyday coding | Sonnet | pi | Primary | +0.0 [+0.0, +0.0] | +33.9 [+19.0, +64.5] | -32.7 [-44.4, -23.4] | -48.3 [-63.0, -13.4] |
| Everyday coding | Sonnet | pi | Together | +0.0 [+0.0, +0.0] | +35.8 [+18.3, +69.7] | -34.2 [-47.2, -22.7] | -45.5 [-61.4, -7.7] |
| Code location | DeepSeek | Previous | Primary | +0.0 [+0.0, +0.0] | +511.9 [+334.8, +674.6] | -52.8 [-63.7, -36.3] | -26.4 [-40.1, -7.7] |
| Code location | DeepSeek | Previous | Together | +0.0 [+0.0, +0.0] | +232.6 [-24.5, +488.9] | -24.7 [-45.6, +3.0] | -2.9 [-22.6, +23.5] |
| Code location | DeepSeek | pi | Primary | -1.4 [-4.3, +0.0] | +524.2 [+352.8, +678.1] | -54.7 [-66.5, -36.7] | -27.7 [-39.3, -11.7] |
| Code location | DeepSeek | pi | Together | +0.0 [+0.0, +0.0] | +478.1 [+265.4, +719.2] | -50.8 [-64.2, -31.9] | -26.8 [-41.7, -7.2] |
| Code location | Sonnet | Previous | Primary | +0.0 [+0.0, +0.0] | +7.0 [-1.1, +16.6] | -9.7 [-21.1, +1.5] | -9.1 [-26.9, +14.5] |
| Code location | Sonnet | Previous | Together | +0.0 [+0.0, +0.0] | +6.5 [-4.8, +19.3] | -9.2 [-25.0, +7.3] | -10.9 [-30.1, +12.7] |
| Code location | Sonnet | pi | Primary | +11.6 [+1.4, +23.2] | +22.1 [+5.8, +38.7] | -21.5 [-36.0, -3.6] | -23.6 [-36.2, -9.2] |
| Code location | Sonnet | pi | Together | +4.3 [+0.0, +13.0] | +17.1 [+1.2, +32.5] | -20.7 [-37.7, +0.6] | -25.2 [-42.5, -2.8] |
| Reworded prompts | DeepSeek | Previous | Primary | +0.0 [+0.0, +0.0] | +343.9 [-246.1, +683.8] | -41.8 [-72.4, +44.1] | -13.7 [-50.3, +39.5] |
| Reworded prompts | DeepSeek | Previous | Together | +0.0 [+0.0, +0.0] | +427.4 [-462.4, +1100.5] | -47.4 [-80.6, +90.7] | -25.5 [-64.6, +80.3] |
| Reworded prompts | DeepSeek | pi | Primary | +0.0 [+0.0, +0.0] | +267.4 [+27.1, +508.1] | -32.5 [-53.9, -4.9] | -3.8 [-24.7, +25.1] |
| Reworded prompts | DeepSeek | pi | Together | +0.0 [+0.0, +0.0] | +333.3 [+62.7, +751.0] | -37.0 [-61.5, -3.4] | -19.5 [-54.1, +19.0] |
| Reworded prompts | Sonnet | Previous | Primary | +0.0 [+0.0, +0.0] | +10.8 [-16.1, +52.8] | -16.1 [-56.8, +31.9] | -18.6 [-42.6, +7.4] |
| Reworded prompts | Sonnet | Previous | Together | +0.0 [+0.0, +0.0] | +16.3 [-18.8, +60.5] | -25.5 [-66.1, +38.8] | +2.3 [-29.1, +45.4] |
| Reworded prompts | Sonnet | pi | Primary | +0.0 [+0.0, +0.0] | +3.8 [-11.6, +9.9] | -5.6 [-19.6, +16.2] | -9.3 [-23.5, -0.8] |
| Reworded prompts | Sonnet | pi | Together | +0.0 [+0.0, +0.0] | +4.8 [-11.1, +9.9] | -7.5 [-20.4, +12.1] | -19.1 [-34.1, -4.0] |
| Company drive | DeepSeek | Previous | Primary | -1.2 [-3.7, +0.0] | +464.2 [+359.6, +587.2] | -43.1 [-51.2, -33.5] | -26.0 [-35.1, -15.6] |
| Company drive | DeepSeek | Previous | Together | +0.0 [+0.0, +0.0] | +608.2 [+388.6, +833.8] | -50.8 [-61.5, -35.2] | -29.7 [-39.1, -17.9] |
| Company drive | DeepSeek | pi | Primary | -1.2 [-3.7, +0.0] | +550.6 [+359.3, +748.5] | -50.9 [-60.5, -37.9] | -29.6 [-45.8, -5.8] |
| Company drive | DeepSeek | pi | Together | +0.0 [+0.0, +0.0] | +610.1 [+369.8, +849.1] | -50.9 [-62.6, -33.0] | -36.6 [-56.8, -0.0] |
| Company drive | Sonnet | Previous | Primary | +0.0 [+0.0, +0.0] | +10.7 [-1.8, +27.0] | -11.6 [-25.0, +2.2] | -12.6 [-23.8, -1.3] |
| Company drive | Sonnet | Previous | Together | +0.0 [+0.0, +0.0] | +18.2 [+5.6, +34.0] | -18.9 [-30.8, -6.4] | -12.9 [-22.8, -2.1] |
| Company drive | Sonnet | pi | Primary | +3.7 [+0.0, +11.1] | +60.3 [+43.7, +80.7] | -64.1 [-72.5, -51.9] | -33.3 [-53.5, -4.1] |
| Company drive | Sonnet | pi | Together | +0.0 [+0.0, +0.0] | +63.1 [+47.3, +82.3] | -65.8 [-73.6, -54.8] | -24.6 [-43.4, -1.5] |
| Document edits | DeepSeek | Previous | Primary | +0.0 [+0.0, +0.0] | +788.1 [+550.2, +1129.0] | -53.7 [-62.9, -44.2] | -38.3 [-50.9, -25.4] |
| Document edits | DeepSeek | Previous | Together | +0.0 [+0.0, +0.0] | +379.5 [+74.6, +897.0] | -32.5 [-51.9, -8.9] | -30.4 [-44.8, -13.9] |
| Document edits | DeepSeek | pi | Primary | +0.0 [+0.0, +0.0] | +816.0 [+572.3, +1186.5] | -55.6 [-63.9, -46.5] | -25.8 [-41.8, -7.6] |
| Document edits | DeepSeek | pi | Together | +0.0 [+0.0, +0.0] | +318.9 [-49.2, +879.1] | -27.3 [-51.9, +6.0] | -5.6 [-30.2, +23.1] |
| Document edits | Sonnet | Previous | Primary | +0.0 [+0.0, +0.0] | +38.0 [+19.4, +68.8] | -32.5 [-45.6, -20.3] | -27.9 [-40.6, -14.8] |
| Document edits | Sonnet | Previous | Together | +0.0 [+0.0, +0.0] | +32.5 [+9.5, +65.5] | -28.3 [-43.5, -10.6] | -28.3 [-43.0, -12.5] |
| Document edits | Sonnet | pi | Primary | +1.8 [+0.0, +5.3] | +63.6 [+38.0, +104.4] | -53.6 [-65.4, -40.2] | -27.1 [-42.8, -9.7] |
| Document edits | Sonnet | pi | Together | +0.0 [+0.0, +0.0] | +60.9 [+32.0, +105.0] | -53.0 [-66.2, -36.9] | -26.0 [-45.2, -2.9] |

## How close were the launches?

We prepared each separate working copy before launching its process. Setting up a
sibling can overlap an earlier agent’s clock and delay delivery of a prompt over RPC.
The following groups took more than a second from first to last launch. Offsets are
milliseconds from the first launch in each group.

| Task | Generator | Drexon | Previous | pi |
| --- | --- | --- | --- | --- |
| qa_csrf | DeepSeek | 2771.7 | 0.0 | 1317.8 |
| qa_csrf | Sonnet | 0.0 | 1534.1 | 3025.7 |
| qa_router | DeepSeek | 1128.5 | 2419.2 | 0.0 |
| qa_router | Sonnet | 0.0 | 1255.5 | 2989.4 |

We chose one second after seeing the offsets. For each affected workload we compare mean
wall time in seconds with and without these groups. Filtering changes which tasks are in
the comparison. It cannot tell us what each task would have cost with simultaneous starts.
The full results above include every attempt.

| Workload | Generator | Starts | Groups | Drexon | Previous | pi |
| --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | DeepSeek | All | 14 | 12.20 | 13.97 | 18.07 |
| Everyday coding | DeepSeek | Within 1 s | 12 | 13.00 | 15.27 | 20.17 |
| Everyday coding | Sonnet | All | 14 | 12.62 | 13.56 | 23.17 |
| Everyday coding | Sonnet | Within 1 s | 12 | 13.60 | 14.62 | 26.05 |
