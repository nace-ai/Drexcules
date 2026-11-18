"""Code search: the project as a tree System 1 walks.

A request in the user's own words often shares no word with the code ("where do we decide a command is stuck"). Grep
and BM25 (`abilities/look/scout.py`) find what holds the request's words and nothing else, so System 2 started such
a request with no code, or the wrong code, in view. Here System 1 walks the project instead, as intern's
`decision_code` does. `locate/` is that engine, copied (see `locate/__init__.py`): the walk is the same.

    index   every file as a card and chunks, in a tree: folders first, then groups of files that import each other
            (`locate/index.py`, `tree.py`). Kept in `.callosum/index.json`. Built on its own, in a thread, when a
            session opens in a git work tree, elsewhere at the first search; refreshed after a step that may have
            changed files. It never calls a model.
    walk    best-first down the tree, System 1 judging one card a state: folders and groups, files, the parts of
            the kept files, the text of the best parts, then the top files side by side (`locate/search.py`),
            steered also to where the question's words are (`locate/lexical.py`). About a hundred asks.

Two things start a walk:

- System 1's move `search` (`decisions.MOVES`), when the code a request concerns has not been shown: for a request
  about code, its first move. The question is the request. It runs as a call of System 1's own, like its check: stoppable, in no thread of System 2's. Once a
  request; after it System 2 says what else it needs to see.
- a line of System 2's `look` that is words, not a path or a name (`look/engine.py`). The question is the line,
  and a folder or file it names is the scope.

What a walk finds reaches System 2 as code, not as pointers, since it has no read of its own: the places in rank
order, as far as the look budget goes, and the rest named so that `look path:a-b` opens them (`opened`). System 1's
own search goes in as a note with the next cue, and into System 1's timeline; System 2's is its `look` call's result.

The walk replaced the search by the request's words as the way code is found (18 Nov 2026): no keyword search reads
the project before System 1's first move any more. That search (`abilities/look/scout.py`) is what runs where no
walk can: a folder that is not indexed (documents, a home folder, several repositories, a folder outside the
project), a walk System 1 did not answer in time, or code search turned off. A walk that cannot run is never an error
of the session.
"""

from __future__ import annotations

import asyncio
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING

from callosum import names, prompts
from callosum.abilities import Ability
from callosum.abilities.look import engine
from callosum.abilities.search.client import DecisionClient
from callosum.abilities.search.locate.index import DOCUMENT_SUFFIXES, default_processors, sample
from callosum.abilities.search.locate.search import GAP, MIN_PROB, Questions, SearchResult, search, survivors
from callosum.abilities.search.locate.store import PLACES_SHOWN, Store, _walked
from callosum.abilities.search.locate.trace import SearchTrace
from callosum.ids import new_id
from callosum.llm.messages import AssistantMessage, ToolCall
from callosum.tools import Job
from callosum.workspace.job import too_broad

if TYPE_CHECKING:
    from callosum.abilities.search.locate.index import Index
    from callosum.runtime import Runtime

IMAGES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"})
#: The tools after which files may differ from the index.
CHANGING = frozenset({"write", "edit", "bash", "py"})
#: After a walk System 1 did not answer, no walk is tried for this long: its asks are refused together (the console
#: limits an account's requests, 18 Nov 2026), and a second walk a step later cost another 19 s for nothing.
REST_S = 60.0
#: Repositories a reason names before it counts the rest.
LISTED = 12

#: Intern's questions for code (`extensions/code_search`), unchanged. They ask for the place where the subject lives
#: (defined, done, or would be changed), not for files that would help: with "would someone need to open this file?",
#: the tests that exercise a feature scored 0.8-0.9 and crowded the implementation out.
CODE = Questions(
    node=(
        "Is the place the question asks about (where its subject is defined, done, or would be changed) inside "
        "this folder or group of files?"
    ),
    file=(
        "Is this file where the question's subject lives (defined, done, or would be changed), rather than a file "
        "that merely uses, references or tests it?"
    ),
    chunk="Is the part shown as [{id}] where the question's subject lives (defined, done, or would be changed)?",
    leaf="Is this text the place the question asks about (where its subject is defined, done, or would be changed)?",
    compare=(
        "Which one of these files is where the question's subject lives (defined, done, or would be changed), "
        "rather than one that merely uses, references or tests it?"
    ),
)


def mostly_documents(path: Path) -> bool:
    """Whether ``path`` is a folder whose files (`sample`) are more documents than code and text; an image counts as
    neither. Such a folder is the documents ability's."""
    suffixes = [Path(rel).suffix.lower() for rel in sample(path)]
    documents = sum(s in DOCUMENT_SUFFIXES for s in suffixes)
    return documents > sum(s not in DOCUMENT_SUFFIXES and s not in IMAGES for s in suffixes)


def in_git_work_tree(path: Path) -> bool:
    try:
        done = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=path, capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0 and done.stdout.strip() == b"true"


def repositories(path: Path) -> list[str]:
    """The folders right under ``path`` that are git repositories, by name."""
    try:
        return sorted(c.name for c in path.iterdir() if not c.name.startswith(".") and (c / ".git").exists())
    except OSError:
        return []


def opened(root: Path, index: Index, result: SearchResult, budget: int, asks: int = 0) -> engine.Looked:
    """A walk's result as what System 2 is shown. The places the result's survivor rule keeps (intern's tool shows
    the same ones), in rank order: each opened as its lines are now while the budget lasts, the rest named. A place
    inside one already opened, or holding it (a method and its class), is not opened twice. Where the first place
    alone is past the budget (a long class), its first lines are shown."""
    kept = survivors([(str(n), p.score) for n, p in enumerate(result.places) if p.score > 0], GAP, PLACES_SHOWN)
    out, used = engine.Looked(), 0
    for place in [result.places[int(n)] for n, _ in kept]:
        if place.key is None or place.unit != "line":  # a file the index cut into no parts: its first lines
            part = engine.place(root, place.path, 1, None)
        else:
            part = engine.place(root, place.path, place.start, place.end)
        if part is None:
            continue
        if place.key is not None:
            part.name = place.title
        part.p = place.score
        if any(p.path == part.path and p.start <= part.end and part.start <= p.end for p in out.parts):
            continue
        if used + len(part.text) > budget and out.parts:
            out.also.append(f"{part.path}:{part.start}-{part.end} {part.name}")
            continue
        if len(part.text) > budget:
            head = part.text[:budget].rsplit("\n", 1)[0].splitlines()
            rest = f"{part.path}:{part.start + len(head)}-{place.end}"
            out.notes.append(f"{part.name} goes on to line {place.end}: ask for the rest by place ({rest}).")
            part = engine.Part(part.path, part.start, part.start + len(head) - 1, part.name, "\n".join(head), part.p)
        out.parts.append(part)
        used += len(part.text)
    if not out.parts and not out.notes:
        out.notes.append(f"Nothing in the project looks related. {_walked(result.walk, asks)}")
    elif result.walk is not None and result.walk.forced:
        out.notes.append(
            f"(No folder scored {MIN_PROB} or more for this; the search entered the best ones anyway, so these "
            "places are weak.)"
        )
    return out


class Search(Ability):
    def __init__(self, rt: Runtime) -> None:
        super().__init__(rt)
        self.store = Store(default_processors, "code-search", "", names.PROJECT_DIR)
        self.store.emit = rt.emit
        self.why = "the session has not opened yet"  # why no walk can run here; "" when one can
        self.building: asyncio.Task | None = None  # the index's first build, in a git work tree
        self.searched = False  # System 1 has searched for the request in progress
        self.own: set[str] = set()  # the ids of System 1's own search calls
        self.shown = False  # its latest one found code the thread did not show
        self.resting = 0.0  # until when no walk is tried, after one System 1 did not answer
        self.client: DecisionClient | None = None  # one a session: its cache answers an ask it has answered before

    def new_request(self) -> None:
        self.searched = False

    # ------------------------------------------------------------------ the index
    async def open(self) -> None:
        """When the session opens: whether this is a folder a walk can search, and in a git work tree the index is
        built now, in the background (seconds for a project; a model is never called)."""
        if not self.settings.search:
            self.why = "code search is turned off"
            return
        self.why, git = await asyncio.to_thread(self._fit)
        if not self.why and git:
            self.building = self.rt.spawn(self._build())

    def _fit(self) -> tuple[str, bool]:
        """Why the working directory is not one to index ("" when it is), and whether it is in a git work tree."""
        cwd = self.cwd.resolve()
        if too_broad(cwd):
            return "the working directory is a home folder, or holds one: not indexed as a whole", False
        if mostly_documents(cwd):
            return "the working directory holds mostly documents, which the code index does not read", False
        if in_git_work_tree(cwd):
            return "", True
        if repos := repositories(cwd):
            # Only what git sees is indexed, so a folder of repositories is not: a plain walk would index what each
            # one's .gitignore keeps out.
            # shortcut: no search in a folder of repositories (intern searches one at a time, given as scope); port
            # `Store.place` and `whole` when someone works from such a folder
            shown = ", ".join(repos[:LISTED]) + (f" and {len(repos) - LISTED} more" if len(repos) > LISTED else "")
            return f"the working directory is not a git repository; it holds {shown}", False
        return "", False

    async def _build(self) -> None:
        try:
            await self.store.ready(self.cwd)
        except Exception as e:  # too many files, a folder that cannot be read: no walk here, and the session goes on
            self.why = f"the code index could not be built ({type(e).__name__}: {e})"[:300]
            self.emit({"type": "indexing", "name": self.store.name, "root": str(self.cwd), "error": self.why})

    @property
    def ready(self) -> bool:
        """A walk can run here. While the first index is still being built a search waits for it: seconds (5 s for
        Django's 4,400 files, 18 Nov 2026), and the walk's time limit bounds it."""
        return not self.why

    @property
    def available(self) -> bool:
        """A walk can be tried now: one can run here, and walks are not resting after one System 1 did not answer."""
        return self.ready and time.monotonic() >= self.resting

    @property
    def offered(self) -> bool:
        """`search` is a move System 1 may choose: once a request."""
        return self.available and not self.searched

    def settled(self, batch: list[Job]) -> None:
        """A step's calls have ended: after one that may have changed files, the index is checked before its next
        search."""
        if any(j.call.name in CHANGING for j in batch):
            self.store.mark_dirty()

    # ------------------------------------------------------------------ a walk
    async def find(self, question: str, scope: str | None = None, budget: int | None = None) -> engine.Looked | None:
        """What a walk finds for `question`, opened (`opened`). None when no walk can run here, or this one did not
        finish: the caller searches by keywords instead."""
        if not self.available or not question.strip():
            return None
        usage, started = self.s1.usage, time.monotonic()
        asks, cost = usage.asks, usage.cost_usd
        event = {"type": "search", "question": question[:300], "scope": scope}

        async def walk() -> tuple[Index, SearchResult]:
            index = await self.store.ready(self.cwd)  # refreshed first, when files changed
            self.client = self.client or DecisionClient(self.s1.backend, usage=usage)
            return index, await search(
                index, self.cwd, question, self.client, CODE, scope=scope, trace=self.traced, lexical=True
            )

        try:
            index, result = await asyncio.wait_for(walk(), self.settings.search_timeout_s)
        except Exception as e:  # System 1 down or slow, an index that cannot be built: the session goes on without
            self.resting = time.monotonic() + REST_S
            seconds = round(time.monotonic() - started, 2)
            self.emit({**event, "seconds": seconds, "error": f"{type(e).__name__}: {e}"[:300]})
            return None
        out = await asyncio.to_thread(
            opened, self.cwd, index, result, budget or self.settings.look_budget, usage.asks - asks
        )
        out.judged, out.seconds = usage.asks - asks, time.monotonic() - started
        self.emit(
            {
                **event,
                "seconds": round(out.seconds, 2),
                "asks": out.judged,
                "cost_usd": round(usage.cost_usd - cost, 6),
                "walk": result.walk.model_dump() if result.walk is not None else None,
                "shown": out.shown(),
                "also": len(out.also),
            }
        )
        return out

    async def run(self) -> None:
        """System 1's own step, the `search` move: a walk for the request. It runs as System 2's calls do (a job the
        user can stop, shown as it runs), but it is not in System 2's thread: what it finds reaches System 2 as a
        note with the next cue."""
        call = ToolCall(id=new_id(), name="search", arguments={"question": self.rt.request})
        self.own.add(call.id)
        self.searched = True
        self.counts["search"] = self.counts.get("search", 0) + 1
        await self.rt.start_batch(AssistantMessage(tool_calls=[call]))

    def traced(self, trace: SearchTrace) -> None:
        """The walk as it goes, for the terminal UI's System 1 panel (`tui/search_view.py`)."""
        self.emit({"type": "search_trace", "trace": trace.model_dump(mode="json")})

    async def asked(self, question: str) -> str:
        """The body of System 1's own search call: the walk, without what the thread already shows. Finding nothing
        is a result, not a failure: System 1 reads it and decides what comes next."""
        self.shown = False
        seen = self.rt.look.seen
        found = await self.find(question)
        if found is None:
            # the walk did not finish: what the request names and its words find, as a look by keywords would
            found = await engine.look(self.cwd, question, self.s1, seen, self.settings.look_budget)
        else:
            found.parts = [p for p in found.parts if not seen.covers(p.path, p.start, p.end)]
            for part in found.parts:
                seen.add(part.path, part.start, part.end)
        self.rt.look.report("s1", f"search: {question}", found)
        self.shown = bool(found.parts)
        if self.shown:
            self.rt.look.oriented = True
        return found.text() or "The search found only code the agent has already been shown."

    def note(self, job: Job) -> str | None:
        """What System 2 is told of System 1's own search: the code it found; nothing when it found none."""
        r = job.result
        if not self.shown or not job.attached or r is None or job.status != "done":
            return None
        return prompts.SEARCHED_NOTE.format(code=r.content)
