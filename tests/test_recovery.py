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


def keep_working(name, state):
    if name == "move":
        return {"done": 1} if "has just written to the user" in state else {"run": 1}
    return {"yes": 0, "routine": 1}


@pytest.mark.parametrize("commands", [["echo same > note.txt"], ["echo one", "echo two"], ["false"]])
async def test_identical_work_and_evidence_do_not_spend_the_whole_budget(make_runtime, commands):
    def script(messages, choice):
        if choice == "none":
            assert "without progress" in cue(messages)
            return say("I could not finish.")
        return bash(commands[(len(provider.requests) - 1) % len(commands)])

    rt, provider, s1, events = make_runtime(keep_working, script, user_present=False, max_steps=16)
    rt.say("Fix the problem.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    for messages, _ in provider.requests:
        check_thread(messages)
    assert len(provider.requests) < 12
    assert any("repeating" in cue(m) for m, _ in provider.requests)
    assert any("repeating" in state for key, state in s1.asked if key == "move")
    assert len([e for e in events if e["type"] == "limit"]) == 1
    assert events[-1]["limit_reached"] and events[-1]["stopped"]
    rt.say("Try once more.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert len([e for e in events if e["type"] == "limit"]) == 2


async def test_a_different_step_after_the_warning_can_finish_normally(make_runtime):
    def script(messages, choice):
        if choice == "none" or "repeating" in cue(messages):
            return say("That command was inconclusive.")
        return bash("echo same")

    rt, provider, _, events = make_runtime(keep_working, script, user_present=False, max_steps=12)
    rt.say("Run the command.")
    await asyncio.wait_for(rt.wait_idle(), 4)
    assert 3 <= len(provider.requests) <= 5
    assert not events[-1]["stopped"]


@pytest.mark.parametrize(
    ("task", "command", "options"),
    [
        ("Apply all steps.", "echo progress >> out.txt", {}),
        ("Run it 6 times.", "echo same", {}),
        ("Try a command.", "echo same", {"repeat_block": False}),
    ],
)
async def test_actual_progress_or_requested_repetition_is_not_interrupted(make_runtime, task, command, options):
    replies = iter([bash(command) for _ in range(6)] + [say("Finished.")])
    rt, provider, _, events = make_runtime(keep_working, lambda *_: next(replies), max_steps=12, **options)
    rt.say(task)
    await asyncio.wait_for(rt.wait_idle(), 4)
    assert not events[-1]["stopped"]
    assert len(provider.requests) == 7
    assert not any("repeating" in cue(m) for m, _ in provider.requests)


@pytest.mark.parametrize(
    ("task", "path"),
    [
        ("Build a Python command-line tool at `src/tool.py` that sorts rows.", "src/tool.py"),
        ("Write a tool named fetch.js.", "fetch.js"),
        ("Create ./hello.py", "hello.py"),
        ("Implement an algorithm in app/main.rs", "app/main.rs"),
        ("Create tests for src/tool.py", None),
        ("Read src/tool.py then write about it.", None),
        ("Create /some/other/root/new.py", None),
        ("Create ../outside.py", None),
        ("Build from src/main.py", None),
        ("Write .env", None),
        ("Write .private/config.py", None),
        ("Write a note at report.txt", None),
    ],
)
def test_redirect_tracks_only_an_explicit_missing_source_file(tmp_path, task, path):
    from callosum.abilities.guard.progress import missing_output

    assert missing_output(tmp_path, task) == path
    if path:
        file = tmp_path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
        assert missing_output(tmp_path, task) is None


async def test_redirect_uses_one_existing_generation_slot_after_distinct_experiments(make_runtime, tmp_path):
    from test_loop import call

    def script(messages, choice):
        if len(provider.requests) <= 6:
            return bash(f"echo result-{len(provider.requests)}")
        if "working implementation" in cue(messages):
            return call("write", path="calc.py", content="x = 42\n")
        return say("Finished.")

    rt, provider, _, events = make_runtime(keep_working, script, user_present=False, max_steps=12)
    rt.say(f"Build a script at `{tmp_path}/calc.py` that sets x to 42.")
    await asyncio.wait_for(rt.wait_idle(), 6)
    assert (tmp_path / "calc.py").read_text() == "x = 42\n"
    assert "· edit" in cue(provider.requests[6][0])
    assert sum(e.get("name") == "progress" for e in events) == 1
    assert not events[-1]["limit_reached"]


@pytest.mark.parametrize(
    "task,enabled,expected",
    [
        ("Measure the generated datasets.", True, [20, 25]),
        ("Keep running until the signal changes.", True, []),
        ("Measure the generated datasets.", False, []),
    ],
)
async def test_long_command_sequence_uses_existing_cues_for_budget_updates(make_runtime, task, enabled, expected):
    def script(messages, choice):
        if len(provider.requests) <= 26:
            return bash(f"echo result-{len(provider.requests)}")
        return say("Measured.")

    rt, provider, s1, events = make_runtime(
        keep_working, script, user_present=False, max_steps=30, repeat_block=enabled
    )
    rt.say(task)
    await asyncio.wait_for(rt.wait_idle(), 12)
    assert [i for i, (messages, _) in enumerate(provider.requests) if "work steps remain" in cue(messages)] == expected
    reminders = [e for e in events if e.get("action") == "remind"]
    assert [e["extra"]["remaining"] for e in reminders] == [30 - i for i in expected]
    assert all(e["extra"]["commands"] == 8 for e in reminders)
    assert len(provider.requests) == 27 and not events[-1]["limit_reached"]
    assert not any(key == "progress" for key, _ in s1.asked)


async def test_near_limit_notice_preserves_room_to_finish(make_runtime):
    def script(messages, choice):
        return bash(f"echo result-{len(provider.requests)}") if len(provider.requests) <= 6 else say("Finished.")

    rt, provider, _, events = make_runtime(keep_working, script, user_present=False, max_steps=11)
    rt.say("Review the recorded results.")
    await asyncio.wait_for(rt.wait_idle(), 6)
    assert "5 work steps remain including this one" in cue(provider.requests[-1][0])
    assert sum(e.get("name") == "progress" for e in events) == 1
    assert not events[-1]["limit_reached"]
