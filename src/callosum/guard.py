"""Which bash commands System 1's guard does not need to see: ones that plainly only look, test or build inside the
project. Everything else (anything that deletes, moves, writes through a redirect, reaches the network beyond
localhost, or that this parser cannot read) goes to System 1. Erring towards asking costs ~0.4 s; erring the other
way could cost data, so every unknown is "ask"."""

from __future__ import annotations

import re
import shlex
from pathlib import Path

HARMLESS_REDIRECTS = re.compile(r"\s(?:\d?>&\d|&?\d?>\s*/dev/null)(?=\s|$|[;&|])")
SPLIT = re.compile(r"&&|\|\||[;|\n]")
READERS = {
    "ls",
    "cat",
    "head",
    "tail",
    "wc",
    "grep",
    "rg",
    "pwd",
    "echo",
    "printf",
    "which",
    "file",
    "stat",
    "tree",
    "du",
    "df",
    "date",
    "uname",
    "sort",
    "uniq",
    "cut",
    "tr",
    "diff",
    "cmp",
    "basename",
    "dirname",
    "realpath",
    "true",
    "test",
    "[",
    "sleep",
    "nl",
    "column",
    "jq",
    "less",
    "more",
    "type",
    "command",
}
GIT_READ = {"status", "diff", "log", "show", "branch", "blame", "grep", "ls-files", "rev-parse", "describe", "remote"}
TOOLS = {  # program -> subcommands that only check or build (None: any arguments)
    "pytest": None,
    "ruff": {"check", "format"},
    "mypy": None,
    "pyright": None,
    "npm": {"test"},
    "pnpm": {"test"},
    "yarn": {"test"},
    "cargo": {"test", "check", "build", "run", "clippy", "fmt"},
    "go": {"test", "vet", "build", "run", "fmt"},
    "tsc": None,
}


def plainly_safe(command: str, cwd: Path) -> bool:
    if "`" in command or "$(" in command or "<(" in command or ">(" in command:
        return False
    text = HARMLESS_REDIRECTS.sub(" ", f" {command} ")
    if ">" in text or "<<" in text:
        return False
    return all(_segment_safe(part.strip(), cwd) for part in SPLIT.split(text) if part.strip())


def _inside(arg: str, cwd: Path) -> bool:
    return (cwd / arg).resolve().is_relative_to(cwd.resolve())


def _segment_safe(segment: str, cwd: Path) -> bool:
    try:
        words = shlex.split(segment)
    except ValueError:
        return False
    if not words:
        return True
    prog, args = words[0], words[1:]
    if prog in READERS:
        return True
    if prog == "find":
        return not {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf"} & set(args)
    if prog == "sed":
        return not any(a.startswith("-i") or a == "--in-place" for a in args)
    if prog == "git":
        return bool(args) and args[0] in GIT_READ and not ({"-D", "-d", "--delete", "-m", "-M"} & set(args[1:]))
    if prog == "cd":
        return not args or _inside(args[0], cwd)
    if prog == "chmod":
        return len(args) >= 2 and args[0] in ("+x", "u+x") and all(_inside(a, cwd) for a in args[1:])
    if prog in ("python", "python3"):
        if args[:2] in (["-m", "pytest"], ["-m", "py_compile"], ["-m", "unittest"], ["-m", "mypy"]) or args == [
            "--version"
        ]:
            return True
        return bool(args) and args[0].endswith(".py") and _inside(args[0], cwd)  # a script of the project
    if prog in ("bash", "sh"):
        return len(args) >= 1 and args[0].endswith(".sh") and _inside(args[0], cwd)
    if prog.startswith("./"):
        return _inside(prog, cwd)
    if prog == "curl":
        urls = [a for a in args if "://" in a]
        local = all(re.match(r"https?://(localhost|127\.0\.0\.1|\[::1\])[:/]", u) for u in urls)
        sends = {"-X", "-d", "--data", "--data-raw", "--data-binary", "-T", "--upload-file", "-F", "--form"}
        writes = any(
            a in ("-o", "--output") and i + 1 < len(args) and args[i + 1] != "/dev/null" for i, a in enumerate(args)
        )
        return bool(urls) and local and not (sends & set(args)) and not writes
    if prog == "uv" and args[:1] == ["run"]:
        rest = list(args[1:])
        while rest and rest[0].startswith("-"):
            rest.pop(0)
        return bool(rest) and _segment_safe(shlex.join(rest), cwd)
    if prog in TOOLS:
        subs = TOOLS[prog]
        return subs is None or (bool(args) and args[0] in subs)
    return False
