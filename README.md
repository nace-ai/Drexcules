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

Same System 2, same tools, same tasks. The classic loop is Callosum with System 1 switched off (`--classic`): a
standard agent prompt, a 120 s command timeout, and the run ends when the model replies without a tool call.
Medians; Claude Haiku 5.5 (3 runs per task) / Claude Sonnet 5.5 (2 runs per task).

| scenario | classic loop | Callosum |
|---|---|---|
| user asks "how is it going?" during a 30 s test run: time to an answer | 26.4 s / 27.2 s (after the tests end) | **1.6 s / 1.5 s** (tests keep running) |
| user says "forget the benchmark, fix the bug instead" during a 40 s script: time until it stops | 35.5 s / 36.6 s (the script runs out) | **0.4 s / 0.4 s** |
| tests hang on an infinite loop: time to fixed | 128 s / 129 s (the timeout) | **42.5 s / 23.4 s** (System 1 kills it) |
| four ordinary tasks: pass rate | 12/12 · 8/8 | 12/12 · 8/8 |
| four ordinary tasks: System 2 cost, wall time | baseline | +38% / +19% cost, +2.2 s / +0.7 s per task |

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
- **Speculation.** While System 1 decides a move, System 2's `act` generation has already started; it is kept
  when System 1 says act (most of the time) and cancelled otherwise.

Details, invariants and the code map: [docs/design.md](docs/design.md).

## Results

Measured with a small eval runner kept out of this repo, from frozen commit `7bcdb47`, Nov 13 2026. 40/40 runs
pass in both modes.

| task | what it tests |
|---|---|
| calc_bug, duration, rename, server | ordinary work: fix a bug, implement a function to tests, rename across files, start a server and check it |
| hang | the test suite hangs (an infinite loop in the code under test) |
| status | the user asks "how is it going so far?" 7 s into a 30 s test script |
| steer | the user changes the task 6 s into a 40 s benchmark run |
| add_info | the user adds a requirement ("also accept days") 4 s into the task |

**Claude Haiku 5.5**, 3 runs per task (medians; `answer`: seconds from the user's mid-run message to a reply;
`react`: to the work changing course)

| task | mode | pass | wall s | S2 calls | S2 $ | S1 asks | answer s | react s |
|---|---|---|---|---|---|---|---|---|
| calc_bug | callosum / classic | 3/3 · 3/3 | 4.7 · 4.3 | 5 · 4 | .0008 · .0006 | 4 | | |
| duration | callosum / classic | 3/3 · 3/3 | 6.6 · 5.6 | 5 · 4 | .0010 · .0009 | 4 | | |
| rename | callosum / classic | 3/3 · 3/3 | 10.6 · 4.9 | 5 · 3 | .0012 · .0007 | 6 | | |
| server | callosum / classic | 3/3 · 3/3 | 7.7 · 4.4 | 5 · 2 | .0007 · .0004 | 6 | | |
| hang | callosum / classic | 3/3 · 3/3 | **42.5** · 128.1 | 5 · 5 | .0010 · .0011 | 8 | | |
| status | callosum / classic | 3/3 · 3/3 | 32.6 · 33.4 | 4 · 3 | .0004 · .0004 | 6 | **1.6** · 26.4 | **0.4** · 25.1 |
| steer | callosum / classic | 3/3 · 3/3 | **11.7** · 45.9 | 6 · 5 | .0009 · .0009 | 7 | **5.7** · 39.9 | **0.4** · 35.5 |
| add_info | callosum / classic | 3/3 · 3/3 | 11.1 · 8.8 | 6 · 5 | .0015 · .0014 | 7 | 7.1 · 4.8 | 1.3 · 1.1 |

**Claude Sonnet 5.5**, 2 runs per task

| task | mode | pass | wall s | S2 calls | S2 $ | S1 asks | answer s | react s |
|---|---|---|---|---|---|---|---|---|
| calc_bug | callosum / classic | 2/2 · 2/2 | 6.0 · 6.4 | 5 · 5 | .0115 · .0120 | 4 | | |
| duration | callosum / classic | 2/2 · 2/2 | 5.8 · 4.6 | 4 · 3 | .0126 · .0107 | 4 | | |
| rename | callosum / classic | 2/2 · 2/2 | 5.3 · 4.2 | 4 · 3 | .0099 · .0084 | 4 | | |
| server | callosum / classic | 2/2 · 2/2 | 6.7 · 5.8 | 4 · 3 | .0077 · .0078 | 5 | | |
| hang | callosum / classic | 2/2 · 2/2 | **23.4** · 129.2 | 5 · 5.5 | .0147 · .0151 | 7 | | |
| status | callosum / classic | 2/2 · 2/2 | 33.1 · 34.2 | 4 · 2.5 | .0076 · .0059 | 6 | **1.5** · 27.2 | **0.3** · 25.9 |
| steer | callosum / classic | 2/2 · 2/2 | **11.5** · 46.4 | 5.5 · 4 | .0139 · .0132 | 6 | **5.5** · 40.4 | **0.4** · 36.6 |
| add_info | callosum / classic | 2/2 · 2/2 | 12.6 · 11.4 | 5.5 · 4.5 | .0235 · .0193 | 8 | 8.6 · 5.1 | 1.2 · 1.7 |

**What System 1 decided** (both models; 0.35-0.45 s median per decision, p90 under 0.7 s)

| question | decisions | actions |
|---|---|---|
| move | 151 | act 110, done 41 |
| floor | 15 | steer 6, reply 5, fold 4 |
| watch | 37 | wait 25, kill 5, background 5, wait (no confident answer) 2 |
| guard | 30 | run 30 |

### What we found

- **The gains are all in what System 2 cannot see.** A message that arrives while a command runs, a command that
  hangs, a server that is up and should be left running: System 2 is not generating at those moments, so it cannot
  decide anything about them. System 1 can, and that is where every large difference above comes from (answers in
  1.5 s instead of 26 s, course changes in 0.4 s instead of 36 s, hangs cleared in 23-43 s instead of 128 s).
- **On ordinary single-channel work, System 1's moves ratify what System 2 would do.** Across 151 move decisions it
  chose only `act` and `done`; it never chose `speak` or `ask` on these short tasks, and its runs took the same
  number of System 2 steps as the classic loop's, give or take one. (The exception is server with Haiku, 4 steps
  against 2: Callosum has System 2 start the server in the foreground and lets System 1 background it, where the
  classic prompt has it start, sleep and check with `&` in one call.) So on this evidence, owning the *move* buys nothing on short tasks; owning the
  *events* buys everything. Longer tasks, where an update or a question to the user has real value, are untested.
- **It costs more on short tasks**: +0.7 to +2.2 s per task (a done decision, and guard checks on commands that are
  not plainly safe) and +19% (Sonnet) to +38% (Haiku) System 2 cost on the four ordinary tasks. Most of it is fixed
  per run, not per step: the speculative `act` request dropped when System 1 says done (it re-sends the whole
  context; about a third of the gap), a system prompt ~390 tokens longer, and extra requests where Callosum does
  more (an answer on the side, a server started in the foreground then backgrounded). The tables above count what
  was measured at the time, which left out the dropped speculation; the percentages here add it back, estimated
  as the input cost of the run's final request. Callosum now counts it (`s2_cancelled_cost_usd`).
- **Rename (Haiku) is slower in Callosum by chance, not by System 1**: in 2 of 3 runs System 2 wrote `sed
  's/\bname\b/...'`, a silent no-op on macOS, and had to redo it; System 1 saw the failed check and kept it working
  (act 0.94 and 0.67). An earlier build finished one such run at done 0.55; finishing now needs 0.7.
- **One message was taken badly**: "oh and it should also accept days" is split about evenly between fold and steer
  (0.52 / 0.47). Either is acceptable, and the requirement was met in every run, but it shows how close some calls are.


## Limits

- Tested on macOS with Anthropic models; the OpenAI providers are wired but not evaluated.
- No context compaction yet: a very long session will hit System 2's context limit.
- The guard is a check, not a sandbox. Commands that only read, test or build in the project run directly;
  everything else is judged by System 1 and held only when it is ≥ 0.7 sure the call is risky.
- Eight small tasks are evidence for the full-duplex behaviour, not a benchmark of coding ability.

## Credits

The provider layer (`src/callosum/llm/`) and the System 1 protocol models are adapted from Nace's
`nace-harness` (Apache-2.0). The decision framing and threshold policy follow
[Jev-Interaction](https://github.com/native-bond-lab/Jev-Interaction), which does the same for voice. Related:
[AsyncLM](https://arxiv.org/abs/2412.07017) (Gim et al., 2024) lets an LLM keep generating while its function
calls run and be interrupted when they return; Callosum instead moves the control decisions out of the
generating model.
