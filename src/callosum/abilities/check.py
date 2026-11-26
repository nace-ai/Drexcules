"""Running the check again after a change.

In a classic loop the model writes the same test command a second time, a round for a line it already wrote. Here
System 1 may run the command that ran before the change again itself: a pass can end the work with the receipt, and
a failure reaches System 2 as a note, with the cue for the next change. The call is System 1's own, so it is not in
System 2's thread.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from callosum import prompts
from callosum.abilities import Ability
from callosum.ids import new_id
from callosum.llm.messages import AssistantMessage, ToolCall
from callosum.state import ago
from callosum.tools import Job, check_part, command_of, writes

if TYPE_CHECKING:
    from callosum.runtime import Runtime


class Check(Ability):
    def __init__(self, rt: Runtime) -> None:
        super().__init__(rt)
        self.last_ok = False  # the latest batch's calls all succeeded
        self.unchecked = False  # the latest change has had no command run after it
        self.own: set[str] = set()  # the calls System 1 made itself: their results reach System 2 as notes
        self.rechecked = False  # System 1 has run a check of its own since System 2's latest change
        self.failed = False  # System 1's latest check of its own failed, and System 2 has not been asked since

    def new_request(self) -> None:
        self.unchecked = self.rechecked = self.failed = False

    def due(self) -> Job | None:
        """The check System 1 could run again itself: the latest command of this request, when a change has been made
        since and no command has run after it. Not one that took long: System 2 may know a narrower one."""
        if not (self.unchecked and self.last_ok and not self.rechecked):
            return None
        ran = [
            j
            for j in self.rt.jobs.values()
            if j.call.name == "bash"
            and j.started >= self.rt.request_at
            and j.attached
            and j.status == "done"
            and j.result is not None
            and not writes(j.call)
            and j.call.id not in self.rt.look.ran  # a read of a file is no check of a change
        ]
        latest = max(ran, key=lambda j: j.number, default=None)
        return latest if latest is not None and latest.elapsed <= self.settings.recheck_max_s else None

    def says(self, check: Job | None) -> str:
        """What System 1 reads of the change's check before it decides: the one it could run again, or none run."""
        if check is not None and check.result is not None:
            how = "it passed" if check.result.status == "ok" else "it failed"
            return (
                f"\nBefore its latest change the agent ran `{command_of(check)[:300]}` ({how}, in "
                f"{ago(check.elapsed)}). No command has run since the change: System 1 can run that one again (check)."
            )
        return "\nNo command has run since the agent's latest change." if self.unchecked else ""

    async def run(self, job: Job) -> None:
        """System 1's own step: the check that ran before the change runs again, unchanged. It runs as System 2's
        calls do (guarded, watched, stopped when it hangs), but it is not in System 2's thread: its result reaches
        System 2 as a note, if System 2 is asked for anything again."""
        call = ToolCall(id=new_id(), name="bash", arguments=dict(job.call.arguments))
        self.own.add(call.id)
        self.rechecked = True
        self.counts["check"] = self.counts.get("check", 0) + 1
        await self.rt.start_batch(AssistantMessage(tool_calls=[call]))

    def note(self, job: Job) -> str:
        """What System 2 is told of a check System 1 ran itself."""
        r, command = job.result, command_of(job)[:300]
        if not job.attached or r is None:
            return f"[callosum] The harness is running `{command}` again, in the background as job #{job.number}."
        how = {"ok": "it passed", "error": "it failed", "refused": "it was held"}[r.status]
        if job.status == "killed":
            how = "it was stopped"
        return prompts.CHECKED_NOTE.format(command=command, how=how, elapsed=ago(job.elapsed), content=r.content)

    def settled(self, batch: list[Job]) -> None:
        """A step's calls have ended: did they all pass, did a check of System 1's own fail, is the change checked."""
        self.last_ok = all(j.result is not None and j.result.status == "ok" for j in batch if j.attached)
        self.failed = any(j.call.id in self.own and j.attached and not self.last_ok for j in batch)
        self.note_unchecked()

    def note_unchecked(self) -> None:
        """A change no command has run after is not checked: headless, System 1 is not offered the end of the work
        until one has, and it runs the check itself or has System 2 write it (the run cue then says so). (Sonnet, 15
        Nov 2026: after a change alone, System 2 wrote its answer in 0.5 steps a run, System 1 sent it back to check,
        and the answer was written for nothing.)"""
        if self.settings.checks == "off":
            return
        changes = [i for i, j in enumerate(self.rt.batch) if writes(j.call)]
        ran = [
            i
            for i, j in enumerate(self.rt.batch)
            if j.call.name in ("bash", "py")
            and (not writes(j.call) or check_part(j.call))  # a command that runs the tests after its own change too
            and j.call.id not in self.rt.look.ran  # `cat` of the file it changed checks nothing
            and j.result is not None
            and j.result.status == "ok"
        ]
        if changes and not any(i >= changes[-1] for i in ran):
            self.unchecked = True
        elif ran:
            self.unchecked = False
