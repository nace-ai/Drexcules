"""The finish gate's facts: which changed files no longer parse, and which were broken before the change."""

from __future__ import annotations

import subprocess

from callosum.gate import broken


def test_a_file_that_no_longer_parses_is_named_with_why(tmp_path):
    (tmp_path / "a.py").write_text("def f(:\n")
    (tmp_path / "b.json").write_text('{"x": 1,}')
    (tmp_path / "c.toml").write_text('x = "ok"\n')
    (tmp_path / "d.txt").write_text("def f(:\n")
    (tmp_path / "e.py").write_text("x = '\\d'\n")  # an invalid escape warns; it parses
    found = broken(tmp_path, ["a.py", "b.json", "c.toml", "d.txt", "e.py", "gone.py"])
    assert [f.split(":")[0] for f in found] == ["a.py", "b.json"] and "line 1" in found[0]


def test_a_file_broken_before_the_change_is_not_the_changes_doing(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "old.py").write_text("print 'py2'\n")
    (tmp_path / "sub" / "new.py").write_text("x = 1\n")
    git = "git init -q && git add -A && git -c user.name=t -c user.email=t@t commit -qm base"
    subprocess.run(git, shell=True, cwd=tmp_path, check=True)
    (tmp_path / "sub" / "old.py").write_text("print 'still py2'\n")
    (tmp_path / "sub" / "new.py").write_text("x = (\n")
    # git status names paths from the top of the work tree, whatever folder the agent works in
    assert broken(tmp_path / "sub", ["sub/old.py", "sub/new.py"]) == ["sub/new.py: line 1: '(' was never closed"]
