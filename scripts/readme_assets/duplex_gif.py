"""Record a live terminal session with scripted user messages and real model responses.

Use a disposable environment with DREX_API_KEY and the generator key. This runs
project commands and incurs model costs. Keep private files outside the worker.

    uv run python scripts/readme_assets/duplex_gif.py --frames /tmp/demo --capture-only
    uv run --with playwright==1.66.0 python scripts/readme_assets/duplex_gif.py --frames /tmp/demo

The second command renders an existing capture. Set CHROME to a browser executable
or install Playwright Chromium. Unset NO_COLOR before capture to show the colours.
Review the frames before sharing the result.
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image

from drexcules.cli import parser
from drexcules.tui.app import DrexculesApp
from drexcules.tui.prompt import Prompt

OUT = Path(__file__).resolve().parents[2] / "assets" / "duplex.gif"
SIZE = (120, 36)
FRAME_S = 0.3
HOLD_S = 6.0  # how long the finished session stays before the GIF starts over
WIDTH = 1400
COLOURS = 256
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
from xml.etree import ElementTree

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
ASK = "Run the tests and fix money.py. Keep the existing tests."
HOW = "How is it going?"
WISH = "Also parse negative amounts like -$1.50 and add a test."


async def record(app: DrexculesApp, frames: list[tuple[str, float]], stop: asyncio.Event) -> None:
    """The screen every FRAME_S, each frame with how long it stayed; a screen that did not change is one frame."""
    last = time.monotonic()
    while not stop.is_set():
        svg = app.export_screenshot(title="DREXCULES")
        now = time.monotonic()
        if frames:
            frames[-1] = (frames[-1][0], frames[-1][1] + now - last)
        if not frames or frames[-1][0] != svg:
            frames.append((svg, 0.0))
        last = now
        await asyncio.sleep(FRAME_S)


async def write(app: DrexculesApp, pilot, text: str) -> None:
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
    app = DrexculesApp(parser().parse_args(["--cwd", str(work), "-m", model, "--no-session"]))
    frames: list[tuple[str, float]] = []
    async with app.run_test(size=SIZE) as pilot:
        stop = asyncio.Event()
        recorder = asyncio.create_task(record(app, frames, stop))
        await pilot.pause(1.0)
        await write(app, pilot, ASK)
        rt = app.runtime
        assert rt is not None
        if not await until(pilot, lambda: any(j.status == "running" and j.elapsed > 1 for j in rt.jobs.values()), 60):
            raise RuntimeError("No long-running check appeared in this session.")
        await write(app, pilot, HOW)
        await pilot.pause(1.4)
        await write(app, pilot, WISH)
        await pilot.pause(1.0)
        await asyncio.wait_for(rt.wait_idle(), 300)
        await pilot.pause(1.5)
        if app.edits:
            await pilot.press("f3")
            await pilot.pause(2.4)
            if len(app.edits) > 1:
                await pilot.press("left")
                await pilot.pause(2.4)
            await pilot.press("escape")
            await pilot.pause(0.7)
        calls = rt.stats()["model_requests"]
        await write(app, pilot, "/usage")
        await pilot.pause(3.2)
        if not app.screen.query("#usage-data") or rt.stats()["model_requests"] != calls:
            raise RuntimeError("Expected a local view of the completed session.")
        await pilot.press("escape")
        await pilot.pause(0.7)
        stop.set()
        await recorder
    frames[-1] = (frames[-1][0], HOLD_S)
    return frames


async def gif(frames: list[tuple[str, float]], folder: Path, out: Path) -> None:
    """Frames drawn by Chromium at twice the size and scaled to WIDTH, one palette for all, no dithering so text stays
    sharp."""
    from playwright.async_api import async_playwright
    from welcome import BRAILLE  # beside this script, and it needs Playwright too

    images: list[Image.Image] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.environ.get("CHROME"))

        # Use the final viewport from the first draw. Resizing between the first
        # navigation and the screenshot can leave stale, tiled pixels in Chromium.
        box = ElementTree.fromstring(frames[0][0]).attrib["viewBox"].split()
        page = await browser.new_page(
            device_scale_factor=2,
            viewport={"width": round(float(box[2])), "height": round(float(box[3]))},
            java_script_enabled=False,
        )
        allowed = {(folder / f"frame-{i:04d}.svg").as_uri() for i in range(len(frames))}
        await page.route("**/*", lambda route: route.continue_() if route.request.url in allowed else route.abort())
        for i, (svg, _) in enumerate(frames):
            path = folder / f"frame-{i:04d}.svg"
            path.write_text(svg)
            await page.goto(path.as_uri())
            await page.evaluate("""for (const t of document.querySelectorAll('text'))
                t.style.fontFamily = 'Menlo, Consolas, monospace'""")
            await page.evaluate("() => {" + BRAILLE + "}")
            png = path.with_suffix(".png")
            await page.screenshot(path=str(png))
            image = Image.open(png).convert("RGB")
            images.append(image.resize((WIDTH, round(image.height * WIDTH / image.width)), Image.Resampling.LANCZOS))
        await browser.close()
    # Include the two-tone artwork as well as the longer-lived transcript.
    # Otherwise the palette can assign the wordmark the same grey as the labels.
    sample = [images[min(3, len(images) - 1)], *images[:: max(1, len(images) // 8)], images[-1]]
    sheet = Image.new("RGB", (images[0].width, images[0].height * len(sample)))
    for i, im in enumerate(sample):
        sheet.paste(im, (0, i * im.height))
    palette = sheet.quantize(colors=COLOURS, method=Image.Quantize.MEDIANCUT)
    paletted = [im.quantize(palette=palette, dither=Image.Dither.NONE) for im in images]
    durations = [max(20, round(seconds * 100) * 10) for _, seconds in frames]
    out.parent.mkdir(parents=True, exist_ok=True)
    paletted[0].save(out, save_all=True, append_images=paletted[1:], duration=durations, loop=0, optimize=True)


def check(work: Path) -> None:
    """Keep a recording only after independently checking the example and the original test bodies."""

    def tests(source: str) -> set[str]:
        return {
            ast.dump(node)
            for node in ast.parse(source).body
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
        }

    original = tests(FILES["test_money.py"])
    actual = tests((work / "test_money.py").read_text())
    if not original < actual:
        raise RuntimeError("Expected the original tests and an additional test for negative amounts.")
    subprocess.run(["python3", "-m", "pytest", "-q"], cwd=work, check=True, timeout=60)
    subprocess.run(
        [sys.executable, "-c", 'import money, sys; sys.exit(money.parse("-$1.50") != -150)'],
        cwd=work,
        check=True,
        timeout=10,
    )


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-m", "--model", default="anthropic/claude-sonnet-5-5")
    ap.add_argument("-o", "--out", type=Path, default=OUT)
    ap.add_argument("--frames", type=Path, required=True, help="folder for the recording")
    ap.add_argument("--capture-only", action="store_true", help="record only, without launching a browser")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        kept = args.frames / "frames.json"
        if args.capture_only and kept.exists():
            ap.error("This recording already exists. Choose another --frames folder.")
        if not args.capture_only:
            if not kept.is_file():
                ap.error("Missing frames.json. Capture a session with --capture-only first.")
            frames = [(svg, seconds) for svg, seconds in json.loads(kept.read_text())]
            # Textual can draw an empty shell before mounting the welcome view.
            # Use the first painted welcome as the poster in clients that pause GIFs.
            start = next((i for i, (svg, _) in enumerate(frames[:5]) if "F4" in svg and "F5" in svg), 0)
            frames = frames[start:]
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
        os.environ["DREXCULES_HOME"] = str(root / "home")  # the session's journal stays out of the user's
        frames = await session(args.model, work)
        await asyncio.to_thread(check, work)
        kept.parent.mkdir(parents=True, exist_ok=True)
        with kept.open("x") as f:
            json.dump(frames, f)
        total = sum(seconds for _, seconds in frames)
        print(f"Captured {len(frames)} frames ({total:.0f} s) in {kept}")


if __name__ == "__main__":
    asyncio.run(main())
