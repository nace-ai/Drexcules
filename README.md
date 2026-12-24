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

<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/assets/loop-dark.png">
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/loop-light.png">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/loop-dark.gif">
  <img src="docs/assets/loop-light.gif" alt="Replay of a live session. Drex makes 14 decisions, each with its probabilities, and calls the LLM three times. Two user messages arrive while the tests run. Drex answers one, folds the other into the next edit, and the tests keep running." width="100%">
</picture>

*A live session, replayed. The decisions, probabilities and timings on the lanes are from its trace.
Playback speed varies. [How it was recorded](docs/design.md#the-readme-animation).*

**System 1**, a decision model, finds and opens files, chooses checks, monitors commands and
decides when to stop. It calls **System 2**, your LLM, for an edit, a custom command or an answer.
Both work from the same session. Drex Max v2.5 is the #1 decision model in the world: it ranks first of 42 models on the
[Artificial Analysis Decision Index](https://artificialanalysis.ai/evaluations/artificial-analysis-decision-index).

[Quick start](#quick-start) · [How it works](#how-the-loop-works) · [Usage](docs/guide.md) · [Watch the demo](#full-duplex-in-action) · [Results](#results) · [Reproduce](bench/AGENTS.md)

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
test, Drexcules replied in a median 0.50 seconds versus 26.67 seconds for pi. With DeepSeek,
Drexcules passed 42/42 and pi 41/42, and total cost was 28.5% lower with Drexcules.

**SWE-bench Verified.** On 24 issues held out for evaluation, Drexcules passed 20 and pi passed
21 with Sonnet. Drexcules cost less on average (3.017¢ vs 3.414¢) and took longer (30.6 s vs 16.8 s).

Both agents used the same generator, reasoning effort and OpenRouter route in each comparison,
and every model request went through the same meter. Drexcules’s cost includes both systems.
The runs measured Drexcules at revision `97559787` and pi 1.5.2, on 14–15 December 2026. These
are small samples, and model output, routing and caching vary between runs.

**Reproduce them.** [`bench/`](bench/README.md) holds the tasks, graders, meter, runners and the
reference attempts these figures come from. [`bench/AGENTS.md`](bench/AGENTS.md) walks a coding agent,
or you, through a rerun on the same tasks, or on your own. `python bench/score.py` prints the
figures above from the reference attempts.

## Development

The full test suite installs the document, OCR and tree-walk extras. For an Intel Mac or
a smaller checkout, use the [coding-only setup](docs/guide.md#coding-only-development).

```bash
uv sync --locked
uv run --frozen pytest -q
```

See [adding a System 1 ability](docs/design.md#adding-a-system-1-ability) for extension points.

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

X: https://x.com/NaceAI

LinkedIn: https://www.linkedin.com/company/nace-ai/
