"""Paths and atomic writes for the workspace index and derived files."""

from __future__ import annotations

import contextlib
import os
import stat
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO


def file(home: Path, relative: str | Path, *, create: bool = False) -> Path:
    """Never follow a redirected cache directory or overwrite a linked file.

    Validate each component before making a child. A path read back from an
    old index is untrusted too, even when only removing its stale text.
    """
    relative = Path(relative)
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        raise OSError("Invalid path in the document index")
    directory = home.parent
    for part in (home.name, *relative.parts[:-1]):
        directory /= part
        if create:
            directory.mkdir(mode=0o700, exist_ok=True)
        try:
            mode = directory.lstat().st_mode
        except FileNotFoundError:
            continue
        if not stat.S_ISDIR(mode):
            raise OSError(f"Expected a local cache directory at {directory}")
    target = directory / relative.name
    try:
        info = target.lstat()
    except FileNotFoundError:
        return target
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise OSError(f"Expected a regular cache file with no other links at {target}")
    return target


def ensure(home: Path) -> None:
    """Keep derived documents out of version control, even on a direct read."""
    ignore = file(home, ".gitignore", create=True)
    with contextlib.suppress(FileExistsError), ignore.open("x", encoding="utf-8") as out:
        out.write("*\n")


@contextlib.contextmanager
def writer(home: Path, relative: str | Path) -> Iterator[TextIO]:
    """Concurrent readers see the old or the new copy, including on a failed extraction."""
    if not (home / ".gitignore").exists():
        ensure(home)
    target = file(home, relative, create=True)
    with contextlib.ExitStack() as cleanup:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="", dir=target.parent, prefix=".partial-", delete=False
        ) as staged:
            cleanup.callback(Path(staged.name).unlink, missing_ok=True)
            yield staged
        os.replace(staged.name, target)


def publish(home: Path, relative: str | Path, text: str) -> None:
    with writer(home, relative) as out:
        out.write(text)
