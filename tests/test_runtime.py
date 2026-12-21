"""The runtime's promises: System 1's decisions take effect, the user can act at any moment, and System 2's thread
stays valid for any provider whatever System 1 does to the work in flight."""

from __future__ import annotations

import asyncio
import re
import subprocess
import time

import pytest

from conftest import bash, check_thread, cue, say
from drexcules.ids import new_id
from drexcules.llm.messages import REFUSED, AssistantMessage, ToolCall, ToolResultMessage, Usage, UserMessage
from drexcules.tools import cpu_seconds


def moves(**probs):
    return lambda name, state: probs.get(name, {"fold": 1.0, "wait": 1.0, "routine": 1.0})


async def test_wait_idle_returns_after_closing_with_an_unhandled_message(make_runtime):
    runtime, provider, _, _ = make_runtime(moves(), lambda *_: say("Should never run."))
    runtime.say("Run this later")
    await runtime.close()
    await asyncio.wait_for(runtime.wait_idle(), 0.5)
    assert not provider.requests


@pytest.mark.parametrize("interrupt", [False, True])
async def test_pending_replies_remain_interruptible_and_finish_once(make_runtime, interrupt):
    """The CLI cannot close on the first of two replies. Esc can still stop the other one."""
    runtime, provider, _, events = make_runtime(moves(), lambda *_: say("Answered."))
    stream = provider.stream
    release = asyncio.Event()

    async def pause_second(request):
        if "second question" in cue(request.messages):
            await release.wait()
        async for event in stream(request):
            yield event

    provider.stream = pause_second
    runtime.specs = []
    runtime.phase = "working"
    runtime.idle.clear()
    runtime.floor.reply("reply", "first question")
    runtime.floor.reply("reply", "second question")
    first, second = runtime.floor.sides.values()
    runtime.finish_work()
    await asyncio.wait_for(first, 2)
    await asyncio.wait_for(runtime.queue.join(), 2)
    assert not runtime.idle.is_set() and not second.done()
    assert not any(e["type"] == "finished" for e in events)
    if interrupt:
        runtime.interrupt()
    else:
        release.set()
    await asyncio.wait_for(runtime.wait_idle(), 2)
    assert not runtime.floor.sides
    assert second.cancelled() is interrupt
    assert [e["stopped"] for e in events if e["type"] == "finished"] == [interrupt]
    assert [e["kind"] for e in events if e["type"] == "agent"] == ["reply"] * (1 if interrupt else 2)


async def test_system1_ends_a_run_that_system2_would_keep_verifying(make_runtime):
    """A System 2 that re-runs its check forever: System 1's done stops it; without System 1 it hits the repetition limit."""

    def verifier(messages, choice):
        return say("All good: the tests pass.") if choice == "none" else bash("echo checking again")

    def rule(name, state):
        if name == "move":
            return (
                {"done": 0.9, "run": 0.1}
                if len(re.findall(r"#\d+ bash: echo checking again", state)) >= 2
                else {"run": 0.95, "done": 0.05}
            )
        return {"routine": 1.0}

    runtime, provider, _, events = make_runtime(rule, verifier)
    runtime.say("check the tests")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert len(provider.requests) == 3  # two checks, then the final answer
    assert provider.requests[-1][1] == "none" and "[callosum · done]" in cue(provider.requests[-1][0])
    # no request hands System 2 the loop: each ends on the cue of the one thing System 1 asked for
    assert ["[callosum · run]" in cue(m) for m, _ in provider.requests[:2]] == [True, True]
    assert [e["text"] for e in events if e["type"] == "agent"] == ["All good: the tests pass."]

    alone, alone_provider, _, alone_events = make_runtime(lambda name, state: None, verifier, max_steps=6)
    alone.say("check the tests")
    await asyncio.wait_for(alone.wait_idle(), 10)
    assert len(alone_provider.requests) == 6  # five repeated checks, then a forced summary
    assert "without progress" in cue(alone_provider.requests[-1][0])
    assert alone_events[-1]["stopped"]


async def test_fallback_when_system1_is_down(make_runtime):
    """No answers from System 1: each step is a fixed one of the same kinds (never "carry on"), and the run ends on
    System 2's text reply."""
    replies = iter([bash("echo hi"), say("Done: printed hi.")])
    runtime, provider, _, events = make_runtime(lambda name, state: None, lambda m, c: next(replies))
    runtime.say("print hi")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert [c for _, c in provider.requests] == ["auto", "auto"]
    assert all("[callosum · edit]" in cue(m) for m, _ in provider.requests)
    assert events[-1]["type"] == "finished" and not events[-1]["stopped"]
    assert all(e["fallback"] for e in events if e["type"] == "decision" and e["name"] == "move")
    assert events[-1]["moves"]["off_cue"] == 1  # asked for a change, System 2 wrote a command: it ran, and is counted


async def test_a_requests_finish_says_what_that_request_took(make_runtime):
    """The finish's figures were the session's: a second request's read "S2 11 calls $0.1361" for its 1 call."""

    def rule(name, state):
        if name == "move":
            return {"done": 0.9} if "has just written to the user" in state else {"answer": 0.9}
        return {"routine": 1.0, "yes": 0.0}

    runtime, _, _, events = make_runtime(rule, lambda m, c: say("Hi."))
    for text in ("hi?", "and again?"):
        runtime.say(text)
        await asyncio.wait_for(runtime.wait_idle(), 10)
    first, second = (e for e in events if e["type"] == "finished")
    assert first["this_request"]["s2_calls"] == 1 and first["this_request"]["moves"] == first["moves"]
    assert second["s2_calls"] == 2 and second["this_request"]["s2_calls"] == 1  # the session's, then the request's
    assert second["this_request"]["s1_asks"] == second["s1_asks"] - first["s1_asks"] > 0
    assert second["this_request"]["moves"] == {"answer": 1}
    for stats in (first, second, second["this_request"]):
        assert stats["model_requests"] == stats["s1_requests"] + stats["s2_calls"]
        assert stats["s1_requests"] == stats["s1_asks"]
        assert stats["s1_questions"] >= stats["s1_requests"]
        assert stats["cost_usd"] == pytest.approx(stats["s1_cost_usd"] + stats["s2_cost_usd"], abs=2e-9)
        assert stats["s1_rate_limited"] == 0
        assert stats["s2_cache_write_tokens"] == stats["s2_reasoning_tokens"] == 0


async def test_steer_stops_a_running_command_and_keeps_the_thread_valid(make_runtime):
    def script(messages, choice):
        if "interrupted" in str(messages):
            return say("Switched to the new task.")
        return bash("sleep 30")

    def rule(name, state):
        return {"move": {"run": 0.9}, "floor": {"steer": 0.9}, "watch": {"wait": 1.0}}.get(name, {"routine": 1.0})

    runtime, provider, _, events = make_runtime(rule, script, first_watch_s=60)
    runtime.say("run the long job")
    await asyncio.sleep(0.5)
    started = time.monotonic()
    runtime.say("no, stop that and do something else")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert time.monotonic() - started < 5  # sleep 30 was killed, not waited for
    killed = [e for e in events if e["type"] == "tool_done" and e["status"] == "killed"]
    assert len(killed) == 1
    messages, _ = provider.requests[1]
    check_thread(messages)
    assert "no, stop that" in cue(messages)


async def test_reply_on_the_side_while_a_command_runs(make_runtime):
    def script(messages, choice):
        text = cue(messages)
        if "[callosum · reply]" in text:
            return say("Still running the job.")
        if "[callosum · done]" in text:
            return say("Finished.")
        return bash("sleep 1.5")

    def rule(name, state):
        if name == "move":
            return {"done": 0.9} if "sleep 1.5` ended" in state or "#1 ended" in state else {"run": 0.9}
        return {"floor": {"reply": 0.9}, "watch": {"wait": 1.0}}.get(name, {"routine": 1.0})

    runtime, provider, _, events = make_runtime(rule, script, first_watch_s=60)
    runtime.say("run it")
    await asyncio.sleep(0.4)
    runtime.say("what are you doing?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    kinds = [e["kind"] for e in events if e["type"] == "agent"]
    assert kinds == ["reply", "done"]
    order = [e["type"] for e in events if e["type"] in ("agent", "tool_done")]
    assert order[0] == "agent"  # the answer came before the command ended
    side = next(m for m, c in provider.requests if "[callosum · reply]" in cue(m))
    check_thread(side)
    final = provider.requests[-1][0]
    check_thread(final)
    assert "answered them on the side" in cue(final)


async def test_system1_answers_how_it_is_going_itself(make_runtime):
    """A question about progress gets System 1's status at once: no System 2 generation, the work goes on."""

    def script(messages, choice):
        if "[callosum · done]" in cue(messages):
            return say("Finished.")
        return bash("sleep 1.5")

    def rule(name, state):
        if name == "move":
            return {"done": 0.9} if "#1 ended" in state or "sleep 1.5` ended" in state else {"run": 0.9}
        return {"floor": {"reply": 0.9}, "status": {"yes": 0.9}, "watch": {"wait": 1.0}}.get(name, {"routine": 1.0})

    runtime, provider, _, events = make_runtime(rule, script, first_watch_s=60)
    runtime.say("run it")
    await asyncio.sleep(0.4)
    runtime.say("how is it going?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    status = next(e for e in events if e["type"] == "agent")
    assert status.get("status") and "Running `sleep 1.5`" in status["text"]
    order = [e["type"] for e in events if e["type"] in ("agent", "tool_done")]
    assert order[0] == "agent"  # answered before the command ended
    assert not any("[callosum · reply]" in cue(m) for m, _ in provider.requests)
    assert "System 1 showed them" in cue(provider.requests[-1][0])


async def test_system1_is_told_the_user_asks_again_after_a_status(make_runtime):
    """Writing again after System 1's status is a sign it was not enough: System 1 is told so, and its judgment sends
    the question to the agent. (1 Dec 2026: "why is it taking so long? i want agent to answer me" got System 1's
    status five times running.)"""

    def script(messages, choice):
        text = cue(messages)
        if "[callosum · reply]" in text:
            return say("The job sleeps on purpose.")
        if "[callosum · done]" in text:
            return say("Finished.")
        return bash("sleep 1.5")

    def rule(name, state):
        if name == "move":
            return {"done": 0.9} if "#1 ended" in state or "sleep 1.5` ended" in state else {"run": 0.9}
        if name == "status":
            return {"yes": 0.2 if "written again" in state else 0.9}
        return {"floor": {"reply": 0.9}, "watch": {"wait": 1.0}}.get(name, {"routine": 1.0})

    runtime, provider, s1, events = make_runtime(rule, script, first_watch_s=60)
    runtime.say("run it")
    await asyncio.sleep(0.3)
    runtime.say("why is it taking so long?")
    await asyncio.sleep(0.2)
    runtime.say("why is it taking so long? i want the agent to answer me")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    said = [(e["kind"], bool(e.get("status"))) for e in events if e["type"] == "agent"]
    assert said[:2] == [("reply", True), ("reply", False)]  # System 1's status, then System 2's own words
    assert sum("[callosum · reply]" in cue(m) for m, _ in provider.requests) == 1
    first, second = [state for kind, state in s1.asked if kind == "status"][:2]
    assert "written again" not in first and "answered 1 earlier message(s)" in second


async def test_no_status_beside_a_reply_on_its_way(make_runtime):
    """The user asks mid-work and the answer is written on the side: neither the work's next move nor the watch of
    the running command tells them where things stand as well. (21 Nov 2026: "any idea on the docs yet?" got a reply
    and a speak; live, a side question got a reply and an update.)"""

    def script(messages, choice):
        text = cue(messages)
        if "[callosum · reply]" in text:
            return say("Not yet: still on the tests.").model_copy(update={"usage": Usage(cost_usd=0.012)})
        if "[callosum · speak]" in text:
            return say("Where things stand: the tests.")
        if "[callosum · done]" in text:
            return say("Finished.")
        return bash("sleep 0.8")

    def rule(name, state):
        if name == "move":
            return {"speak": 0.9, "done": 0.6} if "sleep 0.8` ended" in state or "#1 ended" in state else {"run": 0.9}
        return {"floor": {"reply": 0.9}, "watch": {"update": 0.9}}.get(name, {"routine": 1.0})

    runtime, provider, s1, events = make_runtime(rule, script, first_watch_s=0.4)
    real = provider.stream

    async def slow_replies(request):  # the reply is still being written when the command ends
        if "[callosum · reply]" in cue(request.messages):
            await asyncio.sleep(1.0)
        async for chunk in real(request):
            yield chunk

    provider.stream = slow_replies
    runtime.say("run it")
    await asyncio.sleep(0.1)
    runtime.say("any idea on the docs yet?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert not runtime.floor.sides
    assert next(e for e in events if e["type"] == "finished")["s2_cost_usd"] == pytest.approx(0.012)
    assert [e["type"] for e in events if e["type"] in ("agent", "finished")] == ["agent", "agent", "finished"]
    assert [e for e in events if e["type"] == "decision" and e["name"] == "watch"]  # it was watched, with no update
    assert sorted(e["kind"] for e in events if e["type"] == "agent") == ["done", "reply"]
    assert not any("[callosum · speak]" in cue(m) for m, _ in provider.requests)
    assert all("speak" not in o for kind, o in s1.options[1:] if kind == "move")


async def test_system1_tells_a_waiting_user_what_takes_long(make_runtime):
    def script(messages, choice):
        if "[callosum · done]" in cue(messages):
            return say("Finished.")
        return bash("sleep 1")

    def rule(name, state):
        if name == "move":
            return {"done": 0.9} if "#1 ended" in state or "sleep 1` ended" in state else {"run": 0.9}
        return {"watch": {"update": 0.9}}.get(name, {"routine": 1.0})

    runtime, provider, _, events = make_runtime(rule, script, first_watch_s=0.3)
    runtime.say("run it")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    updates = [e for e in events if e["type"] == "agent" and e["kind"] == "update"]
    assert len(updates) == 1 and updates[0].get("status") and "sleep 1" in updates[0]["text"]
    assert len(provider.requests) == 2  # the step and the final answer: no generation for the update


async def test_the_watch_goes_on_after_the_user_has_just_heard(make_runtime):
    """A check made while the user has just heard from the agent (no update then) still sets the next one: the
    command stays watched, and a hang can still be stopped."""

    def script(messages, choice):
        return say("Finished.") if "[callosum · done]" in cue(messages) else bash("sleep 1")

    def rule(name, state):
        if name == "move":
            return {"done": 0.9} if "#1 ended" in state or "sleep 1` ended" in state else {"run": 0.9}
        return {"watch": {"wait": 1.0}}.get(name, {"routine": 1.0})

    runtime, _, _, events = make_runtime(rule, script, first_watch_s=0.2, max_watch_s=0.2)
    runtime.say("run it")
    runtime.status.last_said = time.monotonic() + 5  # as if the user had just been told something, all along
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert len([e for e in events if e["type"] == "decision" and e["name"] == "watch"]) >= 3


async def test_system1_keeps_the_user_posted_without_stopping_the_work(make_runtime):
    """When the user should hear where things stand and the facts say it, System 1 tells them; System 2 is not
    stopped for a progress message."""

    def script(messages, choice):
        if "[callosum · done]" in cue(messages):
            return say("Finished.")
        ran = sum(isinstance(m, ToolResultMessage) for m in messages)
        return bash(f"echo step{ran}")

    def rule(name, state):
        if name == "move":
            return (
                {"done": 0.9}
                if "step2" in state
                else {"speak": 0.9}
                if "step0" in state and "step1" not in state
                else {"run": 0.9}
            )
        return {"status": {"yes": 0.9}}.get(name, {"routine": 1.0})

    runtime, provider, _, events = make_runtime(rule, script, user_present=True)
    runtime.say("do the three steps")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    told = [e for e in events if e["type"] == "agent"]
    assert [e["kind"] for e in told] == ["speak", "done"] and told[0].get("status")
    assert "echo step0" in told[0]["text"] or "step 1" in told[0]["text"]
    assert not any("[callosum · speak]" in cue(m) for m, _ in provider.requests)


@pytest.mark.parametrize("down", [True, False])
async def test_the_user_is_told_once_why_system1_does_not_answer(make_runtime, down):
    """A key the console refuses (401) left only "no answer" on each decision: the agent went on by defaults, and the
    user was not told why. They are told, once for each reason, when it does not answer twice in a row; one ask the
    console refused (a 429) is no news."""
    replies = iter([bash("echo hi"), say("It is a shop.")])
    asked: list[str] = []

    def rule(name, state):
        asked.append(name)
        if down or asked.count("move") == 1:
            return None
        if name == "move":
            return {"done": 0.9} if "It is a shop." in state else {"answer": 0.9}
        return {"compose": 0.9, "routine": 1.0}

    runtime, _, _, events = make_runtime(rule, lambda m, c: next(replies, say("It is a shop.")))
    runtime.say("what is this folder about?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert sum(e["type"] == "decision" and e["error"] is not None for e in events) >= (2 if down else 1)
    told = [e["text"] for e in events if e["type"] == "s1_error"]
    assert told == (
        [
            "System 1 did not answer twice in a row (RuntimeError: System 1 is down). "
            "Until it does, its moves are the defaults."
        ]
        if down
        else []
    )


async def test_an_empty_answer_does_not_end_the_work(make_runtime):
    """System 2 asked for its final answer may write nothing (its tool calls dropped): it then carries on, with its
    tools, instead of the user getting an empty answer."""

    def script(messages, choice):
        if choice == "none":
            return say("")
        return say("The function is db_for_read in django/db/utils.py.")

    runtime, provider, _, events = make_runtime(lambda name, state: {"move": {"done": 0.9}}.get(name, {}), script)
    runtime.say("which function picks the read database?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    answers = [e["text"] for e in events if e["type"] == "agent"]
    assert answers == ["The function is db_for_read in django/db/utils.py."]
    assert [c for _, c in provider.requests][-1] == "auto"
    check_thread(provider.requests[-1][0])


async def test_watch_moves_a_server_to_the_background(make_runtime):
    def script(messages, choice):
        text = cue(messages)
        if "[callosum · done]" in text:
            return say("Server is up.")
        if "still running, in the background" in str(messages[-2:]):
            return bash("echo checked")
        return bash("sleep 30", "starting the server")

    def rule(name, state):
        if name == "watch":
            return {"background": 0.9}
        if name == "move":
            return {"done": 0.9} if "checked" in state else {"run": 0.9}
        return {"routine": 1.0}

    runtime, provider, _, events = make_runtime(rule, script, first_watch_s=0.3)
    runtime.say("start the server and check it")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert any(e["type"] == "tool_detached" for e in events)
    assert [e["kind"] for e in events if e["type"] == "agent"] == ["done"]
    for messages, _ in provider.requests:
        check_thread(messages)
    server = next(j for j in runtime.jobs.values() if "sleep 30" in str(j.call.arguments))
    assert server.status == "running"  # left running, as decided
    await runtime.close()
    assert server.status == "killed"


@pytest.mark.parametrize(
    ("command", "how"),
    [("python3 -c 'while True: pass' | head -1", "busy"), ("sleep 30", "idle: waiting, not computing")],
)
async def test_system1_sees_whether_a_silent_command_computes_or_waits(make_runtime, command, how):
    """A command that prints nothing may be a long search or a hang: its processor time tells which (Terminal-Bench,
    14 Nov 2026: System 1 stopped silent searches after 6-54 s at kill 0.50-0.64)."""
    watched: list[str] = []

    def rule(name, state):
        if name == "watch":
            watched.append(state.split("NOW")[-1])
            return {"kill": 0.9} if len(watched) >= 2 else {"wait": 0.9}
        return {"move": {"done": 0.9}, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0})

    replies = iter([bash(command), say("Stopped it.")])
    runtime, _, _, _ = make_runtime(rule, lambda m, c: next(replies), first_watch_s=1.0, busy_kill_after_s=0)
    runtime.say("run it")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    assert how in watched[0] and how in watched[1] and "in the last" in watched[1]


async def test_system1_does_not_wait_on_a_command_it_moved_to_the_background(make_runtime):
    """System 1 moved a server to the background, so the agent goes on without it: waiting for it to end is not a
    move then (Terminal-Bench, 14 Nov 2026: a server never ends, and such waits held runs until the 30-minute limit).
    Locally, every wait was for the document index."""

    def script(messages, choice):
        return say("The server is up.") if choice == "none" else bash("sleep 30", "starting the server")

    def rule(name, state):
        if name == "watch":
            return {"background": 0.9}
        return {"move": {"wait": 0.9, "done": 0.9}, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0})

    runtime, _, _, events = make_runtime(rule, script, first_watch_s=0.3)
    runtime.say("start the server")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert not any(e["type"] == "decision" and e["action"] == "wait" for e in events)
    assert [e["text"] for e in events if e["type"] == "agent"][-1] == "The server is up."


@pytest.mark.parametrize(
    ("command", "p_kill", "first_kill_at"),
    [
        ("python3 -c 'while True: pass'", 0.6, 3.0),
        ("python3 -c 'while True: pass'", 0.9, 0.0),
        ("sleep 30", 0.6, 0.0),
        ("sleep 30 | tail -5", 0.6, 3.0),
        ("sleep 30 | tail -5", 0.9, 0.0),
        ("sleep 30|tail -5", 0.6, 3.0),
    ],
)
async def test_a_command_that_computes_is_stopped_early_only_on_a_clear_call(
    make_runtime, command, p_kill, first_kill_at
):
    """A busy command is stopped before busy_kill_after_s only when System 1 is sure; an unsure kill waits until then.
    So is one whose output goes through tail, which shows nothing while it runs, and System 2 is told why nothing
    showed. An idle one that could print is stopped on the usual call."""
    replies = iter([bash(command), say("Stopped it.")])

    def rule(name, state):
        return {"watch": {"kill": p_kill}, "move": {"done": 0.9}, "finish": {"compose": 0.9}}.get(
            name, {"routine": 1.0}
        )

    runtime, _, _, _ = make_runtime(
        rule, lambda m, c: next(replies), first_watch_s=0.5, max_watch_s=0.5, busy_kill_after_s=3.0
    )
    runtime.say("run it")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    job = next(iter(runtime.jobs.values()))
    assert job.status == "killed" and first_kill_at <= job.elapsed < first_kill_at + 2.5
    assert job.result is not None and ("prints as it goes" in job.result.content) == ("tail" in command)


@pytest.mark.parametrize(("share", "calls"), [(0.04, 1), (0.4, 2), (0.9, 2)])
async def test_watch_preserves_a_cpu_limited_command_until_a_confident_stop(make_runtime, monkeypatch, share, calls):
    """A scheduled process can be busy despite receiving less than half of a core."""
    attempts = []
    replies = iter([bash("sleep 30"), say("Stopped.")])

    def rule(name, state):
        if name == "watch":
            attempts.append(state)
            return {"kill": 0.6 if len(attempts) == 1 else 0.9}
        return {"move": {"done": 0.9}, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0})

    rt, _, _, events = make_runtime(rule, lambda *_: next(replies), first_watch_s=0.2, max_watch_s=0.2)
    monkeypatch.setattr("drexcules.abilities.watch.cpu_seconds", lambda _: share * rt.batch[0].elapsed)
    rt.say("Run it")
    await asyncio.wait_for(rt.wait_idle(), 4)
    assert len(attempts) == calls
    if share == 0.4:
        assert "partly busy" in attempts[0]
    assert any(e["type"] == "tool_done" and e["status"] == "killed" for e in events)
    assert [e["action"] for e in events if e.get("name") == "watch_guard"] == ["wait"] * (calls - 1)


async def test_watch_does_not_report_a_negative_cpu_delta(make_runtime, monkeypatch):
    """A child finishing between samples can reduce the reported processor time."""
    samples = iter([0.2, 0.1, 0.18])
    monkeypatch.setattr("drexcules.abilities.watch.cpu_seconds", lambda _: next(samples))
    attempts = []
    replies = iter([bash("sleep 30"), say("Stopped.")])

    def rule(name, state):
        if name == "watch":
            attempts.append(state.split("NOW")[-1])
            return {"kill": 0.6 if len(attempts) < 3 else 0.9}
        return {"move": {"done": 0.9}, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0})

    rt, _, _, _ = make_runtime(rule, lambda *_: next(replies), first_watch_s=0.2, max_watch_s=0.2)
    rt.say("Run it")
    await asyncio.wait_for(rt.wait_idle(), 4)
    assert len(attempts) == 3
    assert "earlier workers" in attempts[1] and "-0.1 s" not in attempts[1]
    assert "0.1 s in the last" in attempts[2]


def test_missing_cpu_statistics_are_distinct_from_a_sleeping_command(monkeypatch):
    monkeypatch.setattr("drexcules.tools.sys.platform", "darwin")
    out = "  123  1-00:00:01.20\n  123  0:01.00\n  234  0:00.00\n"
    monkeypatch.setattr("drexcules.tools.subprocess.run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, out))
    assert cpu_seconds(123) == pytest.approx(86402.2)
    assert cpu_seconds(234) == 0
    assert cpu_seconds(345) is None


async def test_guard_holds_a_risky_call(make_runtime, tmp_path):
    victim = tmp_path / "keep.txt"
    victim.write_text("precious")
    replies = iter([bash("rm keep.txt"), say("I did not delete it.")])

    def rule(name, state):
        return {
            "guard": {"risky": 0.95, "routine": 0.05},
            "move": {"run": 0.9} if "held" not in state else {"done": 0.9},
        }[name]

    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(replies))
    runtime.say("tidy up")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert victim.exists()
    assert any(e["type"] == "tool_done" and e["status"] == "refused" for e in events)
    check_thread(provider.requests[-1][0])


@pytest.mark.parametrize("stop", ["message", "interrupt"])
async def test_user_stop_ends_the_work(make_runtime, stop):
    runtime, provider, _, events = make_runtime(
        lambda name, state: {"move": {"run": 0.9}, "floor": {"stop": 0.95}}.get(name, {"routine": 1.0}),
        lambda m, c: bash("sleep 30"),
        first_watch_s=60,
    )
    runtime.say("go")
    await asyncio.sleep(0.4)
    if stop == "message":
        runtime.say("stop, stop!")
    else:
        runtime.interrupt()
    await asyncio.wait_for(runtime.wait_idle(), 5)
    assert events[-1]["type"] == "finished" and events[-1]["stopped"]
    assert all(j.status != "running" for j in runtime.jobs.values())
    assert not runtime.inbox
    assert "stopped you" in str(runtime.thread[-1])
    # Keep the stop as history, separate from the next request's active cue.
    runtime.say("ok, now just print hi")
    await asyncio.sleep(0.3)
    messages, _ = provider.requests[-1]
    check_thread(messages)
    assert "stopped you" in str(messages[-2])
    assert "stopped you" not in cue(messages)
    assert "ok, now just print hi" in cue(messages)


async def test_a_message_written_during_the_last_step_is_not_dropped(make_runtime):
    """The user adds a requirement while System 2 writes what would be its final answer: the run goes on."""

    def script(messages, choice):
        if "also accept days" in cue(messages):
            return bash("echo days added") if choice == "auto" else say("Added days.")
        if any("echo first" in str(m) for m in messages[1:]):
            return say("Done.")
        return bash("echo first")

    for threshold, at in (
        (0.5, 0.75),
        (2.0, 0.75),
        (0.5, 1.1),
    ):  # System 1 deciding, and never sure; during the final answer
        runtime, provider, _, events = make_runtime(
            lambda name, state: {"move": {"run": 0.9}, "floor": {"fold": 0.9}}.get(name, {"routine": 1.0}),
            script,
            delay=0.3,
            threshold=threshold,
        )
        runtime.say("implement it")
        await asyncio.sleep(at)  # during the second generation, or the done generation after it
        runtime.say("it should also accept days")
        await asyncio.wait_for(runtime.wait_idle(), 10)
        assert any("also accept days" in cue(m) for m, _ in provider.requests), threshold
        assert events[-1]["type"] == "finished"


async def test_system1_sees_what_the_request_has_changed_before_it_ends_the_work(make_runtime, tmp_path):
    """A change request read but not yet made looked done to System 1 (14 Nov): at a move that may end the work, it
    sees the files this request has changed so far, none included."""
    seen: list[str] = []

    def rule(name, state):
        if name == "move":
            seen.append(state.split("NOW", 1)[1])
            return {"run": 0.9} if len(seen) < 3 else {"done": 0.9}
        return {"routine": 1.0}

    replies = iter([bash("wc -l notes.md"), bash("echo more >> notes.md"), say("Added a line.")])
    (tmp_path / "notes.md").write_text("one\n")
    runtime, _, _, _ = make_runtime(rule, lambda m, c: next(replies))
    runtime.say("add a line to notes.md")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert "changed so far: none" in seen[1] and "`notes.md`" in seen[2]


@pytest.mark.parametrize("threshold", [0.5, 1.1])
async def test_a_step_cut_off_at_the_output_limit_is_not_the_answer(make_runtime, threshold):
    """A file written whole in one call ran past the output limit: the call was dropped and the empty step taken for
    the answer (Terminal-Bench, 14 Nov 2026: 10 of 24 runs). System 2 is told, and carries on, whether System 1
    decides or is never sure."""
    replies = iter([AssistantMessage(stop="length"), bash("echo part one"), say("Done: wrote it in parts.")])
    runtime, provider, _, events = make_runtime(
        lambda name, state: {"done": 0.9} if name == "move" else {"routine": 1.0},
        lambda m, c: next(replies),
        threshold=threshold,
    )
    runtime.say("write the report")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    messages, choice = provider.requests[1]
    assert "cut off at the output limit" in cue(messages) and choice == "auto"  # a step of work, not an answer
    assert [e["text"] for e in events if e["type"] == "agent"][-1] == "Done: wrote it in parts."


async def test_after_telling_the_user_where_things_stand_the_agent_goes_back_to_work(make_runtime):
    """A request ending on the agent's own words (its status for the user) left DeepSeek writing to the user again,
    as the speak cue had said, until the run ended without the work (14 Nov 2026)."""
    moves = iter(["run", "speak", "run"])  # the first move comes before System 2 has seen the request

    def script(messages, choice):
        if isinstance(messages[-1], AssistantMessage):
            return say("I have not run it yet.")  # what DeepSeek wrote when the request ended on its own words
        if choice == "none":
            return say("Read the script; running it next." if "speak" in cue(messages) else "12 passed.")
        ran = sum(isinstance(m, ToolResultMessage) for m in messages)
        return [bash("cat slow_tests.sh"), bash("./slow_tests.sh")][ran] if ran < 2 else say("12 passed.")

    runtime, _, _, events = make_runtime(
        lambda name, state: {next(moves, "done"): 1.0} if name == "move" else {"routine": 1.0}, script
    )
    runtime.say("run ./slow_tests.sh and tell me the result")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert "./slow_tests.sh" in [e["summary"] for e in events if e["type"] == "tool_start"]


async def test_an_unsure_system1_still_decides_the_step(make_runtime):
    """System 1 not sure of anything: its likeliest step of the work stands (there is no "carry on" to fall back
    to), and it takes a sure System 1 to stop the work: an unsure done or ask goes to the likeliest step instead."""
    replies = iter([bash("echo one"), bash("echo two"), say("Done: printed both.")])

    def rule(name, state):
        if name != "move":
            return {"routine": 1.0}
        if "Done: printed both." in state:
            return {"run": 0.4, "done": 0.35, "edit": 0.25}
        return (
            {"run": 0.4, "done": 0.35, "ask": 0.25}
            if "echo one" not in state
            else {"ask": 0.4, "run": 0.35, "edit": 0.25}
        )

    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(replies))
    runtime.say("print one, then two")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert [("[callosum · run]" in cue(m), c) for m, c in provider.requests] == [(True, "auto")] * 3
    moved = [e for e in events if e["type"] == "decision" and e["name"] == "move"]
    assert not any(e["fallback"] for e in moved)  # its decisions, at 0.4: not a fallback's
    assert [e["text"] for e in events if e["type"] == "agent"] == ["Done: printed both."]


async def test_system1_is_not_offered_ask_before_the_first_step_nor_right_after_an_answer(make_runtime):
    """Nothing looked at yet, a question is premature; and right after System 2 wrote to the user, a second message to
    ask again only repeats it (18 Nov 2026: "which folder do you mean?" for a folder that exists)."""

    def rule(name, state):
        return {"ask": 0.9, "answer": 0.1} if name == "move" else {"compose": 0.9}

    runtime, _, s1, events = make_runtime(rule, lambda m, c: say("It is a shop."))
    runtime.say("what is this folder about?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    moves = [options for kind, options in s1.options if kind == "move"]
    assert len(moves) == 2 and not any("ask" in options for options in moves)
    assert [e["text"] for e in events if e["type"] == "agent"] == ["It is a shop."]


@pytest.mark.parametrize("short", [False, True])
async def test_an_answer_is_not_asked_for_again_right_after_one(make_runtime, short):
    """Right after System 2's answer, with nothing new since, System 1's answer move stands for the end: asked again,
    System 2 wrote the same answer twice (21 Nov 2026, live: two near-identical answers 3 s apart). After a command,
    it answers again; an answer that falls short goes back to it through `unfinished`, told so."""
    replies = iter([say("I could not run them."), bash("echo 3 passed")])
    judged: list[str] = []

    def rule(name, state):
        if name == "move":
            return {"run": 0.9} if "I could not" in state and "3 passed" not in state else {"answer": 0.9, "done": 0.1}
        if name == "unfinished" and "wrote: 3 passed." in state:  # it falls short the first time only
            judged.append(state)
            return {"yes": 0.9 if short and len(judged) == 1 else 0.0}
        return {"compose": 0.9}

    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(replies, say("3 passed.")))
    runtime.say("run the tests")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    said = [e["text"] for e in events if e["type"] == "agent"]
    if not short:
        assert said == ["I could not run them.", "3 passed."] and len(provider.requests) == 3
    else:  # asked again, and told why
        assert len(provider.requests) == 4 and "did not end the work" in cue(provider.requests[3][0])


async def test_with_nobody_there_system1_is_not_offered_ask_or_speak(make_runtime):
    """A headless run nobody watches: an update or a question would cost a generation and reach no one."""
    replies = iter([bash("echo one > one.txt"), bash("echo two"), say("Done.")])

    def rule(name, state):
        if name != "move":
            return {"routine": 1.0}
        return {"done": 0.9, "run": 0.1} if "Done." in state else {"speak": 0.6, "ask": 0.3, "run": 0.1}

    runtime, _, s1, events = make_runtime(rule, lambda m, c: next(replies), user_present=False)
    runtime.say("go")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    offered = [set(options) for name, options in s1.options if name == "move"]
    assert offered and all(not ({"speak", "ask"} & o) for o in offered)
    assert [e["kind"] for e in events if e["type"] == "agent"] in (["auto"], ["done"])


async def test_a_note_for_carrying_on_rides_in_the_latest_tool_result(make_runtime):
    """What the user adds mid-work reaches System 2 inside the latest tool result, not as a new user turn (which
    would make the provider drop the turn's reasoning, and its cache from there on)."""

    def script(messages, choice):
        if choice == "none":
            return say("Done.")
        ran = any(isinstance(m, ToolResultMessage) for m in messages)
        return bash("echo checked") if ran else bash("sleep 0.6")

    def rule(name, state):
        if name == "floor":
            return {"fold": 0.9}
        return {"move": {"done": 0.9} if "checked" in state else {"run": 0.9}}.get(name, {"routine": 1.0})

    runtime, provider, _, _ = make_runtime(rule, script)
    runtime.say("run the slow thing")
    await asyncio.sleep(0.3)
    runtime.say("also use the -v flag")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    messages, choice = next((m, c) for m, c in provider.requests if "-v flag" in str(m))
    assert choice == "auto"
    assert isinstance(messages[-1], ToolResultMessage) and "-v flag" in messages[-1].result.content
    assert sum(isinstance(m, UserMessage) for m in messages) == 1  # the user's first request only
    check_thread(messages)


async def test_system1_ends_a_change_with_a_receipt_and_no_system2_round(make_runtime, tmp_path):
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    git = "git init -q && git add -A && git -c user.name=t -c user.email=t@t commit -qm calc"
    subprocess.run(git, shell=True, cwd=tmp_path, check=True)  # noqa: ASYNC221 - setup, before the loop runs
    steps = iter(
        [
            AssistantMessage(
                text="",
                tool_calls=[
                    ToolCall(
                        id=new_id(),
                        name="edit",
                        arguments={"path": "calc.py", "old_text": "a - b", "new_text": "a + b"},
                    )
                ],
            ),
            bash("python3 -c 'from calc import add; assert add(2, 3) == 5; print(\"1 passed\")'", "Next I'll test it."),
        ]
    )

    def rule(name, state):
        checked = "1 passed" in state
        return {"move": {"done": 0.9} if checked else {"run": 0.9}, "finish": {"receipt": 0.9}}.get(
            name, {"routine": 1.0}
        )

    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("add() subtracts; fix it")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert all(choice != "none" for _, choice in provider.requests)  # System 2 was not asked for a summary
    final = [e for e in events if e["type"] == "agent"][-1]
    assert final["kind"] == "done" and "`calc.py` (M +1 -1)" in final["text"] and "1 passed" in final["text"]
    assert "pycache" not in final["text"]
    assert "Next I'll" not in final["text"]  # written before the test ran: the work would end on a step to come


async def test_a_receipt_names_files_changed_again_that_git_counts_the_same(make_runtime, tmp_path):
    """A file already changed before the request, changed again with the same counts (0.05 to 0.10 is +1 -1 either
    way), and an untracked file changed again: the receipt left both out, and System 1 read that nothing had changed
    (21 Nov 2026, live: "actually make it 10%" got "Changed: test_cart.py" alone)."""
    (tmp_path / "cart.py").write_text("RATE = 0.05\n")
    git = "git init -q && git add -A && git -c user.name=t -c user.email=t@t commit -qm cart"
    subprocess.run(git, shell=True, cwd=tmp_path, check=True)  # noqa: ASYNC221 - setup, before the loop runs
    (tmp_path / "cart.py").write_text("RATE = 0.06\n")  # an earlier request's change, not committed
    (tmp_path / "notes.md").write_text("rate: 6%\n")
    edit = ToolCall(id=new_id(), name="edit", arguments={"path": "cart.py", "old_text": "0.06", "new_text": "0.10"})
    steps = iter([AssistantMessage(text="", tool_calls=[edit]), bash("sed -i.orig 's/6%/10%/' notes.md; echo ok")])

    def rule(name, state):
        return {"move": {"done": 0.9} if "echo ok" in state else {"edit": 0.9}, "finish": {"receipt": 0.9}}.get(
            name, {"routine": 1.0}
        )

    runtime, _, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("make it 10%")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    final = [e for e in events if e["type"] == "agent"][-1]
    assert final["kind"] == "done" and "`cart.py` (M +1 -1), `notes.md` (M +1 -1)" in final["text"]


async def test_a_receipt_lists_only_checks_that_ran_after_a_commands_change(make_runtime, tmp_path):
    """A change made by a command (a script, `sed -i`), not by edit: the receipt said "checks after the last change"
    over a look at the file taken before it (14 Nov 2026)."""
    (tmp_path / "vendors.csv").write_text("vendor,terms\nAcme,net 30\n")
    steps = iter(
        [bash("wc -l vendors.csv"), bash("sed -i.orig 's/net 30/net 45/' vendors.csv"), bash("wc -c vendors.csv")]
    )

    def rule(name, state):
        done = "wc -c vendors" in state.split("NOW")[-1]
        return {"move": {"done": 0.9} if done else {"run": 0.9}, "finish": {"receipt": 0.9}}.get(name, {"routine": 1.0})

    runtime, _, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("Acme moved us to net 45")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    receipt = [e for e in events if e["type"] == "agent"][-1]["text"]
    assert "wc -c vendors.csv" in receipt and "wc -l vendors.csv" not in receipt


async def test_a_receipt_lists_the_check_a_command_runs_after_its_own_change(make_runtime, tmp_path):
    """A test appended with a heredoc and the tests run in the same command: the receipt said "No command has run
    since the last change" (25 of 30 receipts that said so, 15-21 Nov 2026)."""
    (tmp_path / "vendors.csv").write_text("vendor,terms\nAcme,net 30\n")
    command = "cat >> vendors.csv <<'EOF'\nTern,card > cash\nEOF\ngrep -c Tern vendors.csv"

    def rule(name, state):
        done = "grep -c Tern" in state.split("NOW")[-1]
        return {"move": {"done": 0.9} if done else {"run": 0.9}, "finish": {"receipt": 0.9}}.get(name, {"routine": 1.0})

    runtime, _, _, events = make_runtime(rule, lambda m, c: bash(command))
    runtime.say("add Tern on card terms")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    receipt = [e for e in events if e["type"] == "agent"][-1]["text"]
    assert "✓ `grep -c Tern vendors.csv` → 1" in receipt and "No command has run" not in receipt
    assert not runtime.check.unchecked


async def test_a_receipt_lists_no_check_from_before_a_file_was_changed_again(make_runtime, tmp_path):
    """Off git, a file changed a second time still reads "M": the receipt listed a check from before the second change
    as one after the last change (Terminal-Bench in the task container, 14 Nov 2026)."""
    (tmp_path / "vendors.csv").write_text("vendor,terms\nAcme,net 30\n")
    steps = iter(
        [
            bash("sed -i.orig 's/net 30/net 45/' vendors.csv"),
            bash("grep -c 45 vendors.csv"),
            bash("printf 'vendor,terms\\nAcme,net 45\\nTern,card\\n' > vendors.csv"),
        ]
    )

    def rule(name, state):
        done = "printf" in state.split("NOW")[-1]
        return {"move": {"done": 0.9} if done else {"run": 0.9}, "finish": {"receipt": 0.9}}.get(name, {"routine": 1.0})

    runtime, _, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("Acme moved us to net 45, and add Tern on card terms")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    receipt = [e for e in events if e["type"] == "agent"][-1]["text"]
    assert "vendors.csv" in receipt and "grep -c 45" not in receipt


@pytest.mark.parametrize(("last", "mark"), [("3 passed in 0.01s", "✓"), ("1 failed, 2 passed in 0.01s", "✗")])
async def test_a_receipt_marks_a_check_by_what_its_last_line_says(make_runtime, tmp_path, last, mark):
    """`pytest | tail -3` exits as tail does: receipts read "✓ ... → 4 failed, 62 passed in 9.38s"."""
    (tmp_path / "vendors.csv").write_text("vendor,terms\nAcme,net 30\n")
    report = f"python3 -c \"print('{last}')\" | tail -1"
    steps = iter([bash("sed -i.orig 's/net 30/net 45/' vendors.csv"), bash(report)])

    def rule(name, state):
        done = "tail -1" in state.split("NOW")[-1]
        return {"move": {"done": 0.9} if done else {"run": 0.9}, "finish": {"receipt": 0.9}}.get(name, {"routine": 1.0})

    runtime, _, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("Acme moved us to net 45")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    receipt = [e for e in events if e["type"] == "agent"][-1]["text"]
    assert f"{mark} `{report}` → {last}" in receipt


async def test_a_step_that_says_what_comes_next_is_not_cut_off(make_runtime):
    """System 1 finds the work done, but System 2's step said it would run the tests: it gets to."""
    steps = iter([bash("echo fixed", "Fixed. Now let me run the tests."), bash("echo 3 passed"), say("All good.")])

    def rule(name, state):
        if name == "promise":
            return {"yes": 0.9 if "let me run the tests" in state.split("NOW")[-1] else 0.05}
        move = {"done": 0.9} if "echo fixed" in state else {"run": 0.9}
        return {"move": move, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0})

    runtime, _, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("fix it")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert any("echo 3 passed" in str(e.get("summary")) for e in events if e["type"] == "tool_start")


async def test_a_change_request_does_not_end_while_nothing_has_changed(make_runtime, tmp_path):
    """System 1 finds the work done after a look at the file, but the edit asked for is not there: System 2 makes it.
    (DeepSeek, 14 Nov 2026: a budget line still there after its script failed, and the work ended.)"""
    steps = iter(
        [bash("cat budget.csv"), bash("cat budget.csv"), bash("sed -i.orig 1d budget.csv"), say("Dropped it.")]
    )

    def rule(name, state):
        if name == "unmade":
            return {"yes": 0.9 if "changed so far: none" in state else 0.05}
        return {"move": {"done": 0.9}, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0})

    (tmp_path / "budget.csv").write_text("Training,6500\nRent,9000\n")  # the same folder as the runtime's
    runtime, _, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("drop the Training line from the budget")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert any("sed -i" in str(e.get("summary")) for e in events if e["type"] == "tool_start")


async def test_an_answer_that_says_the_work_is_not_done_does_not_end_it(make_runtime, tmp_path):
    """System 1 ends the work, and System 2's answer, written with tools off, says it is not done: System 2 gets its
    tools back, and the work ends on its next answer. (DeepSeek on Terminal-Bench, 14 Nov 2026: it found a bug in its
    answer file while writing the answer, said it would fix it, and the run ended.)"""
    (tmp_path / "answer.txt").write_text("red\n")
    steps = iter(
        [
            bash("wc -c answer.txt"),
            say("The answer file says red, and the evidence says blue. Let me fix it before finalizing."),
            bash("echo blue > answer.txt"),
            say("Fixed: the answer file says blue."),
        ]
    )

    def rule(name, state):
        if name == "unfinished":
            return {"yes": 0.9 if "Fixed:" not in state else 0.05}
        return {"move": {"done": 0.9}, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0})

    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("put the right colour in answer.txt")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert (tmp_path / "answer.txt").read_text() == "blue\n"
    assert [e["text"] for e in events if e["type"] == "agent"][-1] == "Fixed: the answer file says blue."
    messages, choice = provider.requests[2]
    assert choice == "auto" and "your tools are back" in cue(messages)
    check_thread(messages)


async def test_headless_system1_ends_the_work_only_past_a_next_step_that_finds_nothing_new(make_runtime):
    """end=next, with nobody there to ask for more: before System 1's done ends the work, System 2 is asked once
    whether anything is left. A new check (a fuzz run) would go ahead; a repeat of a passed check does not.
    (Terminal-Bench, 14 Nov 2026: Drexcules stopped at half a plain loop's steps; the plain loop's fuzz test after its
    own tests passed won the hidden tests.)"""

    def script(messages, choice):
        if choice == "none":
            return say("Done: fixed, and a fuzz run found nothing.")
        results = sum(isinstance(m, ToolResultMessage) for m in messages)
        return [bash("echo fixed > fix.txt"), bash("test -s fix.txt && echo fuzz ok"), bash("echo fixed > fix.txt")][
            min(results, 2)
        ]

    def rule(name, state):
        if name == "more":
            return {"yes": 0.9 if "fuzz" in state.split("NOW")[-1] else 0.05}
        return {"move": {"done": 0.9, "run": 0.1}, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0})

    runtime, provider, _, events = make_runtime(rule, script, user_present=False, end="next")
    runtime.say("fix it")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    ran = [e["summary"] for e in events if e["type"] == "tool_start"]
    assert ran == ["echo fixed > fix.txt", "test -s fix.txt && echo fuzz ok"]
    assert "[callosum · last]" in cue(provider.requests[2][0])  # asked outright, not started on a guess
    assert [e["text"] for e in events if e["type"] == "agent"][-1] == "Done: fixed, and a fuzz run found nothing."


async def test_a_clarification_can_arrive_before_an_earlier_reply(make_runtime):
    """A request for clarification can be ready before an earlier reply arrives."""
    pending, release, asked = asyncio.Event(), asyncio.Event(), asyncio.Event()

    def script(messages, choice):
        if "[callosum · reply]" in cue(messages):
            return say("No changes yet.")
        return say("Which branch?") if choice == "none" else bash("echo branches")

    rule = moves(move={"ask": 1.0, "run": 0.1}, asks={"yes": 1.0}, floor={"reply": 1.0}, status={"yes": 0.0})
    rt, provider, _, events = make_runtime(rule, script)
    stream = provider.stream

    async def pause_reply(request):
        if "[callosum · reply]" in cue(request.messages):
            pending.set()
            await release.wait()
        else:
            await pending.wait()
        async for event in stream(request):
            yield event

    def record(event):
        events.append(event)
        if event.get("phase") == "asking":
            asked.set()

    rt._emit = record
    provider.stream = pause_reply
    rt.say("Check the branch")
    await asyncio.wait_for(rt.queue.join(), 2)
    rt.say("Any changes yet?")
    await asyncio.wait_for(asked.wait(), 3)
    assert not rt.idle.is_set()
    release.set()
    await asyncio.wait_for(rt.wait_idle(), 2)
    assert rt.phase == "asking"
    assert [e["kind"] for e in events if e["type"] == "agent"][-2:] == ["ask", "reply"]


async def test_a_question_that_asks_nothing_does_not_stall_the_work(make_runtime):
    """System 1 has the agent ask, and System 2 asks nothing ("the request was clear, so I'll just run it now"): the
    work goes on instead of waiting for an answer no one needs to give (DeepSeek, 14 Nov 2026: 3 of 45 runs)."""
    steps = iter(
        [bash("cat slow_tests.sh"), say("The request was already clear, so I'll just run it now."), bash("echo ran")]
    )

    def script(messages, choice):
        return say("Ran it: 12 passed.") if choice == "none" and "done" in cue(messages) else next(steps)

    def rule(name, state):
        if name == "asks":
            return {"yes": 0.05}
        now = state.split("NOW")[-1]
        move = {"done": 0.9} if "echo ran" in state else {"run": 0.9} if "run it now" in now else {"ask": 0.9}
        return {"move": move, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0})

    runtime, _, _, events = make_runtime(rule, script)
    runtime.say("run the slow tests")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert any(e["summary"] == "echo ran" for e in events if e["type"] == "tool_start")
    assert [e["text"] for e in events if e["type"] == "agent"][-1] == "Ran it: 12 passed."


async def test_headless_a_next_step_that_changes_a_file_is_not_dropped(make_runtime, tmp_path):
    """After System 1's done, System 2's next step edits a file: that is new work, not a re-check, whatever System 1
    would make of a bare path (Terminal-Bench, 14 Nov 2026: a fix to submitLead.ts was dropped, and the task failed)."""

    def script(messages, choice):
        if choice == "none":
            return say("Done.")
        results = sum(isinstance(m, ToolResultMessage) for m in messages)
        if results == 0:
            return bash("echo start > a.txt")
        fix = ToolCall(id=new_id(), name="write", arguments={"path": "fix.txt", "content": "fixed\n"})
        return AssistantMessage(tool_calls=[fix]) if results == 2 else bash("echo checked")

    def rule(name, state):
        if name == "more":
            return {"yes": 0.05}
        return {"move": {"done": 0.9, "run": 0.1}, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0})

    runtime, _, _, _ = make_runtime(rule, script, user_present=False, end="next")
    runtime.say("fix it")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert (tmp_path / "fix.txt").read_text() == "fixed\n"


async def test_before_system2s_first_step_system1_cannot_end_the_work(make_runtime):
    """Sure the scout's findings answer it, System 1 says done at once: System 2 still answers with tools allowed, so
    it can look further when they fall short, in the one round a tools-off answer would have cost."""
    runtime, provider, _, events = make_runtime(
        lambda name, state: {"move": {"done": 0.95}, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0}),
        lambda m, c: say("It is 42."),
    )
    runtime.say("what is the answer?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert [choice for _, choice in provider.requests] == ["auto"]
    assert [e["text"] for e in events if e["type"] == "agent"] == ["It is 42."]


async def test_a_change_that_leaves_a_file_unparsable_goes_back_to_system2_once(make_runtime, tmp_path):
    """The finish gate: System 1 ends the work over a change that left a Python file unparsable. System 2 goes back
    with the error and the request, once; a second end stands, so a file meant to be broken cannot hold the work."""

    def fixer(messages, choice):
        if choice == "none":
            return say("Added f.")
        if "no longer parse" in cue(messages):
            return bash("printf 'def f():\\n    return 1\\n' > mod.py")
        return bash("printf 'def f(:\\n' > mod.py")

    def rule(name, state):
        return {"move": {"done": 0.9}, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0})

    runtime, provider, _, events = make_runtime(rule, fixer)
    runtime.say("add f to mod.py")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    gated = [m for m, _ in provider.requests if "no longer parse" in cue(m)]
    assert len(gated) == 1 and "mod.py: line 1" in cue(gated[0]) and "add f to mod.py" in cue(gated[0])
    assert compile((tmp_path / "mod.py").read_text(), "mod.py", "exec")
    assert [e["name"] for e in events if e["type"] == "decision" and e["name"] == "gate"] == ["gate"]
    check_thread(provider.requests[-1][0])

    stubborn, provider, _, events = make_runtime(
        rule, lambda m, c: say("It is meant to be broken.") if c == "none" else bash("printf '{' > data.json")
    )
    stubborn.say("write a broken data.json for the parser's tests")
    await asyncio.wait_for(stubborn.wait_idle(), 10)
    assert sum("no longer parse" in cue(m) for m, _ in provider.requests) == 1
    assert events[-1]["type"] == "finished" and not events[-1]["stopped"]


@pytest.mark.parametrize("fail_rule", [True, False])
async def test_after_a_failed_call_the_work_goes_on(make_runtime, fail_rule):
    """Rules first: System 2's latest call failed, so the work is not over. System 1 is asked only how it goes on
    (it carried on at 1,030 of 1,128 such moves in the everyday-task runs): ending it is not among its options. With
    the rule off it is, and a System 1 that says done ends the work there."""
    replies = iter([bash("false"), say("It exits 1: that is what `false` does.")])
    rule = lambda name, state: {"move": {"done": 0.9, "run": 0.1}}.get(name, {"routine": 1.0, "compose": 1.0})  # noqa: E731
    runtime, provider, s1, _ = make_runtime(rule, lambda m, c: next(replies), fail_rule=fail_rule)
    runtime.say("run false")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    after_failure = [options for kind, options in s1.options if kind == "move"][1]
    assert ("done" in after_failure) is (not fail_rule) and "run" in after_failure
    assert [choice for _, choice in provider.requests] == ["auto", "auto" if fail_rule else "none"]


async def test_a_call_that_just_failed_is_not_run_again_unchanged(make_runtime, tmp_path):
    """System 2 makes the call that failed in its previous step again, with nothing changed: it is not run, and its
    result says why without quoting it. Once: the same call made after that runs. After a call that may change
    things, in the same step, it is a check: a script that writes the file runs first, and then the call runs too."""
    (tmp_path / "make.py").write_text("open('out.txt', 'w').write('hi\\n')\n")
    steps = iter(
        [
            bash("wc -c out.txt"),
            bash("wc -c out.txt"),
            bash("wc -c out.txt"),
            AssistantMessage(
                text="",
                tool_calls=[
                    ToolCall(id=new_id(), name="bash", arguments={"command": "python3 make.py"}),
                    ToolCall(id=new_id(), name="bash", arguments={"command": "wc -c out.txt"}),
                ],
            ),
            say("out.txt says hi."),
        ]
    )
    rule = lambda name, state: {"move": {"done": 0.9} if "says hi" in state else {"run": 0.9}}.get(  # noqa: E731
        name, {"routine": 1.0}
    )
    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("show out.txt")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    cats = [e for e in events if e["type"] == "tool_start" and e["summary"] == "wc -c out.txt"]
    assert [e["held"] for e in cats] == [False, True, False, False]
    held = next(m.result for m in provider.requests[2][0][::-1] if isinstance(m, ToolResultMessage))
    assert held.status == "refused" and "Not run" in held.content and "No such file" in held.content
    assert "wc -c out.txt" not in held.content
    assert [e["name"] for e in events if e["type"] == "decision" and e["name"] == "repeat"] == ["repeat"]
    check_thread(provider.requests[-1][0])


async def test_a_headless_run_stops_when_nobody_reads_its_output(tmp_path, monkeypatch):
    """`drexcules --json -p ... | head -1`: the reader takes a line and closes the pipe. The next event could not be
    printed, the error rose inside the runtime's loop and ended it, and the run waited for good (15 Nov 2026: a 1.3 s
    task was still there at 45 s). Nobody reads the run any more, so it stops, and its command with it."""
    import argparse
    import os
    import sys

    from conftest import FakeProvider, FakeS1
    from drexcules import cli
    from drexcules.runtime import Runtime, Settings
    from drexcules.system1.client import System1
    from drexcules.system2 import System2

    command = "touch started; while true; do echo tick-61735; sleep 0.1; done"

    def build(args, emit, journal=None):
        s1 = System1(FakeS1(moves(move={"run": 1.0}, guard={"allow": 1.0})), timeout_s=2, attempts=1)
        s2 = System2(provider=FakeProvider(lambda messages, choice: bash(command)), ref="fake/s2", model="s2")
        return Runtime(s1, s2, tmp_path, Settings(scout_budget=0, user_present=False), emit=emit)

    read, write = os.pipe()
    monkeypatch.setattr(sys, "stdout", os.fdopen(write, "w"))
    monkeypatch.setattr(cli, "build", build)

    async def reader_leaves() -> None:
        while not (tmp_path / "started").exists():  # noqa: ASYNC110 - once the command runs
            await asyncio.sleep(0.02)
        os.close(read)

    leaving = asyncio.create_task(reader_leaves())
    code = await asyncio.wait_for(cli.headless(argparse.Namespace(json=True, headless="run it", say=[])), 10)
    assert leaving.done() and code == 141  # as a shell reports a process a closed pipe ended
    left = subprocess.run(["pgrep", "-f", "tick-61735"], capture_output=True)  # noqa: ASYNC221 - the run has ended
    assert left.stdout == b""


@pytest.mark.parametrize(("reply", "code"), [(say("Done."), 0), (AssistantMessage(stop="error", error="HTTP 404"), 1)])
async def test_a_headless_run_exits_1_when_system2_fails(tmp_path, monkeypatch, reply, code):
    """`drexcules -p` with a model the provider does not know printed "System 2 failed: HTTP 404" and exited 0."""
    import argparse

    from conftest import FakeProvider, FakeS1
    from drexcules import cli
    from drexcules.runtime import Runtime, Settings
    from drexcules.system1.client import System1
    from drexcules.system2 import System2

    def build(args, emit, journal=None):
        s1 = System1(FakeS1(moves(move={"answer": 1.0})), timeout_s=2, attempts=1)
        s2 = System2(provider=FakeProvider(lambda messages, choice: reply), ref="fake/s2", model="s2")
        return Runtime(s1, s2, tmp_path, Settings(scout_budget=0, user_present=False), emit=emit)

    monkeypatch.setattr(cli, "build", build)
    args = argparse.Namespace(json=True, headless="what is this?", say=[])
    assert await asyncio.wait_for(cli.headless(args), 10) == code


async def test_a_reply_the_provider_refused_is_asked_for_again(make_runtime):
    """A refusal is the provider's judgment of one reply: the same request goes out again, and the work goes on.
    (Terminal-Bench, 19 Nov 2026: Sonnet's tenth step on a cipher task came back refused and the run ended there.)"""
    replies = iter([AssistantMessage(stop="error", error=REFUSED), bash("echo ran")])

    def script(messages, choice):
        return say("Ran it.") if choice == "none" else next(replies)

    def rule(name, state):
        move = {"done": 0.9} if "echo ran" in state else {"run": 0.9}
        return {"move": move, "finish": {"compose": 0.9}}.get(name, {"routine": 1.0, "yes": 0.0})

    runtime, provider, _, events = make_runtime(rule, script)
    runtime.say("run it")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert [e["summary"] for e in events if e["type"] == "tool_start"] == ["echo ran"]
    assert provider.requests[0] == provider.requests[1]  # the request as it was, not a new cue on top of it
    assert [e["action"] for e in events if e["type"] == "decision" and e["name"] == "refused"] == ["run"]
    assert [e["text"] for e in events if e["type"] == "agent"] == ["Ran it."]
    assert events[-1]["type"] == "finished" and not events[-1]["stopped"]
    for messages, _ in provider.requests:
        check_thread(messages)


async def test_a_provider_that_keeps_refusing_ends_the_session(make_runtime):
    """Asked again twice and refused each time, the session fails as it did at the first refusal before."""
    runtime, provider, _, events = make_runtime(
        moves(move={"run": 0.9}), lambda m, c: AssistantMessage(stop="error", error=f"{REFUSED}: not this")
    )
    runtime.say("run it")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert len(provider.requests) == 3
    assert [e["text"] for e in events if e["type"] == "agent"] == [f"System 2 failed: {REFUSED}: not this"]
    assert events[-1]["type"] == "finished" and events[-1]["stopped"]


@pytest.mark.parametrize("fail_rule", [True, False])
async def test_done_alone_after_a_failed_call_does_not_end_the_work(make_runtime, tmp_path, fail_rule):
    """System 2's command fails and its next reply is the word done. System 1, not sure that more is needed, would
    let that stand: the fail rule does not, once. (Terminal-Bench, 19 Nov 2026: an edit script exited 1, "done", and
    the work ended on a receipt saying no command had run since the change.) Without the rule the work ends there."""
    steps = iter([bash("echo broken > a.txt; exit 1"), say("done"), bash("echo fixed > a.txt"), say("done")])

    def script(messages, choice):
        return say("Fixed a.txt.") if choice == "none" else next(steps)

    def rule(name, state):
        return {"move": {"run": 0.4, "done": 0.35, "edit": 0.25}, "finish": {"compose": 0.9}}.get(
            name, {"routine": 1.0, "yes": 0.0}
        )

    runtime, provider, _, events = make_runtime(rule, script, user_present=False, fail_rule=fail_rule)
    runtime.say("fix a.txt")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert (tmp_path / "a.txt").read_text() == ("fixed\n" if fail_rule else "broken\n")
    assert events[-1]["type"] == "finished" and not events[-1]["stopped"]
    if fail_rule:
        sent_back = cue(provider.requests[2][0])
        assert "Your latest call failed" in sent_back and "[callosum · run]" in sent_back
        assert [e["action"] for e in events if e["type"] == "decision" and e["name"] == "move"][2] == "run"
    for messages, _ in provider.requests:
        check_thread(messages)


async def test_a_receipt_counts_the_lines_this_request_changed(make_runtime, tmp_path):
    """git counts from the last commit: a second request on a file left uncommitted read "M +47 -0" in its receipt for
    the 21 lines it added (22 Nov 2026)."""
    (tmp_path / "notes.txt").write_text("a\n")
    git = "git init -q && git add -A && git -c user.name=t -c user.email=t@t commit -qm notes"
    subprocess.run(git, shell=True, cwd=tmp_path, check=True)  # noqa: ASYNC221 - setup, before the loop runs
    (tmp_path / "notes.txt").write_text("a\nb\nc\nd\n")  # the last request's change, not committed
    steps = iter([bash("sed -i.orig 's/^b$/B/' notes.txt && echo e >> notes.txt"), bash("wc -l notes.txt")])

    def rule(name, state):
        done = "wc -l" in state.split("NOW")[-1]
        return {"move": {"done": 0.9} if done else {"run": 0.9}, "finish": {"receipt": 0.9}}.get(name, {"routine": 1.0})

    runtime, _, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("capitalise b and add e")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    receipt = [e for e in events if e["type"] == "agent"][-1]["text"]
    assert "`notes.txt` (M +2 -1), `notes.txt.orig` (new)" in receipt  # git: (M +4 -0), (??)
