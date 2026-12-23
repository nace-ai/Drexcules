"""An image a look or a read names reaches the model as an image, not as "not a text file"."""

from __future__ import annotations

import asyncio
import base64
import time
from pathlib import Path

from drexcules.images import MAX_SEND_BYTES, MAX_SIDE, image_part, images_in, unescape
from drexcules.llm.messages import ImagePart, ToolCall
from drexcules.tools import Toolbox

# a 1x1 red PNG
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="
)


def test_a_shell_escaped_path_is_the_files_name():
    assert (
        unescape(r"/tmp/Screenshot\ 2026-11-21\ at\ 3.35.36 PM.png") == "/tmp/Screenshot 2026-11-21 at 3.35.36 PM.png"
    )


def test_an_image_with_spaces_in_its_name_is_stored_for_the_providers(tmp_path: Path):
    shot = tmp_path / "Screenshot 2026-11-21 at 3.35.36 PM.png"
    shot.write_bytes(PNG)
    part = image_part(shot, shot.name)
    assert isinstance(part, ImagePart) and part.mime == "image/png" and Path(part.path).read_bytes()
    escaped = str(shot).replace(" ", "\\ ")
    assert [p.sha256 for p in images_in(tmp_path, f"src/app.py\n{escaped}").images] == [part.sha256]
    assert isinstance(image_part(tmp_path / "missing.png", "x"), str)


def test_a_screenshot_named_with_a_plain_space_for_macos_narrow_one_is_found(tmp_path: Path):
    shot = tmp_path / "Screenshot 2026-12-21 at 1.10.45\u202fAM.png"  # as macOS names it
    shot.write_bytes(PNG)
    retyped = str(shot).replace("\u202f", " ").replace(" ", "\\ ")  # a model writes a plain space, shell-escaped
    assert len(images_in(tmp_path, retyped).images) == 1
    box = Toolbox(tmp_path)
    read = asyncio.run(box._run(_Job(ToolCall(id="1", name="read", arguments={"path": retyped}))))
    assert read.status == "ok" and len(read.images) == 1


def test_an_image_that_is_not_on_disk_is_said(tmp_path: Path):
    shown = images_in(tmp_path, "gone.png\nno/such/folder/x.png")
    assert shown.images == [] and shown.notes == ["gone.png: no such file"]


def test_a_large_screenshot_is_scaled_and_reencoded_under_the_providers_limit(tmp_path: Path):
    import os

    from PIL import Image

    big = tmp_path / "retina.png"
    Image.frombytes("RGB", (3000, 2000), os.urandom(3000 * 2000 * 3)).save(big)  # noise: ~18 MB as PNG
    assert big.stat().st_size > MAX_SEND_BYTES
    part = image_part(big, big.name)
    assert isinstance(part, ImagePart)
    assert Path(part.path).stat().st_size <= MAX_SEND_BYTES and max(part.width, part.height) <= MAX_SIDE


def test_without_pillow_an_image_over_the_limit_is_not_sent(tmp_path: Path, monkeypatch):
    import sys

    big = tmp_path / "big.png"
    big.write_bytes(PNG + b"\0" * (MAX_SEND_BYTES + 1))
    monkeypatch.setitem(sys.modules, "PIL", None)  # `from PIL import Image` raises ImportError
    shown = images_in(tmp_path, "big.png")
    assert shown.images == [] and "Pillow is not installed" in shown.notes[0]
    small = tmp_path / "small.png"
    small.write_bytes(PNG)
    assert isinstance(image_part(small, "small.png"), ImagePart)


def test_look_and_read_attach_the_image(tmp_path: Path):
    (tmp_path / "shot.png").write_bytes(PNG)
    box = Toolbox(tmp_path)

    async def look(what: str) -> tuple[bool, str]:
        return True, "shot.png: an image, shown with this result"

    box.look = look
    looked = asyncio.run(box._run(_Job(ToolCall(id="1", name="look", arguments={"what": "shot.png"}))))
    assert looked.status == "ok" and len(looked.images) == 1
    read = asyncio.run(box._run(_Job(ToolCall(id="2", name="read", arguments={"path": "shot.png"}))))
    assert read.status == "ok" and len(read.images) == 1 and "an image" in read.content


class _Job:
    """What `Toolbox._run` reads of a job for look and read."""

    def __init__(self, call: ToolCall) -> None:
        self.call, self.started = call, time.monotonic()
