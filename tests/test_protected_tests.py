"""A failed test can point to a problem in the fix. Respect explicit editing constraints."""

import pytest

from callosum.abilities.guard.scope import protect_tests
from callosum.ids import new_id
from callosum.llm.messages import AssistantMessage, ToolCall
from conftest import bash, check_thread, cue, say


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
