"""Compact session chrome and a live, bounded view of the controller's decisions."""

from __future__ import annotations

from collections import Counter, deque
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from rich.cells import cell_len
from textual.content import Content
from textual.widgets import Static

from drexon import __version__
from drexon.state import clock
from drexon.terminal import count, price_label
from drexon.tui.theme import AMBER, FAINT, GREEN, INK, INK_SOFT, MUTED, S1, S2, S_HEAD, S_KEY, S_S1, S_S2

if TYPE_CHECKING:
    from drexon.runtime import Runtime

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


def identity(rt: Runtime, width: int, *, demo: bool, phase: str, duration: int, active: bool) -> Content:
    """A project identifier, session state and cost. Never put a full journal path in the title."""
    folder = str(rt.cwd)
    home = str(Path.home())
    if folder.startswith(home + "/") or folder == home:
        folder = "~" + folder[len(home) :]
    if cell_len(folder) > width // 3:
        folder = rt.cwd.name or folder
    brand = Content.assemble(("◢", S1), ("◤ ", S2), ("DREX", S_HEAD), ("ON", S_S1))
    if rt.settings.inspect:
        brand += Content.styled("  Inspect", S_S1)
    elif width >= 75 and not demo:
        brand += Content.styled(f" {__version__}", MUTED)
    if demo:
        brand += Content.assemble(("  /  ", FAINT), ("Offline demo", S_S1))
    elif width > 40:
        brand += Content.assemble(("  /  ", FAINT), (folder, INK_SOFT))
    label, colour = {
        "idle": ("Ready", GREEN),
        "working": ("Working", S1),
        "waiting": ("Waiting", AMBER),
        "asking": ("Your turn", AMBER),
    }.get(phase, (phase.capitalize(), INK_SOFT))
    right = Content.assemble(("● ", colour), (label, INK_SOFT))
    if active and width >= 53:
        right += Content.styled(f"   {clock(duration)}", INK_SOFT)
    cost = rt.s1.usage.cost_usd + rt.s2.usage.cost_usd
    price = price_label(cost, rt.s1.usage.unreported + rt.s2.incomplete)
    if not demo:
        if (cap := rt.settings.budget_usd) is not None:
            price = f"{price or '$0'} / ${cap:g}"
        if price and width >= 72:
            right += Content.styled(f"   {price}", AMBER if cap is not None and cost >= cap else MUTED)
        if (limit := rt.settings.max_requests) and width >= 72 and width - right.cell_length >= 42:
            used = rt.s1.usage.requests + rt.s2.calls
            right += Content.styled(f"   {used}/{limit} calls", AMBER if used >= limit else MUTED)
    if demo and width >= 72:
        right = Content.styled("Scripted models   ", MUTED) + right
    return aligned(brand, right, width)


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
        item = Content.assemble((f" {key} ", S_KEY), (f" {name}", MUTED))
        if sum(part.cell_length + 3 for part in visible) + item.cell_length <= width:
            visible.append(item)
    return Content("   ").join(visible)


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

    def __init__(self, *, demo: bool = False) -> None:
        super().__init__(id="overview")
        self.demo = demo
        self.moves: deque[Move] = deque(maxlen=40)
        self.generations: Counter[str] = Counter()
        self.rt: Runtime | None = None
        self.shown: tuple = ()

    def reset(self) -> None:
        self.moves.clear()
        self.generations.clear()
        self.shown = ()
        self.refresh()

    def add(self, event: dict) -> None:
        kind = event["type"]
        if kind == "user":
            self.reset()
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
            rt.s2.usage.input_tokens,
            rt.s2.usage.output_tokens,
        )
        if self.shown != current:
            self.shown = current
            self.refresh()

    def render(self) -> Content:
        if self.rt is None:
            return Content("")
        rt, width, height = self.rt, max(1, self.content_size.width), self.content_size.height
        lines: list[Content] = []
        rule = Content.styled("─" * width, FAINT)

        def section(title: str, style: str, metric: str) -> None:
            lines.append(aligned(Content.styled(title, style), Content.styled(metric, INK_SOFT), width))

        def model(name: str, setting: str) -> None:
            lines.append(aligned(Content.styled(name, INK_SOFT), Content.styled(setting, MUTED), width))

        def label(t: str) -> Content:
            return Content.styled(t, f"bold {MUTED}")

        spacious = height >= 20
        separator = [Content(""), rule, Content("")] if spacious else [rule]
        u1, u2 = rt.s1.usage, rt.s2.usage
        if rt.settings.max_requests:
            model("Model requests", f"{u1.requests + rt.s2.calls} / {rt.settings.max_requests}")
        if rt.settings.budget_usd is not None:
            spent = u1.cost_usd + u2.cost_usd
            label_usd = price_label(spent, u1.unreported + rt.s2.incomplete)
            model("Budget", f"{label_usd or '$0'} / ${rt.settings.budget_usd:g}")
        if rt.settings.max_requests or rt.settings.budget_usd is not None:
            lines.append(rule)
        section("◆ System 1", S_S1, count(u1.requests, "request"))
        if self.demo:
            lines.append(Content.styled("Chooses the next action", MUTED))
        else:
            model(rt.s1.name, f"threshold {rt.settings.threshold:.0%}")
            if spacious and u1.asks:
                latency = f"{u1.total_ms / u1.asks:.0f} ms avg"
                metric = count(u1.failed, "failure") if u1.failed else f"{u1.input_tokens:,} tokens in"
                model(metric, latency)
            if height >= 24 and u1.requests:
                model(
                    f"{u1.asks} answered",
                    price_label(u1.cost_usd, u1.unreported),
                )
        lines.extend(separator)
        section("◇ System 2", S_S2, count(rt.s2.calls, "generation"))
        if self.demo:
            lines.append(Content.styled("Writes the requested edit", MUTED))
        else:
            effort = rt.s2.effort or ("default" if rt.s2.thinking else "off")
            model(rt.s2.ref.split("/")[-1], f"effort {effort}")
            if spacious and (u2.input_tokens or u2.output_tokens):
                model(f"{u2.input_tokens:,} tokens in", f"{u2.output_tokens:,} out")
            if height >= 24 and rt.s2.calls:
                model(f"{u2.cache_read_tokens:,} cached", price_label(u2.cost_usd, rt.s2.incomplete))
        lines.extend(separator)
        lines.append(label("Latest moves"))
        if spacious:
            lines.append(Content(""))
        available = max(1, height - len(lines))
        if not self.moves:
            lines.append(Content.styled("Waiting for a request", MUTED))
        for item in list(self.moves)[-available:]:
            move, probability = item.action, item.probability
            name = {"run": "Command", "ask": "Clarify", "done": "Finish"}.get(move, move.capitalize())
            text = Content.assemble((clock(item.when) + "  ", MUTED), (name, INK))
            if self.demo:
                detail = {"open": "Read tests", "edit": "Ask System 2", "check": "Run tests", "done": "Report result"}
                score = Content.styled(detail.get(move, ""), S2 if move == "edit" else S1)
            elif item.reason:
                score = Content.styled(item.reason, INK_SOFT)
            elif item.fallback:
                score = Content.styled("fallback", AMBER)
            elif probability is None:
                score = Content.styled("rule", MUTED)
            else:
                length = min(10, max(0, width - 23))
                size = round(probability * length)
                score = Content.assemble(
                    ("━" * size, S1), ("─" * (length - size), FAINT), (f" {probability:>4.0%}", INK_SOFT)
                )
            lines.append(aligned(text, score, width))
        if self.generations and len(lines) + 3 < height:
            words = {"run": "command", "last": "review", "speak": "update", "ask": "question", "done": "summary"}
            labels = [count(n, words.get(k, k)) for k, n in self.generations.items()]
            lines.extend([Content(""), label("Generation requests this turn"), Content.styled(" · ".join(labels), S2)])
        return Content("\n").join(line.truncate(width, ellipsis=True) for line in lines)
