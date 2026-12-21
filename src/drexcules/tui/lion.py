"""Drexcules's Nemean lion. The mane and face light up separately for decisions and generation."""

from __future__ import annotations

from functools import lru_cache

from textual.content import Content

from drexcules.tui.theme import DARK, LIGHT, blend

STEPS = 24
WIDTH, HEIGHT = 120, 96
DOTS = ((1, 8), (2, 16), (4, 32), (64, 128))

# Contours on a shared grid. The mane is the outline and the hole around the face. The face's holes
# are the eyes, nose, mouth and ears.
# The README's SVG uses the same coordinates with the even-odd fill rule.
# fmt: off
MANE = (
    (60, 11, 75, 2, 74, 13, 92, 8, 86, 18, 106, 18, 96, 26, 116, 31, 103, 37, 120, 45, 105, 48, 118, 60, 103, 59,
     111, 73, 96, 70, 98, 84, 86, 78, 82, 92, 74, 83, 64, 95, 60, 95, 56, 95, 46, 83, 38, 92, 34, 78, 22, 84, 24, 70,
     9, 73, 17, 59, 2, 60, 15, 48, 0, 45, 17, 37, 4, 31, 24, 26, 14, 18, 34, 18, 28, 8, 46, 13, 45, 2),
    (60, 24, 68, 24, 71, 22, 75, 18, 82, 18, 86, 24, 87, 33, 88, 42, 90, 48, 98, 54, 92, 58, 96, 64, 85, 66, 80, 71,
     74, 76, 66, 81, 60, 81, 54, 81, 46, 76, 40, 71, 35, 66, 24, 64, 28, 58, 22, 54, 30, 48, 32, 42, 33, 33, 34, 24,
     38, 18, 45, 18, 49, 22, 52, 24),
)
FACE = (
    (60, 27, 69, 27, 73, 24, 76, 21, 80, 21, 83, 25, 84, 33, 85, 43, 88, 50, 93, 54, 88, 57, 91, 62, 84, 63, 78, 69,
     72, 74, 65, 78, 60, 78, 55, 78, 48, 74, 42, 69, 36, 63, 29, 62, 32, 57, 27, 54, 32, 50, 35, 43, 36, 33, 37, 25,
     40, 21, 44, 21, 47, 24, 51, 27),
    (64, 46, 79, 38, 78, 44, 69, 50),
    (51, 50, 42, 44, 41, 38, 56, 46),
    (60, 53, 69, 52, 67, 57, 62, 62, 60, 62, 58, 62, 53, 57, 51, 52),
    (60, 62, 62, 62, 62, 66, 66, 68, 72, 66, 68, 72, 63, 71, 60, 71, 57, 71, 52, 72, 48, 66, 54, 68, 58, 66, 58, 62),
    (77, 25, 80, 24, 81, 27),
    (39, 27, 40, 24, 43, 25),
)
# fmt: on


def _scan(contours: tuple[tuple[int, ...], ...], y: float, dots: int):
    """Intersect all closed contours, then fill between each pair of crossings."""
    cuts = []
    for path in contours:
        x0, y0 = path[-2:]
        for x1, y1 in zip(path[::2], path[1::2], strict=True):
            if (y0 > y) != (y1 > y):
                x = x0 + (x1 - x0) * (y - y0) / (y1 - y0)
                cuts.append(round(x * dots / WIDTH))
            x0, y0 = x1, y1
    cuts.sort()
    for a, b in zip(cuts[::2], cuts[1::2], strict=True):
        yield from range(a, b)


@lru_cache(maxsize=10)
def _mask(width: int, height: int):
    """Small marks omit details narrower than a dot. Rasterize only on resize."""
    mane, face = MANE, (FACE if width >= 30 else FACE[:4])
    rows = []
    for row in range(height):
        cells = [0] * width
        counts = [0] * width
        for dy, dots in enumerate(DOTS):
            y = (row * 4 + dy + 0.5) * HEIGHT / (height * 4)
            for system, contours in ((1, mane), (-1, face)):
                for x in _scan(contours, y, width * 2):
                    cells[x // 2] |= dots[x % 2]
                    counts[x // 2] += system
        rows.append(
            tuple(
                (chr(0x2800 + cell), "1" if count > 0 else "2") if cell else (" ", "")
                for cell, count in zip(cells, counts, strict=True)
            )
        )
    return tuple(rows)


@lru_cache(maxsize=48)
def mark(width: int, height: int, dark: bool, step: int = 0, working: str = "") -> tuple[Content, ...]:
    if not width or not height:
        return ()
    colours = DARK if dark else LIGHT
    phase = (step % STEPS) / STEPS
    output = []
    for y, row in enumerate(_mask(width, height)):
        palette = {"": "", "1": colours["s1"], "2": colours["ink"]}
        for system, target in (("1", "ink"), ("2", "s1")):
            if system in working:
                light = max(0, 1 - abs((y + 0.5) / height - (phase * 1.6 - 0.3)) / 0.33)
                palette[system] = blend(palette[system], colours[target], light)
        spans = []
        for glyph, pen in row:
            if spans and spans[-1][1] == palette[pen]:
                spans[-1] = (spans[-1][0] + glyph, palette[pen])
            else:
                spans.append((glyph, palette[pen]))
        output.append(Content.assemble(*spans))
    return tuple(output)
