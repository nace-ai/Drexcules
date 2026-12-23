"""Tools run in order, with concurrent reads between changes. A job streams output and can be killed or detached
(left running in the background) by System 1 while it runs. No call has a fixed timeout: System 1 watches it.

System 2 has no tool that searches or reads the project's files: it says what it needs to see (`look`) and System 1
finds and opens it (abilities/look). What is left to System 2 is what needs writing: a change, a command, words."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from drexcules import changes
from drexcules.environment import process_env, scratch_hint
from drexcules.images import image_part, images_in, is_image, on_disk, unescape
from drexcules.llm.base import ToolSpec
from drexcules.llm.messages import ToolCall, ToolResult
from drexcules.secret_files import secret
from drexcules.verification import RUNNER, missing_command, outcome, wrapped_runner
from drexcules.workspace.tools import SQL_ROWS, SqlSession, is_document, read_document, table_folder

HEAD_CHARS = 8_000
TAIL_CHARS = 12_000
HARD_LIMIT_S = 30 * 60  # shortcut: a job nobody kills still ends here; make it a setting if anyone needs longer
READ_LIMIT_S = 120  # a read cannot go to the background, so it must not hold the turn for long: a walk ends well before

SPECS = [
    ToolSpec(
        name="bash",
        description="Run a shell command in the working directory (bash -c); returns stdout and stderr together. "
        "stdin is closed, so never run anything that waits for input. For running, building, testing and permitted "
        "public lookups. Not for searching or reading local files: read-only file commands (grep, cat, ls, find) are held; call "
        "look. A file is changed with edit (write for a new one), not with sed or a script.",
        parameters={
            "type": "object",
            "properties": {"command": {"type": "string", "description": "The command line."}},
            "required": ["command"],
        },
    ),
    ToolSpec(
        name="read",
        description="Read a document: a PDF, Word document, workbook or Parquet file is shown as text, page by "
        "page (a workbook's tabs, a Word document in parts): use pages, or tab for a workbook. An image (png, jpg, "
        "gif, webp) is shown as the image. Use look for code and text files. For matching indexed document "
        "passages use look with `docs: search terms`.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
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
# How System 2 looks: it says what, System 1 finds and opens it (abilities/look). The only tool that shows code or text files.
LOOK = ToolSpec(
    name="look",
    description="Say what you need to see, and it is found and opened for you, as the files are now. `what` takes, "
    "one per line: a path, in the project or anywhere on this machine (a short file is shown whole, a long one as "
    "an outline, a folder as a listing, a PDF, Word file or workbook as its text: add `pages 3-5` or `tab Name` for "
    "more of it, an image such as a screenshot as the image), a place (src/app.py:120 or src/app.py:100-180), names (apply_coupon, or Cart.total in "
    "shop/cart.py), or a few words on what you are looking for (where the retry delay is computed; revenue in "
    "/data/reports), in the project or in a repository the words name. This is how you search and read files: ask "
    "for everything you need in one call. Prefix a line with `refs: identifier` for all uses (including tests), "
    "`text: exact phrase` for a case-sensitive literal, or `files: *cart*.py` for matching project files. "
    "For local Git state use `git:status`, `git:staged`, `git:unstaged`, `git:untracked` or `git:changes`, "
    "optionally followed by one relative path.",
    parameters={
        "type": "object",
        "properties": {"what": {"type": "string", "description": "What to find or open, one request per line."}},
        "required": ["what"],
    },
)
SPECS.append(LOOK)
# For a folder with no documents or tables: no `sql` and no `read`. Fewer tokens in every session's first request.
CODE_SPECS = [SPECS[0], LOOK, *SPECS[2:4]]
# Add workbook fields only to the document tool set. Keep the small text edit for code.
SPECS[3] = SPECS[3].model_copy(deep=True)
SPECS[3].description += (
    " For one existing .xlsx number or inline string, supply tab, old_text and new_text as plain values. "
    "Use the exact row_label and column_label for repeated values. An optional cell (A1 address) must agree. "
    "Only change requested cells. The result is verified automatically."
)
WORKBOOK_FIELDS = ("tab", "cell", "row_label", "column_label")
SPECS[3].parameters["properties"].update({name: {"type": "string"} for name in WORKBOOK_FIELDS})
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
READ_ONLY = frozenset({"read", "sql", "look", "search", "web_search"})

Owner = Literal["search", "check", "web"]  # controller calls, absent from System 2's thread
JobStatus = Literal["running", "done", "killed", "refused"]


def validate_call(call: ToolCall, specs: list[ToolSpec]) -> str | None:
    """Enforce the advertised tool set and its flat argument schema before any effect."""
    spec = next((tool for tool in specs if tool.name == call.name), None)
    if not spec:
        return f"[callosum] {call.name!r} is unavailable. Available tools: {', '.join(t.name for t in specs)}."
    if call.name in ("edit", "write") and any(
        k in call.arguments and k not in spec.parameters["properties"] for k in WORKBOOK_FIELDS
    ):
        return "[callosum] Workbook fields are available only on a document edit. No action taken."
    for name in spec.parameters["required"]:
        if name not in call.arguments:
            return f"[callosum] {call.name} needs {name!r}. No action taken."
    for name, schema in spec.parameters["properties"].items():
        if name not in call.arguments:
            continue
        kind = schema["type"]
        value = call.arguments[name]
        if type(value) is not {"string": str, "integer": int, "boolean": bool}[kind]:
            return f"[callosum] {call.name} needs {name!r} to be a {kind}. No action taken."
        if name in {"path", "command", "code", "query", "what"} and (not value.strip() or "\0" in value):
            return f"[callosum] Invalid or empty {name!r} in {call.name}. No action taken."
    return None


def bounded(text: str) -> str:
    if len(text) <= HEAD_CHARS + TAIL_CHARS:
        return text
    cut = len(text) - HEAD_CHARS - TAIL_CHARS
    return f"{text[:HEAD_CHARS]}\n[... {cut:,} characters cut ...]\n{text[-TAIL_CHARS:]}"


def cpu_seconds(session: int) -> float | None:
    """Processor time a command has used so far: every process of its session (it runs in one of its own), with
    the children it has waited for. From /proc on Linux (a task container may have no `ps`), else from `ps`."""
    if sys.platform.startswith("linux"):
        ticks: int | None = None
        for stat in Path("/proc").glob("[0-9]*/stat"):
            with contextlib.suppress(OSError, ValueError, IndexError):
                fields = stat.read_text().rsplit(")", 1)[1].split()
                if int(fields[3]) == session:  # fields from state on: session is 4th, utime..cstime 12th-15th
                    ticks = (ticks or 0) + sum(int(x) for x in fields[11:15])
        return None if ticks is None else ticks / os.sysconf("SC_CLK_TCK")
    try:
        out = subprocess.run(
            ["ps", "-A", "-o", "pgid=,time="], capture_output=True, text=True, check=True, timeout=2
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    total: float | None = None
    for line in out.splitlines():
        pgid, _, used = line.strip().partition(" ")
        if pgid == str(session):  # its session leader's group: what a child does not leave
            with contextlib.suppress(ValueError):
                days, _, clock = used.strip().rpartition("-")
                seconds = sum(float(x) * 60**i for i, x in enumerate(reversed(clock.split(":"))))
                total = (total or 0.0) + int(days or 0) * 86400 + seconds
    return total


def summary(call: ToolCall) -> str:
    """One line a person (and System 1) reads for a call."""
    a = call.arguments
    if call.name == "bash":
        return str(a.get("command", ""))
    if call.name == "read":
        extra = f" pages {a['pages']}" if a.get("pages") else f" tab {a['tab']}" if a.get("tab") else ""
        return f"{a.get('path', '')}{extra}"
    if call.name == "look":
        return " | ".join(x.strip() for x in str(a.get("what", "")).splitlines() if x.strip())
    if call.name in ("search", "web_search"):
        return " ".join(str(a.get("question", "")).split())[:300]
    if call.name == "sql":
        return str(a.get("query", ""))
    if call.name == "py":
        return str(a.get("code", ""))
    if call.name == "write":
        return f"{a.get('path', '')} ({len(str(a.get('content', '')))} chars)"
    if call.name == "edit":
        tab = f" · {a['tab']}" if a.get("tab") else ""
        cell = f"!{a['cell']}" if a.get("cell") else ""
        return f"{a.get('path', '')}{tab}{cell}"
    return ", ".join(f"{k}={str(v)[:60]}" for k, v in a.items())


# A command that may change files (a cheap test: the receipt still asks git)
WRITES = re.compile(
    r"(?<![0-9&])>(?!&)(?!\s*/dev/null)|sed -i|\btee\b|\b(mv|cp|rm|touch|mkdir|patch)\b"
    r"|git (apply|checkout|stash|restore|reset|commit|mv|rm)|\.write\(|<<"
)


def writes(call: ToolCall) -> bool:
    return call.name in ("write", "edit") or (call.name in ("bash", "py") and bool(WRITES.search(summary(call))))


HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1")
SEPARATOR = re.compile(r"\n|;|&&|\|\|")


def check_part(call: ToolCall) -> str:
    """What a command that changes files runs after its last change (`cat >> test_x.py <<EOF ... EOF` then `pytest`,
    `rm -f bench.sh; pytest`): a check of the change made in the same call. "" when nothing runs after it."""
    if call.name != "bash":
        return ""
    kept: list[str] = []
    end = None
    for line in summary(call).splitlines():
        if end is not None:  # a heredoc's body: what it writes, not what runs
            end = None if line.strip() == end else end
            continue
        kept.append(line)
        if m := HEREDOC.search(line):
            end = m.group(2)
    text, start, after = "\n".join(kept), 0, None
    for sep in [*SEPARATOR.finditer(text), None]:
        stop = sep.start() if sep else len(text)
        if WRITES.search(text[start:stop]):
            after = stop
        start = sep.end() if sep else len(text)
    return "" if after is None else text[after:].strip(" \n;&|")


def signature(call: ToolCall) -> str:
    return f"{call.name} {json.dumps(call.arguments, sort_keys=True)}"


def command_of(job: Job) -> str:
    return summary(job.call)


@dataclass(frozen=True)
class LocalCheck:
    """Only the controller can supply argv and a project-relative working directory."""

    argv: tuple[str, ...]
    directory: str = "."

    def describe(self) -> str:
        command = shlex.join(self.argv)
        return command if self.directory == "." else f"cd {shlex.quote(self.directory)} && {command}"

    def folder(self, root: Path) -> Path:
        base = root.resolve()
        target = base / self.directory
        if not self.argv or not target.is_dir() or target.resolve() != target or not target.is_relative_to(base):
            raise ValueError("The check's project folder is missing, linked or outside this session.")
        return target


@dataclass
class Job:
    call: ToolCall
    number: int
    owner: Owner | None = None
    check: LocalCheck | None = None
    change: changes.Change | None = None
    verified_content: changes.Fingerprint | None = None
    target: Path | None = None
    nearby: list[tuple[str, int, int]] = field(default_factory=list)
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
    def changed(self) -> bool:
        if self.call.name in ("edit", "write"):
            return self.change is not None
        return self.status != "refused" and writes(self.call)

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
        # System 1's look, set by the runtime: what System 2 asked to see -> (found anything, what it is shown)
        self.look: Callable[[str], Awaitable[tuple[bool, str]]] | None = None
        self.search: Callable[[str], Awaitable[str]] | None = None  # System 1's own call; System 2 has no such tool
        self.web_search: Callable[[str], Awaitable[str]] | None = None
        self._sql: dict[Path, SqlSession] = {}

    def start(
        self,
        call: ToolCall,
        after: tuple[Job, ...] | None,
        done: Callable[[Job], None],
        *,
        owner: Owner | None = None,
        check: LocalCheck | None = None,
    ) -> Job:
        self._count += 1
        job = Job(call=call, number=self._count, owner=owner, check=check)

        async def run() -> None:
            if after:
                for dependency in after:
                    await dependency.settled.wait()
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
        p = Path(os.path.expanduser(str(raw)))  # a ~word that is no user's home stays as written
        return p if p.is_absolute() else self.cwd / p

    async def _run(self, job: Job) -> ToolResult:
        if job.call.name not in READ_ONLY:
            return await self._dispatch(job)
        try:
            async with asyncio.timeout(READ_LIMIT_S):
                return await self._dispatch(job)
        except TimeoutError:
            why = f"[stopped after {READ_LIMIT_S}s: this read took too long. Name a file or a folder to narrow it.]"
            return _result(job.call, "error", why, job.started)

    async def _dispatch(self, job: Job) -> ToolResult:
        call, a = job.call, job.call.arguments
        if call.name == "bash":
            return await self._bash(job, str(a.get("command", "")))
        if call.name == "look":
            if self.look is None:
                return _result(call, "error", "look is not available in this session", job.started)
            what = str(a.get("what", ""))
            _, text = await self.look(what)
            shown = await asyncio.to_thread(images_in, self.cwd, what)
            text = "\n\n".join([text, *shown.notes]) if shown.notes else text
            result = _result(call, "ok", bounded(text), job.started)  # finding nothing is an answer, not a failure
            result.images = shown.images
            return result
        if call.name == "search" and self.search is not None:
            return _result(call, "ok", bounded(await self.search(str(a.get("question", "")))), job.started)
        if call.name == "web_search" and self.web_search is not None:
            return _result(call, "ok", bounded(await self.web_search(str(a.get("question", "")))), job.started)
        if call.name == "read":
            path = on_disk(self.path(unescape(str(a.get("path", "")))))
            if is_image(path) and path.is_file():
                image = await asyncio.to_thread(image_part, path, str(a.get("path", "")))
                if isinstance(image, str):
                    return _result(call, "error", image, job.started)
                result = _result(call, "ok", f"{path}: an image, {image.width}x{image.height}, shown", job.started)
                result.images = [image]
                return result
            if is_document(path) and path.is_file():
                ok, text = await asyncio.to_thread(read_document, path, self.cwd, a.get("pages"), a.get("tab"))
                return _result(call, "ok" if ok else "error", bounded(text), job.started)
            why = f"no file at {path}" if not path.is_file() else "read is for documents; call look for code and text"
            return _result(call, "error", why, job.started)
        if call.name == "sql":
            folder = table_folder(self.folder, a.get("folder"))
            session = self._sql.setdefault(folder, SqlSession(folder))
            ok, text = await asyncio.to_thread(session.run, str(a.get("query", "")), int(a.get("limit") or SQL_ROWS))
            return _result(call, "ok" if ok else "error", bounded(text), job.started)
        if call.name in ("write", "edit"):
            path = self.path(a["path"])
            target = changes.destination(path)
            if job.target is not None and target != job.target:
                return _result(
                    call, "error", "The target of this path changed. Check it before trying again.", job.started
                )
            try:
                if (
                    any(k in a for k in WORKBOOK_FIELDS)
                    or path.suffix.lower() == ".xlsx"
                    or target.suffix.lower() == ".xlsx"
                ):
                    if call.name != "edit":
                        raise changes.Conflict(
                            "Use edit for existing workbook cells. A text write cannot create a workbook."
                        )
                    from drexcules.workspace import cells

                    note, job.change, job.verified_content = await cells.edit(self.cwd.resolve(), path, target, a)
                else:
                    note, job.change = changes.apply(self.cwd, path, target, call.name, a)
            except changes.Conflict as error:
                if not secret(str(path)) and not secret(str(target)) and target.is_relative_to(self.cwd.resolve()):
                    rel = target.relative_to(self.cwd.resolve()).as_posix()
                    job.nearby = [(rel, max(1, n - 4), n + 8) for n in error.lines]
                return _result(call, "error", str(error), job.started)
            return _result(call, "ok", note, job.started)
        if call.name == "py":
            # The program is a file, so a traceback names its own lines; it runs under the harness's Python, which
            # has drexcules.pytool, while sh() finds the project's own programs on PATH as bash does.
            with tempfile.NamedTemporaryFile("w", suffix=".py", prefix="step-", delete=False) as f:
                f.write(str(a.get("code", "")))
            runner = f"from drexcules.pytool import *; import runpy; runpy.run_path({f.name!r}, init_globals=globals())"
            try:
                return await self._bash(job, f"{shlex.quote(sys.executable)} -c {shlex.quote(runner)}")
            finally:
                with contextlib.suppress(OSError):
                    os.unlink(f.name)
        return _result(call, "error", f"unknown tool {call.name!r}; the tools are bash, look, write, edit", job.started)

    async def _bash(self, job: Job, command: str) -> ToolResult:
        # Output goes to a pipe of our own, not one asyncio owns: asyncio's wait() would also wait for every process
        # holding its pipe, and a command that leaves a server in the background would then never end.
        # Preserve the test exit status when a generator limits its output with a pipe.
        runner = RUNNER.search(command) is not None
        options = ("-o", "pipefail") if runner and "|" in command else ()
        if job.check is not None:
            if job.owner != "check" or job.check.describe() != command:
                raise ValueError("The command does not match the selected check.")
            args, folder = job.check.argv, job.check.folder(self.cwd)
        else:
            args, folder = ("bash", *options, "-c", command), self.cwd
        read_fd, write_fd = os.pipe()
        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                cwd=folder,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=write_fd,
                stderr=write_fd,
                start_new_session=True,
                env={
                    **process_env(),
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
        if (
            code
            and "/tmp/" in body
            and re.search(r"permission denied|operation not permitted|read-only file system", body, re.I)
            and (hint := scratch_hint())
        ):
            body += f"\n[callosum] {hint}"
        if code == 0 and not job.check and (missing := missing_command(command, body)):
            return _result(
                job.call,
                "error",
                f"{body}\n[exit 0, but `{missing}` was unavailable. Its part of the command did not run.]",
                job.started,
            )
        if code == 0 and (runner or wrapped_runner(command)):
            failed, detail = outcome(body)
            if failed:
                return _result(
                    job.call, "error", f"{body}\n[exit 0, verification incomplete: {detail[:160]}]", job.started
                )
        status: Literal["ok", "error"] = "ok" if code == 0 else "error"
        return _result(job.call, status, f"{body}\n[exit {code}]" if code else body, job.started)
