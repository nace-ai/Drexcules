"""Execution boundaries between what the generator can propose and what the controller owns."""

import asyncio

import pytest

from conftest import bash, check_thread, say
from drexcules.llm.messages import AssistantMessage, ToolCall, ToolResultMessage, UserMessage
from test_loop import call


def rule(name, state):
    if name == "move":
        return {"done": 1} if "ended" in state or "was held" in state else {"edit": 1}
    return {"yes": 0, "routine": 1}


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("search", {"question": "hidden search"}),
        ("web_search", {"question": "hidden external search"}),
        ("sql", {"query": "select 1"}),
        ("py", {"code": "print(1)"}),
        ("write", {"path": "file.py"}),
        ("write", {"path": "file.py", "content": None}),
        ("edit", {"path": "file.py", "old_text": "hello"}),
        ("edit", {"path": "file.py", "old_text": "hello", "new_text": "hi", "replace_all": "false"}),
        ("edit", {"path": "", "old_text": "hello", "new_text": "hi"}),
        ("bash", {"command": []}),
    ],
)
async def test_unadvertised_and_malformed_calls_do_not_execute(make_runtime, tmp_path, name, arguments, monkeypatch):
    source = tmp_path / "file.py"
    source.write_text("hello")
    replies = iter([call(name, **arguments), say("The call was held.")])
    rt, provider, _, events = make_runtime(rule, lambda *_: next(replies), web_search=False, workspace=False)
    calls = []
    monkeypatch.setattr(rt.toolbox, "start", lambda *a, **kw: calls.append(a))
    rt.say("Example.")
    await asyncio.wait_for(rt.wait_idle(), 3)
    assert not [e["text"] for e in events if e["type"] == "error"]
    assert not calls and source.read_text() == "hello"
    assert not rt.wrote and not rt.check.unchecked
    assert not any(e.get("receipt") for e in events)
    assert len(provider.requests) == 2
    check_thread(provider.requests[-1][0])
    assert any(e["type"] == "tool_done" and e["status"] == "refused" for e in events)


async def test_duplicate_tool_ids_are_disambiguated_within_and_between_steps(make_runtime):
    calls = [ToolCall(id="repeated", name="bash", arguments={"command": f"echo {i}"}) for i in range(3)]
    responses = iter(
        [AssistantMessage(tool_calls=calls[:2]), AssistantMessage(tool_calls=calls[2:]), say("All three.")]
    )

    def steps(name, state):
        if name == "move":
            return {"done": 1} if "echo 2" in state else {"run": 1}
        return {"yes": 0}

    rt, provider, _, events = make_runtime(steps, lambda *_: next(responses))
    rt.say("Count to three.")
    await asyncio.wait_for(rt.wait_idle(), 3)
    assert len(rt.jobs) == 3
    assert len({e["id"] for e in events if e["type"] == "tool_done"}) == 3
    check_thread(provider.requests[-1][0])
    assert [m.result.content.splitlines()[0] for m in rt.thread if isinstance(m, ToolResultMessage)] == ["0", "1", "2"]


async def test_reads_share_a_wave_but_cannot_race_a_change(make_runtime, tmp_path):
    file = tmp_path / "file.txt"
    file.write_text("before")

    def read():
        return call("look", what="file.txt").tool_calls[0]

    edit = call("edit", path="file.txt", old_text="before", new_text="after").tool_calls[0]
    batch = AssistantMessage(tool_calls=[read(), read(), edit, read()])
    replies = iter([batch, say("Done with the change.")])
    rt, _, _, _ = make_runtime(rule, lambda *_: next(replies), checks="off")
    sync = asyncio.Event()
    starts = []
    seen = []

    async def hold_read(_):
        starts.append(file.read_text())
        if len(starts) == 2:
            sync.set()
        await asyncio.wait_for(sync.wait(), 1)
        await asyncio.sleep(0.01)
        seen.append(file.read_text())
        return True, seen[-1]

    rt.toolbox.look = hold_read
    rt.say("Read, then edit, then read.")
    await asyncio.wait_for(rt.wait_idle(), 3)
    assert starts == seen == ["before", "before", "after"]


@pytest.mark.parametrize("owner", ["search", "web", "check"])
async def test_controller_jobs_never_create_tool_results_in_a_side_reply(make_runtime, owner):
    rt, *_ = make_runtime(rule, lambda *_: say("Okay."))
    # A side reply happens on a fork while a controller action is still running.
    from drexcules.tools import Job

    job = Job(call=bash("echo ok").tool_calls[0], number=1, owner=owner)
    rt.batch = [job]
    messages = [*rt.floor.fork(), UserMessage(content="progress?")]
    check_thread(messages)
    assert not any(isinstance(m, ToolResultMessage) for m in messages)
    rt.batch = []


async def test_unresolvable_target_has_one_held_result_and_no_error(make_runtime, tmp_path):
    (tmp_path / "loop").symlink_to("loop")
    steps = iter([call("write", path="loop/file.py", content="hello"), say("I couldn't write the file.")])
    rt, provider, _, events = make_runtime(rule, lambda *_: next(steps), max_steps=2)
    rt.say("Create a file.")
    await asyncio.wait_for(rt.wait_idle(), 3)
    assert not [event["text"] for event in events if event["type"] == "error"]
    assert len(provider.requests) == 2
    assert [event["status"] for event in events if event["type"] == "tool_done"] == ["refused"]
    check_thread(provider.requests[1][0])


async def test_project_processes_do_not_inherit_model_credentials_by_default(make_runtime, monkeypatch):
    from drexcules.llm.registry import PROVIDERS

    keys = {spec.api_key_env for spec in PROVIDERS.values() if spec.api_key_env}
    keys.update({"TAVILY_API_KEY", "DREX_API_KEY", "NACE_API_KEY"})
    for key in keys:
        monkeypatch.setenv(key, "private-value")
    monkeypatch.setenv("PROJECT_VALUE", "local-value")
    monkeypatch.setenv("DREXCULES_PASS_ENV", "  OPENAI_API_KEY ,OTHER ")
    monkeypatch.setenv("OPENAI_API_KEY", "allowed-value")
    command = "printf '%s ' " + " ".join(f'"${key}"' for key in sorted(keys)) + ' "$PROJECT_VALUE"'
    steps = iter([bash(command), say("Finished.")])
    rt, _, _, events = make_runtime(rule, lambda *_: next(steps), max_steps=2)
    rt.say("Inspect the environment used by this project.")
    await asyncio.wait_for(rt.wait_idle(), 3)
    output = next(event["content"] for event in events if event["type"] == "tool_done")
    assert "private-value" not in str(events)
    assert output.split() == ["allowed-value", "local-value"]
