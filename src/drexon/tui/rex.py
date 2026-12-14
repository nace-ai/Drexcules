"""DREXON's T. rex. The skull and jaw light up separately for decisions and generation."""

from __future__ import annotations

from functools import lru_cache

from textual.content import Content

from drexon.tui.theme import DARK, LIGHT, blend

STEPS = 24
WIDTH, HEIGHT = 120, 96
DOTS = ((1, 8), (2, 16), (4, 32), (64, 128))

# Contours on a shared grid. The negative space forms the eye, nostril and facets.
# The README's SVG uses the same coordinates with the even-odd fill rule.
# fmt: off
SKULL = (
    (2, 72, 22, 24, 44, 2, 68, 2, 78, 12, 102, 12, 118, 28, 118, 45, 113, 45, 107, 56,
     101, 45, 95, 45, 90, 54, 85, 45, 79, 45, 75, 52, 71, 45, 65, 45, 54, 34, 39, 34),
    (46, 12, 69, 19, 79, 19, 66, 32, 58, 32),
    (99, 21, 110, 32, 97, 32),
    (18, 47, 40, 21, 50, 21, 43, 14, 29, 28),
)
JAW = (
    (3, 93, 42, 42, 50, 42, 61, 53, 74, 62, 78, 57, 83, 68, 93, 74, 97, 69, 102, 80, 109, 84, 99, 89, 88, 89, 55, 67),
    (23, 75, 46, 51, 51, 56),
    (58, 19, 69, 22, 63, 27),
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
    skull, jaw = (SKULL, JAW) if width >= 30 else (SKULL[:3], JAW[:1])
    rows = []
    for row in range(height):
        cells = [0] * width
        counts = [0] * width
        for dy, dots in enumerate(DOTS):
            y = (row * 4 + dy + 0.5) * HEIGHT / (height * 4)
            for system, contours in ((1, skull), (-1, jaw)):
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
