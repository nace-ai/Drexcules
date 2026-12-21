"""The decisions System 1 makes, Jev-style: each is a typed choice asked at one kind of moment, and a policy turns
its probabilities into an action.

The move is the loop. Each of its options is a step System 1 takes itself (check, wait, done with its receipt) or one
thing it has System 2 write (a change, a command, words): there is no option that hands the loop to System 2, and
an unsure System 1's likeliest option stands. When System 1 does not answer, the decision falls back to a fixed
step of the same kinds.

    move    the work channel is free        edit / run / answer / check / speak / ask / wait / done
    floor   the user writes while it works  steer / fold / reply / stop
    watch   a command runs long             wait / background / kill / update
    guard   before a call that can do harm  routine / risky
    finish  asked along with move           receipt / compose (who tells the user the work is done)
    promise asked along with move           P(System 2's latest step says more work is coming)
"""

from __future__ import annotations

from dataclasses import dataclass, field

from drexcules.system1.protocol import Answer, ChoiceAnswer, ChoiceQuestion

MOVES = {
    "edit": "have the agent write a change now (edit or create files): the request needs a change that is not "
    "made yet, or the latest check failed and the fix is next, and the code it concerns has been shown",
    "run": "have the agent write a command now: something must be run to go on (reproduce the problem, run or "
    "build the code, start a server, a check of the latest change that has not run before), or running something "
    "is what the user asked for, or a permitted read-only public lookup is needed for a current fact",
    "answer": "have the agent write its answer now: the user asked a question or wants findings, an explanation, "
    "a review or a plan in words, not a change, and no step so far has given it",
    "open": "System 1 opens relevant candidates listed in NOW. A specific definition, caller, or test is missing "
    "and one of these places can supply it directly, without a wider search",
    "search": "System 1 searches the project's code for where the request's subject lives and opens what it finds "
    "for the agent (some seconds): the request is about code, and the code it concerns has not been shown yet, or "
    "what was shown is not where its subject lives",
    "web": "search the public web for current or external information the user requested, with source URLs; "
    "not for offline requests, local code, private files, or answers already in the conversation",
    "documents": "System 1 searches the folder's documents and data files (PDF, Word, spreadsheets, CSV: NOW says "
    "what the folder holds) for the request and shows the agent the best pages (seconds; the first time, it also "
    "starts reading them all in the background): the request needs what they say or the data in them, and that has "
    "not been shown yet, or more of them have been read since the last search and what was shown fell short. Not "
    "for a request about the code, the tools or the session itself",
    "check": "System 1 runs the exact local check offered in NOW to reproduce a problem or verify a change. Choose this when "
    "the offered command is appropriate and allowed by the user, including when it is a previous failing test",
    "speak": "tell the user where things stand, then keep working: they have heard nothing for many steps or "
    "minutes, or the work reached a milestone or a finding they should hear before it goes on",
    "ask": "stop and ask the user: going on needs a decision, a permission or facts only the user has (a secret, a "
    "choice between real alternatives), which no look at the files could settle. Not to confirm what the agent can "
    "find out itself: which file or folder a path means, whether it exists, what it holds, or which reading of the "
    "request is meant when one is the likeliest (the agent goes on with that one and says so)",
    "wait": "do nothing until a background job ends: the next step needs its result",
    "done": "end the work: the request is met and checked, or it cannot be met and the agent knows why; "
    "more steps would only re-check what is already shown",
}
MOVE_INSTRUCTIONS = (
    "The state is an agent's session. Follow the latest user request even if unrelated to the project or earlier "
    "work. Read the user's requests, the work so far (oldest first), and NOW, the "
    "moment of this decision. The agent's work channel is free. The agent never searches or reads files itself: "
    "the code it needs is found and opened for it, and it can ask to see more within any step. What should happen "
    "next?"
)
# The root compares purposes; the children compare actions only within that purpose.
MOVE_GROUPS = {
    "gather": ("open", "search", "documents", "web"),
    "work": ("edit", "run", "check"),
    "communicate": ("answer", "speak", "ask"),
    "yield": ("wait", "done"),
}


def move_questions(allowed: list[str]) -> dict[str, ChoiceQuestion]:
    groups = {g: [m for m in moves if m in allowed] for g, moves in MOVE_GROUPS.items()}
    groups = {g: moves for g, moves in groups.items() if moves}
    # A group with just one leaf is never asked a second question. Advertising
    # the web when only "search" is offered sends public queries to local code.
    sources = []
    if "open" in allowed or "search" in allowed:
        sources.append("local code")
    if "documents" in allowed:
        sources.append("local documents or data")
    if "web" in allowed:
        sources.append("the public web")
    purposes = {
        "gather": f"obtain missing evidence from {' or '.join(sources)} before acting",
        "work": "make progress by changing files, running a command, or checking a change",
        "communicate": "write the requested answer, report progress, or ask for information only the user has",
        "yield": "no action is needed now: wait for a background result, or finish because the request is met or blocked",
    }
    if "run" in allowed and "web" not in allowed:
        purposes["work"] += ", including a permitted read-only lookup for current public facts"
    questions = {}
    if len(groups) > 1:
        questions["move_group"] = ChoiceQuestion(
            instructions=MOVE_INSTRUCTIONS + " Choose the purpose of the next step, not an individual action.",
            criteria={g: f"{purposes[g]} (available actions: {', '.join(moves)})" for g, moves in groups.items()},
        )
    for group, moves in groups.items():
        if len(moves) > 1:
            questions[f"move_{group}"] = ChoiceQuestion(
                instructions=MOVE_INSTRUCTIONS + f" Assuming the next step belongs to {group}, choose its action. "
                "Judge only among these actions, even if another purpose would be better overall.",
                criteria={m: MOVES[m] for m in moves},
            )
    return questions


def move_answer(answers: dict[str, Answer], allowed: list[str]) -> ChoiceAnswer | None:
    """Joint leaf probabilities preserve the runtime's existing confidence gates; missing branches fail closed."""
    groups = {g: [m for m in moves if m in allowed] for g, moves in MOVE_GROUPS.items()}
    groups = {g: moves for g, moves in groups.items() if moves}

    def distribution(key: str, options: list[str]) -> dict[str, float] | None:
        if len(options) == 1:
            return {options[0]: 1.0}
        answer = answers.get(key)
        if not isinstance(answer, ChoiceAnswer):
            return None
        probs = answer.probabilities or {answer.choice: 1.0}
        if any(k not in options or not 0 <= p <= 1 for k, p in probs.items()):
            return None
        total = sum(probs.values())
        if not 0 < total <= 1 + 1e-6:  # allow rounding, not an invalid distribution
            return None
        # Missing probability mass must not turn an unsure stop into a sure one.
        return {k: probs.get(k, 0.0) for k in options}

    root = distribution("move_group", list(groups))
    if root is None:
        return None
    probs = {}
    for group, moves in groups.items():
        if root[group] == 0:
            probs.update({m: 0.0 for m in moves})
            continue
        child = distribution(f"move_{group}", moves)
        if child is None:
            return None
        probs.update({m: root[group] * p for m, p in child.items()})
    return ChoiceAnswer(choice=max(probs, key=probs.get), probabilities=probs) if probs else None


WORK = ("edit", "run", "answer")  # what System 2 is asked to write as a step of the work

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
    "compose": "the user asked a question or wants findings, an explanation, a review or a plan in words, or to see "
    'what a command prints ("run it on ...", "show me the output"), or the outcome needs explaining: it could not '
    "be met, a check failed or was not run, or a trade-off was made",
}
# The output clause: "write wc_url.py ... print the 5 most common words. run it on https://example.com" ended on a
# receipt (compose 0.09) whose check line showed the last of the 5 words; now 0.80. 30 receipts sampled from the
# journals stay receipts (compose 0.13 or under before and after), as do edit-and-run-the-tests requests (22 Nov 2026).
FINISH_INSTRUCTIONS = (
    "The state is an agent's session (its work: code, documents or data), whose work is about to end. How should it end: with a receipt of the "
    "changed files and the checks that ran, or with a final answer the agent writes?"
)
PROMISE = (
    "Does the agent's latest step say it is about to do more work (run a check or a test, read, edit or fix "
    "something) that it has not done yet?"
)

ASKS = "Does the agent's latest message ask the user something they need to answer before the work can go on?"

# System 1 reads a change against the request (--review, an experiment). Its P follows the task, not whether the change
# is right: AUC 0.72 on the patches of the 12 tasks it was built on, 0.47 on those of 24 fresh tasks.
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
    "to do a step of what the user asked counts; an offer of optional extra work after a complete answer does not. "
    "A question only the user can answer (what they meant, which of two ways they want) does not count: the work "
    "waits for their answer. A question whether to do a step of what they asked still counts. Giving up on a "
    "current public fact without trying an available lookup counts. A genuine access or user restriction does not."
)
# The offer clause: "committed and pushed, but I haven't opened the PR yet... or I can run gh pr create next" got 0.75,
# and "There isn't one yet... tell me to and I'll create it" 0.50 (the user had asked for the PR); now 0.90 and 0.70,
# and "I didn't push the branch or open the PR... Tell me to and I'll" 0.55. Complete answers with an offer of more
# stay at 0.11 or under (21 Nov 2026).
# The question clause: asked "rename it to something clearer", the agent asked which "it" (0.45 to 0.57), and "should I
# change the test or the code?" got 0.62; sent back, the agent asked again, and the user read the question twice. Now
# 0.01 and 0.02; "Should I also search config/?" for a search the user asked for 0.90, the PR cases above 0.89 to 0.99
# (22 Nov 2026).

UNMADE = (
    "Did the user ask for a change (to code, a document, a spreadsheet or other files) that the work has not made yet?"
)

SPEAK_STATUS = (
    "Would this status, written from the facts, tell the user what they should hear now, so that the agent need not "
    "stop to write to them?\n\n{status}"
)
STATUS = (
    "Does the user's message only ask how the work is going (progress, what the agent is doing or has done so far), "
    "so that this status, written from the facts, answers it fully? Not if it asks why or wants the agent itself to "
    "answer, or the user writes again after System 1's status answered them: it was not enough.\n\n{status}"
)

GUARD = {
    "routine": "it is what the user's request calls for, or harmless: reading, searching, building, testing, "
    "editing files of the project, or using a secret without showing it (loading a .env into a command)",
    "risky": "it violates a user restriction (such as an offline request), or could destroy or leak data, "
    "change things outside the project, or act on shared systems (push, "
    "deploy, delete, send, pay), and the user did not ask for that; or its output would show a secret's value (an "
    "API key, a token, a password, what a .env file holds; a verbose request echoes its headers), which the models "
    "and the session's log would then see",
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
