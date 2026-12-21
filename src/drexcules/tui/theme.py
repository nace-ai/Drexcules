"""Semantic colours shared by the conversation, trace and terminal artwork.

Marble and gold: the light theme is white Carrara marble, the dark theme black Nero Marquina marble. Body
text is soft black on the light stone and marble white on the dark; gold is kept for the highlights: System 1,
the brand (the DREX of DREXCULES), the cursor and selections. System 2 keeps the marble's grey veining, so
the two stay apart. The label or glyph also carries the meaning on terminals with limited colour support.
"""

from __future__ import annotations

from textual.theme import Theme

# White Carrara: warm white stone, grey veins, soft black text, highlights in deep antique gold.
LIGHT = {
    "paper": "#f7f5f0",
    "card": "#efece5",
    "wash": "#e6e2d9",
    "rule": "#d6d1c6",
    "faint": "#a9a397",
    "ink": "#1f1e1c",
    "ink-soft": "#3a3834",
    "muted": "#5f5b53",
    "green": "#1d7a4b",
    "amber": "#b4540f",
    "red": "#b8323f",
    "select": "#efdfb4",
    "s1": "#7f5a00",
    "s1-dim": "#d8bf86",
    "gilt": "#c99f3e",
    "bronze": "#7a5a14",
    "hero": "#6b665d",
    "s2": "#3b3a37",
    "s2-dim": "#a7a297",
    "added": "#e2f1e6",
    "removed": "#fae5e2",
}
# Black Nero Marquina: near-black stone with grey-white veins, marble-white text, highlights in leaf gold.
DARK = {
    "paper": "#111111",
    "card": "#19191a",
    "wash": "#222223",
    "rule": "#34332f",
    "faint": "#57544d",
    "ink": "#ece9e2",
    "ink-soft": "#c9c5bc",
    "muted": "#a29d93",
    "green": "#8fd19e",
    "amber": "#f0a35e",
    "red": "#f2867a",
    "select": "#3d3320",
    "s1": "#f5c35c",
    "s1-dim": "#6e5a2c",
    "gilt": "#ffdd73",
    "bronze": "#c7772e",
    "hero": "#f6efdf",
    "s2": "#e4e1da",
    "s2-dim": "#6b675e",
    "added": "#17271c",
    "removed": "#2e1a18",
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
S_KEY = f"bold {INK_SOFT}"
"""A key in the footer: bold, with no cap around it."""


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


LIGHT_THEME = make_theme("drexcules-light", LIGHT, dark=False)
DARK_THEME = make_theme("drexcules-dark", DARK, dark=True)
