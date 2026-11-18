"""The terminal UI on a scripted session: what lands in which panel, and the model and thinking commands."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from callosum.runtime import Runtime, Settings
from callosum.system1.client import System1
from callosum.system2 import System2
from callosum.tui.app import CallosumApp, CueView, EntryView, ToolView, UserMessage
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
    return CallosumApp(argparse.Namespace(prompt=None), runtime)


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
