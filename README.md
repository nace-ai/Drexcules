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

Drexon (pronounced “Drex on”) is a coding harness built around a decision model. **System 1** finds
and opens files, chooses checks, monitors commands and decides when to stop. It calls **System 2**
for an edit, a custom command or an answer. Both work from the same session.

The [animation](docs/assets/src/hero.html) illustrates the offline demo. In the
[live terminal recording](docs/guide.md#in-the-terminal), a user asks for progress and adds a requirement
while tests are running. System 1 answers from the running job. The next edit accounts for both requests.

[Quick start](#quick-start) · [Usage](docs/guide.md) · [How it works](docs/design.md) · [Results](#results) · [Reproduce](benchmarks/reproduce.md)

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

## Work with the agent

Run `drexon` in a project. On the welcome screen, click a model to change it. With an empty prompt,
**F4** drafts a project tour, **F5** a review of your changes and **F6** a test repair. Edit the draft
and press **Enter** to send it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/welcome-dark.png">
  <img src="docs/assets/welcome-light.png" alt="Drexon welcome screen. A periwinkle and white T. rex next to the selected decision and generation models, with shortcuts to explore, review or repair a project." width="100%">
</picture>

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

We compare **Drexon and pi 1.5.2** on [everyday coding and documents](benchmarks/cases.toml)
and SWE-bench Verified. We measured the [default workflow](https://github.com/nace-ai/Drexon/commit/97559787bce8dd7f9219a82ede2d73442a3b6901) with Drex as
System 1 before renaming the package. The [release check](benchmarks/reproduce.md#checking-the-rename)
compares the decision policy, generator prompts and defaults. For each comparison we set both agents to the same generator, initial reasoning effort
and OpenRouter route. Each attempt starts with a fresh session and workspace.

**Passes per dollar** divides successes by the model cost of all attempts, including failures.
Drexon’s cost includes both systems. Wall time includes startup, tools and retries. Setup and grading
are excluded. Other requests shared the Drex account during testing. Provider routing, cache hits,
account load and machine load can all affect these times.

We used 36 original Verified issues and 13 harder searches during development. We reserved
**24 additional Verified issues** for evaluation after fixing the workflow. These are small samples
of SWE-bench Verified. Repeating an issue tests consistency on the same problem.

The [reproduction guide](benchmarks/reproduce.md) covers all 73 Verified issues and 77 of the 102
local cases. The other 25 are internal evidence. All 23 code location questions and two of the three
prompt variants use a private codebase. The published measurements include those attempts.

<!-- scores:start -->
<!-- scores:end -->

## Development

The full test suite installs the document, OCR and tree-walk extras. For an Intel Mac or
a smaller checkout, use the [coding-only setup](docs/guide.md#coding-only-development).

```bash
uv sync --locked
uv run --frozen pytest -q
uv run --frozen python -m unittest discover -s benchmarks
```

See [adding a System 1 ability](docs/design.md#adding-a-system-1-ability) for extension points.
The [benchmark guide](benchmarks/README.md#recompute) explains how to audit the results offline.

## Related work and credits

[System One Harness](https://github.com/HarnessRouter/SystemOneHarness) explores typed actions in finite
environments. [SuperQode](https://docs.superqode.dev/harnesses/systemone-jev/) uses a decision provider
alongside a coding agent. [Jev-Interaction](https://github.com/native-bond-lab/Jev-Interaction) influenced
the decision framing and confidence policy. [AsyncLM](https://arxiv.org/abs/2412.07017) explores overlapping
generation and tool execution. The provider layer and System 1 protocol models are adapted from
Nace’s `nace-harness` (Apache-2.0).

[Apache-2.0 license](LICENSE)

For questions or support, reach out in the Nace Discord: https://discord.com/invite/nace-ai
