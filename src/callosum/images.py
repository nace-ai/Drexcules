"""An image file as the model sees it: stored (resized when Pillow is at hand) and attached to a tool result as an
`ImagePart`, which every provider already sends. `look` and `read` show an image this way; without it a screenshot
the user named came back as "not a text file that can be shown"."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

from callosum.llm.messages import ImagePart

MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}
"""The images the providers take; other formats (bmp, tiff) are converted to PNG when Pillow is at hand."""
CONVERTIBLE = frozenset({".bmp", ".tif", ".tiff"})
IMAGE_SUFFIXES = frozenset(MIME) | CONVERTIBLE
MAX_SIDE = 1568
"""The longest side sent: larger images are scaled down (the providers do so anyway, at the cost of the request)."""
MAX_BYTES = 20 * 1024 * 1024
STORE = Path(tempfile.gettempdir()) / "callosum-images"


def is_image(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_SUFFIXES


def unescape(raw: str) -> str:
    r"""A path as a shell writes it (`Screenshot\ 2026.png`) as the file's name."""
    return raw.strip().strip("'\"`").replace("\\ ", " ")


def image_part(path: Path, source: str) -> ImagePart | None:
    """The image at `path`, stored for the providers; None when it cannot be read."""
    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    suffix = path.suffix.lower()
    mime, width, height = MIME.get(suffix), 0, 0
    try:
        import io

        from PIL import Image

        with Image.open(io.BytesIO(data)) as img:
            width, height = img.size
            if max(width, height) > MAX_SIDE or mime is None:
                img.thumbnail((MAX_SIDE, MAX_SIDE))
                width, height = img.size
                out = io.BytesIO()
                if img.mode not in ("RGB", "RGBA", "L", "LA"):
                    img = img.convert("RGBA")
                img.save(out, format="PNG")
                data, mime = out.getvalue(), "image/png"
    except ImportError:
        if mime is None:
            return None
    except Exception:  # not an image after all, or damaged
        return None
    digest = hashlib.sha256(data).hexdigest()
    STORE.mkdir(parents=True, exist_ok=True)
    stored = STORE / f"{digest}{'.png' if mime == 'image/png' else suffix}"
    if not stored.exists():
        tmp = stored.with_suffix(stored.suffix + f".{os.getpid()}")
        tmp.write_bytes(data)
        tmp.replace(stored)
    assert mime is not None
    return ImagePart(path=str(stored), mime=mime, width=width, height=height, source=source, sha256=digest)


def images_in(cwd: Path, what: str) -> list[ImagePart]:
    """The image files the lines of a `look` name, each line one path (relative to `cwd`, absolute, or `~/...`)."""
    parts = []
    for line in what.splitlines():
        raw = unescape(line)
        if not raw:
            continue
        path = Path(os.path.expanduser(raw))
        path = path if path.is_absolute() else cwd / path
        if is_image(path) and (part := image_part(path, raw)) is not None:
            parts.append(part)
    return parts
