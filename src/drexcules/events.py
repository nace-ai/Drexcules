"""What the runtime's loop takes off its queue, one at a time. Generations, tools and timers run as tasks of their
own and post these back, so nothing that changes the runtime's state needs a lock."""

from __future__ import annotations

from dataclasses import dataclass

from drexcules.llm.messages import AssistantMessage
from drexcules.tools import Job
from drexcules.workspace.job import IndexJob


@dataclass
class UserSaid:
    text: str


@dataclass
class GenDone:
    id: str
    kind: str
    message: AssistantMessage


@dataclass
class SideDone:
    id: str
    kind: str
    text: str
    message: AssistantMessage
    context: str = ""


@dataclass
class ToolDone:
    job: Job


@dataclass
class WatchDue:
    job: Job
    quiet: bool = False  # the command printed, then went quiet: a server that is up, a prompt that waits


@dataclass
class Stop:
    why: str


@dataclass
class IndexWatch:
    job: IndexJob


@dataclass
class IndexMore:
    job: IndexJob
    why: str
