"""Hand-lettered Callosum for wide and compact terminals. Each column holds two square pixels."""

from __future__ import annotations

import functools

from textual.content import Content

from callosum.tui.theme import DARK, LIGHT, blend

NAME = "CALLOSUM"

# Chamfered corners, broad stems and a narrow pair of Ls.
DISPLAY = {
    "C": (
        "..######",
        ".#######",
        "###.....",
        "##......",
        "##......",
        "##......",
        "##......",
        "###.....",
        ".#######",
        "..######",
    ),
    "A": (
        "..####..",
        ".######.",
        "###..###",
        "##....##",
        "##....##",
        "########",
        "########",
        "##....##",
        "##....##",
        "##....##",
    ),
    "L": ("##.....",) * 8 + ("#######",) * 2,
    "O": (
        "..####..",
        ".######.",
        "###..###",
        "##....##",
        "##....##",
        "##....##",
        "##....##",
        "###..###",
        ".######.",
        "..####..",
    ),
    "S": (
        "..######",
        ".#######",
        "##......",
        "###.....",
        ".######.",
        "..######",
        "......##",
        ".....###",
        "#######.",
        "######..",
    ),
    "U": ("##....##",) * 7 + ("###..###", ".######.", "..####.."),
    "M": ("##......##", "###....###", "####..####", "##########", "##.####.##", "##..##..##") + ("##......##",) * 4,
}
COMPACT = {
    "C": (".####", "##...", "##...", "##...", "##...", ".####"),
    "A": (".###.", "##.##", "##.##", "#####", "##.##", "##.##"),
    "L": ("##...",) * 5 + ("#####",),
    "O": (".###.", "##.##", "##.##", "##.##", "##.##", ".###."),
    "S": (".####", "##...", ".###.", "...##", "...##", "####."),
    "U": ("##.##",) * 5 + (".###.",),
    "M": ("##...##", "###.###", "#######", "##.#.##", "##...##", "##...##"),
}


def width(font: dict[str, tuple[str, ...]]) -> int:
    return sum(len(font[k][0]) + 1 for k in NAME)


LARGE = width(DISPLAY)
SMALL = width(COMPACT)


@functools.lru_cache(maxsize=80)
def wordmark(size: int, dark: bool = True, glint: int = -1, monochrome: bool = False) -> tuple[Content, ...]:
    """A glint illuminates one diagonal band. In a colourless terminal keep the same silhouette."""
    c = DARK if dark else LIGHT
    if size < SMALL:
        return (Content.styled("C A L L O S U M" if size >= 15 else NAME, "bold " + c["ink"]),)
    font = DISPLAY if size >= LARGE else COMPACT
    h = len(font["C"])
    w = width(font)
    face = [".".join(font[k][y] for k in NAME) + "." for y in range(h)]
    shades = []
    for y in range(h + 2):
        line = []
        for x in range(w):
            colour = blend(c["s1"], c["s2"], x / (w - 1))
            if y < h and face[y][x] == "#":
                weight = 0.34 * (1 - y / h)
                if glint >= 0:
                    weight += 0.62 * max(0, 1 - abs(x + 0.45 * y - glint * 5) / 6)
                line.append(blend(colour, c["ink"], weight))
            elif not monochrome and y and x and y <= h and face[y - 1][x - 1] == "#":
                line.append(blend(c["paper"], colour, 0.39 if dark else 0.27))
            else:
                line.append("")
        shades.append(line)

    rows = []
    for upper, lower in zip(shades[::2], shades[1::2], strict=True):
        cells = []
        for a, b in zip(upper, lower, strict=True):
            if monochrome:
                cells.append((" ▄▀█"[2 * bool(a) + bool(b)], ""))
            elif a and b:
                cells.append(("▄", f"{b} on {a}"))
            elif a:
                cells.append(("▀", a))
            else:
                cells.append(("▄" if b else " ", b))
        rows.append(Content.assemble(*cells))
    return tuple(rows)
