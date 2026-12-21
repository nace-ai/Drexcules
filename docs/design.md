# How Drexcules decides what to do next

**System 1 owns the loop.** Its controller builds the available actions, rules out impossible ones and uses Drex for choices that require judgment. System 2 produces the next edit, custom command or reply. Both work from one session. A generated tool result, a file that System 1 opened and a user correction can all change the next decision.

The optimization target is **correct tasks per dollar** with at least as many successes and less waiting. A cheap step that causes another generation, and a fast exit that misses a requirement, can both make a complete run worse.

The [generator instructions](../src/drexcules/prompts.py) distinguish local evidence from current
public information. System 1 offers only the sources available for that turn. It can ask for a
custom command to retrieve public data in a regular session. Inspection mode has no command tool.
The `[callosum]` delimiters still identify controller notes in saved conversations and during compaction.

## Follow one repair

Run `drexcules --demo --verbose`. This offline example uses scripted model responses, a temporary project and real commands. The [README animation](../README.md#how-the-loop-works) follows these events. Its timing is illustrative. To rebuild both themes, use the [recording script](assets/src/record_hero.py).

| Event | Controller action | Information carried forward |
|---|---|---|
| The user asks for free shipping at $50 | Open the named checkout module and the helper it uses | Function bodies, filenames and line ranges |
| A check is available | Run the local test command | The failing assertion and traceback |
| The traceback names a project file | Open the relevant test | The expected value at the boundary |
| The evidence supports an edit | Ask System 2 to produce the change | A checkable patch from `>` to `>=` |
| The change succeeds | Repeat the check | Three passing tests after the edit |
| A factual result is enough | Format a receipt from the changed file and check | What changed and what passed |

There is one generation in this demonstration. Real tasks can require several edits, fresh searches or a custom verification command. The [measurements](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/README.md) use live models.

## Events and decisions

[Runtime](../src/drexcules/runtime.py) handles one queued event at a time. Generation, tools and timers run asynchronously. Completion events go back into the queue. A user message or a timer can therefore arrive during a command.

```mermaid
flowchart TB
    state["System 1 updates the session from the latest event"]
    state -->|Needs judgment| rank["Drex answers typed questions in batches"]
    state -->|Local rule| step["System 1 selects an action"]
    rank --> step
    step --> work["Search, read, check or monitor"]
    step --> gen["System 2 drafts an edit, command or reply"]
    step --> done["Finish or wait for input"]
    gen --> guard["System 1 accepts, holds or redirects it"]
    work -->|Evidence| state
    guard -->|Outcome| state
    classDef controller fill:#143f3d,stroke:#41c2ac,color:#edfffc
    classDef generator fill:#372d60,stroke:#a996ff,color:#f6f3ff
    class state,rank,step,guard,work controller
    class gen generator
```

1. **Update the working state.** Record the event in the timeline, update the relevant jobs and invalidate stale evidence.
2. **Apply local rules.** For example, if the most recent command failed, remove completion from the normal choices and open project frames from its traceback.
3. **Ask about remaining choices.** [Typed questions](../src/drexcules/decisions.py) let Drex assign probabilities to a finite set. Several questions can share one state and one model request. A failed decision has a local fallback. It never delegates scheduling to the generator.
4. **Perform the action.** The controller can open files, run a known check, monitor a job, report status, finish or ask for generation. [Prompts](../src/drexcules/prompts.py) tell System 2 which kind of output is needed. A generated action is a proposal. The controller validates, holds or dispatches it and processes the result.

A cue can still elicit the wrong action. The trace records deviations. A move that needs more evidence can lead to a `look` request from System 2. The controller resolves it. The generator can also propose shell commands for unfamiliar work. The guard recognizes common lookup-only forms and can supply the requested evidence without executing them. It cannot classify arbitrary programs perfectly.

## Finding code

The controller spends a decision where ranking can change the evidence it passes on.

| Signal | Method |
|---|---|
| A path, line, symbol or explicit range | [Open it directly](../src/drexcules/abilities/look/engine.py), with a shared read budget and a record of previously shown ranges. |
| A plain-language question | [Generate candidates locally](../src/drexcules/abilities/look/scout.py) using names, term rarity and BM25. Rank short excerpts in batches of up to 12, at most 24 candidates per search. A strong definition can end ranking after the first batch. |
| More than one plausible file | [Compare outlines](../src/drexcules/abilities/look/outline.py) and include local Python call names where available. A file that calls a helper may be different from the file that defines it. |
| A nearby caller, definition or test | [Build concrete candidates](../src/drexcules/abilities/related.py) and ask about them alongside the next move. Up to six candidates per round and three rounds bound this follow-up. |
| A recognizable lookup command | [Extract bounded literals and locations](../src/drexcules/abilities/look/recover.py). Record the held command separately so a lookup cannot look like an executed test. |

Default search has a shared allowance of eight ranking batches per user request. Direct reads and lexical ranking remain available after it runs out. This allowance covers ranking only. Move decisions, related questions, retry traffic and optional tree search have separate accounting. The default initial code excerpt budget is 3,000 characters. A follow-up lookup can show up to 6,000.

The optional [indexed tree walk](../src/drexcules/abilities/search/) can explore a weak match more deeply. It can consume hundreds of model requests. We keep it opt-in and compare it with ordinary search on identical issues. Finding a relevant line is evidence about search quality. A passing solution requires a separate grader.

## Sharing context

System 1 sees a compact timeline, pending work and relevant evidence. System 2 sees a provider-compatible thread with user messages, generated calls and matching results. Independent controller actions reach the generator as evidence in its next message. A detached tool gets a placeholder result and can report its outcome later.

- [Project guidance](../src/drexcules/prompts.py) informs both the writer and the local check selection. A custom test environment can make an otherwise conventional command inappropriate.
- Seen ranges are tied to file state. An edit or replacement invalidates them. The session restores outstanding notes and rechecks files on resume.
- At the default 80,000-token threshold, [compaction](../src/drexcules/abilities/forget.py) removes older reasoning from replay, protects recent results and keeps a complete copy of exact duplicates. System 1 can judge the largest remaining outputs in four batches of eight. Unanswered decisions preserve distinct content. Rebuilding a prompt can add cache writes.
- The [document index](../src/drexcules/workspace/) builds in the background. First pages can supply evidence before full extraction. A later search can use newly available passages. A task can still finish too early on an incomplete index.

## Checks, interruption and completion

The [check planner](../src/drexcules/abilities/checks.py) recognizes supported project layouts, user constraints and commands that are safe to repeat under its rules. It can choose a focused test or request a custom command. Pasted examples are evidence. Their text never becomes an automatically selected shell command.

A check can fail even if a shell wrapper exits successfully. System 1 [looks for a test runner](../src/drexcules/verification.py) and a recognizable failure or empty suite summary. A command that only displays a log should leave the evidence unchanged. A successful run tells us which command passed. It can still exercise the wrong input or miss other callers.

An explicit instruction such as “keep the tests unchanged” also affects [which edits are available](../src/drexcules/abilities/guard/scope.py). System 1 checks proposed paths before dispatch, including recognizable literal writes in a command. It can hold one edit while allowing independent work in the same batch. After a failing test, a reminder travels with the next generation. This costs no separate inference. The [scope experiment](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/constraints.md) counts official grades and passes with no test-file changes separately.

The [message handler](../src/drexcules/abilities/floor.py) decides how to incorporate new user input while work is running. For a question that needs an answer in words, System 2 can write a reply while work continues. If the work finishes first, the controller keeps processing events until it delivers the remaining replies. The final usage totals include those replies. A user can still interrupt them.

The [watcher](../src/drexcules/abilities/watch.py) can wait, move a job to the background or stop it. A long computation and a hang can look alike. CPU activity and elapsed time affect that decision. A process may have only part of a CPU available. During the first two minutes, a command using at least 10% of one CPU or piping output through `head` or `tail` requires a stop probability of at least 0.70. The decision trace shows when a local rule keeps the command running. An explicit user stop still interrupts it immediately.

Before committing a text or workbook edit, Drexcules [compares the original bytes](../src/drexcules/changes.py) with the file on disk. A mismatch stops the edit. This narrows the window for a concurrent save to be overwritten. Another process can still write between that check and the rename. Shell commands use their own file handling.

The [finish gate](../src/drexcules/abilities/finish/) checks supported syntax and distinguishes changes made in this request from existing work. A receipt can describe observed changes and successful checks after the last edit. A newer file version seen during the final decision invalidates earlier checks. A workbook value appears only if the workbook still matches the bytes that Drexcules verified. It cannot prove that hidden tests pass, that external state changed correctly or that the solution meets every requirement. An explanation still needs generation. Budget exhaustion or a loop with no new evidence can end with work incomplete.

Read [the operating limits](guide.md#what-can-leave-your-machine) before using the agent on unfamiliar code. Tool guards and confidence scores alone cannot isolate a command from its environment.

## Adding a System 1 ability

Start with a repeated action in a trace. Ask what System 1 can establish locally, which
uncertainty remains and what evidence the next generation needs. An ability can often share
a decision that the controller already needs to make.

### Example · following a call to another file

Consider the question “What does `quote` in `entry.py` return?” The project contains two
files with these definitions.

```python
# entry.py
from pricing import price_for


def quote():
    return price_for()


# pricing.py
def price_for():
    return 17
```

Follow [`Related`](../src/drexcules/abilities/related.py) and
[`Runtime.step`](../src/drexcules/runtime.py) through the request.

1. **Collect candidates.** Once the controller sees `quote`, `Related.prepare` can resolve the
   imported call locally. It searches a name once per request, checks up to eight names in
   a round and offers at most six previews. The three-round limit also bounds a chain of calls.
2. **Share the move decision.** `Related.questions` adds `open_0` and any other candidate
   questions to the next move. The controller can select `answer` and a supporting read
   together. No generator has to write a command to find `price_for`.
3. **Check the selection.** An explicit `open` uses the configured threshold. A supporting
   read needs at least 0.80 and must also meet that threshold. `Related.open` checks the file
   again, skips ranges already seen and respects the character budget. A matching import
   location alone can help System 2 name a source. It cannot tell the writer what the function returns.
4. **Share what changed.** The timeline records the excerpt for later decisions. The inbox
   supplies it to System 2. When the chosen move is `answer`, the writer can use `return 17`
   immediately. Before an edit or command, the controller takes another look at the new evidence.

Try the [offline tests](../tests/test_evidence.py) from the checkout. The successful answer
case uses two scripted System 1 requests, one to select the move and read, the other to stop.
It calls the writer once. The tests also cover declined reads, misleading names and files
that change while a decision is in flight.

```bash
uv run --frozen pytest -q tests/test_evidence.py \
  -k 'auxiliary_read or imported_helpers or declining_a_candidate or related_omits_stale'
```

### Extending this pattern

* Keep request state in an [`Ability`](../src/drexcules/abilities/__init__.py). Register the
  instance in `Runtime.abilities` so `new_request` can clear pending work. Decide what to
  invalidate when the user redirects an active task.
* Use [typed questions](../src/drexcules/decisions.py) only where the answer changes an action.
  Consume candidates even when the controller declines them. Bound retries and handle a
  missing answer, cancellation and stale evidence.
* Test what both systems actually see. Then [measure](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/benchmarks/README.md#why-these-defaults)
  task success, total spend, requests and elapsed time on the same tasks with and without
  the change. Fewer decision requests can still cost more if the writer has to recover missing context.

[Historical notes](https://github.com/nace-ai/Drexcules/blob/6529a4971dec9a0a8c94347419df27ac0b5d3c0f/docs/history.md) preserve older experiments and the reasoning behind previous defaults.
