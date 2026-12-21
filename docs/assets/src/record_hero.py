# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright==1.66.0"]
# ///
"""Record both README illustrations with Chromium and ImageMagick 7.

Run `uv run docs/assets/src/record_hero.py`. Set CHROME to your Chrome/Chromium
executable, or install Playwright Chromium. Every GIF starts on the same complete
frame as its reduced-motion PNG. The pages load only local assets.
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
FPS = 20


def record(page: Page, source: str, theme: str, directory: Path) -> None:
    page.goto(f"{(HERE / source).as_uri()}?theme={theme}&t=0", wait_until="load")
    page.evaluate("document.fonts.ready")
    height = page.evaluate("document.body.offsetHeight")
    page.set_viewport_size({"width": 1200, "height": height})
    end, poster = page.evaluate("[window.END, window.POSTER]")
    page.evaluate("render(window.END)")
    if page.evaluate("""Array.from(document.querySelectorAll("text, .tag, h1, .claim")).some(e => {
        const r = e.getBoundingClientRect()
        return r.left < 0 || r.right > innerWidth || r.top < 0 || r.bottom > innerHeight ||
            (e instanceof HTMLElement && e.scrollWidth > e.clientWidth)
    })"""):
        raise ValueError("The illustration overflows. Check the installed fonts.")
    name = "drexcules" if source == "hero.html" else "loop"
    still = HERE.parent / f"{name}-{theme}.png"
    page.wait_for_timeout(300)  # let Chrome repaint at the new viewport size, or the still tiles
    page.screenshot(path=still)
    frames: list[tuple[Path, int]] = []
    previous = None
    for frame in range(round(FPS * end)):
        tick = (frame - round(FPS * poster)) % round(FPS * end)
        state = page.evaluate("t => { render(t); return document.body.innerHTML }", tick / FPS)
        if state == previous:
            path, delay = frames.pop()
        else:
            path, delay = directory / f"{frame:03d}.png", 0
            page.screenshot(path=path)
            previous = state
        frames.append((path, delay + 100 // FPS))
    output = HERE.parent / f"{name}-{theme}.gif"
    # Quantize against a single reference. A new palette per frame changes
    # antialiasing even on static labels and defeats GIF delta compression.
    palette = directory / "palette.png"
    subprocess.run(["magick", str(still), "+dither", "-colors", "224", "-unique-colors", str(palette)], check=True)
    args = ["magick", "-limit", "thread", "2", "-loop", "0"]
    for path, delay in frames:
        args.extend(["-delay", str(delay), str(path)])
    subprocess.run([*args, "+dither", "-remap", str(palette), "-layers", "Optimize", str(output)], check=True)
    print(output.name, len(frames), "frames,", output.stat().st_size, "bytes", flush=True)


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME)
        try:
            for source, scale in (("hero.html", 1.25), ("loop.html", 1)):
                page = browser.new_page(device_scale_factor=scale, offline=True)
                for theme in ("dark", "light"):
                    with tempfile.TemporaryDirectory() as directory:
                        record(page, source, theme, Path(directory))
                page.close()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
