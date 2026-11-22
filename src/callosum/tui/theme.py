"""The look: graphite, cool grays and one accent, a steel blue, in dark (the default) and light.

A near-black page, cards a shade lighter, hairline rules, pale ink, a cool gray for what is secondary. The accent
(`brand`) is for what is alive in the session: the panels' tabs, the conversation's frame, the prompt's bar and cursor,
System 1's picks and the wordmark; green only for what went right, amber for what needs a look, red for what went
wrong. The light look swaps page and ink and takes a deeper blue (`/light`, `/dark`).

Widgets name colours by role (`INK`, `MUTED`, ...), which are the theme's variables: `Content` reads them when it
draws, so a switch of theme redraws everything in the other look.
"""

from __future__ import annotations

from textual.theme import Theme

LIGHT = {
    "paper": "#f5f6f8",
    "card": "#ffffff",
    "wash": "#eef0f3",
    "rule": "#dde1e6",
    "ink": "#0f1318",
    "ink-soft": "#2b333d",
    "muted": "#66707c",
    "green": "#2f9e63",
    "amber": "#b7791f",
    "red": "#c0392b",
    "select": "#dfe5ee",
    "brand": "#1f5fd1",
    "glint": "#5aa2ff",
}
DARK = {
    "paper": "#0d1014",
    "card": "#11151a",
    "wash": "#171c22",
    "rule": "#262d36",
    "ink": "#d5dbe2",
    "ink-soft": "#a3adb8",
    "muted": "#68737f",
    "green": "#5bbf8a",
    "amber": "#d9a54a",
    "red": "#e06c6c",
    "select": "#1e2731",
    "brand": "#5aa2ff",
    "glint": "#a9cdff",
}

PAPER = "$background"
CARD = "$surface"
WASH = "$wash"
RULE = "$rule"
INK = "$foreground"
INK_SOFT = "$primary"
MUTED = "$muted"
GREEN = "$success"
AMBER = "$warning"
RED = "$error"
SELECT = "$select"
BRAND = "$brand"
GLINT = "$glint"

S_HEAD = f"bold {INK}"
S_MUTED_ITALIC = f"italic {MUTED}"
S_BRAND_BOLD = f"bold {BRAND}"
S_TAB = f"bold {PAPER} on {BRAND}"
"""A panel's name on its border, a tab in the accent."""
S_BOX = f"bold {INK} on {SELECT}"
"""The thinking level's box on the masthead, filled so a change of level is seen at once."""
S_BOX_MUTED = f"{MUTED} on {SELECT}"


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
            "wash": c["wash"],
            "muted": c["muted"],
            "select": c["select"],
            "brand": c["brand"],
            "glint": c["glint"],
            "block-cursor-background": c["brand"],
            "block-cursor-foreground": c["paper"],
            "block-cursor-text-style": "none",
            "block-cursor-blurred-background": c["wash"],
            "block-cursor-blurred-foreground": c["ink"],
            "block-cursor-blurred-text-style": "none",
            "block-hover-background": c["wash"],
            "input-cursor-background": c["brand"],
            "input-cursor-foreground": c["paper"],
            "input-selection-background": c["rule"],
            "screen-selection-background": c["select"],
            "screen-selection-foreground": c["ink"],
            "border": c["rule"],
            "border-blurred": c["rule"],
            "scrollbar": c["wash"],
            "scrollbar-hover": c["rule"],
            "scrollbar-active": c["rule"],
            "scrollbar-background": c["paper"],
            "scrollbar-background-hover": c["paper"],
            "scrollbar-background-active": c["paper"],
            "link-color": c["ink"],
        },
    )


LIGHT_THEME = make_theme("callosum-light", LIGHT, dark=False)
DARK_THEME = make_theme("callosum-dark", DARK, dark=True)
