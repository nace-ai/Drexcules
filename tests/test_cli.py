"""The command line: what `callosum -p` takes in besides its task."""

from __future__ import annotations

import os

import pytest

from callosum.cli import with_piped


@pytest.mark.parametrize("given", ["piped", "held open", "partial", "terminal"])
def test_what_is_piped_in_goes_with_the_task(given, capsys):
    """`git diff | callosum -p "review this"` dropped the diff. Nothing is read from a terminal, nor waited on for good
    from a pipe a parent holds open and never writes to."""
    read, write = os.openpty() if given == "terminal" else os.pipe()
    if given in ("piped", "partial"):
        os.write(write, b"KeyError: 'done'\n")
        if given == "piped":
            os.close(write)
    with os.fdopen(read) as stdin:
        task = with_piped("explain this error", stdin, wait_s=0.2)
    if given == "piped":
        assert task == "explain this error\n\nKeyError: 'done'"
    else:
        os.close(write)
        if given == "partial":
            assert task == "explain this error\n\nKeyError: 'done'\n[stdin cut after 0.2s before EOF]"
            assert "before EOF" in capsys.readouterr().err
        else:
            assert task == "explain this error"
            assert ("nothing came on stdin" in capsys.readouterr().err) == (given == "held open")


def test_piped_input_is_bounded_and_decodes_split_unicode(tmp_path, monkeypatch, capsys):
    import callosum.cli as cli

    path = tmp_path / "input"
    content = "a" * 8191 + "€" + "b" * 100
    path.write_text(content, encoding="utf-8")
    with path.open(encoding="utf-8") as stdin:
        assert with_piped("review", stdin) == f"review\n\n{content}"
    monkeypatch.setattr(cli, "PIPED_CHARS", 8192)
    with path.open(encoding="utf-8") as stdin:
        assert with_piped("review", stdin) == f"review\n\n{content[:8192]}\n[stdin cut at 8,192 characters]"
    assert "cut at 8,192" in capsys.readouterr().err
