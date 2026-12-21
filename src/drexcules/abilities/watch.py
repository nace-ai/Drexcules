"""A command that runs long.

In a classic loop a running command holds everything until it ends or a fixed timeout kills it. Here System 1 looks
at it after 5 s, 15 s, 35 s, ... (and once early, when it printed and then went quiet: a server that is up) with its
latest output and its processor time, and decides: wait, move it to the background, stop it, or tell the user what
is taking so long.
"""

from __future__ import annotations

import asyncio
import re
import time

from drexcules.abilities import Ability
from drexcules.decisions import WATCH, Decision
from drexcules.events import WatchDue
from drexcules.state import ago
from drexcules.tools import Job, cpu_seconds, summary

QUIET_S = 1.5  # a command that printed and then went this long without output gets an early watch

ACTIVE_SHARE = 0.1  # fraction of a CPU. Scheduled work can be limited by other jobs.
FILTERED = re.compile(r"(?<!\|)\|[ \t]*(?:[\w./-]*/)?(?:head|tail)(?=\s|$)")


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
        blind = bool(FILTERED.search(summary(job.call)))
        if blind:
            seen += "\n(A head or tail filter may hide output while the command runs.)"
        # Silence alone does not tell a hang from a long computation: processor time does (Terminal-Bench, 14 Nov
        # 2026: System 1 stopped silent searches after 6-54 s, at kill 0.50-0.64; a real hang waits, using none).
        busy = False
        if (cpu := await asyncio.to_thread(cpu_seconds, job.proc.pid)) is not None:
            elapsed, (then, used) = job.elapsed, job.cpu_mark or (0.0, 0.0)
            job.cpu_mark = (elapsed, cpu)
            if cpu < used:
                # Some platforms stop counting a child process after it exits.
                seen += "\nCPU: earlier workers no longer appear in the sample."
                busy = True
            else:
                share = (cpu - used) / max(elapsed - then, 0.1)
                busy = share >= ACTIVE_SHARE
                how = "busy computing" if share >= 0.5 else "partly busy" if busy else "idle: waiting, not computing"
                seen += f"\nCPU: it has used {cpu:.1f} s of processor time in its {ago(elapsed)}"
                seen += f", {cpu - used:.1f} s in the last {ago(elapsed - then)} ({how})." if then else f" ({how})."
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
        if (
            action == "kill"
            and (busy or blind)
            and job.elapsed < self.settings.busy_kill_after_s
            and d.probabilities.get("kill", 0.0) < self.settings.busy_kill_p
        ):
            action = "wait"
            reason = "filtered output" if blind else "CPU activity"
            self.emit(
                Decision(
                    "watch_guard",
                    d.moment,
                    action,
                    subject=job.call.id,
                    extra={"path": f"wait · {reason}", "threshold": self.settings.busy_kill_p},
                ).event()
            )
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
