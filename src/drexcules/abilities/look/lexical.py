"""Generate code candidates locally from weighted terms, without model calls."""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

from drexcules.environment import git_executable, process_env
from drexcules.secret_files import secret

if TYPE_CHECKING:
    from drexcules.abilities.look.scout import Term

type Counts = dict[str, dict[str, int]]

# The scout ranks a sample for relevance. It doesn't certify that a term is absent.
OUTPUT_BYTES = 8 * 1024 * 1024
MAX_FILES = 100_000
MAX_BYTES = 256 * 1024 * 1024
MAX_FILE = 2_000_000
SCAN_SECONDS = 6.0
MAX_PAIRS = 100_000


async def output(*argv: str, cwd: Path, seconds: float = SCAN_SECONDS) -> bytes:
    """Keep subprocess output bounded in size and time, including when a task is cancelled. A scan that runs out of
    time gives what it found so far, as the scan without ripgrep does: a rare word over a home folder can take minutes."""
    try:
        if argv[0] == "git":
            argv = (git_executable(), *argv[1:])
        proc = await asyncio.create_subprocess_exec(
            *argv,
            env=process_env(),
            cwd=cwd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except (OSError, ValueError):
        return b""
    assert proc.stdout is not None
    data = bytearray()
    try:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(seconds):
                while len(data) < OUTPUT_BYTES:
                    block = await proc.stdout.read(min(64 * 1024, OUTPUT_BYTES - len(data)))
                    if not block:
                        await proc.wait()
                        break
                    data.extend(block)
    finally:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.communicate()
    return bytes(data)


async def tracked(root: Path) -> list[str]:
    """Git's listing also works below the repository root and fails quietly outside a checkout."""
    data = await output("git", "ls-files", "-z", cwd=root)
    return [item.decode(errors="replace") for item in data.split(b"\0", MAX_FILES)[:-1] if item]


async def counts(
    root: Path, rg: str, terms: list[Term], suffixes: set[str], *, word: bool = False, plain: bool = False
) -> Counts:
    """One ripgrep pass per matching mode. A heading transmits each path only once per file."""
    from drexcules.workspace.index import SKIP_DIRS

    if not terms:
        return {}
    out = await output(
        rg,
        "--no-config",
        "--no-ignore-parent",
        "--only-matching",
        "--fixed-strings",
        "--null",
        "--heading",
        "--color",
        "never",
        "--max-filesize",
        str(MAX_FILE),
        "-g",
        "!*.noindex/",
        *(item for name in sorted(SKIP_DIRS) for item in ("-g", f"!{name}/")),
        *(["-w"] if word else ["-i"] if plain else []),
        *(item for term in terms for item in ("-e", term.text)),
        ".",
        cwd=root,
    )
    result: Counts = {}
    names = {t.text for t in terms}
    pairs = 0
    for section in out.split(b"\n\n", MAX_FILES):
        raw, sep, hits = section.partition(b"\x00")
        if not sep or not raw.startswith(b"./"):
            continue
        path = raw[2:].decode(errors="replace")
        if Path(path).suffix not in suffixes or secret(path):
            continue
        # A generated file can contain millions of occurrences of one word.
        text = hits[: 64 * 1024].decode(errors="replace")
        for name, n in Counter((text.lower() if plain else text).splitlines()).items():
            if name in names:
                result.setdefault(name, {})[path] = n
                pairs += 1
        if pairs >= MAX_PAIRS:
            break
    return result


def scan(root: Path, terms: list[Term], suffixes: set[str]) -> Counts:
    """Without ripgrep, read each file once for all terms. Never spawn one grep per term."""
    from drexcules.workspace.index import walk

    result: Counts = {}
    if not terms:
        return result
    # Keep the literal prefix so Python can jump straight to potential matches.
    # Check the preceding character only on those hits.
    boundary = {t.text: re.compile(re.escape(t.text) + r"(?!\w)") for t in terms if t.word}
    stop = time.monotonic() + SCAN_SECONDS
    volume = pairs = 0
    plain = any(t.plain for t in terms)
    for i, (path, st) in enumerate(walk(root)):
        if i >= MAX_FILES or time.monotonic() >= stop or volume >= MAX_BYTES or pairs >= MAX_PAIRS:
            break
        if st.st_size > MAX_FILE or Path(path).suffix not in suffixes:
            continue
        volume += st.st_size
        try:
            with (root / path).open("rb") as src:
                data = src.read(st.st_size + 1)
        except OSError:
            continue
        if len(data) != st.st_size or b"\0" in data[:8192]:
            continue
        text = data.decode(errors="replace")
        lower = text.lower() if plain else text
        for term in terms:
            part = term.text
            haystack = lower if term.plain else text
            if term.word:
                if part not in text:
                    continue
                n = 0
                for m in boundary[part].finditer(text):
                    start = m.start()
                    if not start or not (text[start - 1].isalnum() or text[start - 1] == "_"):
                        n += 1
                        if n >= 1000:
                            break
            else:
                n = haystack.count(part)
            if n:
                result.setdefault(part, {})[path] = n
                pairs += 1
    return result
