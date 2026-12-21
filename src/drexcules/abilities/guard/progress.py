"""Recognize a missing user-specified output while commands keep returning new data."""

from __future__ import annotations

import re
from pathlib import Path

from drexcules.abilities.look.scout import CODE
from drexcules.secret_files import secret

OUTPUT = re.compile(
    r"""^(?:please\s+)?(?:create|build|write|implement)\s+"""
    r"""(?:[\w ,+-]{1,100}?\s+(?:at|in|as|called|named)\s+)?"""
    r"""[\x60"']?([\w./-]+\.[a-zA-Z0-9]+)(?=[\x60"'\s,:;.!]|$)""",
    re.I,
)


def missing_output(root: Path, request: str) -> str | None:
    """A literal source path at the start of a creation request, inside this project."""
    if not (match := OUTPUT.match(request.strip()[:256])):
        return None
    rel = Path(match[1])
    if rel.suffix.lower() not in CODE or ".." in rel.parts:
        return None
    try:
        root = root.resolve()
        path = root / rel
        if not path.is_relative_to(root) or path.resolve() != path or path.exists():
            return None
        name = path.relative_to(root).as_posix()
        if secret(name) or any(p.startswith(".") for p in Path(name).parts):
            return None
        return name
    except (OSError, ValueError, RuntimeError):
        return None
