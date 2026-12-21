"""An offline example. Only the model responses are scripted. The rest is a real request."""

from __future__ import annotations

import asyncio
import contextlib
import os
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

from drexcules.decisions import MOVE_GROUPS
from drexcules.ids import new_id
from drexcules.llm.base import Completed, ProviderRequest
from drexcules.llm.messages import AssistantMessage, ToolCall
from drexcules.runtime import Runtime, Settings
from drexcules.system1.client import System1
from drexcules.system1.protocol import Answers, ChoiceAnswer, NoulAnswer, Question
from drexcules.system2 import System2

TITLE = "Offline demo · Scripted models, real edits and tests in a temporary project."
TASK = "Run the tests and fix the shipping fee used by checkout.py. Orders of $50 or more ship free. Keep the tests unchanged."
FILES = {
    "checkout.py": """\
from shipping import shipping_fee


def total_due(subtotal):
    return subtotal + shipping_fee(subtotal)
""",
    "shipping.py": """\
FREE_SHIPPING = 50


def shipping_fee(subtotal):
    return 0 if subtotal > FREE_SHIPPING else 5
""",
    "test_checkout.py": """\
import unittest

from checkout import total_due


class CheckoutTest(unittest.TestCase):
    def test_below_threshold(self):
        self.assertEqual(total_due(49), 54)

    def test_at_threshold(self):
        self.assertEqual(total_due(50), 50)

    def test_above_threshold(self):
        self.assertEqual(total_due(51), 51)
""",
}


@contextlib.contextmanager
def project() -> Iterator[Path]:
    """Use an empty folder and a local Python. No active repository or shell startup overrides."""
    with tempfile.TemporaryDirectory(prefix="drexcules-demo-") as directory:
        root = Path(directory).resolve()
        folder = root / "checkout"
        folder.mkdir()
        for name, content in FILES.items():
            with (folder / name).open("x", encoding="utf-8") as handle:
                handle.write(content)
        original = os.environ.copy()
        try:
            for name in original:
                if name.startswith(("GIT_", "BASH_FUNC_", "PYTHON", "DREXCULES_", "DREXON_", "CALLOSUM_")) or name in {
                    "BASH_ENV",
                    "ENV",
                }:
                    os.environ.pop(name)
            os.environ.update(
                HOME=str(root),
                PATH=os.pathsep.join((str(Path(sys.executable).parent), "/usr/bin", "/bin")),
                GIT_CEILING_DIRECTORIES=str(root),
                PYTHONNOUSERSITE="1",
                PYTHONDONTWRITEBYTECODE="1",
            )
            yield folder
        finally:
            os.environ.clear()
            os.environ.update(original)


class Script:
    name = "demo:scripted"
    edited = False

    def __init__(self, delay: float):
        self.delay = delay

    async def decide(self, state: str, questions: dict[str, Question]) -> Answers:
        await asyncio.sleep(self.delay)
        work = questions.get("move_work")
        if work and work.type == "choice" and "check" in work.criteria:
            move = "check"
        elif self.edited:
            move = "done"
        else:
            move = "edit"
        group = next(g for g, moves in MOVE_GROUPS.items() if move in moves)
        answers = {}
        for key, q in questions.items():
            if q.type == "noul":
                # The first check opens the helper. The failure already shows the relevant test.
                open_helper = key.startswith("open_") and move == "check" and not self.edited
                answers[key] = NoulAnswer(noul=float(open_helper or key.isdigit()))
            elif q.type == "choice":
                preferred = (group, move, "receipt", "routine")
                choice = next((m for m in preferred if m in q.criteria), next(iter(q.criteria)))
                answers[key] = ChoiceAnswer(choice=choice, probabilities={choice: 1.0})
        return Answers(answers=answers)

    async def stream(self, request: ProviderRequest):
        await asyncio.sleep(1.5 * self.delay)
        if self.edited or not request.tools:
            yield Completed(message=AssistantMessage(stop="error", error="The demo did not reach its expected check."))
            return
        self.edited = True
        edit = ToolCall(
            id=new_id(),
            name="edit",
            arguments={
                "path": "shipping.py",
                "old_text": "subtotal > FREE_SHIPPING",
                "new_text": "subtotal >= FREE_SHIPPING",
            },
        )
        yield Completed(message=AssistantMessage(tool_calls=[edit]))


def build(folder: Path, emit, *, interactive: bool) -> Runtime:
    """Called on a new, empty directory from project(), never on the user's working tree."""
    script = Script(0.45 if interactive else 0)
    return Runtime(
        System1(script, attempts=1),
        System2(script, ref="demo/scripted", model="scripted", thinking=False, unbilled=True),
        folder,
        Settings(user_present=False, web_search=False, max_steps=3, checks="s1"),
        emit,
    )
