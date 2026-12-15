"""Package identity and compatibility with settings from before the rename."""

import os
from collections.abc import Mapping

from drexon import __version__

NAME = "drexon"
TITLE = "DREXON"
USER_AGENT = f"{NAME}/{__version__}"
HOME = "~/.drexon"
PROJECT_DIR = ".drexon_code"
# Never feed saved sessions or cached file excerpts back into a project search.
PRIVATE_DIRS = frozenset(
    {".drexon", PROJECT_DIR, ".drexon_workspace", ".callosum", ".callosum_code", ".callosum_workspace"}
)


def setting(key: str, env: Mapping[str, str] | None = None) -> str:
    """A DREXON_* setting takes precedence even if empty, including allow lists."""
    source = os.environ if env is None else env
    return source.get(f"DREXON_{key}", source.get(f"CALLOSUM_{key}", ""))
