"""System 1 owns the event loop.

User messages, generation completions, tool results and timers enter one queue.
`_loop` serializes state transitions. `step` applies local rules first, then asks
typed questions about the remaining choices. Abilities can search, check and
finish directly. `launch` calls System 2 for a specific edit, command or reply.

The abilities share a timeline, an inbox, the jobs and the conversation thread.
Each generated tool call gets a matching result, including placeholders for
detached work. Independent controller actions reach the next generation as
evidence alongside its cue. Long sessions can compact older thread content.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
import traceback
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

from drexcules import changes, prompts, sessions
from drexcules.abilities.check import Check
from drexcules.abilities.checks import Plan
from drexcules.abilities.documents import AGAIN, Documents
from drexcules.abilities.finish import Finish
from drexcules.abilities.floor import Floor
from drexcules.abilities.forget import Forget
from drexcules.abilities.guard import STALLED, Guard
from drexcules.abilities.look import Look
from drexcules.abilities.related import Related
from drexcules.abilities.search import Search
from drexcules.abilities.status import Status
from drexcules.abilities.watch import Watch
from drexcules.abilities.web import Web
from drexcules.decisions import (
    MOVE_GROUPS,
    PROMISE,
    SPEAK_STATUS,
    UNFINISHED,
    UNMADE,
    WORK,
    Decision,
    move_answer,
    move_questions,
    question,
    threshold_choice,
)
from drexcules.events import GenDone, IndexMore, IndexWatch, SideDone, Stop, ToolDone, UserSaid, WatchDue
from drexcules.ids import new_id
from drexcules.llm.messages import (
    REFUSED,
    AssistantMessage,
    Message,
    SystemMessage,
    ToolResult,
    ToolResultMessage,
    Usage,
    UserMessage,
)
from drexcules.settings import Settings
from drexcules.state import BRIEF, Entry, Timeline, ago
from drexcules.system1.client import System1, System1Usage
from drexcules.system1.protocol import ChoiceAnswer, NoulAnswer, NoulQuestion, Question
from drexcules.system2 import System2
from drexcules.tools import (
    CODE_SPECS,
    LOOK,
    PY,
    READ_ONLY,
    SPECS,
    Job,
    LocalCheck,
    Owner,
    Toolbox,
    summary,
    validate_call,
)
from drexcules.workspace.job import folder_for

SHORT_ANSWERS = 2  # answers a request may have sent back for lacking what it asks for; the next one stands
REFUSALS = 2  # replies in a row a provider may refuse before the session fails: each is asked for again
STEPS = (*WORK, "last")  # what System 2 writes with its tools on: a step of the work, or its word that none is left
JUST_SAID = "the agent has just written to the user"  # the step right after System 2's words reached the user
MUST_SEE = (AGAIN, prompts.CUT_OFF, STALLED)  # notes System 2 must read before the work may end
# Events for the live view alone: the journal has what they show (tool results, the walk's `search` event).
UNJOURNALED = frozenset({"s1_entry", "search_trace"})


def _plain(answer: object) -> object:
    """An answer as the journal keeps it: a noul's probability, a choice's probabilities."""
    if isinstance(answer, NoulAnswer):
        return answer.noul
    if isinstance(answer, ChoiceAnswer):
        return dict(answer.probabilities) or {answer.choice: 1.0}
    return None


def with_note(messages: list[Message], note: str) -> list[Message]:
    """`messages` with System 1's cue or notes at the end: inside the latest tool result when the thread ends on one,
    as Claude Code puts its reminders, so System 2 stays in its tool loop. A new user turn would make Anthropic and
    DeepSeek drop the reasoning of the turn so far, and with it the provider's prompt cache from that point on."""
    last = messages[-1] if messages else None
    if isinstance(last, ToolResultMessage):
        r = last.result
        return [*messages[:-1], ToolResultMessage(result=r.model_copy(update={"content": f"{r.content}\n\n{note}"}))]
    return [*messages, UserMessage(content=note)]


class Runtime:
    def __init__(
        self,
        s1: System1,
        s2: System2,
        cwd: Path,
        settings: Settings | None = None,
        emit: Callable[[dict], None] | None = None,
        journal: Path | None = None,
    ) -> None:
        self.s1, self.s2, self.cwd = s1, s2, cwd
        self._retired: list[System1] = []
        self.settings = settings.for_inspection() if settings and settings.inspect else settings or Settings()
        self._emit = emit
        self.display_error: str | None = None
        self.journal_path = journal
        self.journal = sessions.open_journal(journal) if journal else None
        project_rules = prompts.instructions(cwd)
        self.thread: list[Message] = [
            SystemMessage(content=part)
            for part in prompts.system_prompt(
                cwd,
                thinking=s2.thinking,
                big_steps=self.settings.big_steps,
                py=self.settings.py,
                checks=self.settings.checks,
                project_rules=project_rules,
            )
        ]
        if self.settings.inspect:
            self.thread[0] = SystemMessage(content=prompts.INSPECT)
        # Start with code tools. Expand once if the session grows to include documents or tables.
        self.specs: list | None = None
        self.inbox: list[str] = []  # what System 2 reads with its next request: the user's words, notes
        self.unseen = 0  # messages the user wrote mid-work that are in the inbox, not yet sent to System 2
        self.timeline = Timeline()
        self.timeline.on_add = lambda e: self.emit(
            {"type": "s1_entry", "kind": e.kind, "text": e.text, "label": e.label}
        )
        self.jobs: dict[str, Job] = {}
        self.batch: list[Job] = []
        self.gen: tuple[str, str, asyncio.Task] | None = None
        self.phase = "idle"  # idle | working | waiting | asking
        self.queue: asyncio.Queue = asyncio.Queue()
        self.idle = asyncio.Event()
        self.idle.set()
        self.request_at = time.monotonic()
        self.spent_at: dict = {}  # the session's `stats` when the request came: its finish says what the request took
        self.steps = 0
        self.wrote = False  # this request has run something that may have changed files
        self.trigger: str | None = None  # the latest step of the work System 2 was asked for (edit, run, answer)
        self.request = ""  # active task with clarifications, used by local code and document searches
        self.latest_input = ""  # only this user message may become a web query
        self._pending_focus: list[str] = []
        self._steered = False
        self.text_only: str | None = None  # the kind of the latest work step when it wrote text only, nothing since
        self.text_only_streak = 0
        self.bare = False  # System 2's latest step was only the word done: nothing left to do, no answer written
        self.nothing_new = True  # no work since the agent last talked to the user (or since the request)
        self.reopened = False  # an answer that was to end the work said it was not done, and no step has run since
        self.short = 0  # answers of this request that said they lacked what it asks for, and were asked for again
        self.refused = 0  # replies in a row that System 2's provider refused
        self.pushed = False  # this request has sent a bare "done" back once: its latest call had failed
        self.shadowed = False  # end == "s2": System 1 would have ended the work before the step now being written
        # System 1 would end the work (end == "next"): the step System 2 was asked for first, and System 1's decision
        self.ending: tuple[str, Decision] | None = None
        self.decisions: list[Decision] = []
        self.s1_missed = 0  # decisions in a row System 1 did not answer
        self.s1_errors: set[str] = set()  # why it did not, each said to the user once
        self.counts: dict[str, int] = {}
        self._reported: set[str] = set()
        self._call_ids: set[str] = set()
        self._task: asyncio.Task | None = None
        self._handling: asyncio.Task | None = None
        self._spawned: set[asyncio.Task] = set()
        self._stopping = self._closed = False
        self._finish_after_replies = False
        self.limit_reached = False
        self.unusable = 0
        self._opening: asyncio.Task | None = None
        # What System 1 took over from the classic loop, one object each (drexcules/abilities/): each keeps its own
        # state and reads the shared state above through this runtime.
        self.look = Look(self)
        self.search = Search(self)
        self.related = Related(self)
        self.documents = Documents(self)
        self.web = Web(self)
        self.check = Check(self, project_rules)
        self.finish = Finish(self)
        self.status = Status(self)
        self.floor = Floor(self)
        self.watch = Watch(self)
        self.guard = Guard(self)
        self.forget = Forget(self)
        self.abilities = (
            self.look,
            self.search,
            self.related,
            self.documents,
            self.web,
            self.check,
            self.finish,
            self.status,
            self.floor,
            self.watch,
            self.guard,
            self.forget,
        )
        self.toolbox = Toolbox(cwd, on_output=self._on_output)
        self.toolbox.look = self.look.asked
        self.toolbox.search = self.search.asked
        self.toolbox.web_search = self.web.asked

    # ------------------------------------------------------------------ public
    def set_system1(self, model: System1) -> None:
        """A walk under way may still use the current backend. Close it at session end."""
        self._retired.append(self.s1)
        model.usage = self.s1.usage
        self.s1 = model
        self.search.client = None

    def check_budget(self) -> None:
        """Check immediately before each physical attempt. The counter advances without yielding."""
        if self._stopping or self._closed:
            raise asyncio.CancelledError
        requests = self.settings.max_requests
        budget = self.settings.budget_usd
        spent = self.s1.usage.cost_usd + self.s2.usage.cost_usd
        if requests is not None and self.s1.usage.requests + self.s2.calls >= requests:
            unit = "request" if requests == 1 else "requests"
            reason, message = "max_requests", f"Reached the session limit of {requests} model {unit}."
        elif budget is not None and spent >= budget:
            reason, message = "budget_usd", f"Reported session cost ${spent:.6f} reached the ${budget:g} budget."
        else:
            return
        self.limit_reached = True
        self.emit({"type": "limit", "reason": reason, "text": message})
        self.interrupt(message)
        # Never turn a denied request into a provider failure, a retry or a local fallback.
        raise asyncio.CancelledError

    def start(self) -> None:
        if self.settings.inspect:
            self.emit({"type": "mode", "inspect": True})
        if self.settings.max_requests is not None or self.settings.budget_usd is not None:
            self.s1.usage.before_request = self.check_budget
        self._task = asyncio.get_running_loop().create_task(self._loop())
        self._opening = self.spawn(self.search.open())  # the code index, built beside the first request

    def resume(self, state: sessions.State, journal: Path | None) -> None:
        """Go on from a saved session (`drexcules --resume`), before `start`: System 2's thread and System 1's timeline as
        they were, the session's journal appended to. An answer the agent's question waits for is still one."""
        if journal is not None and journal != self.journal_path:
            self.drop()
            self.journal_path, self.journal = journal, sessions.open_journal(journal)
        rules = self.thread[0]
        self.thread = list(state.thread)
        # A saved coding-only instruction would keep steering unrelated questions back to the project.
        if (
            self.thread
            and isinstance(self.thread[0], SystemMessage)
            and self.thread[0].content.startswith("You are an agent running inside Callosum, an agent harness.")
        ):
            self.thread[0] = rules
        # Continue against the full session spend. Explicit per-limit overrides take precedence.
        if self.settings.max_requests is None:
            self.settings.max_requests = state.max_requests
        if self.settings.budget_usd is None:
            self.settings.budget_usd = state.budget_usd
        if state.inspect or self.settings.inspect:
            self.settings = self.settings.for_inspection()
            end = int(bool(self.thread) and isinstance(self.thread[0], SystemMessage))
            self.thread[:end] = [SystemMessage(content=prompts.INSPECT)]
        self.inbox = list(state.inbox)
        self._call_ids = {c.id for m in self.thread if isinstance(m, AssistantMessage) for c in m.tool_calls}
        now = time.monotonic()
        self.timeline.start = now - state.elapsed
        self.timeline.entries = [
            Entry(self.timeline.start + e["t"], e["kind"], e["text"], e["label"]) for e in state.timeline
        ]
        if self.settings.inspect or state.documents is not None:
            self.specs = self._tools(bool(state.documents))
        if state.phase == "asking":
            self.phase, self.request = "asking", state.request
        self.look.oriented = len(self.thread) > 2  # the folder was shown in the session's first request
        self.look.seen.spans = {path: [(a, b) for a, b in spans] for path, spans in state.seen.items()}
        self.look.seen.stamps = {path: tuple(stamp) for path, stamp in state.stamps.items()}
        self.search.target = Path(state.target) if state.target else None
        self.counts = dict(state.counts)
        spent = state.usage
        if "s2" in spent:  # the session's spend goes on, as when /system2 switches the model
            self.s2.usage = Usage.model_validate(spent["s2"])
            self.s2.cancelled = Usage.model_validate(spent.get("s2_cancelled", {}))
            self.s2.calls = spent.get("s2_calls", 0)
            self.s2.incomplete = spent.get("s2_incomplete", 0)
        if "s1" in spent:
            prior = spent["s1"]
            self.s1.usage = System1Usage(**prior)
            if "requests" not in prior:  # old sessions counted completed and failed decisions
                self.s1.usage.requests = self.s1.usage.asks + self.s1.usage.failed
        self.emit({"type": "resumed", "cwd": str(self.cwd), "messages": len(self.thread)})

    def drop(self) -> None:
        """Close the journal of a runtime that never started: emptied, it goes (a session resumed instead)."""
        if self.journal is not None:
            self.journal.close()
            self.journal = None
        if self.journal_path is not None and self.journal_path.is_file() and self.journal_path.stat().st_size == 0:
            self.journal_path.unlink()

    def save(self) -> None:
        """The session's state beside its journal, to resume it from: whenever it waits for the user, and as it closes."""
        if self.journal_path is not None:
            try:
                sessions.save(self, sessions.state_path(self.journal_path))
            except OSError as e:  # a full disk must not end the session
                self.emit({"type": "error", "text": f"the session's state was not saved: {e}"})

    def say(self, text: str) -> None:
        if text.strip():
            self.idle.clear()
            self.queue.put_nowait(UserSaid(text.strip()))

    def interrupt(self, why: str = "the user pressed stop") -> None:
        """Preempt a pending model decision. No queued step may dispatch work ahead of Stop."""
        if self._closed or self._stopping:
            return
        self._stopping = True
        if self._handling is not None:
            self._handling.cancel()
        self.queue.put_nowait(Stop(why))

    async def wait_idle(self) -> None:
        """Wait for the active request and any messages queued as it finished."""
        while not self._closed:
            await self.idle.wait()
            if self._closed:
                return
            await self.queue.join()
            if self.idle.is_set() and self.queue.empty():
                return

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        await self.halt("the session closed", everything=True)
        if self.documents.index_job is not None:
            await self.documents.index_job.kill("the session closed")  # a later build resumes where it stopped
        tasks = list(self._spawned)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        # The event consumer has exited. Release any waiter draining the queue.
        while not self.queue.empty():
            self.queue.get_nowait()
            self.queue.task_done()
        self.idle.set()
        await asyncio.gather(*(s.aclose() for s in [self.s1, *self._retired]), return_exceptions=True)
        self._retired.clear()
        self.s1.usage.before_request = None
        if not self.busy:  # mid-step the thread is half a step: the last state saved at a wait stands
            self.save()
        if self.journal:
            self._record({"type": "thread", "messages": [m.model_dump() for m in self.thread]})
            if self.journal:
                self.journal.close()
                self.journal = None

    @property
    def busy(self) -> bool:
        return self.gen is not None or bool(self.batch)

    def stats(self) -> dict:
        u, s1 = self.s2.usage, self.s1.usage
        return {
            "model_requests": self.s2.calls + s1.requests,
            "cost_usd": round(u.cost_usd + s1.cost_usd, 9),
            "cost_incomplete": self.s2.incomplete + s1.unreported,
            "s2_calls": self.s2.calls,
            "s2_incomplete": self.s2.incomplete,
            "s2_input_tokens": u.input_tokens,
            "s2_output_tokens": u.output_tokens,
            "s2_cache_read_tokens": u.cache_read_tokens,
            "s2_cache_write_tokens": u.cache_write_tokens,
            "s2_reasoning_tokens": u.reasoning_tokens,
            "s2_cost_usd": round(u.cost_usd, 9),
            "s2_cancelled_cost_usd": round(self.s2.cancelled.cost_usd, 9),
            "s1_requests": s1.requests,
            "s1_questions": s1.questions,
            "s1_rate_limited": s1.rate_limited,
            "s1_unreported": s1.unreported,
            "s1_asks": s1.asks,
            "s1_failed": s1.failed,
            "s1_ms": round(s1.total_ms),
            "s1_input_tokens": s1.input_tokens,
            "s1_output_tokens": s1.output_tokens,
            "s1_cost_usd": round(s1.cost_usd, 9),
            "moves": dict(self.counts),
        }

    # ------------------------------------------------------------------ plumbing
    def emit(self, event: dict) -> None:
        event = {"t": round(time.monotonic() - self.timeline.start, 3), **event}
        if self.journal and event["type"] not in UNJOURNALED:
            self._record(event)
        if self._emit is None:
            return
        try:
            self._emit(event)
        except Exception as exc:
            # Reporting an error through the same failed renderer must not kill the event loop
            # or leave wait_idle() waiting forever. Send one diagnostic without recursion.
            self.display_error = f"Cannot display {event['type']} ({type(exc).__name__})."
            try:
                self._emit({"t": event["t"], "type": "error", "text": self.display_error})
            except Exception:
                self._emit = None
                self.interrupt("the display stopped responding")

    def _record(self, event: dict) -> None:
        assert self.journal is not None
        try:
            self.journal.write(json.dumps(event, default=str) + "\n")
            self.journal.flush()
        except OSError as exc:
            failed, self.journal = self.journal, None
            with contextlib.suppress(OSError):
                failed.close()
            self.emit({"type": "error", "text": f"Cannot update the session journal ({exc})."})

    def _on_output(self, job: Job, text: str) -> None:
        self.emit({"type": "tool_output", "id": job.call.id, "text": text})
        self.watch.printed(job)

    def spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._spawned.add(task)
        task.add_done_callback(self._spawned.discard)
        return task

    async def _loop(self) -> None:
        while True:
            event = await self.queue.get()
            if self._stopping and not isinstance(event, Stop):
                # The stop handler settles the whole batch, including completed calls.
                self.queue.task_done()
                continue
            self._handling = asyncio.create_task(self._handle(event))
            try:
                await self._handling
            except asyncio.CancelledError:
                if self._closed or not self._stopping:
                    raise
            except Exception as e:  # the session must survive a bug in one handler
                self.emit({"type": "error", "text": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()})
                await self.halt("an internal error", everything=False)
                self.finish_work(stopped=True)
            finally:
                self._handling = None
                if isinstance(event, Stop):
                    self._stopping = False
                self.queue.task_done()

    async def _handle(self, event: object) -> None:
        match event:
            case UserSaid(text=text):
                await self._on_user(text)
            case GenDone():
                await self._on_gen_done(event)
            case SideDone():
                self.floor.side_done(event)
                if not self.floor.sides:
                    if self._finish_after_replies:
                        self.finish_work()
                    elif self.phase == "asking":
                        self.save()
                        self.idle.set()
            case ToolDone(job=job):
                await self._on_tool_done(job)
            case WatchDue(job=job, quiet=quiet):
                await self.watch.due(job, quiet)
            case IndexWatch(job=job):
                await self.documents.watch(job)
            case IndexMore(job=job, why=why):
                await self.documents.more(job, why)
            case Stop(why=why):
                if (
                    not self.idle.is_set()
                    or self.phase != "idle"
                    or self.floor.sides
                    or any(j.status == "running" for j in self.jobs.values())
                ):
                    self.inbox.append(prompts.STOP_NOTE.format(text=f"({why})"))
                    self.timeline.add("note", f"stopped: {why}")
                    await self.halt(why, everything=True)
                    self.finish_work(stopped=True)

    # ------------------------------------------------------------------ System 1
    async def decide(
        self,
        name: str,
        allowed: list[str],
        fallback: str,
        now: str,
        moment: str,
        subject: str | None = None,
        extra: dict[str, Question] | None = None,
        threshold: float | None = None,
    ) -> Decision:
        """One decision, and any `extra` questions asked along in the same request (no added latency). Under
        `threshold` (the setting's, unless given) the decision is the fallback's; at 0 System 1's likeliest option
        always stands, and the fallback is only for when it does not answer."""
        if len(allowed) == 1 and not extra:  # nothing to choose: no ask
            decision = Decision(name, moment, allowed[0], subject=subject)
        else:
            # the watch is about the running command, not the whole work: a brief state (a third of the tokens)
            # A new batch of indexed pages needs the earlier retrieval history too.
            gathering = name == "move" and "done" not in allowed and not self.documents.fresh
            state = self.timeline.render(now, recent=BRIEF if name == "watch" else None, gathering=gathering)
            questions = move_questions(allowed) if name == "move" else {name: question(name, allowed)}
            asked = await self.s1.ask(state, {**questions, **(extra or {})})
            self.s1_missed = self.s1_missed + 1 if asked.error else 0
            if self.s1_missed >= 2 and (why := (asked.error or "").splitlines()[0][:300]) not in self.s1_errors:
                # A key the console refuses (401) left only "no answer" on each decision: the agent went on by
                # defaults, and nothing told the user why. Twice in a row, as one refused or slow ask is no news.
                self.s1_errors.add(why)
                text = f"System 1 did not answer twice in a row ({why}). Until it does, its moves are the defaults."
                self.emit({"type": "s1_error", "text": text})
            bar = self.settings.threshold if threshold is None else threshold
            answer = move_answer(asked.answers, allowed) if name == "move" else asked.answers.get(name)
            choice, probs = threshold_choice(answer, bar)
            if choice is not None and choice not in allowed:
                choice = None
            decision = Decision(
                name,
                moment,
                choice or fallback,
                choice=max(probs, key=lambda k: probs[k]) if probs else None,
                probabilities={k: round(v, 4) for k, v in probs.items()},
                fallback=choice is None,
                latency_ms=round(asked.latency_ms),
                error=asked.error,
                subject=subject,
                extra={k: _plain(asked.answers.get(k)) for k in extra or {}},
            )
        if name == "move" and not decision.fallback:
            group = next(g for g, moves in MOVE_GROUPS.items() if decision.action in moves)
            decision.extra["path"] = f"{group} → {decision.action}"
        self.decisions.append(decision)
        self.emit(decision.event())
        return decision

    def failed(self) -> bool:
        """A call of System 2's latest step in this request ran and failed. A held call does not count: System 1 held
        it, and what comes next is System 1's to judge (ask the user, say, or go on)."""
        if not self.steps:
            return False
        for m in reversed(self.thread):
            if not isinstance(m, ToolResultMessage):
                return False
            if m.result.status == "error":
                return True
        return False

    # ------------------------------------------------------------------ the user
    @property
    def pending_request(self) -> str:
        """Apply a correction to tool screening even if it arrived during generation."""
        if not self._pending_focus:
            return self.request
        parts = [] if self._steered else [self.request]
        return "\n".join([*parts, *self._pending_focus])

    def refocus(self, text: str, *, steer: bool = False) -> None:
        """Revisit the evidence after the current batch has settled, never halfway through a change."""
        if steer:
            self._pending_focus.clear()
            self._steered = True
        self._pending_focus.append(text)
        self.unseen += 1

    async def aim(self, text: str, *, new: bool = False, steer: bool = False) -> None:
        """Share the user's correction with mechanical tools as well as the two conversation histories."""
        if self._opening is not None:
            await asyncio.shield(self._opening)
        folder = await asyncio.to_thread(folder_for, text, self.cwd)
        self.latest_input = text
        if new or steer:
            self.request = text
        else:
            self.request = f"{self.request}\n{text}".strip()
            if folder in (None, self.cwd.resolve()) and self.documents.folder is not None:
                folder = self.documents.folder
        if not new:
            self.search.new_request()
            self.related.new_request()
            self.documents.new_request()
            self.look.in_a_row = 0
            self.check.refocus(steer=steer)
        if steer:
            self.trigger, self.text_only, self.text_only_streak = None, None, 0
        await self.search.aim(text)
        if folder is not None and self.settings.workspace:
            await self.documents.aim(folder)
        documents = self.documents.folder is not None
        if self.specs is None or (documents and not any(s.name == "sql" for s in self.specs)):
            self.specs = self._tools(documents)
        self.toolbox.folder = self.documents.folder or self.cwd
        if self.settings.scout:
            elsewhere = folder is not None and folder != self.cwd.resolve()
            await self.look.first(text, folder if elsewhere else None)

    async def _on_user(self, text: str) -> None:
        self._finish_after_replies = False  # New work can arrive before the last reply lands.
        self.emit({"type": "user", "text": text})
        self.guard.user_wrote()
        if self.phase in ("idle", "asking"):
            new = self.phase == "idle"  # a new request, not the answer to the agent's question
            before = self.spawn(asyncio.to_thread(self.finish.found)) if new and not self.settings.inspect else None
            if new:
                if len(self.thread) > 1 and isinstance(facts := self.thread[1], SystemMessage):
                    # "Today" can change while the session is open or saved.
                    self.thread[1] = SystemMessage(content=prompts.update_date(facts.content))
                for ability in self.abilities:
                    ability.new_request()
                self.wrote, self.trigger = False, None
                self.steps, self.request_at, self.text_only, self.text_only_streak = 0, time.monotonic(), None, 0
                self.spent_at = self.stats()
                self.reopened, self.short, self.pushed = False, 0, False
                self.unusable = self.refused = 0
                self.limit_reached = False
            self.timeline.add("user", text, "answer to the agent's question" if self.phase == "asking" else "")
            self.inbox.append(text if not self.inbox else f'The user wrote: "{text}"')
            self.phase, self.nothing_new = "working", True
            self.idle.clear()
            if self.s1.usage.before_request:
                self.check_budget()  # A resumed session may already be out of budget.
            await self.aim(text, new=new)
            if before is not None:  # read alongside the scout; System 2 has changed nothing yet
                self.finish.before = await before  # what System 1's receipt will not count as this request's
            await self.step("the user has just written")
            return
        if not self.busy:  # between steps, waiting on background jobs
            self.timeline.add("user", text, "while the agent waited")
            self.inbox.append(prompts.FOLD_NOTE.format(text=text))
            self.refocus(text)
            self.phase = "working"
            await self.step("the user has just written")
            return
        await self.floor.take(text)

    # ------------------------------------------------------------------ what comes next
    async def step(self, why: str, without: tuple[str, ...] = ()) -> None:
        """The work channel is free. System 1 takes a step of its own (it opens what a failure points at, runs a check
        again, ends the work) or has System 2 write one thing: a change, a command, words. Nothing here hands the
        loop to System 2: every request it gets ends on the cue of the one thing System 1 decided comes next."""
        if self.busy or self.phase not in ("working", "waiting"):
            return
        self.phase = "working"
        if self._pending_focus:
            await self.aim("\n".join(self._pending_focus), steer=self._steered)
            self.latest_input = self._pending_focus[-1]
            self._pending_focus.clear()
            self._steered = False
        if self.steps >= self.settings.max_steps:
            if self.text_only and not self.bare and not self.unseen:
                self.finish_work()
                return
            self.limit_reached = True
            self.emit({"type": "limit", "text": f"Reached the limit of {self.settings.max_steps} steps."})
            self.inbox.append("[callosum] The step budget for this request is spent: stop here.")
            self.launch("done")
            return
        news = any(n.startswith(MUST_SEE) for n in self.inbox)  # not yet seen by System 2: its answer predates them
        if self.unseen or news:  # never finish past a message System 2 has not seen yet: it may change the work
            self.text_only, self.text_only_streak = None, 0
        if self.text_only and await self.finish.held():  # System 2 answered, so the work may end here: past the gate
            return
        if self.text_only_streak >= 2 and self.bare:  # twice only "done", and System 1 not sure: System 2 says why
            self.launch("done")
            return
        if self.text_only_streak >= 2:  # System 2 twice found nothing left to do: its answer stands
            self.finish_work()
            return
        if self.settings.end == "s2" and self.text_only:
            if self.bare and (receipt := await self.finish.receipt()):  # it wrote only "done": the facts are the answer
                self.emit({"type": "agent", "kind": "done", "text": receipt, "receipt": True})
            self.finish_work()  # System 2 answered the `last` cue: in this mode its answer ends the work
            return
        moment = f"step {self.steps}: {why}"
        if not self.text_only:
            await self.look.follow()  # System 1's own step: it opens the code the latest failure points at
            if (
                not self.unseen
                and not news
                and (await self.check.incomplete(moment) or await self.guard.redirect(moment))
            ):
                return
        related = await self.related.prepare() if not self.text_only else []
        if self.trigger in WORK and not self.unseen and not news and not related and self.look.same_again():
            # A step that only asked to see more changes nothing about what comes next: System 2 is asked for the
            # same thing again, with what it needed now in view. A fact, so no ask.
            looked = self.look.in_a_row + 1
            self.emit(Decision("move", moment, self.trigger, extra={"rule": "looked"}).event())
            self.launch(self.trigger)
            self.look.in_a_row = looked
            return
        check = None if self.text_only or self.unseen else await self.check.due()
        mine = ["answer"] if self.settings.inspect else [*WORK, *(["check"] if check is not None else [])]
        if related:
            mine.append("open")
        if self.web.offered and not self.text_only:
            mine.append("web")
        if self.search.offered and not self.text_only:
            mine.append("search")  # System 1's own: a walk of the project's tree for the request, once
        if self.documents.offered and (not self.text_only or self.documents.fresh):
            # System 1's own: a search of the folder's documents, once a request, and again as more is read (an answer
            # of System 2's from the few read so far does not end that: the new pages may hold what it lacked)
            mine.append("documents")
        allowed = [*mine, "speak", "ask", "done"] if self.settings.user_present else [*mine, "done"]
        # the index is worth a wait while its next search is seconds away: before a big folder's first pages are in
        soon = (job := self.documents.indexing()) is not None and not job.glimpsed
        if soon:  # not for a command System 1 moved to the background: a server never ends (Terminal-Bench, 5 stalls)
            allowed.insert(allowed.index("done"), "wait")
        if (self.nothing_new or self.unseen or self.floor.sides) and "speak" in allowed:
            # a reply on the side is on its way to the user: a status beside it says the same twice (21 Nov 2026)
            allowed.remove("speak")
        if self.unseen or news or not self.steps:
            # Before System 2's first step there is nothing to end: an answer from what System 1 found is one round
            # either way, and with its tools on System 2 can ask to see more when that falls short.
            allowed.remove("done")
        if "ask" in allowed and (not self.steps or self.text_only):
            # Before System 2's first step nothing has been looked at, so a question is premature: with its tools on
            # System 2 looks first, and a real ambiguity left after that still reaches the user in its answer. Right
            # after System 2 has written to the user, its words are in front of them: a second message to ask only
            # repeats them. (18 Nov 2026, from the home folder: "which folder do you mean?" for a subfolder, which
            # exists, and "Which of these do you want?" right after an answer that had offered the same.)
            allowed.remove("ask")
        fallback = "done" if self.text_only else self._default(check)
        reads = self.settings.review in ("gate", "sure") and "done" in allowed and self.wrote and self.check.last_ok
        if reads and not self.text_only:
            p = await self.finish.review(moment)
            current = await self.finish.changed(observe=True)
            if p is not None and p >= self.settings.review_hi and await self.finish.held(current):
                return
            if p is not None and p >= self.settings.review_hi and (receipt := await self.finish.receipt(current)):
                self.finish.by_receipt(receipt)  # sure of the change as it stands: no step goes to a check
                return
            if self.settings.review == "gate" and self.finish.doubted(p):
                self.launch("edit")
                return
        # Rules first: where the answer is a fact, code decides it, and System 1 is asked only what is left to judge.
        quiet = not self.settings.user_present and not self.text_only
        failed = self.settings.fail_rule and not self.text_only and (self.failed() or self.check.failed)
        if failed:
            # The latest call failed: the work goes on, and System 1 says only how (in the everyday-task runs it
            # carried on at 1,030 of 1,128 such moves; 91 of the 96 runs it ended there passed, so the rule costs at
            # most a step).
            allowed = list(mine)
        elif quiet and not (self.wrote and self.check.last_ok and not self.check.unchecked) and "done" in allowed:
            # Nobody to speak to, System 2 still working, and nothing written yet or the change not checked: the
            # work is not over (on 245 replayed SWE-bench runs System 1 said done at 1 of 979 moments before the
            # first write).
            allowed.remove("done")
        allowed = [a for a in allowed if a not in without]
        now = (
            f"The agent's work channel is free: {why}. Steps since the user's latest message: {self.steps}, over "
            f"{ago(time.monotonic() - self.request_at)}. "
            f"{self.status.heard()}{self.status.background()}{self.status.latest_output()}"
        )
        if self.unseen:
            now += "\nThe agent has not yet seen what the user wrote while it worked: it goes in with the next step."
        if any(n.startswith(AGAIN) for n in self.inbox):
            now += "\nSystem 1's new search of the documents found passages the agent has not seen: they go in next."
        now += self.check.says(check)
        if "documents" in allowed:
            now += self.documents.now()
        # git status can take 0.3 s on a large tree: once per move
        changed = await self.finish.for_move() if "done" in allowed or "speak" in allowed else {}
        if "done" in allowed:  # a change request is not met while nothing has changed
            listed = ", ".join(f"`{p}` ({v})" for p, v in sorted(changed.items())[:8])
            now += f"\nFiles this request has changed so far: {listed or 'none'}."
        extra: dict[str, Question] = {}
        if "done" in allowed:
            # A receipt requires a change. A written answer already stands.
            if changed and (not self.text_only or self.bare):
                extra["finish"] = question("finish")
            if self.text_only is None and self.status.latest_text():
                extra["promise"] = NoulQuestion(instructions=PROMISE)
            if self.text_only is None and not changed:
                extra["unmade"] = NoulQuestion(instructions=UNMADE)
            if self.text_only in WORK and not self.bare and self.short < SHORT_ANSWERS:
                extra["unfinished"] = NoulQuestion(instructions=UNFINISHED)
        status = await self.status.text(changed) if "speak" in allowed else ""
        if status:
            extra["status"] = NoulQuestion(instructions=SPEAK_STATUS.format(status=status))
        now += self.related.questions(related, extra)
        # System 1's likeliest option stands (threshold 0): the fallback is only for when it does not answer
        decision = await self.decide("move", allowed, fallback, now, moment=moment, extra=extra, threshold=0.0)
        opened = await self.related.open(related, decision)
        # An answer or a known check can consume high-confidence auxiliary
        # reads immediately. An explicit open still follows a chain of calls.
        if decision.action == "open" or (opened and decision.action not in ("check", "answer")):
            # The chosen code is in the shared session. It may itself point at a missing definition.
            # Candidates are consumed even if an answer was missing, so this cannot spin on one set.
            await self.step("System 1 checked the related code")
            return
        kind, probs = decision.action, decision.probabilities
        p = probs.get(kind, 1.0)
        own = [
            m for m in ("search", "documents", "web") if m in allowed and probs.get(m, 0.0) >= self.settings.search_bar
        ]
        if kind in WORK and own:
            # its own search first, where System 1 gives it this much: then the step it chose, with what it found
            mine_first = max(own, key=lambda m: probs[m])
            self.emit(
                Decision(mine_first, moment, mine_first, probabilities={mine_first: probs[mine_first], kind: p}).event()
            )
            kind = mine_first

        def carry_on() -> str:
            """The step that carries the work on when System 1's first choice does not stand: its likeliest."""
            ranked = sorted((k for k in mine if k != "open" and k in probs and k in allowed), key=lambda k: -probs[k])
            return ranked[0] if ranked else self._default(check)

        if kind == "answer" and self.text_only and why == JUST_SAID:
            # Its answer is in front of the user and nothing has come in since: asked again, System 2 writes the same
            # answer twice (21 Nov 2026, live: "I can't tell you what fails..." and "I still can't say what fails..."
            # 3 s apart). The answer stands, unless `unfinished` says it falls short: then System 2 is told so.
            kind = "done"
        sure = p >= self.settings.threshold or decision.fallback
        if self.text_only and not sure:
            kind = "done"  # System 2 has answered, and System 1 is not sure that more is needed: the answer stands
        elif kind not in mine and not sure:
            # Stopping the work (to ask, to speak, to wait, to end it) takes a System 1 that is sure; carrying it on
            # does not. One more step costs seconds; work cut short costs the task.
            self.emit(
                Decision("sure", moment, carry_on(), probabilities={kind: p, "bar": self.settings.threshold}).event()
            )
            kind = carry_on()
        elif kind == "done" and not self.text_only and not decision.fallback and p < self.settings.done_sure:
            self.emit(
                Decision("sure", moment, carry_on(), probabilities={"done": p, "bar": self.settings.done_sure}).event()
            )
            kind = carry_on()
        enough = decision.extra.get("status")
        if kind == "speak" and isinstance(enough, float) and enough >= self.settings.threshold:
            self.status.show(status, "speak")  # where the work stands, from the facts; System 2 is not asked for it
            kind = carry_on()
        promise = decision.extra.get("promise")
        if kind == "done" and isinstance(promise, float) and promise >= self.settings.threshold:
            # System 2 said what it does next: finishing now would cut it off before its own check
            kind = carry_on()
            self.timeline.add("note", "The work looked done, but the agent's latest step says more is coming")
            self.emit(Decision("promise", moment, kind, probabilities={"more": promise, "none": 1 - promise}).event())
        unmade = decision.extra.get("unmade")
        if kind == "done" and isinstance(unmade, float) and unmade >= self.settings.threshold:
            # a change was asked for and none is there: the work does not end on System 1's word
            # (DeepSeek, 14 Nov 2026: an edit whose script failed, and a hunt for a source, ended with nothing changed)
            kind = carry_on()
            self.timeline.add("note", "The work looked done, but the change asked for has not been made")
            self.emit(Decision("unmade", moment, kind, probabilities={"unmade": unmade, "made": 1 - unmade}).event())
        unfinished = decision.extra.get("unfinished")
        if kind == "done" and isinstance(unfinished, float) and unfinished >= self.settings.threshold:
            # System 2's answer says it has not found or done what was asked: with no looking of its own it can
            # only say so, so the answer does not end the work. It is asked again and told to say what it needs to
            # see. (Haiku, 17 Nov 2026: asked where a function is, it answered "I can't name it from what I've been
            # shown; the next step is to read..." and the run ended there.)
            self.short += 1
            kind = self.text_only  # the same thing again (an answer, most often), now with the note on what to do
            self.text_only, self.text_only_streak = None, 0
            self.inbox.append(prompts.SHORT)
            self.timeline.add("note", "The agent's answer says it has not found or done what was asked: it goes on")
            self.emit(
                Decision(
                    "unfinished", moment, kind, probabilities={"unfinished": unfinished, "done": 1 - unfinished}
                ).event()
            )
        reads = kind == "done" and self.settings.review in ("back", "gate") and self.wrote and not self.finish.sent_back
        if reads and self.finish.doubted(
            await self.finish.review(moment)
        ):  # it would end the work, and doubts the change: once more
            kind = "edit"
        if kind == "done" and self.settings.end == "s2":
            # in System 2's shadow: here System 1 would have ended the work
            self.emit(
                {
                    "type": "shadow_done",
                    "step": self.steps,
                    "elapsed": round(time.monotonic() - self.request_at, 2),
                    "p": decision.probabilities.get("done"),
                    "fingerprint": await asyncio.to_thread(self.finish.fingerprint),
                }
            )
            self.shadowed, kind = True, "last"
        if kind == "done" and self.settings.end == "next" and not self.settings.user_present and not self.text_only:
            # Nobody is there to ask for more, so before the work ends System 2 is asked once whether anything is
            # left: if it answers, its answer ends the work; if it calls tools, System 1 judges whether they find out
            # something new (Terminal-Bench, 14 Nov 2026: Drexcules stopped at half a plain loop's steps, and the
            # plain loop's later steps, such as a fuzz test after its own tests passed, won the hidden tests).
            self.launch("last")
            assert self.gen is not None
            self.ending = (self.gen[0], decision)
            return
        if kind == "wait":
            self.phase = "waiting"
            self.emit({"type": "phase", "phase": "waiting"})
            return
        if kind == "check" and check is not None:
            # A new command needs an affirmative decision. No project check on fallback or a weak plurality.
            if check.previous is not None or (
                not decision.fallback and probs.get("check", 0) >= self.settings.threshold
            ):
                await self.check.run(check)
                return
            kind = "run"
        if kind == "web":
            await self.web.run()
            return
        if kind == "search":
            await self.search.run()
            return
        if kind == "documents":
            await self.documents.run()
            return
        if kind == "done" and self.text_only and not self.bare:
            self.finish_work()  # its latest step already answered the user
            return
        # A weak stop can already turn into a run. Aim that command at the
        # missing evidence without adding a step to a confident stop.
        if (
            kind == "run"
            and decision.action == "done"
            and not self.text_only
            and not decision.fallback
            and p < self.settings.done_sure
        ):
            self.check.target_interaction(changed, moment)
        if kind == "done":
            await self.finish.end(decision)
            return
        self.launch(kind)

    def _default(self, check: Plan | None) -> str:
        """The step when System 1 does not answer, from the facts: a known check after a change, else a command where
        the change has none, else what System 2 was last asked for. Before it was asked for anything: an answer to a
        question, a change otherwise. Never "carry on": System 2 is not handed the loop. (18 Nov 2026: the console
        refused an ask with 429, and "what is the revenue number in ...?" got the cue to make the change now.)"""
        if self.settings.inspect:
            return "answer"
        if check is not None and check.previous is not None:
            return "check"
        if self.check.unchecked:
            return "run"
        return self.trigger or ("answer" if self.request.rstrip().endswith("?") else "edit")

    # ------------------------------------------------------------------ System 2 writes one thing
    def launch(self, kind: str) -> None:
        """Ask System 2 for one thing. The request ends on its cue, after what happened since the last one."""
        self.counts[kind] = self.counts.get(kind, 0) + 1
        if kind in WORK:
            if self.trigger is None and kind in ("edit", "run") and not self.settings.inspect:
                self.check.first_step()
            self.trigger = kind
        self.look.in_a_row, self.check.failed = 0, False
        cue = prompts.UNCHECKED if kind == "run" and self.check.unchecked else prompts.CUES[kind]
        if kind == "answer" and self.settings.inspect:
            cue = prompts.INSPECT_ANSWER
        choice = prompts.TOOL_CHOICE[kind]
        content = "\n\n".join([*self.inbox, cue])
        # A cue for a step of the work rides in the latest tool result, with the notes: the thread then grows as a
        # plain agent's, so a provider that drops earlier reasoning after each user turn (Anthropic, DeepSeek) keeps
        # its cache. A cue for words alone (speak, ask, done) is a user turn of its own: inside a tool result, Claude
        # sometimes ended the turn without a word (14 Nov 2026).
        self.thread = (
            with_note(self.thread, content)
            if kind in STEPS
            else [
                *self.thread,
                UserMessage(content=content),
            ]
        )
        self.inbox.clear()
        self.unseen = 0
        gen_id = new_id()
        task = self.spawn(self.generate(gen_id, kind, list(self.thread), choice, GenDone))
        self.gen = (gen_id, kind, task)
        self.emit({"type": "s2_start", "id": gen_id, "kind": kind, "cue": content})

    def again(self, kind: str) -> None:
        """The same request to System 2 once more: the thread as it stands, which already ends on its cue."""
        gen_id = new_id()
        task = self.spawn(self.generate(gen_id, kind, list(self.thread), prompts.TOOL_CHOICE[kind], GenDone))
        self.gen = (gen_id, kind, task)
        self.emit({"type": "s2_start", "id": gen_id, "kind": kind, "cue": "(the same request again)"})

    async def generate(
        self, gen_id: str, kind: str, messages: list[Message], choice: str, done, text: str = "", context: str = ""
    ) -> None:
        try:
            message = await self.s2.generate(
                messages,
                self.specs,
                choice,
                before_request=self.s1.usage.before_request,
                on_text=lambda t: self.emit({"type": "s2_text", "id": gen_id, "kind": kind, "text": t}),
                on_reasoning=lambda t: self.emit({"type": "s2_reasoning", "id": gen_id, "kind": kind, "text": t}),
            )
        except Exception as exc:
            # A broken stream adapter must post a terminal event, too. Its exception can include private data.
            message = AssistantMessage(stop="error", error=f"provider stream failed ({type(exc).__name__})")
        if done is GenDone:
            await self.queue.put(GenDone(gen_id, kind, message))
        else:
            await self.queue.put(SideDone(gen_id, kind, text, message, context))

    @staticmethod
    def invalid_note(msg: AssistantMessage) -> str:
        names = ", ".join(bad.name[:60] or "unknown" for bad in msg.invalid_tool_calls[:10])
        return f"[callosum] Calls to {names} had unparsable arguments and did not run. Use valid JSON to retry."

    def generation_failed(self, why: str) -> None:
        text = f"System 2 failed: {why}"
        self.timeline.add("note", text)
        self.emit({"type": "agent", "kind": "error", "text": text})
        self.finish_work(stopped=True)

    async def _on_gen_done(self, event: GenDone) -> None:
        if self.gen is None or self.gen[0] != event.id:
            return  # a generation stopped by a steer or a stop
        kind = self.gen[1]  # what System 2 was asked for
        self.gen = None
        msg = self.unique_calls(event.message)
        self.emit(
            {
                "type": "s2_done",
                "id": event.id,
                "kind": kind,
                "text": msg.text,
                "calls": [c.model_dump() for c in msg.tool_calls],
                "error": msg.error,
                "usage": msg.usage.model_dump(),
            }
        )
        ending = self.ending[1] if self.ending is not None and self.ending[0] == event.id else None
        self.ending = None
        news = self.unseen or any(n.startswith(MUST_SEE) for n in self.inbox)
        if ending is not None and not news:
            failed = bool(msg.error) or msg.stop == "error"
            empty = not msg.tool_calls and not msg.text.strip() and msg.stop != "length"
            # a write or an edit is new work whatever System 1 would make of it: it sees only the path (Terminal-Bench,
            # 14 Nov 2026: DeepSeek's fix to submitLead.ts was taken for a re-check and dropped, and the task failed)
            changes = any(c.name in ("write", "edit") for c in msg.tool_calls)
            if failed or empty or (msg.tool_calls and not changes and not await self.finish.more_work(msg)):
                await self.finish.end(ending)  # this step is dropped, as when System 1 ends the work at once
                return
            if msg.tool_calls:
                self.timeline.add("note", "The work looked done, but the agent's next step finds out more: it goes on")
        if (msg.error or "").startswith(REFUSED) and self.refused < REFUSALS:
            # A refusal is the provider's judgment of one reply, not of the request: the same request is sent again
            # before the session fails. (Terminal-Bench, 19 Nov 2026: Sonnet's tenth step on a task about breaking a
            # Vigenere cipher came back refused, the run ended there with 2 of 6 tests, and its second run passed.)
            self.refused += 1
            self.timeline.add("note", "System 2's provider refused its reply: it is asked for the same thing again")
            self.emit(Decision("refused", f"step {self.steps}: {kind}", kind, extra={"again": self.refused}).event())
            self.again(kind)
            return
        if msg.error or msg.stop in ("error", "aborted"):
            self.generation_failed(msg.error or f"provider returned {msg.stop}")
            return
        if not msg.tool_calls and (msg.stop == "length" or msg.invalid_tool_calls or not msg.text.strip()):
            # An incomplete step is never a final answer. Keep empty/invalid assistant messages out of the
            # provider thread. System 1 sees what happened and decides the next cue, within a finite budget.
            self.unusable += 1
            self.steps += 1
            if msg.stop == "length":
                reason = prompts.CUT_OFF
            elif msg.invalid_tool_calls:
                reason = self.invalid_note(msg)
            else:
                reason = "[callosum] Your reply was empty. Return a usable step or a complete answer."
            self.timeline.add("note", reason)
            self.text_only, self.text_only_streak, self.nothing_new = None, 0, False
            if self.limit_reached or self.unusable >= 3:
                self.generation_failed("no usable reply within the retry or step limit")
                return
            self.inbox.append(reason)
            if not self.unseen and kind in ("speak", "ask", "done") and self.steps < self.settings.max_steps:
                self.launch("answer")
            else:
                await self.step("the step returned no usable answer or calls", without=("done", "ask", "speak"))
            return
        self.unusable = 0
        failed = self.failed()  # of the step before this one: the thread still ends on its results
        self.thread.append(msg)
        self.steps += 1
        self.refused = 0
        if kind in WORK and msg.tool_calls:
            # What System 2 wrote against what System 1 asked for. Its calls run all the same; the count shows how
            # often System 1 composed it wrong. A step that holds what was asked for is on cue whatever comes with it
            # (a change and its check in one step: 13 of the 18 steps counted before this, 17 Nov 2026).
            wanted = {"edit": {"edit", "write"}, "run": {"bash", "py", "sql"}, "answer": set()}[kind]
            wrote = {c.name for c in msg.tool_calls} - {"look", "read"}
            if other := sorted(wrote) if wrote and not wrote & wanted else []:
                self.counts["off_cue"] = self.counts.get("off_cue", 0) + 1
                self.emit(Decision("cue", f"step {self.steps}: {kind}", "off", extra={"wrote": other}).event())
        if self.shadowed and msg.tool_calls:  # System 1's word on the step it would have cut, for the record
            self.spawn(self.finish.more_work(msg))
        self.shadowed = False
        if msg.invalid_tool_calls:
            self.inbox.append(self.invalid_note(msg))
        if msg.tool_calls:
            if msg.text.strip():
                self.timeline.add("step", msg.text, kind)
            self.text_only, self.text_only_streak, self.nothing_new, self.reopened = None, 0, False, False
            await self.start_batch(msg)
            return
        bare = kind in STEPS and msg.text.strip().lower().strip(".!`* ") == "done"
        if bare and failed and self.settings.fail_rule and not self.pushed:
            # The fail rule, for a step answered with "done" alone: the call before it failed, so the work goes on.
            # Once a request, so that a System 2 that means it cannot wedge the session. (Terminal-Bench, 19 Nov
            # 2026: Sonnet's edit script exited 1, it answered the run cue with "done", System 1 was not sure more
            # was needed, and the work ended on a receipt that said no command had run since the change: 0 of 37
            # tests.)
            self.pushed = True
            self.inbox.append(prompts.FAILED_NOT_DONE)
            self.timeline.add("note", "The agent says nothing is left to do, but its latest call failed: it goes on")
            self.text_only, self.text_only_streak = None, 0
            # how it goes on is System 1's to say, as after any failed call
            await self.step(
                "the agent said nothing is left, but its latest call failed", without=("done", "ask", "speak")
            )
            return
        if bare:
            # System 2 says only that nothing is left to do: the ending is System 1's (its receipt, or its cue for an
            # answer), and no summary is written to be thrown away or said twice.
            self.timeline.add("note", "The agent says nothing is left to do")
            self.text_only, self.text_only_streak, self.bare = kind, self.text_only_streak + 1, True
            await self.step("the agent says nothing is left to do")
            return
        self.bare = False
        self.timeline.add("say", msg.text or "(nothing)", kind)
        self.emit({"type": "agent", "id": event.id, "kind": kind, "text": msg.text})
        self.status.last_said, self.nothing_new = time.monotonic(), True
        if self.limit_reached:
            self.finish_work(stopped=True)
            return
        if self.unseen:  # the user wrote while this was being written: their message comes first
            self.text_only = None
            await self.step("the user wrote while the agent was writing to them")
            return
        if kind == "ask" and not await self.floor.asks():
            # asked for a question, System 2 wrote none ("the request was clear, so I'll just run it now"): waiting
            # for an answer no one needs to give would stall the work (DeepSeek, 3 of 45 runs of one task)
            self.timeline.add("note", "The agent asked the user nothing: the work goes on")
            self.text_only = None
            await self.step("the agent was to ask the user a question and asked nothing", without=("ask", "speak"))
            return
        if kind == "ask":
            self.phase = "asking"
            self.emit({"type": "phase", "phase": "asking"})
            self.save()
            if not self.floor.sides:
                self.idle.set()
            return
        if kind == "done":
            if not self.reopened and await self.finish.unfinished():
                # The answer that was to end the work says it is not done ("let me fix it before finalizing"), and it
                # was written with tools off: System 2 gets them back. (DeepSeek on Terminal-Bench, 14 Nov 2026: it
                # found a bug in its answer file while writing the answer, and the run ended; earlier runs ended on
                # "I haven't computed this yet" and on a query written out instead of run.)
                self.reopened, self.text_only, self.text_only_streak = True, None, 0
                self.inbox.append(prompts.REOPEN)
                self.timeline.add("note", "The agent's answer says the work is not done: it goes on")
                await self.step("the agent's answer says the work is not done yet", without=("done", "speak", "ask"))
                return
            self.finish_work()
            return
        if kind in STEPS:
            self.text_only, self.text_only_streak = kind, self.text_only_streak + 1
        else:
            self.text_only = None
        await self.step(JUST_SAID)

    # ------------------------------------------------------------------ a step's calls
    def _tools(self, documents: bool) -> list:
        """Keep the smaller tool set until the session needs tables or document pages."""
        if self.settings.inspect:
            return [LOOK]
        specs = SPECS if documents else CODE_SPECS
        return [*specs, PY] if self.settings.py else specs

    def unique_calls(self, msg: AssistantMessage) -> AssistantMessage:
        """Keep the provider's IDs unless absent or reused. Every call needs exactly one matching result."""
        if not msg.tool_calls:
            return msg
        calls = []
        for call in msg.tool_calls:
            if not call.id or call.id in self._call_ids or call.id in self.jobs:
                call = call.model_copy(update={"id": f"call_{new_id()}"})
            self._call_ids.add(call.id)
            calls.append(call)
        return msg.model_copy(update={"tool_calls": calls})

    async def start_batch(
        self, msg: AssistantMessage, *, owner: Owner | None = None, check: LocalCheck | None = None
    ) -> None:
        """Run tools in order. Consecutive readers may run together between two changes."""
        held: dict[str, str] = {}
        targets: dict[str, Path] = {}
        if owner is None:
            for call in msg.tool_calls:
                if why := validate_call(call, self.specs or []):
                    held[call.id] = why
                elif call.name in ("write", "edit"):
                    try:
                        targets[call.id] = changes.destination(self.toolbox.path(call.arguments["path"]))
                    except (ValueError, RuntimeError, OSError):
                        held[call.id] = "The destination path could not be resolved. No action taken."
            self.look.screen(msg, held)
        # Recheck at dispatch for controller-owned actions and malformed provider calls alike.
        if self.settings.inspect:
            for call in msg.tool_calls:
                if call.name != "look" and not (owner == "search" and call.name == "search"):
                    held[call.id] = "Inspection mode permits only local lookups. No action taken."
        await self.guard.screen(msg, held)
        previous: tuple[Job, ...] = ()
        readers: list[Job] = []
        for call in msg.tool_calls:
            if call.id in held:
                job = Job(call=call, number=0, owner=owner)
                job.finish(
                    "refused",
                    ToolResult(
                        call_id=call.id,
                        tool_name=call.name,
                        status="refused",
                        content=held[call.id],
                    ),
                )
            else:
                read = call.name in READ_ONLY
                dependencies = previous if read or not readers else tuple(readers)
                job = self.toolbox.start(call, dependencies, self._job_done, owner=owner, check=check)
                if read:
                    readers.append(job)
                else:
                    readers.clear()
                    previous = (job,)
                job.target = targets.get(call.id)
                if call.name == "bash":
                    self.watch.after(job, self.settings.first_watch_s)
            self.jobs[call.id] = job
            self.batch.append(job)
            who = " (System 1's own check)" if owner == "check" else " (System 1's own search)" if owner else ""
            self.timeline.add(
                "call", summary(call), f"#{job.number} {call.name}{who}" if job.number else f"held {call.name}"
            )
            self.emit(
                {
                    "type": "tool_start",
                    "id": call.id,
                    "number": job.number,
                    "name": call.name,
                    "summary": summary(call),
                    "held": call.id in held,
                    **({"own": True, "owner": owner} if owner else {}),
                }
            )
            if call.id in held:
                self.tool_done_event(job)
        await self.flush(step=True)

    def _job_done(self, job: Job) -> None:
        self.queue.put_nowait(ToolDone(job))

    def tool_done_event(self, job: Job) -> None:
        """Report a call's end once, to the UI and to System 1's timeline."""
        r = job.result
        if r is None or job.call.id in self._reported:
            return
        self._reported.add(job.call.id)
        if job.changed:
            self.wrote = True
            self.check.rechecked = False
        self.emit(
            {
                "type": "tool_done",
                "id": job.call.id,
                "status": job.status,
                "ok": r.status == "ok",
                "elapsed": round(job.elapsed, 2),
                "content": r.content[-4000:],
                "attached": job.attached,
                **({"change": asdict(job.change)} if job.change else {}),
            }
        )
        verb = {"done": "ended", "killed": "was stopped", "refused": "was held"}[job.status]
        evidence = r.content
        # A successful edit reports that bytes changed. The controller also needs to
        # see what changed before choosing another edit, a check or a receipt.
        if job.change and job.change.preview:
            evidence += "\nPatch excerpt:\n" + job.change.preview
        self.timeline.add(
            "result", evidence, f"#{job.number} {verb} ({r.status}) after {ago(job.elapsed)}, {len(r.content):,} chars"
        )

    async def _on_tool_done(self, job: Job) -> None:
        if job.status != "done":
            return
        self.tool_done_event(job)
        if job.attached:
            await self.flush(step=True)
            return
        r = job.result
        assert r is not None
        self.inbox.append(
            prompts.JOB_ENDED_NOTE.format(
                number=job.number, command=summary(job.call)[:200], elapsed=ago(job.elapsed), content=r.content
            )
        )
        if self.phase == "waiting":
            await self.step(f"background job #{job.number} has just ended")

    async def flush(self, step: bool) -> None:
        """Once no attached call of the batch is running, its results join the thread, and the next move is due."""
        if not self.batch or any(j.status == "running" and j.attached for j in self.batch):
            return
        for job in self.batch:
            if job.attached:
                self.tool_done_event(job)  # its own event may still be queued; System 1 must see the result now
            if job.owner:  # Controller jobs have no corresponding call in the provider thread.
                if note := getattr(self, job.owner).note(job):
                    self.inbox.append(note)
                continue
            if job.attached and job.result is not None:
                result = job.result
            else:
                result = ToolResult(
                    call_id=job.call.id,
                    tool_name=job.call.name,
                    status="ok",
                    content=prompts.DETACHED_RESULT.format(number=job.number),
                )
            self.thread.append(ToolResultMessage(result=result))
        if not all(j.owner in ("search", "web") for j in self.batch):
            await self.check.settled(self.batch)
            self.guard.settled(self.batch)
            self.search.settled(self.batch)
        completed, self.batch = self.batch, []
        if step:
            if await self.guard.stalled(completed):
                self.limit_reached = True
                text = "Stopped after repeated tool calls without progress."
                self.emit({"type": "limit", "text": text})
                self.inbox.append(f"[callosum] {text} State what remains incomplete and why.")
                self.launch("done")
                return
            await self.look.recover(completed)
            await self.forget.run()
            await self.step("its tool calls have returned")

    # ------------------------------------------------------------------ stopping
    async def halt(self, why: str, everything: bool = False) -> None:
        """Stop the work in flight: the generation, the attached calls (their results say why), and with
        `everything` the background jobs and side replies too."""
        pending = []
        if self.gen is not None:
            pending.append(self.gen[2])
            self.gen[2].cancel()
            self.emit({"type": "s2_cancelled", "id": self.gen[0]})
            self.gen = None
        stopping = [j for j in self.jobs.values() if j.status == "running" and (j.attached or everything)]
        # Stop dependencies and dependents together. Killing one job must never release a queued write.
        await asyncio.gather(*(job.kill(why) for job in stopping))
        for job in stopping:
            self.tool_done_event(job)
        if everything:
            pending.extend(self.floor.sides.values())
            self.floor.cancel()
        # Cancellation charges land in System2 before we emit final totals or save the session.
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        await self.flush(step=False)
        # Stop can interrupt the guard after the assistant proposed calls, before any job exists.
        # Answer every outstanding ID exactly once so a resumed session is valid for every provider.
        answered: set[str] = set()
        for message in reversed(self.thread):
            if isinstance(message, ToolResultMessage):
                answered.add(message.result.call_id)
                continue
            if isinstance(message, AssistantMessage):
                for call in message.tool_calls:
                    if call.id not in answered:
                        result = ToolResult(
                            call_id=call.id, tool_name=call.name, status="refused", content=f"Not run: {why}."
                        )
                        self.thread.append(ToolResultMessage(result=result))
            break

    def finish_work(self, stopped: bool = False) -> None:
        # Keep receiving events while a requested answer is still on its way. In headless mode
        # becoming idle closes the session, so publish totals only after those replies arrive.
        self._finish_after_replies = bool(self.floor.sides) and not stopped
        if self._finish_after_replies:
            return
        self._pending_focus.clear()
        self._steered = False
        if stopped and self.inbox:
            # Record the stop in the ended turn, not as a live instruction in the next request's cue.
            self.thread.append(UserMessage(content="\n\n".join(self.inbox)))
            self.inbox.clear()
            self.unseen = 0
        self.phase = "idle"
        self.text_only, self.text_only_streak = None, 0
        stats, before = self.stats(), self.spent_at
        # the stats are the session's; a second request's finish read "S2 11 calls $0.1361" for its 1 call
        this = {k: round(v - before.get(k, 0), 9) for k, v in stats.items() if isinstance(v, (int, float))}
        moves = {k: n - before.get("moves", {}).get(k, 0) for k, n in stats["moves"].items()}
        self.emit(
            {
                "type": "finished",
                "stopped": stopped,
                "limit_reached": self.limit_reached,
                "steps": self.steps,
                "elapsed": round(time.monotonic() - self.request_at, 2),
                **({"fingerprint": self.finish.fingerprint()} if self.settings.end == "s2" else {}),
                **stats,
                "this_request": {**this, "moves": {k: n for k, n in moves.items() if n}},
            }
        )
        self.save()
        self.idle.set()
