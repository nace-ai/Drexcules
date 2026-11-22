"""The command line: what `callosum -p` takes in besides its task."""

from __future__ import annotations

import os

import pytest

from callosum.cli import with_piped


@pytest.mark.parametrize("given", ["piped", "held open", "terminal"])
def test_what_is_piped_in_goes_with_the_task(given, capsys):
    """`git diff | callosum -p "review this"` dropped the diff. Nothing is read from a terminal, nor waited on for good
    from a pipe a parent holds open and never writes to."""
    read, write = os.openpty() if given == "terminal" else os.pipe()
    if given == "piped":
        os.write(write, b"KeyError: 'done'\n")
        os.close(write)
    with os.fdopen(read) as stdin:
        task = with_piped("explain this error", stdin, wait_s=0.2)
    if given == "piped":
        assert task == "explain this error\n\nKeyError: 'done'"
    else:
        os.close(write)
        assert task == "explain this error"
        assert ("nothing came on stdin" in capsys.readouterr().err) == (given == "held open")
