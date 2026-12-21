"""Evidence saved with a command should agree with the receipt both models see."""

from __future__ import annotations

import pytest

from drexcules.verification import outcome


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
    from drexcules import prompts

    monkeypatch.delenv("TMPDIR", raising=False)
    monkeypatch.setattr(prompts.shutil, "which", lambda name: name if name == "python3" else None)
    rules, env = prompts.system_prompt(tmp_path)
    assert "Local shell: use `python3`" in env
    assert "Local shell" not in rules
    monkeypatch.setattr(prompts.shutil, "which", lambda name: name)
    assert "Local shell" not in prompts.system_prompt(tmp_path)[1]
    monkeypatch.setattr(prompts.shutil, "which", lambda name: None)
    assert "Local shell" not in prompts.system_prompt(tmp_path)[1]


def test_local_private_tmp_hint_depends_on_actual_access(tmp_path, monkeypatch):
    from drexcules import environment, prompts

    private = tmp_path / 'private "temp" $(ignore)'
    private.mkdir()
    writable = {str(private)}

    def access(name, mode):
        assert mode & environment.os.W_OK
        return str(name) in writable

    monkeypatch.setattr(environment.os, "access", access)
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


async def test_recover_from_an_unwritable_tmp_without_leaving_a_backup(
    tmp_path, tmp_path_factory, monkeypatch, make_runtime
):
    import asyncio
    import os

    from conftest import bash, cue, say

    private = tmp_path_factory.mktemp("temp files")
    monkeypatch.setenv("TMPDIR", str(private))
    access = os.access
    monkeypatch.setattr(os, "access", lambda name, mode, **kw: str(name) != "/tmp" and access(name, mode, **kw))

    def decide(name, state):
        if name == "move":
            return {"done": 1} if "has just written to the user" in state else {"run": 1}
        return {"routine": 1, "yes": 0}

    def script(messages, choice):
        if len(provider.requests) == 1:
            # Use the observed diagnostic without touching the machine's shared /tmp.
            return bash("printf 'cp: /tmp/budget.bak.xlsx: Operation not permitted\\n' >&2; exit 1")
        if len(provider.requests) == 2:
            second = cue(messages)
            assert "[exit 1]" in second and 'under "$TMPDIR"' in second
            return bash('dir=$(mktemp -d "$TMPDIR/check.XXXXXX") && cp budget.xlsx "$dir/budget.bak.xlsx"')
        return say("Backup made in the private directory.")

    (tmp_path / "budget.xlsx").write_bytes(b"original")
    rt, provider, _, events = make_runtime(decide, script, user_present=False)
    rt.say("Make a temporary backup of budget.xlsx.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert len(provider.requests) == 3
    assert [e["ok"] for e in events if e["type"] == "tool_done"] == [False, True]
    assert [p.read_bytes() for p in private.glob("*/budget.bak.xlsx")] == [b"original"]
    assert {p.name for p in tmp_path.iterdir()} == {"budget.xlsx"}


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("sh -c 'pytest -q | tail -4'", True),
        ("""bash -lc "cd src && uv run --frozen pytest -q" """, True),
        ("relay 'python -m pytest tests | tail -1'", True),
        ("relay 'cd project && python tests/runtests.py app 2>&1 | tail'", True),
        ("python3 manage.py test accounts", True),
        ("relay 'cd app && python -m django test docs | tail'", True),
        ("bash -c 'make check | tail'", True),
        ("echo 'manage.py test accounts'", False),
        ("cat <<'END'\npython tests/runtests.py\nEND", False),
        ("env_log 'pytest -q'", False),
        ("echo 'pytest -q'", False),
        ("tail -n 100 tests/output.log", False),
        ("printf '1 failed in 1s'", False),
        ("relay 'grep test results.log'", False),
        ("python -c 'print(\"pytest\")'", False),
        ("cat <<'END'\nrelay 'pytest'\nEND", False),
        ("relay 'pytest", False),
    ],
)
def test_nested_test_commands_are_distinct_from_log_output(command, expected, monkeypatch):
    from drexcules.verification import wrapped_runner

    monkeypatch.setenv("DREXCULES_ALLOW", "relay")
    assert wrapped_runner(command) is expected


async def test_failed_nested_check_does_not_turn_green_when_tail_exits_zero(make_runtime, tmp_path):
    import asyncio

    from conftest import bash, cue, say

    (tmp_path / "test_nested.py").write_text(
        "import unittest\nclass Tests(unittest.TestCase):\n    def test_bad(self): self.fail('wrong value')\n"
    )

    def decide(name, state):
        if name == "move":
            return {"done": 1} if "has just written to the user" in state else {"run": 1}
        return {"routine": 1, "yes": 0}

    def script(messages, choice):
        if len(provider.requests) == 1:
            return bash("sh -c 'python3 -m unittest test_nested 2>&1 | tail -3'")
        return say("The assertion failed.")

    rt, provider, _, events = make_runtime(decide, script, checks="off")
    rt.say("Check the value.")
    await asyncio.wait_for(rt.wait_idle(), 10)
    completed = [e for e in events if e["type"] == "tool_done"]
    assert len(completed) == 1 and not completed[0]["ok"]
    assert "verification incomplete" in cue(provider.requests[1][0])
