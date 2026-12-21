"""Package identity and compatibility with settings from before the rename."""

import os
from collections.abc import Mapping

from drexcules import __version__

NAME = "drexcules"
TITLE = "DREXCULES"
USER_AGENT = f"{NAME}/{__version__}"
HOME = "~/.drexcules"
PROJECT_DIR = ".drexcules_code"
OLD_NAMES = (".drexon", ".callosum")  # homes and caches from before the renames, newest first
# Never feed saved sessions or cached file excerpts back into a project search.
PRIVATE_DIRS = frozenset(
    {
        ".drexcules",
        PROJECT_DIR,
        ".drexcules_workspace",
        *(f"{old}{suffix}" for old in OLD_NAMES for suffix in ("", "_code", "_workspace")),
    }
)


def setting(key: str, env: Mapping[str, str] | None = None) -> str:
    """A DREXCULES_* setting takes precedence even if empty, then DREXON_* and CALLOSUM_*, including allow lists."""
    source = os.environ if env is None else env
    for prefix in ("DREXCULES", "DREXON", "CALLOSUM"):
        if f"{prefix}_{key}" in source:
            return source[f"{prefix}_{key}"]
    return ""
