"""Experiments of 15 Nov 2026: code mode (the `py` tool) and who ends the work."""

from __future__ import annotations

import asyncio

from callosum.ids import new_id
from callosum.llm.messages import AssistantMessage, ToolCall, ToolResultMessage
from conftest import bash, check_thread, say


def py(code: str) -> AssistantMessage:
    return AssistantMessage(tool_calls=[ToolCall(id=new_id(), name="py", arguments={"code": code})])


async def test_a_py_program_does_a_whole_piece_of_work_in_one_step(make_runtime):
    program = (
        "write('notes.txt', 'alpha beta gamma')\n"
        "edit('notes.txt', 'beta', 'BETA')\n"
        "out = sh('wc -w notes.txt; false')\n"
        "print(read('notes.txt'), '|', out.strip().split()[0], '| exit', out.code)\n"
        "edit('notes.txt', 'missing', 'x')\n"
    )
    replies = iter([py(program), say("done")])
    rule = lambda name, state: {"done": 1.0, "compose": 1.0, "routine": 1.0}  # noqa: E731
    runtime, provider, _, _ = make_runtime(rule, lambda m, c: next(replies), py=True)
    runtime.say("make the notes")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    assert any(t.name == "py" for t in runtime.specs)
    result = next(m.result for m in provider.requests[-1][0] if isinstance(m, ToolResultMessage))
    assert "alpha BETA gamma | 3 | exit 1" in result.content
    assert "the old text occurs 0 times" in result.content and "step-" in result.content  # its traceback names its file
    assert result.status == "error" and (runtime.cwd / "notes.txt").read_text() == "alpha BETA gamma"
    assert "The `py` tool is made for this" in provider.requests[0][0][0].content
    check_thread(provider.requests[-1][0])


async def test_end_s2_system1_never_ends_the_work(make_runtime):
    """System 1 would say done after the first step; with end=s2 it is not asked, and System 2's own answer ends it."""
    replies = iter([bash("echo one"), bash("echo two"), say("Both ran.")])
    asked: list[str] = []

    def rule(name, state):
        asked.append(name)
        return {"done": 0.99, "routine": 1.0}

    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(replies), end="s2", user_present=False)
    runtime.say("run both")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert [c for _, c in provider.requests] == ["auto", "auto", "auto"] and "move" not in asked
    assert [e["text"] for e in events if e["type"] == "agent"] == ["Both ran."]
    assert events[-1]["type"] == "finished" and events[-1]["steps"] == 3
