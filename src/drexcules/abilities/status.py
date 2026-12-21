"""Telling the user where the work stands.

In a classic loop a question asked mid-work waits for the turn to end, and a progress message is a round of the
model's. Here System 1 writes the status itself, from facts: what runs and its latest output, what has changed so
far, the agent's latest note. The same facts, as sentences, are what System 1 reads of the moment before it decides
(`heard`, `background`, `latest_output`).
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from drexcules import prompts
from drexcules.abilities import Ability
from drexcules.llm.messages import AssistantMessage
from drexcules.state import ago
from drexcules.tools import command_of, summary
from drexcules.workspace.index import Index

if TYPE_CHECKING:
    from drexcules.runtime import Runtime


class Status(Ability):
    def __init__(self, rt: Runtime) -> None:
        super().__init__(rt)
        self.last_said: float | None = None  # when the user last heard from the agent

    def heard(self) -> str:
        if not self.settings.user_present:
            return ""
        if self.last_said is None or self.last_said < self.rt.request_at:
            return f"The user has heard nothing from the agent since their latest message ({ago(time.monotonic() - self.rt.request_at)} ago)."
        return f"The user last heard from the agent {ago(time.monotonic() - self.last_said)} ago."

    def background(self) -> str:
        running = [j for j in self.rt.jobs.values() if j.status == "running" and not j.attached]
        text = "".join(
            f"\nBackground job #{j.number} `{summary(j.call)[:200]}` is still running ({ago(j.elapsed)})."
            for j in running
        )
        if job := self.rt.documents.indexing():
            read, listed, _ = Index(job.root).progress()
            text += (
                f"\nThe harness is still indexing the folder's documents in the background ({read} of {listed} read "
                f"whole, {ago(job.elapsed)} so far). System 1 searches them again when the first page of every PDF is "
                "in and when all are read, and shows the agent what it finds: a search that found nothing so far has "
                "not seen the rest."
            )
        return text

    def latest_text(self) -> str:
        if not self.rt.steps:
            return ""
        said = (m.text.strip() for m in reversed(self.rt.thread) if isinstance(m, AssistantMessage))
        return next((t for t in said if t.lower().strip(".!`* ") != "done"), "")  # not the bare word: what it last said

    async def text(self, changed: dict[str, str] | None = None) -> str:
        """System 1's word on the work in flight, from facts only (no System 2 round): what runs, what changed so
        far, the agent's latest note."""
        lines = [
            f"Working on it: step {self.rt.steps}, {ago(time.monotonic() - self.rt.request_at)} since your request."
        ]
        running = [j for j in self.rt.batch if j.status == "running" and j.attached]
        for j in running:
            out = next((x.strip() for x in reversed(j.tail(2000).splitlines()) if x.strip()), "")
            seen = f"latest output: `{out[:160]}`" if out else "no output yet"
            lines.append(f"- Running `{command_of(j)[:120]}` ({ago(j.elapsed)}), {seen}.")
        if not running and self.rt.gen is not None:
            lines.append("- The agent is writing its next step.")
        lines += [
            f"- In the background: `{command_of(j)[:120]}` ({ago(j.elapsed)})."
            for j in self.rt.jobs.values()
            if j.status == "running" and not j.attached
        ]
        if changed is None:
            changed = await self.rt.finish.changed()
        if changed:
            lines.append("- Changed so far: " + ", ".join(f"`{p}` ({v})" for p, v in sorted(changed.items())[:8]) + ".")
        if text := self.latest_text():
            lines.append(f"\nThe agent's latest note: {text[:300]}")
        return "\n".join(lines)

    def show(self, status: str, kind: str, text: str | None = None) -> None:
        """System 1 tells the user where the work stands itself: no System 2 generation, no wait for one."""
        self.counts["status"] = self.counts.get("status", 0) + 1
        self.emit({"type": "agent", "kind": kind, "text": status, "status": True})
        self.timeline.add("say", status, "System 1's status")
        self.last_said = time.monotonic()
        if text:
            self.inbox.append(prompts.STATUS_NOTE.format(text=text, context=self.context()))

    def latest_output(self) -> str:
        # Earlier answers remain in the shared timeline. They are not evidence
        # produced in the current turn and needn't be repeated in NOW.
        if not self.rt.steps:
            return ""
        for m in reversed(self.rt.thread):
            if isinstance(m, AssistantMessage):
                calls = "; ".join(f"{c.name}: {summary(c)[:160]}" for c in m.tool_calls)
                text = m.text.strip()[-2500:] or "(no text)"
                return f"\nThe agent's latest step wrote: {text}" + (f"\nand called: {calls}" if calls else "")
        return ""

    def context(self) -> str:
        running = [j for j in self.rt.batch if j.status == "running"]
        if running:
            return f"while `{summary(running[0].call)[:120]}` was still running"
        return "while you were writing your next step" if self.rt.gen else "between your steps"
