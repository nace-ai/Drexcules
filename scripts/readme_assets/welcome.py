"""Capture both welcome themes offline. Use CHROME to select a browser instead of Playwright Chromium.

uv run --with playwright==1.66.0 python scripts/readme_assets/welcome.py
"""

from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from playwright.async_api import async_playwright

from drexcules.cli import build, parser
from drexcules.tui.app import DrexculesApp

OUT = Path(__file__).resolve().parents[2] / "docs" / "assets"
# Browsers draw braille from a font with pinpoint dots. Terminals such as Ghostty, kitty and WezTerm draw each
# dot as a disc filling its share of the cell, so the capture does the same.
BRAILLE = """
const NS = 'http://www.w3.org/2000/svg', BITS = [[0,0,1],[0,1,2],[0,2,4],[1,0,8],[1,1,16],[1,2,32],[0,3,64],[1,3,128]];
for (const t of [...document.querySelectorAll('text')]) {
  const text = t.textContent;
  if (!/[\u2801-\u28ff]/.test(text)) continue;
  const size = parseFloat(getComputedStyle(t).fontSize), line = size * 1.22;
  const cw = parseFloat(t.getAttribute('textLength')) / text.length;
  const x = parseFloat(t.getAttribute('x')), top = parseFloat(t.getAttribute('y')) - size;
  const g = document.createElementNS(NS, 'g');
  g.setAttribute('fill', getComputedStyle(t).fill);
  g.setAttribute('clip-path', t.getAttribute('clip-path'));
  [...text].forEach((ch, i) => {
    const code = ch.codePointAt(0) - 0x2800;
    if (code <= 0 || code > 255) return;
    for (const [dx, dy, bit] of BITS) if (code & bit) {
      const c = document.createElementNS(NS, 'circle');
      c.setAttribute('cx', x + cw * (i + 0.27 + 0.46 * dx));
      c.setAttribute('cy', top + line * (0.14 + 0.24 * dy));
      c.setAttribute('r', cw * 0.25);
      g.appendChild(c);
    }
  });
  t.parentNode.insertBefore(g, t);
  const rest = text.replace(/[\u2800-\u28ff]/g, ' ');
  if (rest.trim()) t.textContent = rest; else t.remove();  // a spinner beside words keeps the words
}
"""


async def capture(folder: Path) -> dict[str, str]:
    """No messages, no provider catalogue, no user-specific paths or environment variables."""
    cwd = folder / "checkout"
    cwd.mkdir()
    env = {
        "HOME": str(folder),
        "DREX_API_KEY": "unused",
        "ANTHROPIC_API_KEY": "unused",
        "TERM": "xterm-256color",
        "COLORTERM": "truecolor",
    }
    frames = {}
    with patch.dict(os.environ, env, clear=True):
        args = parser().parse_args(["--cwd", str(cwd), "--no-session"])
        app = DrexculesApp(args, build(args, None))
        app.animation_level = "none"
        async with app.run_test(size=(124, 38)) as pilot:
            for mode in ("dark", "light"):
                app.command("/" + mode, "")
                await pilot.pause(0.4)
                svg = app.export_screenshot(title="DREXCULES")
                if str(folder) in svg or app.rt.s1.usage.asks or app.rt.s2.calls:
                    raise RuntimeError("Unexpected path or model traffic.")
                frames[mode] = svg
    return frames


async def render(folder: Path) -> None:
    frames = await capture(folder)
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.environ.get("CHROME"))
        allowed = {(folder / f"welcome-{mode}.svg").as_uri() for mode in frames}
        for mode, svg in frames.items():
            path = folder / f"welcome-{mode}.svg"
            path.write_text(svg)
            _, _, w, h = ElementTree.fromstring(svg).attrib["viewBox"].split()
            page = await browser.new_page(
                viewport={"width": round(float(w)), "height": round(float(h))},
                java_script_enabled=False,
            )
            await page.route(
                "**/*",
                lambda route: route.continue_() if route.request.url in allowed else route.abort(),
            )
            await page.goto(path.as_uri())
            await page.evaluate("""for (const t of document.querySelectorAll('text'))
                t.style.fontFamily = 'Menlo, Consolas, monospace'""")
            await page.evaluate("() => {" + BRAILLE + "}")
            await page.screenshot(path=str(OUT / f"welcome-{mode}.png"))
            await page.close()
        await browser.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(render(Path(tmp).resolve()))
