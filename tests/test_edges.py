import asyncio

import pytest

from callosum.abilities.checks import requested_edges
from conftest import cue, say

TASK = "Reproduce the failure before editing. Run the script again afterwards and check edge cases."


@pytest.mark.parametrize(
    "task, expected",
    [
        (TASK, True),
        ("First run a reproducer. Rerun it after the fix including boundary cases.", True),
        ("Reproduce this issue, rerun the example, consider corner-cases.", True),
        ("Run the script for edge cases.", False),
        ("Write a test, skip the script. " + TASK, False),
        ("Do not run commands. " + TASK, False),
        ("Do not reproduce the failure. " + TASK, False),
        ("```text\n" + TASK + "\n```", False),
        (TASK.replace("check edge cases", "skip edge cases"), False),
        (TASK + "\n```python\nf(0)\n```", False),
    ],
)
def test_requested_comparison_of_edge_cases(task, expected):
    assert requested_edges(task) is expected


@pytest.mark.parametrize("checks, present", [("s1", True), ("off", False), ("s2", False)])
async def test_only_the_first_step_combines_examples(make_runtime, checks, present):
    rt, provider, _, events = make_runtime(
        lambda name, state: (
            {"run": 1} if name == "move" and "has just written to the user" not in state else {"done": 1}
        ),
        lambda *_: say("I cannot run this example."),
        checks=checks,
    )
    rt.say(TASK)
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert ("one nearby case" in cue(provider.requests[0][0])) is present
    assert not [e for e in events if e["type"] == "tool_start"]
