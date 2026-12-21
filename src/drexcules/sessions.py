"""Sessions to resume, with pi's flags: `drexcules -c` (this folder's latest), `-r` (pick one), `--session PATH|ID`.

A session's journal is `~/.drexcules/sessions/<id>.jsonl`, its events. What a runtime needs to go on is kept beside
it in `<id>.state.json`, written whenever the session waits for the user (a request ended, or the agent asked
something) and when it closes: System 2's thread, System 1's timeline, and what the next request starts from. A
resumed session appends to the same journal and keeps its state file up to date.

A session journaled before state files existed is resumed from the thread its journal ends with (written when it
closed); System 1's timeline is rebuilt from the journal's events, as the runtime wrote it. One that never closed
cleanly cannot be resumed.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import math
import os
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import TypeAdapter

from drexcules import names
from drexcules.llm.messages import Message
from drexcules.state import ago

if TYPE_CHECKING:
    from drexcules.runtime import Runtime

VERSION = 1
RECENT = 3_000  # journals, newest first, that the session list reads (evals write hundreds a day)
_messages = TypeAdapter(list[Message])
_CWD = re.compile(r"Working directory: (.*?)\. OS:")


def folder() -> Path:
    return Path(names.setting("HOME") or names.HOME).expanduser() / "sessions"


def _journals():
    """Look in both default homes without moving files. An explicit home isolates all reads."""
    primary = folder()
    yield from primary.glob("*.jsonl")
    if not names.setting("HOME"):
        seen = set()
        with contextlib.suppress(OSError, RuntimeError):
            seen.add(primary.resolve())
        for old in names.OLD_NAMES:
            legacy = Path.home() / old / "sessions"
            with contextlib.suppress(OSError, RuntimeError):
                if legacy.is_dir() and legacy.resolve() not in seen:
                    seen.add(legacy.resolve())
                    yield from legacy.glob("*.jsonl")


def open_journal(path: Path):
    """New journals may contain project code. Create them private even under a permissive umask."""
    return open(path, "a", encoding="utf-8", opener=_private_open)


def _private_open(path: str, flags: int) -> int:
    return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0), 0o600)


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
    events: list[dict] = field(default_factory=list)  # the journal's, to draw the session as it was on the screen
    phase: str = "idle"  # "asking": the agent's question waits for the user's answer
    request: str = ""
    inbox: list[str] = field(default_factory=list)
    stamps: dict[str, list[int]] = field(default_factory=dict)
    documents: bool | None = None  # the session's tools had `sql` and `read`; None: not chosen yet
    s2: str | None = None
    s1: str | None = None
    seen: dict[str, list[list[int]]] = field(default_factory=dict)  # the lines of each file the thread shows
    target: str | None = None  # what System 1's own search walks where the folder is not walked whole
    usage: dict[str, Any] = field(default_factory=dict)  # what both systems have spent, and System 2's calls
    counts: dict[str, int] = field(default_factory=dict)  # the moves made
    inspect: bool = False
    max_requests: int | None = None
    budget_usd: float | None = None


def save(rt: Runtime, path: Path) -> None:
    """The runtime's state, written whole to a file beside its journal (atomically: a crash leaves the last one)."""
    start = rt.timeline.start
    users = [e.text for e in rt.timeline.entries if e.kind == "user"]
    state = {
        "version": VERSION,
        "cwd": str(rt.cwd),
        # Keep the small picker preview next to cwd so listing sessions never needs the full thread.
        "preview": {"first": users[0][:160] if users else "", "requests": len(users)},
        "s2": rt.s2.ref,
        "s1": rt.s1.name,
        "phase": "asking" if rt.phase == "asking" else "idle",
        "request": rt.request,
        "inbox": rt.inbox,
        "stamps": rt.look.seen.stamps,
        "inspect": rt.settings.inspect,
        "max_requests": rt.settings.max_requests,
        "budget_usd": rt.settings.budget_usd,
        "documents": None if rt.specs is None else any(s.name == "sql" for s in rt.specs),
        "elapsed": round(time.monotonic() - start, 3),
        "thread": [m.model_dump() for m in rt.thread],
        "timeline": [
            {"t": round(e.t - start, 3), "kind": e.kind, "text": e.text, "label": e.label} for e in rt.timeline.entries
        ],
        "seen": rt.look.seen.spans,
        "target": str(rt.search.target) if rt.search.target is not None else None,
        "usage": {
            "s2": rt.s2.usage.model_dump(),
            "s2_cancelled": rt.s2.cancelled.model_dump(),
            "s2_calls": rt.s2.calls,
            "s2_incomplete": rt.s2.incomplete,
            "s1": dataclasses.asdict(rt.s1.usage),
        },
        "counts": rt.counts,
    }
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            tmp = Path(handle.name)
            json.dump(state, handle, default=str)
        tmp.replace(path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def _events(journal: Path, only: str | None = None) -> list[dict]:
    """The journal's events (`only`: of that type), without the thread a closing session wrote."""
    out = []
    with journal.open(errors="replace") as f:
        for line in f:
            if line.startswith('{"t"') and (only is None or f'"type": "{only}"' in line):
                with contextlib.suppress(json.JSONDecodeError):
                    out.append(json.loads(line))
    return out


def _timeline(events: list[dict]) -> list[dict]:
    """System 1's timeline as the runtime wrote it, from a journal's events: the user's messages, System 2's steps
    and calls, their results and what was said to the user. (System 1's own notes are in no event.)"""
    out: list[dict] = []
    numbers: dict[str, str] = {}

    def add(e: dict, kind: str, text: str, label: str = "") -> None:
        out.append({"t": e.get("t", 0.0), "kind": kind, "text": text, "label": label})

    for e in events:
        match e.get("type"):
            case "user":
                add(e, "user", e["text"])
            case "s2_done" if e.get("calls") and (e.get("text") or "").strip():
                add(e, "step", e["text"], e.get("kind", ""))
            case "agent":
                label = "System 1's receipt" if e.get("receipt") else "System 1's status" if e.get("status") else ""
                add(e, "say", e["text"], label or e.get("kind", ""))
            case "tool_start":
                numbers[e["id"]] = number = f"#{e['number']}" if e.get("number") else "held"
                add(e, "call", e.get("summary", ""), f"{number} {e.get('name', '')}")
            case "tool_done":
                verb = {"done": "ended", "killed": "was stopped", "refused": "was held"}.get(e.get("status"), "ended")
                ok = "ok" if e.get("ok") else "error"
                content = e.get("content", "")
                label = f"{numbers.get(e['id'], '#?')} {verb} ({ok}) after {ago(e.get('elapsed', 0))}, {len(content):,} chars"
                add(e, "result", content, label)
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
    try:
        return _load(journal)
    except (OSError, TypeError, KeyError, AttributeError, json.JSONDecodeError, UnicodeError) as exc:
        raise ValueError(f"Cannot read session {journal.stem}. Check its journal and saved state.") from exc


def _load(journal: Path) -> State:
    events = _events(journal)
    # An interrupted run may have entered inspection after the most recent saved state.
    inspect = any(e.get("inspect") for e in events if e["type"] == "mode")
    path = state_path(journal)
    if path.is_file():
        raw = json.loads(path.read_text())
        requests, budget = raw.get("max_requests"), raw.get("budget_usd")
        if requests is not None and (type(requests) is not int or requests < 1):
            raise ValueError("Invalid request limit in saved session")
        if budget is not None and (type(budget) not in (int, float) or not 0 < budget < math.inf):
            raise ValueError("Invalid dollar budget in saved session")
        return State(
            max_requests=requests,
            budget_usd=budget,
            cwd=Path(raw["cwd"]),
            thread=_messages.validate_python(raw["thread"]),
            timeline=raw["timeline"],
            elapsed=raw["elapsed"],
            events=events,
            phase=raw["phase"],
            request=raw["request"],
            inbox=raw.get("inbox", []),
            stamps=raw.get("stamps", {}),
            inspect=inspect or bool(raw.get("inspect")),
            documents=raw["documents"],
            s2=raw["s2"],
            s1=raw["s1"],
            seen=raw.get("seen", {}),
            target=raw.get("target"),
            usage=raw.get("usage", {}),
            counts=raw.get("counts", {}),
        )
    thread = _closing_thread(journal)
    if not thread or not (cwd := _cwd_of(thread)):
        raise ValueError(f"session {journal.stem} cannot be resumed: it has no saved state (it did not close)")
    return State(
        cwd=Path(cwd[1]),
        thread=_messages.validate_python(thread),
        inspect=inspect,
        timeline=_timeline(events),
        elapsed=max((e["t"] for e in events), default=0.0),
        events=events,
        usage=_spent(events),
        counts=next((e["moves"] for e in reversed(events) if e["type"] == "finished"), {}),
        seen=_seen(events),
        target=next((e["root"] for e in reversed(events) if e["type"] == "search" and e.get("root")), None),
    )


def _seen(events: list[dict]) -> dict[str, list[list[int]]]:
    """What the thread of an older session shows of each file: every part a look or the first read showed."""
    seen: dict[str, list[list[int]]] = {}
    for e in events:
        if e["type"] in ("look", "scout"):
            for part in e.get("shown") or []:
                if {"path", "start", "end"} <= part.keys():
                    seen.setdefault(part["path"], []).append([part["start"], part["end"]])
    return seen


def _spent(events: list[dict]) -> dict[str, Any]:
    """What an older session had spent, from the totals its last `finished` event gives (each is the session's so
    far): System 2's tokens and dollars and its calls, System 1's asks, tokens, time and dollars."""
    last = next((e for e in reversed(events) if e["type"] == "finished"), None)
    if last is None:
        return {}
    return {
        "s2": {
            "input_tokens": last["s2_input_tokens"],
            "output_tokens": last["s2_output_tokens"],
            "cache_read_tokens": last.get("s2_cache_read_tokens", 0),
            "cost_usd": last["s2_cost_usd"],
        },
        "s2_cancelled": {"cost_usd": last.get("s2_cancelled_cost_usd", 0.0)},
        "s2_calls": last["s2_calls"],
        "s1": {
            "asks": last["s1_asks"],
            "failed": last.get("s1_failed", 0),
            "input_tokens": last.get("s1_input_tokens", 0),
            "total_ms": last.get("s1_ms", 0),
            "cost_usd": last.get("s1_cost_usd", 0.0),
        },
    }


def _saved(journal: Path, updated: float, where: Path | None) -> Saved | None:
    """Read the picker row from a bounded state header. Old sessions fall back to the event log."""
    path = state_path(journal)
    cwd: str | None = None
    preview = None
    if path.is_file():
        with path.open(encoding="utf-8") as f:
            head = f.read(8192)
        if m := re.search(r'"cwd": "((?:[^"\\]|\\.)*)"', head):
            cwd = json.loads(f'"{m[1]}"')
            prefix = ', "preview": '
            if head.startswith(prefix, m.end()):
                # Very long or escaped paths can push the end of the preview past the read limit.
                with contextlib.suppress(json.JSONDecodeError):
                    preview, _ = json.JSONDecoder().raw_decode(head, m.end() + len(prefix))
    elif thread := _closing_thread(journal, 1_000_000):
        cwd = (m := _cwd_of(thread)) and m[1]
    if not cwd or (where is not None and Path(cwd) != where) or not Path(cwd).is_dir():
        return None
    if isinstance(preview, dict) and isinstance(preview.get("first"), str) and type(preview.get("requests")) is int:
        if preview["requests"] < 1:
            return None
        return Saved(journal, Path(cwd), preview["first"], preview["requests"], updated)
    users = [e["text"] for e in _events(journal, "user")]
    return Saved(journal, Path(cwd), users[0], len(users), updated) if users else None


def listed(where: Path | None = None, *, limit: int = RECENT) -> list[Saved]:
    """Newest sessions first. Continue only needs the newest match in this folder."""
    if limit < 1:
        return []
    here = where.resolve() if where is not None else None
    journals = []
    with contextlib.suppress(OSError):
        for path in _journals():
            with contextlib.suppress(OSError):
                if path.is_file() and not path.is_symlink():
                    journals.append((path.stat().st_mtime, path))
    saved = []
    for updated, journal in sorted(journals, reverse=True)[:RECENT]:
        # One corrupt, unreadable or concurrently deleted session must not break the picker.
        with contextlib.suppress(OSError, ValueError, TypeError, KeyError, AttributeError):
            if item := _saved(journal, updated, here):
                saved.append(item)
                if len(saved) == limit:
                    break
    return saved


def find(ref: str) -> Path:
    """The journal a path, a session id or a part of one names. Raises ValueError when none or several."""
    if (p := Path(ref).expanduser()).is_file():
        return p.resolve()
    exact = folder() / f"{ref}.jsonl"
    hits = (
        [exact]
        if exact.is_file() and not exact.is_symlink()
        else [j for j in _journals() if ref in j.stem and j.is_file() and not j.is_symlink()]
    )
    if matches := [j for j in hits if j.stem == ref]:
        hits = matches
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise ValueError(f"no session {ref!r} in {folder()}")
    raise ValueError(f"{ref!r} names {len(hits)} sessions: give more of its id")
