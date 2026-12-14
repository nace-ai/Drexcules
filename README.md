<a href="https://nace.ai">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/callosum-dark.gif">
    <img src="docs/assets/callosum-light.gif" alt="Callosum. System 1 finds a shipping rule, runs a failing test and reads the assertion. System 2 edits the rule. System 1 runs the tests again." width="100%">
  </picture>
</a>

# Callosum

**A coding agent whose decision model runs the loop.** System 1 finds and opens files, chooses checks,
monitors commands and decides when to stop. It calls System 2 for an edit, a custom command or an answer.
Both see evidence from the same session.

The [animation](docs/assets/src/hero.html) illustrates the offline demo. In the
[live terminal recording](docs/guide.md#in-the-terminal), a user asks for progress and adds a requirement
while tests are running. System 1 answers from the running job. The next edit accounts for both requests.

[Quick start](#quick-start) · [Usage](docs/guide.md) · [How it works](docs/design.md) · [Results](#results) · [Reproduce](benchmarks/reproduce.md)

## Quick start

Use [uv](https://docs.astral.sh/uv/) and Python 3.12 or later. The demo runs real tests and edits a
temporary project using scripted models. It makes no API calls.

```bash
git clone https://github.com/nace-ai/callosum.git
cd callosum
uv tool install --python 3.12 .
callosum --demo
```

If your shell cannot find `callosum`, run `uv tool update-shell` and open a new terminal. From the
checkout you can also run `uv run --no-dev callosum --demo --verbose` to print every decision.

### Connect the models

1. Sign in at [console.nace.ai/dashboard](https://console.nace.ai/dashboard) and create a key under
   **API Keys** for Drex. New accounts receive $5 in signup credit.
2. Set `DREX_API_KEY` and a separate generator key in your environment. The default generator is
   `anthropic/claude-sonnet-5-5` and requires `ANTHROPIC_API_KEY` with model access.
   [Other providers](docs/guide.md#choose-the-two-models) include OpenAI, OpenRouter and Ollama.
3. Run `callosum --doctor` to check local configuration. Then try a read-only question in the checkout.

```bash
callosum --inspect -p "Where does Callosum decide whether to run a check? Cite the files."
```

**Data and permissions.** Both model providers can receive your request and file excerpts.
`--inspect` disables edits, generated commands and project checks. A regular session can change files
and run code with your permissions. Use an isolated environment for unfamiliar projects.
[Review what leaves your machine](docs/guide.md#what-can-leave-your-machine).

## Work with the agent

Run `callosum` in a project. On the welcome screen, click a model to change it. With an empty prompt,
**F4** drafts a project tour, **F5** a review of your changes and **F6** a test repair. Edit the draft
and press **Enter** to send it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/welcome-dark.png">
  <img src="docs/assets/welcome-light.png" alt="Callosum welcome screen. A two-tone owl next to the selected decision and generation models, with shortcuts to explore, review or repair a project." width="100%">
</picture>

Press **F2** to see the loop, individual decisions and generated output. Press **F3** to review edits.
Click the top bar or type `/usage` to check costs, requests and tokens for both systems. You can
type while it works. **Esc** closes a preview or stops work, `/help` lists controls and
**Ctrl+Q** quits.

```bash
callosum "Run the tests and fix the first failure."
callosum -c
git diff | callosum --inspect -p "Review this patch for regressions."
callosum --max-requests 40 --budget-usd 0.25 -p "Fix the failing tests." --json
```

`-c` continues the latest session in the current directory. `-p` runs without the terminal UI.
The request limit counts both systems, including retries. The dollar limit uses reported usage.
Missing prices and calls already in flight can cause overspend. See [limits and cost](docs/guide.md#limits-and-cost).

Callosum can also search PDFs, read spreadsheets, run SQL on tables and edit workbooks.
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

We optimize **successful tasks per dollar**, check absolute successes and track wall time. A cheap
early exit that leaves the task unfinished is a failure. Cost includes both systems and every attempt.

The comparison covers [everyday coding and documents](benchmarks/cases.toml), SWE-bench Verified and
Terminal-Bench 4.1. We compare the [release defaults](https://github.com/nace-ai/callosum/commit/e5003e8046d675852b2da47dc0667c630a5a41b1)
with the [previous defaults](https://github.com/nace-ai/callosum/commit/e1661695a1680e5b9a90b16fa206a7f8029837a9)
and pi 1.5.2. We also retain the [earlier candidate](https://github.com/nace-ai/callosum/commit/4d1904b0b2ce4ad3c975519a8f0cd50d5fd7e38b)
used during optimization. “Defaults” refers to the agent’s workflow. We set the generator, initial
effort and API route explicitly for each comparison. Sonnet and DeepSeek ran through OpenRouter.
The release generally ran later. Cache hits, upstream providers and machine load vary.

**Terminal-Bench stopped early.** The four-way rows cover [three of 16 tasks](benchmarks/terminal.md)
with five attempts per generator per agent. This small, nonrandom subset cannot establish performance
on Terminal-Bench as a whole. The ledger keeps all 92 graded attempts, including 52 outside the comparison.

[Explore individual tasks offline](benchmarks/README.md#explore-individual-tasks) · [Measurement plan](benchmarks/README.md) · [Development experiments](benchmarks/development.md) · [Reproduction guide](benchmarks/reproduce.md)

<!-- scores:start -->
<!-- scores:end -->

The [previous README](https://github.com/nace-ai/callosum/blob/5fefebc3aeb315b6800604be0665ffcc1368dfbb/README.md)
reports different builds, model routes and prices. Its numbers describe those historical runs.

## Development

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
