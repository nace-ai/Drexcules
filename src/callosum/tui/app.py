"""The terminal UI, in graphite, cool grays and a steel-blue accent (`theme.py`).

    masthead       the mark, the wordmark, and the two systems: model, setting, spend
    conversation   left: you and the agent, and a prompt that never locks: write at any time
    System 2       right, above: its thread as it grows: what entered it (System 1's cue, your words, the notes),
                   what System 2 wrote, its tool calls running live
    System 1       right, below: the same session as System 1 reads it (its timeline), with its decisions and its
                   walks of the code (`search_view.py`) where they happened, in one stream

Everything on screen is drawn from the runtime's events; the runtime runs in the app's own event loop.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime
import os
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path

from textual import events, on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.geometry import Offset
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Input, Markdown, OptionList, Static
from textual.widgets.option_list import Option

from callosum import sessions
from callosum.abilities.search.locate.trace import SearchTrace
from callosum.ids import new_id
from callosum.llm import catalog
from callosum.llm.catalog import Listed
from callosum.llm.messages import Usage
from callosum.llm.prices import prices
from callosum.llm.registry import PROVIDERS, ConfigError, resolve_endpoint
from callosum.runtime import Runtime
from callosum.state import clock
from callosum.system1.client import DEFAULT_MODEL as SYSTEM1_DEFAULT
from callosum.system1.client import System1Usage
from callosum.tui.masthead import Masthead, box, pips, row, version_row
from callosum.tui.prompt import Prompt
from callosum.tui.search_view import SearchPanel, SearchState
from callosum.tui.theme import (
    AMBER,
    BRAND,
    DARK_THEME,
    GREEN,
    INK,
    INK_SOFT,
    LIGHT_THEME,
    MUTED,
    RED,
    RULE,
    S_BRAND_BOLD,
    S_HEAD,
    S_MUTED_ITALIC,
    S_TAB,
)

KIND_LABEL = {
    "receipt": "done · System 1's receipt",
    "status": "status · System 1",
    "last": "anything left?",
}
# Events a resumed session's screen is not drawn again from: the toasts of index builds long done
UNREPLAYED = frozenset({"indexing", "index_start", "index_done"})
REPLAYED = 30  # requests of a resumed session drawn again; the earlier ones are in its journal
WORK_KINDS = ("edit", "run", "answer", "last")  # what System 2 writes with its tools on: a step of the work
THRESHOLDS = [0.5, 0.7, 0.9]
DEFAULT_LEVELS = ("low", "medium", "high")
"""The thinking levels of a provider that names none (OpenAI-compatible chat completions)."""
SYSTEM1_MODELS = (SYSTEM1_DEFAULT, "drex-max")
METER = 16
CUE_LINES = 4
OUTPUT_LINES = 3
SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
TICK_S = 0.125
PHASES = {
    "idle": ("idle", MUTED),
    "working": ("working", GREEN),
    "waiting": ("waiting on a job", AMBER),
    "asking": ("waiting for you", BRAND),
}
COMMANDS = {
    "/system2": "pick System 2, the model that writes; /system2 <provider/model> sets it directly",
    "/system1": "pick System 1, the model that decides; /system1 <model> sets it directly",
    "/thinking": "System 2's thinking level; /thinking <level> sets it (also Shift+Tab)",
    "/threshold": "how sure System 1 must be to decide: /threshold 0.7 (also Ctrl+T)",
    "/s1_caps": "what System 1 can do beyond its core: Enter on one switches it on or off",
    "/dark": "the dark look (the default)",
    "/light": "the light look",
    "/clear": "start over: the screen cleared, a new session on a fresh journal; the models and settings stay",
    "/reload": "restart on the code as it is now and resume this session, with the models and settings kept",
    "/help": "this list",
    "/quit": "close the session and exit (also Ctrl+Q)",
}
# System 1's capabilities (/s1_caps): what it can do beyond its core, each on or off. One so far.
S1_CAPS = {
    "code search": "walks the project as a tree where its keyword search is not sure (60-280 asks a walk)",
}
WELCOME = (
    "Two systems, one session. System 2 writes the work: its thread grows on the right, above. System 1 decides "
    "every move, searches the code and watches what runs: the session as it reads it, below. Write here at any time, "
    "even mid-work.\n\n/system2 and /system1 pick the models · Shift+Tab System 2's thinking · /help"
)
EMPTY_2 = "System 2's thread starts with your first message: what enters it, and what System 2 writes."
EMPTY_1 = "What System 1 reads of the session, each decision it makes and each walk of the code, as they come."
COMMAND = re.compile(r"/[a-z0-9]+")
KEYS = {
    "Esc": "stop the work",
    "Enter": "send; Shift+Enter or Ctrl+J a new line",
    "Ctrl+C": "copy what is selected in the prompt, or clear it",
    "Ctrl+Z / Ctrl+Y": "undo and redo in the prompt; F7 selects all, Ctrl+X cuts",
    "Shift+Tab": "cycle System 2's thinking level",
    "Ctrl+T": "cycle System 1's threshold",
}


def meter(p: float, style: str, width: int = METER) -> list[tuple[str, str]]:
    """A thin line filled to `p`, as a slider shows a level: heavy where filled, a hairline for the rest."""
    filled = max(0, min(width, round(p * width)))
    return [part for part in [("━" * filled, style), ("─" * (width - filled), RULE)] if part[0]]


def readout(asks: int, each_s: float | None, failed: int, decided: Mapping[str, int], width: int) -> Content:
    """System 1's readout at the top of its panel: its asks, their average time and its failures, then the moves it
    decided with their counts, most decided first, in lines as wide as `width`."""
    stats = [(str(asks), " asks", S_HEAD)]
    if each_s is not None:
        stats.append((f"{each_s:.1f}s", " each", S_HEAD))
    if failed:
        stats.append((str(failed), " failed", f"bold {RED}"))
    parts: list[tuple[str, str]] = []
    for i, (value, label, style) in enumerate(stats):
        parts += [(" · ", MUTED)] if i else []
        parts += [(value, style), (label, MUTED)]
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


def tab(name: str, note: str) -> Content:
    return Content.assemble((f" {name} ", S_TAB), (f" {note} ", MUTED))


def empty(text: str) -> Static:
    """What a panel says before anything is in it."""
    return Static(Content.styled(text, S_MUTED_ITALIC), classes="empty")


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


# -- the conversation ---------------------------------------------------------------------------------------------


class UserMessage(Static):
    def __init__(self, text: str) -> None:
        super().__init__(Content(text), classes="user")


class AgentMessage(Vertical):
    """One message to you; System 2's stream in as it writes them."""

    def __init__(self, kind: str, text: str = "") -> None:
        super().__init__(classes="agent")
        self.kind, self.body, self.dirty = kind, text, False

    def compose(self) -> ComposeResult:
        by_system1 = self.kind in ("receipt", "status")
        label = KIND_LABEL.get(self.kind, self.kind)
        yield Static(
            Content.assemble(
                ("callosum", S_HEAD),
                (" · ", MUTED),
                (label, S_BRAND_BOLD if by_system1 else (RED if self.kind == "error" else MUTED)),
            ),
            classes="head",
        )
        yield Markdown(self.body or "…")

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
    it. Folded to its first lines; a click shows it whole."""

    def __init__(self, kind: str, cue: str) -> None:
        super().__init__(classes="cue")
        self.kind, self.cue, self.open = kind, cue, False
        self.redraw()

    def redraw(self) -> None:
        shown, hidden = lines(self.cue, 10_000 if self.open else CUE_LINES)
        parts: list[tuple[str, str]] = [("→ ", S_BRAND_BOLD), (KIND_LABEL.get(self.kind, self.kind), S_BRAND_BOLD)]
        parts.append(("  into the thread", MUTED))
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
        parts: list[tuple[str, str]] = []
        if self.reasoning.strip():
            if self.done or self.body.strip():
                parts.append((f"✻ thought · {len(self.reasoning.split()):,} words", S_MUTED_ITALIC))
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
            spin = SPIN[int(time.monotonic() / TICK_S) % len(SPIN)]
            parts.append((f"{spin} writing…" if not self.done else "(calls only)", S_MUTED_ITALIC))
        self.update(Content.assemble(*parts))


class ToolView(Static):
    """A tool call, live: running time, the tail of its output, how it ended."""

    def __init__(self, event: dict) -> None:
        super().__init__(classes="tool")
        self.number, self.tool_name, self.summary = event["number"], event["name"], event["summary"]
        self.own = bool(event.get("own"))
        self.started = time.monotonic()
        self.status, self.ok, self.elapsed, self.detached = "running", True, 0.0, False
        self.output = ""
        if event.get("held"):
            self.status = "refused"
        self.redraw()

    def redraw(self) -> None:
        running = self.status == "running"
        elapsed = time.monotonic() - self.started if running else self.elapsed
        if running:
            mark = (SPIN[int(time.monotonic() / TICK_S) % len(SPIN)], AMBER)
        elif self.status in ("killed", "refused"):
            mark = ("■" if self.status == "killed" else "⊘", RED)
        else:
            mark = ("✓", GREEN) if self.ok else ("✗", RED)
        name = "$" if self.tool_name == "bash" else self.tool_name
        summary = self.summary.replace("\n", " ⏎ ")
        room = max(30, (self.size.width or 100) - len(name) - 16)
        parts: list[tuple[str, str]] = [
            (mark[0] + " ", mark[1]),
            (f"{name} ", S_HEAD),
            (clip(summary, room), INK_SOFT),
        ]
        if self.own:
            parts.append(("  System 1's own", S_BRAND_BOLD))
        tail, _ = lines(self.output, OUTPUT_LINES, tail=True)
        for line in tail:
            parts.append(("\n" + clip(line, room + 10), MUTED))
        tag = {
            "killed": "  stopped by System 1" if "System 1" in self.output else "  stopped",
            "refused": "  held by System 1",
        }
        parts.append((f"\nTook {elapsed:.1f}s" if not running else f"\n{elapsed:.1f}s", MUTED))
        if self.detached:
            parts.append(("  ↷ in the background", AMBER))
        if self.status in tag:
            parts.append((tag[self.status], RED))
        self.update(Content.assemble(*parts))


# -- System 1's view ----------------------------------------------------------------------------------------------

ENTRY_MARKS = {
    "user": ("›", S_BRAND_BOLD),
    "step": ("·", INK),
    "call": ("→", INK_SOFT),
    "result": ("✓", GREEN),
    "say": ("»", BRAND),
    "note": ("⚑", AMBER),
}


class EntryView(Static):
    """One entry of System 1's timeline (`state.Entry`): the session as System 1 reads it in every ask."""

    def __init__(self, e: dict) -> None:
        super().__init__(classes="entry")
        kind, text, label = e["kind"], e["text"], e["label"]
        mark, style = ENTRY_MARKS.get(kind, ("·", MUTED))
        if kind == "result" and "(ok)" not in label:
            mark, style = "✗", RED
        head = {
            "user": "you",
            "step": f"System 2{f' ({label})' if label else ''}",
            "say": f"to you ({label})",
            "note": "harness",
        }.get(kind, label)
        parts: list[tuple[str, str]] = [(clock(e["t"]) + " ", MUTED), (f"{mark} ", style), (head, S_HEAD)]
        if kind in ("result", "note"):
            shown, hidden = lines(text, 2)
            for line in shown:
                parts.append(("\n        " + clip(line, 110), MUTED))
            if hidden:
                parts.append((f"\n        … {hidden} more lines", S_MUTED_ITALIC))
        elif text.strip():
            parts.append(("  " + clip(text, 220), INK if kind == "user" else INK_SOFT))
        self.update(Content.assemble(*parts))


def decision_view(e: dict) -> Static:
    """A decision: what was asked, the move taken, how sure System 1 was."""
    action, probs = e["action"], e["probabilities"]
    style = MUTED if e["fallback"] else S_BRAND_BOLD
    parts: list[tuple[str, str]] = [
        (clock(e["t"]) + " ", MUTED),
        ("◆ ", style),
        (f"{e['name']} ", S_HEAD),
        (action, style),
    ]
    if probs:
        top = sorted(probs.items(), key=lambda kv: -kv[1])
        parts += [("  ", ""), *meter(top[0][1], MUTED if e["fallback"] else BRAND), (f" {top[0][1]:.2f}", INK)]
        parts.append(("   " + "  ".join(f"{k} {v:.2f}" for k, v in top[1:3]), MUTED))
    else:
        parts.append(("  no answer" if e.get("error") else "  no ask", MUTED))
    if e["fallback"] and probs:
        parts.append(("  ↺ unsure: the default", S_MUTED_ITALIC))
    if e["latency_ms"]:
        parts.append((f"  {e['latency_ms']:.0f}ms", MUTED))
    extra = e.get("extra") or {}
    if action == "done" and isinstance(finish := extra.get("finish"), dict) and finish:
        best = max(finish, key=lambda k: finish[k])
        parts.append((f"  → {best} {finish[best]:.2f}", BRAND))
    status = extra.get("status")
    if action in ("reply", "speak") and isinstance(status, float):
        parts.append((f"  · status says it {status:.2f}", BRAND))
    refused = e["name"] == "guard" and action not in ("run", "routine")
    classes = "decision" + (" fallback" if e["fallback"] else "") + (" refused" if refused else "")
    return Static(Content.assemble(*parts), classes=classes)


def places(e: dict, head: str, what: str, rows: list[tuple[str, str, str]]) -> Static:
    """A look at the code or the documents: what was asked and the places shown, `(score, where, title)` a row."""
    parts: list[tuple[str, str]] = [(clock(e["t"]) + " ", MUTED), ("⌕ ", S_BRAND_BOLD), (head, S_HEAD)]
    parts.append(("  " + what, MUTED))
    for score, where, title in rows:
        parts += [("\n  ", ""), (score, S_BRAND_BOLD), (where + " ", INK_SOFT), (clip(title, 60), MUTED)]
    return Static(Content.assemble(*parts), classes="decision")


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
    what = (
        f"{e['put_away']} of {e['judged']} old outputs and the reasoning of {e['reasoning_steps']} steps, "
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
        self, title: str, rows: list[Row], current: str, noun: str = "model", more: list[Row] | None = None
    ) -> None:
        super().__init__()
        self.title_text, self.rows, self.current, self.noun = title, rows, current, noun
        self.more = more  # what Tab shows instead, and back (pi's session selector: every folder's sessions)

    def compose(self) -> ComposeResult:
        with Vertical(id="picker") as box:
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
        return tab(self.title_text, f"{len(self.rows)} {nouns}{used}{more} · Enter picks · Esc closes")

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
                listed.add_option(Option(Content.styled(g, S_HEAD), disabled=True))
            mark = ("● ", S_BRAND_BOLD) if model == self.current else ("  ", INK)  # the one in use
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
    """System 1's choices: the console's decision models (callosum's own first, and alone when it lists none), then
    OpenRouter's decisions API."""
    console = [(m, n) for m, n in listed if not m.startswith(catalog.DECISIONS)] or [(m, "") for m in SYSTEM1_MODELS]
    decisions = [(m, n) for m, n in listed if m.startswith(catalog.DECISIONS)]
    if current not in dict(listed):
        (decisions if current.startswith(catalog.DECISIONS) else console).insert(0, (current, ""))
    rows = [("Nace console", m, m, n) for m, n in dict(console).items()]
    rows += [("OpenRouter decisions API", m, m.removeprefix(catalog.DECISIONS), n) for m, n in dict(decisions).items()]
    return rows


# -- the app ------------------------------------------------------------------------------------------------------


class CallosumApp(App):
    CSS_PATH = "styles.tcss"
    TITLE = "callosum"
    BINDINGS = [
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
        self.runtime = runtime
        self.resumed = resumed  # the session the runtime goes on with: its conversation is shown first
        self.lister = lister
        self.listing: asyncio.Task | None = None  # what the providers list, asked for when the app opens
        self.system1_pick: str | None = None  # the model /system1 last set, as written (`decisions:...`)
        self.reloading: dict | None = None
        """Set by /reload: the picks the restarted process opens on. `cli.main` restarts it once the app has exited."""
        self.stopping = False  # Esc was pressed: the work's end says so in the conversation
        self.steps: dict[str, StepView] = {}
        self.messages: dict[str, AgentMessage] = {}
        self.tools: dict[str, ToolView] = {}
        self.searches: dict[str, SearchPanel] = {}
        self.decided: dict[str, int] = {}
        self.started = time.monotonic()
        self.register_theme(LIGHT_THEME)
        self.register_theme(DARK_THEME)
        self.theme = DARK_THEME.name

    def compose(self) -> ComposeResult:
        yield Masthead(id="status")
        with Horizontal(id="body"):
            with Vertical(id="left"):
                yield Following(id="conversation")
                yield Prompt(
                    placeholder="Write to the agent, any time (/help for commands; Esc stops)",
                    id="prompt",
                    commands=COMMANDS,
                )
            with Vertical(id="side"):
                with Vertical(id="system2"), Following(id="work"):
                    yield empty(EMPTY_2)
                with Vertical(id="system1"):
                    yield Static(id="s1-usage")
                    with Following(id="decisions"):
                        yield empty(EMPTY_1)

    def on_mount(self) -> None:
        self.query_one("#conversation").border_title = tab("Conversation", "you and the agent")
        self.query_one("#system2").border_title = tab("System 2", "thinking slow · its thread")
        self.query_one("#system1").border_title = tab("System 1", "thinking fast · the session as it reads it")
        self.listing = asyncio.get_running_loop().create_task(self.lister())
        self.set_interval(TICK_S, self.tick)
        self.query_one("#prompt", Prompt).focus()
        if getattr(self.args, "resume", False):  # `--resume`: the sessions to pick from, first
            self.run_worker(self.pick_session(), group="pick", exclusive=True)
        else:
            self.begin()

    def begin(self) -> None:
        """The session starts: a new one, or the one resumed, its conversation on the screen as it was."""
        if self.runtime is None:
            from callosum.cli import build

            self.runtime = build(self.args, self.runtime_event)
        else:
            self.runtime._emit = self.runtime_event
        if self.resumed is not None:
            self.replay(self.resumed)
        else:
            self.notice(WELCOME, MUTED)
        self.runtime.start()
        self.draw_status()
        if self.args.prompt:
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
        from callosum.cli import build, take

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
        for e in events:
            if e["type"] not in UNREPLAYED:
                self.runtime_event(e)
        for step in self.steps.values():
            if not (step.done or step.cancelled):
                step.cancelled = step.dirty = True
        for view in self.tools.values():
            if view.status == "running":
                view.status = "killed"
                view.redraw()
        waits = " The agent's question waits for your answer." if self.rt.phase == "asking" else ""
        name = self.rt.journal_path.stem if self.rt.journal_path else "the session"
        self.notice(
            f"Resumed {name} in {self.rt.cwd}: System 2's thread and System 1's view as they were.{waits}", GREEN
        )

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
        name, _, arg = text.partition(" ")
        if name in COMMANDS:
            self.command(name, arg.strip())
        elif COMMAND.fullmatch(name):  # `/sytem2` is a typo; `/usr/bin/x fails` is a message
            self.notice(f"No command {name}: /help lists them.", AMBER)
        else:
            self.rt.say(text)

    def command(self, name: str, arg: str) -> None:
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
                try:
                    self.set_threshold(float(arg))
                except ValueError:
                    self.notice("usage: /threshold 0.7", AMBER)
            case "/s1_caps":
                self.s1_caps(arg)
            case "/dark" | "/light":
                self.theme = (DARK_THEME if name == "/dark" else LIGHT_THEME).name
            case "/clear":
                self.run_worker(self.clear_session(), group="session", exclusive=True)
            case "/reload":
                self.reload()
            case "/help":
                parts = [part for k, v in {**COMMANDS, **KEYS}.items() for part in ((k, S_HEAD), (f"  {v}\n", MUTED))]
                self.mount_in("#conversation", Static(Content.assemble(*parts).rstrip(), classes="notice"))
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
        from callosum.cli import journal_path

        old = self.rt
        old._emit = None  # what closing reports has no screen left to go to
        journaled = old.journal is not None
        await old.close()
        s1, s2 = old.s1, old.s2
        s2.usage, s2.cancelled, s2.calls, s2.session_id = Usage(), Usage(), 0, new_id()
        s1.usage = System1Usage()
        for name, placeholder in (("#conversation", None), ("#work", EMPTY_2), ("#decisions", EMPTY_1)):
            feed = self.query_one(name, Following)
            await feed.remove_children()
            if placeholder:
                await feed.mount(empty(placeholder))
        self.steps.clear()
        self.messages.clear()
        self.tools.clear()
        self.searches.clear()
        self.decided.clear()
        self.started = time.monotonic()
        journal = journal_path() if journaled else None
        self.runtime = Runtime(s1, s2, old.cwd, old.settings, emit=self.runtime_event, journal=journal)
        self.runtime.start()
        self.notice(WELCOME, MUTED)
        self.notice("Session cleared." + (f" A new journal: {journal}" if journal else ""), GREEN)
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
            "theme": self.theme,
        }
        self.exit()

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
        """The picker on what the providers list (asked for when the app opened; seconds at most, then whatever came
        in), with the models callosum knows where a listing is missing."""
        assert self.listing is not None
        if not self.listing.done():
            self.notice("Asking the providers for their models…", MUTED)
        try:
            system2, system1 = await asyncio.wait_for(asyncio.shield(self.listing), catalog.TIMEOUT_S + 1)
        except Exception:  # offline, or a listing that broke: the known models still are
            system2, system1 = [], []
        if role == "system2":
            rows = system2_rows(system2, self.rt.s2.ref, os.environ)
            self.push_screen(Picker("System 2", rows, self.rt.s2.ref), self.picked2)
        else:
            self.push_screen(Picker("System 1", system1_rows(system1, self.rt.s1.name), self.rt.s1.name), self.picked1)

    def picked2(self, ref: str | None) -> None:
        if ref:
            self.set_system2(ref)

    def picked1(self, model: str | None) -> None:
        if model:
            self.set_system1(model)

    def set_system2(self, ref: str) -> None:
        from callosum.system2 import from_ref

        old = self.rt.s2
        try:
            new = from_ref(ref, thinking=old.thinking)
        except (ConfigError, ValueError) as e:
            self.notice(f"System 2 stays {old.ref}: {e}", RED)
            return
        new.effort = old.effort if old.effort in self.levels(new) else None
        # The session's spend and prompt-cache affinity go on with the new model.
        new.usage, new.cancelled, new.calls, new.session_id = old.usage, old.cancelled, old.calls, old.session_id
        self.rt.s2 = new
        self.notice(f"System 2 is {new.ref} from its next generation.", GREEN)
        self.draw_status()

    def set_system1(self, model: str) -> None:
        from callosum.system1.client import from_env

        old = self.rt.s1
        try:
            new = from_env(model)
        except SystemExit as e:  # no key for it
            self.notice(f"System 1 stays {old.name}: {e}", RED)
            return
        new.usage = old.usage
        self.rt.s1 = new
        self.system1_pick = model
        self.rt.search.client = None  # the walk's client holds the old backend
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
        if isinstance(self.screen, ModalScreen):
            return
        self.set_thinking(None)

    def action_stop(self) -> None:
        if self.runtime:
            self.stopping = self.runtime.phase != "idle"
            self.runtime.interrupt()

    def action_threshold(self) -> None:
        now = self.rt.settings.threshold
        self.set_threshold(next((t for t in THRESHOLDS if t > now + 1e-9), THRESHOLDS[0]))

    def set_threshold(self, value: float) -> None:
        self.rt.settings.threshold = value
        self.notify(f"System 1 decides when it is at least {value:.0%} sure")
        self.draw_status()

    def s1_caps(self, arg: str) -> None:
        """System 1's capabilities, the things it can do that are not its core and are switched on or off: listed
        with no argument, and the one picked is switched; `/s1_caps code search on` (or `off`, or neither to flip it)
        sets one."""
        if not arg.strip():
            state = "on" if self.rt.settings.walk else "off"
            rows = [("Enter switches it on or off", k, f"{k}  {state}", v) for k, v in S1_CAPS.items()]
            picker = Picker("System 1's capabilities", rows, "", noun="capability")
            self.push_screen(picker, lambda picked: picked and self.s1_caps(picked))
            return
        words = arg.lower().split()
        to = words.pop() if words and words[-1] in ("on", "off") else None
        name = " ".join(words)
        if name not in S1_CAPS:
            self.notice(f"No capability called {name!r}: /s1_caps lists them.", AMBER)
            return
        on = (to == "on") if to else not self.rt.settings.walk
        self.rt.search.set_walk(on)
        self.notice(f"System 1's {name} is {'on' if on else 'off'} from its next search.", GREEN)

    # ------------------------------------------------------------------ drawing
    def notice(self, text: str, style: str) -> None:
        self.mount_in("#conversation", Static(Content.styled(text, style), classes="notice"))

    def draw_status(self) -> None:
        masthead = next(iter(self.query(Masthead)), None)  # none while the app closes, as a tick may still come
        if self.runtime is None or masthead is None:
            return
        rt = self.runtime
        s2, s1 = rt.s2, rt.s1
        width = max(len(s2.ref), len(s1.name)) + 3
        level = s2.effort or "default"
        levels = pips(s2.effort, self.levels(s2))
        sure = f"{rt.settings.threshold:.0%}"
        boxed = max(len("thinking") + len(level) + len(levels), len("sure at") + len(sure)) + 5
        stats = rt.stats()
        each = f" · {stats['s1_ms'] / stats['s1_asks'] / 1000:.1f}s each" if stats["s1_asks"] else ""
        rows = [
            [],
            version_row(PHASES.get(rt.phase, (rt.phase, MUTED)), clock(time.monotonic() - self.started)),
            [],
            row(
                "System 2",
                (s2.ref.ljust(width), INK),
                *box("thinking", level, levels, boxed),
                ("   ", ""),
                (f"${s2.usage.cost_usd:.4f}", INK),
                (f" · {s2.calls} calls", MUTED),
            ),
            row(
                "System 1",
                (s1.name.ljust(width), INK),
                *box("sure at", sure, "", boxed),
                ("   ", ""),
                (f"${s1.usage.cost_usd:.4f}", INK),
                (f" · {s1.usage.asks} asks{each}", MUTED),
            ),
            [("Shift+Tab thinking · Ctrl+T sure at · Esc stops · /help", MUTED)],
        ]
        seconds = time.monotonic() - self.started
        masthead.show(rows, seconds=seconds, working=rt.phase != "idle")
        panel = self.query_one("#s1-usage", Static)
        each_s = stats["s1_ms"] / stats["s1_asks"] / 1000 if stats["s1_asks"] else None
        panel.update(readout(s1.usage.asks, each_s, s1.usage.failed, self.decided, panel.content_size.width or 40))

    def tick(self) -> None:
        for view in self.tools.values():
            if view.status == "running":
                view.redraw()
        for step in self.steps.values():
            if step.dirty or not (step.done or step.cancelled or step.body or step.reasoning):
                step.redraw()
        for message in self.messages.values():
            message.flush()
        self.draw_status()

    def mount_in(self, pane: str, widget: Widget) -> None:
        feed = self.query_one(pane, Following)
        feed.query(".empty").remove()
        feed.mount(widget)

    # ------------------------------------------------------------------ events
    def runtime_event(self, e: dict) -> None:
        t = e["type"]
        if t == "user":
            self.mount_in("#conversation", UserMessage(e["text"]))
        elif t == "s1_entry":
            self.mount_in("#decisions", EntryView(e))
        elif t == "decision":
            self.decided[e["action"]] = self.decided.get(e["action"], 0) + 1
            self.mount_in("#decisions", decision_view(e))
        elif t == "search_trace":
            self.search_traced(SearchTrace.model_validate(e["trace"]))
        elif t == "search":
            self.search_ended(e)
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
            if e["kind"] not in WORK_KINDS:  # words to you: they show in the conversation as they are written
                self.messages[e["id"]] = message = AgentMessage(e["kind"])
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
            if (step := self.steps.get(e["id"])) is not None:
                step.body, step.done, step.error, step.dirty = e["text"], True, e["error"], True
            if (message := self.messages.get(e["id"])) is not None:
                message.set(e["text"] or ("(no answer)" if not e["error"] else f"error: {e['error']}"))
        elif t == "s2_cancelled":
            if (step := self.steps.get(e["id"])) is not None:
                step.cancelled = step.dirty = True
            if (message := self.messages.get(e["id"])) is not None:
                message.add(" *(cancelled)*")
        elif t == "agent":
            if e.get("receipt"):  # System 1 ended the work itself: no System 2 stream carried it
                self.mount_in("#conversation", AgentMessage("receipt", e["text"]))
            elif e.get("status"):  # System 1 told you where the work stands: no System 2 stream either
                self.mount_in("#conversation", AgentMessage("status", e["text"]))
            elif e["kind"] in (*WORK_KINDS, "error"):  # a work step that only wrote: its answer to you
                kind = "error" if e["kind"] == "error" else "answer"
                self.mount_in("#conversation", AgentMessage(kind, e["text"]))
        elif t == "tool_start":
            self.tools[e["id"]] = view = ToolView(e)
            # A call of System 1's own (a check, a walk) is in no thread of System 2's: its result reaches it as a note.
            self.mount_in("#decisions" if e.get("own") else "#work", view)
        elif t == "tool_output":
            if (view := self.tools.get(e["id"])) is not None:
                view.output = (view.output + e["text"])[-4000:]
        elif t == "tool_done":
            if (view := self.tools.get(e["id"])) is not None:
                view.status, view.ok, view.elapsed = e["status"], e["ok"], e["elapsed"]
                view.output = e["content"]
                view.redraw()
        elif t == "tool_detached":
            if (view := self.tools.get(e["id"])) is not None:
                view.detached = True
                view.redraw()
        elif t == "finished":
            done = (RED, "■ stopped") if e["stopped"] else (GREEN, "■ finished")
            note = Content.assemble(
                (done[1], done[0]),
                (
                    f" · {e['steps']} steps · {e['elapsed']:.0f}s · System 2 ${e['s2_cost_usd']:.4f} · "
                    f"System 1 {e['s1_asks']} asks",
                    MUTED,
                ),
            )
            self.mount_in("#work", Static(note, classes="finished"))
            if e["stopped"] and self.stopping:  # only System 2's panel said so, and the conversation just went quiet
                self.notice("Stopped. Write to go on, or what to do instead.", MUTED)
            self.stopping = False
        elif t == "error":
            self.mount_in("#conversation", AgentMessage("error", e["text"]))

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
                else "code search is off, so the agent searches for itself (/s1_caps switches it on)"
            )
            self.mount_in("#decisions", places(e, "no walk", why, []))
        elif e.get("error"):
            self.mount_in("#decisions", places(e, "search", f"did not run: {clip(e['error'], 120)}", []))

    async def on_unmount(self) -> None:
        if self.listing is not None:
            self.listing.cancel()
        if self.runtime:
            self.runtime._emit = None  # what closing reports has no screen left to go to
            await self.runtime.close()
