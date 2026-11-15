"""Forgetting: on long work, what System 2 will not read again leaves its context, and nothing is generated to do it.

A classic agent keeps everything it thought and saw in its context until the context is full, then has the model
write a summary of its own history: a long generation, and the thread starts over from a paraphrase. Here, once a
request's prompt passes a size:
- System 2's reasoning from before its latest steps is no longer replayed. It is most of a long thread (Terminal-Bench,
  14 Nov 2026: 60-65% of prompts of 230-460k tokens); what it concluded is in its words, calls and results, which stay.
- System 1 judges each earlier tool output, all at once, eight to a state: will the agent have to read this again?
  Those it is sure are spent are replaced by one line and their last lines.
Everything else stays word for word and the thread stays valid for its provider, so the prompt cache is rebuilt once
from the first change. System 2 can make a call again to get an output back.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from callosum.llm.messages import AssistantMessage, Message, ToolCall, ToolResultMessage
from callosum.system1.client import System1
from callosum.system1.protocol import NoulAnswer, NoulQuestion, Question
from callosum.tools import summary

KEEP_STEPS = 6  # the outputs of System 2's latest steps are never judged: it is working from them
MIN_CHARS = 1500  # a shorter output is not worth an ask
PER_STATE = 8
HEAD, TAIL = 600, 500  # of an output, what System 1 sees
KEPT = 300  # of an output put away, what System 2 still sees: its end, where a command says how it went
MARK = "[callosum · put away]"
NOTES = "\n\n[callosum"  # where the harness's notes begin in a result (a user's message mid-work, a job's end)
QUESTION = (
    "Does the agent still need the tool output shown as [{id}] to finish the user's request: does it hold inputs, a "
    "specification, figures or code that the work still to do must match, which nothing later replaced? Answer no "
    "when later steps replaced it (the file was changed or read again, the command was run again), when it only "
    "confirmed or reported something the agent has since acted on, when it failed, or when it led nowhere."
)
# How sure System 1 must be that an output is spent. Higher than for a move: an output wrongly put away costs a step to
# get back, or a figure remembered wrong; one wrongly kept costs a few hundred tokens a request.
SURE = 0.8


@dataclass
class Card:
    at: int  # where the result is in the thread
    step: int  # the step of System 2 that made the call, from 1
    call: ToolCall
    body: str  # the tool's output, without the harness's notes after it
    later: str = ""  # what later steps did to the same file or command
    p: float | None = None  # P(the agent has to read it again); None when System 1 gave no answer

    def render(self, steps: int) -> str:
        body = self.body if len(self.body) <= HEAD + TAIL else f"{self.body[:HEAD]}\n[...]\n{self.body[-TAIL:]}"
        return (
            f"step {self.step} of {steps}, {self.call.name}: {summary(self.call)[:300]}\n"
            f"({len(self.body):,} characters{'. ' + self.later if self.later else ''})\n{body}"
        )


def _target(call: ToolCall) -> str:
    return str(call.arguments.get("path") or call.arguments.get("command") or call.arguments.get("query") or "")


def candidates(thread: list[Message]) -> list[Card]:
    """The outputs System 1 may put away: of steps before the latest few, long, and not put away already."""
    calls: dict[str, tuple[int, ToolCall]] = {}
    steps = 0
    for m in thread:
        if isinstance(m, AssistantMessage) and m.tool_calls:
            steps += 1
            calls.update({c.id: (steps, c) for c in m.tool_calls})
    cards = []
    for at, m in enumerate(thread):
        made = calls.get(m.result.call_id) if isinstance(m, ToolResultMessage) else None
        if made is None or made[0] > steps - KEEP_STEPS or m.result.images:
            continue
        body = m.result.content.split(NOTES, 1)[0]
        if len(body) < MIN_CHARS or body.startswith(MARK):
            continue
        step, call = made
        target = _target(call)
        again = [s for s, c in calls.values() if s > step and c.name == call.name and _target(c) == target]
        changed = [s for s, c in calls.values() if s > step and c.name in ("write", "edit") and _target(c) == target]
        later = f"The agent changed this file at step {changed[-1]}" if changed and call.name == "read" else ""
        if again and not later:
            later = f"The agent made the same call again at step {again[-1]}"
        cards.append(Card(at, step, call, body, later))
    return cards


def _latest(thread: list[Message]) -> str:
    lines = []
    for m in [m for m in thread if isinstance(m, AssistantMessage)][-KEEP_STEPS:]:
        calls = "; ".join(f"{c.name}: {summary(c)[:160]}" for c in m.tool_calls)
        lines.append(f"- {m.text.strip()[:300] or '(no text)'}{' -> ' + calls if calls else ''}")
    return "\n".join(lines) or "(none)"


async def judge(s1: System1, request: str, thread: list[Message], cards: list[Card]) -> None:
    """System 1's P(needed again) for every card, all states at once."""
    steps = sum(1 for m in thread if isinstance(m, AssistantMessage) and m.tool_calls)
    head = f"THE USER'S REQUEST\n{request[:6000]}\n\nTHE AGENT'S LATEST STEPS (oldest first)\n{_latest(thread)}"

    async def ask(batch: list[tuple[int, Card]]) -> None:
        shown = "\n\n".join(f"[{i}] {c.render(steps)}" for i, c in batch)
        questions: dict[str, Question] = {str(i): NoulQuestion(instructions=QUESTION.format(id=i)) for i, _ in batch}
        asked = await s1.ask(f"{head}\n\nEARLIER TOOL OUTPUTS, STILL IN THE AGENT'S CONTEXT\n{shown}", questions)
        for i, c in batch:
            a = asked.answers.get(str(i))
            if isinstance(a, NoulAnswer):
                c.p = a.noul

    numbered = list(enumerate(cards))
    await asyncio.gather(*(ask(numbered[i : i + PER_STATE]) for i in range(0, len(numbered), PER_STATE)))


def put_away(thread: list[Message], cards: list[Card], sure: float = SURE) -> tuple[list[Message], int]:
    """The thread without the outputs System 1 is `sure` are spent, and the characters that saved. An output it is
    unsure of, or did not answer for, stays: as in every decision, without System 1 the classic loop's way holds."""
    out, saved = list(thread), 0
    for c in cards:
        if c.p is None or 1 - c.p < sure:
            continue
        result = out[c.at].result  # type: ignore[union-attr]
        end = c.body[-KEPT:].split("\n", 1)[-1].strip()  # from a line's start
        stub = (
            f"{MARK} System 1 put this output away to save room: {c.body.count(chr(10)) + 1} lines, of which the "
            f"last were:\n{end}\nMake the call again if you need the rest."
        )
        content = stub + result.content[len(c.body) :]
        out[c.at] = ToolResultMessage(result=result.model_copy(update={"content": content}))
        saved += len(c.body) - len(stub)
    return out, saved


def without_old_reasoning(thread: list[Message]) -> tuple[list[Message], int]:
    """The thread without System 2's reasoning from before its latest steps, and how many steps lost theirs. Anthropic
    and DeepSeek both take a tool loop whose earlier steps carry none (checked 15 Nov 2026), as after a user's turn."""
    steps = [i for i, m in enumerate(thread) if isinstance(m, AssistantMessage)]
    out, dropped = list(thread), 0
    for i in steps[:-KEEP_STEPS]:
        m = out[i]
        if isinstance(m, AssistantMessage) and (m.reasoning or m.reasoning_blocks):
            out[i] = m.model_copy(update={"reasoning": None, "reasoning_blocks": []})
            dropped += 1
    return out, dropped
