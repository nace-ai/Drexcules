"""The terminal UI: three panes for the three things happening at once.

    conversation   you and the agent, and an input that never locks: write at any time
    System 2       the work: each generation, its tool calls running live, their output
    System 1       every decision as it is made: the moment, the choice, the probabilities

Everything on screen is drawn from the runtime's events; the runtime runs in the app's own event loop.
"""

from __future__ import annotations

import argparse
import time

from rich.markdown import Markdown
from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Footer, Input, Static

from callosum import __version__
from callosum.runtime import Runtime

S1_COLOR = "#a78bfa"
S2_COLOR = "#f5a524"
USER_COLOR = "#e5e7eb"
MUTED = "#6b7280"
OK = "#34d399"
BAD = "#f87171"
OPTION_COLORS = {
    "receipt": "#34d399",
    "compose": "#60a5fa",
    "as_expected": "#34d399",
    "answer": "#a78bfa",
    "edit": "#60a5fa",
    "check": "#22d3ee",
    "last": "#9ca3af",
    "speak": "#34d399",
    "ask": "#fbbf24",
    "wait": "#64748b",
    "done": "#a78bfa",
    "steer": "#fb923c",
    "fold": "#64748b",
    "reply": "#34d399",
    "stop": "#f87171",
    "background": "#22d3ee",
    "kill": "#f87171",
    "update": "#34d399",
    "routine": "#34d399",
    "risky": "#f87171",
    "run": "#34d399",
    "hold": "#f87171",
}
KIND_LABEL = {
    "receipt": "done (System 1's receipt)",
    "status": "status (System 1)",
    "answer": "answer",
    "edit": "edit",
    "run": "run",
    "last": "anything left?",
    "speak": "speak",
    "ask": "ask",
    "done": "done",
    "reply": "reply",
    "update": "update",
    "error": "error",
}
WORK_KINDS = ("edit", "run", "answer", "last")  # what System 2 writes with its tools on: shown as a step of the work
BAR = 28
THRESHOLDS = [0.5, 0.7, 0.9]


def color(option: str) -> str:
    return OPTION_COLORS.get(option, "#9ca3af")


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60:02d}:{s % 60:02d}"


def stacked(probs: dict[str, float], width: int = BAR) -> Text:
    """The whole distribution as one bar, each option in its own colour, widest first."""
    text = Text()
    items = sorted(probs.items(), key=lambda kv: -kv[1])
    used = 0
    for i, (k, v) in enumerate(items):
        n = width - used if i == len(items) - 1 else round(v * width)
        n = max(0, min(n, width - used))
        text.append("█" * n, style=color(k))
        used += n
    if used < width:
        text.append("░" * (width - used), style="#262a33")
    return text


class Bubble(Static):
    """One message in the conversation; agent messages stream in as System 2 writes them."""

    def __init__(self, who: str, kind: str, text: str = "") -> None:
        by_system1 = kind in ("receipt", "status")  # System 1 wrote it, not System 2
        super().__init__(classes=f"bubble {who}" + (" system1" if by_system1 else ""))
        self.who, self.kind, self.body = who, kind, text
        self.redraw()

    def redraw(self) -> None:
        if self.who == "user":
            head = Text("you", style=f"bold {USER_COLOR}")
        else:
            head = Text("callosum", style=f"bold {S1_COLOR if self.kind in ('receipt', 'status') else S2_COLOR}")
            head.append(
                f" · {KIND_LABEL.get(self.kind, self.kind)}", style=color(self.kind) if self.kind != "error" else BAD
            )
        from rich.console import Group

        body = Markdown(self.body or "…") if self.who != "user" else Text(self.body)
        self.update(Group(head, body))

    def add(self, text: str) -> None:
        self.body += text
        self.redraw()


class StepView(Static):
    """A System 2 work generation: its cue and what it wrote."""

    def __init__(self, kind: str, at: float) -> None:
        super().__init__(classes="step")
        self.kind, self.at, self.body, self.thinking = kind, at, "", False
        self.cancelled = self.done = False
        self.redraw()

    def redraw(self) -> None:
        t = Text()
        t.append(f"{clock(self.at)} ", style=MUTED)
        t.append(f" {KIND_LABEL.get(self.kind, self.kind)} ", style=f"bold #0e0f13 on {color(self.kind)}")
        t.append(" ")
        if self.cancelled:
            t.append("cancelled", style=f"italic {BAD}")
        elif self.body.strip():
            t.append(self.body.strip(), style="#d1d5db")
        elif self.done:
            t.append("(calls only)", style=MUTED)
        else:
            t.append("thinking…" if self.thinking else "writing…", style=f"italic {MUTED}")
        self.update(t)


class ToolView(Static):
    """A tool call, live: running time, the tail of its output, how it ended."""

    def __init__(self, event: dict) -> None:
        super().__init__(classes="tool")
        self.number, self.tool_name, self.summary = event["number"], event["name"], event["summary"]
        self.started = time.monotonic()
        self.status, self.ok, self.elapsed, self.detached = "running", True, 0.0, False
        self.output = ""
        if event.get("held"):
            self.status = "refused"
        self.redraw()

    def redraw(self) -> None:
        t = Text("    ")
        running = self.status == "running"
        elapsed = time.monotonic() - self.started if running else self.elapsed
        if running:
            spin = "◐◓◑◒"[int(time.monotonic() * 4) % 4]
            t.append(f"{spin} ", style=S2_COLOR if not self.detached else OPTION_COLORS["background"])
        elif self.status == "killed":
            t.append("■ ", style=BAD)
        elif self.status == "refused":
            t.append("⊘ ", style=BAD)
        else:
            t.append("✓ " if self.ok else "✗ ", style=OK if self.ok else BAD)
        t.append(f"{self.tool_name:<5} ", style="bold #e5e7eb")
        summary = self.summary.replace("\n", " ⏎ ")
        room = max(30, (self.size.width or 120) - 28)
        t.append(summary[:room] + ("…" if len(summary) > room else ""), style="#cbd5e1")
        tag = {
            "killed": "  killed by System 1" if "System 1" in self.output else "  stopped",
            "refused": "  held by System 1",
        }
        t.append(f"  {elapsed:.1f}s", style=MUTED)
        if self.detached:
            t.append("  ↷ background", style=OPTION_COLORS["background"])
        if self.status in tag:
            t.append(tag[self.status], style=BAD)
        if running and self.output.strip():
            for line in self.output.strip().splitlines()[-3:]:
                t.append(f"\n        │ {line[:120]}", style=MUTED)
        self.update(t)


class DecisionView(Static):
    def __init__(self, e: dict, at: float) -> None:
        super().__init__(classes="decision")
        t = Text()
        t.append(f"{clock(at)} ", style=MUTED)
        t.append(f"{e['name']:<5} ", style=f"bold {S1_COLOR}")
        action = e["action"]
        t.append(f"{action:<10} ", style=f"bold {color(action)}" if not e["fallback"] else f"italic {MUTED}")
        probs = e["probabilities"]
        if probs:
            t.append_text(stacked(probs))
            top = sorted(probs.items(), key=lambda kv: -kv[1])[:3]
            t.append("  " + "  ".join(f"{k} {v:.2f}" for k, v in top), style="#9ca3af")
        else:
            t.append("─" * BAR, style="#262a33")
            t.append("  no answer" if e.get("error") else "  no ask", style=MUTED)
        if e["fallback"] and probs:
            t.append("  ↺ unsure: fallback", style=MUTED)
        if e["latency_ms"]:
            t.append(f"  {e['latency_ms']:.0f}ms", style=MUTED)
        extra = e.get("extra") or {}
        if e["action"] == "done" and isinstance(finish := extra.get("finish"), dict) and finish:
            best = max(finish, key=lambda k: finish[k])
            t.append(f"  → {best} {finish[best]:.2f}", style=color(best))
        status = extra.get("status")
        if e["action"] in ("reply", "speak") and isinstance(status, float):
            t.append(f"  · status says it {status:.2f}", style=S1_COLOR)  # System 1 answers itself when sure
        t.append(f"\n      {' '.join(e['moment'].split())[:100]}", style="#4b5563")
        self.update(t)


class ScoutView(Static):
    """System 1 read the code before System 2's first step: what it judged, and what it showed System 2."""

    def __init__(self, e: dict, at: float) -> None:
        super().__init__(classes="decision")
        t = Text()
        t.append(f"{clock(at)} ", style=MUTED)
        t.append("read  ", style=f"bold {S1_COLOR}")
        if e.get("error") or not e["shown"]:
            t.append(e.get("error") or "nothing in the code looked involved", style=MUTED)
        else:
            t.append(f"judged {e['judged']} parts of {e['files']} files in {e['seconds']:.1f}s", style="#9ca3af")
            for c in e["shown"]:
                t.append(
                    f"\n      {c['p']:.2f} ", style=f"bold {OPTION_COLORS['as_expected'] if c['p'] >= 0.5 else MUTED}"
                )
                t.append(f"{c['path']}:{c['start']}-{c['end']} ", style="#9ca3af")
                t.append(c["name"][:60], style=MUTED)
        self.update(t)


class LookView(Static):
    """System 1 looked: for System 2 (its look call), or on its own at what a failure points at."""

    def __init__(self, e: dict, at: float) -> None:
        super().__init__(classes="decision")
        t = Text()
        t.append(f"{clock(at)} ", style=MUTED)
        t.append("look  ", style=f"bold {S1_COLOR}")
        who = "for System 2: " if e["by"] == "s2" else "its own: "
        t.append(who + (e.get("error") or e.get("what", ""))[:80], style="#9ca3af")
        for c in e["shown"]:
            t.append(f"\n      {c['path']}:{c['start']}-{c['end']} ", style="#9ca3af")
            t.append(c["name"][:60], style=MUTED)
        if not e["shown"] and not e.get("error"):
            t.append("\n      nothing found", style=MUTED)
        self.update(t)


class ForgetView(Static):
    """Past a prompt size, System 2's old reasoning and the outputs System 1 judged spent left its context."""

    def __init__(self, e: dict, at: float) -> None:
        super().__init__(classes="decision")
        t = Text()
        t.append(f"{clock(at)} ", style=MUTED)
        t.append("forgot ", style=f"bold {S1_COLOR}")
        t.append(
            f"{e['put_away']} of {e['judged']} old outputs and the reasoning of {e['reasoning_steps']} steps, "
            f"at {e['prompt_tokens']:,} tokens, in {e['seconds']:.1f}s",
            style="#9ca3af",
        )
        self.update(t)


class DocScoutView(Static):
    """System 1 searched the folder's documents before System 2's first step (or again, as the index grew)."""

    def __init__(self, e: dict, at: float) -> None:
        super().__init__(classes="decision")
        t = Text()
        t.append(f"{clock(at)} ", style=MUTED)
        t.append("docs again  " if e.get("again") else "docs  ", style=f"bold {S1_COLOR}")
        if e.get("error") or not e["shown"]:
            t.append(e.get("error") or f"nothing{' new' if e.get('again') else ''} looked needed", style=MUTED)
        else:
            index = "all read" if e["done"] else f"{e['read']}/{e['listed']} read so far"
            t.append(f"judged {e['judged']} passages in {e['seconds']:.1f}s ({index})", style="#9ca3af")
            for c in e["shown"]:
                t.append(
                    f"\n      {c['p']:.2f} ", style=f"bold {OPTION_COLORS['as_expected'] if c['p'] >= 0.5 else MUTED}"
                )
                t.append(f"{c['path']}{f' p{c["page"]}' if c.get('page') else ''} ", style="#9ca3af")
                t.append((c["title"] or "not read whole yet")[:60], style=MUTED)
        self.update(t)


class CallosumApp(App):
    CSS_PATH = "styles.tcss"
    TITLE = "callosum"
    BINDINGS = [
        Binding("escape", "stop", "stop the work"),
        Binding("ctrl+t", "threshold", "System 1's threshold"),
        Binding("ctrl+c", "quit", "quit", priority=True),
    ]

    def __init__(self, args: argparse.Namespace, runtime: Runtime | None = None) -> None:
        super().__init__()
        self.args = args
        self.runtime = runtime
        self.steps: dict[str, StepView] = {}
        self.bubbles: dict[str, Bubble] = {}
        self.tools: dict[str, ToolView] = {}
        self.phase = "idle"
        self.started = time.monotonic()
        self.stats: dict = {}

    def compose(self) -> ComposeResult:
        yield Static(id="header")
        with Horizontal(id="body"):
            with Vertical(id="left"):
                yield Static(
                    Text.assemble(("CONVERSATION", "bold"), ("  you can write at any time", MUTED)), classes="title"
                )
                yield VerticalScroll(id="conversation")
                yield Input(placeholder="› write to the agent, any time (esc stops the work)", id="input")
            with Vertical(id="right"):
                yield Static(
                    Text.assemble(("SYSTEM 2", f"bold {S2_COLOR}"), ("  generates: the work", MUTED)), classes="title"
                )
                yield VerticalScroll(id="work")
                yield Static(
                    Text.assemble(("SYSTEM 1", f"bold {S1_COLOR}"), ("  decides: every move, live", MUTED)),
                    classes="title",
                )
                yield VerticalScroll(id="decisions")
        yield Footer()

    def on_mount(self) -> None:
        if self.runtime is None:
            from callosum.cli import build

            self.runtime = build(self.args, self.runtime_event)
        else:
            self.runtime._emit = self.runtime_event
        self.runtime.start()
        self.set_interval(0.25, self.tick)
        self.query_one("#input", Input).focus()
        self.draw_header()
        if self.args.prompt:
            self.runtime.say(self.args.prompt)

    def at(self) -> float:
        return time.monotonic() - self.started

    # ------------------------------------------------------------------ input
    @on(Input.Submitted, "#input")
    def submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        event.input.value = ""
        if not text:
            return
        if text.startswith("/threshold"):
            try:
                self.set_threshold(float(text.split()[1]))
            except (IndexError, ValueError):
                self.notify("usage: /threshold 0.6")
            return
        assert self.runtime is not None
        self.runtime.say(text)

    def action_stop(self) -> None:
        if self.runtime:
            self.runtime.interrupt()

    def action_threshold(self) -> None:
        assert self.runtime is not None
        now = self.runtime.settings.threshold
        nxt = next((t for t in THRESHOLDS if t > now + 1e-9), THRESHOLDS[0])
        self.set_threshold(nxt)

    def set_threshold(self, value: float) -> None:
        assert self.runtime is not None
        self.runtime.settings.threshold = value
        self.notify(f"System 1 decides when it is at least {value:.0%} sure")
        self.draw_header()

    # ------------------------------------------------------------------ drawing
    def draw_header(self) -> None:
        rt = self.runtime
        t = Text()
        t.append(" ◖", style=S2_COLOR)
        t.append("◗ ", style=S1_COLOR)
        t.append("callosum", style="bold #f3f4f6")
        t.append(f" {__version__}", style=MUTED)
        if rt is not None:
            t.append("   S2 ", style=MUTED)
            t.append(rt.s2.ref, style=S2_COLOR)
            t.append("   S1 ", style=MUTED)
            t.append(rt.s1.name, style=S1_COLOR)
            θ = rt.settings.threshold
            t.append("   θ ", style=MUTED)
            t.append(f"{θ:.2f}", style="#e5e7eb")
            phase = {
                "idle": ("idle", MUTED),
                "working": ("working", OK),
                "waiting": ("waiting on a job", "#22d3ee"),
                "asking": ("waiting for you", "#fbbf24"),
            }.get(rt.phase, (rt.phase, MUTED))
            s2 = rt.s2.usage
            t.append("    ● ", style=phase[1])
            t.append(phase[0], style=phase[1])
            t.append(f"   S2 {rt.s2.calls} calls ${s2.cost_usd:.4f}   S1 {rt.s1.usage.asks} asks", style=MUTED)
        self.query_one("#header", Static).update(t)

    def tick(self) -> None:
        for view in self.tools.values():
            if view.status == "running":
                view.redraw()
        self.draw_header()

    def scroll(self, pane: str) -> None:
        container = self.query_one(pane, VerticalScroll)
        if container.max_scroll_y - container.scroll_y < 6 or True:
            container.scroll_end(animate=False)

    def mount_in(self, pane: str, widget: Static) -> None:
        self.query_one(pane, VerticalScroll).mount(widget)
        self.call_after_refresh(self.scroll, pane)

    def runtime_event(self, e: dict) -> None:
        t = e["type"]
        if t == "user":
            self.mount_in("#conversation", Bubble("user", "user", e["text"]))
        elif t == "decision":
            self.mount_in("#decisions", DecisionView(e, self.at()))
        elif t == "scout":
            self.mount_in("#decisions", ScoutView(e, self.at()))
        elif t == "look":
            self.mount_in("#decisions", LookView(e, self.at()))
        elif t == "doc_scout":
            self.mount_in("#decisions", DocScoutView(e, self.at()))
        elif t == "forget":
            self.mount_in("#decisions", ForgetView(e, self.at()))
        elif t == "indexing" and (e.get("finished") or e.get("error")):
            took = f"{e.get('total')} files in {(e.get('duration_ms') or 0) / 1000:.1f}s"
            self.notify(f"code index: {e.get('error') or took}", timeout=4)
        elif t in ("index_start", "index_done"):
            what = f"indexing the documents in {e['folder']}" if t == "index_start" else e["line"] or "index stopped"
            self.notify(what if not e.get("killed") else f"index stopped: {e['killed']}", timeout=4)
        elif t == "s2_start":
            if e["kind"] in WORK_KINDS:
                view = StepView(e["kind"], self.at())
                self.steps[e["id"]] = view
                self.mount_in("#work", view)
            else:
                bubble = Bubble("agent", e["kind"])
                self.bubbles[e["id"]] = bubble
                self.mount_in("#conversation", bubble)
        elif t == "s2_text":
            if (view := self.steps.get(e["id"])) is not None:
                view.body += e["text"]
                view.redraw()
            elif (bubble := self.bubbles.get(e["id"])) is not None:
                bubble.add(e["text"])
                self.scroll("#conversation")
        elif t == "s2_reasoning":
            if (view := self.steps.get(e["id"])) is not None and not view.thinking:
                view.thinking = True
                view.redraw()
        elif t == "s2_done":
            if (view := self.steps.get(e["id"])) is not None:
                view.body = e["text"] if e["calls"] else ""
                view.done = True
                view.redraw()
                if not e["calls"] and e["text"].strip():
                    view.display = False  # a text-only step is a message: it shows in the conversation
            if (bubble := self.bubbles.get(e["id"])) is not None:
                bubble.body = e["text"] or ("(no answer)" if not e["error"] else f"error: {e['error']}")
                bubble.redraw()
        elif t == "s2_cancelled":
            if (view := self.steps.get(e["id"])) is not None:
                view.cancelled = True
                view.redraw()
            if (bubble := self.bubbles.get(e["id"])) is not None:
                bubble.body += " *(cancelled)*"
                bubble.redraw()
        elif t == "agent":
            if e.get("receipt"):  # System 1 ended the work itself: no System 2 stream carried it
                self.mount_in("#conversation", Bubble("agent", "receipt", e["text"]))
            elif e.get("status"):  # System 1 told the user where the work stands: no System 2 stream either
                self.mount_in("#conversation", Bubble("agent", "status", e["text"]))
            elif e["kind"] in (*WORK_KINDS, "error"):  # a work step that only wrote: its answer to the user
                kind = "error" if e["kind"] == "error" else "answer"
                self.mount_in("#conversation", Bubble("agent", kind, e["text"]))
        elif t == "tool_start":
            view = ToolView(e)
            self.tools[e["id"]] = view
            self.mount_in("#work", view)
        elif t == "tool_output":
            if (view := self.tools.get(e["id"])) is not None:
                view.output = (view.output + e["text"])[-4000:]
        elif t == "tool_done":
            if (view := self.tools.get(e["id"])) is not None:
                view.status, view.ok, view.elapsed = e["status"], e["ok"], e["elapsed"]
                if e["status"] == "killed":
                    view.output = e["content"]
                view.redraw()
        elif t == "tool_detached":
            if (view := self.tools.get(e["id"])) is not None:
                view.detached = True
                view.redraw()
        elif t == "finished":
            note = Text(
                f"── {'stopped' if e['stopped'] else 'finished'} · {e['steps']} steps · {e['elapsed']:.0f}s · "
                f"S2 ${e['s2_cost_usd']:.4f} · S1 {e['s1_asks']} asks",
                style=MUTED,
            )
            self.mount_in("#work", Static(note, classes="finished"))
        elif t == "error":
            self.mount_in("#conversation", Bubble("agent", "error", e["text"]))
        self.draw_header()

    async def on_unmount(self) -> None:
        if self.runtime:
            await self.runtime.close()
