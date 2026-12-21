"""Render DREXCULES's two SVG marks from the same contours as the terminal.

uv run --no-dev python scripts/readme_assets/lion.py
"""

from pathlib import Path

from drexcules.tui.lion import GROUND, HEIGHT, HERO, PELT, WIDTH
from drexcules.tui.theme import DARK, LIGHT

OUT = Path(__file__).resolve().parents[2] / "docs" / "assets"


def path(contours):
    return " ".join("M" + " ".join(f"{v:g}" for v in points) + "Z" for points in contours)


def svg(palette: dict[str, str], ground: str = "") -> str:
    back = f'\n  <path fill="{ground}" d="{path(GROUND)}"/>' if ground else ""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" fill-rule="evenodd">
  <title>DREXCULES</title>
  <defs>
    <linearGradient id="gilt" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="{palette["gilt"]}"/>
      <stop offset="0.45" stop-color="{palette["s1"]}"/>
      <stop offset="1" stop-color="{palette["bronze"]}"/>
    </linearGradient>
  </defs>{back}
  <path fill="url(#gilt)" d="{path(PELT)}"/>
  <path fill="{palette["hero"]}" d="{path(HERO)}"/>
</svg>
'''


if __name__ == "__main__":
    (OUT / "lion-dark.svg").write_text(svg(DARK), encoding="utf-8")
    # On paper the mark keeps its dark colours on a ground of ink, as in the source art.
    (OUT / "lion-light.svg").write_text(svg(DARK, ground=LIGHT["ink"]), encoding="utf-8")
