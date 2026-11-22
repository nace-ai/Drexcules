"""The terminal UI on a scripted session: what lands in which panel, and the model and thinking commands."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from textual.widgets import OptionList

from callosum.runtime import Runtime, Settings
from callosum.system1.client import System1
from callosum.system2 import System2
from callosum.tui.app import CallosumApp, CueView, EntryView, ToolView, UserMessage
from callosum.tui.masthead import BRIDGE, MARK_COLUMNS, mark
from callosum.tui.prompt import Prompt
from conftest import FakeProvider, FakeS1, bash, say


def rule(name: str, state: str) -> dict[str, float]:
    if name == "move":
        return {"done": 0.9} if "has just written to the user" in state else {"edit": 0.9}
    return {"routine": 1.0, "yes": 0.0}


def app_on(tmp_path: Path, script) -> CallosumApp:
    """The app on a scripted session it starts itself, as `callosum` does (the runtime's tasks in the app's context)."""
    runtime = Runtime(
        System1(FakeS1(rule), timeout_s=2, attempts=1),
        System2(provider=FakeProvider(script), ref="fake/s2", model="s2"),
        tmp_path,
        Settings(scout_budget=0),
    )
    return CallosumApp(argparse.Namespace(prompt=None), runtime, lister=listed)


async def listed() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """What the providers list, for the pickers: two of OpenRouter's, the console's and one of the decisions API's."""
    system2 = [("openrouter/qwen/qwen3.8-27b", "Qwen3.8 27B"), ("openrouter/z-ai/glm-5", "")]
    system1 = [("drex-latest", "= drex-max-v1.1"), ("drex-max-finance", ""), ("decisions:liquid/d1.2", "LiquidAI")]
    return system2, system1


async def run(app: CallosumApp, pilot, seconds: float = 10) -> None:
    await asyncio.wait_for(app.rt.wait_idle(), seconds)
    await pilot.pause(0.2)


async def test_the_conversation_is_left_and_the_two_systems_right(tmp_path: Path):
    replies = iter([bash("echo hi", "Looking."), say("Done: it printed hi.")])
    app = app_on(tmp_path, lambda m, c: next(replies))
    async with app.run_test(size=(180, 50)) as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"say hi", "enter")
        await run(app, pilot)
        conversation, work, decisions = (app.query_one(f"#{name}") for name in ("conversation", "work", "decisions"))
        assert conversation.query(UserMessage) and not work.query(UserMessage)
        assert work.query(CueView) and work.query(ToolView)  # System 2's thread: what entered it, its call
        kinds = [view.render().plain.split()[1] for view in decisions.query(EntryView)]
        assert kinds[0] == "›" and "→" in kinds  # System 1's timeline: your message, the call, in order
        assert decisions.query(".decision")
        assert not decisions.query(".empty") and not work.query(".empty")


async def test_shift_tab_cycles_system2s_thinking_and_the_commands_switch_models(tmp_path: Path, monkeypatch):
    app = app_on(tmp_path, lambda m, c: say("ok"))
    runtime = app.rt
    async with app.run_test(size=(180, 50)) as pilot:
        levels = app.levels(runtime.s2)
        await pilot.press("shift+tab")
        assert runtime.s2.effort == levels[0]
        await pilot.press("shift+tab")
        assert runtime.s2.effort == levels[1]
        app.command("/thinking", levels[-1])
        assert runtime.s2.effort == levels[-1]
        spent = runtime.s2.usage
        app.command("/system2", "ollama/qwen3:30b")
        assert runtime.s2.ref == "ollama/qwen3:30b" and runtime.s2.usage is spent  # the spend goes on
        monkeypatch.setenv("DREX_API_KEY", "k")
        app.command("/system1", "drex-max")
        assert runtime.s1.name == "drex-max"
        monkeypatch.delenv("DREX_API_KEY")
        monkeypatch.delenv("NACE_API_KEY", raising=False)
        app.command("/system1", "drex-latest")  # no key: it stays, and says why
        assert runtime.s1.name == "drex-max"
        app.command("/system2", "")
        await pilot.pause(0.1)
        assert app.screen.__class__.__name__ == "Picker"


async def test_s1_caps_lists_system1s_capabilities_and_switches_code_search(tmp_path: Path):
    """Code search, the walk of the project's tree, is a capability, on until switched off: `/s1_caps` alone lists
    its settings to pick from, the one in use highlighted."""
    app = app_on(tmp_path, lambda m, c: say("ok"))
    runtime = app.rt
    async with app.run_test(size=(180, 50)) as pilot:
        assert runtime.settings.walk is True

        async def picker() -> OptionList:
            app.command("/s1_caps", "")
            await pilot.pause(0.1)
            assert app.screen.__class__.__name__ == "Picker"
            return app.screen.query_one("#picker-list", OptionList)

        listed = await picker()
        assert listed.get_option_at_index(listed.highlighted).id == "code search on"
        await pilot.press("down", "down", "enter")  # on, always, off
        await pilot.pause(0.1)
        assert runtime.settings.walk is False
        listed = await picker()
        assert listed.get_option_at_index(listed.highlighted).id == "code search off"
        await pilot.press("escape")
        await pilot.pause(0.1)
        assert runtime.settings.walk is False
        app.command("/s1_caps", "code search on")
        app.command("/s1_caps", "code search off")
        assert runtime.settings.walk is False
        app.command("/s1_caps", "code search")  # no on or off: flipped
        assert runtime.settings.walk is True
        app.command("/s1_caps", "code search always")  # every search walks, the keyword search never stands
        assert runtime.settings.walk is True and runtime.settings.search_sure > 1
        listed = await picker()
        assert listed.get_option_at_index(listed.highlighted).id == "code search always"
        await pilot.press("escape")
        app.command("/s1_caps", "code search on")
        assert runtime.settings.walk is True and runtime.settings.search_sure == Settings.search_sure
        app.command("/s1_caps", "code search off")
        assert runtime.settings.walk is False
        app.command("/s1_caps", "telepathy on")
        await pilot.pause(0.1)
        assert "No capability called 'telepathy'" in "\n".join(str(w.render()) for w in app.query(".notice"))
        assert runtime.settings.walk is False


async def test_a_search_the_keywords_answered_says_why_no_walk_followed(tmp_path: Path):
    """A search that stopped at the keyword search says why in System 1's stream, and how to have the walk."""
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)) as pilot:
        for sure in (True, False):
            app.runtime_event(
                {"t": 1.0, "type": "search", "question": "q", "scope": None, "tier": "keywords", "sure": sure}
            )
        await pilot.pause(0.1)
        lines = [str(w.render()) for w in app.query_one("#decisions").query(".decision")]
        assert "no walk" in lines[-2] and "code search always" in lines[-2]
        assert "no walk" in lines[-1] and "code search on" in lines[-1]


async def test_the_pickers_list_what_the_providers_serve_grouped_by_provider(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)) as pilot:
        app.command("/system2", "")
        await pilot.pause(0.2)
        listed = app.screen.query_one("#picker-list", OptionList)
        lines = [listed.get_option_at_index(n) for n in range(listed.option_count)]
        heads = [o.prompt.plain for o in lines if o.disabled]
        assert heads[0] == "fake" and {"openrouter", "anthropic"} <= set(heads)  # the model in use's provider first
        assert listed.get_option_at_index(listed.highlighted).id == "fake/s2"
        ids = [o.id for o in lines if not o.disabled]
        assert "openrouter/z-ai/glm-5" in ids and "anthropic/claude-sonnet-5-5" in ids  # listed, and known by price
        await pilot.press(*"glm", "enter")
        await pilot.pause(0.1)
        assert app.rt.s2.ref == "openrouter/z-ai/glm-5"
        app.command("/system1", "")
        await pilot.pause(0.2)
        listed = app.screen.query_one("#picker-list", OptionList)
        lines = [listed.get_option_at_index(n) for n in range(listed.option_count)]
        assert [o.prompt.plain for o in lines if o.disabled] == ["Nace console", "OpenRouter decisions API"]
        assert [o.id for o in lines if not o.disabled][-1] == "decisions:liquid/d1.2"


async def test_resume_alone_lists_the_sessions_and_goes_on_with_the_one_picked(tmp_path: Path, monkeypatch):
    from callosum import cli
    from callosum.llm.messages import UserMessage as Said

    monkeypatch.setenv("CALLOSUM_HOME", str(tmp_path / "home"))
    (tmp_path / "home" / "sessions").mkdir(parents=True)
    journal = tmp_path / "home" / "sessions" / "20261118-120000-abc123.jsonl"
    project = tmp_path / "project"
    project.mkdir()

    def made(cwd: Path, journal: Path | None, provider: FakeProvider) -> Runtime:
        return Runtime(
            System1(FakeS1(rule), timeout_s=2, attempts=1),
            System2(provider=provider, ref="fake/s2", model="s2"),
            cwd,
            Settings(scout_budget=0),
            journal=journal,
        )

    earlier = made(project, journal, FakeProvider(lambda m, c: say("The answer is 42.")))
    earlier.start()
    earlier.say("what is the answer?")
    await asyncio.wait_for(earlier.wait_idle(), 10)
    await earlier.close()

    later = FakeProvider(lambda m, c: say("Yes."))
    monkeypatch.setattr(cli, "build", lambda args, emit, journal=None: made(args.cwd, journal, later))
    args = argparse.Namespace(prompt=None, resume=True, cwd=tmp_path, model=None, system1=None)
    app = CallosumApp(args, made(tmp_path, None, later), lister=listed)
    async with app.run_test(size=(180, 50)) as pilot:
        await pilot.pause(0.3)
        assert app.screen.__class__.__name__ == "Picker"
        await pilot.press("enter")
        await pilot.pause(0.3)
        assert app.rt.cwd == project and app.rt.journal_path == journal
        conversation = app.query_one("#conversation")
        assert len(conversation.query(UserMessage)) == 1 and "Resumed" in str(
            conversation.query(".notice")[-1].render()
        )
        decisions, work = app.query_one("#decisions"), app.query_one("#work")
        assert decisions.query(EntryView) and decisions.query(".decision")  # System 1's view and its decisions
        assert work.query(CueView) and work.query(".finished")  # System 2's thread as it was
        assert app.rt.s1.usage.asks == earlier.s1.usage.asks and app.rt.s2.calls == earlier.s2.calls
        await pilot.click("#prompt")
        await pilot.press(*"sure?", "enter")
        await run(app, pilot)
        asked = [m.content for m in later.requests[0][0] if isinstance(m, Said)]
        assert any("what is the answer?" in a for a in asked) and any("sure?" in a for a in asked)


async def test_the_session_picker_lists_this_folders_sessions_and_tab_every_folders(tmp_path: Path):
    from callosum.tui.app import Picker

    here = [("this folder", "a.jsonl", "fix the parser", "Nov 18 12:00 · 1 request")]
    every = [*here, ("~/elsewhere", "b.jsonl", "add a flag", "Nov 18 11:00 · 2 requests")]
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)) as pilot:
        app.push_screen(Picker("Resume", here, "", noun="session", more=every))
        await pilot.pause(0.1)
        listed = app.screen.query_one("#picker-list", OptionList)
        assert [o.id for o in listed._options if not o.disabled] == ["a.jsonl"]
        await pilot.press("tab")
        assert [o.id for o in listed._options if not o.disabled] == ["a.jsonl", "b.jsonl"]
        await pilot.press("tab")
        assert [o.id for o in listed._options if not o.disabled] == ["a.jsonl"]


async def test_the_prompt_edits_as_a_text_box_and_ctrl_c_copies_or_clears(tmp_path: Path):
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)) as pilot:
        prompt = app.query_one("#prompt", Prompt)
        await pilot.press(*"hello world", "ctrl+j", *"two")
        assert prompt.text == "hello world\ntwo"
        await pilot.click("#prompt", offset=(6, 1))  # the border, then the text: a click puts the cursor where it lands
        assert prompt.cursor_location == (0, 4)
        await pilot.press("shift+left", "shift+left", "backspace")  # a selection goes at once
        assert prompt.text == "heo world\ntwo"
        await pilot.press("ctrl+z")
        assert prompt.text == "hello world\ntwo"
        await pilot.press("f7", "ctrl+c")
        assert app.clipboard == "hello world\ntwo" and prompt.text == "hello world\ntwo"
        await pilot.press("end", "ctrl+c")
        assert prompt.text == "" and app.is_running  # Ctrl+C clears; Ctrl+Q quits
        await pilot.press(*"/cl", "right")
        assert prompt.text == "/clear"  # a command is completed in ghost text
        await pilot.press("ctrl+c", *"say", "ctrl+j", *"hi", "enter")
        await run(app, pilot)
        assert prompt.text == "" and app.rt.thread[-2].content.startswith("say\nhi\n")


async def test_clear_starts_a_new_session_and_reload_keeps_the_picks(tmp_path: Path):
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)) as pilot:
        await pilot.press(*"say hi", "enter")
        await run(app, pilot)
        old = app.rt
        assert old.s2.calls == 1 and app.query_one("#conversation").query(UserMessage)
        app.command("/clear", "")
        await app.workers.wait_for_complete()
        await pilot.pause(0.1)
        assert app.rt is not old and app.rt.s2 is old.s2 and app.rt.s2.calls == 0 and not app.rt.s1.usage.asks
        assert not app.query_one("#conversation").query(UserMessage)
        assert app.query_one("#work").query(".empty") and app.query_one("#decisions").query(".empty")
        await pilot.press(*"again", "enter")
        await run(app, pilot)
        assert app.rt.s2.calls == 1
        app.command("/reload", "")
        await pilot.pause(0.1)
        assert app.reloading == {
            "session": None,
            "system2": "fake/s2",
            "effort": None,
            "system1": None,
            "threshold": 0.5,
            "walk": True,
            "search_sure": 0.9,
            "theme": "callosum-light",
        }
        assert not app.is_running


def test_the_mark_glances_blinks_and_lights_the_bridge():
    def look(*args) -> tuple:
        return tuple((line.plain, tuple(line.spans)) for line in mark(*args))

    assert len(mark()) == 6 and all(line.cell_length == MARK_COLUMNS for line in mark())
    assert len({look(pose) for pose in ("rest", "left", "right", "shut")}) == 4
    lit = [look("rest", step) for step in range(len(BRIDGE) + 1)]
    assert len(set(lit)) == len(BRIDGE) + 1 and lit[-1] == look()  # each column in turn, then a beat dark
