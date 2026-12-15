"""What a `py` program can call besides the standard library: the agent's tools as plain functions, so one program
does a whole piece of work (look, change, check) and prints only what System 2 needs to see."""

from __future__ import annotations

import subprocess
from pathlib import Path

__all__ = ["edit", "read", "sh", "write"]


class Output(str):
    """A command's output; `.code` is its exit status."""

    code: int = 0


def sh(command: str) -> Output:
    """Run a shell command (bash -c) and return what it printed, stdout and stderr together."""
    done = subprocess.run(
        ["bash", "-c", command],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        check=False,
    )
    out = Output(done.stdout)
    out.code = done.returncode
    return out


def read(path: str) -> str:
    return Path(path).read_text(errors="replace")


def write(path: str, text: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text)


def edit(path: str, old: str, new: str) -> None:
    """Replace `old`, which must occur exactly once, with `new`."""
    text = Path(path).read_text()
    if (count := text.count(old)) != 1:
        raise ValueError(f"{path}: the old text occurs {count} times, not once; nothing was changed")
    Path(path).write_text(text.replace(old, new))
