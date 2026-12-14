"""Callosum's owl. A pair of mirrored pen strokes, sampled onto the terminal's 2 × 4 dot cells."""

from __future__ import annotations

import functools
import math

from textual.content import Content

from callosum.tui.theme import DARK, LIGHT, blend

STEPS = 24
DOTS = ((1, 8), (2, 16), (4, 32), (64, 128))

# Draw the right half on a 50 × 76 grid, from the beak outwards. Each polygon is one
# contiguous feather. The pen numbers go from dim to bright, with 0 for a cutout.
BROW = (
    (2, (0, 30, 10, 18, 35, 9, 50, 0, 44, 15, 34, 22, 24, 22, 8, 29, 0, 41)),
    (0, (4, 26, 20, 17, 42, 9, 16, 21)),
    (1, (30, 20, 43, 13, 48, 7, 36, 20)),
)
FEATHERS = (
    (1, (1, 7, 15, 12, 21, 12, 9, 17, 1, 20)),
    (3, (1, 11, 12, 13, 1, 15)),
    (2, (1, 22, 9, 19, 1, 28)),
    (2, (30, 24, 42, 19, 46, 15, 41, 26, 34, 38, 26, 45, 14, 46, 7, 41, 3, 35, 11, 41, 20, 43, 26, 40, 30, 35, 32, 30)),
    (1, (44, 26, 43, 38, 36, 50, 27, 57, 32, 48, 22, 51, 35, 40)),
    (2, (40, 46, 34, 57, 21, 66, 14, 67, 29, 57)),
    (2, (28, 49, 21, 56, 10, 58, 5, 51, 6, 47, 15, 51, 21, 50)),
    (1, (29, 59, 19, 68, 7, 73, 1, 76, 2, 68, 14, 64, 19, 60, 13, 61, 7, 60, 3, 54, 9, 57, 17, 58, 26, 54, 19, 62)),
    (3, (0, 35, 6, 43, 1, 53, 0, 54)),
    (2, (0, 55, 4, 58, 5, 64, 0, 66)),
)


@functools.cache
def _edges(shape: tuple[int, ...]):
    points = list(zip(shape[::2], shape[1::2], strict=True))
    return [(a, b, c - a, d - b) for (a, b), (c, d) in zip(points, points[1:] + points[:1], strict=True) if b != d]


def _inside(x: float, y: float, shape: tuple[int, ...]) -> bool:
    """Odd crossings of a horizontal ray put a dot inside the outline."""
    inside = False
    for a, b, w, h in _edges(shape):
        if (b > y) != (b + h > y) and x < a + (y - b) * w / h:
            inside = not inside
    return inside


def _ink(x: float, y: float) -> int:
    if y < 41 and _inside(x, y, BROW[0][1]):
        for pen, shape in BROW[1:]:
            if _inside(x, y, shape):
                return pen
        return 3
    if y > 35.4 - 0.44 * x and (eye := math.hypot(x - 17.7, y - 31)) < 10:
        if eye > 8.8:
            return 2
        if 4.25 < eye <= 7.6 or math.hypot(x - 19.4, y - 29.9) < 1.62:
            return 4
        return 0
    for pen, shape in reversed(FEATHERS):
        if _inside(x, y, shape):
            return pen
    return 0


@functools.lru_cache(maxsize=10)
def _mask(width: int, height: int):
    """Sample once per size. Only the colour changes during a pulse."""
    rows = []
    for j in range(height):
        row = []
        for i in range(width):
            bits = ink = 0
            for u in range(2):
                for v in range(4):
                    x = abs(2 * i + u + 0.5 - width) * 50 / width
                    y = (4 * j + v + 0.5) * 19 / height
                    if pen := _ink(x, y):
                        bits |= DOTS[v][u]
                        ink = max(ink, pen)
            row.append((chr(0x2800 + bits) if bits else " ", ink))
        rows.append(tuple(row))
    return tuple(rows)


@functools.lru_cache(maxsize=48)
def mark(width: int, height: int, dark: bool, step: int = 0, working: str = "") -> tuple[Content, ...]:
    """The two systems share a silhouette. Light travels down each active side."""
    if not width or not height:
        return ()
    colours = DARK if dark else LIGHT
    output = []
    for y, row in enumerate(_mask(width, height)):
        spans = []
        for side, cells in enumerate((row[: width // 2], row[width // 2 :])):
            colour = colours["s2" if side else "s1"]
            if str(side + 1) in working:
                phase = (step % STEPS) / STEPS
                light = max(0, 1 - abs(y / height - (phase * 1.6 - 0.3)) / 0.33)
                colour = blend(colour, colours["ink"], 0.76 * light)
            palette = (
                "",
                blend(colours["paper"], colour, 0.68),
                colour,
                blend(colour, colours["ink"], 0.25),
                "#ffeda0" if dark else "#a95600",
            )
            for glyph, pen in cells:
                if spans and spans[-1][1] == palette[pen]:
                    spans[-1] = (spans[-1][0] + glyph, palette[pen])
                else:
                    spans.append((glyph, palette[pen]))
        output.append(Content.assemble(*spans))
    return tuple(output)
