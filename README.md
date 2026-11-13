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

## What it does that a classic agent loop cannot

Same System 2, same tools. The classic loop is Callosum with System 1 switched off (`--classic`): a standard agent
prompt, a 120 s command timeout, and the run ends when the model replies without a tool call. Small scripted
scenarios; medians, Claude Haiku 5.5 (3 runs) / Claude Sonnet 5.5 (2 runs).

| scenario | classic loop | Callosum |
|---|---|---|
| user asks "how is it going?" during a 30 s test run: time to an answer | 26.4 s / 27.2 s (after the tests end) | **1.6 s / 1.5 s** (tests keep running) |
| user says "forget the benchmark, fix the bug instead" during a 40 s script: time until it stops | 35.5 s / 36.6 s (the script runs out) | **0.4 s / 0.4 s** |
| tests hang on an infinite loop: time to fixed | 128 s / 129 s (the timeout) | **42.5 s / 23.4 s** (System 1 kills it) |

On real coding tasks (SWE-bench Verified, [below](#swe-bench-verified)) it solves about as many as the classic loop
with the same model, in **a third to a half less time** and at **a quarter to a third less** System 2 cost.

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

Things to try while it works: ask "how is it going?" during a long test run (System 1 picks **reply**: an
answer within seconds, the tests keep running); say "actually, do X instead" (**steer**: the running step stops
and the agent takes your message in now); ask it to start a server (**background**, once the server is up);
give it code that hangs (**kill**, once the output has been silent too long).

## How it works

```
 events ──►  runtime (one asyncio task, one event at a time)  ──►  actions
 user wrote            │                                          start a System 2 generation (act/speak/ask/done)
 System 2 finished     ├─ ask System 1 a typed question            answer the user on the side (forked request)
 tool returned         │  (move / floor / watch / guard)           run, hold, background or kill a command
 command running 5 s+  └─ threshold policy → action or fallback    wait, stop
```

- **Moves become request constraints, not thread edits.** `act` sends `tool_choice: auto` with an `[callosum ·
  act]` cue; `speak`/`ask` send `tool_choice: none` with their cue; `done` asks for the final answer but lets
  System 2 decline by doing what the user asked for and is still missing (twice per request at most); `wait` sends
  nothing. Every tool call
  gets its result before the next assistant message (a placeholder for a backgrounded command, whose real output
  arrives later as a note), and every request ends with a single user message carrying what happened since.
- **Side replies fork.** Your mid-work question is answered from a snapshot of the thread plus each running
  command's output so far; the main thread learns what was said through a note.
- **A threshold dial.** System 1's top choice is taken only when it reaches the threshold (0.5 by default; 0.7
  to finish); otherwise the decision falls back to what the classic loop would do. Above 1, Callosum is the
  classic loop. If the console fails, the same fallback applies: System 1 cannot wedge a session.
- **Speculation.** While System 1 decides a move, System 2's `act` generation has already started. It serves
  act, an unsure System 1 (the act cue leaves the call to System 2) and done (if System 2 answers, that is the
  final answer, with no second generation; if it calls tools, it has declined); it is cancelled only for the
  other moves. A cache breakpoint before the cue keeps a cancelled request cheap.

Details, invariants and the code map: [docs/design.md](docs/design.md).

## SWE-bench Verified

Ten tasks of the SWE-bench Verified fast subset in [harness_eval](https://github.com/nace-ai/harness_eval)
(six repos, from rarely to always solved in earlier runs), each run in a fresh sandboxed checkout and graded by
the official harness on the hidden tests. Claude Haiku 5.5 (medium effort), 2 runs per task and arm, Nov 13 2026,
all four arms on build `6de8c59`; each pair ran side by side. The classic loop is the same build with `--classic`.

| System 2 | loop | passed | total wall time | System 2 cost | System 2 rounds |
|---|---|---|---|---|---|
| thinking on | **Callosum** | 13/20 | **1316 s (−32%)** | **$0.140 (−24%)** | **224 (−30%)** |
| thinking on | classic | 14/20 | 1941 s | $0.185 | 318 |
| thinking off (`--thinking off`) | **Callosum** | 11/20 | **1224 s (−49%)** | **$0.133 (−32%)** | **305 (−24%)** |
| thinking off | classic | 11/20 | 2404 s | $0.194 | 403 |

- **Same results, sooner.** Pass rates are within one task of each other; with 2 runs per task that is noise
  (single tasks swing between rounds). Callosum takes 32-49% less time and spends 24-32% less on System 2, mostly
  because it needs fewer rounds: System 1, not the model, decides when the work is done. Its own decisions
  (~0.35 s each) run while System 2 generates, so they cost almost no time.
- **Turning thinking off slows the classic loop, not Callosum.** Without hidden reasoning the classic loop needs 27%
  more rounds and 24% more time; Callosum is about as fast as with it, as if System 1's decisions stand in for the
  reasoning the model's own loop spends on what to do next.
- **Where it loses.** django-12308, every round: System 1 judges the work finished once the existing tests pass,
  before an edge case (a value JSON cannot encode) is handled; System 2 declines `done` once, then finishes
  without it. Judging "checked" against edge cases nobody listed is the open problem.
- **Not counted:** System 1's own asks (drex on the Nace console, 10-35 per task).

## Limits

- Tested on macOS with Anthropic models; the OpenAI providers are wired but not evaluated.
- No context compaction yet: a very long session will hit System 2's context limit.
- The guard is a check, not a sandbox. Commands that only read, test or build in the project run directly;
  everything else is judged by System 1 and held only when it is ≥ 0.7 sure the call is risky.
- The SWE-bench sample is 10 tasks × 2 runs: a difference of one or two passes is within noise.

## Credits

The provider layer (`src/callosum/llm/`) and the System 1 protocol models are adapted from Nace's
`nace-harness` (Apache-2.0). The decision framing and threshold policy follow
[Jev-Interaction](https://github.com/native-bond-lab/Jev-Interaction), which does the same for voice. Related:
[AsyncLM](https://arxiv.org/abs/2412.07017) (Gim et al., 2024) lets an LLM keep generating while its function
calls run and be interrupted when they return; Callosum instead moves the control decisions out of the
generating model.
