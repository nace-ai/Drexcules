"""Recognize an explicit request to leave project tests unchanged.

A failing assertion can indicate a conflict between the existing behavior and the request.
"""

from __future__ import annotations

import re
from typing import Literal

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
    r"|(?:changes? to|edits? to|modify|edit|change|update)\s+(?:only\s+)?non[- ]tests?\s+(?:files?|code))\b",
    re.I,
)
_ALLOW = re.compile(
    rf"(?:^|[.,!?]\s+)(?:(?:you\s+(?:may|can)|please|now|actually|go ahead and|instead)\s+){{0,3}}"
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
            if match := _KEEP.search(line):
                scope = "existing" if re.search(r"\b(?:existing|original|current)\b", match[0], re.I) else "all"
    return scope


def reminder(scope: Scope) -> str:
    which = "the existing tests" if scope == "existing" else "the tests"
    return (
        f"The user asked to leave {which} unchanged. Check the implementation against the requested behavior. "
        "If a test expects the old behavior, verify the new behavior separately and report the conflict."
    )
