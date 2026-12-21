"""In inspection mode both systems can ask for evidence. Neither can dispatch a change or a command."""

import asyncio
from pathlib import Path

import openpyxl
import pytest

from conftest import FakeProvider, FakeS1, check_thread, cue, say
from drexcules import prompts, sessions
from drexcules.cli import parser, validate
from drexcules.llm.messages import AssistantMessage, ToolCall
from drexcules.llm.registry import ConfigError
from drexcules.runtime import Runtime, Settings
from drexcules.system1.client import System1
from drexcules.system2 import System2
from drexcules.workspace.index import HOME
from drexcules.workspace.tools import SqlSession, read_document


def pick(name, state):
    return {"answer": 0.85, "done": 0.1} if name == "move" else {"routine": 1.0, "yes": 0.0}


def test_inspect_flags():
    for option in ["--py", "--walk", "--demo"]:
        with pytest.raises(ConfigError, match="--inspect"):
            validate(parser().parse_args(["--inspect", option]))
    validate(parser().parse_args(["--inspect", "-q", "-p", "review my changes"]))


async def test_inspection_dispatch_rejects_generated_actions_and_controller_checks(make_runtime, tmp_path, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "dummy")
    source = tmp_path / "example.py"
    source.write_text("gold = 7\n")
    (tmp_path / "test_demo.py").write_text("open('tested','w')\n")
    calls = [
        ToolCall(id="w", name="write", arguments={"path": "example.py", "content": "--"}),
        ToolCall(id="b", name="bash", arguments={"command": "touch shell"}),
        ToolCall(id="p", name="py", arguments={"code": "open('py','w')"}),
        ToolCall(id="e", name="edit", arguments={"path": "example.py", "old_text": "7", "new_text": "0"}),
        ToolCall(id="q", name="look", arguments={"what": "example.py"}),
    ]
    # Even a non-compliant provider inventing names outside the advertised tool set cannot execute them.
    steps = iter([AssistantMessage(tool_calls=calls), say("The value is 7. I could only inspect the source.")])
    rt, provider, s1, events = make_runtime(
        pick, lambda *_: next(steps), inspect=True, walk=True, py=True, user_present=False
    )
    rt.search.set_walk(True)
    assert not rt.settings.walk and not rt.web.available
    rt.say("Run the tests and edit example.py.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert [s.name for s in rt.specs] == ["look"]
    assert "gold = 7" in cue(provider.requests[1][0])
    assert [e["name"] for e in events if e["type"] == "tool_start" and e["held"]] == ["write", "bash", "py", "edit"]
    assert [(e["name"], e["action"]) for e in events if e["type"] == "decision" and e["name"] == "guard"] == []
    assert all(
        not {"run", "edit", "check", "web", "documents"}.intersection(opts) for key, opts in s1.options if key == "move"
    )
    check_thread(provider.requests[1][0])
    owned = ToolCall(id="controller", name="bash", arguments={"command": "touch from_controller"})
    await rt.start_batch(AssistantMessage(tool_calls=[owned]), owner="check")
    assert rt.jobs["controller"].status == "refused"
    assert source.read_text() == "gold = 7\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["example.py", "test_demo.py"]


async def test_inspection_still_runs_system_one_search(make_runtime, tmp_path):
    (tmp_path / "tax.py").write_text("def state_tax():\n    return 4\n")

    def rule(key, state):
        if key == "move":
            return {"search": 1, "answer": 0.1}
        return {"yes": 1} if key == "noul" else {"yes": 0}

    rt, provider, _, events = make_runtime(
        rule, lambda *_: say("The tax is 4."), inspect=True, scout_budget=3000, user_present=False
    )
    rt.say("Where is state_tax computed?")
    await asyncio.wait_for(rt.wait_idle(), 6)
    assert any(e["type"] == "look" and e.get("by") == "s1" and e["shown"] for e in events)
    assert "return 4" in cue(provider.requests[0][0])
    assert provider.requests[0][0][0].content == prompts.INSPECT
    assert not (tmp_path / ".drexcules_code").exists()


async def test_inspection_fallback_is_an_answer(make_runtime):
    rt, provider, _, _ = make_runtime(
        lambda *_: None, lambda *_: say("I cannot make changes in this mode."), inspect=True
    )
    rt.say("Fix my program.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert "[callosum · answer]" in cue(provider.requests[0][0])


def workbook(root: Path):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Parts"
    sheet.append(["part", "cost"])
    sheet.append(["bolt", 2])
    book.save(root / "parts.xlsx")


async def test_inspection_workbook_creates_no_project_files(make_runtime, tmp_path):
    workbook(tmp_path)
    query = ToolCall(id="tabs", name="look", arguments={"what": "parts.xlsx tab Parts"})
    steps = iter([AssistantMessage(tool_calls=[query]), say("2")])
    rt, provider, _, events = make_runtime(pick, lambda *_: next(steps), inspect=True)
    rt.say("What does a bolt cost in parts.xlsx?")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert "bolt" in cue(provider.requests[1][0])
    assert not (tmp_path / HOME).exists()
    assert not any(e["type"] == "index_start" for e in events)


def test_ephemeral_document_reads_do_not_replace_sql_staging(tmp_path):
    workbook(tmp_path)
    assert read_document(tmp_path / "parts.xlsx", tmp_path)[0]
    assert not (tmp_path / HOME).exists()
    ok, text = SqlSession(tmp_path).run("SELECT cost FROM parts__parts")
    assert ok and "2" in text
    assert (tmp_path / HOME / "tables").is_dir()


@pytest.mark.parametrize("recover", ["complete", "journal", "stale"])
async def test_session_keeps_inspection_when_resumed(tmp_path, recover):
    journal = tmp_path / "history.jsonl"

    def new(inspect):
        return Runtime(
            System1(FakeS1(pick)),
            System2(provider=FakeProvider(lambda *_: say("ok")), ref="fake/s2", model="s2"),
            tmp_path,
            Settings(inspect=inspect, scout_budget=0),
            journal=journal,
        )

    first = new(True)
    first.start()
    first.say("Review.")
    await asyncio.wait_for(first.wait_idle(), 5)
    await first.close()
    if recover == "journal":
        sessions.state_path(journal).unlink()
    if recover == "stale":
        import json

        path = sessions.state_path(journal)
        state = json.loads(path.read_text())
        state.pop("inspect")
        state["thread"][0]["content"] = prompts.SYSTEM
        path.write_text(json.dumps(state))
    state = sessions.load(journal)
    second = new(False)
    try:
        second.resume(state, journal)
        assert second.settings.inspect and second.settings.checks == "off"
        assert [s.name for s in second.specs] == ["look"]
        assert second.thread[0].content == prompts.INSPECT
    finally:
        await second.close()
