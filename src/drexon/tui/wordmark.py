"""Hand-lettered DREXON. One terminal cell holds two square pixels."""

from __future__ import annotations

import functools

from textual.content import Content

from drexon.tui.theme import DARK, LIGHT, blend

# Square terminals on the E contrast with the clipped corners of the D, R and O.
DISPLAY = {
    "D": (
        "#######..",
        "########.",
        "##....###",
        "##.....##",
        "##.....##",
        "##.....##",
        "##.....##",
        "##....###",
        "########.",
        "#######..",
    ),
    "R": (
        "########.",
        "#########",
        "##.....##",
        "##.....##",
        "########.",
        "#######..",
        "##..###..",
        "##...###.",
        "##....###",
        "##.....##",
    ),
    "E": (
        "########",
        "########",
        "##......",
        "##......",
        "#######.",
        "#######.",
        "##......",
        "##......",
        "########",
        "########",
    ),
    "X": (
        "###....###",
        ".##....##.",
        ".###..###.",
        "..######..",
        "...####...",
        "...####...",
        "..######..",
        ".###..###.",
        ".##....##.",
        "###....###",
    ),
    "O": (
        "..######..",
        ".########.",
        "###....###",
        "##......##",
        "##......##",
        "##......##",
        "##......##",
        "###....###",
        ".########.",
        "..######..",
    ),
    "N": (
        "###......##",
        "####.....##",
        "#####....##",
        "##.###...##",
        "##..###..##",
        "##..###..##",
        "##...###.##",
        "##....#####",
        "##.....####",
        "##......###",
    ),
}
COMPACT = {
    "D": ("#####.", "##..##", "##..##", "##..##", "##..##", "#####."),
    "R": ("#####.", "##..##", "#####.", "####..", "##.##.", "##..##"),
    "E": ("#####", "##...", "####.", "##...", "##...", "#####"),
    "X": ("##..##", "##..##", ".####.", ".####.", "##..##", "##..##"),
    "O": (".####.", "##..##", "##..##", "##..##", "##..##", ".####."),
    "N": ("##..##", "###.##", "######", "##.###", "##..##", "##..##"),
}


def width(font: dict[str, tuple[str, ...]], gap: int) -> int:
    return sum(len(font[k][0]) for k in "DREXON") + 5 * gap


LARGE = width(DISPLAY, 3)
SMALL = width(COMPACT, 1)


@functools.lru_cache(maxsize=80)
def wordmark(size: int, dark: bool = True, glint: int = -1, monochrome: bool = False) -> tuple[Content, ...]:
    """ON lights up in System 1's colour. A diagonal pulse leaves the silhouette in place."""
    c = DARK if dark else LIGHT
    if size < SMALL:
        gap = " " if size >= 11 else ""
        return (
            Content.assemble(
                (gap.join("DREX"), "bold " + c["ink"]), (gap + gap.join("ON"), "bold " + c["s1"])
            ).truncate(size),
        )
    font, gap = (DISPLAY, 3) if size >= LARGE else (COMPACT, 1)
    rows = []
    for y in range(0, len(font["D"]), 2):
        cells = []
        for k in "DREXON":
            if cells:
                cells.extend([(" ", "")] * gap)
            colour = c["s1" if k in "ON" else "ink"]
            for a, b in zip(font[k][y], font[k][y + 1], strict=True):
                glyph = " ▄▀█"[2 * (a == "#") + (b == "#")]
                light = max(0, 1 - abs(len(cells) + y * 0.55 - glint * 5) / 7) if glint >= 0 else 0
                target = c["ink" if k in "ON" else "s1"]
                paint = blend(colour, target, light) if light else colour
                # Cover line spacing as well as the glyph when a cell is fully lit.
                if glyph == "█":
                    paint = f"{paint} on {paint}"
                cells.append((glyph, "" if monochrome or glyph == " " else paint))
        rows.append(Content.assemble(*cells))
    return tuple(rows)
