"""Semantic colours shared by the conversation, trace and terminal artwork.

Periwinkle identifies System 1 and neutral ink identifies System 2. The label or glyph also carries
the meaning on terminals with limited colour support.
"""

from __future__ import annotations

from textual.theme import Theme

LIGHT = {
    "paper": "#f6f8fc",
    "card": "#ffffff",
    "wash": "#e8eef6",
    "rule": "#d4deeb",
    "faint": "#a5b3c7",
    "ink": "#192337",
    "ink-soft": "#344561",
    "muted": "#556884",
    "green": "#177247",
    "amber": "#975715",
    "red": "#bc3146",
    "select": "#d8e6f5",
    "s1": "#4b53bd",
    "s1-dim": "#adb4ef",
    "s2": "#26354d",
    "s2-dim": "#a6b5ca",
    "added": "#e2f4eb",
    "removed": "#ffe9ed",
}
DARK = {
    "paper": "#0d1117",
    "card": "#151a24",
    "wash": "#1e2634",
    "rule": "#283446",
    "faint": "#414f64",
    "ink": "#f8faff",
    "ink-soft": "#becad9",
    "muted": "#91a0b5",
    "green": "#9addaa",
    "amber": "#f4c074",
    "red": "#ff919e",
    "select": "#2c3b53",
    "s1": "#a5b4fc",
    "s1-dim": "#525f90",
    "s2": "#e6ecf7",
    "s2-dim": "#616d82",
    "added": "#162d2b",
    "removed": "#351f2c",
}

PAPER = "$background"
CARD = "$surface"
WASH = "$wash"
RULE = "$rule"
FAINT = "$faint"
INK = "$foreground"
INK_SOFT = "$primary"
MUTED = "$muted"
GREEN = "$success"
AMBER = "$warning"
RED = "$error"
SELECT = "$select"
BRAND = "$brand"
S1 = "$s1"
S1_DIM = "$s1-dim"
S2 = "$s2"
S2_DIM = "$s2-dim"

S_HEAD = f"bold {INK}"
S_MUTED_ITALIC = f"italic {MUTED}"
S_BRAND_BOLD = f"bold {BRAND}"
S_S1 = f"bold {S1}"
S_S2 = f"bold {S2}"
S_KEY = f"bold {INK_SOFT} on {WASH}"
"""A key's cap in the footer."""


def tab_style(colour: str) -> str:
    """A panel's name on its border: a tab filled in the colour of whose panel it is."""
    return f"bold {PAPER} on {colour}"


def blend(a: str, b: str, t: float) -> str:
    """The colour `t` of the way from `a` to `b` (both `#rrggbb`)."""
    one, two = (tuple(int(c[i : i + 2], 16) for i in (1, 3, 5)) for c in (a, b))
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(one, two, strict=True))


def make_theme(name: str, c: dict[str, str], *, dark: bool) -> Theme:
    return Theme(
        name=name,
        primary=c["ink-soft"],
        secondary=c["muted"],
        accent=c["ink"],
        foreground=c["ink"],
        background=c["paper"],
        surface=c["card"],
        panel=c["wash"],
        success=c["green"],
        warning=c["amber"],
        error=c["red"],
        dark=dark,
        variables={
            "added": c["added"],
            "removed": c["removed"],
            "rule": c["rule"],
            "faint": c["faint"],
            "wash": c["wash"],
            "muted": c["muted"],
            "select": c["select"],
            "brand": c["s1"],
            "s1": c["s1"],
            "s1-dim": c["s1-dim"],
            "s2": c["s2"],
            "s2-dim": c["s2-dim"],
            "block-cursor-background": c["select"],
            "block-cursor-foreground": c["ink"],
            "block-cursor-text-style": "bold",
            "block-cursor-blurred-background": c["wash"],
            "block-cursor-blurred-foreground": c["ink"],
            "block-cursor-blurred-text-style": "none",
            "block-hover-background": c["wash"],
            "input-cursor-background": c["s1"],
            "input-cursor-foreground": c["paper"],
            "input-selection-background": c["rule"],
            "screen-selection-background": c["select"],
            "screen-selection-foreground": c["ink"],
            "border": c["rule"],
            "border-blurred": c["rule"],
            "scrollbar": c["rule"],
            "scrollbar-hover": c["faint"],
            "scrollbar-active": c["faint"],
            "scrollbar-background": c["paper"],
            "scrollbar-background-hover": c["paper"],
            "scrollbar-background-active": c["paper"],
            "link-color": c["ink"],
        },
    )


LIGHT_THEME = make_theme("drexon-light", LIGHT, dark=False)
DARK_THEME = make_theme("drexon-dark", DARK, dark=True)
