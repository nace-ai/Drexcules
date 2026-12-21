"""The terminal UI on a scripted session: what lands in which panel, and the model and thinking commands."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

import pytest
from textual import events
from textual.widgets import Markdown, OptionList

from conftest import FakeProvider, FakeS1, bash, say
from drexcules.decisions import Decision
from drexcules.runtime import Runtime, Settings
from drexcules.system1.client import System1
from drexcules.system2 import System2
from drexcules.tui.app import (
    AgentMessage,
    CueView,
    DecisionView,
    DrexculesApp,
    EntryView,
    ToolView,
    UserMessage,
    readout,
    spark,
)
from drexcules.tui.lion import STEPS, mark
from drexcules.tui.masthead import layout
from drexcules.tui.overview import Overview
from drexcules.tui.prompt import Prompt
from drexcules.tui.wordmark import HEIGHT, LARGE, SMALL, wordmark


def rule(name: str, state: str) -> dict[str, float]:
    if name == "move":
        return {"done": 0.9} if "has just written to the user" in state else {"edit": 0.9}
    return {"routine": 1.0, "yes": 0.0}


def app_on(tmp_path: Path, script, *, inspect: bool = False) -> DrexculesApp:
    """The app on a scripted session it starts itself, as `drexcules` does (the runtime's tasks in the app's context)."""
    runtime = Runtime(
        System1(FakeS1(rule), timeout_s=2, attempts=1),
        System2(provider=FakeProvider(script), ref="fake/s2", model="s2"),
        tmp_path,
        Settings(scout_budget=0, inspect=inspect),
    )
    return DrexculesApp(argparse.Namespace(prompt=None), runtime, lister=listed)


async def listed() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """What the providers list, for the pickers: two of OpenRouter's, the console's and one of the decisions API's."""
    system2 = [("openrouter/qwen/qwen3.8-27b", "Qwen3.8 27B"), ("openrouter/z-ai/glm-5", "")]
    system1 = [("drex-latest", "= drex-max-v1.1"), ("drex-max-finance", ""), ("decisions:liquid/d1.2", "LiquidAI")]
    return system2, system1


async def run(app: DrexculesApp, pilot, seconds: float = 10) -> None:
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


async def test_recent_turns_navigate_without_disturbing_draft_or_clock(tmp_path: Path):
    app = app_on(tmp_path, lambda *_: say("All set."))
    async with app.run_test(size=(155, 46)) as pilot:
        app.rt.timeline.start -= 180
        for i in range(9):
            app.runtime_event({"type": "user", "text": f"Request {i}", "t": i * 12})
            app.runtime_event({"type": "agent", "kind": "answer", "text": "A long answer. " * 52})
            app.runtime_event({"type": "finished", "elapsed": 2, "steps": 1, "stopped": False, "s2_cost_usd": 0})
        await pilot.pause(0.3)
        await pilot.press(*"still typing")
        feed, loop = app.query_one("#conversation"), app.query_one(Overview)
        assert "03:" in app.query_one("#top").render().plain
        assert 1 < len(loop.targets) <= 6 and feed.scroll_y > 0
        y, index = next(iter(loop.targets.items()))
        await pilot.click(Overview, offset=(3, y))
        await pilot.pause()
        prompt = app.query_one(Prompt)
        assert prompt.text == "still typing" and prompt.has_focus
        assert list(app.query(UserMessage))[index].region.y in range(feed.region.y, feed.region.y + 3)
        assert app.rt.s2.calls == 0
        await pilot.press("enter")
        await run(app, pilot)
        assert feed.scroll_y == feed.max_scroll_y and app.rt.s2.calls == 1
        await pilot.resize_terminal(54, 17)
        await pilot.pause()
        assert app.query_one("#top").region.height == 1
        assert "S1" in app.query_one("#top").render().plain and "S2" in app.query_one("#top").render().plain


@pytest.mark.parametrize("end", ["accepted", "tool", "cancelled"])
async def test_visible_answer_stream_is_provisional_until_the_controller_accepts_it(tmp_path: Path, end: str):
    app = app_on(tmp_path, lambda *_: say("ok"))
    async with app.run_test(size=(112, 34)) as pilot:
        app.runtime_event({"type": "user", "text": "How does the plugin work?"})
        app.runtime_event({"type": "s2_start", "id": "a", "kind": "answer"})
        app.runtime_event({"type": "s2_reasoning", "id": "a", "text": "trace only"})
        await pilot.pause(0.2)
        assert not app.query(AgentMessage)
        partial = "The plugin reads "
        app.runtime_event({"type": "s2_text", "id": "a", "text": partial})
        await pilot.pause(0.2)
        preview = app.query_one(AgentMessage)
        assert preview.body == partial
        final = partial + "the selected folder."
        if end == "cancelled":
            app.runtime_event({"type": "s2_cancelled", "id": "a"})
        else:
            app.runtime_event({"type": "s2_done", "kind": "answer", "id": "a", "text": final, "error": None})
            if end == "accepted":
                app.runtime_event({"type": "agent", "kind": "answer", "id": "a", "text": final, "t": 7})
        await pilot.pause(0.2)
        assert [m.body for m in app.query(AgentMessage)] == ([final] if end == "accepted" else [])
        if end == "accepted":
            assert app.query_one(AgentMessage) is preview and preview.at == 7
        assert not app.messages


async def test_long_commands_expand_and_tool_only_actions_leave_no_empty_answer(tmp_path: Path):
    from drexcules.tui.progress import Operation

    app = app_on(tmp_path, lambda *_: say("ok"))
    async with app.run_test(size=(125, 38)) as pilot:
        app.runtime_event({"type": "user", "text": "Run the checks"})
        app.runtime_event({"type": "s2_start", "id": "a", "kind": "answer"})
        app.runtime_event({"type": "s2_done", "id": "a", "text": "", "error": None})
        app.runtime_event({"type": "agent", "kind": "answer", "text": "  "})
        command = "python -m unittest " + "test_one " * 30 + "test_last"
        app.runtime_event({"type": "tool_start", "number": 1, "name": "bash", "id": "b", "summary": command})
        app.runtime_event(
            {"type": "tool_done", "id": "b", "ok": True, "status": "done", "content": "all passed", "elapsed": 2.7}
        )
        await pilot.pause()
        row = app.query_one(Operation)
        assert not app.query(AgentMessage) and "test_last" not in row.render().plain
        assert "2.7s" in row.render().plain
        await pilot.click(Operation)
        assert "test_last" in row.render().plain and "all passed" in row.render().plain
        assert app.query_one(Prompt).has_focus


async def test_a_message_that_starts_with_a_path_is_sent_and_a_mistyped_command_is_not(tmp_path: Path):
    """`/tmp is nearly full, what could I delete?` was taken for a command: "No command /tmp"."""
    app = app_on(tmp_path, lambda m, c: say("Some."))
    async with app.run_test(size=(180, 50)) as pilot:
        for text in ("/exit", "/sytem2 openai/gpt-5", "/tmp is nearly full, what could I delete?"):
            await pilot.click("#prompt")
            await pilot.press(*text, "enter")
        await run(app, pilot)
        notices = [str(w.render()) for w in app.query_one("#conversation").query(".notice")]
        assert notices[-2:] == ["No command /exit: /help lists them.", "No command /sytem2: /help lists them."]
        assert [m.content for m in app.rt.thread if m.role == "user"][-1].startswith("/tmp is nearly full")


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


async def test_threshold_takes_a_share_or_a_percentage_and_nothing_out_of_range(tmp_path: Path):
    """The masthead says "sure at 50%": `/threshold 70` was 7000%, and `/threshold -1` -100%."""
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)):
        for typed, now in [("0.7", 0.7), ("90", 0.9), ("60%", 0.6), ("200", 0.6), ("-1", 0.6), ("x", 0.6), ("1", 1.0)]:
            app.command("/threshold", typed)
            assert app.rt.settings.threshold == pytest.approx(now), typed
        notices = [str(w.render()) for w in app.query_one("#conversation").query(".notice")]
        assert notices.count("usage: /threshold 0.7 (or 70%), from 0 to 1") == 3  # 200, -1 and x


async def test_s1_caps_lists_system1s_capabilities_and_switches_code_search(tmp_path: Path):
    """Exercise the real picker in both the base install and a checkout with the walk extra."""
    from importlib.util import find_spec

    installed = all(find_spec(package) is not None for package in ("networkx", "numpy", "scipy"))
    app = app_on(tmp_path, lambda m, c: say("ok"))
    runtime = app.rt
    async with app.run_test(size=(180, 50)) as pilot:
        assert runtime.settings.walk is False

        async def switched() -> str:
            app.command("/s1_caps", "")
            await pilot.pause(0.1)
            assert app.screen.__class__.__name__ == "Picker"
            listed = app.screen.query_one("#picker-list", OptionList)
            shown = str(listed.get_option_at_index(listed.highlighted).prompt)
            await pilot.press("enter")
            await pilot.pause(0.1)
            return shown

        assert "tree walk  off" in await switched()
        assert runtime.settings.walk is installed
        if not installed:
            assert "drexcules[walk]" in " ".join(str(n.render()) for n in app.query(".notice"))
        assert ("tree walk  on" if installed else "tree walk  off") in await switched()
        assert runtime.settings.walk is False
        app.command("/s1_caps", "tree walk on")
        assert runtime.settings.walk is installed
        app.command("/s1_caps", "code search off")
        assert runtime.settings.walk is False
        app.command("/s1_caps", "code search")  # no on or off: flipped if available
        assert runtime.settings.walk is installed
        app.command("/s1_caps", "telepathy on")
        await pilot.pause(0.1)
        assert "No capability called 'telepathy'" in "\n".join(str(w.render()) for w in app.query(".notice"))
        assert runtime.settings.walk is installed
        assert runtime.settings.search


async def test_web_capability_switches_independently_and_explains_a_missing_key(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)) as pilot:
        app.command("/s1_caps", "web search off")
        assert not app.rt.settings.web_search and not app.rt.settings.walk
        app.command("/s1_caps", "web search on")
        assert app.rt.settings.web_search and not app.rt.web.available
        await pilot.pause(0.1)
        assert "TAVILY_API_KEY" in "\n".join(str(w.render()) for w in app.query(".notice"))
        monkeypatch.setenv("TAVILY_API_KEY", "test")
        assert app.rt.web.offered
        app.command("/s1_caps", "code search off")
        assert app.rt.settings.web_search and not app.rt.settings.walk


async def test_up_in_an_empty_prompt_brings_back_the_messages_sent(tmp_path: Path):
    """A message lost to a typo had to be typed again: Up and Down go through the ones sent, as in a shell."""
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)) as pilot:
        prompt = app.query_one("#prompt", Prompt)
        await pilot.click("#prompt")
        for text in ("/sytem2", "/help", "two\nlines"):
            prompt.text = text
            await pilot.press("enter")
        await run(app, pilot)
        shown = []
        for key in ("up", "up", "up", "up", "down", "down", "down"):
            await pilot.press(key)
            shown.append(prompt.text)
        # Up again is on the second line first; a command brought back goes on back, not through the commands' list
        assert shown == ["two\nlines", "two\nlines", "/help", "/sytem2", "/help", "two\nlines", ""]
        await pilot.press("up", "up", "up")
        prompt.text = "/sytem2 edited"  # once edited it is a draft, as one typed is
        await pilot.press("up")
        assert prompt.text == "/sytem2 edited"
        prompt.text = "a draft"
        await pilot.press("up")
        assert prompt.text == "a draft"


async def test_a_search_the_keywords_answered_says_why_no_walk_followed(tmp_path: Path):
    """A search that stopped at the keyword search says why in System 1's stream."""
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)) as pilot:
        for sure in (True, False):
            app.runtime_event(
                {"t": 1.0, "type": "search", "question": "q", "scope": None, "tier": "keywords", "sure": sure}
            )
        await pilot.pause(0.1)
        lines = [str(w.render()) for w in app.query_one("#decisions").query(".decision")]
        assert "no walk" in lines[-2] and "was sure" in lines[-2]
        assert "no walk" in lines[-1] and "keyword and exact search available" in lines[-1]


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
    from drexcules import cli
    from drexcules.llm.messages import UserMessage as Said

    monkeypatch.setenv("DREXCULES_HOME", str(tmp_path / "home"))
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
    app = DrexculesApp(args, made(tmp_path, None, later), lister=listed)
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
        await pilot.press("up")
        assert app.query_one(Prompt).text == "what is the answer?"
        await pilot.press("down")
        await pilot.press(*"sure?", "enter")
        await run(app, pilot)
        asked = [m.content for m in later.requests[0][0] if isinstance(m, Said)]
        assert any("what is the answer?" in a for a in asked) and any("sure?" in a for a in asked)


async def test_the_session_picker_lists_this_folders_sessions_and_tab_every_folders(tmp_path: Path):
    from drexcules.tui.app import Picker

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


@pytest.mark.parametrize(
    ("label", "mark"),
    [
        ("#1 bash (ok) after 0s, 9 chars", "✓"),
        ("#1 bash (error) after 0s, 9 chars", "✗"),
        ("held bash (refused)", "✗"),
        ("System 1 opened what the request names, for the agent", "✓"),  # no status: it did not fail
    ],
)
def test_system1s_view_marks_only_a_result_that_failed(label: str, mark: str):
    assert EntryView({"kind": "result", "text": "x = 1", "label": label, "t": 0.0}).render().plain.split()[1] == mark


async def test_the_prompt_edits_as_a_text_box_and_ctrl_c_copies_or_clears(tmp_path: Path):
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)) as pilot:
        prompt = app.query_one("#prompt", Prompt)
        await pilot.press(*"hello world", "ctrl+j", *"two")
        assert prompt.text == "hello world\ntwo"
        await pilot.click("#prompt", offset=(4, 0))  # a click puts the cursor where it lands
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


async def test_enter_pressed_twice_sends_the_message_once(tmp_path: Path):
    """Two Enters the prompt reads before the app reads the first message: the message went out twice."""
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)) as pilot:
        prompt = app.query_one("#prompt", Prompt)
        await pilot.press(*"say hi")
        await prompt._on_key(events.Key("enter", None))
        await prompt._on_key(events.Key("enter", None))
        await run(app, pilot)
        assert len(app.query_one("#conversation").query(UserMessage)) == 1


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
        await pilot.press("up")
        assert not app.query_one(Prompt).text and not app.query_one(Overview).history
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
            "walk": False,
            "web_search": False,
            "theme": "drexcules-dark",
        }
        assert not app.is_running


async def test_a_command_being_typed_lists_the_ones_it_could_be_and_tab_or_enter_takes_the_one_picked(tmp_path: Path):
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)) as pilot:
        prompt, menu = app.query_one("#prompt", Prompt), app.query_one("#command-menu")
        assert not menu.display
        await pilot.press(*"/th")
        await pilot.pause(0.1)
        assert menu.display and prompt.matches == ("/thinking", "/threshold")
        listed = str(menu.render()).split("\n")
        assert listed[0].startswith("› /thinking") and listed[1].startswith("  /threshold")  # the first is picked
        await pilot.press("down")
        await pilot.pause(0.1)
        assert str(menu.render()).split("\n")[1].startswith("› /threshold") and prompt.suggestion == "reshold"
        await pilot.press("enter")  # `/th` is no command: Enter takes the one picked, and sends nothing yet
        assert prompt.text == "/threshold" and app.rt.settings.threshold == 0.5
        await pilot.press(*" 0.7")
        await pilot.pause(0.1)
        assert menu.display and prompt.matches == ("/threshold",)  # its line stays while its argument is typed
        await pilot.press("enter")
        await pilot.pause(0.1)
        assert prompt.text == "" and app.rt.settings.threshold == 0.7 and not menu.display
        await pilot.press(*"/da", "tab")
        assert prompt.text == "/dark"
        await pilot.press("ctrl+c", *"/usr/bin/x fails")  # a path is a message, not a command
        await pilot.pause(0.1)
        assert not menu.display and not prompt.matches


async def test_the_frames_say_whose_turn_it_is(tmp_path: Path):
    """While System 2 writes, its panel is lit and the prompt's frame says what it writes; while a command of its
    runs, the prompt's frame says so; in between, the loop is System 1's; and idle, nothing is lit."""
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(180, 50)) as pilot:
        box, system1, system2 = (app.query_one(f"#{name}") for name in ("prompt-box", "system1", "system2"))

        async def title() -> str:
            await pilot.pause(0.3)
            return str(box.border_title)

        assert await title() == "" and not system1.has_class("-live") and not system2.has_class("-live")
        app.rt.phase = "working"
        assert "System 1 has the loop" in await title() and system1.has_class("-live")
        app.runtime_event({"t": 1.0, "type": "s2_start", "id": "g", "kind": "edit", "cue": "fix it"})
        assert "System 2 is writing a change" in await title()
        assert system2.has_class("-live") and box.has_class("-s2") and "writing" in str(system2.border_subtitle)
        app.runtime_event({"t": 2.0, "type": "s2_done", "id": "g", "kind": "edit", "text": "", "error": None})
        call = {"t": 2.1, "type": "tool_start", "id": "c", "number": 1, "name": "bash", "summary": "pytest -q"}
        app.runtime_event(call)
        assert "running $ pytest -q" in await title() and box.has_class("-tool") and not system2.has_class("-live")
        done = {"t": 3.0, "type": "tool_done", "id": "c", "status": "done", "ok": True, "elapsed": 0.9, "content": ""}
        app.runtime_event(done)
        app.rt.phase = "idle"
        assert await title() == "" and not system1.has_class("-live") and not box.has_class("-tool")


@pytest.mark.parametrize("path", [None, "work → edit"])
async def test_a_decision_puts_its_runners_up_beside_it_where_there_is_room_and_under_it_where_not(
    tmp_path: Path, path
):
    e = {
        "t": 7.0,
        "type": "decision",
        "name": "move",
        "action": "edit",
        "probabilities": {"edit": 0.88, "run": 0.08, "answer": 0.03},
        "fallback": False,
        "latency_ms": 398,
        "error": None,
        "extra": {"path": path} if path else {},
    }
    for columns, rows in ((220, 1), (110, 2)):
        app = app_on(tmp_path, lambda m, c: say("ok"))
        async with app.run_test(size=(columns, 40)) as pilot:
            app.runtime_event({"type": "user", "text": "edit the file", "t": 0.0})
            app.select_trace("system1")
            app.runtime_event(e)
            await pilot.pause(0.2)
            view = app.query_one(DecisionView)
            drawn = view.render().plain.split("\n")
            assert len(drawn) == rows == view.size.height
            assert drawn[0].startswith(f"00:07 ◆ move → {path or 'edit'}") and drawn[0].endswith("398ms")
            assert "run 0.08 · answer 0.03" in drawn[-1]
            assert all(len(line) <= view.size.width for line in drawn)


@pytest.mark.parametrize("columns", [110, 220])
async def test_trace_shows_why_the_controller_kept_working(tmp_path: Path, columns):
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(columns, 40)) as pilot:
        app.runtime_event({"type": "user", "text": "edit the file", "t": 0.0})
        for i, d in enumerate(
            [
                Decision("move", "before edit", "edit", probabilities={"edit": 0.95}),
                Decision("move", "after edit", "done", probabilities={"done": 0.7, "run": 0.3}),
                Decision("sure", "after edit", "run", probabilities={"done": 0.7, "bar": 0.9}),
            ]
        ):
            app.runtime_event(d.event() | {"t": float(i)})
        await pilot.pause(0.2)
        overview = app.query_one(Overview).render().plain
        assert "Edit" in overview and "Command" in overview and "Finish" not in overview
        assert "done 0.70 < 0.90" in overview
        app.select_trace("system1")
        await pilot.pause(0.2)
        _, proposal, chosen = app.query(DecisionView)
        assert "move → done" in proposal.render().plain
        lines = chosen.render().plain.splitlines()
        assert "sure → run" in lines[0] and "done 0.70 < 0.90" in lines[-1]
        assert all(len(line) <= chosen.size.width for line in lines)


def test_loop_shows_a_redirect_without_replacing_an_earlier_step():
    loop = Overview()
    loop.add(Decision("move", "first", "check").event())
    loop.add(Decision("unmade", "second", "edit").event())
    loop.add(Decision("move", "third", "done").event())
    loop.add(Decision("promise", "third", "run").event())
    loop.add(Decision("unfinished", "fourth", "done").event())
    loop.add(Decision("unfinished", "fifth", "answer").event())
    loop.add(Decision("gate", "sixth", "edit").event())
    assert [(item.action, item.reason) for item in loop.moves] == [
        ("check", ""),
        ("edit", "change missing"),
        ("run", "more promised"),
        ("answer", "answer incomplete"),
        ("edit", "syntax check failed"),
    ]


def test_trace_labels_review_scores_and_keeps_near_cutoffs_distinct():
    for name, action, scores, label in [
        ("sure", "check", {"bar": 0.9, "done": 0.8999}, "done 0.8999 < 0.9"),
        ("sure", "run", {"ask": 0.0, "bar": 0.5}, "ask 0.00 < 0.50"),
        ("review", "read", {"resolves": 0.02, "not": 0.98}, "resolves 0.02"),
    ]:
        event = Decision(name, "after edit", action, probabilities=scores).event()
        assert label in DecisionView(event | {"t": 2.0}).render().plain


async def test_the_masthead_draws_only_what_changed(tmp_path: Path, monkeypatch):
    """The opening sweep settles. A busy loop changes only the artwork."""
    app = app_on(tmp_path, lambda m, c: say("ok"))
    monkeypatch.delenv("NO_COLOR", raising=False)
    app.animation_level = "full"
    async with app.run_test(size=(180, 50)) as pilot:
        app.rt.timeline.start -= 10
        await pilot.pause(0.3)
        drawn: list[str] = []
        for part in ("mast-mark", "mast-banner", "choose-1", "choose-2"):
            widget = app.query_one(f"#{part}")
            widget.update = lambda content, part=part, update=widget.update: (drawn.append(part), update(content))[1]
        await pilot.pause(0.5)
        assert not drawn
        app.rt.phase = "working"
        await pilot.pause(0.5)
        assert drawn.count("mast-mark") >= 2
        assert not {"choose-1", "choose-2"}.intersection(drawn)
        app.animation_level = "none"
        await pilot.pause(0.2)
        drawn.clear()
        await pilot.pause(0.3)
        assert not drawn


def test_system1s_readout_has_its_figures_then_its_moves_as_wide_as_it_is():
    moves = {"run": 26, "edit": 14, "answer": 14, "free": 6, "search": 4, "fold": 1}
    lines = readout(100, 0.6, 1, moves, 30).plain.split("\n")
    assert lines[0] == "100 asks · 0.6s each · 1 failed"
    # most decided first, a move never split from its count, no line past 30
    assert lines[1:] == ["run 26   edit 14   answer 14", "free 6   search 4   fold 1"]
    assert len(readout(100, 0.6, 1, moves, 90).plain.split("\n")) == 2  # all on one line at 90
    assert readout(0, None, 0, {}, 40).plain == "0 asks"  # before the first ask: no time, no moves
    # its latest decisions' latency as bars at the end of the first line, where there is room for them
    assert spark([300, 400, 350, 400, 300]) == "▁█▅█▁" and spark([400, 400]) == "▁▁"
    timed = readout(100, 0.6, 1, moves, 60, (300, 400, 350)).plain.split("\n")
    assert timed[0].startswith("100 asks · 0.6s each · 1 failed ") and timed[0].endswith(" ▁█▅ 350ms")
    assert len(timed[0]) == 60 and timed[1:] == readout(100, 0.6, 1, moves, 60).plain.split("\n")[1:]
    assert readout(100, 0.6, 1, moves, 30, (300, 400, 350)).plain.split("\n") == lines  # no room: no bars


def look(rows) -> tuple:
    return tuple((line.plain, tuple(line.spans)) for line in rows)


@pytest.mark.parametrize("width, height", [(14, 6), (26, 10), (48, 19)])
def test_the_mane_and_face_light_independently(width, height):
    idle = mark(width, height, True)
    assert len(idle) == height and all(line.cell_length == width for line in idle)
    assert look(idle) != look(mark(width, height, False))

    assert all(ch == " " or 0x2800 < ord(ch) <= 0x28FF for row in idle for ch in row.plain)
    assert any(ch.strip() for ch in idle[0].plain)
    for side in ("1", "2", "12"):
        active = mark(width, height, True, STEPS // 2, side)
        assert [row.plain for row in active] == [row.plain for row in idle]
    assert len({look(mark(width, height, True, STEPS // 2, side)) for side in ("", "1", "2", "12")}) == 4
    assert mark(width, height, True, STEPS, "12") == mark(width, height, True, 0, "12")


@pytest.mark.parametrize("width, height", [(LARGE, HEIGHT), (SMALL, 3)])
def test_the_wordmark_fits_and_the_glint_never_moves_a_letter(width, height):
    name = wordmark(width)
    assert len(name) == height and all(line.cell_length == width for line in name)
    assert look(name) != look(wordmark(width, dark=False))
    assert look(name) != look(wordmark(width, glint=4))
    assert [line.plain for line in name] == [line.plain for line in wordmark(width, glint=4)]
    assert look(name) == look(wordmark(width, glint=STEPS))
    mono = wordmark(width, monochrome=True)
    assert "█" in mono[0].plain and all(line.cell_length == width for line in mono)
    assert wordmark(17)[0].plain == "D R E X C U L E S"
    assert wordmark(11)[0].plain == "DREXCULES"


@pytest.mark.parametrize("columns", [46, 60, 74, 100])
def test_the_offline_intro_fits_and_does_not_clear_the_terminal(columns, monkeypatch):
    from io import StringIO

    from rich.console import Console

    from drexcules.tui.intro import introduction

    monkeypatch.setenv("TERM", "xterm-256color")
    output = StringIO()
    console = Console(file=output, width=columns, height=24, force_terminal=True, color_system=None)
    introduction(console)
    text = output.getvalue()
    assert "Runs the loop" in text and "Writes on demand" in text
    assert "\x1b" not in text and max(map(len, text.splitlines())) <= columns


def test_start_screen_stays_inside_the_prompt_margins_across_layout_boundaries():
    for width in range(28, 160):
        for height in range(3, 44):
            design = layout(width, height)
            assert design.icon % 2 == 0
            assert design.title <= width - 4
            assert design.body + design.icon + design.gap + 6 * design.boxed <= width - 4
            frame = 4 * design.boxed + {LARGE: HEIGHT + 1, SMALL: 5}.get(design.title, 0)
            assert frame + max(design.main_height, design.rows) <= height


async def test_esc_says_in_the_conversation_that_the_work_stopped(tmp_path: Path):
    app = app_on(tmp_path, lambda m, c: bash("sleep 30"))
    async with app.run_test(size=(180, 50)) as pilot:
        await pilot.press(*"wait", "enter")
        await pilot.pause(0.5)
        await pilot.press("escape")
        await run(app, pilot)
        notices = [str(w.render()) for w in app.query_one("#conversation").query(".notice")]
        assert notices[-1].startswith("Stopped.")


async def test_quitting_says_what_it_stopped_in_the_background(tmp_path: Path):
    """ "Start a server and leave it running": quitting stopped it without a word (22 Nov 2026)."""

    def script(messages, choice):
        if "still running, in the background" in str(messages[-2:]):
            return say("The server is up.")
        return bash("sleep 30", "Starting the server.")

    def rule(name, state):
        if name == "watch":
            return {"background": 0.9}
        if name == "move":
            return {"done": 0.9} if "The server is up" in state else {"run": 0.9}
        return {"routine": 1.0, "yes": 0.0}

    runtime = Runtime(
        System1(FakeS1(rule), timeout_s=2, attempts=1),
        System2(provider=FakeProvider(script), ref="fake/s2", model="s2"),
        tmp_path,
        Settings(scout_budget=0, first_watch_s=0.3),
    )
    app = DrexculesApp(argparse.Namespace(prompt=None), runtime, lister=listed)
    async with app.run_test(size=(180, 50)) as pilot:
        app.rt.say("start the server and leave it running")
        await run(app, pilot)
    assert app.left == ["#1 sleep 30"]


async def test_demo_cannot_switch_to_live_providers_or_open_a_journal():
    from drexcules import demo

    async def forbidden():
        pytest.fail("the offline demo must not list models")

    with demo.project() as folder:
        runtime = demo.build(folder, None, interactive=False)
        app = DrexculesApp(argparse.Namespace(prompt=demo.TASK, demo=True), runtime, lister=forbidden)
        async with app.run_test(size=(90, 28)) as pilot:
            await asyncio.wait_for(runtime.wait_idle(), 5)
            app.command("/system2", "openai/test")
            app.command("/system1", "drex-latest")
            app.command("/reload", "")
            app.command("/s1_caps", "web search")
            await pilot.pause()
            assert app.listing is None and app.reloading is None
            assert runtime.journal_path is None and not runtime.settings.web_search
            assert runtime.s2.calls == 1 and runtime.s2.ref == "demo/scripted"
            assert "subtotal >= FREE_SHIPPING" in (folder / "shipping.py").read_text()
            assert (folder / "test_checkout.py").read_text() == demo.FILES["test_checkout.py"]
            app.command("/clear", "")
            assert app.replay_demo
    assert not folder.exists()


@pytest.mark.parametrize("columns, rows", [(44, 14), (80, 24), (124, 38)])
async def test_welcome_and_starters_fill_the_draft_without_acting(tmp_path: Path, columns: int, rows: int):
    from drexcules.tui.overview import STARTERS

    app = app_on(tmp_path, lambda m, c: pytest.fail("a starter should not run"))
    async with app.run_test(size=(columns, rows)) as pilot:
        await pilot.pause(0.2)
        assert app.landing and not app.query_one("#side").display
        prompt = app.query_one("#prompt", Prompt)
        assert prompt.region.bottom < rows
        await pilot.click("#starter-0")
        await pilot.pause()
        assert prompt.text == STARTERS["Explore"] and prompt.has_focus
        assert await pilot.click("#starter-2")
        assert prompt.text == STARTERS["Explore"]
        assert app.rt.s1.usage.asks == app.rt.s2.calls == 0


async def test_welcome_pickers_and_keycaps_preserve_an_existing_draft(tmp_path: Path):
    from drexcules.tui.overview import STARTERS

    app = app_on(tmp_path, lambda *_: pytest.fail("picking and drafting should be free"))
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause(0.2)
        prompt = app.query_one("#prompt", Prompt)
        for i, text in enumerate(STARTERS.values(), 4):
            await pilot.press(f"f{i}")
            assert prompt.text == text and prompt.has_focus
            await pilot.press("ctrl+c")
        await pilot.press(*"keep", "f6")
        assert prompt.selected_text == "keep"
        for system in (1, 2):
            await pilot.click(f"#choose-{system}")
            await pilot.pause(0.2)
            items = app.screen.query_one("#picker-list", OptionList)
            assert items.option_count > 1
            await pilot.press("escape")
            assert app.landing and prompt.text == "keep" and prompt.has_focus
        app.command("/system2", "ollama/qwen3:30b")
        await pilot.pause()
        assert app.landing and "qwen3:30b" in str(app.query_one("#choose-2").render())
        assert app.rt.s1.usage.asks == app.rt.s2.calls == 0


async def test_the_welcome_fits_after_resizing_and_opening_a_menu(tmp_path: Path):
    app = app_on(tmp_path, lambda *_: say("done"))
    async with app.run_test(size=(128, 38)) as pilot:
        for width, height in [(128, 38), (80, 24), (44, 14), (72, 20), (90, 28)]:
            await pilot.resize_terminal(width, height)
            await pilot.pause(0.25)
            box = app.query_one("#landing").region
            assert box.contains_region(app.query_one("#status").region)
            assert app.query_one("#starter-2").region.bottom <= app.query_one("#prompt-box").region.y
            assert app.query_one("#mast-banner").display == (width >= 54)
        # A shorter terminal keeps room above the large type by dropping the subtitle.
        for height in (25, 26, 25):
            await pilot.resize_terminal(80, height)
            await pilot.pause(0.2)
            banner = app.query_one("#mast-banner")
            assert banner.region.y > app.query_one("#landing").region.y
            assert ("Drex owns the loop" in str(banner.render())) == (height >= 26)
        await pilot.press("slash")
        await pilot.pause(0.2)
        assert not app.query_one("#starters").display
        await pilot.press("escape")
        await pilot.pause(0.2)
        assert app.query_one("#starters").display
        await pilot.press(*"hi", "enter")
        await run(app, pilot)
        await pilot.press("f6")
        assert not app.query_one("#prompt", Prompt).text
        await app.clear_session()
        await pilot.pause(0.2)
        assert app.landing and app.query_one("#mast-banner").display


async def test_trace_follows_the_window(tmp_path: Path):
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(130, 40)) as pilot:
        await pilot.press(*"say hi", "enter")
        await run(app, pilot)
        side, left = app.query_one("#side"), app.query_one("#left")
        assert app.trace_view == "overview" and side.display and left.display
        await pilot.resize_terminal(80, 24)
        await pilot.pause(0.2)
        assert not side.display and left.display
        await pilot.press("f2")
        assert side.display and not left.display and app.trace_view == "overview"
        await pilot.press("f2")
        assert app.trace_view == "system1" and app.query_one("#decisions").size.width >= 70
        await pilot.click("#tab-system2")
        assert app.trace_view == "system2" and app.query_one("#work").display
        await pilot.press("ctrl+b")
        assert not side.display and left.display
        await pilot.press("ctrl+b")
        assert app.trace_view == "system2" and not left.display
        await pilot.resize_terminal(140, 38)
        await pilot.pause(0.2)
        assert app.trace_view == "system2" and side.display and left.display
        await pilot.press("f2")
        assert not side.display
        app.command("/trace", "s1")
        assert app.trace_view == "system1" and left.display
        await pilot.press("escape")
        assert not side.display
        assert app.query_one("#prompt", Prompt).has_focus


async def test_a_small_command_list_keeps_the_last_selection_in_view(tmp_path: Path):
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(56, 14)) as pilot:
        await pilot.press("/", "up")
        menu = app.query_one("#command-menu")
        assert "› /quit" in menu.render().plain
        assert len(menu.render().plain.splitlines()) <= 4
        assert menu.region.bottom <= app.query_one("#prompt-box").region.y
        await pilot.press("tab")
        assert app.query_one("#prompt", Prompt).text == "/quit"


async def test_live_demo_shows_the_change_and_both_check_outcomes(tmp_path: Path):
    from drexcules import demo
    from drexcules.tui.progress import Operation, Reading, ReceiptView

    with demo.project() as folder:
        runtime = demo.build(folder, None, interactive=False)
        app = DrexculesApp(argparse.Namespace(prompt=demo.TASK, demo=True), runtime)
        async with app.run_test(size=(126, 38)) as pilot:
            await run(app, pilot)
            assert runtime.display_error is None
            reads = list(app.query(Reading))
            assert len(reads) == 2
            assert list(reads[0].paths) == ["checkout.py", "shipping.py"]
            assert list(reads[1].paths) == ["test_checkout.py"]
            failed, edit, passed = [op.render().plain for op in app.query(Operation)]
            assert "◆" in failed and "✗ Failed" in failed and "AssertionError" in failed
            assert "◇" in edit and "shipping.py" in edit and ">= FREE_SHIPPING" in edit and "+1" in edit
            assert "◆" in passed and "✓ Passed" in passed and "Ran 3 tests" in passed
            receipt = app.query_one(ReceiptView)
            assert "1 check passed" in receipt.render().plain
            await pilot.click(ReceiptView)
            assert "Checks after the last change" in receipt.render().plain
            overview = app.query_one(Overview).render().plain
            assert "Ask System 2" in overview and "1 edit" in overview
            assert "Generation requests" in overview
            assert "100%" not in overview  # scripted moves are not confidence estimates


def test_receipts_never_collapse_a_failed_check_or_drop_a_note():
    from drexcules.tui.progress import ReceiptView

    failed = "Changed file.\n\nChecks after the last change\n- ✗ 1 failed"
    assert "1 failed" in ReceiptView(failed).render().plain
    note = "Changed file.\n\nChecks after the last change\n- ✓ passed\n\nReview the result."
    assert "Review the result." in ReceiptView(note).render().plain


def test_diff_preview_tracks_line_numbers_and_respects_terminal_width():
    from drexcules.tui.progress import patch_lines

    rows = patch_lines(
        "@@ -8,3 +8,2 @@\n-old\n-wrong\n+new\n still here\n@@ -77 +76 @@\n-old\n+long line🎨" + "x" * 40, 28
    )
    assert [line.plain.split()[:2] for line in rows] == [
        ["8", "-"],
        ["9", "-"],
        ["8", "+"],
        ["9", "still"],
        ["⋮"],
        ["77", "-"],
        ["76", "+"],
    ]
    assert all(line.cell_length <= 28 for line in rows)


async def test_older_trace_pages_are_available_from_the_keyboard(tmp_path: Path, monkeypatch):
    from drexcules.tui.app import TraceFeed

    monkeypatch.setattr(TraceFeed, "PAGE", 12)
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(130, 28)) as pilot:
        app.runtime_event({"type": "user", "text": "task"})
        for i in range(60):
            app.runtime_event({"type": "s1_entry", "kind": "user", "label": "", "text": f"turn {i}", "t": i})
        app.select_trace("system1")
        await pilot.pause(0.2)
        feed = app.query_one("#decisions", TraceFeed)
        assert feed.hidden == 3
        assert len(feed.query(EntryView)) == 60 and not feed.pages[0].display
        assert feed.scroll_y > 0
        await pilot.press("ctrl+pageup", "ctrl+pageup", "ctrl+pageup")
        await pilot.pause(0.1)
        assert feed.hidden < 3
        assert feed.pages[feed.hidden].display
        assert app.query_one("#prompt", Prompt).has_focus
        app.command("/clear", "")
        await app.workers.wait_for_complete()
        assert not feed.pages and not feed.hidden


async def test_scroll_a_long_conversation_without_defocusing_or_losing_the_prompt(tmp_path: Path):
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(85, 26)) as pilot:
        for i in range(40):
            app.runtime_event({"type": "user", "text": f"message {i}"})
        await pilot.press(*"draft")
        feed = app.query_one("#conversation")
        await pilot.pause(0.2)
        end = feed.scroll_y
        await pilot.press("alt+up")
        await pilot.pause(0.1)
        assert 0 < feed.scroll_y < end
        away = feed.scroll_y
        app.runtime_event({"type": "user", "text": "new"})
        await pilot.pause(0.2)
        assert feed.scroll_y == away
        await pilot.press("alt+down", "alt+down")
        await pilot.pause(0.1)
        assert feed.scroll_y == feed.max_scroll_y > end
        assert app.query_one("#prompt", Prompt).text == "draft"


async def test_inspect_keeps_ui_and_actions_consistent(tmp_path: Path):
    from textual.widgets import Static

    app = app_on(tmp_path, lambda *_: say("I can inspect the files."), inspect=True)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        assert "Inspect" in str(app.query_one("#top", Static).content)
        assert "review" in app.query_one("#prompt", Prompt).placeholder
        assert not app.query_one("#starter-2").display
        await pilot.press("f6")
        assert not app.query_one("#prompt", Prompt).text
        assert "Finds local evidence" in str(app.query_one("#choose-1", Static).content)
        app.command("/s1_caps", "code search on")
        app.command("/s1_caps", "web search on")
        assert not app.rt.settings.web_search and not app.rt.settings.walk
        await app.clear_session()
        await pilot.pause()
        assert app.rt.settings.inspect and not app.rt.settings.web_search
        assert not app.query_one("#starter-2").display


async def test_missing_tree_walk_extra_preserves_bounded_search(tmp_path: Path, monkeypatch):
    from drexcules.abilities import search

    app = app_on(tmp_path, lambda m, c: say("ok"))
    monkeypatch.setattr(search, "walk_issue", lambda: "Install drexcules[walk]")
    async with app.run_test(size=(86, 26)) as pilot:
        app.command("/s1_caps", "tree walk on")
        await pilot.pause()
        assert app.rt.settings.search and not app.rt.settings.walk
        assert "drexcules[walk]" in " ".join(str(n.render()) for n in app.query(".notice"))


async def test_edit_review_preserves_draft_and_keeps_a_stable_snapshot(tmp_path: Path):
    from textual.containers import VerticalScroll
    from textual.widgets import Static

    from drexcules.tui.progress import EditReview, Operation

    app = app_on(tmp_path, lambda m, c: pytest.fail("Opening a preview cannot call the generator"))
    async with app.run_test(size=(60, 18)) as pilot:
        prompt = app.query_one(Prompt)
        await pilot.press("f3")
        assert not isinstance(app.screen, EditReview)
        prompt.take_paste("Please wait for my review")

        def edit(i, path, preview="", ok=True):
            app.runtime_event(
                dict(type="tool_start", name="edit", id=str(i), number=i, summary=path, own=False, held=False)
            )
            app.runtime_event(
                dict(
                    type="tool_done",
                    id=str(i),
                    ok=ok,
                    status="done" if ok else "error",
                    content="",
                    elapsed=0.01,
                    change=dict(path=path, preview=preview, added=None, removed=None),
                )
            )

        edit(1, "first.py")
        edit(2, "failed.py", ok=False)
        edit(3, "nested/second.py", "@@ -2 +2 @@\n-old\n+" + "abcd" * 45 + " END_OF_LINE\n" + "+more\n" * 15)
        await pilot.pause()
        last = list(app.query(Operation))[-1]
        assert "F3" in last.render().plain and "END_OF_LINE" not in last.render().plain
        last.on_click()
        assert "END_OF_LINE" in last.render().plain
        await pilot.press("f3")
        review = app.screen
        assert isinstance(review, EditReview)
        assert review.position == 1
        body = review.query_one("#review-diff", Static)
        assert "END_OF_LINE" in body.render().plain
        assert "nested/second.py" in body.render().plain
        await pilot.press("pagedown")
        await pilot.pause(0.2)
        assert review.query_one(VerticalScroll).scroll_y > 0
        edit(4, "arrived.py", "@@ -1 +1 @@\n-a\n+b")
        await pilot.pause()
        assert len(review.edits) == 2
        await pilot.press("left")
        assert "first.py" in body.render().plain
        assert "No text preview" in body.render().plain
        await pilot.click("#review-later")
        assert "nested/second.py" in body.render().plain
        await pilot.resize_terminal(35, 12)
        await pilot.pause()
        assert review.query_one("#review-close").region.right <= 35
        assert review.query_one("#review-close").region.bottom <= 12
        await pilot.press("escape")
        assert app.focused is prompt and prompt.text == "Please wait for my review"
        assert app.rt.display_error is None
        app.command("/edits", "")
        await pilot.pause()
        assert "arrived.py" in app.screen.query_one("#review-diff", Static).render().plain
        await pilot.click("#review-close")
        assert app.focused is prompt and prompt.text == "Please wait for my review"
        assert not await asyncio.to_thread(lambda: any(tmp_path.iterdir()))


@pytest.mark.parametrize("width", [11, 12, 13, 36, 43, 48, 80])
def test_wrapped_patch_preserves_spacing_and_words_that_fit(width):
    from textual.content import Content

    from drexcules.tui.progress import wrap_code

    text = " + " + " " * 18 + "a" * 107 + "   変更  END_OF_LINE  🎨"
    rows = wrap_code(Content(text), width)
    assert all(0 < row.cell_length <= width for row in rows)
    assert any("END_OF_LINE" in row.plain for row in rows)
    assert "".join(row.plain for row in rows) == text


def test_wrapped_patch_lines_keep_wide_text_and_line_numbers():
    from drexcules.tui.progress import patch_lines

    rows = patch_lines("@@ -11117 +11117 @@\n-之前🎨🎨🎨🎨🎨\n+新しい🎨🎨🎨🎨🎨🎨", 19, wrap=True)
    joined = "".join(row.plain for row in rows)
    assert joined.count("11117") == 2
    assert joined.count("🎨") == 11
    assert "…" not in joined
    assert "│" in joined
    assert all(row.cell_length <= 19 for row in rows)


@pytest.mark.parametrize("mounted", [True, False])
async def test_a_later_answer_folds_only_long_drafts_even_in_replay(tmp_path: Path, mounted: bool):
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(106, 45)) as pilot:
        draft = "# First pass\n\n" + "a tentative finding\n" * 6
        app.runtime_event({"type": "user", "text": "What changed?"})
        app.runtime_event({"type": "agent", "kind": "edit", "text": draft})
        if mounted:
            await pilot.pause()
            assert app.query_one(AgentMessage).query_one(Markdown).display
        app.runtime_event({"type": "agent", "kind": "status", "status": True, "text": "Checking"})
        app.runtime_event({"type": "agent", "kind": "answer", "text": "The findings after verification. " * 4})
        await pilot.pause()
        first, status, latest = app.query(AgentMessage)
        assert first.body == draft and not first.query_one(Markdown).display
        assert "Earlier answer" in first.query_one(".head").render().plain
        assert "First pass" in first.query_one(".head").render().plain
        assert status.query_one(Markdown).display and latest.query_one(Markdown).display
        assert app.query_one(Prompt).has_focus
        await pilot.click(first.query_one(".head"))
        assert first.query_one(Markdown).display
        assert app.query_one(Prompt).has_focus
        first.focus()
        await pilot.press("space")
        assert not first.query_one(Markdown).display
        await pilot.press("enter")
        assert first.query_one(Markdown).display
        await pilot.press("escape")
        assert app.query_one(Prompt).has_focus


async def test_only_a_substantive_generated_summary_can_fold_an_answer_in_its_own_turn(tmp_path: Path):
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test(size=(120, 44)) as pilot:
        text = "A longer explanation " * 18
        answer = {"type": "agent", "kind": "answer", "text": text}
        app.runtime_event(answer)
        app.runtime_event({"type": "user", "text": "Another question"})
        app.runtime_event(answer)
        app.runtime_event({"type": "agent", "kind": "done", "text": "Done."})
        app.runtime_event(answer)
        app.runtime_event({"type": "agent", "kind": "done", "receipt": True, "text": text})
        await pilot.pause()
        assert all(m.query_one(Markdown).display for m in app.query(AgentMessage))
        app.runtime_event({"type": "s2_start", "kind": "done", "id": "last"})
        app.runtime_event({"type": "s2_done", "text": text, "id": "last", "error": None})
        app.runtime_event({"type": "agent", "kind": "done", "text": text})
        await pilot.pause()
        assert [m.query_one(Markdown).display for m in app.query(AgentMessage)] == [True, True, False, True]


async def test_a_headless_pilot_ignores_the_physical_keyboard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("drexcules.tui.prompt.shift_held", lambda: True)
    app = app_on(tmp_path, lambda m, c: say("ok"))
    async with app.run_test() as pilot:
        await pilot.press("a", "shift+enter", "b", "enter")
        await run(app, pilot)
        assert app.query_one(UserMessage).render().plain == "a\nb"


def test_session_usage_counts_cached_input_once_and_marks_partial_prices(tmp_path):
    from drexcules.tui.usage import dollars, usage_view

    rt = app_on(tmp_path, lambda *_: say("Unexpected")).rt
    s1, s2 = rt.s1.usage, rt.s2.usage
    s1.requests, s1.questions, s1.rate_limited = 7, 31, 2
    s1.input_tokens, s1.output_tokens, s1.cost_usd = 3400, 122, 0.000136
    rt.s2.calls = 3
    s2.input_tokens, s2.output_tokens, s2.cost_usd = 19271, 1308, 0.0233
    s2.cache_read_tokens, s2.cache_write_tokens = 13100, 2000
    rt.settings.max_requests, rt.settings.budget_usd = 22, 0.1
    wide = " ".join(usage_view(rt, 52, False).plain.split())
    assert "10 / 22" in wide and "$0.023436 / $0.10" in wide
    assert "31 decision questions" in wide and "2 rate limits" in wide
    assert "13,100 read" in wide and "2,000 written" in wide
    assert "3,400 19,271" in wide and "122 1,308" in wide
    assert "$0.000136 $0.023300" in wide
    assert "Partial" not in wide and "Scripted" not in wide
    rt.s2.incomplete = 1
    for width in (25, 37, 52):
        text = usage_view(rt, width, False).plain
        assert "System 1" in text and "System 2" in text
        assert "$0.023436*" in text and "$0.023300*" in text and "Partial cost" in text
    assert dollars(0, 1) == "—" and dollars(0.0000004) == "<$0.000001"
    assert "No API charges" in usage_view(rt, 52, True).plain


async def test_usage_is_local_refreshes_and_keeps_an_unsubmitted_draft(tmp_path):
    from textual.widgets import Static

    from drexcules.tui.usage import SessionUsage

    app = app_on(tmp_path, lambda *_: pytest.fail("opening usage must never start work"))
    async with app.run_test(size=(80, 24)) as pilot:
        prompt = app.query_one(Prompt)
        prompt.text = "/usage"
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, SessionUsage)
        assert app.rt.s2.calls == app.rt.s1.usage.requests == 0
        panel = app.screen.query_one("#usage-data", Static)
        assert "System 2" in panel.content.plain
        app.rt.s1.usage.questions = 41
        app.rt.s1.usage.unreported = 1
        await pilot.pause(0.65)
        assert "41 decision questions" in panel.content.plain
        assert "Partial cost" in panel.content.plain
        await pilot.resize_terminal(36, 14)
        await pilot.pause()
        close = app.screen.query_one("#usage-close")
        assert close.region in app.screen.region
        await pilot.press("pagedown", "escape")
        assert app.focused is prompt and app.landing
        prompt.text = "Track this change"
        await pilot.click("#top")
        await pilot.pause()
        assert isinstance(app.screen, SessionUsage)
        await pilot.click("#usage-close")
        await pilot.pause()
        assert app.focused is prompt and prompt.text == "Track this change"
        assert app.rt.s2.calls == app.rt.s1.usage.requests == 0


async def test_usage_can_stay_open_and_escape_does_not_interrupt_work(tmp_path, monkeypatch):
    from textual.widgets import Static

    app = app_on(tmp_path, lambda *_: say("This directory is empty."))
    app.rt.s1.backend.rule = lambda name, state: (
        {"answer": 1.0} if name == "move" and "has just written to the user" not in state else rule(name, state)
    )
    provider = app.rt.s2.provider
    stream = provider.stream
    started, proceed = asyncio.Event(), asyncio.Event()

    async def pause(request):
        started.set()
        await proceed.wait()
        async for event in stream(request):
            yield event

    monkeypatch.setattr(provider, "stream", pause)
    async with app.run_test(size=(100, 32)) as pilot:
        app.rt.say("Explain the directory")
        await asyncio.wait_for(started.wait(), 3)
        app.action_usage()
        await pilot.pause()
        assert "In-flight" in app.screen.query_one("#usage-data", Static).content.plain
        await pilot.press("escape")
        assert app.rt.phase == "working"
        app.action_usage()
        await pilot.pause()
        await pilot.resize_terminal(60, 18)
        proceed.set()
        await run(app, pilot)
        assert app.rt.phase == "idle" and len(provider.requests) == 1
        await pilot.press("escape")
        assert app.focused is app.query_one(Prompt)
        assert app.query(AgentMessage)


@pytest.mark.parametrize(
    ("width", "height", "reserve"), [(47, 18, 13), (46, 17, 11), (68, 22, 15), (80, 24, 13), (34, 17, 15), (60, 12, 11)]
)
def test_first_run_protects_space_for_setup_instructions(width, height, reserve, monkeypatch):
    from io import StringIO

    from rich.console import Console

    from drexcules.tui.intro import introduction

    monkeypatch.setenv("TERM", "xterm-256color")
    output = StringIO()
    introduction(
        Console(file=output, width=width, height=height, force_terminal=True, color_system=None), reserve=reserve
    )
    lines = output.getvalue().splitlines()
    assert len(lines) + reserve <= height
    assert all(len(line) <= width for line in lines)
    if 2 <= height - reserve < 7:
        assert lines[0] == "DREXCULES"
