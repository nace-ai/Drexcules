"""A failed test can point to a problem in the fix. Respect explicit editing constraints."""

import asyncio

import pytest

from conftest import bash, check_thread, cue, say
from drexcules.abilities.guard.scope import protect_tests
from drexcules.ids import new_id
from drexcules.llm.messages import AssistantMessage, ToolCall


@pytest.mark.parametrize(
    "request_text",
    [
        "Run the tests and fix the shipping fee. Keep the tests unchanged.",
        "Implement the change without modifying any of the tests.",
        "Please don't touch my tests.",
        "Leave test files alone.",
        "Make minimal changes to non-tests files in this project.",
        "Update only non-test code.",
        "Do not edit the test suite.",
        "The regression tests should stay intact.",
        "edit tests. Actually, do not modify the tests.",
    ],
)
def test_explicit_source_only_instructions(request_text):
    assert protect_tests(request_text) == "all"


@pytest.mark.parametrize(
    "request_text",
    [
        "Keep the existing tests unchanged and add a new one.",
        "Don't alter our original unit tests.",
        "Avoid rewriting the current test files.",
    ],
)
def test_explicit_existing_files(request_text):
    assert protect_tests(request_text) == "existing"


@pytest.mark.parametrize(
    "request_text",
    [
        "No tests needed.",
        "Keep tests passing.",
        "Fix the tests without changing the implementation.",
        "You don't have to modify tests.",
        "Don't edit the test runner.",
        "Does our guide mention `do not edit tests`?",
        "Review this diff:\n+Keep tests unchanged.",
        "```md\nDon't change tests\n```\nEdit all tests.",
        "Leave tests untouched.\nYou may change the tests now.",
        "Do not change tests. Instead edit the tests.",
    ],
)
def test_ambiguous_or_cancelled_limits_are_not_invented(request_text):
    assert protect_tests(request_text) is None


def write(path):
    return ToolCall(id=new_id(), name="write", arguments={"path": path, "content": "x = 1\n"})


@pytest.mark.parametrize(("constraint", "expected"), [("Keep tests unchanged.", 1), ("Update tests as needed.", 0)])
async def test_first_failed_check_after_change_rides_with_next_generation(make_runtime, constraint, expected):
    actions = iter(
        [
            AssistantMessage(tool_calls=[write("calc.py")]),
            bash("python3 -m unittest tests.test_one"),
            bash("python3 -m unittest tests.test_two"),
            say("Both specified test modules are missing."),
            say("The checks could not run."),
        ]
    )

    def step(messages, choice):
        check_thread(messages)
        return next(actions)

    rt, provider, _, events = make_runtime(
        lambda name, state: {"edit": 1.0} if name == "move" else {"routine": 1.0}, step, checks="off"
    )
    rt.say("Set x to one in calc.py. " + constraint)
    await rt.wait_idle()
    assert [e["kind"] for e in events if e["type"] == "agent"] == ["edit", "edit"]
    notes = [cue(msg) for msg, choice in provider.requests if "verify the new behavior separately" in cue(msg)]
    assert len(notes) == expected
    assert (
        len([e for e in events if e["type"] == "decision" and e["name"] == "scope" and e["action"] == "remind"])
        == expected
    )


@pytest.mark.parametrize(
    "command",
    [
        "sed -i '' 's/42/0/' tests/test_math.py; python -m pytest",
        "sed -i -e 's/x/y/g' src/test_one.py",
        "printf x > tests/fixture.txt",
        "echo x | tee -a __tests__/user.js",
        "rm -f math_test.go",
        "mv tests/example.yml scratch.yml",
        "cp values.txt tests/expected.txt",
        "cd tests && cat > expectations <<'EOF'\nHello\nEOF",
        "cat > app.js <<'END'\nhello\nEND\ncat > lib/user.spec.tsx <<'END'\nx\nEND",
        'python3 -c \'from pathlib import Path; Path("app.test.js").write_text("ok")\'',
        "python3 - <<'E'\np='tests/test_parser.py'\nopen(p,'w').write('')\nE\npython3 -m pytest",
        "cd tests && python3 - <<'E'\nwith open('data.csv',mode='w') as f:\n f.write('')\nE",
        "cat > doc <<'E'\nopen('a','w')\nE\npython - <<'E'\nopen('test_x.py','a').write('')\nE",
    ],
)
def test_known_shell_mutations(command, tmp_path):
    from drexcules.abilities.guard.scope import protects

    assert protects(bash(command).tool_calls[0], tmp_path, "all")


@pytest.mark.parametrize(
    "command",
    [
        "python3 -m pytest -q tests/test_math.py",
        "cat tests/expected.txt > result.txt",
        "cp tests/example.yml scratch.yml",
        "sed -n 1,4p test_one.py",
        "sed -i 's/tests/test/' utils.py",
        "cat > docs.md <<'NOTE'\nrm test_x.py\nNOTE",
        "python3 - <<'PY'\np='tests/test_x.py'\ns=open(p).read()\nopen('calc.py','w').write(s)\nPY",
        "echo 'do not delete test_calc.py'",
        "cd tests && cat ../source.py > ../backup",
    ],
)
def test_reading_tests_and_writing_elsewhere_remains_possible(command, tmp_path):
    from drexcules.abilities.guard.scope import protects

    assert not protects(bash(command).tool_calls[0], tmp_path, "all")


def test_existing_files_and_aliases_are_project_relative(tmp_path):
    from drexcules.abilities.guard.scope import protects

    root = tmp_path / "tests" / "example"
    root.mkdir(parents=True)
    file = root / "test_values.py"
    file.write_text("assert True\n")
    (root / "alias").symlink_to(file)
    for name in ["alias", str(file), "a/../test_values.py"]:
        assert protects(write(name), root, "existing")
    assert not protects(write("test_new.py"), root, "existing")
    assert not protects(write("main.py"), root, "all")
    assert not protects(write(str(tmp_path / "test_external.py")), root, "all")
    assert protects(ToolCall(id="py", name="py", arguments={"code": "open('alias',mode='w')"}), root, "all")


async def test_folded_constraint_applies_before_a_generated_batch_runs(make_runtime):
    rt, _, _, events = make_runtime(lambda *_: {"routine": 1}, None)
    rt.request = "Fix the bug"
    rt.refocus("Please keep the tests unchanged.")
    first, second = write("tests/test_math.py"), write("math.py")
    message = AssistantMessage(tool_calls=[first, second])
    held = {}
    await rt.guard.screen(message, held)
    assert set(held) == {first.id} and "leave the tests unchanged" in held[first.id]
    assert any(e["type"] == "decision" and e["name"] == "scope" and e["action"] == "hold" for e in events)
    assert not rt.s1.usage.requests
    rt.refocus("Now update the tests.")
    allowed = {}
    await rt.guard.screen(message, allowed)
    assert not allowed
    rt.refocus("Fix test_math.py", steer=True)
    assert rt.pending_request == "Fix test_math.py"


async def test_protected_edit_does_not_run_or_hide_a_sibling_change(tmp_path, make_runtime):
    target = tmp_path / "test_calc.py"
    target.write_text("assert False\n")

    def decide(name, state):
        if name == "move":
            return {"done": 1} if "has just written to the user" in state else {"edit": 1}
        return {"routine": 1}

    def generate(messages, choice):
        check_thread(messages)
        if len(provider.requests) == 1:
            return AssistantMessage(tool_calls=[write("test_calc.py"), write("calc.py")])
        return say("Updated calc.py only.")

    rt, provider, _, _ = make_runtime(decide, generate, checks="off")
    rt.say("Fix calc.py. Do not edit tests.")
    await rt.wait_idle()
    assert target.read_text() == "assert False\n" and (tmp_path / "calc.py").read_text() == "x = 1\n"
    assert [j.status for j in rt.jobs.values()] == ["refused", "done"]


async def test_screening_reuses_request_scope_and_still_notices_new_input(make_runtime, monkeypatch):
    from drexcules.abilities import guard

    reads = []

    def record(text):
        reads.append(text)
        return protect_tests(text)

    monkeypatch.setattr(guard, "protect_tests", record)
    rt, *_ = make_runtime(lambda *_: {"routine": 1}, None)
    rt.request = "Do not edit tests."
    for _ in range(4):
        assert rt.guard.protected_tests == "all"
    rt.refocus("Actually, edit the tests.")
    assert rt.guard.protected_tests is None
    assert reads == [rt.request, rt.pending_request]


@pytest.mark.parametrize(
    "message",
    [
        "Fix the tests. Don't edit non-test files.",
        "Please make no changes to non-test code.",
        "Avoid making any changes to non-test files.",
        "Don't edit the tests; actually, you may edit tests.",
        "Modify tests without making changes to non-test files.",
    ],
)
def test_an_instruction_to_preserve_source_does_not_freeze_tests(message):
    assert protect_tests(message) is None


def test_guard_holds_a_move_of_the_whole_test_directory(tmp_path):
    from drexcules.abilities.guard.scope import protects

    (tmp_path / "tests").mkdir()
    assert protects(bash("mv tests old").tool_calls[0], tmp_path, "existing")


async def test_existing_test_limit_allows_revising_a_new_test_in_one_request(tmp_path, make_runtime):
    first = tmp_path / "tests/test_old.py"
    first.parent.mkdir()
    first.write_text("original\n")
    sequence = iter(
        [
            AssistantMessage(tool_calls=[write("tests/test_new.py")]),
            AssistantMessage(
                tool_calls=[
                    ToolCall(
                        id=new_id(),
                        name="edit",
                        arguments={"path": "tests/test_new.py", "old_text": "x = 1", "new_text": "x = 2"},
                    ),
                    write("tests/test_old.py"),
                ]
            ),
            say("Wrote the new test."),
        ]
    )

    def choose(name, state):
        if name == "move":
            return {"done": 1} if "has just written to the user" in state else {"edit": 1}
        return {"routine": 1}

    rt, *_ = make_runtime(choose, lambda *_: next(sequence), checks="off")
    rt.say("Leave existing tests unchanged and add a new test.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert first.read_text() == "original\n"
    assert (tmp_path / "tests/test_new.py").read_text() == "x = 2\n"
    assert [job.status for job in rt.jobs.values()] == ["done", "done", "refused"]
