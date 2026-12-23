# Running the benchmark (for coding agents)

The task: measure the README's results again and report how your run compares with the reference run they were
made from (`bench/reference.csv`). [README.md](README.md) says what the benchmark measures; this file says how to run
it and what each step prints.

## Rules

- Work from the repository's root, in a full clone: four everyday tasks are built from a commit in its history.
- Run the scripts as written. Do not change the tasks, checks, prompts, models or time limits. To measure something
  else, see "Your own tasks and models" below, and say in your report what you changed.
- Agents run code from their workspace, and one task runs a test that hangs. The scripts are not a sandbox: use a
  disposable machine or container with no credentials but the two keys below, and nothing private on it.
- Keep `DREX_API_KEY` and `OPENROUTER_API_KEY` in the shell that runs `run.py`. The agents never see them: each
  attempt's agent talks to `bench/meter.py`, which holds the keys.
- Keep the Verified test split and the grader's logs out of the agents' workspaces. `verified/run.py` does.
- A full run costs real money: about $1 for the everyday panel with Sonnet, $0.10 with DeepSeek, and $1.50 for the
  Verified panel, as measured. Ask before spending more than your user allowed.

## Setup

1. Tools: Python 3.12+, [uv](https://docs.astral.sh/uv/), Git, Node 20+ and npm, `lsof`. For Verified, Docker that can
   run `linux/amd64` images.
2. Keys: `DREX_API_KEY` (a Drex console key: sign in at https://console.nace.ai/dashboard and create one under
   **API Keys**) and `OPENROUTER_API_KEY`.
3. The agents, as measured:

   ```sh
   # Drexcules at the measured revision. It predates the renames and installs as `callosum`.
   UV_TOOL_DIR=$PWD/bench/work/tools UV_TOOL_BIN_DIR=$PWD/bench/work/bin uv tool install --python 3.12 \
     "callosum[workspace,ocr,walk] @ git+https://github.com/nace-ai/Drexcules@97559787bce8dd7f9219a82ede2d73442a3b6901"
   # pi 1.5.2, from the lockfile
   (cp bench/pi/package*.json bench/work/ && cd bench/work && npm ci)
   ```

   Expect `bench/work/bin/callosum --help` and `bench/work/node_modules/.bin/pi --version` (`1.5.2`) to work. To
   measure this checkout instead of the measured revision, run `uv sync --all-extras` and use agent `drexcules` with
   `--binary drexcules=$PWD/.venv/bin/drexcules`.
4. For `qa_router` and `qa_csrf`, a full clone of Django: `git clone https://github.com/django/django`. A clone made
   with `--filter` cannot be read offline and fails.

Use one shell for everything below, with:

```sh
AGENTS="--agents callosum pi --binary callosum=$PWD/bench/work/bin/callosum pi=$PWD/bench/work/node_modules/.bin/pi"
```

## Everyday coding

```sh
uv run --with aiohttp==3.14.5 --with httpx==0.28.1 python bench/run.py $AGENTS \
  --models sonnet ds --reps 3 --django ~/src/django --out bench/work/everyday
```

Each attempt prints one line, for example `calc_bug sonnet callosum rep 1: pass, 2.7 s, $0.00656`. Results go to
`bench/work/everyday/results.csv`, and each attempt's workspace, events and metered requests to `attempts/`. An
interrupted run continues where it stopped when you run the same command again. `run.py` stops with an error when the
meter cannot read a request's usage: rerun that attempt rather than count it.

Start with a short run to check the setup: `--tasks calc_bug status --models sonnet --reps 1` (about 3¢). Expect both
agents to pass, and Drexcules's progress reply on `status` within a second where pi's takes about 25 seconds.

## SWE-bench Verified

1. The test split at the pinned revision, kept outside the repository:

   ```sh
   curl -L -o ~/verified/test.parquet \
     https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified/resolve/c104f840cc67f8b6eec6f759ebc8b2693d585d4a/data/test-00000-of-00001.parquet
   shasum -a 256 ~/verified/test.parquet   # a45b1fe4e2f0c8390b2b2938ac83e92ed5979000856808f3679c07812e9e6dcd
   ```

2. Full clones of the repositories in [verified/tasks.csv](verified/tasks.csv), each in a folder named as the
   repository: `~/src/django`, `~/src/pytest`, `~/src/sympy`, `~/src/scikit-learn`, `~/src/astropy`, `~/src/xarray`.
3. Run:

   ```sh
   uv run --with aiohttp==3.14.5 --with httpx==0.28.1 --with duckdb python bench/verified/run.py $AGENTS \
     --split ~/verified/test.parquet --sources ~/src --out bench/work/verified
   ```

For each issue the runner checks out the base commit, pulls the issue's evaluation image, and runs each agent on the
issue with the [prompt](verified/prompt.txt) the reference run used. The agent edits the checkout on the host and runs
commands in the image through [`swe-exec`](verified/swe-exec): before every call it resets `/testbed`, applies the
agent's current changes, and runs the command with no network. The runner then collects the patch and grades it with
the official harness, outside the workspace. The images are about 1 GB each and run under emulation on Apple silicon,
so expect slower attempts there than on an amd64 host.

## Report

```sh
python bench/score.py bench/work/everyday/results.csv bench/work/verified/results.csv
```

It prints your run, then the reference run limited to what you measured. Report both, and for each panel: passes,
total cost and the cost difference, requests, mean seconds and, on everyday coding, the progress reply. Say which
revisions of the agents you ran, the models, the host, and anything that differed from these instructions. Compare
ranges, not single attempts: a pass or a fail on one attempt is within the run-to-run variation.

## Your own tasks and models

- **A task.** Add a `[cases.NAME]` table to tasks.toml with `source`, `prompt`, `check` and optionally `say`
  (`[[seconds, "message"]]`), and the source's files under `[files.SOURCE]`. The check runs in the workspace after
  the agent stops, with `$EVENTS` (the event stream), `$CHECKS` and `$PORT`, and passes on exit zero.
- **A model.** Change the generator's name in `MODELS` in both worker.py and meter.py. The meter forwards only the
  models it names. A Sonnet response without a charge is priced at the rate card in `Request.usd`.
- **Another agent.** Add it to worker.py's `command()` and its environment to `gateway_environment()`, so that its
  model requests go through the meter.
