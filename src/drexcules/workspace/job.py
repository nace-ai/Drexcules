"""Which folder a request is about, and the index build as a background process System 1's watch looks after."""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import signal
import sys
import time
from collections import deque
from pathlib import Path

from drexcules.environment import process_env

_QUOTED = re.compile(r"""["'`]([^"'`\n]{1,300})["'`]""")
# a path with a slash in it, `~/...`, or one name with its slash after it (`intern/`)
_PATHLIKE = re.compile(
    r"(?<![\w@])(?:~|\.{1,2})?/?[\w.\-~]+(?:/[\w.\-]+)+/?|~/?[\w.\-]*|(?<![\w@/.\-])[\w.\-]+/(?![\w.\-/])"
)


def too_broad(folder: Path) -> bool:
    """The whole computer, a home folder or what holds homes: never indexed as a whole."""
    folder = folder.resolve()
    home = Path.home().resolve()
    return folder == home or home.is_relative_to(folder) or folder in {Path("/Volumes"), Path("/System")}


def folder_for(text: str, cwd: Path) -> Path | None:
    """The folder a request is about: one it names that exists (outside the working directory, or when that is too
    broad), else the working directory; None when that is too broad too."""
    cwd = cwd.resolve()
    for p in named_folders(text, cwd):
        if not p.is_relative_to(cwd) or too_broad(cwd):
            return p
    return None if too_broad(cwd) else cwd


def named_folders(text: str, cwd: Path) -> list[Path]:
    """The folders a request names that exist and are not too broad, in order, resolved."""
    cwd = cwd.resolve()
    named: list[Path] = []
    for raw in [m[1] for m in _QUOTED.finditer(text)] + [m[0] for m in _PATHLIKE.finditer(text)]:
        # os.path's: a `~word` that is no user's home (Markdown's ~~struck~~) stays as written; Path's raises
        with contextlib.suppress(OSError, RuntimeError, ValueError):
            p = Path(os.path.expanduser(raw.strip().rstrip(".,;:!?)")))
            if not p.is_absolute():
                # `Users/work/reports`: an absolute path with its first slash left off, when nothing here has that name
                p = Path("/") / p if len(p.parts) > 1 and not (cwd / p).exists() else cwd / p
            if p.is_dir() and not too_broad(p):
                named.append(p.resolve())
    return named


class IndexJob:
    """`python -m drexcules.workspace <folder>` in its own process group: its output kept, killable."""

    def __init__(self, root: Path, first: list[str]) -> None:
        self.root, self.first = root, first
        self.started = time.monotonic()
        self.ended: float | None = None
        self.lines: deque[str] = deque(maxlen=12)
        self.last_output: float | None = None
        self.proc: asyncio.subprocess.Process | None = None
        self.task: asyncio.Task | None = None
        self.killed = ""
        self.next_watch_s = 5.0
        self.glimpsed = False  # a big folder's first pass (the first page of every PDF) is in
        self.reads = False  # it found documents to read: the index was not already up to date

    @property
    def running(self) -> bool:
        return self.ended is None

    @property
    def elapsed(self) -> float:
        return (self.ended or time.monotonic()) - self.started

    def argv(self) -> list[str]:
        return [sys.executable, "-m", "drexcules.workspace", str(self.root), "--first", *self.first]

    async def start(self, on_line, on_end) -> None:
        self.proc = await asyncio.create_subprocess_exec(
            *self.argv(),
            env=process_env(),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
        )

        async def pump() -> None:
            assert self.proc is not None and self.proc.stdout is not None
            while line := await self.proc.stdout.readline():
                text = line.decode(errors="replace").rstrip()
                self.lines.append(text)
                self.last_output = time.monotonic()
                on_line(text)
            await self.proc.wait()
            self.ended = time.monotonic()
            on_end(self)

        self.task = asyncio.get_running_loop().create_task(pump())

    async def kill(self, why: str) -> None:
        if not self.running or self.proc is None:
            return
        self.killed = why
        # macOS answers EPERM, not ESRCH, for a group whose process has exited and is not yet reaped
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self.proc.pid, signal.SIGTERM)
        try:
            await asyncio.wait_for(self.proc.wait(), 2.0)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(self.proc.pid, signal.SIGKILL)
