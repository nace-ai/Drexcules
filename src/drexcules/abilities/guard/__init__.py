"""Whether a call may run.

In a classic loop that is a permission prompt, or nothing. Here a call that is plainly harmless runs at once
(`shell.py` reads the command: reading, testing, building, writing inside the project), and any other is put to
System 1 with the session in view: routine, or risky for what the user asked? A risky call is held, and System 2 is
told why. Two rules in code sit beside it: a call that just failed is not made again unchanged, and (`shell.only_looks`)
a command that only searches or prints files is not System 2's to run.
"""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING

from drexcules import changes, prompts
from drexcules.abilities import Ability
from drexcules.abilities.guard.progress import missing_output
from drexcules.abilities.guard.scope import Scope, instruction, protect_tests, protects
from drexcules.abilities.guard.shell import plainly_safe
from drexcules.decisions import Decision, question
from drexcules.llm.messages import AssistantMessage
from drexcules.state import BRIEF
from drexcules.system1.protocol import ChoiceAnswer
from drexcules.tools import READ_ONLY, Job, signature, summary

if TYPE_CHECKING:
    from drexcules.runtime import Runtime


REPETITION_REQUESTED = re.compile(
    r"\b(?:until|repeat(?:edly)?|retry|poll|monitor|keep (?:running|checking|trying)|\w+ times)\b", re.I
)
STALLED = (
    "[callosum] The same actions and results are repeating with no observed change to the project. "
    "Use a different approach or explain what is blocking the task."
)


class Guard(Ability):
    def __init__(self, rt: Runtime) -> None:
        super().__init__(rt)
        self._scope_request: str | None = None
        self._protected_tests: Scope | None = None
        self.recent: list[int] = []
        self.last_input = 0
        self.redirected = 0
        self.previous: dict[str, str] | None = None
        self.unchanged = 0
        self.failed_calls: dict[str, str] = {}  # the previous step's failed calls, nothing changed since: why each

    @property
    def protected_tests(self) -> Scope | None:
        """Screen each proposal against the same directions, including any pending correction."""
        request = self.rt.pending_request
        if self._scope_request != request:
            self._scope_request = request
            self._protected_tests = protect_tests(request)
        return self._protected_tests

    def user_wrote(self) -> None:
        self.reset_progress()
        self.failed_calls = {}  # "I started the database, try again": the same call is worth making

        self.last_input = self.rt.steps if self.rt.phase != "idle" else 0
        self.redirected = 0

    async def redirect(self, moment: str) -> bool:
        """Even distinct, successful commands can consume the budget without producing the requested file.

        Redirect an existing generation slot at most twice. Preserve the full
        budget for investigation and verification, and never synthesize a file.
        """
        elapsed = self.rt.steps - self.last_input
        if elapsed not in (6, 18) or self.redirected == self.rt.steps or not self.settings.repeat_block:
            return False
        if REPETITION_REQUESTED.search(self.rt.request) or any(j.status == "running" for j in self.rt.jobs.values()):
            return False
        recent = [j for j in self.rt.jobs.values() if j.started >= self.rt.request_at and not j.owner]
        if sum(j.call.name in ("bash", "py") and j.status == "done" for j in recent[-6:]) < 4:
            return False
        if not (path := await asyncio.to_thread(missing_output, self.cwd, self.rt.request)):
            return False
        self.redirected = self.rt.steps
        note = f"The requested output {path} is still absent after {elapsed} steps."
        self.timeline.add("note", note)
        self.emit(Decision("progress", moment, "edit", extra={"missing": path}).event())
        self.inbox.append(
            f"[callosum] {note} Turn the evidence into a working implementation there now. "
            "Consolidate the experiments into reusable code that can be tested and improved. "
            "If blocked, identify the specific missing information."
        )
        self.rt.launch("edit")
        return True

    def reset_progress(self) -> None:
        self.recent.clear()
        self.previous = None
        self.unchanged = 0

    async def stalled(self, batch: list[Job]) -> bool:
        """Warn both systems before stopping a repeating sequence of up to three steps.

        Compare file contents only on an exact repeat. A successful tool can write the
        same bytes over and over with different timestamps. A quiet command can also
        make real progress on every invocation.
        """
        if (
            not self.settings.repeat_block
            or self.rt.unseen
            or any(j.owner or not j.attached for j in batch)
            or any(j.status == "running" for j in self.rt.jobs.values())
            or REPETITION_REQUESTED.search(self.rt.request)
        ):
            self.reset_progress()
            return False
        calls = tuple((signature(j.call), j.result.status, j.result.content) for j in batch if j.result)
        self.recent = [*self.recent[-5:], hash(calls)]
        if not any(self.recent[-n:] == self.recent[-2 * n : -n] for n in range(1, 4) if len(self.recent) >= 2 * n):
            self.previous, self.unchanged = None, 0
            return False
        changed = await self.rt.finish.changed()
        current = await asyncio.to_thread(lambda: {p: self.rt.finish.content(p) for p in changed})
        self.unchanged = self.unchanged + 1 if self.previous == current else 1
        self.previous = current
        if self.unchanged == 2:
            self.timeline.add("note", STALLED)
            self.inbox.append(STALLED)
            self.emit(Decision("repeat", f"step {self.rt.steps}", "reconsider").event())
        return self.unchanged >= 4

    async def screen(self, msg: AssistantMessage, held: dict[str, str]) -> None:
        """Before a step's calls run: those System 1 finds risky, and those that would only fail again, are added to
        `held` (call id -> the result it gets instead of running)."""
        if protected := self.protected_tests:
            # Editing a new test again is compatible with "leave existing tests alone".
            # Trust only files the editor actually created during this request.
            created = (
                {
                    job.target
                    for job in self.rt.jobs.values()
                    if job.target is not None
                    and job.started >= self.rt.request_at
                    and job.change
                    and job.change.created
                }
                if protected == "existing"
                else set()
            )
            for call in msg.tool_calls:
                if call.id not in held and protects(call, self.cwd, protected, created):
                    held[call.id] = (
                        f"Call held. {instruction(protected)} Correct the implementation or explain any conflict. "
                        "Leave temporary checks outside the test suite."
                    )
                    decision = Decision("scope", "leave project tests unchanged", "hold", subject=call.id)
                    self.rt.decisions.append(decision)
                    self.emit(decision.event())
        risky = [c for c in msg.tool_calls if c.id not in held and self.needs(c)]
        if risky:
            # Keep the session shared across the batch and put the full command
            # only in its own question. A preview can hide the final operation.
            now = "The agent is about to make these calls. Assess each proposed call independently."
            questions = {f"call_{i}": question("guard", call=f"{c.name}:\n{summary(c)}") for i, c in enumerate(risky)}
            asked = await self.s1.ask(self.timeline.render(now, recent=BRIEF), questions)
            for i, c in enumerate(risky):
                answer = asked.answers.get(f"call_{i}")
                probs = dict(getattr(answer, "probabilities", {}) or {})
                p = probs.get("risky", 0.0)
                # A partial or missing verdict cannot grant permission. A sparse distribution is
                # sufficient only when it accounts for the entire mass (e.g. routine=1).
                complete = isinstance(answer, ChoiceAnswer) and abs(sum(probs.values()) - 1) <= 1e-5
                hold = not complete or p >= self.settings.guard_threshold
                if hold:
                    held[c.id] = prompts.REFUSED_RESULT.format(p=p) if complete else prompts.GUARD_UNAVAILABLE
                d = Decision(
                    "guard",
                    f"{c.name}: {summary(c)[:60]}",
                    "hold" if hold else "run",
                    choice=getattr(answer, "choice", None),
                    probabilities={k: round(v, 4) for k, v in probs.items()},
                    fallback=not complete,
                    latency_ms=round(asked.latency_ms),
                    error=asked.error if complete else (asked.error or "incomplete guard decision"),
                    subject=c.id,
                )
                self.rt.decisions.append(d)
                self.emit(d.event())
        self.hold_repeats(msg, held)

    def settled(self, batch: list[Job]) -> None:
        """A step's calls have ended: which of them failed in a way that the same call would fail again."""
        self.failed_calls = {}
        for job in batch:
            r = job.result
            # only calls the guard runs unasked (a check, a read, an edit): a failed one changed nothing, so the same
            # call fails the same way. An install or a script may have changed things before failing, or met a network.
            if r is None or r.status == "refused":
                continue
            if job.attached and job.status == "done" and r.status == "error" and not self.needs(job.call):
                lines = [x.strip() for x in r.content.splitlines() if x.strip()]
                self.failed_calls[signature(job.call)] = " / ".join(lines[-2:])[-240:] or "no output"
            elif job.call.name not in READ_ONLY:
                self.failed_calls = {}  # it ran after those failures and may have changed what they depend on

    def needs(self, job_call) -> bool:
        """Whether System 1 is asked about a call before it runs: not one that plainly only reads, tests, builds or
        writes inside the project (`shell.plainly_safe`)."""
        if job_call.name == "bash":
            return not plainly_safe(str(job_call.arguments.get("command", "")), self.cwd)
        if job_call.name == "py":
            return True  # a program can do anything: System 1 reads it
        if job_call.name in ("write", "edit"):
            try:
                path = changes.destination(self.rt.toolbox.path(str(job_call.arguments.get("path", ""))))
                return not path.is_relative_to(self.cwd.resolve())
            except (OSError, ValueError, RuntimeError):
                return True
        return False

    def hold_repeats(self, msg: AssistantMessage, held: dict[str, str]) -> None:
        """A call that failed in the step before, made again with nothing changed since, would fail again: it is not
        run, and its result says why without quoting it. Small models repeat the call they just watched fail, drawn
        by its text in the context; a note that tells them not to does not help ("Feedback That Backfires", arXiv
        2608.23651). Not while a background job runs (a server coming up can make the same call pass), not after
        another call in the same step that may change things (`pip install`, a fix script: `tools.writes` does not see
        those), and once: a held call has not failed, so the same call made again after it runs."""
        if not self.failed_calls or not self.settings.repeat_block:
            return
        if any(j.status == "running" for j in self.rt.jobs.values()):
            return
        for c in msg.tool_calls:
            if c.id not in held and (why := self.failed_calls.get(signature(c))) is not None:
                held[c.id] = prompts.REPEAT_RESULT.format(why=why)
                self.emit(Decision("repeat", f"{c.name}: {summary(c)[:60]}", "hold", subject=c.id).event())
            elif c.id not in held and c.name not in READ_ONLY:
                return  # it runs first and may change what the repeat depends on: the repeat is then a check
