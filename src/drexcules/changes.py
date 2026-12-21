"""Exact, atomic text changes and small previews for the person watching the work."""

from __future__ import annotations

import contextlib
import difflib
import hashlib
import os
import re
import secrets
import stat
from dataclasses import dataclass
from pathlib import Path

from drexcules.secret_files import secret

MAX_PREVIEW = 2400
MAX_DIFF_INPUT = 500_000


@dataclass(frozen=True)
class Change:
    path: str
    created: bool
    added: int | None = None
    removed: int | None = None
    preview: str = ""
    verified: str = ""  # a precise value verified as part of an atomic data edit


class Conflict(ValueError):
    """No change was made. System 1 can show these locations on the next step."""

    def __init__(self, message: str, lines: list[int] | None = None) -> None:
        super().__init__(message)
        self.lines = lines or []


def _closest(text: str, old: str) -> list[int]:
    """Suggest a location for inspection. Similarity never authorizes a replacement."""
    wanted = sorted({line.strip() for line in old.splitlines() if line.strip()}, key=len, reverse=True)[:4]
    if not wanted or len(text) > MAX_DIFF_INPUT:
        return []
    lines = text.splitlines()
    for anchor in wanted:
        found = [i for i, s in enumerate(lines, 1) if anchor in s]
        if 1 <= len(found) <= 2:
            return found
    anchor = wanted[0][:160]
    close = difflib.get_close_matches(anchor, [s.strip()[:160] for s in lines[:5000]], n=1, cutoff=0.6)
    return [i for i, s in enumerate(lines[:5000], 1) if s.strip()[:160] in close][:2]


def _edit(text: str, old: str, new: str, replace_all: bool) -> tuple[str, int]:
    if not old:
        raise Conflict("old_text must contain the exact text to replace.")
    # Prompts show LF even for CRLF files. Match either ending while retaining every untouched byte.
    pattern = re.compile(r"\r?\n".join(map(re.escape, old.replace("\r\n", "\n").split("\n"))))
    first = pattern.search(text)
    if first is None:
        raise Conflict("old_text was not found. No change made. Copy the current text exactly.", _closest(text, old))
    if not replace_all and pattern.search(text, first.end()):
        count = 0
        lines = []
        for match in pattern.finditer(text):
            count += 1
            if count <= 2:
                lines.append(text.count("\n", 0, match.start()) + 1)
        raise Conflict(f"old_text occurs {count} times. Add context to make it unique or set replace_all.", lines)
    newline = "\r\n" if "\r\n" in text else "\n"
    new = new.replace("\r\n", "\n")

    def substitute(match: re.Match) -> str:
        block = match.group()
        ending = ("\r\n" if "\r\n" in block else "\n") if "\n" in block else newline
        return new.replace("\n", ending)

    return pattern.subn(substitute, text)


def _preview(path: str, old: str, new: str, created: bool, private: bool) -> Change:
    if private or len(old) + len(new) > MAX_DIFF_INPUT:
        return Change(path, created)
    added = removed = shown = 0
    body: list[str] = []
    for i, line in enumerate(difflib.unified_diff(old.splitlines(), new.splitlines(), n=1, lineterm="")):
        if i < 2:  # the client already has the file name
            continue
        added += int(line.startswith("+"))
        removed += int(line.startswith("-"))
        if i < 32 and shown < MAX_PREVIEW:
            body.append(line[:300])
            shown += len(body[-1]) + 1
    return Change(path, created, added, removed, "\n".join(body)[:MAX_PREVIEW])


Fingerprint = tuple[int, bytes]


def fingerprint(data: bytes) -> Fingerprint:
    return len(data), hashlib.sha256(data).digest()


def matches(path: Path, expected: Fingerprint) -> bool:
    """Check the bytes even when a concurrent save kept size and modification time."""
    size, digest = expected
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size != size:
            return False
        with path.open("rb") as source:
            return hashlib.file_digest(source, "sha256").digest() == digest
    except OSError:
        return False


def commit(path: Path, info: os.stat_result | None, content: str | bytes, *, expected: Fingerprint | None) -> None:
    """Commit only after a complete write, in the same directory, to the file we read."""
    tmp = path.with_name(f".drexcules-{secrets.token_hex(10)}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600 if info else 0o666)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content.encode("utf-8") if isinstance(content, str) else content)
        if info is None:
            os.link(tmp, path)  # fail rather than clobber a file created concurrently
            return
        tmp.chmod(stat.S_IMODE(info.st_mode) & 0o777)
        if expected is None or not matches(path, expected):
            raise Conflict("The file changed during the edit. Read the new version before trying again.")
        now = path.lstat()
        if not os.path.samestat(info, now) or (info.st_mtime_ns, info.st_mode) != (now.st_mtime_ns, now.st_mode):
            raise Conflict("The file changed during the edit. Read the new version before trying again.")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


_ALLOW_MISSING = getattr(os.path, "ALLOW_MISSING", None)


def destination(path: Path) -> Path:
    """Allow new files and directories, but surface cycles and inaccessible parents before approval."""
    if _ALLOW_MISSING is not None:
        return Path(os.path.realpath(path, strict=_ALLOW_MISSING))
    # Older patch releases have no ALLOW_MISSING. Non-strict resolve alone can hide a symlink loop.
    with contextlib.suppress(FileNotFoundError):
        path.stat()
    return path.resolve()


def apply(root: Path, path: Path, target: Path, tool: str, args: dict) -> tuple[str, Change | None]:
    """Apply to the checked target. Keep the original path for messages and private-file detection."""
    private = secret(str(path)) or secret(str(target))
    try:
        relative = target.relative_to(root.resolve()).as_posix()
    except ValueError:
        relative = str(target)
    try:
        info = target.stat()
    except FileNotFoundError:
        info = None
    if info is not None:
        if not stat.S_ISREG(info.st_mode) or not os.access(target, os.W_OK):
            raise Conflict(f"Not a writable regular file: {path}")
        data = target.read_bytes()
        expected = fingerprint(data)
        before = data.decode("utf-8")
        del data
        if "\0" in before:
            raise Conflict(f"Refusing to overwrite a binary file: {path}")
    else:
        before = ""
        expected = None
    if tool == "edit":
        if info is None:
            raise Conflict(f"no file at {path}")
        after, count = _edit(before, args["old_text"], args["new_text"], args.get("replace_all", False))
        note = f"edited {path} ({count} replacement{'s' if count > 1 else ''})"
    else:
        after = args["content"]
        verb = "overwrote" if info else "created"
        note = f"{verb} {path} ({len(after.splitlines())} lines)"
    if info is not None and before == after:
        return f"unchanged {path} (already identical)", None
    change = _preview(relative, before, after, info is None, private)
    target.parent.mkdir(parents=True, exist_ok=True)
    commit(target, info, after, expected=expected)
    return note, change
