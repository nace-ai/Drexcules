"""DREXCULES in block letters: Drex in burnished gold, Heracles in ivory, each shaded from the crown down."""

from __future__ import annotations

import functools

from textual.content import Content

from drexcules.tui.theme import DARK, LIGHT, blend

# Solid faces with a bevel drawn in box lines, six rows to the letter.
DISPLAY = {
    "D": ("██████╗ ", "██╔══██╗", "██║  ██║", "██║  ██║", "██████╔╝", "╚═════╝ "),
    "R": ("██████╗ ", "██╔══██╗", "██████╔╝", "██╔══██╗", "██║  ██║", "╚═╝  ╚═╝"),
    "E": ("███████╗", "██╔════╝", "█████╗  ", "██╔══╝  ", "███████╗", "╚══════╝"),
    "X": ("██╗  ██╗", "╚██╗██╔╝", " ╚███╔╝ ", " ██╔██╗ ", "██╔╝ ██╗", "╚═╝  ╚═╝"),
    "C": (" ██████╗", "██╔════╝", "██║     ", "██║     ", "╚██████╗", " ╚═════╝"),
    "U": ("██╗   ██╗", "██║   ██║", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "),
    "L": ("██╗     ", "██║     ", "██║     ", "██║     ", "███████╗", "╚══════╝"),
    "S": ("███████╗", "██╔════╝", "███████╗", "╚════██║", "███████║", "╚══════╝"),
}
# Half blocks, two pixel rows to a cell, for narrower screens.
COMPACT = {
    "D": ("#####.", "##..##", "##..##", "##..##", "##..##", "#####."),
    "R": ("#####.", "##..##", "#####.", "####..", "##.##.", "##..##"),
    "E": ("#####", "##...", "####.", "##...", "##...", "#####"),
    "X": ("##..##", "##..##", ".####.", ".####.", "##..##", "##..##"),
    "C": (".####", "##...", "##...", "##...", "##...", ".####"),
    "U": ("##..##", "##..##", "##..##", "##..##", "##..##", ".####."),
    "L": ("##...", "##...", "##...", "##...", "##...", "#####"),
    "S": (".####", "##...", ".###.", "...##", "...##", "####."),
}
NAME = "DREXCULES"
DREX = 4  # the first four letters, Drex, are in System 1's gold
HEIGHT = len(DISPLAY["D"])


def width(font: dict[str, tuple[str, ...]], gap: int) -> int:
    return sum(len(font[k][0]) for k in NAME) + (len(NAME) - 1) * gap


LARGE = width(DISPLAY, 0)
SMALL = width(COMPACT, 1)


def shades(c: dict[str, str], drex: bool, t: float) -> tuple[str, str]:
    """A face and its bevel at height t: gold to bronze for Drex, ivory to stone for the rest."""
    if drex:
        face = blend(c["gilt"], c["s1"], t / 0.5) if t < 0.5 else blend(c["s1"], c["bronze"], (t - 0.5) / 0.5)
        return face, blend(c["bronze"], c["paper"], 0.25)
    return blend(c["ink"], c["muted"], t * 0.8), blend(c["muted"], c["paper"], 0.35)


@functools.lru_cache(maxsize=80)
def wordmark(size: int, dark: bool = True, glint: int = -1, monochrome: bool = False) -> tuple[Content, ...]:
    """A diagonal glint crosses the letters without moving them."""
    c = DARK if dark else LIGHT
    if size < SMALL:
        gap = " " if size >= 2 * len(NAME) - 1 else ""
        return (
            Content.assemble(
                (gap.join(NAME[:DREX]), "bold " + c["s1"]), (gap + gap.join(NAME[DREX:]), "bold " + c["ink"])
            ).truncate(size),
        )
    large = size >= LARGE
    font, gap = (DISPLAY, 0) if large else (COMPACT, 1)
    rows = []
    count = HEIGHT if large else HEIGHT // 2
    for y in range(count):
        t = y / max(1, count - 1)
        cells: list[tuple[str, str]] = []
        for i, k in enumerate(NAME):
            if cells:
                cells.extend([(" ", "")] * gap)
            drex = i < DREX
            face, bevel = shades(c, drex, t)
            if large:
                glyphs = list(font[k][y])
            else:
                top, low = font[k][2 * y : 2 * y + 2]
                glyphs = [" ▄▀█"[2 * (a == "#") + (b == "#")] for a, b in zip(top, low, strict=True)]
            for glyph in glyphs:
                solid = glyph in "█▄▀"
                paint = face if solid else bevel
                if glint >= 0 and solid:
                    light = max(0, 1 - abs(len(cells) + y * 1.1 - glint * 5) / 6)
                    paint = blend(paint, c["ink" if drex else "s1"], light) if light else paint
                if glyph == "█":  # cover the line spacing too, so the faces are solid
                    paint = f"{paint} on {paint}"
                cells.append((glyph, "" if monochrome or glyph == " " else paint))
        rows.append(Content.assemble(*cells))
    return tuple(rows)
