"""Evidence saved with a command should agree with the receipt both models see."""

from __future__ import annotations

import pytest

from callosum.verification import outcome


@pytest.mark.parametrize(
    ("output", "failed", "detail"),
    [
        ("...\nRan 3 tests in 0.19s\n\nOK", False, "Ran 3 tests in 0.19s · OK"),
        ("Ran 0 tests in 0.0s\n\nOK", True, "Ran 0 tests"),
        ("Ran 5 tests in 0.01s\n\nFAILED (failures=2)\n[exit 1]", True, "FAILED (failures=2)"),
        ("1 error expected during setup\n...\n2 passed in 0.19s", False, "2 passed in 0.19s"),
        ("===== 1 failed, 4 passed in 0.02s =====\nfinished", True, "1 failed, 4 passed"),
        ("0 failed, 0 errors", False, "0 failed, 0 errors"),
        ("\x1b[31m1 error in 0.02s\x1b[0m\nfinished", True, "1 error in 0.02s"),
        ("no tests ran in 0.02s\n[exit 5]", True, "no tests ran"),
        ("# tests 4\n# pass 3\n# fail 0\n# skipped 1\n# duration_ms 0.9", False, "3 passed, 1 skipped"),
        ("ℹ tests 5\nℹ pass 5\nℹ fail 0\nℹ duration_ms 0.04", False, "5 passed"),
        ("ℹ tests 3\nℹ pass 2\nℹ fail 1\nℹ cancelled 0\n[exit 1]", True, "1 failed"),
        ("ℹ tests 0\nℹ pass 0\nℹ fail 0\nℹ duration_ms 0.04", True, "No tests"),
        ("?  app/handlers  [no test files]\n?  app/views  [no test files]", True, "No tests"),
        ("ok   app/handlers\t0.030s\n?    app/views  [no test files]", False, "app/handlers"),
        ("?    app/views  [no test files]\nok    app/handlers (cached)", False, "app/handlers"),
        ("ok  app/handlers\t0.012s\nFAIL app/views 0.001s\nFAIL", True, "app/views"),
        ("test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out", True, "No tests"),
        ("test result: ok. 6 passed; 0 failed\ntest result: ok. 0 passed; 0 failed", False, "6 passed"),
        ("test result: FAILED. 1 passed; 1 failed\nerror: test failed, to rerun pass --lib", True, "1 failed"),
        ("Tests:       1 failed, 42 passed, 43 total\nTime: 0.001", True, "1 failed"),
    ],
)
def test_runner_summary(output, failed, detail):
    failure, tail = outcome(output)
    assert failure is failed and detail in tail


def test_interpreter_hint_only_describes_the_local_path(tmp_path, monkeypatch):
    from callosum import prompts

    monkeypatch.setattr(prompts.shutil, "which", lambda name: name if name == "python3" else None)
    rules, env = prompts.system_prompt(tmp_path)
    assert "Local shell: use `python3`" in env
    assert "Local shell" not in rules
    monkeypatch.setattr(prompts.shutil, "which", lambda name: name)
    assert "Local shell" not in prompts.system_prompt(tmp_path)[1]
    monkeypatch.setattr(prompts.shutil, "which", lambda name: None)
    assert "Local shell" not in prompts.system_prompt(tmp_path)[1]


def test_local_private_tmp_hint_depends_on_actual_access(tmp_path, monkeypatch):
    from callosum import prompts

    private = tmp_path / 'private "temp" $(ignore)'
    private.mkdir()
    writable = {str(private)}

    def access(name, mode):
        assert mode & prompts.os.W_OK
        return str(name) in writable

    monkeypatch.setattr(prompts.os, "access", access)
    monkeypatch.setattr(prompts.shutil, "which", lambda name: name)
    monkeypatch.setenv("TMPDIR", str(private))
    rules, env = prompts.system_prompt(tmp_path)
    assert '"$TMPDIR"' in env and "tempfile.TemporaryDirectory()" in env
    assert str(private) not in env and "$TMPDIR" not in rules

    writable.add("/tmp")
    assert "$TMPDIR" not in prompts.system_prompt(tmp_path)[1]
    writable.clear()
    assert "$TMPDIR" not in prompts.system_prompt(tmp_path)[1]
    monkeypatch.setenv("TMPDIR", ".")
    writable.add(".")
    assert "$TMPDIR" not in prompts.system_prompt(tmp_path)[1]
    monkeypatch.delenv("TMPDIR")
    assert "$TMPDIR" not in prompts.system_prompt(tmp_path)[1]
