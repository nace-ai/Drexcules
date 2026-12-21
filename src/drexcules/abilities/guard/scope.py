"""Recognize an explicit request to leave project tests unchanged.

A failing assertion can indicate a conflict between the existing behavior and the request.
"""

from __future__ import annotations

import ast
import os
import re
from collections.abc import Iterator, Set
from itertools import islice
from pathlib import Path
from typing import Literal

from drexcules.commands import REDIRECTS, sed_targets, split_commands, strip_heredocs
from drexcules.llm.messages import ToolCall
from drexcules.python_source import parse_source

Scope = Literal["all", "existing"]

# Keep the vocabulary narrow. "No tests needed", "fix the failing test" and
# "keep tests passing" do not specify which files may be edited.
_TESTS = (
    r"(?:(?:any(?: of)?|the|my|our|these|unit|project|all|original|current|existing|regression)\s+){0,5}"
    r"(?:tests?\s+(?:suite|files?)|tests)\b"
)
_CHANGE = r"(?:(?:touch|edit|alter)(?:ing)?|(?:chang|rewrit|updat|delet|remov)(?:e|ing)|modify(?:ing)?)"
_KEEP = re.compile(
    rf"\b(?:(?:do not|don['’]t|never|without|avoid)\s+{_CHANGE}\s+{_TESTS}"
    rf"|(?:keep|leave)\s+{_TESTS}\s+(?:unchanged|untouched|unmodified|alone|as[- ]is|intact)"
    rf"|{_TESTS}\s+(?:must|should|shall)\s+(?:stay|remain|be left)\s+(?:unchanged|untouched|unmodified|intact)"
    r"|(?P<source>(?:changes? to|edits? to|modify|edit|change|update)\s+(?:only\s+)?non[- ]tests?\s+(?:files?|code)))\b",
    re.I,
)
# "Don't edit non-test files" means the opposite of "edit only non-test files".
_NEGATED = re.compile(r"\b(?:no|not|never|don['’]t|can['’]t|cannot|without|avoid)\s+(?:\w+\s+){0,5}$", re.I)
_ALLOW = re.compile(
    rf"(?:^|[.,!?;]\s+)(?:(?:you\s+(?:may|can)|please|now|actually|go ahead and|instead)\s+){{0,3}}"
    rf"{_CHANGE}\s+{_TESTS}",
    re.I,
)


def protect_tests(request: str) -> Scope | None:
    """Look for an instruction in prose. A later explicit change of scope can replace it."""
    if "test" not in request.lower():
        return None
    scope = None
    for part in request.split("```")[::2]:
        for line in part.splitlines():
            line = line.strip().removeprefix("- ").removeprefix("* ")
            if not line or line.startswith((">", "+", "@@", "# ")):
                continue
            line = re.sub(r"`[^`]*`", " ", line)
            if allow := _ALLOW.search(line):
                scope = None
                line = line[allow.end() :]
            for match in _KEEP.finditer(line):
                if match["source"] and _NEGATED.search(line[max(0, match.start() - 100) : match.start()]):
                    continue
                scope = "existing" if re.search(r"\b(?:existing|original|current)\b", match[0], re.I) else "all"
    return scope


def instruction(scope: Scope) -> str:
    which = "the existing tests" if scope == "existing" else "the tests"
    return f"The user asked to leave {which} unchanged."


def reminder(scope: Scope) -> str:
    return (
        f"{instruction(scope)} Check the implementation against the requested behavior. "
        "If a test expects the old behavior, verify the new behavior separately and report the conflict."
    )


def _test(path: Path) -> bool:
    """Use conventional names in the project. A parent like /tmp/tests is irrelevant."""
    return bool(
        {"tests", "__tests__"}.intersection(path.parts)
        or path.name in ("test.py", "tests.py", "conftest.py")
        or re.fullmatch(r"test_.*\.py|.*_test\.(?:py|go|rs)|.*\.(?:spec|test)\.[cm]?[jt]sx?", path.name)
    )


def _python(source: str) -> Iterator[str]:
    """Simple literal writes, including a path stored in a local variable. Never run the code."""
    if len(source) > 32_000:
        return
    try:
        statements = parse_source(source).body
    except (SyntaxError, ValueError, RecursionError):
        return
    paths: dict[str, str] = {}

    def value(node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return paths.get(node.id, "")
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "Path"
            and len(node.args) == 1
        ):
            return value(node.args[0])
        return ""

    for s in statements:
        if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
            paths[s.targets[0].id] = value(s.value)
        if not isinstance(s, (ast.Assign, ast.Expr, ast.With)):
            continue
        for c in ast.walk(s):
            if not isinstance(c, ast.Call):
                continue
            if isinstance(c.func, ast.Attribute) and c.func.attr in {"write_text", "write_bytes", "unlink"}:
                yield value(c.func.value)
            if isinstance(c.func, ast.Name) and c.func.id == "open" and c.args:
                mode = (
                    value(c.args[1])
                    if len(c.args) > 1
                    else next((value(k.value) for k in c.keywords if k.arg == "mode"), "")
                )
                if any(m in mode for m in "wax+"):
                    yield value(c.args[0])


def _shell(command: str) -> Iterator[str]:
    """Common literal destinations only. Other commands still go through the usual guard."""
    if len(command) > 64_000:
        return
    bodies: list[str] = []
    text = strip_heredocs(command, bodies=bodies)
    inputs = iter(bodies)
    if not text:
        return
    folder = Path()
    for words in split_commands(text) or []:
        program, *args = words
        program = Path(program).name
        python = re.fullmatch(r"python(?:3(?:\.\d+)?)?", program)
        for i, word in enumerate(words[:-1]):
            if word == "<<":
                source = next(inputs, "")
                if python and words[1:i] in ([], ["-"]):
                    yield from (str(folder / f) for f in _python(source) if f)
            if word in REDIRECTS:
                yield str(folder / words[i + 1])
        if program == "cd" and len(args) == 1:
            folder = folder / args[0]
        if program in {"rm", "mv", "tee", "touch"}:
            yield from (str(folder / a) for a in args if not a.startswith("-"))
        if program == "cp" and len(args) >= 2:
            yield str(folder / args[-1])
        if program == "sed" and any(a.startswith(("-i", "--in-place")) for a in args):
            yield from (str(folder / f) for f in sed_targets(args))
        if python and len(args) >= 2 and args[0] == "-c":
            yield from (str(folder / f) for f in _python(args[1]) if f)


def protects(call: ToolCall, root: Path, scope: Scope, created: Set[Path] = frozenset()) -> bool:
    """A match can only hold an action. A miss grants no permissions."""
    if call.name in {"edit", "write"}:
        paths = iter([str(call.arguments.get("path", ""))])
    elif call.name == "bash":
        paths = _shell(str(call.arguments.get("command", "")))
    elif call.name == "py":
        paths = _python(str(call.arguments.get("code", "")))
    else:
        return False
    root = root.resolve()
    for name in islice(paths, 64):
        if not name or len(name) > 4096:
            continue
        try:
            path = (root / os.path.expanduser(name)).resolve()
            if not path.is_relative_to(root) or not _test(path.relative_to(root)):
                continue
            if scope == "all" or (path not in created and path.exists()):
                return True
        except (ValueError, OSError, RuntimeError):
            continue
    return False
