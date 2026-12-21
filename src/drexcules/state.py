"""System 1's view of the session: a timeline the runtime keeps, rendered by code into one text state for every ask.
The newest entries are shown in full, older ones shorter, the oldest dropped to fit; the user's own words are kept."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

# On 245 replayed SWE-bench runs System 1 ended the work at the same moments with 12 entries in full and 500
# characters of each as with 24 and 900.
FULL_ENTRIES = 12
SHOWN_ENTRIES = 30  # older ones are not shown: the same endings on the replayed runs, a quarter fewer tokens an ask
# Until finishing is an option, the move needs the request and the latest evidence.
# Preserve the complete log so the completion decision gets its usual longer view.
GATHER_FULL = 3
GATHER_SHOWN = 16
FULL_PREVIEW = 500
SHORT_PREVIEW = 160
MAX_CHARS = 60_000  # about 15k tokens; drex reads 131k+, but less is faster and as accurate for these choices
# The user's words are what every decision is judged against; a long message is shown by its start and end. On 245
# replayed SWE-bench runs System 1's endings were the same with 4,000 characters as with 12,000, for a third fewer
# tokens an ask.
USER_CHARS = 4_000
USER_SHORT = 300  # in the session's entries, where they stand a second time, and the earlier messages of a long session
LATEST_USERS = 6  # the user's latest messages, shown at USER_CHARS
# Earlier ones, at USER_SHORT: an instruction for the whole session ("after done open and merge the PR for me") was
# message 2 of 18, gone from every state by the time the work it was about ended (21 Dec 2026).
EARLIER_USERS = 18
SAID_CHARS = 1_500  # the agent's last message before the user's latest, which that message answers
USER_BRIEF = 2_000  # in a brief state (the watch, the guard)
BRIEF = 8  # entries in the state of an ask about the moment (the watch, the guard, a failure just seen)


def clock(seconds: float) -> str:
    seconds = max(int(seconds), 0)
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def ago(seconds: float) -> str:
    seconds = int(seconds)
    return f"{seconds}s" if seconds < 90 else f"{seconds // 60}m{seconds % 60:02d}s"


def _clip(text: str, n: int) -> str:
    text = text.strip()
    return text if len(text) <= n else f"{text[: n // 3]} … {text[-(n - n // 3) :]}"


@dataclass
class Entry:
    t: float
    kind: str  # user | step | call | result | say | note
    text: str
    label: str = ""

    def render(self, start: float, full: bool) -> str:
        at = f"[{clock(self.t - start)}]"
        n = FULL_PREVIEW if full else SHORT_PREVIEW
        if self.kind == "user":
            # in full under THE USER'S MESSAGES: twice would double what every ask sends
            return f'{at} USER{f" ({self.label})" if self.label else ""}: "{_clip(self.text, USER_SHORT)}"'
        if self.kind == "step":
            return f"{at} agent{f' ({self.label})' if self.label else ''}: {_clip(self.text, n) or '(no text)'}"
        if self.kind == "call":
            return f"{at}   {self.label}: {_clip(self.text, 400 if full else 160)}"
        if self.kind == "result":
            return (
                f"{at}   {self.label}\n{_indent(_clip(self.text, n))}" if self.text.strip() else f"{at}   {self.label}"
            )
        if self.kind == "say":
            return f'{at} agent → user ({self.label}): "{_clip(self.text, n)}"'
        return f"{at} [harness] {_clip(self.text, n)}"


def _indent(text: str) -> str:
    return "\n".join(f"      | {line}" for line in text.splitlines()[:40])


@dataclass
class Timeline:
    start: float = field(default_factory=time.monotonic)
    entries: list[Entry] = field(default_factory=list)
    on_add: Callable[[Entry], None] | None = None  # the terminal UI shows System 1's view as it grows

    def add(self, kind: str, text: str, label: str = "") -> None:
        self.entries.append(entry := Entry(time.monotonic(), kind, text, label))
        if self.on_add is not None:
            self.on_add(entry)

    def render(self, now: str, recent: int | None = None, *, gathering: bool = False) -> str:
        """The state for an ask. `recent`: only that many latest entries and the start of the user's messages, for a
        question about the moment (a running command, a call about to run) rather than about the whole work."""
        kept = LATEST_USERS + (EARLIER_USERS if recent is None else 0)
        users = [e for e in self.entries if e.kind == "user"][-kept:]
        earlier = len(users) - LATEST_USERS
        chars = USER_CHARS if recent is None else USER_BRIEF
        head = "THE USER'S MESSAGES (oldest first)\n" + (
            "\n".join(f'- "{_clip(e.text, USER_SHORT if i < earlier else chars)}"' for i, e in enumerate(users))
            or "- (none yet)"
        )
        lines: list[str] = []
        size = 0
        shown = 0
        limit = GATHER_SHOWN if gathering else SHOWN_ENTRIES
        full = GATHER_FULL if gathering else FULL_ENTRIES
        for i, entry in enumerate(reversed(self.entries[-recent:] if recent else self.entries)):
            if i >= limit:
                break
            if gathering and entry.kind == "user" and entry in users:
                if entry is self.entries[0]:
                    shown += 1
                    continue  # already at the top of the state
                text = f"[{clock(entry.t - self.start)}] USER message {users.index(entry) + 1} above"
            else:
                text = entry.render(self.start, full=i < full)
            if size + len(text) > MAX_CHARS:
                break
            lines.append(text)
            size += len(text) + 1
            shown += 1
        cut = len(self.entries) - shown
        if recent is None and (said := self._said_before()) is not None and said < cut:
            # The user's latest message answers it: without it, "also in same PR fix one more thing" read as the whole
            # request, and the agent's question ("Shall I get it approved through stamp, merge it and reinstall?")
            # was not in the state, so the work ended on the fix as if nothing else were open (21 Dec 2026: done went
            # from 0.96 to 0.31 on that state. Of 91 receipts that ended a later request of a session, 8 states
            # changed, all in long sessions, and done fell most where the user's next message asked for more:
            # "which PR link is it ?", "push to the same PR", "keep going").
            text = _clip(self.entries[said].text, SAID_CHARS)
            head += f"\n\nTHE AGENT'S LAST MESSAGE TO THE USER BEFORE THEIR LATEST ONE\n{text}"
        work = "\n".join(reversed(lines)) or "(nothing yet)"
        if cut:
            work = f"[... {cut} earlier entries not shown ...]\n{work}"
        return f"{head}\n\nTHE SESSION SO FAR (oldest first; mm:ss since it started)\n{work}\n\nNOW\n{now}"

    def _said_before(self) -> int | None:
        """Where the agent last wrote to the user before their latest message (System 1's statuses aside)."""
        heard = False
        for i in range(len(self.entries) - 1, -1, -1):
            entry = self.entries[i]
            if entry.kind == "user":
                heard = True
            elif heard and entry.kind == "say" and entry.label != "System 1's status":
                return i
        return None
