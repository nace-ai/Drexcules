<a href="https://nace.ai">
  <picture>
    <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/assets/drexcules-dark.png">
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/drexcules-light.png">
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/drexcules-dark.gif">
    <img src="docs/assets/drexcules-light.gif" alt="Drexcules, the full-duplex decision-native agent harness. Drex owns the loop. Your LLM writes on demand." width="100%">
  </picture>
</a>

# Drexcules

**Drex owns the loop. Your LLM writes on demand.**

The name joins Drex and Heracles: a small decision model that carries the whole loop.

Drexcules is the **first coding agent harness where a decision model, not the LLM, owns the loop**.
It is a full-duplex, dual-process harness for coding and everyday tasks. Ask for an update or
change the task while a command is running. Drexcules can answer you and keep working.

**System 1**, a decision model, finds and opens files, chooses checks, monitors commands and
decides when to stop. It calls **System 2**, your LLM, for an edit, a custom command or an answer.
Both work from the same session.

[Quick start](#quick-start) · [How it works](#how-the-loop-works) · [Usage](docs/guide.md) · [Watch the demo](#full-duplex-in-action) · [Results](#results) · [Reproduce](docs/guide.md#auditing-the-results)

## Quick start

Use [uv](https://docs.astral.sh/uv/) and Python 3.12 or later. The demo runs real tests and edits a
temporary project using scripted models. It makes no API calls.

```bash
git clone https://github.com/nace-ai/Drexcules.git
cd Drexcules
uv tool install --python 3.12 .
drexcules --demo
```

If your shell cannot find `drexcules`, run `uv tool update-shell` and open a new terminal. From the
checkout you can also run `uv run --no-dev drexcules --demo --verbose` to print every decision
or [inspect the JSON trace](docs/guide.md#read-a-trace) to see how batching affects the request count.

### Connect the models

1. Sign in at [console.nace.ai/dashboard](https://console.nace.ai/dashboard) and create a key under
   **API Keys** for Drex. New accounts receive $5 in signup credit.
2. Set `DREX_API_KEY` and a separate generator key in your environment. The default generator is
   `anthropic/claude-sonnet-5-5` and requires `ANTHROPIC_API_KEY` with model access.
   [Other providers](docs/guide.md#choose-the-two-models) include OpenAI, OpenRouter and Ollama.
3. Run `drexcules --doctor` to check local configuration. Then try a read-only question in the checkout.

```bash
drexcules --inspect -p "Where does Drexcules decide whether to run a check? Cite the files."
```

**Data and permissions.** Both model providers can receive your request and file excerpts.
`--inspect` disables edits, generated commands and project checks. A regular session can change files
and run code with your permissions. Use an isolated environment for unfamiliar projects.
[Review what leaves your machine](docs/guide.md#what-can-leave-your-machine).

## How the loop works

In `drexcules --demo`, System 1 opens the code, runs the tests and follows the traceback to the
failing assertion. It calls System 2 once to write a patch. System 1 applies the patch, runs
the tests again and reports the result.

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/assets/loop-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/loop-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/loop-dark.gif">
  <img src="docs/assets/loop-light.gif" alt="System 1 chooses each step. When a test fails, it asks System 2 for an edit. The proposal returns to System 1 for verification. The shared session grows from the request and files to the failure, patch and passing tests." width="100%">
</picture>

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

## Work with the agent

Run `drexcules` in a project. On the [welcome screen](docs/guide.md#in-the-terminal), click a model to change it. With an empty prompt,
**F4** drafts a project tour, **F5** a review of your changes and **F6** a test repair. Edit the draft
and press **Enter** to send it.

Press **F2** to see the loop, individual decisions and generated output.
The [session header](docs/guide.md#during-a-session) shows separate **S1** and **S2** costs.
Click it or type `/usage` for the breakdown. On larger screens, click a recent turn in **Loop**
to jump back without losing your draft. **Esc** closes a preview or stops work, `/help` lists
controls and **Ctrl+Q** quits.

```bash
drexcules "Run the tests and fix the first failure."
drexcules -c
drexcules -p "When did the latest stable version of uv ship on PyPI? Cite the source."
git diff | drexcules --inspect -p "Review this patch for regressions."
drexcules --max-requests 40 --budget-usd 0.25 -p "Fix the failing tests." --json
```

`-c` continues the latest session in the current directory. `-p` runs without the terminal UI.
The request limit counts both systems, including retries. The dollar limit uses reported usage.
Missing prices and calls already in flight can cause overspend. See [limits and cost](docs/guide.md#limits-and-cost).

In a regular session, Drexcules can look up current public facts through a shell command.
[Optional web search](docs/guide.md#optional-search) adds a separate search provider.

Drexcules can also search PDFs, read spreadsheets, run SQL on tables and edit workbooks.
Install the [document and OCR extras](docs/guide.md#documents-and-data) for that workflow.

## Full duplex in action

While the tests run, the user asks for progress and adds a requirement. System 1 reports
what’s running. System 2 updates the parser and its test in one generation. All seven tests pass.

[![Drexcules answers a progress question during a test run and handles a new requirement for negative prices.](assets/duplex.gif)](assets/duplex.gif)

[Open the recording](assets/duplex.gif) · [How we recorded it with live models](docs/guide.md#in-the-terminal)

## Results

**Everyday coding.** With Sonnet, Drexcules and pi both passed 42/42 attempts on 14 tasks.
Drexcules made 75 generator requests versus pi’s 168. It also made 244 Drex requests.
Total model cost was 32.7% lower with Drexcules. When asked for progress during a running
test, Drexcules replied in a median 0.50 seconds versus 26.67 seconds for pi over three runs.
In a [separate repeat](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/README.md#starting-agents-together), both passed 14/14 with
Sonnet. With DeepSeek, Drexcules passed 13/14 and pi passed 14/14. Drexcules added a timeout flag
but left the client using its default.

**SWE-bench Verified.** On 24 new issues reserved for evaluation, Drexcules passed 20 and pi passed
21 with Sonnet. Drexcules cost less on average (3.017¢ vs 3.414¢) and took longer (30.6 s vs 16.8 s).
We used the original 36 issues and 13 harder searches during development. These small samples
give [mixed results](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/comparison.md#paired-differences) across generators.

We ran 752 attempts per agent on 14–15 December 2026 (UTC). Each started with a fresh
session and workspace. Drexcules and pi 1.5.2 used the same generator, initial reasoning
effort and OpenRouter route within each comparison. Drexcules generally ran later than pi.
The [measured defaults](https://github.com/nace-ai/Drexcules/commit/97559787bce8dd7f9219a82ede2d73442a3b6901)
predate the package rename. The [release check](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/reproduce.md#checking-the-rename)
compares the decision policy, prompts, settings and model inputs during an offline repair.
The runs predate changes to public lookup instructions, project context, OpenRouter cost
accounting and how Drexcules locates Git. The results below describe the measured revision.

Drexcules’s cost includes both systems. Wall time includes startup, tools and retries, excluding
setup and grading. Other requests shared the Drex account during testing. Provider routing,
cache hits, account load and machine load can all affect these times.

The [reproduction guide](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/reproduce.md) covers all 73 Verified issues and 77 of the
102 [local cases](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/cases.toml). You can [rebuild every table offline](docs/guide.md#auditing-the-results)
from the recorded attempts.

**Private inputs.** All 23 code location questions and two of the three prompt variants
require a private codebase to rerun. The archive includes their scores and costs.

<!-- scores:start -->

Each cell shows **passes / attempts**, then average **cost** in US cents (¢) and **time** in seconds (s).
Both averages include failures and timeouts. “Warm” starts with the paper index already built.

### Claude Sonnet 5.5 · medium

| Task set | Drexcules | pi |
| --- | --- | --- |
| Everyday coding | **42/42** passed<br>0.964¢ · 12.9s | **42/42** passed<br>1.432¢ · 24.9s |
| Code location | **69/69** passed<br>1.383¢ · 6.2s | **61/69** passed<br>1.763¢ · 8.1s |
| Prompt variants | **9/9** passed<br>1.481¢ · 6.5s | **9/9** passed<br>1.57¢ · 7.1s |
| Company drive | **81/81** passed<br>1.085¢ · 7.9s | **78/81** passed<br>3.023¢ · 11.8s |
| Doc edits | **57/57** passed<br>0.856¢ · 6.8s | **56/57** passed<br>1.846¢ · 9.4s |
| Papers, cold | **16/16** passed<br>1.843¢ · 7.3s | **16/16** passed<br>3.079¢ · 33.9s |
| Papers, warm | **16/16** passed<br>1.534¢ · 4.8s | **16/16** passed<br>3.487¢ · 33.3s |
| Verified, original 36 | **78/96** passed<br>2.707¢ · 23.2s | **75/96** passed<br>2.899¢ · 19.5s |
| ↳ 24 issues × 2 | **43/48** passed<br>2.302¢ · 18.2s | **39/48** passed<br>2.561¢ · 14.3s |
| ↳ 12 issues × 4 | **35/48** passed<br>3.112¢ · 28.3s | **36/48** passed<br>3.237¢ · 24.7s |
| Verified, 13 harder searches | **21/26** passed<br>3.301¢ · 23.0s | **20/26** passed<br>3.156¢ · 22.5s |
| Verified, 24 new | **20/24** passed<br>3.017¢ · 30.6s | **21/24** passed<br>3.414¢ · 16.8s |

### DeepSeek V4.1 Flash · high

| Task set | Drexcules | pi |
| --- | --- | --- |
| Everyday coding | **42/42** passed<br>0.085¢ · 12.7s | **41/42** passed<br>0.119¢ · 33.2s |
| Code location | **68/69** passed<br>0.102¢ · 5.9s | **69/69** passed<br>0.225¢ · 8.2s |
| Prompt variants | **9/9** passed<br>0.121¢ · 7.6s | **9/9** passed<br>0.18¢ · 7.9s |
| Company drive | **80/81** passed<br>0.09¢ · 8.4s | **81/81** passed<br>0.184¢ · 11.9s |
| Doc edits | **57/57** passed<br>0.068¢ · 6.9s | **57/57** passed<br>0.154¢ · 9.4s |
| Papers, cold | **16/16** passed<br>0.095¢ · 6.6s | **16/16** passed<br>0.42¢ · 92.3s |
| Papers, warm | **16/16** passed<br>0.083¢ · 3.7s | **16/16** passed<br>0.366¢ · 71.0s |
| Verified, 13 harder searches | **19/26** passed<br>1.044¢ · 64.9s | **20/26** passed<br>1.697¢ · 172.9s |

<details>
<summary>How quickly did the agent respond during a task?</summary>

These four everyday coding tasks include follow-up messages or a stuck process. Each cell gives median seconds among successful attempts with a timing, then the pass count.

Progress measures time from the message to the next reply. Changing tasks measures time from the correction until the agent stops the command or starts its next generation. The last two scenarios measure the full task.

| Scenario | Generator | Drexcules | pi |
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
| Everyday coding | Sonnet | Drexcules | 5.8 | 1.8 | 8,469 | 1,869 | 6,211 | 414 |
| Everyday coding | Sonnet | pi | 0.0 | 4.0 | 0 | 0 | 13,189 | 664 |
| Everyday coding | DeepSeek | Drexcules | 6.5 | 2.6 | 10,071 | 2,100 | 10,675 | 607 |
| Everyday coding | DeepSeek | pi | 0.0 | 6.2 | 0 | 0 | 37,710 | 1,396 |
| Code location | Sonnet | Drexcules | 5.8 | 1.4 | 9,645 | 2,771 | 7,953 | 345 |
| Code location | Sonnet | pi | 0.0 | 4.2 | 0 | 0 | 16,779 | 630 |
| Code location | DeepSeek | Drexcules | 6.8 | 2.1 | 12,093 | 3,179 | 9,801 | 421 |
| Code location | DeepSeek | pi | 0.0 | 6.6 | 0 | 0 | 70,188 | 1,363 |
| Prompt variants | Sonnet | Drexcules | 5.3 | 1.3 | 8,297 | 2,559 | 6,327 | 448 |
| Prompt variants | Sonnet | pi | 0.0 | 3.3 | 0 | 0 | 11,478 | 583 |
| Prompt variants | DeepSeek | Drexcules | 7.1 | 3.0 | 12,989 | 3,327 | 16,157 | 689 |
| Prompt variants | DeepSeek | pi | 0.0 | 5.9 | 0 | 0 | 52,153 | 1,422 |
| Company drive | Sonnet | Drexcules | 6.7 | 2.0 | 7,949 | 1,540 | 9,474 | 371 |
| Company drive | Sonnet | pi | 0.0 | 5.0 | 0 | 0 | 29,580 | 902 |
| Company drive | DeepSeek | Drexcules | 7.1 | 3.1 | 9,119 | 1,633 | 12,695 | 643 |
| Company drive | DeepSeek | pi | 0.0 | 8.1 | 0 | 0 | 61,599 | 1,993 |
| Doc edits | Sonnet | Drexcules | 6.2 | 1.9 | 6,770 | 1,321 | 7,757 | 360 |
| Doc edits | Sonnet | pi | 0.0 | 5.1 | 0 | 0 | 18,984 | 800 |
| Doc edits | DeepSeek | Drexcules | 6.5 | 2.5 | 7,675 | 1,384 | 9,152 | 516 |
| Doc edits | DeepSeek | pi | 0.0 | 7.5 | 0 | 0 | 42,329 | 1,674 |
| Papers, cold | Sonnet | Drexcules | 6.4 | 1.8 | 9,910 | 1,638 | 14,323 | 236 |
| Papers, cold | Sonnet | pi | 0.0 | 3.9 | 0 | 0 | 30,731 | 522 |
| Papers, cold | DeepSeek | Drexcules | 6.3 | 1.9 | 9,709 | 1,625 | 11,966 | 203 |
| Papers, cold | DeepSeek | pi | 0.0 | 7.2 | 0 | 0 | 178,049 | 1,123 |
| Papers, warm | Sonnet | Drexcules | 4.0 | 1.1 | 5,834 | 1,071 | 8,486 | 202 |
| Papers, warm | Sonnet | pi | 0.0 | 3.8 | 0 | 0 | 34,259 | 526 |
| Papers, warm | DeepSeek | Drexcules | 4.0 | 1.4 | 5,888 | 1,073 | 8,066 | 166 |
| Papers, warm | DeepSeek | pi | 0.0 | 7.2 | 0 | 0 | 171,233 | 1,048 |
| Verified, original 36 | Sonnet | Drexcules | 8.4 | 3.6 | 22,203 | 3,052 | 25,136 | 1,003 |
| Verified, original 36 | Sonnet | pi | 0.0 | 5.1 | 0 | 0 | 28,109 | 1,395 |
| ↳ 24 issues × 2 | Sonnet | Drexcules | 7.6 | 3.1 | 20,151 | 2,985 | 19,881 | 790 |
| ↳ 24 issues × 2 | Sonnet | pi | 0.0 | 4.5 | 0 | 0 | 22,916 | 1,192 |
| ↳ 12 issues × 4 | Sonnet | Drexcules | 9.2 | 4.0 | 24,256 | 3,120 | 30,392 | 1,216 |
| ↳ 12 issues × 4 | Sonnet | pi | 0.0 | 5.7 | 0 | 0 | 33,302 | 1,598 |
| Verified, 13 harder searches | Sonnet | Drexcules | 10.0 | 5.3 | 27,070 | 3,799 | 39,798 | 1,074 |
| Verified, 13 harder searches | Sonnet | pi | 0.0 | 5.6 | 0 | 0 | 32,689 | 1,494 |
| Verified, 13 harder searches | DeepSeek | Drexcules | 22.5 | 17.9 | 66,671 | 6,782 | 326,546 | 8,276 |
| Verified, 13 harder searches | DeepSeek | pi | 0.0 | 44.3 | 0 | 0 | 1,507,657 | 23,758 |
| Verified, 24 new | Sonnet | Drexcules | 8.9 | 3.8 | 23,075 | 3,271 | 28,394 | 1,180 |
| Verified, 24 new | Sonnet | pi | 0.0 | 5.1 | 0 | 0 | 34,981 | 1,583 |

</details>

[Individual tasks, paired intervals and totals](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/comparison.md) · [Offline viewer](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/README.md#explore-individual-tasks) · [Request accounting](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/routing.md) · [Verified diagnostics](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/verified.md)

<!-- scores:end -->

## Development

The full test suite installs the document, OCR and tree-walk extras. For an Intel Mac or
a smaller checkout, use the [coding-only setup](docs/guide.md#coding-only-development).

```bash
uv sync --locked
uv run --frozen pytest -q
```

See [adding a System 1 ability](docs/design.md#adding-a-system-1-ability) for extension points.
The [evaluation archive](https://github.com/nace-ai/Drexcules/tree/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks)
contains the graders, measurements and scripts used to produce the tables.
[Check the results offline](docs/guide.md#auditing-the-results) without running any models.

## Related work and credits

[System One Harness](https://github.com/HarnessRouter/SystemOneHarness) explores typed actions in finite
environments. [SuperQode](https://docs.superqode.dev/harnesses/systemone-jev/) uses a decision provider
alongside a coding agent. [Jev-Interaction](https://github.com/native-bond-lab/Jev-Interaction) influenced
the decision framing and confidence policy. [AsyncLM](https://arxiv.org/abs/2412.07017) explores overlapping
generation and tool execution.

## License

Drexcules is licensed under the [Apache License 2.0](LICENSE). You can use, modify and distribute
Drexcules, including commercially, subject to the license terms.

Drexcules adapts code from two Apache-2.0 sources. The provider layer, System 1 protocol
and document tools draw on Nace’s `nace-harness`. The [code search engine](src/drexcules/abilities/search/locate/__init__.py)
draws on Intern as it stood at revision `e6fce53`.

The optional [`workspace` extra](docs/guide.md#documents-and-data) installs PyMuPDF.
Its [licensing options](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright)
include the AGPL and a commercial license.

## Support

For questions or support, reach out in the Nace Discord: https://discord.com/invite/nace-ai
