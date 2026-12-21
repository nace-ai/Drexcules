"""Read the remaining modules of a small directory the user named.

Only for System 1's own search. A request to see a specific symbol or file keeps
its narrower scope. Large, ambiguous or changing directories use normal ranking.
"""

from __future__ import annotations

import os
from pathlib import Path

from drexcules.abilities.look import engine
from drexcules.abilities.look.scout import CODE
from drexcules.secret_files import secret
from drexcules.workspace.index import SKIP_DIRS, ignored
from drexcules.workspace.job import named_folders

MAX_ENTRIES = 64
MAX_BYTES = 12_000


def modules(root: Path, text: str, seen: engine.Seen, budget: int) -> engine.Looked | None:
    root = root.resolve()
    folders = set(named_folders(text, root)) - {root}
    if len(folders) != 1:
        return None
    folder = folders.pop()
    if not folder.is_relative_to(root):
        return None
    relative = folder.relative_to(root)
    if any(p.startswith(".") or p in SKIP_DIRS or p.endswith(".noindex") for p in relative.parts):
        return None
    skip = ignored(root)
    if any(p.as_posix() in skip for p in (relative, *relative.parents)):
        return None
    files = []
    try:
        with os.scandir(folder) as entries:
            for i, entry in enumerate(entries):
                if i >= MAX_ENTRIES:
                    return None
                name = entry.name
                if name.startswith(".") or Path(name).suffix.lower() not in CODE:
                    continue
                path = (relative / name).as_posix()
                if path in skip or secret(path) or not entry.is_file(follow_symlinks=False):
                    continue
                files.append(path)
                if len(files) > engine.FEW_FILES:
                    return None
        if len(files) < 2:
            return None
        out = engine.Looked(method="folder")
        remaining = min(MAX_BYTES, budget)
        for path in sorted(files):
            file = root / path
            if file.resolve() != file or secret(str(file)) or file.stat().st_size > MAX_BYTES:
                return None
            lines = file.read_text().splitlines()
            if not lines or seen.covers(path, 1, len(lines), share=1):
                continue
            body = "\n".join(lines)
            remaining -= len(body.encode()) + len(path) + 64
            if remaining < 0 or "\x00" in body:
                return None
            out.parts.append(engine.Part(path, 1, len(lines), "the whole file", body))
    except (OSError, UnicodeError, RuntimeError, ValueError):
        return None
    if not out.parts:
        return None
    out.notes.append(
        f"Source files in {relative}/ (direct children): " + ", ".join(Path(p).name for p in sorted(files))
    )
    return out
