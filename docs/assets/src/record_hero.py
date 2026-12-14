# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright==1.66.0"]
# ///
"""Record the local HTML illustration with Chromium and ImageMagick 7.

Run `uv run docs/assets/src/record_hero.py`. Set CHROME to your Chrome/Chromium
executable, or install Playwright Chromium. The first frame is the complete
example, so the still image works when animation is disabled.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

HERE = Path(__file__).resolve().parent
DEFAULT = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
CHROME = os.environ.get("CHROME") or (str(DEFAULT) if DEFAULT.exists() else None)
FPS = 10


def record(page: Page, theme: str, directory: Path) -> None:
    page.goto(f"{(HERE / 'hero.html').as_uri()}?theme={theme}&t=0", wait_until="networkidle")
    page.evaluate("document.fonts.ready")
    end, poster = page.evaluate("[window.END, window.POSTER]")
    page.evaluate("render(window.END)")
    if page.evaluate("""Array.from(document.querySelectorAll(".step, .tag, h1")).some(
            e => e.scrollWidth > e.clientWidth || e.getBoundingClientRect().bottom > 600)"""):
        raise ValueError("The illustration overflows. Check the installed fonts.")
    if page.locator(".step.pending").count():
        raise ValueError("The poster must show the full example.")
    page.screenshot(path=HERE.parent / f"drexon-{theme}.png")
    frames: list[tuple[Path, int]] = []
    previous = None
    for frame in range(round(FPS * end)):
        tick = (round(FPS * (end - poster)) + frame) % round(FPS * end)
        state = page.evaluate("t => { render(t); return document.body.innerHTML }", tick / FPS)
        if state == previous:
            path, delay = frames.pop()
        else:
            path, delay = directory / f"{frame:03d}.png", 0
            page.screenshot(path=path)
            previous = state
        frames.append((path, delay + 100 // FPS))
    output = HERE.parent / f"drexon-{theme}.gif"
    args = ["magick", "-limit", "thread", "2", "-loop", "0"]
    for path, delay in frames:
        args.extend(["-delay", str(delay), str(path)])
    subprocess.run([*args, "+dither", "-colors", "192", "+remap", "-layers", "Optimize", str(output)], check=True)
    print(output.name, len(frames), "frames,", output.stat().st_size, "bytes")


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME)
        try:
            page = browser.new_page(viewport={"width": 1200, "height": 600}, device_scale_factor=4 / 3, offline=True)
            for theme in ("dark", "light"):
                with tempfile.TemporaryDirectory() as directory:
                    record(page, theme, Path(directory))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
