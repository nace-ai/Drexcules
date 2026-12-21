"""Trace docs/assets/src/heracles.png into the PELT and HERO contours in src/drexcules/tui/lion.py.

Needs potrace (brew install potrace). The art is gold (the lion pelt) and ivory (Heracles) on black.

    uv run python scripts/readme_assets/trace_mark.py
"""

import json
import re
import subprocess
import tempfile
import textwrap
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from drexcules.tui.lion import HEIGHT, WIDTH

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "docs" / "assets" / "src" / "heracles.png"
LION = ROOT / "src" / "drexcules" / "tui" / "lion.py"
S = 5  # trace at five times the grid, for smooth curves
TOLERANCE = 0.35  # grid units a simplified contour may stray


def layers() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    a = np.asarray(Image.open(ART).convert("RGB")).astype(float) / 255
    ys, xs = np.nonzero(a.mean(2) > 0.35)
    crop = Image.fromarray((a[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1] * 255).astype("uint8"))
    scale = min((WIDTH - 2) / crop.width, (HEIGHT - 2) / crop.height)
    w, h = round(crop.width * scale * S), round(crop.height * scale * S)
    a = np.asarray(crop.resize((w, h), Image.LANCZOS)).astype(float) / 255
    on = a.mean(2) > 0.35
    ivory = on & (a[..., 0] - a[..., 2] < 0.25)
    out = []
    for m in (on & ~ivory, ivory, on):
        canvas = np.zeros((HEIGHT * S, WIDTH * S), bool)
        x, y = (WIDTH * S - w) // 2, (HEIGHT * S - h) // 2
        canvas[y : y + h, x : x + w] = m
        out.append(canvas)
    return out[0], out[1], backdrop(out[2])


def backdrop(on: np.ndarray) -> np.ndarray:
    """The art's outline, a little wider, with its enclosed gaps filled: the ink ground of the light SVG."""
    pad = 4 * S  # room outside the art, so the fill reaches all around it
    img = Image.fromarray(np.pad(on, pad)).convert("L").filter(ImageFilter.MaxFilter(4 * S + 1))
    ImageDraw.floodfill(img, (0, 0), 128)
    return (np.asarray(img) != 128)[pad:-pad, pad:-pad]


def simplify(pts: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    """Ramer-Douglas-Peucker."""
    if len(pts) < 3:
        return pts
    a, b, d = np.array(pts[0]), np.array(pts[-1]), np.array(pts)
    if np.allclose(a, b):
        dist = np.hypot(*(d - a).T)
    else:
        (ux, uy), v = b - a, d - a
        dist = np.abs(ux * v[:, 1] - uy * v[:, 0]) / np.hypot(ux, uy)
    i = int(dist.argmax())
    if dist[i] <= eps:
        return [pts[0], pts[-1]]
    return simplify(pts[: i + 1], eps)[:-1] + simplify(pts[i:], eps)


def trace(mask: np.ndarray, outer: bool = False) -> list[tuple[float, ...]]:
    with tempfile.TemporaryDirectory() as tmp:
        pbm, out = Path(tmp) / "m.pbm", Path(tmp) / "m.json"
        Image.fromarray(~mask).convert("1").save(pbm)
        subprocess.run(["potrace", "-b", "geojson", "-t", "40", "-O", "1.0", str(pbm), "-o", str(out)], check=True)
        features = json.loads(out.read_text())["features"]
    contours = []
    for f in features:
        g = f["geometry"]
        polygons = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        rings = [r for p in polygons for r in (p[:1] if outer else p)]
        for ring in rings:
            pts = simplify([(x / S, HEIGHT - y / S) for x, y in ring], TOLERANCE)  # GeoJSON's y points up
            if pts[0] == pts[-1]:
                pts = pts[:-1]
            if len(pts) >= 3:
                contours.append(tuple(round(v, 1) for p in pts for v in p))
    return contours


def block(name: str, contours: list[tuple[float, ...]]) -> str:
    lines = [f"{name} = ("]
    for c in contours:
        body = ", ".join(f"{v:.1f}".removesuffix(".0") for v in c)
        lines += ["    " + line for line in textwrap.wrap(f"({body}),", 116, break_on_hyphens=False)]
    return "\n".join([*lines, ")"])


if __name__ == "__main__":
    pelt, hero, ground = layers()
    data = "\n".join(
        [block("PELT", trace(pelt)), block("HERO", trace(hero)), block("GROUND", trace(ground, outer=True))]
    )
    source = LION.read_text(encoding="utf-8")
    LION.write_text(re.sub(r"(# fmt: off\n).*?(\n# fmt: on)", lambda m: m[1] + data + m[2], source, flags=re.S))
