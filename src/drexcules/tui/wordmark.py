"""Hand-lettered DREXCULES: Drex and Heracles. One terminal cell holds two square pixels."""

from __future__ import annotations

import functools

from textual.content import Content

from drexcules.tui.theme import DARK, LIGHT, blend

# A condensed display face for nine letters. Square terminals on the E and L contrast with the
# clipped corners of the round letters.
DISPLAY = {
    "D": ("#####..", "######.", "##..###", "##...##", "##...##", "##...##", "##...##", "##..###", "######.", "#####.."),
    "R": ("######.", "#######", "##...##", "##...##", "######.", "#####..", "##.##..", "##..##.", "##..###", "##...##"),
    "E": ("######", "######", "##....", "##....", "#####.", "#####.", "##....", "##....", "######", "######"),
    "X": ("##...##", "##...##", ".##.##.", ".#####.", "..###..", "..###..", ".#####.", ".##.##.", "##...##", "##...##"),
    "C": ("..#####", ".######", "###....", "##.....", "##.....", "##.....", "##.....", "###....", ".######", "..#####"),
    "U": ("##...##", "##...##", "##...##", "##...##", "##...##", "##...##", "##...##", "###.###", ".#####.", "..###.."),
    "L": ("##....", "##....", "##....", "##....", "##....", "##....", "##....", "##....", "######", "######"),
    "S": ("..#####", ".######", "###....", "###....", ".#####.", ".#####.", "....###", "....###", "######.", "#####.."),
}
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
DREX = 4  # the first four letters, Drex, light up in System 1's colour


def width(font: dict[str, tuple[str, ...]], gap: int) -> int:
    return sum(len(font[k][0]) for k in NAME) + (len(NAME) - 1) * gap


LARGE = width(DISPLAY, 2)
SMALL = width(COMPACT, 1)


@functools.lru_cache(maxsize=80)
def wordmark(size: int, dark: bool = True, glint: int = -1, monochrome: bool = False) -> tuple[Content, ...]:
    """DREX lights up in System 1's colour. A diagonal pulse leaves the silhouette in place."""
    c = DARK if dark else LIGHT
    if size < SMALL:
        gap = " " if size >= 2 * len(NAME) - 1 else ""
        return (
            Content.assemble(
                (gap.join(NAME[:DREX]), "bold " + c["s1"]), (gap + gap.join(NAME[DREX:]), "bold " + c["ink"])
            ).truncate(size),
        )
    font, gap = (DISPLAY, 2) if size >= LARGE else (COMPACT, 1)
    rows = []
    for y in range(0, len(font["D"]), 2):
        cells = []
        for i, k in enumerate(NAME):
            if cells:
                cells.extend([(" ", "")] * gap)
            drex = i < DREX
            colour = c["s1" if drex else "ink"]
            for a, b in zip(font[k][y], font[k][y + 1], strict=True):
                glyph = " ▄▀█"[2 * (a == "#") + (b == "#")]
                light = max(0, 1 - abs(len(cells) + y * 0.55 - glint * 5) / 7) if glint >= 0 else 0
                target = c["ink" if drex else "s1"]
                paint = blend(colour, target, light) if light else colour
                # Cover line spacing as well as the glyph when a cell is fully lit.
                if glyph == "█":
                    paint = f"{paint} on {paint}"
                cells.append((glyph, "" if monochrome or glyph == " " else paint))
        rows.append(Content.assemble(*cells))
    return tuple(rows)
