"""The README's GIF: one real session in the TUI, in real time, with the user writing twice while the work runs.

Nothing is replayed or scripted but the user: System 1 is the console's drex, System 2 a real model, and the frames
keep the time they took. The project is a small one made for it (two bugs, and a test suite that takes ~10 s, so
there is work to interrupt). The user asks for the fix, asks "how is it going?" while the tests run, and adds a
wish once the agent has seen the failures.

    set -a; . .env; set +a    # DREX_API_KEY and System 2's key
    uv run --with playwright==1.64.1 --with pillow python scripts/readme_assets/duplex_gif.py [-m MODEL]

Frames are the app's own SVG screenshots, drawn by Chromium (`playwright install chromium` once). `--frames DIR`
keeps the recorded session there, and draws the GIF from it when it is there already.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image

from callosum.cli import parser
from callosum.tui.app import CallosumApp
from callosum.tui.prompt import Prompt

OUT = Path(__file__).resolve().parents[2] / "assets" / "duplex.gif"
SIZE = (180, 48)
FRAME_S = 0.2
HOLD_S = 6.0  # how long the finished session stays before the GIF starts over
WIDTH = 1440
COLOURS = 128
KEY_S = 0.035  # the user's typing, a key

FILES = {
    "money.py": '''"""Amounts of money as whole cents."""


def parse(text):
    """'$3.50' -> 350."""
    dollars, _, cents = text.strip().lstrip("$").partition(".")
    return int(dollars) * 100 + int(cents or 0)


def fmt(cents):
    """350 -> '$3.50'."""
    return f"${cents // 100}.{cents % 100:02d}"
''',
    "test_money.py": """import time

from money import fmt, parse


def test_parse_whole():
    assert parse("$12") == 1200


def test_parse_cents():
    assert parse("$3.05") == 305


def test_parse_one_decimal():
    assert parse("$3.5") == 350


def test_fmt():
    assert fmt(350) == "$3.50"


def test_fmt_negative():
    assert fmt(-150) == "-$1.50"


def test_round_trip_ledger():
    time.sleep(9)  # stands in for a slow suite: a year of ledger entries
    assert all(parse(fmt(c)) == c for c in range(0, 5000, 7))
""",
}
ASK = "the tests are failing, find out why and fix it"
HOW = "how is it going?"
WISH = "keep the dollar sign first for negatives, like $-1.50"


async def record(app: CallosumApp, frames: list[tuple[str, float]], stop: asyncio.Event) -> None:
    """The screen every FRAME_S, each frame with how long it stayed; a screen that did not change is one frame."""
    last = time.monotonic()
    while not stop.is_set():
        svg = app.export_screenshot(title="callosum")
        now = time.monotonic()
        if frames:
            frames[-1] = (frames[-1][0], frames[-1][1] + now - last)
        if not frames or frames[-1][0] != svg:
            frames.append((svg, 0.0))
        last = now
        await asyncio.sleep(FRAME_S)


async def write(app: CallosumApp, pilot, text: str) -> None:
    box = app.query_one("#prompt", Prompt)
    for i in range(1, len(text) + 1):
        box.text = text[:i]
        box.move_cursor(box.document.end)
        await pilot.pause(KEY_S)
    await pilot.pause(0.3)
    await pilot.press("enter")


async def until(pilot, ready, limit_s: float) -> bool:
    end = time.monotonic() + limit_s
    while time.monotonic() < end:
        if ready():
            return True
        await pilot.pause(0.1)
    return False


async def session(model: str, work: Path) -> list[tuple[str, float]]:
    app = CallosumApp(parser().parse_args(["--cwd", str(work), "-m", model]))
    frames: list[tuple[str, float]] = []
    async with app.run_test(size=SIZE) as pilot:
        stop = asyncio.Event()
        recorder = asyncio.create_task(record(app, frames, stop))
        await pilot.pause(1.0)
        await write(app, pilot, ASK)
        rt = app.runtime
        assert rt is not None
        # the tests are running: the question a plain agent loop answers only when they end
        await until(pilot, lambda: any(j.status == "running" and j.elapsed > 3 for j in rt.jobs.values()), 90)
        await write(app, pilot, HOW)
        # the agent has seen the failures: a wish that changes the fix
        await until(pilot, lambda: rt.steps >= 2 and not any(j.status == "running" for j in rt.jobs.values()), 90)
        await write(app, pilot, WISH)
        await pilot.pause(1.0)
        await asyncio.wait_for(rt.wait_idle(), 300)
        await pilot.pause(1.5)
        stop.set()
        await recorder
    frames[-1] = (frames[-1][0], HOLD_S)
    return frames


async def gif(frames: list[tuple[str, float]], folder: Path, out: Path) -> None:
    """Frames drawn by Chromium at twice the size and scaled to WIDTH, one palette for all, no dithering so text stays
    sharp."""
    from playwright.async_api import async_playwright

    images: list[Image.Image] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(device_scale_factor=2)
        for i, (svg, _) in enumerate(frames):
            path = folder / f"frame-{i:04d}.svg"
            path.write_text(svg)
            await page.goto(path.as_uri())
            box = await page.evaluate(
                "[document.querySelector('svg').getBBox().width, document.querySelector('svg').getBBox().height]"
            )
            await page.set_viewport_size({"width": int(box[0]), "height": int(box[1])})
            png = path.with_suffix(".png")
            await page.screenshot(path=str(png))
            image = Image.open(png).convert("RGB")
            images.append(image.resize((WIDTH, round(image.height * WIDTH / image.width)), Image.Resampling.LANCZOS))
        await browser.close()
    sample = [*images[:: max(1, len(images) // 8)], images[-1]]  # colours from across the session
    sheet = Image.new("RGB", (images[0].width, images[0].height * len(sample)))
    for i, im in enumerate(sample):
        sheet.paste(im, (0, i * im.height))
    palette = sheet.quantize(colors=COLOURS, method=Image.Quantize.MEDIANCUT)
    paletted = [im.quantize(palette=palette, dither=Image.Dither.NONE) for im in images]
    durations = [max(20, round(seconds * 100) * 10) for _, seconds in frames]
    out.parent.mkdir(parents=True, exist_ok=True)
    paletted[0].save(out, save_all=True, append_images=paletted[1:], duration=durations, loop=0, optimize=True)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-m", "--model", default="anthropic/claude-sonnet-5-5")
    ap.add_argument("-o", "--out", type=Path, default=OUT)
    ap.add_argument("--frames", type=Path, help="keep the recorded session here; draw from it when it is there")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        kept = args.frames / "frames.json" if args.frames else None
        if kept and kept.exists():
            frames = [(svg, seconds) for svg, seconds in json.loads(kept.read_text())]
            (root / "frames").mkdir()
            await gif(frames, root / "frames", args.out)
            print(f"wrote {args.out} ({len(frames)} frames, {args.out.stat().st_size / 1e6:.1f} MB)")
            return
        work = root / "shop"
        work.mkdir()
        for name, text in FILES.items():
            (work / name).write_text(text)
        for command in (
            ["init", "-q"],
            ["add", "-A"],
            ["-c", "user.name=demo", "-c", "user.email=d@e", "commit", "-qm", "money"],
        ):
            await asyncio.to_thread(subprocess.run, ["git", "-C", str(work), *command], check=True)
        os.environ["CALLOSUM_HOME"] = str(root / "home")  # the session's journal stays out of the user's
        frames = await session(args.model, work)
        if kept:
            kept.parent.mkdir(parents=True, exist_ok=True)
            kept.write_text(json.dumps(frames))
        (root / "frames").mkdir()
        await gif(frames, root / "frames", args.out)
        total = sum(seconds for _, seconds in frames)
        print(f"wrote {args.out} ({len(frames)} frames, {total:.0f} s, {args.out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    asyncio.run(main())
