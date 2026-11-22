"""A command that runs long.

In a classic loop a running command holds everything until it ends or a fixed timeout kills it. Here System 1 looks
at it after 5 s, 15 s, 35 s, ... (and once early, when it printed and then went quiet: a server that is up) with its
latest output and its processor time, and decides: wait, move it to the background, stop it, or tell the user what
is taking so long.
"""

from __future__ import annotations

import asyncio
import time

from callosum.abilities import Ability
from callosum.decisions import WATCH
from callosum.events import WatchDue
from callosum.state import ago
from callosum.tools import Job, cpu_seconds, summary

QUIET_S = 1.5  # a command that printed and then went this long without output gets an early watch


class Watch(Ability):
    def printed(self, job: Job) -> None:
        """A command has printed. If nothing follows for QUIET_S, System 1 looks at it once before its first timer."""
        if job.quiet_checked or job.elapsed >= self.settings.first_watch_s - QUIET_S:
            return
        at = job.last_output

        def check() -> None:
            if job.last_output == at and not job.quiet_checked:
                job.quiet_checked = True
                self.rt.queue.put_nowait(WatchDue(job, quiet=True))

        asyncio.get_running_loop().call_later(QUIET_S, check)

    def after(self, job: Job, delay: float) -> None:
        job.next_watch_s = delay
        asyncio.get_running_loop().call_later(delay, lambda: self.rt.queue.put_nowait(WatchDue(job)))

    async def due(self, job: Job, quiet: bool = False) -> None:
        if job.status != "running" or not job.attached or job not in self.rt.batch:
            return
        if quiet and job.proc is None:
            return
        if job.proc is None:  # still queued behind an earlier call of its batch
            self.after(job, job.next_watch_s)
            return
        tail = job.tail(1200).strip()
        if job.last_output is None:
            seen = "It has printed nothing so far."
        else:
            seen = f"Its latest output, the last of it {ago(time.monotonic() - job.last_output)} ago:\n{tail}"
        blind = "| tail" in summary(job.call) or "| head" in summary(job.call)
        if blind:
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
            f"agent is waiting for it. {seen}\n{self.rt.status.heard()}"
        )
        # A reply on the side is on its way to the user: an update beside it says twice that the work goes on (21 Nov
        # 2026, live: "side question..." got a reply and an update 1 s apart)
        heard = bool(self.rt.floor.sides) or (
            self.rt.status.last_said is not None and time.monotonic() - self.rt.status.last_said <= 30
        )
        allowed = list(WATCH) if self.settings.user_present and not heard else ["wait", "background", "kill"]
        d = await self.rt.decide(
            "watch", allowed, "wait", now, moment=f"#{job.number} running {ago(job.elapsed)}", subject=job.call.id
        )
        if job.status != "running":
            return
        action = d.action
        if action == "kill" and (busy or blind) and job.elapsed < self.settings.busy_kill_after_s:
            # Stopping a command is final, and System 1 stopped computing ones at a coin flip: one that computes is
            # stopped in its first two minutes only on a clear call. So is one whose output tail or head holds back:
            # its silence says nothing (15-21 Nov 2026: 136 of System 1's 137 stops, test suites among them at 5 s)
            action = "kill" if d.probabilities.get("kill", 0.0) >= self.settings.busy_kill_p else "wait"
        match action:
            case "wait" | "update":
                if d.action == "update":  # what is taking so long: System 1 sees that itself
                    self.rt.status.show(await self.rt.status.text(), "update")
                if not quiet:  # the regular timer is still pending after a quiet check
                    self.after(job, min(job.next_watch_s * 2, self.settings.max_watch_s))
            case "background":
                job.attached = False
                job.settled.set()
                self.timeline.add("note", f"System 1 moved command #{job.number} to the background")
                self.emit({"type": "tool_detached", "id": job.call.id, "number": job.number})
                await self.rt.flush(step=True)
            case "kill":
                why = "System 1 stopped it: it looked stuck or wrong"
                if blind:  # else System 2 runs it the same way again, and it is stopped again (21 Nov 2026, live)
                    why += "; its output went through tail or head, so none showed while it ran: run it so it prints as it goes"
                await job.kill(why)
                self.rt.tool_done_event(job)
                await self.rt.flush(step=True)
