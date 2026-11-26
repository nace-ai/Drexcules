"""Finding and opening code.

In a classic loop this is most of the early rounds: the model writes a grep, reads the hits, writes a `cat`, one
command a round. Here System 2 has no tool that searches or reads. System 1 does the looking:

- for a new request it shows the folder, once a session. The code itself it searches for as a move of its own, a walk
  of the project's tree (`abilities/search`); where no walk can run it reads the code first by the request's words
  (`scout.py`: ripgrep, the best files cut into definitions, ranked by keywords and BM25, the first 24 judged by
  System 1);
- when System 2 says what it needs to see (the `look` tool), it finds and opens it (`engine.py`): a path, a place
  or a name directly, words by a walk of the project's tree (`abilities/search`), or by keywords where none can run;
- when a command fails, it opens the code the failure points at before System 2 is asked for the fix;
- a command of System 2's that searches the project (`grep -r`, `rg`, `find`) is not run: System 1 searches for what
  it greps and the result is what that found. A command that only reads files it names (`cat a.py`, `sed -n 1,80p
  a.py`, `grep -n x a.py`) runs: there is nothing for System 1 to find, and holding it only cost System 2 a round.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import TYPE_CHECKING

from callosum import prompts
from callosum.abilities import Ability
from callosum.abilities.guard.shell import only_looks, only_reads
from callosum.abilities.look import engine, scout
from callosum.decisions import Decision
from callosum.llm.messages import AssistantMessage, ToolResultMessage
from callosum.state import BRIEF
from callosum.tools import summary
from callosum.workspace.job import too_broad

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
        # System 2 may search and read for itself: the latest search in words was not sure of what it found, or
        # found nothing. Until its next step that is more than a search.
        self.free = False
        self.ran: set[str] = set()  # its commands that only looked and ran, while it was free to
        self.in_a_row = 0  # steps in a row in which System 2 only asked to see more
        self.oriented = False  # System 1 has shown System 2 code or the folder in this session

    def new_request(self) -> None:
        self.free = False

    def free_up(self, why: str) -> None:
        """A search in words was not sure of what it found: System 2's own search commands run from here on."""
        if not self.free:
            self.free = True
            self.counts["look_free"] = self.counts.get("look_free", 0) + 1
            self.emit(Decision("look", why, "free").event())

    async def screen(self, msg: AssistantMessage, held: dict[str, str]) -> None:
        """Before a step's calls run. A file about to change is no longer what the thread shows of it. And searching
        is System 1's: a command of System 2's that searches the project does not run, and its result is what System
        1's search found for the same thing (`instead`). Held, the old loop cannot come back through bash.

        A command that only reads files it names runs (`only_reads`): System 2 knows what it wants to see, and a hold
        cost it a round for nothing (Terminal-Bench 4.1, 21 Nov 2026: 34 holds over 54 runs; on the task that ran to
        its limit, look showed the 414-line file System 2 asked for as an outline, and it read it with `cat`). The
        thread then shows what it printed, so System 1 opens none of it again (`seen`).

        And where System 1's search could not do it (`free`), its search commands run too, as a plain agent's do,
        until a step of System 2's does more than search. That bounds what a weak search costs at what a plain
        loop spends finding the code, where a walk of a large project cost as much as the plain loop's whole run
        (SWE-bench Verified against pi, 18 Nov 2026)."""
        own = self.rt.check.own | self.rt.search.own
        more = False  # the step does more than look
        for c in msg.tool_calls:
            if c.name in ("edit", "write") and (path := engine.resolve(self.cwd, str(c.arguments.get("path", "")))):
                self.seen.forget(path)
            if c.id in own:
                continue
            command = str(c.arguments.get("command", ""))
            if c.name == "bash" and only_looks(command):
                if only_reads(command, self.cwd):
                    self.ran.add(c.id)
                    self.counts["look_read"] = self.counts.get("look_read", 0) + 1
                    self.emit(Decision("look", f"bash: {summary(c)[:60]}", "read", subject=c.id).event())
                    for path in engine.read_whole(self.cwd, command):
                        self.seen.add(*path)
                    continue
                if self.free:
                    self.ran.add(c.id)
                    self.counts["look_own"] = self.counts.get("look_own", 0) + 1
                    self.emit(Decision("look", f"bash: {summary(c)[:60]}", "run", subject=c.id).event())
                    continue
                held[c.id] = await self.instead(command)
                self.held.add(c.id)
                self.counts["look_held"] = self.counts.get("look_held", 0) + 1
                self.emit(Decision("look", f"bash: {summary(c)[:60]}", "hold", subject=c.id).event())
            elif c.name != "look":
                more = True
        if more:
            self.free = False  # it has what it needs and went on with the work

    async def instead(self, command: str) -> str:
        """The result of a search command of System 2's that does not run: System 1's look for what it searches
        (its patterns, as names or words), in the same result, so the round a hold cost goes to the work. Where that
        finds nothing, or nothing can be read of the command, the result says how to ask."""
        what = engine.searched(command)
        if not what:
            return prompts.LOOK_HELD
        try:
            # names only (`engine.look` with no walk and no System 1): what the grep names is found by its definition
            # in milliseconds, with no ask. Words that name nothing are left to a look: they need System 1's search,
            # and whether that is sure decides whose the search is (`asked`), which a held grep should not.
            found = await asyncio.wait_for(
                engine.look(self.cwd, what, None, self.seen, self.settings.look_budget, names_only=True),
                self.settings.scout_timeout_s,
            )
        except Exception:  # the look only saves a round: without it, System 2 asks with look
            return prompts.LOOK_HELD
        if not found.parts:
            return prompts.LOOK_HELD
        self.report("s1", f"held: {what}", found)
        return prompts.LOOK_HELD_FOUND.format(what=what.replace("\n", "; "), found=found.text())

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
        """What System 2 starts a new request with, before System 1's first move: the folder, once a session. The
        folder's documents are not searched here either: that is System 1's `documents` move. The project's code is not
        searched here: finding it is System 1's move (`abilities/search`), a walk of the project's tree, which
        replaced the search by the request's words (18 Nov 2026). Where no walk can run that search still reads
        first (scout.py), and so it does in a folder the request names outside the project (`named`), which is
        not indexed and which System 2 cannot list or search itself."""
        self.emit({"type": "scout_start"})
        s = self.settings
        where = named or self.cwd
        found = None
        # Where a walk can run, finding the code is System 1's move. A home folder is never read whole: ripgrep took
        # minutes there, and was left running after the scout's time ran out (18 Nov 2026).
        if s.scout_budget > 0 and not self.rt.search.walks(where) and not too_broad(where):
            asked = text
            for form in (f"{named}/", str(named), f"{named}/".lstrip("/"), str(named).lstrip("/")) if named else ():
                asked = asked.replace(form, " ")  # the folder's own name is no word to search it for
            found = await self._scout(where, asked)
            if found is not None and named is not None:
                for c in [*found.chunks, *found.also]:
                    c.path = f"{named}/{c.path}"
        if s.scout_budget <= 0:
            return
        if found is None:
            await self._named(text)
        digest = found.digest() if found is not None else ""
        if digest and found is not None:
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
        elif not self.oriented or where != self.cwd:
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
        if found is None:
            return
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

    async def _named(self, text: str) -> None:
        """The files and places a request names by their paths are opened as a look would open them, before System
        1's first move: "in shop/cart.py, rename total" needs no search. (The keyword search did this by ranking
        the parts of a named file first; the walk has no such shortcut, and took 10 s to find a file the request
        had named.) As far as the look budget goes; the rest are named."""
        asked = await asyncio.to_thread(engine.named, self.cwd, text)
        if not asked:
            return
        here = await engine.look(self.cwd, "\n".join(asked), None, engine.Seen(), self.settings.scout_budget)
        kept: list[engine.Part] = []
        for part in here.parts:
            if kept and sum(len(p.text) for p in kept) + len(part.text) > self.settings.look_budget:
                here.also.append(f"{part.path}:{part.start}-{part.end} {part.name}")
            else:
                kept.append(part)
                self.seen.add(part.path, part.start, part.end)
        here.parts = kept
        if not here.text():
            return
        self.oriented = True
        self.counts["look"] = self.counts.get("look", 0) + 1
        self.inbox.append(prompts.NAMED_NOTE.format(code=here.text()))
        self.timeline.add("result", here.text(), "System 1 opened what the request names, for the agent")
        self.report("s1", "what the request names", here)

    def only_looked(self) -> bool:
        """System 2's latest step asked only to see more (look calls, or commands held as looks): nothing changed."""
        for m in reversed(self.rt.thread):
            if isinstance(m, AssistantMessage):
                looked = self.held | self.ran
                return bool(m.tool_calls) and all(c.name == "look" or c.id in looked for c in m.tool_calls)
            if not isinstance(m, ToolResultMessage):
                return False
        return False

    async def asked(self, what: str) -> tuple[bool, str]:
        """What System 2 asked to see, found and opened by System 1 (the `look` tool's whole body)."""
        find = self.rt.search.looked  # a line of words: searched as System 1's own search is
        found = await engine.look(self.cwd, what, self.s1, self.seen, self.settings.look_budget, find)
        self.report("s2", what, found)
        text = found.text() or f'Nothing found for "{what[:200]}".'
        if found.unsure or not found.parts:
            self.free_up("the agent's look was not sure of what it found")
            text += "\n\n" + prompts.SEARCH_YOURSELF
        return bool(found.parts), text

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
