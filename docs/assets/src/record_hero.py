# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright==1.66.0"]
# ///
"""Record both README illustrations with Chromium and ffmpeg.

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
    previous = last = None
    count = round(FPS * end)
    for frame in range(count):
        tick = (frame - round(FPS * poster)) % count
        state = page.evaluate("t => { render(t); return document.body.innerHTML }", tick / FPS)
        path = directory / f"{frame:04d}.png"
        if state == previous:
            path.hardlink_to(last)
        else:
            page.screenshot(path=path)
        previous, last = state, path
    output = HERE.parent / f"{name}-{theme}.gif"
    # One palette for every frame. ImageMagick's -layers Optimize requantizes after remapping and bands the lion.
    palette = "split[a][b];[a]palettegen[p];[b][p]paletteuse=dither=none:diff_mode=rectangle"
    source_frames = ["-framerate", str(FPS), "-i", str(directory / "%04d.png")]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *source_frames, "-vf", palette, str(output)], check=True)
    print(output.name, count, "frames,", output.stat().st_size, "bytes", flush=True)


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME)
        try:
            for source in ("hero.html", "loop.html"):
                page = browser.new_page(device_scale_factor=1.25, offline=True)
                for theme in ("dark", "light"):
                    with tempfile.TemporaryDirectory() as directory:
                        record(page, source, theme, Path(directory))
                page.close()
        finally:
            browser.close()


if __name__ == "__main__":
    main()
