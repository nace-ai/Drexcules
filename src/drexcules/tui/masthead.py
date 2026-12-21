"""The start screen. One hero in one lion's pelt, two systems."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.content import Content
from textual.widgets import Static

from drexcules import __version__
from drexcules.tui.lion import STEPS, mark
from drexcules.tui.overview import STARTERS, aligned
from drexcules.tui.theme import INK, INK_SOFT, MUTED, S1, S2, S_HEAD, S_KEY, S_S1, S_S2
from drexcules.tui.wordmark import HEIGHT, LARGE, SMALL, wordmark

if TYPE_CHECKING:
    from drexcules.runtime import Runtime

DESCRIPTIONS = {
    "Explore": "Trace the entry point",
    "Review": "Check uncommitted changes",
    "Repair": "Fix the first failing test",
}


@dataclass(frozen=True)
class Layout:
    icon: int
    rows: int
    body: int
    title: int
    gap: int
    detailed: bool
    spaced: bool
    padded: bool
    stacked: bool
    tagline: bool
    boxed: bool
    compact: bool
    starters: bool

    @property
    def main_height(self) -> int:
        """Account for the heading, model lines and starter rows with their borders and spacing."""
        heading = 0 if self.stacked else 1 + int(not self.compact)
        models = 2 + 2 * self.detailed + self.spaced
        buttons = 3 if self.compact else 5 + self.padded
        return heading + models + (buttons if self.starters else 0)


@lru_cache(maxsize=16)
def layout(width: int, height: int) -> Layout:
    """Fit the header into the space above the prompt, including multi-line drafts and the slash menu."""
    room = max(1, width - 4)
    gap = 4 if room >= 82 else 2
    tagline = room >= LARGE and height >= 21
    if room >= LARGE and height >= 18:
        title, banner = LARGE, HEIGHT + (2 if tagline else 1)
    elif room >= SMALL and height >= 15:
        title, banner = SMALL, 4
    else:
        title, banner = min(room, 11), 0
    boxed = title == LARGE and height >= 26 and room >= 95
    available = room - (6 if boxed else 0)
    target = round(available * 0.405) if banner else available // 3
    # Let the title breathe even on a standard 80 by 24 screen.
    rows = height - banner - (4 if boxed else 0) - (2 if banner else 0)
    min_body = 48 if available >= 74 else 26
    icon = min(50, target, int(rows * 2.5), available - gap - min_body)
    icon -= icon % 2
    if icon < 14:
        icon = gap = 0
    body = min(72 if banner else SMALL, available - icon - gap)
    detailed = bool(banner) or (body >= 32 and height >= 12)
    spaced = title == LARGE and height >= 19
    return Layout(
        icon=icon,
        rows=round(icon * 0.4),
        body=body,
        title=title,
        gap=gap,
        detailed=detailed,
        spaced=spaced,
        padded=spaced and height >= 20,
        stacked=bool(banner),
        tagline=tagline,
        boxed=boxed,
        compact=height < 11,
        starters=height >= 6,
    )


def role(rt: Runtime, system: int, design: Layout) -> Content:
    """Render real session settings. Clip long model IDs on cell boundaries."""
    one = system == 1
    colour = S_S1 if one else S_S2
    title = f"System {system}" if design.body >= 32 else f"S{system}"
    icon = "◆" if one else "◇"
    model = rt.s1.name if one else rt.s2.ref.rsplit("/", 1)[-1]
    setting = (
        f"threshold {rt.settings.threshold:.0%}"
        if one
        else "effort " + (rt.s2.effort or ("default" if rt.s2.thinking else "off"))
    )
    left = Content.assemble((f"{icon} {title}  ", colour), (model, INK))
    right = Content.assemble((setting + "  " if design.body >= 48 else "", MUTED), ("›", colour))
    line = aligned(left, right, design.body)
    if not design.detailed:
        return line
    if rt.settings.inspect:
        detail = "Finds local evidence" if one else "Answers from files in view"
    elif design.body >= 48:
        detail = (
            "Runs the loop, finds code and verifies changes" if one else "Writes code, commands and answers on demand"
        )
    else:
        detail = "Runs the loop" if one else "Writes code and answers"
        if one and design.body >= 34:
            detail += " and checks results"
    return line + Content.styled("\n  " + detail, INK_SOFT)


def example(i: int, name: str, width: int) -> Content:
    text = Content.assemble((f"F{i + 4}", S_KEY), ("   " + name, S_HEAD))
    note = DESCRIPTIONS[name]
    if width >= 16 + max(map(len, DESCRIPTIONS.values())):
        text += Content.styled(" " * (10 - len(name)) + note, MUTED)
    return text.truncate(width, ellipsis=True)


class Masthead(Vertical):
    def __init__(self) -> None:
        super().__init__(id="status")
        self.shown: dict[str, object] = {}
        self.monochrome = bool(os.environ.get("NO_COLOR"))

    def compose(self) -> ComposeResult:
        yield Static(id="mast-banner")
        with Horizontal(id="mast-content"):
            yield Static(id="mast-mark")
            with Vertical(id="mast-main"):
                yield Static(id="mast-name")
                with Vertical(id="mast-table"):
                    for i in (1, 2):
                        yield Static(id=f"choose-{i}", classes="model-choice")
                with Vertical(id="starters"):
                    for i in range(len(STARTERS)):
                        yield Static(id=f"starter-{i}", classes="starter")

    def show(self, rt: Runtime, step: int, working: str) -> None:
        box = self.parent.content_size
        if not box.width or not box.height:
            return
        design = layout(box.width, box.height)
        dark = self.app.current_theme.dark
        if self.shown.get("layout") != design:
            self.shown["layout"] = design
            self.styles.width = max(design.title, design.icon + design.gap + design.body + (6 if design.boxed else 0))
            self.set_class(design.boxed, "-boxed")
            box_title = Content.assemble((" ◆ ", S1), ("Drexcules ", S_HEAD), (f"v{__version__} ", MUTED))
            self.query_one("#mast-content").border_title = box_title if design.boxed else None
            self.query_one("#mast-banner").display = design.stacked
            self.query_one("#mast-name").display = not design.stacked
            offset = design.rows - design.main_height
            art = self.query_one("#mast-mark")
            art.styles.margin = (max(0, -offset) // 2, 0, 0, 0)
            art.styles.width = design.icon
            main = self.query_one("#mast-main")
            main.styles.width = design.body
            main.styles.margin = (max(0, offset) // 2, 0, 0, design.gap)
            self.set_class(design.spaced, "-spaced")
            self.set_class(design.padded, "-padded")
            self.set_class(design.compact, "-compressed")
            self.set_class(not design.starters, "-no-starters")
            for i, name in enumerate(STARTERS):
                self.query_one(f"#starter-{i}", Static).update(example(i, name, design.body))
        if self.monochrome or self.app.animation_level != "full":
            working = ""
        elif not working and step < STEPS // 2:
            # One short sweep when the session opens. No animation while waiting for input.
            working = "12"
            step *= 2
        phase = step % STEPS if working else 0
        frame = (design.icon, design.rows, dark, phase, working)
        if self.shown.get("mark") != frame:
            self.shown["mark"] = frame
            self.query_one("#mast-mark", Static).update(Content("\n").join(mark(*frame)))
        flash = phase if working and phase * 5 < design.title + 12 else -1
        title = (design.title, dark, flash, self.monochrome)
        heading = (title, design.stacked, design.tagline, design.boxed)
        if self.shown.get("name") != heading:
            self.shown["name"] = heading
            banner = Content("\n").join(wordmark(*title))
            if design.tagline:
                banner += Content.assemble(
                    ("\n◆ ", S1), ("Drex owns the loop", S_S1), ("   ◇ ", S2), ("Your LLM writes on demand", MUTED)
                )
            self.query_one("#mast-banner" if design.stacked else "#mast-name", Static).update(banner)
        settings = (
            design,
            rt.settings.inspect,
            rt.s1.name,
            rt.settings.threshold,
            rt.s2.ref,
            rt.s2.thinking,
            rt.s2.effort,
        )
        if self.shown.get("settings") == settings:
            return
        self.shown["settings"] = settings
        for system in (1, 2):
            selector = f"#choose-{system}"
            row = role(rt, system, design)
            if self.shown.get(selector) != row:
                self.shown[selector] = row
                self.query_one(selector, Static).update(row)
