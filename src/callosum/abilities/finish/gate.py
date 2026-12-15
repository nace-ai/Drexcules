"""The finish gate: before the work ends, each file the request changed that Python can read as code or data (.py,
.json, .toml) must still read. It is a fact, so code checks it, not System 1, in milliseconds, and it costs a step
only when it finds something. After Mingbird's executable completion guards (arXiv 2610.02001: on 2-9B models,
keeping only its re-read of the task cost 0.10 of the score on 18 tasks). A file that did not read before the change
either is not the change's doing and is left alone. Python code is read as the project's Python reads it (a newer
Python's syntax is not a break), and a .json file with comments as JSON with comments (tsconfig.json, VS Code's)."""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import tomllib
import warnings
from pathlib import Path

from callosum.environment import git_executable, process_env
from callosum.secret_files import secret

SUFFIXES = {".py", ".json", ".toml"}
MAX_BYTES = 2_000_000  # a data file this big is not hand-written: not worth parsing at every end
STRING = r'"(?:\\.|[^"\\])*"'  # matched first, so a // or a comma inside a string stays
COMMENT = re.compile(rf"{STRING}|//[^\n]*|/\*.*?\*/", re.S)
TRAILING = re.compile(rf"{STRING}|,(?=\s*[}}\]])")


def problem(text: str, suffix: str) -> str | None:
    """Why `text` does not parse as a `suffix` file, or None."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # an invalid escape is a warning, not a broken file
            if suffix == ".py":
                compile(text, "<file>", "exec", flags=ast.PyCF_ONLY_AST, dont_inherit=True)
            elif suffix == ".json":
                return _json_problem(text)
            elif suffix == ".toml":
                tomllib.loads(text)
    except SyntaxError as e:
        return f"line {e.lineno}: {e.msg}"
    except ValueError as e:  # JSON's and TOML's errors, a null byte in Python
        return str(e)
    return None


def broken(cwd: Path, paths: list[str], kept: dict[str, str] | None = None) -> list[str]:
    """Check only paths changed under the working directory, including in nested checkouts."""
    root, git = _top(cwd)
    out = []
    for rel in paths:
        path = cwd / rel
        try:
            if path.suffix not in SUFFIXES or secret(rel) or path.is_symlink():
                continue
            resolved = path.resolve()
            if not resolved.is_relative_to(cwd.resolve()) or secret(resolved.as_posix()):
                continue
            if not path.is_file() or path.stat().st_size > MAX_BYTES:
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, ValueError, RuntimeError):
            continue
        if (why := problem(text, path.suffix)) is None:
            continue
        # The user's uncommitted work takes precedence over HEAD in either direction.
        before = kept.get(rel) if kept else None
        if before is None and git and resolved.is_relative_to(root.resolve()):
            before = _at_head(root, resolved.relative_to(root.resolve()).as_posix())
        if before is not None and problem(before, path.suffix) is not None:
            continue
        if path.suffix == ".py" and _parses_with(_python(root, cwd), path):
            continue
        out.append(f"{rel}: {why}")
    return out


def _json_problem(text: str) -> str | None:
    try:
        json.loads(text)
        return None
    except ValueError as e:
        lenient = _drop(COMMENT, text)
        if lenient == text:  # no comments: plain JSON, held to plain JSON's rules
            return str(e)
        try:
            json.loads(_drop(TRAILING, lenient))  # JSON with comments allows trailing commas too
            return None
        except ValueError:
            return str(e)


def _drop(pattern: re.Pattern, text: str) -> str:
    return pattern.sub(lambda m: m[0] if m[0].startswith('"') else "", text)


def _python(*folders: Path) -> str | None:
    """The project's Python: its virtualenv's, else the one on the PATH (as System 2's commands find it)."""
    for folder in folders:
        for venv in (".venv", "venv"):
            if (exe := folder / venv / "bin" / "python").exists():
                return str(exe)
    return shutil.which("python3") or shutil.which("python")


def _parses_with(python: str | None, path: Path) -> bool:
    """`python` reads the file as code: the project's Python may be newer than Callosum's (or a Python 2)."""
    if python is None:
        return False
    code = "import ast, sys; compile(open(sys.argv[1], 'rb').read(), sys.argv[1], 'exec', ast.PyCF_ONLY_AST, 1)"
    try:
        return (
            subprocess.run(
                [python, "-c", code, str(path)], env=process_env(), capture_output=True, timeout=10
            ).returncode
            == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


def _top(cwd: Path) -> tuple[Path, bool]:
    try:
        run = subprocess.run(
            [git_executable(), "rev-parse", "--show-toplevel"],
            env=process_env(),
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return cwd, False
    return (Path(run.stdout.strip()), True) if run.returncode == 0 else (cwd, False)


def _at_head(root: Path, rel: str) -> str | None:
    try:
        run = subprocess.run(
            [git_executable(), "show", f"HEAD:{rel}"],
            env=process_env(),
            cwd=root,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return run.stdout if run.returncode == 0 else None
