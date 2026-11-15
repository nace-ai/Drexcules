# Callosum

**A full-duplex coding agent. A small, fast decision model runs the loop; the frontier model only writes.**

![Callosum: the conversation on the left, System 2's work top right, System 1's decisions bottom right](docs/img/demo2.png)

In every coding agent today, the model that writes the code also runs the loop: it decides when to call a tool,
when to answer and when it is done, and the harness is a `while` loop that waits for it. While it works, you wait.
Type "how is it going?" during a test run and you get your answer when the tests end. Say "stop, do X instead"
and the running command finishes first. A command that hangs holds everything until a fixed timeout.

Callosum splits the two jobs, the way a full-duplex voice agent separates *when to speak* from *what to say*:

- **System 1** (Nace's `drex`, ~0.4 s per decision) owns the loop. At every event (System 2 finished a step, a
  tool returned, the user wrote, a command has been running for a while) it answers a typed question with
  calibrated probabilities: *act, speak, ask, wait or finish? Steer, fold in, reply on the side, or stop? Keep
  waiting on this command, background it, or kill it? Is this call safe?*
- **System 2** (Claude, GPT, ...) generates what System 1 asks for: the next tool calls, a reply to the user on
  the side, the final answer. It keeps an ordinary, valid, append-only tool-calling thread, so it works in the
  format it was trained on and its prompt cache keeps working.

Work and conversation are separate channels. You can write at any moment, and System 1 decides what your message
means for the work in flight.

System 1 also does what it can from facts alone, so System 2 spends no round on it:

- **It reads the code first.** For a new request it greps the project for the request's names and words, cuts the
  files it finds into definitions and judges 48 of them at once (~1.5 s); the best go into System 2's first message,
  so System 2 starts where the work is instead of spending its first rounds exploring.
- **It ends a change with a receipt.** When the changed files and the checks run after the last edit already show
  what was done, System 1 writes the final message itself (what changed, which checks passed), with no System 2
  round to say so.
- **It tells you where the work stands.** "How is it going?" mid-work gets an answer from the facts (the running
  command and its latest output, what changed so far, the agent's latest note) in ~0.4 s, while the work goes on.

## What it does that a classic agent loop cannot

Same System 2, same tools. The classic loop is Callosum with System 1 switched off (`--classic`): a standard agent
prompt (which says how a message the user writes mid-work reaches the model), a 120 s command timeout, and the run
ends when the model replies without a tool call. Small scripted scenarios; medians of 3 runs, Claude Haiku 5.5 /
DeepSeek V4.1 Flash; Callosum build `d5df205`, classic `9bf8d29`.

| scenario | classic loop | Callosum |
|---|---|---|
| user asks "how is it going?" during a 30 s test run: time to an answer | 26.6 s / 27.4 s (after the tests end) | **0.4 s / 0.4 s** (System 1's status; the tests keep running) |
| user says "forget the benchmark, fix the bug instead" during a 40 s script: time until it stops | 35.7 s / 37.6 s (the script runs out) | **0.5 s / 0.4 s** |
| tests hang on an infinite loop: time to fixed | 128 s / 134 s (the timeout) | **19 s / 33 s** (System 1 kills it) |

The same suite has 11 everyday tasks besides (questions about Django's code, fix a failing test, add a CLI flag,
write a test, rename, start a server...): [below](#everyday-tasks). On real coding tasks (SWE-bench Verified,
[below](#swe-bench-verified)) it takes a quarter (DeepSeek) to a half (Haiku) less time than the classic loop with the
same model, with passes within noise of it.

## Install

```bash
git clone git@github.com:nace-ai/callosum.git && cd callosum
uv tool install --editable .        # puts `callosum` on your PATH
export DREX_API_KEY=...              # System 1: a Nace console key (https://console.nace.ai)
export ANTHROPIC_API_KEY=...         # System 2 (or OPENAI_API_KEY with -m openai/...)
```

## Use

```bash
callosum                                  # the TUI, in the current directory
callosum --cwd ~/code/project "the tests fail, find out why and fix it"
callosum -m anthropic/claude-haiku-5-5    # System 2 (default: claude-sonnet-5-5)
callosum --classic                        # the baseline: no System 1, the model runs its own loop
callosum -p "fix the bug" --json          # headless, one JSON event per line
callosum -p "run the tests" --say "6:how is it going?"   # headless, with a scripted user message
```

In the TUI, write at any time; `esc` stops the work, `ctrl+t` cycles System 1's threshold (0.5, 0.7, 0.9,
classic), or type `/threshold 0.6` or `/classic`. Sessions are logged to `~/.callosum/sessions/*.jsonl`.

Things to try while it works: ask "how is it going?" during a long test run (System 1 picks **reply** and
answers with the status at once, the tests keep running); say "actually, do X instead" (**steer**: the running step stops
and the agent takes your message in now); ask it to start a server (**background**, once the server is up);
give it code that hangs (**kill**, once the output has been silent too long).

## How it works

```
 events ──►  runtime (one asyncio task, one event at a time)  ──►  actions
 user wrote            │                                          read the code first (the scout)
 System 2 finished     ├─ ask System 1 a typed question            start a System 2 generation (act/speak/ask/done)
 tool returned         │  (move / floor / watch / guard)           answer the user: a status, or System 2 on the side
 command running 5 s+  └─ threshold policy → action or fallback    run, hold, background or kill a command
                                                                   wait, finish with a receipt, stop
```

- **Moves become request constraints, not thread edits.** `act` lets System 2 carry on: the request adds no
  message of its own, so the thread grows exactly as in the model's own loop; `speak`/`ask`/`done` send
  `tool_choice: none` with a cue (`[callosum · done]`: give the final answer); `wait` sends nothing. Every tool call
  gets its result before the next assistant message (a placeholder for a backgrounded command, whose real output
  arrives later as a note), and what happened meanwhile (the user's messages, notes) rides at the end of the
  latest tool result, so System 2 stays in its tool loop and the provider keeps its reasoning and prompt cache.
- **Side replies fork.** Your mid-work question is answered from a snapshot of the thread plus each running
  command's output so far; the main thread learns what was said through a note.
- **A threshold dial.** System 1's top choice is taken only when it reaches the threshold (0.5 by default); otherwise the decision falls back to what the classic loop would do. Above 1, Callosum is the
  classic loop. If the console fails, the same fallback applies: System 1 cannot wedge a session.
- **Speculation.** While System 1 decides a move, System 2's next step has already started. It is kept when
  System 1 says act or is unsure, and cancelled for any other move; a cache breakpoint before the cue keeps a
  cancelled request cheap.

Details, invariants and the code map: [docs/design.md](docs/design.md).

## Everyday tasks

Fourteen small tasks of the kind people give a coding agent, each checked by a script: three questions about
Django's code ("where does Django reject a POST without a CSRF token?"), explaining a module, fixing a failing test,
adding a CLI flag, writing a test, a rename, starting a server, a hanging test run, and the three mid-work messages
above (a progress question, a change of course, an extra requirement). 3 runs each, Nov 14 2026; Callosum build
`d5df205`, classic `9bf8d29`.

| System 2 | loop | passed | total wall time | System 2 cost | System 2 rounds |
|---|---|---|---|---|---|
| Claude Haiku 5.5 | **Callosum** | 42/42 | **695 s (−49%)** | **$0.046 (−15%)** | **162** |
| Claude Haiku 5.5 | classic | 42/42 | 1363 s | $0.054 | 190 |
| DeepSeek V4.1 Flash | **Callosum** | 42/42 | **713 s (−49%)** | **$0.215 (−39%)** | **221** |
| DeepSeek V4.1 Flash | classic | 42/42 | 1387 s | $0.350 | 315 |

Both loops solve every task. Paired over tasks, Callosum's time is 49% lower with either model (95% bootstrap
interval: Haiku −71% to −18%, DeepSeek −71% to −11%); most of it is the mid-work messages and the hang. On the ten
tasks without a mid-work message it is 28% lower with Haiku (−40% to +8%) and 46% lower with DeepSeek (−78% to +1%):
likely, but with ten tasks not significant. One Haiku task (add a CLI flag) took longer because System 2 chose to run
the project's whole test suite twice. (An earlier classic prompt did not say how a mid-work message arrives; Haiku
then ignored the change of course and the extra requirement in 5 of 6 runs. That was the baseline's fault, so the
classic arm was rerun with the prompt fixed.)

## SWE-bench Verified

Twelve tasks of the SWE-bench Verified fast subset in [harness_eval](https://github.com/nace-ai/harness_eval), held
out: none was looked at while building Callosum. Each run is a fresh sandboxed checkout graded by the official
harness on the hidden tests; 2 runs per task and arm, Nov 14 2026, build `a4cc60b` (the commits since change what a
present user sees and two fallbacks, not a headless run). The classic loop is the same build with `--classic`.
Differences are paired over tasks, with 95% bootstrap intervals.

| System 2 | loop | passed | total wall time | System 2 cost | System 2 rounds |
|---|---|---|---|---|---|
| Claude Haiku 5.5 (medium effort) | **Callosum** | **18/24** | **692 s** | **$0.092** | **115** |
| | classic | 15/24 | 1275 s | $0.134 | 262 |
| DeepSeek V4.1 Flash (high effort) | **Callosum** | 21/24 | **1401 s** | **$0.946** | **314** |
| | classic | 23/24 | 1900 s | $1.003 | 492 |

- **Haiku: about half the time.** Wall time −46% (−54% to −30%), System 2 cost −31% (−44% to −21%), rounds −56%;
  passes +12.5 points (0 to +29). Per run, 28 s instead of 53 s: the scout's first message replaces exploration
  (3.8 rounds before the first edit instead of 6.4), and every run ended with System 1's receipt instead of a final
  System 2 round. System 1's own time on the critical path is 11% of the wall time, mostly the scout (~2.4 s).
- **DeepSeek: a quarter less time, the same cost.** Wall time −26% (−42% to −4%), rounds −36%; cost −6% and passes
  −8 points are within noise (−29% to +21%, −25 to +8 points). DeepSeek explores as long with the scout as without
  it (10.5 rounds a run against 10.0); its saving is at the end, where the promise gate and the receipt replace the
  rounds of re-checking and summing up. One task (xarray-7229) cost it more than the classic loop (37 rounds against
  31).
- **Both together** (48 runs a side): wall time −34% (−42% to −27%), rounds −43%, passes +2 points (−10 to +19).
- Earlier rounds on the ten tasks used while building it are not counted here: they were tuned on.
- **Not counted:** System 1's own asks (drex on the Nace console, 10-50 per task).

## Limits

- Tested on macOS with Claude (Anthropic) and DeepSeek V4.1 Flash (Fireworks); the OpenAI providers are wired but
  not evaluated.
- No context compaction yet: a very long session will hit System 2's context limit.
- The guard is a check, not a sandbox. Commands that only read, test or build in the project run directly;
  everything else is judged by System 1 and held only when it is ≥ 0.7 sure the call is risky.
- The SWE-bench sample is 12 tasks × 2 runs a model: a difference of one or two passes is within noise.

## Credits

The provider layer (`src/callosum/llm/`) and the System 1 protocol models are adapted from Nace's
`nace-harness` (Apache-2.0). The decision framing and threshold policy follow
[Jev-Interaction](https://github.com/native-bond-lab/Jev-Interaction), which does the same for voice. Related:
[AsyncLM](https://arxiv.org/abs/2412.07017) (Gim et al., 2024) lets an LLM keep generating while its function
calls run and be interrupted when they return; Callosum instead moves the control decisions out of the
generating model.
