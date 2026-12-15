"""Render DREXON's two SVG marks from the same contours as the terminal.

uv run --no-dev python scripts/readme_assets/rex.py
"""

from pathlib import Path

from drexon.tui.rex import HEIGHT, JAW, SKULL, WIDTH
from drexon.tui.theme import DARK, LIGHT

OUT = Path(__file__).resolve().parents[2] / "docs" / "assets"


def path(contours):
    return " ".join("M" + " ".join(map(str, points)) + "Z" for points in contours)


def svg(palette: dict[str, str]) -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" fill-rule="evenodd">
  <title>DREXON</title>
  <path fill="{palette["s1"]}" d="{path(SKULL)}"/>
  <path fill="{palette["ink"]}" d="{path(JAW)}"/>
</svg>
'''


if __name__ == "__main__":
    for name, colours in (("dark", DARK), ("light", LIGHT)):
        (OUT / f"rex-{name}.svg").write_text(svg(colours), encoding="utf-8")
