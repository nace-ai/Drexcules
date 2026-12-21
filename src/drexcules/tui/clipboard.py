"""Copying to the system clipboard.

Textual's own `copy_to_clipboard` only writes an OSC 52 escape sequence. Some terminals ignore it (macOS Terminal) or
block it by default, so the TUI said "copied" and the clipboard kept its old value. A native clipboard tool is tried
first; OSC 52 stays as well, since it is the only way to reach the clipboard of a local terminal over SSH.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

#: Commands that read the text from stdin, in the order they are tried.
TOOLS: tuple[tuple[str, ...], ...]
if sys.platform == "darwin":
    TOOLS = (("pbcopy",),)
elif sys.platform.startswith("win"):
    TOOLS = (("clip",),)
else:
    TOOLS = (("wl-copy",), ("xclip", "-selection", "clipboard"), ("xsel", "--clipboard", "--input"))


def copy(text: str) -> bool:
    """Put `text` on the system clipboard with a native tool; whether one took it."""
    if os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"):
        return False  # the tool would fill the remote machine's clipboard, not the one the user sits at
    for command in TOOLS:
        if shutil.which(command[0]) is None:
            continue
        data = text.encode("utf-16-le") if command[0] == "clip" else text.encode("utf-8")
        try:
            done = subprocess.run(command, input=data, capture_output=True, timeout=2, check=False)
        except (OSError, subprocess.SubprocessError):
            continue
        if done.returncode == 0:
            return True
    return False
