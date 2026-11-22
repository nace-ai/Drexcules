"""The masthead: the mark, the name in its own letters, a row for each system, and the session's phase and folder.

The mark is two links of a chain, one through the other: System 1's in its cyan, System 2's in its violet, each a
rounded ring two pixels thick, lit from the upper left, passing over the other link at one crossing and under it at
the other. It stands still while the session is idle. While the session works a light runs round System 1's link,
since System 1 holds the loop, and System 2's link stands back; while System 2 writes, a light runs round its link
too, at half the pace. The name is set in letters drawn for it on the same grid, in the same stroke, running from
System 1's colour to System 2's; while the work runs a glint passes over them now and then.

Both are drawn as intern's marks are (`tui/widgets.py` on intern's brand refresh): whole pixels, two to a cell, one
over the other.
"""

from __future__ import annotations

import functools
import math

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.content import Content
from textual.widgets import Static

from callosum import __version__
from callosum.tui.theme import DARK, INK, LIGHT, MUTED, S_CHIP, S_CHIP_MUTED, S_HEAD, blend

Part = tuple[str, str]

Pixel = tuple[int, int]

LINK = (14, 9)
"""A link's width and height, in pixels."""
CORNER = 3.2
"""The radius of a link's corners, at its outer edge."""
STROKE = 2
"""How thick a link is."""
OFFSET = (8, 3)
"""Where System 2's link is from System 1's: to the right and down, so each passes through the other."""
MARK_COLUMNS = LINK[0] + OFFSET[0]
MARK_ROWS = (LINK[1] + OFFSET[1]) // 2
TO_THE_LIGHT = (-0.6, -0.8)
"""The way to the light the links are lit by: up and to the left."""
LAPS = {"1": 12, "2": 24}
"""The steps a system's light takes round its link: System 1's twice as fast as System 2's."""
STEPS = 24
"""The steps after which both lights are where they began."""
TAIL = 0.4
"""How much of a link a light has lit behind it, fading."""
REST, BACK, UNDER = 0.94, 0.42, 0.82
"""How much of its colour a link keeps: while the session is idle, while only the other system is at work, and
under its own light (so the light shows on it)."""
BLACK, WHITE = "#06080b", "#ffffff"

LETTERS = {
    "C": (".#####", "#.....", "#.....", "#.....", "#.....", ".#####"),
    "A": (".####.", "#....#", "#....#", "######", "#....#", "#....#"),
    "L": ("#.....", "#.....", "#.....", "#.....", "#.....", "######"),
    "O": (".####.", "#....#", "#....#", "#....#", "#....#", ".####."),
    "S": (".#####", "#.....", ".####.", ".....#", ".....#", "#####."),
    "U": ("#....#", "#....#", "#....#", "#....#", "#....#", ".####."),
    "M": ("#....#", "##..##", "#.##.#", "#....#", "#....#", "#....#"),
}
"""The name's letters, six pixels tall and wide, strokes a pixel thick and corners cut."""
NAME = "CALLOSUM"
NAME_ROWS = 3
NAME_COLUMNS = len(NAME) * 7 - 1
GLINT = 4
"""Half the width of the glint that passes over the name, in pixels."""
GLINT_STEPS = 48
"""The steps from one glint to the next: it crosses the name in the first of them and is away for the rest."""
GLINT_PACE = 4
"""The pixels the glint moves a step."""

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


def pixels(grid: list[list[str]], page: str) -> tuple[Content, ...]:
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
    return tuple(rows)


def _along(x: float, y: float, w: float, h: float, r: float) -> float:
    """How far round a rounded rectangle (half as wide as `w`, half as tall as `h`, corners of radius `r`, its
    centre the origin) the point of it nearest (x, y) is: a turn, 0 at the middle of its top, clockwise."""
    if x < 0:
        return 1 - _along(-x, y, w, h, r)
    if y > 0:
        return 0.5 - _along(x, -y, w, h, r)
    quarter = (w - r) + r * math.pi / 2 + (h - r)  # from the middle of the top to the middle of the right side
    if y > -(h - r):
        far = quarter + y
    elif x < w - r:
        far = x
    else:
        far = (w - r) + r * math.atan2(x - (w - r), -(y + (h - r)))
    return far / (4 * quarter)


def _link(left: int, top: int) -> dict[Pixel, tuple[float, bool, float]]:
    """A link's pixels, its corner at (left, top). For each: how far round the link it is (a turn, as `_along`);
    whether it is the one of the stroke's two pixels that the light falls on; and how far the link faces the light
    there, 0 (away from it) to 1."""
    w, h = LINK[0] / 2, LINK[1] / 2
    middle = STROKE / 2
    pixels = {}
    for y in range(LINK[1]):
        for x in range(LINK[0]):
            px, py = x + 0.5 - w, y + 0.5 - h
            qx, qy = abs(px) - (w - CORNER), abs(py) - (h - CORNER)
            depth = CORNER - math.hypot(max(qx, 0), max(qy, 0)) - min(max(qx, qy), 0)  # in from the outer edge
            if not 0 <= depth <= STROKE:
                continue
            if qx > 0 and qy > 0:  # on a corner: the way out of the link is the way from the corner's centre
                out = (math.copysign(qx, px) / math.hypot(qx, qy), math.copysign(qy, py) / math.hypot(qx, qy))
            else:
                out = (math.copysign(1, px), 0) if qx > qy else (0, math.copysign(1, py))
            facing = out[0] * TO_THE_LIGHT[0] + out[1] * TO_THE_LIGHT[1]
            lit = (facing > 0) == (depth < middle)  # the outer pixel where the link faces the light, else the inner
            along = _along(px, py, w - middle, h - middle, CORNER - middle)
            pixels[(left + x, top + y)] = (along, lit, (facing + 1) / 2)
    return pixels


def _links() -> dict[str, dict[Pixel, tuple[float, bool, float]]]:
    """Each system's link as `_link` gives it, the two woven: System 1's passes over System 2's where they cross
    at the top and under it where they cross at the bottom, and where a link passes under, it is cut a pixel
    short of the other on either side."""
    one, two = _link(0, 0), _link(*OFFSET)
    both = set(one) & set(two)
    middle = sum(y for _, y in both) / len(both)
    upper, lower = {p for p in both if p[1] < middle}, {p for p in both if p[1] > middle}

    def woven(link: dict, other: dict, under: set[Pixel]) -> dict:
        def hidden(x: int, y: int) -> bool:
            near = any(abs(cx - x) <= 2 and abs(cy - y) <= 2 for cx, cy in under)
            return near and any((x + dx, y + dy) in other for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)))

        return {pixel: drawn for pixel, drawn in link.items() if not hidden(*pixel)}

    return {"1": woven(one, two, lower), "2": woven(two, one, upper)}


LINKS = _links()


@functools.cache
def mark(step: int = 0, working: str = "", dark: bool = True) -> tuple[Content, ...]:
    """The mark, one `Content` per row. `working`: the systems at work (`"1"`, `"12"`, or none, as while the
    session is idle); `step`, of `STEPS`: where their lights are on their way round their links."""
    c = DARK if dark else LIGHT
    page = c["paper"]
    grid = [[""] * MARK_COLUMNS for _ in range(2 * MARK_ROWS)]
    for n, link in LINKS.items():
        own = c[f"s{n}"]
        light = WHITE if dark else blend(own, c["ink"], 0.55)  # on the light page a light is a deeper tone
        for (x, y), (along, lit, facing) in link.items():
            colour = blend(own, WHITE, 0.05 + 0.3 * facing) if lit else blend(own, BLACK, 0.42 - 0.25 * facing)
            if not working:
                colour = blend(page, colour, REST)
            elif n not in working:
                colour = blend(page, colour, BACK)
            else:
                behind = (step / LAPS[n] - along) % 1
                colour = blend(blend(page, colour, UNDER), light, max(0.0, 1 - behind / TAIL) ** 1.5)
            grid[y][x] = colour
    return pixels(grid, page)


@functools.cache
def wordmark(dark: bool = True, glint: int = -1) -> tuple[Content, ...]:
    """The name in its letters, one `Content` per row, each column a step of the way from System 1's colour to
    System 2's. `glint`: a step of `GLINT_STEPS`, where the glint is on its way over them (none below 0, and none
    once it has crossed)."""
    c = DARK if dark else LIGHT
    rows = [".".join(LETTERS[letter][y] for letter in NAME) for y in range(2 * NAME_ROWS)]
    at = glint * GLINT_PACE - GLINT if glint >= 0 else None
    grid = []
    for y, row in enumerate(rows):
        line = []
        for x, cell in enumerate(row):
            colour = blend(c["s1"], c["s2"], x / (NAME_COLUMNS - 1)) if cell == "#" else ""
            if colour and at is not None and (near := abs(x + y * 0.6 - at)) < GLINT:  # a slanted streak
                colour = blend(colour, "#ffffff" if dark else c["ink"], 0.75 * (1 - near / GLINT))
            line.append(colour)
        grid.append(line)
    return pixels(grid, c["paper"])


def pips(level: str | None, levels: tuple[str, ...]) -> str:
    if level not in levels:
        return ""
    lit = levels.index(level) + 1
    return PIPS[0] * lit + PIPS[1] * (len(levels) - lit)


class Masthead(Horizontal):
    """The mark; beside it the name in its letters, with the session's phase, clock, folder and journal at the
    right of it; and under the name a row for each system: model, setting, spend."""

    def __init__(self, id: str) -> None:
        super().__init__(id=id)
        self.shown: dict[str, object] = {}  # what each part last drew: a tick draws only the parts that changed

    def compose(self) -> ComposeResult:
        yield Static(id="mast-mark")
        with Vertical(id="mast-main"):
            with Horizontal(id="mast-top"):
                yield Static(id="mast-name")
                yield Static(id="mast-side")
            yield Static(id="mast-title")  # in a short terminal, in place of the mark and the letters
            yield Static(id="mast-table")

    def show(
        self,
        rows: list[list[Part]],
        side: list[list[Part]],
        *,
        step: int = 0,
        working: str = "",
        glint: int = -1,
    ) -> None:
        """`rows`: the two systems', drawn under the name; `side`: the lines at the right. `step` and `working`
        are the mark's, `glint` the name's."""
        dark = self.app.current_theme.dark
        step = step % STEPS if working else 0
        glint = glint if 0 <= glint * GLINT_PACE < NAME_COLUMNS + 4 * GLINT else -1

        def name() -> Content:
            rows = list(wordmark(dark, glint))
            rows[-1] = Content("").join([rows[-1], Content.styled(f"  v{__version__}", MUTED)])
            return Content("\n").join(rows)

        def title() -> Content:
            c = DARK if dark else LIGHT
            last = len(NAME) - 1
            typed = [(letter, f"bold {blend(c['s1'], c['s2'], i / last)}") for i, letter in enumerate(NAME)]
            return Content.assemble(*typed, (f"  v{__version__}   ", MUTED), *(side[0] if side else []))

        parts = {
            "mark": ((step, working, dark), lambda: Content("\n").join(mark(step, working, dark))),
            "name": ((glint, dark), name),
            "title": ((side[:1], dark), title),
            "table": (rows, lambda: Content("\n").join(Content.assemble(*row) for row in rows)),
            "side": (side, lambda: Content("\n").join(Content.assemble(*r) for r in side)),
        }
        for part, (key, draw) in parts.items():
            if self.shown.get(part) != key:
                self.shown[part] = key
                self.query_one(f"#mast-{part}", Static).update(draw())


def row(label: str, style: str, *parts: Part) -> list[Part]:
    return [(label.ljust(LABEL_WIDTH), style), *parts]


def chip(label: str, value: str, extra: str = "", width: int = 0) -> list[Part]:
    """A setting on a wash, so a change is seen at once; `width` pads the chips of a column to one width."""
    end = f" {extra} " if extra else " "
    end += " " * max(0, width - len(label) - len(value) - len(end) - 2)
    return [(f" {label} ", S_CHIP_MUTED), (value, S_CHIP), (end, S_CHIP)]


def phase_row(phase: tuple[str, str], clock: str) -> list[Part]:
    return [("● ", phase[1]), (phase[0].upper(), S_HEAD), (f"  {clock}", INK)]
