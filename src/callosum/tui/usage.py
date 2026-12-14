"""A local view of both systems' session counters, including retries and partial prices."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual import events, on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.screen import ModalScreen
from textual.widgets import Static

from callosum.terminal import count
from callosum.tui.overview import aligned
from callosum.tui.theme import AMBER, FAINT, INK_SOFT, MUTED, S_HEAD, S_S1, S_S2

if TYPE_CHECKING:
    from callosum.runtime import Runtime


def dollars(value: float, partial: int = 0) -> str:
    if partial and not value:
        return "—"
    amount = "<$0.000001" if 0 < value < 0.000001 else f"${value:,.6f}"
    return amount + ("*" if partial else "")


def usage_view(rt: Runtime, width: int, demo: bool) -> Content:
    stats = rt.stats()
    limit, budget = rt.settings.max_requests, rt.settings.budget_usd
    requests = stats["model_requests"]
    spent = stats["cost_usd"]
    partial = stats["cost_incomplete"]
    lines: list[Content] = []
    rule = Content.styled("─" * width, FAINT)

    def total(title: str, text: str, warn: bool) -> None:
        label = Content.styled(title, INK_SOFT)
        value = Content.styled(text, AMBER if warn else S_HEAD)
        if label.cell_length + value.cell_length + 1 <= width:
            lines.append(aligned(label, value, width))
        else:
            lines.extend([label, value])

    total("Requests", f"{requests:,}" + (f" / {limit:,}" if limit else ""), bool(limit and requests >= limit))
    amount = dollars(spent, partial)
    if budget is not None:
        amount += f" / ${budget:.2f}" if round(budget, 2) == budget else f" / ${budget:g}"
    total("Est. cost", amount, bool(partial) or (budget is not None and spent >= budget))
    if partial and not demo:
        lines.append(Content.styled("* Partial cost   — Unavailable", AMBER))
    lines.append(rule)
    rows = [
        ("Requests", f"{stats['s1_requests']:,}", f"{stats['s2_calls']:,}"),
        ("Input tokens", f"{stats['s1_input_tokens']:,}", f"{stats['s2_input_tokens']:,}"),
        ("Output tokens", f"{stats['s1_output_tokens']:,}", f"{stats['s2_output_tokens']:,}"),
        (
            "Est. cost",
            dollars(stats["s1_cost_usd"], stats["s1_unreported"]),
            dollars(stats["s2_cost_usd"], stats["s2_incomplete"]),
        ),
    ]
    columns = (("◆ System 1", S_S1), ("◇ System 2", S_S2))
    size = min(18, (width - 13) // 2)
    if size > max(10, max(len(value) for row in rows for value in row[1:])):
        pad = width - size * 2
        lines.append(
            Content.assemble(
                ("By system".ljust(pad), MUTED),
                *((title.rjust(size), style) for title, style in columns),
            )
        )
        for label, one, two in rows:
            lines.append(Content.assemble((label.ljust(pad), MUTED), (one.rjust(size) + two.rjust(size), INK_SOFT)))
    else:
        for i, (title, style) in enumerate(columns, 1):
            lines.append(Content.styled(title, style))
            for row in rows:
                total(row[0], row[i], False)
    lines.append(rule)
    if demo:
        lines.append(Content.styled("Scripted models · No API charges", MUTED))
    else:
        s1 = count(stats["s1_questions"], "decision question")
        if limited := stats["s1_rate_limited"]:
            s1 += " · " + count(limited, "rate limit")
        lines.append(Content.assemble(("◆ ", S_S1), (s1, INK_SOFT)))
        lines.append(
            Content.assemble(
                ("◇ ", S_S2),
                (
                    f"Cache · {stats['s2_cache_read_tokens']:,} read · {stats['s2_cache_write_tokens']:,} written",
                    INK_SOFT,
                ),
            )
        )
        lines.append(Content.styled("Cache tokens are included in input.", MUTED))
        if rt.phase in ("working", "waiting"):
            lines.append(Content.styled("In-flight usage may arrive later.", MUTED))
    return Content("\n").join(lines)


class SessionUsage(ModalScreen[None]):
    BINDINGS = [Binding("escape", "dismiss", "Close")]

    def __init__(self, rt: Runtime, demo: bool):
        super().__init__()
        self.runtime = rt
        self.demo = demo
        self.previous = None

    def compose(self) -> ComposeResult:
        with Vertical(id="usage"):
            with Horizontal(id="usage-header"):
                yield Static("Session usage", id="usage-title")
                yield Static("Esc  Close", id="usage-close")
            with VerticalScroll(id="usage-scroll"):
                yield Static(id="usage-data")

    def on_mount(self) -> None:
        self.query_one(VerticalScroll).focus()
        self.refresh_data()
        self.set_interval(0.5, self.refresh_data)

    def on_resize(self) -> None:
        if self.is_mounted:
            self.call_after_refresh(self.refresh_data)

    def refresh_data(self) -> None:
        view = self.query_one("#usage-data", Static)
        text = usage_view(self.runtime, max(1, view.content_size.width), self.demo)
        if self.previous != text:
            self.previous = text
            view.update(text)

    @on(events.Click, "#usage-close")
    def close_usage(self) -> None:
        self.dismiss()
