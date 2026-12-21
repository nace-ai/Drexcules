"""Scripted System 1 and System 2, so the runtime's behaviour can be checked without a model."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from pathlib import Path

import pytest

from drexcules.decisions import MOVE_GROUPS, MOVES
from drexcules.ids import new_id
from drexcules.llm.base import Completed, ProviderRequest
from drexcules.llm.messages import AssistantMessage, Message, ToolCall, ToolResultMessage
from drexcules.runtime import Runtime, Settings
from drexcules.system1.client import System1
from drexcules.system1.protocol import Answers, ChoiceAnswer, NoulAnswer
from drexcules.system2 import System2


class FakeS1:
    """Answers each question with `rule(name, state) -> {choice: p}`; None means System 1 is down."""

    name = "fake:s1"

    def __init__(self, rule: Callable[[str, str], dict[str, float] | None]) -> None:
        self.rule = rule
        self.asked: list[tuple[str, str]] = []
        self.options: list[tuple[str, list[str]]] = []  # what each choice offered

    async def decide(self, state, questions):
        answers = {}
        tree = {k: q for k, q in questions.items() if k.startswith("move_")}
        if tree:
            # Existing scripts specify leaf probabilities; expose their equivalent conditional tree.
            offered = set()
            for key, q in tree.items():
                if key == "move_group":
                    for description in q.criteria.values():
                        offered.update(description.split("(available actions: ")[1].removesuffix(")").split(", "))
                else:
                    offered.update(q.criteria)
            allowed = [m for m in MOVES if m in offered]
            self.asked.append(("move", state))
            self.options.append(("move", allowed))
            probs = self.rule("move", state)
            if probs is None:
                raise RuntimeError("System 1 is down")
            probs = {k: v for k, v in probs.items() if k in allowed} or {allowed[0]: 1.0}
            for key, q in tree.items():
                weights = (
                    {g: sum(probs.get(m, 0.0) for m in MOVE_GROUPS[g]) for g in q.criteria}
                    if key == "move_group"
                    else {m: probs.get(m, 0.0) for m in q.criteria}
                )
                total = sum(weights.values())
                weights = {k: v / total for k, v in weights.items()} if total else {next(iter(weights)): 1.0}
                answers[key] = ChoiceAnswer(choice=max(weights, key=weights.get), probabilities=weights)
        for key, q in questions.items():
            if key in tree:
                continue
            if q.type == "noul" and not key.isdigit():  # a question asked along with a decision (promise)
                self.asked.append((key, state))
                probs = self.rule(key, state)
                if probs is None:
                    raise RuntimeError("System 1 is down")
                answers[key] = NoulAnswer(noul=probs.get("yes", 0.0))
                continue
            if q.type == "noul":  # the scout: one card a question, "[key] <card>" in the state
                card = re.search(rf"\[{key}\] (.*?)(?=\n\n\[\d+\] |\Z)", state, re.S)
                self.asked.append(("noul", card[1] if card else ""))
                probs = self.rule("noul", card[1] if card else "")
                if probs is None:
                    raise RuntimeError("System 1 is down")
                answers[key] = NoulAnswer(noul=probs.get("yes", 0.0))
                continue
            kind = "guard" if key.startswith("call_") else key
            self.asked.append((kind, state))
            self.options.append((kind, list(q.criteria)))
            probs = self.rule(kind, state)
            if probs is None:
                raise RuntimeError("System 1 is down")
            probs = {k: v for k, v in probs.items() if k in q.criteria} or {next(iter(q.criteria)): 1.0}
            answers[key] = ChoiceAnswer(choice=max(probs, key=probs.get), probabilities=probs)
        return Answers(answers=answers)


class FakeProvider:
    """Replies with `script(messages, tool_choice) -> AssistantMessage`, after `delay` seconds."""

    def __init__(self, script: Callable[[list[Message], str], AssistantMessage], delay: float = 0.0) -> None:
        self.script = script
        self.delay = delay
        self.requests: list[tuple[list[Message], str]] = []
        self.started = asyncio.Event()

    async def stream(self, request: ProviderRequest):
        choice = request.compat.extra_body["tool_choice"]
        choice = choice["type"] if isinstance(choice, dict) else choice
        self.requests.append((request.messages, choice))
        self.started.set()
        await asyncio.sleep(self.delay)
        yield Completed(message=self.script(request.messages, choice))


def cue(messages: list[Message]) -> str:
    """The end of a request, where System 1's cue goes: a user message, or the latest tool result."""
    last = messages[-1]
    return last.result.content if isinstance(last, ToolResultMessage) else getattr(last, "content", "")


def bash(command: str, text: str = "") -> AssistantMessage:
    return AssistantMessage(text=text, tool_calls=[ToolCall(id=new_id(), name="bash", arguments={"command": command})])


def say(text: str) -> AssistantMessage:
    return AssistantMessage(text=text)


def check_thread(messages: list[Message]) -> None:
    """What every provider requires: each tool call answered before the next assistant message."""
    open_calls: set[str] = set()
    for m in messages:
        if isinstance(m, AssistantMessage):
            assert not open_calls, f"calls without results before the next reply: {open_calls}"
            open_calls = {c.id for c in m.tool_calls}
        elif isinstance(m, ToolResultMessage):
            assert m.result.call_id in open_calls, f"a result for an unknown call {m.result.call_id}"
            open_calls.discard(m.result.call_id)
    assert getattr(messages[-1], "role", "") in ("user", "tool"), "a request must end with a user turn"


@pytest.fixture
async def make_runtime(tmp_path: Path):
    made: list[Runtime] = []

    def make(rule, script, *, delay: float = 0.0, **settings) -> tuple[Runtime, FakeProvider, FakeS1, list[dict]]:
        s1 = FakeS1(rule)
        provider = FakeProvider(script, delay)
        events: list[dict] = []
        runtime = Runtime(
            System1(s1, timeout_s=2, attempts=1),
            System2(provider=provider, ref="fake/s2", model="s2"),
            tmp_path,
            # an empty folder: nothing to search before the first step; the walk only where a test asks for it
            Settings(**{"scout_budget": 0, "walk": False, **settings}),
            emit=events.append,
        )
        runtime.start()
        made.append(runtime)
        return runtime, provider, s1, events

    yield make
    for runtime in made:
        await runtime.close()
