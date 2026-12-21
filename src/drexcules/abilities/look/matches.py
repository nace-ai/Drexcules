"""Exact local evidence for System 1. No shell programs, regexes or flags supplied by a model.

All lookups return places in the project. The caller decides how much of each file to open.
A capped or interrupted scan never certifies that a symbol or literal is absent.
"""

from __future__ import annotations

import asyncio
import contextlib
import fnmatch
import os
import re
import stat
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from drexcules.abilities.look import scout
from drexcules.environment import process_env
from drexcules.secret_files import secret
from drexcules.workspace.index import SKIP_DIRS, walk
from drexcules.workspace.job import too_broad

MAX_HITS = 2_000
MAX_BYTES = 2_000_000
MAX_SCAN = 100_000
SCAN_SECONDS = 3.0


@dataclass
class Matches:
    # One line only once even if a name occurs several times on it.
    hits: dict[str, dict[str, list[int]]] = field(default_factory=dict)
    partial: bool = False
    count: int = 0

    def record(self, name: str, path: str, number: int) -> None:
        lines = self.hits.setdefault(name, {}).setdefault(path, [])
        if not lines or lines[-1] != number:
            lines.append(number)
            self.count += 1


def _targets(root: Path, scope: tuple[str, ...]) -> Iterator[tuple[str, os.stat_result]]:
    if not scope:
        yield from walk(root)
        return
    for name in scope:
        base = root / name
        try:
            info = base.lstat()
        except OSError:
            continue
        if stat.S_ISDIR(info.st_mode):
            for rel, st in walk(base):
                yield (Path(name) / rel).as_posix(), st
        elif stat.S_ISREG(info.st_mode) and not secret(name):
            yield name, info


def _scan(root: Path, names: list[str], word: bool, glob: str = "", scope: tuple[str, ...] = ()) -> Matches:
    """A file listing, or the fallback when ripgrep is unavailable. Same regular-file and ignore rules as documents."""
    out = Matches()
    stop = time.monotonic() + SCAN_SECONDS
    pattern = "|".join(map(re.escape, names))
    match = re.compile(rf"\b(?:{pattern})\b" if word else pattern)
    for i, (path, st) in enumerate(_targets(root, scope)):
        if i >= MAX_SCAN or time.monotonic() >= stop:
            out.partial = True
            break
        if glob:
            if fnmatch.fnmatchcase(path, glob) or Path(path).match(glob):
                out.record(glob, path, 0)
        elif st.st_size <= MAX_BYTES:
            try:
                data = (root / path).read_bytes()
            except OSError:
                out.partial = True
                continue
            if b"\x00" in data[:8192]:
                continue
            for number, line in enumerate(data.decode(errors="replace").splitlines(), 1):
                recorded = set()
                for found in match.finditer(line):
                    if found[0] not in recorded:
                        recorded.add(found[0])
                        out.record(found[0], path, number)
                        if len(recorded) == len(names) or out.count >= MAX_HITS:
                            break
                if out.count >= MAX_HITS:
                    break
        if out.count >= MAX_HITS:
            out.partial = True
            break
    return out


async def find(
    root: Path, names: list[str], *, word: bool = True, files: bool = False, scope: tuple[str, ...] = ()
) -> Matches:
    """Find identifiers together, one literal, or a glob of file names. The scan never follows links."""
    names = list(dict.fromkeys(n for n in names if n and "\n" not in n and "\x00" not in n and len(n) <= 256))
    if files and names and (not Path(names[0]).parts or Path(names[0]).is_absolute() or ".." in Path(names[0]).parts):
        return Matches(partial=True)
    if not names or (not scope and too_broad(root)):
        return Matches(partial=True)
    if scope:
        # Explicit inputs bypass ripgrep's normal filtering. Validate the resolved scopes first.
        try:
            if any(
                (root / p).is_symlink()
                or secret(str((root / p).resolve()))
                or ((root / p).is_dir() and too_broad((root / p).resolve()))
                for p in scope
            ):
                return Matches(partial=True)
        except (RuntimeError, OSError, ValueError):
            return Matches(partial=True)
    if files or not scout.RG or (scope and all((root / p).is_file() for p in scope)):
        return await asyncio.to_thread(_scan, root, names, word, names[0] if files else "", scope)
    args = [
        scout.RG,
        "--no-config",
        "--no-ignore-parent",
        "-n",
        "-H",
        "-F",
        "-o",
        "--null",
        "--no-heading",
        "--max-filesize",
        str(MAX_BYTES),
        "-g",
        "!*.noindex/",
        *(["-w"] if word else []),
        *(flag for skip in sorted(SKIP_DIRS) for flag in ("-g", f"!{skip}/")),
        *(flag for n in names for flag in ("-e", n)),
        "--",
        *(scope or (".",)),
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            env=process_env(),
            cwd=root,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        return await asyncio.to_thread(_scan, root, names, word, "", scope)
    out = Matches()
    assert proc.stdout is not None
    try:
        async with asyncio.timeout(SCAN_SECONDS):
            raw_hits = 0
            async for raw in proc.stdout:
                # -o emits every occurrence, even millions on a single minified line.
                raw_hits += 1
                if raw_hits > MAX_HITS * 8:
                    out.partial = True
                    break
                path, _, match = raw.decode(errors="replace").removesuffix("\n").partition("\x00")
                number, _, name = match.partition(":")
                path = path.removeprefix("./")
                if name in names and number.isdecimal() and not secret(path):
                    out.record(name, path, int(number))
                    if out.count >= MAX_HITS:
                        out.partial = True
                        break
            if not out.partial:
                out.partial = await proc.wait() not in (0, 1)
    except (TimeoutError, ValueError):
        out.partial = True
    finally:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.communicate()  # drain the pipe so a cancelled or capped job cannot keep the loop alive
    return out
