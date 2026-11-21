"""An image System 2 asks to see reaches it as an image: resized to a bounded size and stored once as a PNG, which
its provider sends with the look's result. Intern's (nace/intern, tools/images.py). Until 21 Nov 2026 a look at an
image said "not a text file that can be shown": on the two Terminal-Bench 4.1 tasks whose input is a picture (a
part's drawing, a page of sheet music) a plain loop's model read it in one step, and System 2 here spent 18 steps
printing the pixels as characters and measuring them, or read note positions out of the PDF's drawing commands."""

from __future__ import annotations

import hashlib
import io
import tempfile
from pathlib import Path

from PIL import Image

from callosum.llm.messages import ImagePart

IMAGES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"})
# Anthropic's guidance: about 1.15 megapixels and 1568 px on the long edge cost the same as anything larger after
# the server downsizes it. Other vision models accept at least this.
MAX_EDGE = 1568
MAX_PIXELS = 1_150_000
STORE = Path(tempfile.gettempdir()) / "callosum-images"


def _fit(width: int, height: int) -> tuple[int, int]:
    scale = min(1.0, MAX_EDGE / max(width, height), (MAX_PIXELS / (width * height)) ** 0.5)
    return max(1, int(width * scale)), max(1, int(height * scale))


def load_image(path: Path, source: str, store: Path = STORE) -> ImagePart:
    """Open an image (the first frame of an animation), resize it to the bounded size, store it as PNG. Raises
    OSError or ValueError for a file that is no image."""
    with Image.open(path) as opened:
        image = opened.copy()
    if image.mode not in ("RGB", "L"):
        background = Image.new("RGB", image.size, "white")
        rgba = image.convert("RGBA")
        background.paste(rgba, mask=rgba.split()[-1])
        image = background
    size = _fit(*image.size)
    if size != image.size:
        image = image.resize(size, Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    data = buffer.getvalue()
    digest = hashlib.sha256(data).hexdigest()
    store.mkdir(parents=True, exist_ok=True)
    stored = store / f"{digest[:24]}.png"
    if not stored.exists():
        stored.write_bytes(data)
    return ImagePart(path=str(stored), mime="image/png", width=size[0], height=size[1], source=source, sha256=digest)
