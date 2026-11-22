# Callosum

**A full-duplex coding agent. A small, fast decision model runs the loop; the frontier model only writes.**

![Callosum: the conversation on the left, System 2's work top right, System 1's decisions bottom right](docs/img/demo2.png)

![A real session, in real time: the user asks "how is it going?" while the tests run and adds a wish mid-work](docs/img/duplex.gif)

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
  page first (9 s) and searches again as the index grows: a paper found in a median 12-13 s, where the classic loop
  took 38-104 s. System 2 reads a document by page or tab and queries every spreadsheet and CSV with `sql`.
  [Below](#folders-of-documents-and-data).
- **It tells you where the work stands.** "How is it going?" mid-work gets an answer from the facts (the running
  command and its latest output, what changed so far, the agent's latest note) in ~0.4 s, while the work goes on.

Where the answer is a plain fact, code decides and System 1 is not asked: the work does not end while a file the
request changed no longer parses, it goes on after a call that failed, and a call that failed in the step before is
not run again unchanged. [Rules in code](docs/design.md#rules-in-code).

> **The numbers on this page predate this loop.** They were measured on builds up to 17 Nov 2026, where System 1
> picked the kind of step but its `act` move let System 2 choose every call, searches and file reads included (38%
> of System 2's rounds in 132 recorded SWE-bench runs only searched or read). The loop above, where System 1 does
> the looking and each request asks for one thing, is not measured on a benchmark yet; the tables will be replaced
> when it is. Where the text below says `act`, `--classic`, speculation or `--scout-budget 0`, it describes those
> builds.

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
uv tool install --editable '.[workspace,ocr]'   # or with documents and data: PDFs, Word, workbooks; OCR for scans
export DREX_API_KEY=...              # System 1: a Nace console key (https://console.nace.ai)
export ANTHROPIC_API_KEY=...         # System 2 (or OPENAI_API_KEY with -m openai/...)
```

## Use

```bash
callosum                                  # the TUI, in the current directory
callosum --cwd ~/code/project "the tests fail, find out why and fix it"
callosum -m anthropic/claude-haiku-5-5    # System 2 (default: claude-sonnet-5-5)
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
command line).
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

## Against pi

pi (`@earendil-works/pi-coding-agent`) is a plain agent loop with a short prompt. On the twelve tasks above,
`main`'s build cost more than pi 1.5.2 on the same model and effort: 44% more a run with Sonnet 5.5 and 94% more with
Haiku 5.5, once System 1's own asks are counted (drex at $0.06 per million input tokens, OpenRouter's price; the
Nace console reports none). Most of a short run's dollars were its first prompt, written to the cache: tools, a long
system prompt and the scout's digest. [What changed since](docs/design.md#what-a-run-costs) is a prefix that every
session shares and reads from the cache, a lean tool list, fewer and smaller System 1 asks, an ending System 2 does
not write, an index of documents only when the request is about them, and no code scout.

Side by side with pi in one queue, on 36 SWE-bench Verified tasks that had never been run (15 Nov 2026; builds 38 and
41 with `--scout-budget 0`, the default since). Cost is System 2's bill plus System 1's asks; differences are paired
over tasks, with 95% bootstrap intervals. pi ran with `--no-approve`; Callosum's guard stays on and its asks are in
the cost.

| System 2 | tasks | harness | passed | total $ a run | wall time a run | against pi: cost | time |
|---|---|---|---|---|---|---|---|
| Sonnet 5.5 (medium) | 24, one run each | **Callosum** | 21/24 | **0.0189** | 19.0 s | **−19% (−29 to −9)** | +30% (+8 to +60) |
| | | pi | 21/24 | 0.0233 | 14.6 s | | |
| | 12 more, two runs each | **Callosum** | 19/24 | **0.0252** | 34.0 s | **−21% (−29 to −15)** | +5% (−20 to +35) |
| | | pi | 18/24 | 0.0318 | 32.6 s | | |
| | all 36 | **Callosum** | 40/48 | | | **−20% (−27 to −13)** | +17% (−3 to +39) |
| | | pi | 39/48 | | | | |
| Haiku 5.5 (medium) | 24, one run each | Callosum | 21/24 | 0.0049 | 42.3 s | +6% (−16 to +32) | −2% (−19 to +21) |
| | | pi | 21/24 | 0.0047 | 43.3 s | | |
| | 12 more, two runs each | Callosum | 17/24 | 0.0055 | 69.9 s | −1% (−12 to +16) | −20% (−31 to −4) |
| | | pi | 18/24 | 0.0055 | 86.8 s | | |
| | all 36 | Callosum | 38/48 | | | +3% (−11 to +21) | −11% (−22 to +4) |
| | | pi | 39/48 | | | | |

- **Sonnet: a fifth cheaper than pi, with the same passes, and not faster.** Cheaper on 30 of the 36 tasks. On the
  first 24 a run is typically look, change, check, then System 1's receipt: 3.7 requests against pi's 4.0, 3,896
  tokens written to the cache against 4,557, and 757 tokens of output against 1,033. The time is the check: Callosum
  tells System 2 to check its change, and it runs the project's tests (3-25 s each in these containers); with Sonnet,
  pi mostly changed the file and answered.
- **Haiku: the same cost as pi.** System 2's bill is 16% lower (−27% to −3%) and System 1's asks, $0.0009 a run, take
  that back. System 1's input costs 60% of Haiku's, so one of its asks costs what 10-40% of a Haiku step does: System
  1 pays for itself in dollars where System 2 costs many times what it does, not twice.
- **Leaving the check out did not make Sonnet faster.** With System 2 not told to check its change (two variants, on
  the 12 tasks run twice), wall time against pi was −3% and −5%, both within noise, cost 30% and 10% lower, and 16/24
  and 17/24 passed where the default passed 19/24 and pi 18/24. In 6 of 24 runs System 2 wrote its answer after a
  change alone and System 1, asked whether the work was over, had it go on and check.
- **The code scout buys steps, not dollars**, so it is now off unless asked for (`--scout-budget 7000`). On the
  twelve tasks it saved Sonnet 0.9 and 1.4 steps a run, and its digest and its asks cost more than those steps: +6%
  and +7% in total, +21% with Haiku. Wall time was 18% lower in one round with Sonnet and unchanged in the other.
- **System 1 cannot tell a right change from a wrong one by reading it.** Asked whether the diff fully resolves the
  request, its answer separated passing from failing patches on the twelve tasks (AUC 0.72) and not on the first
  24 of the 36 (0.47). Sending a change it doubted back to System 2 cost 8-27% more than pi and gained no pass.
- The twelve tasks were tuned on and are not in the table. [The rounds on them](docs/design.md#what-a-run-costs).

## Terminal-Bench 4.0

Eight tasks of Terminal-Bench 4.0's fast subset in harness_eval ("fast-8"), Nov 14 2026, one hour per task; the other
tasks of the subset need a GPU or 16 GB. The harness is installed in each task's container, as Harbor and the harness
leaderboard run it, and both loops run the same frozen build. With Claude Haiku, Callosum now passes as many tasks as
the classic loop or more, in less time. With DeepSeek it passes fewer, in a third less time and cost.

**The current build** (`e641cd8`/`d132bb5`) against the classic loop of the same build, run side by side, 2-3 runs a
task:

| System 2 | loop | passed | share of tests passed | time a run | System 2 cost a run |
|---|---|---|---|---|---|
| Claude Haiku 5.5 | **Callosum** | **5/16** | **0.74** | **304 s** | $0.120 |
| | classic | 1/16 | 0.64 | 329 s | $0.099 |
| DeepSeek V4.1 Flash | Callosum | 8/24 | 0.75 | **670 s** | **$0.201** |
| | classic | **10/24** | **0.82** | 1049 s | $0.306 |

- **Haiku:** share of tests +0.11 (−0.01 to +0.25), time −8% (−22% to −1%), System 2 cost +22% a run (its runs that
  went long passed 100k tokens of prompt, where Haiku costs five times as much). Against every classic run of the day
  (48, three builds) the share is +0.03 (−0.03 to +0.11): level, not ahead.
- **DeepSeek:** share of tests −0.07 (−0.12 to −0.02), time −36% (−60% to −19%), cost −34% (−53% to −22%). The gap is
  mostly fin-saccr-rwa. Callosum's DeepSeek checked its workbook against its own Python several times, and System 1
  let it go on (judging the next step a new check two to four times a run), then judged one more pass over the same
  sheet a repeat. The figures agreed with each other and were wrong. Classic's DeepSeek worked 20-31 minutes in all
  (Callosum 4-16), re-derived them and passed, 4 runs of 4. No fact System 1 sees tells consistent-and-right from
  consistent-and-wrong.
- **On 8 other tasks, never looked at while building** (glycan-ms2-elucidation, gsea-proteomics, music-harmony,
  foodstuff-beta-activity, nextjs-performance, mp-checkpoint-consolidation, intrastat-meldung, cad-model; 1 run a
  task, before the scout fix): nothing told the loops apart. Haiku passed 0/8 in all three arms (share of tests 0.46,
  0.46, 0.47), DeepSeek 2/8 (`6005576`), 1/8 (`70cc109`) and 1/8 (classic).

**How it got there.** The first run (build `48e2aa7`) had Callosum at 5/16 and classic at 1/16, but that was classic
stopping on empty steps cut off at the 16k output limit (11 of 32 runs). Fixed in both loops (`0928c9a`, `9f7c7da`),
Callosum then passed fewer than classic (Haiku 5/40 against 8/32, DeepSeek 11/32 against 14/24). What changed since,
each from a failure in these runs:

- **The code scout never ran in a task container** (`e641cd8`). Those containers have neither ripgrep nor git, and the
  scout died on the missing git in every run, so System 2 never got it. It now falls back to plain grep: 0.6 s in the
  mvcc container, with the two files the fix goes in among the parts shown.
- **System 1 ended the work early** (`903278e`, `cd314c4`, `d132bb5`). Callosum stopped at half (DeepSeek) to two
  thirds (Haiku) of the classic loop's steps, and the classic loop's later steps were often new checks (a fuzz test
  after its own tests passed won DeepSeek a task). Headless, once the work has run 30 s, a `done` now waits for
  System 2's next step, which speculation has already started: an answer ends the work; a new check or new work goes
  on; a repeat of a check is dropped; a write or an edit always goes on. Under 30 s, where 92% of local requests reach
  `done`, the wait cost 17-34% of the time and found little, so a quick request still ends at once.
- **System 1 stopped commands that were computing** (`70cc109`, `4a3f21a`). It stopped silent searches after 6-54 s at
  kill 0.50-0.64. The watch now sees each command's processor time: a command waiting on input reads kill 0.95 where it
  read 0.30. Before the classic loop's 120 s timeout, a busy command is stopped only at kill 0.7 or more (a busy
  infinite loop, like the local `hang` task's, looks like a search; 0.7 was set with both in view).
- **System 1 waited on a server** (`76e041b`). It moved a server to the background and then chose to wait for it to
  end, which a server never does: five runs of nextjs-performance sat until the 30-minute hard limit. Now `wait` is a
  move only while a big folder's first pages are seconds away (every local wait was), and nextjs runs take 4-6 min.
- **A broken stream ended the run** (`5abb2c3`): Fireworks closed a connection 154 s into a DeepSeek step. A stream that
  breaks mid-reply is sent again, up to twice, in both loops.

Locally none of these changed passes or time beyond noise (the 14 code tasks and doc5, 3 runs each, both models),
except the `hang` task: with the processor time it ends in 9.5-18 s with Haiku, where it took 18-21 s.

## Folders of documents and data

With `callosum[workspace]` installed, a folder of PDFs, Word files and spreadsheets gets what code gets
([design](docs/design.md#folders-of-documents-and-data)):
- a background index of the folder the request names (else the working directory; never a home folder) in
  `<folder>/.callosum_workspace/`;
- System 1's search of it before System 2's first step: it waits at most 1 s for the index and spends at most 1.5 s
  on System 1 asks;
- `read` by page or tab, and `sql` over every tab, CSV and Parquet file;
- a receipt outside git, from the folder's files before and after.

Two suites, each run 3 times per task and loop. Both use a made-up company drive with no git: 104 files, including
leases and contracts in Word, board minutes and a handbook as PDFs, a scanned memo, a budget workbook, payroll
Parquet, card transactions as CSV, and invoices. Both also ask where code is, over a copy of `nace-harness`.
Numbers come from frozen builds; differences are paired over tasks, with 95% bootstrap intervals.

| suite | System 2 | Callosum | classic | wall time | System 2 cost |
|---|---|---|---|---|---|
| first: 13 document tasks + nace-harness's 15 workspace questions (build `6bb46c4`) | Haiku 5.5 | 75/84, 541 s, $0.112 | 79/84, 754 s, $0.181 | −28% (−37 to −18) | −38% (−47 to −27) |
| | DeepSeek V4.1 Flash | 79/84, 821 s, $0.477 | 83/84, 1400 s, $1.429 | −41% (−54 to −27) | −67% (−77 to −54) |
| fresh: 14 document + 8 code-location tasks, written after the fix (build `b83bfc7`) | Haiku 5.5 | **66/66, 442 s, $0.085** | 66/66, 604 s, $0.141 | **−27% (−39 to −11)** | **−40% (−48 to −28)** |
| | DeepSeek V4.1 Flash | **66/66, 523 s, $0.315** | 66/66, 1121 s, $1.034 | **−53% (−63 to −43)** | **−70% (−80 to −57)** |

- **The first suite found a bug.** Every Callosum miss was System 1 choosing `done` before System 2's first step:
  System 2 then had to answer from the scout's passages with its tools off, and wrote "I'll query the table" as its
  answer. Since `b83bfc7`, `done` is not offered before the first step.
- **The fix was judged on the fresh suite**, written before any build ran on it.
  - The build without the fix missed 9 of 66 runs with Haiku and 5 with DeepSeek: 12 by `done` at the first move,
    and 2 where System 1 ended a DeepSeek spreadsheet edit before the edit was made.
  - The fixed build passed all 66 with both models.
  - The fix costs Haiku some speed: 13% more time than the build without it (−0.4% to +31%).
- **Where it helps most:** answers inside documents or tables, not in a file name.
  - DeepSeek on parental leave, the year's largest transaction, Q2 legal spend and a team's payroll took
    0.23–0.28× classic's time.
  - With Haiku, 6 of the 8 code-location questions took a single System 2 round, where classic took 3–7. System
    1's passages held the answer. Those 6 took 0.31–0.96× classic's time.
- **Where it does not help:** questions that classic answers in about 5 s with one `ls` or `pdftotext`.
  - There, the document search's 1.5–2 s before System 2 starts is the whole difference.
  - Haiku was slower than classic on 5 of the 22 tasks (1.16–1.39×).
- **Spreadsheet edits:** `sql` reads workbooks but cannot write them, and where the machine's Python had no
  spreadsheet library, System 2 unzipped the workbook and edited its XML. Since `d27fa21` the documents' digest names
  the Python that has `openpyxl` (Callosum's own). On 5 workbook edits written for it (3 runs each), Callosum's time
  fell 38% with Haiku and 31% with DeepSeek, and System 2's cost 44% and 36%. But 4 of 30 runs then failed, 2 of them
  because System 1 ended the work before the edit was made.
- **So System 1 now sees what the request has changed** (`48e2aa7`): a move that may end the work lists the files
  changed so far, or says none. Judged on 6 new edit requests (an attendee, an action item, a budget line moved,
  raised or dropped, a vendor's terms), 3 runs each:

  | System 2 | Callosum `48e2aa7` | Callosum `d27fa21` | classic | wall time vs classic | System 2 cost vs classic |
  |---|---|---|---|---|---|
  | Haiku 5.5 | 18/18 | 18/18 | 18/18 | **−42% (−48 to −33)** | −60% |
  | DeepSeek V4.1 Flash | 17/18 | 16/18 | 15/18 | **−55% (−61 to −47)** | −68% |

  The 5 workbook edits then passed 15/15 with both models. The one remaining miss: System 2 went looking for a
  document that said "net 45" instead of making the edit, and System 1 ended the work at 0.6 with nothing changed.
  Two of classic's three misses are the checker's: it wanted the attendee as "Priya Natarajan" and found "Priya
  (Brightline)", and it counted a `.bak` copy System 2 left as a change.
- **And the work does not end on System 1's word while a change asked for is unmade** (`1868661`). At a move that
  may end the work with nothing changed, System 1 is also asked whether the user asked for a change the work has not
  made yet. If it says yes, System 2 goes on, and the work ends on System 2's own answer, as in the classic loop.
  Judged on 8 new requests, each run 3 times, with the build before it running alongside: 7 edits to the vendor
  list, the budget workbook and meeting notes, plus one that needs no change.

  | System 2 | Callosum `1868661` | Callosum `9f7c7da` | classic | wall time vs `9f7c7da` | wall time vs classic | System 2 cost vs classic |
  |---|---|---|---|---|---|---|
  | Haiku 5.5 | 24/24 | 24/24 | 24/24 | −2% (−12 to +7) | **−44% (−55 to −24)** | −59% |
  | DeepSeek V4.1 Flash | **24/24** | 20/24 | 23/24 | −20% (−42 to −3) | **−51% (−59 to −40)** | −63% |

  - It stepped in twice, both with DeepSeek, in the two kinds of run the build before it lost: an edit script that
    failed, and an edit not yet written.
  - Where it did not help: DeepSeek, asked to set a vendor to net 45, still searched the folder for a document saying
    so. Kept going by the check, it then declined to make the edit. Classic does the same.
  - The no-change request passed 6/6. The code tasks and the earlier edit suites did not change beyond noise.
- **Nor does an answer that says the work is not done** (`0d8cb61`). When System 1 ends the work, System 2 writes the
  answer with its tools off. If that answer says the work is not done ("I haven't applied the edit", "let me fix it
  before finalizing"), System 1 says so and System 2 gets its tools back.
  - **Replayed** on 203 past final answers: System 1 marked 58 of the 66 from failed runs unfinished (the other 8 gave
    a wrong answer as if it were right), 2 of the 137 from passed runs, and the Terminal-Bench answer that started it.
    Since `6005576` it also counts an answer that says part of the work still does not work ("it still misses mild
    drift"): on Terminal-Bench answers that ended failed runs, 7 of 17 instead of 4; on the past answers, the same runs.
  - **Run** on doc5, doc3+doc4 and the code tasks, 3 times each, beside the build before it. With DeepSeek, it stepped
    in 3 times, each on an answer that said the edit was not made; all 3 then made it and passed. It never stepped in
    with Haiku or on a passed run. Passes 98/99 vs 95/99 with DeepSeek, 99/99 with Haiku in both, and time and cost
    within noise (−4% (−13 to +6) and −4% (−15 to +8)).
- **Not counted:** System 1's own asks, about 6–7 per run.
- **Code tasks did not get worse.** The [everyday tasks](#everyday-tasks) on build `b83bfc7` pass 42/42 with both
  models. Compared with build `d5df205`, Callosum's time changed by −4% with Haiku (−10% to +1%) and −14% with DeepSeek
  (−28% to +4%).
- **Tried and not built:** Spotlight (`mdfind`) to find "somewhere on this machine". It answers in 0.7–2.1 s, but
  the right folder was 1 of 342 results for "Harbor Street lease".

### A big folder

867 arXiv papers (3.8 GB of PDFs), never indexed before ("cold"). Reading every one whole takes 213 s (2 GB of
memory, a 175 MB index; a rebuild of an unchanged folder takes 0.03 s). Each question describes a paper and asks for
its arXiv ID.
- **Build `48e2aa7` failed it.** On 8 such questions (2 runs each), Callosum passed 6/16 with Haiku and 10/16 with
  DeepSeek, against classic's 16/16. System 2 searched an index that had read 12–200 of the papers, found nothing
  and gave up within 8 s. Classic ran `pdftotext` on every PDF for each question: right, but 30–166 s.
- **Now the index reads every PDF's first page before any whole** (9 s for the 867), and System 1 waits for that
  pass while it is seconds away, searches again when it ends and when the index does, and shows System 2 what it
  found. The work does not end past a search System 2 has not seen. (`e6b56fa`)
- **Judged on 8 new questions about other papers**, picked at random after the change, 2 runs each:

| System 2 | Callosum `0928c9a`, cold | Callosum `48e2aa7`, cold | classic, cold | wall time vs classic | System 2 cost vs classic | Callosum, indexed before |
|---|---|---|---|---|---|---|
| Haiku 5.5 | **16/16**, median 11.8 s | 3/16, 7.9 s | 16/16, 104 s | **−91% (−93 to −87)** | −30% (−43 to −16) | 16/16, 4.2 s |
| DeepSeek V4.1 Flash | **16/16**, median 12.7 s | 14/16, 22.8 s | 16/16, 38 s | **−75% (−86 to −59)** | −69% (−88 to −45) | 16/16, 5.2 s |

- The first-pages pass is for papers, where the first page says what a document is about. A folder of long
  reports whose answers sit deep inside still waits for the whole index, or for System 2's own reads.

## Limits

- The loop where System 1 does the looking and System 2 is asked for one thing at a time is new (17 Nov 2026). It
  has run the local everyday tasks with Haiku and Sonnet and nothing larger: no benchmark number on this page is
  its. What it costs is known in kind, not in size: a move is ~0.4 s on the critical path (the next step is no
  longer started ahead), and a `look` is a round where System 2 names what it needs instead of grepping for it.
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
  away; [design](docs/design.md#forgetting)) is measured on 147 recorded long runs replayed, where it halves the
  prompt, and not yet in live long runs.
- System 1's asks are billed too: $0.06 per million input tokens on OpenRouter, $0.0005-0.0009 a SWE-bench run. With
  a System 2 as cheap as Haiku they cost what they save. [Above](#against-pi).
- The guard is a check, not a sandbox. Commands that only read, test or build in the project run directly;
  everything else is judged by System 1 and held only when it is ≥ 0.7 sure the call is risky.
- The SWE-bench sample is 12 tasks × 2 runs a model: a difference of one or two passes is within noise.
- On long tasks graded by hidden tests (Terminal-Bench), System 1 ends the work once the agent's own checks agree and
  its next step only repeats them. When the checks agree and are wrong, the classic loop's longer search can do
  better: with DeepSeek, Callosum passed 8/24 against 10/24. [Above](#terminal-bench-40).
- Wall-time differences of about 10% between two builds are noise on these suites: two builds that behaved
  identically (the one check between them never fired) came out 9% apart (+1.5% to +17%).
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
