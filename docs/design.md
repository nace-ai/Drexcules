# Callosum: design

Callosum is a coding agent whose loop belongs to a small, fast decision model (System 1) instead of the frontier
model that writes the code (System 2). It is built for **full duplex**: work and conversation run on separate
channels, the user can write at any moment, and System 1 decides, event by event, what happens next.

## The inversion

In every mainstream coding agent the frontier model owns the loop. It decides when to call a tool, when to answer,
when to stop. The harness is a `while` loop around it that ends when a reply comes back without a tool call. Whoever
writes the content also decides what kind of step comes next and when the work is done.

Callosum splits those two jobs:

| | owns | latency | sees |
|---|---|---|---|
| **System 1** (Nace console `drex`) | *when* and *what kind*: act, speak, ask, wait, finish; keep, background or stop a running command; how to take a message the user wrote mid-work; whether a call is safe | ~0.3 s per decision | a readable rendering of the whole session (`state.py`) |
| **System 2** (Claude, GPT, ...) | *what*: the tool calls and their arguments, the edits, the words | seconds | its own append-only tool-calling thread |

System 1 does not write; System 2 does not schedule. This is what we called **L2** while designing (System 1 owns
the move). L1 (System 1 owns only the clock: timers, background jobs) is the plumbing L2 needs, and it is already in
other agents. L3 (System 2 as a pure text function with no tool-calling thread) would throw away the format System 2
was trained on and the prompt cache, so we did not do it.

## Events, not turns

There are no turns. The runtime (`runtime.py`) is one asyncio task that takes events off a queue, one at a time,
so nothing needs a lock. Generations, tool calls and timers run as tasks of their own and post events back.

| event | System 1 is asked | options |
|---|---|---|
| the work channel is free (a generation or a batch of calls just ended, the user wrote while idle, a background job ended while waiting) | **move** | `act` · `speak` · `ask` · `wait` (only while a background job runs) · `done` |
| the user wrote while the agent was busy | **floor** | `steer` (stop the step, take the message in now) · `fold` (take it in at the next step) · `reply` (answer on the side, work goes on) · `stop` |
| a command has run 5 s, 15 s, 35 s, ... (backoff to 60 s), or printed and then went quiet for 1.5 s (a server that is up) | **watch** | `wait` · `background` (detach it; the work goes on) · `kill` · `update` (tell the user what is taking long) |
| System 2 asked for a call that is not plainly harmless (`guard.py` parses the command, quotes, heredocs and substitutions included: reading, testing, building, writing where the write tool may (the project, the temp dir), curl to localhost and programs in `$CALLOSUM_ALLOW` skip it; arbitrary code such as `python -c`, deleting outside the temp dir, writing elsewhere, pushing or reaching the network is asked) | **guard** | `routine` · `risky` (held if P ≥ 0.7) |

Each question is a typed choice on the console (`decisions.py`). The answer is a probability per option, and a
**threshold policy** (Jev's `ThresholdPolicy`) turns it into an action: the top option if it reaches the threshold,
otherwise the fallback, which is what a classic loop would have done (`auto` for move, `fold` for floor, `wait` for
watch). Finishing has its own, higher bar (0.7): ending a run wrongly costs more than one more step, so an
unsure `done` leaves the call to System 2, which goes on if its last check showed the work is not finished. (In an
eval run, System 1 said done at 0.55 after a `sed` rename that had silently matched nothing; System 2's final answer
itself said the rename had not happened.) The threshold is a dial: at 0.5 System 1 decides most moments; above 1 it decides none and Callosum *is* the
classic loop. Asks are hedged: if an answer has not come back in 1.2 s, an identical request goes out and the first
answer wins (the console usually answers in 0.3-0.5 s, but one slow request should not hold the loop). If the console
fails or times out (6 s), the decision falls back the same way, so System 1 can never wedge a session.

## Puppeting System 2 without breaking its thread

System 2 sees an ordinary tool-calling conversation. It must stay valid for every provider, append-only (so the
prompt cache keeps working), and in the shape System 2 was trained on. System 1's move does not edit the thread; it
becomes a *constraint on the next request*:

| move | System 2 request |
|---|---|
| `act` | `tool_choice: auto` + the cue `[callosum · act]` |
| `speak` / `ask` | `tool_choice: none` + `[callosum · speak]` (etc.) |
| `done` | `tool_choice: auto` + `[callosum · done]`: answer, or decline by doing what the user asked for that is still missing; after two declines in a request, `tool_choice: none` + `[callosum · done · now]` |
| `auto` (fallback) | `tool_choice: auto` + `[callosum · your call]` |
| `wait` | no request |

(`tool_choice: any` would force a call, but Anthropic rejects it while thinking is on, and a forced call when
System 2 knows the work is finished produces a pointless one. `act` asks for calls and lets System 2 say "nothing
left" in one sentence; System 1 sees that and moves to `done`.)

Invariants the runtime keeps (tested in `tests/test_runtime.py`):

1. **Every tool call gets a result before the next assistant message.** A detached command gets a placeholder result
   now (`[callosum] This command is still running, in the background as job #3 ...`) and its real output later, as a
   note. A killed command's result is what it printed plus why it was stopped. A held call gets a refusal.
2. **Every request ends with one user message**, which carries everything that happened since the last request:
   what the user wrote (quoted), harness notes, and System 1's cue. Role alternation stays valid even after a
   text-only `speak`.
3. **Side generations never touch the thread.** A `reply` (the user asked something while a command runs) or an
   `update` forks a snapshot: the thread so far, a provisional result for each running call carrying its output so
   far, and the question. The answer goes to the user at once; the main thread learns of it through a note in its
   next user message ("for your record, nothing to act on: ... you answered ...").

## System 2 may decline `done`

System 1 sees the whole session but does not write the code; System 2 does, and sometimes knows that a step the
user asked for (reproduce the bug, rerun the check, cover edge cases) is still missing when System 1 judges the work
finished. On SWE-bench Verified that cost a task: System 1 said done at 0.79 once the existing tests passed; System
2's own final answer said it had not written the reproduction script the task asked for, and the hidden tests
failed. So `done` lets System 2 decline, and only by doing work: with tool calls, not an argument. Twice per
request; then done is final, so System 1 can still stop a System 2 that would re-check forever. A headless run with
nobody to answer (`-p` without `--say`) does not offer System 1 the `ask` move.

## Speculation

A move decision takes ~0.3-0.5 s. While System 1 decides, Callosum already starts System 2's `act` generation; if
System 1 says `act` (most moments mid-task), the generation is kept and the decision costs no wall time; otherwise
it is cancelled. Nothing else can change the inbox while the decision is pending (one event at a time), so the
speculative request is exactly the one `act` would have sent.

## What System 1 sees

`state.py` renders the session as text (≤ ~60k characters): the user's messages; the work so far, oldest first, with
the newest 24 entries in full and older ones shortened (System 2's step text, each call, each result head and tail,
every decision taken, what was said to the user); and **NOW**, the moment of the question: how many steps since the
request, how long ago the user last heard anything, which jobs run in the background, what System 2's latest step
wrote and called (its own proposal of what comes next is evidence for System 1, not an order), and for a watch, the
command's latest output and how long it has been silent.

## Tools

`bash`, `read`, `write`, `edit` (`tools.py`). Each call is a `Job`: bash runs in its own process group with stdin
closed and streams its output (into a pipe Callosum owns, so a call ends when its shell exits even if it left a
server running in the background holding the pipe); it has no timeout of its own (System 1's watch replaces one; a 30-minute hard limit
remains). Within a batch, mutating calls run in order and read-only ones in parallel. Results are bounded to the
first 8k and last 12k characters. System 2 is told to run everything in the foreground, servers too: System 1 moves
a server to the background once it is up.

## The classic baseline

`--classic` (any threshold above 1) is the control in every comparison: the same System 2, tools and thread, but no
System 1 at all, a standard coding-agent system prompt ("commands time out after 120 seconds; run servers in the
background with `&`"), no cues, a fixed 120 s command timeout, and the loop ends when a reply has no tool call. A
message the user writes mid-work is folded into the next request, which is what today's agents do when you type
while they work.

## Code map

```
src/callosum/
  runtime.py        the event loop: moves, floor, watch, guard, side replies, speculation, the thread invariants
  decisions.py      the four questions and the threshold policy
  state.py          System 1's view of the session
  prompts.py        System 2's system prompts (Callosum, classic), cues and notes
  system2.py        one streaming generation with a given tool_choice
  system1/          the console client (protocol models copied from intern) with timeout, retry, usage
  tools.py          bash/read/write/edit as killable, detachable jobs
  llm/              provider layer copied from intern (Anthropic, OpenAI-compatible, OpenAI Responses), prices
  cli.py            headless (`-p`, `--json`, `--say`) and the TUI
  tui/              Textual app: conversation, System 2's work, System 1's decisions
```
