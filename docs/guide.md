# Using Drexcules

[Quick start](../README.md#quick-start) · [Interactive use](#in-the-terminal) · [Headless runs](#headless-runs) · [Costs](#limits-and-cost) · [Documents](#documents-and-data) · [Data access](#what-can-leave-your-machine)

## Choose the two models

Drexcules reads exported environment variables. Start with `drexcules --doctor`. It checks local configuration and installed packages offline. A passing check tells you nothing about account balance, endpoint availability or model access.

| Role | Default | Configuration |
|---|---|---|
| System 1 decides the next step | `drex-latest` | Set `DREX_API_KEY`. Use `--system1` or `DREXCULES_SYSTEM1` to select a model. |
| System 2 generates code, commands and replies | `anthropic/claude-sonnet-5-5` | Set `ANTHROPIC_API_KEY` or choose a different provider with `-m provider/model` or `DREXCULES_SYSTEM2`. |

Sign in at [console.nace.ai/dashboard](https://console.nace.ai/dashboard) and create a key under **API Keys**. Drexcules also accepts `NACE_API_KEY` for the console. Each generator provider controls access to its own models. A Nace console key covers only System 1.

Some other System 2 configurations are shown below. Replace `MODEL` with an identifier you have access to. The generator needs tool calling.

| Example | Environment |
|---|---|
| `drexcules -m openai/MODEL` | `OPENAI_API_KEY` |
| `drexcules -m openrouter/MODEL` | `OPENROUTER_API_KEY` |
| `drexcules -m fireworks/MODEL` | `FIREWORKS_API_KEY` |
| `drexcules -m ollama/MODEL` | Local endpoint at `http://localhost:11434/v1` by default. System 1 still uses the console. |

Check the [provider registry](../src/drexcules/llm/registry.py) for routes and URL overrides. `--system1 decisions:MODEL` selects the OpenRouter Decisions API and needs `OPENROUTER_API_KEY`. The benchmark [measurement guide](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/README.md) identifies the exact models and providers evaluated. Protocol support alone says little about a model's ability to follow a specific cue.

## In the terminal

Start `drexcules` in a project, or use `drexcules --cwd /path/to/project`. The welcome screen shows both models and their roles. The Nemean lion has two parts. Its golden mane represents System 1, which runs the loop. Its face represents System 2, which writes on demand. Click a model or enter `/system1` or `/system2` to open its picker. Opening the picker can fetch the providers’ model lists. Cancelling preserves your draft.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/welcome-dark.png">
  <img src="assets/welcome-light.png" alt="Drexcules welcome screen. A gold and white Nemean lion next to the selected decision and generation models, with shortcuts to explore, review or repair a project." width="100%">
</picture>

Click a starter or use **F4** to explore the project, **F5** to review uncommitted changes or **F6** to repair a failing test. These fill an empty draft for you to edit. **Enter** sends it. Inspection mode leaves out Repair. On a small terminal, the artwork shrinks to leave room for your prompt. Set `TEXTUAL_ANIMATIONS=none` to skip the opening sweep.

### During a session

The header tracks **S1** and **S2** spend separately. Click it or type `/usage` for the full
breakdown. An asterisk marks a partial estimate. A dash means no price was reported. When
some charges are missing, **Known** shows the subtotal that Drexcules could account for.

![A Drexcules session showing the separate model costs, a one-line fix, passing tests and a follow-up question about a PyPI release.](assets/session.png)

This replay comes from a live session in a temporary bike rental project. Drexcules fixed a fare
calculation, explained the new behavior and then answered a question about a public release.
The clock and usage resume with the saved session.

While a task is running, you can ask for progress or redirect the work. System 1 can answer a status question from its record of changed files and running commands. A request for an explanation may need System 2.

In this [recorded session](../assets/duplex.gif), scripted user messages go to live
models in a temporary Python project. The test suite pauses for nine seconds to leave time for a
follow-up. System 1 answers the progress question from the running command. System 2 sees both
requirements and edits the parser and its test in one generation. System 1 runs the tests again.
All seven pass. The [recording script](../scripts/readme_assets/duplex_gif.py) checks the original test bodies, reruns the tests and verifies the
requested example in a fresh process.

At the end of the recording, **F3** shows both edits and `/usage` shows 24 decision questions
across 10 System 1 requests and one System 2 call. The combined estimate was $0.011854 for
this example. Model output, cached tokens and charges vary between runs.

If you enable the optional tree walk, open **Decisions** to see the ranked files. Choose **details** on a narrow screen for the tree, comparison votes and search statistics. **Replay** redraws a completed search from memory without model calls. A batch may include several decisions and can hit the cache. The **Loop** tab counts model requests, including retries.

| Goal | Control |
|---|---|
| Send, including while a command runs | Enter |
| Recall a prompt in this session, including after resume | Press ↑ in an empty prompt. ↓ moves forward. |
| Revisit a turn without replacing your draft | Click a title under **Recent turns** in **Loop** when space permits. Sending a message returns to the latest turn. |
| Inspect a command | Click its row for the full command and an output preview. **Generation** shows more detail. |
| Insert a newline | Shift+Enter or Ctrl+J |
| Complete a slash command | Type `/`, select with ↑ or ↓ and press Tab |
| See the loop, individual decisions and generated output | F2 cycles views. Ctrl+B shows or hides the trace. `/trace s1` opens Decisions directly. |
| Reopen a long draft after a newer answer | Click **Earlier answer**, or focus it and press Enter or Space. Esc returns to the prompt. The full text stays in the session. |
| Check session cost, limits, requests and tokens | `/usage` or click the top bar. Esc closes the panel and leaves running work alone. |
| Review direct edits | F3 or `/edits` opens the most recent edit. ← and → move between edits. ↑, ↓ and PageUp or PageDown scroll. Esc closes the preview. |
| Scroll | Alt+↑ or Alt+↓ in the conversation. Ctrl+PageUp or Ctrl+PageDown in Decisions or Generation. |
| Stop work or close the active panel | Esc |
| Switch models | `/system1` and `/system2` |
| Adjust decision confidence or generator effort | `/threshold 70%` or Ctrl+T, `/thinking` or Shift+Tab |
| Toggle optional tree walk and web search | `/s1_caps` |
| Switch appearance | `/light` and `/dark` |
| Start over with the same settings | `/clear` |
| Reload the installed code and resume | `/reload` |
| See shortcuts or exit | `/help` and Ctrl+Q |

F3 takes a snapshot of the conversation’s recorded edits. It works while the agent runs and keeps your draft intact. Reopen it to see later changes. Previews can omit lines and parts of long lines. Some edits have no text preview. Commands can change files outside this list. Review the working tree before committing.

On narrow screens, F2 brings the trace into view without squeezing the conversation into a second column. The offline demo supports a smaller command set. Use `/clear` there to run the repair again.

### What does “threshold 50%” mean?

The welcome screen shows the general confidence threshold for System 1. Change it with
`/threshold 70%` or start a session with `--threshold 0.7`. Drex scores a choice among the
available actions. A high score on `done` can still lead to a patch that fails a test.

Some decisions have extra requirements. Suppose Drex gives `done` a score of 0.70 after an
edit, before System 2 has answered. Under the default settings the controller requires
0.90 to accept that early stop. It can keep working even though 0.70 clears the displayed
threshold. **Loop** shows the resulting move alongside `done 0.70 < 0.90`.
Open **Decisions** with `/trace s1` and look for `sure` to see when the controller
changed course. [The stopping experiment](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/stopping.md) compares the two cutoffs.

Changing the general threshold leaves the command guard’s separate checks in place. To limit
spending, use [request and cost limits](#limits-and-cost). A higher threshold can lead to more work.

## Headless runs

`-p` accepts a task. The default prints a running transcript. Choose one of `-q` for the answer, `-v` for decision details or `--json` for a stream of JSON objects.

```bash
drexcules --inspect --no-session -q -p "Which code handles a failed check?"
git diff | drexcules --inspect -p "Review this diff and identify missing tests."
drexcules -p "Fix the failing parser test." --json > run.jsonl
drexcules -p "Run the tests." --say "6:How is it going?"
```

- `--inspect` limits actions to built-in local lookups and answers. It turns off edits, generated commands, project checks, web search, tree walks and document indexing. Models still receive the request and selected content. A session that enters inspection stays in that mode on resume.
- Piped text joins the request. Input is bounded to 100,000 characters and three seconds. The CLI reports truncation on stderr.
- `--say` schedules a user message in seconds. You can pass it multiple times. A scripted user changes which conversation actions System 1 can take.
- A nonzero exit can mean a configuration failure, interrupted work, a model error or a limit. A normal exit does not certify correctness. Inspect the result, changes and checks.
- `drexcules --demo --json` produces an example event stream without credentials. It uses real file operations and tests with scripted model replies.

### Read a trace

With `jq` installed, try this offline example to see the controller’s actions and model usage.

```bash
drexcules --demo --json | jq -cr '
  if .type == "decision" then .action
  elif .type == "finished" then
    .this_request | {s1_questions, s1_requests, s2_calls, model_requests}
  else empty end'
```

The demo prints `check`, `edit`, `check` and `done`. Its scripted System 1 batches 13 questions into
four requests. System 2 gets one call for the edit. These counters illustrate the protocol. No API
requests leave your machine during the demo.

In a live run, `look.shown` lists the excerpts selected for the task. Pair `tool_start` and `tool_done`
by `id` to check what actually ran. Each `finished` event includes cumulative session usage and a
`this_request` breakdown for the work just completed. Summing cumulative totals double counts earlier
work. Check `cost_incomplete` before relying on `cost_usd`. Traces can contain prompts, file contents
and command output. Review them before sharing.

### Resume a session

```bash
drexcules -c
drexcules -r
drexcules --session SESSION_ID -p "Run the focused test again."
```

`-c` continues the latest session in the current folder. `-r` opens the picker. Tab can expand it to other folders. `--session` takes a full or unambiguous partial ID or a path to a journal. A resumed session uses its original working directory, even if you invoke the CLI elsewhere.

Journals live under `~/.drexcules/sessions/`. Use `DREXCULES_HOME` to change the parent. The `.jsonl` file records events and the neighboring `.state.json` holds the thread, decisions, usage, limits and context needed to continue. State is saved when the session waits for you and on clean shutdown. After an interruption, inspect the worktree before continuing. Files can have changed since the last saved state. Treat both files like private source code. `--no-session` skips these files.

### Upgrading from Callosum

The command and Python package are now `drexcules`. Use the [installation steps](../README.md#quick-start)
and replace `callosum` with `drexcules` in scripts. Rename `CALLOSUM_*` settings to `DREXCULES_*`.
Each new setting takes precedence, including an empty allow list. Provider keys keep their names.

New sessions go to `~/.drexcules/sessions/`. With the default home, `-r`, `-c` and `--session` can
also find sessions in `~/.callosum/sessions/`. Continuing appends to the original journal. An
explicit `DREXCULES_HOME` or `CALLOSUM_HOME` limits the picker to that home. Project indexes are
rebuilt on demand under the new names. The old indexes are left in place and skipped during search.

## Limits and cost

```bash
drexcules --max-requests 40 --budget-usd 0.25 -p "Fix the failing tests."
```

| Control | Scope and behavior |
|---|---|
| `--max-steps N` | Work steps per user request. Defaults to 120. A step can involve multiple model requests. |
| `--max-requests N` | Starts at most N model requests in the session, counting both systems and retries. A batch of decisions can share a single request. |
| `--budget-usd USD` | Checks combined reported model spend before sending more requests. Charges for calls in flight, calls without usage data and unknown pricing can exceed the limit. |
| `--scout-budget CHARS` | Limits initial orientation to 3,000 characters by default. Zero skips it. A separate search chosen by System 1 has a 6,000-character budget, even on the first turn. |
| `--forget-above TOKENS` | Starts context compaction at 80,000 tokens by default. Zero disables compaction. Rebuilding a prompt can incur fresh cache writes. |
| `--checks s1` | Default. System 1 can run a known local check or ask System 2 for a custom command. `s2` also asks the generator to verify changes. `off` disables automatic checks. |

Dollar and request limits are optional and apply to the entire session. Saved sessions retain each limit unless you specify a replacement. For example, `drexcules -c --max-requests 60` adds room for 20 more requests to a session that has used 40. The existing dollar limit still applies. `/clear` starts a new session and resets usage.

Use `/usage` to see both systems side by side, including batched decision questions and generator cache reads and writes. Cache tokens are already included in input. This view reads session counters locally. Charges can arrive after a call finishes. Use provider billing records for the final bill. Set `DREXCULES_S1_PRICE` to override the System 1 estimate in USD per million input tokens. Model totals exclude third-party tools, compute and storage.

For [OpenRouter](https://openrouter.ai/docs/cookbook/administration/usage-accounting), Drexcules uses the
reported charge. When OpenRouter flags a request as using your own provider key, Drexcules adds
the reported upstream inference cost to the gateway charge. Missing components leave the estimate
partial. Older sessions retain their recorded totals.

## Optional search

For a current public fact, a regular session can use a focused HTTPS request through the
existing command guard. For example, ask which version of a package shipped most recently
and request a link and date. This works independently of the optional Tavily integration.
Use `--inspect` to disable generated commands and built-in web search. The configured model
endpoints still receive context in inspection mode.

Default code search uses local candidate generation, exact locations and bounded ranking. Installing `rg` (ripgrep) speeds up text search. There is a Python fallback. Two additional capabilities are off by default.

- **Tree walk** requires `drexcules[walk]`. From the Drexcules checkout run `uv tool install --force '.[walk]'`. Include any other extras you want to keep in the same brackets. Enable with `--walk` or `/s1_caps tree walk on`. A weak match can trigger a project-wide index in `.drexcules_code/` and hundreds of extra decisions. Check the [trade-offs](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/README.md#single-setting-comparisons) before using it across many tasks.
- **Web search** requires `TAVILY_API_KEY` and `--web-search` or `/s1_caps web search on`. If System 1 selects it, the current request, including any piped text, goes to Tavily. The built-in search accepts at most 2,000 characters, runs once per request and returns up to five excerpts with URLs. Check the underlying sources. The `web_search` event reports credits separately. Leave it off for confidential requests.

## Documents and data

From a checkout, install the extras you need. This command replaces the existing tool installation with one including documents and OCR. Add `walk` inside the brackets if you want the optional source index as well.

```bash
uv tool install --force '.[workspace,ocr]'
drexcules --doctor
drexcules --cwd ./reports -p "Find the lease renewal date and cite the page."
```

The workspace extra handles PDF, Word, workbooks, CSV and Parquet. It includes PyMuPDF, which offers [AGPL and commercial licenses](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright). The OCR extra adds local recognition for scanned pages with bundled RapidOCR models. If an older installation contains both OpenCV wheels and import fails, reinstall in a clean tool environment. In a development checkout, use `uv sync --locked --reinstall-package opencv-python-headless`.

Drexcules indexes a selected folder in the background and stores extracted text under `.drexcules_workspace/` there. Use a project folder with only the materials you intend to share. System 1 can select passages before indexing finishes. A failed search in a large folder can mean indexing is incomplete. System 2 can request a page or sheet, write a query over tabular data or propose a cell change. Check formulas, formats and sheet names after an edit.

## Coding-only development

The [quick start](../README.md#quick-start) needs no document or graph libraries. The full
development environment installs all extras. In this checkout, `uv.lock` pins `onnxruntime`
to 1.32.0, which has no Intel Mac wheel or source archive in the lockfile. For work on the
controller, local code search or terminal UI, run these commands at the repository root.

```bash
uv sync --frozen --no-dev --python 3.12
uv run --frozen --no-dev drexcules --demo --json
uv run --frozen --no-dev --with pytest --with pytest-asyncio pytest -q \
  tests/test_evidence.py tests/test_bounded_search.py tests/test_system1.py tests/test_tui.py
```

Keep `--no-dev` on subsequent `uv run` commands in this environment. The final command
adds the test runner for that invocation. It leaves out tests that require the optional extras.
You can still [audit the measurements](#auditing-the-results) with Python alone.

## Choose how to verify a fix

Give Drexcules a failing example or a test name when you have one. Mention the required
environment if the tests must run in a container. A focused test that keeps the failure
details and the final test count can save a second run just to see what passed.

```bash
drexcules -p "Fix the callback in forms.py. Check the failing callback example and show the test summary."
```

System 1 runs known project checks by default. Use `--checks off` to skip automatic
checks. A regular session still allows generated commands. Use `--inspect` for read-only
questions. See [permissions](#what-can-leave-your-machine).

### Optional diff review

Try `--review back` when a change could pass the available tests and still miss a
requirement. Before finishing, System 1 can compare a Git diff excerpt with the user's
request. If it scores the fix below 0.85, it can send the work back to System 2 once
per request. That can start several more model calls, edits and checks. Without a
usable diff there is no review. Inspection mode disables it.

```bash
drexcules --review back --max-requests 40 -p "Preserve the callback for forms that inherit their metadata."
```

Review is experimental and off by default. On [four selected issues](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/review.md)
it gained two passes in 16 attempts but reduced passes per dollar. A high score can
still miss a bug. **F3** lets you review the recorded edits yourself without asking a model.

## Keep the tests unchanged

When you need a source-only repair, say “Keep the tests unchanged.” To allow new tests, say “Keep existing tests unchanged and add a regression test.” Drexcules checks common paths such as `tests/`, `test_*.py` and `*.spec.ts` and can hold a proposed change before it runs. The guard recognizes some literal writes in shell and Python commands. An unusual filename, indirect write or command with a computed path can escape detection. Review the diff or use a read-only mount for files that must stay unchanged.

An exit code of zero can come from the last command in a pipeline. Drexcules also checks recognizable test summaries for failures and empty suites. A passing check only covers what the command exercised. Use **F2** to inspect the command and its output.

## What can leave your machine

System 1 receives the request, decision context and selected excerpts. System 2 receives instructions, the conversation, evidence and tool results. Local search and local OCR do not keep those excerpts off the model endpoints. Provider selection and API URL overrides change where data goes. The optional web action uses a separate provider.

Regular sessions can **write files and run shell commands, tests and project code** with your permissions. Commands can access the network, environment variables and local services. The guard can miss risks. Use an isolated environment with limited credentials and access for unfamiliar projects. Keep host service sockets out of that environment. Review diffs and verification output.

Drexcules removes known model and web API keys from the environment it passes to project commands. `DREXCULES_PASS_ENV` explicitly shares named variables as a comma-separated list. This filter cannot protect secrets stored elsewhere. Inspect logs, traces, session files and indexes before sharing anything. Skipping journals with `--no-session` still allows indexes, project changes and output you redirect yourself.

For questions or support, reach out in the Nace Discord: https://discord.com/invite/nace-ai

## Auditing the results

The [evaluation snapshot](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/README.md) keeps the graders, inputs, ledgers
and reporting code together at the revision used to prepare the results. From a Git checkout
of Drexcules, fetch the snapshot once using your usual GitHub access. The audit runs offline
with Python 3.12 or later and needs no model keys.

```sh
snapshot=6529a4971dec9a0a8c94347419df27ac0b5d3c0f
git fetch --no-tags origin "$snapshot"
git worktree add --detach ../drexcules-eval "$snapshot"
python3 ../drexcules-eval/benchmarks/audit.py
```

The audit rebuilds 13 reports, including the tables in the archived README.
The archive also shows passes per dollar. The command below omits that extra figure and
matches the current layout before comparing all table rows. Run it in Bash or Zsh.
An empty diff means the published figures match.

```bash
results() {
  sed -n '/<!-- scores:start -->/,/<!-- scores:end -->/p' "$1" | grep '^|'
}
diff -u <(results ../drexcules-eval/README.md | sed -E 's|&ensp;[0-9.,]+/&#36;<br>| passed<br>|g; s|¢&ensp;|¢ · |g') <(results README.md)
```

When finished, run `git worktree remove ../drexcules-eval`. To repeat the live experiments,
follow the [reproduction guide](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/reproduce.md). It lists the private inputs,
services, model access and isolated workers needed for a rerun.
