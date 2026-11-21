"""An image a look or a read names reaches the model as an image, not as "not a text file"."""

from __future__ import annotations

import asyncio
import base64
import time
from pathlib import Path

from callosum.images import image_part, images_in, unescape
from callosum.llm.messages import ToolCall
from callosum.tools import Toolbox

# a 1x1 red PNG
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="
)


def test_a_shell_escaped_path_is_the_files_name():
    assert unescape(r"/tmp/Screenshot\ 2026-11-21\ at\ 3.35.36 PM.png") == "/tmp/Screenshot 2026-11-21 at 3.35.36 PM.png"


def test_an_image_with_spaces_in_its_name_is_stored_for_the_providers(tmp_path: Path):
    shot = tmp_path / "Screenshot 2026-11-21 at 3.35.36 PM.png"
    shot.write_bytes(PNG)
    part = image_part(shot, shot.name)
    assert part is not None and part.mime == "image/png" and Path(part.path).read_bytes()
    escaped = str(shot).replace(" ", "\\ ")
    assert [p.sha256 for p in images_in(tmp_path, f"src/app.py\n{escaped}")] == [part.sha256]
    assert image_part(tmp_path / "missing.png", "x") is None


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
