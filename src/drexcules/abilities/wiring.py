"""Spot a CLI declaration that still needs a consumer before running the suite."""

from __future__ import annotations

import ast
import re
import textwrap
from pathlib import Path

from drexcules.changes import Change
from drexcules.python_source import parse_source
from drexcules.secret_files import secret


def declaration_only(root: Path, change: Change, request: str) -> str:
    """Give a concrete lead, never assert that a flag is unused across the project.

    Limit the hint to a pure insertion on an existing argparse CLI. Another
    edit, a dynamic consumer, or an option with an action of its own is enough
    to defer to the normal check.
    """
    if (
        change.created
        or change.removed != 0
        or not change.path.endswith(".py")
        or ".add_argument(" not in change.preview
    ):
        return ""
    added = [line[1:] for line in change.preview.splitlines() if line.startswith("+")]
    if len(added) != change.added:
        return ""
    try:
        (stmt,) = parse_source(textwrap.dedent("\n".join(added))).body
        if not isinstance(stmt, ast.Expr) or not isinstance(call := stmt.value, ast.Call):
            return ""
        if not isinstance(call.func, ast.Attribute) or call.func.attr != "add_argument":
            return ""
        for arg in call.keywords:
            if arg.arg in {None, "dest"}:
                return ""
            if arg.arg == "action" and not (
                isinstance(arg.value, ast.Constant)
                and arg.value.value in {"store", "store_true", "store_false", "append", "count"}
            ):
                return ""
        (flag,) = [
            a.value
            for a in call.args
            if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value.startswith("--")
        ]
        if not re.fullmatch(r"--[A-Za-z][\w-]*", flag) or not re.search(
            rf"(?<![\w-]){re.escape(flag)}(?![\w-])", request
        ):
            return ""
        path = root.resolve() / change.path
        if path.resolve() != path or not path.is_relative_to(root.resolve()) or secret(str(path)):
            return ""
        if not path.is_file() or path.stat().st_size > 250_000:
            return ""
        body = path.read_text(encoding="utf-8")
    except (OSError, RuntimeError, SyntaxError, ValueError):
        return ""
    dest = flag[2:].replace("-", "_")
    if "argparse" not in body or ".parse_args(" not in body or "vars(" in body or "__dict__" in body:
        return ""
    if re.search(rf"""(?:\.|["']){re.escape(dest)}\b""", body):
        return ""
    return f"The edit in {change.path} only declares {flag}. No use of .{dest} was found in that file."
