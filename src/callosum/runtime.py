"""The runtime: an event loop whose decisions belong to System 1.

There are no turns. Events arrive (the user wrote, System 2 finished writing, a tool ended, a command has run for a
while) and at each one System 1 is asked a typed question; a threshold policy turns its probabilities into an action:
start a System 2 generation of some kind, run a call, wait, detach or kill a command, answer the user on the side,
stop. System 2 only ever generates what it is asked for.

Everything that changes the runtime's state happens in one task (`_loop`), one event at a time. Generations, tools and
timers run as tasks of their own and post events back, so nothing needs a lock.

System 2's thread stays a valid, append-only conversation for any provider: every assistant message with tool calls
is followed by a result for each call (a placeholder for a detached one), and every request ends with a user message
that carries what happened since (user messages, notes) and System 1's cue.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import re
import subprocess
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from callosum import forget, gate, prompts
from callosum.decisions import (
    ASKS,
    DOCUMENTS_WANTED,
    FLOOR,
    MORE_WORK,
    PROMISE,
    REVIEW,
    SPEAK_STATUS,
    STATUS,
    UNFINISHED,
    UNMADE,
    WATCH,
    Decision,
    question,
    threshold_choice,
)
from callosum.guard import plainly_safe
from callosum.ids import new_id
from callosum.llm.messages import AssistantMessage, Message, SystemMessage, ToolResult, ToolResultMessage, UserMessage
from callosum.scout import MIN_P, scout, terms
from callosum.state import Timeline, ago
from callosum.system1.client import System1
from callosum.system1.protocol import ChoiceAnswer, NoulAnswer, NoulQuestion, Question
from callosum.system2 import System2
from callosum.tools import CODE_SPECS, PY, READ_ONLY, SPECS, Job, Toolbox, cpu_seconds, summary
from callosum.workspace.extract import DOCUMENTS, TABLE_FILES
from callosum.workspace.extract import missing as workspace_missing
from callosum.workspace.index import Index, needs_index, sample, walk
from callosum.workspace.job import IndexJob, folder_for
from callosum.workspace.scout import DocScouted, scout_documents

# A bash command that only looks: no redirection, no chaining, no substitution, and a reading program first.
# Files a run leaves behind that no one means as a change: caches and build output, when no .gitignore hides them.
JUNK = re.compile(r"(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|node_modules|\.DS_Store)(/|$)|\.py[co]$")
DOCUMENT_SHARE = 0.5  # of a folder's files: from here it is a folder of documents, and no ask is needed
QUIET_S = 1.5  # a command that printed and then went this long without output gets an early watch
BRIEF = 8  # timeline entries in the state of an ask about the moment (watch, guard)
# A command that may change files (a cheap test, for holding speculation: the receipt still asks git)
WRITES = re.compile(
    r"(?<![0-9&])>(?!&)(?!\s*/dev/null)|sed -i|\btee\b|\b(mv|cp|rm|touch|mkdir|patch)\b"
    r"|git (apply|checkout|stash|restore|reset|commit|mv|rm)|\.write\(|<<"
)


@dataclass
class Settings:
    threshold: float = 0.5  # how sure System 1 must be to decide; above 1 it never does (the classic loop)
    guard_threshold: float = 0.7  # P(risky) at which a call is held
    # False for a headless run nobody watches (`-p` with no scripted user): no ask, speak or update moves, and
    # System 1's state does not count how long the user has gone without news.
    user_present: bool = True
    max_steps: int = 120  # System 2 work steps per request
    first_watch_s: float = 5.0
    max_watch_s: float = 60.0
    speculate: bool = True  # start System 2's act while System 1 decides; keep it if System 1 says act
    # headless, System 1's done waits for System 2's next step once the work has run this long: one more step is then
    # a small share of it (Terminal-Bench: 97% of runs past 30 s at done; local requests: 92%, under it, end at once)
    next_step_after_s: float = 30.0
    classic_timeout_s: float = 120.0  # the classic loop's fixed command timeout (Claude Code's default)
    # Before the classic loop's timeout, a command busy computing is stopped only on a clear call: a long search and a
    # busy infinite loop look alike (Terminal-Bench searches were stopped at kill 0.54-0.64, the local hang's loop at
    # 0.59-0.75; set with both in view)
    busy_kill_after_s: float = 120.0
    busy_kill_p: float = 0.7
    scout: bool = True  # System 1 reads the folder for a new request before System 2's first step
    scout_timeout_s: float = 12.0
    # The code scout is off unless asked for (--scout-budget 7000): on SWE-bench it saved Sonnet 0.9-1.4 steps a run
    # and cost 6-7% more in total, 21% more with Haiku (15 Nov 2026; docs/design.md, "What a run costs").
    # What the scout shows System 2: at most this many characters of code (0: no code scout), only parts System 1
    # gives at least scout_min_p (None: 0.15, or 0.3 of the best part's, as before 15 Nov 2026), and the first scout_full of them in full
    # with the rest by place only (0: all in full).
    scout_budget: int = 0
    scout_min_p: float | None = MIN_P
    scout_full: int = 0
    scout_pad: int = 0  # lines shown before and after the best part, and between parts that lie this close
    # Speculation is held where the work may be over (a change is made and the latest commands succeeded): there
    # System 1 mostly says done, and the request for a next step would be sent, billed and thrown away.
    hold_speculation: bool = True
    # A folder of documents is indexed in the background (System 1 watches the build) and System 1 searches it
    # before System 2's first step, as it greps code.
    workspace: bool = True
    index_wait_s: float = 1.0  # from the index's start: how long the document scout waits for it at most
    snapshot_files: int = 20_000  # off git, the receipt compares the folder before and after: up to this many files
    # A prompt of this many tokens starts forgetting (forget.py); 0: never. Under 100k, where Haiku's price is five
    # times lower and DeepSeek's first token comes in 1-2 s (at 300k+: 13 s; Terminal-Bench, 14 Nov 2026).
    forget_above: int = 80_000
    # Who ends the work. "s1": System 1's done ends it (headless and past next_step_after_s, after a look at System 2's
    # next step). "next": System 1's done always waits for System 2's next step, headless. "s2": System 1 never ends
    # it; System 2's own answer does, as in the classic loop (the scout, the watch and the guard stay System 1's).
    # In "s2" System 1 is still asked at every move, in System 2's shadow: its done is noted with a fingerprint of
    # the change so far, so a run shows what ending there would have saved and whether the change was final.
    end: str = "s1"
    # How sure System 1 must be to end work System 2 has not ended itself (once System 2 has answered, `threshold`).
    # One more step costs seconds; a change cut short costs the task.
    done_sure: float = 0.5
    # System 1 reads the change (git's diff) against the request. "back": before it ends the work; a change it doubts
    # (under review_lo) goes back to System 2 once. "sure": after every step that changed files; one it is sure of
    # (review_hi) ends the work there, with no step spent on a check. "gate": both. An experiment, off: its P does not
    # tell a right change from a wrong one. On the 12 SWE-bench tasks it was built on, 231 of the 242 patches it gave
    # 0.9 or more passed and 112 of the 171 under 0.85 (AUC 0.72); on 24 fresh tasks 58 of 67 and 74 of 82 (AUC 0.47).
    # Sending a doubted change back cost 8-27% more than pi and gained no pass (15 Nov 2026).
    review: str = "off"
    # "s1": System 2 is not told to check its changes; System 1, reading each, has a check run when it is not sure.
    # "off": System 2 is not told to check, and a change with no check after it is not sent back for one: System 1 is
    # asked whether the work is over as after any step.
    checks: str = "s2"
    review_hi: float = 0.9
    review_lo: float = 0.85
    big_steps: bool = False  # System 2 is told to make each step as large as it can
    py: bool = False  # System 2 has the `py` tool (code mode) and is told to use it for whole pieces of work
    # Rules in code, where the answer is a fact (off for ablations): a change that leaves a file unparsable does not
    # end the work (gate.py); after calls that failed, System 2 goes on with no ask; and a call that failed in the
    # step before, repeated with nothing changed since, is not run again.
    finish_gate: bool = True
    fail_rule: bool = True
    repeat_block: bool = True

    @property
    def classic(self) -> bool:
        return self.threshold > 1


def _signature(call) -> str:
    return f"{call.name} {json.dumps(call.arguments, sort_keys=True)}"


def _plain(answer: object) -> object:
    """An answer as the journal keeps it: a noul's probability, a choice's probabilities."""
    if isinstance(answer, NoulAnswer):
        return answer.noul
    if isinstance(answer, ChoiceAnswer):
        return dict(answer.probabilities) or {answer.choice: 1.0}
    return None


def _command(job: Job) -> str:
    return re.sub(r"^cd \S+ && ", "", summary(job.call))  # the agent's habit of cd-ing to the project first


def _diff(before: dict[str, str], now: dict[str, str]) -> dict[str, str]:
    """Two snapshots (size:mtime by path) as changes: A, M, D, and "moved from <path>" for a file that left one path
    and arrived at another unchanged (a move keeps size and mtime)."""
    out = {p: "M" for p in now if p in before and now[p] != before[p]}
    gone: dict[str, list[str]] = {}
    for p in before:
        if p not in now:
            gone.setdefault(before[p], []).append(p)
    for p in now:
        if p not in before:
            twins = gone.get(now[p])
            out[p] = f"moved from {twins.pop(0)}" if twins else "A"
    out.update({p: "D" for paths in gone.values() for p in paths})
    return out


def with_note(messages: list[Message], note: str) -> list[Message]:
    """`messages` with System 1's cue or notes at the end: inside the latest tool result when the thread ends on one,
    as Claude Code puts its reminders, so System 2 stays in its tool loop. A new user turn would make Anthropic and
    DeepSeek drop the reasoning of the turn so far, and with it the provider's prompt cache from that point on."""
    last = messages[-1] if messages else None
    if isinstance(last, ToolResultMessage):
        r = last.result
        return [*messages[:-1], ToolResultMessage(result=r.model_copy(update={"content": f"{r.content}\n\n{note}"}))]
    return [*messages, UserMessage(content=note)]


@dataclass
class _UserSaid:
    text: str


@dataclass
class _GenDone:
    id: str
    kind: str
    message: AssistantMessage


@dataclass
class _SideDone:
    id: str
    kind: str
    text: str
    message: AssistantMessage
    context: str = ""


@dataclass
class _ToolDone:
    job: Job


@dataclass
class _WatchDue:
    job: Job
    quiet: bool = False  # the command printed, then went quiet: a server that is up, a prompt that waits


@dataclass
class _Stop:
    why: str


@dataclass
class _IndexWatch:
    job: IndexJob


@dataclass
class _IndexMore:
    job: IndexJob
    why: str


AGAIN = "[callosum · System 1 searched the documents again"
MUST_SEE = (AGAIN, prompts.CUT_OFF)  # notes System 2 must read before the work may end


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
        self.settings = settings or Settings()
        self._emit = emit
        self.journal = journal.open("a") if journal else None
        self.baseline = self.settings.classic  # started as the classic loop: its prompt, no cues, no System 1
        self.thread: list[Message] = [
            SystemMessage(content=part)
            for part in prompts.system_prompt(
                cwd,
                classic=self.baseline,
                thinking=s2.thinking,
                big_steps=self.settings.big_steps,
                py=self.settings.py,
                checks=self.settings.checks,
            )
        ]
        # The tools, fixed for the session at its first request (a stable list keeps the prompt cache): `sql` and
        # `read`'s pages and tabs only where there are documents or tables.
        self.specs: list | None = None
        self.wrote = False  # this request has run something that may have changed files
        self.last_ok = False  # the latest batch's calls all succeeded
        self.unchecked = False  # the latest change has had no command run after it
        self.inbox: list[str] = []
        self.changes_before: tuple[str, dict[str, str]] = ("none", {})
        self.changed_seen: dict[str, str] = {}  # what this request had changed at the latest move that looked
        self.changed_after = 0  # the last job that had finished when that changed: checks count from after it
        self.index_job: IndexJob | None = None
        self.doc_request: str | None = None  # the request the document scout searched for, while it is in progress
        self.doc_shown: set[tuple[str, int]] = set()  # (path, page) System 2 has been shown for it
        self.unseen = 0  # messages the user wrote mid-work that are in the inbox, not yet sent to System 2
        self.timeline = Timeline()
        self.toolbox = Toolbox(cwd, on_output=self._on_output)
        self.jobs: dict[str, Job] = {}
        self.batch: list[Job] = []
        self.gen: tuple[str, str, asyncio.Task] | None = None
        self.sides: dict[str, asyncio.Task] = {}
        self.phase = "idle"  # idle | working | waiting | asking
        self.queue: asyncio.Queue = asyncio.Queue()
        self.idle = asyncio.Event()
        self.idle.set()
        self.steps = 0
        self.text_only: str | None = None  # the kind of the latest work step when it wrote text only, nothing since
        self.text_only_streak = 0
        self.reopened = False  # an answer that was to end the work said it was not done, and no step has run since
        self.forget_at = self.settings.forget_above  # the prompt size at which the next forgetting is due
        self.forgot = False  # the latest request was written before a forgetting: its size is not what is left
        self.shadowed = False  # end == "s2": System 1 would have ended the work before the step now being written
        self.bare = False  # System 2's latest step was only the word done: nothing left to do, no answer written
        self.reviewed: tuple[str, float | None] = ("", None)  # the change System 1 last read, and what it gave it
        self.sent_back = False  # this request's change has gone back to System 2 on System 1's doubt once
        self.gated = False  # this request's end has gone back to System 2 on the finish gate once
        self.failed_calls: dict[str, str] = {}  # the previous step's failed calls, nothing changed since: why each
        # System 1 would end the work, headless: the generation of System 2's next step it waits on, and its decision
        self.ending: tuple[str, Decision] | None = None
        self.nothing_new = True  # no work since the agent last talked to the user (or since the request)
        self.request_at = time.monotonic()
        self.last_said: float | None = None
        self.decisions: list[Decision] = []
        self.counts: dict[str, int] = {}
        self._reported: set[str] = set()
        self._task: asyncio.Task | None = None

    # ------------------------------------------------------------------ public
    def start(self) -> None:
        self._task = asyncio.get_running_loop().create_task(self._loop())

    def say(self, text: str) -> None:
        if text.strip():
            self.idle.clear()
            self.queue.put_nowait(_UserSaid(text.strip()))

    def interrupt(self, why: str = "the user pressed stop") -> None:
        self.queue.put_nowait(_Stop(why))

    async def wait_idle(self) -> None:
        while True:
            await self.idle.wait()
            await asyncio.sleep(0.05)
            if self.idle.is_set() and self.queue.empty():
                return

    async def close(self) -> None:
        await self._halt("the session closed", everything=True)
        if self.index_job is not None:
            await self.index_job.kill("the session closed")  # a later build resumes where it stopped
        if self._task:
            self._task.cancel()
        if self.journal:
            self.journal.write(json.dumps({"type": "thread", "messages": [m.model_dump() for m in self.thread]}) + "\n")
            self.journal.close()
            self.journal = None

    @property
    def busy(self) -> bool:
        return self.gen is not None or bool(self.batch)

    def stats(self) -> dict:
        u, s1 = self.s2.usage, self.s1.usage
        return {
            "s2_calls": self.s2.calls,
            "s2_input_tokens": u.input_tokens,
            "s2_output_tokens": u.output_tokens,
            "s2_cache_read_tokens": u.cache_read_tokens,
            "s2_cost_usd": round(u.cost_usd, 5),
            "s2_cancelled_cost_usd": round(self.s2.cancelled.cost_usd, 5),
            "s1_asks": s1.asks,
            "s1_failed": s1.failed,
            "s1_ms": round(s1.total_ms),
            "s1_input_tokens": s1.input_tokens,
            "s1_cost_usd": round(s1.cost_usd, 6),
            "moves": dict(self.counts),
        }

    # ------------------------------------------------------------------ plumbing
    def emit(self, event: dict) -> None:
        event = {"t": round(time.monotonic() - self.timeline.start, 3), **event}
        if self.journal:
            self.journal.write(json.dumps(event, default=str) + "\n")
            self.journal.flush()
        if self._emit:
            self._emit(event)

    def _on_output(self, job: Job, text: str) -> None:
        self.emit({"type": "tool_output", "id": job.call.id, "text": text})
        if not job.quiet_checked and job.elapsed < self.settings.first_watch_s - QUIET_S:
            at = job.last_output

            def check() -> None:
                if job.last_output == at and not job.quiet_checked:
                    job.quiet_checked = True
                    self.queue.put_nowait(_WatchDue(job, quiet=True))

            asyncio.get_running_loop().call_later(QUIET_S, check)

    def _spawn(self, coro) -> asyncio.Task:
        return asyncio.get_running_loop().create_task(coro)

    async def _loop(self) -> None:
        while True:
            event = await self.queue.get()
            try:
                await self._handle(event)
            except Exception as e:  # the session must survive a bug in one handler
                self.emit({"type": "error", "text": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()})
                await self._halt("an internal error", everything=False)
                self._finish(stopped=True)

    async def _handle(self, event: object) -> None:
        match event:
            case _UserSaid(text=text):
                await self._on_user(text)
            case _GenDone():
                await self._on_gen_done(event)
            case _SideDone():
                self._on_side_done(event)
            case _ToolDone(job=job):
                await self._on_tool_done(job)
            case _WatchDue(job=job, quiet=quiet):
                await self._on_watch(job, quiet)
            case _IndexWatch(job=job):
                await self._on_index_watch(job)
            case _IndexMore(job=job, why=why):
                await self._on_index_more(job, why)
            case _Stop(why=why):
                if self.phase != "idle" or self.sides:
                    self.inbox.append(prompts.STOP_NOTE.format(text=f"({why})"))
                    self.timeline.add("note", f"stopped: {why}")
                    await self._halt(why, everything=True)
                    self._finish(stopped=True)

    # ------------------------------------------------------------------ System 1
    async def _decide(
        self,
        name: str,
        allowed: list[str],
        fallback: str,
        now: str,
        moment: str,
        subject: str | None = None,
        extra: dict[str, Question] | None = None,
    ) -> Decision:
        """One decision, and any `extra` questions asked along in the same request (no added latency)."""
        if self.settings.classic:
            decision = Decision(name, moment, fallback, fallback=True, subject=subject)
        elif len(allowed) == 1 and not extra:  # nothing to choose: no ask
            decision = Decision(name, moment, allowed[0], subject=subject)
        else:
            # the watch is about the running command, not the whole work: a brief state (a third of the tokens)
            state = self.timeline.render(now, recent=BRIEF if name == "watch" else None)
            asked = await self.s1.ask(state, {name: question(name, allowed), **(extra or {})})
            choice, probs = threshold_choice(asked.answers.get(name), self.settings.threshold)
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
        self.decisions.append(decision)
        self.emit(decision.event())
        return decision

    def _heard(self) -> str:
        if not self.settings.user_present:
            return ""
        if self.last_said is None or self.last_said < self.request_at:
            return f"The user has heard nothing from the agent since their latest message ({ago(time.monotonic() - self.request_at)} ago)."
        return f"The user last heard from the agent {ago(time.monotonic() - self.last_said)} ago."

    def _background(self) -> str:
        running = [j for j in self.jobs.values() if j.status == "running" and not j.attached]
        text = "".join(
            f"\nBackground job #{j.number} `{summary(j.call)[:200]}` is still running ({ago(j.elapsed)})."
            for j in running
        )
        if job := self._indexing():
            read, listed, _ = Index(job.root).progress()
            text += (
                f"\nThe harness is still indexing the folder's documents in the background ({read} of {listed} read "
                f"whole, {ago(job.elapsed)} so far). System 1 searches them again when the first page of every PDF is "
                "in and when all are read, and shows the agent what it finds: a search that found nothing so far has "
                "not seen the rest."
            )
        return text

    def _indexing(self) -> IndexJob | None:
        """The index build of the folder the request in progress is about, while it runs."""
        job = self.index_job
        return job if job is not None and job.running and self.doc_request is not None else None

    def _latest_text(self) -> str:
        said = (m.text.strip() for m in reversed(self.thread) if isinstance(m, AssistantMessage))
        return next((t for t in said if t.lower().strip(".!`* ") != "done"), "")  # not the bare word: what it last said

    def _changes(self) -> tuple[str, dict[str, str]]:
        """What the folder holds now, to compare with later: ("git", `git status` and `git diff --numstat` lines by
        path) in a git work tree; off git ("files", size and mtime by path), or ("none", {}) past snapshot_files."""
        out: dict[str, str] = {}
        for argv in (["git", "status", "--porcelain", "-uall"], ["git", "diff", "HEAD", "--numstat"]):
            try:
                run = subprocess.run(argv, cwd=self.cwd, capture_output=True, text=True, timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                return self._snapshot()
            if run.returncode != 0:
                return self._snapshot()
            for line in run.stdout.splitlines():
                if JUNK.search(line):
                    continue
                if argv[1] == "status":
                    out[line[3:]] = line[:2].strip()
                elif len(bits := line.split("\t")) == 3:
                    out[bits[2]] = f"{out.get(bits[2], 'M')} +{bits[0]} -{bits[1]}"
        return "git", out

    def _fingerprint(self) -> str:
        """The change so far, as a hash: git's diff, or off git the changed files' sizes and times."""
        try:
            run = subprocess.run(["git", "diff", "HEAD"], cwd=self.cwd, capture_output=True, timeout=10)
            if run.returncode == 0:
                return hashlib.sha1(run.stdout).hexdigest()[:12]
        except (OSError, subprocess.TimeoutExpired):
            pass
        kind, now = self._changes()
        before = self.changes_before[1] if kind == self.changes_before[0] else {}
        return hashlib.sha1(
            repr(sorted(_diff(before, now).items() if kind == "files" else now.items())).encode()
        ).hexdigest()[:12]

    def _snapshot(self) -> tuple[str, dict[str, str]]:
        if not self.settings.workspace:
            return "none", {}
        out: dict[str, str] = {}
        for n, (rel, st) in enumerate(walk(self.cwd)):
            if n >= self.settings.snapshot_files:
                return "none", {}
            if not JUNK.search(rel):
                out[rel] = f"{st.st_size}:{st.st_mtime_ns}"
        return "files", out

    async def _changed(self) -> dict[str, str]:
        """What this request changed: by git; off git, by the folder's files before and after (a command's changes
        too, and moves); else the files the agent wrote or edited."""
        kind, now = await asyncio.to_thread(self._changes)  # git status takes ~0.3 s on a large tree: not on the loop
        before_kind, before = self.changes_before
        if kind == "git":
            return {p: v for p, v in now.items() if before.get(p) != v}
        if kind == "files" and before_kind == "files":
            return _diff(before, now)
        mine = [j for j in self.jobs.values() if j.started >= self.request_at and j.result is not None]
        return {str(j.call.arguments.get("path")): "edited" for j in mine if j.call.name in ("edit", "write")}

    def _marks(self, changed: dict[str, str]) -> dict[str, str]:
        """The changed files with their size and mtime: a file changed again still reads "M" (or "A") off git."""
        out = {}
        for path, how in changed.items():
            try:
                st = (self.cwd / path).stat()
            except OSError:
                out[path] = how
            else:
                out[path] = f"{how} {st.st_size}:{st.st_mtime_ns}"
        return out

    def _diff(self) -> str:
        """The request's change as git shows it, with files git does not track yet; "" off git."""
        try:
            run = subprocess.run(["git", "diff", "HEAD"], cwd=self.cwd, capture_output=True, text=True, timeout=10)
            new = subprocess.run(
                ["git", "ls-files", "--others", "--exclude-standard"],
                cwd=self.cwd,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        if run.returncode != 0 or not run.stdout.strip():
            return ""  # nothing git tracks has changed: a script of its own is not the change to read
        parts = [run.stdout]
        for path in new.stdout.splitlines()[:5]:
            if not JUNK.search(path):
                with contextlib.suppress(OSError):
                    parts.append(f"new file {path}:\n{(self.cwd / path).read_text(errors='replace')[:2000]}")
        return "\n".join(x for x in parts if x.strip())

    async def _review(self, moment: str) -> float | None:
        """System 1's reading of the change against the request: P(it resolves it). Asked once per state of the change."""
        diff = await asyncio.to_thread(self._diff)
        mark = hashlib.sha1(diff.encode()).hexdigest()
        if not diff or mark == self.reviewed[0]:
            return self.reviewed[1] if diff else None
        request = "\n\n".join(e.text for e in self.timeline.entries if e.kind == "user")
        state = f"THE REQUEST\n{request[:9000]}\n\nTHE CHANGE THE AGENT MADE (git diff)\n{diff[:9000]}"
        asked = await self.s1.ask(state, {"resolves": NoulQuestion(instructions=REVIEW)})
        answer = asked.answers.get("resolves")
        p = answer.noul if isinstance(answer, NoulAnswer) else None
        self.reviewed = (mark, p)
        if p is not None:
            self.timeline.add("note", f"System 1 read the change against the request: {p:.2f} that it resolves it")
            self.emit(
                Decision(
                    "review",
                    moment,
                    "read",
                    probabilities={"resolves": p, "not": 1 - p},
                    latency_ms=round(asked.latency_ms),
                ).event()
            )
        return p

    async def _gated(self) -> bool:
        """The finish gate (gate.py): the work is to end and a file this request changed no longer parses. System 2
        goes back to it, told what does not parse and what the request was (Mingbird re-reads the task at its gate).
        Once a request: a second end stands, so a file the user wants that way cannot hold the work forever."""
        if self.gated or self.settings.classic or not self.settings.finish_gate or not self.wrote:
            return False
        broken = await asyncio.to_thread(gate.broken, self.cwd, list(await self._changed()))
        if not broken:
            return False
        self.gated, self.text_only, self.text_only_streak = True, None, 0
        request = "\n\n".join(e.text for e in self.timeline.entries if e.kind == "user")
        listed = "\n".join(f"- {b}" for b in broken[:8])
        self.inbox.append(prompts.GATE.format(broken=listed, request=request[-3000:]))
        self.timeline.add("note", f"The work was to end, but files it changed no longer parse:\n{listed}")
        self.emit(Decision("gate", f"step {self.steps}: the end", "act", extra={"broken": broken[:8]}).event())
        self._launch("act")
        return True

    def _failed(self) -> bool:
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

    def _doubted(self, p: float | None) -> bool:
        """A change System 1 doubts goes back to System 2, once a request."""
        if p is None or p >= self.settings.review_lo or self.sent_back:
            return False
        self.sent_back = True
        self.inbox.append(prompts.DOUBTED.format(p=p))
        return True

    async def _receipt(self) -> str:
        """System 1's end of the work, from facts only: what changed in this request and the checks run since."""
        changed = await self._changed()
        mine = [j for j in self.jobs.values() if j.started >= self.request_at and j.result is not None]
        if not changed:
            return ""
        last_edit = max([j.number for j in mine if j.call.name in ("edit", "write")] + [self.changed_after])
        checks = [j for j in sorted(mine, key=lambda j: j.number) if j.call.name == "bash" and j.number > last_edit]
        lines = ["Done. Changed: " + ", ".join(f"`{p}` ({v})" for p, v in sorted(changed.items())[:12]) + "."]
        if checks:
            lines.append("\nChecks after the last change:")
            for j in checks[-3:]:
                assert j.result is not None
                tail = next((x.strip() for x in reversed(j.result.content.splitlines()) if x.strip()), "")
                mark = "✓" if j.result.status == "ok" else "✗"
                lines.append(f"- {mark} `{_command(j)[:120]}` → {tail[:160]}")
        else:
            lines.append("\nNo command has run since the last change.")
        if self.reviewed[1] is not None:
            lines.append(f"\nSystem 1 read the change against the request: {self.reviewed[1]:.2f} that it resolves it.")
        if text := self._latest_text():
            lines.append(f"\nThe agent's last note: {text[:400]}")
        lines.append(
            "\n(System 1 wrote this receipt from the changes and the checks; ask for details if you want them.)"
        )
        return "\n".join(lines)

    async def _status(self, changed: dict[str, str] | None = None) -> str:
        """System 1's word on the work in flight, from facts only (no System 2 round): what runs, what changed so
        far, the agent's latest note."""
        lines = [f"Working on it: step {self.steps}, {ago(time.monotonic() - self.request_at)} since your request."]
        running = [j for j in self.batch if j.status == "running" and j.attached]
        for j in running:
            out = next((x.strip() for x in reversed(j.tail(2000).splitlines()) if x.strip()), "")
            seen = f"latest output: `{out[:160]}`" if out else "no output yet"
            lines.append(f"- Running `{_command(j)[:120]}` ({ago(j.elapsed)}), {seen}.")
        if not running and self.gen is not None:
            lines.append("- The agent is writing its next step.")
        lines += [
            f"- In the background: `{_command(j)[:120]}` ({ago(j.elapsed)})."
            for j in self.jobs.values()
            if j.status == "running" and not j.attached
        ]
        if changed is None:
            changed = await self._changed()
        if changed:
            lines.append("- Changed so far: " + ", ".join(f"`{p}` ({v})" for p, v in sorted(changed.items())[:8]) + ".")
        if text := self._latest_text():
            lines.append(f"\nThe agent's latest note: {text[:300]}")
        lines.append("\n(System 1 wrote this from what it sees; ask again for the agent's own words.)")
        return "\n".join(lines)

    def _show_status(self, status: str, kind: str, text: str | None = None) -> None:
        """System 1 tells the user where the work stands itself: no System 2 generation, no wait for one."""
        self.counts["status"] = self.counts.get("status", 0) + 1
        self.emit({"type": "agent", "kind": kind, "text": status, "status": True})
        self.timeline.add("say", status, "System 1's status")
        self.last_said = time.monotonic()
        if text:
            self.inbox.append(prompts.STATUS_NOTE.format(text=text, context=self._context()))

    def _latest_output(self) -> str:
        for m in reversed(self.thread):
            if isinstance(m, AssistantMessage):
                calls = "; ".join(f"{c.name}: {summary(c)[:160]}" for c in m.tool_calls)
                text = m.text.strip()[-2500:] or "(no text)"
                return f"\nThe agent's latest step wrote: {text}" + (f"\nand called: {calls}" if calls else "")
        return ""

    # ------------------------------------------------------------------ the user
    async def _on_user(self, text: str) -> None:
        self.emit({"type": "user", "text": text})
        self.failed_calls = {}  # "I started the database, try again": the same call is worth making
        if self.phase in ("idle", "asking"):
            new = self.phase == "idle"  # a new request, not the answer to the agent's question
            before = asyncio.ensure_future(asyncio.to_thread(self._changes)) if new and not self.baseline else None
            folder = folder_for(text, self.cwd) if new or self.specs is None else None
            documents = folder is not None and not self.baseline and await self._documents_wanted(text, folder)
            if self.specs is None:
                self.specs = self._tools(documents)
            if new:
                self.wrote = self.unchecked = self.sent_back = self.gated = False
                self.reviewed = ("", None)
                self.steps, self.request_at, self.text_only, self.text_only_streak = 0, time.monotonic(), None, 0
                self.changed_seen, self.changed_after, self.reopened = {}, 0, False
            self.timeline.add("user", text, "answer to the agent's question" if self.phase == "asking" else "")
            self.inbox.append(text if not self.inbox else f'The user wrote: "{text}"')
            self.phase, self.nothing_new = "working", True
            self.idle.clear()
            if new and documents and folder is not None and self.settings.workspace:
                await self._start_index(text, folder)
            if new and self.settings.scout and not self.baseline:
                await self._scout(text)
            if before is not None:  # read alongside the scout; System 2 has changed nothing yet
                self.changes_before = await before  # what System 1's receipt will not count as this request's
            await self._step("the user has just written")
            return
        if not self.busy:  # between steps, waiting on background jobs
            self.timeline.add("user", text, "while the agent waited")
            self.inbox.append(prompts.FOLD_NOTE.format(text=text))
            self.unseen += 1
            self.phase = "working"
            await self._step("the user has just written")
            return
        doing = "was writing its next step"
        running = [j for j in self.batch if j.status == "running" and j.attached]
        if running:
            doing = "was running " + ", ".join(f"`{summary(j.call)[:120]}` ({ago(j.elapsed)})" for j in running)
        now = f'While the agent {doing}, the user wrote: "{text}"\n{self._heard()}'
        status = await self._status()
        extra: dict[str, Question] = {"status": NoulQuestion(instructions=STATUS.format(status=status))}
        decision = await self._decide("floor", list(FLOOR), "fold", now, moment=f'user: "{text[:60]}"', extra=extra)
        self.timeline.add("user", text, f"written while the agent worked; taken as {decision.action}")
        match decision.action:
            case "fold":
                self.inbox.append(prompts.FOLD_NOTE.format(text=text))
                self.unseen += 1
            case "reply":
                enough = decision.extra.get("status")
                if isinstance(enough, float) and enough >= self.settings.threshold:
                    self._show_status(
                        status, "reply", text
                    )  # "how is it going?": System 1 knows, System 2 need not stop
                else:
                    self._launch_side("reply", text)
            case "steer":
                self.inbox.append(prompts.STEER_NOTE.format(text=text))
                await self._halt("the user changed course")
                self.phase = "working"
                await self._step("the user interrupted the work with a new message")
            case "stop":
                self.inbox.append(prompts.STOP_NOTE.format(text=text))
                await self._halt("the user stopped the work", everything=True)
                self._finish(stopped=True)

    # ------------------------------------------------------------------ documents
    async def _documents_wanted(self, text: str, folder: Path) -> bool:
        """Whether the request is about the folder's documents and tables. A folder that is mostly documents: yes. One
        of code that holds a few, or a folder the request only names (a path in a pasted traceback): System 1 reads
        the request. Without this a bug report that named /tmp had 2,775 of its documents indexed, and a third of
        the SWE-bench repositories (a few PDFs among the code) had an index built that no step used."""
        names = await asyncio.to_thread(sample, folder)
        held = [n for n in names if Path(n).suffix.lower() in DOCUMENTS | TABLE_FILES]
        if not held:
            return False
        if folder == self.cwd.resolve() and len(held) >= DOCUMENT_SHARE * len(names):
            return True
        state = (
            f"Request:\n{text[:2500]}\n\nThe folder `{folder}` holds {len(names)} files or more; {len(held)} of "
            f"them are documents or data files, such as: {', '.join(held[:8])}."
        )
        asked = await self.s1.ask(state, {"documents": NoulQuestion(instructions=DOCUMENTS_WANTED)})
        answer = asked.answers.get("documents")
        p = answer.noul if isinstance(answer, NoulAnswer) else None
        wanted = p is None or p >= 0.5  # System 1 out of reach: as before, a folder with documents gets its index
        self.emit(
            Decision(
                "documents",
                "the user has just written",
                "index" if wanted else "leave",
                probabilities={"wanted": p, "not": 1 - p} if p is not None else {},
                latency_ms=round(asked.latency_ms),
                fallback=p is None,
            ).event()
        )
        return wanted

    async def _start_index(self, text: str, folder: Path) -> None:
        """A folder of documents gets its index built, or brought up to date, by a process of its own that System 1
        watches. Nothing waits for it: System 2 starts at once, and the scout searches what is read so far."""
        if workspace_missing():
            return
        self.toolbox.folder = folder
        job = self.index_job
        if job is not None and job.running and job.root == folder:
            return
        if not await asyncio.to_thread(needs_index, folder):
            return
        if job is not None and job.running:
            await job.kill("the request is about another folder")
        job = IndexJob(folder, [t.text for t in terms(text)][:12])
        self.index_job = job
        await job.start(on_line=lambda line: self._on_index_line(job, line), on_end=self._on_index_end)
        self.emit({"type": "index_start", "folder": str(folder)})
        self._index_watch_in(job, job.next_watch_s)

    def _on_index_line(self, job: IndexJob, line: str) -> None:
        if line.startswith("glimpsed"):
            job.glimpsed = True
            self.queue.put_nowait(_IndexMore(job, "the first page of every PDF is read"))
        if line.startswith(("listed", "glimpsed", "done")) or time.monotonic() - getattr(job, "_shown", 0.0) > 0.5:
            job._shown = time.monotonic()  # type: ignore[attr-defined]
            self.emit({"type": "index", "line": line[:200]})

    def _on_index_end(self, job: IndexJob) -> None:
        line = job.lines[-1] if job.lines else ""
        self.emit({"type": "index_done", "seconds": round(job.elapsed, 2), "killed": job.killed, "line": line[:200]})
        self.queue.put_nowait(_IndexMore(job, "the index stopped" if job.killed else "every document is read"))

    async def _on_index_more(self, job: IndexJob, why: str) -> None:
        """More of the folder is read while a request about it is in progress: System 1 searches again, and what it
        finds that System 2 has not been shown goes in with System 2's next step. A wait on the index ends here."""
        if job is not self.index_job or self.doc_request is None or self.phase not in ("working", "waiting"):
            return
        new = []
        if not job.killed:
            try:
                found = await asyncio.wait_for(
                    scout_documents(job.root, self.doc_request, self.s1), self.settings.scout_timeout_s
                )
            except Exception as e:
                self.emit({"type": "doc_scout", "again": why, "error": f"{type(e).__name__}: {e}"[:200], "shown": []})
            else:
                new = found.shown = [c for c in found.shown if (c.hit.path, c.hit.page) not in self.doc_shown]
                found.also = [c for c in found.also if (c.hit.path, c.hit.page) not in self.doc_shown]
                digest = ""
                if new:
                    self.doc_shown |= {(c.hit.path, c.hit.page) for c in new}
                    prefix = "" if job.root == self.cwd.resolve() else f"{job.root}/"
                    digest = found.digest(prefix, again=why)
                    self.inbox.append(digest)
                    self.timeline.add(
                        "note",
                        f"System 1 searched the documents again ({why}) and showed the agent: "
                        + "; ".join(c.where() for c in new),
                    )
                self._emit_doc_scout(found, digest, again=why)
        if self.phase == "waiting" and not self.busy:
            found_what = f"{len(new)} passages the agent has not seen" if new else "nothing new"
            await self._step(f"System 1 searched the documents again, now that {why}, and found {found_what}")

    def _index_watch_in(self, job: IndexJob, delay: float) -> None:
        def due() -> None:
            if job.running:
                self.queue.put_nowait(_IndexWatch(job))

        asyncio.get_running_loop().call_later(delay, due)

    async def _on_index_watch(self, job: IndexJob) -> None:
        if not job.running or job is not self.index_job:
            return
        if job.last_output is None:
            seen = "It has printed nothing so far."
        else:
            tail = "\n".join(job.lines)
            seen = f"Its latest output, the last of it {ago(time.monotonic() - job.last_output)} ago:\n{tail}"
        now = (
            f"The harness has been indexing the documents in {job.root} for {ago(job.elapsed)}, in the background: "
            "it reads each PDF, Word document and spreadsheet (a scanned page through OCR, seconds a page) so the "
            f"agent can search them. Nothing waits for it. {seen}"
        )
        d = await self._decide(
            "watch", ["wait", "kill"], "wait", now, moment=f"index {ago(job.elapsed)}", subject="index"
        )
        if not job.running:
            return
        if d.action == "kill":
            await job.kill("System 1 stopped it: it looked stuck")
            self.timeline.add("note", "System 1 stopped the document index: it looked stuck")
        else:
            job.next_watch_s = min(job.next_watch_s * 2, self.settings.max_watch_s)
            self._index_watch_in(job, job.next_watch_s)

    async def _scout(self, text: str) -> None:
        """System 1 reads what a new request points at, so System 2 starts where the work is: the code it greps
        (scout.py) and, in a folder of documents, the pages it finds in the index (workspace/scout.py), together."""
        self.emit({"type": "scout_start"})
        job = self.index_job
        documents = None
        if self.settings.workspace and job is not None and job.root == self.toolbox.folder:
            documents = asyncio.ensure_future(
                asyncio.wait_for(
                    scout_documents(
                        job.root, text, self.s1, job.started if job.running else None, self.settings.index_wait_s
                    ),
                    self.settings.scout_timeout_s,
                )
            )
        s = self.settings
        try:
            found = (
                await asyncio.wait_for(
                    scout(self.cwd, text, self.s1, s.scout_budget, s.scout_min_p, s.scout_full, s.scout_pad),
                    s.scout_timeout_s,
                )
                if s.scout_budget > 0
                else None
            )
        except Exception as e:  # the scout only saves time: without it, System 2 explores as usual
            self.emit({"type": "scout", "error": f"{type(e).__name__}: {e}"[:200], "shown": []})
            found = None
        self.doc_request, self.doc_shown = (text if documents is not None else None), set()
        if documents is not None:
            await self._scouted_documents(documents, job.root)
        if found is None:
            return
        if digest := found.digest():
            self.inbox.append(digest)
            self.timeline.add(
                "note",
                "System 1 read the code first and showed the agent: "
                + "; ".join(f"{c.path}:{c.start}-{c.end} {c.name}" for c in found.chunks),
            )
        self.emit(
            {
                "type": "scout",
                "seconds": round(found.seconds, 2),
                "s1_seconds": round(found.s1_seconds, 2),
                "files": found.files,
                "judged": found.judged,
                "terms": found.terms[:12],
                "s1_failed": found.s1_failed,
                "chars": len(digest),
                "shown": [
                    {"path": c.path, "start": c.start, "end": c.end, "name": c.name, "p": round(c.score, 3)}
                    for c in found.chunks
                ],
            }
        )

    async def _scouted_documents(self, pending: asyncio.Future, root: Path) -> None:
        try:
            found = await pending
        except Exception as e:
            self.emit({"type": "doc_scout", "error": f"{type(e).__name__}: {e}"[:200], "shown": []})
            return
        prefix = "" if root == self.cwd.resolve() else f"{root}/"
        if digest := found.digest(prefix):
            self.inbox.insert(0 if not self.inbox else 1, digest)  # after the request, before the code
            self.doc_shown |= {(c.hit.path, c.hit.page) for c in found.shown}
            self.timeline.add(
                "note",
                "System 1 searched the documents first and showed the agent: "
                + "; ".join(c.where() for c in found.shown),
            )
        self._emit_doc_scout(found, digest)

    def _emit_doc_scout(self, found: DocScouted, digest: str, again: str = "") -> None:
        self.emit(
            {
                "type": "doc_scout",
                "again": again,
                "seconds": round(found.seconds, 2),
                "s1_seconds": round(found.s1_seconds, 2),
                "waited": round(found.waited, 2),
                "judged": found.judged,
                "read": found.read,
                "listed": found.listed,
                "done": found.done,
                "s1_failed": found.s1_failed,
                "chars": len(digest),
                "shown": [
                    {"path": c.hit.path, "page": c.hit.page, "title": c.title, "p": round(c.score, 3)}
                    for c in found.shown
                ],
            }
        )

    # ------------------------------------------------------------------ moves
    async def _step(self, why: str) -> None:
        if self.busy or self.phase not in ("working", "waiting"):
            return
        self.phase = "working"
        if self.steps >= self.settings.max_steps:
            self.inbox.append("[callosum] The step budget for this request is spent: stop here.")
            self._launch("done")
            return
        news = any(n.startswith(MUST_SEE) for n in self.inbox)  # not yet seen by System 2: its answer predates them
        if self.unseen or news:  # never finish past a message System 2 has not seen yet: it may change the work
            self.text_only, self.text_only_streak = None, 0
        if self.text_only and await self._gated():  # System 2 answered, so the work may end here: past the gate
            return
        if self.text_only_streak >= 2 and self.bare:  # twice only "done", and System 1 not sure: System 2 says why
            self._launch("done")
            return
        if self.text_only_streak >= 2:  # System 2 twice found nothing left to do: its answer stands
            self._finish()
            return
        if self.settings.end == "s2" and self.text_only and not self.settings.classic:
            if self.bare and (receipt := await self._receipt()):  # it wrote only "done": the facts are the answer
                self.emit({"type": "agent", "kind": "done", "text": receipt, "receipt": True})
            self._finish()  # System 2 answered instead of working on: its answer ends the work, as in its own loop
            return
        allowed = ["act", "speak", "ask", "done"] if self.settings.user_present else ["act", "done"]
        # the index is worth a wait while its next search is seconds away: before a big folder's first pages are in
        soon = (job := self._indexing()) is not None and not job.glimpsed
        if soon:  # not for a command System 1 moved to the background: a server never ends (Terminal-Bench, 5 stalls)
            allowed.insert(3, "wait")
        if (self.nothing_new or self.unseen) and "speak" in allowed:
            allowed.remove("speak")
        if self.unseen or news or not self.steps:
            # Before System 2's first step there is nothing to finish: an answer from what System 1 found is one
            # round either way, and act's is already running, free to look further when that falls short.
            allowed.remove("done")
        fallback = "done" if self.text_only else "auto"
        reads = self.settings.review in ("gate", "sure") and "done" in allowed and self.wrote and self.last_ok
        if reads and not self.text_only:
            p = await self._review(f"step {self.steps}: {why}")
            marks = self._marks(await self._changed())
            if marks != self.changed_seen:  # as at a move that looks: the checks that count come after this change
                self.changed_seen, self.changed_after = marks, self._changed_by()
            if p is not None and p >= self.settings.review_hi and await self._gated():
                return
            if p is not None and p >= self.settings.review_hi and (receipt := await self._receipt()):
                # sure of the change as it stands: the work ends here, and no step goes to a check
                self.counts["receipt"] = self.counts.get("receipt", 0) + 1
                self.timeline.add("say", receipt, "System 1's receipt")
                self.inbox.append(prompts.RECEIPT_NOTE.format(receipt=receipt))
                self.emit({"type": "agent", "kind": "done", "text": receipt, "receipt": True})
                self._finish()
                return
            if self.settings.review == "gate" and self._doubted(p):
                self._launch("act")
                return
        # (also while a folder's index is being built: System 2 has work in hand, and a wait is for when it has none)
        quiet = not self.settings.user_present and not self.settings.classic and not self.text_only
        failed = self.settings.fail_rule and not self.settings.classic and not self.text_only and self._failed()
        if failed or (quiet and not (self.wrote and self.last_ok and not self.unchecked)):
            # Rules first: where the answer is a fact, code decides and System 1 is not asked. System 2's latest call
            # failed: the work goes on (in the everyday-task runs System 1 said act at 1,030 of 1,128 such moves; 91
            # of the 96 runs it ended there passed, so the rule costs at most a step). Nobody to speak to, System 2
            # still working, and nothing written yet or the change not checked: the work is not over either (on 245
            # replayed SWE-bench runs System 1 said done at 1 of 979 moments before the first write).
            rule = "failed" if failed else "quiet"
            self.emit(Decision("move", f"step {self.steps}: {why}", "act", extra={"rule": rule}).event())
            self._launch("act")
            return
        now = (
            f"The agent's work channel is free: {why}. Steps since the user's latest message: {self.steps}, over "
            f"{ago(time.monotonic() - self.request_at)}. {self._heard()}{self._background()}{self._latest_output()}"
        )
        if self.unseen:
            now += "\nThe agent has not yet seen what the user wrote while it worked: it goes in with the next step."
        if any(n.startswith(AGAIN) for n in self.inbox):
            now += "\nSystem 1's new search of the documents found passages the agent has not seen: they go in next."

        spec = None
        over = self.wrote and self.last_ok and not self.unchecked  # the work may be over: a change, checked since
        hold = self.settings.hold_speculation and "done" in allowed and over
        if self.settings.speculate and not self.settings.classic and fallback != "done" and not hold:
            # carrying on needs no cue: only the notes, if any
            messages = with_note(self.thread, "\n\n".join(self.inbox)) if self.inbox else list(self.thread)
            spec_id = new_id()
            task = self._spawn(self._generate(spec_id, "act", messages, "auto", _GenDone))
            spec = (spec_id, messages, task)
        # git status can take 0.3 s on a large tree: once per move, and after System 2's speculative step is away
        changed = await self._changed() if "done" in allowed or "speak" in allowed else {}
        marks = self._marks(changed)
        if ("done" in allowed or "speak" in allowed) and marks != self.changed_seen:
            # a command changed files (a script, sed -i): the checks that ran before it do not show it works
            self.changed_seen, self.changed_after = marks, self._changed_by()
        if "done" in allowed:  # a change request is not met while nothing has changed
            listed = ", ".join(f"`{p}` ({v})" for p, v in sorted(changed.items())[:8])
            now += f"\nFiles this request has changed so far: {listed or 'none'}."
        extra: dict[str, Question] = {}
        if "done" in allowed:
            extra["finish"] = question("finish")
            if self.text_only is None and self._latest_text():
                extra["promise"] = NoulQuestion(instructions=PROMISE)
            if self.text_only is None and not changed:
                extra["unmade"] = NoulQuestion(instructions=UNMADE)
        status = await self._status(changed) if "speak" in allowed else ""
        if status:
            extra["status"] = NoulQuestion(instructions=SPEAK_STATUS.format(status=status))
        moment = f"step {self.steps}: {why}"
        decision = await self._decide("move", allowed, fallback, now, moment=moment, extra=extra)
        kind = decision.action
        p_done = decision.probabilities.get("done", 1.0)
        if kind == "done" and not self.text_only and not decision.fallback and p_done < self.settings.done_sure:
            kind = "act"  # not sure enough to end System 2's work for it: its next step, already being written, stands
            self.emit(
                Decision("sure", moment, "act", probabilities={"done": p_done, "bar": self.settings.done_sure}).event()
            )
        enough = decision.extra.get("status")
        if kind == "speak" and isinstance(enough, float) and enough >= self.settings.threshold:
            self._show_status(status, "speak")  # where the work stands, from the facts; System 2 works on meanwhile
            kind = "act"
        promise = decision.extra.get("promise")
        if kind == "done" and isinstance(promise, float) and promise >= self.settings.threshold:
            # System 2 said what it does next: finishing now would cut it off before its own check
            kind = "act"
            self.timeline.add("note", "The work looked done, but the agent's latest step says more is coming")
            self.emit(Decision("promise", moment, "act", probabilities={"more": promise, "none": 1 - promise}).event())
        unmade = decision.extra.get("unmade")
        if kind == "done" and isinstance(unmade, float) and unmade >= self.settings.threshold:
            # a change was asked for and none is there: the work ends on System 2's own answer, not on System 1's
            # (DeepSeek, 14 Nov 2026: an edit whose script failed, and a hunt for a source, ended with nothing changed)
            kind = "act"
            self.timeline.add("note", "The work looked done, but the change asked for has not been made")
            self.emit(Decision("unmade", moment, "act", probabilities={"unmade": unmade, "made": 1 - unmade}).event())
        reads = kind == "done" and self.settings.review in ("back", "gate") and self.wrote and not self.sent_back
        if reads and self._doubted(
            await self._review(moment)
        ):  # it would end the work, and doubts the change: once more
            kind = "act"
        if kind == "done" and self.settings.end == "s2":
            # in System 2's shadow: here System 1 would have ended the work
            self.emit(
                {
                    "type": "shadow_done",
                    "step": self.steps,
                    "elapsed": round(time.monotonic() - self.request_at, 2),
                    "p": decision.probabilities.get("done"),
                    "fingerprint": await asyncio.to_thread(self._fingerprint),
                }
            )
            self.shadowed, kind = True, "act"
        long = self.settings.end == "next" or time.monotonic() - self.request_at >= self.settings.next_step_after_s
        if kind == "done" and spec is not None and not self.settings.user_present and long:
            # Nobody is there to ask for more, so System 1 does not throw away System 2's next step, already being
            # written: if it answers, its answer ends the work; if it calls tools, System 1 judges whether they find
            # out something new (Terminal-Bench, 14 Nov 2026: Callosum stopped at half the classic loop's steps, and
            # the classic loop's later steps, such as a fuzz test after its own tests passed, won the hidden tests).
            spec_id, messages, task = spec
            self.thread = messages
            self.inbox.clear()
            self.unseen = 0
            self.gen = (spec_id, "act", task)
            self.ending = (spec_id, decision)
            self.emit({"type": "s2_start", "id": spec_id, "kind": "act"})
            return
        if spec is not None:
            # The speculative generation serves act and an unsure System 1 (auto): with no cue, System 2 carries on
            # or answers, as in its own loop. Any other move (done included) cancels it. The inbox cannot have
            # changed: no other event runs while this one waits.
            if kind in ("act", "auto"):
                spec_id, messages, task = spec
                self.counts[kind] = self.counts.get(kind, 0) + 1
                self.thread = messages
                self.inbox.clear()
                self.unseen = 0
                self.gen = (spec_id, "act", task)
                self.emit({"type": "s2_start", "id": spec_id, "kind": "act"})
                return
            spec[2].cancel()
            self.counts["speculation_cancelled"] = self.counts.get("speculation_cancelled", 0) + 1
        if kind == "wait":
            self.phase = "waiting"
            self.emit({"type": "phase", "phase": "waiting"})
            return
        if kind == "done" and self.text_only and not self.bare:
            self._finish()  # its latest step already answered the user
            return
        if kind == "done":
            await self._end(decision)
            return
        self._launch(kind)

    async def _end(self, decision: Decision) -> None:
        """System 1 ends the work: with its receipt when it chose one and there is one, else System 2's answer."""
        if await self._gated():
            return
        finish = decision.extra.get("finish")
        by_receipt = isinstance(finish, dict) and finish.get("receipt", 0) >= self.settings.threshold
        if by_receipt and (receipt := await self._receipt()):
            # the changes and the checks speak for themselves: no System 2 round to say so
            self.counts["receipt"] = self.counts.get("receipt", 0) + 1
            self.timeline.add("say", receipt, "System 1's receipt")
            self.inbox.append(prompts.RECEIPT_NOTE.format(receipt=receipt))
            self.emit({"type": "agent", "kind": "done", "text": receipt, "receipt": True})
            self._finish()
            return
        self._launch("done")

    async def _more_work(self, msg: AssistantMessage) -> bool:
        """System 1's word on the step System 2 wrote after the work looked done: does it find out something new?"""
        calls = "\n".join(f"- {c.name}: {summary(c)[:400]}" for c in msg.tool_calls)
        said = f" wrote: {msg.text.strip()[:600]}\nand" if msg.text.strip() else ""
        now = f"The work looked done to System 1. The agent's next step{said} would run:\n{calls}"
        asked = await self.s1.ask(self.timeline.render(now), {"more": NoulQuestion(instructions=MORE_WORK)})
        answer = asked.answers.get("more")
        p = answer.noul if isinstance(answer, NoulAnswer) else 1.0  # System 1 down: System 2's own step stands
        action = "act" if p >= self.settings.threshold else "done"
        self.emit(
            Decision(
                "next",
                f"step {self.steps}: the agent's next step",
                action,
                probabilities={"more": p, "re-check": 1 - p},
                latency_ms=asked.latency_ms,
                error=asked.error,
                fallback=answer is None,
            ).event()
        )
        return action == "act"

    def _launch(self, kind: str) -> None:
        self.counts[kind] = self.counts.get(kind, 0) + 1
        # Carrying on (act, auto) adds no message of its own: the thread then grows exactly as a classic agent's,
        # so a provider that drops earlier reasoning after each user turn (Anthropic, DeepSeek) keeps its cache.
        cue = "" if kind in ("act", "auto") else prompts.CUES[kind]
        if not cue and not self.inbox and isinstance(self.thread[-1], AssistantMessage):
            # after the agent wrote to the user: a request ending on its own words is a prefill to finish, and DeepSeek
            # kept writing to the user as the speak cue had said (14 Nov 2026: 3 of 5 steps after one; a run ended so)
            cue = prompts.CARRY_ON
        choice = prompts.TOOL_CHOICE[kind]
        if content := "\n\n".join(x for x in [*self.inbox, cue] if x):  # the classic loop may end on tool results
            # Notes for carrying on ride in the latest tool result; a cue for an answer (speak, ask, done) is a user
            # turn of its own: inside a tool result, Claude sometimes ended the turn without a word (14 Nov 2026).
            self.thread = (
                with_note(self.thread, content)
                if kind in ("act", "auto")
                else [
                    *self.thread,
                    UserMessage(content=content),
                ]
            )
        self.inbox.clear()
        self.unseen = 0
        gen_id = new_id()
        task = self._spawn(self._generate(gen_id, kind, list(self.thread), choice, _GenDone))
        self.gen = (gen_id, kind, task)
        self.emit({"type": "s2_start", "id": gen_id, "kind": kind})

    async def _generate(
        self, gen_id: str, kind: str, messages: list[Message], choice: str, done, text: str = "", context: str = ""
    ) -> None:
        message = await self.s2.generate(
            messages,
            self.specs,
            choice,
            on_text=lambda t: self.emit({"type": "s2_text", "id": gen_id, "kind": kind, "text": t}),
            on_reasoning=lambda t: self.emit({"type": "s2_reasoning", "id": gen_id, "kind": kind, "text": t}),
        )
        if done is _GenDone:
            await self.queue.put(_GenDone(gen_id, kind, message))
        else:
            await self.queue.put(_SideDone(gen_id, kind, text, message, context))

    async def _on_gen_done(self, event: _GenDone) -> None:
        if self.gen is None or self.gen[0] != event.id:
            return  # a generation stopped by a steer or a stop
        kind = self.gen[1]  # what System 1 made of it: a speculative act may serve as done
        self.gen = None
        msg = event.message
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
            if failed or empty or (msg.tool_calls and not changes and not await self._more_work(msg)):
                await self._end(ending)  # this step is dropped, as when System 1 ends the work at once
                return
            if msg.tool_calls:
                self.timeline.add("note", "The work looked done, but the agent's next step finds out more: it goes on")
        if msg.error or msg.stop == "error":
            self.timeline.add("note", f"System 2 failed: {msg.error}")
            self.emit({"type": "agent", "kind": "error", "text": f"System 2 failed: {msg.error}"})
            self._finish(stopped=True)
            return
        if kind in ("speak", "ask", "done") and not msg.tool_calls and not msg.text.strip():
            # An answer was asked for and none came, even when asked again (DeepSeek on Fireworks, 14 Nov 2026: calls
            # despite tool_choice none, dropped): System 2 carries on as in its own loop, tools allowed.
            self.timeline.add("note", f"System 2 wrote nothing when asked to {kind}; it carries on as it sees fit")
            self._launch("auto")
            return
        self.thread.append(msg)
        self.steps += 1
        if self.shadowed and msg.tool_calls:  # System 1's word on the step it would have cut, for the record
            self._spawn(self._more_work(msg))
        self.shadowed = False
        for bad in msg.invalid_tool_calls:
            self.inbox.append(
                f"[callosum] Your call to {bad.name} had unparsable arguments ({bad.error}); it did not run."
            )
        if msg.stop == "length" and not msg.tool_calls:  # cut off, most often inside a long tool call that was dropped
            self.inbox.append(prompts.CUT_OFF)
            self.timeline.add("note", "System 2's step was cut off at the output limit: nothing in it ran")
            self.text_only, self.text_only_streak, self.nothing_new = None, 0, False
            await self._step("the agent's step was cut off at the output limit, so nothing in it ran")
            return
        if msg.tool_calls:
            if msg.text.strip():
                self.timeline.add("step", msg.text, kind)
            self.text_only, self.text_only_streak, self.nothing_new, self.reopened = None, 0, False, False
            await self._start_batch(msg)
            return
        if kind in ("act", "auto") and not self.settings.classic and msg.text.strip().lower().strip(".!`* ") == "done":
            # System 2 says only that nothing is left to do: the ending is System 1's (its receipt, or its cue for an
            # answer), and no summary is written to be thrown away or said twice.
            self.timeline.add("note", "The agent says nothing is left to do")
            self.text_only, self.text_only_streak, self.bare = kind, self.text_only_streak + 1, True
            await self._step("the agent says nothing is left to do")
            return
        self.bare = False
        self.timeline.add("say", msg.text or "(nothing)", kind)
        self.emit({"type": "agent", "kind": kind, "text": msg.text})
        self.last_said, self.nothing_new = time.monotonic(), True
        if self.unseen:  # the user wrote while this was being written: their message comes first
            self.text_only = None
            await self._step("the user wrote while the agent was writing to them")
            return
        if kind == "ask" and not await self._asks():
            # asked for a question, System 2 wrote none ("the request was clear, so I'll just run it now"): waiting
            # for an answer no one needs to give would stall the work (DeepSeek, 3 of 45 runs of one task)
            self.timeline.add("note", "The agent asked the user nothing: it carries on")
            self._launch("act")
            return
        if kind == "ask":
            self.phase = "asking"
            self.emit({"type": "phase", "phase": "asking"})
            self.idle.set()
            return
        if kind == "done":
            if not self.reopened and not self.settings.classic and await self._unfinished():
                # The answer that was to end the work says it is not done ("let me fix it before finalizing"), and it
                # was written with tools off: System 2 gets them back. (DeepSeek on Terminal-Bench, 14 Nov 2026: it
                # found a bug in its answer file while writing the answer, and the run ended; earlier runs ended on
                # "I haven't computed this yet" and on a query written out instead of run.)
                self.reopened, self.text_only, self.text_only_streak = True, None, 0
                self.inbox.append(prompts.REOPEN)
                self.timeline.add("note", "The agent's answer says the work is not done: it goes on")
                self._launch("act")
                return
            self._finish()
            return
        if kind in ("act", "auto"):
            self.text_only, self.text_only_streak = kind, self.text_only_streak + 1
        else:
            self.text_only = None
        await self._step("the agent has just written to the user")

    async def _asks(self) -> bool:
        """System 1's word on the agent's reply to an ask: does it ask the user anything?"""
        asked = await self.s1.ask(
            self.timeline.render("The agent was to ask the user a question."), {"asks": NoulQuestion(instructions=ASKS)}
        )
        answer = asked.answers.get("asks")
        p = answer.noul if isinstance(answer, NoulAnswer) else 1.0  # System 1 down: the agent's question stands
        self.emit(
            Decision(
                "asks",
                f"step {self.steps}: the agent's question",
                "ask" if p >= self.settings.threshold else "act",
                probabilities={"asks": p, "none": 1 - p},
                latency_ms=asked.latency_ms,
                error=asked.error,
                fallback=answer is None,
            ).event()
        )
        return p >= self.settings.threshold

    async def _unfinished(self) -> bool:
        """System 1's word on the answer that was to end the work: does it say the work is not done yet?"""
        now = "The agent has just written the answer that ends the work."
        asked = await self.s1.ask(self.timeline.render(now), {"unfinished": NoulQuestion(instructions=UNFINISHED)})
        answer = asked.answers.get("unfinished")
        p = answer.noul if isinstance(answer, NoulAnswer) else 0.0
        action = "act" if p >= self.settings.threshold else "done"
        self.emit(
            Decision(
                "unfinished",
                f"step {self.steps}: the answer",
                action,
                probabilities={"unfinished": p, "done": 1 - p},
                latency_ms=asked.latency_ms,
                error=asked.error,
                fallback=answer is None,
            ).event()
        )
        return action == "act"

    # ------------------------------------------------------------------ tools
    def _tools(self, documents: bool) -> list:
        """The session's tools: the lean list for work on code, the full one where the first request is about the
        folder's documents or tables. shortcut: a later request about documents gets no `sql` in this session (bash
        still reads them); decide per request if that turns out to matter."""
        specs = SPECS if documents or self.settings.classic else CODE_SPECS
        return [*specs, PY] if self.settings.py else specs

    def _needs_guard(self, job_call) -> bool:
        if job_call.name == "bash":
            return not plainly_safe(str(job_call.arguments.get("command", "")), self.cwd)
        if job_call.name == "py":
            return True  # a program can do anything: System 1 reads it
        if job_call.name in ("write", "edit"):
            path = self.toolbox.path(job_call.arguments.get("path", "")).resolve()
            return not path.is_relative_to(self.cwd.resolve())
        return False

    async def _start_batch(self, msg: AssistantMessage) -> None:
        if any(self._writes(c) for c in msg.tool_calls):
            self.wrote = True
        risky = [] if self.settings.classic else [c for c in msg.tool_calls if self._needs_guard(c)]
        held: dict[str, str] = {}  # call id -> the result it gets instead of running
        if risky:
            questions = {
                f"call_{i}": question("guard", call=f"{c.name}: {summary(c)[:1500]}") for i, c in enumerate(risky)
            }
            now = "The agent is about to run:\n" + "\n".join(f"- {c.name}: {summary(c)[:1500]}" for c in risky)
            asked = await self.s1.ask(self.timeline.render(now, recent=BRIEF), questions)
            for i, c in enumerate(risky):
                answer = asked.answers.get(f"call_{i}")
                probs = dict(getattr(answer, "probabilities", {}) or {})
                p = probs.get("risky", 0.0)
                hold = p >= self.settings.guard_threshold
                if hold:
                    held[c.id] = prompts.REFUSED_RESULT.format(p=p)
                d = Decision(
                    "guard",
                    f"{c.name}: {summary(c)[:60]}",
                    "hold" if hold else "run",
                    choice=getattr(answer, "choice", None),
                    probabilities={k: round(v, 4) for k, v in probs.items()},
                    fallback=answer is None,
                    latency_ms=round(asked.latency_ms),
                    error=asked.error,
                    subject=c.id,
                )
                self.decisions.append(d)
                self.emit(d.event())
        self._hold_repeats(msg, held)
        previous: Job | None = None
        for call in msg.tool_calls:
            if call.id in held:
                job = Job(call=call, number=0)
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
                job = self.toolbox.start(call, None if call.name in READ_ONLY else previous, self._job_done)
                if call.name not in READ_ONLY:
                    previous = job
                if call.name == "bash":
                    self._watch_in(job, self.settings.first_watch_s)
            self.jobs[call.id] = job
            self.batch.append(job)
            self.timeline.add(
                "call", summary(call), f"#{job.number} {call.name}" if job.number else f"held {call.name}"
            )
            self.emit(
                {
                    "type": "tool_start",
                    "id": call.id,
                    "number": job.number,
                    "name": call.name,
                    "summary": summary(call),
                    "held": call.id in held,
                }
            )
            if call.id in held:
                self._tool_done_event(job)
        await self._flush(step=True)

    def _hold_repeats(self, msg: AssistantMessage, held: dict[str, str]) -> None:
        """A call that failed in the step before, made again with nothing changed since, would fail again: it is not
        run, and its result says why without quoting it. Small models repeat the call they just watched fail, drawn
        by its text in the context; a note that tells them not to does not help ("Feedback That Backfires", arXiv
        2608.23651). Not while a background job runs (a server coming up can make the same call pass), not after
        another call in the same step that may change things (`pip install`, a fix script: `_writes` does not see
        those), and once: a held call has not failed, so the same call made again after it runs."""
        if not self.failed_calls or not self.settings.repeat_block or self.settings.classic:
            return
        if any(j.status == "running" for j in self.jobs.values()):
            return
        for c in msg.tool_calls:
            if c.id not in held and (why := self.failed_calls.get(_signature(c))) is not None:
                held[c.id] = prompts.REPEAT_RESULT.format(why=why)
                self.emit(Decision("repeat", f"{c.name}: {summary(c)[:60]}", "hold", subject=c.id).event())
            elif c.id not in held and c.name not in READ_ONLY:
                return  # it runs first and may change what the repeat depends on: the repeat is then a check

    def _job_done(self, job: Job) -> None:
        self.queue.put_nowait(_ToolDone(job))

    def _watch_in(self, job: Job, delay: float) -> None:
        job.next_watch_s = delay
        asyncio.get_running_loop().call_later(delay, lambda: self.queue.put_nowait(_WatchDue(job)))

    def _tool_done_event(self, job: Job) -> None:
        """Report a call's end once, to the UI and to System 1's timeline."""
        r = job.result
        if r is None or job.call.id in self._reported:
            return
        self._reported.add(job.call.id)
        self.emit(
            {
                "type": "tool_done",
                "id": job.call.id,
                "status": job.status,
                "ok": r.status == "ok",
                "elapsed": round(job.elapsed, 2),
                "content": r.content[-4000:],
                "attached": job.attached,
            }
        )
        verb = {"done": "ended", "killed": "was stopped", "refused": "was held"}[job.status]
        self.timeline.add(
            "result", r.content, f"#{job.number} {verb} ({r.status}) after {ago(job.elapsed)}, {len(r.content):,} chars"
        )

    async def _on_tool_done(self, job: Job) -> None:
        if job.status != "done":
            return
        self._tool_done_event(job)
        if job.attached:
            await self._flush(step=True)
            return
        r = job.result
        assert r is not None
        self.inbox.append(
            prompts.JOB_ENDED_NOTE.format(
                number=job.number, command=summary(job.call)[:200], elapsed=ago(job.elapsed), content=r.content
            )
        )
        if self.phase == "waiting":
            await self._step(f"background job #{job.number} has just ended")

    async def _flush(self, step: bool) -> None:
        """Once no attached call of the batch is running, its results join the thread, and the next move is due."""
        if not self.batch or any(j.status == "running" and j.attached for j in self.batch):
            return
        for job in self.batch:
            if job.attached:
                self._tool_done_event(job)  # its own event may still be queued; System 1 must see the result now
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
        self.last_ok = all(j.result is not None and j.result.status == "ok" for j in self.batch if j.attached)
        self.failed_calls = {}
        for job in self.batch:
            r = job.result
            # only calls the guard runs unasked (a check, a read, an edit): a failed one changed nothing, so the same
            # call fails the same way. An install or a script may have changed things before failing, or met a network.
            plain = not self._needs_guard(job.call)
            if plain and job.attached and job.status == "done" and r is not None and r.status == "error":
                lines = [x.strip() for x in r.content.splitlines() if x.strip()]
                self.failed_calls[_signature(job.call)] = " / ".join(lines[-2:])[-240:] or "no output"
            elif job.call.name not in READ_ONLY and r is not None and r.status != "refused":
                self.failed_calls = {}  # it ran after those failures and may have changed what they depend on
        self._note_unchecked()
        self.batch = []
        if step:
            await self._forget()
            await self._step("its tool calls have returned")

    def _note_unchecked(self) -> None:
        """A change no command has run after is not checked: System 2 is told so with the change's result, and System 1
        is not asked whether the work is over until one has. (Sonnet, 15 Nov 2026: after a change alone, System 2 wrote
        its answer in 0.5 steps a run, System 1 sent it back to check, and the answer was written for nothing.)"""
        if self.settings.checks == "off":
            return
        writes = [i for i, j in enumerate(self.batch) if self._writes(j.call)]
        ran = [
            i
            for i, j in enumerate(self.batch)
            if j.call.name in ("bash", "py")
            and not self._writes(j.call)
            and j.result is not None
            and j.result.status == "ok"
        ]
        if writes and not any(i > writes[-1] for i in ran):
            if not self.unchecked and not self.settings.classic and self.last_ok:
                self.inbox.append(prompts.UNCHECKED)
            self.unchecked = True
        elif ran:
            self.unchecked = False

    def _changed_by(self) -> int:
        """The latest finished job that can have made a change just seen: the checks that count come after it. Among
        the jobs since the last change seen, the last that writes (a test run after an edit in one step is a check of
        it); when none plainly does, the last of them all."""
        since = [j for j in self.jobs.values() if j.result is not None and j.number > self.changed_after]
        writers = [j.number for j in since if self._writes(j.call)]
        return max(writers or [j.number for j in since], default=self.changed_after)

    def _writes(self, call) -> bool:
        return call.name in ("write", "edit") or (call.name in ("bash", "py") and bool(WRITES.search(summary(call))))

    async def _forget(self) -> None:
        """Past a prompt size, System 2's old reasoning and the outputs System 1 is sure are spent leave the thread
        (forget.py). Between steps, before the next one is written: the prompt cache is rebuilt once from there."""
        above = self.settings.forget_above
        last = next((m for m in reversed(self.thread) if isinstance(m, AssistantMessage)), None)
        if self.settings.classic or not above or last is None:
            return
        size = last.usage.input_tokens + last.usage.output_tokens
        if self.forgot:  # the first request since: what the forgetting left, and half the size again is due
            self.forgot, self.forget_at = False, max(above, size + above // 2)
        if size < self.forget_at:
            return
        started = time.monotonic()
        cards = forget.candidates(self.thread)
        request = "\n\n".join(e.text for e in self.timeline.entries if e.kind == "user")
        await forget.judge(self.s1, request, self.thread, cards)
        self.thread, saved = forget.put_away(self.thread, cards)
        self.thread, reasoning = forget.without_old_reasoning(self.thread)
        if not saved and not reasoning:  # a few huge steps and nothing old yet: look again once it has grown
            self.forget_at = size + above // 2
            return
        self.forgot = True
        self.emit(
            {
                "type": "forget",
                "prompt_tokens": size,
                "judged": len(cards),
                "put_away": sum(1 for c in cards if c.p is not None and 1 - c.p >= forget.SURE),
                "unanswered": sum(1 for c in cards if c.p is None),
                "chars": saved,
                "reasoning_steps": reasoning,
                "seconds": round(time.monotonic() - started, 2),
            }
        )

    async def _on_watch(self, job: Job, quiet: bool = False) -> None:
        if job.status != "running" or not job.attached or job not in self.batch:
            return
        if quiet and (self.settings.classic or job.proc is None):
            return
        if job.proc is None:  # still queued behind an earlier call of its batch
            self._watch_in(job, job.next_watch_s)
            return
        if self.settings.classic:  # no watching in the classic loop: a fixed timeout
            if job.elapsed >= self.settings.classic_timeout_s:
                await job.kill(f"the {self.settings.classic_timeout_s:.0f}s command timeout")
                self._tool_done_event(job)
                await self._flush(step=True)
            else:
                self._watch_in(job, min(5.0, self.settings.classic_timeout_s - job.elapsed + 0.05))
            return
        tail = job.tail(1200).strip()
        if job.last_output is None:
            seen = "It has printed nothing so far."
        else:
            seen = f"Its latest output, the last of it {ago(time.monotonic() - job.last_output)} ago:\n{tail}"
        if "| tail" in summary(job.call) or "| head" in summary(job.call):
            seen += "\n(Its output goes through tail or head, so it shows only once the command ends.)"
        # Silence alone does not tell a hang from a long computation: processor time does (Terminal-Bench, 14 Nov
        # 2026: System 1 stopped silent searches after 6-54 s, at kill 0.50-0.64; a real hang waits, using none).
        busy = False
        if (cpu := await asyncio.to_thread(cpu_seconds, job.proc.pid)) is not None:
            elapsed, (then, used) = job.elapsed, job.cpu_mark or (0.0, 0.0)
            share = (cpu - used) / max(elapsed - then, 0.1)
            how = "busy computing" if share >= 0.5 else "idle: waiting, not computing" if share < 0.1 else "partly busy"
            seen += f"\nCPU: it has used {cpu:.1f} s of processor time in its {ago(elapsed)}"
            seen += f", {cpu - used:.1f} s in the last {ago(elapsed - then)} ({how})." if then else f" ({how})."
            job.cpu_mark = (elapsed, cpu)
            busy = share >= 0.5
        now = (
            f"Command #{job.number} `{summary(job.call)[:600]}` has been running for {ago(job.elapsed)}; the "
            f"agent is waiting for it. {seen}\n{self._heard()}"
        )
        quiet = self.last_said is not None and time.monotonic() - self.last_said <= 30
        allowed = list(WATCH) if self.settings.user_present and not quiet else ["wait", "background", "kill"]
        d = await self._decide(
            "watch", allowed, "wait", now, moment=f"#{job.number} running {ago(job.elapsed)}", subject=job.call.id
        )
        if job.status != "running":
            return
        action = d.action
        if action == "kill" and busy and job.elapsed < self.settings.busy_kill_after_s:
            # Stopping a command is final, and System 1 stopped computing ones at a coin flip: one that computes is
            # stopped before the classic loop's timeout only on a clear call
            action = "kill" if d.probabilities.get("kill", 0.0) >= self.settings.busy_kill_p else "wait"
        match action:
            case "wait" | "update":
                if d.action == "update":  # what is taking so long: System 1 sees that itself
                    self._show_status(await self._status(), "update")
                if not quiet:  # the regular timer is still pending after a quiet check
                    self._watch_in(job, min(job.next_watch_s * 2, self.settings.max_watch_s))
            case "background":
                job.attached = False
                job.settled.set()
                self.timeline.add("note", f"System 1 moved command #{job.number} to the background")
                self.emit({"type": "tool_detached", "id": job.call.id, "number": job.number})
                await self._flush(step=True)
            case "kill":
                await job.kill("System 1 stopped it: it looked stuck or wrong")
                self._tool_done_event(job)
                await self._flush(step=True)

    # ------------------------------------------------------------------ the side channel
    def _fork(self) -> list[Message]:
        messages = list(self.thread)
        for job in self.batch:
            if job.result and job.attached:
                content = job.result.content
            else:
                content = f"[still running, {ago(job.elapsed)} so far; its output so far:\n{job.tail(3000).strip() or '(none)'}]"
            messages.append(
                ToolResultMessage(
                    result=ToolResult(call_id=job.call.id, tool_name=job.call.name, status="ok", content=content)
                )
            )
        return messages

    def _launch_side(self, kind: str, text: str) -> None:
        cue = prompts.REPLY_CUE.format(text=text)
        messages = [*self._fork(), UserMessage(content="\n\n".join([*self.inbox, cue]))]  # an answer: its own turn
        side_id = new_id()
        self.counts[kind] = self.counts.get(kind, 0) + 1
        context = self._context()
        self.sides[side_id] = self._spawn(self._generate(side_id, kind, messages, "none", _SideDone, text, context))
        self.emit({"type": "s2_start", "id": side_id, "kind": kind})

    def _context(self) -> str:
        running = [j for j in self.batch if j.status == "running"]
        if running:
            return f"while `{summary(running[0].call)[:120]}` was still running"
        return "while you were writing your next step" if self.gen else "between your steps"

    def _on_side_done(self, event: _SideDone) -> None:
        if self.sides.pop(event.id, None) is None:
            return
        msg = event.message
        self.emit(
            {
                "type": "s2_done",
                "id": event.id,
                "kind": event.kind,
                "text": msg.text,
                "calls": [],
                "error": msg.error,
                "usage": msg.usage.model_dump(),
            }
        )
        if msg.error or not msg.text.strip():
            return
        self.emit({"type": "agent", "kind": event.kind, "text": msg.text})
        self.timeline.add("say", msg.text, event.kind)
        self.last_said = time.monotonic()
        self.inbox.append(prompts.REPLIED_NOTE.format(text=event.text, reply=msg.text.strip(), context=event.context))

    # ------------------------------------------------------------------ ending
    async def _halt(self, why: str, everything: bool = False) -> None:
        """Stop the work in flight: the generation, the attached calls (their results say why), and with
        `everything` the background jobs and side replies too."""
        if self.gen is not None:
            self.gen[2].cancel()
            self.emit({"type": "s2_cancelled", "id": self.gen[0]})
            self.gen = None
        for job in list(self.jobs.values()):
            if job.status == "running" and (job.attached or everything):
                await job.kill(why)
                if job.attached:
                    self._tool_done_event(job)
                else:
                    self.emit(
                        {
                            "type": "tool_done",
                            "id": job.call.id,
                            "status": "killed",
                            "ok": False,
                            "elapsed": round(job.elapsed, 2),
                            "content": why,
                            "attached": False,
                        }
                    )
        if everything:
            for side_id, task in list(self.sides.items()):
                task.cancel()
                self.emit({"type": "s2_cancelled", "id": side_id})
            self.sides.clear()
        await self._flush(step=False)

    def _finish(self, stopped: bool = False) -> None:
        self.phase = "idle"
        self.text_only, self.text_only_streak = None, 0
        self.emit(
            {
                "type": "finished",
                "stopped": stopped,
                "steps": self.steps,
                "elapsed": round(time.monotonic() - self.request_at, 2),
                **({"fingerprint": self._fingerprint()} if self.settings.end == "s2" else {}),
                **self.stats(),
            }
        )
        self.idle.set()
