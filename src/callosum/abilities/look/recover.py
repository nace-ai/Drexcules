"""Recover a simple lookup from a held shell call. Never evaluate or execute the command."""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from callosum.abilities.look import engine
from callosum.secret_files import secret
from callosum.workspace.job import too_broad


def local(root: Path, value: str) -> str | None:
    """Accept only literal paths in this project, without following links outside it."""
    try:
        project = root.resolve()
        path = (project / value).resolve(strict=True)
        rel = path.relative_to(project).as_posix()
        if secret(value) or secret(str(path)) or any(s.startswith(".") for s in path.relative_to(project).parts):
            return None
        if path.is_dir() and too_broad(path):
            return None
        return rel if path.is_file() or path.is_dir() else None
    except (OSError, RuntimeError, ValueError):
        return None


async def evidence(root: Path, command: str, budget: int) -> engine.Looked | None:
    """Keep the original refusal. Offer matching source lines as a separate observation."""
    if len(command) > 1024 or re.search(r"[\x00\n`$<>&;()]", command):
        return None
    # A trailing display limit is irrelevant to our own bounded excerpt.
    brief = re.sub(r"\s*\|\s*head(?:\s+-(?:n\s*)?\d+)?\s*$", "", command)
    if "|" in brief:
        return None
    try:
        words = shlex.split(brief)
    except ValueError:
        return None
    if not words:
        return None
    if words[:2] == ["git", "grep"]:
        words.pop(0)
    program, *args = words
    out = engine.Looked()
    if program in ("rg", "grep"):
        flags = ""
        while args and re.fullmatch(r"-[nFrRHhw]+", args[0]):
            flags += args.pop(0)[1:]
        if args and args[0] == "--":
            args.pop(0)
        if not 1 <= len(args) <= 2 or args[0].startswith("-"):
            return None
        query = args[0]
        if not 1 <= len(query) <= 160 or ("F" not in flags and re.search(r"[.\\^*+?{}\[\]]", query)):
            return None
        if "w" in flags and not query.isidentifier():
            return None
        path = local(root, args[1] if len(args) > 1 else ".")
        if path is None:
            return None
        await engine.exact(root, "refs" if "w" in flags else "text", query, budget, out, scope=(path,))
    else:
        start, end = 1, None
        if program == "cat" and len(args) == 1:
            end = engine.RANGE_LINES
        elif program == "head" and (m := re.fullmatch(r"(-(?:n\s*)?(\d{1,5})\s+)?(.+)", " ".join(args))):
            args = [m[3]]
            end = int(m[2] or 10)
        elif (
            program == "sed"
            and len(args) == 3
            and args[0] == "-n"
            and (m := re.fullmatch(r"(\d{1,7}),(\d{1,7})p", args[1]))
        ):
            start, end = int(m[1]), int(m[2])
            args = args[2:]
        elif program == "ls":
            args = [a for a in args if not re.fullmatch("-[lhaAF1]+", a)] or ["."]
        else:
            return None
        if len(args) != 1 or (path := local(root, args[0])) is None:
            return None
        if program == "ls" and (root / path).is_dir():
            return engine.Looked(notes=[engine.listing(root, path)])
        if part := engine.place(root, path, start, end):
            out.parts.append(part)
    return out if out.parts else None
