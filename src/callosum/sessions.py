"""Sessions to resume (`callosum --resume`, `--continue`).

A session's journal is `~/.callosum/sessions/<id>.jsonl`, its events. What a runtime needs to go on is kept beside
it in `<id>.state.json`, written whenever the session waits for the user (a request ended, or the agent asked
something) and when it closes: System 2's thread, System 1's timeline, and what the next request starts from. A
resumed session appends to the same journal and keeps its state file up to date.

A session journaled before state files existed is resumed from the thread its journal ends with (written when it
closed); System 1's timeline is rebuilt from the conversation. One that never closed cleanly cannot be resumed.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import TypeAdapter

from callosum import names
from callosum.llm.messages import Message

if TYPE_CHECKING:
    from callosum.runtime import Runtime

VERSION = 1
RECENT = 3_000  # journals, newest first, that the session list reads (evals write hundreds a day)
_messages = TypeAdapter(list[Message])
_CWD = re.compile(r"Working directory: (.*?)\. OS:")


def folder() -> Path:
    return Path(os.environ.get("CALLOSUM_HOME") or names.HOME).expanduser() / "sessions"


def state_path(journal: Path) -> Path:
    return journal.with_suffix(".state.json")


@dataclass
class Saved:
    """A session that can be resumed, as the list shows it."""

    journal: Path
    cwd: Path
    first: str = ""  # its first request
    requests: int = 0
    updated: float = 0.0

    @property
    def id(self) -> str:
        return self.journal.stem


@dataclass
class State:
    """What a resumed runtime starts from."""

    cwd: Path
    thread: list[Message]
    timeline: list[dict] = field(default_factory=list)  # entries, their `t` in seconds since the session began
    elapsed: float = 0.0  # how long the session had run
    conversation: list[dict] = field(default_factory=list)  # the user's and the agent's messages, for the screen
    phase: str = "idle"  # "asking": the agent's question waits for the user's answer
    request: str = ""
    documents: bool | None = None  # the session's tools had `sql` and `read`; None: not chosen yet
    s2: str | None = None
    s1: str | None = None


def save(rt: Runtime, path: Path) -> None:
    """The runtime's state, written whole to a file beside its journal (atomically: a crash leaves the last one)."""
    start = rt.timeline.start
    state = {
        "version": VERSION,
        "cwd": str(rt.cwd),
        "s2": rt.s2.ref,
        "s1": rt.s1.name,
        "phase": "asking" if rt.phase == "asking" else "idle",
        "request": rt.request,
        "documents": None if rt.specs is None else any(s.name == "sql" for s in rt.specs),
        "elapsed": round(time.monotonic() - start, 3),
        "thread": [m.model_dump() for m in rt.thread],
        "timeline": [
            {"t": round(e.t - start, 3), "kind": e.kind, "text": e.text, "label": e.label} for e in rt.timeline.entries
        ],
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, default=str))
    tmp.replace(path)


def _events(journal: Path) -> list[dict]:
    out = []
    with journal.open(errors="replace") as f:
        for line in f:
            if line.startswith('{"t"') and ('"type": "user"' in line or '"type": "agent"' in line):
                with contextlib.suppress(json.JSONDecodeError):
                    out.append(json.loads(line))
    return out


def _closing_thread(journal: Path, most: int = 8_000_000) -> list[dict[str, Any]] | None:
    """The thread an older journal ends with, written when its session closed (within its last `most` bytes)."""
    with journal.open("rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - most))
        tail = f.read().decode(errors="replace")
    at = tail.rfind('{"type": "thread"')
    if at < 0:
        return None
    with contextlib.suppress(json.JSONDecodeError):
        return json.loads(tail[at:].split("\n", 1)[0])["messages"]
    return None


def _cwd_of(thread: list[dict[str, Any]]) -> re.Match[str] | None:
    """The working directory the session facts at the start of a thread name."""
    return _CWD.search(" ".join(str(m.get("content", "")) for m in thread[:3] if m.get("role") == "system"))


def load(journal: Path) -> State:
    """The state to resume `journal` from. Raises ValueError for a session that cannot be resumed."""
    conversation = _events(journal)
    path = state_path(journal)
    if path.is_file():
        raw = json.loads(path.read_text())
        return State(
            cwd=Path(raw["cwd"]),
            thread=_messages.validate_python(raw["thread"]),
            timeline=raw["timeline"],
            elapsed=raw["elapsed"],
            conversation=conversation,
            phase=raw["phase"],
            request=raw["request"],
            documents=raw["documents"],
            s2=raw["s2"],
            s1=raw["s1"],
        )
    thread = _closing_thread(journal)
    if not thread or not (cwd := _cwd_of(thread)):
        raise ValueError(f"session {journal.stem} cannot be resumed: it has no saved state (it did not close)")
    timeline = [
        {"t": e["t"], "kind": "user" if e["type"] == "user" else "say", "text": e["text"], "label": e.get("kind", "")}
        for e in conversation
    ]
    return State(
        cwd=Path(cwd[1]),
        thread=_messages.validate_python(thread),
        timeline=timeline,
        elapsed=max((e["t"] for e in conversation), default=0.0),
        conversation=conversation,
    )


def _saved(journal: Path) -> Saved | None:
    """The list's row for a journal: None when it cannot be resumed, or its folder is gone (an eval's temp dir)."""
    path = state_path(journal)
    cwd: str | None = None
    if path.is_file():
        with path.open() as f:  # "cwd" comes first: no need to parse the thread
            cwd = (m := re.search(r'"cwd": "((?:[^"\\]|\\.)*)"', f.read(4096))) and json.loads(f'"{m[1]}"')
    elif thread := _closing_thread(journal, 1_000_000):  # the list reads less; a longer thread still resumes by id
        cwd = (m := _cwd_of(thread)) and m[1]
    if not cwd or not Path(cwd).is_dir():
        return None
    users = [e["text"] for e in _events(journal) if e["type"] == "user"]
    if not users:
        return None
    return Saved(journal, Path(cwd), users[0], len(users), journal.stat().st_mtime)


def listed(where: Path | None = None) -> list[Saved]:
    """The sessions that can be resumed, newest first: of the RECENT latest journals."""
    try:
        journals = sorted(folder().glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:RECENT]
    except OSError:
        return []
    out = [s for j in journals if (s := _saved(j)) is not None]
    return [s for s in out if where is None or s.cwd == where.resolve()]


def find(ref: str) -> Path:
    """The journal a session id, the start or end of one, or a path names. Raises ValueError when none or several."""
    if (p := Path(ref).expanduser()).is_file():
        return p.resolve()
    hits = [j for j in folder().glob("*.jsonl") if j.stem == ref or j.stem.startswith(ref) or j.stem.endswith(ref)]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise ValueError(f"no session {ref!r} in {folder()}")
    raise ValueError(f"{ref!r} names {len(hits)} sessions: give more of its id")
