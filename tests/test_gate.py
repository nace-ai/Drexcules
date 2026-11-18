"""The finish gate's facts: which changed files no longer parse, and which were broken before the change."""

from __future__ import annotations

import subprocess

from callosum.abilities.finish.gate import broken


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


def test_json_with_comments_is_read_as_such_and_plain_json_is_held_to_its_rules(tmp_path):
    (tmp_path / "tsconfig.json").write_text(
        '{\n  // the build\n  "compilerOptions": {"outDir": "dist/", "paths": {"@/*": ["src/*"]},}, /* old */\n}\n'
    )
    (tmp_path / "package.json").write_text('{"name": "x", "url": "http://a/*b*/",}')
    (tmp_path / "bad.json").write_text('{\n  // a comment\n  "a": [1 2]\n}\n')
    found = broken(tmp_path, ["tsconfig.json", "package.json", "bad.json"])
    assert [f.split(":")[0] for f in found] == ["package.json", "bad.json"]


def test_python_code_is_read_as_the_projects_python_reads_it(tmp_path):
    """Code Callosum's Python cannot parse, in a project whose own Python can (a newer one): not a break."""
    (tmp_path / "new.py").write_text("try:\n    pass\nexcept ValueError, TypeError:\n    pass\n")  # 3.14's syntax
    venv = tmp_path / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python").write_text("#!/bin/sh\nexit 0\n")  # stands in for a newer Python that reads it
    (venv / "python").chmod(0o755)
    assert broken(tmp_path, ["new.py"]) == []
    (venv / "python").write_text("#!/bin/sh\nexit 1\n")
    assert [f.split(":")[0] for f in broken(tmp_path, ["new.py"])] == ["new.py"]
