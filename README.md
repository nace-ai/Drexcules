<a href="https://nace.ai">
  <picture>
    <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/assets/drexon-dark.png">
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/drexon-light.png">
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/drexon-dark.gif">
    <img src="docs/assets/drexon-light.gif" alt="Drexon. System 1 finds a shipping rule, runs a failing test and reads the assertion. System 2 edits the rule. System 1 runs the tests again." width="100%">
  </picture>
</a>

# Drexon

**Drex owns the loop. Your LLM writes on demand.**

Drexon (pronounced “Drex on”) is a **full-duplex coding harness**. Ask for an update or change
the task while a command is running. Drexon can answer you and keep working.

**System 1**, a decision model, finds and opens files, chooses checks, monitors commands and
decides when to stop. It calls **System 2**, your LLM, for an edit, a custom command or an answer.
Both work from the same session.

[Quick start](#quick-start) · [Watch the demo](#full-duplex-in-action) · [Usage](docs/guide.md) · [How it works](docs/design.md) · [Results](#results) · [Reproduce](docs/guide.md#auditing-the-results)

## Quick start

Use [uv](https://docs.astral.sh/uv/) and Python 3.12 or later. The demo runs real tests and edits a
temporary project using scripted models. It makes no API calls.

```bash
git clone https://github.com/nace-ai/Drexon.git
cd Drexon
uv tool install --python 3.12 .
drexon --demo
```

If your shell cannot find `drexon`, run `uv tool update-shell` and open a new terminal. From the
checkout you can also run `uv run --no-dev drexon --demo --verbose` to print every decision
or [inspect the JSON trace](docs/guide.md#read-a-trace) to see how batching affects the request count.

### Connect the models

1. Sign in at [console.nace.ai/dashboard](https://console.nace.ai/dashboard) and create a key under
   **API Keys** for Drex. New accounts receive $5 in signup credit.
2. Set `DREX_API_KEY` and a separate generator key in your environment. The default generator is
   `anthropic/claude-sonnet-5-5` and requires `ANTHROPIC_API_KEY` with model access.
   [Other providers](docs/guide.md#choose-the-two-models) include OpenAI, OpenRouter and Ollama.
3. Run `drexon --doctor` to check local configuration. Then try a read-only question in the checkout.

```bash
drexon --inspect -p "Where does Drexon decide whether to run a check? Cite the files."
```

**Data and permissions.** Both model providers can receive your request and file excerpts.
`--inspect` disables edits, generated commands and project checks. A regular session can change files
and run code with your permissions. Use an isolated environment for unfamiliar projects.
[Review what leaves your machine](docs/guide.md#what-can-leave-your-machine).

## Full duplex in action

While the tests run, the user asks for progress and adds a requirement. System 1 reports
what’s running. System 2 updates the parser and its test in one generation. All seven tests pass.

[![Drexon answers a progress question during a test run and handles a new requirement for negative prices.](assets/duplex.gif)](assets/duplex.gif)

[Open the recording](assets/duplex.gif) · [How we recorded it with live models](docs/guide.md#in-the-terminal)

## Work with the agent

Run `drexon` in a project. On the [welcome screen](docs/guide.md#in-the-terminal), click a model to change it. With an empty prompt,
**F4** drafts a project tour, **F5** a review of your changes and **F6** a test repair. Edit the draft
and press **Enter** to send it.

Press **F2** to see the loop, individual decisions and generated output. Press **F3** to review edits.
Click the top bar or type `/usage` to check costs, requests and tokens for both systems. You can
type while it works. **Esc** closes a preview or stops work, `/help` lists controls and
**Ctrl+Q** quits.

```bash
drexon "Run the tests and fix the first failure."
drexon -c
git diff | drexon --inspect -p "Review this patch for regressions."
drexon --max-requests 40 --budget-usd 0.25 -p "Fix the failing tests." --json
```

`-c` continues the latest session in the current directory. `-p` runs without the terminal UI.
The request limit counts both systems, including retries. The dollar limit uses reported usage.
Missing prices and calls already in flight can cause overspend. See [limits and cost](docs/guide.md#limits-and-cost).

Drexon can also search PDFs, read spreadsheets, run SQL on tables and edit workbooks.
Install the [document and OCR extras](docs/guide.md#documents-and-data) for that workflow.

## How the loop works

Each event gives the controller a chance to act. A test failure, a new message and a completed edit
can all change what happens next.

| Situation | What System 1 does |
|---|---|
| The user names a file or a traceback points to a line | Open the relevant range, skipping content already shown. |
| Several locations look plausible | Generate candidates locally, then send short lists to Drex. One request can rank up to 12 excerpts. Default search has a shared limit of eight ranking batches per user request. |
| An edit needs verification | Run a known project check or ask System 2 to write a custom command. Feed the result back into the session. |
| A command takes time | Inspect output and process activity. Decide whether to wait, stop, move it to the background or update the user. |
| The work appears complete | Check for outstanding failures. Return a factual change summary when sufficient or request a written answer. |

Drex answers typed questions about available actions. Local rules can eliminate a decision entirely.
System 2 may request more evidence or suggest tools. The controller decides what to execute and owns
the next step. The optional `--walk` search can explore an entire source index and make many more
requests. It is off by default. [Follow a repair through the code](docs/design.md#follow-one-repair).

## Results

**Everyday coding.** With Sonnet, Drexon and pi both passed 42/42 attempts on 14 tasks.
Drexon made 75 generator requests versus pi’s 168. It also made 244 Drex requests.
Total model cost was 32.7% lower with Drexon. When asked for progress during a running
test, Drexon replied in a median 0.50 seconds versus 26.67 seconds for pi over three runs.
In a [separate repeat](https://github.com/nace-ai/Drexon/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/README.md#starting-agents-together), both passed 14/14 with
Sonnet. With DeepSeek, Drexon passed 13/14 and pi passed 14/14. Drexon added a timeout flag
but left the client using its default.

**SWE-bench Verified.** On 24 new issues reserved for evaluation, Drexon passed 20 and pi passed
21 with Sonnet. Drexon cost less and took longer. The [paired interval](https://github.com/nace-ai/Drexon/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/comparison.md#paired-differences)
for the difference in passes per dollar includes zero. We used the original 36 issues and 13
harder searches during development. These small samples give mixed results across generators.

We ran 752 attempts per agent on 14–15 December 2026 (UTC). Each started with a fresh
session and workspace. Drexon and pi 1.5.2 used the same generator, initial reasoning
effort and OpenRouter route within each comparison. Drexon generally ran later than pi.
The [measured defaults](https://github.com/nace-ai/Drexon/commit/97559787bce8dd7f9219a82ede2d73442a3b6901)
predate the package rename. The [release check](https://github.com/nace-ai/Drexon/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/reproduce.md#checking-the-rename)
compares the decision policy, prompts, settings and model inputs during an offline repair.
The runs also predate a change that skips relative PATH entries when locating Git.

**Passes per dollar** divides successes by the model cost of all attempts, including failures.
Drexon’s cost includes both systems. Wall time includes startup, tools and retries, excluding
setup and grading. Other requests shared the Drex account during testing. Provider routing,
cache hits, account load and machine load can all affect these times.

The [reproduction guide](https://github.com/nace-ai/Drexon/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/reproduce.md) covers all 73 Verified issues and 77 of the
102 [local cases](https://github.com/nace-ai/Drexon/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/cases.toml). The other 25 use a private codebase. They include all
23 code location questions and two of the three prompt variants.

<!-- scores:start -->

Each cell shows **passes/attempts** and passes per dollar, then mean cost in US cents and wall time per attempt. Failures and timeouts count. “Warm” starts with the paper index already built. Compare agents within a row.

### Claude Sonnet 5.5 · medium

| Task set | Drexon | pi |
| --- | --- | --- |
| Everyday coding | **42/42**&ensp;104/&#36;<br>0.964¢&ensp;12.9s | **42/42**&ensp;69.86/&#36;<br>1.432¢&ensp;24.9s |
| Code location | **69/69**&ensp;72.29/&#36;<br>1.383¢&ensp;6.2s | **61/69**&ensp;50.14/&#36;<br>1.763¢&ensp;8.1s |
| Prompt variants | **9/9**&ensp;67.50/&#36;<br>1.481¢&ensp;6.5s | **9/9**&ensp;63.69/&#36;<br>1.57¢&ensp;7.1s |
| Company drive | **81/81**&ensp;92.14/&#36;<br>1.085¢&ensp;7.9s | **78/81**&ensp;31.86/&#36;<br>3.023¢&ensp;11.8s |
| Doc edits | **57/57**&ensp;117/&#36;<br>0.856¢&ensp;6.8s | **56/57**&ensp;53.22/&#36;<br>1.846¢&ensp;9.4s |
| Papers, cold | **16/16**&ensp;54.27/&#36;<br>1.843¢&ensp;7.3s | **16/16**&ensp;32.47/&#36;<br>3.079¢&ensp;33.9s |
| Papers, warm | **16/16**&ensp;65.19/&#36;<br>1.534¢&ensp;4.8s | **16/16**&ensp;28.68/&#36;<br>3.487¢&ensp;33.3s |
| Verified, original 36 | **78/96**&ensp;30.01/&#36;<br>2.707¢&ensp;23.2s | **75/96**&ensp;26.95/&#36;<br>2.899¢&ensp;19.5s |
| ↳ 24 issues × 2 | **43/48**&ensp;38.91/&#36;<br>2.302¢&ensp;18.2s | **39/48**&ensp;31.73/&#36;<br>2.561¢&ensp;14.3s |
| ↳ 12 issues × 4 | **35/48**&ensp;23.43/&#36;<br>3.112¢&ensp;28.3s | **36/48**&ensp;23.17/&#36;<br>3.237¢&ensp;24.7s |
| Verified, 13 harder searches | **21/26**&ensp;24.46/&#36;<br>3.301¢&ensp;23.0s | **20/26**&ensp;24.37/&#36;<br>3.156¢&ensp;22.5s |
| Verified, 24 new | **20/24**&ensp;27.62/&#36;<br>3.017¢&ensp;30.6s | **21/24**&ensp;25.63/&#36;<br>3.414¢&ensp;16.8s |

### DeepSeek V4.1 Flash · high

| Task set | Drexon | pi |
| --- | --- | --- |
| Everyday coding | **42/42**&ensp;1,172/&#36;<br>0.085¢&ensp;12.7s | **41/42**&ensp;818/&#36;<br>0.119¢&ensp;33.2s |
| Code location | **68/69**&ensp;970/&#36;<br>0.102¢&ensp;5.9s | **69/69**&ensp;445/&#36;<br>0.225¢&ensp;8.2s |
| Prompt variants | **9/9**&ensp;823/&#36;<br>0.121¢&ensp;7.6s | **9/9**&ensp;556/&#36;<br>0.18¢&ensp;7.9s |
| Company drive | **80/81**&ensp;1,095/&#36;<br>0.09¢&ensp;8.4s | **81/81**&ensp;545/&#36;<br>0.184¢&ensp;11.9s |
| Doc edits | **57/57**&ensp;1,467/&#36;<br>0.068¢&ensp;6.9s | **57/57**&ensp;651/&#36;<br>0.154¢&ensp;9.4s |
| Papers, cold | **16/16**&ensp;1,047/&#36;<br>0.095¢&ensp;6.6s | **16/16**&ensp;238/&#36;<br>0.42¢&ensp;92.3s |
| Papers, warm | **16/16**&ensp;1,203/&#36;<br>0.083¢&ensp;3.7s | **16/16**&ensp;273/&#36;<br>0.366¢&ensp;71.0s |
| Verified, 13 harder searches | **19/26**&ensp;69.99/&#36;<br>1.044¢&ensp;64.9s | **20/26**&ensp;45.34/&#36;<br>1.697¢&ensp;172.9s |

<details>
<summary>How quickly did the agent respond during a task?</summary>

These four everyday coding tasks include follow-up messages or a stuck process. Each cell gives median seconds among successful attempts with a timing, then the pass count.

Progress measures time from the message to the next reply. Changing tasks measures time from the correction until the agent stops the command or starts its next generation. The last two scenarios measure the full task.

| Scenario | Generator | Drexon | pi |
| --- | --- | --- | --- |
| Ask for progress during a test | DeepSeek | 0.38 s (3/3) | 25.60 s (3/3) |
| Ask for progress during a test | Sonnet | 0.50 s (3/3) | 26.67 s (3/3) |
| Stop a job and change tasks | DeepSeek | 0.40 s (3/3) | 36.49 s (3/3) |
| Stop a job and change tasks | Sonnet | 0.37 s (3/3) | 36.64 s (3/3) |
| Fix a hanging test | DeepSeek | 39.92 s (3/3) | 80.81 s (2/3) |
| Fix a hanging test | Sonnet | 40.04 s (3/3) | 129.46 s (3/3) |
| Finish with an added requirement | DeepSeek | 7.91 s (3/3) | 8.43 s (3/3) |
| Finish with an added requirement | Sonnet | 8.60 s (3/3) | 12.05 s (3/3) |

</details>

<details>
<summary>Model requests and tokens per attempt</summary>

Means include failed attempts and retries. S1 counts decision model requests and S2 counts generator requests. pi uses the generator alone. Input includes cache reads and writes.

| Workload | Generator | Agent | S1 calls | S2 calls | S1 in | S1 out | S2 in | S2 out |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Everyday coding | Sonnet | Drexon | 5.8 | 1.8 | 8,469 | 1,869 | 6,211 | 414 |
| Everyday coding | Sonnet | pi | 0.0 | 4.0 | 0 | 0 | 13,189 | 664 |
| Everyday coding | DeepSeek | Drexon | 6.5 | 2.6 | 10,071 | 2,100 | 10,675 | 607 |
| Everyday coding | DeepSeek | pi | 0.0 | 6.2 | 0 | 0 | 37,710 | 1,396 |
| Code location | Sonnet | Drexon | 5.8 | 1.4 | 9,645 | 2,771 | 7,953 | 345 |
| Code location | Sonnet | pi | 0.0 | 4.2 | 0 | 0 | 16,779 | 630 |
| Code location | DeepSeek | Drexon | 6.8 | 2.1 | 12,093 | 3,179 | 9,801 | 421 |
| Code location | DeepSeek | pi | 0.0 | 6.6 | 0 | 0 | 70,188 | 1,363 |
| Prompt variants | Sonnet | Drexon | 5.3 | 1.3 | 8,297 | 2,559 | 6,327 | 448 |
| Prompt variants | Sonnet | pi | 0.0 | 3.3 | 0 | 0 | 11,478 | 583 |
| Prompt variants | DeepSeek | Drexon | 7.1 | 3.0 | 12,989 | 3,327 | 16,157 | 689 |
| Prompt variants | DeepSeek | pi | 0.0 | 5.9 | 0 | 0 | 52,153 | 1,422 |
| Company drive | Sonnet | Drexon | 6.7 | 2.0 | 7,949 | 1,540 | 9,474 | 371 |
| Company drive | Sonnet | pi | 0.0 | 5.0 | 0 | 0 | 29,580 | 902 |
| Company drive | DeepSeek | Drexon | 7.1 | 3.1 | 9,119 | 1,633 | 12,695 | 643 |
| Company drive | DeepSeek | pi | 0.0 | 8.1 | 0 | 0 | 61,599 | 1,993 |
| Doc edits | Sonnet | Drexon | 6.2 | 1.9 | 6,770 | 1,321 | 7,757 | 360 |
| Doc edits | Sonnet | pi | 0.0 | 5.1 | 0 | 0 | 18,984 | 800 |
| Doc edits | DeepSeek | Drexon | 6.5 | 2.5 | 7,675 | 1,384 | 9,152 | 516 |
| Doc edits | DeepSeek | pi | 0.0 | 7.5 | 0 | 0 | 42,329 | 1,674 |
| Papers, cold | Sonnet | Drexon | 6.4 | 1.8 | 9,910 | 1,638 | 14,323 | 236 |
| Papers, cold | Sonnet | pi | 0.0 | 3.9 | 0 | 0 | 30,731 | 522 |
| Papers, cold | DeepSeek | Drexon | 6.3 | 1.9 | 9,709 | 1,625 | 11,966 | 203 |
| Papers, cold | DeepSeek | pi | 0.0 | 7.2 | 0 | 0 | 178,049 | 1,123 |
| Papers, warm | Sonnet | Drexon | 4.0 | 1.1 | 5,834 | 1,071 | 8,486 | 202 |
| Papers, warm | Sonnet | pi | 0.0 | 3.8 | 0 | 0 | 34,259 | 526 |
| Papers, warm | DeepSeek | Drexon | 4.0 | 1.4 | 5,888 | 1,073 | 8,066 | 166 |
| Papers, warm | DeepSeek | pi | 0.0 | 7.2 | 0 | 0 | 171,233 | 1,048 |
| Verified, original 36 | Sonnet | Drexon | 8.4 | 3.6 | 22,203 | 3,052 | 25,136 | 1,003 |
| Verified, original 36 | Sonnet | pi | 0.0 | 5.1 | 0 | 0 | 28,109 | 1,395 |
| ↳ 24 issues × 2 | Sonnet | Drexon | 7.6 | 3.1 | 20,151 | 2,985 | 19,881 | 790 |
| ↳ 24 issues × 2 | Sonnet | pi | 0.0 | 4.5 | 0 | 0 | 22,916 | 1,192 |
| ↳ 12 issues × 4 | Sonnet | Drexon | 9.2 | 4.0 | 24,256 | 3,120 | 30,392 | 1,216 |
| ↳ 12 issues × 4 | Sonnet | pi | 0.0 | 5.7 | 0 | 0 | 33,302 | 1,598 |
| Verified, 13 harder searches | Sonnet | Drexon | 10.0 | 5.3 | 27,070 | 3,799 | 39,798 | 1,074 |
| Verified, 13 harder searches | Sonnet | pi | 0.0 | 5.6 | 0 | 0 | 32,689 | 1,494 |
| Verified, 13 harder searches | DeepSeek | Drexon | 22.5 | 17.9 | 66,671 | 6,782 | 326,546 | 8,276 |
| Verified, 13 harder searches | DeepSeek | pi | 0.0 | 44.3 | 0 | 0 | 1,507,657 | 23,758 |
| Verified, 24 new | Sonnet | Drexon | 8.9 | 3.8 | 23,075 | 3,271 | 28,394 | 1,180 |
| Verified, 24 new | Sonnet | pi | 0.0 | 5.1 | 0 | 0 | 34,981 | 1,583 |

</details>

[Individual tasks, paired intervals and totals](https://github.com/nace-ai/Drexon/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/comparison.md) · [Offline viewer](https://github.com/nace-ai/Drexon/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/README.md#explore-individual-tasks) · [Request accounting](https://github.com/nace-ai/Drexon/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/routing.md) · [Verified diagnostics](https://github.com/nace-ai/Drexon/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/verified.md)

<!-- scores:end -->

## Development

The full test suite installs the document, OCR and tree-walk extras. For an Intel Mac or
a smaller checkout, use the [coding-only setup](docs/guide.md#coding-only-development).

```bash
uv sync --locked
uv run --frozen pytest -q
```

See [adding a System 1 ability](docs/design.md#adding-a-system-1-ability) for extension points.
The [evaluation archive](https://github.com/nace-ai/Drexon/tree/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks)
contains the graders, measurements and scripts used to produce the tables.
[Check the results offline](docs/guide.md#auditing-the-results) without running any models.

## Related work and credits

[System One Harness](https://github.com/HarnessRouter/SystemOneHarness) explores typed actions in finite
environments. [SuperQode](https://docs.superqode.dev/harnesses/systemone-jev/) uses a decision provider
alongside a coding agent. [Jev-Interaction](https://github.com/native-bond-lab/Jev-Interaction) influenced
the decision framing and confidence policy. [AsyncLM](https://arxiv.org/abs/2412.07017) explores overlapping
generation and tool execution. The provider layer and System 1 protocol models are adapted from
Nace’s `nace-harness` (Apache-2.0).

[Apache-2.0 license](LICENSE)

For questions or support, reach out in the Nace Discord: https://discord.com/invite/nace-ai
