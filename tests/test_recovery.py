"""Stop takes effect even inside a decision. Every generation has a bounded outcome."""

import asyncio

import pytest

from callosum.llm.messages import AssistantMessage, InvalidToolCall, ToolResultMessage, UserMessage
from conftest import bash, check_thread, cue, say


def rule(name, state):
    if name == "move":
        return {"done": 1} if "has just written to the user" in state or "ended" in state else {"run": 1}
    return {"routine": 1, "yes": 0}


async def test_provider_exception_does_not_strand_the_loop_or_the_next_turn(make_runtime):
    def script(messages, choice):
        if len(provider.requests) == 1:
            raise ValueError("transport with sensitive details")
        return say("Recovered.")

    rt, provider, _, events = make_runtime(rule, script)
    rt.say("hello")
    await asyncio.wait_for(rt.wait_idle(), 1)
    assert events[-1]["stopped"] and not rt.busy
    failure = next(e for e in events if e.get("kind") == "error" and e["type"] == "agent")
    assert "ValueError" in failure["text"] and "sensitive details" not in failure["text"]
    rt.say("Try again.")
    await asyncio.wait_for(rt.wait_idle(), 1)
    assert not events[-1]["stopped"]
    assert any(e["type"] == "agent" and e["text"] == "Recovered." for e in events)


def invalid():
    bad = InvalidToolCall(id="bad", name="edit", raw_arguments="not JSON", error="could not parse")
    return AssistantMessage(text="It worked.", invalid_tool_calls=[bad], stop="tool_calls")


@pytest.mark.parametrize(
    "msg",
    [say(""), AssistantMessage(stop="length"), invalid(), AssistantMessage(stop="aborted")],
)
async def test_repeated_unusable_replies_end_in_a_bounded_failure(make_runtime, msg):
    rt, provider, _, events = make_runtime(rule, lambda *_: msg, max_steps=2)
    rt.say("Try.")
    await asyncio.wait_for(rt.wait_idle(), 1)
    assert 1 <= len(provider.requests) <= 5
    assert events[-1]["type"] == "finished" and events[-1]["stopped"]
    assert [e["kind"] for e in events if e["type"] == "agent"] == ["error"]


@pytest.mark.parametrize(("first", "why"), [(invalid(), "unparsable arguments"), (say(""), "empty")])
async def test_one_unusable_reply_can_be_repaired_without_an_empty_assistant_turn(make_runtime, first, why):
    steps = iter([first, say("Recovered.")])
    rt, provider, _, events = make_runtime(rule, lambda *_: next(steps))
    rt.say("Do it.")
    await asyncio.wait_for(rt.wait_idle(), 1)
    messages = provider.requests[-1][0]
    assert len(provider.requests) == 2 and why in cue(messages)
    check_thread(messages)
    assert not any(isinstance(m, AssistantMessage) for m in messages)
    assert [e["text"] for e in events if e["type"] == "agent"] == ["Recovered."]


async def test_budget_allows_only_one_final_summary(make_runtime):
    def unfinished(name, state):
        return {"yes": 1} if name == "unfinished" else rule(name, state)

    rt, provider, _, events = make_runtime(
        unfinished,
        lambda _, choice: say("I still need more time.") if choice == "none" else bash("echo ok"),
        max_steps=1,
    )
    rt.say("run a long task")
    await asyncio.wait_for(rt.wait_idle(), 2)
    assert len(provider.requests) == 2
    assert events[-1]["limit_reached"] and events[-1]["stopped"]


@pytest.mark.parametrize("wait_on", ["move", "guard"])
async def test_stop_cancels_an_in_flight_decision_and_keeps_the_thread_valid(make_runtime, wait_on):
    replies = (
        iter([bash('python3 -c "print(42)"'), say("Next turn.")]) if wait_on == "guard" else iter([say("Next turn.")])
    )
    rt, provider, s1, events = make_runtime(rule, lambda *_: next(replies))
    entered, left = asyncio.Event(), asyncio.Event()
    decide = s1.decide

    async def pause(state, questions):
        if not entered.is_set() and any(k.startswith("call_" if wait_on == "guard" else "move_") for k in questions):
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                left.set()
        return await decide(state, questions)

    s1.decide = pause
    rt.say("Work")
    await asyncio.wait_for(entered.wait(), 2)
    rt.interrupt()
    await asyncio.wait_for(rt.wait_idle(), 0.7)
    assert left.is_set() and not rt.busy and events[-1]["stopped"]
    assert not any(e["type"] == "tool_start" for e in events)
    if wait_on == "guard":
        assert any(isinstance(m, ToolResultMessage) and m.result.status == "refused" for m in rt.thread)
    else:
        assert not provider.requests
    check_thread([*rt.thread, UserMessage(content="next")])
    rt.say("Continue with the next turn.")
    await asyncio.wait_for(rt.wait_idle(), 1)
    assert not events[-1]["stopped"]
    check_thread(provider.requests[-1][0])


async def test_immediate_stop_prevents_work_and_close_is_idempotent(make_runtime):
    rt, provider, _, events = make_runtime(rule, lambda *_: say("Should never start"))
    rt.say("Run now.")
    rt.interrupt()
    rt.interrupt()
    await asyncio.wait_for(rt.wait_idle(), 1)
    assert not provider.requests
    assert len([e for e in events if e["type"] == "finished" and e["stopped"]]) == 1
    await rt.close()
    await rt.close()
    assert rt._task.done()


async def test_stop_never_releases_a_queued_write(make_runtime, tmp_path):
    from test_loop import call

    batch = AssistantMessage(
        tool_calls=[
            bash("echo started; sleep 10").tool_calls[0],
            call("write", path="late.txt", content="too late").tool_calls[0],
        ]
    )
    rt, _, _, events = make_runtime(rule, lambda *_: batch)
    started = asyncio.Event()
    rt.toolbox.on_output = lambda *_: started.set()
    rt.say("Start the batch.")
    await asyncio.wait_for(started.wait(), 2)
    rt.interrupt()
    await asyncio.wait_for(rt.wait_idle(), 4)
    assert events[-1]["stopped"] and not (tmp_path / "late.txt").exists()
    assert [j.status for j in rt.jobs.values()] == ["killed", "killed"]
    check_thread([*rt.thread, UserMessage(content="continue")])


@pytest.mark.parametrize("always", [False, True])
async def test_broken_renderer_cannot_strand_the_session(make_runtime, always):
    rt, _, _, events = make_runtime(rule, lambda *_: say("Ready."))

    def failed(event):
        if always or event["type"] == "finished":
            raise ValueError("bad format")
        events.append(event)

    rt._emit = failed
    rt.say("What's here?")
    await asyncio.wait_for(rt.wait_idle(), 2)
    assert rt.display_error and rt.phase == "idle"
    if not always:
        assert any(e["type"] == "error" and "finished" in e["text"] for e in events)


async def test_journal_write_error_is_reported_once_without_breaking_work(make_runtime):
    rt, _, _, events = make_runtime(rule, lambda *_: say("Ready."))

    class FullDrive:
        def write(self, *_):
            raise OSError("disk full")

        def close(self):
            raise OSError("disk full")

    rt.journal = FullDrive()
    rt.say("What's here?")
    await asyncio.wait_for(rt.wait_idle(), 2)
    assert len([e for e in events if e["type"] == "error" and "disk full" in e["text"]]) == 1
    assert any(event.get("text") == "Ready." and event["type"] == "agent" for event in events)
    assert rt.journal is None
