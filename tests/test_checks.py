"""System 1 selects a check, from a closed set, after a successful change."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

from callosum.abilities.checks import Plan, project_check, repeatable
from callosum.tools import Job
from conftest import bash, check_thread, cue, say
from test_loop import call


@pytest.mark.parametrize(
    ("source", "markers", "command"),
    [
        ("app.py", ["pytest.ini"], "python3 -m pytest -q"),
        ("app.py", ["tests/test_app.py", "uv.lock"], "uv run --isolated --offline --frozen python -m pytest -q"),
        ("app.py", ["pytest.ini", "uv.lock", ".venv/bin/pytest"], "uv run --no-sync python -m pytest -q"),
        ("app.py", [], None),
        ("lib.rs", ["Cargo.toml"], "cargo test --offline"),
        ("lib.rs", [], None),
        ("lib.go", ["go.mod"], "go test ./..."),
        ("lib.go", [], None),
        ("index.ts", ["package.json", "pnpm-lock.yaml"], "pnpm test"),
        ("index.tsx", ["package.json", "package-lock.json"], "npm test"),
        ("index.js", ["package.json", "yarn.lock"], "yarn test"),
        ("index.js", ["package.json"], None),
        ("package.json", ["package.json", "yarn.lock"], None),
        ("README.md", ["tests/test_app.py"], None),
    ],
)
def test_project_conventions(tmp_path, source, markers, command):
    (tmp_path / source).touch()
    for filename in markers:
        target = tmp_path / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('{"scripts":{"test":"a command from the manifest"}}' if filename == "package.json" else "")
    assert project_check(tmp_path, [source], set()) == (Plan(command) if command else None)


@pytest.mark.parametrize("body", ["{}", "[]", "{", '{"scripts":{"test":"echo Error: no test specified"}}'])
def test_do_not_assume_a_node_test_script(tmp_path, body):
    (tmp_path / "package-lock.json").touch()
    (tmp_path / "package.json").write_text(body)
    assert project_check(tmp_path, ["index.ts"], set()) is None


def test_focus_only_a_single_readable_project_test(tmp_path):
    for name in ("foo_test.py", "test_bar.py", "test_$(foo).py"):
        (tmp_path / name).touch()
    for tests in (set(), {"foo_test.py", "test_bar.py"}, {"test_$(foo).py"}, {"test_missing.py"}):
        assert project_check(tmp_path, ["bar.py"], tests) == Plan("python3 -m pytest -q")
    assert project_check(tmp_path, ["bar.py"], {"test_bar.py"}) == Plan("python3 -m pytest -q test_bar.py")


@pytest.mark.parametrize(
    ("command", "allowed"),
    [
        ("python3 check.py", True),
        ("uv run --no-sync pytest -q", True),
        ("uv run --isolated --offline --frozen python -m pytest -q", True),
        ("uv run --isolated --with foo python -m pytest", False),
        ("python -m unittest discover", True),
        ("python3 -m pytest tests/test_app.py", True),
        ("cargo test --offline", True),
        ("go test ./...", True),
        ("pnpm test", True),
        ("ruff check .", True),
        ("ruff check --fix .", False),
        ("git status", False),
        ("python3 import_data.py", False),
        ("python3 -c 'print(1)'", False),
        ("python3 check.py --deploy", False),
        ("curl http://localhost:8080", False),
        ("echo pytest", False),
        ("cd tests && pytest", False),
        ("pytest -q; echo ok", False),
        ("pytest -q > output.txt", False),
        ("pytest | tail", False),
        ("pytest '", False),
        ("pytest $TARGET", False),
        ("pytest ../other", False),
        ("pytest --junit-xml=/tmp/x", False),
        ("go test -exec external", False),
        ("npm test --prefix ../other", False),
        ("python3 -m py_compile /some/other.py", False),
    ],
)
def test_repeat_only_local_test_commands(tmp_path, command, allowed):
    (tmp_path / "check.py").touch()
    assert repeatable(Job(bash(command).tool_calls[0], 1), tmp_path) is allowed


def example(tmp_path, monkeypatch):
    (tmp_path / "calc.py").write_text("def add(a, b): return a - b\n")
    (tmp_path / "test_calc.py").write_text("from calc import add\ndef test_calc(): assert add(2, 3) == 5\n")
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}{os.pathsep}{os.getenv('PATH', '')}")
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")


def decide(name, state):
    if name == "move":
        if "project has a local check" in state.split("NOW")[-1] or "can run that one again" in state.split("NOW")[-1]:
            return {"check": 1}
        if "System 1's own check" in state and "(ok)" in state.rsplit("System 1's own check", 1)[1]:
            return {"done": 1}
        return {"edit": 1}
    return {"finish": {"receipt": 1}}.get(name, {"routine": 1, "yes": 0})


async def test_first_project_check_takes_no_generation(make_runtime, tmp_path, monkeypatch):
    example(tmp_path, monkeypatch)
    fix = call("edit", path="calc.py", old_text="a - b", new_text="a + b")
    rt, provider, _, events = make_runtime(decide, lambda *_: fix, user_present=False)
    rt.say("Fix addition and run the tests.")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert len(provider.requests) == 1
    checks = [e for e in events if e["type"] == "tool_start" and e.get("own")]
    assert len(checks) == 1 and checks[0]["summary"] == "python3 -m pytest -q"
    assert any(e.get("receipt") and "pytest" in e["text"] for e in events)


async def test_new_check_failure_is_evidence_for_the_next_change(make_runtime, tmp_path, monkeypatch):
    example(tmp_path, monkeypatch)
    steps = iter(
        [
            call("edit", path="calc.py", old_text="a - b", new_text="a * b"),
            call("edit", path="calc.py", old_text="a * b", new_text="a + b"),
        ]
    )
    rt, provider, _, events = make_runtime(decide, lambda *_: next(steps), user_present=False)
    rt.say("Fix addition and run the tests.")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert len(provider.requests) == 2
    check_thread(provider.requests[1][0])
    evidence = cue(provider.requests[1][0])
    assert "it failed" in evidence and "test_calc.py" in evidence and "== 5" in evidence
    assert "again" not in evidence
    assert len([e for e in events if e["type"] == "tool_start" and e.get("own")]) == 2


@pytest.mark.parametrize(
    ("checks", "request_text"),
    [
        ("off", "Fix addition."),
        ("s2", "Fix addition. Do not run any tests."),
        ("s1", "Fix addition but skip tests."),
    ],
)
async def test_skipped_check_is_never_offered(make_runtime, tmp_path, monkeypatch, checks, request_text):
    example(tmp_path, monkeypatch)
    steps = iter([call("edit", path="calc.py", old_text="a - b", new_text="a + b"), say("Fixed.")])

    def rule(name, state):
        if name == "move":
            return {"done" if "calc.py (ok)" in state or "Fixed." in state else "edit": 1}
        return decide(name, state)

    rt, _, s1, events = make_runtime(rule, lambda *_: next(steps), user_present=False, checks=checks)
    rt.say(request_text)
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert "check" not in [o for kind, options in s1.options if kind == "move" for o in options]
    assert not any(e.get("own") and e["type"] == "tool_start" for e in events)


async def test_reproduce_edit_verify_requires_only_the_edit_generation(make_runtime, tmp_path, monkeypatch):
    example(tmp_path, monkeypatch)

    def rule(name, state):
        if name == "move":
            now = state.split("NOW")[-1]
            if "Check requested by the user" in now or "can run that one again" in now:
                return {"check": 1}
            if "(ok)" in state.rsplit("System 1's own check", 1)[-1]:
                return {"done": 1}
            return {"edit": 1}
        return {"finish": {"receipt": 1}}.get(name, {"yes": 0, "routine": 1})

    steps = iter([call("edit", path="calc.py", old_text="a - b", new_text="a + b")])
    rt, provider, _, events = make_runtime(rule, lambda *_: next(steps), user_present=False)
    rt.say("Run the tests and fix the failure.")
    await asyncio.wait_for(rt.wait_idle(), 6)
    assert len(provider.requests) == 1
    shown = cue(provider.requests[0][0])
    assert "it failed" in shown and "test_calc" in shown and "return a - b" in shown
    assert [e["name"] for e in events if e["type"] == "tool_start"] == ["bash", "edit", "bash"]
    assert [e["ok"] for e in events if e["type"] == "tool_done"] == [False, True, True]
    assert events[-1]["moves"]["receipt"] == 1


@pytest.mark.parametrize(
    "request_text",
    [
        "Run tests with my custom runner.",
        "Run the tests in another project.",
        "Describe how to run the tests.",
        "Do not run the tests.",
        "Make a change and then run the tests.",
        "Run the tests; send a summary.",
        "Test only the integration suite.",
    ],
)
async def test_first_check_is_not_guessed_for_an_ambiguous_request(make_runtime, tmp_path, request_text):
    (tmp_path / "test_example.py").touch()
    rt, _, s1, _ = make_runtime(lambda *_: {"answer": 1, "done": 1}, lambda *_: say("Okay."))
    rt.say(request_text)
    await asyncio.wait_for(rt.wait_idle(), 3)
    assert "check" not in next(options for kind, options in s1.options if kind == "move")


async def test_multiple_project_runners_are_not_a_clear_first_check(make_runtime, tmp_path):
    (tmp_path / "test_a.py").touch()
    (tmp_path / "go.mod").touch()
    rt, _, s1, _ = make_runtime(lambda *_: {"answer": 1}, lambda *_: say("Okay."))
    rt.say("Run all tests.")
    await asyncio.wait_for(rt.wait_idle(), 3)
    assert "check" not in next(options for kind, options in s1.options if kind == "move")


@pytest.mark.parametrize(
    ("command", "status"),
    [
        ("pytest -q | tail -1", "error"),
        ("pytest -q 2>&1 | tail -1", "error"),
        ("pytest -q; echo finished", "error"),
        ("make test | tail -1", "error"),
        ("make check; echo finished", "error"),
        ("npm run test | tail -1", "error"),
        ("npx vitest run | tail -1", "error"),
        ("make testdata | tail -1", "ok"),
        ("npm run testdata | tail -1", "ok"),
        ("printf 'FAILED from an old log\\n' | tail -1", "ok"),
        ("printf '0 failed, 0 errors\\n'", "ok"),
        ("missing_program_550 - <<'PY'\nprint(1)\nPY\nprintf 'done\\n'", "error"),
        ("cd .; missing_program_550 -c 'print(1)'; echo done", "error"),
        ("printf 'bash: line 1: missing_program_550: command not found\\n'", "ok"),
        ("missing_program_550 || echo 'fallback'", "ok"),
        ("false | tail -1", "ok"),  # unrelated commands keep the usual shell semantics
    ],
)
async def test_runner_failures_are_visible_to_both_systems(make_runtime, tmp_path, monkeypatch, command, status):
    example(tmp_path, monkeypatch)
    runner = tmp_path / "pytest"
    runner.write_text("#!/bin/sh\necho '1 failed, 2 passed in 0.14s'\nexit 1\n")
    runner.chmod(0o755)
    for program in ("make", "npm", "npx"):
        fake = tmp_path / program
        fake.write_text("#!/bin/sh\necho 'an earlier line'\necho 'make: *** [test] Error 1'\nexit 1\n")
        fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.getenv('PATH')}")
    replies = iter([bash(command), say("I saw the result.")])
    rt, provider, _, events = make_runtime(decide, lambda *_: next(replies), max_steps=2)
    rt.say("Inspect the result.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert [e["ok"] for e in events if e["type"] == "tool_done"] == [status == "ok"]
    check_thread(provider.requests[1][0])


@pytest.mark.parametrize(
    "command",
    [
        "pwd",
        "git status --short",
        "git log -1",
        "which python",
        "date",
        "echo ok",
        "true",
        "printf success",
        "git diff --stat",
        "git diff --stat; grep -n def calc.py | head -1",
        "git diff --stat && git status --short",
        "cd . && printf 'success' | tail -1",
        "pwd; echo 'all tests passed'",
    ],
)
async def test_incidental_commands_are_not_checks(make_runtime, tmp_path, monkeypatch, command):
    example(tmp_path, monkeypatch)
    if command.startswith("git "):
        from test_scope import commit

        commit(tmp_path)
    first = call("edit", path="calc.py", old_text="a - b", new_text="a + b")
    first.tool_calls.extend(bash(command).tool_calls)
    rt, _, _, _ = make_runtime(decide, lambda *_: first, max_steps=2)
    rt.say("Fix the calculation.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert "pytest" in (await rt.finish.receipt())
    assert command not in (await rt.finish.receipt())


def test_standalone_unittest_project_needs_no_pytest_install(tmp_path):
    source = tmp_path / "test_calc.py"
    source.write_text("import unittest\nclass Demo(unittest.TestCase):\n    def test_calc(self): self.assertTrue(1)\n")
    assert project_check(tmp_path, [], set(), before_edit=True) == Plan("python3 -m unittest -q", before_edit=True)
    assert project_check(tmp_path, ["calc.py"], {"test_calc.py"}) == Plan("python3 -m unittest -q test_calc.py")
    (tmp_path / "pytest.ini").touch()
    assert project_check(tmp_path, ["calc.py"], {"test_calc.py"}) == Plan("python3 -m pytest -q test_calc.py")


def test_mixed_test_frameworks_do_not_use_unittest_discovery(tmp_path):
    (tmp_path / "test_one.py").write_text("import unittest\nclass Demo(unittest.TestCase): pass")
    (tmp_path / "test_two.py").write_text("def test_demo(): pass")
    assert project_check(tmp_path, ["calc.py"], set()) == Plan("python3 -m pytest -q")


async def test_focused_check_names_local_siblings_in_both_contexts(make_runtime, tmp_path, monkeypatch):
    example(tmp_path, monkeypatch)
    folder = tmp_path / "tests"
    folder.mkdir()
    (tmp_path / "test_calc.py").rename(folder / "test_calc.py")
    (folder / "test_more.py").write_text("def test_extra(): pass\n")
    (folder / "credentials.json").touch()
    replies = iter(
        [
            call("edit", path="calc.py", old_text="a - b", new_text="a + b"),
            say("The requested check passed."),
        ]
    )

    def rule(name, state):
        if name == "move" and "System 1's own check" in state:
            return {"answer": 1} if "just written to the user" not in state else {"done": 1}
        return decide(name, state)

    rt, provider, s1, _ = make_runtime(rule, lambda *_: next(replies), user_present=False, scout_budget=3000, walk=True)
    rt.say("Fix the calculation in calc.py. Check tests/test_calc.py and summarize.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    note = cue(provider.requests[1][0])
    assert "test_more.py" in note and "test_calc.py" in note and "credentials.json" not in note
    decisions = [state for key, state in s1.asked if key == "move"]
    assert any("test_more.py" in state and "passed" in state for state in decisions)
    assert "test_more.py" not in (await rt.finish.receipt())


def test_test_inventory_never_claims_completeness_for_a_large_or_linked_tree(tmp_path):
    from callosum.abilities.checks import inventory

    folder = tmp_path / "tests"
    folder.mkdir()
    (tmp_path / "linked").symlink_to(folder)
    (folder / "test_first.py").touch()
    assert not inventory(tmp_path, "python3 -m pytest -q linked/test_first.py")
    for i in range(50):
        (folder / f"test_{i}.py").touch()
    assert not inventory(tmp_path, "python3 -m pytest -q tests/test_first.py")


@pytest.mark.parametrize(
    "text",
    [
        "Run the tests in packages/web.",
        "In packages/web, run the tests and fix errors.",
        "Run tests under ./packages/web",
    ],
)
def test_requested_package_and_post_edit_verification_use_the_same_folder(tmp_path, text):
    from callosum.abilities.checks import requested_check

    folder = tmp_path / "packages/web"
    folder.mkdir(parents=True)
    (folder / "package.json").write_text('{"scripts":{"test":"node --test"}}')
    assert requested_check(tmp_path, text) == Plan("node --test", before_edit=True, directory="packages/web")
    assert project_check(tmp_path, ["packages/web/src/store.js"], set()) == Plan(
        "node --test", directory="packages/web"
    )
    assert project_check(tmp_path, ["packages/web/src/store.js", "other/server.js"], set()) is None
    assert requested_check(tmp_path, "Run tests in ../web") is None
    assert requested_check(tmp_path, "Run tests in packages/web with my custom runner.") is None
    assert requested_check(tmp_path, "Run tests in packages/web && echo ok") is None
    assert requested_check(tmp_path, "In packages/web, don't run the tests.") is None


@pytest.mark.parametrize(
    "scripts",
    [
        '{"test":"node --test && echo custom"}',
        '{"test":"node --test", "pretest":"echo before"}',
        '{"test":"node --test", "posttest":"echo after"}',
        '{"test":"node --test --import ./setup"}',
    ],
)
def test_do_not_bypass_custom_node_hooks_or_infer_shell_from_a_manifest(tmp_path, scripts):
    (tmp_path / "package.json").write_text('{"scripts":' + scripts + "}")
    assert project_check(tmp_path, ["main.js"], set()) is None
    (tmp_path / "yarn.lock").touch()
    (tmp_path / "package-lock.json").touch()
    assert project_check(tmp_path, ["main.js"], set()) is None


async def test_a_controller_check_executes_fixed_argv_in_the_package_and_reports_it(
    make_runtime, tmp_path, monkeypatch
):
    package = tmp_path / "packages/web"
    package.mkdir(parents=True)
    (package / "pytest.ini").touch()
    example(package, monkeypatch)
    (tmp_path / "test_calc.py").write_text("# wrong package\ndef test_decoy(): pass\n")
    processes = []
    original = asyncio.create_subprocess_exec

    async def record(*args, **kwargs):
        if "pytest" in args or any("pytest" in str(arg) for arg in args[:1]):
            processes.append((args, kwargs["cwd"]))
        return await original(*args, **kwargs)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", record)

    def rule(name, state):
        if name == "move" and "Check requested by the user" in state.split("NOW")[-1]:
            return {"check": 1}
        return decide(name, state)

    edit = call("edit", path="packages/web/calc.py", old_text="a - b", new_text="a + b")
    runtime, provider, _, events = make_runtime(rule, lambda *_: edit, user_present=False, max_steps=3)
    runtime.say("Run tests in packages/web and fix the error.")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert processes == [(("python3", "-m", "pytest", "-q"), package.resolve())] * 2
    shown = cue(provider.requests[0][0])
    assert "packages/web/test_calc.py lines" in shown
    assert "test_decoy" not in shown
    assert "cd packages/web && python3 -m pytest -q" in next(e["text"] for e in events if e.get("receipt"))
    assert len(provider.requests) == 1


def test_nested_checks_use_real_package_paths_and_revalidate_them_at_execution(tmp_path):
    from callosum.abilities.checks import requested_check
    from callosum.tools import LocalCheck

    package = tmp_path / "server"
    package.mkdir()
    (package / "go.mod").touch()
    plan = requested_check(tmp_path, "Run the tests in server.")
    assert plan and plan.process.argv == ("go", "test", "./...")
    package.rename(tmp_path / "elsewhere")
    package.symlink_to(tmp_path / "elsewhere")
    assert requested_check(tmp_path, "Run the tests in server.") is None
    assert project_check(tmp_path, ["server/abc.go"], set()) is None
    for process in (plan.process, LocalCheck(("go", "test"), "..")):
        with pytest.raises(ValueError):
            process.folder(tmp_path)


async def test_do_not_replay_a_sibling_packages_check_for_an_unrelated_edit(make_runtime, tmp_path, monkeypatch):
    for name in ("web", "worker"):
        package = tmp_path / name
        package.mkdir()
        (package / "pytest.ini").touch()
        example(package, monkeypatch)

    def rule(name, state):
        if name == "move" and "Check requested by the user" in state.split("NOW")[-1]:
            return {"check": 1}
        return decide(name, state)

    edit = call("edit", path="worker/calc.py", old_text="a - b", new_text="a + b")
    runtime, _, _, events = make_runtime(rule, lambda *_: edit, user_present=False, max_steps=3)
    runtime.say("Run tests in web and then fix worker/calc.py.")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert [e["summary"] for e in events if e["type"] == "tool_start" and e.get("own")] == [
        "cd web && python3 -m pytest -q",
        "cd worker && python3 -m pytest -q",
    ]


async def test_empty_node_project_cannot_verify_a_change_even_with_exit_zero(make_runtime, tmp_path, monkeypatch):
    (tmp_path / "package.json").write_text('{"scripts":{"test":"node --test"}}')
    (tmp_path / "fees.js").write_text("const fee = 1\n")
    runner = tmp_path / "node"
    runner.write_text("#!/bin/sh\necho 'ℹ tests 0\nℹ pass 0\nℹ fail 0\nℹ duration_ms 0.9'\n")
    runner.chmod(0o755)
    for program in ("make", "npm", "npx"):
        fake = tmp_path / program
        fake.write_text("#!/bin/sh\necho 'an earlier line'\necho 'make: *** [test] Error 1'\nexit 1\n")
        fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.getenv('PATH')}")
    edit = call("edit", path="fees.js", old_text="fee = 1", new_text="fee = 2")
    replies = iter([edit, say("The suite has no tests.")])
    runtime, provider, _, events = make_runtime(decide, lambda *_: next(replies), max_steps=3)
    runtime.say("Change the fee and run tests.")
    await asyncio.wait_for(runtime.wait_idle(), 5)
    assert [e["ok"] for e in events if e["type"] == "tool_done"] == [True, False]
    assert "No tests ran" in cue(provider.requests[1][0])
    assert runtime.check.unchecked and not runtime.check.verified
    assert "✗ `node --test` → No tests ran." in await runtime.finish.receipt()


@pytest.mark.parametrize(
    "instructions",
    [
        "Fix the bug. Dependencies are generally not installed on this host. Use the prepared environment.",
        "Run the tests inside the development container, then fix any failures.",
        "Fix the test. Use `docker compose run app` for commands.",
        "Use tox -e py312 to check this change, please.",
        "Run the tests through the remote runner.",
        "Fix addition. Test with `make test`.",
        "Do not run anything on the host. The build uses a provided VM.",
    ],
)
async def test_local_check_does_not_override_an_execution_environment(
    tmp_path, monkeypatch, make_runtime, instructions
):
    example(tmp_path, monkeypatch)
    runtime, _, _, _ = make_runtime(decide, lambda *_: say("stop"), user_present=False)
    runtime.request = instructions
    runtime.steps = 0
    assert await runtime.check.due() is None
    job = Job(call("edit", path="calc.py", old_text="a - b", new_text="a + b").tool_calls[0], 1)
    from callosum.changes import Change
    from callosum.llm.messages import ToolResult

    job.change = Change("calc.py", False)
    job.finish("done", ToolResult(call_id=job.call.id, tool_name="edit", status="ok", content="edited"))
    runtime.jobs[job.call.id] = job
    runtime.steps = 1
    runtime.check.last_ok = runtime.check.unchecked = True
    assert await runtime.check.due() is None
    assert runtime.check.unchecked


def test_a_custom_test_runner_is_not_plain_pytest(tmp_path):
    package = tmp_path / "tests"
    package.mkdir()
    (package / "test_case.py").touch()
    (package / "runtests.py").touch()
    assert project_check(tmp_path, ["app.py"], set()) is None
    assert project_check(tmp_path, ["app.py"], {"tests/test_case.py"}) is None


@pytest.mark.parametrize(
    ("command", "recognized"),
    [
        ("python3 - <<'CHECK'\nfrom cart import subtotal\nassert subtotal([]) == 0\nCHECK", True),
        ('python - <<"PY"\nfrom metrics import diff\nassert diff([1]) >= 0\nPY', True),
        ("python - <<'T'\nprint('assert True')\nT", False),
        ("python - <<'E'\nassert True\nE", False),
        ("python - <<'E'\nassert result\np.write_text(data)\nE", False),
        ("python - <<'E'\nassert result\nwith open('f','w') as f: pass\nE", False),
        ("python - <<'E'\nassert result\nE\necho end > f", False),
        ("python - <<'E'\ndef test_thing():\n    assert result\nE", False),
        ("python - <<'E'\nassert (\nE", False),
        ("cat >tests.py <<'E'\nassert result\nE", False),
        ("python - <<E\nassert result\nE", False),
    ],
)
def test_only_an_executed_assertion_script_counts_as_a_check(command, recognized):
    from callosum.abilities.checks import check_command
    from callosum.llm.messages import ToolResult

    job = Job(bash(command).tool_calls[0], 1)
    job.finish("done", ToolResult(call_id=job.call.id, tool_name="bash", status="ok", content=""))
    assert bool(check_command(job)) is recognized
    assert not repeatable(job, Path.cwd())


async def test_inline_check_is_credited_without_replaying_the_script(make_runtime, tmp_path, monkeypatch):
    example(tmp_path, monkeypatch)
    cmd = "python3 - <<'PY'\nfrom calc import add\nassert add(1, 2) == 3\nPY"
    replies = iter(
        [
            call("edit", path="calc.py", old_text="a - b", new_text="a + b"),
            bash(cmd),
            say("done"),
        ]
    )

    def rule(name, state):
        if name == "move":
            if "edited " not in state:
                return {"edit": 1}
            return {"done": 1} if "assert add(" in state else {"run": 1}
        return decide(name, state)

    rt, _, _, events = make_runtime(rule, lambda *_: next(replies), user_present=False)
    rt.say("Fix addition and check the result.")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert not rt.check.unchecked
    assert len([e for e in events if e["type"] == "tool_start" and e.get("name") == "bash"]) == 1
    assert "inline assertions" in await rt.finish.receipt()


def test_focus_requires_a_related_module_an_edited_test_or_an_explicit_request():
    from callosum.abilities.checks import focused_tests

    observed = {"tests/test_storage.py", "parser_test.py"}
    assert not focused_tests(["src/main.py"], {"tests/test_storage.py"}, "Fix the command line.")
    assert focused_tests(["src/parser.py"], observed, "Fix parsing.") == {"parser_test.py"}
    assert focused_tests(["storage/__init__.py"], observed, "Fix storage.") == {"tests/test_storage.py"}
    assert not focused_tests(["storage.py", "main.py"], observed, "Fix both.")
    assert not focused_tests(["parser.py"], observed, "Run all tests.")
    assert focused_tests(["tests/test_new.py"], observed, "Add the test.") == {"tests/test_new.py"}
    assert focused_tests(["main.py"], observed, "Check `parser_test.py`.") == {"parser_test.py"}


async def test_controller_sees_the_actual_patch_before_choosing_a_check(make_runtime, tmp_path, monkeypatch):
    example(tmp_path, monkeypatch)
    edit = call("edit", path="calc.py", old_text="a - b", new_text="a + b")
    rt, provider, s1, _ = make_runtime(decide, lambda *_: edit, user_present=False)
    rt.say("Fix the calculator.")
    await asyncio.wait_for(rt.wait_idle(), 10)
    states = [text for name, text in s1.asked if name == "move"]
    assert any("Patch excerpt" in s and "+def add(a, b): return a + b" in s for s in states)
    assert len(provider.requests) == 1


@pytest.mark.parametrize(
    ("declaration", "usage", "prompt", "hint"),
    [
        ('p.add_argument("--page-size", type=int)', "", "Add --page-size to set the chunk length.", True),
        ('p.add_argument("--page-size")', "print(a.page_size)", "Add --page-size.", False),
        ('p.add_argument("--page-size")', 'print(getattr(a, "page_size"))', "Add --page-size.", False),
        ('p.add_argument("--page-size")', "main(**vars(a))", "Add --page-size.", False),
        ('p.add_argument("--page-size")', "", "Add --page-size-limit.", False),
        ('p.add_argument("--foo", "--page-size")', "", "Add --page-size.", False),
        ('p.add_argument("--page-size", dest="ps")', "print(a.ps)", "Add --page-size.", False),
        ('p.add_argument("--debug", action="store_true")', "", "Honor --debug.", True),
        ('p.add_argument("--version", action="version")', "", "Add --version.", False),
        ('p.add_argument("--debug")\nmain(a)', "", "Add --debug.", False),
        ('p.add_argument("--debug",', "", "Add --debug.", False),
    ],
)
def test_only_an_isolated_declaration_warrants_a_wiring_hint(tmp_path, declaration, usage, prompt, hint):
    from callosum.abilities.wiring import declaration_only
    from callosum.changes import Change

    src = f"import argparse\np = argparse.ArgumentParser()\n{declaration}\na = p.parse_args()\n{usage}\n"
    (tmp_path / "pager.py").write_text(src)
    patch = "\n".join(f"+{line}" for line in declaration.splitlines())
    change = Change("pager.py", False, len(declaration.splitlines()), 0, patch)
    assert bool(declaration_only(tmp_path, change, prompt)) == hint


async def test_controller_follows_new_option_before_a_green_but_unrelated_suite(make_runtime, tmp_path, monkeypatch):
    example(tmp_path, monkeypatch)
    (tmp_path / "calc.py").write_text("def add(a, b): return a + b\n")
    (tmp_path / "pager.py").write_text(
        "import argparse\np = argparse.ArgumentParser()\na = p.parse_args()\nprint(25)\n"
    )
    edits = iter(
        [
            call(
                "edit",
                path="pager.py",
                old_text="a = p.parse_args()",
                new_text='p.add_argument("--page-size", type=int, default=25)\na = p.parse_args()',
            ),
            call("edit", path="pager.py", old_text="print(25)", new_text="print(a.page_size)"),
        ]
    )
    rt, provider, _, events = make_runtime(decide, lambda *_: next(edits), user_present=False)
    rt.say("Add --page-size for the number of rows displayed.")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert sum(e.get("name") == "wiring" for e in events) == 1
    assert "No use of .page_size" in cue(provider.requests[1][0])
    assert [e["name"] for e in events if e["type"] == "tool_start" and e["name"] in ("edit", "bash")] == [
        "edit",
        "edit",
        "bash",
    ]
    assert any(e.get("receipt") and "pytest" in e["text"] for e in events)
    check_thread(rt.thread)


@pytest.mark.parametrize(
    ("command", "other", "probe", "certainty"),
    [
        ("python3 demo.py", "util.py", False, 1),
        ("python3 demo.py", "util.py", True, 0.75),
        ('python3 -c "from demo import x; assert x == 2"', "util.py", False, 1),
        ("python3 demo.py", "NOTES.md", False, 1),
    ],
)
async def test_target_only_the_existing_uncertain_verification_slot(make_runtime, command, other, probe, certainty):
    edits = call("write", path="demo.py", content="x = 2\nprint(x)\n")
    edits.tool_calls.extend(call("write", path=other, content="y = 1\n").tool_calls)
    replies = iter([edits, bash(command), bash('python3 -c "from demo import x; print(x, x + 1)"'), say("done")])

    def rule(name, state):
        if name == "move":
            if "#1 ended" not in state:
                return {"edit": 1}
            if "#4 ended" in state:
                return {"done": 1}
            return {"done": certainty, "run": 1 - certainty} if "#3 ended" in state else {"run": 1}
        return decide(name, state)

    rt, provider, _, events = make_runtime(rule, lambda *_: next(replies), user_present=False)
    rt.say("Add a small program and its companion file.")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert sum(e.get("name") == "evidence" for e in events) == int(probe)
    assert len(provider.requests) == 2 + int(probe)
    if probe:
        assert "boundary case" in cue(provider.requests[-1][0])
    assert any(e.get("receipt") for e in events)
    check_thread(rt.thread)


@pytest.mark.parametrize("prefix", ["", "cd . && ", "cd .; "])
async def test_a_calculation_before_the_first_edit_needs_no_verification(make_runtime, prefix):
    cmd = prefix + "python3 - <<'PY'\nprint(6 * 7)\nPY"
    replies = iter([bash(cmd), say("The result is 42.")])

    def rule(name, state):
        if name == "move":
            if "The result is 42." in state:
                return {"done": 1}
            return {"answer": 1} if "left the project unchanged" in state else {"run": 1}
        return decide(name, state)

    rt, provider, s1, _ = make_runtime(rule, lambda *_: next(replies), user_present=False)
    rt.say("Calculate six times seven.")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert not rt.check.unchecked and not rt.wrote
    assert "· answer" in cue(provider.requests[1][0])
    assert any(name == "guard" for name, _ in s1.asked)
    check_thread(provider.requests[1][0])


async def test_an_actual_heredoc_change_still_needs_checking(make_runtime):
    change = "cd . && python3 - <<'PY'\nfrom pathlib import Path\nPath('n.py').write_text('n = 7')\nPY"
    verify = "cd . && python3 - <<'PY'\nfrom n import n\nassert n == 7\nPY"
    replies = iter([bash(change), bash(verify)])

    def rule(name, state):
        if name == "move":
            return {"done": 1} if "assert n == 7" in state else {"run": 1}
        return decide(name, state)

    rt, provider, _, events = make_runtime(rule, lambda *_: next(replies), user_present=False)
    rt.say("Make a module with the value seven.")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert rt.wrote and not rt.check.unchecked
    assert "not been checked yet" in cue(provider.requests[1][0])
    assert any(e.get("receipt") and "inline assertions" in e["text"] for e in events)


@pytest.mark.parametrize("guide", ["Run tests in the devcontainer.", "Use `make test`.", "Never run pytest."])
async def test_conventional_checks_respect_the_project_runner(tmp_path, monkeypatch, make_runtime, guide):
    from callosum.changes import Change
    from callosum.llm.messages import ToolResult

    example(tmp_path, monkeypatch)
    (tmp_path / "AGENTS.md").write_text(guide)
    rt, _, _, _ = make_runtime(decide, lambda *_: say("stop"), user_present=False)
    assert guide in rt.thread[1].content
    rt.request = "Run the tests and fix the failure."
    assert await rt.check.due() is None
    job = Job(call("edit", path="calc.py", old_text="a - b", new_text="a + b").tool_calls[0], 1)
    job.change = Change("calc.py", False)
    job.finish("done", ToolResult(call_id=job.call.id, tool_name="edit", status="ok", content="edited"))
    rt.jobs[job.call.id] = job
    rt.steps = 1
    rt.check.last_ok = rt.check.unchecked = True
    assert await rt.check.due() is None
    assert rt.check.unchecked


@pytest.mark.parametrize(
    "command",
    [
        "git diff --check",
        "git diff --exit-code",
        "git diff --quiet HEAD",
        "git status --short; pytest -q",
        "cd src && python -m unittest",
        "grep -nc 'value' app.py",
        "rg --quiet value app.py",
        "git diff --stat; grep --count item f",
        "pwd && test -s result.pdf",
        "printf '%s' $(python3 run_tests.py)",
        "cd app && npm run test",
    ],
)
def test_meaningful_check_is_preserved_inside_a_compound_command(command):
    from callosum.abilities.guard.shell import orientation_only

    assert not orientation_only(command)


_REPRO = "```python\nfrom calc import add\nprint(add(2, 3))\n```"


@pytest.mark.parametrize(
    ("request_text", "expected"),
    [
        (f"Please rerun my example.\n{_REPRO}", True),
        (f"{_REPRO}\nRun the reproduction script.", True),
        (f"Explain the example.\n{_REPRO}", False),
        (f"Don't run the script.\n{_REPRO}", False),
        (f"Never rerun my example. Run tests.\n{_REPRO}", False),
        (f"Run the example. Skip tests.\n{_REPRO}", False),
        ("Run this snippet.\n```py\nfrom calc import add\nadd(\n```", False),
        ("Run this snippet.\n```bash\npython test.py\n```", False),
        ("```py\n# Run the example\nimport calc\ncalc.add()\n```", False),
        (f"Run the script.\n{_REPRO[:-3]}", False),
    ],
)
def test_detect_requested_reproduction(request_text, expected):
    from callosum.abilities.checks import requested_example

    assert requested_example(request_text) is expected


@pytest.mark.parametrize(
    ("detail", "reminder"),
    [
        ("Traceback (most recent call last):\nValueError: bad arithmetic", True),
        ("ValueError                  Traceback (most recent call last)", True),
        ("No traceback to share.", False),
        ("", False),
    ],
)
async def test_example_adds_only_a_reminder(make_runtime, tmp_path, monkeypatch, detail, reminder):
    example(tmp_path, monkeypatch)
    fix = call("edit", path="calc.py", old_text="a - b", new_text="a + b")
    rt, provider, _, events = make_runtime(decide, lambda *_: fix, user_present=False)
    rt.say(f"Fix addition. Rerun the example.\n{_REPRO}\n{detail}")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert len(provider.requests) == 1
    assert ("Check the full example" in cue(provider.requests[0][0])) is reminder
    checks = [e for e in events if e["type"] == "tool_start" and e.get("own")]
    assert [e["summary"] for e in checks] == ["python3 -m pytest -q"]


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("Before editing run this example. Run it again after the change.", True),
        ("Reproduce the error. Apply the fix. Rerun the script to verify it.", True),
        ("First, run the example, patch the class, then re-run the example.", True),
        ("Check this snippet after the edit.", False),
        ("Reproduce the issue only after changing the module. Run the snippet.", False),
        ("Don't reproduce the issue. Rerun the example only after the fix.", False),
        ("Before the fix, run the example once.", False),
        ("Explain this example. `Before editing` is a comment.", False),
        ("Run the snippet. ```text\nReproduce the failure. Rerun the snippet.\n```", False),
    ],
)
def test_requested_before_and_after_comparison(prompt, expected):
    from callosum.abilities.checks import compare_example

    assert compare_example(prompt) == expected


@pytest.mark.parametrize("lang,expected", [("python", True), ("py", True), ("", False), ("sh", False)])
def test_labelled_snippets_need_not_repeat_imports(lang, expected):
    from callosum.abilities.checks import requested_example

    request = f"Run the example.\n```{lang}\nstore.put(2)\nprint(store.total())\n```"
    assert requested_example(request) == expected


@pytest.mark.parametrize("checks,expected", [("s1", True), ("off", False)])
async def test_comparison_guides_one_generation_without_running_pasted_material(make_runtime, checks, expected):
    rt, provider, _, events = make_runtime(
        lambda name, state: (
            {"run": 1} if name == "move" and "has just written to the user" not in state else {"done": 1}
        ),
        lambda *_: say("I need the dependency."),
        checks=checks,
    )
    rt.say("Run this example before the fix, then run it again.\n```python\nopen('marker', 'w').close()\n```")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert ("before and after comparison" in cue(provider.requests[0][0])) is expected
    assert not (rt.cwd / "marker").exists()
    assert not [e for e in events if e["type"] == "tool_start"]
