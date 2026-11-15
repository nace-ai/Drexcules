"""System 2's tools, run as jobs: every call starts at once, streams its output, and can be killed or detached
(left running in the background) by System 1 while it runs. No call has a fixed timeout: System 1 watches it."""

from __future__ import annotations

import asyncio
import contextlib
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from callosum.llm.base import ToolSpec
from callosum.llm.messages import ToolCall, ToolResult
from callosum.workspace.tools import SQL_ROWS, SqlSession, is_document, read_document, table_folder

HEAD_CHARS = 8_000
TAIL_CHARS = 12_000
READ_LINES = 2_000
HARD_LIMIT_S = 30 * 60  # shortcut: a job nobody kills still ends here; make it a setting if anyone needs longer

SPECS = [
    ToolSpec(
        name="bash",
        description="Run a shell command in the working directory (bash -c). Output is stdout and stderr together. "
        "There is no timeout: a command that runs long is watched and may be moved to the background or stopped. "
        "stdin is closed, so never run anything that waits for input. For looking, running and testing: a file is "
        "changed with edit, not with sed or a script.",
        parameters={
            "type": "object",
            "properties": {"command": {"type": "string", "description": "The command line."}},
            "required": ["command"],
        },
    ),
    ToolSpec(
        name="read",
        description="Read a text file, with line numbers; use offset and limit for long files. A PDF, Word "
        "document, workbook or Parquet file is shown as text, page by page (a workbook's tabs, a Word document in "
        "parts): use pages, or tab for a workbook.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "offset": {"type": "integer", "description": "First line, 1-based."},
                "limit": {"type": "integer", "description": f"Lines to read (default {READ_LINES})."},
                "pages": {"type": "string", "description": "A document's pages, e.g. 3 or 3-5 or 1,4."},
                "tab": {"type": "string", "description": "A workbook's tab, by name."},
            },
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="write",
        description="Create or overwrite a file with the given content (parent folders are created).",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
    ),
    ToolSpec(
        name="edit",
        description="Replace exact text in a file. old_text must occur exactly once unless replace_all is true.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
                "replace_all": {"type": "boolean"},
            },
            "required": ["path", "old_text", "new_text"],
        },
    ),
]
SQL = ToolSpec(
    name="sql",
    description="Query the folder's tables with DuckDB SQL: every CSV, TSV and Parquet file and every spreadsheet "
    "tab is a view, named by its path (finance/q1.xlsx tab Sales -> finance__q1__sales); SHOW TABLES lists them, "
    "DESCRIBE <table> shows the columns. Read-only for files: it cannot write or export them.",
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "One or more statements, separated by ;"},
            "folder": {"type": "string", "description": "The folder whose tables to query (default: the task's)."},
            "limit": {"type": "integer", "description": "Rows to show at most (default 50)."},
        },
        "required": ["query"],
    },
)
SPECS.append(SQL)
# For a folder with no documents or tables: no `sql`, and a `read` that says nothing of pages and tabs. Fewer tokens in
# every session's first request.
CODE_SPECS = [
    SPECS[0],
    ToolSpec(
        name="read",
        description="Read a text file, with line numbers; use offset and limit for long files.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "offset": {"type": "integer", "description": "First line, 1-based."},
                "limit": {"type": "integer", "description": f"Lines to read (default {READ_LINES})."},
            },
            "required": ["path"],
        },
    ),
    *SPECS[2:4],
]
# Code mode: one program for a whole piece of work, so a System 2 round is not spent on each command.
PY = ToolSpec(
    name="py",
    description="Run a Python program in the working directory: a whole piece of work in one step, instead of a "
    "step for each command. Besides the standard library it has sh(command) (runs a shell command and returns its "
    "output as a str, with .code the exit status), read(path), write(path, text) and edit(path, old, new) (old must "
    "occur exactly once). Only what the program prints comes back: print what you need to see and nothing else. Use "
    "it to look at several things at once, to make a change and run its check together, to branch on a command's "
    "result, or to loop over files.",
    parameters={
        "type": "object",
        "properties": {"code": {"type": "string", "description": "The program."}},
        "required": ["code"],
    },
)
READ_ONLY = frozenset({"read", "sql"})

JobStatus = Literal["running", "done", "killed", "refused"]


def bounded(text: str) -> str:
    if len(text) <= HEAD_CHARS + TAIL_CHARS:
        return text
    cut = len(text) - HEAD_CHARS - TAIL_CHARS
    return f"{text[:HEAD_CHARS]}\n[... {cut:,} characters cut ...]\n{text[-TAIL_CHARS:]}"


def cpu_seconds(session: int) -> float | None:
    """Processor time a command has used so far: every process of its session (it runs in one of its own), with
    the children it has waited for. From /proc on Linux (a task container may have no `ps`), else from `ps`."""
    if sys.platform.startswith("linux"):
        ticks = 0
        for stat in Path("/proc").glob("[0-9]*/stat"):
            with contextlib.suppress(OSError, ValueError, IndexError):
                fields = stat.read_text().rsplit(")", 1)[1].split()
                if int(fields[3]) == session:  # fields from state on: session is 4th, utime..cstime 12th-15th
                    ticks += sum(int(x) for x in fields[11:15])
        return ticks / os.sysconf("SC_CLK_TCK")
    try:
        out = subprocess.run(["ps", "-A", "-o", "pgid=,time="], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    total = 0.0
    for line in out.splitlines():
        pgid, _, used = line.strip().partition(" ")
        if pgid == str(session):  # its session leader's group: what a child does not leave
            with contextlib.suppress(ValueError):
                total += sum(
                    float(x) * 60**i for i, x in enumerate(reversed(used.strip().replace("-", ":").split(":")))
                )
    return total


def summary(call: ToolCall) -> str:
    """One line a person (and System 1) reads for a call."""
    a = call.arguments
    if call.name == "bash":
        return str(a.get("command", ""))
    if call.name == "read":
        extra = f" from line {a['offset']}" if a.get("offset") else ""
        extra += f" pages {a['pages']}" if a.get("pages") else f" tab {a['tab']}" if a.get("tab") else ""
        return f"{a.get('path', '')}{extra}"
    if call.name == "sql":
        return str(a.get("query", ""))
    if call.name == "py":
        return str(a.get("code", ""))
    if call.name == "write":
        return f"{a.get('path', '')} ({len(str(a.get('content', '')))} chars)"
    if call.name == "edit":
        return f"{a.get('path', '')}"
    return ", ".join(f"{k}={str(v)[:60]}" for k, v in a.items())


@dataclass
class Job:
    call: ToolCall
    number: int
    started: float = field(default_factory=time.monotonic)
    status: JobStatus = "running"
    attached: bool = True
    output: str = ""
    result: ToolResult | None = None
    task: asyncio.Task | None = None
    proc: asyncio.subprocess.Process | None = None
    settled: asyncio.Event = field(default_factory=asyncio.Event)
    next_watch_s: float = 8.0
    ended: float | None = None
    last_output: float | None = None
    quiet_checked: bool = False
    cpu_mark: tuple[float, float] | None = None  # (elapsed, processor seconds) at the latest watch

    @property
    def elapsed(self) -> float:
        return (self.ended or time.monotonic()) - self.started

    def tail(self, chars: int = 1_500) -> str:
        return self.output[-chars:]

    def finish(self, status: JobStatus, result: ToolResult) -> None:
        self.status, self.result, self.ended = status, result, time.monotonic()
        self.settled.set()

    async def kill(self, why: str) -> None:
        """Stop the job now; its result is what it printed so far and why it was stopped."""
        if self.status != "running":
            return
        if self.proc is not None and self.proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(self.proc.pid, signal.SIGTERM)
            try:
                await asyncio.wait_for(self.proc.wait(), 2.0)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(self.proc.pid, signal.SIGKILL)
        if self.task is not None:
            self.task.cancel()
        text = f"[stopped after {self.elapsed:.1f}s: {why}]\n{bounded(self.output)}".rstrip()
        self.finish("killed", _result(self.call, "error", text, self.started))


def _result(call: ToolCall, status: Literal["ok", "error", "refused"], content: str, started: float) -> ToolResult:
    return ToolResult(
        call_id=call.id,
        tool_name=call.name,
        status=status,
        content=content,
        duration_ms=int((time.monotonic() - started) * 1000),
    )


class Toolbox:
    """Runs calls in `cwd`. Calls that change things (bash, write, edit) of one batch run one after another, in
    order; a detached job no longer holds the next one back. Reads run at once."""

    def __init__(self, cwd: Path, on_output: Callable[[Job, str], None] | None = None) -> None:
        self.cwd = cwd
        self.on_output = on_output
        self._count = 0
        self.folder = cwd  # the folder the task is about: where `sql` finds its tables
        self._sql: dict[Path, SqlSession] = {}

    def start(self, call: ToolCall, after: Job | None, done: Callable[[Job], None]) -> Job:
        self._count += 1
        job = Job(call=call, number=self._count)

        async def run() -> None:
            if after is not None:
                await after.settled.wait()
                job.started = time.monotonic()
            try:
                result = await self._run(job)
            except asyncio.CancelledError:
                return
            except Exception as e:  # a tool's own failure is a result the model reads
                result = _result(call, "error", f"{type(e).__name__}: {e}", job.started)
            if job.status == "running":
                job.finish("done", result)
                done(job)

        job.task = asyncio.get_running_loop().create_task(run())
        return job

    def path(self, raw: object) -> Path:
        p = Path(str(raw)).expanduser()
        return p if p.is_absolute() else self.cwd / p

    async def _run(self, job: Job) -> ToolResult:
        call, a = job.call, job.call.arguments
        if call.name == "bash":
            return await self._bash(job, str(a.get("command", "")))
        if call.name == "read":
            path = self.path(a.get("path", ""))
            if is_document(path) and path.is_file():
                ok, text = await asyncio.to_thread(read_document, path, self.cwd, a.get("pages"), a.get("tab"))
                return _result(call, "ok" if ok else "error", bounded(text), job.started)
            return self._read(job, path, a.get("offset"), a.get("limit"))
        if call.name == "sql":
            folder = table_folder(self.folder, a.get("folder"))
            session = self._sql.setdefault(folder, SqlSession(folder))
            ok, text = await asyncio.to_thread(session.run, str(a.get("query", "")), int(a.get("limit") or SQL_ROWS))
            return _result(call, "ok" if ok else "error", bounded(text), job.started)
        if call.name == "write":
            path = self.path(a.get("path", ""))
            path.parent.mkdir(parents=True, exist_ok=True)
            content = str(a.get("content", ""))
            existed = path.exists()
            path.write_text(content)
            verb = "overwrote" if existed else "created"
            return _result(call, "ok", f"{verb} {path} ({content.count(chr(10)) + 1} lines)", job.started)
        if call.name == "edit":
            return self._edit(job, self.path(a.get("path", "")), a)
        if call.name == "py":
            # The program is a file, so a traceback names its own lines; it runs under the harness's Python, which
            # has callosum.pytool, while sh() finds the project's own programs on PATH as bash does.
            with tempfile.NamedTemporaryFile("w", suffix=".py", prefix="step-", delete=False) as f:
                f.write(str(a.get("code", "")))
            runner = f"from callosum.pytool import *; import runpy; runpy.run_path({f.name!r}, init_globals=globals())"
            try:
                return await self._bash(job, f"{shlex.quote(sys.executable)} -c {shlex.quote(runner)}")
            finally:
                with contextlib.suppress(OSError):
                    os.unlink(f.name)
        return _result(
            call, "error", f"unknown tool {call.name!r}; the tools are bash, read, write, edit, sql", job.started
        )

    async def _bash(self, job: Job, command: str) -> ToolResult:
        # Output goes to a pipe of our own, not one asyncio owns: asyncio's wait() would also wait for every process
        # holding its pipe, and a command that leaves a server in the background would then never end.
        read_fd, write_fd = os.pipe()
        try:
            proc = await asyncio.create_subprocess_exec(
                "bash",
                "-c",
                command,
                cwd=self.cwd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=write_fd,
                stderr=write_fd,
                start_new_session=True,
                env={
                    **os.environ,
                    "PYTHONUNBUFFERED": "1",
                    "TERM": "dumb",
                    "PAGER": "cat",
                    "GIT_PAGER": "cat",
                    "GIT_EDITOR": "true",
                },
            )
        except BaseException:
            os.close(read_fd)
            raise
        finally:
            os.close(write_fd)
        job.proc = proc
        stream = asyncio.StreamReader()
        transport, _ = await asyncio.get_running_loop().connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(stream), os.fdopen(read_fd, "rb", 0)
        )

        async def pump() -> None:
            while chunk := await stream.read(4096):
                text = chunk.decode(errors="replace")
                job.output += text
                job.last_output = time.monotonic()
                if len(job.output) > 4 * (HEAD_CHARS + TAIL_CHARS):  # keep memory bounded on chatty commands
                    job.output = job.output[:HEAD_CHARS] + job.output[-(HEAD_CHARS + TAIL_CHARS) :]
                if self.on_output:
                    self.on_output(job, text)

        reading = asyncio.create_task(pump())
        try:
            await asyncio.wait_for(proc.wait(), HARD_LIMIT_S)
            # a process it left in the background (`server &`) may hold the pipe open: read what is there, not to EOF
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(asyncio.shield(reading), 0.5)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            return _result(
                job.call, "error", f"[killed at the {HARD_LIMIT_S}s hard limit]\n{bounded(job.output)}", job.started
            )
        finally:
            reading.cancel()
            transport.close()
        code = proc.returncode
        body = bounded(job.output).rstrip() or "(no output)"
        status: Literal["ok", "error"] = "ok" if code == 0 else "error"
        return _result(job.call, status, f"{body}\n[exit {code}]" if code else body, job.started)

    def _read(self, job: Job, path: Path, offset: object, limit: object) -> ToolResult:
        if not path.is_file():
            return _result(job.call, "error", f"no file at {path}", job.started)
        lines = path.read_text(errors="replace").splitlines()
        start = max(int(offset or 1), 1)
        count = max(int(limit or READ_LINES), 1)
        chunk = lines[start - 1 : start - 1 + count]
        body = "\n".join(f"{n:>6}\t{line[:2000]}" for n, line in enumerate(chunk, start))
        more = len(lines) - (start - 1 + len(chunk))
        if more > 0:
            body += f"\n[{more} more lines; read on with offset={start + len(chunk)}]"
        return _result(job.call, "ok", bounded(body) or "(empty file)", job.started)

    def _edit(self, job: Job, path: Path, a: dict) -> ToolResult:
        if not path.is_file():
            return _result(job.call, "error", f"no file at {path}", job.started)
        text = path.read_text()
        old, new = str(a.get("old_text", "")), str(a.get("new_text", ""))
        count = text.count(old) if old else 0
        if count == 0:
            return _result(
                job.call, "error", "old_text was not found; read the file and copy the text exactly", job.started
            )
        if count > 1 and not a.get("replace_all"):
            return _result(
                job.call,
                "error",
                f"old_text occurs {count} times; add context to make it unique or set replace_all",
                job.started,
            )
        path.write_text(text.replace(old, new) if a.get("replace_all") else text.replace(old, new, 1))
        return _result(job.call, "ok", f"edited {path} ({count} replacement{'s' if count > 1 else ''})", job.started)
