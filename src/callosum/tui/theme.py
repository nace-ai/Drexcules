"""The look: near-black, cool grays and two signal colours, one for each system, in dark (the default) and light.

A near-black page, cards a shade lighter, hairline rules, pale ink, a cool gray for what is secondary and a fainter
one for tracks and rails. The two accents say who did what, everywhere on the screen: cyan (`s1`, also `brand`) is
System 1, the loop's owner, and what is alive in the session with it (its decisions, its cues, the prompt, since what
you write goes to it first); violet (`s2`) is System 2 and what it writes. Green only for what went right, amber for
what is in flight or needs a look, red for what went wrong. The light look swaps page and ink and takes deeper tones
(`/light`, `/dark`).

Widgets name colours by role (`INK`, `MUTED`, ...), which are the theme's variables: `Content` reads them when it
draws, so a switch of theme redraws everything in the other look.
"""

from __future__ import annotations

from textual.theme import Theme

LIGHT = {
    "paper": "#f5f6f8",
    "card": "#ffffff",
    "wash": "#eceff3",
    "rule": "#d5dae2",
    "faint": "#b9c1cb",
    "ink": "#0e1217",
    "ink-soft": "#2c3540",
    "muted": "#687380",
    "green": "#23884a",
    "amber": "#a9690c",
    "red": "#c93545",
    "select": "#dfe7f1",
    "s1": "#0a7ea4",
    "s1-dim": "#8fc3d6",
    "s2": "#6a4bd8",
    "s2-dim": "#b9aaee",
}
DARK = {
    "paper": "#090b0f",
    "card": "#0e1116",
    "wash": "#141920",
    "rule": "#232b36",
    "faint": "#3a4451",
    "ink": "#e2e8ef",
    "ink-soft": "#a8b3c0",
    "muted": "#66727f",
    "green": "#7fd88a",
    "amber": "#e8b25a",
    "red": "#f2707d",
    "select": "#182230",
    "s1": "#46d9f5",
    "s1-dim": "#1f5f70",
    "s2": "#a995ff",
    "s2-dim": "#4b4380",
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
S_CHIP = f"bold {INK} on {WASH}"
"""A setting's value on the masthead, on a wash so a change of level is seen at once."""
S_CHIP_MUTED = f"{MUTED} on {WASH}"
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


LIGHT_THEME = make_theme("callosum-light", LIGHT, dark=False)
DARK_THEME = make_theme("callosum-dark", DARK, dark=True)
