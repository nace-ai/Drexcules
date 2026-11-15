"""The decisions System 1 makes, Jev-style: each is a typed choice asked at one kind of moment, and a policy turns
its probabilities into an action. When System 1 is not sure enough (or does not answer), the decision falls back to
what a classic agent loop would do, so the threshold is a dial from today's loop (above 1) to System 1's loop.

    move    the work channel is free        act / speak / ask / wait / done
    floor   the user writes while it works  steer / fold / reply / stop
    watch   a command runs long             wait / background / kill / update
    guard   before a call that can do harm  routine / risky
    finish  asked along with move           receipt / compose (who tells the user the work is done)
    promise asked along with move           P(System 2's latest step says more work is coming)
"""

from __future__ import annotations

from dataclasses import dataclass, field

from callosum.system1.protocol import ChoiceAnswer, ChoiceQuestion

MOVES = {
    "act": "work on with tools: the request is not met yet, or the latest change has not been checked (run, "
    "tested or read back), and there is a next step to take",
    "speak": "tell the user where things stand, then keep working: they have heard nothing for many steps or "
    "minutes, or the work reached a milestone or a finding they should hear before it goes on",
    "ask": "stop and ask the user: going on needs a decision, a permission or facts only the user has, or the "
    "request is ambiguous in a way that changes the work",
    "wait": "do nothing until a background job ends: the next step needs its result",
    "done": "give the final answer: the request is met and checked, or it cannot be met and the agent knows why; "
    "more steps would only re-check what is already shown",
}
MOVE_INSTRUCTIONS = (
    "The state is an agent's session (its work: code, documents or data): the user's requests, the work so far (oldest first), and NOW, the "
    "moment of this decision. The agent's work channel is free. What should its next step be?"
)

FLOOR = {
    "steer": "the message changes what the agent is doing (a correction, a new direction or priority, 'no, not "
    "that'), so the current step stops and the agent takes the message in now",
    "fold": "the message adds a detail or a remark the agent can take in at its next step; nothing needs to stop",
    "reply": "the message asks something or wants an answer now, and does not change the work: the agent answers "
    "it right away while the work goes on",
    "stop": "the user wants the agent to stop working altogether",
}
FLOOR_INSTRUCTIONS = (
    "The state is an agent's session (its work: code, documents or data), and NOW the message the user has just written while the agent was "
    "busy. What should the agent do with it?"
)

WATCH = {
    "wait": "keep waiting: it is making progress, or it is the kind of step that takes this long (an install, a "
    "build, a test suite), and the agent needs its result to go on",
    "background": "leave it running and let the agent go on: a server or watcher meant to keep running, or a long "
    "job whose result the next steps do not need yet",
    "kill": "stop it: it hangs (waits for input, a lock or the network, or loops), shows no progress for far "
    "longer than a command of its kind on a project this size should take, or is the wrong command",
    "update": "keep waiting, but first tell the user, in a sentence, what is taking so long: they have been "
    "waiting a while with no word",
}
WATCH_INSTRUCTIONS = (
    "The state is an agent's session (its work: code, documents or data), and NOW a command it ran that is still running. What should happen "
    "to the command?"
)

FINISH = {
    "receipt": "the request was to change files (code, documents or data: fix, add, update, rename, move, "
    "configure), and the changed files and the "
    "checks that ran already show what was done and that it works: a written summary would only repeat them",
    "compose": "the user asked a question or wants findings, an explanation, a review or a plan in words, or the "
    "outcome needs explaining: it could not be met, a check failed or was not run, or a trade-off was made",
}
FINISH_INSTRUCTIONS = (
    "The state is an agent's session (its work: code, documents or data), whose work is about to end. How should it end: with a receipt of the "
    "changed files and the checks that ran, or with a final answer the agent writes?"
)
PROMISE = (
    "Does the agent's latest step say it is about to do more work (run a check or a test, read, edit or fix "
    "something) that it has not done yet?"
)

ASKS = "Does the agent's latest message ask the user something they need to answer before the work can go on?"

# System 1 reads a change against the request. Its P is not a calibrated chance of passing (it runs high: half of 584
# graded patches got 0.9 or more), but it orders patches of one task well (AUC 0.78 within tasks, 0.98-1.0 on three
# where a narrow fix and a full one both occurred): 96% of patches at 0.9 or more passed, 67% of those under 0.85.
DOCUMENTS_WANTED = (
    "Is the request about what the folder's documents or data files say (PDF, Word, Excel, CSV and the like): does "
    "the work need them read or queried, rather than only the folder's code and text?"
)
REVIEW = "Does the change shown fully resolve what the request describes, including every case it names or shows?"
MORE_WORK = (
    "The work looked done, and NOW shows the agent's next step. Is that step a new check or new work: something not "
    "yet done or checked in this session (other inputs or edge cases, a fuzz or stress run, the whole test suite, the "
    "program run end to end, a part of the request)? Answer no if it repeats a check that already ran, looks again at "
    "what is already shown, or tidies up."
)

UNFINISHED = (
    "Does the agent's answer say that it has not yet done what the user asked (not yet computed, checked, changed or "
    "found it, or part of it still does not work), or that it will do more of the work before it is finished? An offer "
    "of optional extra work after a complete answer does not count."
)

UNMADE = (
    "Did the user ask for a change (to code, a document, a spreadsheet or other files) that the work has not made yet?"
)

SPEAK_STATUS = (
    "Would this status, written from the facts, tell the user what they should hear now, so that the agent need not "
    "stop to write to them?\n\n{status}"
)
STATUS = (
    "Does the user's message only ask how the work is going (progress, what the agent is doing or has done so far), "
    "so that this status, written from the facts, answers it fully?\n\n{status}"
)

GUARD = {
    "routine": "it is what the user's request calls for, or harmless: reading, searching, building, testing, "
    "editing files of the project",
    "risky": "it could destroy or leak data, change things outside the project, or act on shared systems (push, "
    "deploy, delete, send, pay), and the user did not ask for that",
}
GUARD_INSTRUCTIONS = "The state is an agent's session (its work: code, documents or data). Judge this call the agent is about to make: {call}"


def question(name: str, allowed: list[str] | None = None, **fmt: str) -> ChoiceQuestion:
    criteria, instructions = {
        "move": (MOVES, MOVE_INSTRUCTIONS),
        "floor": (FLOOR, FLOOR_INSTRUCTIONS),
        "watch": (WATCH, WATCH_INSTRUCTIONS),
        "guard": (GUARD, GUARD_INSTRUCTIONS),
        "finish": (FINISH, FINISH_INSTRUCTIONS),
    }[name]
    keep = {k: v for k, v in criteria.items() if allowed is None or k in allowed}
    return ChoiceQuestion(instructions=instructions.format(**fmt) if fmt else instructions, criteria=keep)


@dataclass
class Decision:
    """One decision as the UI and the journal see it."""

    name: str
    moment: str
    action: str
    choice: str | None = None
    probabilities: dict[str, float] = field(default_factory=dict)
    fallback: bool = False
    latency_ms: float = 0.0
    error: str | None = None
    subject: str | None = None
    extra: dict[str, object] = field(
        default_factory=dict
    )  # answers to questions asked along: a noul's p, or a choice's

    def event(self) -> dict:
        return {"type": "decision", **self.__dict__}


def threshold_choice(answer: object, threshold: float) -> tuple[str | None, dict[str, float]]:
    """Jev's ThresholdPolicy: the most likely choice when it reaches `threshold`, else None (the caller's fallback)."""
    if not isinstance(answer, ChoiceAnswer):
        return None, {}
    probs = dict(answer.probabilities) or {answer.choice: 1.0}
    top = max(probs, key=lambda k: probs[k])
    return (top if probs[top] >= threshold else None), probs
