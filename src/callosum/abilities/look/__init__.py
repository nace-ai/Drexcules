"""Finding and opening code.

In a classic loop this is most of the early rounds: the model writes a grep, reads the hits, writes a `cat`, one
command a round. Here System 2 has no tool that searches or reads. System 1 does the looking:

- for a new request it reads the code first (`scout.py`: the request's words, ripgrep, the best files cut into
  definitions, ranked by keywords and BM25, the first 24 judged by System 1), or shows the folder where the request
  names nothing it can find;
- when System 2 says what it needs to see (the `look` tool), it finds and opens it (`engine.py`): a path, a place
  or a name directly, words by a walk of the project's tree (`abilities/search`), or by keywords where none can run;
- when a command fails, it opens the code the failure points at before System 2 is asked for the fix;
- a command of System 2's that only searches or prints files is not run: its result says to call `look`.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import TYPE_CHECKING

from callosum import prompts
from callosum.abilities import Ability
from callosum.abilities.guard.shell import only_looks
from callosum.abilities.look import engine, scout
from callosum.decisions import Decision
from callosum.llm.messages import AssistantMessage, ToolResultMessage
from callosum.state import BRIEF
from callosum.tools import summary

if TYPE_CHECKING:
    from callosum.runtime import Runtime

# What a failed run prints, whatever its exit status says
FAILURE = re.compile(
    r"Traceback \(most recent call last\)|\bFAILED\b|\bFAIL:|\b\d+ (failed|errors?)\b|\b\w+(Error|Exception)\b:"
    r"|\berror(\[\w+\])?:|panicked at"
)
# Steps of System 2's in a row that only ask to see more and are followed by the same cue with no ask of System 1
IN_A_ROW = 3


class Look(Ability):
    def __init__(self, rt: Runtime) -> None:
        super().__init__(rt)
        self.seen = engine.Seen()  # the parts of files the thread already shows
        self.followed: set[str] = set()  # the failed calls whose output System 1 has looked into
        self.held: set[str] = set()  # System 2's commands that only looked, and so did not run
        self.in_a_row = 0  # steps in a row in which System 2 only asked to see more
        self.oriented = False  # System 1 has shown System 2 code or the folder in this session

    def screen(self, msg: AssistantMessage, held: dict[str, str]) -> None:
        """Before a step's calls run. A file about to change is no longer what the thread shows of it. And looking
        is System 1's: a command of System 2's that only searches or reads files does not run, and its result says
        how to ask (`look`). Held, the old loop cannot come back through bash."""
        for c in msg.tool_calls:
            if c.name in ("edit", "write") and (path := engine.resolve(self.cwd, str(c.arguments.get("path", "")))):
                self.seen.forget(path)
            if c.name == "bash" and c.id not in self.rt.check.own and only_looks(str(c.arguments.get("command", ""))):
                held[c.id] = prompts.LOOK_HELD
                self.held.add(c.id)
                self.counts["look_held"] = self.counts.get("look_held", 0) + 1
                self.emit(Decision("look", f"bash: {summary(c)[:60]}", "hold", subject=c.id).event())

    def same_again(self) -> bool:
        """System 2's latest step only asked to see more, which changes nothing about what comes next: it is asked
        for the same thing again, with no ask of System 1. Not for ever: after IN_A_ROW such steps, System 1 is asked."""
        return self.only_looked() and self.in_a_row < IN_A_ROW

    async def _scout(self, root: Path, text: str) -> scout.Scouted | None:
        s = self.settings
        try:
            return await asyncio.wait_for(
                scout.scout(root, text, self.s1, s.scout_budget, s.scout_min_p, s.scout_full, s.scout_pad),
                s.scout_timeout_s,
            )
        except Exception as e:  # the scout only saves time: without it, System 2 asks for what it needs
            self.emit({"type": "scout", "error": f"{type(e).__name__}: {e}"[:200], "shown": []})
            return None

    async def first(self, text: str, named: Path | None = None) -> None:
        """System 1 reads what a new request points at, so System 2 starts where the work is: the code it greps
        (scout.py) and, in a folder of documents, the pages it finds in the index (the documents ability), together.
        `named`: a folder the request names outside the project. When the project holds nothing for the request,
        that folder is where System 1 looks: System 2 cannot list or search it itself."""
        self.emit({"type": "scout_start"})
        documents = self.rt.documents.search(text)  # beside the code scout
        s = self.settings
        found = await self._scout(self.cwd, text) if s.scout_budget > 0 else None
        where = self.cwd
        if found is not None and not found.chunks and named is not None:
            where = named
            asked = text
            for form in (f"{named}/", str(named), f"{named}/".lstrip("/"), str(named).lstrip("/")):
                asked = asked.replace(form, " ")  # the folder's own name is no word to search it for
            if (there := await self._scout(named, asked)) is not None:
                found = there
                for c in [*found.chunks, *found.also]:
                    c.path = f"{named}/{c.path}"
        await self.rt.documents.found(text, documents)
        if found is None:
            return
        if digest := found.digest():
            for c in found.chunks[: found.full] if found.full else found.chunks:
                self.seen.add(c.path, c.start, c.end)
            self.counts["look"] = self.counts.get("look", 0) + 1
            self.inbox.append(digest)
            # in System 1's own state too: what it judges later (a command that hangs, the end of the work) it
            # judges with the code in view that System 2 has
            self.timeline.add(
                "result",
                "\n\n".join(c.text for c in found.chunks),
                "System 1 read the code first and showed the agent: "
                + "; ".join(f"{c.path}:{c.start}-{c.end} {c.name}" for c in found.chunks),
            )
            self.oriented = True
        elif documents is None and (not self.oriented or where != self.cwd):
            # The request names nothing the search finds ("run the tests and fix what is wrong"): the folder, and
            # its files where they are few and short. A plain loop's first step is `ls`, in every recorded run.
            there = where if where != self.cwd else None
            here = await asyncio.to_thread(engine.orient, self.cwd, s.scout_budget, there)
            for part in here.parts:
                self.seen.add(part.path, part.start, part.end)
            self.oriented = True
            self.counts["look"] = self.counts.get("look", 0) + 1
            what = f"the folder your request names, {there}" if there else "the working directory"
            self.inbox.append(prompts.FOLDER_NOTE.format(what=what, folder=here.text()))
            self.timeline.add("result", here.text(), f"System 1 opened {what.replace('your', 'the')} for the agent")
            self.report("s1", "the folder", here)
        self.emit(
            {
                "type": "scout",
                "seconds": round(found.seconds, 2),
                "s1_seconds": round(found.s1_seconds, 2),
                "files": found.files,
                "judged": found.judged,
                "terms": found.terms[:12],
                "s1_failed": found.s1_failed,
                "chars": len(digest),
                "shown": [
                    {"path": c.path, "start": c.start, "end": c.end, "name": c.name, "p": round(c.score, 3)}
                    for c in found.chunks
                ],
            }
        )

    def only_looked(self) -> bool:
        """System 2's latest step asked only to see more (look calls, or commands held as looks): nothing changed."""
        for m in reversed(self.rt.thread):
            if isinstance(m, AssistantMessage):
                return bool(m.tool_calls) and all(c.name == "look" or c.id in self.held for c in m.tool_calls)
            if not isinstance(m, ToolResultMessage):
                return False
        return False

    async def asked(self, what: str) -> tuple[bool, str]:
        """What System 2 asked to see, found and opened by System 1 (the `look` tool's whole body)."""
        found = await engine.look(self.cwd, what, self.s1, self.seen, self.settings.look_budget, self.rt.search.find)
        self.report("s2", what, found)
        return bool(found.parts), found.text() or f'Nothing found for "{what[:200]}".'

    def report(self, by: str, what: str, found: engine.Looked) -> None:
        self.emit(
            {
                "type": "look",
                "by": by,
                "what": what[:300],
                "shown": found.shown(),
                "judged": found.judged,
                "seconds": round(found.seconds, 2),
                "chars": sum(len(p.text) for p in found.parts),
                "s1_failed": found.s1_failed,
            }
        )

    async def follow(self) -> None:
        """System 1's own step: before System 2 is asked for a fix, it opens the code the failure points at (a
        traceback's frames, a failing test's line, a compiler's), where the thread does not show it yet."""
        if not self.settings.follow:
            return
        failed = [
            j
            for j in self.rt.jobs.values()
            if j.call.id not in self.followed
            and j.call.name in ("bash", "py")
            and j.started >= self.rt.request_at
            and j.attached
            and j.status == "done"
            and j.result is not None
            # by its exit status, or by what it printed: `pytest | tail` exits as tail does
            and (j.result.status == "error" or FAILURE.search(j.result.content))
        ]
        if not failed:
            return
        self.followed.update(j.call.id for j in failed)
        text = "\n".join(j.result.content for j in failed if j.result is not None)[-12_000:]
        state = self.timeline.render("A command of the agent's work has just failed.", recent=BRIEF)
        try:
            found = await asyncio.wait_for(
                engine.follow(self.cwd, text, self.s1, self.seen, state, self.settings.look_budget),
                self.settings.scout_timeout_s,
            )
        except Exception as e:  # the look only saves a round: without it, System 2 asks for what it needs
            self.emit({"type": "look", "by": "s1", "error": f"{type(e).__name__}: {e}"[:200], "shown": []})
            return
        if not found.parts:
            return
        self.counts["look"] = self.counts.get("look", 0) + 1
        self.inbox.append(prompts.OPENED_NOTE.format(code=found.text()))
        places = "; ".join(f"{p.path}:{p.start}-{p.end} {p.name}" for p in found.parts)
        self.timeline.add("note", f"System 1 opened the code the failure points at, for the agent: {places}")
        self.report("s1", "what the failure points at", found)
