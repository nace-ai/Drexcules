"""The finish gate: before the work ends, each file the request changed that Python can read as code or data (.py,
.json, .toml) must still read. It is a fact, so code checks it, not System 1, in milliseconds, and it costs a step
only when it finds something. After Mingbird's executable completion guards (arXiv 2610.02001: on 2-9B models,
keeping only its re-read of the task cost 0.10 of the score on 18 tasks). A file that did not read before the change
either (a newer Python's syntax, JSON with comments) is not the change's doing and is left alone."""

from __future__ import annotations

import ast
import json
import subprocess
import tomllib
import warnings
from pathlib import Path

SUFFIXES = {".py", ".json", ".toml"}
MAX_BYTES = 2_000_000  # a data file this big is not hand-written: not worth parsing at every end


def problem(text: str, suffix: str) -> str | None:
    """Why `text` does not parse as a `suffix` file, or None."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # an invalid escape is a warning, not a broken file
            if suffix == ".py":
                compile(text, "<file>", "exec", flags=ast.PyCF_ONLY_AST, dont_inherit=True)
            elif suffix == ".json":
                json.loads(text)
            elif suffix == ".toml":
                tomllib.loads(text)
    except SyntaxError as e:
        return f"line {e.lineno}: {e.msg}"
    except ValueError as e:  # JSON's and TOML's errors, a null byte in Python
        return str(e)
    return None


def broken(cwd: Path, paths: list[str]) -> list[str]:
    """`path: why` for each changed file that no longer parses. In a git work tree the paths are git's (from the top
    of the tree) and HEAD holds each file as it was; off git they are the folder's, with no before to compare."""
    root, git = _top(cwd)
    out = []
    for rel in paths:
        rel = rel.split(" -> ")[-1].strip('"')  # a rename, as git status shows it
        path = root / rel
        if path.suffix not in SUFFIXES:
            continue
        try:
            if not path.is_file() or path.stat().st_size > MAX_BYTES:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if (why := problem(text, path.suffix)) is None:
            continue
        if git and (before := _at_head(root, rel)) is not None and problem(before, path.suffix) is not None:
            continue
        out.append(f"{rel}: {why}")
    return out


def _top(cwd: Path) -> tuple[Path, bool]:
    try:
        run = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        return cwd, False
    return (Path(run.stdout.strip()), True) if run.returncode == 0 else (cwd, False)


def _at_head(root: Path, rel: str) -> str | None:
    try:
        run = subprocess.run(["git", "show", f"HEAD:{rel}"], cwd=root, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return run.stdout if run.returncode == 0 else None
