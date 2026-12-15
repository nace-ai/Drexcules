# Repeating the comparison

Start with the [plan](plan.toml), [cost and timing definitions](README.md) and
[report code](report.py). There are three distinct levels of reproducibility.

| What you can repeat | Inputs |
|---|---|
| Every table and interval | Python 3.12 or later and the bundled ledgers. No models or private repositories. |
| The 14 everyday tasks, 46 drive tasks, 16 cold or warm paper cases and one reworded question | [Prompts and checks](cases.toml), [input builder](prepare.py) and [worker](worker.py). Bring a matching Django checkout and the paper corpus for those cases. |
| The Verified and Terminal-Bench panels | Public pinned tasks, [exact prompt builder](benchmark_request.py), [worker](worker.py), official graders and the model settings below. Our orchestration service is private. Other runners can differ in the prompt wrapper, sandbox, caches, hardware and timing. |

**Build names.** The measurements use archived wheels from before the Drexon rename.
Those wheels install `callosum`. Run the commands below with the indicated interpreter,
including `CALLOSUM_*` settings, old paths and the `callosum` worker ID. The
[package hashes](plan.toml) identify the measured source. The meter checks and relays
the identity of the installed wheel. Use the [quick start](../README.md#quick-start)
for the current `drexon` command. To test a change in this checkout, see
[measuring a new build](#measuring-a-new-build).

The remaining 25 questions use a private codebase. Their task IDs, individual results and costs are
included. The source, prompts and answer keys are unavailable. Treat those scores as internal evidence.
Even for the open tasks, repeated model calls can return different answers.

## Set up workers

Use clean, disposable workers. Agents and graders execute code from the workspace, and one task
intentionally runs a hanging test. `worker.py` runs the agent in the directory you pass it. It provides
**no isolation**. Keep host credentials, sockets, unrelated files, the grade scripts and the result
ledger outside the agent. Limit network access to a model gateway, plus the local HTTP port for
`server` or the test bridge on Verified. Destroy the worker and its processes after each attempt.
Give the grader a clean environment with access to the result, event stream and untouched inputs.

We used Python 3.12.12, Git, uv, ripgrep, pytest, Poppler and the Python document packages. The measured
wheels used [the installed versions](environments/), which differ from the development lockfile. These
pins describe Apple silicon on macOS and Linux arm64 in the task containers. Versions and platform
wheels can change. The reference installer commands below assume a full Git clone and new directories.

### Checking the rename

From a full Git clone, run `uv run --frozen python benchmarks/defaults.py` to compare the
measured build with the [rename](https://github.com/nace-ai/Drexon/commit/f0062f8554487e4b4846ac2f89f22567d798eb85).
Add `--checkout` to compare against the source in your working tree instead.

[The check](defaults.py) verifies the measured source fingerprint and compares syntax trees
across 72 modules, including the decision rules, prompts, tool descriptions, spreadsheet
edits and model request code. It ignores docstrings and normalizes the package name in
imports and the two Python commands that launch the tool helper and document indexer.
It also compares the bundled price tables byte for byte. The two client factories read
renamed environment variables, so we exercise those by building both clients offline
with dummy credentials. All 40 headless settings matched, as did the default models and
both [worker configurations](worker.py), including reasoning effort.

To check the flow of evidence during a repair as well, run the following from the full checkout.

```sh
uv run --frozen python benchmarks/defaults.py --checkout --repair
```

Each build runs the shipping example with the normal headless settings of both benchmark generators.
The check replaces the two model backends with scripted replies before starting the loop. It runs
real tests in a temporary directory, checks that the failing assertion reaches the generator, verifies
the edit and checks that System 1 sees the test result. Each configuration took four decision batches
and one edit. The inputs to both model backends matched across builds after ignoring session IDs,
timeline clocks and test durations.

This covers specific code paths. It excludes the UI, HTTP transport, client identity, storage paths
and other packaging changes. The repair checks the controller with fixed replies. It cannot establish
how live models will perform.

### Installing the measured builds

```sh
git worktree add --detach ../measured-current e5003e8046d675852b2da47dc0667c630a5a41b1
git worktree add --detach ../measured-revised 97559787bce8dd7f9219a82ede2d73442a3b6901
git worktree add --detach ../measured-candidate 4d1904b0b2ce4ad3c975519a8f0cd50d5fd7e38b
git worktree add --detach ../measured-previous e1661695a1680e5b9a90b16fa206a7f8029837a9
for version in current revised candidate previous
do
    source_dir="../measured-$version"
    pins=macos-previous
    case "$version" in current|revised) pins=macos-current ;; esac
    uv build --wheel "$source_dir" --out-dir "$source_dir/dist"
    uv venv --python 3.12 "$source_dir/.venv"
    uv pip install --python "$source_dir/.venv/bin/python" \
        -r "benchmarks/environments/$pins.txt" "$source_dir"/dist/*.whl
    uv pip check --python "$source_dir/.venv/bin/python"
done
cp -R benchmarks/environments/pi-macos ../measured-pi
npm ci --prefix ../measured-pi --ignore-scripts --no-audit --no-fund
../measured-pi/node_modules/.bin/pi --version
```

The macOS environments include the workspace and OCR dependencies and support both search settings.
The previous and candidate versions have identical dependency lists. The two later revisions
share a second set of pins, including a newer OCR package. `measured-revised` is the final build
and `measured-current` is the earlier frozen one. For Terminal-Bench we used only `current`,
`candidate` and `previous` with the shared `linux.txt` dependencies and no document extras.
All three containers included the graph dependencies even when the walk was disabled.
We used pi 1.5.2 throughout. Its two lockfiles capture different transitive versions. Use `pi-linux` and
Node 22.23.5 for Terminal-Bench, `pi-macos` and Node 26.7.0 for the host. Cache the historical project
dependencies for offline `uv run` on the three tasks that use it. Start each trial with a fresh agent
home and no user extensions or settings.

The worker uses `openrouter/deepseek/deepseek-v4.1-flash-1017` at high effort and
`anthropic/claude-sonnet-5-5` at medium. In the comparison both go through OpenRouter. Route the latter
through an Anthropic Messages-compatible endpoint. Drexon reads `OPENROUTER_BASE_URL`,
`ANTHROPIC_BASE_URL` and `DREX_BASE_URL`. Configure the equivalent pi provider endpoints in its
clean agent directory. Use a different request label per trial at the gateway. Preserve
`X-Nace-Client` and `User-Agent` on Drex requests. See the [accounting method](README.md#measurement)
for retries, cancellations, cache pricing and missing usage. The harness’s own final event can be
absent at a timeout, so it cannot serve as the only billing record.

### Meter a single attempt

[`gateway.py`](gateway.py) is a small reference implementation of the study gateway for one
attempt. The original batch runner multiplexed private trial labels. This one gives each worker a
separate loopback port and temporary token. It accepts only the routes for its agent and model.
Its [offline tests](test_gateway.py) simulate the upstream responses, including an interrupted reply.
After uv installs the dependencies, running the tests makes no external requests.

```sh
uv run benchmarks/test_gateway.py
```

For a **paid run**, keep `DREX_API_KEY` and `OPENROUTER_API_KEY` on the trusted host. Only
Drexon needs the first key. The meter uses one-based positions from `results.measured_keys()`,
including the original trial ledger before the follow-up. For example, these commands look up
the first DeepSeek attempt on `calc_bug` for each agent and start the meter for Drexon.

```sh
PYTHONPATH=benchmarks python - <<'PY'
from results import COMPARATORS, measured_keys
for number, (panel, task, model, agent, rep) in enumerate(measured_keys(), 1):
    if (task, model, rep) == ("calc_bug", "ds", 1) and agent in COMPARATORS:
        print(number, agent)
PY
meter=$(mktemp -d)
uv run benchmarks/gateway.py 3107 "$meter/callosum"
```

Make only the new `worker.json` and that loopback port available to the isolated worker, alongside
the [normal inputs](#run-and-grade-one-local-attempt). Use a clean worker environment without real
keys. The token can incur charges while the meter is running. Keep it private. With this example,
the worker command becomes

```sh
python /runner/worker.py callosum ds /work --binary /agent/bin/callosum \
    --gateway /worker.json < /request.json > /results/events.jsonl
```

Stop the meter with Ctrl+C **after** the worker exits. It deletes the host copy of the token and
writes `requests.csv` in the [ledger format](accounting.py), in start order. Repeat with attempt
`27` in a fresh directory, a fresh `calc_bug` workspace, the pi binary and `pi ds`. The meter
records only routing, usage and timing metadata. It keeps no prompts, answers or provider request
IDs. It refuses to finalize an empty run, a successful response with incomplete usage, or a run
that hit its optional `--max-requests` limit. The study runner kept private provider IDs to reconcile
interruptions. If you use your own gateway, follow the receipt procedure below.

### Measuring a new build

To compare a newly installed `drexon` with the recorded data, use a **new** directory
and a fresh copy of the same task. Keep these measurements separate from the published
ledgers. As above, the gateway makes **paid** requests. For the same `calc_bug` example,
start it on the trusted host with the identity from this checkout’s `pyproject.toml`.

```sh
meter=$(mktemp -d)
uv run benchmarks/gateway.py 3107 "$meter/drexon" --checkout
```

Pass the new token file and loopback port to the isolated worker and use the matching CLI.

```sh
python /runner/worker.py drexon ds /work --binary /agent/bin/drexon \
    --gateway /worker.json < /request.json > /results/events.jsonl
```

Use `--checkout` only for the new harness. A pi attempt still uses its own number and the
`pi` worker. For the archived measurements omit `--checkout` and use the `callosum`
worker. The meter checks both Drex source headers against the selected package. A plan
position sets the model and agent family. Record the actual Git revision you installed.

With `--gateway`, [the adapter](worker.py) creates a temporary home and passes through
a short list of worker paths, locale, toolchain and test bridge settings. It replaces
provider credentials with the temporary token. For Verified the only command trust
override it forwards is `swe-exec` when explicitly set for the chosen agent.
Without `--gateway`, subprocesses inherit the worker environment. In **both** modes use
a disposable worker with no access to host files, credentials or service sockets.

### Reconcile costs at the gateway

[accounting.py](accounting.py) reads [requests.csv.gz](requests.csv.gz). For a repeat, record one
row per outbound POST, including retries and pi cache warmups. Keep unrounded token counts and charges.
Use the worker’s unique trial label to assign an `attempt` number in [plan order](results.py). Number the
original attempts first, then the follow-up attempts, as in `results.measured_keys()`. Within each
attempt, number requests from 1 in order of start time. Use the number of the earliest request
with an identical body for `body`. This can be done locally without saving request text. Use relative
start and duration in microseconds and the HTTP status, or 0 if the gateway saw no response.

* For Drex count the submitted questions and read `input_tokens` and `output_tokens`. Record the model
  from the response in `backend`. Keep `reported_usd` at zero and apply the input rate in [results.py](results.py).
* For Messages, add fresh input, cache creation and cache reads to get inclusive input. For chat
  completions use `prompt_tokens` directly. `cached_tokens` is already included. Record the provider
  from each response and the requested effort. On Sonnet, pi 1.5.2 sends a top-level `low` and
  sets the active effort to `medium` in the last system message. Drexon sets `medium` at the top
  level. Record the last [per-message effort](https://platform.claude.com/docs/en/build-with-claude/effort-per-message)
  if present, otherwise the request-level value. Accumulate the latest value for each usage field in
  the stream. A cumulative count in two chunks must be counted once.
* For stopped streams check the provider receipt using the request ID in private logs. Use `recovered=1`
  when it replaces missing stream counts. Only publish numerical usage. If the generator charge is absent
  for Sonnet, use the cache-aware rate card. For DeepSeek, require an explicit charge field
  when the stream reports tokens. A zero charge with tokens requires a provider receipt
  confirming both token counts, cache reads and zero total cost. Keep the original grade
  and all other charges. A stream can fail after the initial HTTP 200 response.

[The usage normalizer](usage.py) accepts decoded JSON objects for a single POST. For example,
`observed("sonnet", events)` returns the inclusive input, cache counts, output and reported charge
for a Messages stream. Pass the individual data objects without SSE framing. A gateway must
record status, effort, model or provider, times and trial identity separately. The normalizer
rejects cache types outside the measured rate card.

[Provider receipts](receipts.csv) use the same attempt and request number as the ledger. Take
`native_tokens_prompt`, `native_tokens_completion` and `native_tokens_cached` as the input,
output and cache read counts. The dollar column is `upstream_inference_cost` for Messages and
`total_cost` for chat completions. A recovered call has a matching receipt and `recovered=1`
in the ledger. A recovered call cannot independently confirm the price calculation.

For a check that reaches expensive outliers, group calls by panel, generator and agent before
combining panels. Within each group, request a receipt for a generator call with the largest
observed charge. Count a group once if any such receipt independently matches. The
[receipt audit](routing.md#provider-receipts) also covers periodic samples. A matched receipt
can verify a charge only for the request it describes. Keep the provider IDs and the full
receipts private.

To check both systems offline, print two initial attempts and two follow-up attempts. The last three
columns give System 1 cost, System 2 cost and total cost in USD.

```sh
cd benchmarks
python - <<'PY'
from accounting import load
from results import HERE, measured
trials = measured()
requests = load(HERE / "requests.csv.gz", trials)
for trial in trials[:2] + trials[-2:]:
    rows = requests[trial.key]
    decision = sum(p.usd for p in rows if p.route == "drex")
    generation = sum(p.usd for p in rows if p.route != "drex")
    print(trial.key, decision, generation, decision + generation)
PY
cd ..
```

## Build a task

`prepare.py` constructs a fresh `work/` and writes `request.json` and `check.sh` alongside it.
It runs no agent, tests or network calls. Use a new output folder for each attempt. These commands
illustrate a few cases from the project root. Use a writable parent such as a new temporary directory.

```sh
runs=$(mktemp -d)
python benchmarks/prepare.py duration "$runs/duration"
python benchmarks/prepare.py steer "$runs/steer"
python benchmarks/prepare.py server "$runs/server" --port 49122
python benchmarks/prepare.py fix_guard "$runs/guard"
python benchmarks/prepare.py qa_router "$runs/router" --source /path/to/django
```

* `add_info` and `steer` start from the same files as `duration` and `calc_bug`. The scheduled messages
  differ. Give `server` a free port and use that same port during grading.
* `qa_router` and `qa_csrf` materialize Django at `4884a87e022056eda10534c13d74e49b8cdda632` from a
  local clone with that commit. Other repository tasks materialize Drexon at
  `99c55e866b7d02df350fea998244793d77fdfd52`. `fix_guard` adds a one-line regression in the isolated
  historical checkout. The builder verifies the Git tree for each snapshot.

### Documents

The synthetic drive contains 104 files with a separate answer key. The generator uses a fixed seed and
writes to a new folder. Install the `workspace` extra and Pillow in the environment running it.

```sh
python benchmarks/make_drive.py "$runs/office"
python benchmarks/prepare.py doc_edit_budget "$runs/edit" --source "$runs/office"
```

The comparison used Arial for the scanned memo. Pass `--font /path/to/font.ttf` to select a local
TrueType font. A different font can change OCR. PDF metadata and ZIP timestamps can vary between
builds. We checked the regenerated answer key, PDF text and rendered pages, Word text and tables,
spreadsheet cells, Parquet rows and other file contents against the evaluated drive.

### Papers

Supply the 867 versioned arXiv PDFs in [papers.sha256](papers.sha256), with exactly those filenames.
The PDFs are external. The manifest preserves an empty file named `2601.18832v2.pdf` from the original
folder. Use an empty placeholder for that entry. The builder checks each file. For a cold
trial it copies only the PDFs. For a preindexed trial, build a complete index once, then copy the same
starting folder into each new workspace, including pi’s. The comparison used the previously built
fixture index. A new index can differ with the extractor version. Use a dedicated copy of the PDF folder.

```sh
python benchmarks/prepare.py bigh_q1 "$runs/cold" --source /path/to/papers
python -m callosum.workspace /path/to/papers
python benchmarks/prepare.py bighw_q1 "$runs/warm" --source /path/to/papers
```

### Timing a paper index

Use the [installed environments](#installing-the-measured-builds) for `measured-revised` and
`measured-previous`. Both include the workspace and OCR dependencies. Run the following command
for each revision, substituting its Python executable.

```sh
python benchmarks/time_index.py /path/to/papers --python /path/to/env/bin/python
```

This script checks the source manifest, copies only the input files to a temporary folder, then times
`python -m callosum.workspace`. The full measurement includes process startup. The first-page time
comes from the indexer. Checking and copying the files are outside both timers. This measures a missing
application index with a warm operating system file cache. We alternate paired runs in the order
Drexon/previous, previous/Drexon, Drexon/previous in [the timing ledger](index-revised.csv). No model
call is needed. The SHA-256 covers each extracted passage after the preview stage, ordered by path,
page and row ID. Each entry is a UTF-8 JSON
array of path, page, title and body with compact separators, followed by a newline.

To identify changed pages, add `--compare-with /path/to/previous/bin/python` to the timing command.
Use `../measured-revised/.venv/bin/python` for `--python`. This builds two independent indexes and reports the
character counts and SHA-256 hashes of changed bodies, plus a flag for changed titles. The comparison
fails if passage keys are misaligned. [Recorded differences](index-deltas.csv) contain no paper text.

## Run and grade one local attempt

Transfer only the work directory and request to the isolated worker, along with the installed
agent and worker adapter. Run one of the following commands per **fresh** attempt with a 600-second
agent limit. The paths below refer to the mounts inside the disposable worker.

```sh
python /runner/worker.py callosum ds /work --binary /agent/bin/callosum < /request.json > /results/events.jsonl
python /runner/worker.py pi ds /work --binary /agent/node_modules/.bin/pi < /request.json > /results/events.jsonl
```

Use `sonnet` in place of `ds` for the other generator. The worker emits Drexon’s event stream or
maps pi’s RPC messages to the events the graders read. The RPC adapter sends corrections as steers.
Count wall time from agent launch to process exit, including waiting for scheduled messages. The
worker reports time on stderr. Keep the result files outside the agent workspace.

In the grading environment, set `CHECKS` to the absolute path of `benchmarks/checks`, `EVENTS` to the
JSONL event file, `ORIGINAL` to the pristine generated drive for document tasks and `PORT` to the
chosen port for the server task. Start in the resulting work directory and run `sh /job/check.sh`
with a separate 180-second limit. Use unoptimized Python because some checks use assertions.
Exit zero passes. Record the check even after an agent timeout. Some checks are deliberately
narrow. A location question matches alternatives in the final answer. The server check looks
for a successful HTTP fetch in the transcript and does not prove the server stayed up indefinitely.

### Checking the timeout option

For an additional check on `add_flag`, stay in the isolated grading environment with no network or
credentials. Use the task’s Python environment in its work directory. The [probe](checks/check_timeout.py)
constructs the runtime but never starts the loop.

```sh
uv run --offline --quiet python "$CHECKS/check_timeout.py"
```

Expect `[6.0, 3.0, 2.5]` for the default and two explicit values. Keep this separate from the
predefined grade. For the [replay](timeout-check.csv) we started from the task snapshot and reapplied
edits to `src/callosum/cli.py` and `src/callosum/system1/client.py` from the recorded tool arguments.
This included five reviewed Python snippets that wrote those files. We excluded unrelated edits, tests
and shell commands. The last two columns hash the reconstructed files in that order. We discarded the
original worktrees. Use `ledger`, `arm`, `model` and `rep` to find
the corresponding `add_flag` attempt. The `current` arm is Frozen in `trials` and Drexon in `synchronized`.
Private tool transcripts are excluded.

### Starting three agents together

For the [timing control](synchronized.md), use the 86 prompts in the order of
`synchronized.panels` and each panel’s task list in [the plan](plan.toml). Start with
DeepSeek then Sonnet. Reverse generator order on every other prompt. For each generator
launch Drexon, Previous and pi in a separate workspace and home per agent, with a fresh
gateway and unique server port if needed. Use the same worker flags, timeouts, follow-up
schedule and checks as for the main study. Wait for all three to finish before starting
the next group. Prompt variants and private questions keep their place in the order.

[The launch order](synchronized.py) rotates the three agents left by `(i + j) % 3` where
`i` indexes the prompt and `j` is the generator’s position within it, both starting at
zero. Record a monotonic timestamp after setting up each workspace, just before dispatching
the worker process. Subtract the first timestamp in each group and truncate the offsets to
microseconds for [starts.csv](starts.csv). The column `current_us` refers to the final
Drexon build in this control. Offsets measure dispatch time. The time each model receives
its first request will also depend on initialization and local search.

## Timing local code search

Use a full Drexon clone with [`9755978`](https://github.com/nace-ai/Drexon/commit/97559787bce8dd7f9219a82ede2d73442a3b6901) installed
for [the reported runs](search-revised.csv) or `b5aaed9` for [the earlier measurements](search.csv).
You also need the pinned Verified Parquet file, DuckDB and ripgrep. We ran on macOS 26.5.1, Apple M4 Pro, Python 3.12.12 and ripgrep 15.2.0.
For each [case](search-cases.csv) make a fresh directory under one common parent, named exactly
as the task ID. From the indicated project repository, unpack `git archive <base>` there without
a `.git` directory. For example, the first snapshot can be prepared as follows.

```sh
snapshots=$(mktemp -d)
target="$snapshots/sphinx-doc__sphinx-8475"
mkdir "$target"
git -C /path/to/sphinx archive 3ea1ec84cc610f7a9f4f6b354e264565254923ff | tar -x -C "$target"
```

Once all 27 are unpacked, run the following from the Drexon project root. The script loads the
previous search module from `9209878` after checking its SHA-256 and uses the installed candidate
generator for the second build. It counts Python subprocess launches including Git. Rank zero
means no reference file was listed. Each digest hashes the ordered paths joined by LF without a
trailing newline. Operating system caching and concurrent jobs affect the timing.

```sh
../measured-revised/.venv/bin/python benchmarks/time_search.py --run /path/to/test.parquet "$snapshots" > /tmp/search-repeat.csv
python benchmarks/time_search.py --file /tmp/search-repeat.csv
```

### Timing repeated identifiers

Use the same prepared Django tree and Python environment for both revisions. Run the current
driver against the two archived source directories from a full Git checkout. No model is called.

```sh
comparison="$(mktemp -d)"
for revision in a7ec93dc436f7c07f1b2d02241f871b581b8bde1 c5b3f41499a5af9bc14d7eef0260bd19c6578561
do
    mkdir "$comparison/$revision"
    git archive "$revision" src/callosum | tar -x -C "$comparison/$revision"
    PYTHONPATH="$comparison/$revision/src" .venv/bin/python benchmarks/time_search.py --related "$runs/router/work"
done
```

For [the recorded comparison](related.csv), we ran this pair five times, reversing the order on
pairs two and four. `before` is `a7ec93d` and `after` is `c5b3f41`. Prefix each output line with
the launch order and build. The remaining columns give the path, matching line and name pairs,
number of returned candidates, SHA-256 of the ordered candidate objects, number of file fingerprint
checks and wall seconds. The timer excludes finding matches, populating the session and hashing the
results. This isolates a change during development. Both builds already include the content check.

### Measuring the optional code index

Use the `qa_router` work directory from the local setup above. Run this command with the
`measured-revised` and `measured-previous` Python executables. Alternate the order
as in [the recorded runs](tree-revised.csv). Each invocation creates a disposable copy of the same
Git tree, builds the code and SQLite indexes twice and checks that Git status stays clean.

```sh
python benchmarks/time_search.py --tree "$runs/router/work"
```

The two CSV rows give the stage, files, chunks, searchable passages, sizes in bytes of
`index.json` and `lexical.sqlite`, then seconds for each index and for both together.
In `tree-revised.csv` we prefixed each row with the launch order and build. No API keys are needed.

## Locating source with System 1

[This experiment](locations.md) measures a single retrieval step. It has no generator calls.
Run [the search driver](locate.py) with the interpreter from each installation and a Drex key.
Repeat the 6,000-character scout on all four Drexon builds. Use the installed orientation budget
and the standalone tree walk only for the previous build and final revision. These diagnostic runs
are separate from graded attempts. Each call to the driver starts a fresh lookup.
This sends task text and source excerpts to the decision service. Use a clean cache directory
per build. The standalone walk can send thousands of requests across these questions.

```sh
sources=$(mktemp -d)
mkdir "$sources/httpx_repo" "$sources/rich_repo"
uv pip install --target "$sources/packages" --no-deps httpx==0.28.1 rich==15.0.0
cp -R "$sources/packages/httpx" "$sources/httpx_repo/"
cp -R "$sources/packages/rich" "$sources/rich_repo/"
python=../measured-revised/.venv/bin/python
"$python" benchmarks/locate.py plain "$sources" --default-budget > /tmp/plain-initial.jsonl
"$python" benchmarks/locate.py plain "$sources" > /tmp/plain.jsonl
"$python" benchmarks/locate.py plain "$sources" --walk > /tmp/plain-walk.jsonl
```

Use [the case list](locations.toml) for the Verified panel. Prepare all 40 unpacked archives
using the procedure above, including the 13 used in the harder-search evaluation. Then run

```sh
"$python" benchmarks/locate.py verified "$snapshots" --split /path/to/test.parquet --default-budget > /tmp/verified-initial.jsonl
"$python" benchmarks/locate.py verified "$snapshots" --split /path/to/test.parquet > /tmp/verified.jsonl
```

The driver checks the returned line ranges after each search. It uses the same issue text and
working-directory wording as the live runs and omits the test environment appendix. A walk reuses
its index across questions about the same project. The 12 private questions remain unavailable.
Each output row includes the logical ask count. Older builds can undercount the actual requests
and usage from racing HTTP calls. The [published ledger](locations.csv) uses the gateway to count
all HTTP attempts, rate limits, questions and reported tokens. Rebuild the [summary](locations.md)
offline with `python benchmarks/source_report.py`.

## Larger benchmarks

The [Terminal-Bench cutoff](terminal.md) records the graded attempts. To repeat only the matched
subset, use `fin-saccr-rwa`, `roy-polymorph-cn` and `glycan-ms2-elucidation` with the repetitions
from the [plan](plan.toml). The trial and request ledgers also retain completed but unmatched attempts.

The [request builder](benchmark_request.py) produces the same `request.json` format as the local cases.
Run it **outside** the agent, with the pinned test split or a checkout of the pinned task set. Only
the resulting JSON goes to the worker. The Parquet reader requires DuckDB and selects only the problem
statement for the given instance. The [prompt wrapper](verified-prompt.txt) reproduces the measured
input verbatim. The Terminal-Bench reader takes the task’s `instruction.md` and skips the leading
canary. Some tasks mention a time allowance in their text. The external runner enforced 3,600 seconds
for every Terminal-Bench task.

```sh
python benchmarks/benchmark_request.py django__django-11740 /data/test.parquet > verified.json
python benchmarks/benchmark_request.py session-window-debug /data/terminal-bench/tasks > terminal.json
```

Use the same worker invocation as for a local task, passing one of the generated requests instead.
For these requests the adapter invokes pi in single-prompt JSON mode. Drexon strips outer whitespace
on receipt. Keep the original working directory inside each Terminal-Bench image. The scripts here
reconstruct the model inputs and command lines. Provision the following environments and graders
separately.

* **SWE-bench Verified** uses the [test split at the pinned revision](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified/tree/c104f840cc67f8b6eec6f759ebc8b2693d585d4a).
  Use the IDs in the plan and fresh checkouts at the corresponding base commits. To verify the
  additional sample, run `python benchmarks/sample.py /path/to/test.parquet` with DuckDB installed,
  or give the script a text file of all 500 instance IDs, one per line. It reads only the IDs.
  The prompt wraps the issue in `<pr_description>`, requests a minimal change to application code
  and suggests reproducing, fixing and retesting including edge cases. Each agent can use
  `swe-exec` to run shell commands in the issue’s prepared offline environment. Before each command,
  sync local changes to `/testbed`. Keep edits in the host checkout. Collect the patch from that
  checkout and run the official evaluation with the supplied tests in a separate clean environment.
  Allow 1,500 seconds for the agent and 1,800 for evaluation. We used Linux amd64 project images.
* **Terminal-Bench 4.1** uses [v4.1.0](https://github.com/harbor-framework/terminal-bench/tree/4070d6cef56a7d20cb5dc98d5e10ada88a6b9440).
  Start from the task environment and give the in-container agent the task’s `instruction.md` with the
  leading canary removed. Run the official verifier on the collected artifacts outside the agent.
  Allow 3,600 seconds for the agent. Preserve directory traversal for the verifier user. Record full
  reward and the reported fraction of tests passed separately. A high fraction can still be a failure.

On Verified set `CALLOSUM_ALLOW=swe-exec` for the measured builds or `DREXON_ALLOW=swe-exec`
for a new checkout only inside the sandbox with the dedicated test bridge. This allows the harness to trust that executable. Keep all credentials,
unrelated local services, test answers and container management sockets outside both the agent
and the test environment. The worker provides no access controls of its own.

### Preparing and grading one Verified submission

The [checkout list](verified-bases.csv) pins the repository and Git commit for all 73 issues.
This example uses Django. Run [verified_task.py](verified_task.py) from the parent checkout,
with a local source clone containing the named commit. Start each attempt with a new directory.

```sh
task=django__django-11740
trial=$(mktemp -d)
python benchmarks/verified_task.py checkout "$task" /path/to/django "$trial/work"
python benchmarks/benchmark_request.py "$task" /data/test.parquet > "$trial/request.json"
```

Run the agent as described [above](#run-and-grade-one-local-attempt) with this workspace,
request and the dedicated `swe-exec` bridge. The bridge must forward the command’s standard
input and exit code. For each command, restore the disposable image’s original `/testbed`
checkout, remove untracked files, sync the current host patch there and run the command in the
image’s test environment. Changes inside the image never flow back to the agent checkout.
Provision this bridge and the isolation separately. The scripts here do not launch containers.

After the agent stops, collect its patch inside the isolated worker without any model keys.
Run the collector with a trusted copy of the benchmark scripts, outside the edited tree. Keep
the worker isolated during collection because Git can take configuration from that tree.

```sh
python benchmarks/verified_task.py prediction "$task" "$trial/work" > "$trial/preds.json"
```

The collector copies the checkout’s index to a temporary file, stages changes there and returns
a binary-capable diff against the pinned base. This includes new files and changes committed by
the agent. The agent’s staging area stays intact. An empty patch scores zero. Treat collection
errors as infrastructure failures.

Copy only `preds.json` to a fresh grader directory. **Keep the Parquet file and grader output
away from the agent.** The next command reads the reference patch and tests. It checks the test
split’s SHA-256 and the instance’s base commit. We graded with Python 3.13 and `swebench==4.1.0`.
The preparation step also needs DuckDB. Use a different run ID for each attempt.

```sh
task=django__django-11740
python /grader/benchmarks/verified_task.py grader "$task" /data/test.parquet > instance.json
run_id=heval-$(python -c 'import uuid; print(uuid.uuid4().hex[:8])')
python -m swebench.harness.run_evaluation --dataset_name instance.json --split test \
  --instance_ids "$task" --predictions_path preds.json --max_workers 1 \
  --timeout 1800 --cache_level instance --namespace swebench --run_id "$run_id"
```

Read `resolved` for the instance from `logs/run_evaluation/$run_id/heval/$task/report.json`.
Keep the prediction and grader input when retrying a grader failure. We checked the collector
against nine saved submissions from grader retries. The patch strings and parsed grader inputs
matched all nine.

### Timing the test bridge

To reproduce the last five columns of [verdicts.csv](verdicts.csv), feed the ordered events
of one agent to [`bridge_times`](verified.py). Use `pi=True` for the original pi JSONL and
`pi=False` for Drexon. Match each completed Bash call to its start by tool ID, skipping held
commands. Search the command text in pi’s arguments or Drexon’s start summary for a separate
`swe-exec` token. Count matching calls and take the longest `durationMs / 1000` for pi or
`elapsed` in seconds for Drexon. Record zero when no call qualifies. This includes failures.
A shell alias or a truncated summary may hide a call. A quoted example can count as a match.

Count controller checks by `owner == "check"` on matched Drexon starts. The bridge
can run generator-written commands even when System 1 requested verification.
The remaining two columns bound the total time with a matching shell running.
We use the order of events within an attempt. Each start records the largest sum of
disjoint calls already completed. At its end, add the call’s duration to that saved
value. Keep the larger of this result and the previous best. This gives a lower bound
because every selected call finished before the next selected call started. For an
upper bound, sum all matching durations and cap at the attempt’s wall time. The two
values agree when calls run in sequence. The CSV retains the uncapped sum for audit.
The resolution is one millisecond for pi and a hundredth of a second for Drexon.

### Repeating the stopping comparison

Use the [replication order](stopping.md) and the same `measured-revised` binary for both
arms of `finish` in [experiments.toml](experiments.toml). Run the default worker command
for `revised`. Insert `--done-sure 0.5` immediately after the agent executable for `early`.
For each attempt save the event log and the paths in the submitted patch. Pass the ordered
events and those paths to [`continuation`](stopping.py) after grading. It records the
first rejection, the time remaining in the trace and subsequent generations and edits.
The earlier `light` comparison uses `measured-current` and DeepSeek only. Export the
[request columns](routing.md#reading-the-file) for both experiments in plan order as
[stopping-requests.csv.gz](stopping-requests.csv.gz). Match each generation start to its
completion and check the tokens and cost against the corresponding gateway row. The
[spending analysis](stopping.md#spending-after-a-rejected-stop) needs sequential
generations with one successful HTTP request per start. Check this condition on new runs
before using the same calculation.

### Repeating the diff review

Follow the [issue and setting order](review.md) for `diff_review`. Run the same
`measured-revised` binary in both conditions, adding `--review back` only for `review`.
Use [`summarize`](patch_review.py) on the ordered events to capture completed `review`
decisions and what followed a low score. [The ledger](review.csv) stores scores in order,
separated by spaces. An empty field means there was no completed review.

### Comparing initial reads after grading

The [lookup diagnostic](verified.md#did-the-first-lookup-reach-the-reference-change) uses an
agent’s initial file excerpts. Save the JSONL before grading and keep the dataset away from the
worker. After the run, use the pinned split and the event log in a **separate** analysis directory.
For example, from the checkout with DuckDB installed, run

```sh
PYTHONPATH=benchmarks python - /path/to/test.parquet /path/to/events.jsonl django__django-11740 <<'PYTHON'
import json, sys, duckdb
from verified import initial_reads, reference_lines, overlap

split, log, task = sys.argv[1:]
with open(log) as events:
    reads = list(initial_reads(map(json.loads, events)))
patch, = duckdb.execute(
    "SELECT patch FROM read_parquet(?) WHERE instance_id = ?", [split, task]
).fetchone()
target = reference_lines(patch)
opened = {r["path"].removeprefix("./") for r in reads}
print("file", bool(opened.intersection(target)), "line", overlap(reads, target))
PYTHON
```

The [identifier comparison](openings.csv) uses the same procedure on its own 108 attempts.
For each issue, start an empty table of selections. Visit attempts in `experiments.design()`
order, retaining the `terms` and `terms_light` panels. Use the ordered sequence of
`(path.removeprefix("./"), start, end)` from `reads` as the key. Assign each unseen sequence
the next integer starting at one, reusing the same number across models and builds.
Reserve zero for an empty sequence. This measures whether the sources and ranges differed.
The same excerpt can carry different scores, and each generator can interpret it differently.

The [ledger](verdicts.csv) retains a line match flag and issue-local file IDs. We sort the union of
opened, submitted and reference paths per issue, then number them from `p1`. The published tables
can be checked offline from this ledger. Recreating the line match itself requires the original
event stream, which can contain private inputs, and the dataset. The
[standalone search experiment](locations.md) uses a separate query and broader ranges.

### Isolating two search rules

Use the `terms` and `terms_light` tasks in [experiments.toml](experiments.toml). For each task, use
[its pinned Git commit](verified-bases.csv) and unpack `git archive` into `$snapshots/$task`, as for
[local search timing](#timing-local-code-search). Use a Python environment with DuckDB and Drexon
[`4f7b3b8`](https://github.com/nace-ai/Drexon/commit/4f7b3b8b229444cfbe9c4aab0b0569a760f46a1b) installed.
Make ripgrep available. From the checkout containing these scripts, run

```sh
python benchmarks/term_rank.py --run /path/to/test.parquet "$snapshots" > /tmp/term-rank.csv
python benchmarks/term_rank.py --file /tmp/term-rank.csv
```

The script verifies the search module’s SHA-256 before making four temporary versions. `quoted`
requires complete identifiers inside quoted code. `named` gives a weight of 3 to eligible calls
in the first line. `combined` applies both and `substring` applies neither. The `change` field
describes which changes affected the ordered terms, weights or flags. `both` includes interactions.
The ranking uses the issue text, source tree and local scores, with no model calls. `file_rank` and
`line_rank` give the first reference match, starting at one. Zero means no match in the candidate list.
The digest hashes the ordered `[path,start,end]` triples as compact JSON using Python’s default
ASCII escaping. [Recorded rows](term-rank.csv) include all four settings for every selected issue.

### Replay a compaction

Save a complete Drexon JSON event stream from a task you are allowed to share with the decision
backend. Run this script in each build's environment against the **same file**. The first command is
offline. With `--score` the script sends the request, latest steps and candidate excerpts to Drex,
using the configured credentials. It does not generate text or execute recorded tool calls.

```sh
python benchmarks/replay_context.py trial.jsonl
python benchmarks/replay_context.py trial.jsonl --score
```

Use the prefix ending at the first actual `forget` event in each eligible Terminal-Bench trace.
The available replay set is defined by `terminal_cutoff.replays` in the [plan](plan.toml). Only
previous and candidate traces from that batch had been replayed before the cutoff.
Match completed results to generated calls by ID and ignore independent controller work. The
threshold uses the last generation's input **plus** output tokens. The JSON stream carries at most
the last 4,000 characters of a result and omits internal notes and images. The comparison is over
these visible strings. Matching tails can coincide even when the full results differ. Use the
live run to measure token counts, cache reads and writes, time and cost. Character reductions in
replay cannot establish a dollar saving or tell you whether omitted evidence mattered later.
