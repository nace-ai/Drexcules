"""Built-in Git probes must not search relative to the project."""

import os
from unittest.mock import patch

from drexcules.abilities.finish.gate import _at_head, _top
from drexcules.abilities.search.locate.index import _git_files
from drexcules.workspace.index import ignored


def test_git_probes_skip_relative_path_entries(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for directory in (tmp_path, tmp_path / "bin", tmp_path / "tools"):
        directory.mkdir(exist_ok=True)
        (directory / "git").touch(mode=0o755)
    monkeypatch.setenv("PATH", os.pathsep.join(("", ".", "bin", str(tmp_path / "tools"))))
    with patch("subprocess.run", side_effect=FileNotFoundError) as run:
        _top(tmp_path)
        _at_head(tmp_path, "file")
        _git_files(tmp_path)
        ignored(tmp_path)
    assert [call.args[0][0] for call in run.call_args_list] == [str(tmp_path / "tools/git")] * 4


def test_git_probes_fall_back_without_an_absolute_path(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", ".")
    with patch("subprocess.run", side_effect=AssertionError("unexpected process")):
        assert _top(tmp_path) == (tmp_path, False)
        assert _at_head(tmp_path, "file") is None
        assert _git_files(tmp_path) is None
        assert ignored(tmp_path) == frozenset()
