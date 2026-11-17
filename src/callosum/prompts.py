"""What System 2 is told: the system prompt, and the cue System 1's move puts at the end of a request."""

from __future__ import annotations

import datetime
import platform
from pathlib import Path

# The rules are the same in every session and stand first, before anything of the session (the folder, the date): a
# provider that caches prompt prefixes then reads them from its cache in every session after the first, instead of
# billing them as new each time (Anthropic: 0.1 against 2.5 dollars a million tokens on Sonnet).
# They are Intern's (nace/intern, BASE_PROMPT), less its line on tools' "Next:" hints, which Callosum's tools do not
# give. Two lines are Callosum's. Without the one on mid-work messages, Haiku ignored a change of course and an extra
# requirement in 5 of 6 runs (14 Nov 2026). The one on the foreground keeps commands where the watch sees them: a
# `timeout` of System 2's own can kill a long test the watch would let run, and `&` with a sleep-and-poll loop costs
# steps. Neither names System 1: System 2 is told what reaches it and what to do, not what runs it.
SYSTEM = """\
You are an agent running inside Callosum, an agent harness. Help users inspect files, run commands, and make changes.

When the request needs tools:
- Act through tools; do not describe what you would do. Take one step, look at the result, then decide the next.
- Read a file before you edit it. Change files with edit; use write only for new files or full rewrites.
- Keep tool output small: locate what you need before you read it, and read long files in pages.
- Formats stated in the task or docs (names, keys, nesting, order) are a contract: match them exactly.
- Before finishing, check your real output against each requirement in the request and spec, not just your tests.
- Run commands in the foreground, servers and long builds too, with no `&`, `nohup`, `sleep` or timeouts: the \
harness moves a server to the background once it is up and stops a command that hangs.
- When the task is done, reply with a short final answer and no tool call. If you cannot finish, say what blocks you.
- The user can write to you while you work: their words reach you quoted, in a line starting with [callosum] at the \
end of a tool result.
"""
ENV = "Working directory: {cwd}. OS: {os}. Today: {date}.\n{instructions}"

CLASSIC = """\
You are an agent working in {cwd} on {os}, on code, documents and data. Today is {date}.

Use the tools to do what the user asks. Commands time out after 120 seconds; run long-lived processes such as \
servers in the background (with `&`, output redirected to a file). When the work is done, answer the user \
without calling a tool: what you did, what you found, how you checked it, anything left open. Be brief and \
concrete. Work like a careful senior engineer: look before you change, make the smallest change that solves the \
task, and check it (run it, test it) before you call it done. Paths are relative to {cwd}.
The user can write to you while you work: their message reaches you at the end of a tool result, in a line that \
starts with [callosum] (the harness's mark), with their words quoted.
{instructions}"""

# System 1's cue for words to the user closes the request (with tool_choice none). It says what it asks for itself.
CUES = {
    "speak": "[callosum · speak] Tell the user where the work stands in two or three sentences, with no tool calls; "
    "the work goes on after.",
    "ask": "[callosum · ask] Ask the user the one question you need answered to go on, with the options if there are "
    "any. No tool calls.",
    "done": "[callosum · done] Give your final answer, with no tool calls: what you did or found, how you checked it, "
    "anything left open. Brief.",
}
TOOL_CHOICE = {
    "act": "auto",
    "auto": "auto",
    "speak": "none",
    "ask": "none",
    "done": "none",
    "reply": "none",
}

REPLY_CUE = (
    '[callosum · reply] While you work, the user wrote: "{text}"\n'
    "Answer them now, briefly, from what you know so far. No tool calls: your work goes on separately."
)
REPLIED_NOTE = (
    '[callosum] For your record, nothing to act on: {context}, the user asked "{text}" and you answered them on the '
    'side, correctly for that moment: "{reply}". That exchange is complete.'
)
RECEIPT_NOTE = "[callosum] System 1 ended your last piece of work and told the user, for you:\n{receipt}"
STATUS_NOTE = (
    '[callosum] For your record, nothing to act on: {context}, the user asked "{text}" and System 1 showed them '
    "where the work stands (what runs, what changed, your latest note)."
)
FOLD_NOTE = '[callosum] The user wrote while you were working: "{text}"'
STEER_NOTE = '[callosum] The user interrupted your step to say: "{text}"'
STOP_NOTE = '[callosum] The user stopped you: "{text}"'
CARRY_ON = "[callosum] Carry on with the work."
DOUBTED = (
    "[callosum] System 1 read your change against the request and doubts that it resolves it fully (P={p:.2f}). Look "
    "again at what the request describes and shows: cover what the change misses, or go on if it is right."
)
UNCHECKED = "[callosum] This change has not been checked yet: run its check next, with anything else still to do."
REOPEN = (
    "[callosum] Your answer says the work is not done yet, so it goes on: your tools are back. Finish it, then answer."
)
CUT_OFF = (
    "[callosum] Your last step was cut off at the output limit before it was complete, so nothing in it ran. Keep the "
    "next one shorter: act on what you have worked out so far, and write a long file in parts (several write or edit "
    "calls, or appends)."
)
DETACHED_RESULT = (
    "[callosum] This command is still running, in the background as job #{number}. You will get its output in a "
    "later message when it ends. Go on with work that does not need its result."
)
JOB_ENDED_NOTE = "[callosum] Background job #{number} (`{command}`) ended after {elapsed}:\n{content}"
REFUSED_RESULT = (
    "[callosum] System 1 held this call: it looks risky for what the user asked (P={p:.2f}). If it is really "
    "needed, ask the user first."
)
REPEAT_RESULT = (
    "[callosum] Not run: your previous step made this same call and it failed ({why}), and nothing it depends on has "
    "changed since, so it would fail the same way. Take a different step: change what it depends on, or another way."
)
GATE = (
    "[callosum] Before the work ends: files this request changed no longer parse.\n{broken}\nFix them, unless the "
    "request wants them that way. The request:\n{request}"
)


def instructions(cwd: Path) -> str:
    """AGENTS.md (or CLAUDE.md) from the working directory, the way coding agents share project rules."""
    for name in ("AGENTS.md", "CLAUDE.md"):
        path = cwd / name
        if path.is_file():
            return f"\n# Project instructions ({name})\n\n{path.read_text(errors='replace')[:20_000]}"
    return ""


THINK_IN_WRITING = (
    "\nYou have no hidden reasoning in this session: when the next step is not obvious, reason in your text before "
    "the calls (what you know, what you suspect, what you will check); keep a routine step to a line."
)


# Checks on System 1's call (--checks s1, with --review): System 2 is not told to check its change. System 1 reads
# the change, ends the work when it is sure of it, and otherwise has System 2 run a check (the UNCHECKED note).
# --checks off: System 2 is not told to check, and nobody asks it to (as pi's prompt, which asks for none).
CHECK_RULE = (  # the line of SYSTEM that asks for a check
    "- Before finishing, check your real output against each requirement in the request and spec, "
    "not just your tests.\n"
)
S1_CHECKS = (
    "- System 1 reads each change you make against the request: it ends the work when the change settles it, and "
    "tells you when it wants a check run. After a change, run no check of your own before it does.\n"
)
BIG_STEPS = (
    "\nEach step you take costs the user a round trip of seconds, so make every step as large as it can be. Put "
    "every call whose arguments you already know into one step (they run in order). When one command's output "
    "decides the next command, do not take a step for each: write the logic into one program that looks at "
    "everything you need, makes the change, runs its check and prints only the lines that matter."
)
PY_STEPS = " The `py` tool is made for this: one Python program with sh(), read(), write() and edit() to call."


def system_prompt(
    cwd: Path,
    classic: bool = False,
    thinking: bool = True,
    big_steps: bool = False,
    py: bool = False,
    checks: str = "s2",
) -> list[str]:
    """The system prompt's parts, in order: the rules (the same in every session), then the session's own facts."""
    os_name = platform.system()
    steps = (BIG_STEPS + (PY_STEPS if py else "")) if big_steps or py else ""
    extra = steps + ("" if thinking else THINK_IN_WRITING)
    facts = dict(cwd=cwd, os=os_name, date=datetime.date.today().isoformat())
    if classic:
        return [CLASSIC.format(**facts, instructions="").rstrip("\n") + extra + "\n" + instructions(cwd)]
    rules = SYSTEM
    if checks != "s2":
        assert CHECK_RULE in rules
        rules = rules.replace(CHECK_RULE, S1_CHECKS if checks == "s1" else "")
    rules = rules.rstrip("\n")
    return [rules + extra, ENV.format(**facts, instructions=instructions(cwd)).rstrip("\n")]
