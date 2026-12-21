"""An image file as the model sees it: stored (scaled to fit what the providers accept) and attached to a tool result
as an `ImagePart`, which every provider already sends. `look` and `read` show an image this way; without it a
screenshot the user named came back as "not a text file that can be shown"."""

from __future__ import annotations

import hashlib
import io
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from drexcules.llm.messages import ImagePart

MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
"""The images the providers take; other formats (bmp, tiff) are converted to PNG."""
CONVERTIBLE = frozenset({".bmp", ".tif", ".tiff"})
IMAGE_SUFFIXES = frozenset(MIME) | CONVERTIBLE
MAX_SIDE = 1568
"""The longest side sent: larger images are scaled down (the providers do so anyway, at the cost of the request)."""
MAX_SEND_BYTES = 3_750_000
"""The most an image may weigh as sent: Anthropic refuses an image over 5 MB, and base64 adds a third."""
MAX_READ_BYTES = 50 * 1024 * 1024
STORE = Path(tempfile.gettempdir()) / "drexcules-images"


@dataclass
class Shown:
    """What a tool attaches: the images, and why any named could not be (said in the tool's result)."""

    images: list[ImagePart]
    notes: list[str]


def is_image(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_SUFFIXES


def unescape(raw: str) -> str:
    r"""A path as a shell writes it (`Screenshot\ 2026.png`) as the file's name."""
    return raw.strip().strip("'\"`").replace("\\ ", " ")


def _spaces(name: str) -> str:
    return "".join(" " if c.isspace() else c for c in name)


def on_disk(path: Path) -> Path:
    """`path`, or the one file beside it whose name differs only in its kind of space. macOS names a screenshot
    `Screenshot 2026-12-21 at 1.10.45\u202fAM.png`, with a narrow no-break space before AM, and a model retypes the
    path with a plain one: the screenshot the user named was not found, and the model said it had been deleted."""
    if path.exists() or not path.parent.is_dir():
        return path
    want = _spaces(path.name)
    try:
        found = [p for p in path.parent.iterdir() if _spaces(p.name) == want]
    except OSError:
        return path
    return found[0] if len(found) == 1 else path


def _fit(data: bytes, mime: str | None) -> tuple[bytes, str, int, int]:
    """The image scaled to MAX_SIDE and within MAX_SEND_BYTES: as it is where it already fits, else as PNG, else as
    JPEG at falling quality and size. Raises ValueError where it cannot be made to fit, ImportError without Pillow."""
    from PIL import Image

    with Image.open(io.BytesIO(data)) as img:
        img.load()
        width, height = img.size
        if max(width, height) <= MAX_SIDE and mime is not None and len(data) <= MAX_SEND_BYTES:
            return data, mime, width, height
        img.thumbnail((MAX_SIDE, MAX_SIDE))
        if img.mode not in ("RGB", "RGBA", "L", "LA"):
            img = img.convert("RGBA")
        out = io.BytesIO()
        img.save(out, format="PNG", optimize=True)
        if out.tell() <= MAX_SEND_BYTES:
            return out.getvalue(), "image/png", *img.size
        rgb = img.convert("RGB")
        for side, quality in ((MAX_SIDE, 85), (MAX_SIDE, 70), (1024, 70), (768, 60)):
            rgb.thumbnail((side, side))
            out = io.BytesIO()
            rgb.save(out, format="JPEG", quality=quality, optimize=True)
            if out.tell() <= MAX_SEND_BYTES:
                return out.getvalue(), "image/jpeg", *rgb.size
    raise ValueError("it cannot be made small enough to send")


def image_part(path: Path, source: str) -> ImagePart | str:
    """The image at `path`, stored for the providers, or why it cannot be shown."""
    try:
        size = path.stat().st_size
        if size > MAX_READ_BYTES:
            return f"{source}: {size / 1e6:.0f} MB, too large to show"
        data = path.read_bytes()
    except OSError as e:
        return f"{source}: {e.strerror or e}"
    mime = MIME.get(path.suffix.lower())
    try:
        data, mime, width, height = _fit(data, mime)
    except ImportError:  # Pillow is a dependency; a stripped install still never sends what a provider refuses
        if mime is None or len(data) > MAX_SEND_BYTES:
            return f"{source}: {len(data) / 1e6:.1f} MB or not png/jpg/gif/webp, and Pillow is not installed to fit it"
        width = height = 0
    except Exception as e:  # not an image after all, damaged, or too large to fit
        return f"{source}: could not be shown as an image ({e})"
    digest = hashlib.sha256(data).hexdigest()
    STORE.mkdir(parents=True, exist_ok=True)
    stored = STORE / f"{digest}{'.jpg' if mime == 'image/jpeg' else '.png' if mime == 'image/png' else path.suffix}"
    if not stored.exists():
        tmp = stored.with_name(f"{stored.name}.{os.getpid()}")
        tmp.write_bytes(data)
        tmp.replace(stored)
    return ImagePart(path=str(stored), mime=mime, width=width, height=height, source=source, sha256=digest)


def images_in(cwd: Path, what: str) -> Shown:
    """The image files the lines of a `look` name, each line one path (relative to `cwd`, absolute, or `~/...`)."""
    shown = Shown([], [])
    for line in what.splitlines():
        raw = unescape(line)
        if not raw:
            continue
        path = Path(os.path.expanduser(raw))
        path = on_disk(path if path.is_absolute() else cwd / path)
        if not is_image(path):
            continue
        if not path.is_file():
            # said, or the model takes the code the same look found for the path as its answer
            if path.parent.is_dir():
                shown.notes.append(f"{raw}: no such file")
            continue
        part = image_part(path, raw)
        if isinstance(part, ImagePart):
            shown.images.append(part)
        else:
            shown.notes.append(part)
    return shown
