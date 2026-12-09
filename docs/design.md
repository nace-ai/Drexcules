# Callosum: design

Callosum is a coding agent whose loop belongs to a small, fast decision model (System 1) instead of the frontier
model that writes the code (System 2). It is built for **full duplex**: work and conversation run on separate
channels, the user can write at any moment, and System 1 decides, event by event, what happens next.

The north star: **System 1 owns the agent loop, the steps that need no writing included** (finding and opening code,
running a check again, saying where the work stands and what was done), and **System 2 is called only to write**: a
change, a command, words to the user. Both work from one session, which grows with every step either of them takes.

## The inversion

In every mainstream coding agent the frontier model owns the loop. It decides when to call a tool, when to answer,
when to stop. The harness is a `while` loop around it that ends when a reply comes back without a tool call. Whoever
writes the content also decides what kind of step comes next and when the work is done.

Callosum splits those two jobs:

| | owns | latency | sees |
|---|---|---|---|
| **System 1** (Nace console `drex`) | *the loop*: which step comes next (a change, a command, an answer; speak, ask, wait, finish), and every step that needs no writing: finding and opening code, running a check again, the receipt, the status. Also: keep, background or stop a running command; how to take a message the user wrote mid-work; whether a call is safe | ~0.3 s per decision | a readable rendering of the whole session (`state.py`) |
| **System 2** (Claude, GPT, ...) | *what only it can write*: an edit, a command, words to the user | seconds | its own append-only tool-calling thread |

System 1 does not write. System 2 does not schedule, and it does not look: it has no tool that searches or reads
files ([below](#the-loop-is-system-1s)).

While designing we called the levels L1 to L3. L1 (System 1 owns only the clock: timers, background jobs) is the
plumbing, and other agents have it. L2 (System 1 owns the move) is what Callosum was until 17 Nov 2026, and it had a
hole: its `act` move was a request with `tool_choice: auto` and no cue, so System 2 chose every call, each grep and
each file read included, and a System 1 that said act, act, act was the old loop with a spectator. In 132 recorded
SWE-bench runs, 38% of System 2's rounds and 36% of its time went to rounds that only searched or read. L3 (System 2
as a pure text function with no tool-calling thread) would throw away the format System 2 was trained on and the
prompt cache. Today's loop is L2 with the hole closed: System 2 keeps its thread, but there is no `act`, every
request asks for one thing, and the looking is System 1's.

## Events, not turns

There are no turns. The runtime (`runtime.py`) is one asyncio task that takes events off a queue, one at a time,
so nothing needs a lock. Generations, tool calls and timers run as tasks of their own and post events back.

| event | System 1 is asked | options |
|---|---|---|
| the user wrote a new request while idle, System 2 asked to see something (`look`), or a command failed | the **look**'s questions | is this part of the code where the work is, or what was asked for? (one yes/no per candidate) |
| the work channel is free (a generation or a batch of calls just ended, the user wrote while idle, a background job ended while waiting) | **move**, and with it **finish**, **promise**, **unmade** and **unfinished** | `edit` · `run` · `answer` (System 2 writes one thing) · `check` (System 1 runs the latest check again itself) · `speak` · `ask` · `wait` (only while a big folder's first pages are seconds away) · `done`; finish with a `receipt` or a `compose`d answer?; does System 2's latest step promise more work?; does its answer say it has not found or done what was asked? |
| the user wrote while the agent was busy | **floor**, and with it **status** | `steer` (stop the step, take the message in now) · `fold` (take it in at the next step) · `reply` (answer on the side, work goes on) · `stop`; does the status of the work answer the message? |
| a command has run 5 s, 15 s, 35 s, ... (backoff to 60 s), or printed and then went quiet for 1.5 s (a server that is up) | **watch** | `wait` · `background` (detach it; the work goes on) · `kill` · `update` (tell the user what is taking long) |
| System 2 asked for a call that is not plainly harmless (`abilities/guard/shell.py` parses the command, quotes, heredocs and substitutions included: reading, testing, building, writing where the write tool may (the project, the temp dir), curl to localhost and programs in `$CALLOSUM_ALLOW` skip it; arbitrary code such as `python -c`, deleting outside the temp dir, writing elsewhere, pushing or reaching the network is asked) | **guard** | `routine` · `risky` (held if P ≥ 0.7) |

### The move tree

The move is grouped by purpose rather than one flat contest between eleven actions:

- **gather** → `search` (code), `documents` (local documents/data), `web` (public web)
- **work** → `edit`, `run`, `check`
- **communicate** → `answer`, `speak`, `ask`
- **yield** → `wait`, `done`

The root and each conditional child question are batched in the same ask, alongside the finishing questions.
Existing runtime gates prune unavailable leaves before the questions are built; empty branches disappear and
singletons need no question. A child's probabilities are conditional on its purpose. Multiplying them by the
root probability gives the leaf probabilities used by the existing policy (the highest joint-probability leaf
wins, not necessarily a leaf of the highest-probability branch). In particular, 90% confidence in `done` within
a 30% `yield` branch means 27%, not 90%, at the stopping gate. Missing or invalid branches use the existing
fallback rather than inflating the surviving leaves; partial probability mass is not normalized upward.
Journals retain the leaf distribution and add the chosen
path, which the decision panel shows as, for example, `work → edit`. Older journals still render unchanged.

`abilities/web.py` offers `web` only with `TAVILY_API_KEY` and the web capability enabled (`--no-web-search`
or `/s1_caps web search off` disables it). It searches the current request once, as a cancellable read-only job;
it neither marks a change written nor invokes the change-checking gate. A 25-second deadline and 1 MB response
limit bound retrieval. At most five URL-bearing excerpts reach System 2 as untrusted evidence. Provider errors
and empty results are explicit; no model-generated provider answer is requested. Tavily credits are recorded
separately from model costs. No local files or earlier conversation are sent to the search API.

Each question is a typed choice on the console (`decisions.py`). The answer is a probability per option, and a
**threshold policy** (Jev's `ThresholdPolicy`) turns it into an action: the top option if it reaches the threshold,
otherwise the fallback (`fold` for floor, `wait` for watch). The move has no fallback that hands the loop back:
[below](#the-loop-is-system-1s). The threshold is a dial: the higher it is, the surer System 1 must be to stop a
command, hold a call or end the work. Asks
are hedged: if an answer has not come back in 1.2 s, an identical request goes out and the first
answer wins (the console usually answers in 0.3-0.5 s, but one slow request should not hold the loop). If the console
fails or times out (6 s), the decision falls back the same way, and the move to a fixed step, so System 1 can never
wedge a session.

## Puppeting System 2 without breaking its thread

System 2 sees an ordinary tool-calling conversation. It must stay valid for every provider, append-only (so the
prompt cache keeps working), and in the shape System 2 was trained on. System 1's move does not edit the thread; it
becomes the *cue that closes the next request*. Every request ends on one: System 2 is never asked to carry on.

| move | System 2 request |
|---|---|
| `edit` | tools on, `[callosum · edit] Make the change now.` |
| `run` | tools on, `[callosum · run] Run the command the work needs next.` (after a change no command has run since: `... run its check now.`) |
| `answer` | tools on, `[callosum · answer] Answer the user now, in words. ...` |
| `check` | no request: System 1 runs the command itself |
| `speak` / `ask` | `tool_choice: none` + `[callosum · speak]` (etc.) |
| `done` | no request when a receipt will do; else `tool_choice: none` + `[callosum · done]`: the final answer |
| `wait` | no request |

The tools stay on for a step of the work so that System 2 can say what it needs to see first (`look`), and because
`tool_choice: any` is not an option: Anthropic rejects it while thinking is on, and a forced call when nothing is
left to do produces a pointless one. So the cue asks and does not force. A step without the thing asked for (a
command alone on an `edit` cue) runs like any step and is counted (`off_cue` in a run's moves: 5 of 40 `edit` cues
in the local runs of 17 Nov 2026; a change with its check in one step is on cue); a reply of the single word `done`
says nothing is left, and the ending is System 1's.

Invariants the runtime keeps (tested in `tests/test_runtime.py` and `tests/test_loop.py`):

1. **Every tool call gets a result before the next assistant message.** A detached command gets a placeholder result
   now (`[callosum] This command is still running, in the background as job #3 ...`) and its real output later, as a
   note. A killed command's result is what it printed plus why it was stopped. A held call gets a refusal.
2. **What happened since the last request reaches System 2 without breaking its tool loop.** For a step of the work
   (`edit`, `run`, `answer`, and the `last` cue before a headless run ends), the user's messages, the harness's notes
   and the cue ride at the end of the latest tool result, so the thread is the one a plain loop would have: a new
   user turn makes Anthropic and DeepSeek drop the turn's reasoning, and with it the prompt cache from there on.
   Where the thread does not end on a tool result (the first request, after a text-only step) they are a user turn. A
   cue for words alone (`speak`, `ask`, `done`) is always a user message of its own (inside a tool result, Claude
   sometimes ended its turn without a word). An answer that comes back empty, even when asked again, is no answer:
   the work goes on.
3. **Side generations never touch the thread.** A `reply` (the user asked something while a command runs, and
   System 1's status would not answer it) forks a snapshot: the thread so far, a provisional result for each running
   call carrying its output so far, and the question. The answer goes to the user at once; the main thread learns of
   it through a note in its next request ("for your record, nothing to act on: ... you answered ...").
4. **A step cut off at the output limit is not an answer.** Long thinking or a file written whole
   in one call can run past the limit: the step comes back with no call and no text. System 2 is told that nothing in
   it ran, to act on what it has worked out and to write long files in parts, and the work may not end before it has
   seen that. (On Terminal-Bench at a 16k limit, 11 of 32 runs had such a step: DeepSeek after 52-73k characters of
   reasoning, Claude inside a call. A plain loop takes the empty step for its answer and stops. One Claude run
   died on an HTTP 400: the replayed reply was its thinking alone and carried the cache mark, which the API refuses on
   a thinking block. The mark now goes on the last block that is not thinking, and the limit is 32k, Claude Code's.)
5. **A call of System 1's own is not in System 2's thread.** No call of System 2's asked for it, so no result of it
   may stand there. What it found reaches System 2 as a note in the next request (`[callosum] After your change the
   harness ran ... again`, `[callosum] Opened for you: ...`), and System 1 sees it in its own state as any other
   step.

A headless run with nobody there (`-p` without `--say`) does not offer System 1 the `ask`, `speak` or `update`
moves.

## The loop is System 1's

Three things keep the loop from sliding back to System 2.

**No move hands it over.** The moves that carry the work on are typed: `edit`, `run`, `answer`, and `check` and
`search`, which are System 1's own. There is no `act` and no `auto`. System 1 is asked the move at threshold 0, so its likeliest
option stands even when it is unsure: an unsure System 1 still decides. *Stopping* the work takes a sure one: `ask`,
`speak`, `wait` and `done` need the threshold (0.5), `done` needs `done_sure` (0.9) besides, and below that the likeliest
step of work is taken (one more step costs seconds; work cut short costs the task). When System 1 does not answer at
all, the step is a fixed one: its own `check` if one is due, `run` after a change no command has run since, else
what System 2 was last asked for, else `edit`.

**System 2 cannot look.** In a plain loop most of the early rounds are greps and file reads the model writes one
command at a time. Here System 2 has four tools for code: `bash`, `look`, `write`, `edit` (`read` exists only for
documents: pages and tabs).

- `look` takes what System 2 needs to see, one request a line: a path, a place (`path:120`, `path:80-140`), names
  (`Cart.total`, `apply_coupon in shop/`), or a few words ("where the retry delay is computed"). System 1 does the
  finding (`abilities/look/engine.py`): a place is opened at the definition it lies in; a name is searched in one ripgrep pass and
  shown by its definition, with its other places listed; words are searched by keywords and BM25 with System
  1's judgment of the candidates ([below](#what-system-1-does-itself)), and where it is not sure of them System
  2's own search commands run (or, with code search on, System 1 walks the project's tree); a long file comes
  back as its outline; a folder as its listing. It keeps a ledger of what the
  thread already shows.
- A `bash` command that only searches or prints files (`grep`, `rg`, `cat`, `sed -n`, `head`, `find`, `ls`, `git
  grep`, in any pipe of them: `guard.only_looks`) is not run: its result says to call `look`. `pytest | tail` is
  not such a command, nor is `wc` or anything that writes.
- A step that only looked changes nothing about what comes next, so System 2 gets the same cue again with what it
  asked for now in view, and System 1 is not asked (a fact, [a rule](#rules-in-code)). After three such steps in a
  row it is.

**System 1 takes the steps that need no writing itself** ([next section](#what-system-1-does-itself)): it finds the
code before System 2 starts, opens what a failure points at, runs the check again after a change, and ends the work.
A bug fix whose test the request names can be two System 2 rounds, the command and the change:

```
you › check.py fails, fix it                       (tests/test_loop.py, with a scripted System 2)
  S1 move  → run
     #1 bash python3 check.py                      ✗ AssertionError
  S1 look  → shop/cart.py:17-20 apply_coupon       (what the failure points at, and what that line calls)
  S1 move  → edit
     #2 edit shop/cart.py
  S1 move  → check
     #3 bash python3 check.py  [System 1's own]    ✓
  S1 move  → done
agent (done, System 1) › Done. Changed: `shop/cart.py` (M +1 -1). Checks after the last change: ✓ `python3 check.py`
```

**The end is System 1's too.** Its `done` ends the work, with its receipt or with System 2's final answer. Headless,
until System 2 has answered in words, `done` is not offered before a change is written, a command has passed since,
and the change is checked, and it ends the work only at 0.9 or more (`done_sure`; 0.5 until 2 Dec 2026). System 1
cannot tell a right change from a wrong one by reading it, and a work cut short costs the task: with DeepSeek the
later ending passed 7 of 12 Terminal-Bench runs on four tasks where 0.5 passed 4, and 21 of 26 SWE-bench runs
offline where 0.5 passed 19, for 1.8 and 1.25 times the requests. Two other
endings are kept as experiments (`--end`). With `next`, a headless `done` first gives System 2 one `last` cue (the
work looks done; if something the request needs is not done or not checked, do it now; else write only `done`): an
answer ends the work, and tool calls go to System 1 with one question, whether this is a new check or new work
(other inputs or edge cases, a fuzz run, the whole test suite, a part of the request) or a repeat of a check that
already ran, a look at what is already shown, or tidying up. A new check goes on; a repeat is dropped and the work
ends as System 1 decided. (On Terminal-Bench, Callosum had stopped at half to two-thirds of a plain loop's steps, and
that loop's later steps were often such checks: a fuzz test after its own tests passed won DeepSeek a task.) With
`s2`, System 1 never ends the work: its `done` is recorded and System 2's answer to the `last` cue ends it.

**What it gave up: speculation.** Until 17 Nov 2026 the `act` generation started while System 1 was still deciding
and was kept when System 1 said `act`, so a move cost no wall time. A request now depends on the move (its cue), so
System 2 starts after System 1 answers: ~0.4 s a move on the critical path, against the rounds System 2 no longer
spends looking. Neither side of that is measured yet on a benchmark ([below](#what-a-run-costs)).

## What System 1 does itself

A System 2 round costs seconds and dollars; a System 1 ask costs ~0.4 s. So where a step needs no writing, System 1
takes it and System 2 is not asked:

- **It finds what System 2 asks to see** (`abilities/look/`, [above](#the-loop-is-system-1s)).
- **It opens what a failure points at.** When a command of the work fails (by its exit status, or by what it
  printed: `pytest | tail` exits as `tail` does), System 1 reads the output for places in the project (a traceback's
  frames, `path:line` of a failing test or a compiler; not the standard library's or an installed package's), and
  one step further, what the last of those lines calls: a failing assertion sits in the test, the fault in what it
  called. One or two places that fit the budget are opened as they are; among more, System 1 judges which the fix
  needs. They go to System 2 with the cue for the fix, so its next round can be the change.
- **It runs the check again.** After a change, the command that ran before it (the failing test) is the check that
  counts. System 1 is offered `check`: the same command, run by the harness, with no System 2 round to write it
  again. A pass can end the work with the receipt; a failure reaches System 2 as a note with the cue for the next
  change. Once per change, and only for a command that took at most 120 s and writes no file; it is guarded and
  watched as any call.
- **It shows the folder** where a request names nothing the search finds ("run the tests and fix what is wrong"):
  the listing, and the files themselves where they are few and short. A plain loop's first step is `ls` in nearly
  every recorded run, and System 2 has no `ls`. What System 1 opens is in its own state too, as what System 2 read
  used to be: with the loop in view it stopped the local `hang` task's stuck test at its second look, 16 s in (kill
  0.67, then 0.87); without, it waited over four minutes (kill 0.02-0.06; Haiku, one run each, 17 Nov 2026).
- **It searches the code, and as a tree where that is switched on** (`abilities/search/`). A coding agent spends
  its first rounds finding where the work is: 50-70% of a SWE-bench run's wall time went to exploring before the
  first edit. Here finding the code is a move of System 1's, `search`, and for a request about code it is its
  first: the search by the request's words ([below](#the-search-by-keywords)), and with code search on (the
  default; `--no-walk` or `/s1_caps code search off` switch it off) a walk of the project where System 1 is not sure of what the words found. The walk
  is intern's `decision_code`, copied unchanged (`abilities/search/locate/`, with the list of what differs:
  imports). It finds what the words do not: a request in the user's own words ("what makes the agent give up on
  a program that never finishes?") often holds none of the code's. It was every search from 18 Nov 2026, the
  second tier later that day, and is a capability: off by default from then (the last point below says why), on
  by default again from 21 Nov 2026.
  The points up to there describe it switched on.
  - *The index.* Every file as a card and chunks (definitions by `ast` and tree-sitter, sections of Markdown, keys
    of config files, windows of the rest), in a tree: folders first, then groups of files that import each other.
    It is built in a thread when a session opens in a git work tree (0.3 s for this repository, 5 s for Django),
    elsewhere at the first search, and checked after any step that may have changed files. No model is called. It
    lives in `.callosum_code/index.json` in the folder it indexes (the name sits beside the document index's
    `.callosum_workspace/`; it was `.callosum/` until 18 Nov 2026, and a folder left under that name is never
    walked), out of git by its own ignore file. A home folder, a folder of documents and a
    folder of several repositories are not indexed. Its packages (numpy, scipy, networkx, the tree-sitter
    grammars) are core dependencies.
  - *The walk.* Best-first down the tree, System 1 judging one card a state: folders and groups, then files, then
    every part of the kept files, then the text of the best parts, then the top files side by side. The question's
    words steer it too (BM25 over the chunks), but only System 1's judgments rank. About 140 asks in waves.
  - *Before the first move.* Nothing searches the project. System 2 is shown the folder (once a session), and a
    file or place the request names by its path is opened outright, as a `look` would open it: "in
    `shop/cart.py`, rename total" needs no search. The first move then comes about 0.6 s after the request.
  - *What starts a walk.* System 1's move, for the request as the question, once a request. On eleven first moves
    (console `drex-latest`, 18 Nov 2026) it searched for every request about code that named no file (0.84 to 1.0)
    and for none of the rest: "run the tests" (`run` 0.85), a question about documents in another folder
    (`answer` 0.94), "thanks" (`answer` 0.98), a rename in a file the request names (`edit` 0.95). It is also
    taken when System 1 gives it 0.35 or more though another step be likelier: a search costs seconds, a System 2
    round without the code costs the round. And a line of System 2's `look` that is words starts one, with a
    folder or file it names as the scope. A path, a place or a name never does: those are opened directly. Nor
    does a line with nothing to search for by meaning (since 3 Dec 2026): a path that is not there, a parent
    folder (`..`), a command (`git log --oneline -5`), or names no file holds; System 2 is told so. On SWE-bench
    with DeepSeek (2 Dec 2026) such lines were a third of what its looks cost in walks, `..` alone 200 to 250 asks.
  - *The whole tree once a request* (since 3 Dec 2026). After the project has been walked for a request, a look
    in words that names no folder or file gets the cheap search, marked unsure, so System 2 may search for itself;
    one that names a folder or file walks that. In the same runs, looks that walked the whole project again were
    30% of what walks cost: 57 walks in 52 runs, against 41 first walks of a request.
  - *What System 2 gets.* Code, not pointers, since it has no read of its own: the places in rank order, each as
    its lines are now, as far as the look budget goes (6,000 characters), and the rest named so that `look
    path:a-b` opens them with no further ask. System 1's own search runs as a call of its own, like its check: a
    job the user can stop, absent from System 2's thread, its result a note with the next cue. System 2's is its
    `look` call's result. Either way the thread only grows, so the prompt cache holds; what was opened is in the
    ledger of what the thread shows, and in System 1's own timeline.
  - *When it cannot run* (a folder that is not indexed, System 1 not answering in time), the search by keywords
    runs instead and the session goes on; after a walk System 1 did not answer, none is tried for a minute.
  - *The cheap search first* (`Search._near`, since 18 Nov 2026). A walk costs the same whatever the question:
    against pi, which greps, Callosum took twice as long and cost twice as much on the local code questions and
    was no more often right (build `d953e2e`, DeepSeek V4.1 Flash: 68 of 69 against 69 of 69). So System 1's own
    search is two tiers. The search by keywords ([below](#the-search-by-keywords)) runs first on the request, and
    System 1's judgment of its 24 best parts is also the judgment of whether it was enough: where it gives the best
    part shown 0.9 or more (`Settings.search_sure`), those parts are what System 2 gets, and no walk runs. Below
    that, or where it found nothing, the walk runs as before. The bar was set on questions written for it, not on
    the evaluation's: 32 in plain words over httpx, rich and harness_eval (`dev/scout_bench/plain.json`), same
    System 1 and budget. The cheap search alone showed the definition asked about for 25 (0.6 s); the walk alone
    for all 32 (5.8 s, 60 asks, $0.0029). At 0.9 the cheap search stood for 25 questions and was right for 24
    (the other showed the method that fills the placeholders in, where the question's answer was the one that
    builds them), and the two tiers together were right for 31 of 32, at 1.9 s and 14 asks a question. At 0.8
    it stood for 29 and was right for 25; at 0.95 for 23 and right for 22. With an issue as the request, on 40
    SWE-bench Verified issues outside the evaluation (`dev.jsonl`: Django, sympy and five more), the walk alone
    showed a gold hunk for 33 (16.7 s at the median, 178 asks, $0.0137 a question) and the cheap search alone for
    28; at 0.9 the cheap search stood for 27 and was right for 25, and the two tiers together showed one for 35,
    at 7.8 s and 69 asks a question: three issues the walk missed are ones the request's own words find, and one
    went the other way. `--search-sure 2` turns the first tier off.
  - *No walk where the request names its code* (`Scouted.named`, 9 Dec 2026). Below the bar, the walk runs only
    where the request names nothing the project holds. The keyword search's one grep already says which of the
    request's terms of weight 2 or more (its names, paths, traceback frames and quoted messages; no plain word,
    no dunder) are in the project; where one is, System 2 gets what was found, is told the search was not sure,
    and searches for itself, as with code search off. On build 59 (`5fefebc`, SWE-bench Verified's 36 tasks with
    Sonnet 5.5) the walk ran in 16 of 48 runs, a median 181 asks, 22 s and $0.018 before System 2's first step.
    It was right (the gold file in 14 of 16) and took System 2 from 1.2 steps before its first edit to 0.4, but
    that was $0.0017 of System 2's bill: Sonnet's own first command named the file to fix in 11 of the 13 tasks,
    5 of them a file neither the issue nor the keyword search had named. With the walk the 36 tasks cost 27% more
    than pi; with code search off, 4%. Every one of the 13 issues that walked, and of the 13 the keyword search
    is not sure of (`dev/light13.txt`), names code its project holds; of the 32 plain questions, 2 name a word
    that may be in theirs (`BENCH.KEY`, `macOS`). Build 60 (`0130008`, 9 Dec) against build 59, against the same pi
    runs: the 36 tasks 4% dearer than pi, not 27%, 39 of 48 passed (41); the 13 the keyword search is not sure of
    47% dearer, not 95%, 22 of 26 (21); offline DeepSeek V4.1 Flash on the 13, 3% dearer, not 21%, 19 of 26 (21).
    System 1's bill a run went from $0.0074 to $0.0015, $0.0164 to $0.0018 and $0.0243 to $0.0112. The walks left
    are System 2's own looks in words. The local code tasks and code-location questions (DeepSeek, three runs each)
    all passed, and the walk ran in 18 of the 69 location runs, 19 before.
  - *The walk is a capability, and System 2's own search is the second tier* (18 Nov 2026). Until then the walk
    was the second tier of System 1's own search and the whole of a `look` in words. SWE-bench Verified against pi
    on build `2bfc114` (the evaluation's 36 tasks, same model and effort, cost with System 1's asks) showed what
    that costs. With Sonnet 5.5 Callosum passed 39 of 48 runs against pi's 40, at 28% more (+4 to +54) and in 92%
    more time (+54 to +140); with DeepSeek V4.1 Flash, on the 24 tasks run once, 21 against 24, at 94% more (+45
    to +156) and 34% more time. System 2's bill was at or under pi's; the walks were the rest. A walk of Django
    or sympy is 150 to 280 asks, about $0.015 and 20 to 60 s with other sessions on the account, and pi's whole
    run on such a task costs $0.02 to $0.03 and takes 20 s with Sonnet. The first search walked in 31% of the
    Sonnet runs and 38% of DeepSeek's, and DeepSeek's looks in words started 2.4 walks a run more. Runs with no
    walk cost 16% less than pi's (Sonnet, 31 runs) and 45% less (DeepSeek, 6 of 32, counting the held-out tasks
    run before the queue was stopped); runs with a walk cost 108% and 119% more.
    Making walks rarer was tried first: a look in two tiers, the bar at 0.7, and no walk for a line that
    describes nothing. On the 13 of 40 issues outside the evaluation where the cheap search is under 0.9, beside
    pi, that cost 25% more than pi with Sonnet (-27 to +88) and 40% more with DeepSeek (-3 to +90), where build
    `2bfc114` cost 77% and 110% more on them. Rarer was not enough: one walk is a plain loop's whole run.
    What changed:
    - *A search in words is the keyword search, for a look too* (`Search.looked`), judged for a look as what the
      agent asks to see.
    - *Where System 1 is not sure of it, System 2 searches for itself* (`Look.free`). The best part under
      `search_sure` (for a look, the best part the thread does not show yet), or nothing found: System 2 is given
      what was found, with the word that the search was not sure, and its commands that only search or read
      files run instead of being held. Until its next step that does more than search: then the looking is
      System 1's again. The bar stays 0.9: it no longer buys a walk, it decides whose the search is, and a bar
      that is too high costs what a plain loop spends, where one that is too low leaves System 2 with the wrong
      code.
    - *The walk is on* by default, and switched off by `--no-walk` or `/s1_caps code search off` (`Settings.walk`). On, it is the second
      tier as before, and its index is built; off, no index is built and nothing is written into the project.
    On the same 13 issues beside pi (commit `5d76f25`, no walk in any run): with Sonnet 12 passed against pi's 11,
    at the same cost (+0%, -18 to +30) and in 16% more time (-18 to +70; one run that went on 40 s after its
    fix is most of it). System 1 was sure of its search in 2 of the 13 runs; in the other 11 System 2's search
    was opened, and it ran 1.2 search commands of its own a run. With DeepSeek 12 passed against 13, at 25%
    less (-46 to +6) and in 42% less time (-56 to -14).
    DeepSeek's figures on SWE-bench, here and above, are not a clean comparison. Opening its one miss showed why:
    it goes to the internet for the upstream fix ("SWE-bench instance django__django-11815 corresponds GitHub PR
    #11815 ... Host may have internet. Let's try", then `curl` of the pull request's patch). Under pi it got that
    patch in 10 of these 13 runs and in 18 of the 32 on build `2bfc114`, and passed every one; under Callosum in
    3 and 4, because System 1's guard holds most such commands as risky for what was asked. Sonnet did it in no
    run of either. The agent runs on the host with the network open; that is the evaluation's to close, not the
    loop's.

  On the 26 local questions in plain words (23 over intern's source, 2 over Django, 1 over this repository; intern
  is where the walk was built, so the set shows the size of the gap, not how it holds on other code), with the same
  System 1 (`drex-max`) and 6,000 characters: the keyword search shows the definition asked about for 65% (it is
  among its first 24 candidates for 69%), the walk opens it for all 26, and first for 21. A walk took 11.3 s at the
  median (21 s at most), 137 asks and $0.0066; the keyword search 0.5 s and two asks. Against intern itself, with
  one scripted System 1: the same folder indexed and 60 searches run by intern's engine and by this copy give the
  same index, places and number of requests, byte for byte. Not measured: SWE-bench issues through Callosum
  (intern reports the right file first for 0.87 of 100), and what the walk does to a whole run's time and cost.
- <a id="the-search-by-keywords"></a>**It searches by keywords first, and where no walk can run**
  (`abilities/look/scout.py`). Until 18 Nov 2026 this was how code was found for every request, and it read the
  project before System 1's first move. It pulls the request's terms (identifiers, paths, quoted strings, and its rarer plain words), finds them in
  one ripgrep pass (else `git grep`, else plain `grep`: a task container may have neither ripgrep nor git), cuts the
  best files into definitions with `ast`, ranks them by keywords and BM25, and has System 1 judge the top 24 (30
  lines of each) in one wave of parallel yes/no asks (~1 s). The parts it gives 0.5 or more, at most 3,000
  characters (`--scout-budget`), are shown. On 40 SWE-bench Verified tasks (not those of the evaluation) a gold hunk
  is among them 75% of the time, for 8.8k System 1 tokens a task. It now runs as the first tier of System 1's own
  search (with the look budget, 6,000 characters), for a folder that is not indexed (documents, a home folder,
  several repositories, a folder outside the project that a request names), for a walk System 1 did not answer,
  and for a `look` in words. `Settings.search` turns System 1's own search off, and the first read is then this
  search before the first move.
- **It ends a change with a receipt.** The move ask also asks how the work should end. When System 1 says `done`
  and judges that the changed files and the checks run since the last change say it all, it writes the receipt
  from facts (git's view of what this request changed, or outside git the folder's files before and after by size and
  mtime, so a move or a `sed -i` shows too; each check's command and last line; System 2's last note)
  and the work ends with no System 2 round. A question, a review, a failed or missing check gets System 2's own
  answer. And when System 2's latest step says it is about to do more ("now let me run the tests"), a `done` is
  not taken and the work goes on with System 1's likeliest step: finishing would cut it off before its own check. A move that may end the work shows System 1 the
  files this request has changed so far, or "none". When there are none, System 1 is also asked whether the user
  asked for a change the work has not made yet. If so, a `done` is not taken either, and the work ends on System 2's
  own answer instead (an edit script that failed, or one not yet written, had ended the work with nothing changed).
  A change made by a command (a script, `sed -i`) restarts the receipt's checks just as an edit does. And an answer
  written to end the work, with tools off, that says the work is not done ("let me fix it before finalizing") does
  not end it: System 1 is asked, and System 2 gets its tools back, once per step of work. The same holds for an
  answer written on the `answer` cue: with no looking of its own, System 2 can only say what it has not been shown
  ("I can't name that function from what I've been shown; the next step is to read..."), and System 1, asked with
  the move whether the answer says so, sends it back with a note to call `look` (twice a request at most; Haiku ended
  a question that way before, 17 Nov 2026). Nor is `done` offered before System 2's first step: an answer from what
  the scout found costs one round either way, and the `answer` cue leaves the tools on, so System 2 can ask to see
  more when the findings fall short. (Offered, System 1 took it on ~70% of document questions and every miss in the
  first document evaluation was one of those.)
- **It tells the user where the work stands.** "How is it going?" while a command runs: the floor ask also asks
  whether the status of the work answers the message (what runs and its latest output, what changed so far,
  System 2's latest note). If so, System 1 shows that status itself, in ~0.5 s, and System 2 is neither forked nor
  stopped; a real question ("why did you change api.py?") still gets System 2's reply on the side. A watch `update`
  (the user has waited long with no word) is the same status, and so is a `speak` move when System 1 judges the
  status says what the user should hear: the work goes on with its next step instead of stopping for a progress
  message. And when an `ask` gets a reply that asks nothing ("the request was clear, so I'll just
  run it now"), System 1 says so and System 2 carries on, instead of the work waiting for an answer no one needs to
  give.

## Rules in code

Where the answer is a plain fact, code decides and System 1 is not asked: an ask costs ~0.4 s, a rule nothing, and
a rule is not wrong at random. System 1 is left the judgment calls. Two rules were already of this kind (a command
that only reads runs with no guard ask; headless, while System 2 has not answered in words, the work does not end
before a change is written, a command has passed since, and the change is checked). A step of System 2's that only
looked gets the same cue again
([above](#the-loop-is-system-1s)). Three more come from
two papers on harnesses for small models, Mingbird (arXiv 2610.02001) and "Feedback That Backfires" (arXiv
2608.23651). Each has a hidden flag that turns it off for ablations (`--no-gate`, `--no-fail-rule`,
`--no-repeat-block`).

- **The finish gate** (`abilities/finish/gate.py`). Before the work ends, by System 1's `done`, a receipt or System 2's own answer,
  each `.py`, `.json` and `.toml` file this request changed must still parse. A file that did not parse before the
  change either (at git's HEAD) is left alone. Code Callosum's Python cannot parse is tried with the project's (its
  virtualenv's, else `python3` on the PATH), so a newer Python's syntax is not taken for a break; a `.json` file with
  comments is read as JSON with comments (`tsconfig.json`, VS Code's settings), trailing commas allowed. When one does not, System 2 goes back to the work, told which file,
  why, and what the request was: Mingbird re-reads the task at its gate, and keeping only that re-read without its
  executable checks cost 0.10 of its score. Once a request, so a file the user wants broken cannot hold the work.
  Mingbird's gate also runs the tests; Callosum does not, as the end already knows whether a check ran since the
  last change and how it went, and of the 96 everyday-task runs System 1 ended right after a failed call, 91
  passed. So the gate is a backstop: in the recorded SWE-bench runs with today's models, no failed run had broken
  every test that passed before, as a module that no longer parses would. It is for a cheaper System 2, and it
  costs a step only when it finds something.
- **After a failed call, the work goes on.** System 2's latest call ran and failed (a test, a command that exited
  non-zero), or System 1's own check did: only the steps that carry the work on are offered (`edit`, `run`,
  `answer`), and System 1 says which. In the everyday-task runs of the earlier loop System 1 carried on at 1,030 of
  1,128 such moves, so the rule costs at most a step where System 1 would have ended. A call System 1's guard held does not count: what
  comes after a hold (ask the user, or go on another way) is a judgment. The rule holds for a step System 2 answers
  with the word done alone: told that its latest call failed and that nothing has run since, it goes on, once a
  request. (Terminal-Bench, 19 Nov 2026: Sonnet's edit script exited 1, it answered the next cue with "done", and
  System 1, not sure that more was needed, ended the work on a receipt that said no command had run since the
  change. The run passed 0 of 37 tests where its other runs passed 28.)
- **A call that just failed is not made again unchanged.** System 2 makes again a call that failed in its previous
  step (same tool, same arguments), with no change made since, no word from the user ("I started the database")
  and no background job running (a server coming up can make the same call pass): it is not run, and its result says it would fail the same way, with the failure's
  last lines but not the call. The paper found that a small model repeats the call it just saw fail far more often
  than before it failed (0.06 to 0.54 on 135M-1.7B models), that its text in the context does most of the damage,
  and that a note telling the model not to repeat it does nothing; describing the failure instead of quoting it
  removed 76% of the effect. Callosum cannot take the call out of the thread (the prompt cache and the provider's
  reasoning depend on it as written), so it keeps a second copy from running and from adding a second failure to the
  context. Only for calls the guard runs without an ask (a check, a read, an edit whose text was not found), which
  change nothing when they fail; an install or a script may have changed something first, or met a network. Any
  such call that runs in between, even in the same step, lifts it. Once: a held call has not failed, so the same
  call made after it runs. Today's models rarely do this: 13
  of 32,555 calls in the recorded runs.

## Forgetting

A long run's context is mostly what System 2 thought, not what it saw. In the Terminal-Bench runs that reached
230-460k prompt tokens (14 Nov 2026), 60-65% of the prompt was System 2's own earlier reasoning, replayed with every
request (Anthropic's thinking blocks, DeepSeek's reasoning), 10-12% the arguments of its calls and 8-22% tool output.
A long prompt costs twice. Haiku's price is five times higher above 100k tokens. And DeepSeek's first token came
1.1 s after the request under 50k tokens of prompt, 5 s at 100-200k and 13 s above 300k: an hour-long run spent 45%
of its time waiting for first tokens.

A plain agent loop keeps everything until the context is full, then has the model summarise its own history: a long
generation, after which the thread starts over from a paraphrase. Callosum generates nothing (`abilities/forget.py`). Once a
request's prompt passes 80k tokens (`--forget-above`; 0: never), between two steps:

- **System 2's reasoning from before its latest six steps is no longer replayed.** What it concluded is in its words,
  its calls and their results, which stay. Anthropic, DeepSeek on Fireworks and OpenAI's Responses API all take a
  tool loop whose earlier steps carry no reasoning (checked 15 Nov 2026), as they do after a user's turn.
- **System 1 judges every earlier tool output** of 1,500 characters or more, eight to a state, all states at once
  (~0.5 s): does the agent still need it (inputs, a specification, figures or code that the work still to do must
  match), or did later steps replace it, did it only confirm something, did it lead nowhere? Each card also says
  what later steps did to the same file or command. An output System 1 is at least 0.8 sure is spent is replaced by
  one line and its last lines, and System 2 can make the call again; an output it is unsure of, or gave no answer
  for, stays. The bar is higher than a move's 0.5: an output wrongly put away costs a step to get back, or a figure
  remembered wrong, and one wrongly kept costs a few hundred tokens a request. On a recorded run of a finance task,
  System 1 kept the task's input files (0.97 needed) and the sections of the regulation the code implements
  (0.5-0.79) and put away the failed attempts to scrape that regulation (0.01-0.14).
- The harness's notes inside a result (a message the user wrote mid-work, a background job's end) are never put away,
  nor are the outputs of the latest six steps.

Everything else stays word for word, the thread stays valid for its provider, and the prompt cache is rebuilt once,
from the first change. The next forgetting is due only when the prompt has grown by half that size again, so the
cache is rebuilt rarely. What does not shrink: the arguments of System 2's calls
(a script rewritten ten times is in the thread ten times), so a very long run's prompt still grows, more slowly.

## What a run costs

> Everything in this section was measured before 17 Nov 2026, on the loop with the `act` move: System 2 chose its
> own calls and did its own searching and reading, the next step was speculated, and the scout was an extra. What
> the loop described above costs beside pi is in the [README](../README.md#results-against-pi). The flags
> `--no-hold` and `--next-step-after` are gone with speculation, and `--scout-budget` now defaults to 3,000.

On twelve SWE-bench Verified tasks (two runs each, 15 Nov 2026), System 2's bill with `main`'s build was $0.0292 a
run with Sonnet 5.5 and $0.0041 with Haiku 5.5, against $0.0223 and $0.0043 for pi 1.5.2, a plain loop with a short
prompt, on the same model and effort. System 1's own asks were in no figure until then. OpenRouter bills `drex-max`
at $0.06 per million input tokens (the Nace console reports no cost, so its asks are priced at that rate,
`$CALLOSUM_S1_PRICE`), and with them a run cost 44% more than pi's with Sonnet and 94% more with Haiku.

Where the dollars went. A Sonnet run was 3.2 steps. 63% of its cost was cache writes (7,344 tokens a run), and the
first prompt alone was 5,982 tokens: tools, rules, the task and the scout's digest (7,146 characters in 3 parts, one
of them under 0.5). System 1 read about 24.5k tokens for the scout and 2.2-2.7k for every other ask.

What changed, each on its own measurement:

- **A prefix every session shares.** The system prompt is now two blocks: the rules, the same in every session,
  then the session's facts (folder, system, date, project instructions). With the tools they form a prefix that
  Anthropic caches across sessions: Sonnet 5.5 and Haiku 5.5 both read its 1,274 tokens from the cache in a second
  and a third session in other folders. The tool list is the lean one (no `sql`, no pages or tabs in `read`) unless
  the first request is about documents or tables. (`main`'s prompt was one block that began with the folder and the
  date, so no two sessions shared a prefix: its first request read 0 tokens from the cache and wrote 5,978, where
  pi's read 1,255 and wrote 2,369.) On the 12 held-out tasks below, the first request read 1,113 tokens from an
  earlier session's cache with Sonnet (in 20 of 24 runs) and 1,225 with Haiku (22 of 24); pi's read 1,037 (19) and
  1,201 (22).
- **The next session in a folder reads the folder's part too** (build 45, after the runs below). The session's facts
  (folder, system, date: 74 tokens, once a session) and the project's instructions stay in the second block, after
  the rules. Only the rules block was marked, so that block was cached with the first user message alone and every
  session wrote it again. A session's first request now marks the end of the system prompt as well. With an
  AGENTS.md of 5,200 characters, a second session in the same folder with another request read 2,986 of its 3,082
  first-request tokens from the cache and wrote 92, where build 44 read 1,022 and wrote 2,056 (Haiku; Sonnet the
  same: 2,986 read, 84 written). pi there read 5,025 and wrote 84. In a folder no session has worked in, Callosum
  reads 1,022 and writes 2,056, pi 1,310 and 3,799. This is for repeat sessions in one folder within the cache's five
  minutes, and it grows with the project's instructions; the SWE-bench runs have one folder a task and no
  instructions, so the numbers below would not change.
- **A shorter system prompt** (build 44, after the runs below). The rules are 280 tokens where they were 570: what
  a cue asks for is said in the cue when it comes, not in every session's prompt, and the bash tool's description
  says nothing the rules say. The shared prefix is 1,022 cached tokens where it was 1,336, and the first request of
  four local tasks 1,259 tokens where it was 1,573. It was read from the cache in 7 of 8 sessions per model (the
  first writes it). Those tasks (a fix, a question, a server, a message mid-work; twice each, Sonnet and Haiku)
  passed 16/16 on both builds, at $0.0088 against $0.0084 a run with Sonnet and $0.0009 against $0.0010 with Haiku:
  no difference at this size. Not run on SWE-bench. What is left of the prefix is the tools: 810 tokens, about 320
  of them the API's own for any tool. (Both models cache a prefix of 571 tokens and not one of 474, so the tools alone
  keep it cached.) Read from the cache, 314 tokens are $0.00003 a request with Sonnet; written in a session that
  finds no cache, $0.0008.
- **A smaller scout, or none.** 24 parts instead of 48, 30 lines of each, a digest of 7,000 characters at most and
  only parts System 1 gives 0.5 or more (above).
- **Fewer asks.** Headless, System 1 is not asked for the move before anything is written (on 245 replayed runs it
  said `done` at 1 of 979 such moments), after a failed call, or after a change no command has run since: System 2
  is told that the change is unchecked, with the change's result, and carries on (before, Sonnet wrote its answer
  after a change alone in 0.5 of a step a run, and System 1 sent it back to check). System 2's speculative next step
  is not started where the work may be over.
- **Smaller asks.** A watch or a guard ask sees the latest 8 entries, not the session. A move sees 30 entries, 12 in
  full at 500 characters, and 4,000 characters of each of the user's messages: 4.0k tokens an ask on long recorded
  runs where it was 5.5k, with the endings of 245 replayed runs unchanged. (18 entries with 9 in full was tried and
  rejected: on DeepSeek's runs the share of endings after which the source changed again rose from 13-15% to 21%.)
- **System 2 writes one word to end.** When nothing is left it writes `done` and System 1 writes the ending; before,
  it wrote a summary that the receipt then replaced.
- **Documents are indexed only when the request is about them.** A third of the SWE-bench repositories hold a few
  PDFs or spreadsheets among the code, and each run there built an index no step used (10-12k System 1 tokens). One
  bug report named `/tmp` in a traceback and had 2,775 documents of that folder indexed. Now a folder that is mostly
  documents is indexed as before, and otherwise System 1 reads the request first (one ask of ~400 tokens; on 13
  hand-made cases it gave bug reports and code requests 0.00-0.04, questions about documents 0.96-1.00, and a test
  that fails on a CSV 0.16).
- On macOS, System 2 is told that `sed -i` needs `''` (Sonnet's `sed -i` edits failed 0.54 times a run) and that the
  edit tool changes files.
- **Rules from Intern's** (17 Nov 2026, after all the runs here). System 2's rules now start from Intern's
  (`nace/intern`'s base prompt): act through tools, read before editing, keep tool output small, match stated formats.
  Callosum's own stay: run every command in the foreground (so the watch, not a `timeout` or a polling loop of System
  2's own, decides when one stops), how a message the user writes mid-work reaches System 2 (without it, Haiku ignored
  such messages in 5 of 6 runs), write only `done` when nothing is left, and check a change (run it, test it) before
  calling it done. None names System 1 any more: System 2 is told what reaches it and what to do, not what runs it.
  The session's facts are Intern's line (folder, system, date), with the macOS `sed -i` hint; the git branch is gone.

Against pi, side by side in the same queue, total cost with System 1's asks counted, paired over tasks with 95%
bootstrap intervals:

| tasks | build, scout | System 2 | passed (pi) | total $ a run (pi) | against pi | wall time against pi |
|---|---|---|---|---|---|---|
| the 12, x2 | 26 (`main`), 14k | Sonnet | 20/24 (21) | 0.0321 (0.0223) | +44% | +31% (−5 to +89) |
| | | Haiku | 16/24 (17) | 0.0083 (0.0043) | +94% | −12% |
| the 12, x2 | 31, 7k | Sonnet | 22/24 (20) | 0.0237 (0.0236) | +1% (−13 to +13) | +25% (0 to +64) |
| | | Haiku | 18/24 (16) | 0.0057 (0.0038) | +51% (+26 to +69) | +5% (−10 to +20) |
| | 31, none | Sonnet | 21/24 (20) | 0.0224 (0.0236) | −5% (−16 to +9) | +52% (+17 to +103) |
| | | Haiku | 18/24 (16) | 0.0047 (0.0038) | +26% (+12 to +38) | −1% (−11 to +9) |
| the 12, x2 | 35, 7k | Sonnet | 20/24 (20) | 0.0225 (0.0228) | −1% (−21 to +20) | +15% (−5 to +45) |
| | | Haiku | 19/24 (19) | 0.0057 (0.0038) | +48% (+20 to +80) | +18% (−11 to +54) |
| | 35, none | Sonnet | 21/24 (20) | 0.0211 (0.0228) | −7% (−21 to +9) | +17% (0 to +47) |
| | | Haiku | 17/24 (19) | 0.0047 (0.0038) | +24% (+8 to +45) | +2% (−11 to +17) |
| 24 fresh, x1 | 38, none | Sonnet | 21/24 (21) | 0.0189 (0.0233) | **−19% (−29 to −9)** | +30% (+8 to +60) |
| | | Haiku | 21/24 (21) | 0.0049 (0.0047) | +6% (−16 to +32) | −2% (−19 to +21) |
| 12 held out, x2 | 41, none | Sonnet | 19/24 (18) | 0.0252 (0.0318) | **−21% (−29 to −15)** | +5% (−20 to +35) |
| | | Haiku | 17/24 (18) | 0.0055 (0.0055) | −1% (−12 to +16) | −20% (−31 to −4) |
| those 36 | 38 and 41, none | Sonnet | 40/48 (39) | 0.0210 (0.0261) | **−20% (−27 to −13)** | +17% (−3 to +39) |
| | | Haiku | 38/48 (39) | 0.0051 (0.0049) | +3% (−11 to +21) | −11% (−22 to +4) |

The twelve tasks were tuned on; the 24 fresh ones and the 12 held out had never been run. The last two rows weigh
each of the 36 tasks the same. "None" is `--scout-budget 0`, the default since.

- **Sonnet: a fifth cheaper than pi on tasks never run before, with the same passes.** Cheaper on 30 of the 36
  tasks. On the 24 fresh ones a run is typically look, change, check, then System 1's receipt: 3.7 requests against
  pi's 4.0, 3,896 tokens written to the cache against 4,557, 757 tokens of output against 1,033. It is not faster
  (+17%, −3% to +39%; faster on 8 of the 36 tasks), and the time is the check: Callosum's prompt tells System 2 to
  check its change, and it runs the project's tests (3-25 s each in these containers); pi's prompt does not, and with
  Sonnet it mostly changed the file and answered.
- **Haiku: the same cost as pi.** System 2's bill is 16% lower (−27% to −3%), and System 1's asks, $0.0009 a run,
  take that back; wall time is −11% (−22% to +4%). Haiku's input costs $0.10 a million tokens and System 1's $0.06:
  a move ask (about 3k tokens) costs what a third or more of a Haiku step does, a watch or a guard ask (1-2k) a
  tenth to a fifth. So System 1 pays for itself in dollars where System 2 costs many times what it does (Sonnet's
  input is 33 times its price), and not where it costs twice as much. pi ran with `--no-approve`: it has no guard to
  pay for.
- **The scout buys steps, not dollars.** With it Sonnet took 3.4 and 2.8 steps a run instead of 4.3 and 4.2, and
  the digest's tokens and the scout's asks cost more than those steps did: +6% and +7% in total (means of the two
  rounds on the twelve tasks), and +21% both times with Haiku, whose steps cost a tenth. Wall time was 18% lower in
  one round with Sonnet and the same in the other; with Haiku it was 6% and 16% higher.

Tried on the twelve tasks and not kept, mean total cost against the same build's default (24 runs an arm; against
pi an arm's interval is about ±15 points, so only the larger of these are differences): a digest of 3,000
characters (Sonnet −10%, Haiku +4%), of 14,000 with the old cut-off (+4%, −2%), only the best part in full and
pointers to the rest (−1%, +5%), the best part with 30 lines around it (+25%, −14%), a prompt that asks for large
steps (+2%, −4%), and a `done` only at 0.9 or more (+18%, +16%).

**System 1 does not tell a right change from a wrong one by reading it** (`--review`, an experiment, off). Asked
whether git's diff fully resolves the request, it gave 0.9 or more to 242 of the 584 patches of the twelve tasks, of
which 231 passed, and under 0.85 to 171, of which 112 passed (AUC 0.72). On the 192 patches of the 24 fresh tasks the
same two groups passed 58 of 67 and 74 of 82 times (AUC 0.47): its answer follows the task, not the patch (20 of the
24 tasks passed in every run and 2 in none). Run live on the fresh tasks, sending a change it doubted back to System
2 once cost 8% more than pi with Sonnet and 27% more with Haiku and gained no pass; ending the work at 0.9 or more
without a check came out at −23% (−30% to −16%) with Sonnet, at pi's wall time (+6%, −8% to +23%), and +19% (−19% to
+73%) with Haiku, with 21/24 and 22/24 passed.

**Leaving the check to System 1, or out** (`--checks s1` with `--review sure`, and `--checks off`; experiments, off),
on the 12 held-out tasks. With System 2 not told to check and System 1 asking for a check unless it gave the change
0.9, Sonnet cost 30% less than pi (−43% to −19%) and passed 16/24, where the default passed 19/24 and pi 18/24; Haiku
cost 7% more (−6% to +19%) and passed 18/24. With no check asked for by anyone, Sonnet cost 10% less than pi (−21% to
−4%), 17/24, and Haiku 3% less (−21% to +22%), 16/24, in 35% less time (−54% to −7%). System 1 itself sent
unchecked work back: in 6 of Sonnet's 24 runs System 2 wrote its answer after a change alone, System 1 gave `done`
0.03-0.36 and had it go on, and the check came a step later than when System 2 is told to make it.


## Folders of documents and data

The same three takeovers work on a folder of PDFs, Word files and spreadsheets, where grep is blind and each read is
an extraction. With `callosum[workspace]` installed (DuckDB, PyMuPDF, openpyxl, python-docx; `callosum[ocr]` adds
RapidOCR for scanned pages), `workspace/`:

- **Indexes only the folder the task is about**: the directory the request names, else the working directory; never
  a home folder or anything above it. It indexes only where extraction is expensive: a sample of up to 2,000 file
  names must include a document (PDF, Word, workbook, Parquet). And only when the request is about them: a working
  directory where half the sampled files or more are documents or tables is indexed at once; in a folder of code that
  holds a few, or for a folder the request only names, System 1 reads the request first (one ask of ~400 tokens;
  [above](#what-a-run-costs)). A code repo with a few CSVs is left to the code scout.
- **Builds the index in the background.** A process of its own writes `.callosum_workspace/index.sqlite` (an FTS5
  table of passages: a PDF page, a Word section under its heading, a workbook tab or table's profile) and each
  document's page-marked text to `.callosum_workspace/text/<path>.txt`. It lists every document by name first, then
  reads the files the request's words name, then the rest smallest first, committing each file as it goes; a rebuild
  re-reads only files whose size or mtime changed (a folder of 100 documents: 0.6-1.4 s cold, 0.0 s warm). System 2
  starts at once; the index is a background job like any other, and System 1's watch may stop it.
- **Searches the documents before System 2's first step** (`abilities/documents/scout.py`), alongside the code scout: it waits
  at most 1 s from the index's start, ranks passages from what is indexed so far by BM25 on the request's words (a
  file's name stands in for one not read yet), and has System 1 judge the best 24 within a 1.5 s budget. Up to six
  passages (10k characters) go into System 2's first message, with where each comes from and how far the index got.
  Even when nothing is shown, System 2 is told where the documents' text is: grep cannot read a PDF.
- **Reads a big folder's first pages first.** With more than 100 documents to read, the index first stores every
  PDF's first page (a paper's title and abstract), marked as the first page only: 9 s for 867 papers that take 213 s
  to read whole. Before that pass System 1 may `wait` for it, since the next search is seconds away. When the pass
  ends, and again when the whole index does, System 1 searches again and shows System 2 the new passages in a note
  ("System 1 searched the documents again"). The work does not end past a note System 2 has not seen: without this,
  System 2 searched an index that had read 12-200 of the 867 papers, found nothing and gave up.
- **Gives System 2 two document tools**: `read` takes `pages="3-5"` or `tab=` for a document (from the index when
  the file is unchanged, else extracted on the spot), and `sql` queries every spreadsheet tab, CSV and Parquet file
  in the folder as a DuckDB view (a tab's header row is found below its title rows). Writes go to the files with
  `bash`/`write`/`edit` as before; `sql` cannot write outside its in-memory session.

The extraction is adapted from the workspace extension of Nace's `nace-harness` (Apache-2.0); the index, the folder choice, the
background job and the time-boxed scout are Callosum's.

## What System 1 sees

`state.py` renders the session as text: the user's messages (4,000 characters of each); the latest 30 entries of the
work, oldest first, with the newest 12 in full (500 characters of each) and older ones shortened (System 2's step
text, each call, each result head and tail, every decision taken, what was said to the user); and **NOW**, the moment of the question: how many steps since the
request, how long ago the user last heard anything, which jobs run in the background, what System 2's latest step
wrote and called (its own proposal of what comes next is evidence for System 1, not an order), and for a watch, the
command's latest output, how long it has been silent, and its processor time (in all and since the last look: busy
computing, partly busy, or idle). Silence alone does not tell a long search from a hang: on Terminal-Bench, System 1
stopped silent searches after 6-54 s at kill 0.50-0.64. With the processor time, a command waiting on input reads kill
0.95 where it read 0.30. It is read from `/proc` on Linux, where a task container may have no `ps`, and from `ps`
elsewhere, over the command's whole session. A busy infinite loop and a long search still look alike (the local
`hang` task's stuck loop was stopped at kill 0.59-0.75, Terminal-Bench's searches at 0.54-0.64), and a stop cannot be
undone: in its first 120 s (Claude Code's fixed command timeout), a command busy computing is stopped only at kill 0.7
or more; after that, at the usual bar (0.7 was set with both sets of runs in view). A command System 1 moved to the background is not
waited on: it was moved there because the work goes on without it, and a server never ends (waits on one held five
Terminal-Bench runs until the 30-minute hard limit).

## Tools

`bash`, `look`, `write`, `edit` (`tools.py`), and `read` (a document's pages or tabs) and `sql` over a folder's
tables (see above) when the session's first request is about documents or tables: the list is fixed at that request, so the prompt cache holds. Each call is a `Job`: bash runs in its own process group with stdin
closed and streams its output (into a pipe Callosum owns, so a call ends when its shell exits even if it left a
server running in the background holding the pipe); it has no timeout of its own (System 1's watch replaces one; a 30-minute hard limit
remains). Within a batch, mutating calls run in order and read-only ones in parallel. Results are bounded to the
first 8k and last 12k characters. System 2 is told to run everything in the foreground, servers too: System 1 moves
a server to the background once it is up. A System 2 stream that breaks mid-reply (a provider closing the
connection minutes into a step) is sent again, up to twice: nothing of it reached the thread. A reply the provider
refused (Anthropic's `refusal` stop, OpenAI's refusal item) is asked for again too, up to twice in a row, before the
session fails: a refusal is a judgment of that one reply, and the same request often passes (Terminal-Bench, 19 Nov
2026: the tenth step of a run on a task about breaking a Vigenere cipher came back refused and ended the run with
2 of 6 tests; the same task's second run passed).

## The baseline: pi

Comparisons are against pi (`@earendil-works/pi-coding-agent`), a plain agent loop with a short prompt: the same
System 2 at the same effort, run side by side in one queue by [harness_eval](https://github.com/nace-ai/harness_eval),
with `--no-approve` (Callosum's guard stays on, and its asks are in the cost). pi runs stock, with an agent folder
of the run's own: no user settings, extensions, skills, prompt templates or context files. Cost is System 2's bill
plus System 1's asks. (Results before 17 Nov 2026 were against `--classic`, the same build with System 1 switched
off, a standard coding-agent prompt and a fixed 120 s command timeout. It is gone: pi is the loop people run.)

Three things the comparison had to be kept from (18 and 19 Nov 2026):

- **pi answering about itself.** Asked "where is ... decided?" with no project named, pi took the question for one
  about pi and opened its own installed package, in 36 of 45 DeepSeek runs on the code-location questions. The
  questions now begin "In this repository, ...".
- **A System 2 that looks the answer up.** On SWE-bench, with the task's name in its working directory and an open
  network, DeepSeek V4.1 Flash fetched the upstream fix from GitHub: under pi in 22 of 32 runs of build 49's queue,
  18 of which got the patch, and under Callosum in 12, 4 of which got it. Sonnet did so in no run. DeepSeek is left
  out of SWE-bench, and every run's log is searched for such a fetch.
- **A System 1 that was not there.** The Nace console refuses requests when several sessions ask at once, and a
  run goes on by its fixed steps. A Callosum run with a failed ask is run again at lower concurrency and replaced.

## Results before 18 Nov 2026

These are the README's results as they stood until 19 Nov 2026, kept for what each fix was judged on. Most compare
Callosum with its own classic loop (`--classic`: the same build with System 1 switched off, a standard coding-agent
prompt and a fixed 120 s command timeout), which is gone, on builds where System 1's `act` move let System 2
choose every call, searches and file reads included. Cost there is System 2's bill alone unless a table says
otherwise. None of it describes the loop as it is; the README's numbers are against pi.

### What it did that the classic loop could not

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
write a test, rename, start a server...): [below](#everyday-tasks-against-the-classic-loop). On real coding tasks (SWE-bench Verified,
[below](#swe-bench-verified-12-tasks-against-the-classic-loop)) it takes a quarter (DeepSeek) to a half (Haiku) less time than the classic loop with the
same model, with passes within noise of it.

### Everyday tasks against the classic loop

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

### SWE-bench Verified, 12 tasks against the classic loop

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

### Against pi, builds 38 and 41

pi (`@earendil-works/pi-coding-agent`) is a plain agent loop with a short prompt. On the twelve tasks above,
`main`'s build cost more than pi 1.5.2 on the same model and effort: 44% more a run with Sonnet 5.5 and 94% more with
Haiku 5.5, once System 1's own asks are counted (drex at $0.06 per million input tokens, OpenRouter's price; the
Nace console reports none). Most of a short run's dollars were its first prompt, written to the cache: tools, a long
system prompt and the scout's digest. [What changed since](#what-a-run-costs) is a prefix that every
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
- The twelve tasks were tuned on and are not in the table. [The rounds on them](#what-a-run-costs).

### Terminal-Bench 4.0 against the classic loop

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

### Folders of documents and data, against the classic loop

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
- **Code tasks did not get worse.** The [everyday tasks](#everyday-tasks-against-the-classic-loop) on build `b83bfc7` pass 42/42 with both
  models. Compared with build `d5df205`, Callosum's time changed by −4% with Haiku (−10% to +1%) and −14% with DeepSeek
  (−28% to +4%).
- **Tried and not built:** Spotlight (`mdfind`) to find "somewhere on this machine". It answers in 0.7–2.1 s, but
  the right folder was 1 of 342 results for "Harbor Street lease".

#### A big folder, against the classic loop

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

## Code map

The loop is one module. Each thing System 1 took over from the classic agent loop is a module or a folder of its own
under `abilities/`: it keeps its own state, and reads what the loop shares (the thread, the jobs, the timeline, the
inbox) through the runtime it serves. A new ability is a new module there, and one line in the runtime's constructor.

```
src/callosum/
  runtime.py        the event loop alone: events, what comes next (`step`), asking System 2 for one thing, running
                    a step's calls, the thread invariants
  events.py         what the loop takes off its queue
  settings.py       every knob of a session
  abilities/        what System 1 took over, one module each (`Ability`: a runtime, its own state, `new_request`)
    look/           opening code: the folder and what a request names, System 2's `look`, what a failure points
                    at, commands that only look held back
      scout.py        the search by keywords, the first tier and where no walk can run: BM25 over the best
                      files' definitions, System 1 judging the first 24
      engine.py       what a `look` request opens: a place, a name's definition, words, a file's outline, a folder
    search/         code search: the project's index, System 1's `search` move, what a walk's result shows System 2
      locate/         the index and the walk of its tree: intern's `decision_code` engine, copied unchanged
      client.py       System 1 as the walk asks it: every question answered, or the walk gives up
    documents/      a folder of documents: when to index it, System 1 watching the build, its searches
      scout.py        the search of the index, System 1 judging the passages
    check.py        running the check again after a change; System 1's own calls, kept out of System 2's thread
    finish/         ending the work: what the request changed, the receipt, what holds an ending back
      gate.py         the finish gate: the files a request changed must still parse
    status.py       where the work stands, from the facts; the sentences System 1 reads of the moment
    floor.py        what the user writes mid-work: steer, fold, reply on the side, stop
    watch.py        a command that runs long: wait, background, kill, update
    guard/          whether a call may run: System 1's word on a risky one, a failed call not repeated
      shell.py        reading a command: plainly safe, or only looking
    forget.py       past a prompt size: old reasoning is not replayed, System 1 judges which old outputs are spent
  workspace/        documents and data underneath: extraction, the index and its job, `read` by page, `sql`
  decisions.py      the questions System 1 is asked and the threshold policy
  state.py          System 1's view of the session
  prompts.py        System 2's system prompt, cues and notes
  system2.py        one streaming generation with a given tool_choice
  system1/          the console client (protocol models copied from intern) with timeout, retry, usage
  tools.py          bash/look/write/edit as killable, detachable jobs
  llm/              provider layer copied from intern (Anthropic, OpenAI-compatible, OpenAI Responses), prices
  cli.py            headless (`-p`, `--json`, `--say`) and the TUI
  tui/              Textual app: conversation, System 2's work, System 1's decisions
```
