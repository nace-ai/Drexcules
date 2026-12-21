"""Taking what the user writes while the work runs.

In a classic loop there are turns: a message written mid-work is read when the turn ends. Here work and conversation
are separate channels, and System 1 decides what a message means for the work in flight: stop the step and take it
in now (steer), take it in at the next step (fold), answer on the side while the work goes on (reply), or end the
work (stop). A reply is System 1's status when that answers the message, else a generation of System 2's on a fork
of the thread, which the thread itself never sees.
"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from drexcules import prompts
from drexcules.abilities import Ability
from drexcules.decisions import ASKS, FLOOR, STATUS, Decision
from drexcules.events import SideDone
from drexcules.ids import new_id
from drexcules.llm.messages import Message, ToolResult, ToolResultMessage, UserMessage
from drexcules.state import ago
from drexcules.system1.protocol import NoulAnswer, NoulQuestion, Question
from drexcules.tools import summary

if TYPE_CHECKING:
    from drexcules.runtime import Runtime


class Floor(Ability):
    def __init__(self, rt: Runtime) -> None:
        super().__init__(rt)
        self.sides: dict[str, asyncio.Task] = {}  # replies being written on the side
        self.statused: list[float] = []  # when System 1's status answered the user since the agent last did

    async def take(self, text: str) -> None:
        """The user wrote while a step was being written or a command ran: System 1 says how it is taken."""
        rt = self.rt
        doing = "was writing its next step"
        running = [j for j in rt.batch if j.status == "running" and j.attached]
        if running:
            doing = "was running " + ", ".join(f"`{summary(j.call)[:120]}` ({ago(j.elapsed)})" for j in running)
        now = f'While the agent {doing}, the user wrote: "{text}"\n{rt.status.heard()}{self.asked_again()}'
        status = await rt.status.text()
        extra: dict[str, Question] = {"status": NoulQuestion(instructions=STATUS.format(status=status))}
        decision = await rt.decide("floor", list(FLOOR), "fold", now, moment=f'user: "{text[:60]}"', extra=extra)
        self.timeline.add("user", text, f"written while the agent worked; taken as {decision.action}")
        match decision.action:
            case "fold":
                self.inbox.append(prompts.FOLD_NOTE.format(text=text))
                rt.refocus(text)
            case "reply":
                enough = decision.extra.get("status")
                if isinstance(enough, float) and enough >= self.settings.threshold:
                    rt.status.show(status, "reply", text)  # "how is it going?": System 1 knows, System 2 need not stop
                    rt.nothing_new = True  # the user has just heard where the work stands: no speak to say it again
                    self.statused.append(time.monotonic())
                else:
                    self.reply("reply", text)
            case "steer":
                self.inbox.append(prompts.STEER_NOTE.format(text=text))
                await rt.halt("the user changed course")
                rt.refocus(text, steer=True)
                rt.phase = "working"
                await rt.step("the user interrupted the work with a new message")
            case "stop":
                self.inbox.append(prompts.STOP_NOTE.format(text=text))
                await rt.halt("the user stopped the work", everything=True)
                rt.finish_work(stopped=True)

    def asked_again(self) -> str:
        """Writing again after System 1's status is a sign it was not enough: System 1 is told, and judges."""
        said = [t for t in self.statused if t >= self.rt.request_at]
        if not said:
            return ""
        return (
            f"\nSystem 1's status, not the agent's own words, has answered {len(said)} earlier message(s) of the "
            f"user's since the agent last answered them itself (the latest {ago(time.monotonic() - said[-1])} ago); "
            "now they have written again."
        )

    async def asks(self) -> bool:
        """System 1's word on the agent's reply to an ask: does it ask the user anything?"""
        asked = await self.s1.ask(
            self.timeline.render("The agent was to ask the user a question."), {"asks": NoulQuestion(instructions=ASKS)}
        )
        answer = asked.answers.get("asks")
        p = answer.noul if isinstance(answer, NoulAnswer) else 1.0  # System 1 down: the agent's question stands
        self.emit(
            Decision(
                "asks",
                f"step {self.rt.steps}: the agent's question",
                "ask" if p >= self.settings.threshold else "go on",
                probabilities={"asks": p, "none": 1 - p},
                latency_ms=asked.latency_ms,
                error=asked.error,
                fallback=answer is None,
            ).event()
        )
        return p >= self.settings.threshold

    def fork(self) -> list[Message]:
        messages = list(self.rt.thread)
        for job in self.rt.batch:
            if job.owner:
                continue  # not a call of System 2's: no result of it belongs in its thread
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

    def reply(self, kind: str, text: str) -> None:
        self.statused.clear()  # the agent itself answers
        cue = prompts.REPLY_CUE.format(text=text)
        messages = [*self.fork(), UserMessage(content="\n\n".join([*self.inbox, cue]))]  # an answer: its own turn
        side_id = new_id()
        self.counts[kind] = self.counts.get(kind, 0) + 1
        context = self.rt.status.context()
        self.sides[side_id] = self.rt.spawn(self.rt.generate(side_id, kind, messages, "none", SideDone, text, context))
        self.emit({"type": "s2_start", "id": side_id, "kind": kind, "cue": messages[-1].content})

    def cancel(self) -> None:
        """The work is stopped: so are the replies being written beside it."""
        for side_id, task in list(self.sides.items()):
            task.cancel()
            self.emit({"type": "s2_cancelled", "id": side_id})
        self.sides.clear()

    def side_done(self, event: SideDone) -> None:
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
        self.rt.status.last_said, self.rt.nothing_new = time.monotonic(), True
        self.inbox.append(prompts.REPLIED_NOTE.format(text=event.text, reply=msg.text.strip(), context=event.context))
