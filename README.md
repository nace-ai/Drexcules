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
  page first (9 s) and searches again as the index grows: a paper found in a median 11 s, where pi took 27 s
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
medians of 3 runs, DeepSeek V4.1 Flash / Claude Sonnet 5.5; Callosum build 59 (`5fefebc`, 8 Dec 2026), pi on 18 Nov.

| scenario | pi | Callosum |
|---|---|---|
| you ask "how is it going so far?" 7 s into a 30 s test run: time to an answer | 28.4 s / 26.3 s (after the tests end) | **0.4 s / 0.3 s** (System 1's status; the tests keep running) |
| you say "forget the benchmark, stop it, and fix the bug instead" 6 s into a 40 s script: time until the work changes course | 36.8 s / 36.9 s (the script runs out) | **0.3 s / 0.4 s** |
| the tests hang on an infinite loop: time to fixed | not fixed / 129 s | **28 s / 22 s** (System 1 kills the command) |

pi hands a message written mid-work to the model when the running tool returns, so the answer and the change of
course wait for the command. On the hang, Sonnet gave its own command a timeout of 60 or 120 s and fixed the loop
when that ran out. DeepSeek gave none, and pi's shell tool has no limit of its own: all 3 runs waited on the tests
until the evaluation's 600 s limit. Callosum kills the hung tests at its check after 15 s; at the one after 5 s,
System 1 is not yet sure enough.

The same suite has 11 everyday tasks besides, and the larger evaluation is SWE-bench Verified:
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
    Django or sympy, as much as a plain loop's whole run on a SWE-bench task; switch it off there.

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
  Claude Sonnet 5.5 (medium). Callosum's Sonnet calls went through OpenRouter's Anthropic endpoint, at Anthropic's
  price; pi's went to Anthropic.
- **pi runs stock:** no user settings, extensions, skills or context files, and `--no-approve`. Callosum's guard
  stays on and its asks are in the cost. A message written mid-work reaches pi as a steer.
- **Cost is the total:** System 2's bill plus System 1's asks at $0.06 per million input tokens (OpenRouter's
  price for drex; the Nace console reports none).
- **Not side by side.** Every Callosum number below is build 59 (`5fefebc`, main on 8 Dec 2026), run on 8 and 9
  Dec. Every pi number is pi's run of the same tasks from 18 Nov to 3 Dec (each section says which), run then side
  by side with an earlier build and not run again. A provider's speed and its cache drift by the hour, so a
  difference in time is partly the day; cost drifts less, since the prices are the same and only what the cache
  serves moves. Differences are paired over tasks, with 95% bootstrap intervals in brackets.
- **A run with a failed System 1 ask is run again.** The Nace console refuses requests when several sessions ask
  at once. A Callosum run in which that happened is replaced by a rerun at lower concurrency, and each section
  says how many were.
- **Defaults.** Build 59 runs as it installs: code search is on, so where System 1's keyword search is not sure
  it walks the project's tree. SWE-bench also ran with it off (`--no-walk`), as builds 50 and 51 had run it.

### Everyday tasks

Small tasks of the kind people give a coding agent, each checked by a script, 3 runs each, 4 runs at a time:
Callosum on 8 Dec, pi on 18 Nov (beside build 49).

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
| Code tasks (14) | DeepSeek V4.1 Flash | 42/42, 39/42 | 228 s, $0.041 | 875 s, $0.055 | −74% (−88 to +0) | −25% (−36 to −11) |
| | Sonnet 5.5 | 42/42, 42/42 | 173 s, $0.144 | 344 s, $0.201 | −50% (−69 to −9) | −29% (−38 to −19) |
| The 10 of them with no mid-work message and no hang | DeepSeek V4.1 Flash | 30/30, 30/30 | 134 s, $0.033 | 178 s, $0.047 | −25% (−60 to +23) | −31% (−43 to −20) |
| | Sonnet 5.5 | 30/30, 30/30 | 94 s, $0.111 | 129 s, $0.152 | −27% (−53 to +19) | −27% (−39 to −16) |
| Questions about where code is (15) | DeepSeek V4.1 Flash | 45/45, 45/45 | 191 s, $0.079 | 235 s, $0.117 | −19% (−44 to +21) | −32% (−53 to −4) |
| | Sonnet 5.5 | 45/45, 42/45 | 153 s, $0.251 | 127 s, $0.257 | +21% (−16 to +59) | −3% (−16 to +16) |
| More such questions (8) | DeepSeek V4.1 Flash | 24/24, 24/24 | 58 s, $0.029 | 78 s, $0.043 | −26% (−55 to +15) | −33% (−59 to +12) |
| | Sonnet 5.5 | 24/24, 23/24 | 49 s, $0.115 | 68 s, $0.135 | −27% (−58 to +26) | −15% (−46 to +39) |

- **Code tasks: Callosum passes every run, and most of the time it saves is the scenarios
  [above](#what-it-does-that-a-plain-agent-loop-cannot).** pi's three misses are DeepSeek's hang. On the ten tasks
  without a mid-work message or the hang, both pass everything; Callosum's cost is 31% and 27% lower, and its time
  is lower within noise. System 2 takes fewer rounds, 56 against 77 with DeepSeek and 32 against 53 with Sonnet
  over the 14 tasks. System 1's asks take back half of what that saves with DeepSeek ($0.027 + $0.014 against pi's
  $0.055) and a tenth with Sonnet ($0.137 + $0.007 against $0.201).
- **Questions about where code is: the same answers in fewer rounds, at about pi's time.** System 2 took 2.3 rounds a
  question against pi's 6.5 with DeepSeek, and 1.2 against 3.9 with Sonnet. On the questions where the keyword
  search was sure in every run (8 of the 15 with DeepSeek, 10 with Sonnet), Callosum's median was 5.6 s against
  pi's 7.6 s and 4.6 s against 7.8 s. On the others System 1 walked the tree in some runs: 16.4 s against 13.1 s
  and 14.7 s against 8.8 s, and its searches are most of System 1's $0.046 of the $0.079 with DeepSeek. With code
  search off, those go to System 2's own search; this suite has not run that way.
- **Reruns.** 18 of the 498 Callosum runs in these suites and the document suites below had a failed System 1 ask
  (11 of DeepSeek's 249, 7 of Sonnet's; 16 of them had passed anyway). They were run again two at a time, and the 2
  spoiled again one at a time. 14 of the 18 are code-location runs, and a rerun has a quieter console: before
  the reruns, that suite's time against pi read +8% (−26 to +59) with DeepSeek and +42% (−10 to +95) with Sonnet.
- **The questions say "In this repository, ...".** Asked plainly ("where is ... decided?"), pi took them for
  questions about pi and opened its own installed package: in 36 of 45 DeepSeek runs on the first 15 as first
  worded, and in 10 of 36 runs on three others, where it cost pi three misses with Sonnet. Those three were
  reworded the same way and run again on both arms, and all 36 runs passed (Callosum's 18 again on build 59).
- **DeepSeek's cost depends on the hour.** Fireworks served 75% of Callosum's System 2 input from its cache on the
  code tasks, and 63% of pi's on 18 Nov. On an earlier build's suite the same pi runs cost $0.0060 each in the
  morning and $0.0040 in the afternoon, at the same 6.0 rounds: a difference here is partly the day.
- **These suites are not held out.** Earlier builds ran on all of them, and what a walk cost on the code-location
  questions is part of why the search changed. No threshold was set on them: the bar of the search was set on 32
  plain questions and 40 SWE-bench issues that are in no suite on this page.

### SWE-bench Verified

36 tasks of SWE-bench Verified in [harness_eval](https://github.com/nace-ai/harness_eval): each run is a fresh
checkout with a real GitHub issue as the request, graded by the official harness on the project's hidden tests. 24
tasks run once and 12 more run twice, so 48 runs a side; Claude Sonnet 5.5 at medium effort. Callosum ran on 8
and 9 Dec, two tasks at a time, once with code search off (`--no-walk`) and once as it installs, with it on. pi's
numbers are its two runs of the set on 19 and 21 Nov (96 runs, beside builds 50 and 51). No Callosum run had a
failed System 1 ask.

| harness | passed | total $ a run | wall time a run | requests a run | against pi: cost | time |
|---|---|---|---|---|---|---|
| **Callosum**, code search off | 39/48 | 0.0282 | 23.3 s | 4.1 | +4% (−4 to +12) | +20% (+2 to +41) |
| Callosum, code search on (the default) | 41/48 | 0.0337 | 32.3 s | 3.6 | +27% (+13 to +41) | +65% (+45 to +91) |
| pi, 19 and 21 Nov | 79/96 | 0.0271 | 19.6 s | 4.7 | | |

- **With code search off: pi's passes at pi's cost, and slower.** System 2's own bill is 2% lower (−9% to +6%), in
  4.1 requests a run against pi's 4.7, and System 1's asks, $0.0015 a run, cost more than that saves. It took 20%
  longer, about 4 s a task. Beside pi on 19 and 21 Nov, builds 50 and 51 read 12% and 3% cheaper than pi and 2% and
  28% slower; between those runs pi's own bill moved from $0.0280 to $0.0262 a run, so part of what moved since is
  the day. On the 24 tasks run once it read +4% (−7 to +16) in cost and +24% (−2 to +55) in time, on the 12 run
  twice +4% (−7 to +11) and +15% (−3 to +43).
- **With code search on, the walks cost more than they save.** Where the keyword search was not sure, System 1
  walked the tree: in 16 of the 48 runs, about 200 asks each, $0.0061 a run of System 1's $0.0074. Those 16 cost
  74% more than pi's runs of the same tasks and took more than twice as long; the other 32 cost 4% more. It passed
  41 runs against 39 with code search off, within noise. That is why the walk is to be switched off on a large
  project ([above](#how-it-works)). Build 49 walked too, on 18 Nov, and cost 28% more than pi (+4% to +54%) on the
  same tasks.
- **The passes are level.** Four tasks failed on both arms in every run. On `django__django-15916`, where builds 50
  and 51 stopped after one step and passed neither run, build 59 passed three of four and pi two of four;
  `matplotlib__matplotlib-24177` went the other way, two of four against pi's three of four.
- **DeepSeek is not in this table, because it looks the answer up.** With the task's name in its working directory and
  an open network, DeepSeek V4.1 Flash fetched the upstream fix from GitHub (`curl` of the pull request's patch):
  under pi in 22 of 32 runs on build 49's queue, 18 of which got the patch and all of those passed; under Callosum in
  12 of 32, 4 of which got it (in the run opened, System 1's guard had held the call). Sonnet tried it in no run on
  either arm, in any set on this page: every run's log is searched for it. A DeepSeek comparison on this benchmark
  needs a closed network: that run is [below](#swe-bench-verified-deepseek-offline).
- **These tasks are not held out any more.** They had never been run before 15 Nov 2026; since then earlier builds
  have run them, build 49's cost on them is why the search changed, and its failed runs were opened. No threshold was
  set on them: the bar of the search was set on 32 plain questions and 40 other SWE-bench issues. The 13 issues of
  those 40 that the keyword search is not sure of (`dev/light13.txt`) are where the walk shows: run twice each on
  build 59 with code search on, Sonnet passed 21 of 26 against pi's 20 of 26 (22 Nov), at 95% more cost (+61 to
  +134) and 135% more time, with a walk in three runs of four.

### SWE-bench Verified, DeepSeek, offline

The 13 issues above that the keyword search is not sure of (`dev/light13.txt`), twice each, with DeepSeek V4.1 Flash
(the 1017 build, high effort) and the network closed: the agent's commands reach only the model's API, through a
proxy that allows nothing else; the sandbox refuses every other connection, and the task's container has none.
Callosum ran on 9 Dec once through Fireworks and once through OpenRouter, each against pi's run of the same issues
through the same provider (3 Dec and 2 Dec).

| provider | harness | passed | total $ a run | wall time a run | requests | against pi: cost | time |
|---|---|---|---|---|---|---|---|
| Fireworks | **Callosum** | 21/26 | 0.0512 | 141 s | 22.5 | +21% (−8 to +56) | −18% (−37 to +4) |
| | pi, 3 Dec | 21/26 | 0.0422 | 172 s | 37.5 | | |
| OpenRouter | **Callosum** | 20/26 | 0.0355 | 181 s | 24.6 | +75% (+24 to +170) | +32% (−4 to +73) |
| | pi, 2 Dec | 20/26 | 0.0203 | 138 s | 36.2 | | |

- **The same passes as pi in two thirds of its requests, at more cost.** System 2's own bill is a third to a half
  below pi's (−36%, −55 to −12, on Fireworks; −46%, −62 to −26, on OpenRouter). System 1's asks, $0.025 a run,
  more than make up for it, and more than half of that is walks of the tree: these are the issues the keyword search
  is not sure of, and with code search on it walks there. Through OpenRouter DeepSeek costs $0.02 a million input
  tokens, a third of what System 1's asks are priced at, so System 1 is two thirds of Callosum's bill there.
- **No run got a fix from upstream.** 36 of Callosum's 61 runs (reruns counted) tried, and got nothing; with the
  network open on 1 Dec, DeepSeek under pi got the pull request's patch in 17 of 26 runs.
- **How it was run.** Two Callosum runs at a time; pi's runs are those of 2 and 3 Dec, three at a time beside
  earlier builds. 4 of the 26 runs through Fireworks and 5 through OpenRouter had a System 1 ask refused, and were
  run again one at a time.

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
CSV, and invoices. Three suites, 3 runs a task, Callosum on 8 Dec and pi on 18 Nov, measured as
[above](#results-against-pi); time and cost are one pass over the suite.

| suite | System 2 | passed: Callosum, pi | Callosum | pi | time against pi | total cost against pi |
|---|---|---|---|---|---|---|
| Questions and tasks, set 1 (13) | DeepSeek V4.1 Flash | 39/39, 39/39 | 175 s, $0.046 | 213 s, $0.091 | −18% (−38 to +10) | −49% (−59 to −37) |
| | Sonnet 5.5 | 39/39, 39/39 | 126 s, $0.180 | 127 s, $0.355 | −1% (−13 to +11) | −49% (−60 to −35) |
| Questions and tasks, set 2 (14) | DeepSeek V4.1 Flash | 42/42, 42/42 | 159 s, $0.049 | 171 s, $0.091 | −7% (−20 to +9) | −46% (−56 to −35) |
| | Sonnet 5.5 | 42/42, 39/42 | 128 s, $0.181 | 126 s, $0.465 | +1% (−12 to +15) | −61% (−72 to −40) |
| Edits to documents and workbooks (19) | DeepSeek V4.1 Flash | 57/57, 57/57 | 250 s, $0.073 | 259 s, $0.123 | −4% (−17 to +12) | −40% (−50 to −31) |
| | Sonnet 5.5 | 56/57, 57/57 | 181 s, $0.241 | 191 s, $0.352 | −5% (−17 to +6) | −31% (−40 to −22) |

- **A third to three fifths cheaper, at pi's time.** System 2 starts on the right page and takes about 60% of pi's
  rounds on the questions: 62 against 98 and 57 against 96 over the two question sets with DeepSeek, 39 against 58
  and 39 against 63 with Sonnet. System 1's asks are in the cost: $0.016 to $0.020 of DeepSeek's $0.05 a set,
  $0.010 to $0.011 of Sonnet's $0.18. Sonnet takes more rounds than on build 49 (39 and 39 where it took 29 and
  34), which is why its cost rose from $0.16 a set.
- **Callosum's one miss** is a Sonnet run of a budget edit. Its first write hit the Rent row, which it put back;
  the Q4 total it then typed into the workbook's summary was 500 too high (1,048,000 for 1,047,500).
- **pi's three misses,** with Sonnet, are sums over the transactions CSV done in `awk`, whose default output keeps
  six digits: $61,895.80 for $61,895.75, twice, and $76,843.70 for $76,843.69. Callosum's `sql` tool gives the
  cents.
- **Edits are cheaper, and no faster with DeepSeek.** The edit itself is System 2's writing on either loop. What
  Callosum saves is the finding before it and the report after it.
- These suites are not held out: earlier builds ran on all of them.

### A big folder

867 arXiv papers, 3.8 GB of PDFs. Each of 8 questions describes a paper and asks for its file ("which paper in
this folder measures how fast small language models pretrain on the FABRIC research testbed?"); 2 runs each, one
Callosum run at a time, on 8 Dec (pi on 18 Nov). Reading every paper whole takes Callosum's index 217 s; the first
column starts with no index. Cost is one pass over the 8 questions.

| System 2 | Callosum, not indexed before | pi | time against pi | total cost against pi | Callosum, indexed before |
|---|---|---|---|---|---|
| DeepSeek V4.1 Flash | 16/16, median 11.1 s, $0.027 | 16/16, median 93.5 s, $0.089 | −89% (−92 to −83) | −70% (−74 to −65) | 16/16, median 4.7 s |
| Sonnet 5.5 | 16/16, median 11.2 s, $0.153 | 16/16, median 26.6 s, $0.403 | −64% (−71 to −57) | −62% (−76 to −31) | 16/16, median 3.8 s |

The index reads every PDF's first page before any whole (9 s for the 867), and System 1 waits for that pass while
it is seconds away, searches again when it ends and when the index does, and shows System 2 what it found. pi finds
the paper too, by running `pdftotext` and `grep` over the folder for each question (in all 32 of its runs). The
first-pages pass is for papers, where the first page says what a document is about: a folder of long reports whose
answers sit deep inside still waits for the whole index, or for System 2's own reads.

## Limits

- It is not faster than a plain loop at plain coding tasks. On SWE-bench with Sonnet it took 20% longer than pi
  with code search off, about 4 s a task: a move is ~0.4 s on the critical path, and what it saves is System 2's
  rounds and dollars. What it is faster at is you: an answer mid-work, a change of course, a command that hangs.
- On SWE-bench issues code search (on by default) costs more than it saves: System 1 walked the tree in a third of
  the runs, and Callosum cost 27% more than pi and took 65% longer, against +4% and +20% with `--no-walk`.
  [Above](#swe-bench-verified).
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
  as `off_cue` in a run's moves). `look` cuts Python into its definitions with `ast`; a file in any other language is cut into windows
  of lines, so a name is shown by the window that defines it, not by the whole definition.
- Tested on macOS with Claude (Anthropic, and Anthropic's API through OpenRouter) and DeepSeek V4.1 Flash (Fireworks
  and OpenRouter); the OpenAI providers are wired but not evaluated.
- Forgetting (past 80k prompt tokens System 2's old reasoning is not replayed and System 1 puts spent tool output
  away; [design](docs/design.md#forgetting)) halves the prompt on 147 recorded long runs replayed. Live, a forget
  writes the shortened prompt to the cache again, so it saves less than that.
- System 1's asks are billed too: $0.06 per million input tokens on OpenRouter. With Sonnet on SWE-bench that is
  $0.0015 a run with code search off, more than the $0.0004 System 2 saves there, and $0.0074 with it on. With a
  System 2 as cheap as DeepSeek V4.1 Flash the asks are a third of a code task's cost and take back half of the
  saving. [Above](#everyday-tasks).
- The Nace console refuses requests when several sessions ask at once. At four sessions at a time, 18 of 498 local
  runs had an ask that failed; the step is then the fixed one, and 16 of them passed anyway. At two at a time, none
  of the 96 SWE-bench runs with Sonnet did, and 12 of the 78 on the 13 issues where System 1 walks most.
- The guard is a check, not a sandbox. Commands that only read, test or build in the project run directly;
  everything else is judged by System 1 and held only when it is ≥ 0.7 sure the call is risky. A command that names a
  secret file (`.env`, a key, credentials) or a secret-named variable is always judged; what the harness opens itself
  shows a `.env` as the names it sets, and never indexes or searches such files.
- The SWE-bench sample is 36 tasks and 48 runs a side, with one System 2: a difference of one or two passes is
  within noise, and DeepSeek is not measured there ([why](#swe-bench-verified)).
- On tasks graded by hidden tests, System 1 ends the work once the agent's own checks agree. When the checks agree and
  are wrong, a loop that goes on longer does better: on SWE-bench's `django__django-15916` pi took nine steps and
  passed one run of two, where builds 50 and 51 stopped after one step and passed neither. System 1 now ends such
  work only when it is 0.9 sure, and build 59 passed three of its four runs there.
- System 1 can also keep the work going past its end. Where a fix makes an existing test fail because the test
  describes the old behaviour, it takes the failure for work that is left: on two of 13 SWE-bench issues System 2 then
  rewrote the test over several steps, at about three times pi's cost on those issues.
- Two runs of one loop two days apart read 12% and 3% cheaper than pi on SWE-bench, and 2% and 28% slower. A
  difference of that size between two builds, or between arms run days apart as on this page, is noise on 36 tasks.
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
