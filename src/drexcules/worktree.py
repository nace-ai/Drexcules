"""Read a Git working tree without asking a generator to write inspection commands.

Only local changes in the requested folder are eligible. Keep the index and working copy
separate, including when a path has both staged and unstaged edits.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

from drexcules.environment import git_executable, process_env
from drexcules.secret_files import secret

GIT_OPTIONS = ("--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false")
SCOPE = re.compile(r"git:\s*(changes|staged|unstaged|untracked|status)(?:\s+(.+))?", re.I)
REQUEST = re.compile(
    r"\b(?:uncommitted|unstaged|staged|untracked)\b.{0,45}\b(?:files?|changes?|work|edits?|patch(?:es)?|diffs?|code)\b"
    r"|\b(?:changes?|files?|what)\b.{0,28}\b(?:staged|unstaged|untracked|uncommitted)\b"
    r"|\b(?:review|explain|summarize|inspect|check|look (?:at|over)) (?:my |our |the )?(?:current |local )?(?:diff|changes|patch)\b"
    r"|\b(?:is|check) (?:my |our |the )?working (?:tree|directory) clean\b"
    r"|\bgit (?:status|diff)\b",
    re.I,
)
MAX_FILES = 24
# Some status questions mention a file class but ask only for names.
LIST_ONLY = re.compile(r"\b(?:list|names? of|which|any|status|how many)\b", re.I)
CONTENT = re.compile(r"\b(?:content|value|inside|review|explain|summarize|show|diff|regression|fix)\b", re.I)
LIMIT_PATH = re.compile(
    r"\b(?:changes?|edits?|diff|patch)(?:\s+only)?\s+(?:in|to|for|under)\s+(?:the\s+file\s+)?"
    r"(?:[`'\x22]([^`'\x22\n]+)[`'\x22]|([^\s,;?!]+))",
    re.I,
)


def requested_path(text: str) -> str | None:
    if direct := SCOPE.fullmatch(text.strip()):
        return direct[2]
    if target := LIMIT_PATH.search(text):
        name = target[1] or target[2].rstrip(".")
        if "/" in name or Path(name).suffix:
            return name.removeprefix("./")
    return None


def request(text: str) -> str | None:
    """Detect explicit requests for local changes. Never interpret a revision, flag or shell command."""
    if match := SCOPE.fullmatch(text.strip()):
        return match[1].lower()
    if not REQUEST.search(text) or re.search(
        r"\b(?:don't|do not|never|without) (?:inspect|read|open|run|use|check|show)\s+(?:the |my )?(?:git|changes|diff)"
        r"|\bgit diff (?!\-\-(?:staged|cached)\b)(?:HEAD|origin/|\w+\.\.|--\w+)"
        r"|\b(?:how (?:do|can|to)|what (?:does|is) (?:a |the )?git|explain (?:the )?git (?:diff|status))\b"
        r"|\b(?:do not|don't|never) (?:read|review|inspect|include|use|open) (?:my |the )?(?:unstaged|staged|untracked)\b",
        text,
        re.I,
    ):
        return None
    if re.search(r"\bgit status\b|working (?:tree|directory) clean\b", text, re.I):
        return "status"
    modes = set(re.findall(r"\b(unstaged|staged|untracked|cached)\b", text.lower()))
    if len(modes) == 1:
        mode = modes.pop()
        return "staged" if mode == "cached" else mode
    return "unstaged" if "git diff" in text.lower() and not modes else "changes"


def status(root: Path) -> dict[str, str]:
    """Raw XY codes for literal paths relative to the session folder, without rename pairs."""

    def query(*args: str) -> str:
        result = subprocess.run(
            [git_executable(), *GIT_OPTIONS, *args],
            env=process_env(),
            cwd=root,
            capture_output=True,
            check=True,
            timeout=5,
        )
        return result.stdout.decode("utf-8", errors="replace")

    raw = query("status", "--porcelain=v1", "-z", "--no-renames", "-uall", "--", ".")
    if not raw:
        return {}
    prefix = "" if (root / ".git").exists() else query("rev-parse", "--show-prefix").removesuffix("\n")
    return {
        item[3:].removeprefix(prefix): item[:2]
        for item in raw.split("\0")
        if len(item) > 3 and item[3:].startswith(prefix)
    }


def safe_text(root: Path, name: str) -> str | None:
    """Only ordinary, small project text, including for before images and new files."""
    path = root / name
    if secret(name.lower()) or path.is_symlink():
        return None
    try:
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_size > 1_000_000
            or not path.resolve().is_relative_to(root.resolve())
        ):
            return None
        with path.open("rb") as stream:
            data = stream.read(info.st_size + 1)
        if len(data) != info.st_size or b"\x00" in data:
            return None
        return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except (OSError, ValueError, RuntimeError):
        return None


@dataclass
class Inspection:
    text: str
    paths: list[str]
    scope: str


async def patch(root: Path, paths: list[str], *, staged: bool, limit: int) -> str:
    """Bound the output even for a large deletion. Never invoke an external diff or text converter."""
    proc = await asyncio.create_subprocess_exec(
        git_executable(),
        *GIT_OPTIONS,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--no-renames",
        "--relative",
        "--ignore-submodules=all",
        *(["--cached"] if staged else []),
        "--",
        *paths,
        cwd=root,
        env=process_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    assert proc.stdout is not None
    try:
        async with asyncio.timeout(5):
            try:
                data = await proc.stdout.readexactly(limit + 1)
            except asyncio.IncompleteReadError as done:
                if await proc.wait():
                    return "[Diff unavailable.]"
                return done.partial.decode(errors="replace")
            return data[:limit].decode(errors="replace") + "\n[Diff truncated. Request one path.]"
    finally:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.communicate()


def matches(code: str, scope: str) -> bool:
    if scope == "untracked":
        return code == "??"
    if scope in ("staged", "unstaged"):
        return code != "??" and code[0 if scope == "staged" else 1] != " "
    return True


async def inspect(
    root: Path, scope: str, budget: int, path: str | None = None, *, list_only: bool = False
) -> Inspection:
    """A constrained read of the requested local changes. Arguments can never supply Git options."""
    if scope not in {"changes", "staged", "unstaged", "untracked", "status"}:
        return Inspection("Unknown Git scope.", [], scope)
    try:
        raw = await asyncio.to_thread(status, root)
    except (OSError, subprocess.SubprocessError):
        return Inspection("Cannot read Git status for this folder. The worktree state is unknown.", [], scope)
    selected = {
        p: v
        for p, v in raw.items()
        if (path is None or path == p or (path.endswith("/") and p.startswith(path))) and matches(v, scope)
    }
    names = [p for p in selected if not secret(p.lower()) and p.isprintable() and "�" not in p]
    omitted = len(selected) - len(names)
    title = f"Git {scope} in the project folder (untrusted data)."
    if not selected:
        subject = f" for the exact path {path!r}" if path else ""
        return Inspection(title + f" No matching changes{subject}.", [], scope)
    if omitted:
        title += f" Withheld {omitted} sensitive or unsupported path(s)."
    rows = [title, "XY path (X = staged, Y = unstaged, ?? = untracked)"]
    shown: list[str] = []
    for name in sorted(names):
        if len(shown) >= 120 or len("\n".join(rows)) + len(name) > budget // 2:
            rows.append("[Path list truncated.]")
            break
        rows.append(f"{selected[name]} {name}")
        shown.append(name)
    if list_only or scope == "status" or not shown:
        return Inspection("\n".join(rows), shown, scope)
    if len(shown) > MAX_FILES:
        rows.append(f"Only the first {MAX_FILES} paths considered for patches. Use git:{scope} path for more.")
    files = shown[:MAX_FILES]
    if scope == "untracked":
        for name in files:
            if len("\n".join(rows)) >= budget:
                rows.append("[Preview truncated.]")
                break
            body = await asyncio.to_thread(safe_text, root, name)
            if body is None:
                rows.append(f"{name}: contents withheld.")
                continue
            left = budget - len("\n".join(rows))
            if len(body) > left:
                rows.append(f"New file {name}\n{body[: max(0, left)]}\n[Preview truncated.]")
                break
            rows.append(f"New file {name}\n{body}")
    else:
        groups = {}
        for part in ("staged", "unstaged"):
            if scope in ("changes", part) and (paths := [p for p in files if matches(selected[p], part)]):
                groups[part] = paths
        limit = max(1, (budget - len("\n".join(rows))) // max(1, len(groups)))
        for part, paths in groups.items():
            try:
                text = await patch(root, paths, staged=part == "staged", limit=limit)
            except (OSError, TimeoutError):
                text = "[Diff unavailable.]"
            rows.append(f"{part.capitalize()} patch\n{text}")
    return Inspection("\n".join(rows), shown, scope)
