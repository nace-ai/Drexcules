"""First launch without model credentials. Leave setup instructions in the terminal's scrollback."""

from __future__ import annotations

import os

from rich.console import Console
from textual.content import Content

from drexcules.tui.lion import mark
from drexcules.tui.theme import DARK, LIGHT
from drexcules.tui.wordmark import SMALL, wordmark


def introduction(console: Console, *, reserve: int = 0) -> None:
    """Use the welcome artwork without a session, alternate screen or interactive prompt."""
    room = console.height - reserve
    if console.is_dumb_terminal or console.width < 34 or room < 2:
        return
    dark = os.environ.get("COLORFGBG", "").split(";")[-1] not in ("7", "15")
    palette = DARK if dark else LIGHT
    mono = bool(console.no_color) or console.color_system is None
    if room < 7 or console.width < 46:
        console.print(wordmark(11, dark, monochrome=mono)[0])
        console.print()
        return
    wide = console.width >= SMALL + 24 and room >= 9
    name = wordmark(SMALL if wide else 11, dark, monochrome=mono)
    copy = [
        Content.assemble(("◆ System 1  ", "bold " + palette["s1"]), "Runs the loop"),
        Content.assemble(("◇ System 2  ", "bold " + palette["s2"]), "Writes on demand"),
    ]
    height = 8 if wide else 6
    rows = [*name, Content(""), *copy]
    if not wide:
        rows.insert(0, Content(""))
    for i, icon in enumerate(mark(20 if wide else 14, height, dark)):
        line = icon + Content("   ") + rows[i] if i < len(rows) else icon
        console.print(line)
    console.print()
