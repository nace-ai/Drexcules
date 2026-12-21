"""What System 1 took over from the classic agent loop, one module each.

In a classic loop the model that writes the code also does all of this, a round at a time, or the harness does it
by a fixed rule (a timeout, a permission prompt). Here each is System 1's, and each has its own module. The loop
(`runtime.py`) decides which comes next and holds what they share: the thread, the jobs, the timeline.

    look       finding and opening code: for a new request, on System 2's `look`, where a failure points
    related    following calls and opening related definitions, uses and tests
    documents  the same for a folder of documents: the index and System 1's searches of it
    check      running the check again after a change
    finish     ending the work: the receipt, and what holds an ending back
    status     telling the user where the work stands
    floor      taking what the user writes while the work runs
    watch      a command that runs long: wait, move it to the background, stop it
    guard      whether a call may run
    forget     what leaves the thread when it grows long
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from drexcules.runtime import Runtime
    from drexcules.settings import Settings
    from drexcules.state import Timeline
    from drexcules.system1.client import System1


class Ability:
    """One thing System 1 took over. It serves one runtime: it keeps the state that is its own, and reads what the
    runtime shares through `rt`."""

    def __init__(self, rt: Runtime) -> None:
        self.rt = rt

    def new_request(self) -> None:
        """A new request has begun: what was kept about the last one is dropped."""

    # What every ability uses of the runtime, under the runtime's own names.
    @property
    def settings(self) -> Settings:
        return self.rt.settings

    @property
    def s1(self) -> System1:
        return self.rt.s1

    @property
    def cwd(self) -> Path:
        return self.rt.cwd

    @property
    def timeline(self) -> Timeline:
        return self.rt.timeline

    @property
    def inbox(self) -> list[str]:
        return self.rt.inbox

    @property
    def counts(self) -> dict[str, int]:
        return self.rt.counts

    def emit(self, event: dict) -> None:
        self.rt.emit(event)
