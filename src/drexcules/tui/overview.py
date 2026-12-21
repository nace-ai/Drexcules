"""Compact session chrome and a live, bounded view of the controller's decisions."""

from __future__ import annotations

from collections import Counter, deque
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from rich.cells import cell_len
from textual import events
from textual.content import Content
from textual.message import Message
from textual.widgets import Static

from drexcules import __version__
from drexcules.state import clock
from drexcules.terminal import count, plain, price_label
from drexcules.tui.theme import AMBER, FAINT, GREEN, INK, INK_SOFT, MUTED, S1, S2, S_HEAD, S_KEY, S_S1, S_S2

if TYPE_CHECKING:
    from drexcules.runtime import Runtime

TABS = {"overview": "Loop", "system1": "Decisions", "system2": "Generation"}
STARTERS = {
    "Explore": "Trace the main entry point and show me how this project is organized.",
    "Review": "Review my uncommitted changes. Start with the most important issues and cite file paths.",
    "Repair": "Run the tests and fix the first failure. Explain the cause and verify the change.",
}


def aligned(left: Content, right: Content, width: int) -> Content:
    """Keep the right label whole even when the path on the left is long."""
    space = width - right.cell_length - 1
    if space < 5:
        return left.truncate(max(1, width), ellipsis=True)
    shown = left.truncate(space, ellipsis=True)
    return Content("").join([shown, Content(" " * (width - shown.cell_length - right.cell_length)), right])


def dollars(value: float, partial: int = 0) -> str:
    if partial and not value:
        return "—"
    amount = "<$0.000001" if 0 < value < 0.000001 else f"${value:,.6f}"
    return amount + ("*" if partial else "")


def identity(
    rt: Runtime, width: int, *, demo: bool, phase: str, duration: int, active: bool, pulse: str = S1
) -> Content:
    """One line. Preserve both prices and status before spending space on the project path."""
    label, colour = {
        "idle": ("Ready", GREEN),
        "working": ("Working", S1),
        "waiting": ("Waiting", AMBER),
        "asking": ("Your turn", AMBER),
    }.get(phase, (phase.capitalize(), INK_SOFT))
    status = Content.assemble(("● ", colour), (label, INK_SOFT))
    if active and width >= 58:
        status += Content.styled(f" {clock(duration)}", MUTED)
    brand = Content.assemble(("◆ ", pulse), ("DREX", S_S1), ("CULES", S_HEAD))
    if demo:
        right = Content.styled("Scripted models   ", MUTED) + status if width >= 62 else status
        return aligned(brand + Content.styled("   Offline demo", S1), right, width)

    u1, u2 = rt.s1.usage, rt.s2.usage
    spent, cap = u1.cost_usd + u2.cost_usd, rt.settings.budget_usd
    partial = u1.unreported + rt.s2.incomplete
    gap = Content("   " if width >= 94 else "  " if width >= 55 else " ")

    def amount(cost: float, missing: int) -> str:
        if not cost:
            return ("unavailable" if width >= 102 else "—") if missing else "$0"
        if width >= 112:
            return ("~" if cost >= 0.000001 else "") + dollars(cost, missing)
        return price_label(cost, 0) + ("*" if missing else "")

    def meter(name: str, cost: float, missing: int, colour: str) -> Content:
        glyph = "◆ " if name == "S1" else "◇ "
        tag = (
            Content.assemble((glyph, colour), (name, MUTED)) if width >= 94 else Content.styled(name, f"bold {colour}")
        )
        return tag + Content.styled(" " + amount(cost, missing), AMBER if missing else INK_SOFT)

    meters = meter("S1", u1.cost_usd, u1.unreported, S1) + gap + meter("S2", u2.cost_usd, rt.s2.incomplete, S2)
    if (width >= 78 and (spent or not partial)) or cap is not None:
        total = amount(spent, partial) + (f" / ${cap:g}" if cap is not None else "")
        warn = partial or (cap is not None and spent >= cap)
        block = Content.assemble(("Known " if partial else "Total ", MUTED), (total, AMBER if warn else S_HEAD))
        if meters.cell_length + block.cell_length + gap.cell_length + 14 <= width:
            meters += gap + block
    if limit := rt.settings.max_requests:
        used = u1.requests + rt.s2.calls
        calls = Content.styled(f"{used}/{limit} calls", AMBER if used >= limit else MUTED)
        if meters.cell_length + calls.cell_length + 38 <= width:
            meters = calls + gap + meters
    room = width - meters.cell_length - gap.cell_length
    if rt.settings.inspect:
        mode = Content.styled("Inspect", S_S1)
        brand = brand + Content("  ") + mode if room >= 17 + status.cell_length else mode
    elif width >= 112:
        brand += Content.styled(f" {__version__}", MUTED)
    if room < brand.cell_length + status.cell_length + 2:
        status = Content.assemble(("● ", colour), (label, INK_SOFT))
    if room < brand.cell_length + status.cell_length + 2:
        # On small screens keep the state dot even if its label no longer fits.
        if room < 2:
            return meters.truncate(width, ellipsis=True)
        state = brand if rt.settings.inspect and room >= brand.cell_length else status
        if room < state.cell_length:
            state = Content.styled("●", colour)
        return aligned(state, meters, width) if room >= 5 else state + meters.pad_left(1)

    folder = str(rt.cwd)
    home = str(Path.home())
    if folder.startswith(home + "/") or folder == home:
        folder = "~" + folder[len(home) :]
    separator = "  /  " if width >= 94 else " / "
    free = room - brand.cell_length - status.cell_length - 2 - len(separator)
    if free >= 4:
        if cell_len(folder) > free:
            folder = rt.cwd.name or folder
        brand += Content.styled(separator, FAINT) + Content.styled(folder, INK_SOFT).truncate(free, ellipsis=True)
    return aligned(brand + Content("  ") + status, meters, width)


def hints(width: int, *, running: bool, view: str, demo: bool, landing: bool, edits: bool = False) -> Content:
    main = ("esc", "stop") if running else ("enter", "send")
    keys = [main, ("/", "commands"), ("F2", "trace"), ("ctrl+q", "quit")]
    if demo:
        keys = ([main] if running else [("/clear", "replay")]) + [("F2", "trace"), ("ctrl+q", "quit")]
    elif view and width >= 90:
        keys.insert(-1, ("ctrl+b", "hide"))
    if not demo and width >= 100:
        keys.insert(1, ("shift+enter", "new line"))
    if landing and width >= 122:
        keys.insert(2, ("shift+tab", "effort"))
    if edits and width >= 58:
        keys.insert(-1, ("F3", "edits"))
    visible = []
    for key, name in keys:
        item = Content.assemble((key, S_KEY), (f" {name}", MUTED))
        if sum(part.cell_length + 3 for part in visible) + item.cell_length <= width:
            visible.append(item)
    return Content.styled(" · ", FAINT).join(visible)


def redirect_reason(event: dict) -> str:
    """Why the controller redirected a proposed step in the trace."""
    name = event.get("name")
    if name == "promise":
        return "more promised"
    if name == "unmade":
        return "change missing"
    if name == "unfinished" and event["action"] != "done":
        return "answer incomplete"
    if name == "gate":
        return "syntax check failed"
    # A sure event carries a proposed action and its cutoff.
    probs = event.get("probabilities") or {}
    if name != "sure" or "bar" not in probs or len(probs) != 2:
        return ""
    action = next(key for key in probs if key != "bar")
    value, limit = probs[action], probs["bar"]
    # Preserve small differences at the boundary instead of displaying 0.90 < 0.90.
    if f"{value:.2f}" == f"{limit:.2f}":
        return f"{action} {value} < {limit}"
    return f"{action} {value:.2f} < {limit:.2f}"


class Move(NamedTuple):
    when: float
    action: str
    probability: float | None
    fallback: bool
    moment: str | None
    reason: str = ""


class Overview(Static):
    """Recent moves in chronological order. Raw probabilities and context live in the trace tabs."""

    class Jump(Message):
        def __init__(self, index: int) -> None:
            super().__init__()
            self.index = index

    def __init__(self, *, demo: bool = False) -> None:
        super().__init__(id="overview")
        self.demo = demo
        self.moves: deque[Move] = deque(maxlen=40)
        self.generations: Counter[str] = Counter()
        self.rt: Runtime | None = None
        self.shown: tuple = ()
        self.history: deque[tuple[int, str, float | None]] = deque(maxlen=6)
        self.targets: dict[int, int] = {}
        self.users = 0
        self.hovered: int | None = None

    def reset(self) -> None:
        self.history.clear()
        self.targets.clear()
        self.users = 0
        self.moves.clear()
        self.generations.clear()
        self.shown = ()
        self.refresh()

    def add(self, event: dict) -> None:
        kind = event["type"]
        if kind == "user":
            # A redirect or progress question during a turn belongs to the ongoing work.
            if not self.history or self.history[-1][2] is not None:
                self.moves.clear()
                self.generations.clear()
                title = " ".join(plain(event["text"][:180]).split())
                self.history.append((self.users, title, None))
            self.users += 1
        elif kind == "finished" and self.history:
            index, title, _ = self.history[-1]
            self.history[-1] = (index, title, event.get("elapsed", 0.0))
        elif kind == "decision" and event["name"] == "move":
            move = event["action"]
            probability = (event.get("probabilities") or {}).get(move)
            self.moves.append(
                Move(event.get("t", 0.0), move, probability, bool(event.get("fallback")), event.get("moment"))
            )
        elif kind == "decision" and (reason := redirect_reason(event)):
            # Keep both events in Decisions. In Loop show what the controller actually chose.
            moment = event.get("moment")
            if self.moves and moment is not None and self.moves[-1].moment == moment:
                self.moves.pop()
            self.moves.append(Move(event.get("t", 0.0), event["action"], None, False, moment, reason))
        elif kind == "s2_start":
            self.generations[event["kind"]] += 1
        else:
            return
        self.refresh()

    def on_click(self, event: events.Click) -> None:
        point = event.get_content_offset(self)
        if point is not None and point.y in self.targets:
            self.post_message(self.Jump(self.targets[point.y]))

    def on_mouse_move(self, event: events.MouseMove) -> None:
        point = event.get_content_offset(self)
        hover = self.targets.get(point.y) if point is not None else None
        if hover != self.hovered:
            self.hovered = hover
            self.refresh()

    def on_leave(self) -> None:
        self.hovered = None
        self.refresh()

    def synchronize(self, rt: Runtime) -> None:
        self.rt = rt
        current = (
            rt.s1.name,
            rt.s2.ref,
            rt.s1.usage.asks,
            rt.s1.usage.requests,
            rt.s1.usage.unreported,
            rt.s1.usage.cost_usd,
            rt.s2.incomplete,
            rt.s2.usage.cost_usd,
            rt.s2.calls,
            rt.s2.effort,
            rt.s2.thinking,
            rt.settings.threshold,
            rt.settings.max_requests,
            rt.settings.budget_usd,
            rt.phase,
            rt.s1.usage.failed,
            rt.s1.usage.total_ms,
            rt.s1.usage.input_tokens,
            rt.s1.usage.output_tokens,
            rt.s1.usage.questions,
            rt.s2.usage.input_tokens,
            rt.s2.usage.output_tokens,
            rt.s2.usage.cache_read_tokens,
        )
        if self.shown != current:
            self.shown = current
            self.refresh()

    def render(self) -> Content:
        self.targets.clear()
        if self.rt is None:
            return Content("")
        rt = self.rt
        width, height = max(1, self.content_size.width), self.content_size.height
        u1, u2 = rt.s1.usage, rt.s2.usage
        lines: list[Content] = []
        spacious, tall = height >= 20, height >= 30
        rule = Content.styled("─" * width, "$rule")

        def row(left: str, right: str = "", style: str = INK_SOFT, value: str = MUTED) -> None:
            lines.append(aligned(Content.styled(left, style), Content.styled(right, value), width))

        def divider() -> None:
            if tall:
                lines.extend((Content(""), rule, Content("")))
            else:
                lines.append(rule)

        # Put the latest decision where it stays visible even in a short terminal.
        took = self.history[-1][2] if self.history else None
        caption = "Last turn" if took is not None else "This turn"
        elapsed = f"{took:.1f}s" if took is not None else ""
        row(caption, elapsed, S_HEAD, INK_SOFT)
        if tall:
            lines.append(Content(""))
        if not self.moves:
            row("Choosing the next step…" if rt.phase == "working" else "Waiting for a request", style=MUTED)
        capacity = min(9, height // 4) if spacious else max(1, height - 8)
        shown = list(self.moves)[-capacity:]
        for i, item in enumerate(shown):
            move = item.action
            name = {"run": "Command", "ask": "Clarify", "done": "Finish"}.get(move, move.capitalize())
            tip = "╰" if i == len(shown) - 1 else "├"
            colour = GREEN if move == "done" else S1
            text = Content.assemble((clock(item.when) + "  ", MUTED), (tip + "─ ", FAINT), ("◆ ", colour), (name, INK))
            if self.demo:
                detail = {"open": "Read tests", "edit": "Ask System 2", "check": "Run tests", "done": "Report result"}
                score = Content.styled(detail.get(move, ""), S2 if move == "edit" else S1)
            elif item.reason:
                score = Content.styled(item.reason, INK_SOFT)
            elif item.fallback:
                score = Content.styled("fallback", AMBER)
            elif item.probability is None:
                score = Content.styled("rule", MUTED)
            else:
                score = Content.styled(f"{item.probability:.0%}", INK_SOFT)
            if text.cell_length + score.cell_length >= width:
                text = Content.assemble(("◆ ", colour), (name, INK))
            lines.append(aligned(text, score, width))
        # The demo has no token or latency rows, so its breakdown fits earlier.
        if self.generations and spacious and (self.demo or height >= 24):
            words = {"run": "command", "last": "review", "speak": "update", "ask": "question", "done": "summary"}
            summary = " · ".join(count(n, words.get(k, k)) for k, n in self.generations.items())
            lines.append(Content(""))
            if width >= len(summary) + 22:
                row("Generation requests", summary, MUTED, INK_SOFT)
            else:
                row("Generation requests", style=MUTED)
                row(summary)

        divider()
        if spacious:
            total = u1.requests + rt.s2.calls
            cap = rt.settings.max_requests
            row("Session", f"{total} / {cap} calls" if cap else count(total, "call"), S_HEAD, INK_SOFT)
            if total:
                # One cell per share of model requests, not per decision question or token.
                split = round(width * u1.requests / total)
                lines.append(Content.assemble(("━" * split, S1), ("━" * (width - split), S2)))
            if rt.settings.budget_usd is not None:
                spent = dollars(u1.cost_usd + u2.cost_usd, u1.unreported + rt.s2.incomplete)
                row("Budget", f"{spent} / ${rt.settings.budget_usd:g}")
            if tall:
                lines.append(Content(""))

        row("◆ System 1", count(u1.requests, "request"), S_S1, INK_SOFT)
        if self.demo:
            row("Chooses the next action", style=MUTED)
        else:
            row(rt.s1.name, f"threshold {rt.settings.threshold:.0%}")
            if spacious:
                row(f"{u1.input_tokens:,} tokens in", f"{u1.output_tokens:,} out", MUTED)
                detail = count(u1.failed, "failure") if u1.failed else count(u1.questions, "decision question")
                latency = f"{u1.total_ms / u1.asks:,.0f} ms avg" if u1.asks else ""
                row(detail, latency, AMBER if u1.failed else MUTED)
        if spacious:
            lines.append(Content(""))
        row("◇ System 2", count(rt.s2.calls, "generation"), S_S2, INK_SOFT)
        if self.demo:
            row("Writes the requested edit", style=MUTED)
        else:
            effort = rt.s2.effort or ("default" if rt.s2.thinking else "off")
            row(rt.s2.ref.split("/")[-1], f"effort {effort}")
            if spacious:
                row(f"{u2.input_tokens:,} tokens in", f"{u2.output_tokens:,} out", MUTED)
                if u2.cache_read_tokens:
                    row(f"{u2.cache_read_tokens:,} cached", style=MUTED)
            if rt.s2.incomplete or u1.unreported:
                row("* Partial cost   — Unavailable", style=AMBER)

        available = height - len(lines) - (4 if tall else 2)
        if len(self.history) > 1 and available >= 2:
            divider()
            row("Recent turns", "Click to jump", S_HEAD)
            for index, title, duration in list(self.history)[-available:]:
                self.targets[len(lines)] = index
                active = self.hovered == index
                prefix = "› " if active else "  "
                when = f"{duration:.1f}s" if duration is not None else "…"
                row(prefix + title, when, S_S1 if active else INK_SOFT)
        return Content("\n").join(line.truncate(width, ellipsis=True) for line in lines)
