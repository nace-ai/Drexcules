"""The masthead: the mark, the name, and a table of the two systems.

The mark is two squares linked as a chain's links are, each over the other at one crossing: the session's two
systems, System 2 in the accent and System 1 in steel gray, held together. It stands still while the session is idle;
while the work runs, a light turns round each square, the two in opposite directions, each in the other's colour. It
is drawn as
intern's marks are (`tui/widgets.py` on intern's brand refresh): whole pixels, two to a cell, one over the other.
"""

from __future__ import annotations

import functools
import math

from textual.content import Content
from textual.widgets import Static

from callosum import __version__
from callosum.tui.theme import DARK, LIGHT, MUTED, S_BOX, S_BOX_MUTED, S_BRAND_BOLD, S_HEAD

Part = tuple[str, str]

GRID = (
    ".AAAAAAAAAAAAA..........",
    "AAAAAAAAAAAAAAA.........",
    "AA...........AA.........",
    "AA........BB.AA.BBBBBBB.",
    "AA.......BBB.AA.BBBBBBBB",
    "AA.......BB..AA.......BB",
    "AA.......BB..AA.......BB",
    "AAAAAAAA.BB.AAA.......BB",
    ".AAAAAAA.BB.AA........BB",
    ".........BB...........BB",
    ".........BBBBBBBBBBBBBBB",
    "..........BBBBBBBBBBBBB.",
)
"""The mark, a pixel a character: `A` System 2's square, `B` System 1's, `.` the page. Where they cross, the one
under is cut a pixel either side of the one over: A over B at the top right, B over A at the bottom left."""
MARK_COLUMNS = len(GRID[0])
SQUARES = {
    letter: [(x, y) for y, row in enumerate(GRID) for x, cell in enumerate(row) if cell == letter] for letter in "AB"
}
CENTRES = {
    letter: (
        (min(x for x, _ in cells) + max(x for x, _ in cells)) / 2,
        (min(y for _, y in cells) + max(y for _, y in cells)) / 2,
    )
    for letter, cells in SQUARES.items()
}
STEPS = 12
"""The steps of one turn of the light round a square."""
REACH = math.pi / 6
"""Half the arc of a square the light covers, seen from its centre."""
TURNS = {"A": (1, 0.0), "B": (-1, math.pi)}
"""Each square's light: its direction (1 clockwise on the screen) and where it starts."""
COLOURS = {
    False: {"A": "#1f5fd1", "B": "#7d8794"},
    True: {"A": "#5aa2ff", "B": "#7f8a98"},
}
"""The squares' colours in the light and the dark: each theme's accent and a steel gray; each one's light is the
other's."""

LABEL_WIDTH = 10
PIPS = ("▰", "▱")


def merged(cells: list[Part]) -> list[Part]:
    """Cells of (text, style) as parts, neighbours in one style joined."""
    parts: list[Part] = []
    for text, style in cells:
        if parts and parts[-1][1] == style:
            parts[-1] = (parts[-1][0] + text, style)
        else:
            parts.append((text, style))
    return parts


def pixels(grid: list[list[str]], page: str) -> list[Content]:
    """A grid of pixel colours (`""` where the page shows) as rows of cells, two pixels to a cell: the upper is the
    cell's background, the lower a lower half block on it (never an upper one: macOS Terminal starts those short of
    the cell's top)."""
    rows = []
    for upper, lower in zip(grid[::2], grid[1::2], strict=True):
        cells: list[Part] = []
        for top, bottom in zip(upper, lower, strict=True):
            if top == bottom:
                cells.append((" ", f"on {top}" if top else ""))
            else:
                cells.append(("▄", f"{bottom or page} on {top}" if top else bottom))
        rows.append(Content.assemble(*merged(cells)))
    return rows


@functools.cache
def mark(signal: int = -1, dark: bool = False) -> tuple[Content, ...]:
    """The mark, one `Content` per row: `signal`, a step of `STEPS`, where the lights are on their turns (none below
    0, as while the session is idle)."""
    c = COLOURS[dark]
    grid = [[c.get(cell, "") for cell in row] for row in GRID]
    if signal >= 0:
        for letter, (direction, start) in TURNS.items():
            at = start + direction * 2 * math.pi * (signal % STEPS) / STEPS
            cx, cy = CENTRES[letter]
            other = c["B" if letter == "A" else "A"]
            for x, y in SQUARES[letter]:
                if abs((math.atan2(y - cy, x - cx) - at + math.pi) % (2 * math.pi) - math.pi) < REACH:
                    grid[y][x] = other
    return tuple(pixels(grid, (DARK if dark else LIGHT)["card"]))


def pips(level: str | None, levels: tuple[str, ...]) -> str:
    if level not in levels:
        return ""
    lit = levels.index(level) + 1
    return PIPS[0] * lit + PIPS[1] * (len(levels) - lit)


class Masthead(Static):
    """The mark and the letters, the version and the phase, then System 2 and System 1: model, setting, spend."""

    def show(self, rows: list[list[Part]], *, seconds: float, working: bool) -> None:
        """`rows`: the table's, label first; drawn beside the mark and the letters."""
        dark = self.app.current_theme.dark
        signal = int(seconds * 8) % STEPS if working else -1  # a turn in a second and a half
        drawn_mark = mark(signal, dark)
        table: list[Content] = [Content.assemble(*row) for row in rows]
        if table:
            table[0] = Content.assemble(("CALLOSUM", S_BRAND_BOLD))  # the name in type, on the table's blank first row
        lines = []
        for i, art in enumerate(drawn_mark):
            line = [art, Content("   ")]
            if i < len(table):
                line.append(table[i])
            lines.append(Content("").join(line))
        self.update(Content("\n").join(lines))


def row(label: str, *parts: Part) -> list[Part]:
    return [(label.ljust(LABEL_WIDTH), MUTED), *parts]


def box(label: str, value: str, extra: str = "", width: int = 0) -> list[Part]:
    """A setting in a filled box, so a change is seen at once; `width` pads boxes in a column to one width."""
    end = f" {extra} " if extra else " "
    end += " " * max(0, width - len(label) - len(value) - len(end) - 2)
    return [(f" {label} ", S_BOX_MUTED), (value, S_BOX), (end, S_BOX)]


def version_row(phase: tuple[str, str], clock: str) -> list[Part]:
    return [(f"v{__version__}", MUTED), ("   ", ""), ("● ", phase[1]), (phase[0], S_HEAD), (f"  {clock}", MUTED)]
