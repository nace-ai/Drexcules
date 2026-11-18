"""The masthead: the mark, the wordmark in block letters, and a table of the two systems.

The mark is two hemispheres with an eye each, joined by a bridge in the accent: the corpus callosum, the session's
two systems talking. It glances and blinks on a loop; while the work runs, a signal crosses the bridge. Both are
drawn as intern's are (`tui/widgets.py` on intern's brand refresh): whole pixels, two to a cell, one over the other.
"""

from __future__ import annotations

import functools

from textual.content import Content
from textual.widgets import Static

from callosum import __version__
from callosum.tui.theme import DARK, LIGHT, MUTED, S_BOX, S_BOX_MUTED, S_BRAND_BOLD, S_HEAD

Part = tuple[str, str]

HALF = (
    "...#####.",
    "..######.",
    ".#######.",
    "########.",
    "###oo###=",
    "###oo###=",
    "########=",
    ".#######.",
    "..######.",
    "....###..",
    ".........",
    ".........",
)
"""The left hemisphere, a pixel a character: `#` ink, `o` an eye, `=` the bridge; the right one is its mirror."""
EYE_ROWS = (4, 5)
EYE_COLUMNS = (3, 4)
MARK_COLUMNS = 2 * len(HALF[0])
LOOP_S = 8.0
"""The mark's loop: it glances left, then right, and blinks twice."""

LETTERS = {
    "C": (" █████", "██    ", "██    ", "██    ", " █████"),
    "A": (" ████ ", "██  ██", "██████", "██  ██", "██  ██"),
    "L": ("██    ", "██    ", "██    ", "██    ", "██████"),
    "O": (" ████ ", "██  ██", "██  ██", "██  ██", " ████ "),
    "S": (" █████", "██    ", " ████ ", "    ██", "█████ "),
    "U": ("██  ██", "██  ██", "██  ██", "██  ██", " ████ "),
    "M": ("██   ██", "███ ███", "██ █ ██", "██   ██", "██   ██"),
}
ART = tuple(" ".join(LETTERS[c][row] for c in "CALLOSUM") for row in range(5))
LETTERS_WIDTH = MARK_COLUMNS + 2 + len(ART[0]) + 1 + 4
"""The mark, the block letters and the air after each: what the table needs beside it to stand with the letters."""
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


def pose_at(seconds: float) -> str:
    """Where the eyes are, `seconds` into the mark's life."""
    at = seconds % LOOP_S / LOOP_S
    if 0.165 <= at < 0.365:
        return "left"
    if 0.485 <= at < 0.665:
        return "right"
    if 0.85 <= at < 0.87 or 0.905 <= at < 0.925:
        return "shut"
    return "rest"


@functools.cache
def mark(pose: str = "rest", signal: int = -1, dark: bool = False) -> tuple[Content, ...]:
    """The mark, one `Content` per row: eyes in `pose`; `signal`, when 0 or more, the bridge's lit pixel row."""
    c = DARK if dark else LIGHT
    shift = {"left": -1, "right": 1}.get(pose, 0)
    grid = [[""] * MARK_COLUMNS for _ in HALF]
    for y, row in enumerate(HALF):
        for x, cell in enumerate(row + row[::-1]):
            if cell in "#o":  # the eyes are drawn below, where the pose puts them
                grid[y][x] = c["ink"]
            elif cell == "=":
                grid[y][x] = c["glint"] if signal >= 0 and (y - EYE_ROWS[0]) == signal % 3 else c["brand"]
    for x in EYE_COLUMNS:
        for y in EYE_ROWS[1:] if pose == "shut" else EYE_ROWS:
            grid[y][x + shift] = grid[y][MARK_COLUMNS - 1 - x + shift] = ""
    return tuple(pixels(grid, c["card"]))


@functools.cache
def wordmark(dark: bool = False) -> tuple[Content, ...]:
    """The block letters in ink with a shadow in the accent to their right, whole cells."""
    c = DARK if dark else LIGHT
    width, height = len(ART[0]) + 1, 2 * len(ART) + 2
    grid = [[""] * width for _ in range(height)]
    for row, line in enumerate(ART):
        for column, cell in enumerate(line):
            if cell == "█":
                grid[2 * row][column] = grid[2 * row + 1][column] = c["ink"]
    for y in range(height):
        for x in range(width - 1, 0, -1):
            if not grid[y][x] and grid[y][x - 1] not in ("", c["brand"]):
                grid[y][x] = c["brand"]
    return tuple(pixels(grid, c["card"]))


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
        signal = int(seconds * 6) if working else -1
        drawn_mark = mark(pose_at(seconds), signal, dark)
        letters = wordmark(dark)
        widths = [Content.assemble(*row).cell_length for row in rows]
        wide = max(widths, default=0) + LETTERS_WIDTH <= (self.size.width or 200)
        table: list[Content] = [Content.assemble(*row) for row in rows]
        if not wide and table:
            table[0] = Content.assemble(("CALLOSUM", S_BRAND_BOLD))  # in type, on the table's blank first row
        lines = []
        for i, art in enumerate(drawn_mark):
            line = [art, Content("  ")]
            if wide:
                line += [letters[i] if i < len(letters) else Content(" " * len(letters[0])), Content("    ")]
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
