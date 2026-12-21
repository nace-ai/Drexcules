"""Experiments of 15 Nov 2026: code mode (the `py` tool) and who ends the work."""

from __future__ import annotations

import asyncio
from pathlib import Path

from conftest import bash, check_thread, cue, say
from drexcules.ids import new_id
from drexcules.llm.messages import AssistantMessage, ToolCall, ToolResultMessage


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
    replies = iter([py(program), say("Made the notes; the last edit found nothing to change.")])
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
    """System 1 would say done after each step; with end=s2 that is only noted (with a fingerprint of the change so
    far), and System 2's own answer ends the work."""
    replies = iter([bash("echo one > a.txt"), bash("wc -l a.txt"), bash("wc -c a.txt"), say("Both ran.")])
    rule = lambda name, state: {"done": 0.99, "run": 0.01, "routine": 1.0, "yes": 0.0}  # noqa: E731
    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(replies), end="s2", user_present=False)
    runtime.say("run both")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert [c for _, c in provider.requests] == ["auto", "auto", "auto", "auto"]
    assert [e["text"] for e in events if e["type"] == "agent"] == ["Both ran."]
    shadows = [e for e in events if e["type"] == "shadow_done"]
    assert [e["step"] for e in shadows] == [2, 3] and shadows[0]["p"] == 0.99  # not after the change alone, unchecked
    assert shadows[0]["fingerprint"] == shadows[1]["fingerprint"] == events[-1]["fingerprint"]  # nothing changed since
    assert events[-1]["type"] == "finished" and events[-1]["steps"] == 4
    assert any(e["type"] == "decision" and e["name"] == "next" for e in events)  # its word on the step it would cut


async def test_done_sure_system1_ends_unfinished_work_only_when_sure(make_runtime):
    """System 1 says done at 0.7 after each step: with done_sure 0.9 System 2 works on until it answers itself; its
    answer then ends the work at the usual bar."""
    replies = iter([bash("echo one > one.txt"), bash("wc -l one.txt"), say("Both ran.")])
    rule = lambda name, state: {"done": 0.7, "run": 0.3, "routine": 1.0, "yes": 0.0}  # noqa: E731
    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(replies), done_sure=0.9, user_present=False)
    runtime.say("run both")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert [c for _, c in provider.requests] == ["auto", "auto", "auto"]
    assert [e["text"] for e in events if e["type"] == "agent"] == ["Both ran."]
    assert [e["action"] for e in events if e["type"] == "decision" and e["name"] == "sure"] == ["run"]
    assert events[-1]["type"] == "finished" and events[-1]["steps"] == 3

    work = iter([bash("echo one > one.txt"), bash("wc -l one.txt")])
    sure = lambda name, state: {"done": 0.95, "run": 0.05, "compose": 1.0, "routine": 1.0, "yes": 0.0}  # noqa: E731
    runtime, provider, _, events = make_runtime(
        sure, lambda m, c: say("One ran.") if c == "none" else next(work), done_sure=0.9, user_present=False
    )
    runtime.say("run both")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert [c for _, c in provider.requests] == ["auto", "auto", "none"]  # sure once the change is checked


async def test_headless_the_work_cannot_end_before_a_change_is_made_and_checked(make_runtime):
    """Nobody there: System 1 decides every step, but ending the work is not among its options while nothing is
    written or the change has had no command run after it. The cue for that command says the change is unchecked."""
    replies = iter([bash("wc -c notes.txt"), bash("echo fixed > notes.txt"), bash("wc -c notes.txt")])
    rule = lambda name, state: {"done": 0.95, "run": 0.05, "compose": 1.0, "routine": 1.0, "yes": 0.0}  # noqa: E731
    runtime, provider, s1, events = make_runtime(
        rule, lambda m, c: say("Fixed.") if c == "none" else next(replies), user_present=False
    )
    (runtime.cwd / "notes.txt").write_text("broken")
    runtime.say("fix the notes")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    offered = ["done" in options for kind, options in s1.options if kind == "move"]
    assert offered == [False, False, False, True]  # only once the change is made and a command has run after it
    assert [c for _, c in provider.requests] == ["auto", "auto", "auto", "none"]
    assert "has not been checked yet" in cue(provider.requests[2][0])
    assert events[-1]["s1_cost_usd"] >= 0 and [e["text"] for e in events if e["type"] == "agent"] == ["Fixed."]


async def test_system2_says_only_done_and_system1_writes_the_ending(make_runtime):
    """System 2 has nothing left to do and writes the one word, not a summary: System 1 ends the work with its
    receipt, and the user is not shown the word."""
    replies = iter([bash("echo fixed > notes.txt"), say("done"), say("unused")])

    def rule(name, state):
        return {"done": 1.0, "receipt": 1.0, "routine": 1.0, "yes": 0.0}

    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(replies), user_present=False)
    (runtime.cwd / "notes.txt").write_text("broken")
    runtime.say("fix the notes")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    said = [e for e in events if e["type"] == "agent"]
    assert len(said) == 1 and said[0].get("receipt") and "notes.txt" in said[0]["text"]
    assert [c for _, c in provider.requests] == ["auto", "auto"]  # no request for an answer
    assert "write only the word done" in provider.requests[0][0][0].content


def repo(runtime) -> None:
    """The runtime's folder as a git repository with what it holds committed."""
    import subprocess

    commit = ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base", "--allow-empty"]
    for argv in (["init", "-q"], ["add", "-A"], commit):
        subprocess.run(["git", "-C", str(runtime.cwd), *argv], check=True)


async def test_system1_reads_the_change_and_ends_or_sends_it_back(make_runtime):
    """review=gate, in a git folder: a change System 1 is sure of ends the work with no step for a check; one it
    doubts goes back to System 2 once, with its doubt."""
    sure = lambda name, state: {"yes": 0.95, "routine": 1.0}  # noqa: E731
    replies = iter([bash("echo fixed > notes.txt"), say("unused")])
    runtime, provider, _, events = make_runtime(sure, lambda m, c: next(replies), user_present=False, review="gate")
    (runtime.cwd / "notes.txt").write_text("broken\n")
    repo(runtime)
    runtime.say("fix the notes")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    said = [e for e in events if e["type"] == "agent"]
    assert len(provider.requests) == 1 and said[0].get("receipt") and "0.95 that it resolves it" in said[0]["text"]
    assert [e["probabilities"]["resolves"] for e in events if e["type"] == "decision" and e["name"] == "review"] == [
        0.95
    ]

    def doubtful(name, state):
        if name == "resolves":
            return {"yes": 0.95 if "+fixed for good" in state else 0.6}
        return {"done": 1.0, "receipt": 1.0, "routine": 1.0, "yes": 0.0}

    replies = iter([bash("echo fixed > notes.txt"), bash("echo fixed for good > notes.txt"), say("unused")])
    runtime, provider, _, events = make_runtime(doubtful, lambda m, c: next(replies), user_present=False, review="gate")
    (runtime.cwd / "notes.txt").write_text("broken\n")
    repo(runtime)
    runtime.say("fix the notes")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert len(provider.requests) == 2
    back = [m.result.content for m in provider.requests[1][0] if isinstance(m, ToolResultMessage)][-1]
    assert "doubts that it resolves it fully (P=0.60)" in back
    assert next(e for e in events if e["type"] == "agent").get("receipt")


async def test_a_check_run_in_the_step_of_the_change_is_in_the_receipt(make_runtime):
    """One step edits and then runs a command: System 1, sure of the change, ends the work, and its receipt lists the
    command as the check it is."""
    sure = lambda name, state: {"yes": 0.95, "routine": 1.0}  # noqa: E731
    step = AssistantMessage(
        text="",
        tool_calls=[
            ToolCall(id="c1", name="write", arguments={"path": "notes.txt", "content": "fixed\n"}),
            ToolCall(id="c2", name="bash", arguments={"command": "wc -c notes.txt"}),
        ],
    )
    replies = iter([step, say("unused")])
    runtime, provider, _, events = make_runtime(sure, lambda m, c: next(replies), user_present=False, review="sure")
    (runtime.cwd / "notes.txt").write_text("broken\n")
    repo(runtime)
    runtime.say("fix the notes")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    receipt = next(e for e in events if e["type"] == "agent")["text"]
    assert len(provider.requests) == 1 and "`wc -c notes.txt` → 6 notes.txt" in receipt
    assert "No command has run" not in receipt


async def test_with_checks_off_a_change_alone_can_end_the_work(make_runtime):
    """--checks off: System 2 is not told to check, a change with no command after it is not sent back for one, and
    System 1's done ends the work on its receipt, which says no command ran."""
    from drexcules import prompts

    assert "System 1 chooses how to verify" in prompts.system_prompt(Path("."))[0]
    assert "check it (run it, test it)" in prompts.system_prompt(Path("."), checks="s2")[0]
    assert "check" not in prompts.system_prompt(Path("."), checks="off")[0].split("Work like a careful")[1]
    rule = lambda name, state: {"move": {"done": 0.9}}.get(name, {"routine": 1.0, "receipt": 1.0, "yes": 0.0})  # noqa: E731
    replies = iter([bash("echo fixed > notes.txt"), say("unused")])
    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(replies), user_present=False, checks="off")
    (runtime.cwd / "notes.txt").write_text("broken\n")
    repo(runtime)
    runtime.say("fix the notes")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    said = next(e for e in events if e["type"] == "agent")
    assert len(provider.requests) == 1 and said.get("receipt") and "No command has run since" in said["text"]
