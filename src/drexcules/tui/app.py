"""The conversation and an optional live trace of the same runtime events.

The prompt always stays available. The trace can follow the controller's moves, show the
evidence and decisions behind them or inspect the generator's inputs and output.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime
import difflib
import os
import re
import textwrap
import time
from collections import deque
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from rich.cells import cell_len
from textual import events, on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.css.query import NoMatches
from textual.geometry import Offset
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Input, Markdown, OptionList, Static
from textual.widgets.option_list import Option

from drexcules import sessions
from drexcules.abilities.search.locate.trace import SearchTrace
from drexcules.ids import new_id
from drexcules.llm import catalog
from drexcules.llm.catalog import Listed
from drexcules.llm.messages import Usage
from drexcules.llm.prices import prices
from drexcules.llm.registry import PROVIDERS, ConfigError, resolve_endpoint
from drexcules.runtime import Runtime
from drexcules.state import clock
from drexcules.system1.client import DEFAULT_MODEL as SYSTEM1_DEFAULT
from drexcules.system1.client import System1Usage
from drexcules.terminal import change_size, count, plain, price_label
from drexcules.tools import summary
from drexcules.tui.lion import STEPS, mark
from drexcules.tui.masthead import Masthead
from drexcules.tui.overview import STARTERS, TABS, Overview, hints, identity, redirect_reason
from drexcules.tui.progress import EditReview, Operation, Reading, ReceiptView, action, search_line
from drexcules.tui.prompt import Prompt
from drexcules.tui.search_view import SearchPanel, SearchState
from drexcules.tui.theme import (
    AMBER,
    BRAND,
    DARK_THEME,
    FAINT,
    GREEN,
    INK,
    INK_SOFT,
    LIGHT_THEME,
    MUTED,
    RED,
    S1,
    S2,
    S_BRAND_BOLD,
    S_HEAD,
    S_MUTED_ITALIC,
    S_S1,
    S_S2,
    tab_style,
)
from drexcules.tui.usage import SessionUsage

KIND_LABEL = {
    "status": "Progress",
    "answer": "Answer",
    "last": "Review",
    "speak": "Progress",
    "ask": "Question",
    "reply": "Reply",
    "done": "Summary",
}
BY_SYSTEM1 = ("status",)  # what System 1 writes to you itself, with no System 2 round
WRITING = {
    "edit": "a change",
    "run": "a command",
    "answer": "its answer",
    "last": "a last look at what is left",
    "speak": "a word to you",
    "ask": "a question for you",
    "done": "its last message",
    "reply": "a reply to you",
}
"""What System 2 is writing, by the kind of step System 1 asked for: the prompt's frame says it while it writes."""
# Events a resumed session's screen is not drawn again from: the toasts of index builds long done
UNREPLAYED = frozenset({"indexing", "index_start", "index_done"})
REPLAYED = 30  # requests of a resumed session drawn again; the earlier ones are in its journal
WORK_KINDS = ("edit", "run", "answer", "last")  # what System 2 writes with its tools on: a step of the work
THRESHOLDS = [0.5, 0.7, 0.9]
DEFAULT_LEVELS = ("low", "medium", "high")
"""The thinking levels of a provider that names none (OpenAI-compatible chat completions)."""
SYSTEM1_MODELS = (SYSTEM1_DEFAULT, "drex-max")
METER = 12
CUE_LINES = 4
OUTPUT_LINES = 3
SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
SPARK = "▁▂▃▄▅▆▇█"
LATENCIES = 24
"""How many of System 1's latest decisions its readout draws the latency of."""
FLASH_S = 0.5
"""How long System 1's frame stays lit after a decision."""
TICK_S = 0.125
COMMANDS = {
    "/system2": "Choose the model that writes code and answers",
    "/system1": "Choose the model that owns the loop",
    "/thinking": "Set System 2 effort (Shift+Tab)",
    "/threshold": "Set System 1 confidence, e.g. /threshold 70%",
    "/s1_caps": "Toggle project and web search",
    "/trace": "Inspect the loop, decisions or generation (F2)",
    "/edits": "Review recorded edits (F3)",
    "/usage": "Show session spend, model requests and tokens",
    "/dark": "Use dark colours",
    "/light": "Use light colours",
    "/clear": "Start a fresh session with the same settings",
    "/reload": "Reload Drexcules and resume this session",
    "/help": "Show commands and keyboard shortcuts",
    "/quit": "Exit Drexcules (Ctrl+Q)",
}
# System 1's capabilities (/s1_caps): setting name and description, each independently on or off.
S1_CAPS = {
    "tree walk": ("walk", "extends bounded code search with a full index and up to hundreds of extra decisions"),
    "web search": ("web_search", "can send the current request to Tavily once (needs TAVILY_API_KEY)"),
}
EMPTY_2 = "System 2’s instructions, generated text and tool calls appear here."
EMPTY_1 = "System 1’s context, decisions, searches and checks appear here."
COMMAND = re.compile(r"/[a-z0-9_]+")
KEYS = {
    "Enter": "Send a message or steer work in progress",
    "Shift+Enter": "Start a new line (also Ctrl+J)",
    "Esc": "Stop the current task or close the trace",
    "F2": "Cycle through Loop, Decisions, Generation and off",
    "F3": "Review edits with ← and →. Esc closes the preview",
    "F4–F6": "Draft a starter prompt on the welcome screen",
    "Ctrl+B": "Show or hide the trace",
    "Alt+↑ / ↓": "Scroll the conversation",
    "Ctrl+PgUp/Dn": "Scroll Decisions or Generation",
    "Ctrl+C": "Copy selection or clear input",
    "Ctrl+Z / Ctrl+Y": "Undo and redo in the prompt",
    "Shift+Tab": "Cycle System 2 effort",
    "Ctrl+T": "Cycle System 1 confidence threshold",
}
WIDE = 105
ASK = "Ask a question or give Drexcules a task…"


Part = tuple[str, str]


def meter(p: float, style: str, width: int = METER) -> list[Part]:
    """A thin line filled to `p`, as a slider shows a level: heavy where filled, a hairline for the rest."""
    filled = max(0, min(width, round(p * width)))
    return [part for part in [("━" * filled, style), ("─" * (width - filled), FAINT)] if part[0]]


def spark(values: Sequence[float]) -> str:
    """Values as a line of bars, from the smallest of them (the lowest bar) to the largest (the tallest)."""
    low, high = min(values, default=0.0), max(values, default=0.0)
    steps = len(SPARK) - 1
    return "".join(SPARK[round((v - low) / (high - low) * steps) if high > low else 0] for v in values)


def readout(
    asks: int,
    each_s: float | None,
    failed: int,
    decided: Mapping[str, int],
    width: int,
    recent: Sequence[float] = (),
) -> Content:
    """System 1's readout at the top of its panel: its asks, their average time and its failures (and, where there
    is room, the latency of its `recent` decisions as a line of bars), then the moves it decided with their counts,
    most decided first, in lines as wide as `width`."""
    stats = [(str(asks), " asks", S_HEAD)]
    if each_s is not None:
        stats.append((f"{each_s:.1f}s", " each", S_HEAD))
    if failed:
        stats.append((str(failed), " failed", f"bold {RED}"))
    parts: list[Part] = []
    for i, (value, label, style) in enumerate(stats):
        parts += [(" · ", MUTED)] if i else []
        parts += [(value, style), (label, MUTED)]
    used = sum(len(text) for text, _ in parts)
    if recent and used + 3 + len(recent) + 8 <= width:  # bars at the line's end, the latest decision's time after
        last = f" {recent[-1]:.0f}ms"
        parts += [(" " * (width - used - len(recent) - len(last)), ""), (spark(recent), S1), (last, MUTED)]
    line = width  # the moves start on a line of their own
    for move, n in sorted(decided.items(), key=lambda kv: -kv[1]):
        size = len(move) + 1 + len(str(n))
        gap = "\n" if line + 3 + size > width else "   "  # a move and its count are never split
        line = size if gap == "\n" else line + 3 + size
        parts += [(gap, ""), (f"{move} ", INK_SOFT), (str(n), S_HEAD)]
    return Content.assemble(*parts)


def clip(text: str, width: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= width else text[: max(0, width - 1)] + "…"


def lines(text: str, keep: int, *, tail: bool = False) -> tuple[list[str], int]:
    """At most `keep` lines of `text`, its first (or last); and how many were left out."""
    all_lines = text.strip("\n").splitlines()
    shown = all_lines[-keep:] if tail else all_lines[:keep]
    return shown, len(all_lines) - len(shown)


def tab(name: str, colour: str = BRAND, note: str = "") -> Content:
    """A panel's title on its frame: its name alone, on a tab in its colour; a picker's says how to use it too."""
    parts = [(f" {name.upper()} ", tab_style(colour))]
    return Content.assemble(*parts, *([(f" {note} ", MUTED)] if note else []))


def spinner() -> str:
    return SPIN[int(time.monotonic() / TICK_S) % len(SPIN)]


def empty(text: str) -> Static:
    """What a panel says before anything is in it."""
    return Static(Content.styled(text, S_MUTED_ITALIC), classes="empty")


def listing(rows: Sequence[tuple[Content, Content]], width: int = 0) -> list[Widget]:
    """Rows of a name and what it does, in two columns: the names as wide as the widest (or `width`), what each does
    wrapping in its own."""
    width = width or max(name.cell_length for name, _ in rows) + 2
    listed: list[Widget] = []
    for name, does in rows:
        key = Static(name, classes="listing-key")
        key.styles.width = width
        listed.append(Horizontal(key, Static(does, classes="listing-does"), classes="listing-row"))
    return listed


def help_view() -> Vertical:
    """/help: the commands and the keys, each beside what it does."""
    rows: list[Widget] = []
    width = max(len(name) for name in (*COMMANDS, *KEYS)) + 2
    for title, listed in (("Commands", COMMANDS), ("Keys", KEYS)):
        rows.append(Static(Content.styled(title, f"bold {MUTED}"), classes="help-title"))
        named = [(Content.styled(k, S_BRAND_BOLD), Content.styled(v, INK_SOFT)) for k, v in listed.items()]
        rows += listing(named, width)
    return Vertical(*rows, classes="help")


@dataclass
class Activity:
    """What is happening now, for the prompt's frame, the mark and the panels' frames."""

    who: str
    """Whose turn it is: `s1`, `s2`, `tool` (a command of System 2's runs), `job` (the work waits on one in the
    background) or `you`."""
    text: str
    since: float | None = None
    """When it began (`time.monotonic`), where that is known."""


WHO_STYLE = {"s1": S1, "s2": S2, "tool": AMBER, "job": AMBER, "you": BRAND}


class Following(VerticalScroll, can_focus=False):
    """A scroll that keeps showing its end as what is in it grows, stays put once you scroll up, and follows again
    once you are back at the end (intern's): Textual's anchor, with what is shorter than the screen at the top. Not
    focusable: a click in it, to select text, must not take the keyboard from the prompt."""

    def on_mount(self) -> None:
        self.anchor()

    @property
    def scroll_offset(self) -> Offset:
        # The anchor scrolls what is shorter than the screen to a negative offset, its foot: keep it at the top.
        return Offset(round(self.scroll_x), max(0, round(self.scroll_y)))

    def release_anchor(self) -> None:
        super().release_anchor()
        self.call_after_refresh(self._follow_if_all_shown)

    def _follow_if_all_shown(self) -> None:
        if self.max_scroll_y == 0:
            self.anchor()


class TraceFeed(Following):
    """Lay out the last few pages first. Older events stay mounted and can be revealed in place."""

    PAGE = 80

    def __init__(self, *, id: str) -> None:
        super().__init__(id=id)
        self.pages: list[Vertical] = []
        self.older: Static | None = None
        self.hidden = 0

    def add(self, widget: Widget) -> None:
        if not self.pages:
            self.older = Static("↑ Show earlier entries", classes="earlier")
            self.older.display = False
            self.mount(self.older)
        if not self.pages or len(self.pages[-1].children) >= self.PAGE:
            page = Vertical(classes="trace-page")
            self.mount(page)
            self.pages.append(page)
            self.fold()
        self.pages[-1].mount(widget)

    def fold(self) -> None:
        # Never take material away from somebody reading an earlier page.
        if not self.older or self.scroll_y < self.max_scroll_y:
            return
        while self.hidden + 2 < len(self.pages):
            self.pages[self.hidden].display = False
            self.hidden += 1
            self.older.display = True

    def reveal(self) -> None:
        if not self.older or not self.hidden:
            return
        self.release_anchor()
        first = self.pages[self.hidden]
        self.hidden -= 1
        self.pages[self.hidden].display = True
        self.older.display = bool(self.hidden)
        self.call_after_refresh(
            lambda: self.scroll_to(y=max(0, first.virtual_region.y - self.size.height // 2), animate=False)
        )

    @on(events.Click, ".earlier")
    def clicked(self) -> None:
        self.reveal()

    def reset(self) -> None:
        self.pages.clear()
        self.older = None
        self.hidden = 0


# -- the conversation ---------------------------------------------------------------------------------------------


class UserMessage(Static):
    def __init__(self, text: str) -> None:
        super().__init__(Content(plain(text)), classes="user")


def user_turn(text: str, at: float | None) -> Horizontal:
    """Keep the role and time outside the user's selectable, multi-line message."""
    return Horizontal(
        Static(Content.styled("You", S_S1), classes="speaker"),
        UserMessage(text),
        Static(Content.styled(clock(at) if at is not None else "", MUTED), classes="time"),
        classes="request",
    )


class AgentMessage(Vertical):
    """A streamed System 2 reply or a short status from System 1."""

    def __init__(self, kind: str, text: str = "", at: float | None = None) -> None:
        super().__init__(classes="agent")
        self.kind, self.body, self.at, self.dirty = kind, text, at, False
        self.folded = False

    def compose(self) -> ComposeResult:
        yield Static(self.heading(), classes="head")
        yield Markdown(self.body or "…")

    def on_mount(self) -> None:
        if self.folded:  # Replay may fold a draft between composition and mounting.
            self.query_one(".head", Static).update(self.heading())

    def accept(self, text: str, at: float | None) -> None:
        """Settle the streamed reply in place, preserving selection and scroll position."""
        self.at = at
        self.query_one(".head", Static).update(self.heading())
        if self.body != text:
            self.set(text)
        self.flush()

    def heading(self) -> Content:
        if self.has_class("-earlier"):
            return Content.assemble(
                ("▸ " if self.folded else "▾ ", S2),
                ("Earlier answer", S_S2),
                ("  ·  " + self.body.strip().split("\n", 1)[0].lstrip("# ")[:150], MUTED),
            )
        label = KIND_LABEL.get(self.kind, self.kind)
        if self.kind == "error":
            parts: list[Part] = [("✗ ", RED), ("error", f"bold {RED}")]
        elif self.kind in BY_SYSTEM1:
            parts = [("◆ ", S1), ("System 1", S_S1), (f"  {label}", MUTED)]
        else:
            parts = [("◢", S1), ("◤ ", S2), ("Drexcules", S_HEAD), ("  S2", MUTED)]
            if self.kind != "answer":
                parts.append((f"  {label}", INK_SOFT))
        if self.at is not None:
            parts.append((f"  {clock(self.at)}", MUTED))
        return Content.assemble(*parts)

    def fold(self) -> None:
        """Keep a long draft available after a newer answer arrives, including during journal replay."""
        if len(self.body) >= 360 or self.body.count("\n") >= 5:
            self.can_focus = True
            self.add_class("-earlier")
            self.toggle_fold()

    def on_click(self, event: events.Click) -> None:
        if event.widget is self.query_one(".head"):
            self.toggle_fold()
        if self.has_focus:  # A mouse selection in an expanded answer shouldn't take over typing.
            self.app.query_one("#prompt", Prompt).focus()

    def toggle_fold(self) -> None:
        if self.has_class("-earlier"):
            self.folded = not self.folded
            self.set_class(self.folded, "-folded")
            if self.is_mounted:
                self.query_one(".head", Static).update(self.heading())

    def on_key(self, event: events.Key) -> None:
        if self.has_focus and event.key in ("enter", "space", "escape"):
            event.stop()
            if event.key == "escape":
                self.app.query_one("#prompt", Prompt).focus()
            else:
                self.toggle_fold()

    def add(self, text: str) -> None:
        self.body += text
        self.dirty = True

    def set(self, text: str) -> None:
        self.body, self.dirty = text, True

    def flush(self) -> None:
        if self.dirty and self.is_mounted:
            self.dirty = False
            self.query_one(Markdown).update(self.body or "…")


# -- System 2's thread --------------------------------------------------------------------------------------------


class CueView(Static):
    """What entered System 2's thread for its next generation: System 1's cue, with your words and the notes before
    it, under a bar in System 1's colour. Folded to its first lines; a click shows it whole."""

    def __init__(self, kind: str, cue: str) -> None:
        super().__init__(classes="cue")
        self.kind, self.cue, self.open = kind, cue, False
        self.redraw()

    def redraw(self) -> None:
        shown, hidden = lines(self.cue, 10_000 if self.open else CUE_LINES)
        parts: list[Part] = [("▸ ", S_S1), (KIND_LABEL.get(self.kind, self.kind), S_S1)]
        parts.append(("  ·  Context for System 2", MUTED))
        for line in shown:
            parts.append(("\n" + line, MUTED))
        if hidden:
            parts.append((f"\n… {hidden} more lines (click)", S_MUTED_ITALIC))
        self.update(Content.assemble(*parts))

    def on_click(self) -> None:
        self.open = not self.open
        self.redraw()


class StepView(Static):
    """One generation of System 2's: its reasoning while it thinks, then what it wrote."""

    def __init__(self) -> None:
        super().__init__(classes="step")
        self.body = self.reasoning = ""
        self.cancelled = self.done = False
        self.error: str | None = None
        self.dirty = True

    def redraw(self) -> None:
        self.dirty = False
        parts: list[Part] = []
        if self.reasoning.strip():
            if self.done or self.body.strip():
                parts += [("✻ ", S2), (f"thought · {len(self.reasoning.split()):,} words", S_MUTED_ITALIC)]
            else:
                shown, hidden = lines(self.reasoning, 3, tail=True)
                parts.append((("…\n" if hidden else "") + "\n".join(shown), S_MUTED_ITALIC))
        if self.body.strip():
            parts.append(("\n" if parts else "", ""))
            parts.append((self.body.strip(), INK))
        if self.cancelled:
            parts.append(("\n" if parts else "", ""))
            parts.append(("■ cancelled", RED))
        elif self.error:
            parts.append(("\n" if parts else "", ""))
            parts.append((f"✗ {self.error}", RED))
        elif not parts:
            parts += (
                [(f"{spinner()} ", S2), ("writing…", S_MUTED_ITALIC)]
                if not self.done
                else [("(calls only)", S_MUTED_ITALIC)]
            )
        self.update(Content.assemble(*parts))


class ToolView(Static):
    """A tool call, live, under a bar in the colour of how it stands: its running time at the right, the tail of its
    output, how it ended."""

    def __init__(self, event: dict) -> None:
        super().__init__(classes="tool")
        self.number, self.tool_name, self.summary = event["number"], event["name"], event["summary"]
        self.own = bool(event.get("own"))
        self.started = time.monotonic()
        self.status, self.ok, self.elapsed, self.detached = "running", True, 0.0, False
        self.output = ""
        self.expanded = False
        if event.get("held"):
            self.status = "refused"
        self.redraw()

    def on_resize(self) -> None:
        self.redraw()

    def on_click(self) -> None:
        self.expanded = not self.expanded
        self.redraw()

    def redraw(self) -> None:
        running = self.status == "running"
        elapsed = time.monotonic() - self.started if running else self.elapsed
        if running:
            mark = (spinner(), AMBER)
        elif self.status in ("killed", "refused"):
            mark = ("■" if self.status == "killed" else "⊘", RED)
        else:
            mark = ("✓", GREEN) if self.ok else ("✗", RED)
        self.set_class(running, "-running")
        self.set_class(not running and mark[1] == RED, "-failed")
        name = "$" if self.tool_name == "bash" else self.tool_name
        tags: list[Part] = []
        if self.own:
            tags.append(("System 1", S_S1))
        if self.detached:
            tags.append(("↷ in the background", AMBER))
        if self.status == "killed":
            tags.append(("stopped by System 1" if "System 1" in self.output else "stopped", RED))
        elif self.status == "refused":
            tags.append(("held by System 1", RED))
        tags.append((f"{elapsed:.1f}s", INK_SOFT if running else MUTED))
        width = self.size.width or 100
        if width - len(name) - 3 - sum(len(text) + 2 for text, _ in tags) < 12:
            tags = tags[-1:]  # a narrow panel: the time alone
        right = sum(len(text) + 2 for text, _ in tags)
        summary = clip(self.summary.replace("\n", " ⏎ "), max(4, width - len(name) - 3 - right))
        used = 2 + len(name) + 1 + cell_len(summary)
        parts: list[Part] = [(mark[0] + " ", mark[1]), (f"{name} ", S_HEAD), (summary, INK_SOFT)]
        parts.append((" " * max(0, width - used - right), ""))
        for text, style in tags:
            parts += [("  ", ""), (text, style)]
        tail, hidden = lines(plain(self.output), 4_000 if self.expanded else OUTPUT_LINES, tail=True)
        if hidden:
            parts.append((f"\n  ▸ {count(hidden, 'earlier line')} (click)", S_MUTED_ITALIC))
        for line in tail:
            parts.append(("\n  " + (line if self.expanded else clip(line, max(12, width - 2))), MUTED))
        self.update(Content.assemble(*parts))


def finished_view(e: dict) -> Static:
    """A request's end, a rule across System 2's thread: how it ended, its steps and time, and what it cost."""
    done = (RED, "■ stopped") if e["stopped"] else (GREEN, "✓ finished")
    r = e.get("this_request", e)
    note = Static(classes="finished")
    spend = r["s2_cost_usd"] + r.get("s1_cost_usd", 0)
    label = price_label(spend, r.get("cost_incomplete", 0))
    price = f" · {label}" if label else ""
    steps = count(e["steps"], "step")
    note.border_title = Content.assemble(
        (f" {done[1]}", f"bold {done[0]}"),
        (f" · {steps} · {e['elapsed']:.1f}s{price} ", MUTED),
    )
    return note


# -- System 1's view ----------------------------------------------------------------------------------------------

ENTRY_MARKS = {
    "user": ("›", S_HEAD),
    "step": ("◇", S2),
    "call": ("→", INK_SOFT),
    "result": ("✓", GREEN),
    "say": ("»", S2),
    "note": ("⚑", AMBER),
}
INDENT = " " * 8
"""Under an entry's head, past its time and its mark."""


class EntryView(Static):
    """One entry of System 1's timeline (`state.Entry`): the session as System 1 reads it in every ask. A result's
    or a note's first lines are under its head, each wrapped under the head's text, not under its time."""

    def __init__(self, e: dict) -> None:
        super().__init__(classes="entry")
        self.e = e
        self.redraw()

    def on_resize(self) -> None:
        self.redraw()

    def redraw(self) -> None:
        e = self.e
        kind, text, label = e["kind"], e["text"], e["label"]
        mark, style = ENTRY_MARKS.get(kind, ("·", MUTED))
        if kind == "result" and ("(error)" in label or "(refused)" in label):  # not System 1's look: it has no status
            mark, style = "✗", RED
        head = {
            "user": "you",
            "step": f"System 2{f' ({label})' if label else ''}",
            "say": f"to you ({label})",
            "note": "harness",
        }.get(kind, label)
        parts: list[Part] = [(clock(e["t"]) + " ", MUTED), (f"{mark} ", style), (head, S_HEAD)]
        if kind in ("result", "note"):
            room = max(16, (self.size.width or 100) - len(INDENT))
            shown, hidden = lines(text, 2)
            for line in shown:
                for piece in textwrap.wrap(clip(line, 110), room) or [""]:
                    parts.append((f"\n{INDENT}{piece}", MUTED))
            if hidden:
                parts.append((f"\n{INDENT}… {hidden} more lines", S_MUTED_ITALIC))
        elif text.strip():
            parts.append(("  " + clip(text, 220), INK if kind == "user" else INK_SOFT))
        self.update(Content.assemble(*parts))


class DecisionView(Static):
    """A decision: what was asked, the move taken, how sure System 1 was and how long it took; the runners-up and
    what was asked along with it beside that where there is room, under it where there is not."""

    def __init__(self, e: dict) -> None:
        refused = e["name"] == "guard" and e["action"] not in ("run", "routine")
        classes = "decision choice" + (" fallback" if e["fallback"] else "") + (" refused" if refused else "")
        super().__init__(classes=classes)
        self.e = e
        self.redraw()

    def on_resize(self) -> None:
        self.redraw()

    def redraw(self) -> None:
        e = self.e
        action, probs, fallback = e["action"], e["probabilities"], e["fallback"]
        style = MUTED if fallback else S_S1
        parts: list[Part] = [
            (clock(e["t"]) + " ", MUTED),
            ("◆ ", style),
            (f"{e['name']} ", INK_SOFT),
            ("→ ", MUTED),
            ((e.get("extra") or {}).get("path", action), style),
        ]
        took = f"{e['latency_ms']:.0f}ms" if e["latency_ms"] else ""
        end = 2 + len(took) if took else 0  # the time it took, at the line's end
        width = self.size.width or 100
        used = sum(len(text) for text, _ in parts)
        notes: list[Part] = []  # the runners-up, then what else was asked
        if e["name"] == "sure" and (rejected := redirect_reason(e)):
            notes.append((rejected, INK_SOFT))
        elif e["name"] == "review" and "resolves" in probs:
            notes.append((f"resolves {probs['resolves']:.2f}", INK_SOFT))
        elif probs:
            top = sorted(((k, p) for k, p in probs.items() if p or k == action), key=lambda kv: -kv[1]) or [(action, 0)]
            bar = min(METER, width - used - 2 - 5 - end)  # shorter in a narrow panel, and none in a very narrow one
            if bar >= 4:
                parts += [("  ", ""), *meter(top[0][1], MUTED if fallback else S1, bar)]
            parts.append((f" {top[0][1]:.2f}", S_HEAD))
            if top[1:]:
                notes.append((" · ".join(f"{k} {v:.2f}" for k, v in top[1:3]), MUTED))
        else:
            parts.append(("  no answer" if e.get("error") else "  no ask", MUTED))
        if fallback and probs:
            notes.append(("↺ unsure: the default", S_MUTED_ITALIC))
        extra = e.get("extra") or {}
        if action == "done" and isinstance(finish := extra.get("finish"), dict) and finish:
            best = max(finish, key=lambda k: finish[k])
            notes.append((f"→ {best} {finish[best]:.2f}", S1))
        status = extra.get("status")
        if action in ("reply", "speak") and isinstance(status, float):
            notes.append((f"status says it {status:.2f}", S1))
        used = sum(len(text) for text, _ in parts)
        beside = sum(len(text) + 3 for text, _ in notes)
        under = bool(notes) and used + beside + end > width  # no room beside: the notes go under
        if not under:
            for note in notes:
                parts += [("   ", ""), note]
            used += beside
        if took and used + end <= width:
            parts += [(" " * (width - used - len(took)), ""), (took, MUTED)]
        if under:
            parts.append((f"\n{INDENT}", ""))
            for i, note in enumerate(notes):
                parts += [(" · ", MUTED)] if i else []
                parts.append(note)
        self.update(Content.assemble(*parts))


def places(e: dict, head: str, what: str, rows: list[tuple[str, str, str]]) -> Static:
    """A look at the code or the documents: what was asked and the places shown, `(score, where, title)` a row."""
    parts: list[Part] = [(clock(e["t"]) + " ", MUTED), ("⌕ ", S_S1), (head, S_HEAD)]
    parts.append(("  " + what, MUTED))
    for score, where, title in rows:
        parts += [(f"\n{INDENT}", ""), (score, S_S1), (where + " ", INK_SOFT), (clip(title, 60), MUTED)]
    return Static(Content.assemble(*parts), classes="decision look")


def scout_view(e: dict) -> Static:
    if e.get("error") or not e["shown"]:
        return places(e, "read", e.get("error") or "nothing in the code looked involved", [])
    what = f"judged {e['judged']} parts of {e['files']} files in {e['seconds']:.1f}s"
    rows = [(f"{c['p']:.2f} ", f"{c['path']}:{c['start']}-{c['end']}", c["name"]) for c in e["shown"]]
    return places(e, "read", what, rows)


def look_view(e: dict) -> Static:
    who = "for System 2: " if e["by"] == "s2" else "its own: "
    rows = [("", f"{c['path']}:{c['start']}-{c['end']}", c["name"]) for c in e["shown"]]
    if not e["shown"] and not e.get("error"):
        rows = [("", "nothing found", "")]
    return places(e, "look", who + clip(e.get("error") or e.get("what", ""), 80), rows)


def doc_scout_view(e: dict) -> Static:
    head = "docs again" if e.get("again") else "docs"
    if e.get("error") or not e["shown"]:
        return places(e, head, e.get("error") or f"nothing{' new' if e.get('again') else ''} looked needed", [])
    index = "all read" if e["done"] else f"{e['read']}/{e['listed']} read so far"
    what = f"judged {e['judged']} passages in {e['seconds']:.1f}s ({index})"
    rows = [
        (f"{c['p']:.2f} ", f"{c['path']}{f' p{c["page"]}' if c.get('page') else ''}", c["title"] or "not read whole")
        for c in e["shown"]
    ]
    return places(e, head, what, rows)


def forget_view(e: dict) -> Static:
    total = e.get("considered", e["judged"])
    what = (
        f"{e['put_away']} of {total} old outputs and the reasoning of {e['reasoning_steps']} steps, "
        f"at {e['prompt_tokens']:,} tokens, in {e['seconds']:.1f}s"
    )
    return places(e, "forgot", what, [])


# -- the picker ---------------------------------------------------------------------------------------------------


Row = tuple[str, str, str, str]  # (group, model, how it reads in its group, note)


class Picker(ModalScreen[str | None]):
    """A model (or a session) to pick, in groups: type to filter, Enter on a row picks it, Enter on a typed name not
    listed takes it as is."""

    BINDINGS = [Binding("escape", "dismiss(None)", "close")]

    def __init__(
        self,
        title: str,
        rows: list[Row],
        current: str,
        noun: str = "model",
        more: list[Row] | None = None,
        system: str = "s1",
    ) -> None:
        super().__init__()
        self.title_text, self.rows, self.current, self.noun = title, rows, current, noun
        self.more = more  # what Tab shows instead, and back (pi's session selector: every folder's sessions)
        self.system = system  # whose colour its frame and tab are in: System 1's, or System 2's for its models

    def compose(self) -> ComposeResult:
        with Vertical(id="picker", classes=f"-{self.system}") as box:
            box.border_title = self.heading()
            yield Input(placeholder=f"filter, or type a {self.noun}", id="picker-filter")
            yield OptionList(id="picker-list")

    def on_mount(self) -> None:
        self.fill("")
        self.query_one("#picker-filter", Input).focus()

    def heading(self) -> Content:
        used = " · ● in use" if self.current else ""
        more = " · Tab: all folders" if self.more is not None else ""
        nouns = f"{self.noun[:-1]}ies" if self.noun.endswith("y") else f"{self.noun}s"
        note = f"{len(self.rows)} {nouns}{used}{more} · Enter picks · Esc closes"
        return tab(self.title_text, S2 if self.system == "s2" else S1, note)

    def fill(self, text: str) -> None:
        listed = self.query_one("#picker-list", OptionList)
        listed.clear_options()
        words = text.lower().split()
        widths: dict[str, int] = {}
        for g, _, label, _ in self.rows:  # the notes line up within a group
            widths[g] = max(widths.get(g, 0), len(label))
        group, first, current = None, None, None
        for g, model, label, note in self.rows:
            if not all(w in f"{g} {model} {label} {note}".lower() for w in words):
                continue
            if g != group:
                group, width = g, min(widths[g], 48)
                listed.add_option(Option(Content.styled(g, f"bold {MUTED}"), disabled=True))
            mark = ("● ", S_S2 if self.system == "s2" else S_S1) if model == self.current else ("  ", INK)
            listed.add_option(Option(Content.assemble(mark, (label.ljust(width), INK), ("  " + note, MUTED)), id=model))
            first = listed.option_count - 1 if first is None else first
            current = listed.option_count - 1 if model == self.current else current
        listed.highlighted = first if words or current is None else current

    @on(Input.Changed, "#picker-filter")
    def filtered(self, event: Input.Changed) -> None:
        self.fill(event.value)

    @on(Input.Submitted, "#picker-filter")
    def typed(self, event: Input.Submitted) -> None:
        listed = self.query_one("#picker-list", OptionList)
        if listed.highlighted is not None:
            self.dismiss(listed.get_option_at_index(listed.highlighted).id)
        else:
            self.dismiss(event.value.strip() or None)

    def on_key(self, event) -> None:
        if event.key == "tab" and self.more is not None:
            self.rows, self.more = self.more, self.rows
            self.query_one("#picker", Vertical).border_title = self.heading()
            self.fill(self.query_one("#picker-filter", Input).value)
            event.stop()
            event.prevent_default()
        if event.key in ("up", "down"):  # the filter has the focus; the arrows move in the list
            listed = self.query_one("#picker-list", OptionList)
            listed.action_cursor_up() if event.key == "up" else listed.action_cursor_down()
            event.stop()

    @on(OptionList.OptionSelected, "#picker-list")
    def picked(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)


def system2_rows(listed: Listed, current: str, env: Mapping[str, str]) -> list[Row]:
    """System 2's choices by provider, the current model's first and the rest in the registry's order; in each, the
    models with a known price first (their price the note), then the rest by name."""
    reachable = set()
    for name in PROVIDERS:
        with contextlib.suppress(ConfigError):
            resolve_endpoint(f"{name}/-", env)
            reachable.add(name)
    priced = prices()
    notes = {ref: "" for ref in priced if ref.partition("/")[0] in reachable} | dict(listed)
    notes.setdefault(current, "")
    order = list(dict.fromkeys([current.partition("/")[0], *PROVIDERS]))
    rows = []
    for ref, note in notes.items():
        provider, _, model = ref.partition("/")
        if p := priced.get(ref):
            note = (f"{note} · " if note else "") + f"${p.input:g} / ${p.output:g} per M tokens"
        rank = order.index(provider) if provider in order else len(order)
        rows.append(((rank, provider, ref not in priced, model.lower()), (provider, ref, model or ref, note)))
    return [row for _, row in sorted(rows)]


def session_rows(saved: list[sessions.Saved], cwd: Path) -> list[Row]:
    """The sessions to resume, by folder: this one's first, then the others by their latest session."""
    home = str(Path.home())
    rows = []
    for s in sorted(saved, key=lambda s: (s.cwd != cwd, -s.updated)):
        where = "this folder" if s.cwd == cwd else str(s.cwd).replace(home, "~", 1)
        when = datetime.datetime.fromtimestamp(s.updated).strftime("%b %d %H:%M")
        many = f"{s.requests} requests" if s.requests > 1 else "1 request"
        rows.append((where, str(s.journal), clip(s.first, 56), f"{when} · {many}"))
    groups = list(dict.fromkeys(r[0] for r in rows))
    return sorted(rows, key=lambda r: groups.index(r[0]))


def system1_rows(listed: Listed, current: str) -> list[Row]:
    """System 1's choices: the console's decision models (drexcules's own first, and alone when it lists none), then
    OpenRouter's decisions API."""
    console = [(m, n) for m, n in listed if not m.startswith(catalog.DECISIONS)] or [(m, "") for m in SYSTEM1_MODELS]
    decisions = [(m, n) for m, n in listed if m.startswith(catalog.DECISIONS)]
    if current not in dict(listed):
        (decisions if current.startswith(catalog.DECISIONS) else console).insert(0, (current, ""))
    rows = [("Nace console", m, m, n) for m, n in dict(console).items()]
    rows += [("OpenRouter decisions API", m, m.removeprefix(catalog.DECISIONS), n) for m, n in dict(decisions).items()]
    return rows


# -- the app ------------------------------------------------------------------------------------------------------


class DrexculesApp(App):
    CSS_PATH = "styles.tcss"
    TITLE = "DREXCULES"
    HORIZONTAL_BREAKPOINTS = [(0, "-tiny"), (60, "-slim"), (85, "-regular"), (WIDE, "-wide")]
    VERTICAL_BREAKPOINTS = [(0, "-short"), (19, "-medium"), (27, "-tall")]
    BINDINGS = [
        Binding("alt+up", "read_page(True, False)", "Earlier messages", show=False),
        Binding("alt+down", "read_page(False, False)", "Later messages", show=False),
        Binding("ctrl+pageup", "read_page(True, True)", "Earlier trace", show=False),
        Binding("ctrl+pagedown", "read_page(False, True)", "Later trace", show=False),
        Binding("f2", "trace", "Cycle trace", show=False),
        Binding("f3", "edits", "Review edits", show=False),
        *(Binding(f"f{i + 4}", f"example({i})", name, show=False, priority=True) for i, name in enumerate(STARTERS)),
        Binding("ctrl+b", "toggle_trace", "Show or hide trace", priority=True, show=False),
        Binding("escape", "stop", "stop the work", show=False),
        Binding("shift+tab", "cycle_thinking", "thinking", show=False, priority=True),
        Binding("ctrl+t", "threshold", "System 1's threshold", show=False),
        Binding("ctrl+q,super+q", "quit", "quit", priority=True, show=False),
    ]

    def __init__(
        self,
        args: argparse.Namespace,
        runtime: Runtime | None = None,
        lister: Callable[[], Awaitable[tuple[Listed, Listed]]] = catalog.listings,
        resumed: sessions.State | None = None,
    ) -> None:
        super().__init__()
        self.args = args
        self.demo = getattr(args, "demo", False)
        self.replay_demo = False
        self.landing = True
        self.trace_choice: str | None = None  # None follows window size. An empty string hides the trace.
        self.last_trace = "overview"
        self.runtime = runtime
        self.resumed = resumed  # the session the runtime goes on with: its conversation is shown first
        self.lister = lister
        self.listing: asyncio.Task | None = None  # requested lazily by the picker
        self.system1_pick: str | None = None  # the model /system1 last set, as written (`decisions:...`)
        self.reloading: dict | None = None
        """Set by /reload: the picks the restarted process opens on. `cli.main` restarts it once the app has exited."""
        self.stopping = False  # Esc was pressed: the work's end says so in the conversation
        self.left: list[str] = []  # what still ran in the background when the app closed, and closing stopped
        self.steps: dict[str, StepView] = {}
        self.messages: dict[str, AgentMessage] = {}
        self.draft: AgentMessage | None = None
        self.tools: dict[str, ToolView] = {}
        self.operations: dict[str, Operation] = {}
        self.edits: list[dict] = []
        self.reading: Reading | None = None
        self.searches: dict[str, SearchPanel] = {}
        self.decided: dict[str, int] = {}
        self.latencies: deque[float] = deque(maxlen=LATENCIES)  # of System 1's latest decisions, for its readout
        self.writing: dict[str, tuple[str, float]] = {}  # System 2's generations under way: their kind, their start
        self.decided_at = 0.0  # when System 1 last decided: its frame stays lit a moment
        self.framed: dict[str, object] = {}  # what the frames last said, so a tick draws only what changed
        self.register_theme(LIGHT_THEME)
        self.register_theme(DARK_THEME)
        self.theme = DARK_THEME.name

    def compose(self) -> ComposeResult:
        header = Static(id="top")
        header.tooltip = "Session usage · /usage   * Partial cost   — Unavailable"
        yield header
        with Horizontal(id="body"):
            with Vertical(id="left"):
                with Vertical(id="landing"):
                    yield Masthead()
                yield Following(id="conversation")
            with Vertical(id="side"):
                with Horizontal(id="tabs"):
                    for key, title in TABS.items():
                        yield Static(title, id=f"tab-{key}", classes="trace-tab")
                    yield Static("×", id="tab-close", classes="trace-tab")
                yield Overview(demo=self.demo)
                with Vertical(id="system1"):
                    yield Static(id="s1-usage")
                    with TraceFeed(id="decisions"):
                        yield empty(EMPTY_1)
                with Vertical(id="system2"), TraceFeed(id="work"):
                    yield empty(EMPTY_2)
        yield Static(id="command-menu")
        with Horizontal(id="prompt-box"):
            yield Static("›", id="prompt-mark")
            yield Prompt(placeholder=ASK, id="prompt", commands=COMMANDS)
        yield Static(id="hints")

    def on_mount(self) -> None:
        self.query_one("#command-menu").border_title = Content.assemble(
            (" Commands ", S_HEAD), (" ↑↓ select   Tab fill   Enter run ", MUTED)
        )
        self.set_interval(TICK_S, self.tick)
        self.query_one("#prompt", Prompt).focus()
        if getattr(self.args, "resume", False):  # `--resume`: the sessions to pick from, first
            self.run_worker(self.pick_session(), group="pick", exclusive=True)
        else:
            self.begin()

    def begin(self) -> None:
        """The session starts: a new one, or the one resumed, its conversation on the screen as it was."""
        if self.runtime is None:
            from drexcules.cli import build

            self.runtime = build(self.args, self.runtime_event)
        else:
            self.runtime._emit = self.runtime_event
        if self.demo:
            self.notice("Real edits and tests in a temporary project.", MUTED)
        elif self.resumed is not None:
            self.replay(self.resumed)
        if self.runtime.settings.inspect:
            self.query_one("#starter-2").display = False
        self.runtime.start()
        self.draw_status()
        if self.landing:
            # The space above the prompt is first known after layout. Show both roles on the first frame.
            self.call_after_refresh(self.draw_status)
        if self.args.prompt:
            if not self.demo:
                self.query_one(Prompt).remember(self.args.prompt)
            self.runtime.say(self.args.prompt)

    async def pick_session(self) -> None:
        """pi's session selector: this folder's sessions, newest first; Tab lists every folder's."""
        cwd = self.args.cwd.resolve()
        every = session_rows(await asyncio.to_thread(sessions.listed), cwd)
        here = [r for r in every if r[0] == "this folder"]
        if not every:
            self.notice("No earlier session to resume: a new one starts.", AMBER)
            self.begin()
            return
        rows, more = (here, every) if here else (every, None)
        self.push_screen(Picker("Resume", rows, "", noun="session", more=more), self.picked_session)

    def picked_session(self, ref: str | None) -> None:
        """A session to go on with, by its journal (or an id typed): the runtime is built again on its folder, its
        models where no flag names others, and its journal."""
        from drexcules.cli import build, take

        if ref:
            try:
                journal = sessions.find(ref)
                self.resumed = take(self.args, journal)
                runtime = build(self.args, None, journal)
            except (ValueError, ConfigError) as e:
                self.resumed = None
                self.notice(f"Not resumed: {e}", RED)
            else:
                if self.runtime is not None:
                    self.runtime.drop()
                runtime.resume(self.resumed, journal)
                self.runtime = runtime
        self.begin()

    def replay(self, state: sessions.State) -> None:
        """A resumed session drawn as it was: its journal's events through the same handler that drew them live, and
        System 1's timeline (never journaled) in its place among them; what was cut off mid-way is shown as stopped."""
        entries = [{"type": "s1_entry", **e} for e in state.timeline]
        events = sorted([*state.events, *entries], key=lambda e: e.get("t", 0.0))
        asked = [e["t"] for e in state.events if e["type"] == "user"]
        if len(asked) > REPLAYED:  # as intern shows its last 30 turns: drawn whole, a long session takes minutes
            since = asked[-REPLAYED]
            events = [e for e in events if e.get("t", 0.0) >= since]
            self.notice(f"{len(asked) - REPLAYED} earlier requests are in the session's journal, not shown.", MUTED)
        prompt = self.query_one(Prompt)
        for e in events:
            if e["type"] == "user":
                prompt.remember(e["text"])
            if e["type"] not in UNREPLAYED:
                self.runtime_event(e)
        for step in self.steps.values():
            if not (step.done or step.cancelled):
                step.cancelled = step.dirty = True
        for view in self.tools.values():
            if view.status == "running":
                view.status = "killed"
                view.redraw()
        self.tools.clear()
        for operation in self.operations.values():
            operation.finish({"status": "killed", "ok": False})
        self.operations.clear()
        self.writing.clear()
        self.decided_at = 0.0
        waits = "  ·  Waiting for your reply" if self.rt.phase == "asking" else ""
        name = self.rt.journal_path.stem if self.rt.journal_path else "session"
        self.notice(f"↳ Resumed {name}{waits}", MUTED)

    @property
    def rt(self) -> Runtime:
        assert self.runtime is not None
        return self.runtime

    # ------------------------------------------------------------------ input
    @on(Prompt.Submitted, "#prompt")
    def submitted(self, event: Prompt.Submitted) -> None:
        text = event.value.strip()
        event.prompt.clear()
        if not text:
            return
        event.prompt.remember(text)
        name, _, arg = text.partition(" ")
        if name in COMMANDS:
            self.command(name, arg.strip())
        elif COMMAND.fullmatch(name) and (not arg or difflib.get_close_matches(name, COMMANDS, n=1, cutoff=0.75)):
            # `/exit` and `/sytem2 x` are commands mistyped; `/tmp is full` and `/usr/bin/x fails` are messages
            self.notice(f"No command {name}: /help lists them.", AMBER)
        elif self.demo:
            self.notice(
                "This example is scripted. Quit with Ctrl+Q, then run drexcules --doctor to get started.", MUTED
            )
        else:
            self.query_one("#conversation", Following).anchor()
            self.rt.say(text)

    def command(self, name: str, arg: str) -> None:
        if self.demo and name == "/clear":
            if not self.working("replaying"):
                self.replay_demo = True
                self.exit()
            return
        if self.demo and name not in {"/help", "/quit", "/light", "/dark", "/trace", "/edits", "/usage"}:
            self.notice("The offline demo has fixed models and a temporary session.", MUTED)
            return
        match name:
            case "/system2":
                if arg:
                    self.set_system2(arg)
                else:
                    self.run_worker(self.pick("system2"), group="pick", exclusive=True)
            case "/system1":
                if arg:
                    self.set_system1(arg)
                else:
                    self.run_worker(self.pick("system1"), group="pick", exclusive=True)
            case "/thinking":
                self.set_thinking(arg or None)
            case "/threshold":
                from drexcules.cli import sure_at

                try:
                    self.set_threshold(sure_at(arg))
                except (ValueError, argparse.ArgumentTypeError):
                    self.notice("usage: /threshold 0.7 (or 70%), from 0 to 1", AMBER)
            case "/usage":
                self.action_usage()
            case "/edits":
                self.action_edits()
            case "/trace":
                view = {"s1": "system1", "s2": "system2", "loop": "overview", "off": ""}.get(arg, arg)
                if not arg:
                    self.action_trace()
                elif not view or view in TABS:
                    self.select_trace(view)
                else:
                    self.notice("Use /trace loop, /trace s1, /trace s2 or /trace off.", AMBER)
            case "/s1_caps":
                self.s1_caps(arg)
            case "/dark" | "/light":
                self.theme = (DARK_THEME if name == "/dark" else LIGHT_THEME).name
            case "/clear":
                self.run_worker(self.clear_session(), group="session", exclusive=True)
            case "/reload":
                self.reload()
            case "/help":
                self.mount_in("#conversation", help_view())
            case "/quit":
                self.exit()

    def working(self, what: str) -> bool:
        """Whether the work is under way, said in the conversation: /clear and /reload wait for it to end."""
        if self.rt.phase in ("working", "waiting"):
            self.notice(f"Wait for the work to finish (Esc stops it) before {what}.", AMBER)
            return True
        return False

    async def clear_session(self) -> None:
        """Start over: the screen as at the start, the session closed (its journal kept) and a new one opened with
        the models and settings as they are; the spend starts again at nothing."""
        if self.working("clearing"):
            return
        from drexcules.cli import journal_path

        old = self.rt
        old._emit = None  # what closing reports has no screen left to go to
        journaled = old.journal is not None
        await old.close()
        s1, s2 = old.s1, old.s2
        s2.usage, s2.cancelled, s2.calls, s2.session_id = Usage(), Usage(), 0, new_id()
        s2.incomplete = 0
        s1.usage = System1Usage()
        for name, placeholder in (("#conversation", None), ("#work", EMPTY_2), ("#decisions", EMPTY_1)):
            feed = self.query_one(name, Following)
            await feed.remove_children()
            if isinstance(feed, TraceFeed):
                feed.reset()
            if placeholder:
                await feed.mount(empty(placeholder))
        self.steps.clear()
        self.messages.clear()
        self.draft = None
        self.tools.clear()
        self.operations.clear()
        self.edits.clear()
        self.reading = None
        self.searches.clear()
        self.decided.clear()
        self.latencies.clear()
        self.writing.clear()
        prompt = self.query_one(Prompt)
        prompt.sent.clear()
        prompt.back = 0
        journal = journal_path() if journaled else None
        self.runtime = Runtime(s1, s2, old.cwd, old.settings, emit=self.runtime_event, journal=journal)
        self.runtime.start()
        self.landing = True
        self.trace_choice = None
        self.query_one(Overview).reset()
        self.notify("Session cleared", timeout=2)
        self.draw_status()

    def reload(self) -> None:
        """Quit, and have `cli.main` start the process again on the same command line with the picks made here and
        this session resumed, so new code and config take effect."""
        if self.working("reloading"):
            return
        s2, journal = self.rt.s2, self.rt.journal_path
        self.reloading = {
            "session": str(journal) if journal else None,  # none with --no-session: the conversation starts over
            "system2": s2.ref,
            "effort": s2.effort,
            "system1": self.system1_pick,
            "threshold": self.rt.settings.threshold,
            "walk": self.rt.settings.walk,
            "web_search": self.rt.settings.web_search,
            "theme": self.theme,
        }
        self.exit()

    @on(Prompt.Completing, "#prompt")
    def completing(self, event: Prompt.Completing) -> None:
        """A command is being typed: the ones it could be are listed above the prompt, each with what it does and
        the one Tab takes marked; once its argument is being typed, the command's own line stays."""
        prompt, menu = event.prompt, self.query_one("#command-menu", Static)
        menu.display = bool(prompt.matches)
        self.query_one("#landing").set_class(menu.display, "-completing")
        if not prompt.matches:
            return
        width = max(len(name) for name in prompt.matches) + 2
        rows = []
        for i, name in enumerate(prompt.matches):
            picked = prompt.completing and i == prompt.picked
            rows.append(
                Content.assemble(
                    ("› " if picked else "  ", S_BRAND_BOLD),
                    (name.ljust(width), S_BRAND_BOLD if picked else S_HEAD),
                    (COMMANDS[name], INK_SOFT if picked else MUTED),
                )
            )
        limit = min(12, max(1, self.size.height - 10))
        start = min(max(0, prompt.picked - limit // 2), max(0, len(rows) - limit))
        menu.update(Content("\n").join(rows[start : start + limit]))

    def on_text_selected(self, event: events.TextSelected) -> None:
        """A drag that selected text in a panel has ended: it is copied there and then, as a terminal's own
        selection is (Ctrl+C belongs to the prompt)."""
        if text := self.screen.get_selected_text():
            self.copy_to_clipboard(text)
            self.notify(f"copied {len(text):,} characters", timeout=2)

    def on_paste(self, event: events.Paste) -> None:
        """A paste nothing took (the focus was not on the prompt): it goes to the prompt, so it is never lost."""
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, (Input, Prompt)):
            return
        event.stop()
        self.query_one("#prompt", Prompt).take_paste(event.text)

    async def pick(self, role: str) -> None:
        """Fetch the catalogue only when requested. A new session need not contact other providers."""
        if self.demo:
            return
        if self.listing is None:
            self.listing = asyncio.create_task(self.lister())
        row = None
        if not self.listing.done():
            if self.landing:
                row = self.query_one(f"#choose-{role[-1]}")
                row.loading = True
            else:
                self.notice("Asking the providers for their models…", MUTED)
        try:
            system2, system1 = await asyncio.wait_for(asyncio.shield(self.listing), catalog.TIMEOUT_S + 1)
        except Exception:  # offline, or a listing that broke: the known models still are
            system2, system1 = [], []
        finally:
            if row is not None:
                row.loading = False
        if row is not None and not self.landing:
            return  # the user started a task while the catalogue was loading
        if role == "system2":
            rows = system2_rows(system2, self.rt.s2.ref, os.environ)
            self.push_screen(Picker("System 2", rows, self.rt.s2.ref, system="s2"), self.picked2)
        else:
            self.push_screen(Picker("System 1", system1_rows(system1, self.rt.s1.name), self.rt.s1.name), self.picked1)

    def model_error(self, text: str) -> None:
        if self.landing:
            self.notify(text, severity="error")
        else:
            self.notice(text, RED)

    def picked2(self, ref: str | None) -> None:
        if ref:
            self.set_system2(ref)

    def picked1(self, model: str | None) -> None:
        if model:
            self.set_system1(model)

    def set_system2(self, ref: str) -> None:
        from drexcules.system2 import from_ref

        old = self.rt.s2
        try:
            new = from_ref(ref, thinking=old.thinking)
        except (ConfigError, ValueError) as e:
            self.model_error(f"System 2 stays {old.ref}. {e}")
            return
        new.effort = old.effort if old.effort in self.levels(new) else None
        # The session's spend and prompt-cache affinity go on with the new model.
        new.usage, new.cancelled, new.calls, new.session_id = old.usage, old.cancelled, old.calls, old.session_id
        new.incomplete = old.incomplete
        self.rt.s2 = new
        if not self.landing:
            self.notice(f"System 2 is {new.ref} from its next generation.", GREEN)
        self.draw_status()

    def set_system1(self, model: str) -> None:
        from drexcules.system1.client import from_env

        old = self.rt.s1
        try:
            new = from_env(model)
        except ConfigError as e:  # no key for it
            self.model_error(f"System 1 stays {old.name}. {e}")
            return
        self.rt.set_system1(new)
        self.system1_pick = model
        if not self.landing:
            self.notice(f"System 1 is {new.name} from its next ask.", GREEN)
        self.draw_status()

    @staticmethod
    def levels(s2) -> tuple[str, ...]:
        return tuple(getattr(s2.provider, "effort_levels", DEFAULT_LEVELS))

    def set_thinking(self, level: str | None) -> None:
        s2 = self.rt.s2
        levels = self.levels(s2)
        if level is None:  # the next level, round
            level = levels[(levels.index(s2.effort) + 1) % len(levels)] if s2.effort in levels else levels[0]
        if level not in levels:
            self.notice(f"{s2.ref} takes {', '.join(levels)}.", AMBER)
            return
        s2.effort = level
        self.draw_status()

    def action_cycle_thinking(self) -> None:
        if self.demo or isinstance(self.screen, ModalScreen):
            return
        self.set_thinking(None)

    @property
    def trace_view(self) -> str:
        if self.trace_choice is not None:
            return self.trace_choice
        return "overview" if self.size.width >= WIDE and not self.landing else ""

    def select_trace(self, view: str) -> None:
        self.trace_choice = view
        if view:
            self.last_trace = view
        self.draw_status()

    def action_read_page(self, earlier: bool, detail: bool) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        side = {"system1": "#decisions", "system2": "#work"}.get(self.trace_view)
        if detail or not self.query_one("#left").display:
            if not side:
                return
            target = side
        else:
            target = "#conversation"
        feed = self.query_one(target, Following)
        if earlier and isinstance(feed, TraceFeed) and feed.scroll_y <= 0 and feed.hidden:
            feed.reveal()
        elif earlier:
            feed.release_anchor()
            feed.scroll_page_up(animate=False)
        elif feed.scroll_y + feed.scrollable_content_region.height >= feed.max_scroll_y:
            feed.anchor()
            feed.scroll_end(animate=False)
        else:
            feed.scroll_page_down(animate=False)

    @on(events.Click, "#top")
    def action_usage(self) -> None:
        if not isinstance(self.screen, ModalScreen):
            self.push_screen(SessionUsage(self.rt, self.demo))

    @on(Overview.Jump)
    def jump_to_turn(self, event: Overview.Jump) -> None:
        """Reveal a past request without replacing the draft or resuming a different session."""
        feed = self.query_one("#conversation", Following)
        requests = list(feed.query(".request"))
        if event.index >= len(requests):
            return
        if not self.query_one("#left").display:
            self.select_trace("")
        feed.release_anchor()
        self.call_after_refresh(feed.scroll_to_widget, requests[event.index], top=True, animate=False)
        self.query_one(Prompt).focus()

    def action_edits(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        if self.edits:
            self.push_screen(EditReview(self.edits.copy()))
        else:
            self.notify("No direct edits recorded in this conversation yet.", timeout=3)

    def action_trace(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        options = ("", *TABS)
        self.select_trace(options[(options.index(self.trace_view) + 1) % len(options)])

    def action_toggle_trace(self) -> None:
        if not isinstance(self.screen, ModalScreen):
            self.select_trace("" if self.trace_view else self.last_trace)

    @on(events.Click, ".trace-tab")
    def select_tab(self, event: events.Click) -> None:
        key = event.widget.id.removeprefix("tab-")
        self.select_trace(key if key in TABS else "")

    @on(events.Click, ".model-choice")
    def select_model(self, event: events.Click) -> None:
        self.command("/system" + event.widget.id.removeprefix("choose-"), "")

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        # TextArea uses F6 for line selection. Leave its editing keys alone as soon as there's a draft.
        if action == "example":
            prompt = self.focused
            return self.landing and not self.trace_view and isinstance(prompt, Prompt) and not prompt.text
        return super().check_action(action, parameters)

    @on(events.Click, ".starter")
    def start_example(self, event: events.Click) -> None:
        self.action_example(int(event.widget.id.removeprefix("starter-")))

    def action_example(self, index: int) -> None:
        """Draft a welcome example only while that option is available."""
        if not self.landing or self.trace_view or not self.query_one(f"#starter-{index}").display:
            return
        prompt = self.query_one("#prompt", Prompt)
        prompt.focus()
        if not prompt.text:
            prompt.take_paste(list(STARTERS.values())[index])
        else:
            self.notify("Clear the draft with Ctrl+C to try an example.", timeout=3)

    def action_stop(self) -> None:
        prompt = self.query_one("#prompt", Prompt)
        if self.runtime and self.rt.phase == "idle" and prompt.matches:
            prompt.clear()
        elif self.runtime and self.rt.phase == "idle" and self.trace_view:
            self.select_trace("")
        elif self.runtime:
            self.stopping = self.runtime.phase != "idle"
            self.runtime.interrupt()

    def action_threshold(self) -> None:
        if self.demo:
            return
        now = self.rt.settings.threshold
        self.set_threshold(next((t for t in THRESHOLDS if t > now + 1e-9), THRESHOLDS[0]))

    def set_threshold(self, value: float) -> None:
        self.rt.settings.threshold = value
        self.notify(f"General System 1 threshold set to {value:.0%}")
        self.draw_status()

    def s1_caps(self, arg: str) -> None:
        """System 1's capabilities, the things it can do that are not its core and are switched on or off: listed
        with no argument, and the one picked is switched; `/s1_caps code search on` (or `off`, or neither to flip it)
        sets one."""
        if self.rt.settings.inspect:
            self.notice("Inspection mode keeps the tree index and web search off. Local lookups are available.", MUTED)
            return
        if not arg.strip():
            rows = [
                (
                    "Enter switches it on or off",
                    name,
                    f"{name}  {'on' if getattr(self.rt.settings, setting) else 'off'}",
                    description,
                )
                for name, (setting, description) in S1_CAPS.items()
            ]
            picker = Picker("System 1's capabilities", rows, "", noun="capability")
            self.push_screen(picker, lambda picked: picked and self.s1_caps(picked))
            return
        words = arg.lower().split()
        to = words.pop() if words and words[-1] in ("on", "off") else None
        name = " ".join(words)
        if name == "code search":  # original command name
            name = "tree walk"
        if name not in S1_CAPS:
            self.notice(f"No capability called {name!r}: /s1_caps lists them.", AMBER)
            return
        setting, _ = S1_CAPS[name]
        on = (to == "on") if to else not getattr(self.rt.settings, setting)
        if setting == "walk":
            if issue := self.rt.search.set_walk(on):
                self.notice(issue, AMBER)
                return
        else:
            self.rt.settings.web_search = on
            if on and not self.rt.web.available:
                self.notice("Set TAVILY_API_KEY to use web search. No searches will run without it.", AMBER)
                return
            if on:
                self.notice("System 1 can now send the current request to Tavily once per turn.", GREEN)
                return
        self.notice(f"System 1's {name} is {'on' if on else 'off'} from its next search.", GREEN)

    # ------------------------------------------------------------------ drawing
    def notice(self, text: str, style: str) -> None:
        self.mount_in("#conversation", Static(Content.styled(text, style), classes="notice"))

    def activity(self) -> Activity | None:
        """What is happening now and whose turn it is; None while the session is idle."""
        phase = self.rt.phase
        if self.writing:
            kind, since = next(reversed(self.writing.values()))
            return Activity("s2", f"System 2 is writing {WRITING.get(kind, kind)}", since)
        running = [view for view in self.tools.values() if view.status == "running" and not view.detached]
        if running:
            view = running[-1]
            name = "$" if view.tool_name == "bash" else view.tool_name
            what = f"{name} {clip(view.summary, 48)}"
            if view.own:
                return Activity("s1", f"System 1 runs: {what}", view.started)
            return Activity("tool", f"running {what}", view.started)
        if phase == "working":
            if any(panel.state.live for panel in self.searches.values()):
                return Activity("s1", "System 1 is searching the code")
            return Activity("s1", "System 1 has the loop: deciding the next move")
        if phase == "waiting":
            return Activity("job", "waiting on a job in the background")
        if phase == "asking":
            return Activity("you", "the agent asked you something: your answer goes here")
        return None

    def draw_frames(self, now: Activity | None) -> None:
        """The frames say whose turn it is: the prompt's carries what is happening now, and a system's panel lights
        up in its colour while that system is at work (System 1's for a moment after each decision too)."""
        who = now.who if now else ""
        decided = time.monotonic() - self.decided_at < FLASH_S
        elapsed = f" · {time.monotonic() - now.since:.1f}s" if now and now.since is not None else ""
        spin = "?" if who == "you" else spinner()
        doing = (now.text.partition(": ")[2] or now.text.partition(" is ")[2]) if now else ""
        said: dict[str, object] = {
            "prompt": (f"{spin} {now.text}{elapsed}", WHO_STYLE[who]) if now else None,
            "system2": (f"{spin} writing{elapsed}", S2) if who == "s2" else None,
            "system1": (f"{spin} {doing}", S1) if who == "s1" else None,
            "live2": who == "s2",
            "live1": who == "s1" or decided,
        }
        if all(self.framed.get(key) == value for key, value in said.items()):
            return
        self.framed.update(said)

        def line(part: object) -> Content:
            return Content.assemble((f" {part[0]} ", f"bold {part[1]}")) if isinstance(part, tuple) else Content("")

        box = self.query_one("#prompt-box")
        box.border_title = line(said["prompt"])
        for turn in ("s1", "s2", "tool", "job", "you"):
            box.set_class(who == turn, f"-{turn}")
        for n in ("1", "2"):
            panel = self.query_one(f"#system{n}")
            panel.border_subtitle = line(said[f"system{n}"])
            panel.set_class(bool(said[f"live{n}"]), "-live")

    def arrange_panels(self) -> None:
        """Keep the prompt usable when the trace takes over a small terminal."""
        view = self.trace_view
        solo = bool(view) and (self.size.width < WIDE or self.landing)
        key = (self.landing, view, solo)
        if self.framed.get("layout") == key:
            return
        self.framed["layout"] = key
        self.query_one("#left").display = not solo
        self.query_one("#landing").display = self.landing
        self.query_one("#conversation").display = not self.landing
        side = self.query_one("#side")
        side.display = bool(view)
        side.set_class(solo, "-solo")
        side.set_class(view == "overview", "-overview")
        for tab in TABS:
            self.query_one(f"#{tab}").display = view == tab
            self.query_one(f"#tab-{tab}").set_class(view == tab, "-selected")

    def draw_chrome(self, seconds: float, working: str) -> None:
        width = max(1, self.size.width - 4)
        rt = self.rt
        running = rt.phase in ("working", "waiting")
        portrait = not self.landing and self.size.height >= 32 and width >= 100
        sweep = int(seconds / TICK_S) % STEPS if portrait and working else 0
        placeholder = (
            "Type /clear to replay or /help for commands"
            if self.demo
            else "Add a detail or redirect the task…"
            if running
            else "Reply to continue…"
            if rt.phase == "asking"
            else "Ask about local files or request a review…"
            if rt.settings.inspect
            else ASK
        )
        if self.framed.get("placeholder") != placeholder:
            self.framed["placeholder"] = placeholder
            self.query_one("#prompt", Prompt).placeholder = placeholder
        header = (
            width,
            portrait,
            sweep,
            working,
            self.theme,
            rt.phase,
            int(seconds) if not self.landing else 0,
            self.landing,
            rt.s1.usage.cost_usd,
            rt.s2.usage.cost_usd,
            rt.s1.usage.unreported,
            rt.s2.incomplete,
            rt.settings.inspect,
            rt.settings.max_requests,
            rt.settings.budget_usd,
            rt.s1.usage.requests + rt.s2.calls if rt.settings.max_requests else None,
        )
        if self.framed.get("top") != header:
            self.framed["top"] = header
            bar = self.query_one("#top", Static)
            bar.set_class(portrait, "-portrait")
            line = identity(
                rt,
                width - (11 if portrait else 0),
                demo=self.demo,
                phase=rt.phase,
                duration=int(seconds),
                active=not self.landing,
            )
            if portrait:
                top, middle, bottom = mark(9, 3, self.current_theme.dark, sweep, working)
                line = Content("\n").join([top, middle + Content("  ") + line, bottom])
            bar.update(line)
        footer = (width, self.trace_view, running, self.landing, bool(self.edits))
        if self.framed.get("hints") != footer:
            self.framed["hints"] = footer
            self.query_one("#hints", Static).update(
                hints(
                    width,
                    running=running,
                    view=self.trace_view,
                    demo=self.demo,
                    landing=self.landing,
                    edits=bool(self.edits),
                )
            )

    def draw_status(self) -> None:
        masthead = next(iter(self.query(Masthead)), None)  # none while the app closes, as a tick may still come
        if self.runtime is None or masthead is None:
            return
        rt = self.runtime
        seconds = time.monotonic() - rt.timeline.start
        now = self.activity()
        self.arrange_panels()
        if self.landing:
            working = ("1" if rt.phase == "working" else "") + ("2" if self.writing else "")
            masthead.show(rt, int(seconds / TICK_S), working)
        active = now.who[-1] if now and now.who in ("s1", "s2") else ""
        self.draw_chrome(seconds, active if not masthead.monochrome and self.animation_level == "full" else "")
        self.query_one(Overview).synchronize(rt)
        stats = rt.stats()
        self.draw_frames(now)
        panel = self.query_one("#s1-usage", Static)
        each_s = stats["s1_ms"] / stats["s1_asks"] / 1000 if stats["s1_asks"] else None
        room = panel.content_size.width or 40
        figures = (rt.s1.usage.asks, each_s, rt.s1.usage.failed, dict(self.decided), room, tuple(self.latencies))
        if self.framed.get("readout") != figures:
            self.framed["readout"] = figures
            panel.update(readout(*figures))

    def tick(self) -> None:
        for view in self.tools.values():
            if view.status == "running" and self.trace_view == ("system1" if view.own else "system2"):
                view.redraw()
        for ident, step in list(self.steps.items()):
            # Answer steps may also request tools. Preview only their visible text
            # while streaming, never an empty heading, reasoning or a bare "done".
            if (
                ident not in self.messages
                and ident in self.writing
                and self.writing[ident][0] == "answer"
                and len(step.body.strip()) > 8
            ):
                self.messages[ident] = preview = AgentMessage("answer", step.body)
                self.mount_in("#conversation", preview)
            if step.dirty or not (step.done or step.cancelled or step.body or step.reasoning):
                step.redraw()
            if step.done or step.cancelled:
                del self.steps[ident]
        for ident, message in list(self.messages.items()):
            if message.kind == "answer" and ident not in self.writing:
                # An accepted answer has already left this map in the agent event.
                # Discard previews of tool calls, interrupted or rejected replies.
                message.remove()
                del self.messages[ident]
                continue
            message.flush()
            if ident not in self.writing and not message.dirty:
                del self.messages[ident]
        with contextlib.suppress(NoMatches):  # a tick that comes while the app closes: its panels are going
            self.draw_status()

    def mount_in(self, pane: str, widget: Widget) -> None:
        if pane == "#conversation":
            if self.landing:
                self.landing = False
                self.arrange_panels()
            self.reading = widget if isinstance(widget, Reading) else None
        feed = self.query_one(pane, Following)
        if feed.children and feed.children[0].has_class("empty"):
            feed.children[0].remove()
        if isinstance(feed, TraceFeed):
            feed.add(widget)
        else:
            feed.mount(widget)

    # ------------------------------------------------------------------ events
    def runtime_event(self, e: dict) -> None:
        t = e["type"]
        self.query_one(Overview).add(e)
        if t in ("user", "finished", "error"):
            self.draft = None
        if t in ("look", "scout", "doc_scout") and e.get("shown"):
            if self.reading is None:
                self.mount_in("#conversation", Reading())
            assert self.reading is not None
            self.reading.add([item["path"] for item in e["shown"]])
        if t == "user":
            self.mount_in("#conversation", user_turn(e["text"], e.get("t")))
        elif t == "s1_entry":
            self.mount_in("#decisions", EntryView(e))
        elif t == "decision":
            self.decided[e["action"]] = self.decided.get(e["action"], 0) + 1
            self.decided_at = time.monotonic()
            if e["latency_ms"]:
                self.latencies.append(e["latency_ms"])
            self.mount_in("#decisions", DecisionView(e))
        elif t == "search_trace":
            self.search_traced(SearchTrace.model_validate(e["trace"]))
        elif t == "search":
            self.search_ended(e)
            self.mount_in("#conversation", search_line(e))
        elif t == "git":
            detail = f"{e['scope']} · {count(len(e['paths']), 'path')} shown"
            self.mount_in(
                "#conversation",
                Static(action("Git", system1=True) + Content.styled(detail, INK_SOFT), classes="reading"),
            )
        elif t == "scout":
            self.mount_in("#decisions", scout_view(e))
        elif t == "look":
            self.mount_in("#decisions", look_view(e))
        elif t == "doc_scout":
            self.mount_in("#decisions", doc_scout_view(e))
        elif t == "forget":
            self.mount_in("#decisions", forget_view(e))
        elif t == "indexing" and (e.get("finished") or e.get("error")):
            took = f"{e.get('total')} files in {(e.get('duration_ms') or 0) / 1000:.1f}s"
            self.notify(f"code index: {e.get('error') or took}", timeout=4)
        elif t in ("index_start", "index_done"):
            what = f"indexing the documents in {e['folder']}" if t == "index_start" else e["line"] or "index stopped"
            self.notify(what if not e.get("killed") else f"index stopped: {e['killed']}", timeout=4)
        elif t == "s2_start":
            self.mount_in("#work", CueView(e["kind"], e.get("cue", "")))
            self.steps[e["id"]] = step = StepView()
            self.mount_in("#work", step)
            self.writing[e["id"]] = (e["kind"], time.monotonic())
            if e["kind"] not in WORK_KINDS:  # words to you: they show in the conversation as they are written
                self.messages[e["id"]] = message = AgentMessage(e["kind"], at=e.get("t"))
                self.mount_in("#conversation", message)
        elif t == "s2_text":
            if (step := self.steps.get(e["id"])) is not None:
                step.body += e["text"]
                step.dirty = True
            if (message := self.messages.get(e["id"])) is not None:
                message.add(e["text"])
        elif t == "s2_reasoning":
            if (step := self.steps.get(e["id"])) is not None:
                step.reasoning += e["text"]
                step.dirty = True
        elif t == "s2_done":
            self.writing.pop(e["id"], None)
            if (step := self.steps.get(e["id"])) is not None:
                step.body, step.done, step.error, step.dirty = e["text"], True, e["error"], True
            if (message := self.messages.get(e["id"])) is not None and message.kind != "answer":
                message.set(e["text"] or ("(no answer)" if not e["error"] else f"error: {e['error']}"))
        elif t == "s2_cancelled":
            self.writing.pop(e["id"], None)
            if (step := self.steps.get(e["id"])) is not None:
                step.cancelled = step.dirty = True
            if (message := self.messages.get(e["id"])) is not None and message.kind != "answer":
                message.add(" *(cancelled)*")
        elif t == "agent":
            if not e.get("text", "").strip():
                return
            if e.get("receipt"):  # System 1 ended the work itself: no System 2 stream carried it
                self.mount_in("#conversation", ReceiptView(e["text"]))
            elif e.get("status"):  # System 1 told you where the work stands: no System 2 stream either
                self.mount_in("#conversation", AgentMessage("status", e["text"], e.get("t")))
            elif e["kind"] == "error":
                self.draft = None
                self.mount_in("#conversation", AgentMessage("error", e["text"], e.get("t")))
            elif e["kind"] in (*WORK_KINDS, "done"):
                # The summary streams separately. A terse sign-off shouldn't hide a substantive answer.
                if self.draft is not None and len(e["text"].strip()) >= 80:
                    self.draft.fold()
                if e["kind"] == "answer" and (preview := self.messages.pop(e.get("id"), None)) is not None:
                    self.draft = preview
                    preview.call_after_refresh(preview.accept, e["text"], e.get("t"))
                elif e["kind"] in WORK_KINDS:
                    self.draft = AgentMessage("answer", e["text"], e.get("t"))
                    self.mount_in("#conversation", self.draft)
                else:
                    self.draft = None
        elif t == "tool_start":
            if e["name"] in {"bash", "edit", "write", "py", "web_search"}:
                self.operations[e["id"]] = operation = Operation(e)
                self.mount_in("#conversation", operation)
            self.tools[e["id"]] = view = ToolView(e)
            # A call of System 1's own (a check, a walk) is in no thread of System 2's: its result reaches it as a note.
            self.mount_in("#decisions" if e.get("own") else "#work", view)
        elif t == "tool_output":
            if (view := self.tools.get(e["id"])) is not None:
                view.output = (view.output + e["text"])[-4000:]
        elif t == "tool_done":
            if e["ok"] and (change := e.get("change")):
                self.edits.append(change)
            if (operation := self.operations.pop(e["id"], None)) is not None:
                operation.finish(e)
            if (view := self.tools.pop(e["id"], None)) is not None:
                view.status, view.ok, view.elapsed = e["status"], e["ok"], e["elapsed"]
                view.output = change_size(e["change"]) if e.get("change") else e["content"]
                view.redraw()
        elif t == "tool_detached":
            if (operation := self.operations.get(e["id"])) is not None:
                operation.detached = True
                operation.redraw()
            if (view := self.tools.get(e["id"])) is not None:
                view.detached = True
                view.redraw()
        elif t == "finished":
            self.writing.clear()
            self.mount_in("#work", finished_view(e))
            if self.demo:
                self.notice("To connect your own models, run drexcules --doctor.", MUTED)
            if e["stopped"] and self.stopping:  # only System 2's panel said so, and the conversation just went quiet
                self.notice("Stopped. Send a message to continue.", MUTED)
            self.stopping = False
        elif t == "limit":
            self.notice(e["text"], AMBER)
        elif t in ("error", "s1_error"):
            self.mount_in("#conversation", AgentMessage("error", e["text"], e.get("t")))

    def search_traced(self, trace: SearchTrace) -> None:
        """A walk of the code as it goes: its panel, in System 1's stream where the walk began."""
        panel = self.searches.get(trace.search)
        if panel is None:
            state = SearchState(call_id=trace.search, question=trace.question, scope=trace.scope)
            self.searches[trace.search] = panel = SearchPanel(state)
            self.mount_in("#decisions", panel)
        panel.state.merge(trace, time.monotonic())
        panel.wake()

    def search_ended(self, e: dict) -> None:
        """A walk ended (`Search.find`): its panel closes, or a line says why there was none."""
        for panel in reversed(self.searches.values()):
            if panel.state.status is None and panel.state.question[:300] == e["question"]:
                panel.end("error" if e.get("error") else "ok", e.get("error") or "")
                return
        if e.get("tier") == "keywords":  # the first tier stood: why no walk followed it
            why = (
                "System 1 was sure of what the keyword search found"
                if e.get("sure")
                else "inspection mode · keyword and exact search available"
                if self.rt.settings.inspect
                else "tree walk off · keyword and exact search available (/s1_caps)"
            )
            self.mount_in("#decisions", places(e, "no walk", why, []))
        elif e.get("error"):
            self.mount_in("#decisions", places(e, "search", f"did not run: {clip(e['error'], 120)}", []))

    async def on_unmount(self) -> None:
        if self.listing is not None:
            self.listing.cancel()
            await asyncio.gather(self.listing, return_exceptions=True)
        if self.runtime:
            self.runtime._emit = None  # what closing reports has no screen left to go to
            running = [j for j in self.runtime.jobs.values() if j.status == "running" and not j.attached]
            self.left = [f"#{j.number} {summary(j.call)[:120]}" for j in running]
            await self.runtime.close()
