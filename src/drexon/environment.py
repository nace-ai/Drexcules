"""Keep provider keys with the clients, out of project commands and local helpers."""

from __future__ import annotations

import os

from drexon.llm.registry import PROVIDERS
from drexon.names import setting

CREDENTIALS = {"DREX_API_KEY", "NACE_API_KEY", "TAVILY_API_KEY"} | {
    spec.api_key_env for spec in PROVIDERS.values() if spec.api_key_env
}


def process_env() -> dict[str, str]:
    """Retain project configuration. A user can explicitly share named keys with a project."""
    share = {key.strip() for key in setting("PASS_ENV").split(",")}
    hidden = CREDENTIALS - share
    return {name: value for name, value in os.environ.items() if name not in hidden}


def scratch_hint() -> str:
    """Suggest the configured temporary folder only when the local shell cannot write to /tmp.

    Use the environment variable by name. Its value need not be shared with either model.
    """
    tmp = os.environ.get("TMPDIR")
    if os.name == "posix" and tmp and os.path.isabs(tmp):
        mode = os.W_OK | os.X_OK
        if not os.access("/tmp", mode) and os.path.isdir(tmp) and os.access(tmp, mode):
            return (
                "Local shell cannot write to /tmp. For scratch files and temporary backups use a fresh "
                'directory under "$TMPDIR" or Python tempfile.TemporaryDirectory(). Keep these out of the project.'
            )
    return ""
