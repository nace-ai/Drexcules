# Callosum

**A full-duplex coding agent. A small, fast decision model runs the loop; the frontier model only writes.**

![A real session, in real time: the conversation on the left, System 2's work top right, System 1's decisions bottom right. The user asks "how is it going?" while the tests run and adds a wish mid-work](assets/duplex.gif)

In every coding agent today, the model that writes the code also runs the loop: it decides when to call a tool,
when to answer and when it is done, and the harness is a `while` loop that waits for it. While it works, you wait.
Type "how is it going?" during a test run and you get your answer when the tests end. Say "stop, do X instead"
and the running command finishes first. A command that hangs holds everything until a fixed timeout.

Callosum splits the two jobs, the way a full-duplex voice agent separates *when to speak* from *what to say*:

- **System 1** (Nace's `drex`, ~0.4 s per decision) owns the loop. At every event (System 2 finished a step, a
  tool returned, the user wrote, a command has been running for a while) it answers a typed question with
  calibrated probabilities: *a change, a command or an answer next; run the check again myself; speak, ask, wait or
  finish? Steer, fold in, reply on the side, or stop? Keep waiting on this command, background it, or kill it? Is
  this call safe?*
- **System 2** (Claude, GPT, ...) writes the one thing System 1 asks for: an edit, a command, a reply to the user.
  It does not search or read files where System 1 can: it says what it needs to see and System 1 finds and opens
  it. Where System 1 is not sure of what it found, System 2 is told so and searches for itself. It keeps an
  ordinary, valid, append-only tool-calling thread, so it works in the format it was trained on and its prompt
  cache keeps working.

Work and conversation are separate channels. You can write at any moment, and System 1 decides what your message
means for the work in flight.

No move hands the loop back. There is no "act" or "carry on": every System 2 request ends on a cue for one thing,
and a System 1 that is unsure still picks the step ([how](#how-it-works)). The steps that need no writing are
System 1's own, so System 2 spends no round on them:

- **It does the looking, where it can.** For a new request about code, System 1's first move is a search by the
  request's words: keywords and BM25, and System 1 judging the best parts in two asks, about a second. What it
  finds goes into System 2's first message. A file the request names by its path is opened outright. After that
  System 2 calls `look` with what it needs (a path, `path:line`, names, or a few words) and System 1 finds it:
  definitions for names, the same search for words. While System 1 is sure of what it found, a shell command of
  System 2's that only searches or prints files is not run. Where it is not sure, System 2 is shown what was
  found, told so, and its own `grep` and `sed -n` run until its next step of the work: there it works as a plain
  agent does, and costs what one costs.
- **It opens what a failure points at.** A test fails: System 1 reads the traceback, opens the frames in your
  project and what the failing line calls, and hands them over with the cue for the fix.
- **It runs the check again.** After a change, the command that failed before it is run again by System 1, with no
  round for System 2 to write it a second time.
- **It ends a change with a receipt.** When the changed files and the checks run after the last edit already show
  what was done, System 1 writes the final message itself (what changed, which checks passed), with no System 2
  round to say so.
- **It reads your documents too.** In a folder of PDFs, Word files and spreadsheets (no git needed), a background
  process indexes their text as System 2 starts; System 1 searches what is indexed and judges the best passages
  within ~1.5 s, so System 2's first step starts on the right page. In a folder of 867 papers it reads every first
  page first (9 s) and searches again as the index grows: a paper found in a median 11-12 s, where pi took 27 s
  with Sonnet and 94 s with DeepSeek. System 2 reads a document by page or tab and queries every spreadsheet and CSV
  with `sql`. [Below](#folders-of-documents-and-data).
- **It tells you where the work stands.** "How is it going?" mid-work gets an answer from the facts (the running
  command and its latest output, what changed so far, the agent's latest note) in ~0.4 s, while the work goes on.

Where the answer is a plain fact, code decides and System 1 is not asked: the work does not end while a file the
request changed no longer parses, it goes on after a call that failed, and a call that failed in the step before is
not run again unchanged. [Rules in code](docs/design.md#rules-in-code).

## What it does that a plain agent loop cannot

Beside pi 1.5.2 (`@earendil-works/pi-coding-agent`), a plain agent loop with a short prompt, on the same System 2
at the same effort ([how everything here was measured](#results-against-pi)). Three small scripted scenarios;
medians of 3 runs, DeepSeek V4.1 Flash / Claude Sonnet 5.5; build 49 (`2bfc114`), 18 Nov 2026.

| scenario | pi | Callosum |
|---|---|---|
| you ask "how is it going so far?" 7 s into a 30 s test run: time to an answer | 28.4 s / 26.3 s (after the tests end) | **0.5 s / 0.4 s** (System 1's status; the tests keep running) |
| you say "forget the benchmark, stop it, and fix the bug instead" 6 s into a 40 s script: time until the work changes course | 36.8 s / 36.9 s (the script runs out) | **0.4 s / 0.4 s** |
| the tests hang on an infinite loop: time to fixed | not fixed / 129 s | **12 s / 21 s** (System 1 kills the command) |

pi hands a message written mid-work to the model when the running tool returns, so the answer and the change of
course wait for the command. On the hang, Sonnet gave its own command a timeout of 60 or 120 s and fixed the loop
when that ran out. DeepSeek gave none, and pi's shell tool has no limit of its own: all 3 runs waited on the tests
until the evaluation's 600 s limit.

The same suite has 11 everyday tasks besides, and the larger evaluations are SWE-bench Verified and Terminal-Bench:
[below](#results-against-pi).

## Install

```bash
git clone git@github.com:nace-ai/callosum.git && cd callosum
uv tool install --editable .        # puts `callosum` on your PATH
uv tool install --editable '.[workspace,ocr]'   # or with documents and data: PDFs, Word, workbooks; OCR for scans
export DREX_API_KEY=...              # System 1: a Nace console key (https://console.nace.ai)
export ANTHROPIC_API_KEY=...         # System 2 (or OPENAI_API_KEY with -m openai/...)
```

## Use

```bash
callosum                                  # the TUI, in the current directory
callosum --cwd ~/code/project "the tests fail, find out why and fix it"
callosum -m fireworks/accounts/fireworks/models/deepseek-v4p1-flash-1017   # System 2 (default: claude-sonnet-5-5)
callosum -p "fix the bug" --json          # headless, one JSON event per line
callosum -p "run the tests" --say "6:how is it going?"   # headless, with a scripted user message
git diff | callosum -p "review this"      # headless, with what is piped in after the task
callosum -c                               # continue the latest session in this folder
callosum -r                               # pick a session to resume (Tab: every folder's)
callosum --session 7e4d93 -p "and now?"   # one by its id (whole or partly) or its journal's path, headless
```

In the TUI, write at any time; `esc` stops the work, `shift+tab` cycles System 2's thinking level, `ctrl+t` cycles
System 1's threshold (0.5, 0.7, 0.9), or type `/threshold 0.6`. `/s1_caps` lists what System 1 can do beyond its
core, each with a short description and whether it is on; Enter on one switches it (code search: `--no-walk` on the
command line; web search: `--no-web-search`). Web search is offered only when `TAVILY_API_KEY` is set;
`/s1_caps web search off` disables it independently of code search. When selected, it sends the current request
(not local files or conversation history) to Tavily, once per request, and shows System 2 up to five source excerpts
with URLs. Excerpts are untrusted evidence, not full-page verification. A basic search costs one Tavily credit,
reported in the `web_search` event separately from the model-dollar totals. Keep it off for confidential requests
and closed-book benchmarks. Missing keys and failed searches never produce invented results.
`/system2` and `/system1` pick the models from what
each provider you have a key for lists, grouped by provider (or set one: `/system2 anthropic/claude-opus-5-5`), `/dark` and `/light` switch the look, `/clear` starts a new session with the same models, `/reload` restarts on the code as it is now and resumes the session, `/help` lists the rest. A command being typed lists the ones it could be above the prompt: ↑ and ↓ pick one, Tab (or Enter, where what is typed is no command yet) takes it. The prompt edits as a text box does: a click puts the cursor, Shift with the arrows or a drag selects, Enter sends and Shift+Enter or Ctrl+J starts a new line, `ctrl+c` copies what is selected or clears it, `ctrl+q` quits. The conversation is
on the left; on the right, System 2's thread as it grows, and under it System 1's view of the same session, with its
decisions and its searches of the code where they happened. Each system has its colour, cyan for System 1 and violet for
System 2: its panel's frame lights up while it is at work, the prompt's frame says what is happening now (whose turn it
is, what is being written or run, for how long), and the mark, a link of a chain for each system, has a light running
round the link of each system at work. Sessions are logged to `~/.callosum/sessions/*.jsonl`, and
whenever one waits for you its state (System 2's thread, System 1's view) is saved beside its log, so that a resumed
session goes on in its own folder with both as they were. The flags are pi's (`-c`, `-r`, `--session`,
`--no-session`); on quit the TUI prints the command that resumes the session, as intern does.

Things to try while it works: ask "how is it going?" during a long test run (System 1 picks **reply** and
answers with the status at once, the tests keep running); say "actually, do X instead" (**steer**: the running step stops
and the agent takes your message in now); ask it to start a server (**background**, once the server is up);
give it code that hangs (**kill**, once the output has been silent too long).

## How it works

```
 events ──►  runtime (one asyncio task, one event at a time)  ──►  actions
 user wrote            │                                          System 1's own: find and open code, run the
 System 2 finished     ├─ ask System 1 a typed question            check again, a status, the receipt
 tool returned         │  (move / floor / watch / guard)           ask System 2 for one thing: edit, run, answer
 command running 5 s+  └─ threshold policy → action                 (or speak, ask, the final answer)
                                                                   run, hold, background or kill a command
                                                                   wait, stop
```

A fix whose failing test is known, with two System 2 rounds (the command and the change):

```
you › check.py fails, fix it
  S1 move  → run
     #1 bash python3 check.py                      ✗ AssertionError
  S1 look  → shop/cart.py apply_coupon             (what the failure points at, and what that line calls)
  S1 move  → edit
     #2 edit shop/cart.py
  S1 move  → check
     #3 bash python3 check.py  [System 1's own]    ✓
  S1 move  → done
agent (done, System 1) › Done. Changed: `shop/cart.py` (M +1 -1). Checks after the last change: ✓ `python3 check.py`
```

- **Moves become cues, not thread edits.** `edit`, `run` and `answer` each close System 2's request with a cue for
  that one thing (`[callosum · edit] Make the change now.`), riding at the end of the latest tool result with what
  happened meanwhile (your messages, notes), so System 2 stays in its tool loop and the provider keeps its reasoning
  and prompt cache. `check` is System 1's own step and sends nothing; `speak`/`ask`/`done` send `tool_choice: none`
  with a cue; `wait` sends nothing. Every tool call gets its result before the next assistant message (a placeholder
  for a backgrounded command, whose real output arrives later as a note). A call System 1 made itself is not in
  System 2's thread: its result arrives as a note.
- **System 2 asks, System 1 looks.** The `look` tool takes what System 2 needs to see; a step that only looked gets
  the same cue again, with no ask of System 1.
- **System 1 searches the code, and knows when it has not found it.** `search` is one of System 1's moves, and
  for a request about code its first; a `look` in words from System 2 is searched the same way. The words are
  searched by keywords and BM25, and System 1 judges the 24 best parts in two asks, about a second and $0.0005.
  Its judgment of the best part is also the judgment of the search:
  - **Sure (0.9 or more):** that is what System 2 gets, and the looking stays System 1's. On questions no
    evaluation here asks, the search was sure for 25 of 32 in plain words and right for 24 of them, and with a
    SWE-bench issue as the request for 27 of 40 and right for 25.
  - **Not sure, or nothing found:** System 2 gets what was found, is told the search was not sure, and its own
    search commands run until its next step that does more than search. A request in your own words often
    shares no word with the code, and there a plain loop's way of finding it is the cheapest that works.
  - **Code search, a capability, on by default** (`--no-walk` or `/s1_caps code search off` switch it off): where it is not sure, System 1 walks
    the project as a tree instead (folders, groups of files, files, their parts), judging one card at a time:
    intern's `decision_code`, copied unchanged. It found the right definition for all 32 of the plain questions
    at 60 asks, $0.003 and 6 s each. On a large project it costs more: 150 to 280 asks, $0.015 and 20 to 60 s on
    Django or sympy, as much as a plain loop's whole run on a SWE-bench task; switch it off there. It walks only
    where the request names nothing the project holds: one that names a function, a class, a file or a traceback's
    frame the project has is left to System 2's own search, which finds that in a step or two.

  ([design](docs/design.md#what-system-1-does-itself)).
- **Side replies fork.** Your mid-work question is answered from a snapshot of the thread plus each running
  command's output so far; the main thread learns what was said through a note.
- **A threshold dial, and no way back to the old loop.** Stopping something takes a sure System 1: ending the
  work, asking you, killing a command or holding a call needs its top choice to reach the threshold (0.5 by
  default). Carrying the work on does not: among the steps of work its likeliest stands. If the console fails, the
  step is a fixed one from the facts (the check after a change, else what was last asked for), never "carry on":
  System 1 cannot wedge a session, and System 2 is not handed the loop.

Details, invariants and the code map: [docs/design.md](docs/design.md).

## Results against pi

pi (`@earendil-works/pi-coding-agent`, version 1.5.2) is a plain agent loop with a short prompt: the model chooses
every call and the harness waits for it. Every number below is Callosum beside pi.

- **The same System 2 at the same effort on both:** DeepSeek V4.1 Flash (the 1017 build on Fireworks, high) and
  Claude Sonnet 5.5 (medium).
- **pi runs stock:** no user settings, extensions, skills or context files, and `--no-approve`. Callosum's guard
  stays on and its asks are in the cost. A message written mid-work reaches pi as a steer.
- **Cost is the total:** System 2's bill plus System 1's asks at $0.06 per million input tokens (OpenRouter's
  price for drex; the Nace console reports none).
- **Side by side:** both arms of a task run at the same time, because a provider's speed and its cache drift by
  the hour. Differences are paired over tasks, with 95% bootstrap intervals in brackets.
- **A run with a failed System 1 ask is run again.** The Nace console refuses requests when several sessions ask
  at once. A Callosum run in which that happened is replaced by a rerun at lower concurrency, and each section
  says how many were.
- **Which build ran what.** The everyday tasks and the document suites ran on build 49 (`2bfc114`, 18 Nov 2026).
  SWE-bench ran on build 50 (`b580971`, 19 Nov) and again on build 51 (`69c7167`, 21 Nov), and Terminal-Bench on build
  51. Builds 50 and 51 are one loop: the two rules that separate them fired in no SWE-bench run. Between build 49 and
  those two, the walk of the project's tree became a capability that was off: where System 1's keyword search is not
  sure, build 49 walked the tree and builds 50 and 51 let System 2 search for itself. Code search is on by default
  again since 21 Nov (`--no-walk` switches it off). So the SWE-bench and Terminal-Bench numbers below were measured
  with it off, and the local suites with build 49's walks; neither has been run again the other way.

### Everyday tasks

Small tasks of the kind people give a coding agent, each checked by a script, 3 runs each, with 4 Callosum and 4
pi runs at a time (build 49):

- **Code tasks (14):** three questions about a codebase ("where does Django reject a POST request that has no CSRF
  token?"), two failing tests to fix, a function to implement, a CLI flag to add, a test to write, a rename, a
  server to start, the hanging test run, and the three mid-work messages (a progress question, a change of course,
  an extra requirement).
- **Questions about where code is (15, and 8 more written later):** asked in plain words over a copy of
  `nace-harness` ("after the agent says it's done, where can it be sent back to double-check its work before the
  run really ends? Name the file and the function.").

Time and cost are one pass over the suite: each task's mean over its runs, summed.

| suite | System 2 | passed: Callosum, pi | Callosum | pi | time against pi | total cost against pi |
|---|---|---|---|---|---|---|
| Code tasks (14) | DeepSeek V4.1 Flash | 42/42, 39/42 | 226 s, $0.045 | 875 s, $0.055 | −74% (−91 to +12) | −19% (−38 to +0) |
| | Sonnet 5.5 | 42/42, 42/42 | 173 s, $0.142 | 344 s, $0.201 | −50% (−69 to −6) | −29% (−41 to −17) |
| The 10 of them with no mid-work message and no hang | DeepSeek V4.1 Flash | 30/30, 30/30 | 155 s, $0.038 | 178 s, $0.047 | −13% (−54 to +47) | −20% (−43 to +3) |
| | Sonnet 5.5 | 30/30, 30/30 | 97 s, $0.113 | 129 s, $0.152 | −25% (−49 to +20) | −26% (−40 to −11) |
| Questions about where code is (15) | DeepSeek V4.1 Flash | 45/45, 45/45 | 279 s, $0.090 | 235 s, $0.117 | +19% (−23 to +85) | −23% (−49 to +17) |
| | Sonnet 5.5 | 45/45, 42/45 | 183 s, $0.239 | 127 s, $0.257 | +44% (−10 to +105) | −7% (−20 to +11) |
| More such questions (8) | DeepSeek V4.1 Flash | 24/24, 24/24 | 73 s, $0.029 | 78 s, $0.043 | −6% (−48 to +32) | −32% (−62 to −2) |
| | Sonnet 5.5 | 24/24, 23/24 | 48 s, $0.113 | 68 s, $0.135 | −29% (−58 to +21) | −16% (−47 to +34) |

- **Code tasks: Callosum passes every run, and most of the time it saves is the scenarios
  [above](#what-it-does-that-a-plain-agent-loop-cannot).** pi's three misses are DeepSeek's hang. On the ten tasks
  without a mid-work message or the hang, both pass everything; Callosum's cost is a fifth to a quarter lower
  (significant with Sonnet), and its time is lower within noise. System 2 takes fewer rounds, 49 against 77 with
  DeepSeek and 30 against 53 with Sonnet over the 14 tasks. System 1's asks take back more than half of what
  that saves with DeepSeek ($0.030 + $0.015 against pi's $0.055) and a tenth with Sonnet ($0.135 + $0.007 against
  $0.201).
- **Questions about where code is: the same answers in fewer rounds, not faster.** System 2 took 1.9 rounds a
  question against pi's 6.5 with DeepSeek, and 1.1 against 3.9 with Sonnet. On the 10 of the 15 questions where
  the keyword search was sure, Callosum's median was 7.0 s against pi's 9.1 s (DeepSeek) and 5.1 s against 7.8 s
  (Sonnet). On the other 5 build 49 walked the tree: 26.6 s against 14.9 s and 19.7 s against 8.8 s, and the walks
  are most of System 1's $0.060 of the $0.090 with DeepSeek. With code search off, those 5 go to System 2's own
  search; this suite has not run that way.
- **Reruns.** 30 of the 498 Callosum runs in these suites and the document suites below had a failed System 1 ask
  (20 of DeepSeek's 249, 10 of Sonnet's; 29 of them had passed anyway). They were run again two at a time, and the 5
  spoiled again one at a time. 25 of the 30 are code-location runs, and a rerun has a quieter console: before
  the reruns, that suite's time against pi read +52% (+2 to +136) with DeepSeek and +68% (+8 to +133) with Sonnet.
- **The questions say "In this repository, ...".** Asked plainly ("where is ... decided?"), pi took them for
  questions about pi and opened its own installed package: in 36 of 45 DeepSeek runs on the first 15 as first
  worded, and in 10 of 36 runs on three others, where it cost pi three misses with Sonnet. Those three were
  reworded the same way and run again on both arms, and all 36 runs passed.
- **DeepSeek's cost depends on the hour.** Fireworks served 62% of Callosum's System 2 input and 63% of pi's from
  its cache on the code tasks. On an earlier build's suite the same pi runs cost $0.0060 each in the morning and
  $0.0040 in the afternoon, at the same 6.0 rounds, which is why the two arms run side by side.
- **These suites are not held out.** Earlier builds ran on all of them, and what a walk cost on the code-location
  questions is part of why the search changed. No threshold was set on them: the bar of the search was set on 32
  plain questions and 40 SWE-bench issues that are in no suite on this page.

### SWE-bench Verified

36 tasks of SWE-bench Verified in [harness_eval](https://github.com/nace-ai/harness_eval): each run is a fresh
checkout with a real GitHub issue as the request, graded by the official harness on the project's hidden tests. 24
tasks run once and 12 more run twice, so 48 runs a side; Claude Sonnet 5.5 at medium effort, two tasks at a time with
a task's two arms side by side, code search off. The whole set ran twice: on 19 Nov 2026 (build 50, `b580971`) and on
21 Nov (build 51, `69c7167`). No Callosum run in either had a failed System 1 ask.

| run | harness | passed | total $ a run | wall time a run | against pi: cost | time |
|---|---|---|---|---|---|---|
| 21 Nov, build 51 | **Callosum** | 39/48 | 0.0255 | 23.9 s | −3% (−12 to +6) | +28% (+14 to +44) |
| | pi | 39/48 | 0.0262 | 18.8 s | | |
| 19 Nov, build 50 | **Callosum** | 39/48 | **0.0246** | 21.1 s | **−12% (−22 to −3)** | +2% (−20 to +24) |
| | pi | 40/48 | 0.0280 | 20.5 s | | |
| both | **Callosum** | 78/96 | 0.0250 | 22.5 s | −8% (−16 to +0) | +14% (−3 to +32) |
| | pi | 79/96 | 0.0271 | 19.6 s | | |

- **The same passes as pi, at pi's cost or a little under, and a few seconds slower.** The two runs are one loop, and
  they read 12% and 3% cheaper than pi, and 2% and 28% slower. Between them pi's own bill moved from $0.0280 to
  $0.0262 a run and Callosum's from $0.0246 to $0.0255: that much is the day. Over both, Callosum cost 8% less (−16%
  to +0%) and took 14% longer (−3% to +32%), about 3 s a task. In the second run the 24 tasks run once read −2% (−10
  to +6) in cost and +32% (+14 to +54) in time at 21 passes each, and the 12 run twice −4% (−24 to +14) and +24% (+1
  to +52) at 18 each.
- **Where it goes.** In the second run System 2's bill is 8% lower (−16% to +1%): 3.4 requests a run against pi's 4.6,
  and 1,000 tokens of output against 1,210. System 1's 8.7 asks a run cost $0.0013 and take back nearly two thirds of
  the $0.0021 that saves (over a quarter in the first run, where it saved $0.0047). The asks are the time as well:
  about 4 s of a 24 s run, of which the move after each step is 1.9 s, the first search 1.5 s and watching commands
  0.6 s. It was cheaper on 23 of the 36 tasks and slower on 28.
- **The saving is not only where System 1's search was sure.** In the first run it was: the search was sure in 30 of
  the 48 runs, which cost 18% less than pi's on the same tasks, and the other 18 cost what pi's did (−2%). In the
  second it was sure in 33, and both groups cost 3% less than pi's. Where it was not sure System 2 was told so and
  searched for itself (23 search commands in the first run, 14 in the second).
- **The passes differ by one run, either way.** Five tasks failed on both arms in every run of both sets. On
  `django__django-15916` pi passed one run of two each time and Callosum none: System 1's search was sure, System 2
  made the change in one step, its own choice of tests passed, and System 1's receipt ended the work. In the first run
  pi took nine steps and got the hidden test once. In the second run `matplotlib__matplotlib-24177` went the other
  way: Callosum passed both runs and pi one.
- **The before: build 49 walked the tree, and lost.** On the same tasks on 18 Nov (`2bfc114`), with the walk as the
  second tier of the search, Callosum passed 39/48 against pi's 40/48, cost 28% more (+4% to +54%) and took 92% longer
  (+54% to +140%). A walk of Django or sympy is 150 to 280 asks, about $0.015 and 20 to 60 s, and pi's whole run on
  such a task costs $0.02 to $0.03. Runs that walked cost twice what pi's did; runs that did not cost 16% less. That
  is why the two runs above have code search off. It is on by default again since, and that default has not been run
  here.
- **DeepSeek is not in this table, because it looks the answer up.** With the task's name in its working directory and
  an open network, DeepSeek V4.1 Flash fetched the upstream fix from GitHub (`curl` of the pull request's patch):
  under pi in 22 of 32 runs on build 49's queue, 18 of which got the patch and all of those passed; under Callosum in
  12 of 32, 4 of which got it (in the run opened, System 1's guard had held the call). Sonnet tried it in no run on
  either arm, in any of the three sets: every run's log is searched for it. A DeepSeek comparison on this benchmark
  needs a closed network: that run is [below](#swe-bench-verified-deepseek-offline).
- **These tasks are not held out any more.** They had never been run before 15 Nov 2026; since then earlier builds
  have run them, build 49's cost on them is why the search changed, and its failed runs were opened. No threshold was
  set on them: the bar of the search was set on 32 plain questions and 40 other SWE-bench issues, and the change was
  tried on 13 further issues before it was merged, where it came out level with pi (+0%, −18% to +30%). Those 13 are
  the issues the keyword search is not sure of. Run twice more on 22 Nov, on main as it stood (`ef5f723`, code search
  off), they read 30% dearer than pi (+1% to +69%) at 21 passes of 26 against 20. pi's bill there was 17% lower than
  on 18 Nov and Callosum's 8% higher, and two issues carry most of the gap: after the fix an existing test fails
  because it describes the old behaviour, System 1 takes the failure for work that is left, and System 2 rewrites the
  test over several steps where pi stops.
- **One grading was redone.** In the first run, with two queues side by side, the official harness's grader crashed
  once listing Docker images while the other queue removed one, and that Callosum run was recorded as failed. Its
  patch, the same bytes as pi's passing one, was graded again by the same harness and passed.

### SWE-bench Verified, DeepSeek, offline

The 13 issues above that the keyword search is not sure of (`dev/light13.txt`), twice each, with DeepSeek V4.1 Flash
(the 1017 build through OpenRouter, high effort) and the network closed: the agent's commands reach only the model's
API, through a proxy that allows nothing else; the sandbox refuses every other connection, and the task's container
has none. Main (`4454c0b`) against System 1 ending unfinished work only at 0.9 (`a84a424`), 2 Dec 2026.

| harness | passed | total $ a run | wall time a run | requests | against pi: cost | time |
|---|---|---|---|---|---|---|
| **Callosum**, ending at 0.9 | **21/26** | 0.0403 | 149 s | 22.2 | +98% (+41 to +200) | +9% (−13 to +37) |
| Callosum, main | 19/26 | 0.0350 | 116 s | 17.7 | +73% (+10 to +183) | −16% (−38 to +15) |
| pi | 20/26 | 0.0203 | 138 s | 35.2 | | |

- **No run got a fix from upstream.** 49 of the 78 runs tried, on every arm, and got nothing; with the network open
  the night before, DeepSeek under pi got the pull request's patch in 17 of 26 runs.
- **The later ending passed two more than main, at 15% more cost (−12 to +51) and 29% more time (+4 to +61).**
  It made 25% more requests. The two are `django__django-11477` and `sympy__sympy-13798`, one run each, where pi
  passed neither.
- **Callosum's cost here is System 1's.** DeepSeek through OpenRouter costs $0.02 a million input tokens, a third of
  what System 1's asks are priced at, so System 1 is three quarters of Callosum's bill. System 2's own cost is half of
  pi's (−49%, −63 to −26).
- **How it was run.** 3 runs at a time, a task's arms side by side. 15 of the 52 Callosum runs had a System 1 ask
  refused (the console refuses requests when several sessions ask at once), most of them one ask; 1 of those failed.

### Terminal-Bench 4.1

16 tasks of Terminal-Bench 4.1 (tag `v4.1.0`), each graded by its hidden tests, with both harnesses installed in the
task's container: build 51 (`69c7167`) beside pi 1.5.2, 21 Nov 2026, code search off. 8 tasks run twice and 8 once, so
24 runs a side for each System 2; four runs at a time, a task's two arms side by side, and a run is stopped at 60
minutes. No Callosum run had a failed System 1 ask.

| System 2 | harness | passed | share of tests passed | total $ a run | wall time a run | against pi: cost | time |
|---|---|---|---|---|---|---|---|
| Claude Sonnet 5.5 | **Callosum** | 5/24 | 0.74 | 0.327 | 308 s | +40% (+13 to +67) | +100% (+14 to +178) |
| | pi | 7/24 | 0.77 | 0.246 | 176 s | | |
| DeepSeek V4.1 Flash | **Callosum** | 5/24 | 0.75 | 0.246 | 884 s | +12% (−33 to +46) | −12% (−32 to −2) |
| | pi | 7/24 | 0.73 | 0.214 | 1,036 s | | |

- **Callosum does worse here: two passes fewer with each model, and 40% more cost with Sonnet.** A task passes only
  when every hidden test does, and most runs of both harnesses miss a few; the share of tests passed is level (0.74
  against 0.77, and 0.75 against 0.73). The difference in passes is within what 24 runs can show (−9 points, −25 to
  +0, with Sonnet; −6, −22 to +9, with DeepSeek). The cost with Sonnet is not. On the 8 tasks run twice Sonnet read
  5/16 against 6/16 at +18% cost (−16 to +32), and on the 8 run once 0/8 against 1/8 at +58% (+18 to +110); DeepSeek
  5/16 against 7/16 at +21% (−39 to +51), and 0/8 against 0/8 at +4% (−45 to +59).
- **A request costs the same in both; the difference is how many, and where a run stops.** With Sonnet a request
  carried 32,700 tokens in and 1,090 out under Callosum, and 33,000 and 1,120 under pi. Callosum made 376 requests
  where pi made 300; with DeepSeek 1,157 where pi made 1,401. System 1's asks are about 5% of a run's time. All 96
  runs were opened to see where the requests went.
- **Sonnet: five tasks carry the loss.** On the other eleven (18 runs a side) the two are level: 4 passes against 5,
  0.81 of the tests against 0.78, cost −6%, time −1%. Of the five:
  - two start from a picture (a part's drawing, a page of music), which build 51 could not show System 2: 28 requests
    against pi's 8 on one, and none of the tests against 0.85 on the other. `look` and `read` show an image as an
    image since. On main a day later (`ef5f723`, 3 runs each) the first cost $0.07 a run, which is pi's cost, against
    build 51's $0.16; the second cost what it had;
  - one ran to the 60-minute limit and failed, where pi passed in 18 minutes: System 2 tried the layouts of a
    checkpoint by brute force, 19 commands of one to ten minutes each, and never opened two of the five source files
    in full, where pi's read all five in its second step. That run is 2,507 s of the 3,170 s by which Callosum's 24
    runs were longer than pi's;
  - one is the spread of a long task from run to run (each harness passed one run of two, and pi's own two took 29 and
    55 requests), and one is not explained.
- **DeepSeek: cheaper where it stops sooner, and that is where the passes go.** System 1's receipt ended 17 of the 24
  runs, at a median of two thirds of pi's requests on the same task: 4 of those passed where pi passed 7, and the four
  it lost ended at 76 requests where pi made 126. Outside two long tasks Callosum cost 25% less, took 25% less time
  and made 34% fewer requests, for 4 passes against 7. On those two it cost 77% more and passed 0.89 of the tests
  against pi's 0.40.
- **Since 2 Dec 2026, System 1 ends work System 2 has not ended only when it is 0.9 sure** (it was 0.5). On four of
  those tasks with DeepSeek, 3 runs each, main passed 4 of 12 and the later ending 7 of 12, where pi passed 8; it
  was 7 of 12 when first tried on 22 Nov too. Those runs made 1.8 times main's requests and cost 87% more (+27 to
  +127), still 12% under pi's cost (−41 to +6) and 22% faster. Four harder tasks passed in none of 8 runs either
  way. On 13 SWE-bench issues with the network closed ([below](#swe-bench-verified-deepseek-offline)) it passed 21
  of 26 where main passed 19 and pi 20, at 15% more cost than main (−12 to +51). Never ending such work (`--done-sure
  1.01`) passed 8 of 12 on 22 Nov at 21% more cost than main; asking System 2 once whether anything is left
  (`--end next`) passed 4, because it says no.
- **How it was run.** Callosum's install in the container was the bare package, without `callosum[workspace]`: `read`
  of a PDF or a workbook failed there in 5 calls, on two tasks. Four Callosum runs (1 with Sonnet, 3 with DeepSeek)
  and four of pi's (all DeepSeek) were stopped at the limit. A stopped run never writes the event that carries System
  1's cost, so in those four it is estimated from their decisions at what a decision cost in the other runs. No run
  fetched a solution from the network: one DeepSeek run under Callosum tried, and got nothing.
- **These tasks are not held out any more.** The 8 run twice had been run and opened on earlier builds; the 8 run once
  had been kept unopened until this run. After it all 96 runs were opened for the reading above.

## Folders of documents and data

With `callosum[workspace]` installed, a folder of PDFs, Word files and spreadsheets gets what code gets
([design](docs/design.md#folders-of-documents-and-data)):
- a background index of the folder the request names (else the working directory; never a home folder) in
  `<folder>/.callosum_workspace/`;
- System 1's search of it before System 2's first step: it waits at most 1 s for the index and spends at most 1.5 s
  on System 1 asks;
- `read` by page or tab, and `sql` over every tab, CSV and Parquet file;
- a receipt outside git, from the folder's files before and after.

Measured beside pi on a made-up company drive with no git: 104 files, among them leases and contracts in Word,
board minutes and a handbook as PDFs, a scanned memo, a budget workbook, payroll as Parquet, card transactions as
CSV, and invoices. Three suites, 3 runs a task, build 49 (`2bfc114`), measured as
[above](#results-against-pi); time and cost are one pass over the suite.

| suite | System 2 | passed: Callosum, pi | Callosum | pi | time against pi | total cost against pi |
|---|---|---|---|---|---|---|
| Questions and tasks, set 1 (13) | DeepSeek V4.1 Flash | 38/39, 39/39 | 139 s, $0.051 | 213 s, $0.091 | −35% (−51 to −12) | −44% (−61 to −22) |
| | Sonnet 5.5 | 39/39, 39/39 | 101 s, $0.159 | 127 s, $0.355 | −21% (−31 to −8) | −55% (−67 to −36) |
| Questions and tasks, set 2 (14) | DeepSeek V4.1 Flash | 42/42, 42/42 | 127 s, $0.047 | 171 s, $0.091 | −26% (−39 to −7) | −49% (−55 to −41) |
| | Sonnet 5.5 | 42/42, 39/42 | 105 s, $0.159 | 126 s, $0.465 | −17% (−30 to −3) | −66% (−76 to −45) |
| Edits to documents and workbooks (19) | DeepSeek V4.1 Flash | 57/57, 57/57 | 238 s, $0.079 | 259 s, $0.123 | −8% (−20 to +4) | −36% (−46 to −23) |
| | Sonnet 5.5 | 57/57, 57/57 | 162 s, $0.233 | 191 s, $0.352 | −15% (−25 to −6) | −34% (−41 to −25) |

- **A third to two thirds cheaper, and a sixth to a third faster on the questions.** System 2 starts on the right
  page and takes about half pi's rounds: 44 against 98 and 43 against 96 over the two question sets with DeepSeek,
  29 against 58 and 34 against 63 with Sonnet. System 1's asks are in the cost: $0.016 to $0.019 of DeepSeek's
  $0.05 a set, $0.013 to $0.014 of Sonnet's $0.16.
- **Callosum's one miss** is a DeepSeek run of a budget edit that also wrote a wrong total into the workbook's
  summary. Its own check printed only the row it had edited, and System 1's receipt ended the work on that check.
- **pi's three misses,** with Sonnet, are sums over the transactions CSV done in `awk`, whose default output keeps
  six digits: $61,895.80 for $61,895.75, twice, and $76,843.70 for $76,843.69. Callosum's `sql` tool gives the
  cents.
- **Edits are cheaper, and no faster with DeepSeek.** The edit itself is System 2's writing on either loop. What
  Callosum saves is the finding before it and the report after it.
- These suites are not held out: earlier builds ran on all of them.

### A big folder

867 arXiv papers, 3.8 GB of PDFs. Each of 8 questions describes a paper and asks for its file ("which paper in
this folder measures how fast small language models pretrain on the FABRIC research testbed?"); 2 runs each, one
Callosum run at a time, build 49. Reading every paper whole takes Callosum's index 217 s; the first column starts
with no index. Cost is one pass over the 8 questions.

| System 2 | Callosum, not indexed before | pi | time against pi | total cost against pi | Callosum, indexed before |
|---|---|---|---|---|---|
| DeepSeek V4.1 Flash | 16/16, median 11.6 s, $0.023 | 16/16, median 93.5 s, $0.089 | −89% (−92 to −83) | −75% (−80 to −70) | 16/16, median 4.4 s |
| Sonnet 5.5 | 16/16, median 11.4 s, $0.098 | 16/16, median 26.6 s, $0.403 | −64% (−72 to −56) | −76% (−84 to −55) | 16/16, median 3.6 s |

The index reads every PDF's first page before any whole (9 s for the 867), and System 1 waits for that pass while
it is seconds away, searches again when it ends and when the index does, and shows System 2 what it found. pi finds
the paper too, by running `pdftotext` and `grep` over the folder for each question (in all 32 of its runs). The
first-pages pass is for papers, where the first page says what a document is about: a folder of long reports whose
answers sit deep inside still waits for the whole index, or for System 2's own reads.

## Limits

- It is not faster than a plain loop at plain coding tasks. On SWE-bench it took pi's time in one run and 28% longer
  in the other, a few seconds a task: a move is ~0.4 s on the critical path, and what it saves is System 2's rounds
  and dollars. What it is faster at is you: an answer mid-work, a change of course, a command that hangs.
- On long tasks graded by hidden tests it does worse than a plain loop. On Terminal-Bench 4.1 it passed 5 of 24 runs
  against pi's 7 with each model, and with Sonnet cost 40% more. [Above](#terminal-bench-41).
- No evaluation here ran the defaults as they are today. The everyday and document suites ran on build 49, with its
  walks of the tree; SWE-bench and Terminal-Bench ran on builds 50 and 51 with code search off, the default then. It
  is on by default since 21 Nov, and neither set has been run again.
- Where System 1's search is sure and wrong, System 2 starts from code that is not the place and has to ask
  again: with an issue as the request that was 2 of the 27 it was sure of.
- With code search on (the default), a walk is 60 to 280 System 1 asks in a few waves. An endpoint that limits an
  account's requests refuses some of them (the Nace console did whenever two or more sessions walked at once, 18
  Nov 2026): the search then gives up within seconds, the keyword search runs instead, and no walk is tried for a
  minute. Its index is a folder
  Callosum writes into what it searches, `.callosum_code/` (`index.json`, 99 MB for Django's 6,500 files, and
  `lexical.sqlite`), kept out of git by its own ignore file: in the working directory when that is a git work tree,
  else in the repository or folder a search runs in, which can be a subfolder of the working directory
  (`notes/.callosum_code/` in a folder of documents). A tool that compares the folder before and after sees added
  files there. (It was `.callosum/` until 18 Nov 2026; a folder left under that name is not used and can be
  deleted.) The packages it is built with (numpy, scipy, networkx, the tree-sitter grammars) are in every install.
- A cue asks and does not force: System 2 can answer an `edit` cue with a command alone, and the call runs (counted
  as `off_cue`: 5 of 40 `edit` cues in the local runs). `look` cuts Python into its definitions with `ast`; a file in any other language is cut into windows
  of lines, so a name is shown by the window that defines it, not by the whole definition.
- Tested on macOS with Claude (Anthropic) and DeepSeek V4.1 Flash (Fireworks); the OpenAI providers are wired but
  not evaluated.
- Forgetting (past 80k prompt tokens System 2's old reasoning is not replayed and System 1 puts spent tool output
  away; [design](docs/design.md#forgetting)) halves the prompt on 147 recorded long runs replayed. In the live long
  runs of Terminal-Bench it cost about what it saved: with Sonnet 4 forgets cost $0.63 in prompt written to the cache
  again and saved $0.58 in prompt read from it, and with DeepSeek 46 cost $0.69 and saved $0.56.
- System 1's asks are billed too: $0.06 per million input tokens on OpenRouter. With Sonnet that is $0.0013 a
  SWE-bench run, between a quarter and two thirds of what System 1 saves there. With a System 2 as cheap as DeepSeek
  V4.1 Flash the asks are a third of a code task's cost and take back more than half of the saving.
  [Above](#everyday-tasks).
- The Nace console refuses requests when several sessions ask at once. At four sessions at a time, 30 of 498 local
  runs had an ask that failed; the step is then the fixed one, and 29 of them passed anyway. At two at a time, none
  of the 96 SWE-bench runs did, nor any of the 48 on Terminal-Bench.
- The guard is a check, not a sandbox. Commands that only read, test or build in the project run directly;
  everything else is judged by System 1 and held only when it is ≥ 0.7 sure the call is risky. A command that names a
  secret file (`.env`, a key, credentials) or a secret-named variable is always judged; what the harness opens itself
  shows a `.env` as the names it sets, and never indexes or searches such files.
- The SWE-bench sample is 36 tasks and 48 runs a side, with one System 2: a difference of one or two passes is
  within noise, and DeepSeek is not measured there ([why](#swe-bench-verified)).
- On tasks graded by hidden tests, System 1 ends the work once the agent's own checks agree. When the checks agree and
  are wrong, a loop that goes on longer does better: on SWE-bench's `django__django-15916` pi took nine steps and
  passed one run of two, where Callosum stopped after one step and passed neither, and on Terminal-Bench System 1
  ended 17 of DeepSeek's 24 runs at a median of two thirds of pi's requests, 4 of which passed where pi passed 7.
  System 1 now ends such work only when it is 0.9 sure, which won passes back (7 of 12 against 4 of 12 on four
  tasks) at 1.8 times the requests there. [Above](#terminal-bench-41).
- System 1 can also keep the work going past its end. Where a fix makes an existing test fail because the test
  describes the old behaviour, it takes the failure for work that is left: on two of 13 SWE-bench issues System 2 then
  rewrote the test over several steps, at about three times pi's cost on those issues.
- Two runs of one loop two days apart read 12% and 3% cheaper than pi on SWE-bench, and 2% and 28% slower. A
  difference of that size between two builds is noise on 36 tasks.
- Indexing writes `.callosum_workspace/` into the folder (ignored by git and by the receipt). PyMuPDF, in
  `callosum[workspace]`, is AGPL.
- System 1 may accept an answer that says it found nothing while a big folder's index is still reading (once in 32
  held-out big-folder runs): the work then ends before the index's last search.
- What a request changed is seen in the working folder only (git, or the folder's files before and after). Changes
  elsewhere (a container, a remote host, a folder outside it, a commit) give no receipt, and System 1 is told
  nothing has changed.

## Credits

The provider layer (`src/callosum/llm/`) and the System 1 protocol models are adapted from Nace's
`nace-harness` (Apache-2.0). The decision framing and threshold policy follow
[Jev-Interaction](https://github.com/native-bond-lab/Jev-Interaction), which does the same for voice. Related:
[AsyncLM](https://arxiv.org/abs/2412.07017) (Gim et al., 2024) lets an LLM keep generating while its function
calls run and be interrupted when they return; Callosum instead moves the control decisions out of the
generating model.
